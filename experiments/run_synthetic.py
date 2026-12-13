"""The simulation experiments.

    python -m experiments.run_synthetic --out DIR [--quick] [--only E1,E4]

Each experiment draws simulated hospitals, issues certificates and scores them
on fresh hospitals, and writes one row per draw and budget to a CSV file. The
saved copies are in experiments/out/; paper_numbers.py and render_figures.py
compute the paper's numbers and figures from them.

    E1  validity when the assumption holds, at three heterogeneity scales
    E2  outcome prevalence changes between calibration and use
    E3  the predictor-outcome relation changes: the certificate must fail
    E4  certify rate against the number of hospitals
    E7  the same test with the record, not the hospital, as the unit
    E8  alternative bounds; label noise; alternative models

The full run uses 200 draws per setting (300 for label noise) and takes about
40 minutes on a laptop. --quick uses 10 draws. The numbers of the experiments
fix their random streams, so they are not renumbered.
"""

import argparse
import dataclasses
import json
import os

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from certgate.certify import (certification_rng, fixed_sequence_walk,
                              influence_atoms, walk_order)
from certgate.constants import (ALPHA_LADDER, DELTA, M_INFLUENCE,
                                MODE_BASELINE, TAU_GRID)
from certgate.data import SimConfig, draw_cohort, split_sites
from certgate.harness import hard_violation
from certgate.model import fit_head
from certgate.pipeline import run_certgate
from experiments.common import output_dir, rng as make_rng, write_csv
from experiments.comparators import (hoeffding_ucb, mpeb_ucb,
                                     site_bootstrap_ucb, t_ucb)

ANCHOR_SITES = 208                          # hospitals per simulated cohort
EVAL_SITES = 200                            # fresh hospitals that score R_M
QUICK_SWEEP = (60, 208, 400)
FULL_SWEEP = (60, 100, 150, 208, 300, 400)
E1_SU_SWEEP = (0.5, 1.0, 2.0)               # between-hospital scale
SHIFT_BASE = 0.22                           # E2: base rate 0.095 becomes this
E2_SHIFT_SWEEP = (0.095, 0.13, 0.16, 0.19, 0.22)
CONCEPT_INTERCEPT = 2.0                     # E3: change in the outcome model
E7_RECORD_SAMPLE = 2000
E7_SU_ARM = (0.5, 2.0)
E8_COMPARATORS = ("wsr", "hoeffding", "mpeb", "t", "site_boot")
E8_BOOT = 1000
E8_NOISE_SWEEP = (0.01, 0.02, 0.03, 0.035, 0.04)
E8_NOISE_R = 300
E8_HEAD_ARMS = ("gbm", "degraded")
E8_GBM_MAX_ITER = 200
E8_DEGRADED_ZERO_FEATURES = 2


# ---- shared steps -----------------------------------------------------------

def draw_split(cfg, n_sites, rng):
    """Simulated hospitals, split by hospital, with the model fitted."""
    train, aux, cal = split_sites(draw_cohort(cfg, n_sites, rng), rng)
    return train, aux, cal, fit_head(train)


def rm_on_pool(head, pool, tau, M=M_INFLUENCE):
    """R_M of the threshold tau on a pool of hospitals.

    Each hospital's answered errors and answers are weighted by
    min(n_c, M) / n_c, so none counts for more than M records. NaN when
    nothing is answered.
    """
    err = head.predict(pool.x) != pool.y
    ans = head.score(pool.x) >= tau
    sizes = pool.site_sizes.astype(float)
    weight = np.where(sizes > 0, np.minimum(sizes, M) / np.maximum(sizes, 1.0),
                      0.0)

    def per_site(flag):
        return np.bincount(pool.site_id, weights=flag.astype(float),
                           minlength=pool.n_sites)
    answered = float((weight * per_site(ans)).sum())
    if answered <= 0:
        return float("nan")
    return float((weight * per_site(ans & err)).sum()) / answered


def per_site_exceed_frac(head, pool, tau, alpha):
    """Share of answering hospitals whose own error among answers is above
    alpha. The certificate does not bound this."""
    err = head.predict(pool.x) != pool.y
    ans = head.score(pool.x) >= tau
    wrong = np.bincount(pool.site_id, weights=(ans & err).astype(float),
                        minlength=pool.n_sites)
    n = np.bincount(pool.site_id, weights=ans.astype(float),
                    minlength=pool.n_sites)
    if not (n > 0).any():
        return float("nan")
    return float((wrong[n > 0] / n[n > 0] > alpha).mean())


def certified_row(report, alpha):
    return next((r for r in report["certified"] if r["alpha"] == alpha), None)


def score_on_target(head, report, alpha, target):
    """What one budget's certificate did on one fresh hospital."""
    row = certified_row(report, alpha)
    out = dict(certified=False, tau=None, coverage=0.0, n_answered=0,
               answered_err_rate=float("nan"), hard=False, exceed=False,
               deploy_mode=None, decline_reason=None)
    if row is None or row["status"] != "certified":
        out["decline_reason"] = (json.dumps(row.get("reasons", {}))
                                 if row is not None
                                 else report.get("reason") or None)
        return out
    tau = row["tau"]
    ans = head.score(target.x) >= tau
    wrong = (head.predict(target.x) != target.y)[ans]
    n = int(ans.sum())
    rate = float(wrong.mean()) if n else float("nan")
    out.update(certified=True, tau=float(tau), coverage=float(ans.mean()),
               n_answered=n, answered_err_rate=rate,
               hard=bool(hard_violation(wrong, alpha)),
               exceed=bool(n > 0 and rate > alpha),
               deploy_mode=row["deploy_mode"])
    return out


def add_rm(row, head, pool, alpha):
    """Score a certificate's R_M on a fresh pool of hospitals."""
    if row["certified"]:
        rm = rm_on_pool(head, pool, row["tau"])
        row.update(rm_fresh=round(rm, 6), rm_exceed=bool(rm > alpha))
    else:
        row.update(rm_fresh=None, rm_exceed=None)
    return row


class Walk:
    """The scores and errors one model gives on two cohorts, ready to walk."""

    def __init__(self, head, aux, cal, M=M_INFLUENCE):
        self.sets = [(head.score(c.x), head.predict(c.x) != c.y, c.site_id,
                      c.n_sites) for c in (aux, cal)]
        self.M = M

    def atoms(self, alpha):
        """Per-hospital summaries on the auxiliary and calibration cohorts."""
        return [influence_atoms(*s, TAU_GRID, alpha, self.M) for s in self.sets]

    def deployed(self, alpha, stream=""):
        """Index of the threshold the betting test deploys, or None."""
        on_aux, on_cal = self.atoms(alpha)
        return fixed_sequence_walk(
            on_cal, walk_order(on_aux), alpha, DELTA, TAU_GRID,
            rng=certification_rng(alpha, MODE_BASELINE, stream))[1]


def outcome(head, pool, dep, alpha):
    """The row fields of a walk that deployed threshold index dep (or None)."""
    if dep is None:
        return dict(certified=False)
    tau = float(TAU_GRID[dep])
    rm = rm_on_pool(head, pool, tau)
    return dict(certified=True, tau=round(tau, 4),
                coverage=round(float((head.score(pool.x) >= tau).mean()), 4),
                rm_fresh=round(rm, 6), rm_exceed=bool(rm > alpha))


WALK_FIELDS = ["certified", "tau", "coverage", "rm_fresh", "rm_exceed"]


# ---- the experiments --------------------------------------------------------

def run_E1(out, quick):
    """Validity: hospitals at use come from the calibration population."""
    rows = []
    for i, s_u in enumerate(E1_SU_SWEEP):
        cfg = SimConfig(s_u=s_u)
        for r in range(10 if quick else 200):
            rng = make_rng(1, i, r)
            train, aux, cal, head = draw_split(cfg, ANCHOR_SITES, rng)
            tgt = draw_cohort(cfg, 1, rng, site_label_prefix=f"e1t{i}_{r}",
                              require_both_classes=False)
            rep = run_certgate(train, aux, cal, tgt.x,
                               target_label=f"E1-{i}-{r}",
                               oracle_target_y=tgt.y)
            pool = draw_cohort(cfg, EVAL_SITES, rng,
                               site_label_prefix=f"e1v{i}_{r}")
            for alpha in ALPHA_LADDER:
                row = add_rm(score_on_target(head, rep, alpha, tgt), head,
                             pool, alpha)
                if row["certified"]:
                    row["per_site_exceed_frac"] = round(
                        per_site_exceed_frac(head, pool, row["tau"], alpha), 4)
                rows.append(dict(s_u=s_u, draw=r, n_sites=ANCHOR_SITES,
                                 alpha=alpha, **row))
    write_csv(os.path.join(out, "E1_validity.csv"), rows,
              ["s_u", "draw", "n_sites", "alpha", "certified", "tau",
               "coverage", "n_answered", "answered_err_rate", "hard",
               "exceed", "rm_fresh", "rm_exceed", "per_site_exceed_frac",
               "deploy_mode", "decline_reason"])


def run_E2(out, quick):
    """Prevalence shift: the main walk and the label-shift mode, separately."""
    cfg = SimConfig()
    draws = 10 if quick else 200
    # the paper's shift at full size, then smaller shifts at half size
    arms = [(SHIFT_BASE, draws, (2,), "e2t", "")]
    arms += [(base, max(2, draws // 2), (2, 100 + m), f"e2m{m}_", f"m{m}")
             for m, base in enumerate(E2_SHIFT_SWEEP) if base != SHIFT_BASE]
    rows = []
    for base, n_draws, stream, prefix, label in arms:
        for r in range(n_draws):
            rng = make_rng(*stream, r)
            train, aux, cal, head = draw_split(cfg, ANCHOR_SITES, rng)
            tgt = draw_cohort(cfg, 1, rng, label_base_rate=base,
                              site_label_prefix=f"{prefix}{r}",
                              require_both_classes=False)
            reports = {mode: run_certgate(
                train, aux, cal, tgt.x, target_label=f"E2{tag}{label}-{r}",
                oracle_target_y=tgt.y, modes=(mode,))
                for mode, tag in (("baseline", "b"), ("bbse", "s"))}
            pool = draw_cohort(cfg, EVAL_SITES, rng, label_base_rate=base,
                               site_label_prefix=f"{prefix}v{r}")
            for alpha in ALPHA_LADDER:
                for mode, rep in reports.items():
                    row = add_rm(score_on_target(head, rep, alpha, tgt), head,
                                 pool, alpha)
                    if mode == "bbse":
                        fit = rep["diagnostic"]["bbse"]
                        row.update(
                            bbse_rho_lo=fit["rho_lo"],
                            bbse_rho_hi=fit["rho_hi"],
                            bbse_gap_lo=fit["gap_lo"],
                            bbse_q_target=fit["q_target"],
                            bbse_reason=None if row["certified"] else
                            certified_row(rep, alpha)["reasons"]["bbse"])
                    rows.append(dict(draw=r, alpha=alpha, mode=mode,
                                     target_base=base, **row))
    write_csv(os.path.join(out, "E2_label_shift.csv"), rows,
              ["draw", "alpha", "mode", "target_base", "certified", "tau",
               "coverage", "n_answered", "answered_err_rate", "hard",
               "exceed", "rm_fresh", "rm_exceed", "decline_reason",
               "deploy_mode", "bbse_reason", "bbse_rho_lo", "bbse_rho_hi",
               "bbse_gap_lo", "bbse_q_target"])


def run_E3(out, quick):
    """Concept shift: error at use is pushed above the budget, so a valid
    method must fail here. If the push is too weak the run stops."""
    cfg = SimConfig()
    rows = []
    for r in range(10 if quick else 200):
        rng = make_rng(3, r)
        train, aux, cal, head = draw_split(cfg, ANCHOR_SITES, rng)
        tgt = draw_cohort(cfg, 1, rng, concept_intercept=CONCEPT_INTERCEPT,
                          site_label_prefix=f"e3t{r}",
                          require_both_classes=False)
        rep = run_certgate(train, aux, cal, tgt.x, target_label=f"E3-{r}",
                           oracle_target_y=tgt.y)
        pool = draw_cohort(cfg, EVAL_SITES, rng,
                           concept_intercept=CONCEPT_INTERCEPT,
                           site_label_prefix=f"e3v{r}")
        for alpha in ALPHA_LADDER:
            row = add_rm(score_on_target(head, rep, alpha, tgt), head, pool,
                         alpha)
            rows.append(dict(draw=r, alpha=alpha, **row))
    error = np.mean([x["answered_err_rate"] for x in rows
                     if x["alpha"] == 0.10 and x["certified"]])
    if not error > 0.10:
        raise RuntimeError(f"E3: the shift leaves mean error at {error}, not "
                           f"above the 10% budget, so the check proves nothing")
    write_csv(os.path.join(out, "E3_concept_shift.csv"), rows,
              ["draw", "alpha", "certified", "tau", "coverage", "n_answered",
               "answered_err_rate", "hard", "exceed", "rm_fresh",
               "rm_exceed", "deploy_mode", "decline_reason"])


def run_E4(out, quick):
    """Certify rate against the number of hospitals."""
    cfg = SimConfig()
    rows = []
    for n_sites in QUICK_SWEEP if quick else FULL_SWEEP:
        for r in range(10 if quick else 200):
            rng = make_rng(4, n_sites, r)
            train, aux, cal, head = draw_split(cfg, n_sites, rng)
            tgt = draw_cohort(cfg, 1, rng,
                              site_label_prefix=f"e4t{n_sites}_{r}",
                              require_both_classes=False)
            rep = run_certgate(train, aux, cal, tgt.x,
                               target_label=f"E4-{n_sites}-{r}",
                               oracle_target_y=tgt.y)
            rows += [dict(n_sites=n_sites, draw=r, alpha=alpha,
                          **score_on_target(head, rep, alpha, tgt))
                     for alpha in ALPHA_LADDER]
    write_csv(os.path.join(out, "E4_site_sweep.csv"), rows,
              ["n_sites", "draw", "alpha", "certified", "tau", "coverage",
               "n_answered", "answered_err_rate", "hard", "decline_reason"])


class Records:
    """A random subsample of a cohort with every record its own unit."""

    def __init__(self, cohort, rng):
        pick = rng.choice(cohort.n, E7_RECORD_SAMPLE, replace=False)
        self.x, self.y = cohort.x[pick], cohort.y[pick]
        self.site_id, self.n_sites = np.arange(E7_RECORD_SAMPLE), E7_RECORD_SAMPLE


def run_E7(out, quick):
    """The same test with each record as the unit, against the hospital."""
    rows = []
    for i, s_u in enumerate(E7_SU_ARM):
        cfg = SimConfig(s_u=s_u)
        for r in range(10 if quick else 200):
            rng = make_rng(7, i, r)
            train, aux, cal, head = draw_split(cfg, ANCHOR_SITES, rng)
            pool = draw_cohort(cfg, EVAL_SITES, rng,
                               site_label_prefix=f"e7v{i}_{r}")
            sample = make_rng(7, i, r, 1)
            rec_cal = Records(cal, sample)
            rec_aux = Records(aux, sample)
            walks = (("site", Walk(head, aux, cal), ""),
                     ("record", Walk(head, rec_aux, rec_cal, M=1), "e7-record"))
            for alpha in ALPHA_LADDER:
                for unit, walk, stream in walks:
                    rows.append(dict(
                        s_u=s_u, draw=r, alpha=alpha, unit=unit,
                        **outcome(head, pool, walk.deployed(alpha, stream),
                                  alpha)))
    write_csv(os.path.join(out, "E7_comparator.csv"), rows,
              ["s_u", "draw", "alpha", "unit"] + WALK_FIELDS)


def bound_walk(atoms, order, alpha, ucb):
    """The fixed-sequence walk with an upper confidence bound as the test."""
    certified = []
    for t in order:
        if ucb(atoms[t], DELTA) > alpha:
            break
        certified.append(int(t))
    return min(certified, key=lambda t: TAU_GRID[t]) if certified else None


def flip_labels(cohorts, eta, rng):
    """Flip each label with probability eta, in place."""
    for c in cohorts:
        flip = rng.random(len(c.y)) < eta
        c.y[flip] = ~c.y[flip]


class AltHead:
    """A model given only by its score and predict functions."""

    def __init__(self, score, predict):
        self.score, self.predict = score, predict


def gradient_boosted(train, seed):
    clf = HistGradientBoostingClassifier(max_iter=E8_GBM_MAX_ITER,
                                         random_state=seed)
    clf.fit(train.x, train.y)

    def risk(x):
        return clf.predict_proba(x)[:, 1]
    return AltHead(lambda x: np.maximum(risk(x), 1.0 - risk(x)),
                   lambda x: risk(x) >= 0.5)


def predictor_denied(train):
    """The logistic model without its first two informative predictors."""
    def hide(x):
        x = x.copy()
        x[:, :E8_DEGRADED_ZERO_FEATURES] = 0.0
        return x
    head = fit_head(dataclasses.replace(train, x=hide(train.x)))
    return AltHead(lambda x: head.score(hide(x)),
                   lambda x: head.predict(hide(x)))


def run_E8(out, quick):
    """Alternative bounds, label noise and alternative models (Figure 4)."""
    cfg = SimConfig()
    draws = 10 if quick else 200

    rows = []
    for i, n_sites in enumerate(QUICK_SWEEP if quick else FULL_SWEEP):
        for r in range(draws):
            rng = make_rng(8, 0, i, r)
            train, aux, cal, head = draw_split(cfg, n_sites, rng)
            pool = draw_cohort(cfg, EVAL_SITES, rng,
                               site_label_prefix=f"e8av{i}_{r}")
            boot = make_rng(8, 0, i, r, 1)
            n_boot = 200 if quick else E8_BOOT
            bounds = dict(
                hoeffding=hoeffding_ucb, mpeb=mpeb_ucb, t=t_ucb,
                site_boot=lambda z, d: site_bootstrap_ucb(z, d, n_boot, boot))
            walk = Walk(head, aux, cal)
            for alpha in ALPHA_LADDER:
                on_aux, on_cal = walk.atoms(alpha)
                order = walk_order(on_aux)
                for method in E8_COMPARATORS:
                    dep = (walk.deployed(alpha, "e8-comp") if method == "wsr"
                           else bound_walk(on_cal, order, alpha,
                                           bounds[method]))
                    rows.append(dict(n_sites=n_sites, draw=r, alpha=alpha,
                                     method=method,
                                     **outcome(head, pool, dep, alpha)))
    write_csv(os.path.join(out, "E8_comparators.csv"), rows,
              ["n_sites", "draw", "alpha", "method"] + WALK_FIELDS)

    rows = []
    for i, eta in enumerate(E8_NOISE_SWEEP):
        for r in range(6 if quick else E8_NOISE_R):
            rng = make_rng(8, 1, i, r)
            train, aux, cal = split_sites(draw_cohort(cfg, ANCHOR_SITES, rng),
                                          rng)
            pool = draw_cohort(cfg, EVAL_SITES, rng,
                               site_label_prefix=f"e8nv{i}_{r}")
            flip_labels((train, aux, cal, pool), eta, make_rng(8, 1, i, r, 1))
            head = fit_head(train)
            walk = Walk(head, aux, cal)
            floor = round(rm_on_pool(head, pool, float(TAU_GRID[0])), 6)
            rows += [dict(eta=eta, draw=r, alpha=alpha, risk_at_lowest_tau=floor,
                          **outcome(head, pool,
                                    walk.deployed(alpha, "e8-noise"), alpha))
                     for alpha in ALPHA_LADDER]
    write_csv(os.path.join(out, "E8_noise.csv"), rows,
              ["eta", "draw", "alpha"] + WALK_FIELDS + ["risk_at_lowest_tau"])

    rows = []
    for i, name in enumerate(E8_HEAD_ARMS):
        for r in range(draws):
            rng = make_rng(8, 2, i, r)
            train, aux, cal, linear = draw_split(cfg, ANCHOR_SITES, rng)
            pool = draw_cohort(cfg, EVAL_SITES, rng,
                               site_label_prefix=f"e8hv{i}_{r}")
            if name == "gbm":
                seed = int(make_rng(8, 2, i, r, 1).integers(2 ** 31))
                heads = {"gbm": gradient_boosted(train, seed), "linear": linear}
            else:
                heads = {"degraded": predictor_denied(train)}
            for label, head in heads.items():
                stream = "" if label == "linear" else f"e8-head-{label}"
                walk = Walk(head, aux, cal)
                rows += [dict(head=label, draw=r, alpha=alpha,
                              **outcome(head, pool,
                                        walk.deployed(alpha, stream), alpha))
                         for alpha in ALPHA_LADDER]
    write_csv(os.path.join(out, "E8_heads.csv"), rows,
              ["head", "draw", "alpha"] + WALK_FIELDS)


EXPERIMENTS = dict(E1=run_E1, E2=run_E2, E3=run_E3, E4=run_E4, E7=run_E7,
                   E8=run_E8)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="folder for the CSV files")
    ap.add_argument("--quick", action="store_true", help="10 draws per setting")
    ap.add_argument("--only", default=",".join(EXPERIMENTS),
                    help="comma-separated subset, such as E1,E4")
    args = ap.parse_args(argv)
    names = args.only.upper().split(",")
    if not set(names) <= set(EXPERIMENTS):
        ap.error(f"choose from {', '.join(EXPERIMENTS)}")
    output_dir(args.out)
    for name in names:
        EXPERIMENTS[name](args.out, args.quick)
        print(f"{name} done")


if __name__ == "__main__":
    main()
