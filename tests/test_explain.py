"""The ranking of predictors by deferral, and who is answered."""
import numpy as np

from certgate.data import SimConfig, draw_cohort, split_sites
from certgate.explain import cohort_abstention_profile, composition
from certgate.model import Head, fit_head


def _head_and_pool():
    cfg = SimConfig()
    rng = np.random.default_rng(11)
    coh = draw_cohort(cfg, 40, rng)
    train, _, _ = split_sites(coh, rng)
    head = fit_head(train)
    pool = draw_cohort(cfg, 1, rng, site_label_prefix="p")
    return head, pool


def test_composition_bbse_divides_out_the_train_prior():
    """The BBSE view shifts the head's own prior, S_train's, not S_aux's."""
    cfg = SimConfig()
    rng = np.random.default_rng(11)
    train, aux, _ = split_sites(draw_cohort(cfg, 40, rng), rng)
    head = fit_head(train)
    pi_train, pi_aux = float(train.y.mean()), float(aux.y.mean())
    assert abs(pi_train - pi_aux) > 0.01
    odds = lambda p: p / (1.0 - p)
    rho = odds(pi_train) / odds(pi_aux)
    every = np.ones(train.n, dtype=bool)
    bt = composition(head, train.x, every, rho_point=rho, pi_source=pi_aux,
                     pi_train=pi_train)["bbse_true_class"]
    assert abs(bt["odds_multiplier"] - 1.0) < 1e-12
    assert bt["pi_source"] == pi_aux and bt["pi_train"] == pi_train
    assert abs(bt["positive_fraction"]
               - float(head.predict_proba(train.x).mean())) < 1e-12
    assert abs(bt["positive_fraction"] - pi_train) < 1e-3


def test_empty_population_gap_ranking_is_empty():
    """An empty answered or declined population gives an empty ranking."""
    head, pool = _head_and_pool()
    all_answered = np.ones(pool.n, dtype=bool)
    prof = cohort_abstention_profile(head, pool.x, all_answered)
    assert prof["gap_ranking"].size == 0
    assert prof["n_declined"] == 0
    none_answered = np.zeros(pool.n, dtype=bool)
    prof2 = cohort_abstention_profile(head, pool.x, none_answered)
    assert prof2["gap_ranking"].size == 0
    # the mixed case still ranks
    mixed = head.score(pool.x) >= np.median(head.score(pool.x))
    prof3 = cohort_abstention_profile(head, pool.x, mixed)
    assert prof3["gap_ranking"].size == pool.x.shape[1]


def test_the_gap_is_the_difference_in_mean_absolute_contribution():
    """A contribution is the coefficient times the standardised value."""
    head = Head(coef=np.array([0.9, -0.6, 0.35, 1.2]), intercept=-0.4,
                mu=np.array([0.2, 50.0, 7.3, -1.0]),
                sd=np.array([1.0, 12.0, 0.15, 3.0]))
    z = np.random.default_rng(7).standard_normal((400, 4))
    x = head.mu + head.sd * z
    answered = head.score(x) >= 0.75
    got = cohort_abstention_profile(head, x, answered)
    size = np.abs(z * head.coef)
    want = size[answered].mean(axis=0) - size[~answered].mean(axis=0)
    assert np.allclose(got["gap"], want, rtol=0, atol=1e-12)
    assert list(got["gap_ranking"]) == list(np.argsort(-np.abs(want)))
