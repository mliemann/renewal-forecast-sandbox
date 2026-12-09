"""Walk-forward backtest: forecast each quarter from the past only, then score it.

For every quarter after the warm-up:

1. ``history`` = all renewals from earlier quarters (outcomes known).
2. ``cohort``  = this quarter's renewals with outcomes stripped.
3. Each method forecasts GRR and NRR per segment and in total.
4. The forecast is compared with what actually happened.

Errors are in percentage points. Bias is forecast minus actual, so a positive
bias means the method was too optimistic.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sandbox import forecast as fc
from sandbox.generate import Renewal
from sandbox.metrics import ALL, by_quarter_segment

DEFAULT_WARMUP = 2


class LookaheadError(AssertionError):
    """Raised if a forecast would be given data from its own quarter or later."""


@dataclass(frozen=True)
class BacktestRow:
    quarter: int
    method: str
    segment: str
    forecast_grr: float
    actual_grr: float
    forecast_nrr: float
    actual_nrr: float
    grr_low: float | None = None
    grr_high: float | None = None
    nrr_low: float | None = None
    nrr_high: float | None = None
    # Forecast dollars behind the rates, so a viewer can stress them (front end).
    start: float = 0.0
    churn: float = 0.0
    contraction: float = 0.0
    expansion: float = 0.0


@dataclass(frozen=True)
class ErrorSummary:
    method: str
    segment: str
    quarters: int
    grr_mae_pp: float
    grr_bias_pp: float
    nrr_mae_pp: float
    nrr_bias_pp: float
    nrr_band_coverage: float | None = None


def split(rows: Sequence[Renewal], quarter: int) -> tuple[list[Renewal], list[fc.CohortAccount]]:
    """History strictly before ``quarter`` and the outcome-free cohort of ``quarter``."""
    history = [r for r in rows if r.quarter < quarter]
    if any(r.quarter >= quarter for r in history):
        raise LookaheadError(f"history for quarter {quarter} contains its own or later data")
    cohort = fc.cohort_of(r for r in rows if r.quarter == quarter)
    return history, cohort


def methods(draws: int, seed: int) -> dict[str, Callable]:
    return {
        "naive": fc.naive,
        "health_weighted": fc.health_weighted,
        "scenario_p50": lambda h, c: fc.scenarios(
            h, c, draws=draws, seed=seed * 1000 + (c[0].quarter if c else 0)
        ),
    }


def run(
    rows: Sequence[Renewal],
    warmup: int = DEFAULT_WARMUP,
    draws: int = 2000,
    seed: int = 0,
) -> list[BacktestRow]:
    actuals = by_quarter_segment(rows)
    quarters = sorted({r.quarter for r in rows})
    out: list[BacktestRow] = []
    for q in quarters[warmup:]:
        history, cohort = split(rows, q)
        for name, method in methods(draws, seed).items():
            for seg, f in method(history, cohort).items():
                actual = actuals[(q, seg)]
                out.append(
                    BacktestRow(
                        q,
                        name,
                        seg,
                        f.grr,
                        actual.grr,
                        f.nrr,
                        actual.nrr,
                        f.grr_low,
                        f.grr_high,
                        f.nrr_low,
                        f.nrr_high,
                        f.start,
                        f.churn,
                        f.contraction,
                        f.expansion,
                    )
                )
    return out


def summarise(results: Sequence[BacktestRow]) -> list[ErrorSummary]:
    keys: list[tuple[str, str]] = []
    for r in results:
        if (r.method, r.segment) not in keys:
            keys.append((r.method, r.segment))
    out = []
    for method, seg in keys:
        rs = [r for r in results if r.method == method and r.segment == seg]
        g_err = [(r.forecast_grr - r.actual_grr) * 100 for r in rs]
        n_err = [(r.forecast_nrr - r.actual_nrr) * 100 for r in rs]
        banded = [r for r in rs if r.nrr_low is not None and r.nrr_high is not None]
        coverage = (
            sum(1 for r in banded if r.nrr_low <= r.actual_nrr <= r.nrr_high) / len(banded)
            if banded
            else None
        )
        out.append(
            ErrorSummary(
                method,
                seg,
                len(rs),
                sum(abs(e) for e in g_err) / len(rs),
                sum(g_err) / len(rs),
                sum(abs(e) for e in n_err) / len(rs),
                sum(n_err) / len(rs),
                coverage,
            )
        )
    return out


def overall(summary: Sequence[ErrorSummary]) -> list[ErrorSummary]:
    return [s for s in summary if s.segment == ALL]


@dataclass(frozen=True)
class SweepResult:
    seeds: int
    summary: list[ErrorSummary]
    health_beats_naive_nrr: float  # share of seeds where health-weighted NRR MAE is lower


def sweep(seeds: Sequence[int], n_accounts: int, warmup: int = DEFAULT_WARMUP) -> SweepResult:
    """Backtest many synthetic books so one lucky or unlucky seed cannot tell the story.

    Runs the two point methods only (the scenario simulation is slower and its
    P50 tracks the health-weighted forecast).
    """
    from sandbox.generate import generate

    pooled: list[BacktestRow] = []
    wins = 0
    for seed in seeds:
        rows = generate(seed=seed, n_accounts=n_accounts)
        actuals = by_quarter_segment(rows)
        res: list[BacktestRow] = []
        for q in sorted({r.quarter for r in rows})[warmup:]:
            history, cohort = split(rows, q)
            for name, method in (("naive", fc.naive), ("health_weighted", fc.health_weighted)):
                f = method(history, cohort)[ALL]
                a = actuals[(q, ALL)]
                res.append(BacktestRow(q, name, ALL, f.grr, a.grr, f.nrr, a.nrr))
        per_seed = {s.method: s.nrr_mae_pp for s in summarise(res)}
        wins += per_seed["health_weighted"] < per_seed["naive"]
        pooled.extend(res)
    return SweepResult(len(seeds), summarise(pooled), wins / len(seeds) if seeds else 0.0)
