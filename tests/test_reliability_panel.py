"""The calibration panel (Table S5, Figure S2)."""
import hashlib
import json

import numpy as np
import pytest

from certgate import reliability as rp
from certgate.data import SimConfig, draw_cohort, split_sites, subset_sites
from certgate.explain import composition
from certgate.model import fit_head
from certgate.reliability import PanelError

FAST_N_BOOT = 48
FIXED_TIMESTAMP = "2026-01-01T00:00:00+00:00"
DIGEST = "a" * 64


def fast(**overrides) -> dict:
    """Panel keyword arguments that keep the suite quick and reproducible."""
    kw = {"n_boot": FAST_N_BOOT, "timestamp": FIXED_TIMESTAMP}
    kw.update(overrides)
    return kw


def _clustered(n_sites, per_site, *, seed, spread=0.0):
    """Records nested in sites with an optional site-level random intercept."""
    rng = np.random.default_rng(seed)
    site_id = np.repeat(np.arange(n_sites, dtype=np.int64), per_site)
    offset = rng.normal(0.0, spread, size=n_sites)
    z = rng.normal(-2.0, 1.0, size=n_sites * per_site) + offset[site_id]
    p = 1.0 / (1.0 + np.exp(-z))
    y = rng.random(p.shape) < p
    return p, y.astype(bool), site_id


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


def _calibrated_draw(n, seed, temperature=1.0):
    """Labels from a true probability; scores are that probability re-tempered."""
    rng = np.random.default_rng(seed)
    z_true = rng.normal(-1.2, 1.7, size=n)
    y = rng.random(n) < _sigmoid(z_true)
    return _sigmoid(z_true / temperature), y.astype(bool)


A_P = np.array([0.01, 0.01, 0.01, 0.01, 0.30, 0.30, 0.60, 0.60, 0.80, 1.00,
                0.10, 0.10, 0.90, 0.90])
A_Y = np.array([True, False, False, False, True, False, True, True, True,
                False, False, False, True, True])
A_ANSWERED = np.array([True] * 10 + [False] * 4)
A_SITE = np.array([0, 0, 0, 1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4], dtype=np.int64)

TOL = 1e-6      # the emitted values are rounded to six decimal places


@pytest.fixture(scope="module")
def analytic():
    return rp.selective_reliability_panel(A_P, A_ANSWERED, A_SITE, A_Y,
                                          n_boot=32, timestamp=FIXED_TIMESTAMP)


def test_analytic_fixture_every_number_by_hand(analytic):
    """Every emitted statistic, checked against arithmetic written here."""
    c = analytic["counts"]
    assert c["n_records"] == 14 and c["n_sites"] == 5
    assert c["n_answered"] == 10 and c["n_declined"] == 4
    assert c["coverage"] == pytest.approx(10.0 / 14.0, abs=TOL)
    assert c["n_positive_all"] == 7
    assert c["reference_supplied"] is False
    # answered records touch sites 0,1,2,3; declined records touch sites 3,4
    assert c["n_sites_answered"] == 4 and c["n_sites_declined"] == 2

    bins = analytic["reliability"]["answered"]
    assert len(bins) == 7
    # bin 0: four records at p = 0.01, one positive -> observed 1/4
    assert bins[0]["n"] == 4
    assert bins[0]["mean_predicted"] == pytest.approx(0.01, abs=TOL)
    assert bins[0]["observed"] == pytest.approx(0.25, abs=TOL)
    assert bins[0]["n_sites_carrying"] == 2                     # sites 0 and 1
    assert (bins[0]["lo"], bins[0]["hi"]) == (0.0, 0.02)
    for b in (1, 2, 3, 5):                                       # empty bins
        assert bins[b]["n"] == 0
        assert bins[b]["mean_predicted"] is None
        assert bins[b]["observed"] is None
        assert bins[b]["ci"] is None
        assert bins[b]["ci_status"] == "empty-bin"
    # bin 4: two records at 0.30, one positive
    assert bins[4]["n"] == 2
    assert bins[4]["mean_predicted"] == pytest.approx(0.30, abs=TOL)
    assert bins[4]["observed"] == pytest.approx(0.50, abs=TOL)
    assert bins[4]["n_sites_carrying"] == 1                      # both on site 1
    # bin 6: 0.60, 0.60, 0.80, 1.00 -> mean 0.75; three positives -> 0.75
    assert bins[6]["n"] == 4
    assert bins[6]["mean_predicted"] == pytest.approx(0.75, abs=TOL)
    assert bins[6]["observed"] == pytest.approx(0.75, abs=TOL)
    assert bins[6]["n_sites_carrying"] == 2                      # sites 2 and 3
    assert bins[6]["lo"] == 0.55 and bins[6]["hi"] == 1.0        # sentinel clamped
    assert sum(b["n"] for b in bins) == 10                       # p == 1.0 counted

    dec = analytic["reliability"]["declined"]
    assert dec[3]["n"] == 2 and dec[3]["observed"] == pytest.approx(0.0, abs=TOL)
    assert dec[6]["n"] == 2 and dec[6]["observed"] == pytest.approx(1.0, abs=TOL)
    assert sum(b["n"] for b in dec) == 4

    assert 0.4 * 0.24 + 0.2 * 0.20 == pytest.approx(0.136, abs=1e-12)
    assert analytic["ece"]["answered"]["ece"] == pytest.approx(0.136, abs=TOL)
    assert analytic["ece"]["answered"]["n"] == 10
    assert analytic["ece"]["answered"]["n_bins_nonempty"] == 3
    # declined: (2/4)*|0.10-0.00| + (2/4)*|0.90-1.00| = 0.05 + 0.05 = 0.10
    assert analytic["ece"]["declined"]["ece"] == pytest.approx(0.10, abs=TOL)
    assert analytic["ece"]["declined"]["n_bins_nonempty"] == 2

    terms = [(0.01 - 1.0) ** 2, 0.01 ** 2, 0.01 ** 2, 0.01 ** 2,
             (0.30 - 1.0) ** 2, 0.30 ** 2, (0.60 - 1.0) ** 2, (0.60 - 1.0) ** 2,
             (0.80 - 1.0) ** 2, (1.00 - 0.0) ** 2]
    assert sum(terms) == pytest.approx(2.9204, abs=1e-12)
    assert analytic["brier"]["primary_answered"]["value"] == pytest.approx(
        0.29204, abs=TOL)                                        # 2.9204 / 10
    assert analytic["brier"]["primary_answered"]["n"] == 10
    assert analytic["brier"]["reference"] is None                # explicit null

    s = analytic["skill"]["answered"]
    assert s["n"] == 10 and s["n_positive"] == 5
    assert s["positive_rate"] == pytest.approx(0.5, abs=TOL)
    assert s["model_error_rate"] == pytest.approx(0.3, abs=TOL)
    assert s["constant_predictor_class"] is False   # strict >: a 0.5 tie is negative
    assert s["constant_predictor_error_rate"] == pytest.approx(0.5, abs=TOL)
    assert s["skill_margin"] == pytest.approx(0.2, abs=TOL)      # 0.5 - 0.3
    # declined: yhat = [F,F,T,T] == y -> no disagreement
    d = analytic["skill"]["declined"]
    assert d["model_error_rate"] == pytest.approx(0.0, abs=TOL)
    assert d["skill_margin"] == pytest.approx(0.5, abs=TOL)
    # all: 7 positives of 14 -> baseline 0.5; 3 disagreements of 14
    t = analytic["skill"]["all"]
    assert t["model_error_rate"] == pytest.approx(3.0 / 14.0, abs=TOL)
    assert t["skill_margin"] == pytest.approx(0.285714, abs=TOL)  # 0.5 - 3/14

    con = analytic["skill"]["contrast"]
    assert con["answered_minus_all"] == pytest.approx(-0.085714, abs=TOL)
    assert con["answered_minus_declined"] == pytest.approx(-0.3, abs=TOL)
    assert "n_sites_carrying" not in con      # the only block without that key

    ca = analytic["composition"]["answered"]
    assert ca["n_predicted_positive"] == 4      # 0.60, 0.60, 0.80, 1.00
    assert ca["predicted_positive_fraction"] == pytest.approx(0.4, abs=TOL)
    assert ca["n_observed_positive"] == 5
    cd = analytic["composition"]["declined"]
    assert cd["n_predicted_positive"] == 2      # 0.90, 0.90
    assert cd["predicted_positive_fraction"] == pytest.approx(0.5, abs=TOL)
    ct = analytic["composition"]["all"]
    assert ct["n_predicted_positive"] == 6
    assert ct["predicted_positive_fraction"] == pytest.approx(6.0 / 14.0, abs=TOL)
    assert ca["n"] + cd["n"] == ct["n"]

    cal = analytic["calibration"]["answered"]
    assert cal["status"] == "too-few-records"   # ten answered < IRLS_MIN_RECORDS
    assert cal["slope"] is None and cal["intercept"] is None


def test_an_unbinned_record_is_a_loud_error_not_a_silent_drop():
    """Both consumers raise, naming the first offending index and value."""
    p = np.array([0.1, 0.9, 0.4])
    y = np.array([True, False, True])
    sid = np.zeros(3, dtype=np.int64)
    narrow = (0.0, 0.5, 0.8)            # 0.9 falls outside the span
    for fn in (rp.reliability_curve, rp.expected_calibration_error):
        with pytest.raises(PanelError) as excinfo:
            fn(p, y, sid, 1, digest=DIGEST, scope="answered", bin_edges=narrow,
               n_boot=4)
        assert "p[1]" in str(excinfo.value)
        assert "0.9" in str(excinfo.value)


@pytest.fixture(scope="module")
def head_cohort():
    """A real fitted head over a real multi-site target pool."""
    rng = np.random.default_rng(20260801)
    cfg = SimConfig(d=4, size_mu=4.0, size_sigma=0.4)
    cohort = draw_cohort(cfg, 26, rng)
    train, _aux, cal = split_sites(cohort, rng)
    head = fit_head(train)
    target = subset_sites(cal, np.arange(min(14, cal.n_sites)))
    return head, target


def test_the_binned_quantity_is_predict_proba_not_score(head_cohort):
    head, tgt = head_cohort
    p1 = np.asarray(head.predict_proba(tgt.x), dtype=np.float64)
    conf = np.asarray(head.score(tgt.x), dtype=np.float64)
    tau = 0.8
    answered = conf >= tau

    proba_panel = rp.selective_reliability_panel(
        p1, answered, tgt.site_id, tgt.y, **fast())
    score_panel = rp.selective_reliability_panel(
        conf, answered, tgt.site_id, tgt.y, **fast())

    low = [b for b in proba_panel["reliability"]["answered"] if b["hi"] <= 0.5]
    assert len(low) == 5
    assert low, "the frozen edges must define at least one bin at or below 0.5"
    assert any(b["n"] > 0 for b in low), (
        "predict_proba must populate at least one bin at or below 0.5")
    for b in score_panel["reliability"]["answered"]:
        if b["hi"] <= 0.5:
            assert b["n"] == 0, (
                "score lives in [0.5, 1]: every bin below 0.5 must be empty, "
                "which is what makes a score-fed panel meaningless")
    # and the driver entry point reproduces the predict_proba panel exactly
    via_head = rp.panel_from_head(head, tgt.x, tgt.y, tgt.site_id, tau, **fast())
    assert via_head["input_digest"] == proba_panel["input_digest"]
    assert via_head == proba_panel


def test_panel_from_head_cross_checks_the_deployed_mask(head_cohort):
    head, tgt = head_cohort
    tau = 0.8
    gate = np.asarray(head.score(tgt.x), dtype=np.float64) >= tau

    # (a) mask omitted -> the gate is used
    a = rp.panel_from_head(head, tgt.x, tgt.y, tgt.site_id, tau, **fast())
    assert a["counts"]["n_answered"] == int(gate.sum())

    # (b) correct mask supplied -> no raise, identical panel
    b = rp.panel_from_head(head, tgt.x, tgt.y, tgt.site_id, tau,
                           answered_mask=gate, **fast())
    assert a == b

    # (c) a mask that disagrees at a single record raises, named
    bad = gate.copy()
    bad[int(np.flatnonzero(gate)[0])] = False
    with pytest.raises(PanelError) as excinfo:
        rp.panel_from_head(head, tgt.x, tgt.y, tgt.site_id, tau,
                           answered_mask=bad, **fast())
    assert "deployed-mask-mismatch" in str(excinfo.value)

    # (d) tau_star=None with an all-False mask: the legal no-rung-certified case
    none_mask = np.zeros(tgt.y.shape[0], dtype=bool)
    c = rp.panel_from_head(head, tgt.x, tgt.y, tgt.site_id, None,
                           answered_mask=none_mask, **fast())
    assert c["counts"]["n_answered"] == 0
    assert c["skill"]["answered"]["model_error_rate"] is None
    assert c["skill"]["answered"]["ci_status"] == "undefined-point"
    assert c["brier"]["primary_answered"]["value"] is None
    assert c["brier"]["primary_answered"]["ci_status"] == "undefined-point"
    assert c["skill"]["contrast"]["answered_minus_all"] is None
    json.dumps(c, allow_nan=False)

    # tau_star None and no mask is refused: the panel will not invent a gate
    with pytest.raises(PanelError) as excinfo:
        rp.panel_from_head(head, tgt.x, tgt.y, tgt.site_id, None, **fast())
    assert "no-gate-supplied" in str(excinfo.value)


def _rate_closure(y, order, starts):
    def stat(idx):
        rows = rp.gather_sites(order, starts, idx)
        if rows.size == 0:
            return None
        return (float(y[rows].sum()) / float(rows.size),)
    return stat


def test_bootstrap_replay_matches_an_independent_rng():
    """Replay the contract line by line against an independent generator."""
    n_sites, per_site, n_boot = 30, 20, FAST_N_BOOT
    rng_data = np.random.default_rng(7)
    site_rate = rng_data.random(n_sites)
    site_id = np.repeat(np.arange(n_sites, dtype=np.int64), per_site)
    y = rng_data.random(n_sites * per_site) < site_rate[site_id]
    order, starts = rp.group_by_site(site_id, n_sites)

    out = rp.site_bootstrap_ci(_rate_closure(y, order, starts), ("rate",),
                               n_sites, n_sites,
                               rng=rp.derive_rng(DIGEST, "replay"), n_boot=n_boot)

    replay = rp.derive_rng(DIGEST, "replay")
    values = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        idx = replay.integers(0, n_sites, n_sites)
        rows = rp.gather_sites(order, starts, idx)
        values[b] = y[rows].sum() / rows.size
    lo, hi = np.quantile(values, [0.025, 0.975], method="linear")

    assert out["ci_status"] == "ok"
    assert out["n_boot_valid"] == n_boot and out["n_attempts"] == n_boot
    assert out["ci"]["rate"]["lo"] == pytest.approx(float(lo), abs=1e-12)
    assert out["ci"]["rate"]["hi"] == pytest.approx(float(hi), abs=1e-12)


def test_top_up_or_decline_attempt_arithmetic():
    """Pure closures, no data, exact integers."""
    state = {"i": 0}

    def one_in_five(idx):
        state["i"] += 1
        return None if state["i"] % 5 == 0 else (float(state["i"]),)

    out = rp.site_bootstrap_ci(one_in_five, ("x",), 20, 20,
                               rng=rp.derive_rng(DIGEST, "topup"),
                               n_boot=100, max_attempts=200)
    assert out["ci_status"] == "ok" and out["n_boot_valid"] == 100
    assert out["n_attempts"] == 124          # 1..124, every fifth rejected -> 24

    state2 = {"i": 0}

    def three_in_five(idx):
        state2["i"] += 1
        return None if state2["i"] % 5 in (1, 2, 3) else (float(state2["i"]),)

    out = rp.site_bootstrap_ci(three_in_five, ("x",), 20, 20,
                               rng=rp.derive_rng(DIGEST, "cap"),
                               n_boot=100, max_attempts=200)
    assert out["ci"] is None
    assert out["ci_status"] == "degenerate-resamples"
    assert out["n_attempts"] == 200
    assert out["n_boot_valid"] == 80         # honest count, reported not quantiled

    # the enforced budget is the relation 2 * n_boot, resolved at runtime. The
    # frozen BOOT_MAX_ATTEMPTS is never read.
    out = rp.site_bootstrap_ci(lambda idx: None, ("x",), 20, 20,
                               rng=rp.derive_rng(DIGEST, "budget"), n_boot=73)
    assert out["ci_status"] == "degenerate-resamples"
    assert out["n_attempts"] == 2 * 73


def test_calibration_fit_matches_the_sklearn_reference_implementation():
    """Cross-check the hand-rolled IRLS fit against scikit-learn."""
    from sklearn.linear_model import LogisticRegression
    for seed, temperature in ((101, 1.0), (102, 0.5), (103, 2.0)):
        p, y = _calibrated_draw(20000, seed, temperature)
        fit = rp.fit_calibration_line(p, y)
        assert fit["status"] == "ok", (seed, temperature, fit["status"])
        z = rp.clipped_logit(p).reshape(-1, 1)
        ref = LogisticRegression(C=np.inf, solver="lbfgs",
                                 max_iter=5000, tol=1e-10).fit(z, y)
        assert fit["slope"] == pytest.approx(float(ref.coef_[0][0]), abs=1e-6)
        assert fit["intercept"] == pytest.approx(float(ref.intercept_[0]),
                                                 abs=1e-6)


def test_reference_brier_is_denominator_matched():
    n_sites, per_site = 14, 30
    p, y, site_id = _clustered(n_sites, per_site, seed=31, spread=0.6)
    p_ref = np.clip(p + 0.05, 0.0, 1.0)
    p_ref[np.arange(p.size) % 3 == 0] = np.nan       # a third has no reference

    block = rp.brier_block(p, y, site_id, n_sites, p_ref, digest=DIGEST,
                           n_boot=FAST_N_BOOT)["reference"]
    # one paired statistic from one stream, so the identity is exact
    assert block["brier_difference"] == pytest.approx(
        block["brier_reference"] - block["brier_primary_matched"], abs=1e-12)
    assert block["available_share"] == pytest.approx(
        block["n_available"] / p.size, abs=1e-12)
    assert set(block["ci"]) == {"brier_reference", "brier_primary_matched",
                                "brier_difference"}

    # p_ref None -> an explicit null value, never a missing key
    none_ref = rp.brier_block(p, y, site_id, n_sites, None, digest=DIGEST,
                              n_boot=FAST_N_BOOT)
    assert "reference" in none_ref and none_ref["reference"] is None

    # an all-NaN p_ref -> a fully null reference block, never an empty-slice mean
    allnan = rp.brier_block(p, y, site_id, n_sites, np.full(p.size, np.nan),
                            digest=DIGEST, n_boot=FAST_N_BOOT)["reference"]
    assert allnan["n_available"] == 0
    assert allnan["available_share"] == 0.0
    assert allnan["brier_reference"] is None
    assert allnan["brier_primary_matched"] is None
    assert allnan["brier_difference"] is None
    assert allnan["ci_status"] == "undefined-point"


def test_brier_difference_can_equal_endpoint_difference():
    """Endpoint differencing is typically wider, not strictly wider. Each record's two squared errors sum to one
    constant c, so on every resample reference + matched == c exactly and the
    paired difference is c - 2 * matched. Its percentile interval then equals
    [lo_reference - hi_matched, hi_reference - lo_matched], the differenced
    marginal endpoints, to float noise."""
    rng = np.random.default_rng(20261029)
    n_sites, per_site, c = 16, 25, 0.2
    site_id = np.repeat(np.arange(n_sites, dtype=np.int64), per_site)
    n = site_id.size
    y = rng.random(n) < 0.4
    p = np.where(y, rng.uniform(0.6, 0.9, n), rng.uniform(0.1, 0.4, n))
    err_ref = c - (p - y) ** 2                   # in [0.04, 0.19]
    p_ref = np.where(y, 1.0 - np.sqrt(err_ref), np.sqrt(err_ref))
    assert np.allclose((p_ref - y) ** 2 + (p - y) ** 2, c, atol=1e-15)

    block = rp.brier_block(p, y, site_id, n_sites, p_ref, digest=DIGEST,
                           n_boot=FAST_N_BOOT)["reference"]
    assert block["ci_status"] == "ok"
    ci = block["ci"]
    lo = ci["brier_reference"]["lo"] - ci["brier_primary_matched"]["hi"]
    hi = ci["brier_reference"]["hi"] - ci["brier_primary_matched"]["lo"]
    assert ci["brier_difference"]["lo"] == pytest.approx(lo, abs=1e-12)
    assert ci["brier_difference"]["hi"] == pytest.approx(hi, abs=1e-12)


def _walk(node, path=()):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, path + (key,))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _walk(value, path + (i,))
    else:
        yield path, node


PANEL_DICT_SHA256 = "ad54a42342b708f9ce84bef053807dbca9974ee20f081522ff2590eb828bc6f5"


def _frozen_fixture():
    """180 records over 12 sites, built by pure arithmetic and no RNG."""
    n_sites, per_site = 12, 15
    n = n_sites * per_site
    i = np.arange(n)
    p = ((i * 37) % 100).astype(np.float64) / 100.0
    y = ((i * 13) % 7) < 3
    answered = (i % 3) != 0
    site_id = np.repeat(np.arange(n_sites, dtype=np.int64), per_site)
    p_ref = ((i * 29) % 100).astype(np.float64) / 100.0
    p_ref[i % 5 == 0] = np.nan
    return p, answered.astype(bool), site_id, y.astype(bool), p_ref


def test_panel_dict_digest_pinned():
    p, answered, site_id, y, p_ref = _frozen_fixture()
    panel = rp.selective_reliability_panel(p, answered, site_id, y, p_ref,
                                           n_boot=FAST_N_BOOT,
                                           timestamp=FIXED_TIMESTAMP)
    blob = json.dumps(panel, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    assert hashlib.sha256(blob.encode("utf-8")).hexdigest() == PANEL_DICT_SHA256
    # the fixture exercises the paths that matter: a converged fit, a produced
    # interval and a live reference block. A pin over an all-suppressed panel
    # would lock almost nothing.
    assert panel["calibration"]["answered"]["status"] == "ok"
    assert panel["calibration"]["answered"]["ci_status"] == "ok"
    assert panel["brier"]["reference"]["ci_status"] == "ok"
    assert panel["skill"]["contrast"]["ci_status"] == "ok"


def test_the_answered_model_error_rate_is_certgates_answered_error_rate(head_cohort):
    """DECISION_THRESHOLD = 0.5 coincides with Head.predict's rule."""
    head, tgt = head_cohort
    tau = 0.8
    answered = np.asarray(head.score(tgt.x), dtype=np.float64) >= tau
    panel = rp.panel_from_head(head, tgt.x, tgt.y, tgt.site_id, tau,
                               answered_mask=answered, **fast())
    direct = float((np.asarray(head.predict(tgt.x), dtype=bool)[answered]
                    != np.asarray(tgt.y, dtype=bool)[answered]).mean())
    assert panel["skill"]["answered"]["model_error_rate"] == \
        pytest.approx(direct, abs=1e-6)


def test_panel_payload_passes_the_eicu_compliance_gate():
    """Aggregate-only by construction is not an exemption from the gate."""
    from experiments.run_eicu import (EICU_FORBIDDEN_OUT_KEYS,
                                      EICU_MAX_OUTPUT_LEN, _json_ready,
                                      assert_aggregate_only)

    n_sites, per_site = 24, 40
    p, y, site_id = _clustered(n_sites, per_site, seed=51, spread=0.5)
    answered = p < 0.25
    answered[0] = True
    answered[-1] = False
    p_ref = np.clip(p + 0.02, 0.0, 1.0)
    p_ref[np.arange(p.size) % 4 == 0] = np.nan
    panel = rp.selective_reliability_panel(p, answered.astype(bool), site_id, y,
                                           p_ref, **fast())

    payload = {"post_hoc": rp.POST_HOC_LABEL, "arm": "baseline", "replicates": 1,
               "scope": "pooled target arm only",
               "panels": [{"replicate": 0, "arm": "baseline",
                           "operative_alpha": 0.10, **panel}]}
    ready = _json_ready(payload)
    assert_aggregate_only(ready, "test")

    for path, _value in _walk(ready):
        for part in path:
            assert part not in EICU_FORBIDDEN_OUT_KEYS, path

    def _lengths(node):
        if isinstance(node, dict):
            for value in node.values():
                yield from _lengths(value)
        elif isinstance(node, (list, tuple)):
            yield len(node)
            for value in node:
                yield from _lengths(value)

    assert max(_lengths(ready)) <= EICU_MAX_OUTPUT_LEN
    assert max(_lengths(ready)) == len(rp.DEFAULT_BIN_EDGES) == 8
    json.dumps(ready, allow_nan=False)
