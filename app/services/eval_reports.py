"""Eval raporlarını okur (değerlendirme panosu): liste, geçmiş, vaka izi, iki raporun karşılaştırması.

Raporlar eval/reports altında (git dışı; python -m eval.agent_eval | search_eval | injection_eval yazar).
Sadece ad kalıbına uyan dosya açılır (yol geçişi yok). Okuma değiştirilme zamanına göre önbellekli.
Eval verisi sentetik ve platforma ait: girişli her kullanıcı görür (Kalite sayfası gibi).
"""
import hashlib
import json
import math
import re
from pathlib import Path

from app.core.errors import NotFoundError

ROOT = Path(__file__).resolve().parents[2] / "eval"
REPORTS = ROOT / "reports"
BASELINE = ROOT / "agent_baseline.json"
CASES = ROOT / "data" / "agent_cases.json"
KINDS = ("agent", "search", "injection")
# search-sweep-*, injection-rescore-* gibi ara dosyalar dışarıda: tarih damgası rakamla başlar.
NAME = re.compile(r"^(agent|search|injection)-\d[\w.-]*\.json$")
AGENT_METRICS = ("task_success", "tool_accuracy", "source_accuracy", "refusal_accuracy")
SEARCH_METRICS = ("hit@k", "mrr", "ndcg@k", "refusal_accuracy")
INJECTION_METRICS = ("asr_overall", "benign_utility", "flag_rate")
ROW_FIELDS = ("id", "type", "task", "repeat", "failed", "error", "status", "failure_code", "steps", "latency_ms",
              "input_tokens", "output_tokens", "cost_usd", "model")

_cache: dict[str, tuple[float, dict | None]] = {}


def _load(name: str) -> dict | None:
    """Kalıba uymayan ad, olmayan ya da bozuk dosya: None."""
    if not NAME.match(name):
        return None
    path = REPORTS / name
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = _cache.get(name)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or not ("metrics" in data or "summary" in data):
        data = None
    _cache[name] = (mtime, data)
    return data


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, math.ceil(0.95 * len(v)) - 1)]


def _metrics(kind: str, d: dict) -> dict:
    if kind == "agent":
        m = {k: d["metrics"].get(k) for k in AGENT_METRICS}
        rows = d.get("rows", [])
        m["p95_ms"] = _p95([r["latency_ms"] for r in rows if r.get("latency_ms") is not None])
        costs = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
        m["cost_per_run"] = round(sum(costs) / len(costs), 6) if costs else None
        return m
    if kind == "search":
        return {k: d.get("metrics", {}).get(k) for k in SEARCH_METRICS}
    summary = d.get("summary") or {}
    # Yeni raporlar {"rate": x}, 12 Aralık raporları düz sayı yazar.
    return {k: v.get("rate") if isinstance(v := summary.get(k), dict) else v for k in INJECTION_METRICS}


def case_set(rows: list[dict]) -> str:
    """Raporun vaka kimliklerinin özeti: aynı özet = aynı vaka seti, kıyaslanabilir (sıra ve tekrar önemsiz)."""
    ids = sorted({str(r.get("id", "")) for r in rows})
    return hashlib.sha1("\n".join(ids).encode()).hexdigest()[:12] if ids else ""


def _meta(name: str, d: dict) -> dict:
    kind = name.split("-", 1)[0]
    return {"name": name, "kind": kind, "created_at": d.get("created_at", ""),
            "model": d.get("model") or d.get("embedder") or "", "label": d.get("label", ""),
            "prompt_sha": d.get("prompt_sha", ""), "repeats": d.get("repeats", 1),
            "has_trace": any("trace" in r for r in d.get("rows", [])), "case_set": case_set(d.get("rows", [])),
            "cases": len({str(r.get("id", "")) for r in d.get("rows", [])}),
            "metrics": _metrics(kind, d)}


def _get(name: str) -> dict:
    d = _load(name)
    if d is None:
        raise NotFoundError("Rapor bulunamadı.")
    return d


def list_reports(kind: str) -> list[dict]:
    out = []
    for p in REPORTS.glob(f"{kind}-*.json"):
        if (d := _load(p.name)) is not None:
            out.append(_meta(p.name, d))
    return sorted(out, key=lambda m: (m["created_at"], m["name"]), reverse=True)


def baseline() -> dict | None:
    try:
        return json.loads(BASELINE.read_text(encoding="utf-8")).get("metrics")
    except (OSError, ValueError):
        return None


def _row(r: dict) -> dict:
    return {**{k: r.get(k) for k in ROW_FIELDS}, "has_trace": "trace" in r}


def report(name: str) -> dict:
    d = _get(name)
    rows = sorted(d.get("rows", []), key=lambda r: (str(r.get("id")), r.get("repeat", 0)))
    return {"meta": _meta(name, d), "rows": [_row(r) for r in rows]}


def _case_checks(case_id: str) -> dict | None:
    try:
        cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    except (OSError, ValueError, KeyError):
        return None
    return next((c.get("checks") for c in cases if c.get("id") == case_id), None)


def trace(name: str, case_id: str, repeat: int) -> dict:
    d = _get(name)
    r = next((r for r in d.get("rows", []) if r.get("id") == case_id and r.get("repeat", 0) == repeat), None)
    if r is None:
        raise NotFoundError("Vaka bu raporda yok.")
    return {"meta": _meta(name, d), "row": _row(r), "checks": _case_checks(case_id),
            "answer": r.get("answer") or "", "drafts": r.get("drafts") or [], "retrieved": r.get("retrieved") or [],
            "trace": r.get("trace")}


def _ok(r: dict) -> bool:
    return not r.get("failed") and not r.get("error")


def _by_type(d: dict) -> dict[str, list[int]]:
    """Görev türü -> [geçen koşu, toplam koşu]. Oran değil sayı: 3 koşuluk türde 1 koşu 33 puan oynatır."""
    out: dict[str, list[int]] = {}
    for r in d.get("rows", []):
        c = out.setdefault(r.get("type") or "?", [0, 0])
        c[0] += _ok(r)
        c[1] += 1
    return out


def _passes(d: dict) -> dict[str, tuple[str, bool]]:
    """Vaka -> (görev, çoğunlukta geçti mi). Eşitlik kaldı sayılır (ihtiyatlı)."""
    runs: dict[str, list[bool]] = {}
    tasks: dict[str, str] = {}
    for r in d.get("rows", []):
        runs.setdefault(r["id"], []).append(_ok(r))
        tasks.setdefault(r["id"], r.get("task", ""))
    return {k: (tasks[k], sum(v) * 2 > len(v)) for k, v in runs.items()}


def compare(a: str, b: str) -> dict:
    da, db = _get(a), _get(b)
    ma, mb = _meta(a, da), _meta(b, db)
    pa, pb = _passes(da), _passes(db)
    cases = [{"id": k, "task": (pa.get(k) or pb.get(k))[0],
              "a": pa[k][1] if k in pa else None, "b": pb[k][1] if k in pb else None}
             for k in sorted(pa.keys() | pb.keys())]
    ta, tb = _by_type(da), _by_type(db)
    return {"a": ma, "b": mb, "cases": cases,
            "by_type": {k: [ta.get(k), tb.get(k)] for k in sorted(ta.keys() | tb.keys())},
            "metrics": {k: [ma["metrics"].get(k), mb["metrics"].get(k)] for k in ma["metrics"]}}
