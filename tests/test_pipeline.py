"""run_certgate from end to end: separation of hospitals, confidence spent, refusals."""
import json

import numpy as np
import pytest

from certgate.data import SimConfig, draw_cohort, split_sites
from certgate.validate import Cohort, CohortError
from certgate.pipeline import run_certgate
from certgate.constants import (ALPHA_LADDER, DELTA, BBSE_DELTA_BET, M_INFLUENCE, TAU_GRID)


@pytest.fixture(scope="module")
def in_dist():
    cfg = SimConfig()
    rng = np.random.default_rng(20260721)
    coh = draw_cohort(cfg, 208, rng)
    train, aux, cal = split_sites(coh, rng)
    tgt = draw_cohort(cfg, 1, rng, site_label_prefix="tgt")
    return dict(train=train, aux=aux, cal=cal, tgt=tgt)


def _row(report, alpha):
    return next(r for r in report["certified"] if r["alpha"] == alpha)


def test_end_to_end_certifies_with_coverage(in_dist):
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    rep = run_certgate(tr, ax, ca, tg.x, target_label="t0",
                       oracle_target_y=tg.y)
    row = _row(rep, 0.10)
    assert row["status"] == "certified"
    assert row["coverage"] > 0.5
    # decline partition sums to the target pool size exactly.
    assert sum(rep["decline_partition"].values()) == tg.n


def test_overlapping_cal_train_raises(in_dist):
    tr, ax, tg = in_dist["train"], in_dist["aux"], in_dist["tgt"]
    with pytest.raises(CohortError):
        run_certgate(tr, ax, tr, tg.x)          # cal == train -> label overlap


def test_two_runs_byte_identical_certified_tiers(in_dist):
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    r1 = run_certgate(tr, ax, ca, tg.x, target_label="det")
    r2 = run_certgate(tr, ax, ca, tg.x, target_label="det")
    dump = lambda r: json.dumps(r["certified"], sort_keys=True, default=str)
    assert dump(r1) == dump(r2)


def test_insufficient_clusters_counts_carrying_only(in_dist):
    """Empty sites do not count toward the cluster gate."""
    cfg = SimConfig()
    rng = np.random.default_rng(4)
    sub = draw_cohort(cfg, 45, rng, site_label_prefix="carry")
    labels = sub.site_labels + tuple(f"empty-{i}" for i in range(20))
    cal_gappy = Cohort(x=sub.x, y=sub.y, site_id=sub.site_id,
                       site_labels=labels)
    assert cal_gappy.n_sites == 65
    assert int((cal_gappy.site_sizes > 0).sum()) == 45
    tr = draw_cohort(cfg, 12, rng, site_label_prefix="TR")
    ax = draw_cohort(cfg, 12, rng, site_label_prefix="AX")
    tg = in_dist["tgt"]
    rep = run_certgate(tr, ax, cal_gappy, tg.x, target_label="clust")
    assert rep["reason"] == "insufficient-clusters"
    assert rep["diagnostic"]["n_cal_carrying"] == 45
    assert sum(rep["decline_partition"].values()) == tg.n


def test_pool_too_small(in_dist):
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    rep = run_certgate(tr, ax, ca, tg.x[:5], target_label="small")
    assert rep["reason"] == "pool-too-small"
    assert sum(rep["decline_partition"].values()) == 5
    assert rep["decline_partition"]["pool-too-small"] == 5


def test_baseline_reports_are_target_label_invariant(in_dist):
    """Baseline atoms ignore the target, so its label cannot matter."""
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    reps = [run_certgate(tr, ax, ca, tg.x, target_label=lbl,
                         modes=("baseline",))
            for lbl in ("tgt-0042", "TGT-0042", "st marys")]
    dump = lambda r: json.dumps(r["certified"], sort_keys=True, default=str)
    assert dump(reps[0]) == dump(reps[1]) == dump(reps[2])
    assert reps[0]["operative"] == reps[1]["operative"] == reps[2]["operative"]
    for r in reps[1:]:
        assert np.array_equal(reps[0]["answered_mask"], r["answered_mask"])


def test_delta_accounting_spy(in_dist, monkeypatch):
    """Record every delta actually handed to wsr_reject."""
    import certgate.certify as certify_mod
    import certgate.shift as shift_mod
    from certgate.model import Head
    from certgate.shift import certify_bbse, BBSEFit

    seen = {"certify": set(), "shift": set()}
    real = certify_mod.wsr_reject

    def spy_certify(z, alpha, delta, rng=None):
        seen["certify"].add(delta)
        return real(z, alpha, delta, rng=rng)

    def spy_shift(z, alpha, delta, rng=None):
        seen["shift"].add(delta)
        return real(z, alpha, delta, rng=rng)

    monkeypatch.setattr(certify_mod, "wsr_reject", spy_certify)
    monkeypatch.setattr(shift_mod, "wsr_reject", spy_shift)

    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    run_certgate(tr, ax, ca, tg.x, target_label="spy", modes=("baseline",))
    assert seen["certify"] == {DELTA}

    # drive the BBSE walk deterministically (a fit decline must not let the
    # call-site check silently pass)
    head = Head(coef=np.array([1.0]), intercept=0.0, mu=np.zeros(1),
                sd=np.ones(1))
    n_sites = 60
    x = np.tile(np.array([-0.5] * 95 + [0.5] * 5, dtype=np.float64),
                n_sites).reshape(-1, 1)
    y = np.zeros(60 * 100, dtype=bool)
    sid = np.repeat(np.arange(n_sites, dtype=np.int64), 100)
    cal_flat = Cohort(x=x, y=y, site_id=sid,
                      site_labels=tuple(f"f{s}" for s in range(n_sites)))
    fit = BBSEFit(declined=False, reason="", rho_lo=1.0, rho_hi=1.0,
                  rho_point=1.0, diagnostics={},
                  walk_orders={a: np.array([0]) for a in ALPHA_LADDER})
    certify_bbse(head, fit, cal_flat, 0.10)
    assert seen["shift"] == {BBSE_DELTA_BET}


def test_walk_order_is_aux_derived(in_dist, monkeypatch):
    """The walk order must be the S_aux-derived one."""
    import certgate.pipeline as pl
    from certgate.model import fit_head
    from certgate.certify import influence_atoms, walk_order

    recorded = {}
    real = pl.fixed_sequence_walk

    def spy(atoms, order, alpha, delta, tau_grid, rng=None):
        recorded[alpha] = np.array(order, copy=True)
        return real(atoms, order, alpha, delta, tau_grid, rng=rng)

    monkeypatch.setattr(pl, "fixed_sequence_walk", spy)
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    run_certgate(tr, ax, ca, tg.x, target_label="order", modes=("baseline",))
    head = fit_head(tr)                       # deterministic: same head
    score_aux = head.score(ax.x)
    err_aux = head.predict(ax.x) != ax.y
    for alpha in ALPHA_LADDER:
        expected = walk_order(influence_atoms(score_aux, err_aux, ax.site_id,
                                              ax.n_sites, TAU_GRID, alpha,
                                              M_INFLUENCE))
        assert np.array_equal(recorded[alpha], expected)


def test_target_overlapping_calibration_raises(in_dist):
    """A target that names a calibration site must be refused."""
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    with pytest.raises(CohortError, match="site-disjoint"):
        run_certgate(tr, ax, ca, tg.x, target_label=ca.site_labels[0])
    sid = np.array([ca.site_labels[0]] * tg.n, dtype=object)
    with pytest.raises(CohortError, match="site-disjoint"):
        run_certgate(tr, ax, ca, tg.x, target_label="fresh",
                     target_site_id=sid)


def test_nonfinite_target_raises(in_dist):
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    bad = tg.x.copy()
    bad[0, 0] = np.nan
    with pytest.raises(ValueError, match="nonfinite-features"):
        run_certgate(tr, ax, ca, bad)


def test_target_gates_use_canonical_normal_form(in_dist):
    """The V9 gates use densify_sites' normal form."""
    tr, ax, ca, tg = (in_dist[k] for k in ("train", "aux", "cal", "tgt"))
    a_cal_site = ca.site_labels[0]
    for spelling in (a_cal_site + " ", a_cal_site.upper()):
        with pytest.raises(CohortError, match="site-disjoint"):
            run_certgate(tr, ax, ca, tg.x, target_label=spelling)


def test_bbse_fit_is_target_label_free_and_data_seeded():
    """The BBSE bootstrap seed comes from target data."""
    from certgate.pipeline import _bbse_seed_rng
    x1 = np.arange(24, dtype=np.float64).reshape(6, 4)
    s1 = np.arange(6, dtype=np.int64) % 2
    a = _bbse_seed_rng(x1, s1).standard_normal(8)
    b = _bbse_seed_rng(x1.copy(), s1.copy()).standard_normal(8)
    assert np.allclose(a, b)                       # data-identical -> identical
    x2 = x1.copy(); x2[0, 0] += 1e-9
    assert not np.allclose(a, _bbse_seed_rng(x2, s1).standard_normal(8))
    s2 = s1.copy(); s2[0] = 1 - s2[0]
    assert not np.allclose(a, _bbse_seed_rng(x1, s2).standard_normal(8))
    assert np.allclose(_bbse_seed_rng(x1).standard_normal(8),
                       _bbse_seed_rng(x1, None).standard_normal(8))


def test_feasibility_margin_is_the_record_pooled_proxy(in_dist):
    """The feasibility margin is the record-pooled S_aux proxy, by definition."""
    from certgate.model import fit_head
    from certgate.pipeline import _feasibility
    tr, ax, ca = in_dist["train"], in_dist["aux"], in_dist["cal"]
    head = fit_head(tr)
    score, err = head.score(ax.x), head.predict(ax.x) != ax.y
    eg = float(np.mean(np.minimum(ax.site_sizes, M_INFLUENCE) / M_INFLUENCE))
    n_carry = int((ca.site_sizes > 0).sum())
    for a in ALPHA_LADDER:
        want = max(float((score >= t).mean())
                   * (a - float(err[score >= t].mean())) * eg
                   for t in TAU_GRID if (score >= t).any())
        assert _feasibility(head, ax, a, n_carry)["margin"] == \
            pytest.approx(want, rel=1e-12)
