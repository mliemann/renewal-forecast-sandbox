"""Forecast methods for next quarter's GRR and NRR.

Every method has the same shape::

    method(history, cohort) -> {segment: Forecast}

* ``history`` is a list of past :class:`~sandbox.generate.Renewal` rows, outcomes
  included. The caller guarantees every row is from a quarter *before* the one
  being forecast (the backtest enforces this).
* ``cohort`` is the list of renewals coming up, as :class:`CohortAccount`, which
  has no outcome fields at all. A forecast cannot read the answer because the
  answer is not in the object it receives.

Methods
-------
``naive``
    Trailing-rate baseline: dollar-weighted churn, contraction and expansion
    rates per segment over the last few quarters, applied to the cohort's ARR.
``health_weighted``
    Bottom-up: each account gets a probability of churn, contraction and
    expansion from its health band, calibrated on history only and smoothed
    toward the overall rate when a band is thin. Expected dollars are summed.
``scenarios``
    Monte Carlo on the health-weighted probabilities: draws many possible
    quarters and reports P10 / P50 / P90 as commit / most likely / best case.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sandbox.generate import SEGMENTS, Renewal
from sandbox.metrics import ALL, grr, nrr, totals

HEALTH_BANDS = ((0, 39, "at risk"), (40, 59, "watch"), (60, 79, "steady"), (80, 100, "strong"))
SMOOTHING = 5.0  # pseudo-accounts pulling a thin band toward the overall rate


@dataclass(frozen=True)
class CohortAccount:
    """What is known about an account *before* its renewal. No outcome fields."""

    account_id: str
    segment: str
    quarter: int
    start_arr: int
    health: int
    usage_trend: float
    support_load: int


def cohort_of(rows: Iterable[Renewal]) -> list[CohortAccount]:
    """Strip outcomes: the only view of the forecast quarter a method gets."""
    return [
        CohortAccount(
            r.account_id, r.segment, r.quarter, r.start_arr, r.health, r.usage_trend, r.support_load
        )
        for r in rows
    ]


@dataclass(frozen=True)
class Forecast:
    start: float
    churn: float
    contraction: float
    expansion: float
    grr_low: float | None = None
    grr_high: float | None = None
    nrr_low: float | None = None
    nrr_high: float | None = None

    @property
    def grr(self) -> float | None:
        return grr(self.start, self.churn, self.contraction)

    @property
    def nrr(self) -> float | None:
        return nrr(self.start, self.churn, self.contraction, self.expansion)


def band_of(health: int) -> str:
    for lo, hi, name in HEALTH_BANDS:
        if lo <= health <= hi:
            return name
    raise ValueError(f"health out of range: {health}")


def _segments_in(cohort: Sequence[CohortAccount]) -> list[str]:
    present = {a.segment for a in cohort}
    return [s for s in SEGMENTS if s in present]


def _sum_forecasts(parts: Iterable[Forecast]) -> Forecast:
    s = c = k = e = 0.0
    for f in parts:
        s += f.start
        c += f.churn
        k += f.contraction
        e += f.expansion
    return Forecast(s, c, k, e)


# --- (a) naive trailing-rate baseline ---------------------------------------


def naive(
    history: Sequence[Renewal], cohort: Sequence[CohortAccount], window: int = 4
) -> dict[str, Forecast]:
    """Apply each segment's trailing dollar-weighted rates to the cohort's ARR."""
    if not history:
        raise ValueError("naive forecast needs history")
    last = max(r.quarter for r in history)
    recent = [r for r in history if r.quarter > last - window]
    overall = totals(recent)
    out: dict[str, Forecast] = {}
    for seg in _segments_in(cohort):
        t = totals(r for r in recent if r.segment == seg)
        if t.start <= 0:
            t = overall
        start = sum(a.start_arr for a in cohort if a.segment == seg)
        out[seg] = Forecast(
            start,
            start * t.churn / t.start,
            start * t.contraction / t.start,
            start * t.expansion / t.start,
        )
    out[ALL] = _sum_forecasts(out.values())
    return out


# --- (b) health-weighted bottom-up -------------------------------------------


@dataclass(frozen=True)
class HealthModel:
    """Outcome probabilities per (segment, health band) and move sizes per segment."""

    p_churn: dict[tuple[str, str], float]
    p_contraction: dict[tuple[str, str], float]
    p_expansion: dict[tuple[str, str], float]
    contraction_pct: dict[str, float]
    expansion_pct: dict[str, float]


def calibrate(history: Sequence[Renewal]) -> HealthModel:
    """Fit band probabilities and move sizes on history only."""
    if not history:
        raise ValueError("health model needs history")
    n = len(history)
    overall = {
        o: sum(1 for r in history if r.outcome == o) / n
        for o in ("churn", "contraction", "expansion")
    }

    # Segments behave differently at the same health, and retention is
    # dollar-weighted, so a pooled rate would misprice the large accounts.
    # Each (segment, band) cell is smoothed toward a prior of
    # "band rate x segment lift": a thin Enterprise cell borrows the band's
    # shape without borrowing the smaller segments' level.
    def rate(rows: list[Renewal], o: str, prior: float) -> float:
        hits = sum(1 for r in rows if r.outcome == o)
        return (hits + SMOOTHING * prior) / (len(rows) + SMOOTHING)

    lift = {
        (seg, o): rate([r for r in history if r.segment == seg], o, overall[o]) / overall[o]
        if overall[o]
        else 1.0
        for seg in SEGMENTS
        for o in overall
    }
    probs: dict[str, dict[tuple[str, str], float]] = {o: {} for o in overall}
    for _, _, band in HEALTH_BANDS:
        in_band = [r for r in history if band_of(r.health) == band]
        for o in probs:
            band_rate = rate(in_band, o, overall[o])
            for seg in SEGMENTS:
                cell = [r for r in in_band if r.segment == seg]
                prior = min(0.95, band_rate * lift[(seg, o)])
                probs[o][(seg, band)] = rate(cell, o, prior)
    # Keep each cell a valid distribution (flat takes the remainder).
    for key in probs["churn"]:
        total = sum(probs[o][key] for o in probs)
        if total > 0.98:
            for o in probs:
                probs[o][key] *= 0.98 / total

    def avg_pct(field: str, outcome: str, seg: str | None) -> float:
        rows = [r for r in history if r.outcome == outcome and (seg is None or r.segment == seg)]
        if not rows:
            return 0.0
        return sum(getattr(r, field) / r.start_arr for r in rows) / len(rows)

    contraction_pct, expansion_pct = {}, {}
    for seg in SEGMENTS:
        contraction_pct[seg] = avg_pct("contraction", "contraction", seg) or avg_pct(
            "contraction", "contraction", None
        )
        expansion_pct[seg] = avg_pct("expansion", "expansion", seg) or avg_pct(
            "expansion", "expansion", None
        )
    return HealthModel(
        probs["churn"], probs["contraction"], probs["expansion"], contraction_pct, expansion_pct
    )


def health_weighted(
    history: Sequence[Renewal], cohort: Sequence[CohortAccount]
) -> dict[str, Forecast]:
    """Sum each account's expected churn, contraction and expansion dollars."""
    m = calibrate(history)
    out: dict[str, Forecast] = {}
    for seg in _segments_in(cohort):
        s = c = k = e = 0.0
        for a in cohort:
            if a.segment != seg:
                continue
            band = (seg, band_of(a.health))
            s += a.start_arr
            c += m.p_churn[band] * a.start_arr
            k += m.p_contraction[band] * m.contraction_pct[seg] * a.start_arr
            e += m.p_expansion[band] * m.expansion_pct[seg] * a.start_arr
        out[seg] = Forecast(s, c, k, e)
    out[ALL] = _sum_forecasts(out.values())
    return out


# --- (c) scenario bands ------------------------------------------------------


def _percentile(sorted_vals: Sequence[float], p: float) -> float:
    idx = p * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def scenarios(
    history: Sequence[Renewal],
    cohort: Sequence[CohortAccount],
    draws: int = 2000,
    seed: int = 0,
) -> dict[str, Forecast]:
    """Simulate the quarter ``draws`` times from the health model.

    Returns P50 dollars as the point forecast and P10..P90 as the band
    (commit .. best case) for GRR and NRR. The band covers outcome luck only;
    it does not know about shocks the health score cannot see.
    """
    m = calibrate(history)
    rng = random.Random(seed)
    out: dict[str, Forecast] = {}
    groups = {seg: [a for a in cohort if a.segment == seg] for seg in _segments_in(cohort)}
    groups[ALL] = list(cohort)
    sims: dict[str, list[tuple[float, float, float]]] = {g: [] for g in groups}
    for _ in range(draws):
        per_seg: dict[str, tuple[float, float, float]] = {}
        for seg in _segments_in(cohort):
            c = k = e = 0.0
            for a in groups[seg]:
                band = (seg, band_of(a.health))
                u = rng.random()
                pc, pk, pe = m.p_churn[band], m.p_contraction[band], m.p_expansion[band]
                if u < pc:
                    c += a.start_arr
                elif u < pc + pk:
                    k += m.contraction_pct[seg] * a.start_arr
                elif u < pc + pk + pe:
                    e += m.expansion_pct[seg] * a.start_arr
            per_seg[seg] = (c, k, e)
            sims[seg].append((c, k, e))
        sims[ALL].append(tuple(sum(v[i] for v in per_seg.values()) for i in range(3)))

    for g, rows in groups.items():
        start = float(sum(a.start_arr for a in rows))
        g_vals = sorted(grr(start, c, k) for c, k, _ in sims[g])
        n_vals = sorted(nrr(start, c, k, e) for c, k, e in sims[g])
        # Point forecast: dollars that reproduce the P50 GRR and P50 NRR exactly,
        # with the loss split between churn and contraction as in the average draw.
        grr50, nrr50 = _percentile(g_vals, 0.5), _percentile(n_vals, 0.5)
        loss = start * (1 - grr50)
        mean_c = sum(c for c, _, _ in sims[g])
        mean_k = sum(k for _, k, _ in sims[g])
        churn_share = mean_c / (mean_c + mean_k) if mean_c + mean_k > 0 else 0.5
        out[g] = Forecast(
            start,
            loss * churn_share,
            loss * (1 - churn_share),
            max(0.0, start * (nrr50 - grr50)),
            grr_low=_percentile(g_vals, 0.10),
            grr_high=_percentile(g_vals, 0.90),
            nrr_low=_percentile(n_vals, 0.10),
            nrr_high=_percentile(n_vals, 0.90),
        )
    return out


METHODS = {"naive": naive, "health_weighted": health_weighted}
