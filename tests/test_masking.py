"""PII maskeleme (case §3.6, §12.3): TC, telefon, e-posta, IBAN. Değerlerin hepsi uydurma."""
import random
import re

import pytest
from sqlalchemy import select

from app.agent.adapters.base import ModelReply, ToolCall
from app.agent.adapters.mock import MockModel
from app.agent.masking import Masker, is_valid_vkn
from app.models.enums import MessageKind
from app.models.tables import AgentStep, PendingAction, Ticket, TicketMessage
from app.services import agent_runs
from app.services import tickets as tickets_service
from seed.generate import generate
from seed.pii import fake_iban, fake_phone, fake_tc

TC = fake_tc(random.Random(3))


def _leftover_digits(original: str, masked: str) -> list[str]:
    # §12.3: orijinal değerin hiçbir parçası kalmamalı (4+ haneli rakam grupları).
    return [g for g in re.findall(r"\d{4,}", original.replace(" ", "")) if g in masked.replace(" ", "")]


@pytest.mark.parametrize("text, token", [
    (f"TC kimlik numaram {TC}.", "[TC_1]"),
    ("Numaram 0532 123 45 67, arayın.", "[TEL_1]"),
    ("Numaram 05321234567", "[TEL_1]"),
    ("Tel: +90 532 123 45 67", "[TEL_1]"),
    ("Tel: (0532) 123-45-67", "[TEL_1]"),
    ("Sabit: 0212 555 12 34", "[TEL_1]"),
    ("Yazın: ayse.yilmaz.12@example.com lütfen", "[EPOSTA_1]"),
    ("IBAN: TR00 0006 1234 5678 9012 3456 78", "[IBAN_1]"),
    ("IBAN: TR000006123456789012345678", "[IBAN_1]"),
    ("IBAN: tr00-0006-1234-5678-9012-3456-78", "[IBAN_1]"),
])
def test_catches(text, token):
    masked = Masker().mask(text)
    assert token in masked
    assert not _leftover_digits(text, masked)
    assert "@" not in masked


@pytest.mark.parametrize("text", [
    "DFX2026634993 numaralı fatura",      # fatura no: harfle başlıyor
    "Referans 12345678901",               # 11 hane ama TC sağlaması tutmuyor
    "Tutar 1.199 TL, 449 TL",              # para
    "Tarih 2026-11-10 saat 09:00",          # tarih
    "Hata kodu ERR-1003, talep #282",       # kod ve talep no
    "Müşteri 149, 5 kullanıcı, 500 fatura",  # küçük sayılar
])
def test_does_not_catch(text):
    assert Masker().mask(text) == text


def test_same_value_same_token_and_unmask():
    m = Masker()
    text = "0532 123 45 67 ve tekrar 0532 123 45 67, diğeri 0555 111 22 33"
    masked = m.mask(text)
    assert masked == "[TEL_1] ve tekrar [TEL_1], diğeri [TEL_2]"
    assert m.unmask(masked) == text


def test_mask_nested_objects():
    m = Masker()
    obj = {"body": f"TC {TC}", "messages": [{"body": "a@example.com"}], "id": 5}
    assert m.mask_obj(obj) == {"body": "TC [TC_1]", "messages": [{"body": "[EPOSTA_1]"}], "id": 5}


def test_all_seed_pii_values_are_masked():
    # Seed'in taleplere koyduğu her sahte PII değeri yakalanmalı.
    data = generate()
    for tid, values in data.ticket_pii.items():
        body = next(t["body"] for t in data.tickets if t["id"] == tid)
        masked = Masker().mask(body)
        for v in values:
            assert v not in masked and not _leftover_digits(v, masked), (tid, v)


def test_model_and_steps_never_see_pii(db):
    phone, iban = fake_phone(random.Random(9)), fake_iban(random.Random(9))
    t = db.get(Ticket, 1)
    t.body = f"Ödeme sorunu. Tel {phone}, IBAN {iban}, TC {TC}."
    db.flush()
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("get_ticket", {"ticket_id": 1})]),
        ModelReply(text="Müşteriyi [TEL_1] numarasından arayın."),
    ])
    run = agent_runs.start_run(db, f"Talep 1'i incele, müşteri numarası {phone}", model)

    seen = repr(model.calls)
    stored = repr([(s.input, s.output) for s in db.scalars(
        select(AgentStep).where(AgentStep.run_id == run.id))]) + run.question + run.answer
    for value in (phone, iban, TC):
        assert value not in seen and value not in stored
        assert not _leftover_digits(value, seen) and not _leftover_digits(value, stored)
    assert "[TEL_1]" in seen and "[IBAN_1]" in seen and "[TC_1]" in seen


def test_tool_gets_real_value_back(db):
    # Model etiketle taslak yazar; kaydedilen taslakta gerçek numara olur (kullanıcı görür).
    phone = fake_phone(random.Random(4))
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("draft_reply",
                                        {"ticket_id": 1, "body": "Sizi [TEL_1] üzerinden arayacağız."})]),
        ModelReply(text="Taslak hazır."),
    ])
    agent_runs.start_run(db, f"Talep 1 için taslak yaz, numara {phone}", model)
    draft = tickets_service.get_ticket(db, 1).messages[-1]
    assert draft.kind == MessageKind.DRAFT and phone in draft.body


def test_unresolved_token_is_rejected_not_saved(db):
    # Bulgu 2: çözülemeyen etiket ([TEL_9] bu run'da yok) gerçek değer yerine kayda gitmemeli.
    before = len(tickets_service.get_ticket(db, 1).messages)
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("draft_reply",
                                        {"ticket_id": 1, "body": "Sizi [TEL_9] üzerinden arayacağız."})]),
        ModelReply(text="tamam"),
    ])
    run = agent_runs.start_run(db, "Talep 1 için taslak yaz", model)
    assert "etiket" in run.steps[0].output["error"]
    assert len(tickets_service.get_ticket(db, 1).messages) == before


def test_masker_mapping_roundtrip():
    m = Masker()
    m.mask("0532 123 45 67 ve a@example.com")
    m2 = Masker.from_dict(m.to_dict())
    assert m2.mask("05321234567") == "[TEL_1]"  # aynı numara, aynı etiket
    assert m2.mask("0555 111 22 33") == "[TEL_2]"  # yeni numara sıradaki etiket
    assert m2.unmask("[EPOSTA_1]") == "a@example.com"


def test_resume_turn_uses_real_value(db):
    # Bulgu 2'nin kalıcı çözümü: onaydan sonraki turda da [TEL_1] gerçek numaraya çevrilir.
    from app.models.enums import TicketStatus
    from app.services import actions

    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    phone = fake_phone(random.Random(11))
    model = MockModel([
        ModelReply(tool_calls=[ToolCall("update_ticket_status",
                   {"ticket_id": t.id, "status": "WAITING", "reason": "bilgi bekleniyor"})]),
        ModelReply(text="onay bekliyor"),
        ModelReply(tool_calls=[ToolCall("draft_reply",
                   {"ticket_id": t.id, "body": "Sizi [TEL_1] numarasından arayacağız."})]),
        ModelReply(text="tamam"),
    ])
    run = agent_runs.start_run(db, f"Talep {t.id}: müşteri {phone} numarasından aranmak istiyor", model)
    action = next(a for a in db.scalars(select(PendingAction).where(PendingAction.run_id == run.id)))
    actions.approve(db, action.id, "Deniz")
    agent_runs.continue_after_decision(db, run.id, model)
    # Doğrudan sorgu: talebin mesaj listesi oturumda önceden yüklenmiş olabilir (önbellek).
    drafts = db.scalars(select(TicketMessage.body).where(
        TicketMessage.ticket_id == t.id, TicketMessage.kind == MessageKind.DRAFT)).all()
    steps = [(st.tool_name, st.output) for st in db.scalars(
        select(AgentStep).where(AgentStep.run_id == run.id).order_by(AgentStep.step_no))]
    assert drafts, steps
    assert phone in drafts[-1]
    assert phone not in repr(model.calls)  # model yine görmedi


# ---------- VKN (vergi kimlik no, 10 hane, son hane sağlama) ----------

def _random_vkn(rng: random.Random) -> str:
    first9 = "".join(str(rng.randint(0, 9)) for _ in range(9))
    return next(first9 + str(d) for d in range(10) if is_valid_vkn(first9 + str(d)))


def test_known_vkns():
    # Herkese açık örnekler (VKN doğrulama gist'leri) ve bir bozuk son hane.
    assert is_valid_vkn("3973535717") and is_valid_vkn("2037637860")
    assert not is_valid_vkn("3973535718") and not is_valid_vkn("397353571")


def test_random_valid_vkns_are_masked():
    rng = random.Random(7)
    for _ in range(1000):
        v = _random_vkn(rng)
        masked = Masker().mask(f"VKN: {v}")
        assert re.fullmatch(r"VKN: \[(VKN|TEL)_1\]", masked), (v, masked)  # 2-5 ile başlayan TEL de olabilir
        assert v not in masked


def test_invalid_checksum_not_vkn():
    rng = random.Random(11)
    for _ in range(200):
        v = _random_vkn(rng)
        bad = v[:9] + str((int(v[9]) + 1) % 10)
        if bad[0] in "02345":  # telefon desenine düşebilir: o ayrı tür
            continue
        assert Masker().mask(f"no {bad}") == f"no {bad}"


def test_vkn_inside_invoice_number_untouched():
    rng = random.Random(5)
    v = _random_vkn(rng)
    assert Masker().mask(f"DFX{v} numaralı fatura") == f"DFX{v} numaralı fatura"


def test_vkn_round_trip():
    m = Masker()
    masked = m.mask("Firmamızın VKN'si 1973535710 değil 3973535717")
    assert "[VKN_1]" in masked and "3973535717" not in masked
    assert m.unmask(masked) == "Firmamızın VKN'si 1973535710 değil 3973535717"
    assert Masker.from_dict(m.to_dict()).unmask("[VKN_1]") == "3973535717"


def test_record_references_are_not_masked():
    """Kayıt numarası PII değil: 10 haneli talep no VKN sağlamasını tutsa da '#' ya da '"..id":' sonrası
    maskelenmez (27 Aralık: #1000001452 [VKN_1] oldu, ajan taslağı talep #1'e yazdı)."""
    assert is_valid_vkn("1000001452")
    m = Masker()
    assert m.mask("Talep #1000001452 için taslak hazırla.") == "Talep #1000001452 için taslak hazırla."
    raw = '{"id": 1000001452, "ticket_id": 1000001452, "customer_id": 3973535717}'
    assert m.mask(raw) == raw
    assert m.mask("VKN: 1000001452, numara 3973535717") == "VKN: [VKN_1], numara [VKN_2]"
