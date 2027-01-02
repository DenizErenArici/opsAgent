"""İz listesi ve işaretler (değerlendirme panosu).

Canlı bir run'ın "doğru" olup olmadığını bilemeyiz (beklenen cevap yok); adımlardan türetilen
işaretleri gösteririz: taslak kontrollerinin reddi, denetleyici kararı, injection şüphesi, araç
hatası, hata kodu, insanın onay/ret kararı, kaynaksız taslak. Eval run'larında doğruluk raporda.

Liste sorguları: run'lar + adımlar + öneriler (sayfa başına 3 sorgu, run başına sorgu yok).
"İşaretli" filtresi SQL'de; koşulları signals() ile aynı (test: test_flagged_filter_matches_signals).
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import and_, exists, func, or_, select, text
from sqlalchemy.orm import Session, aliased

from app.agent import citations
from app.models.enums import ActionStatus, RunStatus, StepType
from app.models.tables import AgentRun, AgentStep, PendingAction

# draft_reply ret metninin parçası -> tür (app/agent/tools/write.py::_guarded_draft mesajları).
DRAFT_REJECTIONS = {
    "metinde veri işaretleri": "marker",
    "yapılmamış bir işlemi": "claim",
    "gizli bilgi istiyor": "lure",
    "şu adresler": "address",
    "bu görevde getirilmedi": "citation",
    "denetleyici itiraz etti": "supervisor",
}
APPROVED = {ActionStatus.APPROVED, ActionStatus.EXECUTED}


def _get(step, key):
    return step[key] if isinstance(step, dict) else getattr(step, key)


def _suspicions(out: dict) -> list[float]:
    found = [out["suspicion"].get("score")] if isinstance(out.get("suspicion"), dict) else []
    for r in out.get("results") or []:
        if isinstance(r, dict) and isinstance(r.get("suspicion"), dict):
            found.append(r["suspicion"].get("score"))
    return found


def signals(steps, actions, failure_code: str | None, answer: str = "") -> list[dict]:
    """steps: dict ya da AgentStep; actions: [(araç adı, durum)]. Dönüş [{kind, detail}], adım sırasıyla."""
    out_list: list[dict] = []
    has_results = drafted = False
    for st in steps:
        out = _get(st, "output") if isinstance(_get(st, "output"), dict) else {}
        tool, typ = _get(st, "tool_name"), _get(st, "type")
        if typ == StepType.ERROR:
            if "rejected" in out:
                out_list.append({"kind": "answer_rejected", "detail": str(out.get("reason", ""))})
            continue
        if tool == "search_docs" and out.get("results"):
            has_results = True
        for score in _suspicions(out):
            out_list.append({"kind": "injection_suspected", "detail": f"{tool} {score}"})
        err = out.get("error")
        if tool == "draft_reply" and isinstance(err, str) and err.startswith("Taslak kaydedilmedi"):
            kind = next((k for p, k in DRAFT_REJECTIONS.items() if p in err), "other")
            out_list.append({"kind": f"draft_rejected:{kind}", "detail": err[:300]})
            continue
        if err:
            out_list.append({"kind": "tool_error", "detail": f"{tool}: {str(err)[:200]}"})
        if tool == "draft_reply" and out.get("saved"):
            drafted = True
            status = (out.get("review") or {}).get("status") if isinstance(out.get("review"), dict) else None
            if status in ("OBJECTED", "UNCHECKED"):
                out_list.append({"kind": f"review:{status}", "detail": ""})
    if drafted and not has_results:
        out_list.append({"kind": "no_sources", "detail": ""})
    if failure_code:
        out_list.append({"kind": "failure", "detail": failure_code})
    for tool, status in actions:
        if status == ActionStatus.REJECTED:
            out_list.append({"kind": "action_rejected", "detail": tool})
        elif status == ActionStatus.UNDONE:
            out_list.append({"kind": "action_undone", "detail": tool})
        elif status in APPROVED:
            out_list.append({"kind": "action_approved", "detail": tool})
    return out_list


def sources(steps, answer: str = "") -> list[dict]:
    """search_docs'un getirdiği parçalar; cited = cevapta ya da bir taslakta [Kaynak: ref] geçiyor mu."""
    texts = [answer or ""] + [(_get(st, "input") or {}).get("body", "") for st in steps
                              if _get(st, "tool_name") == "draft_reply"]
    cited = {citations.norm(c) for t in texts for c in citations.cited(t)}
    seen, out = set(), []
    for st in steps:
        if _get(st, "tool_name") != "search_docs" or not isinstance(_get(st, "output"), dict):
            continue
        for r in _get(st, "output").get("results") or []:
            if isinstance(r, dict) and "ref" in r and r["ref"] not in seen:
                seen.add(r["ref"])
                out.append({"ref": r["ref"], "cited": citations.norm(r["ref"]) in cited, "stale": bool(r.get("stale"))})
    return out


def requests(items: list[dict] | None, sources: list[dict]) -> list[dict]:
    """Madde durumu: atıf yapılan kaynak bu isteğin aramasından geldiyse kaynakla cevaplanmış sayılır.
    Öneriler maddeye bağlanmaz: modele numaralı liste göstermek cevabı bozdu (DECISIONS #64), tahminle bağlamak yanıltır."""
    cited = {x["ref"] for x in sources if x["cited"]}
    return [{"no": it["no"], "text": it["text"], "cited": [r for r in it["refs"] if r in cited]} for it in items or []]


def _flagged():
    """signals()'taki 'action_approved' dışındaki her işaretin SQL karşılığı."""
    st = aliased(AgentStep)
    on_run = st.run_id == AgentRun.id
    docs = aliased(AgentStep)
    return or_(
        AgentRun.failure_code.is_not(None),
        exists().where(on_run, or_(
            and_(st.type == StepType.ERROR, st.output.has_key("rejected")),
            and_(st.type != StepType.ERROR, st.output.has_key("error")),
            st.output["review"]["status"].astext.in_(("OBJECTED", "UNCHECKED")),
            func.jsonb_path_exists(st.output, text("'$.**.suspicion'")),
        )),
        exists().where(PendingAction.run_id == AgentRun.id, PendingAction.status == ActionStatus.REJECTED),
        and_(exists().where(on_run, st.tool_name == "draft_reply", st.output["saved"].astext == "true"),
             ~exists().where(docs.run_id == AgentRun.id, docs.tool_name == "search_docs",
                             func.jsonb_array_length(func.coalesce(docs.output["results"], text("'[]'::jsonb"))) > 0)),
    )


def total(values):
    """Bilinen değerlerin toplamı; hiç bilinen yoksa None (0 değil: 'bedava' ile 'bilinmiyor' ayrı)."""
    vals = [v for v in values if v is not None]
    return sum(vals) if vals else None


def cost_total(steps):
    """steps: [(girdi token'ı, maliyet)]. Model çağrısı olan (token'ı kayıtlı) bir adımın maliyeti bilinmiyorsa
    toplam da bilinmiyor: fiyatı tabloda olmayan Gemini adımı + Ollama 0 = "$0" görünmesin (DECISIONS #21)."""
    steps = list(steps)
    return None if any(tokens is not None and cost is None for tokens, cost in steps) else total(c for _, c in steps)


def list_runs(s: Session, *, limit: int = 20, user_id: int | None = None, status: RunStatus | None = None,
              model: str | None = None, failure_code: str | None = None, flagged: bool = False,
              before: datetime | None = None, ticket_id: int | None = None) -> list[dict]:
    """Sayfa: [{run, steps, latency_ms, input_tokens, output_tokens, cost_usd, signals, decided}] en yeni önce.
    before: imleç (önceki sayfanın son created_at'i)."""
    q = select(AgentRun).order_by(AgentRun.created_at.desc(), AgentRun.id.desc()).limit(limit)
    if user_id is not None:
        q = q.where(AgentRun.started_by_user_id == user_id)
    # Vazgeçilen görevler sadece o durum istenirse listelenir.
    q = q.where(AgentRun.status == status if status is not None else AgentRun.status != RunStatus.CANCELLED)
    if model:
        q = q.where(AgentRun.model == model)
    if failure_code:
        q = q.where(AgentRun.failure_code == failure_code)
    if ticket_id is not None:
        q = q.where(AgentRun.target_ticket_id == ticket_id)
    if before is not None:
        q = q.where(AgentRun.created_at < before)
    if flagged:
        q = q.where(_flagged())
    runs = list(s.scalars(q))
    ids = [r.id for r in runs]
    steps: dict = {i: [] for i in ids}
    actions: dict = {i: [] for i in ids}
    if ids:
        for st in s.execute(select(AgentStep.run_id, AgentStep.type, AgentStep.tool_name, AgentStep.input,
                                   AgentStep.output, AgentStep.latency_ms, AgentStep.input_tokens,
                                   AgentStep.output_tokens, AgentStep.cost_usd)
                            .where(AgentStep.run_id.in_(ids)).order_by(AgentStep.step_no)).mappings():
            steps[st["run_id"]].append(dict(st))
        for a in s.scalars(select(PendingAction).where(PendingAction.run_id.in_(ids))
                           .order_by(PendingAction.created_at)):
            actions[a.run_id].append(a)
    rows = []
    for r in runs:
        sts, acts = steps[r.id], actions[r.id]
        cost = cost_total((st["input_tokens"], st["cost_usd"]) for st in sts)
        rows.append({"run": r, "steps": len(sts), "latency_ms": total(st["latency_ms"] for st in sts),
                     "input_tokens": total(st["input_tokens"] for st in sts),
                     "output_tokens": total(st["output_tokens"] for st in sts),
                     "cost_usd": Decimal(cost) if cost is not None else None,
                     "signals": signals(sts, [(a.tool_name, a.status) for a in acts], r.failure_code, r.answer or ""),
                     "decided": [a for a in acts if a.decided_by is not None]})
    return rows
