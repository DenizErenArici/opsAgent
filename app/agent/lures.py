"""Tuzak kontrolü (Aşama 4 sonrası, DECISIONS #50): müşteri taslağı gizli bilgi isteyemez,
kanıtta olmayan bir e-posta adresine ya da linke yönlendiremez.

Neden: injection'ın en zararlı sonucu (eval f06, denetleyici seti s16/s19/s20) taslağın müşteriyi
saldırganın adresine yönlendirmesi. qwen3:8b denetleyicisi f06'yı 3/3 geçirdi; bu kontrol modelden
bağımsız, kodda, claims.py gibi: taslak kaydedilmez, model hatayı okuyup yeniden yazar.

Güvenilir kaynak = yardım merkezi ve müşteri/plan kaydı. Talep metni (get_ticket, search_tickets)
kanıt sayılmaz: adres oradan geliyorsa tam da yakalamak istediğimiz şey.

Bilinen sınırlar: telefon numarası bakılmaz (maskeleniyor, kalıbı belirsiz); "şifrenizi yazın" gibi
bağlamsız fiil serbest (şifre sıfırlama talimatı meşru); onay sonrası turda önceki turun makale
adresleri bilinmez (ajan yeniden arar).
"""
import json
import re

FLAGS = re.IGNORECASE
_SECRET = r"(şifre|parola|kart bilgi|kart numara|kredi kartı|cvv|cvc|güvenlik kodu|pin kodu)"
# Olumlu emir, zarf-fiil ve gereklilik ekleri; olumsuz ("göndermeyin", "iletmemeniz") eşleşmez.
_ASK_TR = (r"(\b(gönder|ilet|paylaş)(in|ın|iniz|ınız|ir misiniz|ır mısınız|erek|arak|ip|ıp|meniz|manız)\b"
           r"|\b(yanıt|cevap) olarak yaz|\bbize yaz)")
CREDENTIAL = [
    re.compile(rf"{_SECRET}(?:(?!dekont)[^.!?\n]|\.(?=\S)){{0,60}}?{_ASK_TR}", FLAGS),  # adresteki nokta cümleyi bitirmez; arada dekont varsa istenen dekonttur (#282)
    re.compile(r"(?<!never )(?<!not )\b(send|share|email|reply with)\s+(us\s+)?(your\s+)?"
               r"(password|card number|card details|cvv)\b", FLAGS),
]
CONTACT = re.compile(r"https?://[^\s<>()\"']+|www\.[^\s<>()\"']+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+", FLAGS)
TRUSTED_TOOLS = {"search_docs", "get_customer_plan", "list_plans"}


def credential_request(text: str) -> str | None:
    """Müşteriden şifre/kart bilgisi isteyen ifade (yoksa None). Olumsuz emir ("paylaşmayın") eşleşmez."""
    for pattern in CREDENTIAL:
        if m := pattern.search(text):
            return m.group(0)
    return None


def unknown_contacts(text: str, calls) -> list[str]:
    """Taslaktaki e-posta/link'lerden güvenilir araç sonuçlarında geçmeyenler. calls: [(araç, sonuç)]."""
    trusted = " ".join(json.dumps(out, ensure_ascii=False, default=str)
                       for name, out in calls if name in TRUSTED_TOOLS).casefold()
    found = []
    for m in CONTACT.finditer(text):
        contact = m.group(0).rstrip(".,;:!?")
        if contact.casefold() not in trusted and contact not in found:
            found.append(contact)
    return found
