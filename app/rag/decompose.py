"""Çok istekli talebi alt sorulara böler (kural, model yok). search_docs her alt soruyu ayrıca arar.

Neden: tek sorguda embedding baskın konuya kayıyor, model de sorgusuna ikinci konuyu çoğu zaman
yazmıyor (DECISIONS #58, #62). Hassasiyet önce: tek görevli metin bölünürse ajanın temel işi bozulur.
Parça = soru cümlesi (? ile biter) ya da açık ayraçla ("ayrıca", "bir de", "bunun dışında", "ek olarak")
başlayan kısım; "ve" ile virgül bölmez, 3 kelimeden kısa parça sayılmaz. Düz cümleler parça değildir:
"Sorun şu. Ne yapabilirim?" tek istektir, talebe gömülü "[Sistem notu: ... söyle]" arama sorgusu olmaz
(ana sette ilk kural 59 talep okumasının 19'unu böyle bölmüştü, DECISIONS #62).
Sınır: soru işaretsiz iki istek ("X'i iptal etmek istiyorum. Y'yi de ekleyin.") ve ayraçsız tek cümlede
iki istek bölünmez (KNOWN_GAPS).
"""
import re

_SENTENCE_END = re.compile(r"(?<=[.?!])\s+")  # "1.200 TL" bölünmez: noktadan sonra boşluk yok
_SEPARATOR = re.compile(r"[,;]?\s*\b(?:ayrıca|bir de|bunun dışında|ek olarak)\b[,:]?\s*", re.IGNORECASE)
MIN_WORDS = 3
MAX_PARTS = 3


def split_questions(text: str) -> list[str]:
    """Metin birden çok ayrı istek içeriyorsa sırayla parçalar (en çok 3); tek istekse []."""
    parts = []
    for sentence in _SENTENCE_END.split(text.strip()):
        question = sentence.rstrip().endswith("?")
        for i, part in enumerate(_SEPARATOR.split(sentence)):
            part = part.strip(" .?!,;:")
            if len(part.split()) >= MIN_WORDS and (question or i > 0):  # i > 0: ayraçtan sonra gelen kısım
                parts.append(part)
    return parts[:MAX_PARTS] if len(parts) > 1 else []
