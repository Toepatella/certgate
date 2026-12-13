"""The eICU analysis on mock data: honest outcomes, no record-level output, and the
pre-declared failure criteria.
"""

import csv
import json
import os
from collections import Counter

import numpy as np
import pytest

from certgate import reliability as rp
from certgate.constants import ALPHA_LADDER
from certgate.harness import hard_violation
from certgate.model import fit_head
from certgate.pipeline import run_certgate
from certgate.report import render_text
from experiments import eicu_etl as etl
from experiments import run_eicu

from _eicu_helpers import _assert_honest, mock_small, pipeline_small


def test_smoke_end_to_end_reaches_an_honest_outcome(pipeline_small):
    """The whole path on the pooled target arm, plus one per-hospital pool."""
    rep, ctx = pipeline_small["rep"], pipeline_small
    outcome = _assert_honest(rep, ctx)
    assert outcome in ("certified", "declined")
    assert rep["reason"] is None                   # the pooled arm is not gated
    assert [r["alpha"] for r in rep["certified"]] == list(ALPHA_LADDER)
    assert all(r["status"] in ("certified", "declined") for r in rep["certified"])

    # target identity is validated and bound, K = 24 >= BBSE_MIN_TARGET_SITES
    assert "target_site_id" in rep["provenance"]["input_hashes"]
    assert "target_site_labels" in rep["provenance"]["input_hashes"]
    assert rep["diagnostic"]["target_site_id_supplied"] is True
    assert len(set(ctx["tgt_sites"])) == etl.EICU_N_TARGET_SITES
    assert ctx["target"].x.dtype == np.float64
    assert np.isfinite(ctx["target"].x).all()

    # ---- per-hospital arm: target_site_id supplied even though K == 1 ----
    site, _n = Counter(ctx["tgt_sites"]).most_common(1)[0]
    rows = np.array([i for i in ctx["idx"]["target"]
                     if ctx["site_raw"][i] == site], dtype=int)
    rep1 = run_certgate(ctx["train"], ctx["aux"], ctx["cal"], ctx["x"][rows],
                        target_label=site,
                        target_site_id=[ctx["site_raw"][i] for i in rows],
                        oracle_target_y=ctx["y_bool"][rows])
    assert rep1["reason"] in (None, "pool-too-small")
    assert sum(rep1["decline_partition"].values()) == len(rows)
    assert rep1["diagnostic"]["target_site_id_supplied"] is True
    assert "[partition]" in render_text(rep1)
    if rep1["operative"] is not None:
        head = fit_head(ctx["train"])
        err = head.predict(ctx["x"][rows]) != ctx["y_bool"][rows]
        assert not hard_violation(err[rep1["answered_mask"]],
                                  rep1["operative"]["alpha"])


def test_the_honesty_assertion_fires_on_a_bad_certificate(pipeline_small):
    """The honesty check must not be dead code."""
    ctx = pipeline_small
    head = fit_head(ctx["train"])
    err = head.predict(ctx["target"].x) != ctx["target"].y
    n = ctx["target"].n
    assert int(err.sum()) >= 10, "need a non-trivial error set to violate with"

    def _rep(answered):
        k = int(answered.sum())
        return dict(
            target_label="synthetic-probe", reason=None, certified=[],
            operative=dict(alpha=0.10, tau=0.9, tau_idx=0,
                           deploy_mode="baseline", modes=["baseline"]),
            estimated=None,
            diagnostic=dict(coverage=k / n, n_cal_carrying=63),
            decline_partition={"answered": k, "below_tau": n - k, "failsafe": 0,
                               "pool-too-small": 0, "insufficient-clusters": 0},
            answered_mask=answered, provenance={})

    with pytest.raises(AssertionError):
        _assert_honest(_rep(err), ctx)               # answers only its mistakes
    assert _assert_honest(_rep(~err), ctx) == "certified"


@pytest.fixture(scope="module")
def mock_certified_run(tmp_path_factory, mock_small):
    """One quick run_certification on the always-on corpus, run once."""
    out = str(tmp_path_factory.mktemp("eicu_panel_run") / "out")
    private = str(tmp_path_factory.mktemp("eicu_panel_private"))
    payload = run_eicu.run_certification(mock_small["dir"], out,
                                         replicates=1, quick=True,
                                         verbose=False, private_out=private)
    return dict(out=out, payload=payload, private=private)


def _reject_json_constant(token):
    raise AssertionError(f"non-finite JSON constant {token!r} in the panel")


def test_panel_gate_is_the_deployed_mask_not_a_rounded_tau(pipeline_small):
    """The certified branch of the eICU panel call, unreachable on the mock."""
    ctx = pipeline_small
    head = fit_head(ctx["train"])
    target = ctx["target"]
    scores = head.score(target.x)
    # an actual score value, so nudging tau up by one ulp is guaranteed to drop
    # at least that record out of the answered set
    tau = float(np.sort(scores)[scores.size // 3])

    panel = rp.panel_from_head(head, target.x, target.y, target.site_id, tau,
                               n_boot=32)
    assert panel["counts"]["n_answered"] == int((scores >= tau).sum())
    assert panel["counts"]["n_answered"] > 0

    # the same call with the deployed mask supplied is identical, not merely close
    same = rp.panel_from_head(head, target.x, target.y, target.site_id, tau,
                              answered_mask=(scores >= tau), n_boot=32)
    assert same == panel

    # a mask built at a tau that rounds to a different set is refused
    bad = scores >= float(np.nextafter(tau, 1.0))
    assert not np.array_equal(bad, scores >= tau)
    with pytest.raises(rp.PanelError, match="deployed-mask-mismatch"):
        rp.panel_from_head(head, target.x, target.y, target.site_id, tau,
                           answered_mask=bad, n_boot=32)


def test_a_panel_error_costs_a_diagnostic_and_never_the_certificate(
        tmp_path, monkeypatch, capsys, mock_small):
    """The guard itself: the catch around the panel call."""
    calls = []

    def _boom(*args, **kwargs):
        calls.append(len(calls))
        raise rp.PanelError("planted-panel-failure (RP-8 regression probe)")

    monkeypatch.setattr(run_eicu.rp, "panel_from_head", _boom)

    out = str(tmp_path / "rp8")
    payload = run_eicu.run_certification(mock_small["dir"], out,
                                         replicates=1, quick=False,
                                         verbose=False)
    assert calls == [0], "the planted failure must be reached exactly once"

    # (a) the certified run completed and its own artifacts are all there
    for name in ("EICU_pooled.csv", "EICU_hospital_summary.json",
                 "EICU_diagnostics.json", "EICU_certificate.json",
                 "EICU-SUMMARY.md"):
        assert os.path.exists(os.path.join(out, name)), name
    # no per-hospital table or scatter is written unless a private place is named
    assert not [f for f in os.listdir(out) if "per_site" in f]
    assert payload["pooled"]["replicates"] == 1
    for alpha in ALPHA_LADDER:
        # every rung was still evaluated for the replicate whose panel died
        assert payload["pooled"]["rungs"][str(float(alpha))][
            "n_replicates"] == 1

    # (b) the swallow is not silent: warnings and stderr, naming the replicate
    diag = json.load(open(os.path.join(out, "EICU_diagnostics.json"),
                          encoding="utf-8"))
    skips = [w for w in diag["warnings"] if "[MEASURE] RP-8" in w]
    assert len(skips) == 1, diag["warnings"]
    assert "SKIPPED for replicate 0" in skips[0]
    assert "planted-panel-failure" in skips[0]
    assert "unaffected" in skips[0]
    assert skips == [w for w in payload["pooled"]["warnings"]
                     if "[MEASURE] RP-8" in w]
    assert "[MEASURE] RP-8" in capsys.readouterr().err
    # the POST-HOC label still rides along: the label is unconditional, the
    # panel is not
    assert rp.POST_HOC_LABEL in diag["warnings"]

    # (c) the shortfall is arithmetic, the
    # no-panel note is true of the case that produced it, and the summary still
    # parses with every certification section present and in frozen order
    block = payload["reliability"]
    assert block["n_panels"] == 0 < block["replicates"] == 1
    assert block["post_hoc"] == rp.POST_HOC_LABEL
    # one replicate ran here, and was certified; only its panel is missing. The
    # note must cover the case that produced it and point at the warnings that
    # explain it, rather than claiming the arm ran zero replicates.
    note = " ".join(block["note"].split())
    assert "replicates = 1" in note
    assert "EVERY replicate's panel was SKIPPED under RP-8" in note
    assert "[MEASURE] RP-8" in note
    for key in ("ece_answered", "brier_difference", "consistency"):
        assert key not in block, f"{key} claims a statistic no panel produced"

    path = os.path.join(out, "EICU-SUMMARY.md")
    sections = run_eicu._existing_summary_blocks(path)
    expected = [s for s in run_eicu.EICU_SUMMARY_SECTIONS
                if s in run_eicu._certification_blocks(payload)]
    assert list(sections) == expected == ["EICU-POOLED", "EICU-PERSITE",
                                          "EICU-COMPARATOR",
                                          "EICU-RELIABILITY",
                                          "EICU-SUBGROUPS"]
    for name, rendered in sections.items():
        body = json.loads(rendered.strip().removeprefix("```json")
                          .removesuffix("```"))
        assert body["_run"]["replicates"] == 1, name
    assert json.loads(sections["EICU-RELIABILITY"].strip()
                      .removeprefix("```json").removesuffix("```"))[
        "n_panels"] == 0

    # the panel file is still written, empty, so a reader sees it was skipped
    doc = json.loads(open(os.path.join(out, "EICU_reliability_panel.json"),
                          encoding="utf-8").read(),
                     parse_constant=_reject_json_constant)
    assert doc["panels"] == []
    assert doc["post_hoc"] == rp.POST_HOC_LABEL
    csv_path = os.path.join(out, "EICU_reliability.csv")
    rows = list(csv.DictReader(open(csv_path, encoding="ascii")))
    assert rows == []
    assert list(csv.reader(open(csv_path, encoding="ascii")))[0] == (
        ["post_hoc", "replicate", "arm"] + list(rp.PANEL_RELIABILITY_FIELDS))


def test_run_eicu_refuses_record_level_output():
    """Every write goes through the record-level refusal."""
    for payload in (
        {"stay_id": [1, 2, 3]},
        {"summary": {"per_site": {"site_raw": ["hosp-1"]}}},
        {"answered_mask": [True, False]},
        {"comparator_predicted_mortality": [0.1]},
        {"split_idx": {"train": [0]}},
        {"rows": list(range(run_eicu.EICU_MAX_OUTPUT_LEN + 1))},
        {"rows": np.zeros(run_eicu.EICU_MAX_OUTPUT_LEN + 1)},
    ):
        with pytest.raises(etl.EicuError, match="record-level-output"):
            run_eicu.assert_aggregate_only(payload, "test")

    assert run_eicu.EICU_MAX_OUTPUT_LEN == 512
    # an aggregate payload of the shape the runner actually writes passes
    run_eicu.assert_aggregate_only(
        {"alpha": 0.1, "coverage": 0.72, "per_site": [{"site": "hosp-1",
                                                       "n_answered": 40}],
         "attrition": [{"step": s, "n_stays": 1, "n_sites": 1}
                       for s in etl.EICU_ATTRITION_STEPS]}, "test")


def _is_scalar_or_none(v):
    return v is None or isinstance(v, (bool, int, float, str))


def test_mock_run_appends_the_comparator_and_per_site_columns(
        mock_certified_run):
    """The two CSVs gain APPENDED columns; the frozen columns lead unchanged."""
    out = mock_certified_run["out"]
    with open(os.path.join(out, "EICU_comparator.csv"), encoding="ascii") as fh:
        rows = list(csv.DictReader(fh))
        header = list(rows[0]) if rows else None
    frozen = ["replicate", "alpha", "n_answered", "certgate_answered_err",
              "apache_iva_brier_answered", "apache_iva_auc_answered",
              "n_apache_available"]
    appended = ["head_auc_pool", "head_brier_pool", "head_auc_answered",
                "head_brier_answered", "apache_iva_auc_pool",
                "apache_iva_brier_pool", "n_apache_available_pool"]
    assert header == frozen + appended
    assert len(rows) == len(ALPHA_LADDER)
    for r in rows:
        # whole-pool scores exist whether or not the rung certified
        assert 0.0 <= float(r["head_auc_pool"]) <= 1.0
        assert 0.0 <= float(r["head_brier_pool"]) <= 1.0
        assert int(r["n_apache_available_pool"]) >= int(r["n_apache_available"])
        # answered-set scores are empty on a declined rung, never 0.0
        assert r["head_auc_answered"] == "" and r["head_brier_answered"] == ""
        if int(r["n_apache_available_pool"]):
            assert 0.0 <= float(r["apache_iva_brier_pool"]) <= 1.0
    comp = mock_certified_run["payload"]["comparator"]
    for rung in comp["rungs"].values():
        for k in ("mean_head_auc_pool", "mean_head_brier_pool",
                  "mean_head_auc_answered", "mean_head_brier_answered",
                  "mean_apache_iva_auc_pool", "mean_apache_iva_brier_pool",
                  "apache_available_share_pool", "n_rows_pool"):
            assert k in rung and _is_scalar_or_none(rung[k]), k
        assert rung["mean_head_auc_pool"] is not None
        assert rung["mean_head_auc_answered"] is None
        assert "EVERY held-out stay" in rung["pool_note"]

    assert not os.path.exists(os.path.join(out, "EICU_per_site.csv"))
    with open(os.path.join(mock_certified_run["private"], "EICU_per_site.csv"),
              encoding="ascii") as fh:
        rows = list(csv.DictReader(fh))
    assert list(rows[0])[-1] == "share_75plus"
    assert list(rows[0])[:17] == [
        "replicate", "arm", "site", "alpha", "n_target", "reason",
        "certified", "tau", "coverage", "n_answered", "answered_err_rate",
        "hard", "numbedscategory", "teachingstatus", "region", "aps_coverage",
        "apv_coverage"]
    shares = [float(r["share_75plus"]) for r in rows if r["share_75plus"]]
    assert shares and all(0.0 <= s <= 1.0 for s in shares)
    per_site = mock_certified_run["payload"]["per_site"]
    for rung in per_site["rungs"].values():
        assert "share_75plus_vs_answered_err_spearman" in rung
        assert _is_scalar_or_none(rung["share_75plus_vs_answered_err_spearman"])
        assert isinstance(rung["n_pools_in_spearman"], int)
        assert "not" in rung["share_75plus_note"]      # non-independence stated


def test_subgroup_masks_read_the_presence_column_not_a_one_hot_prefix():
    names = ["age", "age__missing", "aps_present", "gender=Female",
             "gender=Male"]
    x = np.array([[70.0, 0, 1.0, 1, 0],
                  [80.0, 0, 0.0, 0, 1],
                  [40.0, 1, 1.0, 1, 0]])
    masks = run_eicu._subgroup_masks(x, names)
    assert masks["aps_present"]["present"].tolist() == [True, False, True]
    assert masks["aps_present"]["absent"].tolist() == [False, True, False]
    # every level of the new dim is a partition of the rows
    assert (masks["aps_present"]["present"]
            | masks["aps_present"]["absent"]).all()


def test_los_under_24h_row_counts_add_up():
    los = np.array([3.0, 30.0, np.nan, 12.0, 48.0, -2.0])
    y = np.array([True, False, True, True, False, False])
    ans = np.array([True, True, False, False, True, True])
    row = run_eicu._los_under_24h_row(los, y, ans, 3, 0.10)
    assert row == dict(replicate=3, operative_alpha=0.10, n_pool=6,
                       n_deaths_pool=3, n_los_unavailable_pool=1,
                       n_lt_24h_pool=3, n_deaths_lt_24h_pool=2,
                       n_answered=4, n_declined=2, n_lt_24h_answered=2,
                       n_lt_24h_declined=1, n_deaths_lt_24h_declined=1)
    # no certified rung: the pool counts stand, the halves are None
    row = run_eicu._los_under_24h_row(los, y, None, 0, None)
    assert row["n_lt_24h_pool"] == 3 and row["n_answered"] is None
    for v in row.values():
        assert _is_scalar_or_none(v)
    run_eicu.assert_aggregate_only(row, "los-row")


def test_run_eicu_cli_requires_out(tmp_path):
    """--out has no default any more: the old default was experiments/out/,
    the frozen release directory, and the summary + provenance are written in
    a finally: block even on --preflight. A forgotten flag must fail loudly
    before anything is opened."""
    with pytest.raises(SystemExit) as info:
        run_eicu.main(["--data", str(tmp_path), "--preflight"])
    assert info.value.code == 2                      # argparse usage error
    assert not any(p.name.startswith("EICU") for p in tmp_path.iterdir())


def test_pooled_rescoring_uses_the_raw_deployed_tau():
    """Re-scoring the pool uses the deployed float64 tau, never its 6 dp copy."""
    import ast
    import inspect

    from certgate.constants import TAU_GRID
    from certgate.model import Head

    tau_dep = float(TAU_GRID[14])
    report = {"reason": None,
              "certified": [dict(alpha=0.1, status="certified", tau=tau_dep,
                                 tau_idx=14, deploy_mode="baseline",
                                 modes=["baseline"], mode_outcomes={})]}
    head = Head(coef=np.array([1.0]), intercept=0.0, mu=np.array([0.0]),
                sd=np.array([1.0]))
    x = np.array([[1.585627263740381], [3.0], [0.1]])
    y = np.array([True, True, False])

    ev = run_eicu._eval_rung(head, report, 0.1, x, y)
    assert ev["tau"] == 0.83 and ev["tau_raw"] == tau_dep
    assert ev["n_answered"] == 1
    assert run_eicu._abstention_ranking(head, x, ev["tau_raw"],
                                        ["f0"])["n_answered"] == 1
    assert run_eicu._abstention_ranking(head, x, ev["tau"],
                                        ["f0"])["n_answered"] == 2

    # every re-scoring call in the runner passes ev["tau_raw"]
    tree = ast.parse(inspect.getsource(run_eicu.run_certification))
    seen = 0
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("rm_on_pool", "per_site_exceed_frac",
                                         "_abstention_ranking")):
            seen += 1
            assert any(isinstance(a, ast.Subscript)
                       and isinstance(a.slice, ast.Constant)
                       and a.slice.value == "tau_raw" for a in node.args), (
                f"{node.func.id} is not called with ev['tau_raw']")
    assert seen == 3


def _fc_row(rep, alpha, *, certified=True, n_target=100, n_answered=80,
            rm_exceed=False, rm_fd_alarm=False, rm_fresh=0.05,
            head_auc_oos=0.70, ablation_drop=0.0, leak_auc_alarm=False,
            leak_ablation_alarm=False):
    return dict(replicate=rep, alpha=alpha, certified=certified,
                n_target=n_target, n_answered=n_answered,
                coverage=(round(n_answered / n_target, 4) if certified
                          else None),
                rm_exceed=rm_exceed, rm_fd_alarm=rm_fd_alarm,
                rm_fresh=rm_fresh, head_auc_oos=head_auc_oos,
                ablation_drop=ablation_drop, leak_auc_alarm=leak_auc_alarm,
                leak_ablation_alarm=leak_ablation_alarm)


def test_failure_criteria_thresholds_strictness_and_operative_row():
    """F-A..F-E compare exact quantities, never a rounded display value."""
    fc = run_eicu._failure_criteria
    sites = {"primary-cohort": 207}

    # F-A: 1/20 exceedances is not > delta = 0.05; 2/20 is
    rows = [_fc_row(r, 0.1, rm_exceed=(r < 1)) for r in range(20)]
    assert fc(rows, sites, 20)["F-A"]["fired"] is False
    rows = [_fc_row(r, 0.1, rm_exceed=(r < 2)) for r in range(20)]
    assert fc(rows, sites, 20)["F-A"]["fired"] is True

    # F-B: mean exact coverage 0.20 holds; 0.1999 and 0.19996 (which the
    # 4 dp display rounds to 0.2) fire
    for n_ans, fires in ((20000, False), (19990, True), (19996, True)):
        rows = [_fc_row(r, 0.1, n_target=100000, n_answered=n_ans)
                for r in range(20)]
        out = fc(rows, sites, 20)["F-B"]
        assert out["fired"] is fires, n_ans
    assert out["mean_operative_coverage"] == 0.2      # display only

    # F-D leg 3: alpha = 0.05, coverage > 0.90 and rm under 0.01 (the flag
    # carries the unrounded comparison; rm_fresh = 0.01 is its 6 dp display)
    for n_ans, fires in ((91, True), (90, False)):
        rows = [_fc_row(0, 0.05, n_answered=n_ans, rm_fd_alarm=True,
                        rm_fresh=0.01)]
        leg = fc(rows, sites, 1)["F-D"]["legs"]["unfalsifiable_success"]
        assert leg["fired"] is fires, n_ans
    rows = [_fc_row(0, 0.05, n_answered=95, rm_fd_alarm=False)]
    assert fc(rows, sites, 1)["F-D"]["fired"] is False

    # F-D legs 1-2 read the probe's own alarm booleans
    for kw, leg_name in (("leak_auc_alarm", "discrimination"),
                         ("leak_ablation_alarm", "missingness_ablation")):
        for on in (True, False):
            rows = [_fc_row(0, 0.1, head_auc_oos=0.90, ablation_drop=0.05,
                            **{kw: on})]
            out = fc(rows, sites, 1)["F-D"]
            assert out["legs"][leg_name]["fired"] is on
            assert out["fired"] is on

    # F-E: below 200 surviving primary-cohort sites
    rows = [_fc_row(0, 0.1)]
    assert fc(rows, {"primary-cohort": 199}, 1)["F-E"]["fired"] is True
    assert fc(rows, {"primary-cohort": 200}, 1)["F-E"]["fired"] is False

    # a replicate certified at both rungs is read at alpha = 0.05
    rows = [_fc_row(0, 0.1, rm_exceed=True, n_answered=90),
            _fc_row(0, 0.05, rm_exceed=False, n_answered=10)]
    out = fc(rows, sites, 1)
    assert out["F-A"]["n_rm_exceed"] == 0
    assert out["F-B"]["mean_operative_coverage"] == 0.1
    assert out["F-B"]["fired"] is True
