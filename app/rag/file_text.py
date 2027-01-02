"""Yüklenen dosyadan (başlık, paragraflar): Word, PDF, Markdown, düz metin, HTML. Çıktı makale gövdesiyle aynı
biçimde: paragraflar arası boş satır (docs.split buna göre böler).

Dosya güvenilmeyen girdidir: boyut, açılmış boyut, öge sayısı, sayfa ve süre sınırı var; resim hiç açılmaz; insanın görmeyip ajanın okuyacağı metin (Word'de
gizli yazı, HTML'de gizli öğe ve yorum, Markdown yorumu, sıfır genişlikli karakterler) atılır.
shortcut: beyaz renkli yazı ve PDF'te görünmez katman atılmaz; insan önizlemede ve taslakta görür, sonra yayınlar.
"""
import io
import json
import os
import re
import subprocess
import sys
import threading
import zipfile
from pathlib import Path, PurePath
from xml.etree import ElementTree as ET

from app.core.errors import AppError
from app.rag import html_text

MAX_BYTES = 10 * 1024 * 1024
MAX_XML = 20 * 1024 * 1024  # Word zip'inden açılan tek parça (zip bombası)
MAX_TAGS = 500_000  # etiket + öznitelik: 20 KB'lık Word dosyası 5 milyon boş ögeye açılıp ~400 MB tutuyordu
MAX_CHARS = 200_000
WAIT = 30
_SLOTS = threading.BoundedSemaphore(2)  # süreç başına aynı anda açılan dosya: bellek en çok iki dosyalık
PDF_TIMEOUT = 20
TYPES = {".docx", ".pdf", ".md", ".markdown", ".txt", ".html", ".htm"}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_SKIP = {f"{_W}del", f"{_W}moveFrom", "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}
# Denetim karakterleri (Postgres \0 kabul etmez), eşsiz vekiller ve görünmeyen karakterler.
_INVISIBLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\xad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff"
                        "\ud800-\udfff\U000e0000-\U000e007f]")
_PDF_ERRORS = {
    "encrypted": "PDF şifreli; şifresini kaldırıp yeniden yükleyin.",
    "pages": "PDF 200 sayfadan uzun; bölerek yükleyin.",
    "long": "Metin çok uzun; dosyayı konulara bölün.",
}


class FileTextError(AppError):
    """Dosya okunamadı; mesaj kullanıcıya gösterilir."""


def read(name: str, data: bytes) -> tuple[str, str]:
    """(başlık, gövde). Başlık metinde bulunamazsa dosya adından."""
    if not _SLOTS.acquire(timeout=WAIT):
        raise FileTextError("Şu an çok dosya okunuyor; biraz sonra yeniden deneyin.")
    try:
        return _read(name, data)
    finally:
        _SLOTS.release()


def _read(name: str, data: bytes) -> tuple[str, str]:
    suffix = PurePath(name).suffix.lower()
    if suffix not in TYPES:
        raise FileTextError("Bu dosya türü desteklenmiyor. Word (.docx), PDF, Markdown, düz metin ya da HTML yükleyin.")
    if len(data) > MAX_BYTES:
        raise FileTextError("Dosya 10 MB'tan büyük.")
    if suffix == ".docx":
        title, body = _docx(data)
    elif suffix == ".pdf":
        title, body = "", _pdf(data)
    elif suffix in (".html", ".htm"):
        text = _decode(data)
        if text.count("<") + text.count("=") > MAX_TAGS:
            raise FileTextError("HTML dosyası çok büyük.")
        title, body = html_text.extract(text)
    else:
        title, body = _plain(_decode(data), markdown=suffix != ".txt")
    body = re.sub(r"\n{3,}", "\n\n", _INVISIBLE.sub("", body)).strip()
    title = " ".join(_INVISIBLE.sub("", title).split())
    first, _, rest = body.partition("\n\n")
    if not title and rest and len(first) <= 100 and "\n" not in first and not first.endswith((".", "!", ":", ";", ",")):
        title, body = first, rest.strip()  # başlık biçimi yoksa: ilk paragraf kısa ve cümle değilse (soru olabilir) başlıktır
    title = title or " ".join(re.sub(r"[_-]+", " ", PurePath(name).stem).split()) or "Belge"
    if not body:
        raise FileTextError("Bu PDF'te okunacak metin yok; taranmış görüntü olabilir." if suffix == ".pdf"
                            else "Dosyada okunacak metin yok.")
    if len(body) > MAX_CHARS:
        raise FileTextError(_PDF_ERRORS["long"])
    return title[:200], body


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1254", errors="replace")  # eski Windows Türkçe metin dosyası
    if "\0" in text:
        raise FileTextError("Dosya metin değil.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _plain(text: str, *, markdown: bool) -> tuple[str, str]:
    text = "\n".join(x.rstrip() for x in text.split("\n"))
    if not markdown:
        return "", text
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)  # ön bilgi (front matter)
    text = re.sub(r"<!--.*?(-->|\Z)", "", text, flags=re.S).strip()
    m = re.match(r"# +(.+?)\n+", text)
    return (m[1].rstrip("# "), text[m.end():]) if m else ("", text)


def _pdf(data: bytes) -> str:
    script = Path(__file__).with_name("pdf_text.py")
    try:
        # Ayrıştırıcı uygulamanın sırlarını görmesin: ortam boş (SYSTEMROOT olmadan Python Windows'ta açılmaz).
        r = subprocess.run([sys.executable, "-I", str(script)], input=data, capture_output=True, timeout=PDF_TIMEOUT,
                           env={k: v for k, v in os.environ.items() if k.upper() == "SYSTEMROOT"})
        result = json.loads(r.stdout)
    except subprocess.TimeoutExpired:
        raise FileTextError("PDF zamanında okunamadı; daha küçük bir dosya deneyin.") from None
    except ValueError:
        result = {"error": "broken"}
    if "error" in result:
        raise FileTextError(_PDF_ERRORS.get(result["error"], "PDF okunamadı; dosya bozuk olabilir."))
    return "\n\n".join(result["paragraphs"])


def _part(z: zipfile.ZipFile, name: str) -> ET.Element:
    with z.open(name) as f:
        raw = f.read(MAX_XML + 1)
    if len(raw) > MAX_XML or raw.count(b"<") + raw.count(b"=") > MAX_TAGS:
        raise FileTextError("Word dosyası çok büyük.")
    if b"<!DOCTYPE" in raw or b"\0" in raw[:200]:  # Word DTD yazmaz: varlık bombası denemesi
        raise FileTextError("Word dosyası okunamadı; dosya bozuk olabilir.")
    return ET.fromstring(raw)


def _on(props: ET.Element | None, tag: str) -> bool:
    el = None if props is None else props.find(_W + tag)
    return el is not None and el.get(f"{_W}val", "1") not in ("0", "false", "off")


def _docx(data: bytes) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            doc = _part(z, "word/document.xml")
            # Stil kimliği dile göre değişir ("Balk1"), adı değişmez ("heading 1").
            styles = {s.get(f"{_W}styleId"): (s.find(f"{_W}name"), _on(s.find(f"{_W}rPr"), "vanish"))
                      for s in _part(z, "word/styles.xml").iter(f"{_W}style")} if "word/styles.xml" in z.namelist() else {}
        names = {k: "" if n is None else (n.get(f"{_W}val") or "").lower() for k, (n, _) in styles.items()}
        hidden = {k for k, (_, h) in styles.items() if h}
        blocks: list[tuple[str, str]] = []  # (stil adı, metin)
        _walk(doc, blocks, names, hidden)
    except (zipfile.BadZipFile, KeyError, ET.ParseError, RecursionError, RuntimeError, NotImplementedError, EOFError,
            OSError, ValueError):
        raise FileTextError("Word dosyası okunamadı; dosya bozuk ya da şifreli olabilir.") from None
    title = next((i for i, (style, _) in enumerate(blocks) if style in ("title", "heading 1")), None)
    return ("" if title is None else blocks.pop(title)[1]), "\n\n".join(t for _, t in blocks)


def _walk(el: ET.Element, blocks: list, names: dict, hidden: set) -> None:
    for c in el:
        if c.tag in _SKIP:
            continue
        if c.tag == f"{_W}p":
            _paragraph(c, blocks, names, hidden)
        elif c.tag == f"{_W}tr":  # tablo satırı tek paragraf: hücreler yan yana okunur
            cells = []
            for tc in c.iter(f"{_W}tc"):
                inner: list = []
                _walk(tc, inner, names, hidden)
                cells.append(" ".join(t for _, t in inner))
            if any(cells):
                blocks.append(("", " | ".join(cells)))
        else:
            _walk(c, blocks, names, hidden)


def _paragraph(p: ET.Element, blocks: list, names: dict, hidden: set) -> None:
    props = p.find(f"{_W}pPr")
    style = None if props is None else props.find(f"{_W}pStyle")
    sid = None if style is None else style.get(f"{_W}val")
    boxes: list = []  # metin kutusu: paragrafın içinde paragraf

    def text(el: ET.Element) -> str:
        out = ""
        for c in el:
            if c.tag in _SKIP or c.tag == f"{_W}pPr":
                continue
            if c.tag == f"{_W}r":
                rp = c.find(f"{_W}rPr")
                rs = None if rp is None else rp.find(f"{_W}rStyle")
                if _on(rp, "vanish") or (rs is not None and rs.get(f"{_W}val") in hidden):
                    continue
            if c.tag == f"{_W}t":
                out += c.text or ""
            elif c.tag in (f"{_W}tab", f"{_W}br", f"{_W}cr"):
                out += " "
            elif c.tag == f"{_W}p":
                _paragraph(c, boxes, names, hidden)
            else:
                out += text(c)
        return out
    line = "" if sid in hidden else " ".join(text(p).split())
    if line:
        item = props is not None and props.find(f"{_W}numPr") is not None
        blocks.append((names.get(sid, ""), f"- {line}" if item and not names.get(sid, "").startswith("heading") else line))
    blocks.extend(boxes)
