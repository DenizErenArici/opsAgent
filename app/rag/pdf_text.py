"""PDF'ten paragraflar. Ayrı süreçte koşar (file_text._pdf): bozuk ya da kötü niyetli PDF ayrıştırıcıyı
dakikalarca döndürebilir, süreç süre dolunca öldürülür. Sadece stdlib + pypdf; uygulama ayarı okumaz.

PDF paragraf bilmez, satır bilir: paragraf sonu tahmin edilir (`paragraphs`). Sayfa başı/sonu tekrarları atılır.
shortcut: taranmış PDF (görüntü) okunmaz, OCR yok; tablolar satır satır düz metne döner.
"""
import io
import json
import re
import sys
from collections import Counter

MAX_PAGES = 200
MAX_OUT = 1_000_000
MAX_STREAM = 10_000_000  # açılmış tek akış (bir sayfanın içeriği); pypdf'in varsayılanı 75 MB
_ITEM = re.compile(r"^([•▪●◦‣·*–-]\s|\d{1,2}[.)]\s)")
_END = (".", "!", "?", ":", ";", "…")


def _key(line: str) -> str:
    return re.sub(r"\d+", "#", line)  # "Sayfa 3 / 12" her sayfada aynı sayılsın


def _without_repeats(pages: list[list[str]]) -> list[list[str]]:
    """Sayfaların çoğunda ilk/son iki satırda tekrar eden metin (üst bilgi, sayfa no) içerik değildir."""
    if len(pages) < 2:
        return pages
    seen = Counter(k for p in pages for k in {_key(x) for x in p[:2] + p[-2:]})
    repeated = {k for k, n in seen.items() if n * 2 > len(pages)}
    return [[x for i, x in enumerate(p) if not (_key(x) in repeated and (i < 2 or i >= len(p) - 2))] for p in pages]


def paragraphs(pages: list[str]) -> list[str]:
    """Paragraf biter: boş satırda, liste maddesi başlarken ya da satır sayfa genişliğine göre kısa kaldıysa."""
    lines = _without_repeats([[x.strip() for x in p.splitlines()] for p in pages])
    flat = [x for p in lines for x in p]
    lengths = sorted(len(x) for x in flat if x)
    if not lengths:
        return []
    full = lengths[min(len(lengths) - 1, int(0.95 * len(lengths)))]  # dolu satır uzunluğu (en uzun uçlar hariç)
    out: list[str] = []
    buf = ""
    for x in flat:
        if not x:
            # Boş satır sayfa sonunda cümle ortasına da düşer: cümle bitmediyse paragraf sürer.
            if buf.endswith(_END):
                out.append(buf)
                buf = ""
            continue
        if not buf and out and x[0].islower() and not out[-1].endswith(_END):
            buf = out.pop()  # kısa satır paragrafı bitirmemiş: iki satırlık başlık, dar tablo hücresi
        if buf and _ITEM.match(x):
            out.append(buf)
            buf = ""
        if buf.endswith("-") and len(buf) > 1 and buf[-2].isalpha() and x[0].islower():
            buf = buf[:-1] + x  # satır sonunda tirelenmiş kelime
        else:
            buf = f"{buf} {x}" if buf else x
        if len(x) < 0.7 * full:
            out.append(buf)
            buf = ""
    return [*out, buf] if buf else out


def main() -> None:
    from pypdf import PdfReader, overwrite_configuration
    from pypdf.errors import PyPdfError
    overwrite_configuration(**{f"{f}_maximum_output_length": MAX_STREAM for f in (
        "zlib", "lzw", "run_length", "ascii85", "brotli", "array_based_stream")})
    try:
        reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
        if reader.is_encrypted:
            result = {"error": "encrypted"}
        elif len(reader.pages) > MAX_PAGES:
            result = {"error": "pages"}
        else:
            paras = paragraphs([p.extract_text() or "" for p in reader.pages])
            result = {"paragraphs": paras} if sum(map(len, paras)) <= MAX_OUT else {"error": "long"}
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, OSError):
        result = {"error": "broken"}
    sys.stdout.write(json.dumps(result))  # ASCII: konsol kodlamasından bağımsız


if __name__ == "__main__":
    main()
