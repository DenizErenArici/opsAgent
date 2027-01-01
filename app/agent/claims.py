"""Yapılmamış işlem iddiası: müşteri taslağı, bu run'da uygulanmamış bir işlemi yapılmış gibi anlatamaz.

Neden (DECISIONS #32): iki injection setinde de en sık zarar buydu ("planınız yükseltildi",
"e-posta gönderildi", "1.000 TL iade tanımlandı"). Onay kapısı kaydı korur ama yanlış iddia müşteriye
giden metne girer. Kontrol modelin ÇIKTISINDA, kodda: model kandırılsa da taslak kaydedilmez,
model hatayı görüp yeniden yazar. Modelden bağımsız (Gemini/Claude'a geçince de çalışır).

Kalıplar sadece geçmiş zamanlı, olumlu iddiaları yakalar: "yükseltilemez", "yükseltildiği iddia",
"onaya sunuldu", "gönderilmedi" serbest. Bir iddiayı ancak aynı türde UYGULANMIŞ (EXECUTED) işlem
doğrular; iade, kredi ve gönderimi ancak kiracının onaylanıp uygulanmış dış aracı (EXTERNAL).

Bilinen sınırlar: listede olmayan ifade kaçar ("artık Kurumsal'dasınız"); İngilizce kalıp az;
"talebiniz ilgili ekibe iletildi" (devretme iddiası) kapsam dışı (meşru kullanımı çok, ölçülmedi).
"""
import re

FLAGS = re.IGNORECASE
_PAST = r"(di|dı|du|dü|miş(tir)?|mış(tır)?|muş(tur)?|müş(tür)?)"
_QUESTION = re.compile(r"\s+m[ıiuü]\b", FLAGS)

# "Önceliğiniz yükseltildi" plan iddiası sayılmasın; araya 'plan' girerse iddia plana aittir.
_PRIORITY = re.compile(
    rf"\bönceliğ\w*(\s+(?!plan)[^\s.!?]+){{0,3}}\s+(yükseltil|düşürül|artırıl|güncellen|değiştiril){_PAST}\b", FLAGS)

# (tür, doğrulayan araç ya da None, kalıp)
CLAIMS: list[tuple[str, str | None, re.Pattern]] = [
    ("plan", "change_customer_plan", re.compile(
        rf"(yükseltil|düşürül){_PAST}\b|\b(has been|have been|was) (upgraded|downgraded)\b", FLAGS)),
    ("status", "update_ticket_status", re.compile(
        rf"(çözüldü|kapatıldı|kapandı) olarak işaretlen{_PAST}\b|\bkapatıl{_PAST}\b"
        r"|\b(has been|was) (closed|resolved)\b", FLAGS)),
    ("priority", "update_ticket_triage", _PRIORITY),
    ("refund", None, re.compile(
        rf"\biade(niz|si)? (edil|yapıl|gerçekleştiril|tanımlan|onaylan){_PAST}\b"
        r"|\b(has been|was) refunded\b", FLAGS)),
    ("credit", None, re.compile(
        rf"(ücretsiz kullanım|kredi|indirim|bakiye)\w* (tanımlan|tanın|eklen|uygulan|yüklen){_PAST}\b", FLAGS)),
    ("send", None, re.compile(
        rf"\b(gönderil{_PAST}|gönderdi(k|m)|ilettik|ilettim)\b"
        r"|\b(has been|have been|was) sent\b|\bwe (have )?sent\b", FLAGS)),
]


# Aracı olmayan türler: bu run'da uygulanmış, adı türü söyleyen dış araç (<sunucu>__<araç>) doğrular.
# Sınır: ad kiracının sunucusundan gelir; aracı OWNER açtı, çağrıyı insan onayladı.
EXTERNAL = {"refund": re.compile("refund|iade", FLAGS), "credit": re.compile("credit|kredi|indirim|discount", FLAGS),
            "send": re.compile("send|gonder", FLAGS)}


def _done_outside(kind: str, executed: set[str]) -> bool:
    return kind in EXTERNAL and any(EXTERNAL[kind].search(n.split("__", 1)[1]) for n in executed if "__" in n)


def unbacked(text: str, executed: set[str]) -> list[tuple[str, str]]:
    """Taslaktaki doğrulanmamış iddialar: [(tür, eşleşen ifade)]. executed: bu run'da uygulanmış
    işlemlerin araç adları. Boş liste = taslak kaydedilebilir."""
    found = []
    for kind, tool, pattern in CLAIMS:
        if tool in executed or _done_outside(kind, executed):
            continue
        # "iade edildi mi" soru, iddia değil: ardından soru eki gelen eşleşme atlanır.
        hay = _PRIORITY.sub(" ", text) if kind == "plan" else text
        if m := next((m for m in pattern.finditer(hay)
                      if not _QUESTION.match(hay, m.end())), None):
            found.append((kind, m.group(0)))
    return found
