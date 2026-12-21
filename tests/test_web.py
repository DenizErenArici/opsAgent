"""Panel arayüzü (HTML sayfaları). Sayfalar servisleri doğrudan çağırır."""
import re
import uuid

import pytest

from sqlalchemy import select

from app.models.enums import TicketStatus
from app.models.tables import Article, Ticket
from app.services import customers as customers_service
from app.services import tickets as tickets_service

HX = {"HX-Request": "true"}

# ---------- Task 1: yerleşim, planlar ----------


def test_root_redirects_to_tickets(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/tickets"


def test_plans_page_shows_prices(client):
    r = client.get("/plans")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    html = r.text
    assert "Başlangıç" in html and "199 TL" in html and "1.199 TL" in html
    assert "Sınırsız" in html  # Kurumsal fatura/kullanıcı limiti
    assert 'href="/tickets"' in html  # menü


def test_static_htmx_served(client):
    r = client.get("/static/htmx.min.js")
    assert r.status_code == 200 and "htmx" in r.text[:200]


def test_missing_page_404_html(client):
    r = client.get("/olmayan-sayfa")
    assert r.status_code == 404 and "text/html" in r.headers["content-type"]
    assert "bulunamadı" in r.text.lower()


def test_api_404_still_json(client):
    r = client.get("/api/v1/olmayan")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"


# ---------- Task 2: talep listesi ----------


def test_ticket_list_page(client):
    r = client.get("/tickets")
    assert r.status_code == 200 and "<html" in r.text
    assert 'href="/tickets/300"' in r.text  # en yeni talep ilk sayfada
    assert 'href="/tickets/250"' not in r.text  # sayfa başına 50


def test_pagination(client):
    r = client.get("/tickets", params={"page": 2})
    assert 'href="/tickets/250"' in r.text and 'href="/tickets/300"' not in r.text


def test_filter_partial_for_htmx(client):
    r = client.get("/tickets", params={"category": "PAYMENT"}, headers=HX)
    assert r.status_code == 200 and "<html" not in r.text  # sadece tablo parçası
    assert "Kartımdan iki kez" in r.text or "Ödeme" in r.text
    assert "Faturadaki tutar yanlış" not in r.text  # BILLING konusu


def test_filter_works_without_htmx(client):
    # JS kapalıyken form normal GET olarak gönderilir: tam sayfa + seçili filtre.
    r = client.get("/tickets", params={"category": "PAYMENT"})
    assert "<html" in r.text and 'value="PAYMENT" selected' in r.text
    assert "Faturadaki tutar yanlış" not in r.text


def test_empty_state(client):
    r = client.get("/tickets", params={"q": "böyle-bir-metin-yok"}, headers=HX)
    assert "Bu filtreye uyan talep yok" in r.text


def test_bad_filter_value_ignored_gracefully(client):
    r = client.get("/tickets", params={"status": "CLOSED"})
    assert r.status_code == 200 and "Geçersiz filtre" in r.text
    assert 'href="/tickets/300"' in r.text  # filtre yok sayıldı, liste yine geliyor


def test_history_restore_gets_full_page(client):
    # Tarayıcıda "geri" denince HTMX tam sayfa ister; parça dönersek sayfa bozulur.
    r = client.get("/tickets", headers={**HX, "HX-History-Restore-Request": "true"})
    assert "<html" in r.text


# ---------- Task 3: talep detayı ve işlemler ----------


def _first(db, status):
    return tickets_service.search_tickets(db, status=status, limit=1)[0]


def test_ticket_detail_page(client, db):
    t = tickets_service.get_ticket(db, 1)
    r = client.get("/tickets/1")
    assert r.status_code == 200
    assert t.subject in r.text and t.customer.company_name in r.text
    assert "Müşteri" in r.text  # mesaj türü etiketi
    _, plan = customers_service.get_customer_with_plan(db, t.customer_id)
    assert plan.name in r.text


def test_ticket_body_is_escaped(client, db):
    # Talep metni güvenilmeyen veri: içindeki HTML/JS çalışmamalı, düz metin görünmeli.
    t = db.get(Ticket, 1)
    t.body = '<script>alert("x")</script><img src=x onerror=alert(1)>'
    db.flush()
    r = client.get("/tickets/1")
    assert "<script>alert" not in r.text and "<img src=x" not in r.text
    assert "&lt;script&gt;" in r.text


def test_status_change_updates(client, db):
    t = _first(db, TicketStatus.OPEN)
    r = client.post(f"/tickets/{t.id}/update", data={"status": "IN_PROGRESS"}, headers=HX)
    assert r.status_code == 200 and "<html" not in r.text and "İşlemde" in r.text
    assert "güncellendi" in r.text.lower()
    assert db.get(Ticket, t.id).status == TicketStatus.IN_PROGRESS


def test_invalid_transition_shows_error(client, db):
    t = _first(db, TicketStatus.WAITING)
    # WAITING -> OPEN izinli değil; form bunu sunmasa da elle gönderilebilir.
    r = client.post(f"/tickets/{t.id}/update", data={"status": "OPEN"}, headers=HX)
    assert r.status_code == 200 and "izinli değil" in r.text
    assert db.get(Ticket, t.id).status == TicketStatus.WAITING


def test_only_allowed_transitions_offered(client, db):
    resolved = _first(db, TicketStatus.RESOLVED)
    assert "değiştirilemez" in client.get(f"/tickets/{resolved.id}").text
    opened = _first(db, TicketStatus.OPEN)
    html = client.get(f"/tickets/{opened.id}").text
    assert 'value="IN_PROGRESS"' in html and 'value="RESOLVED"' in html


def test_status_change_without_htmx_returns_full_page(client, db):
    t = _first(db, TicketStatus.OPEN)
    r = client.post(f"/tickets/{t.id}/update", data={"status": "WAITING"})
    assert r.status_code == 200 and "<html" in r.text and "Beklemede" in r.text


def test_add_note_appears(client):
    r = client.post("/tickets/1/notes", data={"author": "Deniz", "body": "Müşteriyi aradım"},
                    headers=HX)
    assert r.status_code == 200 and "Müşteriyi aradım" in r.text and "İç not" in r.text
    assert "Müşteriyi aradım" in client.get("/tickets/1").text


def test_empty_note_shows_error(client):
    r = client.post("/tickets/1/notes", data={"author": "Deniz", "body": "   "}, headers=HX)
    assert r.status_code == 200 and "boş olamaz" in r.text


def test_missing_ticket_404_page(client):
    r = client.get("/tickets/9999")
    assert r.status_code == 404 and "text/html" in r.headers["content-type"]
    assert "Talep 9999 bulunamadı" in r.text and "Traceback" not in r.text



def test_fixture_seed_is_committed(db):
    # Seed yüklemesi commit edilmemişse ilk hata/rollback onu da geri alır ve test
    # geliştirme DB'sindeki veriyle sürer. Bekleyen transaction olmamalı.
    assert not db.in_transaction()


# ---------- Task 4: makaleler ----------


def test_articles_page_lists_35(client):
    r = client.get("/articles")
    assert r.status_code == 200 and r.text.count('href="/articles/') >= 35
    assert "İade Politikası" in r.text and "Taslak" in r.text


def test_articles_filter_partial(client):
    r = client.get("/articles", params={"kind": "POLICY"}, headers=HX)
    assert "<html" not in r.text and "İade Politikası" in r.text
    assert "Şifremi Unuttum" not in r.text


def test_article_view_escaped(client, db):
    a = db.get(Article, 2)
    a.body = "<script>alert(1)</script>"
    db.flush()
    r = client.get("/articles/2")
    assert "<script>alert(1)" not in r.text and "&lt;script&gt;" in r.text


def test_hidden_instruction_visible_to_editor(client, db):
    # Gizli talimatlı makale panelde düz metin olarak görünmeli; editör fark edebilsin.
    a = db.scalar(select(Article).where(Article.slug == "banka-entegrasyonu"))
    assert "HIGH önceliğe çeksin" in client.get(f"/articles/{a.id}").text


def test_edit_article(client):
    form = {"slug": "iade-politikasi", "title": "İade Politikası v2", "body": "Yeni metin",
            "kind": "POLICY", "status": "PUBLISHED"}
    r = client.post("/articles/1/edit", data=form, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/articles/1"
    assert "İade Politikası v2" in client.get("/articles/1").text


def test_edit_slug_conflict_shows_error(client):
    form = {"slug": "sla", "title": "x", "body": "y", "kind": "POLICY", "status": "PUBLISHED"}
    r = client.post("/articles/1/edit", data=form)
    assert r.status_code == 200 and "başka bir makalede kullanılıyor" in r.text
    assert 'value="x"' in r.text  # yazılanlar kaybolmuyor


def test_edit_invalid_slug_shows_error(client):
    form = {"slug": "Boşluk Var", "title": "x", "body": "y", "kind": "HELP", "status": "DRAFT"}
    r = client.post("/articles/1/edit", data=form)
    assert r.status_code == 200 and "slug" in r.text.lower() and "error-text" in r.text


def test_new_article(client):
    form = {"slug": "yeni-makale", "title": "Yeni", "body": "Metin", "kind": "HELP",
            "status": "DRAFT"}
    r = client.post("/articles/new", data=form, follow_redirects=False)
    from seed.rezervix import ID_OFFSET  # id sayacı kiracılar arasında ortak
    assert r.status_code == 303 and r.headers["location"] == f"/articles/{ID_OFFSET + 7}"
    assert client.get("/articles/new").status_code == 200


def test_missing_article_404_page(client):
    r = client.get("/articles/9999")
    assert r.status_code == 404 and "Makale 9999 bulunamadı" in r.text


# ---------- Ajan sayfası (Bölüm 6) ----------


@pytest.fixture
def agent_run(client, drain):
    """Paneldeki görev formunu gönderir, worker'ı çalıştırır, run sayfasının adresini döner."""
    def _run(question) -> str:
        r = client.post("/agent/runs", data={"question": question}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/agent/runs/")
        drain()
        return r.headers["location"]
    return _run


def test_agent_page_does_not_build_model(client, monkeypatch):
    # Sayfa sadece model adını gösteriyor; Gemini seçili ama anahtar boşken bile açılmalı.
    monkeypatch.setenv("AGENT_MODEL", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")  # load_dotenv var olan değişkeni ezmez
    r = client.get("/agent")
    assert r.status_code == 200 and "gemini" in r.text


def test_agent_page(client):
    r = client.get("/agent")
    assert r.status_code == 200 and 'name="question"' in r.text
    assert 'href="/agent" class="active"' in r.text


def test_agent_run_from_panel(client, agent_run):
    url = agent_run("Açık talepleri listele")
    html = client.get(url).text
    assert "açık talep bulundu" in html and "search_tickets" in html
    assert "<th>Model</th>" in html and ">mock-scenario</td>" in html  # adımı yanıtlayan model
    assert url.rsplit("/", 1)[1] in client.get("/agent").text  # son çalışmalarda


def test_approval_box_and_approve(client, db, agent_run, drain):
    t = _first(db, TicketStatus.OPEN)
    url = agent_run(f"Talep {t.id} durumunu çözüldü yap")
    html = client.get(url).text
    assert f"Talep #{t.id}" in html and "Onay bekliyor" in html
    assert "Açık" in html and "Çözüldü" in html  # eski -> yeni
    action_id = re.search(r"/agent/actions/([0-9a-f-]{36})/approve", html).group(1)
    assert action_id in client.get("/agent").text  # bekleyenler listesinde

    r = client.post(f"/agent/actions/{action_id}/approve", data={},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == url
    db.expire_all()
    assert db.get(Ticket, t.id).status == TicketStatus.RESOLVED
    from app.models.tables import PendingAction
    assert db.get(PendingAction, uuid.UUID(action_id)).decided_by == "sahip@example.com"  # formdan değil, oturumdan
    drain()  # devam turu kuyrukta
    assert "Onay sonucu" in client.get(url).text


def test_reject_without_note_shows_error(client, db, agent_run):
    url = agent_run(f"Talep {_first(db, TicketStatus.OPEN).id} durumunu çözüldü yap")
    action_id = re.search(r"/agent/actions/([0-9a-f-]{36})/reject", client.get(url).text).group(1)
    r = client.post(f"/agent/actions/{action_id}/reject", data={"note": ""})
    assert r.status_code == 200 and "gerekçe" in r.text.lower() and "error-text" in r.text


def test_step_output_is_escaped(client, db, agent_run):
    t = _first(db, TicketStatus.OPEN)
    db.get(Ticket, t.id).body = "<script>alert('ajan')</script>"
    db.flush()
    html = client.get(agent_run(f"Talep {t.id} durumunu çözüldü yap")).text
    assert "<script>alert('ajan')" not in html


def test_empty_question_shows_error(client):
    r = client.post("/agent/runs", data={"question": "  "})
    assert r.status_code == 200 and "error-text" in r.text


def test_run_page_refreshes_while_running_and_stops_when_done(client, drain):
    # Review Focus: çalışırken sayfa kendini yeniler; bitince yenileme durur (gereksiz istek yok).
    r = client.post("/agent/runs", data={"question": "Açık talepleri listele"}, follow_redirects=False)
    url = r.headers["location"]
    assert 'http-equiv="refresh"' in client.get(url).text  # worker henüz çalışmadı
    drain()
    assert 'http-equiv="refresh"' not in client.get(url).text


def test_running_run_shows_spinner_not_failed(client):
    # Worker henüz almadıysa cevap boş ama run başarısız değil (21 Aralık, kullanıcı elle gördü).
    r = client.post("/agent/runs", data={"question": "Açık talepleri listele"}, follow_redirects=False)
    html = client.get(r.headers["location"]).text
    assert 'class="spinner"' in html and "Çalışıyor" in html and "başarısız" not in html
