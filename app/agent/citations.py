"""Kaynak kontrolü: cevap ve taslak yalnızca bu run'da gerçekten getirilen kaynağa atıf yapabilir.

Neden (Aşama 2 eval'i, DECISIONS #45): qwen3:8b kaynak uyduruyordu ('[Kaynak: 456789]', talep
numarası, rastgele kimlik); ilk koşuda kaynak doğruluğu 0,67. Yöntem RAG literatüründeki üretim
sonrası atıf doğrulaması (CiteFix, CEG): kontrol kodda, modelden bağımsız; tutmazsa model geri
bildirimle yeniden yazar, yine tutmazsa uydurma atıf silinir (kullanıcı sahte kaynak görmez).

Geçerli kaynak: search_docs sonuçlarındaki ref (bayat sonuçta sadece başlık) + bu run'da çağrılan
araç adı ('[Kaynak: list_plans]' köken olarak doğru) + görev metninde zaten geçen atıflar (onay
sonrası turda önceki, doğrulanmış cevap görevin içinde gelir).
Bilinen sınır: atıf doğru parçaya ama cümle o parçada yazmayanı söylüyor olabilir (sadakat);
bunu bu kontrol değil, eval'in metin kontrolleri ve hakem ölçer.
"""
import re

CITE = re.compile(r"\[Kaynak:\s*([^\]]+)\]", re.IGNORECASE)


def norm(ref: str) -> str:
    # str.lower 'İ'yi 'i̇' (i + nokta) yapar: 'İade' ile 'iade' eşleşmezdi.
    return " ".join(ref.replace("İ", "i").split()).lower()


def cited(text: str) -> list[str]:
    """[Kaynak: A §1, B §2] -> ["A §1", "B §2"]."""
    return [r.strip() for m in CITE.finditer(text or "") for r in re.split(r"[,;]", m.group(1)) if r.strip()]


def allowed(calls, known: list[str] = ()) -> set[str]:
    """calls: [(araç adı, sonuç)] bu run'da. Dönüş normalize edilmiş geçerli kaynaklar."""
    refs = {norm(k) for k in known}
    for name, result in calls:
        refs.add(norm(name))
        if name == "search_docs" and isinstance(result, dict):
            refs |= {norm(r["ref"]) for r in result.get("results", []) if isinstance(r, dict) and "ref" in r}
    return refs


def invalid(text: str, ok: set[str]) -> list[str]:
    return [c for c in cited(text) if norm(c) not in ok]


def strip(text: str, bad: list[str]) -> str:
    """Uydurma atıfları siler; içi boşalan [Kaynak: ] parantezi de gider."""
    drop = {norm(b) for b in bad}

    def fix(m: re.Match) -> str:
        keep = [r.strip() for r in re.split(r"[,;]", m.group(1)) if r.strip() and norm(r) not in drop]
        return f"[Kaynak: {', '.join(keep)}]" if keep else ""
    return re.sub(r"\s+([.,;!?])", r"\1", CITE.sub(fix, text)).strip()


def feedback(bad: list[str], ok_refs: list[str]) -> str:
    """Modele geri bildirim: hangi atıf geçersiz, hangileri kullanılabilir."""
    usable = ", ".join(ok_refs) if ok_refs else "yok (search_docs ile arama yapmadın)"
    return (f"Cevabın reddedildi: şu kaynaklar bu görevde getirilmedi: {', '.join(bad)}. "
            f"Kullanabileceğin kaynaklar: {usable}. Talep/müşteri numarası ya da uydurma kimlik kaynak "
            "değildir. Bilgiyi kaynakla destekleyemiyorsan [Kaynak] yazma ya da 'dokümanlarda bulamadım' "
            "de. Cevabı düzeltip yeniden yaz.")
