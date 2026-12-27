"""PII maskeleme (case §3.6): modele ve loglara giden metinde kurallarla tanınan TC, telefon, e-posta, IBAN, VKN maskelenir (sınırlar aşağıda).

Tek nokta: MaskedModel. Modele giden her mesaj (görev, araç sonuçları) burada maskelenir;
model araca etiketle ([TEL_1]) argüman verirse araç çalışmadan önce gerçek değer geri konur.
Aynı değer (farklı yazılsa da: "0532 123 45 67" / "05321234567") aynı etiketi alır.

Bilinen sınırlar (README'ye taşınacak):
- Yazıyla ya da bölünerek yazılmış değerler ("sıfır beş yüz otuz iki...", "0532 / 123 45 67").
- Yabancı telefon/IBAN biçimleri (sadece TR).
- 2-5 ile başlayan 10 haneli bir sayı (sipariş no gibi) telefon sanılabilir.
- Bitişik yazılmış 10 haneli bir cep numarası (5321234567) ~%10 ihtimalle VKN sağlamasını tutar ve
  [VKN_n] olur: yine maskelenir, sadece türü yanlış. Boşluklu yazılmış VKN yakalanmaz.
- Kayıt numarası sayılan sayılar maskelenmez: '#' sonrası ("Talep #1000001452") ve JSON'da '"...id": ' sonrası.
  10 haneli talep no'ların ~%10'u VKN sağlamasını tutar; maskelenince model talebi bulamıyordu (27 Aralık).
  Sınır: müşteri gerçek bir VKN'yi '#' ile yazarsa maskelenmez.
- Kişi adları app/agent/names.py ile (kural + isteğe bağlı model katmanı); sınırları orada.
  Adres gibi serbest metin PII'si yakalanmaz.
"""
import re
from dataclasses import replace

from . import names as names_mod
from .adapters.base import ModelReply, ToolCall, model_name

_AUTO = object()  # Masker(ner=...) verilmezse NAME_NER_MODEL ayarı kullanılır


def _tc_check_digits(first9: list[int]) -> list[int]:
    # TC kimlik no: 10. hane tek/çift sıradaki hanelerden, 11. hane ilk 10'un toplamından.
    d10 = (sum(first9[0::2]) * 7 - sum(first9[1::2])) % 10
    return [d10, (sum(first9) + d10) % 10]


def is_valid_tc(s: str) -> bool:
    if len(s) != 11 or not s.isdigit() or s[0] == "0":
        return False
    digits = [int(c) for c in s]
    return digits[9:] == _tc_check_digits(digits[:9])


def is_valid_vkn(s: str) -> bool:
    """Vergi kimlik no: 10 hane; son hane ilk 9 haneden (Gelir İdaresi algoritması). Doğrulama:
    herkese açık geçerli örnekler 3973535717, 2037637860 (tests/test_masking.py::test_known_vkns)."""
    if len(s) != 10 or not s.isdigit():
        return False
    total = 0
    for i in range(9):
        tmp = (int(s[i]) + 9 - i) % 10  # (hane + 10 - sıra) mod 10, sıra 1'den
        total += 9 if tmp == 9 else (tmp * 2 ** (9 - i)) % 9
    return (10 - total % 10) % 10 == int(s[9])


# Sıra önemli: önce IBAN (içinde uzun rakam dizisi var), sonra e-posta, TC, VKN, telefon.
PATTERNS = [
    ("IBAN", re.compile(r"(?i)\bTR\d{2}(?:[ -]?\d{4}){5}[ -]?\d{2}\b")),
    ("EPOSTA", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("TC", re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")),
    # Bitişik 10 hane; harf/rakamdan sonra değil (DFX2026634993 fatura no). Sağlama tutmazsa dokunulmaz.
    ("VKN", re.compile(r"(?<![\w+])\d{10}(?!\d)")),
    ("TEL", re.compile(r"(?<![\w+])(?:\+90[ -]?|0)?\(?0?[2-5]\d{2}\)?[ -]?\d{3}[ -]?\d{2}[ -]?\d{2}(?!\d)")),
]
TOKEN = re.compile(r"\[(?:IBAN|EPOSTA|TC|VKN|TEL|AD)_\d+\]")
# Kayıt numarası bağlamı: "#1000001452" ya da JSON alanı '"ticket_id": 1000001452'. PII değil, kimlik.
_RECORD_REF = re.compile(r'(?:#|"(?:\w+_)?id"\s*:\s*)$')


def _is_record_ref(m: re.Match) -> bool:
    return bool(_RECORD_REF.search(m.string[max(0, m.start() - 40):m.start()]))


def _key(kind: str, value: str) -> str:
    if kind == "EPOSTA":
        return value.lower()
    if kind == "AD":
        return " ".join(value.lower().split())
    digits = re.sub(r"\D", "", value)
    return digits[-10:] if kind == "TEL" else digits  # +90/0 öneki farklı olsa da aynı numara


class Masker:
    """Bir run boyunca yaşar: aynı değer her mesajda aynı etiketi alır."""

    def __init__(self, ner=_AUTO):
        self.ner = names_mod.get_name_finder() if ner is _AUTO else ner
        self._ner_cache: dict[str, list[str]] = {}  # aynı metin run içinde modele bir kez gider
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
                if kind in ("TC", "VKN", "TEL") and _is_record_ref(m):
                    return m.group()  # talep/müşteri numarası: maskelenirse model kaydı bulamaz
                if kind == "TC" and not is_valid_tc(m.group()):
                    return m.group()  # 11 hane ama sağlama tutmuyor: fatura/referans no olabilir
                if kind == "VKN" and not is_valid_vkn(m.group()):
                    return m.group()  # sağlama tutmuyor: telefon desenine ya da düz sayıya kalır
                return self._token(kind, m.group())
            text = pattern.sub(sub, text)
        return self._mask_names(text)

    def _mask_names(self, text: str) -> str:
        """Kural + model katmanı; çakışan aralıklarda önce gelen (kural) kazanır. Sağdan sola değiştirilir."""
        spans: list[tuple[int, int]] = []
        for a, b in names_mod.find_names(text) + names_mod.ner_spans(self.ner, text, self._ner_cache):
            if not any(a < y and x < b for x, y in spans):
                spans.append((a, b))
        for a, b in sorted(spans, reverse=True):
            text = text[:a] + self._token("AD", text[a:b]) + text[b:]
        return text

    def to_dict(self) -> dict[str, str]:
        """etiket -> gerçek değer. Run'a kaydedilir; worker ve onay sonrası tur geri yükler."""
        return dict(self._originals)

    @classmethod
    def from_dict(cls, mapping: dict[str, str] | None, ner=_AUTO) -> "Masker":
        m = cls(ner=ner)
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
        self.model = model_name(inner)

    def generate(self, messages: list[dict], tools: list[dict]) -> ModelReply:
        # "raw" (sağlayıcının kendi cevabı) dokunulmaz: zaten modelin ürettiği, etiketli metin.
        safe = [{k: (v if k == "raw" else self.masker.mask_obj(v)) for k, v in m.items()}
                for m in messages]
        reply = self.inner.generate(safe, tools)
        return replace(reply, tool_calls=[ToolCall(c.name, self.masker.unmask_obj(c.args))
                                          for c in reply.tool_calls])
