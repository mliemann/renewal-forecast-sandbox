from sandbox.generate import OUTCOMES, SEGMENTS, generate


def test_same_seed_same_book():
    assert generate(seed=7, n_accounts=120) == generate(seed=7, n_accounts=120)


def test_different_seed_different_book():
    assert generate(seed=7, n_accounts=120) != generate(seed=8, n_accounts=120)


def test_book_shape_and_invariants():
    rows = generate(seed=42)
    assert len({r.account_id for r in rows}) == 500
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


def test_accounts_renew_yearly_and_churned_accounts_stop():
    by_account = {}
    for r in generate(seed=3, n_accounts=200):
        by_account.setdefault(r.account_id, []).append(r)
    for renewals in by_account.values():
        renewals.sort(key=lambda r: r.quarter)
        assert renewals[0].quarter in (1, 2, 3, 4)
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
