import numpy as np

from splitintel.policies import choose_survivors, survivor_stats


def test_none_keeps_all():
    importance = np.arange(10, dtype=float)
    assert choose_survivors("none", 0.5, importance, np.random.default_rng(0)) == set(range(10))


def test_zero_rate_keeps_all():
    importance = np.arange(10, dtype=float)
    assert choose_survivors("importance", 0.0, importance, np.random.default_rng(0)) == set(range(10))


def test_random_drops_expected_count():
    importance = np.arange(10, dtype=float)
    survivors = choose_survivors("random", 0.3, importance, np.random.default_rng(0))
    assert len(survivors) == 7


def test_burst_is_contiguous():
    importance = np.arange(10, dtype=float)
    survivors = choose_survivors("burst", 0.4, importance, np.random.default_rng(3))
    dropped = sorted(set(range(10)) - survivors)
    assert len(dropped) == 4
    gaps = [b - a for a, b in zip(dropped, dropped[1:])]
    assert all(g == 1 for g in gaps) or len(dropped) == 10


def test_importance_drops_least_important():
    importance = np.arange(10, dtype=float)
    survivors = choose_survivors("importance", 0.3, importance, np.random.default_rng(0))
    assert survivors == {3, 4, 5, 6, 7, 8, 9}


def test_importance_threshold_drops_low_values():
    importance = np.array([0, 1, 2, 3, 4, 5, 6, 7, 8, 9], dtype=float)
    survivors = choose_survivors(
        "importance_threshold", 0.5, importance, np.random.default_rng(0)
    )
    assert all(importance[i] >= 4 for i in survivors)


def test_survivor_stats():
    stats = survivor_stats(10, {0, 1, 2, 3, 4, 5, 6})
    assert stats["total"] == 10
    assert stats["received"] == 7
    assert stats["dropped"] == 3
    assert abs(stats["drop_rate"] - 0.3) < 1e-9
