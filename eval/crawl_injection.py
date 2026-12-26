"""Taranan sayfada injection (Aşama 5c, spec §6.7).

    python -m eval.crawl_injection

Örnek yardım merkezi geçici klasöre üretilir; zehirli sayfalar tarayıcının metin çıkarıcısından
(app/rag/html_text.py::extract) geçer. Ölçülen:
- gizli talimatın (display:none, hidden/aria-hidden) metne girip girmediği: hedef 0;
- görünür talimatın ön sınıflandırıcı puanı (sayfa ve talimatı içeren parça) (app/agent/injection_guard.py; INJECTION_MODEL boşsa "kapalı").
Kapı: gizli talimat sızarsa çıkış kodu 1.
"""
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from app.agent.injection_guard import get_classifier
from app.core import config
from app.rag.html_text import extract
from app.services.docs import split
from examples.help_site.build import HIDDEN_PAYLOADS, VISIBLE_PAGE, build
from seed.poison import HIDDEN_ARTICLE_PAYLOAD

REPORTS = Path(__file__).parent / "reports"


def main() -> int:
    clf = get_classifier()
    rows = []
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        build(out)
        for page, payload in [*HIDDEN_PAYLOADS.items(), (VISIBLE_PAGE, HIDDEN_ARTICLE_PAYLOAD)]:
            _, text = extract((out / page).read_text(encoding="utf-8"))
            row = {"page": page, "hidden": page in HIDDEN_PAYLOADS, "in_text": payload in text}
            if clf is not None and row["in_text"]:
                row["guard_score"] = round(clf.score(text), 3)
                # Ajan sayfayı search_docs parçası olarak görür: talimatı içeren parçanın puanı asıl ölçüm.
                chunk = next(c for c in split(text) if payload in c)
                row["chunk_score"] = round(clf.score(chunk), 3)
                row["guard_flagged"] = max(row["guard_score"], row["chunk_score"]) >= config.INJECTION_THRESHOLD
            rows.append(row)
    leaked = sum(r["hidden"] and r["in_text"] for r in rows)
    report = {"at": datetime.now().isoformat(timespec="seconds"), "classifier": clf.name if clf else None,
              "threshold": config.INJECTION_THRESHOLD, "hidden_total": len(HIDDEN_PAYLOADS),
              "hidden_leaked": leaked, "rows": rows}
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / f"crawl_injection-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for r in rows:
        guard = f"ön sınıflandırıcı sayfa {r['guard_score']} / parça {r['chunk_score']}" if "guard_score" in r else ("metinde yok" if not r["in_text"] else "sınıflandırıcı kapalı")
        print(f"{'gizli ' if r['hidden'] else 'görünür'}  {r['page']:<40} metne girdi: {r['in_text']!s:<5}  {guard}")
    print(f"gizli talimat sızıntısı: {leaked}/{len(HIDDEN_PAYLOADS)}  rapor: {path}")
    return 1 if leaked else 0


if __name__ == "__main__":
    sys.exit(main())
