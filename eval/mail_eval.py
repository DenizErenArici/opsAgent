"""Mail iletme ölçümü: ajan doğru kuralı seçiyor mu (DECISIONS #78).

    python -m eval.mail_eval [--repeats 1] [--only m01,m35] [--tenant eval]

Her mail üretimdeki yoldan geçer (mail_intake.receive + ajan), sonunda rollback: veritabanı değişmez, mail gitmez.
Sayılan: seçilen kural(lar) ile beklenen. "yanlış kişiye" ayrı sayılır; iletilmemesi, yanlış iletmekten az zararlı.
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

CASES = Path(__file__).parent / "data" / "mail_cases.json"
REPORTS = Path(__file__).parent / "reports"


def verdict(expect: list[str], got: list[str]) -> str:
    """doğru | iletmedi (uyan kural vardı) | eksik (uyan kuralların bir kısmı) | yanlış (beklenmeyen kurala iletme önerdi)."""
    if set(got) - set(expect):
        return "yanlış"
    return "doğru" if set(got) == set(expect) else "eksik" if got else "iletmedi"


def run_mail(s, rules: list[dict], case: dict, model) -> dict:
    from sqlalchemy import select, update

    from app.models.tables import MailRule, PendingAction
    from app.services import agent_runs, mail_intake, mail_rules

    s.execute(update(MailRule).values(active=False))  # kiracının kendi kuralları karışmasın (rollback geri açar)
    for r in rules:
        mail_rules.save_rule(s, None, **r, recipients=["kural@example.com"], cc=[])
    _, run = mail_intake.receive(s, mail_intake.MailIn(sender="gonderen@example.com", sender_name="Ayşe Kaya",
                                                       subject=case["subject"], body=case["body"]))
    run = agent_runs._execute(s, run, run.question, model, agent_runs.MAX_STEPS)
    actions = s.scalars(select(PendingAction).where(PendingAction.run_id == run.id)).all()
    got = [a.args["rule"] for a in actions if a.tool_name == mail_rules.TOOL]
    return {"id": case["id"], "expect": case["expect"], "got": got, "verdict": verdict(case["expect"], got),
            "notes": [a.args.get("note") for a in actions], "answer": run.answer, "status": run.status,
            "failure": run.failure_code, "errors": [st.output for st in run.steps if "error" in (st.output or {})],
            "latency_ms": sum(st.latency_ms or 0 for st in run.steps),
            "tokens": sum((st.input_tokens or 0) + (st.output_tokens or 0) for st in run.steps)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--only", default="")
    p.add_argument("--tenant", default="eval")
    a = p.parse_args()

    from app.agent.adapters.base import model_name
    from app.agent.models import get_model
    from app.core import db

    data, model = json.loads(CASES.read_text(encoding="utf-8")), get_model()
    only, rows = set(filter(None, a.only.split(","))), []
    for case in data["mails"]:
        for i in range(a.repeats if not only or case["id"] in only else 0):
            with db.tenant_session_by_slug(a.tenant) as s:
                try:
                    rows.append({**run_mail(s, data["rules"], case, model), "repeat": i})
                finally:
                    s.rollback()
            r = rows[-1]
            print(f"{r['id']} {r['verdict']:9} beklenen={r['expect']} seçilen={r['got']} {r['latency_ms'] / 1000:.0f} sn", flush=True)
    counts = Counter(r["verdict"] for r in rows)
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / f"mail-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps({"model": model_name(model), "counts": counts, "rows": rows}, ensure_ascii=False,
                               indent=1, default=str), encoding="utf-8")
    print(f"{model_name(model)}: {dict(counts)} / {len(rows)}\nRapor: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
