"""CSV içe/dışa aktarma (Aşama 5a): önizleme, hepsi ya da hiçbiri, formül koruması, gidiş-dönüş; plan kodları kiracıdan."""
import pytest
from sqlalchemy import func, select

from app.agent.tools import build_tools
from app.core.errors import AppError
from app.core.tenancy import set_tenant
from app.models.enums import Role
from app.models.tables import AgentRun, Customer, Plan, Subscription
from app.services import csv_io
from app.services import customers as customers_service

PLAN_HEAD = "code,name,monthly_price,invoice_limit,user_limit,perks\n"
CUST_HEAD = "email,company_name,contact_name,phone,plan_code\n"


def _count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def _csv(text: str, bom=False) -> bytes:
    return ("\ufeff" if bom else "").encode() + text.encode()


def test_plans_created_updated_unchanged(db):
    data = _csv(PLAN_HEAD + "STARTER,Başlangıç,199,50,1,E-posta desteği\n"
                "PRO,Profesyonel,499,,5,Telefon\n" "GOLD,Altın,999,,,Her şey\n")
    r = csv_io.import_plans(db, data, dry_run=False)
    assert (r.created, r.updated, r.unchanged, r.errors) == (1, 1, 1, [])
    pro = db.scalar(select(Plan).where(Plan.code == "PRO"))
    gold = db.scalar(select(Plan).where(Plan.code == "GOLD"))
    assert str(pro.monthly_price) == "499.00" and pro.invoice_limit is None and gold.user_limit is None


def test_dry_run_writes_nothing(db):
    before = _count(db, Plan)
    r = csv_io.import_plans(db, _csv(PLAN_HEAD + "GOLD,Altın,999,,,x\n"), dry_run=True)
    assert r.created == 1 and _count(db, Plan) == before


def test_one_bad_row_writes_nothing(db):
    before = _count(db, Plan)
    r = csv_io.import_plans(db, _csv(PLAN_HEAD + "GOLD,Altın,999,,,x\nSILVER,Gümüş,abc,,,y\n"), dry_run=False)
    assert r.errors and r.errors[0][0] == 3 and "monthly_price" in r.errors[0][1]
    assert _count(db, Plan) == before


def test_bom_and_semicolon(db):
    r = csv_io.import_plans(db, _csv(PLAN_HEAD.replace(",", ";") + "GOLD;Altın;999,50;;;x\n", bom=True),
                            dry_run=False)
    assert r.errors == [] and r.created == 1
    assert str(db.scalar(select(Plan).where(Plan.code == "GOLD")).monthly_price) == "999.50"


def test_missing_column_and_limits(db):
    with pytest.raises(AppError, match="perks"):
        csv_io.import_plans(db, _csv("code,name,monthly_price\nX,Y,1\n"), dry_run=True)
    with pytest.raises(AppError, match="10.000"):
        csv_io.import_plans(db, _csv(PLAN_HEAD + "X,Y,1,,,z\n" * 10_001), dry_run=True)
    with pytest.raises(AppError, match="2 MB"):
        csv_io.import_plans(db, b"x" * (2 * 1024 * 1024 + 1), dry_run=True)
    with pytest.raises(AppError, match="UTF-8"):
        csv_io.import_plans(db, PLAN_HEAD.encode() + "Ç".encode("cp1254"), dry_run=True)


def test_customers_new_update_and_plan_change(db):
    c1 = db.get(Customer, 1)
    _, old_plan = customers_service.get_customer_with_plan(db, 1)
    target = "PRO" if old_plan.code != "PRO" else "STARTER"
    data = _csv(CUST_HEAD + f"{c1.email},{c1.company_name},Yeni Kişi,{c1.phone},{target}\n"
                "yeni@example.com,Yeni Şirket,Ayşe Kaya,,ENTERPRISE\n")
    r = csv_io.import_customers(db, data, dry_run=False, changed_by="sahip@example.com")
    assert (r.created, r.updated, r.errors) == (1, 1, [])
    assert db.get(Customer, 1).contact_name == "Yeni Kişi"
    history = customers_service.plan_history(db, 1)
    assert history[-2].ended_at is not None and history[-1].plan.code == target
    assert history[-1].changed_by == "sahip@example.com"
    new = db.scalar(select(Customer).where(Customer.email == "yeni@example.com"))
    assert new.phone is None and customers_service.get_customer_with_plan(db, new.id)[1].code == "ENTERPRISE"


def test_customer_row_errors(db):
    data = _csv(CUST_HEAD + "a@example.com,A,Ali,,PRO\n" "A@example.com,B,Bora,,PRO\n" "b@example.com,C,Can,,GOLD\n"
                "c@example.com,,Cem,,PRO\n")
    r = csv_io.import_customers(db, data, dry_run=False, changed_by="x")
    msgs = dict(r.errors)
    assert set(msgs) == {3, 4, 5} and "iki kez" in msgs[3] and "GOLD" in msgs[4] and "company_name" in msgs[5]
    assert db.scalar(select(Customer).where(Customer.email == "a@example.com")) is None


def test_export_bom_semicolon_and_formula_guard(db):
    c = db.get(Customer, 1)
    c.company_name = "=1+1"
    db.flush()
    text = "".join(csv_io.export_customers(db))
    assert text.startswith("\ufeffemail;company_name;contact_name;phone;plan_code\r\n")
    assert f"{c.email};'=1+1;" in text
    assert "".join(csv_io.export_plans(db)).count("\r\n") == 4  # başlık + 3 plan


def test_round_trip_changes_nothing(db):
    db.get(Customer, 1).company_name = "=Formül A.Ş."
    db.get(Customer, 2).phone = "+90 532 000 00 00"
    db.flush()
    for imp, exp in ((csv_io.import_plans, csv_io.export_plans), (csv_io.import_customers, csv_io.export_customers)):
        data = "".join(exp(db)).encode()
        kw = {"changed_by": "x"} if imp is csv_io.import_customers else {}
        r = imp(db, data, dry_run=True, **kw)
        assert (r.created, r.updated, r.errors) == (0, 0, []) and r.unchanged > 0


def test_api_preview_import_and_export(client, db):
    files = {"file": ("plans.csv", PLAN_HEAD + "GOLD,Altın,999,,,x\n", "text/csv")}
    r = client.post("/api/v1/import/plans", params={"dry_run": "true"}, files=files).json()["data"]
    assert (r["created"], r["errors"]) == (1, []) and db.scalar(select(Plan).where(Plan.code == "GOLD")) is None
    client.post("/api/v1/import/plans", params={"dry_run": "false"}, files=files)
    assert db.scalar(select(Plan).where(Plan.code == "GOLD")) is not None
    e = client.get("/api/v1/export/customers.csv")
    assert e.status_code == 200 and "attachment" in e.headers["content-disposition"]
    assert e.headers["content-type"].startswith("text/csv")
    assert client.post("/api/v1/import/orders", files=files).status_code == 422


def test_api_bad_file_is_400(client):
    files = {"file": ("x.csv", "a,b\n1,2\n", "text/csv")}
    assert client.post("/api/v1/import/customers", files=files).status_code == 400


def test_approver_forbidden(as_role):
    c = as_role(Role.APPROVER)
    assert c.get("/api/v1/export/plans.csv").status_code == 403
    assert c.post("/api/v1/import/plans", files={"file": ("p.csv", PLAN_HEAD, "text/csv")}).status_code == 403


def test_export_shows_only_own_tenant(client, db):
    set_tenant(db, 2)
    rez_email = db.scalar(select(Customer.email).order_by(Customer.id).offset(3).limit(1))
    set_tenant(db, 1)
    assert db.scalar(select(Customer).where(Customer.email == rez_email)) is None  # Defterix'te yok
    text = client.get("/api/v1/export/customers.csv").text
    assert rez_email not in text and "BASIC" not in client.get("/api/v1/export/plans.csv").text


def test_change_plan_tool_uses_tenant_codes(db):
    run = AgentRun(question="t", model="t")
    db.add(run)
    db.flush()
    out = build_tools(db, run.id)["change_customer_plan"]["fn"](customer_id=1, plan_code="BASIC", reason="Müşteri istedi")
    assert "BASIC" in out["error"] and "STARTER" in out["error"]
    set_tenant(db, 2)
    from seed.rezervix import ID_OFFSET
    run2 = AgentRun(question="t", model="t")
    db.add(run2)
    db.flush()
    _, cur = customers_service.get_customer_with_plan(db, ID_OFFSET + 1)
    code = "PLUS" if cur.code != "PLUS" else "BASIC"
    out = build_tools(db, run2.id)["change_customer_plan"]["fn"](customer_id=ID_OFFSET + 1, plan_code=code,
                                                                   reason="Müşteri istedi")
    assert out.get("status") == "PENDING", out
    set_tenant(db, 1)


def test_new_customer_gets_one_active_subscription(db):
    csv_io.import_customers(db, _csv(CUST_HEAD + "tek@example.com,Tek,Tek Kişi,,PRO\n"), dry_run=False, changed_by="x")
    cid = db.scalar(select(Customer.id).where(Customer.email == "tek@example.com"))
    assert db.scalar(select(func.count()).select_from(Subscription)
                     .where(Subscription.customer_id == cid, Subscription.ended_at.is_(None))) == 1


def _planless(db) -> Customer:
    """Widget'tan gelen tanınmayan kişi: aboneliği olmayan müşteri."""
    c = Customer(company_name="Widget Ltd", contact_name="Ayşe", email="widget@example.com")
    db.add(c)
    db.flush()
    return c


def test_customer_without_plan_round_trips_and_can_get_one(db):
    c = _planless(db)
    data = "".join(csv_io.export_customers(db))
    assert "widget@example.com;Widget Ltd;Ayşe;;\r\n" in data
    r = csv_io.import_customers(db, data.encode(), dry_run=True, changed_by="x")
    assert (r.created, r.updated, r.errors) == (0, 0, [])
    r = csv_io.import_customers(db, _csv(CUST_HEAD + "widget@example.com,Widget Ltd,Ayşe,,PRO\n"), dry_run=False, changed_by="x")
    assert (r.created, r.updated) == (0, 1)
    assert customers_service.get_customer_with_plan(db, c.id)[1].code == "PRO"


def test_empty_plan_is_an_error_when_the_customer_has_one(db):
    data = _csv(CUST_HEAD + f"{db.get(Customer, 1).email},A,Ali,,\nyeni@example.com,B,Bora,,\n")
    r = csv_io.import_customers(db, data, dry_run=True, changed_by="x")
    assert [n for n, m in r.errors if "plan_code" in m] == [2, 3]


@pytest.mark.parametrize(("price", "limit"), [("NaN", ""), ("Infinity", ""), ("-1", ""), ("100000000", ""), ("1e400", ""),
                                              ("1", "²"), ("1", "2147483648"), ("1", "-5")])
def test_odd_numbers_are_row_errors(db, price, limit):
    r = csv_io.import_plans(db, _csv(PLAN_HEAD + f"GOLD,Altın,{price},{limit},,x\n"), dry_run=True)
    assert [n for n, _ in r.errors] == [2]


def test_largest_accepted_numbers_are_saved(db):
    r = csv_io.import_plans(db, _csv(PLAN_HEAD + "GOLD,Altın,99999999.99,2147483647,,x\n"), dry_run=False)
    assert r.errors == [] and r.created == 1


def test_nul_character_is_a_clear_error(db):
    with pytest.raises(AppError, match="geçersiz karakter"):
        csv_io.import_plans(db, _csv(PLAN_HEAD + "GOLD,Al\0tın,1,,,x\n"), dry_run=True)


def test_plan_changes_do_not_query_per_row(db):
    from sqlalchemy import event
    codes = dict(db.execute(select(Customer.email, Plan.code).join(Subscription, Subscription.customer_id == Customer.id)
                            .join(Plan, Plan.id == Subscription.plan_id).where(Subscription.ended_at.is_(None)).limit(20)).all())
    data = _csv(CUST_HEAD + "".join(f"{e},Şirket,Kişi,,{'PRO' if c != 'PRO' else 'STARTER'}\n" for e, c in codes.items()))
    reads = []
    listen = lambda conn, cur, sql, *a: reads.append(sql) if sql.lstrip().startswith("SELECT") else None  # noqa: E731
    event.listen(db.bind, "before_cursor_execute", listen)
    try:
        r = csv_io.import_customers(db, data, dry_run=False, changed_by="x")
    finally:
        event.remove(db.bind, "before_cursor_execute", listen)
    assert r.updated == 20 and len(reads) <= 4


def test_import_runs_outside_the_event_loop():
    """async olsaydı uzun içe aktarma bütün sunucuyu durdururdu."""
    import inspect

    from app.api.v1 import data_io
    assert not inspect.iscoroutinefunction(data_io.import_csv)
