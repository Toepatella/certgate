"""Nothing released describes one hospital or a handful of patients
(SPEC "Public-release rule")."""

import copy
import json
import os
import subprocess

import numpy as np
import pytest

from experiments import release_rule as rr

REPO = os.path.dirname(rr.EXP_DIR)


def _tracked():
    try:
        run = subprocess.run(["git", "ls-files"], cwd=REPO, check=True,
                             capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError):    # not a checkout
        pytest.skip("needs git")
    return run.stdout.splitlines()


def test_the_released_files_comply():
    assert rr.released_files()
    assert rr.violations() == []


def test_no_document_names_a_hospital():
    for f in _tracked():
        if f.endswith((".md", ".cff", ".bib", ".tex")):
            with open(os.path.join(REPO, f), encoding="utf-8",
                      errors="replace") as fh:
                assert not rr.SITE_CODE.search(fh.read()), f


def test_git_never_tracks_the_hospital_table():
    assert not [f for f in _tracked()
                if "eicu-private" in f or "EICU_per_site" in f]


def _rows(n_hospitals=30, n_replicates=2):
    rng = np.random.default_rng(1)
    rows = []
    for rep in range(n_replicates):
        for h in range(n_hospitals):
            n = int(rng.integers(5, 2000))
            small = n < 10
            for alpha in (0.05, 0.1):
                ok = alpha == 0.1 and not small
                err = round(float(rng.uniform(0, 0.2)), 4)
                rows.append(dict(
                    replicate=rep, site=f"hosp-{h}", alpha=alpha, n_target=n,
                    certified=ok, hard=ok and err > 0.15,
                    reason="pool-too-small" if small else None if ok else "x",
                    coverage=0.9 if ok else None,
                    answered_err_rate=err if ok else None,
                    region="South"))
    return rows


def test_summary_counts_the_pools_and_names_no_hospital():
    rows = _rows()
    doc = rr.hospital_summary(rows)
    text = json.dumps(doc)
    assert "hosp-" not in text and "South" not in text
    b = doc["budgets"]["0.1"]
    got = [r for r in rows if r["certified"]]
    assert doc["n_pools"] == 60 and b["n_pools_certified"] == len(got)
    assert sum(x["n_pools"] for x in b["by_size"]) == len(got)
    assert b["n_clearly_above"] == sum(r["hard"] for r in got)
    for band in b["by_size"]:                # too few hospitals, no quantiles
        assert (band["answered_error"] is None) == (
            band["n_hospitals"] < rr.MIN_HOSPITALS)
    back = rr.outcome_rows(doc)
    assert len(back) == len(rows)
    assert (sum(r["reason"] == "pool-too-small" for r in back)
            == sum(r["reason"] == "pool-too-small" for r in rows))


def test_mask_hides_small_counts_extremes_and_their_complement():
    doc = {"patient": {"gender": {"Female": 500, "Male": 400, "Other": 8}},
           "site_stay_counts": {"raw": {"min": 3.0, "median": 50.0,
                                        "max": 900.0, "n_sites": 9}},
           "attrition": [{"step": "raw", "n_stays": 7, "n_sites": 2}]}
    before = copy.deepcopy(doc)
    out = rr.mask(doc)
    assert doc == before
    assert out["patient"]["gender"] == {"Female": 500, "Male": "withheld",
                                        "Other": "<=10"}
    assert out["site_stay_counts"]["raw"] == {
        "min": None, "median": 50.0, "max": None, "n_sites": 9}
    assert out["attrition"][0] == {"step": "raw", "n_stays": "<=10",
                                   "n_sites": 2}
    assert rr.mask(out) == out


def _sub(level, n, na, dim="unit", **rates):
    r = dict(replicate=0, arm="primary", dim=dim, level=level, n=n,
             n_answered=na, coverage=round(na / n, 4) if n else "",
             answered_err_rate="", answered_pos_rate="", declined_err_rate="",
             declined_pos_rate="", status="ok")
    return {**r, **rates}


def test_subgroup_mask_hides_small_counts_and_what_gives_them_away():
    rows = [_sub("A", 900, 700), _sub("B", 400, 350), _sub("C", 9, 8),
            _sub("none", 0, 0)]
    out = {r["level"]: r for r in rr.mask_subgroups(rows)}
    assert out["C"]["n"] == out["C"]["n_answered"] == out["C"]["coverage"] == ""
    assert out["B"]["n"] == out["B"]["coverage"] == ""
    assert out["A"]["n"] == 900 and out["none"]["n"] == 0
    again = rr.mask_subgroups(out.values())
    assert again == list(out.values())
    # 5 deferred patients: the answered count goes, and one more level's
    out = {r["level"]: r for r in rr.mask_subgroups(
        [_sub("A", 900, 700), _sub("B", 400, 395)])}
    assert out["B"]["n"] == 400 and out["B"]["n_answered"] == ""
    assert out["A"]["n"] == 900 and out["A"]["n_answered"] == ""
    # 2% of 300 is 6 patients; 5% is 15
    out = rr.mask_subgroups([_sub("A", 400, 300, answered_err_rate=0.02,
                                  answered_pos_rate=0.05)])[0]
    assert (out["answered_err_rate"], out["answered_pos_rate"]) == ("masked",
                                                                    0.05)


def test_released_subgroups_give_no_small_count_by_arithmetic():
    import csv
    for d in ("out-rev2", "out-subgroups"):
        with open(os.path.join(rr.EXP_DIR, d, "EICU_subgroups.csv"),
                  encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        with open(os.path.join(rr.EXP_DIR, d, "EICU_pooled.csv"),
                  encoding="utf-8", newline="") as fh:
            total = {(r["replicate"], c): int(r[c]) for r in csv.DictReader(fh)
                     if r["alpha"] == "0.1" for c in ("n_target", "n_answered")}
        groups = {}
        for r in rows:
            groups.setdefault((r["replicate"], r["dim"]), []).append(r)
            if r["n"] and r["n_answered"]:
                left = int(r["n"]) - int(r["n_answered"])
                assert not 0 < left <= 10, r
                for k in ("answered_err_rate", "answered_pos_rate"):
                    if r[k] not in ("", "masked"):
                        assert not 0 < round(float(r[k])
                                             * int(r["n_answered"])) <= 10, r
        for (rep, dim), grp in groups.items():
            if dim == "gender":                      # the declared exception
                continue
            for col, tot in (("n", "n_target"), ("n_answered", "n_answered")):
                left = total[rep, tot] - sum(int(r[col] or 0) for r in grp)
                assert left == 0 or left > 10, (d, rep, dim, col, left)


@pytest.mark.parametrize("name, text", [
    ("EICU_per_site.csv", "n\n20\n"),
    ("EICU_x.csv", "site,n\nA,20\n"),
    ("EICU_x.json", '{"worst": "hosp-12"}'),
    ("EICU_x.json", '{"n_stays": 4}')])
def test_an_unreleasable_directory_is_refused(tmp_path, name, text):
    (tmp_path / name).write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit, match="hospital-level-output"):
        rr.assert_releasable(str(tmp_path))
