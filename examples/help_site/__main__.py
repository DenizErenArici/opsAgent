import argparse
from pathlib import Path

from examples.help_site.build import BASE, build

ap = argparse.ArgumentParser(description="Örnek yardım merkezi sitesini üretir (Aşama 5c).")
ap.add_argument("--out", type=Path, default=Path(__file__).parent / "www")
ap.add_argument("--filler", type=int, default=0, help="yük ölçümü için ek dolgu sayfası")
ap.add_argument("--base", default=BASE)
a = ap.parse_args()
print(f"{len(build(a.out, filler=a.filler, base=a.base))} sayfa → {a.out}")
