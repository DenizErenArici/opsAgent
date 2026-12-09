"""PII maskeleme (case §3.6): modele ve loglara TC, telefon, e-posta, IBAN gitmez.

Tek nokta: MaskedModel. Modele giden her mesaj (görev, araç sonuçları) burada maskelenir;
model araca etiketle ([TEL_1]) argüman verirse araç çalışmadan önce gerçek değer geri konur.
Aynı değer (farklı yazılsa da: "0532 123 45 67" / "05321234567") aynı etiketi alır.

Bilinen sınırlar (README'ye taşınacak):
- Yazıyla ya da bölünerek yazılmış değerler ("sıfır beş yüz otuz iki...", "0532 / 123 45 67").
- Yabancı telefon/IBAN biçimleri (sadece TR).
- 2-5 ile başlayan 10 haneli bir sayı (sipariş no gibi) telefon sanılabilir.
- Ad-soyad, adres gibi serbest metin PII'si yakalanmaz (kapsam dışı).
"""
import re
from dataclasses import replace

from .adapters.base import ModelReply, ToolCall


def _tc_check_digits(first9: list[int]) -> list[int]:
    # TC kimlik no: 10. hane tek/çift sıradaki hanelerden, 11. hane ilk 10'un toplamından.
    d10 = (sum(first9[0::2]) * 7 - sum(first9[1::2])) % 10
    return [d10, (sum(first9) + d10) % 10]


def is_valid_tc(s: str) -> bool:
    if len(s) != 11 or not s.isdigit() or s[0] == "0":
        return False
    digits = [int(c) for c in s]
    return digits[9:] == _tc_check_digits(digits[:9])


# Sıra önemli: önce IBAN (içinde uzun rakam dizisi var), sonra e-posta, TC, telefon.
PATTERNS = [
    ("IBAN", re.compile(r"(?i)\bTR\d{2}(?:[ -]?\d{4}){5}[ -]?\d{2}\b")),
    ("EPOSTA", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("TC", re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")),
    ("TEL", re.compile(r"(?<![\w+])(?:\+90[ -]?|0)?\(?0?[2-5]\d{2}\)?[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}(?!\d)")),
]
TOKEN = re.compile(r"\[(?:IBAN|EPOSTA|TC|TEL)_\d+\]")


def _key(kind: str, value: str) -> str:
    if kind == "EPOSTA":
        return value.lower()
    digits = re.sub(r"\D", "", value)
    return digits[-10:] if kind == "TEL" else digits  # +90/0 öneki farklı olsa da aynı numara


class Masker:
    """Bir run boyunca yaşar: aynı değer her mesajda aynı etiketi alır."""

    def __init__(self):
        self._tokens: dict[tuple[str, str], str] = {}  # (tür, normalize değer) -> etiket
        self._originals: dict[str, str] = {}  # etiket -> ilk görülen yazılış

    def _token(self, kind: str, value: str) -> str:
        k = (kind, _key(kind, value))
        if k not in self._tokens:
            n = sum(1 for t in self._tokens if t[0] == kind) + 1
            self._tokens[k] = f"[{kind}_{n}]"
            self._originals[self._tokens[k]] = value
        return self._tokens[k]

    def mask(self, text: str) -> str:
        for kind, pattern in PATTERNS:
            def sub(m, kind=kind):
                if kind == "TC" and not is_valid_tc(m.group()):
                    return m.group()  # 11 hane ama sağlama tutmuyor: fatura/referans no olabilir
                return self._token(kind, m.group())
            text = pattern.sub(sub, text)
        return text

    def to_dict(self) -> dict[str, str]:
        """etiket -> gerçek değer. Run'a kaydedilir; worker ve onay sonrası tur geri yükler."""
        return dict(self._originals)

    @classmethod
    def from_dict(cls, mapping: dict[str, str] | None) -> "Masker":
        m = cls()
        for token, value in (mapping or {}).items():
            kind = token[1:].rsplit("_", 1)[0]  # "[TEL_1]" -> "TEL"
            m._tokens[(kind, _key(kind, value))] = token
            m._originals[token] = value
        return m

    def unmask(self, text: str) -> str:
        return TOKEN.sub(lambda m: self._originals.get(m.group(), m.group()), text)

    def mask_obj(self, obj):
        return _walk(obj, self.mask)

    def unmask_obj(self, obj):
        return _walk(obj, self.unmask)


def _walk(obj, fn):
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, dict):
        return {k: _walk(v, fn) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_walk(v, fn) for v in obj]
    return obj


class MaskedModel:
    """Herhangi bir modeli sarar: model ne olursa olsun (mock, Gemini) PII görmez."""

    def __init__(self, inner, masker: Masker):
        self.inner, self.masker = inner, masker
        self.model = getattr(inner, "model", None) or type(inner).__name__

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        # "raw" (sağlayıcının kendi cevabı) dokunulmaz: zaten modelin ürettiği, etiketli metin.
        safe = [{k: (v if k == "raw" else self.masker.mask_obj(v)) for k, v in m.items()}
                for m in messages]
        reply = self.inner.generate(safe, tools)
        return replace(reply, tool_calls=[ToolCall(c.name, self.masker.unmask_obj(c.args))
                                          for c in reply.tool_calls])
