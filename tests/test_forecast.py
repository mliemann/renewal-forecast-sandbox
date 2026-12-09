import dataclasses

import pytest

from sandbox import forecast as fc
from sandbox.backtest import split
from sandbox.generate import generate
from sandbox.metrics import ALL


@pytest.fixture(scope="module")
def book():
    return generate(seed=42)


def test_cohort_view_has_no_outcome_fields(book):
    names = {f.name for f in dataclasses.fields(fc.CohortAccount)}
    assert names.isdisjoint({"outcome", "churn", "contraction", "expansion"})


def test_band_of():
    assert [fc.band_of(h) for h in (0, 39, 40, 59, 60, 79, 80, 100)] == [
        "at risk",
        "at risk",
        "watch",
        "watch",
        "steady",
        "steady",
        "strong",
        "strong",
    ]
    with pytest.raises(ValueError):
        fc.band_of(101)


@pytest.mark.parametrize("quarter", [3, 5, 8])
def test_forecast_bounds(book, quarter):
    history, cohort = split(book, quarter)
    results = [
        fc.naive(history, cohort),
        fc.health_weighted(history, cohort),
        fc.scenarios(history, cohort, draws=200, seed=1),
    ]
    for res in results:
        assert ALL in res
        for f in res.values():
            assert 0.0 <= f.grr <= 1.0
            assert f.nrr >= 0.0
            assert f.nrr >= f.grr
    band = results[2][ALL]
    assert band.grr_low <= band.grr_high <= 1.0
    assert band.nrr_low <= band.nrr_high


def test_segment_forecasts_add_up(book):
    history, cohort = split(book, 4)
    res = fc.health_weighted(history, cohort)
    parts = [f for seg, f in res.items() if seg != ALL]
    assert sum(f.start for f in parts) == pytest.approx(res[ALL].start)
    assert sum(f.churn for f in parts) == pytest.approx(res[ALL].churn)


def test_health_model_probabilities_are_valid_and_ordered(book):
    model = fc.calibrate([r for r in book if r.quarter < 5])
    for key, p in model.p_churn.items():
        total = p + model.p_contraction[key] + model.p_expansion[key]
        assert 0 < p < 1 and total <= 0.98 + 1e-9
    for seg in ("SMB", "Mid-Market", "Enterprise"):
        assert model.p_churn[(seg, "at risk")] > model.p_churn[(seg, "strong")]


def test_scenarios_are_reproducible(book):
    history, cohort = split(book, 6)
    a = fc.scenarios(history, cohort, draws=100, seed=9)
    b = fc.scenarios(history, cohort, draws=100, seed=9)
    assert a == b


def test_methods_need_history():
    with pytest.raises(ValueError):
        fc.naive([], [])
    with pytest.raises(ValueError):
        fc.health_weighted([], [])
