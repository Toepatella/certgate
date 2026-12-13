"""The quantities the simulations score."""

import numpy as np

from certgate.validate import Cohort
from certgate.model import Head
from experiments.common import rng
from experiments.run_synthetic import (bound_walk, flip_labels,
                                       per_site_exceed_frac, rm_on_pool)


def _two_site_pool():
    """A two-site toy pool with hand-computable answered errors."""
    # x: sign gives prediction; |logit| gives score; all answered at tau=0.55
    xs, ys = [], []
    xs += [+1.0] * 10 + [-1.0] * 40          # A: 10 predicted-pos on y=False
    ys += [False] * 50                        #    -> 10 errors
    xs += [+1.0] * 8 + [-1.0] * 392           # B: 8 errors
    ys += [False] * 400
    x = np.array(xs, dtype=np.float64).reshape(-1, 1)
    y = np.array(ys, dtype=bool)
    sid = np.array([0] * 50 + [1] * 400, dtype=np.int64)
    return Cohort(x=x, y=y, site_id=sid, site_labels=("A", "B"))


def testrm_on_pool_matches_closed_form_and_is_not_the_record_mean():
    """R_M against hand arithmetic, and against the record mean it is not."""
    head = Head(coef=np.array([1.0]), intercept=0.0, mu=np.zeros(1),
                sd=np.ones(1))
    pool = _two_site_pool()
    rm = rm_on_pool(head, pool, 0.55)
    assert abs(rm - 0.08) < 1e-12
    record_mean = 18 / 450
    assert abs(rm - record_mean) > 0.03            # distinct estimands
    # nothing answered -> NaN, never 0.0
    assert np.isnan(rm_on_pool(head, pool, 1.01))


def test_per_site_exceed_frac_closed_form():
    """One of the two answering sites exceeds alpha."""
    head = Head(coef=np.array([1.0]), intercept=0.0, mu=np.zeros(1),
                sd=np.ones(1))
    pool = _two_site_pool()
    assert per_site_exceed_frac(head, pool, 0.55, 0.10) == 0.5
    assert np.isnan(per_site_exceed_frac(head, pool, 1.01, 0.10))
    # 10/50 == alpha is not an exceedance
    assert per_site_exceed_frac(head, pool, 0.55, 0.20) == 0.0
    # a third, fully declined site (x = 0 -> score 0.5 < 0.55) leaves the
    # denominator at the answering sites
    xs = np.vstack([pool.x, np.zeros((50, 1))])
    p3 = Cohort(x=xs, y=np.concatenate([pool.y, np.zeros(50, bool)]),
                site_id=np.concatenate([pool.site_id,
                                        np.full(50, 2, np.int64)]),
                site_labels=("A", "B", "C"))
    assert per_site_exceed_frac(head, p3, 0.55, 0.10) == 0.5


def test_the_bound_walk_stops_at_the_first_failure():
    """Same rule as the certificate's walk: test in order, stop at the first
    failure, deploy the lowest certified threshold."""
    atoms = np.array([[0.02], [0.04], [0.5], [0.03]] + [[0.5]] * 19)

    def mean(z, delta):
        return float(z.mean())
    assert bound_walk(atoms, [1, 3, 2, 0], 0.05, mean) == 1
    assert bound_walk(atoms, [2, 0, 1], 0.05, mean) is None


def test_label_flips_hit_their_rate_and_repeat():
    class Labels:
        def __init__(self):
            self.y = np.zeros(20000, dtype=bool)
    a, b = Labels(), Labels()
    flip_labels((a,), 0.03, rng(9999, 0))
    flip_labels((b,), 0.03, rng(9999, 0))
    assert (a.y == b.y).all() and abs(a.y.mean() - 0.03) < 0.005
