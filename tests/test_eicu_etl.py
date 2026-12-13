"""Loading eICU: no leak reaches the predictors, missing codes are handled, and the
cohort rules are the protocol's. Runs on mock data.
"""

import csv
import gzip
import io
import json
import os
import random
import shutil

import numpy as np
import pytest
from sklearn.metrics import roc_auc_score

from certgate.constants import MIN_CAL_CLUSTERS, SPLIT_FRACTIONS
from certgate.model import fit_head
from certgate.validate import Cohort, densify_sites, from_raw, normalized_label
from experiments import eicu_etl as etl
from experiments import eicu_mock as mock
from experiments import run_eicu

from _eicu_helpers import (ALLOW_PATIENT, HEADER_CASE_EXPECTED, KNOWN_LEAKS, LEAK_ABSENCE_RATE, LEAK_AUC_CEILING, NEITHER, PREFLIGHT_KEYS, _aps, _apv, _attrition, _col_of, _deny_bare, _hospital, _int_leaf_sum, _patient, _result, _row_of, _schema_columns, _write_corpus, mock_small, pipeline_small)


def _plant_outcome_correlated_absence(src, dst, rate, seed=7):
    """Copy a corpus, deleting APACHE rows for a fraction of decedents."""
    os.makedirs(dst, exist_ok=True)
    rng = random.Random(seed)
    doomed = set()
    for row in etl.read_table(src, "patient"):
        if (row["hospitaldischargestatus"] or "").strip() == "Expired":
            sid = etl._maybe_int(row["patientunitstayid"])
            if sid is not None and rng.random() < rate:
                doomed.add(sid)
    for table in mock.EICU_MOCK_TABLES:
        sp = etl._resolve_table_path(src, table)
        dp = os.path.join(dst, f"{table}.csv.gz")
        if table not in ("apacheApsVar", "apachePredVar"):
            shutil.copyfile(sp, dp)
            continue
        with open(dp, "wb") as raw:
            gz = gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0)
            fh = io.TextIOWrapper(gz, encoding="utf-8", newline="")
            w = csv.writer(fh, quoting=csv.QUOTE_MINIMAL)
            with gzip.open(sp, "rt", encoding="utf-8-sig", newline="") as f:
                r = csv.reader(f)
                header = next(r)
                w.writerow(header)
                j = [h.strip().lower() for h in header].index("patientunitstayid")
                for row in r:
                    if not row:
                        continue
                    sid = etl._maybe_int(row[j]) if j < len(row) else None
                    if sid in doomed:
                        continue
                    w.writerow(row)
            fh.close()
    assert doomed, "the leak fixture planted nothing"
    return dst


@pytest.fixture(scope="module")
def mock_leak(tmp_path_factory, mock_small):
    """Outcome-correlated APACHE-row absence at LEAK_ABSENCE_RATE."""
    out = str(tmp_path_factory.mktemp("eicu_leak") / "corpus")
    return _plant_outcome_correlated_absence(mock_small["dir"], out,
                                             LEAK_ABSENCE_RATE)


def _plant_column_level_absence(src, dst, rate, seed=11):
    """Copy a corpus, blanking every allowlisted APS cell for some decedents."""
    os.makedirs(dst, exist_ok=True)
    rng = random.Random(seed)
    doomed = set()
    for row in etl.read_table(src, "patient"):
        if (row["hospitaldischargestatus"] or "").strip() == "Expired":
            sid = etl._maybe_int(row["patientunitstayid"])
            if sid is not None and rng.random() < rate:
                doomed.add(sid)
    for table in mock.EICU_MOCK_TABLES:
        sp = etl._resolve_table_path(src, table)
        dp = os.path.join(dst, f"{table}.csv.gz")
        if table != "apacheApsVar":
            shutil.copyfile(sp, dp)
            continue
        with open(dp, "wb") as raw:
            gz = gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0)
            fh = io.TextIOWrapper(gz, encoding="utf-8", newline="")
            w = csv.writer(fh, quoting=csv.QUOTE_MINIMAL)
            with gzip.open(sp, "rt", encoding="utf-8-sig", newline="") as f:
                r = csv.reader(f)
                header = next(r)
                w.writerow(header)
                low = [h.strip().lower() for h in header]
                j = low.index("patientunitstayid")
                blank = [low.index(c) for c in etl.EICU_APS_NUMERIC]
                for row in r:
                    if not row:
                        continue
                    sid = etl._maybe_int(row[j]) if j < len(row) else None
                    if sid in doomed:
                        row = list(row) + [""] * max(0, len(low) - len(row))
                        for b in blank:
                            row[b] = ""
                    w.writerow(row)
            fh.close()
    assert doomed, "the column-level leak fixture planted nothing"
    return dst


@pytest.fixture(scope="module")
def mock_leak_subcap(tmp_path_factory, mock_small):
    """A column-level leak: the rows survive, only the cells go missing."""
    out = str(tmp_path_factory.mktemp("eicu_leak_sub") / "corpus")
    # Calibrated: head AUC 0.705, below EICU_LEAK_AUC_CEILING = 0.90, so the
    # discrimination leg stays silent. Ablation drop +0.106, over the 0.05 cap.
    # Whole-row presence ratio 1.11, unchanged from the clean corpus.
    return _plant_column_level_absence(mock_small["dir"], out, 0.35)


@pytest.fixture(scope="module")
def planted(tmp_path_factory):
    """Sentinel corpus: clean, all -1, all empty string, no APACHE row."""
    dst = str(tmp_path_factory.mktemp("eicu_planted") / "corpus")
    return _write_corpus(dst, {
        "patient": [_patient(1), _patient(2), _patient(3), _patient(4)],
        "hospital": [_hospital(1)],
        "apacheApsVar": [_aps(1, 11), _aps(2, 12, fill="-1"),
                         _aps(3, 13, fill="")],
        "apachePredVar": [_apv(1, 21), _apv(2, 22, fill="-1"),
                          _apv(3, 23, fill="")],
        "apachePatientResult": [_result(1, 31, "IVa", "0.15")],
    })


@pytest.fixture(scope="module")
def planted_dedup(tmp_path_factory):
    """Dedup corpus: IV/IVa preference, duplicate ids, a '-1' probability."""
    dst = str(tmp_path_factory.mktemp("eicu_dedup") / "corpus")
    return _write_corpus(dst, {
        "patient": [_patient(s) for s in (1, 2, 3, 4, 5)],
        "hospital": [_hospital(1)],
        # stay 1 carries a duplicate APS row: min(apacheapsvarid) wins, so the
        # matrix must take heartrate 88, never the 200 on the higher id
        "apacheApsVar": [_aps(1, 11), _aps(1, 99, heartrate="200")],
        "apachePredVar": [_apv(1, 21)],
        "apachePatientResult": [
            _result(1, 10, "IV", "0.11"), _result(1, 11, "IVa", "0.22"),
            _result(2, 20, "IV", "0.33"),
            _result(3, 30, "IVa", "0.44"), _result(3, 29, "IVa", "0.55"),
            _result(4, 40, "IVa", "-1"),
        ],
    })


def test_rank_auc_matches_the_sklearn_reference_implementation():
    """_rank_auc agrees with sklearn's roc_auc_score."""
    rng = np.random.default_rng(11)
    cases = {
        "continuous": (rng.normal(size=400), rng.random(400) < 0.3),
        "heavy_ties": (rng.integers(0, 3, 400).astype(float),
                       rng.random(400) < 0.4),
        "all_tied": (np.full(200, 2.0), rng.random(200) < 0.5),
        "binary_scores": ((rng.random(300) < 0.5).astype(float),
                          rng.random(300) < 0.25),
        "perfectly_separated": (np.arange(100, dtype=float),
                                np.arange(100) >= 50),
    }
    for name, (v, y) in cases.items():
        ours = etl._rank_auc(v, y)
        assert ours == pytest.approx(float(roc_auc_score(y, v)), abs=1e-12), name
    # the absent-class contract sklearn cannot express: None, never a number
    assert etl._rank_auc(np.arange(10.0), np.zeros(10, dtype=bool)) is None
    assert etl._rank_auc(np.arange(10.0), np.ones(10, dtype=bool)) is None


def test_leak_denylist_excludes_every_known_leak_from_features():
    """Every documented leak is denylisted and out of the features."""
    assert len(etl.EICU_LEAK_DENYLIST) == 36
    bare = _deny_bare()
    names = list(etl.FEATURE_NAMES)
    for col in KNOWN_LEAKS:
        assert col in bare, f"{col} is not on EICU_LEAK_DENYLIST"
        for form in (col, f"aps_{col}", f"apv_{col}", f"{col}__missing",
                     f"aps_{col}__missing", f"apv_{col}__missing"):
            assert form not in names, f"leak {form} reached FEATURE_NAMES"
        assert not any(n.startswith(f"{col}=") for n in names), col
    etl.assert_no_leak_columns(names)              # the shipped list is clean


def test_assert_no_leak_columns_raises_when_a_leak_is_reintroduced():
    """Reintroducing a leak in any sanctioned spelling must raise, not warn."""
    names = list(etl.FEATURE_NAMES)
    for reintroduced in ("diedinhospital", "apv_diedinhospital",
                         "apv_diedinhospital__missing",
                         "actualhospitalmortality", "hospitalid",
                         "hospitalid=1", "aps_apachescore"):
        with pytest.raises(etl.EicuError, match="leak-column-in-features"):
            etl.assert_no_leak_columns(names + [reintroduced])


def test_allowlist_and_denylist_are_disjoint_and_jointly_exhaustive():
    """Deny by default, proved structurally."""
    deny = _deny_bare()
    allow = {"patient": ALLOW_PATIENT,
             "hospital": frozenset(),
             "apacheApsVar": frozenset(etl.EICU_APS_NUMERIC),
             "apachePredVar": frozenset(etl.EICU_APV_NUMERIC),
             "apachePatientResult": frozenset()}
    # the allowlist's own names agree with the ETL's numeric tuples
    assert {"age", "admissionheight", "admissionweight"} <= \
        set(etl.EICU_PATIENT_NUMERIC)
    assert "pre_icu_hours" in etl.EICU_PATIENT_NUMERIC   # <- hospitaladmitoffset

    unclassified = {}
    for table in mock.EICU_MOCK_TABLES:
        cols = set(_schema_columns(table))
        a, n = allow[table], NEITHER[table]
        d = cols & deny
        assert not (a & d), f"{table}: allowlisted AND denylisted: {sorted(a & d)}"
        assert not (a & n), f"{table}: allowlisted AND in the neither-bucket"
        assert not (d & n), f"{table}: denylisted AND in the neither-bucket"
        assert a <= cols, f"{table}: allowlist names not in the DDL: {sorted(a - cols)}"
        assert n <= cols, f"{table}: neither-bucket names not in the DDL"
        rest = cols - a - d - n
        if rest:
            unclassified[table] = sorted(rest)
    assert not unclassified, (
        f"columns classified neither as features, leaks, nor keys: "
        f"{unclassified} -- deny by default means every column has a verdict")
    # apachePatientResult and hospital contribute no features (§A.6): the first
    # has 8.65% zero-coverage hospitals, the second is site-constant.
    assert not allow["apachePatientResult"] and not allow["hospital"]


def test_no_leak_reaches_the_matrix_via_implausible_discrimination(
        pipeline_small):
    """A leak announces itself as implausible AUC."""
    train, cal = pipeline_small["train"], pipeline_small["cal"]
    head = fit_head(train)
    auc = roc_auc_score(cal.y, head.predict_proba(cal.x))
    assert 0.0 <= auc <= LEAK_AUC_CEILING, (
        f"out-of-sample AUC {auc:.4f} exceeds the leak ceiling "
        f"{LEAK_AUC_CEILING} -- re-audit EICU_LEAK_DENYLIST and the "
        f"first-stay/dedup logic before reporting any number (F-D)")

    # positive control: an outcome column must be visible to the probe
    leak_train = Cohort(x=np.column_stack([train.x, train.y.astype(np.float64)]),
                        y=train.y, site_id=train.site_id,
                        site_labels=train.site_labels)
    leak_head = fit_head(leak_train)
    leak_auc = roc_auc_score(
        cal.y, leak_head.predict_proba(
            np.column_stack([cal.x, cal.y.astype(np.float64)])))
    assert leak_auc > 0.95, (
        "the AUC probe cannot detect an outcome column and is therefore not a "
        "leak test")
    assert auc < leak_auc


def test_outcome_correlated_apache_absence_is_caught_before_any_certificate(
        mock_leak):
    # 1. preflight measures it and names the raise build_raw will make
    pf = etl.preflight(mock_leak, verbose=False)
    osm = pf["outcome_stratified_missingness"]["aps_present"]
    assert osm["gate_applies"]
    assert osm["prevalence_ratio"] > etl.EICU_MAX_OUTCOME_PREVALENCE_RATIO
    assert any("outcome-informative-missingness" in c
               for c in pf["reference_check"]["invalid_conditions"])
    assert any("E-9" in w for w in pf["warnings"])
    # the ledger's own prevalence collapse, which n_stays alone cannot show
    ledger = {e["step"]: e for e in pf["attrition"]}
    assert (ledger["apache-aps-linked"]["prevalence"]
            < ledger["primary-cohort"]["prevalence"])
    # ... and the LOS diagnostic that separates the site channel from the
    # outcome channel: absent stays are short because they ended
    los = pf["apache_absent_los"]
    assert los["aps_absent"]["n"] > 0 and los["aps_present"]["n"] > 0

    # 2. build_raw refuses to produce a matrix at all
    with pytest.raises(etl.EicuError,
                       match="outcome-informative-missingness"):
        etl.build_raw(mock_leak, verbose=False)

    # 3. the declared escape works and makes the flags information-free
    x, names, meta = etl.build_raw(mock_leak, arm="apache-linked",
                                   verbose=False)
    j = _col_of(names, "aps_present")
    k = _col_of(names, "apv_present")
    assert (x[:, j] == 1.0).all() and (x[:, k] == 1.0).all()
    assert meta["arm"] == "apache-linked"
    # strictly fewer stays than the primary cohort: that is the immortal-time
    # cost, paid explicitly instead of taken silently
    assert 0 < meta["n"] < _attrition(pf)["primary-cohort"]
    # and the flags no longer separate the outcome, because they are constant
    om = meta["outcome_missingness"]["aps_present"]
    assert om["n_absent"] == 0 and not om["gate_applies"]


def test_the_leak_probe_fires_on_a_subtle_leak_not_only_on_the_label(
        mock_leak_subcap, mock_small):
    """The runtime alarm has power against a realistic leak."""
    def probe(data_dir):
        x_raw, names, meta = etl.build_raw(data_dir, verbose=False)
        idx, _sets = etl.site_split(meta["site_raw"], replicate=0)
        x, _fill = etl.impute(x_raw, idx["train"])
        y_raw, site_raw = etl.labels(meta), list(meta["site_raw"])

        def coh(key):
            sel = idx[key]
            return from_raw(x[sel], [y_raw[i] for i in sel],
                            etl.EICU_POSITIVE_LABEL,
                            [site_raw[i] for i in sel])
        out, _head = run_eicu._leak_probe(coh("train"), coh("cal"), names)
        return out

    clean = probe(mock_small["dir"])
    leaked = probe(mock_leak_subcap)

    assert clean["n_ablated_columns"] == 49
    assert not clean["auc_alarm"] and not clean["ablation_alarm"], clean
    assert clean["ablation_drop"] <= 0.02      # honest: the block adds nothing

    # the leak is real, and the AUC ceiling alone cannot see it
    assert leaked["head_auc_oos"] > clean["head_auc_oos"]
    assert leaked["head_auc_oos"] <= run_eicu.EICU_LEAK_AUC_CEILING
    assert not leaked["auc_alarm"]
    # ... nor to the whole-row prevalence-ratio abort, which is why build_raw
    # let this corpus through at all
    _x, _n, lmeta = etl.build_raw(mock_leak_subcap, verbose=False)
    assert (lmeta["outcome_missingness"]["aps_present"]["prevalence_ratio"]
            <= etl.EICU_MAX_OUTCOME_PREVALENCE_RATIO)
    # ... the ablation leg is what sees it
    assert leaked["ablation_drop"] > run_eicu.EICU_LEAK_ABLATION_MAX_DROP
    assert leaked["ablation_alarm"], leaked


def test_outcome_screen_covers_every_feature_and_names_the_timing_suspects(
        pipeline_small):
    """Post-hoc timing is settled from data, not from DDL comments."""
    ctx = pipeline_small
    screen = etl.outcome_screen(ctx["x_raw"], ctx["meta"], names=ctx["names"])
    assert set(screen["features"]) == set(ctx["names"])
    assert screen["n_features"] == etl.EICU_N_FEATURES
    assert 0.0 < screen["base_prevalence"] < 1.0
    for name, e in screen["features"].items():
        assert e["kind"] in ("binary", "continuous", "degenerate"), name
        assert e["auc"] is None or 0.0 <= e["auc"] <= 1.0

    # every named timing suspect is screened, and on the clean corpus none of
    # them is anywhere near the review band
    for col in run_eicu.EICU_TIMING_UNVERIFIED:
        e = screen["features"][f"apv_{col}"]
        assert e["auc"] is not None, col
        assert abs(e["auc"] - 0.5) <= (etl.EICU_FEATURE_AUC_REVIEW - 0.5), (
            f"apv_{col} univariate AUC {e['auc']} is past the pre-registered "
            f"review band; its measurement TIMING must be re-audited before "
            f"any number is reported (E-19)")
    assert not screen["flagged"]

    # ... and the screen has power: an injected outcome column is flagged
    y = ctx["y_bool"].astype(np.float64)
    x2 = np.column_stack([ctx["x_raw"], y])
    screen2 = etl.outcome_screen(x2, ctx["meta"],
                                 names=list(ctx["names"]) + ["__leak__"])
    assert [d["feature"] for d in screen2["flagged"]] == ["__leak__"]


def test_preflight_profiles_without_certifying(mock_small):
    """The mandatory pass: it profiles; it builds and certifies nothing."""
    pf = etl.preflight(mock_small["dir"], verbose=False)
    assert set(pf) == PREFLIGHT_KEYS
    assert "certified" not in pf and "operative" not in pf

    assert set(pf["tables"]) == set(etl.EICU_TABLES)
    for t, entry in pf["tables"].items():
        assert set(entry) == {"path", "rows", "header", "header_raw",
                              "header_case_as_read", "n_names_with_uppercase",
                              "reference_rows", "rows_match_reference"}
        assert entry["header_case_as_read"] == HEADER_CASE_EXPECTED["camel"]
        assert len(entry["header_raw"]) == len(entry["header"])
        assert entry["reference_rows"] == etl.EICU_REFERENCE_ROW_COUNTS[t]
        assert entry["rows_match_reference"] is False    # mock, not the extract

    man = mock_small["manifest"]
    assert pf["patient"]["n_rows"] == pf["tables"]["patient"]["rows"]
    assert pf["patient"]["n_rows"] == man["stays_written"]
    assert pf["patient"]["n_hospitals"] == man["sites"]
    assert pf["patient"]["n_hospitals_cohort"] <= pf["patient"]["n_hospitals"]
    assert pf["patient"]["n_uniquepid_cohort"] <= pf["patient"]["n_uniquepid"]
    assert set(pf["patient"]["hospitaldischargestatus"]) <= {"Alive",
                                                             "Expired", ""}

    assert [e["step"] for e in pf["attrition"]] == list(etl.EICU_ATTRITION_STEPS)
    for e in pf["attrition"]:
        assert set(e) == {"step", "n_stays", "n_sites", "n_positive",
                          "prevalence"}
        assert 0 <= e["n_positive"] <= e["n_stays"]
    att = _attrition(pf)
    assert att["raw-unit-stays"] >= att["outcome-known"] >= att["adult"] \
        >= att["first-stay"] == att["primary-cohort"]

    assert set(pf["sentinel_site_dispersion"]) >= {"apacheApsVar",
                                                   "apachePredVar"}
    mandated = {"mean_site_minus_one_rate", "sd_site_minus_one_rate",
                "p10", "p50", "p90"}
    for table in ("apacheApsVar", "apachePredVar"):
        per_col = pf["sentinel_site_dispersion"][table]
        assert set(per_col) == set(etl.EICU_APS_NUMERIC if table == "apacheApsVar"
                                   else etl.EICU_APV_NUMERIC)
        for col, stats in per_col.items():
            assert mandated <= set(stats), f"{table}.{col} lost {mandated - set(stats)}"
            for field in mandated:
                assert 0.0 <= float(stats[field]) <= 1.0, (table, col, field)
        assert any(s["sd_site_minus_one_rate"] > 0.0 for s in per_col.values())

    # aggregate-only, JSON-serialisable, and it names the pre-registration
    run_eicu.assert_aggregate_only(pf, "preflight")
    round_tripped = json.loads(json.dumps(pf))
    assert set(round_tripped) == PREFLIGHT_KEYS
    preds = json.dumps(pf["predictions"])
    for pid in ("P1", "P2", "P3", "P4", "P5", "P6", "P7"):
        assert pid in preds
    assert isinstance(pf["warnings"], list)


def test_minus_one_sentinel_never_reaches_the_matrix(planted):
    """-1 is the undocumented APACHE sentinel."""
    x_raw, names, meta = etl.build_raw(planted, verbose=False)
    r1, r2 = _row_of(meta, 1), _row_of(meta, 2)
    aps_cols = [i for i, n in enumerate(names)
                if n.startswith("aps_") and not n.endswith("__missing")
                and n != "aps_present"]
    apv_cols = [i for i, n in enumerate(names)
                if n.startswith("apv_") and not n.endswith("__missing")
                and n != "apv_present"]
    assert len(aps_cols) == 24 and len(apv_cols) == 19

    for col in aps_cols + apv_cols:
        assert np.isnan(x_raw[r2, col]), names[col]
        assert x_raw[r2, _col_of(names, names[col] + "__missing")] == 1.0
        assert np.isfinite(x_raw[r1, col]), names[col]
        assert x_raw[r1, _col_of(names, names[col] + "__missing")] == 0.0

    # presence is row presence, not value presence: the all-(-1) stay carried a
    # row, so the flag stays 1.0 while all 43 siblings flip together
    assert x_raw[r2, _col_of(names, "aps_present")] == 1.0
    assert x_raw[r2, _col_of(names, "apv_present")] == 1.0

    x, fill = etl.impute(x_raw, np.array([r1], dtype=int))
    hr = _col_of(names, "aps_heartrate")
    assert x[r2, hr] == x[r1, hr] == 88.0          # imputed from S_train only
    assert not (x[:, aps_cols + apv_cols] == -1.0).any()
    assert np.isfinite(x).all()
    assert np.isnan(x_raw[r2, hr]), "impute must not mutate x_raw"

    # a column entirely NaN within fit_idx falls back, counted
    x_fb, fill_fb = etl.impute(x_raw, np.array([r2], dtype=int))
    assert x_fb[r2, hr] == etl.EICU_IMPUTE_FALLBACK == 0.0
    assert fill_fb["aps_heartrate"] == etl.EICU_IMPUTE_FALLBACK
    assert _int_leaf_sum(meta["sentinel_counts"]) > 0
    assert fill != fill_fb


def test_empty_string_is_a_second_missing_channel(planted):
    """Handling the -1 sentinel alone leaves the SQL NULL '' in the matrix."""
    x_raw, names, meta = etl.build_raw(planted, verbose=False)
    r2, r3 = _row_of(meta, 2), _row_of(meta, 3)
    block = [i for i, n in enumerate(names)
             if (n.startswith("aps_") or n.startswith("apv_"))
             and not n.endswith("__missing")
             and n not in ("aps_present", "apv_present")]
    assert np.isnan(x_raw[r3, block]).all()
    assert (x_raw[r3, [_col_of(names, names[i] + "__missing") for i in block]]
            == 1.0).all()
    # identical treatment to the -1 channel
    assert np.array_equal(x_raw[r2, block], x_raw[r3, block], equal_nan=True)
    assert x_raw[r3, _col_of(names, "aps_present")] == 1.0


def test_absent_apache_row_clears_the_presence_flag(planted):
    """Whole-row APACHE absence is site-correlated."""
    x_raw, names, meta = etl.build_raw(planted, verbose=False)
    r4 = _row_of(meta, 4)
    assert x_raw[r4, _col_of(names, "aps_present")] == 0.0
    assert x_raw[r4, _col_of(names, "apv_present")] == 0.0
    assert np.isnan(x_raw[r4, _col_of(names, "aps_heartrate")])
    assert x_raw[r4, _col_of(names, "aps_heartrate__missing")] == 1.0
    assert not np.asarray(meta["aps_present"])[r4]
    assert not np.asarray(meta["apv_present"])[r4]
    assert np.asarray(meta["aps_present"]).dtype == bool


def test_unexpected_negative_sentinel_aborts(tmp_path):
    """T-2's other half: an unrecognised negative sentinel aborts."""
    dst = _write_corpus(str(tmp_path / "negsentinel"), {
        "patient": [_patient(1), _patient(2)],
        "hospital": [_hospital(1)],
        "apacheApsVar": [_aps(1, 11), _aps(2, 12, wbc="-7")],
        "apachePredVar": [_apv(1, 21), _apv(2, 22)],
        "apachePatientResult": [],
    })
    with pytest.raises(etl.EicuError, match="unexpected-negative-sentinel"):
        etl.build_raw(dst, verbose=False)


def test_sub_threshold_negative_sentinel_flows_as_missing(tmp_path):
    """Amendment A6: sub-threshold negative mass warns instead of aborting."""
    n = 200                                    # 1/200 = 0.005 < 0.01
    rows = {"patient": [], "hospital": [_hospital(1)],
            "apacheApsVar": [], "apachePredVar": [],
            "apachePatientResult": []}
    for i in range(1, n + 1):
        rows["patient"].append(_patient(
            i, hospitaldischargestatus="Expired" if i % 7 == 0 else "Alive"))
        over = {"urine": "-4321.5"} if i == 3 else {}
        rows["apacheApsVar"].append(_aps(i, i, **over))
        rows["apachePredVar"].append(_apv(i, i))
    dst = _write_corpus(str(tmp_path / "subthreshold"), rows)

    x_raw, names, meta = etl.build_raw(dst, verbose=False)
    assert x_raw.shape[0] == n
    assert meta["sentinel_counts"]["aps_urine"]["other_negative"] == 1
    assert any("A6" in w for w in meta["warnings"]), (
        "a post-hoc relaxation must announce itself in the warnings")
    # the offending cell is missing, never a finite negative
    r = _row_of(meta, 3)
    assert np.isnan(x_raw[r, _col_of(names, "aps_urine")])
    assert x_raw[r, _col_of(names, "aps_urine__missing")] == 1.0
    # and no finite negative urine survives anywhere
    col = x_raw[:, _col_of(names, "aps_urine")]
    assert not np.any(col[np.isfinite(col)] < 0.0)

    pf = etl.preflight(dst, verbose=False)
    assert not any("unexpected-negative-sentinel" in c
                   for c in pf["reference_check"]["invalid_conditions"])
    assert any("A6" in w for w in pf["warnings"])


def test_age_over_89_is_kept_and_flagged(tmp_path):
    """The HIPAA age-ceiling token is kept, not dropped."""
    dst = _write_corpus(str(tmp_path / "age"), {
        "patient": [_patient(1, age=etl.EICU_AGE_MASK_TOKEN), _patient(2, age="45"),
                    _patient(3, age=""), _patient(4, age="17"),
                    _patient(5, age="not-a-number")],
        "hospital": [_hospital(1)],
        "apacheApsVar": [], "apachePredVar": [], "apachePatientResult": [],
    })
    x_raw, names, meta = etl.build_raw(dst, verbose=False)
    assert meta["n"] == 2                          # blank, under-18 and junk drop
    assert sorted(int(s) for s in meta["stay_id"]) == [1, 2]

    r1, r2 = _row_of(meta, 1), _row_of(meta, 2)
    assert x_raw[r1, _col_of(names, "age")] == etl.EICU_AGE_MASK_VALUE == 90.0
    assert x_raw[r1, _col_of(names, "age_masked")] == 1.0
    assert x_raw[r1, _col_of(names, "age__missing")] == 0.0
    assert x_raw[r2, _col_of(names, "age")] == 45.0
    assert x_raw[r2, _col_of(names, "age_masked")] == 0.0

    att = _attrition(meta)
    assert [e["step"] for e in meta["attrition"]] == list(etl.EICU_ATTRITION_STEPS)
    assert att["raw-unit-stays"] == 5
    assert att["outcome-known"] == 5
    assert att["adult"] == 2
    assert att["primary-cohort"] == 2


def test_blank_discharge_status_is_dropped_never_imputed(tmp_path):
    """~0.87% of stays have no usable outcome, and they are dropped."""
    dst = _write_corpus(str(tmp_path / "status"), {
        "patient": [_patient(1, hospitaldischargestatus="Alive"),
                    _patient(2, hospitaldischargestatus="Expired"),
                    _patient(3, hospitaldischargestatus="")],
        "hospital": [_hospital(1)],
        "apacheApsVar": [], "apachePredVar": [], "apachePatientResult": [],
    })
    _, _, meta = etl.build_raw(dst, verbose=False)
    assert meta["n"] == 2
    assert sorted(etl.labels(meta)) == [etl.EICU_NEGATIVE_LABEL,
                                        etl.EICU_POSITIVE_LABEL]
    att = _attrition(meta)
    assert att["raw-unit-stays"] == 3 and att["outcome-known"] == 2
    assert _int_leaf_sum(meta["drop_counts"]) >= 1


def test_a_third_outcome_level_raises(tmp_path):
    """A value outside {'Alive', 'Expired', ''} must raise, not be coerced."""
    dst = _write_corpus(str(tmp_path / "badstatus"), {
        "patient": [_patient(1), _patient(2, hospitaldischargestatus="Transferred")],
        "hospital": [_hospital(1)],
        "apacheApsVar": [], "apachePredVar": [], "apachePatientResult": [],
    })
    with pytest.raises(etl.EicuError, match="unknown-outcome-level"):
        etl.build_raw(dst, verbose=False)


def test_first_stay_rule_picks_the_highest_hospitaladmitoffset(tmp_path):
    """S4's sign trap: hospitaladmitoffset is negative minutes."""
    dst = _write_corpus(str(tmp_path / "firststay"), {
        "patient": [
            # tie on unitvisitnumber -> max offset wins (-14 beats -22)
            _patient(1001, patienthealthsystemstayid=100, unitvisitnumber=1,
                     hospitaladmitoffset=-14),
            _patient(1002, patienthealthsystemstayid=100, unitvisitnumber=1,
                     hospitaladmitoffset=-22),
            # unitvisitnumber is the primary key: 1 beats 2 despite the offset
            _patient(2001, patienthealthsystemstayid=200, unitvisitnumber=2,
                     hospitaladmitoffset=-10),
            _patient(2002, patienthealthsystemstayid=200, unitvisitnumber=1,
                     hospitaladmitoffset=-500),
            # exact tie -> min patientunitstayid, for determinism
            _patient(3001, patienthealthsystemstayid=300, unitvisitnumber=1,
                     hospitaladmitoffset=-30),
            _patient(3002, patienthealthsystemstayid=300, unitvisitnumber=1,
                     hospitaladmitoffset=-30),
        ],
        "hospital": [_hospital(1)],
        "apacheApsVar": [], "apachePredVar": [], "apachePatientResult": [],
    })
    x_raw, names, meta = etl.build_raw(dst, verbose=False)
    assert sorted(int(s) for s in meta["stay_id"]) == [1001, 2002, 3001]
    att = _attrition(meta)
    assert att["adult"] == 6 and att["first-stay"] == 3
    # the offset survives only as a windowed pre-ICU duration, sign corrected
    assert x_raw[_row_of(meta, 1001), _col_of(names, "pre_icu_hours")] == \
        pytest.approx(14.0 / 60.0)
    assert len(set(int(a) for a in np.asarray(meta["admission_id"]))) == 3


def test_apache_result_dedup_is_version_preferred_and_counted(planted_dedup):
    """apachePatientResult carries one row per apacheVersion."""
    _, _, meta = etl.build_raw(planted_dedup, verbose=False)
    pred = np.asarray(meta["comparator_predicted_mortality"], dtype=np.float64)
    ver = list(meta["comparator_apache_version"])

    assert pred[_row_of(meta, 1)] == pytest.approx(0.22)   # IVa beats IV
    assert ver[_row_of(meta, 1)] == "IVa"
    assert pred[_row_of(meta, 2)] == pytest.approx(0.33)   # IV only
    assert ver[_row_of(meta, 2)] == "IV"
    assert pred[_row_of(meta, 3)] == pytest.approx(0.55)   # min surrogate id
    assert np.isnan(pred[_row_of(meta, 4)])                # the '-1' string
    assert np.isnan(pred[_row_of(meta, 5)])                # no row at all
    assert not (pred == -1.0).any()
    assert etl.EICU_APACHE_VERSION_PREFERENCE == ("IVa", "IV")
    assert _int_leaf_sum(meta["dedup_counts"]) >= 1         # reported, not silent


def test_site_split_is_by_site_disjoint_and_deterministic(pipeline_small):
    sets, idx = pipeline_small["sets"], pipeline_small["idx"]
    site_raw = pipeline_small["site_raw"]
    assert set(sets) == {"train", "aux", "cal", "target"}
    keys = ("train", "aux", "cal", "target")
    for i, a in enumerate(keys):                   # pairwise, not a triple
        for b in keys[i + 1:]:
            assert not (sets[a] & sets[b]), f"{a} and {b} share sites"
    uniq = set(site_raw)
    assert set().union(*sets.values()) == uniq
    assert len(sets["target"]) == etl.EICU_N_TARGET_SITES == 24

    # records inherit their hospital's assignment; none crosses a boundary
    for key in keys:
        assert {site_raw[i] for i in idx[key]} <= sets[key]
    assert sum(len(idx[k]) for k in keys) == len(site_raw)
    assert np.asarray(idx["train"]).dtype.kind == "i"

    again, again_sets = etl.site_split(site_raw, replicate=0)
    assert again_sets == sets
    for key in keys:
        assert np.array_equal(again[key], idx[key])
    _, other = etl.site_split(site_raw, replicate=1)
    assert other != sets                           # an independent re-split


def test_split_leaves_at_least_min_cal_clusters(pipeline_small):
    """The site arithmetic, worked."""
    sets, cal = pipeline_small["sets"], pipeline_small["cal"]
    uniq = len(set(pipeline_small["site_raw"]))
    assert uniq == mock.EICU_MOCK_SMALL_SITES == 180
    rest = uniq - etl.EICU_N_TARGET_SITES
    n_tr = int(rest * SPLIT_FRACTIONS[0])
    n_aux = int(rest * SPLIT_FRACTIONS[1])
    assert (len(sets["train"]), len(sets["aux"])) == (n_tr, n_aux) == (62, 31)
    assert len(sets["cal"]) == rest - n_tr - n_aux == 63
    assert int((cal.site_sizes > 0).sum()) >= MIN_CAL_CLUSTERS
    assert pipeline_small["rep"]["diagnostic"]["n_cal_carrying"] >= \
        MIN_CAL_CLUSTERS


def test_impute_means_come_from_train_only(pipeline_small):
    """The transductive leak no downstream gate catches."""
    x_raw, idx, fill = (pipeline_small["x_raw"], pipeline_small["idx"],
                        pipeline_small["fill"])
    perturbed = x_raw.copy()
    tgt = idx["target"]
    block = perturbed[tgt]
    perturbed[tgt] = np.where(np.isnan(block), np.nan, block + 1000.0)
    x_p, fill2 = etl.impute(perturbed, idx["train"])
    assert fill2 == fill
    # asserted on the matrix too, so the check does not rest on the internal
    # shape of the fill record: the fitting rows come out identical
    assert np.array_equal(x_p[idx["train"]], pipeline_small["x"][idx["train"]])

    # and moving the fit set does move the imputed values -- the test has teeth
    x_c, _ = etl.impute(x_raw, idx["cal"])
    assert not np.array_equal(x_c, pipeline_small["x"])
    with pytest.raises(etl.EicuError, match="impute-fit-empty"):
        etl.impute(x_raw, np.array([], dtype=int))


def test_hospitalid_survives_densify_sites_without_collision(pipeline_small):
    """Site identity has one canonical spelling per hospital."""
    site_raw = pipeline_small["site_raw"]
    dense, labels = densify_sites(site_raw)        # must not raise
    assert len(labels) == len(set(site_raw)) == 180
    assert all(s.startswith(etl.EICU_SITE_PREFIX) for s in labels)
    assert all(s[len(etl.EICU_SITE_PREFIX):].lstrip("-").isdigit()
               for s in labels)
    assert len({normalized_label(s) for s in labels}) == len(labels)
    assert int(dense.max()) == len(labels) - 1
    # the pooled label cannot collide with any hospital label
    assert normalized_label(etl.EICU_POOLED_TARGET_LABEL) not in \
        {normalized_label(s) for s in labels}


def test_etl_output_is_deterministic_and_build_matrix_agrees(
        mock_small, pipeline_small):
    """Identical inputs give byte-identical features."""
    x1, n1, m1 = etl.build_matrix(mock_small["dir"], verbose=False)
    x2, n2, m2 = etl.build_matrix(mock_small["dir"], verbose=False)
    assert np.array_equal(x1, x2)
    assert n1 == n2 == list(etl.FEATURE_NAMES)
    assert list(m1["site_raw"]) == list(m2["site_raw"])
    assert m1["impute_fill"] == m2["impute_fill"]
    assert np.array_equal(np.asarray(m1["stay_id"]), np.asarray(m2["stay_id"]))
    assert set(m1["split_sites"]) == {"train", "aux", "cal", "target"}

    assert np.array_equal(x1, pipeline_small["x"])
    assert m1["impute_fill"] == pipeline_small["fill"]
    assert list(m1["site_raw"]) == pipeline_small["site_raw"]


def test_apache_coverage_collapse_on_broken_join(tmp_path):
    n = etl.EICU_MIN_OUTCOME_STRATUM + 20
    stays = range(1, n + 1)
    rows = {"patient": [_patient(
                i, hospitaldischargestatus="Expired" if i % 7 == 0 else "Alive")
                for i in stays],
            "hospital": [_hospital(1)],
            "apacheApsVar": [_aps(9000000 + i, i) for i in stays],
            "apachePredVar": [_apv(9000000 + i, i) for i in stays],
            "apachePatientResult": []}
    d = _write_corpus(str(tmp_path / "brokenjoin"), rows)

    with pytest.raises(etl.EicuError, match="apache-coverage-collapse") as ei:
        etl.build_raw(d, verbose=False)
    assert "aps_present" in str(ei.value)

    pf = etl.preflight(d, verbose=False)
    assert any("apache-coverage-collapse" in c
               for c in pf["reference_check"]["invalid_conditions"])

    # negative control: identical scale, keys pointing home -> builds
    rows["apacheApsVar"] = [_aps(i, i) for i in stays]
    rows["apachePredVar"] = [_apv(i, i) for i in stays]
    d2 = _write_corpus(str(tmp_path / "linkedjoin"), rows)
    x_raw, _names, meta = etl.build_raw(d2, verbose=False)
    assert x_raw.shape[0] == n


def test_room_air_fio2_is_an_observation_not_a_missing_value(tmp_path):
    """The fio2 windows are lower-closed."""
    rows = {"patient": [], "hospital": [_hospital(1)],
            "apacheApsVar": [], "apachePredVar": []}
    for i, f in enumerate(("0.21", "21", "0.35", "50", "1.0", "100"), start=1):
        rows["patient"].append(_patient(
            i, hospitaldischargestatus="Expired" if i == 1 else "Alive"))
        rows["apacheApsVar"].append(_aps(i, i, fio2=f))
        rows["apachePredVar"].append(_apv(i, i))
    d = _write_corpus(str(tmp_path / "roomair"), rows)
    x, names, meta = etl.build_raw(d, verbose=False)
    j = _col_of(names, "aps_fio2")
    jm = _col_of(names, "aps_fio2__missing")
    for stay, want in ((1, 0.21), (2, 0.21), (3, 0.35), (4, 0.50),
                       (5, 1.0), (6, 1.0)):
        r = _row_of(meta, stay)
        assert x[r, jm] == 0.0, f"stay {stay} fio2 dropped as missing"
        assert x[r, j] == pytest.approx(want), stay
    # the room-air conversions are counted, so the decision stays visible
    conv = meta["unit_conversions"]
    assert conv.get("aps_fio2:room-air-fraction") == 1
    assert conv.get("aps_fio2:room-air-percent") == 1
    assert not any(k.endswith(":at-window-floor") for k in conv)


def test_preflight_los_window_counts_stays_and_deaths_before_hour_24(
        mock_small):
    pf = etl.preflight(mock_small["dir"], verbose=False)
    assert set(pf) == PREFLIGHT_KEYS                 # no new top-level key
    los = pf["apache_absent_los"]
    # the old strata keep their frozen keys and gain the two appended counts
    for tag in ("aps_absent", "aps_present", "aps_absent_positive"):
        block = los[tag]
        assert list(block)[:7] == ["n", "min", "q1", "median", "q3", "max",
                                   "mean"]
        assert list(block)[7:] == ["n_lt_24h", "frac_lt_24h"]
        assert 0 <= block["n_lt_24h"] <= block["n"]
        if block["n"]:
            assert abs(block["frac_lt_24h"] - block["n_lt_24h"] / block["n"]) < 1e-6
        else:
            assert block["frac_lt_24h"] is None
    win = los["los_window"]
    assert win["threshold_hours"] == etl.EICU_LOS_WINDOW_HOURS == 24.0
    assert set(win) == {"threshold_hours", "what", "cohort", "deaths",
                        "n_negative_offset_cohort"}
    cohort, deaths = win["cohort"], win["deaths"]
    # the whole cohort is the union of the two APACHE strata
    assert cohort["n"] == los["aps_absent"]["n"] + los["aps_present"]["n"]
    assert cohort["n"] + los["n_los_unavailable"] == \
        _attrition(pf)["primary-cohort"]
    assert deaths["n"] <= cohort["n"]
    assert deaths["n_lt_24h"] <= cohort["n_lt_24h"]
    assert los["aps_absent_positive"]["n"] <= deaths["n"]
    assert isinstance(win["n_negative_offset_cohort"], int)
    # every value is a scalar: the block is aggregate by shape
    for block in (cohort, deaths):
        assert all(v is None or isinstance(v, (int, float)) for v in block.values())
    run_eicu.assert_aggregate_only(run_eicu._json_ready(los), "apache_absent_los")


def test_build_raw_carries_a_diagnostic_los_side_array_never_a_column(
        pipeline_small):
    meta, names, x_raw = (pipeline_small["meta"], pipeline_small["names"],
                          pipeline_small["x_raw"])
    los = meta["los_hours"]
    assert isinstance(los, np.ndarray) and los.dtype == np.float64
    assert los.shape == (meta["n"],) == (x_raw.shape[0],)
    assert "los_hours" not in names and "unitdischargeoffset" not in names
    assert names == list(etl.FEATURE_NAMES)          # the feature contract holds
    assert len(names) == etl.EICU_N_FEATURES
    finite = np.isfinite(los)
    assert finite.any()
    # the mock's stays end: some inside the first day, some after
    assert (los[finite] < etl.EICU_LOS_WINDOW_HOURS).any()
    assert (los[finite] >= etl.EICU_LOS_WINDOW_HOURS).any()
    # the array is row-aligned with y: the deaths' LOS is a subset by mask
    y = pipeline_small["y_bool"]
    assert y.shape == los.shape
    # and the aggregate gate refuses it whole, before the DUA has to
    if los.size > run_eicu.EICU_MAX_OUTPUT_LEN:
        with pytest.raises(etl.EicuError, match="record-level-output"):
            run_eicu.assert_aggregate_only({"los_hours": los}, "leak-probe")
