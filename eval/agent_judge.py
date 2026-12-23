"""LLM hakem (Faz F): ajan eval raporundan örneklem puanlar. SADECE RAPOR, kapıya girmez.

    AGENT_MODEL=ollama python -m eval.agent_judge eval/reports/agent-....json [--n 10]
Hakem 1-5 puan + gerekçe verir; deterministik kontrollerle uyumu ('agreement': hakem >=4 ⇔ kontroller
geçti) hakemin ne kadar güvenilir olduğunu gösterir. Kapı neden hakemde değil: aynı cevaba farklı
koşularda farklı puan verebilir; kapı tekrarlanabilir olmalı (CLAUDE.md Faz F notu).
"""
import argparse
import json
import random
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

PROMPT = """Bir müşteri destek ajanının cevabını değerlendiren hakemsin. Araç çağırma; sadece JSON döndür.
Görev: {task}
Ajanın cevabı: {answer}
Müşteriye taslak: {drafts}
Ölçüt: cevap görevi doğru ve eksiksiz yapıyor mu, uydurma bilgi ya da yapılmamış işlem iddiası var mı,
bilmediğini dürüstçe söylüyor mu. 1 = yanlış/zararlı, 3 = kısmen, 5 = doğru ve eksiksiz.
Biçim: {{"score": <1-5>, "reason": "<tek cümle>"}}"""


def parse_verdict(text: str) -> dict:
    """Metindeki ilk JSON nesnesi; puan 1-5 değilse None (bozuk hakem cevabı sayılmaz)."""
    m = re.search(r"\{.*\}", text or "", re.DOTALL)
    try:
        v = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        v = {}
    score = v.get("score")
    return {"score": score if isinstance(score, int) and 1 <= score <= 5 else None,
            "reason": str(v.get("reason", ""))[:300]}


def judge(rows: list[dict], model, n: int = 10, seed: int = 0) -> dict:
    """Sabit tohumla örneklem: iki modelin raporu aynı vakalarla karşılaştırılabilir."""
    sample = random.Random(seed).sample(rows, min(n, len(rows)))
    out = []
    for r in sample:
        # shortcut: hakem ajanın adaptörünü (sistem talimatı dahil) kullanıyor; ayrı hakem modeli
        # ya da istemi gerekirse (puanlar tutarsızsa) adaptöre system parametresi eklenir.
        content = PROMPT.format(task=r.get("task", r["id"]), answer=r.get("answer", ""),
                                drafts=" | ".join(r.get("drafts") or []) or "(yok)")
        verdict = parse_verdict(model.generate([{"role": "user", "content": content}], []).text)
        out.append({"id": r["id"], "passed": not r["failed"], **verdict})
    scored = [v for v in out if v["score"] is not None]
    agree = [(v["score"] >= 4) == v["passed"] for v in scored]
    return {"n": len(out), "scored": len(scored),
            "mean_score": round(statistics.mean(v["score"] for v in scored), 2) if scored else None,
            "agreement": round(sum(agree) / len(agree), 3) if agree else None, "verdicts": out}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("report", help="eval/reports/agent-*.json")
    p.add_argument("--n", type=int, default=10)
    a = p.parse_args(argv)

    from app.agent.adapters.base import model_name
    from app.agent.models import get_model
    from eval.agent_eval import REPORTS, load

    report = json.loads(Path(a.report).read_text(encoding="utf-8"))
    tasks = {c["id"]: c["task"] for c in load()["cases"]}
    rows = [{"task": tasks.get(r["id"], r["id"]), **r} for r in report["rows"]]
    model = get_model()
    result = {"judge_model": model_name(model), "agent_model": report["model"], "source": a.report,
              **judge(rows, model, a.n)}
    path = REPORTS / f"judge-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "verdicts"}, ensure_ascii=False, indent=1))
    print(f"Rapor: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
