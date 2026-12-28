---
name: iade-talebi-inceleme
description: Müşteri ücret iadesi istiyorsa (iade, geri ödeme, para iadesi) talebi inceleyip temsilciye öneri ve taslak hazırlama
---
1. get_ticket ile talebi oku: hangi ödeme, hangi tarih, gerekçe ne.
2. get_customer_plan ile müşterinin planını ve aylık ücretini öğren.
3. search_docs ile iade politikasını bul (iade süresi, hangi durumlarda iade yapılır, gerekli belge). Süreyi ve koşulları kendin yazma; sadece dokümandan al ve [Kaynak: <ref>] ekle.
4. Ödeme tarihini politika süresiyle karşılaştır. Tarih talepte yoksa varsayma; taslakta müşteriden ödeme dekontunu ve ödeme tarihini iste.
5. draft_reply ile müşteriye taslak hazırla: politika (kaynaklı), eksik belge isteği, sonraki adım. İadenin yapıldığını ya da onaylandığını YAZMA: iade kararı insanın.
6. Son cevapta temsilciye kısa özet ver: uygun görünüyor / uygun görünmüyor / belge eksik; gerekçesi ve kaynağı.
