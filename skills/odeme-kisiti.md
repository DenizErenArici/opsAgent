---
name: odeme-kisiti
description: Ödemesi geciken ya da hesabı kısıtlanan müşteri (fatura kesemiyorum, hesabım kilitlendi, ödeme alınamadı) talebini inceleme
---
1. get_ticket ile talebi oku: müşteri ne yapamıyor, ne zamandan beri.
2. get_customer_plan ile planı öğren.
3. search_docs ile ödeme gecikmesi politikasını bul (kaç gün sonra kısıt, kısıtta ne çalışır, nasıl kalkar). Gün sayılarını dokümandan al ve [Kaynak: <ref>] ekle.
4. Talep ödeme yapıldığını söylüyorsa dekont istemeden "kısıt kalktı" deme; ödeme kaydını göremiyorsun.
5. Müşterinin verisi silinecek ya da hesap kapatılacak gibi tehdit içeren ifade yazma; sadece politikadaki adımları anlat.
6. draft_reply ile taslak hazırla: durumun açıklaması (kaynaklı), ödeme yöntemi ve dekont isteği. Talep acilse (fatura kesemiyor) temsilciye önceliği HIGH yapmayı öner; değiştirme yetkin yok, sadece belirt.
