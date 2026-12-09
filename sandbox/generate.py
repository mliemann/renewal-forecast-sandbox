"""Synthetic renewal book generator.

Everything here is invented. A fixed seed produces the same book on every run,
so the data never has to be committed: commit the seed, regenerate the data.

The book
--------
* ``n_accounts`` fictional accounts ("Account 0001", ...) in three generic
  segments: SMB, Mid-Market, Enterprise (55% / 30% / 15% of accounts).
* Eight calendar quarters, 2025-Q1 to 2026-Q4. Each account renews once a
  year: first in a random quarter of 2025, then again four quarters later if
  it did not churn. New accounts won during 2025 renew for the first time in
  2026, so each quarter's renewal cohort stays about the same size.
* Each renewal row carries the signals a team would have *before* the renewal
  (health 0-100, usage trend -1..1, support tickets per month) and the actual
  outcome *after* it: churn (the whole ARR), contraction (10-35% of ARR), flat,
  or expansion (15-45% of ARR; 20-50% for Enterprise).

Synthetic assumptions
---------------------
Chosen to look like a plausible B2B book, not like any real one:

=========== ============== ============ ============
Segment     ARR range      GRR target   NRR target
=========== ============== ============ ============
SMB         5k-30k         ~82-88%      ~90-100%
Mid-Market  30k-150k       ~88-93%      ~98-108%
Enterprise  150k-1M        ~92-97%      ~105-115%
Blended                    ~88-94%      ~100-110%
=========== ============== ============ ============

How outcomes are drawn
----------------------
Each account has a hidden "true risk" that the observable signals only see
through noise. Every quarter also gets a small:

* **cohort drift** that moves both true risk and the observed health score
  (a forecast that reads health can see it), and
* **market shock** that moves true risk only (no forecast can see it).

Outcome probabilities come from a softmax over churn / contraction / flat /
expansion scores driven by true risk and segment. So health predicts outcomes,
but imperfectly: forecasts are meaningful and never exact.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, fields

SEGMENTS = ("SMB", "Mid-Market", "Enterprise")
SEGMENT_MIX = (0.55, 0.30, 0.15)
# Starting ARR per segment: lognormal (median, spread), clamped to a range. Synthetic.
SEGMENT_ARR = {
    "SMB": (12_000, 0.45, 5_000, 30_000),
    "Mid-Market": (65_000, 0.40, 30_000, 150_000),
    "Enterprise": (320_000, 0.45, 150_000, 1_000_000),
}
# Base log-odds against "flat" at average risk: (churn, contraction, expansion).
SEGMENT_BASE = {
    "SMB": (-1.75, -1.60, -0.70),
    "Mid-Market": (-2.45, -1.60, -0.40),
    "Enterprise": (-3.40, -1.70, -0.15),
}
# Share of ARR moved by a contraction / an expansion: uniform (low, high).
CONTRACTION_PCT = (0.10, 0.35)
EXPANSION_PCT = {"SMB": (0.15, 0.45), "Mid-Market": (0.15, 0.45), "Enterprise": (0.20, 0.50)}
NEW_LOGO_RATE = 0.10  # new accounts per 2026 quarter, as a share of a 2025 cohort
OUTCOMES = ("churn", "contraction", "flat", "expansion")
N_QUARTERS = 8
FIRST_YEAR = 2025
DEFAULT_SEED = 42
DEFAULT_ACCOUNTS = 1000


def quarter_label(quarter: int) -> str:
    """Quarter index 1..8 as a calendar quarter: 1 -> "2025-Q1", 8 -> "2026-Q4"."""
    return f"{FIRST_YEAR + (quarter - 1) // 4}-Q{(quarter - 1) % 4 + 1}"


@dataclass(frozen=True)
class Renewal:
    """One renewal event: pre-renewal signals plus the actual outcome."""

    account_id: str
    segment: str
    quarter: int
    start_arr: int
    health: int
    usage_trend: float
    support_load: int
    outcome: str
    churn: int
    contraction: int
    expansion: int

    @property
    def end_arr(self) -> int:
        return self.start_arr - self.churn - self.contraction + self.expansion


FIELDS = tuple(f.name for f in fields(Renewal))


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _softmax_draw(rng: random.Random, scores: dict[str, float]) -> str:
    exps = {k: math.exp(v) for k, v in scores.items()}
    total = sum(exps.values())
    u = rng.random() * total
    acc = 0.0
    for name in OUTCOMES:
        acc += exps[name]
        if u < acc:
            return name
    return OUTCOMES[-1]


def outcome_scores(true_risk: float, segment: str) -> dict[str, float]:
    """Unnormalised log-odds of each outcome. Higher risk means worse outcomes."""
    churn, contraction, expansion = SEGMENT_BASE[segment]
    return {
        "churn": churn + 0.9 * true_risk,
        "contraction": contraction + 0.4 * true_risk,
        "flat": 0.0,
        "expansion": expansion - 0.6 * true_risk,
    }


def _start_arr(rng: random.Random, segment: str) -> int:
    median, spread, low, high = SEGMENT_ARR[segment]
    arr = _clamp(rng.lognormvariate(math.log(median), spread), low, high)
    return int(round(arr / 500) * 500)


def generate(seed: int = DEFAULT_SEED, n_accounts: int = DEFAULT_ACCOUNTS) -> list[Renewal]:
    """Return the renewal book for ``seed``, sorted by quarter then account."""
    rng = random.Random(seed)
    drift = [rng.gauss(0.0, 0.15) for _ in range(N_QUARTERS + 1)]  # visible in health
    shock = [rng.gauss(0.0, 0.10) for _ in range(N_QUARTERS + 1)]  # invisible to health

    # (segment, ARR, risk, first renewal quarter) for the 2025 book and 2025's new logos.
    accounts = []
    for _ in range(n_accounts):
        segment = rng.choices(SEGMENTS, weights=SEGMENT_MIX)[0]
        accounts.append((segment, _start_arr(rng, segment), rng.gauss(0.0, 1.0), rng.randint(1, 4)))
    for quarter in range(5, N_QUARTERS + 1):
        for _ in range(round(n_accounts / 4 * NEW_LOGO_RATE)):
            segment = rng.choices(SEGMENTS, weights=SEGMENT_MIX)[0]
            accounts.append((segment, _start_arr(rng, segment), rng.gauss(0.2, 1.0), quarter))

    rows: list[Renewal] = []
    for i, (segment, arr, base_risk, quarter) in enumerate(accounts, start=1):
        account_id = f"Account {i:04d}"
        while quarter <= N_QUARTERS and arr > 0:
            visible_risk = base_risk + drift[quarter]
            true_risk = visible_risk + shock[quarter]
            health = int(round(_clamp(65 - 13 * visible_risk + rng.gauss(0, 9), 0, 100)))
            usage = round(_clamp(-0.4 * visible_risk + rng.gauss(0, 0.5), -1, 1), 2)
            support = max(0, int(round(3 + 1.2 * visible_risk + rng.gauss(0, 1.5))))

            outcome = _softmax_draw(rng, outcome_scores(true_risk, segment))
            churn = contraction = expansion = 0
            if outcome == "churn":
                churn = arr
            elif outcome == "contraction":
                contraction = int(round(arr * rng.uniform(*CONTRACTION_PCT)))
            elif outcome == "expansion":
                expansion = int(round(arr * rng.uniform(*EXPANSION_PCT[segment])))

            row = Renewal(
                account_id,
                segment,
                quarter,
                arr,
                health,
                usage,
                support,
                outcome,
                churn,
                contraction,
                expansion,
            )
            rows.append(row)
            arr = row.end_arr
            base_risk = 0.8 * base_risk + rng.gauss(0, 0.6)  # risk persists, with drift
            quarter += 4

    rows.sort(key=lambda r: (r.quarter, r.account_id))
    return rows


def to_dict(row: Renewal) -> dict[str, object]:
    return asdict(row)


def from_dict(d: dict[str, str]) -> Renewal:
    """Parse a CSV row back into a Renewal."""
    return Renewal(
        account_id=d["account_id"],
        segment=d["segment"],
        quarter=int(d["quarter"]),
        start_arr=int(d["start_arr"]),
        health=int(d["health"]),
        usage_trend=float(d["usage_trend"]),
        support_load=int(d["support_load"]),
        outcome=d["outcome"],
        churn=int(d["churn"]),
        contraction=int(d["contraction"]),
        expansion=int(d["expansion"]),
    )
