import pytest

from sandbox.metrics import ALL, by_quarter, by_quarter_segment, grr, nrr, totals


def test_grr_and_nrr_on_hand_made_book(tiny_book):
    t = totals(tiny_book)
    assert (t.start, t.churn, t.contraction, t.expansion) == (1000, 100, 50, 200)
    assert t.grr == pytest.approx(0.85)
    assert t.nrr == pytest.approx(1.05)


def test_grr_ignores_expansion_and_is_capped():
    assert grr(100, 0, 0) == 1.0
    assert grr(100, -10, 0) == 1.0  # nonsense negative churn still cannot lift GRR past 100%
    assert nrr(100, 0, 0, 30) == pytest.approx(1.30)


def test_empty_cohort_has_no_rate():
    assert grr(0, 0, 0) is None
    assert nrr(0, 0, 0, 0) is None


def test_by_quarter_segment(tiny_book):
    out = by_quarter_segment(tiny_book)
    assert out[(1, ALL)].nrr == pytest.approx(1.05)
    assert out[(1, "SMB")].grr == pytest.approx(150 / 300)
    assert out[(1, "Enterprise")].nrr == pytest.approx(1.5)
    assert list(by_quarter(tiny_book)) == [1]
