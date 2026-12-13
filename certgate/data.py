"""Simulated hospitals, and the split into training, auxiliary and calibration.

Hospital sizes are lognormal, clipped to [size_lo, size_hi]. Each hospital has
its own outcome prevalence: a normal effect with scale s_u on the log-odds.
Given the outcome, predictors are normal with the same distribution at every
hospital.

Two shifts can be simulated. Label shift changes the base prevalence only.
Concept shift changes the outcome's log-odds given the predictors. Both at once
is refused.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from certgate.constants import SPLIT_FRACTIONS
from certgate.model import _sigmoid
from certgate.validate import Cohort, CohortError, make_cohort


def _logit(p):
    p = np.asarray(p, dtype=np.float64)
    return np.log(p / (1.0 - p))


@dataclass
class SimConfig:
    """Generator settings; the defaults are the ones in supplement E."""

    d: int = 8
    sep: float = 2.2
    base_rate: float = 0.095
    s_u: float = 0.5
    size_mu: float = 6.0
    size_sigma: float = 1.1
    size_lo: int = 20
    size_hi: int = 5000

    def direction(self) -> np.ndarray:
        """Unit vector over the informative half of the predictors."""
        v = np.zeros(self.d)
        v[: max(1, self.d // 2)] = 1.0
        return v / np.linalg.norm(v)

    def mu(self, y) -> np.ndarray:
        """Mean of the predictors given outcome y."""
        return (0.5 if y else -0.5) * self.sep * self.direction()

    def posterior_logit(self, x, pi_site) -> np.ndarray:
        """True log-odds of the outcome given predictors and hospital."""
        w = self.sep * self.direction()
        return _logit(pi_site) + x @ w


def draw_cohort(cfg: SimConfig, n_sites: int, rng, *, label_base_rate=None,
                concept_intercept: float = 0.0,
                site_label_prefix: str = "s",
                require_both_classes: bool = True) -> Cohort:
    """Draw n_sites hospitals.

    label_base_rate sets a label shift, concept_intercept a concept shift. Give
    each cohort its own site_label_prefix, so that no two share a hospital.
    """
    concept = concept_intercept != 0.0
    if label_base_rate is not None and concept:
        raise ValueError(
            "label_base_rate composes only with the class-conditional (label-shift) path; "
            "combined label + concept shift is the unidentifiable regime by design")

    sizes = np.clip(
        np.exp(rng.normal(cfg.size_mu, cfg.size_sigma, n_sites)),
        cfg.size_lo, cfg.size_hi).astype(int)
    u = rng.normal(0.0, cfg.s_u, n_sites)
    n = int(sizes.sum())
    site_id = np.repeat(np.arange(n_sites), sizes)
    u_rec = u[site_id]

    base = cfg.base_rate if label_base_rate is None else label_base_rate
    pi_site_rec = _sigmoid(_logit(base) + u_rec)

    if not concept:
        y = rng.random(n) < pi_site_rec
        x = rng.normal(0.0, 1.0, (n, cfg.d)) + np.where(y[:, None], cfg.mu(1), cfg.mu(0))
    else:
        mix = rng.random(n) < pi_site_rec
        x = rng.normal(0.0, 1.0, (n, cfg.d)) + np.where(mix[:, None], cfg.mu(1), cfg.mu(0))
        lg = cfg.posterior_logit(x, pi_site_rec) + concept_intercept
        y = rng.random(n) < _sigmoid(lg)

    labels = tuple(f"{site_label_prefix}-{i:04d}" for i in range(n_sites))
    return make_cohort(x, y.astype(bool), site_id, site_labels=labels,
                       expect_features=cfg.d,
                       require_both_classes=require_both_classes)


def subset_sites(cohort: Cohort, keep_dense_ids) -> Cohort:
    """Keep only the listed hospitals."""
    keep = np.unique(np.asarray(keep_dense_ids, dtype=np.int64))
    if keep.size and (keep.min() < 0 or keep.max() >= cohort.n_sites):
        raise CohortError("subset_sites: keep id out of range 0..n_sites-1")
    keep_mask = np.zeros(cohort.n_sites, dtype=bool)
    keep_mask[keep] = True
    rec_mask = keep_mask[cohort.site_id]
    remap = np.full(cohort.n_sites, -1, dtype=np.int64)
    remap[keep] = np.arange(keep.size)
    new_site_id = remap[cohort.site_id[rec_mask]]
    new_labels = tuple(cohort.site_labels[i] for i in keep.tolist())
    return make_cohort(cohort.x[rec_mask], cohort.y[rec_mask], new_site_id, site_labels=new_labels)


def split_sites(cohort: Cohort, rng) -> tuple[Cohort, Cohort, Cohort]:
    """Split hospitals, never records, 40/20/40 into training, auxiliary and
    calibration.
    """
    n_sites = cohort.n_sites
    perm = rng.permutation(n_sites)
    f_train, f_aux, _ = SPLIT_FRACTIONS
    n_train = int(round(f_train * n_sites))
    n_aux = int(round(f_aux * n_sites))
    train_ids = perm[:n_train]
    aux_ids = perm[n_train:n_train + n_aux]
    cal_ids = perm[n_train + n_aux:]
    return (subset_sites(cohort, train_ids),
            subset_sites(cohort, aux_ids),
            subset_sites(cohort, cal_ids))
