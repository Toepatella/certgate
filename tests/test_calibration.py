"""The calibration panel (Table S5, Figure S2)."""

import json

import numpy as np
from sklearn.linear_model import LogisticRegression

from certgate import calibration as cal
from certgate.data import SimConfig, draw_cohort, split_sites
from certgate.model import fit_head


def sample(n=3000, n_sites=20, seed=5):
    rng = np.random.default_rng(seed)
    p = rng.beta(1, 8, n)
    return p, (rng.random(n) < p ** 1.2).astype(float), rng.integers(0, n_sites, n)


def test_curve_and_calibration_error_by_hand():
    p = np.array([0.01, 0.03, 0.04, 0.30, 1.00])
    y = np.array([0.0, 0.0, 1.0, 1.0, 1.0])
    got = cal.curve(p, y)
    assert [b["n"] for b in got] == [1, 2, 0, 0, 1, 0, 1]
    assert got[1] == dict(n=2, mean_predicted=0.035, observed=0.5)
    assert got[2] == dict(n=0, mean_predicted=None, observed=None)
    error = cal.calibration_error(p, y, np.zeros(5, int), 1)
    assert np.isclose(error(np.array([1])),
                      (0.01 + 2 * 0.465 + 0.70 + 0.0) / 5)


def test_the_fitted_line_matches_scikit_learn():
    p, y, _ = sample()
    logit = np.log(p / (1 - p))[:, None]
    want = LogisticRegression(C=np.inf, tol=1e-10, max_iter=1000).fit(logit, y)
    got = cal.fit_line(p, y, np.ones(len(p)))
    assert np.allclose(got, [want.intercept_[0], want.coef_[0, 0]], atol=1e-4)


def test_a_line_that_cannot_be_fitted_is_missing_not_guessed():
    p = np.linspace(0.1, 0.9, 50)
    assert np.isnan(cal.fit_line(p, (p > 0.5).astype(float), np.ones(50))).all()
    assert np.isnan(cal.fit_line(p, np.zeros(50), np.ones(50))).all()


def test_brier_difference_uses_the_same_records_for_both_models():
    p, y = np.array([0.1, 0.9, 0.5]), np.array([0.0, 1.0, 1.0])
    ref = np.array([0.2, 0.6, np.nan])
    got = cal.brier_difference(p, y, np.array([0, 1, 1]), 2, ref)
    assert np.isclose(got(np.array([1, 1])),
                      (0.2 ** 2 + 0.4 ** 2) / 2 - (0.1 ** 2 + 0.1 ** 2) / 2)
    assert got(np.array([2, 0])) == 0.2 ** 2 - 0.1 ** 2


def test_intervals_resample_whole_hospitals():
    """The same interval from a plain loop that copies hospitals' records."""
    p, y, site = sample(600, 12)
    n_sites = 12
    lo, hi = cal.interval(cal.calibration_error(p, y, site, n_sites), site,
                          n_sites, np.random.default_rng(1))
    rng, draws = np.random.default_rng(1), []
    for _ in range(cal.N_BOOT):
        rows = np.concatenate([np.flatnonzero(site == s)
                               for s in rng.integers(0, n_sites, n_sites)])
        bins = cal.curve(p[rows], y[rows])
        draws.append(sum(b["n"] * abs(b["mean_predicted"] - b["observed"])
                         for b in bins if b["n"]) / len(rows))
    assert np.allclose([lo, hi], np.quantile(draws, [0.025, 0.975]))


def test_no_interval_from_few_hospitals_or_a_failed_fit():
    rng = np.random.default_rng(0)
    assert cal.interval(lambda t: 1.0, np.arange(9), 9, rng) is None
    assert cal.interval(lambda t: np.nan, np.arange(12), 12, rng) is None
    assert cal.interval(lambda t: None, np.arange(12), 12, rng) is None


def test_the_whole_panel():
    rng = np.random.default_rng(2)
    cohort = draw_cohort(SimConfig(), 60, rng)
    head = fit_head(split_sites(cohort, rng)[0])
    target = draw_cohort(SimConfig(), 12, rng, site_label_prefix="t")
    answered = head.score(target.x) >= 0.85
    ref = np.where(rng.random(target.n) < 0.8, 0.1, np.nan)
    got = cal.panel(head, target, answered, ref)
    wrong = head.predict(target.x) != target.y
    assert got["skill"]["answered"]["model_error_rate"] == round(
        wrong[answered].mean(), 6)
    assert got["composition"]["all"]["n"] == target.n
    assert got["calibration"]["answered"]["ci"] is not None
    assert json.dumps(got, allow_nan=False) == json.dumps(
        cal.panel(head, target, answered, ref), allow_nan=False)

    nothing = cal.panel(head, target, np.zeros(target.n, bool), ref)
    assert nothing["ece"]["answered"] == dict(ece=None, ci=None)
    assert nothing["brier"]["reference"]["brier_difference"] is None
