import pytest

from sandbox import forecast as fc
from sandbox.generate import (
    CONTRACTION_PCT,
    EXPANSION_PCT,
    OUTCOMES,
    SEGMENT_ARR,
    SEGMENTS,
    generate,
    quarter_label,
)
from sandbox.metrics import ALL, by_quarter, by_quarter_segment, totals


def test_same_seed_same_book():
    assert generate(seed=7, n_accounts=120) == generate(seed=7, n_accounts=120)


def test_different_seed_different_book():
    assert generate(seed=7, n_accounts=120) != generate(seed=8, n_accounts=120)


def test_book_shape_and_invariants():
    rows = generate(seed=42)
    # 1000 accounts in 2025 plus 25 new logos per 2026 quarter
    assert len({r.account_id for r in rows}) == 1100
    assert {r.quarter for r in rows} == set(range(1, 9))
    for r in rows:
        assert r.segment in SEGMENTS
        assert r.outcome in OUTCOMES
        assert 0 <= r.health <= 100
        assert -1 <= r.usage_trend <= 1
        assert r.support_load >= 0
        assert r.start_arr > 0
        assert r.end_arr >= 0
        if r.outcome == "churn":
            assert r.churn == r.start_arr and r.end_arr == 0
        else:
            assert r.churn == 0
        assert (r.contraction > 0) == (r.outcome == "contraction")
        assert (r.expansion > 0) == (r.outcome == "expansion")
        median, spread, low, high = SEGMENT_ARR[r.segment]
        if r.contraction:
            pct = r.contraction / r.start_arr
            assert CONTRACTION_PCT[0] - 0.01 <= pct <= CONTRACTION_PCT[1] + 0.01
        if r.expansion:
            pct = r.expansion / r.start_arr
            lo, hi = EXPANSION_PCT[r.segment]
            assert lo - 0.01 <= pct <= hi + 0.01
    # first-year ARR stays inside each segment's synthetic range
    for r in rows:
        if r.quarter <= 4:
            _, _, low, high = SEGMENT_ARR[r.segment]
            assert low <= r.start_arr <= high


def test_accounts_renew_yearly_and_churned_accounts_stop():
    by_account = {}
    for r in generate(seed=3, n_accounts=200):
        by_account.setdefault(r.account_id, []).append(r)
    for renewals in by_account.values():
        renewals.sort(key=lambda r: r.quarter)
        assert 1 <= renewals[0].quarter <= 8  # 2026 quarters hold 2025's new logos
        for prev, nxt in zip(renewals, renewals[1:], strict=False):
            assert nxt.quarter == prev.quarter + 4
            assert prev.outcome != "churn"
            assert nxt.start_arr == prev.end_arr


def test_health_is_a_meaningful_but_imperfect_signal():
    rows = generate(seed=42)
    low = [r for r in rows if r.health < 40]
    high = [r for r in rows if r.health >= 80]
    churn_low = sum(r.outcome == "churn" for r in low) / len(low)
    churn_high = sum(r.outcome == "churn" for r in high) / len(high)
    assert churn_low > 2 * churn_high  # meaningful
    assert churn_high > 0  # imperfect: healthy accounts still churn sometimes


def test_quarter_labels_are_calendar_quarters():
    assert [quarter_label(q) for q in (1, 4, 5, 8)] == ["2025-Q1", "2025-Q4", "2026-Q1", "2026-Q4"]


def test_cohorts_are_evenly_sized():
    counts = [sum(1 for r in generate(seed=42) if r.quarter == q) for q in range(1, 9)]
    assert max(counts) / min(counts) < 1.3


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_book_is_coherent(seed):
    """Synthetic assumptions documented in the generator and README."""
    rows = generate(seed=seed)
    targets = {  # segment: (GRR low, GRR high, NRR low, NRR high), pooled over 8 quarters
        "SMB": (0.80, 0.90, 0.88, 1.02),
        "Mid-Market": (0.86, 0.95, 0.96, 1.10),
        "Enterprise": (0.90, 0.98, 1.03, 1.17),
        ALL: (0.88, 0.96, 1.00, 1.12),
    }
    for seg, (g_lo, g_hi, n_lo, n_hi) in targets.items():
        t = totals(r for r in rows if seg == ALL or r.segment == seg)
        assert g_lo <= t.grr <= g_hi, (seg, t.grr)
        assert n_lo <= t.nrr <= n_hi, (seg, t.nrr)
    quarterly = [t.grr for t in by_quarter(rows).values()]
    assert max(quarterly) - min(quarterly) < 0.10  # no wild quarter-to-quarter swings
    for q in range(1, 9):  # no handful of accounts dominates a quarter
        arrs = sorted((r.start_arr for r in rows if r.quarter == q), reverse=True)
        assert sum(arrs[:5]) / sum(arrs) < 0.30


def test_health_weighted_is_unbiased_in_sample():
    """Calibrating on a quarter and forecasting the same quarter should land close.

    Guards against calibration bugs (rates computed differently from the actuals,
    double-counted churn): those show up as a bias even with perfect information.
    """
    errors = []
    for seed in (1, 2, 3):
        rows = generate(seed=seed)
        actual = by_quarter_segment(rows)
        for q in range(1, 9):
            cohort_rows = [r for r in rows if r.quarter == q]
            f = fc.health_weighted(cohort_rows, fc.cohort_of(cohort_rows))[ALL]
            errors.append((f.grr - actual[(q, ALL)].grr, f.nrr - actual[(q, ALL)].nrr))
    assert abs(sum(e[0] for e in errors) / len(errors)) < 0.01
    assert abs(sum(e[1] for e in errors) / len(errors)) < 0.01
