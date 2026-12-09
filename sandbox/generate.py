"""Synthetic renewal book generator.

Everything here is invented. A fixed seed produces the same book on every run,
so the data never has to be committed: commit the seed, regenerate the data.

The book
--------
* ``n_accounts`` fictional accounts ("Account 0001", ...) in three generic
  segments: SMB, Mid-Market, Enterprise.
* Eight quarters (1..8). Each account renews once a year: first in a random
  quarter 1-4, then again four quarters later if it did not churn.
* Each renewal row carries the signals a team would have *before* the renewal
  (health 0-100, usage trend -1..1, support tickets per month) and the actual
  outcome *after* it: churn, contraction, flat or expansion, with amounts.

How outcomes are drawn
----------------------
Each account has a hidden "true risk" that the observable signals only see
through noise. Every quarter also gets:

* a **cohort drift** that moves both true risk and the observed health score
  (a forecast that reads health can see it), and
* a **market shock** that moves true risk only (no forecast can see it).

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
# Median starting ARR and spread (lognormal) per segment. Synthetic, round numbers.
SEGMENT_ARR = {"SMB": (9_000, 0.5), "Mid-Market": (45_000, 0.45), "Enterprise": (160_000, 0.5)}
# Segment effects on the outcome scores: (churn shift, expansion shift).
SEGMENT_EFFECT = {"SMB": (0.5, -0.2), "Mid-Market": (0.0, 0.0), "Enterprise": (-0.6, 0.3)}
OUTCOMES = ("churn", "contraction", "flat", "expansion")
N_QUARTERS = 8
DEFAULT_SEED = 42
DEFAULT_ACCOUNTS = 500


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
    churn_shift, expand_shift = SEGMENT_EFFECT[segment]
    return {
        "churn": -2.4 + churn_shift + 1.1 * true_risk,
        "contraction": -1.7 + 0.5 * true_risk,
        "flat": 0.0,
        "expansion": -1.1 + expand_shift - 0.7 * true_risk,
    }


def generate(seed: int = DEFAULT_SEED, n_accounts: int = DEFAULT_ACCOUNTS) -> list[Renewal]:
    """Return the renewal book for ``seed``, sorted by quarter then account."""
    rng = random.Random(seed)
    drift = [rng.gauss(0.0, 0.45) for _ in range(N_QUARTERS + 1)]  # visible in health
    shock = [rng.gauss(0.0, 0.25) for _ in range(N_QUARTERS + 1)]  # invisible to health

    rows: list[Renewal] = []
    for i in range(1, n_accounts + 1):
        account_id = f"Account {i:04d}"
        segment = rng.choices(SEGMENTS, weights=SEGMENT_MIX)[0]
        median, spread = SEGMENT_ARR[segment]
        arr = int(round(rng.lognormvariate(math.log(median), spread), -2))
        base_risk = rng.gauss(0.0, 1.0)
        quarter = rng.randint(1, 4)
        while quarter <= N_QUARTERS and arr > 0:
            visible_risk = base_risk + drift[quarter]
            true_risk = visible_risk + shock[quarter]
            health = int(round(_clamp(62 - 14 * visible_risk + rng.gauss(0, 9), 0, 100)))
            usage = round(_clamp(-0.4 * visible_risk + rng.gauss(0, 0.5), -1, 1), 2)
            support = max(0, int(round(3 + 1.2 * visible_risk + rng.gauss(0, 1.5))))

            outcome = _softmax_draw(rng, outcome_scores(true_risk, segment))
            churn = contraction = expansion = 0
            if outcome == "churn":
                churn = arr
            elif outcome == "contraction":
                contraction = int(round(arr * rng.uniform(0.10, 0.40)))
            elif outcome == "expansion":
                boost = 1.3 if segment == "Enterprise" else 1.0
                expansion = int(round(arr * rng.uniform(0.05, 0.35) * boost))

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
            base_risk = 0.8 * base_risk + rng.gauss(0, 0.4)  # risk persists, with drift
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
