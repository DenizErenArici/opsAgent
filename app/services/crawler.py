"""Yardım merkezi tarayıcısı (Aşama 5c). Worker işi `crawl`, payload {"source_id": int}.

Akış: robots.txt → sitemap.xml (varsa adresler oradan, yoksa bağlantı takibi, genişlik öncelikli) → her sayfa
`html_text.extract` → makale (source=CRAWL, adres source_url). Değişmeyen sayfa yeniden indekslenmez.
Kapsam: başlangıç adresinin alan adı VE yolu (https://x.com/help/ → sadece /help/ altı).
Kaldırma (taslağa düşürme): 404/410 dönen ya da robots.txt'nin artık yasakladığı sayfa; ayrıca tarama sınıra
takılmadan bittiyse hiçbir yerden bağlantı verilmeyen sayfa. Geçici hata (5xx, zaman aşımı) makaleyi düşürmez.
Tarayıcı var olan makalenin durumunu yayına almaz: kullanıcının kaldırdığı makale kaldırılmış kalır.
Bütün tarama tek transaction (worker işi bitince commit); her sayfa kendi savepoint'inde: bozuk bir sayfa
taramayı ve haftalık zinciri öldürmez. Aynı kaynağın iki taraması aynı anda koşmaz (satır kilidi, SKIP LOCKED).
shortcut: 1.000 sayfa x 1 sn ≈ 17 dk tek transaction; daha büyük sitelerde sayfa grupları halinde commit gerekir.
"""
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import deque
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.egress import UnsafeUrl, check_url, safe_request
from app.core.errors import AppError, ConflictError
from app.models.enums import ArticleKind, ArticleSource, ArticleStatus, JobStatus
from app.models.tables import Article, CrawlSource, Job
from app.rag.html_text import extract, links
from app.repositories import articles as article_repo
from app.services import audit, demo, jobs

UA = "OpsAgentBot/1 (+help-center crawler)"
AGENT = "OpsAgentBot"
DELAY = 1.0  # istekler arası saniye (kiracının sitesini yormamak için)
MAX_BYTES = 2_000_000
TIMEOUT = 15  # bağlantı / tek okuma
PAGE_DEADLINE = 30  # sayfa başına toplam saniye (yavaş damlatan site işçiyi tutmasın)
CRAWL_DEADLINE = 2 * 3600  # tarama başına; jobs.MAX_RUNTIME (2,5 sa) dolmadan biter
MAX_URL = 1000  # articles.source_url uzunluğu
MAX_SITEMAPS = 10  # sitemap index'te izlenecek alt sitemap sayısı
ERROR_MAX = 500
CRAWL_LOCK = 5_001  # pg_try_advisory_xact_lock(CRAWL_LOCK, kaynak id): danışma kilidi ad alanı
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def http_fetch(url: str) -> tuple[int, str, str, str]:
    """(durum, içerik türü, metin, son adres). Boyut sınırı akış sırasında (aşan 413), süre sınırı da (aşan 408)."""
    r = safe_request("GET", url, headers={"user-agent": UA}, timeout=TIMEOUT)
    final = r.extensions.get("final_url", url)
    try:
        ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
        if r.status_code != 200:
            return r.status_code, ctype, "", final
        if "," in r.headers.get("content-encoding", ""):  # iki kat sıkıştırma: ilk parça sınırdan önce GB'lara açılır
            return 413, ctype, "", final
        buf, until = bytearray(), time.monotonic() + PAGE_DEADLINE
        for chunk in r.iter_bytes():
            buf += chunk
            if len(buf) > MAX_BYTES:
                return 413, ctype, "", final
            if time.monotonic() > until:
                return 408, ctype, "", final
        return 200, ctype, buf.decode(r.encoding or "utf-8", errors="replace"), final
    finally:
        r.close()


def slugify(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.translate(_TR)) if not unicodedata.combining(c))  # â → a
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:90]


def _slug(s: Session, url: str) -> str:
    path = urlsplit(url).path.rstrip("/")
    last = re.sub(r"\.(html?|php|aspx?)$", "", path.rsplit("/", 1)[-1])
    base = slugify(last) or "ana-sayfa"
    if len(base) < 3:
        base = f"sayfa-{base}"
    slug, n = base, 1
    while article_repo.get_by_slug(s, slug) is not None:
        n += 1
        slug = f"{base}-{n}"
    return slug


def _snapshot(a: Article) -> dict:
    return {"title": a.title, "slug": a.slug, "status": str(a.status), "source_url": a.source_url}


def _upsert(s: Session, url: str, title: str, body: str) -> bool:
    """Değişiklik olduysa True (yeni ya da metni değişmiş)."""
    title = (title or url)[:200]
    a = s.scalar(select(Article).where(Article.source_url == url))
    if a is None:
        a = Article(slug=_slug(s, url), title=title, body=body, kind=ArticleKind.HELP,
                    status=ArticleStatus.PUBLISHED, source=ArticleSource.CRAWL, source_url=url)
        s.add(a)
        s.flush()
        audit.record(s, audit.ARTICLE_CREATED, "article", a.id, after=_snapshot(a))
    elif (a.title, a.body) == (title, body):
        return False
    else:
        before = _snapshot(a)
        a.title, a.body = title, body
        s.flush()
        audit.record(s, audit.ARTICLE_UPDATED, "article", a.id, before, _snapshot(a))
    jobs.enqueue(s, "reindex_article", {"article_id": a.id})
    return True


def _sitemap(text: str) -> tuple[bool, list[str]]:
    """(index mi, <loc> adresleri). Index'te adresler alt sitemap'lerdir."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return False, []
    locs = [el.text.strip() for el in root.iter() if el.tag.rsplit("}", 1)[-1] == "loc" and el.text]
    return root.tag.rsplit("}", 1)[-1] == "sitemapindex", locs


def crawl(s: Session, payload: dict, *, fetch=None, sleep=time.sleep, now: datetime | None = None) -> None:
    # Kaynak başına tek tarama: aynı kaynak başka worker'da taranıyorsa bu iş hiçbir şey yapmadan biter.
    # Satır kilidi (FOR UPDATE) değil danışma kilidi: tarama 2 saate kadar sürer, satır kilitli kalsaydı
    # sahibin ayar kaydetmesi taramanın bitmesini beklerdi (denetim, 28 Aralık).
    if not s.scalar(select(func.pg_try_advisory_xact_lock(CRAWL_LOCK, payload["source_id"]))):
        return
    src = s.get(CrawlSource, payload["source_id"])
    if src is None or not src.active:
        return
    fetch = fetch or http_fetch
    now = now or datetime.now(timezone.utc)
    # Kaynak satırı ancak en sonda yazılır: erken bir yazım ilk savepoint'te (sayfa kaydı) veritabanına gider
    # ve satırı tarama bitene kadar kilitlerdi (28 Aralık). "RUNNING" commit edilmediği için zaten görünmüyordu.
    start = urlsplit(src.start_url)
    origin = f"{start.scheme}://{start.netloc}"
    prefix = start.path[:start.path.rfind("/") + 1] or "/"  # /help/index.html → /help/
    first = [True]

    def get(url: str) -> tuple[int, str, str, str]:
        if not first[0]:
            sleep(DELAY)
        first[0] = False
        try:
            return fetch(url)
        except (httpx.HTTPError, UnsafeUrl) as e:
            return 0, "", f"{type(e).__name__}: {e}", url

    def ours(url: str) -> bool:
        p = urlsplit(url)
        return (p.scheme in ("http", "https") and p.netloc == start.netloc
                and f"{p.path}/".startswith(prefix)  # /help/ → /help yönlendirmesi kapsam içi, /helpdesk değil
                and len(url) <= MAX_URL)

    robots = RobotFileParser()
    status, _, text, _ = get(f"{origin}/robots.txt")
    robots.parse(text.splitlines() if status == 200 else [])
    if status in (401, 403):
        robots.disallow_all = True
    sitemaps = [u for u in (robots.site_maps() or []) if urlsplit(u).netloc == start.netloc] or [f"{origin}/sitemap.xml"]
    from_map: list[str] = []
    status, _, text, _ = get(sitemaps[0])
    if status == 200:
        is_index, locs = _sitemap(text)
        if is_index:
            for child in [u for u in locs if urlsplit(u).netloc == start.netloc][:MAX_SITEMAPS]:
                st, _, xml, _ = get(child)
                if st == 200:
                    from_map += _sitemap(xml)[1]
        else:
            from_map = locs
        from_map = [u for u in from_map if ours(u)]

    frontier = deque((u, 0) for u in dict.fromkeys(from_map or [src.start_url]))
    queued = {u for u, _ in frontier}  # bağlantısı/sitemap kaydı bulunan her adres (kaldırma kararında)
    seen, gone, changed, fetched, limit, errors = set(), set(), 0, 0, False, []
    deadline = time.monotonic() + CRAWL_DEADLINE
    while frontier:
        if fetched >= src.max_pages or time.monotonic() > deadline:
            limit = True
            break
        url, depth = frontier.popleft()
        if not robots.can_fetch(AGENT, url):
            gone.add(url)  # robots artık yasaklıyor: taranmış makale de kalkar
            continue
        status, ctype, html, final = get(url)
        fetched += 1
        if status in (404, 410):
            gone.add(url)
            continue
        if status != 200:
            errors.append(html or f"HTTP {status}: {url}")
            continue
        if not ours(final):  # kapsam dışına yönlendirdi: içerik bizim değil
            continue
        if ctype != "text/html" or final in seen:
            continue
        queued.add(final)
        if not from_map and depth < src.max_depth:
            for link in links(html, final):
                if ours(link) and link not in queued:
                    queued.add(link)
                    frontier.append((link, depth + 1))
        title, body = extract(html)
        if not body:
            continue
        seen.add(final)
        try:
            with s.begin_nested():  # bozuk sayfa sadece kendi değişikliğini geri alır
                changed += _upsert(s, final, title, body)
        except Exception as e:  # noqa: BLE001 — tek sayfa taramayı durdurmasın; hata özete yazılır
            seen.discard(final)
            errors.append(f"{final}: {type(e).__name__}: {e}")

    complete = bool(seen) and not limit
    removed = 0
    for a in s.scalars(select(Article).where(Article.source == ArticleSource.CRAWL,
                                             Article.status == ArticleStatus.PUBLISHED)):
        # Hiç sayfa görülmediyse site çökmüş olabilir (her yer 404): hiçbir şey kaldırılmaz.
        if seen and (a.source_url in gone or (complete and a.source_url not in queued)):
            before = _snapshot(a)
            a.status = ArticleStatus.DRAFT
            audit.record(s, audit.ARTICLE_UPDATED, "article", a.id, before, _snapshot(a))
            jobs.enqueue(s, "reindex_article", {"article_id": a.id})  # parçaları siler
            removed += 1
    src.last_started_at = src.last_finished_at = now
    src.last_status = "OK" if complete else ("LIMIT" if limit else "FAILED")
    src.last_error = ("; ".join(errors) if errors else (None if seen else "Hiç sayfa alınamadı."))
    src.last_error = src.last_error[:ERROR_MAX] if src.last_error else None
    src.pages_seen, src.pages_changed, src.pages_removed = len(seen), changed, removed
    _schedule(s, src, now + timedelta(days=src.interval_days))
    s.flush()


def give_up(s: Session, payload: dict, error: str | None) -> None:
    """Kuyruk taramayı bıraktı (worker çağırır): panel hatayı görsün, haftalık zincir kopmasın."""
    src = s.get(CrawlSource, payload["source_id"])
    if src is None or not src.active:
        return
    now = datetime.now(timezone.utc)
    src.last_finished_at, src.last_status = now, "FAILED"
    src.last_error = (error or "Tarama yarıda kesildi.")[:ERROR_MAX]
    _schedule(s, src, now + timedelta(days=src.interval_days))


def _waiting(s: Session, src: CrawlSource, *, due_only: bool = False):
    q = select(Job.id).where(Job.kind == "crawl", Job.payload["source_id"].as_integer() == src.id)
    if due_only:  # şimdi koşan ya da hemen koşacak iş (haftalık gelecek iş sayılmaz)
        q = q.where((Job.status == JobStatus.RUNNING)
                    | ((Job.status == JobStatus.QUEUED) & (Job.run_after <= func.now())))
    else:
        q = q.where(Job.status == JobStatus.QUEUED)
    return s.scalar(q.limit(1))


def _schedule(s: Session, src: CrawlSource, when: datetime | None = None) -> None:
    """Haftalık zincir tek kalsın: kuyrukta bu kaynağın işi varsa yenisini ekleme."""
    if _waiting(s, src) is None:
        jobs.enqueue(s, "crawl", {"source_id": src.id}, run_after=when)


# ---------- Ayar (API, OWNER) ----------

def get_source(s: Session) -> CrawlSource | None:
    return s.scalar(select(CrawlSource))


def save_source(s: Session, **fields) -> CrawlSource:
    if "start_url" in fields:
        demo.check_egress(s, fields["start_url"])
        try:
            check_url(fields["start_url"])
        except UnsafeUrl as e:
            raise AppError(str(e)) from None
    src = get_source(s)
    before = None
    if src is None:
        src = CrawlSource(**fields)
        s.add(src)
    else:
        before = {k: getattr(src, k) for k in fields}
        for k, v in fields.items():
            setattr(src, k, v)
    s.flush()
    if before != fields:
        audit.record(s, audit.CRAWL_UPDATED, "crawl_source", src.id, before, fields)
    if src.active:  # ilk kayıt ya da yeniden açma: zincir yoksa hemen bir tarama
        _schedule(s, src)
    return src


def run_now(s: Session) -> Job:
    src = get_source(s)
    if src is None or not src.active:
        raise AppError("Önce etkin bir yardım merkezi adresi kaydedin.")
    if _waiting(s, src, due_only=True) is not None:
        raise ConflictError("Tarama zaten sırada ya da sürüyor.")
    return jobs.enqueue(s, "crawl", {"source_id": src.id})
