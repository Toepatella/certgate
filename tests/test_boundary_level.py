"""Level of the betting test at the null boundary (SPEC "Experiments")."""

import csv
import json
import os

import numpy as np
import pytest

from certgate.certify import influence_atoms, wsr_reject
from certgate.constants import DELTA, M_INFLUENCE
from experiments import boundary_level as bl

RELEASED = os.path.join(os.path.dirname(os.path.abspath(bl.__file__)),
                        "boundary-level")


def test_every_law_has_mean_exactly_at_the_budget():
    """Otherwise the null is not at its boundary and the rates mean nothing."""
    rng = np.random.default_rng(3)
    for part, alpha, n, name, draw, _ in bl.cells():
        if part != "single test" or n != 74:
            continue
        z = draw(rng, 20_000, n)
        assert -1e-12 <= z.min() and z.max() <= 1 + 1e-12
        assert abs(z.mean() - alpha) < 5 * z.std() / np.sqrt(z.size), name


def test_hospital_summary_is_the_package_summary():
    sizes, errors = np.array([30, 400, 100, 2500]), np.array([3, 90, 0, 2500])
    err = np.concatenate([np.arange(n) < k for n, k in zip(sizes, errors)])
    z = influence_atoms(np.ones(len(err)), err, np.repeat(np.arange(4), sizes),
                        4, [0.55], 0.10, M=M_INFLUENCE)[0]
    assert np.allclose(z, bl.hospital_summary(sizes, errors, 0.10), atol=1e-12)


def test_row_copy_matches_wsr_reject():
    rng = np.random.default_rng(5)
    for alpha in (0.05, 0.10):
        z = rng.random((300, 83)) < alpha * 0.6      # low enough to certify often
        want = [wsr_reject(row, alpha, DELTA) for row in z]
        assert 0 < sum(want) < 300
        assert list(bl.reject_rows(z.astype(float), alpha)) == want


def test_run_writes_once_and_refuses_frozen_dirs(tmp_path, monkeypatch):
    few = [c for c in bl.cells() if c[2] == 83 and c[1] == 0.10
           and c[3] in ("Bernoulli", "hospitals, rates spread")
           or c[0] != "single test"]
    monkeypatch.setattr(bl, "cells", lambda: few)
    doc = bl.main(["--out", str(tmp_path)], reps=3_000, walk_reps=20)
    assert doc["headline"]["n_single_test_cells"] == 2
    with pytest.raises(SystemExit, match="output-exists"):
        bl.main(["--out", str(tmp_path)], reps=10, walk_reps=1)
    with pytest.raises(SystemExit, match="frozen"):
        bl.main(["--out", os.path.join(bl.assert_not_frozen.__globals__["EXP_DIR"],
                                       "out")])


def _released():
    with open(os.path.join(RELEASED, "BOUNDARY_level.csv"),
              encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    with open(os.path.join(RELEASED, "BOUNDARY_level.json"),
              encoding="utf-8") as fh:
        return rows, json.load(fh)["headline"]


def test_released_run_keeps_the_level_and_its_control_does_not():
    """The values the paper quotes, recomputed from the released rows."""
    rows, head = _released()
    single = [r for r in rows if r["part"] == "single test"]
    walk = [r for r in rows if r["part"] == "walk"]
    control = [r for r in rows if r["part"] == "walk control"]
    assert (len(single), len(walk), len(control)) == (87, 4, 2)
    assert all(int(r["reps"]) == bl.REPS for r in single)
    assert all(int(r["reps"]) == bl.WALK_REPS for r in walk + control)
    assert max(int(r["certified"]) for r in single) == 18165      # 4.54%
    assert max(int(r["certified"]) for r in walk) == 945          # 4.7%
    assert sum(r["certified"] == "0" for r in single) == 62
    assert min(float(r["rate"]) for r in control) == 0.3532
    assert all(float(r["rate"]) <= DELTA for r in single + walk)
    assert head["highest_single_test"]["rate"] == round(18165 / bl.REPS, 6)
    assert head["cells_with_interval_above_delta"] == 0


def test_released_cell_regenerates():
    """One of the hospital cells, in full."""
    cell = next(c for c in bl.cells() if c[1] == 0.10 and c[2] == 50
                and c[3] == "hospitals, a few always wrong")
    row = next(r for r in _released()[0] if r["alpha"] == "0.1"
               and r["n"] == "50" and r["law"] == cell[3])
    assert bl.level_cell(cell[4], cell[1], cell[2], cell[5]) \
        == int(row["certified"]) == 13495
