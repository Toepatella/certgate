"""How often the label-shift mode's uncertainty intervals miss the truth.

    python -m experiments.label_shift_intervals --out DIR     (about 2 minutes)

The label-shift mode estimates four quantities: the model's two confusion
rates c0 and c1, the source prevalence, and the target's positive-call rate q.
Three of its intervals are bootstrap intervals, which are only asymptotic. This
simulation fixes one model, whose true rates have a closed form, then draws
400 sets of auxiliary hospitals at each of three sizes, each with one shifted
target hospital, and records which intervals cover the truth. The four together
should miss at most 2.5% of the time; they miss 4.2% to 5.6%.

Writes label_shift_intervals.csv, one row per fit.
"""

import argparse
import dataclasses
import os

import numpy as np
from scipy.stats import norm

from certgate.data import SimConfig, draw_cohort, split_sites
from certgate.model import _sigmoid, fit_head
from certgate.pipeline import _bbse_seed_rng
from certgate.shift import fit_bbse
from experiments.common import output_dir, rng as make_rng, write_csv
from experiments.run_synthetic import ANCHOR_SITES, SHIFT_BASE

N_AUX = (36, 42, 74)                 # auxiliary hospitals: eICU, simulation, and
                                     # as many as eICU has for calibration
N_FITS = 400
STREAM = (9, 2)                      # random streams no experiment uses
FIELDS = ["n_aux", "rep", "declined", "reason", "pi_t_site",
          "covers_c0", "covers_c1", "covers_pi_s", "covers_q", "covers_joint4"]


def _logit(p):
    return np.log(p / (1.0 - p))


def population_prevalence(base, s_u=SimConfig().s_u):
    """Average prevalence over hospitals whose log-odds are normal around base,
    by Gauss-Hermite quadrature."""
    x, w = np.polynomial.hermite_e.hermegauss(200)
    return float((w * _sigmoid(_logit(base) + s_u * x)).sum()
                 / np.sqrt(2.0 * np.pi))


def confusion_rates(head, cfg):
    """P(model predicts death | outcome) for outcome 0 and 1, in closed form:
    within an outcome the predictors, and so the logit, are normal."""
    w = head.coef / head.sd
    sd = np.linalg.norm(w)
    return [float(norm.cdf((head.intercept + w @ (cfg.mu(y) - head.mu)) / sd))
            for y in (0, 1)]


def fixed_head(cfg):
    rng = make_rng(*STREAM)
    train, _, _ = split_sites(draw_cohort(cfg, ANCHOR_SITES, rng), rng)
    return fit_head(train)


def one_fit(head, c0, c1, n_aux, rep, cfg):
    """Fresh auxiliary hospitals and one target hospital at the shift."""
    rng = make_rng(*STREAM, 1, n_aux, rep)
    aux = draw_cohort(cfg, n_aux, rng, site_label_prefix=f"bp{n_aux}_{rep}a")
    # draw the target's own effect here, so that its true prevalence is known
    pi_t = float(_sigmoid(_logit(SHIFT_BASE) + float(rng.normal(0.0, cfg.s_u))))
    target = draw_cohort(dataclasses.replace(cfg, s_u=0.0), 1, rng,
                         label_base_rate=pi_t,
                         site_label_prefix=f"bp{n_aux}_{rep}t",
                         require_both_classes=False)
    fit = fit_bbse(head, aux, target.x, _bbse_seed_rng(target.x, None),
                   target_site_id=None)
    truth = dict(c0=c0, c1=c1, pi_s=population_prevalence(cfg.base_rate),
                 q=c0 * (1.0 - pi_t) + c1 * pi_t)
    row = dict(n_aux=n_aux, rep=rep, declined=bool(fit.declined),
               reason=fit.reason or None, pi_t_site=round(pi_t, 6))
    for name, value in truth.items():
        lo, hi = fit.diagnostics[f"{name}_ci"]
        row[f"covers_{name}"] = bool(lo <= value <= hi)
    row["covers_joint4"] = all(row[f"covers_{name}"] for name in truth)
    return row


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--fits", type=int, default=N_FITS)
    args = ap.parse_args(argv)
    out = output_dir(args.out)
    cfg = SimConfig()
    head = fixed_head(cfg)
    c0, c1 = confusion_rates(head, cfg)
    rows = [one_fit(head, c0, c1, n_aux, rep, cfg)
            for n_aux in N_AUX for rep in range(args.fits)]
    write_csv(os.path.join(out, "label_shift_intervals.csv"), rows, FIELDS)
    for n_aux in N_AUX:
        fitted = [r for r in rows if r["n_aux"] == n_aux and not r["declined"]]
        miss = np.mean([not r["covers_joint4"] for r in fitted])
        print(f"{n_aux} auxiliary hospitals: {len(fitted)} fits, "
              f"miss rate {miss:.4f}")


if __name__ == "__main__":
    main()
