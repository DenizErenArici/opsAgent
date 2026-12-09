"""Ölçüm kaydı ve yüzdelikler. Saf Python: test edilebilir, ağdan bağımsız."""
import math
from collections import defaultdict


def percentile(values: list[float], p: float) -> float:
    """En yakın sıra yöntemi: değerlerin p%'si bu sayıya eşit ya da altında. Boş liste → 0."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


class Recorder:
    """Uç (endpoint) başına süre ve başarı. asyncio tek iş parçacığında: kilit gerekmez."""

    def __init__(self):
        self.ms: dict[str, list[float]] = defaultdict(list)
        self.errors: dict[str, int] = defaultdict(int)

    def add(self, name: str, ms: float, ok: bool) -> None:
        self.ms[name].append(ms)
        if not ok:
            self.errors[name] += 1

    def summary(self, duration_s: float) -> dict[str, dict]:
        out = {}
        for name in sorted(self.ms):
            v = self.ms[name]
            out[name] = {"count": len(v), "errors": self.errors[name],
                         "error_rate": round(self.errors[name] / len(v), 4),
                         "p50": round(percentile(v, 50), 1), "p95": round(percentile(v, 95), 1),
                         "p99": round(percentile(v, 99), 1),
                         "rps": round(len(v) / duration_s, 2) if duration_s else 0.0}
        return out
