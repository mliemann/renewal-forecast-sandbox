import dataclasses

import pytest

from sandbox import backtest
from sandbox import forecast as fc
from sandbox.generate import generate
from sandbox.metrics import ALL


@pytest.fixture(scope="module")
def book():
    return generate(seed=42, n_accounts=300)


def test_split_has_no_lookahead(book):
    for q in range(2, 9):
        history, cohort = backtest.split(book, q)
        assert history and max(r.quarter for r in history) < q
        assert {a.quarter for a in cohort} == {q}


def test_future_outcomes_cannot_change_a_forecast(book):
    """Rewrite every outcome from quarter 5 on; forecasts for quarter 5 must not move."""

    def scramble(r):
        if r.quarter < 5:
            return r
        return dataclasses.replace(
            r, outcome="churn", churn=r.start_arr, contraction=0, expansion=0
        )

    scrambled = [scramble(r) for r in book]
    for method in (fc.naive, fc.health_weighted):
        assert method(*backtest.split(book, 5)) == method(*backtest.split(scrambled, 5))


def test_methods_are_called_only_with_past_data(book, monkeypatch):
    seen = []

    def spy(history, cohort):
        q = cohort[0].quarter
        seen.append(q)
        assert all(r.quarter < q for r in history)
        return fc.naive(history, cohort)

    monkeypatch.setattr(backtest, "methods", lambda draws, seed: {"naive": spy})
    backtest.run(book, warmup=2)
    assert seen == [3, 4, 5, 6, 7, 8]


def test_run_and_summary(book):
    results = backtest.run(book, warmup=2, draws=100, seed=1)
    assert {r.quarter for r in results} == set(range(3, 9))
    assert {r.method for r in results} == {"naive", "health_weighted", "scenario_p50"}
    summary = backtest.summarise(results)
    for s in summary:
        assert s.quarters == 6
        assert s.grr_mae_pp >= abs(s.grr_bias_pp) - 1e-9
        assert s.nrr_mae_pp >= abs(s.nrr_bias_pp) - 1e-9
        if s.method == "scenario_p50":
            assert 0.0 <= s.nrr_band_coverage <= 1.0
        else:
            assert s.nrr_band_coverage is None
    assert [s.segment for s in backtest.overall(summary)] == [ALL] * 3


def test_sweep_pools_seeds():
    res = backtest.sweep([1, 2], n_accounts=150)
    assert res.seeds == 2
    assert {s.method for s in res.summary} == {"naive", "health_weighted"}
    assert all(s.quarters == 12 for s in res.summary)
    assert 0.0 <= res.health_beats_naive_nrr <= 1.0
