"""Error rate of the betting test when the true mean sits exactly at the budget.

POST-HOC; certifies nothing. The validity grid's true error lies far below the
10% budget, so its 0 of 200 exceedances say little about error control. Here
every calibration summary Z_c has mean exactly alpha. The null hypothesis
E[Z] >= alpha is then true, every certificate is wrong, and the share of
repetitions that certify estimates the test's level, which must not exceed
DELTA.

Single test: both budgets; 50 (the minimum-hospitals gate), 74 (eICU), 83 (the
simulation grid) and 160 calibration hospitals; two families of laws:

  summary laws   Z drawn directly: Bernoulli(alpha); 1 with probability eps,
                 else the constant that makes the mean alpha (eps 0.01, 0.03
                 and the extremal value of the information-floor argument);
                 alpha or Bernoulli(alpha), even odds; alpha +/- 0.02; two
                 Beta laws.
  hospital laws  sizes from the simulation generator, every case answered, and
                 a hospital error rate e_c with mean alpha drawn independently
                 of size: Beta with standard deviation alpha/2; 0 or 2 alpha,
                 even odds; 1 with probability alpha, else 0. Z_c follows from
                 the binomial error count and the influence cap, so its mean is
                 alpha exactly.

Whole walk: 23 thresholds at 83 hospitals, Bernoulli(alpha) summaries, drawn
afresh per threshold or shared by all. A control orders the walk by the
calibration summaries themselves, which the method forbids; it must break the
level, or this check could not detect a broken test.

The grid runs a row-wise copy of certify.wsr_reject for speed. The first 2,000
rows of every cell also go through wsr_reject itself, and one disagreement
stops the run. The walk calls the package functions directly.

Run: python -m experiments.boundary_level --out DIR     (about 8 minutes)
Writes BOUNDARY_level.csv and BOUNDARY_level.json; never overwrites either.
The released copy is experiments/boundary-level/.

Refs: SPEC "Experiments", boundary level.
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
from experiments.derive_fixpass_numbers import assert_not_frozen, run_block
from experiments.run_eicu import _write_json
from experiments.run_synthetic import _rate_ci95, _write_csv

POST_HOC = ("POST-HOC (2026-12-12): level of the betting test at the boundary "
            "of its null hypothesis; certifies nothing, and no certified "
            "quantity descends from it.")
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
        lo, hi = _rate_ci95(k, total)
        rows.append(dict(part=part, alpha=alpha, n=n, law=name, reps=total,
                         certified=k, rate=round(k / total, 6), ci95_lo=lo,
                         ci95_hi=hi))
        print(f"{part:12s} {alpha:.2f} {n:4d} {name:46s} {k / total:.5f}",
              flush=True)
    return rows


def headline(rows):
    def top(sel):
        r = max(sel, key=lambda x: x["rate"])
        return {f: r[f] for f in FIELDS}
    single = [r for r in rows if r["part"] == "single test"]
    walk = [r for r in rows if r["part"] == "walk"]
    control = [r for r in rows if r["part"] == "walk control"]
    return dict(
        delta=DELTA, n_single_test_cells=len(single),
        highest_single_test=top(single),
        highest_hospital_law=top([r for r in single
                                  if r["law"].startswith("hospitals")]),
        highest_walk=top(walk),
        lowest_control_rate=min(r["rate"] for r in control),
        cells_with_interval_above_delta=sum(r["ci95_lo"] > DELTA
                                            for r in single + walk))


def main(argv=None, reps=REPS, walk_reps=WALK_REPS):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True, help="directory to write into")
    out = ap.parse_args(argv).out
    paths = [os.path.join(out, "BOUNDARY_level." + x) for x in ("csv", "json")]
    for p in paths:
        assert_not_frozen(p)
        if os.path.exists(p):
            raise SystemExit(f"{p} exists and is never overwritten "
                             "(reason=output-exists)")
    rows = run(reps, walk_reps)
    doc = dict(post_hoc=POST_HOC, seed=MASTER_SEED, headline=headline(rows),
               _run=run_block([]))
    os.makedirs(out, exist_ok=True)
    _write_csv(paths[0], rows, FIELDS)
    _write_json(paths[1], doc, "boundary_level")
    return doc


if __name__ == "__main__":
    main()
