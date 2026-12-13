"""The label-shift mode: its intervals, its test at both ends, and its refusals."""
import numpy as np
import pytest

from certgate.data import SimConfig, draw_cohort, split_sites, _logit
from certgate.model import fit_head, Head, _sigmoid
from certgate.validate import Cohort
from certgate.certify import (influence_atoms, walk_order, fixed_sequence_walk,
                              certification_rng)
from certgate.shift import fit_bbse, certify_bbse, BBSEFit
from certgate.constants import (TAU_GRID, M_INFLUENCE, DELTA, MODE_BASELINE,
                                ALPHA_LADDER)

SRC_BASE = 0.095
TGT_BASE = 0.22


def _odds(p):
    return p / (1.0 - p)


def _population_prevalence(base, s_u, n_nodes=200):
    # E_u sigmoid(logit(base) + u), u ~ N(0, s_u^2), by probabilists'
    # Gauss-Hermite: the record-pooled source prevalence BBSE's pi_s
    # estimates, since site sizes are drawn independently of u (the same
    # integral as experiments/label_shift_intervals.population_prevalence).
    x, w = np.polynomial.hermite_e.hermegauss(n_nodes)
    return float((w * _sigmoid(_logit(base) + s_u * x)).sum()
                 / np.sqrt(2.0 * np.pi))


@pytest.fixture(scope="module")
def source():
    """A 260-site source split with a realistic, not near-perfect, head."""
    cfg = SimConfig(sep=1.8)
    rng = np.random.default_rng(20260721)
    src = draw_cohort(cfg, 260, rng)
    train, aux, cal = split_sites(src, rng)
    head = fit_head(train)
    tgt_cfg = SimConfig(sep=1.8, size_lo=2000, size_hi=5000)
    state = rng.bit_generator.state
    tgt = draw_cohort(tgt_cfg, 1, rng, label_base_rate=TGT_BASE,
                      site_label_prefix="tgt")
    # draw_cohort draws the site size, then the site's random effect u_t, then
    # the labels. Replaying that prefix recovers u_t, hence the declared site's
    # own prevalence pi_t; the exact label match fails loudly if the draw
    # order ever changes.
    replay = np.random.default_rng()
    replay.bit_generator.state = state
    replay.normal(tgt_cfg.size_mu, tgt_cfg.size_sigma, 1)
    u_t = float(replay.normal(0.0, tgt_cfg.s_u, 1)[0])
    pi_t = float(_sigmoid(_logit(TGT_BASE) + u_t))
    assert np.array_equal(replay.random(tgt.n) < pi_t, tgt.y)
    return dict(cfg=cfg, head=head, aux=aux, cal=cal, tgt=tgt, pi_t=pi_t)


def _baseline_walk(head, cal, aux, alpha, label):
    score_aux = head.score(aux.x)
    err_aux = head.predict(aux.x) != aux.y
    order = walk_order(influence_atoms(score_aux, err_aux, aux.site_id,
                                       aux.n_sites, TAU_GRID, alpha,
                                       M_INFLUENCE))
    score_cal = head.score(cal.x)
    err_cal = head.predict(cal.x) != cal.y
    atoms = influence_atoms(score_cal, err_cal, cal.site_id, cal.n_sites,
                            TAU_GRID, alpha, M_INFLUENCE)
    return fixed_sequence_walk(atoms, order, alpha, DELTA, TAU_GRID,
                              rng=certification_rng(alpha, MODE_BASELINE, label))


def test_pure_label_shift_falsifiability_and_bbse(source):
    head, aux, cal, tgt = (source[k] for k in ("head", "aux", "cal", "tgt"))
    alpha = 0.10

    # 1. the BBSE rho interval must cover the true odds ratio: the declared
    # site's own prevalence pi_t against the record-pooled source prevalence,
    # the two quantities the single-site box is fitted to. The nominal
    # odds(TGT_BASE) / odds(SRC_BASE) = 2.687 is neither; on this draw
    # u_t = -0.257 and the truth is 1.886.
    fit = fit_bbse(head, aux, tgt.x, np.random.default_rng(7))
    assert not fit.declined
    pi_s = _population_prevalence(SRC_BASE, source["cfg"].s_u)
    rho_true = _odds(source["pi_t"]) / _odds(pi_s)
    assert fit.rho_lo <= rho_true <= fit.rho_hi

    # 2. falsifiability: verify the shift moves the answered risk above alpha.
    certified, deployed = _baseline_walk(head, cal, aux, alpha, "tgt")
    assert deployed is not None                            # baseline certifies
    tau = TAU_GRID[deployed]
    ans_t = head.score(tgt.x) >= tau
    err_t = head.predict(tgt.x) != tgt.y
    target_risk = err_t[ans_t].mean()
    assert target_risk > alpha                             # ... and violates

    # 3. BBSE certifies or declines. Any certificate it does issue on this
    # draw must not be a certify-and-violate. Audit V6 found the old
    # reason-in-domain assertion vacuous: the set was certify_bbse's complete
    # return domain, so the predicate was identically true.
    from certgate.harness import hard_violation
    rb = certify_bbse(head, fit, cal, alpha)
    if rb["reason"] is None:
        ans_b = head.score(tgt.x) >= rb["tau"]
        assert not hard_violation(err_t[ans_b], alpha)
    else:
        # a decline issues nothing, so the certified fields must be empty
        assert rb["tau"] is None and rb["tau_idx"] is None
        assert rb["certified"] == []


def test_weak_head_ill_conditioned(source):
    """A near-constant head cannot separate the classes, so c1 - c0 collapses
    below BBSE_GAP_FLOOR and the fit is ill-conditioned."""
    head, aux, tgt = source["head"], source["aux"], source["tgt"]
    d = source["cfg"].d
    weak = Head(coef=np.zeros(d), intercept=-0.2, mu=np.zeros(d),
                sd=np.ones(d))
    fit = fit_bbse(weak, aux, tgt.x, np.random.default_rng(2))
    assert fit.declined and fit.reason == "bbse-ill-conditioned"


def test_q_t_outside_box_misspecified(source):
    """q_t forced above the box's [c0_lo, c1_hi] range is misspecified: the
    implied prevalence falls outside (0, 1)."""
    head, aux = source["head"], source["aux"]
    d = source["cfg"].d
    v = source["cfg"].direction()
    rng = np.random.default_rng(5)
    tgt_pos = np.tile(6.0 * v, (400, 1)) + rng.normal(0, 0.1, (400, d))
    assert head.predict(tgt_pos).mean() > 0.99             # q_t ~ 1
    fit = fit_bbse(head, aux, tgt_pos, np.random.default_rng(3))
    assert fit.declined and fit.reason == "bbse-misspecified"


def test_dual_endpoint_soundness_straddling_rho_one():
    """Testing both endpoints of a rho interval covers every interior rho."""
    rng = np.random.default_rng(0)
    n = 4000
    site_id = rng.integers(0, 40, n)
    score = rng.random(n) * 0.5 + 0.5
    err = rng.random(n) < 0.1
    y = rng.random(n) < 0.2
    alpha = 0.05
    tau = np.array([0.6])
    rhos = np.array([0.5, 0.75, 1.0, 1.25, 1.5])   # equally spaced, straddles 1
    means = np.array([
        influence_atoms(score, err, site_id, 40, tau, alpha, 100,
                        weights=np.where(y, r, 1.0), wmax=max(1.0, r)).mean()
        for r in rhos])
    sign_carrier = (means - alpha) * np.maximum(1.0, rhos)   # == A + rho*B
    assert np.abs(np.diff(sign_carrier, 2)).max() < 1e-12    # affine in rho
    # the raw atom mean must show the kink, which guards against re-documenting
    # the old, false "atom mean is affine across rho=1" justification
    assert np.abs(np.diff(means, 2)).max() > 1e-6


def _flat_cohort(n_sites, n_pos_err, n_pos_ok, n_neg_err, n_neg_ok):
    """A d=1 cohort of n_sites identical sites for the identity head."""
    per = ([(-0.5, True)] * n_pos_err      # y=1 predicted 0 -> error
           + [(+0.5, True)] * n_pos_ok    # y=1 predicted 1 -> correct
           + [(+0.5, False)] * n_neg_err  # y=0 predicted 1 -> error
           + [(-0.5, False)] * n_neg_ok)  # y=0 predicted 0 -> correct
    x = np.tile(np.array([p[0] for p in per], dtype=np.float64), n_sites)
    y = np.tile(np.array([p[1] for p in per], dtype=bool), n_sites)
    site_id = np.repeat(np.arange(n_sites, dtype=np.int64), len(per))
    return Cohort(x=x.reshape(-1, 1), y=y, site_id=site_id,
                  site_labels=tuple(f"d{s}" for s in range(n_sites)))


def _manual_fit(rho_lo, rho_hi, order=(0,)):
    """Hand-built non-declined BBSEFit with an explicit walk order."""
    return BBSEFit(declined=False, reason="", rho_lo=rho_lo, rho_hi=rho_hi,
                   rho_point=(rho_lo + rho_hi) / 2.0, diagnostics={},
                   walk_orders={a: np.array(list(order))
                                for a in ALPHA_LADDER})


def test_dual_endpoint_loop_requires_both_endpoints():
    """The dual-endpoint loop itself, not just the R1 math behind it."""
    head = Head(coef=np.array([1.0]), intercept=0.0, mu=np.zeros(1),
                sd=np.ones(1))
    alpha = 0.10
    n_sites = 200

    # A: errors sit on positives (weight rho), so weighted answered risk rises
    #    with rho: rho=0.2 favorable (risk ~0.010), rho=3.0 poisonous (~0.136).
    cal_a = _flat_cohort(n_sites, n_pos_err=5, n_pos_ok=0,
                         n_neg_err=0, n_neg_ok=95)
    # B: errors sit on negatives (weight 1) under a large correct positive
    #    mass (weight rho), so risk falls with rho: rho=0.2 poisonous (~0.114),
    #    rho=3.0 favorable (~0.021).
    cal_b = _flat_cohort(n_sites, n_pos_err=0, n_pos_ok=70,
                         n_neg_err=5, n_neg_ok=25)

    for cal, favorable in ((cal_a, 0.2), (cal_b, 3.0)):
        r = certify_bbse(head, _manual_fit(0.2, 3.0), cal, alpha)
        assert r["reason"] == "failsafe"
        assert r["tau_idx"] is None and r["certified"] == []
        r_ok = certify_bbse(head, _manual_fit(favorable, favorable), cal,
                            alpha)
        assert r_ok["reason"] is None and r_ok["tau_idx"] == 0


def test_empty_target_declines(source):
    """An empty target pool must decline loudly as bbse-empty-target, never
    flow a NaN q_t through NaN-blind gates into an opaque downstream error."""
    from certgate.shift import fit_bbse
    head, aux = source["head"], source["aux"]
    d = source["cfg"].d
    fit = fit_bbse(head, aux, np.empty((0, d)), np.random.default_rng(9))
    assert fit.declined and fit.reason == "bbse-empty-target"


def test_few_target_sites_decline_bbse_target_clustering(source):
    """2 <= K < BBSE_MIN_TARGET_SITES target sites must decline, never pretend."""
    from certgate.shift import fit_bbse
    from certgate.constants import BBSE_MIN_TARGET_SITES
    head, aux, tgt = source["head"], source["aux"], source["tgt"]
    n = tgt.n
    for k in (2, 3, BBSE_MIN_TARGET_SITES - 1):
        sid = np.array([f"k{i % k}" for i in range(n)], dtype=object)
        fit = fit_bbse(head, aux, tgt.x, np.random.default_rng(7),
                       target_site_id=sid)
        assert fit.declined and fit.reason == "bbse-target-clustering"
        assert fit.diagnostics["n_target_sites"] == k


def test_multi_site_q_interval_targets_the_site_population():
    """For ten or more declared sites q is the site population's rate."""
    from scipy.special import expit, logit
    from certgate.shift import _q_interval
    from certgate.constants import BBSE_DELTA_CONF, BBSE_BONFERRONI
    lvl = BBSE_DELTA_CONF / BBSE_BONFERRONI
    c0, c1, base, s_u, K, R = 0.02, 0.55, 0.22, 0.5, 10, 200
    x, w = np.polynomial.hermite_e.hermegauss(200)
    q_pop = c0 + (c1 - c0) * float(
        (w * expit(logit(base) + s_u * x)).sum() / w.sum())
    rng = np.random.default_rng(20261029)
    cp_pop = cp_own = boot_pop = 0
    for _ in range(R):
        n = np.clip(np.exp(rng.normal(6.0, 1.1, K)), 20, 5000).astype(int)
        q_site = c0 + (c1 - c0) * expit(logit(base) + rng.normal(0.0, s_u, K))
        sid = np.repeat(np.arange(K), n)
        pred = rng.random(sid.size) < q_site[sid]
        q_own = float((n * q_site).sum() / n.sum())
        lo, hi, _ = _q_interval(pred, None, lvl, rng)
        cp_pop += not (lo <= q_pop <= hi)
        cp_own += not (lo <= q_own <= hi)
        lo, hi, k = _q_interval(pred, sid, lvl, rng)
        assert k == K
        boot_pop += not (lo <= q_pop <= hi)
    assert cp_own / R <= 0.03
    assert cp_pop / R >= 0.30
    assert boot_pop / R <= 0.15


def test_q_ci_is_clopper_pearson_at_the_bonferroni_level(source):
    """The per-parameter level must be BBSE_DELTA_CONF / BBSE_BONFERRONI."""
    from scipy.stats import beta
    from certgate.constants import BBSE_DELTA_CONF, BBSE_BONFERRONI
    head, aux, tgt = source["head"], source["aux"], source["tgt"]
    fit = fit_bbse(head, aux, tgt.x, np.random.default_rng(7))
    assert not fit.declined
    k = int(head.predict(tgt.x).sum())
    n = int(tgt.n)
    lvl = BBSE_DELTA_CONF / BBSE_BONFERRONI
    exp_lo = float(beta.ppf(lvl / 2.0, k, n - k + 1)) if k > 0 else 0.0
    exp_hi = float(beta.ppf(1.0 - lvl / 2.0, k + 1, n - k)) if k < n else 1.0
    q_lo, q_hi = fit.diagnostics["q_ci"]
    assert q_lo == pytest.approx(exp_lo, abs=1e-12)
    assert q_hi == pytest.approx(exp_hi, abs=1e-12)


def test_bootstrap_shortfall_declines_not_reduced_quantile(source, monkeypatch):
    """A bootstrap shortfall must decline, not quantile over a reduced count."""
    import certgate.shift as shift_mod
    head = source["head"]
    tgt = source["tgt"]
    d = source["cfg"].d
    rng = np.random.default_rng(12)
    x = rng.normal(0, 1, (300, d))
    y = np.array([True] * 30 + [False] * 270)    # positives only in site 'a'
    aux10 = Cohort(x=x, y=y,
                   site_id=np.repeat(np.arange(10), 30).astype(np.int64),
                   site_labels=tuple("abcdefghij"))
    monkeypatch.setattr(shift_mod, "BBSE_MIN_AUX_SITES", 0)
    monkeypatch.setattr(shift_mod, "BBSE_BOOT_MAX_ATTEMPTS", 2100)
    fit = fit_bbse(head, aux10, tgt.x, np.random.default_rng(4))
    assert fit.declined and fit.reason == "bbse-degenerate-bootstrap"
    assert fit.diagnostics["n_boot"] < 2000      # the shortfall was real


def test_few_aux_sites_decline_bbse_aux_clustering(source):
    """Fewer than BBSE_MIN_AUX_SITES S_aux sites carrying a positive record,
    or fewer carrying a negative one, declines."""
    from certgate.data import subset_sites
    from certgate.shift import BBSE_MIN_AUX_SITES, bbse_diagnostics
    head, aux, tgt = source["head"], source["aux"], source["tgt"]
    pos = np.bincount(aux.site_id, weights=aux.y.astype(float),
                      minlength=aux.n_sites)
    both = [s for s in range(aux.n_sites) if 0 < pos[s] < aux.site_sizes[s]]
    for k in (1, 3, BBSE_MIN_AUX_SITES - 1):
        fit = fit_bbse(head, subset_sites(aux, both[:k]), tgt.x,
                       np.random.default_rng(7))
        assert fit.declined and fit.reason == "bbse-aux-clustering"
        assert fit.diagnostics["n_boot"] is None     # no resampling work
        assert set(fit.diagnostics) == set(bbse_diagnostics())
    one = subset_sites(aux, both[:1])
    padded = Cohort(x=one.x, y=one.y, site_id=one.site_id,
                    site_labels=one.site_labels + tuple(
                        f"pad{i}" for i in range(BBSE_MIN_AUX_SITES)))
    fit = fit_bbse(head, padded, tgt.x, np.random.default_rng(7))
    assert fit.declined and fit.reason == "bbse-aux-clustering"
    # twelve record-carrying sites, positives in only one: c1 would rest on a
    # single cluster, so the per-class count declines it
    rng = np.random.default_rng(12)
    one_pos = Cohort(x=rng.normal(0, 1, (360, source["cfg"].d)),
                     y=np.array([True] * 30 + [False] * 330),
                     site_id=np.repeat(np.arange(12), 30).astype(np.int64),
                     site_labels=tuple(f"s{i}" for i in range(12)))
    fit = fit_bbse(head, one_pos, tgt.x, np.random.default_rng(7))
    assert fit.declined and fit.reason == "bbse-aux-clustering"
    # the mirror: twelve record-carrying sites, negatives in only one, so
    # eleven carry a positive; c0 would rest on a single cluster, and the
    # negative-side count declines it (a positive-only floor would let this
    # fit run on and decline as ill-conditioned instead)
    rng = np.random.default_rng(13)
    one_neg = Cohort(x=rng.normal(0, 1, (360, source["cfg"].d)),
                     y=np.array([False] * 30 + [True] * 330),
                     site_id=np.repeat(np.arange(12), 30).astype(np.int64),
                     site_labels=tuple(f"n{i}" for i in range(12)))
    fit = fit_bbse(head, one_neg, tgt.x, np.random.default_rng(7))
    assert fit.declined and fit.reason == "bbse-aux-clustering"
    fit = fit_bbse(head, subset_sites(aux, both[:BBSE_MIN_AUX_SITES]), tgt.x,
                   np.random.default_rng(7))
    assert not fit.declined                          # the floor admits ten
