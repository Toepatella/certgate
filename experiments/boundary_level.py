"""Error rate of the betting test when the true mean sits exactly at the budget.

    python -m experiments.boundary_level --out DIR            (about 8 minutes)

The validity simulation's true error lies far below the 10% budget, so its 0 of
200 exceedances say little about error control. Here every per-hospital summary
has mean exactly at the budget, so every certificate is wrong, and the share of
repetitions that certify must stay at or below 5%.

Single test: both budgets; 50, 74 (eICU), 83 (simulation) and 160 calibration
hospitals; eight laws drawn for the summary directly, and three for hospitals
of simulated size whose error rates average the budget.

Whole walk: 23 thresholds at 83 hospitals, drawn afresh per threshold or shared
by all. A control orders the walk by the calibration hospitals, which the
method forbids. It must break the 5% level, or this check could not detect a
broken test.

The single tests run a row-wise copy of certify.wsr_reject for speed; the first
2,000 rows of each setting also go through the original, and one disagreement
stops the run. Writes boundary_level.csv, one row per setting.
"""

import argparse
import os

import numpy as np

from certgate.certify import (certification_rng, fixed_sequence_walk,
                              walk_order, wsr_reject)
from certgate.constants import (ALPHA_LADDER, DELTA, M_INFLUENCE, TAU_GRID,
                                WSR_LAMBDA_CAP, WSR_MU0, WSR_S2_0,
                                WSR_VAR_FLOOR)
from certgate.data import SimConfig
from experiments.common import exact_interval, output_dir, write_csv

MASTER_SEED = 20261206
REPS, BATCH, CHECKED = 400_000, 25_000, 2_000
WALK_REPS, WALK_N = 20_000, 83
N_HOSPITALS = (50, 74, 83, 160)
FIELDS = ("part", "alpha", "n", "law", "reps", "certified", "rate", "ci95_lo",
          "ci95_hi")


def reject_rows(z, alpha, delta=DELTA):
    """certify.wsr_reject on every row of z at once (no permutation)."""
    b, n = z.shape
    bar = np.log(1.0 / delta)
    log_wealth, hit = np.zeros(b), np.zeros(b, dtype=bool)
    mu, s2, cnt = np.full(b, WSR_MU0), np.full(b, WSR_S2_0), 1.0
    cap = WSR_LAMBDA_CAP / (1.0 - alpha)
    for t in range(n):
        lam = np.minimum(np.sqrt(2.0 * bar / (np.maximum(s2, WSR_VAR_FLOOR) * n)),
                         cap)
        log_wealth += np.log(np.maximum(1.0 + lam * (alpha - z[:, t]), 1e-300))
        hit |= log_wealth >= bar
        cnt += 1.0
        mu += (z[:, t] - mu) / cnt
        s2 += ((z[:, t] - mu) ** 2 - s2) / cnt
    return hit


def two_point(alpha, eps):
    v = (alpha - eps) / (1.0 - eps)                 # mean exactly alpha
    return lambda rng, b, n: np.where(rng.random((b, n)) < eps, 1.0, v)


def bernoulli(alpha):
    return lambda rng, b, n: (rng.random((b, n)) < alpha).astype(float)


def half_neutral(alpha):
    def draw(rng, b, n):
        neutral = rng.random((b, n)) < 0.5
        return np.where(neutral, alpha, bernoulli(alpha)(rng, b, n))
    return draw


def plus_minus(alpha, h):
    return lambda rng, b, n: np.where(rng.random((b, n)) < 0.5, alpha - h,
                                      alpha + h)


def beta(alpha, k):
    return lambda rng, b, n: rng.beta(alpha * k, (1.0 - alpha) * k, size=(b, n))


def summary_laws(alpha, n):
    """(name, sampler) pairs. The extremal law is left out where it does not
    exist, that is, where its base point would be negative."""
    laws = [("Bernoulli", bernoulli(alpha)),
            ("two-point 0.01", two_point(alpha, 0.01)),
            ("two-point 0.03", two_point(alpha, 0.03))]
    m_star = (1.0 - alpha) * (DELTA ** (-1.0 / n) - 1.0)
    if m_star <= alpha:
        laws.append(("two-point extremal",
                     two_point(alpha, m_star / (1.0 - alpha + m_star))))
    return laws + [("half neutral", half_neutral(alpha)),
                   ("alpha +/- 0.02", plus_minus(alpha, 0.02)),
                   ("Beta, k = 200", beta(alpha, 200.0)),
                   ("Beta, k = 20", beta(alpha, 20.0))]


def hospital_summary(sizes, errors, alpha):
    """Z_c when every case is answered (certify.influence_atoms in counts)."""
    weight = np.minimum(sizes, M_INFLUENCE) / (M_INFLUENCE * sizes)
    return weight * (errors - sizes * alpha) + alpha


def hospital_laws(alpha):
    cfg = SimConfig()

    def law(rate):
        def draw(rng, b, n):
            sizes = np.clip(np.exp(rng.normal(cfg.size_mu, cfg.size_sigma,
                                              (b, n))),
                            cfg.size_lo, cfg.size_hi).astype(int)
            return hospital_summary(sizes, rng.binomial(sizes, rate(rng, (b, n))),
                                    alpha)
        return draw
    k = 4.0 * (1.0 - alpha) / alpha - 1.0           # Beta sd = alpha / 2
    return [("hospitals, rates spread", law(
                 lambda rng, s: rng.beta(alpha * k, (1.0 - alpha) * k, s))),
            ("hospitals, half at twice the budget", law(
                lambda rng, s: np.where(rng.random(s) < 0.5, 0.0, 2 * alpha))),
            ("hospitals, a few always wrong", law(
                lambda rng, s: (rng.random(s) < alpha).astype(float)))]


def level_cell(draw, alpha, n, stream, reps=REPS):
    """Certifications in reps repetitions of one single-test cell."""
    rng = np.random.default_rng(np.random.SeedSequence([MASTER_SEED, *stream]))
    k = done = 0
    while done < reps:
        z = draw(rng, min(BATCH, reps - done), n)
        hit = reject_rows(z, alpha)
        if done == 0:
            for row, got in zip(z[:CHECKED], hit):
                if bool(wsr_reject(row, alpha, DELTA)) != got:
                    raise SystemExit("row-wise copy disagrees with "
                                     "certify.wsr_reject (reason=copy-mismatch)")
        k += int(hit.sum())
        done += len(z)
    return k


def walk_cell(alpha, kind, stream, reps=WALK_REPS):
    """Walks that certify anything when all 23 thresholds sit at the null."""
    rng = np.random.default_rng(np.random.SeedSequence([MASTER_SEED, *stream]))
    draw, nt, k = bernoulli(alpha), len(TAU_GRID), 0
    for _ in range(reps):
        if kind == "shared":
            atoms = np.tile(draw(rng, 1, WALK_N), (nt, 1))
        else:
            atoms = draw(rng, nt, WALK_N)
        aux = atoms if kind == "control" else draw(rng, nt, WALK_N)
        certified, _ = fixed_sequence_walk(atoms, walk_order(aux), alpha, DELTA,
                                           TAU_GRID,
                                           rng=certification_rng(alpha, 0))
        k += bool(certified)
    return k


WALKS = (("independent", 1, "23 thresholds, drawn afresh"),
         ("shared", 2, "23 thresholds, shared"),
         ("control", 7, "control: ordered by the calibration summaries"))


def cells():
    """Every cell as (part, alpha, n, law name, argument, stream)."""
    out, i, j = [], 0, 1000
    for alpha in ALPHA_LADDER:
        for n in N_HOSPITALS:
            for name, draw in summary_laws(alpha, n):
                i += 1
                out.append(("single test", alpha, n, name, draw, (i,)))
            for name, draw in hospital_laws(alpha):
                j += 1
                out.append(("single test", alpha, n, name, draw, (j,)))
    for a, alpha in enumerate(ALPHA_LADDER):
        for kind, s, name in WALKS:
            part = "walk control" if kind == "control" else "walk"
            out.append((part, alpha, WALK_N, name, kind, (7000, s + 7 * a)))
    return out


def run(reps=REPS, walk_reps=WALK_REPS):
    rows = []
    for part, alpha, n, name, arg, stream in cells():
        if part == "single test":
            total, k = reps, level_cell(arg, alpha, n, stream, reps)
        else:
            total, k = walk_reps, walk_cell(alpha, arg, stream, walk_reps)
        lo, hi = (round(v, 4) for v in exact_interval(k, total))
        rows.append(dict(part=part, alpha=alpha, n=n, law=name, reps=total,
                         certified=k, rate=round(k / total, 6), ci95_lo=lo,
                         ci95_hi=hi))
        print(f"{part:12s} {alpha:.2f} {n:4d} {name:46s} {k / total:.5f}",
              flush=True)
    return rows


def main(argv=None, reps=REPS, walk_reps=WALK_REPS):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    out = output_dir(ap.parse_args(argv).out)
    write_csv(os.path.join(out, "boundary_level.csv"), run(reps, walk_reps),
              FIELDS)


if __name__ == "__main__":
    main()
