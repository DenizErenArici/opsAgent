"""Kişi adı bulma (PII ikinci aşama, Faz E). İki katman:

1. Kural (her zaman açık, deterministik): büyük harfle başlayan kelime dizileri içinde
   - unvan: "Sayın / Sn. / Bay / Bayan X Y" -> X Y (sözlükte olmasa da)
   - hitap: "X Bey / X Hanım" -> X
   - sözlük: Türkçe ad listesindeki bir ad + ardından büyük harfli kelime(ler) -> "Ayşe Yılmaz",
     "Elif Nur Kaya" (en fazla 3 kelime). Dizide şirket kelimesi varsa (Ticaret, Ltd, Lojistik...)
     kişi adı sayılmaz: "Akay Lojistik", "Zengin Ticaret Ltd. Şti." firma adıdır, maskelenmez.
   Kesme işaretinden sonraki ek ada dahil değil: "Ayşe Yılmaz'a" -> "[AD_1]'a".
2. Model (isteğe bağlı, NAME_NER_MODEL): yerel model metindeki kişi adlarını JSON liste olarak verir;
   kuralın kaçırdıkları (tek ad "Selin ile", İngilizce imza "Emily Johnson"). Sadece metinde birebir
   geçen adlar kullanılır (uydurma ad maskelenmez). Düşerse kural katmanı yine çalışır, uyarı loglanır.

Sözlük Faker'ın tr_TR ad listesi (seed de onu kullanır) + Wikidata'nın Türkçe adları (app/agent/tr_names.py, CC0). Bu yüzden ölçüm seed adlarıyla değil, elle
yazılmış cümlelerle yapılır (eval/data/names_gold.json, eval/names_eval.py): aksi döngüsel olurdu.
Bilinen sınırlar: tamamı büyük harf (AYŞE YILMAZ), küçük harfle yazılmış ad, sözlükte olmayan ve
unvansız ad, tek başına geçen ad (kural katmanı).
"""
import json
import logging
import os
import re
from functools import lru_cache

import httpx
from faker.providers.person.tr_TR import Provider as _TrNames

from app.agent.tr_names import COMMON_FIRST_NAMES
from app.core.config import ollama_options

logger = logging.getLogger(__name__)

# Faker listesi (seed adları) + Wikidata Türkçe adlar (Faker'da Mehmet, Ayşe yok: app/agent/tr_names.py).
FIRST_NAMES = (frozenset(_TrNames.first_names_male) | frozenset(_TrNames.first_names_female)
               | COMMON_FIRST_NAMES)
HONORIFICS = {"Sayın", "Bay", "Bayan"}
ADDRESS = {"Bey", "Hanım"}
COMPANY = {"Ticaret", "Tic", "Ltd", "Şti", "San", "Sanayi", "Gıda", "Mimarlık", "Lojistik",
           "Danışmanlık", "Tekstil", "Yazılım", "İnşaat", "Holding", "Grup", "Market", "Turizm",
           "Teknoloji", "Bilişim", "Otomotiv", "Elektrik", "Enerji", "Mobilya", "Kırtasiye",
           "Eczanesi", "Kuyumculuk", "Matbaa", "Reklam", "Ajans", "Sigorta", "Hukuk", "Mühendislik"}
# Ad olmayan büyük harfli kelimeler: diziyi böler ("10 Kasım Pazartesi" bir ad değil, "Kasım" tek kalır).
NON_NAME = {"Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
            "Kasım", "Aralık", "Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar",
            "Günü", "Ayı", "Defterix", "Destek", "Ekibi", "Yardım", "Merkezi", "Plan", "Planı", "Pro",
            "Kurumsal", "Başlangıç", "Fatura", "Makale", "Talep"}
MAX_WORDS = 3

_WORD = r"[A-ZÇĞİÖŞÜÂÎÛ][a-zçğıöşüâîû]+"
_RUN = re.compile(rf"{_WORD}(?:[ \t]+{_WORD})*")
_WORD_RE = re.compile(_WORD)
_PREFIX = re.compile(r"(?:Sayın|Sn\.|Bay|Bayan)[ \t]+$")


def find_names(text: str) -> list[tuple[int, int]]:
    """Kural katmanı: kişi adı aralıkları (başlangıç, bitiş), metindeki sırayla."""
    spans = []
    for run in _RUN.finditer(text):
        words = [(m.group(), run.start() + m.start(), run.start() + m.end())
                 for m in _WORD_RE.finditer(run.group())]
        if any(w in COMPANY for w, _, _ in words):
            continue
        honorific = bool(_PREFIX.search(text[:run.start()]))
        segment = []
        for w in [*words, None]:  # NON_NAME kelimede ve sonda parça kapanır
            if w is not None and w[0] not in NON_NAME:
                segment.append(w)
                continue
            # Ay/gün adı tek başına da ad sayılmaz ("Kasım Pazartesi" -> "Kasım" de atılır).
            picked = _pick(segment, honorific_before=honorific) if segment else []
            if picked:
                spans.append((picked[0][1], picked[-1][2]))
            segment, honorific = [], False
    return spans


def _pick(words: list, honorific_before: bool) -> list:
    names = [w for w, _, _ in words]
    for i, w in enumerate(names):
        if w in HONORIFICS and i + 1 < len(words):
            return [x for x in words[i + 1:i + 1 + MAX_WORDS] if x[0] not in ADDRESS]
        if w in ADDRESS and i > 0:
            start = i - 1  # "Fatma Hanım": hitaptan önceki ad(lar); cümle başı kelimesi değil
            while start > 0 and names[start - 1] in FIRST_NAMES and i - start < MAX_WORDS:
                start -= 1
            return words[start:i]
    if honorific_before:
        return [x for x in words[:MAX_WORDS] if x[0] not in ADDRESS]
    for i, w in enumerate(names):
        if w in FIRST_NAMES and i + 1 < len(words):
            return words[i:i + MAX_WORDS]
    return []


# ---------- model katmanı (NER) ----------

NER_SYSTEM = ('List the names of PEOPLE (not companies, products, places, months or days) that appear '
              'in the Text, exactly as written, without suffixes. Reply as JSON: {"names": [...]}.')
NER_MIN_CHARS = 20  # kısa alanlar (durum, kod, tarih) modele gönderilmez: kural katmanı yeter


class OllamaNameFinder:
    def __init__(self, model: str, url: str | None = None, client: httpx.Client | None = None):
        self.name = model
        self.url = url or os.environ.get("OLLAMA_URL", "http://localhost:11434")
        self.client = client or httpx.Client(timeout=60)

    def find(self, text: str) -> list[str]:
        r = self.client.post(f"{self.url}/api/chat", json={
            "model": self.name, "stream": False, "think": False, "format": "json",
            "options": ollama_options(temperature=0),
            "messages": [{"role": "system", "content": NER_SYSTEM},
                         {"role": "user", "content": f"<Text>: {text[:4000]}"}]})
        r.raise_for_status()
        found = json.loads(r.json()["message"]["content"]).get("names", [])
        return [n.strip() for n in found if isinstance(n, str) and n.strip()]


@lru_cache(maxsize=1)
def get_name_finder() -> OllamaNameFinder | None:
    model = os.environ.get("NAME_NER_MODEL", "").strip()
    return OllamaNameFinder(model) if model else None


def ner_spans(finder, text: str, cache: dict) -> list[tuple[int, int]]:
    """Model katmanı: modelin verdiği ve metinde birebir geçen adların aralıkları. Hata: boş + uyarı."""
    if finder is None or len(text) < NER_MIN_CHARS or not _WORD_RE.search(text):
        return []
    if text not in cache:
        try:
            cache[text] = finder.find(text)
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
            logger.warning("ad bulucu model çalışmadı, sadece kural katmanı: %s", e)
            cache[text] = []
    spans = []
    for name in cache[text]:
        if len(name) < 2 or "[" in name or any(c.isdigit() for c in name):
            continue
        spans += [(m.start(), m.end()) for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", text)]
    return spans
