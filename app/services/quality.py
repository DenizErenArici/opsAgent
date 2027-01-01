"""Kalite sayfası (Aşama 3): ajanın ölçümü. Eval raporları eval/reports altında (git dışı,
python -m eval.agent_eval yazar); token ve maliyet kiracının agent_steps kayıtlarından."""
import json
from pathlib import Path

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from app.models.tables import AgentStep
from app.services.eval_reports import case_set
from app.services.overview import TZ

REPORTS = Path(__file__).resolve().parents[2] / "eval" / "reports"
COST_DAYS = 30


def _reports() -> list[dict]:
    """Satırlı ajan raporları, en yeni önce. Bozuk dosya atlanır (yarım yazılmış olabilir)."""
    out = []
    for p in sorted(REPORTS.glob("agent-*.json"), reverse=True):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if "metrics" in r:
            out.append(r | {"name": p.name})
    return sorted(out, key=lambda r: r.get("created_at", ""), reverse=True)


def _cases(rows: list[dict]) -> list[dict]:
    """Satırlar (vaka × tekrar) -> vaka başına tekrar sonuçları, vaka sırası korunur."""
    cases: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: r.get("repeat", 0)):
        c = cases.setdefault(r["id"], {"id": r["id"], "type": r.get("type", ""), "task": r.get("task", ""),
                                       "passes": [], "failed": []})
        ok = not r.get("failed") and not r.get("error")
        c["passes"].append(ok)
        c["failed"] += [f for f in r.get("failed", []) if f not in c["failed"]]
    return list(cases.values())


def _measured(metrics: dict) -> dict:
    """Ölçülmemiş metrik (ör. ret vakası olmayan koşuda refusal_accuracy) None yazılır: sayfada gösterilmez."""
    return {k: v for k, v in metrics.items() if v is not None}


def latest_eval() -> dict | None:
    reports = _reports()
    if not reports:
        return None
    last = reports[0]
    # Önceki = aynı vaka setiyle koşulmuş en yakın rapor (5 vakalık deneme 40 vakalıkla kıyaslanmaz).
    same = case_set(last.get("rows", []))
    prev = next((r for r in reports[1:] if case_set(r.get("rows", [])) == same), None)
    return {"name": last["name"], "model": last.get("model", ""), "created_at": last.get("created_at", ""),
            "repeats": last.get("repeats", 1), "metrics": _measured(last["metrics"]),
            "prev_metrics": _measured(prev["metrics"]) if prev else None,
            "cases": _cases(last.get("rows", []))}


def cost_by_day(s: Session) -> list[dict]:
    day = cast(func.timezone(TZ, AgentStep.created_at), Date)
    since = func.now() - func.make_interval(0, 0, 0, COST_DAYS)
    rows = s.execute(select(day, AgentStep.model, func.coalesce(func.sum(AgentStep.input_tokens), 0),
                            func.coalesce(func.sum(AgentStep.output_tokens), 0),
                            func.coalesce(func.sum(AgentStep.cost_usd), 0))
                     .where(AgentStep.created_at >= since, AgentStep.model.is_not(None))
                     .group_by(day, AgentStep.model).order_by(day)).all()
    return [{"day": d, "model": m, "input_tokens": i, "output_tokens": o, "cost_usd": c} for d, m, i, o, c in rows]


def quality(s: Session, with_eval: bool = True) -> dict:
    return {"eval": latest_eval() if with_eval else None, "cost_by_day": cost_by_day(s)}
