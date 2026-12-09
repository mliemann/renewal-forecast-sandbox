"""Retention metrics on a renewal cohort.

Definitions (dollar-weighted, over the accounts whose renewal falls in the period):

* **GRR** (gross revenue retention) = (start - churn - contraction) / start,
  capped at 100%. Expansion never lifts GRR.
* **NRR** (net revenue retention) = (start - churn - contraction + expansion) / start.
  NRR can exceed 100%.

``start`` is the ARR up for renewal in the period. An empty cohort has no
retention rate; the functions return ``None`` rather than inventing one.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sandbox.generate import SEGMENTS, Renewal

ALL = "All"


@dataclass(frozen=True)
class Totals:
    start: float
    churn: float
    contraction: float
    expansion: float

    @property
    def grr(self) -> float | None:
        return grr(self.start, self.churn, self.contraction)

    @property
    def nrr(self) -> float | None:
        return nrr(self.start, self.churn, self.contraction, self.expansion)


def grr(start: float, churn: float, contraction: float) -> float | None:
    """Gross revenue retention, capped at 1.0. ``None`` if start is zero."""
    if start <= 0:
        return None
    return min(1.0, (start - churn - contraction) / start)


def nrr(start: float, churn: float, contraction: float, expansion: float) -> float | None:
    """Net revenue retention. ``None`` if start is zero."""
    if start <= 0:
        return None
    return (start - churn - contraction + expansion) / start


def totals(rows: Iterable[Renewal]) -> Totals:
    s = c = k = e = 0
    for r in rows:
        s += r.start_arr
        c += r.churn
        k += r.contraction
        e += r.expansion
    return Totals(s, c, k, e)


def by_quarter(rows: Iterable[Renewal]) -> dict[int, Totals]:
    """Totals per renewal quarter, in quarter order."""
    buckets: dict[int, list[Renewal]] = {}
    for r in rows:
        buckets.setdefault(r.quarter, []).append(r)
    return {q: totals(buckets[q]) for q in sorted(buckets)}


def by_quarter_segment(rows: Iterable[Renewal]) -> dict[tuple[int, str], Totals]:
    """Totals per (quarter, segment), plus (quarter, "All")."""
    rows = list(rows)
    out: dict[tuple[int, str], Totals] = {}
    for q, t in by_quarter(rows).items():
        out[(q, ALL)] = t
        for seg in SEGMENTS:
            seg_rows = [r for r in rows if r.quarter == q and r.segment == seg]
            if seg_rows:
                out[(q, seg)] = totals(seg_rows)
    return out
