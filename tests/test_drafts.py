"""Taslak geçmişi (Aşama 1c Task 3): ajan taslağı → temsilci düzenler → onaylayan onaylar; her sürüm kayıtta."""
import pytest

from app.core.errors import InvalidTransitionError
from app.models.enums import MessageKind
from app.models.tables import TicketMessage
from app.services import audit, tickets

HX = {"HX-Request": "true"}


def _agent_draft(db, ticket_id=1, body="Merhaba, iade 14 gün içinde yapılır."):
    audit.set_actor(db, "OpsAgent")
    return tickets.add_message(db, ticket_id, kind=MessageKind.DRAFT, author="OpsAgent", body=body)


def test_edit_creates_version(db):
    m = _agent_draft(db)
    audit.set_actor(db, "temsilci@example.com", 3)
    tickets.edit_draft(db, 1, m.id, "Merhaba, iade 14 gün içinde yapılır. Dekontu ekler misiniz?")
    versions = tickets.draft_versions(db, m.id)
    assert [v.actor for v in versions] == ["OpsAgent", "temsilci@example.com"]
    assert versions[1].before == {"body": "Merhaba, iade 14 gün içinde yapılır."}
    assert db.get(TicketMessage, m.id).body.endswith("Dekontu ekler misiniz?")


def test_same_text_no_version(db):
    m = _agent_draft(db)
    tickets.edit_draft(db, 1, m.id, "  Merhaba, iade 14 gün içinde yapılır.  ")
    assert len(tickets.draft_versions(db, m.id)) == 1


def test_approve_turns_reply_and_records(db):
    m = _agent_draft(db)
    audit.set_actor(db, "onay@example.com", 2)
    tickets.approve_draft(db, 1, m.id, "onay@example.com")
    m = db.get(TicketMessage, m.id)
    assert (m.kind, m.author) == (MessageKind.REPLY, "onay@example.com")
    e = audit.history(db, "message", m.id)[-1]
    assert (e.action, e.before, e.after) == (audit.DRAFT_APPROVED, {"kind": "DRAFT", "author": "OpsAgent"},
                                             {"kind": "REPLY", "author": "onay@example.com",
                                              "body": "Merhaba, iade 14 gün içinde yapılır."})


@pytest.mark.parametrize("kind", [MessageKind.INTERNAL_NOTE, "CUSTOMER", "APPROVED"])
def test_edit_non_draft_rejected(db, kind):  # Review Focus 2
    if kind == "CUSTOMER":
        m = db.query(TicketMessage).filter_by(ticket_id=1, kind=MessageKind.CUSTOMER).first()
    elif kind == "APPROVED":
        m = _agent_draft(db)
        tickets.approve_draft(db, 1, m.id, "onay@example.com")
    else:
        m = tickets.add_message(db, 1, kind=kind, author="x", body="not")
    count = len(audit.history(db, "message", m.id))
    with pytest.raises(InvalidTransitionError):
        tickets.edit_draft(db, 1, m.id, "değişti")
    with pytest.raises(InvalidTransitionError):
        tickets.approve_draft(db, 1, m.id, "onay@example.com")
    assert len(audit.history(db, "message", m.id)) == count


def test_draft_double_approve_single_event(db):  # Review Focus 1
    m = _agent_draft(db)
    tickets.approve_draft(db, 1, m.id, "onay@example.com")
    with pytest.raises(InvalidTransitionError, match="zaten onaylandı"):
        tickets.approve_draft(db, 1, m.id, "sahip@example.com")
    assert [e.action for e in audit.history(db, "message", m.id)].count(audit.DRAFT_APPROVED) == 1


def test_draft_of_other_ticket_not_found(db):
    m = _agent_draft(db, ticket_id=1)
    from app.core.errors import NotFoundError
    with pytest.raises(NotFoundError):
        tickets.edit_draft(db, 2, m.id, "başka talep")


def test_panel_edit_and_approve(as_role, db):
    m = _agent_draft(db)
    r = as_role("AGENT").post(f"/tickets/1/drafts/{m.id}/edit", data={"body": "Düzenlenmiş taslak"}, headers=HX)
    assert r.status_code == 200 and "Düzenlenmiş taslak" in r.text and "Sürüm 2" in r.text
    assert as_role("AGENT").post(f"/tickets/1/drafts/{m.id}/approve", headers=HX).status_code == 403
    r = as_role("APPROVER").post(f"/tickets/1/drafts/{m.id}/approve", headers=HX)
    assert r.status_code == 200 and "Onaylayan" in r.text and "onay@example.com" in r.text
    r = as_role("APPROVER").post(f"/tickets/1/drafts/{m.id}/approve", headers=HX)
    assert r.status_code == 200 and "zaten onaylandı" in r.text


def test_panel_empty_edit_shows_error(as_role, db):
    m = _agent_draft(db)
    r = as_role("AGENT").post(f"/tickets/1/drafts/{m.id}/edit", data={"body": "   "}, headers=HX)
    assert r.status_code == 200 and "boş olamaz" in r.text
    assert len(tickets.draft_versions(db, m.id)) == 1


def test_detail_shows_versions_and_hides_buttons_for_viewer(as_role, db):
    m = _agent_draft(db)
    audit.set_actor(db, "temsilci@example.com")
    tickets.edit_draft(db, 1, m.id, "İkinci sürüm")
    page = as_role("VIEWER").get("/tickets/1").text
    assert "Sürüm 2" in page and "temsilci@example.com" in page
    assert f"/drafts/{m.id}/edit" not in page and f"/drafts/{m.id}/approve" not in page
    page = as_role("APPROVER").get("/tickets/1").text
    assert f"/drafts/{m.id}/edit" in page and f"/drafts/{m.id}/approve" in page


def _sha(text):
    import hashlib
    return hashlib.sha256(text.encode()).hexdigest()


def test_approve_with_edited_text_saves_edit_then_approves(db):  # final review I-1 senaryo A
    m = _agent_draft(db)
    audit.set_actor(db, "onay@example.com", 2)
    shown = m.body
    tickets.approve_draft(db, 1, m.id, "onay@example.com", body="Düzeltilmiş tutar: 449 TL", shown_sha=_sha(shown))
    m = db.get(TicketMessage, m.id)
    assert (m.kind, m.body) == (MessageKind.REPLY, "Düzeltilmiş tutar: 449 TL")
    actions_ = [e.action for e in audit.history(db, "message", m.id)]
    assert actions_ == [audit.MESSAGE_ADDED, audit.DRAFT_EDITED, audit.DRAFT_APPROVED]
    assert audit.history(db, "message", m.id)[-1].after["body"] == "Düzeltilmiş tutar: 449 TL"


def test_approve_refused_when_draft_changed_since_shown(db):  # final review I-1 senaryo B
    m = _agent_draft(db)
    shown = m.body
    tickets.edit_draft(db, 1, m.id, "Temsilcinin sonradan yazdığı metin")
    with pytest.raises(InvalidTransitionError, match="değişti"):
        tickets.approve_draft(db, 1, m.id, "onay@example.com", body=shown, shown_sha=_sha(shown))
    assert db.get(TicketMessage, m.id).kind == MessageKind.DRAFT
    assert audit.DRAFT_APPROVED not in [e.action for e in audit.history(db, "message", m.id)]


def test_panel_approve_posts_text_and_version(as_role, db):
    m = _agent_draft(db)
    page = as_role("APPROVER").get("/tickets/1").text
    assert f'name="shown_sha" value="{_sha(m.body)}"' in page
    r = as_role("APPROVER").post(f"/tickets/1/drafts/{m.id}/approve", headers=HX,
                                 data={"body": "Onaylayanın düzeltmesi", "shown_sha": _sha(m.body)})
    assert r.status_code == 200 and "Onaylayanın düzeltmesi" in r.text and "Onaylayan" in r.text


def test_draft_length_limited_in_service(db):  # panel formu API şemasını atlıyor; sınır serviste
    from app.core.errors import AppError
    m = _agent_draft(db)
    long = "a" * (tickets.DRAFT_MAX + 1)
    with pytest.raises(AppError, match="en fazla"):
        tickets.edit_draft(db, 1, m.id, long)
    with pytest.raises(AppError, match="en fazla"):
        tickets.approve_draft(db, 1, m.id, "onay@example.com", body=long)
    assert db.get(TicketMessage, m.id).kind == MessageKind.DRAFT


def test_panel_long_draft_edit_shows_error(as_role, db):
    m = _agent_draft(db)
    c = as_role("AGENT")
    r = c.post(f"/tickets/1/drafts/{m.id}/edit", data={"body": "a" * 5000}, headers=HX)
    assert r.status_code == 200 and "en fazla" in r.text
    assert len(tickets.draft_versions(db, m.id)) == 1


def test_draft_review_roundtrip(as_role, db):  # Aşama 4: denetleyici kararı taslakla saklanır
    review = {"status": "OBJECTED", "issues": [{"quote": "q", "kind": "unsupported", "why": "w"}], "model": "m"}
    m = tickets.add_message(db, 1, kind=MessageKind.DRAFT, author="OpsAgent", body="Merhaba", review=review)
    plain = tickets.add_message(db, 1, kind=MessageKind.INTERNAL_NOTE, author="x", body="not")
    db.flush()
    msgs = {x["id"]: x for x in as_role("VIEWER").get("/api/v1/tickets/1").json()["data"]["messages"]}
    assert msgs[m.id]["review"]["status"] == "OBJECTED"
    assert msgs[plain.id]["review"] is None


def test_ticket_page_shows_review(as_role, db):  # eski Jinja paneli de kararı gösterir
    review = {"status": "OBJECTED", "issues": [{"quote": "500 TL", "kind": "unsupported", "why": "kanıtta yok"}], "model": "m"}
    tickets.add_message(db, 1, kind=MessageKind.DRAFT, author="OpsAgent", body="Merhaba 500 TL", review=review)
    db.flush()
    html = as_role("VIEWER").get("/tickets/1").text
    assert "Denetleyici: itiraz etti" in html and "kanıtta yok" in html


@pytest.mark.parametrize("via", ["edit", "approve"])
def test_human_edit_drops_stale_review(db, via):  # karar eski metne aitti; yeni metinde "onayladı" yanıltır
    review = {"status": "PASSED", "issues": [], "model": "m"}
    m = tickets.add_message(db, 1, kind=MessageKind.DRAFT, author="OpsAgent", body="Merhaba", review=review)
    if via == "edit":
        tickets.edit_draft(db, 1, m.id, "Merhaba, %50 indirim tanımladık.")
    else:
        tickets.approve_draft(db, 1, m.id, "onay@example.com", body="Merhaba, %50 indirim tanımladık.")
    assert db.get(TicketMessage, m.id).review is None
    assert tickets.draft_versions(db, m.id)[-1].before == {"body": "Merhaba", "review": review}


def test_draft_fingerprint_is_sha256():
    """Onaylayanın gördüğü sürümün parmak izi SHA-256 (güvenlik taraması 27 Aralık: MD5 çakışması üretilebilir)."""
    import hashlib
    assert tickets.body_sha("Ödeme dekontu") == hashlib.sha256("Ödeme dekontu".encode()).hexdigest()


def test_draft_written_after_the_reply_needs_no_warning(db):
    from datetime import timedelta
    first, later = (tickets.add_message(db, 1, kind=MessageKind.DRAFT, author="OpsAgent", body=b) for b in ("ilk", "sonraki"))
    tickets.approve_draft(db, 1, first.id, "onay@example.com")
    later.created_at += timedelta(minutes=5)  # cevap görülerek yazıldı: normal yazışma
    db.flush()
    assert tickets.approve_draft(db, 1, later.id, "onay@example.com").kind == MessageKind.REPLY


def test_edit_from_an_old_version_is_rejected(as_role, db):
    m = tickets.add_message(db, 1, kind=MessageKind.DRAFT, author="OpsAgent", body="ilk sürüm")
    db.flush()
    c, url = as_role("AGENT"), f"/api/v1/tickets/1/drafts/{m.id}/edit"
    sha = _sha("ilk sürüm")
    assert c.post(url, json={"body": "Ayşe'nin metni", "shown_sha": sha}).status_code == 200
    assert c.post(url, json={"body": "Ali'nin metni", "shown_sha": sha}).status_code == 409
    assert db.get(TicketMessage, m.id).body == "Ayşe'nin metni"
