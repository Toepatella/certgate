"""The per-hospital summaries, the betting test and the walk."""
import hashlib
import math

import numpy as np
import pytest

from certgate.certify import (influence_atoms, wsr_reject, margin_floor,
                              walk_order, fixed_sequence_walk,
                              certification_rng)
from certgate.constants import (TAU_GRID, SEED, ALPHA_LADDER, WSR_LAMBDA_CAP,
                                WSR_VAR_FLOOR)

ALPHA, DELTA = 0.05, 0.05


# The Maurer-Pontil reference arithmetic lives verbatim in
# experiments/comparators.py, so the truncation negative control below and the
# comparator bound can never drift. It stays out of the certgate/ library.
from experiments.comparators import mpeb_ucb as _mpeb_ucb  # noqa: E402


def test_atom_range_and_empty_site_neutral():
    rng = np.random.default_rng(0)
    n = 5000
    site_id = rng.integers(0, 60, n)
    score = rng.random(n) * 0.5 + 0.5
    err = rng.random(n) < 0.08
    z = influence_atoms(score, err, site_id, 60, TAU_GRID, ALPHA, M=100)
    assert z.min() >= 0.0 and z.max() <= 1.0
    # zero-coverage boundary: every site is a neutral atom exactly == alpha
    z_hi = influence_atoms(score, err, site_id, 60, np.array([1.01]),
                           ALPHA, M=100)
    assert np.allclose(z_hi, ALPHA)
    # nothing answers: R_M is 0/0, every wealth factor is 1, and the test
    # cannot certify
    assert not wsr_reject(z_hi[0], ALPHA, DELTA)
    # a site that carries no records (index 60 absent below) is neutral == alpha
    z2 = influence_atoms(score, err, site_id, 61, np.array([0.5]), ALPHA, M=100)
    assert np.isclose(z2[0, 60], ALPHA)


def test_mcap_counterexample_regression():
    """A configuration that influence weighting must refuse."""
    sizes = np.array([20] * 140 + [2000] * 10)
    errs = np.array([0] * 140 + [400] * 10)
    assert np.isclose(errs.sum() / sizes.sum(), 0.17544, atol=1e-5)
    g = np.minimum(sizes, 100)                              # everything answered
    r_m = (g * errs / sizes).sum() / g.sum()
    assert np.isclose(r_m, 200 / 3800) and r_m > ALPHA
    T = errs * (1 - ALPHA) - (sizes - errs) * ALPHA
    x01 = (np.minimum(T, 1.0) + 1.0) / 2.0
    assert _mpeb_ucb(x01, DELTA) * 2.0 - 1.0 <= 0.0        # truncation: certifies

    site_id = np.repeat(np.arange(150), sizes)
    err = np.zeros(int(sizes.sum()), dtype=bool)
    start = 0
    for n_c, e_c in zip(sizes, errs):
        err[start:start + e_c] = True
        start += n_c
    score = np.ones(int(sizes.sum()))                      # everything answered
    z = influence_atoms(score, err, site_id, 150, np.array([0.5]),
                        ALPHA, M=100)[0]
    assert z.mean() > ALPHA                                # estimand > budget
    assert not wsr_reject(z, ALPHA, DELTA,
                          rng=np.random.default_rng(7))    # refuses


def test_walk_stops_at_first_failure_and_deploys_max_coverage():
    tau = np.array([0.9, 0.8, 0.7, 0.6])
    good = np.full(130, ALPHA - 0.03)
    bad = np.full(130, ALPHA + 0.03)
    atoms = np.stack([good, good, bad, good])              # order hits index 2
    order = np.array([0, 1, 2, 3])
    certified, deployed = fixed_sequence_walk(atoms, order, ALPHA, DELTA, tau)
    assert certified == [0, 1]                             # stopped at 2
    assert deployed == 1                                   # lowest tau certified


def test_walk_order_is_margin_sorted():
    atoms = np.array([[0.06] * 5, [0.01] * 5, [0.04] * 5])
    assert list(walk_order(atoms)) == [1, 2, 0]


def test_nan_weight_raises():
    rng = np.random.default_rng(0)
    n = 200
    site_id = rng.integers(0, 10, n)
    score = rng.random(n) * 0.5 + 0.5
    err = rng.random(n) < 0.1
    w = np.ones(n)
    w[0] = np.nan
    with pytest.raises(ValueError, match="bad-weights"):
        influence_atoms(score, err, site_id, 10, np.array([0.6]), ALPHA,
                        M=100, weights=w, wmax=1.0)


def test_margin_floor_is_a_first_order_lower_bound():
    """The floor is where delta*exp(n*m/(1-alpha)) reaches one, not a wall."""
    for a in ALPHA_LADDER:
        for n in range(50, 401):
            f = margin_floor(n, DELTA, a)
            assert math.isclose(DELTA * math.exp(n * f / (1 - a)), 1.0,
                                rel_tol=1e-12)
            assert f < (1 - a) * (DELTA ** (-1.0 / n) - 1.0)
    z = np.array([0.0] * 40 + [0.2] * 34)          # sample margin 0.0081
    assert 0.10 - z.mean() < margin_floor(74, DELTA, 0.10)
    assert wsr_reject(z, 0.10, DELTA)              # crosses at t = 33


def test_certification_rng_matches_documented_construction():
    for alpha in ALPHA_LADDER:
        for mode, stream in ((0, ""), (1, "lo"), (1, "hi")):
            h = hashlib.sha256(stream.encode()).digest()
            ref = np.random.default_rng(np.random.SeedSequence(
                [SEED, ALPHA_LADDER.index(alpha), mode,
                 int.from_bytes(h[:4], "big"), int.from_bytes(h[4:8], "big")]))
            assert np.array_equal(
                certification_rng(alpha, mode, stream).permutation(83),
                ref.permutation(83))
    r1, r2 = certification_rng(0.10, 0), certification_rng(0.10, 0)
    wsr_reject(np.zeros(83), 0.10, DELTA, rng=r1)
    r2.permutation(83)
    assert r1.bit_generator.state == r2.bit_generator.state

    class _Spy:
        def __init__(self, rng):
            self.rng, self.seen = rng, []

        def permutation(self, z):
            out = self.rng.permutation(z)
            self.seen.append(out)
            return out

    good = np.linspace(0.0, 0.04, 83)
    atoms = np.stack([good, good[::-1], np.full(83, 0.5), good])
    spy = _Spy(certification_rng(0.10, 0))
    certified, _ = fixed_sequence_walk(atoms, np.arange(4), 0.10, DELTA,
                                       np.array([0.9, 0.8, 0.7, 0.6]), rng=spy)
    assert certified == [0, 1] and len(spy.seen) == 3   # stopped at index 2
    ref = certification_rng(0.10, 0)
    for k in range(3):
        assert np.array_equal(spy.seen[k], ref.permutation(atoms[k]))


def _wsr_closed_form(z, alpha, delta, plug_in=True):
    """The bet rebuilt from the closed-form variance, independent of wsr_reject."""
    z = np.asarray(z, dtype=float)
    n = len(z)
    t = np.arange(1, n + 1)                               # 1-based step
    if plug_in:
        mu = (0.5 + np.cumsum(z)) / (t + 1)               # mu_i after z_i
        ss = np.concatenate([[0.0], np.cumsum((z - mu) ** 2)[:-1]])
        s2 = (0.25 + ss) / t
    else:
        c1 = np.concatenate([[0.0], np.cumsum(z)[:-1]])
        c2 = np.concatenate([[0.0], np.cumsum(z * z)[:-1]])
        m = np.maximum(t - 1, 1)
        s2 = np.where(t > 2, c2 / m - (c1 / m) ** 2, 0.25)
    lam = np.minimum(
        np.sqrt(2.0 * np.log(1.0 / delta) / (np.maximum(s2, WSR_VAR_FLOOR) * n)),
        WSR_LAMBDA_CAP / (1.0 - alpha))
    log_w = np.cumsum(np.log(np.maximum(1.0 + lam * (alpha - z), 1e-300)))
    return bool((log_w >= np.log(1.0 / delta)).any())


def test_wsr_variance_is_predictable_plugin():
    """wsr_reject's running variance is WSR's predictable plug-in."""
    rng = np.random.default_rng(5)
    decisions, flips = [], 0
    for r in range(2000):
        n = int(rng.integers(20, 120))
        alpha = (0.05, 0.10)[r % 2]
        kind = r % 4
        if kind == 0:
            z = np.clip(rng.normal(alpha - rng.uniform(0, 0.08),
                                   rng.uniform(0.01, 0.3), n), 0, 1)
        elif kind == 1:
            z = (rng.random(n) < alpha * rng.uniform(0.2, 1.2)).astype(float)
        elif kind == 2:
            z = rng.beta(1, 1 / max(alpha - rng.uniform(0, 0.05), 1e-3) - 1, n)
        else:
            z = rng.uniform(0, 2 * alpha * rng.uniform(0.3, 1.0), n)
        d = wsr_reject(z, alpha, DELTA)
        assert d == _wsr_closed_form(z, alpha, DELTA), r
        decisions.append(d)
        flips += d != _wsr_closed_form(z, alpha, DELTA, plug_in=False)
    assert 0 < sum(decisions) < len(decisions)
    assert flips > 0
