"""The eICU analysis: every eICU number in the paper.

    python -m experiments.run_eicu --data EXTRACT --preflight --out DIR
    python -m experiments.run_eicu --data EXTRACT --replicates 20 --out DIR

--preflight writes the registered predictions and facts about the data, and
stops before any model is fitted. The full run then re-splits the hospitals 20
times. Each re-split fits the model on the training hospitals, certifies on the
calibration hospitals and scores the certificate on 24 held-out hospitals. It
takes about 30 minutes.

--arm apache-complete runs the sensitivity analysis. --private-out also writes
the subgroup table without masking, for Table 3; never release that file.

Everything written to --out goes through release_rule.py, which refuses
patient-level data and masks small counts.
"""

import argparse
import os

import numpy as np

from certgate.calibration import panel
from certgate.constants import ALPHA_LADDER
from certgate.explain import cohort_abstention_profile
from certgate.harness import hard_violation
from certgate.model import fit_head
from certgate.pipeline import run_certgate
from certgate.validate import from_raw
from experiments import eicu_etl as etl
from experiments import release_rule
from experiments.common import output_dir, write_csv
from experiments.run_synthetic import (certified_row, per_site_exceed_frac,
                                       rm_on_pool)

# APACHE columns whose time of measurement is not documented
TIMING_UNVERIFIED = ("activetx", "thrombolytics", "graftcount",
                     "electivesurgery", "ventday1", "oobventday1",
                     "oobintubday1", "ima", "midur")
AUC_REVIEW = 0.75                    # a single predictor above this is reviewed
N_LEADING = 10                       # predictors kept in the deferral ranking
AGE_BANDS = ((18, 45), (45, 65), (65, 75), (75, 200))
SUBGROUPS = ("age_band", "gender", "ethnicity", "hospitaladmitsource",
             "unittype", "aps_present")
MIN_CELL = 100                       # subgroup cells with fewer stays are blank

POOLED = ("replicate", "alpha", "certified", "tau", "coverage", "n_target",
          "n_answered", "answered_err_rate", "rm_fresh", "rm_exceed",
          "per_site_exceed_frac", "n_cal_carrying", "head_auc_oos",
          "ablation_drop", "decline_reason")
SCORES = ("replicate", "head_auc_pool", "head_brier_pool", "head_auc_answered",
          "head_brier_answered", "apache_iva_auc_pool", "apache_iva_brier_pool",
          "apache_iva_auc_answered", "apache_iva_brier_answered",
          "n_apache_available_pool")
SUBGROUP_COLUMNS = ("replicate", "dim", "level", "n", "n_answered", "coverage",
                    "answered_err_rate", "declined_err_rate", "status")


# ---- one re-split -----------------------------------------------------------

def cohorts(data, replicate):
    """The four hospital-disjoint cohorts of one re-split, missing values filled
    from the training hospitals."""
    rows = etl.split_hospitals(data.hospital, replicate)
    x = etl.impute(data.x, rows["train"])
    return rows, {part: from_raw(x[i], data.died[i], True, data.hospital[i],
                                 require_both_classes=part != "target")
                  for part, i in rows.items()}


def auc_without_missingness(train, cal):
    """AUC on the calibration hospitals of a model that never sees the 49
    missingness columns: what those columns add is a possible leak."""
    keep = [j for j, n in enumerate(etl.FEATURES) if n not in etl.MISSINGNESS]
    part = from_raw(train.x[:, keep], train.y, True,
                    [train.site_labels[s] for s in train.site_id])
    return etl.auc(fit_head(part).predict_proba(cal.x[:, keep]), cal.y)


def outcome(head, report, alpha, pool):
    """What one budget's certificate did on a pool. tau is exact here; the table
    rounds it."""
    row = certified_row(report, alpha)
    out = dict(certified=False, tau=None, coverage=None, n_answered=0,
               answered_err_rate=None, hard=False, reason=report["reason"])
    if row is None:                              # refused before the test
        return out
    if row["status"] != "certified":
        out["reason"] = "|".join(f"{m}:{r}" for m, r in
                                 sorted(row["reasons"].items()))
        return out
    answered = head.score(pool.x) >= row["tau"]
    wrong = (head.predict(pool.x) != pool.y)[answered]
    n = int(answered.sum())
    others = [f"{m}:{r}" for m, r in sorted(row["mode_outcomes"].items())
              if r != "covering"]
    out.update(certified=True, tau=row["tau"], n_answered=n,
               coverage=round(n / pool.n, 4),
               answered_err_rate=round(int(wrong.sum()) / n, 4) if n else None,
               hard=hard_violation(wrong, alpha),
               reason="|".join(others) or None)
    return out


def pooled_row(head, report, alpha, target):
    """One budget's certificate on the 24 held-out hospitals together."""
    out = outcome(head, report, alpha, target)
    out["decline_reason"] = out.pop("reason")
    if out["certified"]:
        rm = rm_on_pool(head, target, out["tau"])
        out.update(rm_fresh=round(rm, 6), rm_exceed=rm > alpha,
                   per_site_exceed_frac=round(per_site_exceed_frac(
                       head, target, out["tau"], alpha), 4))
        out["tau"] = round(out["tau"], 6)
    return out


def scores(head, target, answered, apache_iva):
    """AUC and Brier score of the model and of APACHE-IVa, on the whole pool and
    among answered stays. APACHE-IVa is scored where it has a prediction."""
    has = np.isfinite(apache_iva)
    out = dict(n_apache_available_pool=int(has.sum()))
    for who, risk, usable in (("head", head.predict_proba(target.x),
                               np.ones(target.n, bool)),
                              ("apache_iva", apache_iva, has)):
        for where, rows in (("pool", usable), ("answered", usable & answered)):
            p, y = risk[rows], target.y[rows]
            auc = etl.auc(p, y)
            out[f"{who}_auc_{where}"] = None if auc is None else round(auc, 6)
            out[f"{who}_brier_{where}"] = (
                round(float(np.mean((p - y) ** 2)), 6) if len(p) else None)
    return out


def leading_predictors(head, target, answered):
    """The predictors whose contribution differs most between answered and
    deferred stays."""
    profile = cohort_abstention_profile(head, target.x, answered)
    return [dict(feature=etl.FEATURES[j], gap=round(float(profile["gap"][j]), 6))
            for j in profile["gap_ranking"][:N_LEADING]]


def subgroup_members(x):
    """{dimension: {level: which stays}}, from the predictors themselves."""
    column = {name: x[:, j] for j, name in enumerate(etl.FEATURES)}
    known = column["age__missing"] == 0.0
    out = dict(age_band={
        f"{lo}+" if hi == 200 else f"{lo}-{hi - 1}":
        known & (column["age"] >= lo) & (column["age"] < hi)
        for lo, hi in AGE_BANDS})
    for dim in SUBGROUPS[1:-1]:
        out[dim] = {name.split("=", 1)[1]: values == 1.0
                    for name, values in column.items()
                    if name.startswith(dim + "=")}
    out["aps_present"] = dict(present=column["aps_present"] == 1.0,
                              absent=column["aps_present"] == 0.0)
    return out


def subgroup_rows(head, target, answered):
    """Answered share and error of every subgroup; blank below 100 stays."""
    wrong = head.predict(target.x) != target.y
    rows = []
    for dim, levels in subgroup_members(target.x).items():
        for level in sorted(levels):
            here = levels[level]
            row = dict(dict.fromkeys(SUBGROUP_COLUMNS), dim=dim, level=level,
                       n=int(here.sum()), status="ok")
            if row["n"] < MIN_CELL:
                row["status"] = "suppressed-below-floor"
            else:
                yes, no = here & answered, here & ~answered
                row.update(n_answered=int(yes.sum()),
                           coverage=round(int(yes.sum()) / row["n"], 4))
                for name, group in (("answered_err_rate", yes),
                                    ("declined_err_rate", no)):
                    if group.sum() >= MIN_CELL:
                        row[name] = round(float(wrong[group].mean()), 4)
            rows.append(row)
    return rows


def hospital_rows(head, train, aux, cal, target):
    """The certificate applied to each held-out hospital by itself. These rows
    are never written; release_rule groups them by hospital size."""
    rows = []
    for s, name in enumerate(target.site_labels):
        here = target.site_id == s
        alone = from_raw(target.x[here], target.y[here], True,
                         [name] * int(here.sum()), require_both_classes=False)
        report = run_certgate(train, aux, cal, alone.x, target_label=name,
                              target_site_id=[name] * alone.n,
                              oracle_target_y=alone.y)
        rows += [dict(site=name, alpha=alpha, n_target=alone.n,
                      **outcome(head, report, alpha, alone))
                 for alpha in ALPHA_LADDER]
    return rows


def certificate_document(report):
    """The whole report, with the ranking by name and without the mask of
    answered stays."""
    doc = {k: v for k, v in report.items() if k != "answered_mask"}
    profile = doc["diagnostic"]["abstention_profile"]
    if profile:
        doc["diagnostic"] = dict(doc["diagnostic"], abstention_profile=dict(
            n_answered=profile["n_answered"], n_declined=profile["n_declined"],
            gap_ranking=[dict(feature=etl.FEATURES[j],
                              gap=round(float(profile["gap"][j]), 6))
                         for j in profile["gap_ranking"][:N_LEADING]]))
    doc["n_answered"] = int(report["answered_mask"].sum())
    return doc


# ---- the whole data set -----------------------------------------------------

def outcome_screen(data):
    """Each predictor's own AUC for death. One far from 0.5 may be a leak."""
    aucs = {}
    for j, name in enumerate(etl.FEATURES):
        seen = np.isfinite(data.x[:, j])
        aucs[name] = etl.auc(data.x[seen, j], data.died[seen])
    return dict(
        n_features=len(aucs),
        n_flagged=sum(a is not None and abs(round(a, 6) - 0.5) > AUC_REVIEW - 0.5
                      for a in aucs.values()),
        timing_unverified_auc={c: aucs["apv_" + c] and round(aucs["apv_" + c], 6)
                               for c in TIMING_UNVERIFIED})


def missing_per_hospital(data):
    """Share of missing predictor values, averaged within each hospital."""
    gaps = np.isnan(data.x)
    share = gaps[:, gaps.any(axis=0)].mean(axis=1)
    _, where = np.unique(data.hospital, return_inverse=True)
    each = np.round(np.bincount(where, weights=share) / np.bincount(where), 6)
    return dict(mean=round(float(each.mean()), 6),
                p50=round(float(np.median(each)), 6))


def run(data, replicates):
    """Every re-split; returns the tables and documents to write."""
    pooled, score_rows, subgroups, hospitals, panels = [], [], [], [], []
    rankings, shifts, certificate = {}, [], None
    for r in range(replicates):
        rows, c = cohorts(data, r)
        train, aux, cal, target = (c[k] for k in ("train", "aux", "cal",
                                                  "target"))
        head = fit_head(train)
        apache_iva = data.apache_iva[rows["target"]]
        report = run_certgate(
            train, aux, cal, target.x, target_label="eicu-target-pool",
            target_site_id=data.hospital[rows["target"]],
            oracle_target_y=target.y)
        answered = report["answered_mask"]

        auc = etl.auc(head.predict_proba(cal.x), cal.y)
        shared = dict(
            replicate=r, n_target=target.n, n_cal_carrying=cal.n_sites,
            head_auc_oos=round(auc, 6),
            ablation_drop=round(auc - auc_without_missingness(train, cal), 6))
        pooled += [dict(shared, alpha=alpha,
                        **pooled_row(head, report, alpha, target))
                   for alpha in ALPHA_LADDER]
        hospitals += [dict(row, replicate=r) for row in
                      hospital_rows(head, train, aux, cal, target)]
        score_rows.append(dict(replicate=r, **scores(head, target, answered,
                                                     apache_iva)))
        panels.append(dict(replicate=r, **panel(head, target, answered,
                                                apache_iva)))
        shifts.append(dict(replicate=r, rho_point=report["diagnostic"]["bbse"]
                           ["rho_point"]))
        if report["operative"]:
            key = f"replicate{r}_alpha{report['operative']['alpha']}"
            rankings[key] = dict(ranking=leading_predictors(head, target,
                                                            answered))
            subgroups += [dict(row, replicate=r) for row in
                          subgroup_rows(head, target, answered)]
        if r == 0:
            certificate = certificate_document(report)
        print(f"re-split {r + 1} of {replicates} done", flush=True)
    return dict(
        pooled=pooled, scores=score_rows, subgroups=subgroups,
        hospitals=hospitals, panels=panels, certificate=certificate,
        diagnostics=dict(
            site_missingness_dispersion=missing_per_hospital(data),
            outcome_screen=outcome_screen(data),
            abstention_gap_ranking=rankings, bbse=shifts))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True, help="folder with the eICU tables")
    ap.add_argument("--out", required=True)
    ap.add_argument("--preflight", action="store_true",
                    help="write the predictions and the data profile, then stop")
    ap.add_argument("--arm", default="primary",
                    choices=("primary", "apache-complete"))
    ap.add_argument("--replicates", type=int, default=1)
    ap.add_argument("--private-out", help="folder for the unmasked subgroups")
    ap.add_argument("--no-reference-check", action="store_true",
                    help="accept data that are not eICU v2.0, such as the mock")
    args = ap.parse_args(argv)
    out = output_dir(args.out)

    def path(name, folder=out):
        return os.path.join(folder, name)

    data = etl.load(args.data, args.arm, not args.no_reference_check)
    print(f"{len(data.died)} stays, {len(set(data.hospital))} hospitals")
    if args.preflight:
        release_rule.write_json(path("EICU_preflight.json"), dict(
            data.profile, predictions=dict(etl.PREDICTIONS)))
        return
    found = run(data, args.replicates)
    release_rule.write_table(path("EICU_attrition.csv"), data.flow,
                             tuple(data.flow[0]))
    release_rule.write_table(path("EICU_pooled.csv"), found["pooled"], POOLED)
    release_rule.write_table(path("EICU_comparator.csv"), found["scores"], SCORES)
    release_rule.write_table(path("EICU_subgroups.csv"),
                             release_rule.mask_subgroups(found["subgroups"]),
                             SUBGROUP_COLUMNS)
    release_rule.write_json(path("EICU_hospital_summary.json"),
                            release_rule.hospital_summary(found["hospitals"]))
    release_rule.write_json(path("EICU_diagnostics.json"), found["diagnostics"])
    release_rule.write_json(path("EICU_reliability_panel.json"),
                            dict(panels=found["panels"]))
    release_rule.write_json(path("EICU_certificate.json"), found["certificate"])
    release_rule.assert_releasable(out)
    if args.private_out:
        write_csv(path("EICU_subgroups.csv", output_dir(args.private_out)),
                  found["subgroups"], SUBGROUP_COLUMNS)


if __name__ == "__main__":
    main()
