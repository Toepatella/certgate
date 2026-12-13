"""How far each eICU re-split was from certifying, in the test's own units.

    python -m experiments.eicu_margin --data EXTRACT --out DIR

The margin is the budget minus the mean per-hospital summary on the auxiliary
hospitals, at the threshold where it is largest; it is what the walk order
ranks by. The certificate file holds an approximation of it, computed from
pooled records (margin_proxy here). Both are compared with the information
floor, below which no valid test can be sure of certifying.

Needs the credentialed eICU data. Takes about a minute and writes
EICU_margin_exact.csv, one row per re-split and budget, hospital averages only.
"""

import argparse
import os

from certgate.certify import influence_atoms, margin_floor
from certgate.constants import ALPHA_LADDER, DELTA, M_INFLUENCE, TAU_GRID
from certgate.model import fit_head
from certgate.pipeline import _feasibility
from experiments import eicu_etl as etl
from experiments.common import output_dir, write_csv
from experiments.run_eicu import _build_cohorts

FIELDS = ["replicate", "alpha", "n_cal_carrying", "floor", "margin_atom",
          "margin_proxy", "ratio_atom", "ratio_proxy"]


def margins(aux, n_cal, head):
    """One row per budget for one re-split."""
    score, err = head.score(aux.x), head.predict(aux.x) != aux.y
    rows = []
    for alpha in ALPHA_LADDER:
        summaries = influence_atoms(score, err, aux.site_id, aux.n_sites,
                                    TAU_GRID, alpha, M_INFLUENCE)
        margin = float((alpha - summaries.mean(axis=1)).max())
        proxy = _feasibility(head, aux, alpha, n_cal)["margin"]
        floor = float(margin_floor(n_cal, DELTA, alpha))
        rows.append(dict(alpha=alpha, n_cal_carrying=n_cal, floor=round(floor, 6),
                         margin_atom=round(margin, 6),
                         margin_proxy=round(proxy, 6),
                         ratio_atom=round(margin / floor, 6),
                         ratio_proxy=round(proxy / floor, 6)))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--replicates", type=int, default=20)
    args = ap.parse_args(argv)
    out = output_dir(args.out)
    x_raw, _, meta = etl.build_raw(args.data, arm="primary", verbose=False)
    y_raw = etl.labels(meta)
    site_raw = [str(s) for s in meta["site_raw"]]
    rows = []
    for r in range(args.replicates):
        idx, _ = etl.site_split(site_raw, replicate=r)
        x, _ = etl.impute(x_raw, idx["train"])
        c = _build_cohorts(x, y_raw, site_raw, idx, "primary", r)
        n_cal = int((c["cal"].site_sizes > 0).sum())
        rows += [dict(replicate=r, **row)
                 for row in margins(c["aux"], n_cal, fit_head(c["train"]))]
        print(f"re-split {r + 1} of {args.replicates} done", flush=True)
    write_csv(os.path.join(out, "EICU_margin_exact.csv"), rows, FIELDS)


if __name__ == "__main__":
    main()
