"""Supplementary Tables S7 and S8, from a replay of the validity experiment.

    python -m experiments.simulation_tables                  (about 2 minutes)

Replays the 200 draws of E1 at the default heterogeneity scale through the main
walk alone.

Table S8 repeats the walk at seven influence caps M. At M = 100 the replay must
give the saved threshold on every draw where the main walk set it, or the
script stops.
Table S7 counts right and wrong predictions among answered and deferred records
at the saved thresholds.

Prints both tables and checks every cell against the paper. Writes nothing.
"""

import numpy as np
from scipy.stats import norm

from certgate.constants import ALPHA_LADDER, M_INFLUENCE, TAU_GRID
from certgate.data import SimConfig, draw_cohort
from experiments.common import read_csv, rng as make_rng
from experiments.paper_numbers import check, check_cells, table
from experiments.run_synthetic import (ANCHOR_SITES, EVAL_SITES, Walk,
                                       draw_split, rm_on_pool)

CAPS = (25, 50, 100, 200, 500, 1000, 5000)
DRAWS = 200


def counts(y, called):
    return np.array([(y & called).sum(), (~y & called).sum(),
                     (y & ~called).sum(), (~y & ~called).sum()])


def replay():
    saved = read_csv("out/E1_validity.csv", s_u="0.5", alpha="0.1")
    cfg = SimConfig(s_u=0.5)
    sweep = {(M, a): [] for M in CAPS for a in ALPHA_LADDER}
    beyond = {M: [] for M in CAPS}
    answered, deferred, compared = np.zeros(4, int), np.zeros(4, int), 0
    for r in range(DRAWS):
        rng = make_rng(1, 0, r)
        _, aux, cal, head = draw_split(cfg, ANCHOR_SITES, rng)
        draw_cohort(cfg, 1, rng, site_label_prefix=f"e1t0_{r}",
                    require_both_classes=False)          # keeps E1's stream
        pool = draw_cohort(cfg, EVAL_SITES, rng, site_label_prefix=f"e1v0_{r}")
        score, called = head.score(pool.x), head.predict(pool.x)
        sizes = cal.site_sizes
        for M in CAPS:
            beyond[M].append(np.maximum(sizes - M, 0).sum() / sizes.sum())
            walk = Walk(head, aux, cal, M)
            for alpha in ALPHA_LADDER:
                dep = walk.deployed(alpha)
                if dep is None:
                    continue
                tau = float(TAU_GRID[dep])
                sweep[M, alpha].append((tau, (score >= tau).mean(),
                                        rm_on_pool(head, pool, tau, M)))
                if (M, alpha) == (M_INFLUENCE, 0.10) and \
                        saved[r]["deploy_mode"] == "baseline":
                    compared += 1
                    if abs(tau - float(saved[r]["tau"])) > 1e-9:
                        raise SystemExit(f"draw {r}: replay deploys {tau}, "
                                         f"saved {saved[r]['tau']}")
        kept = score >= float(saved[r]["tau"])
        answered += counts(pool.y[kept], called[kept])
        deferred += counts(pool.y[~kept], called[~kept])
    return sweep, beyond, answered, deferred, compared


def main():
    sweep, beyond, answered, deferred, compared = replay()
    check("thresholds reproduced", compared, "194")
    print("Table S8")
    for M, cells in zip(CAPS, table("Table S8."), strict=True):
        loose = np.array(sweep[M, 0.10])
        row = [M, np.mean(beyond[M]), len(loose) / DRAWS]
        if len(loose):
            row += [*loose.mean(axis=0), (loose[:, 2] > 0.10).mean()]
        check_cells(f"M = {M}", cells, row + [len(sweep[M, 0.05]) / DRAWS])
    print("Table S7")
    for name, (tp, fp, fn, tn), cells in zip(
            ("answered", "deferred"), (answered, deferred), table("Table S7."),
            strict=True):
        n = tp + fp + fn + tn
        check_cells(name, cells[1:], [
            n, tp, fp, fn, tn, (tp + fn) / n, (fp + fn) / n, tp / (tp + fn),
            tn / (tn + fp), tp / (tp + fp), tn / (tn + fn)])
    cfg = SimConfig()
    check("share of simulated hospitals above the cap",
          norm.sf((np.log(M_INFLUENCE + 1) - cfg.size_mu) / cfg.size_sigma),
          "90%")


if __name__ == "__main__":
    main()
