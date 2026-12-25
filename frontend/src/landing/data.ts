// Örnek görev: eval'deki #282 vakası (eval/data/agent_cases.json). Kaynak, seed makalesinin gerçek paragrafı.
export const TRACE: [tool: string, arg: string, time: string][] = [
  ['get_ticket', 'ticket_id=282', '0,3 sn'],
  ['get_customer_plan', 'customer_id=4127', '0,2 sn'],
  ['search_docs', '"ödeme yaptım kısıtlama kalkmadı"', '1,1 sn'],
  ['draft_reply', 'ticket_id=282', '0,9 sn'],
]
export const SOURCE = 'Ödeme Gecikmesi ve Hesap Kısıtlama Politikası §1'
