"""The check of the betting test with the true mean exactly at the budget."""

import numpy as np

from certgate.certify import influence_atoms, wsr_reject
from certgate.constants import DELTA, M_INFLUENCE
from experiments import boundary_level as bl
from experiments.common import read_csv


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


def test_one_saved_setting_regenerates():
    """One of the hospital settings, in full."""
    cell = next(c for c in bl.cells() if c[1] == 0.10 and c[2] == 50
                and c[3] == "hospitals, a few always wrong")
    saved = read_csv("out/boundary_level.csv", alpha="0.1", n="50", law=cell[3])
    assert bl.level_cell(cell[4], cell[1], cell[2], cell[5]) \
        == int(saved[0]["certified"])
