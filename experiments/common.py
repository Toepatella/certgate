"""Small helpers shared by the experiment scripts."""

import csv
import json
import os

import numpy as np
from scipy.stats import binomtest

from certgate.constants import SEED

HERE = os.path.dirname(os.path.abspath(__file__))


def rng(*parts):
    """Random generator fixed by the protocol seed and the given indices."""
    return np.random.default_rng(np.random.SeedSequence([SEED, *parts]))


def exact_interval(k, n):
    """Clopper-Pearson 95% interval for k of n."""
    ci = binomtest(int(k), int(n)).proportion_ci(0.95, method="exact")
    return float(ci.low), float(ci.high)


def read_csv(name, **where):
    """Rows of a saved table under experiments/ whose columns equal where."""
    with open(os.path.join(HERE, name), newline="", encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh)
                if all(r[k] == v for k, v in where.items())]


def read_json(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as fh:
        return json.load(fh)


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def output_dir(path):
    """Create an output folder; refuse experiments/, which holds saved results."""
    full = os.path.normcase(os.path.abspath(path))
    here = os.path.normcase(HERE)
    if full == here or full.startswith(here + os.sep):
        raise SystemExit(f"{path} is inside experiments/, which holds the "
                         f"saved results; choose a folder outside it")
    os.makedirs(path, exist_ok=True)
    return path
