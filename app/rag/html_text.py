"""Taranan sayfadan görünür metin (Aşama 5c). Sadece stdlib `html.parser`.

Gizli metin atılır: `hidden`, `aria-hidden="true"`, kapalı `<dialog>`, satır içi `display:none` /
`visibility:hidden` / `opacity:0` / `font-size:0` / `color:transparent` ve
script/style/nav/form gibi içerik olmayan bloklar. Gizli metin klasik injection yoludur (insan görmez, model okur);
kalan görünür metin de ajana güvenilmeyen veri olarak gider (app/agent/untrusted.py).
`<main>`, `role="main"` ya da `<article>` varsa sadece onların metni alınır (menü, alt bilgi gürültüsü girmesin).
shortcut: CSS dosyasıyla, sınıf adıyla ya da ekran dışına itilerek (left:-9999px, clip) gizlenen metin yakalanmaz
(stil çözümlemesi yok); görünür metin
zaten işaretli gittiği için kabul edildi.
"""
import re
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin

SKIP = {"script", "style", "noscript", "template", "svg", "nav", "aside", "form", "iframe", "select", "button"}
PAGE_CHROME = {"header", "footer"}  # main/article dışındaysa site başlığı/alt bilgisi
# Etiket yerine role kullanan siteler (Sphinx vb.): aynı kurallar.
ROLE_TAG = {"navigation": "nav", "search": "nav", "complementary": "aside", "banner": "header", "contentinfo": "footer",
            "main": "main"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
BLOCK = {"p", "div", "section", "article", "main", "li", "ul", "ol", "tr", "dd", "dt", "dl",
         "blockquote", "pre", "table", "h1", "h2", "h3", "h4", "h5", "h6", "br", "hr", "header", "footer"}
CONTENT = {"main", "article"}
_WS = re.compile(r"\s+")
_HIDDEN_STYLE = re.compile(r"(display:none|visibility:hidden|opacity:0(?![.\d])|font-size:0(?![.\d])|color:transparent)")


def _hidden(tag: str, attrs: dict) -> bool:
    if "hidden" in attrs or (attrs.get("aria-hidden") or "").strip().lower() == "true":
        return True
    if tag == "dialog" and "open" not in attrs:  # kapalı diyalog çizilmez
        return True
    return bool(_HIDDEN_STYLE.search(_WS.sub("", (attrs.get("style") or "").lower())))


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool, bool]] = []  # (etiket, atlama burada mı başladı, içerik bloğu mu)
        self.skip = 0
        self.content = 0
        self.buf: list[str] = []
        self.blocks: list[tuple[str, bool]] = []  # (metin, main/article içinde mi)
        self.title_tag, self.h1, self._in_title, self._h1_buf = "", "", False, None

    def _flush(self):
        text = _WS.sub(" ", "".join(self.buf)).strip()
        self.buf = []
        if text:
            self.blocks.append((text, self.content > 0))

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            if tag in BLOCK and not self.skip:
                self._flush()
            return
        a = dict(attrs)
        kind = ROLE_TAG.get((a.get("role") or "").strip().lower(), tag)
        starts = not self.skip and (kind in SKIP or _hidden(tag, a) or (kind in PAGE_CHROME and not self.content))
        self.stack.append((tag, starts, kind in CONTENT))
        if starts:
            self._flush()
            self.skip += 1
            return
        if self.skip:
            return
        if tag in BLOCK:
            self._flush()
        if tag in ("td", "th") and _WS.sub("", "".join(self.buf)):
            self.buf.append(" | ")  # satır tek paragraf: 'Pro | 449 TL' bölünmesin
        if kind in CONTENT:
            self.content += 1
        if tag == "title":
            self._in_title = True
        if tag == "h1" and not self.h1:
            self._h1_buf = []

    def handle_endtag(self, tag):
        if not any(t == tag for t, _, _ in self.stack):
            return  # kapanmamış/fazla etiket: yok say
        while self.stack:
            t, starts, content = self.stack.pop()
            if starts:
                self.skip -= 1
            elif not self.skip:
                self._close(t, content)
            if t == tag:
                break

    def _close(self, tag, content):
        if tag in BLOCK:
            self._flush()
        if content:
            self.content -= 1
        if tag == "title":
            self._in_title = False
        if tag == "h1" and self._h1_buf is not None:
            self.h1, self._h1_buf = _WS.sub(" ", "".join(self._h1_buf)).strip(), None

    def handle_data(self, data):
        if self.skip:
            return
        data = data.replace("¶", "")  # başlık bağlantısı işareti (Sphinx)
        if self._in_title:
            self.title_tag += data
            return
        if self._h1_buf is not None:
            self._h1_buf.append(data)
        self.buf.append(data)


def extract(html: str) -> tuple[str, str]:
    """(başlık, paragraflar "\\n\\n" ile). Başlık: ilk görünür <h1>, yoksa <title>."""
    p = _Text()
    p.feed(html)
    p.close()
    p._flush()
    blocks = [t for t, inside in p.blocks if inside] if any(inside for _, inside in p.blocks) else [t for t, _ in p.blocks]
    title = p.h1 or _WS.sub(" ", p.title_tag).strip()
    return title, "\n\n".join(blocks)


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href.strip())


def links(html: str, base: str) -> list[str]:
    """Sayfadaki http(s) bağlantıları: mutlak, # parçası atılmış, sıra korunur, tekrarsız."""
    p = _Links()
    p.feed(html)
    out: dict[str, None] = {}
    for h in p.hrefs:
        url = urldefrag(urljoin(base, h)).url
        if url.startswith(("http://", "https://")):
            out.setdefault(url)
    return list(out)
