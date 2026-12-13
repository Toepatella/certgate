"""What an eICU output may contain before it leaves the author's computer.

The rule, set on 2026-12-12 under the strictest reading of the data use
agreement. Nothing released may
describe one hospital or a handful of patients:

  1. no row, value or plotted point for a single hospital: no hospital code,
     size, attribute or rate, and no largest or smallest hospital value;
  2. no count of 1 to 10 patients, written "<=10" (a blank in a CSV), and none
     that the numbers beside it give by subtraction or multiplication;
  3. no largest or smallest value of a patient measurement.

Counts of hospitals, and of hospital pools, are allowed. So are statistics of
a re-split's whole held-out pool (24 hospitals), its counts of right and wrong
predictions among them even when one is 10 or less. Two exceptions: the single
malformed cell that the protocol amendment discloses (COUNT_EXCEPTIONS), and
the stays with unrecorded sex, which subtraction gives. A median over 207
hospitals is one hospital's value, so such quantiles are rounded (ROUNDED).

Two jobs:

  hospital_summary(rows)  turns the runner's per-hospital rows, which stay on
      the author's computer, into the grouped summary that is released. The
      size bands hold 27 or more hospitals each on the primary cohort; a band
      with fewer than MIN_HOSPITALS prints its counts only.
  mask(doc) and mask_subgroups(rows)  apply points 1 to 3 to the runner's
      JSON documents and subgroup table.

    python -m experiments.release_rule

lists every violation in the saved eICU results and exits 1 if there is one.
tests/test_release_rule.py runs the same check, and run_eicu applies the rule to
everything it writes.
"""

import collections
import csv
import glob
import io
import json
import os
import re

import numpy as np

from experiments.common import write_csv

EXP_DIR = os.path.dirname(os.path.abspath(__file__))
MIN_COUNT = 11                       # the smallest patient count that is printed
MIN_HOSPITALS = 10                   # fewest hospitals a band needs for quantiles
SMALL = "<=10"
MASKED = "masked"
BANDS = ((10, 99), (100, 249), (250, 499), (500, 999), (1000, None))
QUANTILES = (10, 25, 50, 75, 90)

# Paths are matched after digits in keys are left as they are; [] marks a list.
EXTREMES = re.compile(
    r"/(site_stay_counts/[^/]+|site_missingness_dispersion"
    r"|apache_coverage_by_site/[^/]+/summary|apache_absent_los/.+"
    r"|sentinels/[^/]+/[^/]+|rungs/[^/]+/answered_err"
    r"|per_hospital_dispersion/answered_err)/(min|max|min_positive)$")
PATIENT_COUNTS = re.compile(
    r"/patient/(age_tokens|gender|ethnicity|hospitaldischargestatus"
    r"|unitdischargestatus|hospitaldischargeyear|unittype|unitstaytype"
    r"|hospitaladmitsource|unitadmitsource|hospitaladmitoffset_sign"
    r"|unitvisitnumber_hist)/[^/]*$"
    r"|/ordinal_value_sets/[^/]+/[^/]*$"
    r"|/sentinels/[^/]+/[^/]+/n_[a-z_]+$|/los_window/n_[a-z_]+$"
    r"|/(n_stays|n_positive|n_target|n_records|n_deaths)$"
    r"|/table_s8_rows\[\]/mean_n$|/dims/[^/]+/.+/n_mean$"
    r"|/reliability/(answered|declined)\[\]/n$"
    r"|/(n_stays_gt1_row|n_eq_frac_floor)$|/rows_per_stay_hist/[^/]*$")
ROUNDED = re.compile(                # two decimals
    r"/(sentinel_site_dispersion/[^/]+/[^/]+|site_prevalence"
    r"|apache_coverage_by_site/[^/]+(/summary)?|site_missingness_dispersion)"
    r"/p\d+$")
HOSPITAL_SIZES = re.compile(         # to the nearest 10; the smallest go
    r"/site_stay_counts/[^/]+/(q1|median|q3)$")
SMALL_HOSPITAL_COUNTS = re.compile(  # give away the one hospital 208 -> 207 drops
    r"/site_stay_counts/(raw-unit-stays|site-parseable)/n_below_(20|50|100)$")
CATEGORIES = re.compile(r"/patient/(?!sentinel)[a-z_]+$|/ordinal_value_sets/[^/]+$")
COUNT_EXCEPTIONS = re.compile(r"/urine/n_other_negative$|/aps_urine/other_negative$")
SITE_CODE = re.compile(r"\bhosp-\d+\b")
HOSPITAL_KEYS = {"site", "site_id", "hospitalid", "numbedscategory",
                 "teachingstatus", "region", "beds", "teaching",
                 "share_75plus"}


COUNT_COLUMNS = {"n", "n_stays", "n_positive", "n_target", "n_answered"}


# ---- the grouped summary ---------------------------------------------------

def _f(v):
    return None if v in ("", None) else float(v)


def _yes(v):
    return v is True or v == "True"


def _quantiles(values, n_hospitals, dp=4):
    if n_hospitals < MIN_HOSPITALS or not values:
        return None
    return {f"p{q}": round(float(np.percentile(values, q)), dp)
            for q in QUANTILES}


def hospital_summary(rows):
    """Grouped statistics of the per-hospital arm.

    rows are the runner's per-hospital rows, or that table read back from
    CSV. A pool is one hospital on one re-split."""
    pools = collections.defaultdict(dict)
    for r in rows:
        pools[int(r["replicate"]), r["site"]][float(r["alpha"])] = r
    alphas = sorted({float(r["alpha"]) for r in rows})
    out = dict(
        rule="experiments/release_rule.py: no value describes one hospital",
        pool="one held-out hospital on one re-split",
        n_pools=len(pools), n_hospitals=len({s for _, s in pools}), budgets={})
    for a in alphas:
        got = [(s, p[a]) for (_, s), p in sorted(pools.items())
               if _yes(p[a]["certified"])]
        err = [_f(r["answered_err_rate"]) for _, r in got]
        known = [v for v in err if v is not None]
        hard = collections.Counter(s for s, r in got if _yes(r["hard"]))
        seen = collections.Counter(s for s, _ in got)
        above = [s for (s, _), e in zip(got, err) if e is not None and e > a]
        bands = []
        for lo, hi in BANDS:
            sub = [(s, r) for s, r in got if lo <= int(r["n_target"])
                   and (hi is None or int(r["n_target"]) <= hi)]
            k = len({s for s, _ in sub})
            e = [v for v in (_f(r["answered_err_rate"]) for _, r in sub)
                 if v is not None]
            bands.append(dict(
                records=f"{lo} to {hi}" if hi else f"{lo} or more",
                n_pools=len(sub), n_hospitals=k,
                n_above_budget=sum(v > a for v in e),
                n_clearly_above=sum(_yes(r["hard"]) for _, r in sub),
                n_above_twice_budget=sum(v > 2 * a for v in e),
                answered_error=_quantiles(e, k, 2),
                answered_fraction=_quantiles(
                    [_f(r["coverage"]) for _, r in sub], k, 2)))
        out["budgets"][str(a)] = dict(
            n_pools_certified=len(got), n_hospitals_certified=len(seen),
            answered_error=_quantiles(known, len(seen)),
            n_above_budget=len(above), n_hospitals_above_budget=len(set(above)),
            n_clearly_above=sum(hard.values()),
            n_hospitals_clearly_above=len(hard),
            by_size=bands)
    # How many pools of each re-split share one outcome at both budgets: what
    # the settlement of the registered predictions reads.
    groups = collections.Counter(
        (rep, tuple((a, _yes(p[a]["certified"]), p[a]["reason"] or "")
                    for a in alphas)) for (rep, _), p in pools.items())
    out["outcomes"] = [
        dict(replicate=rep, n_pools=k,
             budgets={str(a): dict(certified=c, reason=why)
                      for a, c, why in key})
        for (rep, key), k in sorted(groups.items())]
    return out


def outcome_rows(summary):
    """One row per pool and budget, rebuilt from the outcome groups. The
    labels number the pools of a group and say nothing about a hospital."""
    rows, i = [], 0
    for g in summary["outcomes"]:
        for _ in range(g["n_pools"]):
            i += 1
            rows += [dict(replicate=str(g["replicate"]), site=f"pool {i}",
                          alpha=a, certified=str(v["certified"]),
                          reason=v["reason"])
                     for a, v in g["budgets"].items()]
    return rows


# ---- masking ---------------------------------------------------------------

def mask(doc, path=""):
    """A copy of a JSON document with points 1 to 3 applied."""
    if isinstance(doc, dict):
        if path.endswith("/patient/unitvisitnumber_hist"):
            # the keys are visit numbers, so the highest key is one patient's
            doc, tail = {k: v for k, v in doc.items()
                         if not (k.isdigit() and int(k) > 10)}, [
                v for k, v in doc.items() if k.isdigit() and int(k) > 10]
            if tail:
                doc["11+"] = sum(tail)
        out = {k: mask(v, f"{path}/{k}") for k, v in doc.items()}
        seen = list(out.values())
        if (CATEGORIES.search(path) and seen.count(SMALL) == 1
                and "withheld" not in seen):
            # a single hidden category could be had by subtraction from the
            # total, so the next smallest is withheld with it
            shown = {k: v for k, v in out.items() if isinstance(v, (int, float))}
            if shown:
                out[min(shown, key=shown.get)] = "withheld"
        return out
    if isinstance(doc, list):
        return [mask(v, path + "[]") for v in doc]
    if isinstance(doc, (int, float)) and not isinstance(doc, bool):
        if EXTREMES.search(path) or SMALL_HOSPITAL_COUNTS.search(path):
            return None
        if ROUNDED.search(path):
            return round(doc, 2)
        if HOSPITAL_SIZES.search(path):
            return float(round(doc, -1))
        if (0 < doc < MIN_COUNT and PATIENT_COUNTS.search(path)
                and not COUNT_EXCEPTIONS.search(path)):
            return SMALL
    return doc


def mask_table(rows):
    """Table rows with a count of 1 to 10 in a patient-count column blanked."""
    return [{k: ("" if k in COUNT_COLUMNS and 0 < (_int(v) or 0) < MIN_COUNT
                 else v) for k, v in r.items()} for r in rows]


def _int(v):
    return None if v in ("", None) else int(float(v))


def mask_subgroups(rows):
    """Subgroup rows with point 2 applied. A hidden count is blank; a rate
    that would give a small count away reads "masked"."""
    out, groups, was = [], collections.defaultdict(list), {}
    for r in rows:
        r = dict(r)
        n, na = _int(r["n"]), _int(r["n_answered"])
        was[id(r)] = dict(n=n, n_answered=na)        # out keeps r, and its id
        if n is not None and na is not None:
            for who, size in (("answered", na), ("declined", n - na)):
                for what in ("err", "pos"):
                    rate = r.get(f"{who}_{what}_rate")
                    if (rate not in ("", None, MASKED)
                            and 0 < round(float(rate) * size) < MIN_COUNT):
                        r[f"{who}_{what}_rate"] = MASKED
        if 0 < (n or 0) < MIN_COUNT or 0 < (na or 0) < MIN_COUNT:
            r.update(n="", n_answered="", coverage="", status="small-count")
        elif None not in (n, na) and 0 < n - na < MIN_COUNT:
            r.update(n_answered="", coverage="")
        out.append(r)
        groups[r.get("replicate"), r.get("arm"), r["dim"]].append(r)
    for (_, _, dim), grp in groups.items():
        if dim == "gender":                  # the unrecorded-sex exception
            continue
        for col in ("n", "n_answered"):
            # the hidden levels together are the total minus the others, so
            # one hidden level, or several that add up to 10 or less, take the
            # next smallest with them
            while True:
                hidden = [r for r in grp if r[col] in ("", None)]
                known = [was[id(r)][col] for r in hidden]
                shown = [r for r in grp if _int(r[col])]
                few = None not in known and 0 < sum(known) < MIN_COUNT
                if not hidden or not shown or not (len(hidden) == 1 or few):
                    break
                low = min(shown, key=lambda r: _int(r[col]))
                low.update({"n_answered": "", "coverage": "", col: ""})
    return out


# ---- writing ----------------------------------------------------------------

MAX_LENGTH = 512                     # a longer list must be one value per patient
FORBIDDEN = {"stay_id", "patient_id", "admission_id", "x", "y", "died",
             "site_id", "hospital", "answered_mask", "apache_iva"}


def assert_aggregate_only(obj, where="output"):
    """Refuse patient-level data: a forbidden key, or a list longer than 512."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN:
                raise SystemExit(f"{where} holds patient-level data: {k}")
            assert_aggregate_only(v, f"{where}/{k}")
    elif isinstance(obj, (list, tuple, np.ndarray)):
        if len(obj) > MAX_LENGTH:
            raise SystemExit(f"{where} holds a list of {len(obj)} values, "
                             f"which may be patient-level data")
        for v in obj:
            assert_aggregate_only(v, where)


def _plain(obj):
    """Plain Python values for JSON; a missing number becomes null."""
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, np.ndarray)):
        return [_plain(v) for v in obj]
    if isinstance(obj, np.generic):
        obj = obj.item()
    return None if isinstance(obj, float) and not np.isfinite(obj) else obj


def write_json(path, doc):
    assert_aggregate_only(doc, os.path.basename(path))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(mask(_plain(doc)), fh, indent=2)
        fh.write("\n")


def write_table(path, rows, columns):
    """One CSV, with counts of 1 to 10 patients blanked."""
    for row in rows:
        assert_aggregate_only(row, os.path.basename(path))
    write_csv(path, mask_table(rows), columns)


# ---- the released files ----------------------------------------------------

def released_files():
    return sorted(glob.glob(os.path.join(EXP_DIR, "out", "EICU*")))


def _read(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def masked_text(path):
    """The file's text with the rule applied; equal to the input if it
    already complies."""
    text = _read(path)
    nl = "\r\n" if "\r\n" in text else "\n"
    body = text.replace("\r\n", "\n")
    dump = lambda o: json.dumps(o, indent=2)                    # noqa: E731
    if path.endswith(".json"):
        body = dump(mask(json.loads(body))) + ("\n" if body.endswith("\n")
                                               else "")
    elif path.endswith("EICU-SUMMARY.md"):
        body = re.sub(r"(```json\n)(.*?)(\n```)", lambda m: m[1]
                      + dump(mask(json.loads(m[2]))) + m[3], body, flags=re.S)
    elif path.endswith("EICU_subgroups.csv"):
        rd = csv.DictReader(io.StringIO(body))
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=rd.fieldnames, lineterminator="\n")
        w.writeheader()
        w.writerows(mask_subgroups(rd))
        body = buf.getvalue()
    return body.replace("\n", nl)


def _keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k, v
            yield from _keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _keys(v)


def violations(files=None):
    """(file, reason) for every eICU file that breaks the rule; the released
    files unless others are named."""
    bad = []
    for path in released_files() if files is None else files:
        name = os.path.relpath(path, EXP_DIR).replace(os.sep, "/")
        if "per_site" in name:
            bad.append((name, "one row or point per hospital"))
        if path.endswith((".png", ".pdf")):
            continue
        text = _read(path)
        if SITE_CODE.search(text):
            bad.append((name, "hospital code"))
        if path.endswith(".csv"):
            with open(path, encoding="utf-8", newline="") as fh:
                rd = csv.DictReader(fh)
                cols, rows = set(rd.fieldnames or ()), list(rd)
            if cols & HOSPITAL_KEYS:
                bad.append((name, f"columns {sorted(cols & HOSPITAL_KEYS)}"))
            small = {c for c in cols & COUNT_COLUMNS for r in rows
                     if re.fullmatch(r"[1-9]|10", r[c] or "")}
            if small:
                bad.append((name, f"counts of 1 to 10 in {sorted(small)}"))
        if path.endswith(".json"):
            hit = {k for k, v in _keys(json.loads(text)) if k in HOSPITAL_KEYS
                   and not isinstance(v, (dict, list))}
            if hit:
                bad.append((name, f"keys {sorted(hit)}"))
        if masked_text(path) != text:
            bad.append((name, "small count, or largest or smallest value"))
    return bad


def assert_releasable(out):
    """Refuse an output directory that breaks the rule."""
    bad = violations(glob.glob(os.path.join(out, "EICU*")))
    if bad:
        raise SystemExit(f"{out} must not be released: {bad} "
                         "(reason=hospital-level-output)")


def main():
    bad = violations()
    for name, why in bad:
        print(f"{name}: {why}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
