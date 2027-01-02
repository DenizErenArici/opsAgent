"""Genel bakış (Aşama 3): panelin ana ekranı. Sayılar dev DB'deki veriye göre değişir; testler farkı ölçer."""
from app.models.enums import MessageKind, Role, TicketStatus
from app.models.tables import AgentRun
from app.services import actions
from app.services import tickets as tickets_service


def _overview(c, range_="30"):
    r = c.get("/api/v1/overview", params={"range": range_})
    assert r.status_code == 200
    return r.json()["data"]


def _seed_queue(db):
    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    draft = tickets_service.add_message(db, t.id, kind=MessageKind.DRAFT, author="OpsAgent", body="Dekontu iletir misiniz?")
    run = AgentRun(question="Talep kapat", model="test")
    db.add(run)
    db.flush()
    action = actions.propose(db, run.id, "update_ticket_status", {"ticket_id": t.id, "status": "RESOLVED"}, "çözüldü")
    return t, draft, run, action


def test_queue_counts_drafts_and_pending_actions(as_role, db):
    c = as_role(Role.VIEWER)
    before = _overview(c)
    t, draft, run, action = _seed_queue(db)
    after = _overview(c)
    assert after["pending_approvals"] == before["pending_approvals"] + 2
    items = {(i["kind"], i["id"]): i for i in after["queue"]}
    d = items[("draft", str(draft.id))]
    assert d["ticket_id"] == t.id and d["title"] == t.subject
    a = items[("action", str(action.id))]
    assert a["ticket_id"] == t.id and a["run_id"] == str(run.id)
    assert "RESOLVED" in a["detail"] or "Çözüldü" in a["detail"]
    assert d["channel"] == a["channel"] == t.channel  # kuyrukta talebin geldiği kanal (ikonla gösterilir)
    # İş kuyruğu: yüksek öncelikli önce, aynı öncelikte en eski önce (bekleme süresi uzayan yukarıda).
    order = [({"HIGH": 0, "LOW": 2}.get(i["priority"], 1), i["created_at"]) for i in after["queue"]]
    assert order == sorted(order)


def test_decided_action_leaves_queue_and_counts_wait(as_role, db):
    c = as_role(Role.VIEWER)
    _, _, _, action = _seed_queue(db)
    actions.approve(db, action.id, "onay@example.com")
    data = _overview(c)
    assert ("action", str(action.id)) not in {(i["kind"], i["id"]) for i in data["queue"]}
    assert data["approval_wait_minutes"] is not None and data["approval_wait_minutes"] >= 0


def test_runs_by_day_has_14_days_and_counts_today(as_role, db):
    c = as_role(Role.VIEWER)
    before = _overview(c)
    db.add(AgentRun(question="x", model="test", status="DONE"))
    db.add(AgentRun(question="y", model="test", status="FAILED"))
    db.flush()
    after = _overview(c)
    assert len(after["runs_by_day"]) == 14
    days = [d["day"] for d in after["runs_by_day"]]
    assert days == sorted(days)
    b, a = before["runs_by_day"][-1], after["runs_by_day"][-1]
    assert (a["done"] - b["done"], a["failed"] - b["failed"]) == (1, 1)
    assert after["runs"] == before["runs"] + 2



def test_heat_is_weekday_by_hour_within_range(as_role, db):
    """Isı haritası seçilen aralıktaki talepleri haftanın günü (Pzt=0) × yerel saate toplar."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from app.models.tables import Ticket
    c = as_role(Role.VIEWER)
    t = tickets_service.search_tickets(db, status=TicketStatus.OPEN, limit=1)[0]
    ist = ZoneInfo("Europe/Istanbul")
    at = (datetime.now(ist) - timedelta(days=3)).replace(hour=10, minute=30)
    old = at - timedelta(days=40)
    before = {r: _overview(c, r)["heat"] for r in ("30", "all")}
    for when in (at, old):
        db.add(Ticket(customer_id=t.customer_id, subject="ısı", body="x", category=t.category,
                      priority=t.priority, status=TicketStatus.OPEN, created_at=when))
    db.flush()
    after = {r: _overview(c, r)["heat"] for r in ("30", "all")}
    assert len(after["30"]) == 7 and all(len(row) == 24 for row in after["30"])
    wd = at.weekday()
    assert after["30"][wd][10] - before["30"][wd][10] == 1  # 40 gün önceki 30 günlük aralığa girmez
    assert after["all"][old.weekday()][10] - before["all"][old.weekday()][10] >= 1
    assert sum(map(sum, after["all"])) - sum(map(sum, before["all"])) == 2


def test_topics_count_range_previous_period_and_open(as_role, db):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import select

    from app.models.tables import Customer, Ticket
    c = as_role(Role.VIEWER)
    find = lambda r: next((t for t in _overview(c, r)["topics"] if t["category"] == "OTHER"),  # noqa: E731
                          {"count": 0, "open": 0, "prev": 0})
    before, before_all = find("7"), find("all")
    cust = db.scalar(select(Customer.id).limit(1))
    now = datetime.now(timezone.utc)
    for age, status in ((1, "OPEN"), (2, "RESOLVED"), (10, "OPEN")):  # ikisi bu hafta, biri önceki hafta
        db.add(Ticket(customer_id=cust, subject="s", body="b", category="OTHER", priority="LOW", status=status,
                      created_at=now - timedelta(days=age)))
    db.flush()
    after = find("7")
    assert (after["count"] - before["count"], after["open"] - before["open"], after["prev"] - before["prev"]) == (2, 1, 1)
    assert find("all")["count"] == before_all["count"] + 3 and find("all")["prev"] is None
    counts = [t["count"] for t in _overview(c, "all")["topics"]]
    assert counts == sorted(counts, reverse=True)


def test_channel_and_category_filter_every_card(as_role, db):
    from app.models.tables import AgentStep, PendingAction, Ticket
    c = as_role(Role.VIEWER)

    def get(**params):
        r = c.get("/api/v1/overview", params={"range": "7", **params})
        assert r.status_code == 200
        return r.json()["data"]
    mail, other = {"channel": "MAIL", "category": "ACCOUNT"}, {"channel": "MAIL", "category": "BILLING"}
    before, before_other = get(**mail), get(**other)
    cust = tickets_service.search_tickets(db, limit=1)[0].customer_id
    t = Ticket(customer_id=cust, subject="s", body="b", category="ACCOUNT", priority="LOW", channel="MAIL")
    db.add(t)
    db.flush()
    tickets_service.add_message(db, t.id, kind=MessageKind.DRAFT, author="OpsAgent", body="x")
    linked = AgentRun(question="bağlı", model="test", target_ticket_id=t.id)
    free = AgentRun(question="bağsız", model="test")
    db.add_all([linked, free])
    db.flush()
    db.add(AgentStep(run_id=linked.id, step_no=1, type="TOOL_CALL", tool_name="get_ticket", input={}, output={}))
    db.add(AgentStep(run_id=free.id, step_no=1, type="TOOL_CALL", tool_name="get_ticket", input={}, output={}))
    args = {"ticket_id": t.id, "status": "RESOLVED"}
    db.add(PendingAction(run_id=free.id, tool_name="update_ticket_status", args=args, reason="r"))
    db.add(PendingAction(run_id=free.id, tool_name="dis__arac", args={"ticket_id": "abc"}, reason="r"))  # sayı değil
    db.flush()
    after = get(**mail)
    grew = lambda f: f(after) - f(before)  # noqa: E731
    calls = lambda d: sum(x["calls"] for x in d["tools"])  # noqa: E731
    assert grew(lambda d: d["open_tickets"]) == grew(lambda d: sum(map(sum, d["heat"]))) == 1
    assert [x["category"] for x in after["topics"]] == ["ACCOUNT"]
    assert grew(lambda d: d["runs"]) == grew(lambda d: d["funnel"]["runs"]) == grew(calls) == 1  # bağsız görev sayılmaz
    assert grew(lambda d: d["pending_approvals"]) == grew(lambda d: len(d["queue"])) == 2  # taslak + talebe öneri
    keep = ("open_tickets", "runs", "pending_approvals", "topics", "heat", "tools", "funnel", "waits", "articles")
    after_other = get(**other)
    assert {k: after_other[k] for k in keep} == {k: before_other[k] for k in keep}  # başka kategori etkilenmez
    assert c.get("/api/v1/overview", params={"channel": "FAX"}).status_code == 422


def test_range_counts_runs_and_previous_period(as_role, db):
    """Görev sayısı aralığa göre; 'önceki' aynı uzunluktaki bir önceki dönem; 'all'da önceki yok."""
    from datetime import datetime, timedelta, timezone
    c = as_role(Role.VIEWER)
    before = {r: _overview(c, r) for r in ("7", "30", "all")}
    db.add(AgentRun(question="eski", model="test", status="DONE",
                    created_at=datetime.now(timezone.utc) - timedelta(days=10)))
    db.flush()
    after = {r: _overview(c, r) for r in ("7", "30", "all")}
    assert after["7"]["runs"] == before["7"]["runs"]
    assert after["7"]["runs_prev"] == before["7"]["runs_prev"] + 1  # 10 gün önce = önceki 7 gün
    assert after["30"]["runs"] == before["30"]["runs"] + 1
    assert after["all"]["runs"] == before["all"]["runs"] + 1 and after["all"]["runs_prev"] is None
    assert after["30"]["range_days"] == 30 and after["all"]["range_days"] is None


def test_unknown_range_is_rejected(as_role):
    r = as_role(Role.VIEWER).get("/api/v1/overview", params={"range": "365"})
    assert r.status_code == 422


def test_funnel_tools_and_waits(as_role, db):
    from app.models.tables import AgentStep
    c = as_role(Role.VIEWER)
    before = _overview(c)
    _, _, run, action = _seed_queue(db)
    actions.approve(db, action.id, "onay@example.com")
    for no, (typ, ms) in enumerate([("TOOL_CALL", 100), ("TOOL_CALL", 300), ("ERROR", 50)], 1):
        db.add(AgentStep(run_id=run.id, step_no=no, type=typ, tool_name="test_araci", latency_ms=ms))
    db.flush()
    after = _overview(c)
    fb, fa = before["funnel"], after["funnel"]
    assert fa["runs"] == fb["runs"] + 1
    assert (fa["proposed"] - fb["proposed"], fa["approved"] - fb["approved"]) == (1, 1)
    assert fa["executed"] + fa["failed"] == fb["executed"] + fb["failed"] + 1
    tool = next(t for t in after["tools"] if t["name"] == "test_araci")
    assert (tool["calls"], tool["median_ms"], tool["errors"]) == (2, 200, 1)
    assert len(after["waits"]) == len(before["waits"]) + 1


def test_articles_counted_by_runs_that_retrieved_and_cited_them(as_role, db):
    from sqlalchemy import select

    from app.models.tables import AgentStep, Article
    from app.services import overview as overview_service
    a, b = db.scalars(select(Article).order_by(Article.id).limit(2)).all()
    use = lambda: {x["id"]: x for x in overview_service.article_usage(db, None, limit=1000)}
    before = use()
    run = AgentRun(question="İade ne kadar sürer?", model="test", answer=f"14 gün [Kaynak:  {a.title}  §1].")
    db.add(run)
    db.flush()
    # Aynı makalenin iki parçası tek run'da: bir kez sayılır. Uydurma başlık listeye girmez.
    out = {"results": [{"ref": f"{a.title} §1"}, {"ref": f"{a.title} §2"}, {"ref": f"{b.title} §0"}, {"ref": "Yok §1"}]}
    db.add(AgentStep(run_id=run.id, step_no=1, type="TOOL_CALL", tool_name="search_docs", input={}, output=out))
    db.flush()
    after = use()
    delta = lambda i, k: after[i][k] - before.get(i, {}).get(k, 0)
    assert (delta(a.id, "retrieved"), delta(a.id, "cited")) == (1, 1)
    assert (delta(b.id, "retrieved"), delta(b.id, "cited")) == (1, 0)
    assert after[a.id]["title"] == a.title
    assert "articles" in _overview(as_role(Role.VIEWER))


def test_getting_started_only_for_empty_tenant(as_role, db, as_owner):
    """Yeni kayıt olan şirkette talep ve makale yok: panel 'İlk adımlar' kutusunu gösterir."""
    from sqlalchemy import text

    from app.core.tenancy import set_tenant
    from app.services.overview import overview
    assert as_role(Role.VIEWER).get("/api/v1/overview").json()["data"]["getting_started"] is False
    with as_owner() as s:
        tid = s.scalar(text("INSERT INTO tenants (slug, name, description, kind) "
                            "VALUES ('bos-sirket', 'Boş', '', 'SIGNUP') RETURNING id"))
    set_tenant(db, tid)
    assert overview(db)["getting_started"] is True
