"""Plan ve müşteri CSV içe/dışa aktarma (Aşama 5a).

İçe aktarma: önce tüm dosya doğrulanır; tek satır hatalıysa hiçbir şey yazılmaz (hepsi ya da hiçbiri).
dry_run = önizleme (sayılar + satır hataları). Silme yok: dosyada olmayan kayıt yerinde kalır.
Dışa aktarma Excel için: UTF-8 BOM, ';' ayraç; '=', '+', '-', '@' ile başlayan hücre "'" önekli (formül
enjeksiyonu: Excel hücreyi formül diye çalıştırmasın). İçe aktarma bu öneki geri alır: gidiş-dönüş değiştirmez.
"""
import csv
import io
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.tables import Customer, Plan, Subscription
from app.services import audit
from app.services import customers as customers_service

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10_000
PLAN_COLS = ["code", "name", "monthly_price", "invoice_limit", "user_limit", "perks"]
CUSTOMER_COLS = ["email", "company_name", "contact_name", "phone", "plan_code"]
FORMULA = ("=", "+", "-", "@", "\t", "\r")
REASON = "CSV içe aktarma"


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    errors: list[tuple[int, str]] = field(default_factory=list)  # (satır no; başlık = 1, mesaj)


class RowError(ValueError):
    pass


def _rows(data: bytes, cols: list[str], optional: set[str] = frozenset()) -> list[tuple[int, dict]]:
    if len(data) > MAX_BYTES:
        raise AppError("Dosya 2 MB'den büyük olamaz.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError("Dosya UTF-8 olmalı (Excel'de 'CSV UTF-8' olarak kaydedin).") from None
    first = text.split("\n", 1)[0]
    reader = csv.DictReader(io.StringIO(text), delimiter=";" if first.count(";") > first.count(",") else ",")
    head = [h.strip() for h in reader.fieldnames or []]
    missing = [c for c in cols if c not in head and c not in optional]
    if missing:
        raise AppError(f"Eksik sütun: {', '.join(missing)}. Beklenen: {', '.join(cols)}.")
    reader.fieldnames = head
    rows = []
    for n, row in enumerate(reader, start=2):
        if len(rows) >= MAX_ROWS:
            raise AppError("En fazla 10.000 satır yüklenebilir.")
        if not any((v or "").strip() for k, v in row.items() if k is not None):
            continue  # boş satır
        rows.append((n, {c: _unguard((row.get(c) or "").strip()) for c in cols if c in head}))
    return rows


def _unguard(v: str) -> str:
    return v[1:] if v.startswith("'") and v[1:2] in FORMULA else v


def _guard(v) -> str:
    v = "" if v is None else str(v)
    return "'" + v if v.startswith(FORMULA) else v


def _text(row: dict, col: str, max_len: int, required: bool = True) -> str | None:
    v = row.get(col, "")
    if not v:
        if required:
            raise RowError(f"{col} boş olamaz")
        return None
    if len(v) > max_len:
        raise RowError(f"{col} en fazla {max_len} karakter")
    return v


def _limit(row: dict, col: str) -> int | None:
    v = row[col]
    if not v:
        return None  # boş = sınırsız
    if not v.isdigit():
        raise RowError(f"{col} pozitif tam sayı ya da boş (sınırsız) olmalı")
    return int(v)


def _price(v: str) -> Decimal:
    try:
        d = Decimal(v.replace(",", "."))  # Excel Türkçe: 999,50
    except InvalidOperation:
        raise RowError("monthly_price sayı olmalı") from None
    if d < 0 or d.as_tuple().exponent < -2:
        raise RowError("monthly_price en fazla 2 ondalıklı, negatif olmayan sayı olmalı")
    return d


def _collect(rows, parse) -> tuple[list, list[tuple[int, str]]]:
    ok, errors, seen = [], [], set()
    for n, row in rows:
        try:
            key, value = parse(row)
            if key in seen:
                raise RowError("aynı kayıt dosyada iki kez var")
            seen.add(key)
            ok.append((key, value))
        except RowError as e:
            errors.append((n, str(e)))
    return ok, errors


def import_plans(s: Session, data: bytes, *, dry_run: bool) -> ImportResult:
    def parse(row):
        code = _text(row, "code", 32)
        return code, {"code": code, "name": _text(row, "name", 64), "monthly_price": _price(row["monthly_price"]),
                      "invoice_limit": _limit(row, "invoice_limit"), "user_limit": _limit(row, "user_limit"),
                      "perks": row["perks"]}

    parsed, errors = _collect(_rows(data, PLAN_COLS), parse)
    result = ImportResult(errors=errors)
    existing = {p.code: p for p in s.scalars(select(Plan))}
    writes = []
    for code, v in parsed:
        p = existing.get(code)
        if p is None:
            result.created += 1
            writes.append((None, v))
        elif any(getattr(p, k) != val for k, val in v.items()):
            result.updated += 1
            writes.append((p, v))
        else:
            result.unchanged += 1
    if errors or dry_run:
        return result
    for p, v in writes:
        if p is None:
            s.add(Plan(**v))
        else:
            for k, val in v.items():
                setattr(p, k, val)
    s.flush()
    audit.record(s, audit.IMPORT_PLANS, "import", "plans", None, {"created": result.created, "updated": result.updated})
    return result


def import_customers(s: Session, data: bytes, *, dry_run: bool, changed_by: str) -> ImportResult:
    plans = {p.code: p for p in s.scalars(select(Plan))}
    rows = _rows(data, CUSTOMER_COLS, optional={"phone"})

    def parse(row):
        email = _text(row, "email", 200).lower()
        if "@" not in email:
            raise RowError("email geçersiz")
        code = _text(row, "plan_code", 32)
        if code not in plans:
            raise RowError(f"plan_code {code} bu şirkette yok (geçerli: {', '.join(sorted(plans))})")
        v = {"company_name": _text(row, "company_name", 200), "contact_name": _text(row, "contact_name", 100)}
        if "phone" in row:  # sütun yoksa telefon olduğu gibi kalır
            v["phone"] = _text(row, "phone", 32, required=False)
        return email, (v, code)

    parsed, errors = _collect(rows, parse)
    result = ImportResult(errors=errors)
    # Satır başına sorgu yok: kiracının tüm müşterileri ve aktif planları tek sorguda.
    current = {c.email.lower(): (c, code) for c, code in s.execute(
        select(Customer, Plan.code).join(Subscription, (Subscription.customer_id == Customer.id)
                                         & Subscription.ended_at.is_(None)).join(Plan, Plan.id == Subscription.plan_id))}
    writes = []
    for email, (v, code) in parsed:
        hit = current.get(email)
        if hit is None:
            result.created += 1
            writes.append((email, None, v, code))
        elif any(getattr(hit[0], k) != val for k, val in v.items()) or hit[1] != code:
            result.updated += 1
            writes.append((email, hit, v, code))
        else:
            result.unchanged += 1
    if errors or dry_run:
        return result
    now = datetime.now(timezone.utc)
    # Yeni müşteriler toplu: tek flush (çok satırlı INSERT ... RETURNING); satır başına flush 10k'da 37 sn sürdü.
    new = [(Customer(email=email, **({"phone": None} | v)), code) for email, hit, v, code in writes if hit is None]
    s.add_all([c for c, _ in new])
    s.flush()
    s.add_all([Subscription(customer_id=c.id, plan_id=plans[code].id, started_at=now, changed_by=changed_by,
                            change_reason=REASON) for c, code in new])
    for email, hit, v, code in writes:
        if hit is None:
            continue
        c, old = hit
        for k, val in v.items():
            setattr(c, k, val)
        if old != code:  # plan geçmişi korunur: eski abonelik kapanır (customers.change_plan)
            customers_service.change_plan(s, c.id, code, changed_by=changed_by, reason=REASON)
    s.flush()
    audit.record(s, audit.IMPORT_CUSTOMERS, "import", "customers", None,
                 {"created": result.created, "updated": result.updated})
    return result


def _lines(head: list[str], rows) -> Iterator[str]:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(head)
    yield "\ufeff" + buf.getvalue()
    for row in rows:
        buf.seek(0)
        buf.truncate()
        w.writerow([_guard(v) for v in row])
        yield buf.getvalue()


def export_plans(s: Session) -> Iterator[str]:
    """Satırlar burada okunur (istek oturumu cevap akmadan kapanır); akan sadece metin."""
    rows = [[getattr(p, c) for c in PLAN_COLS] for p in s.scalars(select(Plan).order_by(Plan.id))]
    return _lines(PLAN_COLS, rows)


def export_customers(s: Session) -> Iterator[str]:
    rows = s.execute(select(Customer.email, Customer.company_name, Customer.contact_name, Customer.phone, Plan.code)
                     .join(Subscription, (Subscription.customer_id == Customer.id) & Subscription.ended_at.is_(None))
                     .join(Plan, Plan.id == Subscription.plan_id).order_by(Customer.id)).all()
    return _lines(CUSTOMER_COLS, rows)
