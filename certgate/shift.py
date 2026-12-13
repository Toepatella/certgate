"""The secondary, label-shift mode (supplement C).

Assumes that only outcome prevalence differs between calibration and target.
Four quantities are estimated: the model's confusion rates c0 and c1 and the
source prevalence from the auxiliary hospitals, and the positive-call rate q
from the target. Their intervals give a range for the prevalence odds ratio rho.
A threshold is certified only if the betting test passes at both ends of it.

Half of delta goes to the intervals and half to the test. The mode declines, with
a reason, when its inputs cannot support it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from scipy.stats import beta as _beta_dist

from .constants import (ALPHA_LADDER, BBSE_DELTA_CONF, BBSE_DELTA_BET,
                        BBSE_BONFERRONI, BBSE_GAP_FLOOR, BBSE_BOOT,
                        BBSE_BOOT_MAX_ATTEMPTS, BBSE_MIN_TARGET_SITES,
                        PI_CLIP, M_INFLUENCE, TAU_GRID, MODE_BBSE)
from .certify import (influence_atoms, walk_order, wsr_reject,
                      certification_rng)

if TYPE_CHECKING:
    from .validate import Cohort
    from .model import Head


# Added after the results were read (Supplementary Table S1); no number moved.
BBSE_MIN_AUX_SITES = 10


@dataclass
class BBSEFit:
    """A fitted correction, or the reason there is none."""
    declined: bool
    reason: str
    rho_lo: float
    rho_hi: float
    rho_point: float
    diagnostics: dict
    walk_orders: dict = field(default_factory=dict)


_DIAG_KEYS = ("n_target", "n_target_sites", "min_target_sites", "q_target",
              "q_ci", "c0", "c1", "pi_s", "c0_ci", "c1_ci", "pi_s_ci",
              "gap_lo", "n_boot", "n_attempts", "rho_lo", "rho_hi",
              "rho_point")


def bbse_diagnostics(**known) -> dict:
    """Diagnostics with a fixed set of keys; None where not computed."""
    unknown = set(known) - set(_DIAG_KEYS)
    if unknown:
        raise ValueError(
            f"bbse_diagnostics: unknown keys {sorted(unknown)} -- the stable "
            f"key set is {list(_DIAG_KEYS)}")
    d = {k: None for k in _DIAG_KEYS}
    d.update(known)
    return d


def _decline(reason: str, diag: dict) -> BBSEFit:
    """A fit that declined, with its reason."""
    nan = float("nan")
    return BBSEFit(True, reason, nan, nan, nan, diag)


def _q_interval(pred, target_site_id, lvl, rng):
    """Interval for the target's positive-call rate.

    One hospital: exact Clopper-Pearson. Ten or more: a bootstrap over hospitals.
    """
    pred = np.asarray(pred, dtype=bool)
    n = int(pred.shape[0])
    k = int(pred.sum())
    uniq = dense = None
    if target_site_id is not None:
        sid = np.asarray(target_site_id)
        uniq, dense = np.unique(sid, return_inverse=True)
    n_sites = 1 if uniq is None else int(len(uniq))
    if n_sites <= 1:
        q_lo = float(_beta_dist.ppf(lvl / 2.0, k, n - k + 1)) if k > 0 else 0.0
        q_hi = (float(_beta_dist.ppf(1.0 - lvl / 2.0, k + 1, n - k))
                if k < n else 1.0)
        return q_lo, q_hi, n_sites
    k_s = np.bincount(dense, weights=pred.astype(float), minlength=n_sites)
    n_s = np.bincount(dense, minlength=n_sites).astype(float)
    draws = np.empty(BBSE_BOOT)
    for b in range(BBSE_BOOT):
        idx = rng.integers(0, n_sites, n_sites)
        draws[b] = k_s[idx].sum() / n_s[idx].sum()
    q_lo = float(np.quantile(draws, lvl / 2.0))
    q_hi = float(np.quantile(draws, 1.0 - lvl / 2.0))
    return q_lo, q_hi, n_sites


def _site_stats(head: "Head", cohort: "Cohort") -> np.ndarray:
    """Per hospital: records, deaths, deaths called, and survivors called."""
    yhat = head.predict(cohort.x)
    n_sites = cohort.n_sites
    n = np.bincount(cohort.site_id, minlength=n_sites).astype(float)
    pos = np.bincount(cohort.site_id, weights=cohort.y.astype(float),
                      minlength=n_sites)
    p1p = np.bincount(cohort.site_id,
                      weights=(yhat & cohort.y).astype(float),
                      minlength=n_sites)
    p1n = np.bincount(cohort.site_id,
                      weights=(yhat & ~cohort.y).astype(float),
                      minlength=n_sites)
    return np.stack([n, pos, p1p, p1n])


def rho_box_interval(q_lo, q_hi, q_point, lo, hi, point):
    """Smallest and largest odds ratio over the four intervals, and the estimate.

    The odds ratio is monotone in each quantity, so the extremes are at the
    corners. Prevalences are clipped to [PI_CLIP, 1 - PI_CLIP].
    """
    def rho_of(q, c0, c1, pi_s):
        pi_t = np.clip((q - c0) / (c1 - c0), PI_CLIP, 1.0 - PI_CLIP)
        pi_s = np.clip(pi_s, PI_CLIP, 1.0 - PI_CLIP)
        return (pi_t / (1.0 - pi_t)) / (pi_s / (1.0 - pi_s))

    corners = [rho_of(q, c0, c1, ps)
               for q in (q_lo, q_hi)
               for c0 in (lo[0], hi[0])
               for c1 in (lo[1], hi[1])
               for ps in (lo[2], hi[2])]
    return (float(min(corners)), float(max(corners)),
            float(rho_of(q_point, *point)))


def fit_bbse(head: "Head", aux: "Cohort", target_x, rng,
             target_site_id=None, *, score_aux=None, err_aux=None) -> BBSEFit:
    """Estimate the four intervals and the range of the odds ratio.

    Declines, in this order: no target records; 2 to 9 target hospitals; fewer
    than ten auxiliary hospitals carrying either outcome class; too few valid
    resamples; confusion rates too close together; or a target rate outside what
    the confusion rates allow.
    """
    stats = _site_stats(head, aux)
    n_sites = stats.shape[1]
    n_target = int(np.asarray(target_x).shape[0])
    if n_target == 0:
        return _decline("bbse-empty-target", bbse_diagnostics(n_target=0))
    if target_site_id is not None:
        sid = np.asarray(target_site_id)
        if sid.ndim != 1 or sid.shape[0] != n_target:
            raise ValueError(
                "fit_bbse: target_site_id must be 1-D and aligned with "
                "target_x (reason=bad-target-site-id)")
        n_ts = int(len(np.unique(sid)))
        if 2 <= n_ts < BBSE_MIN_TARGET_SITES:
            return _decline("bbse-target-clustering", bbse_diagnostics(
                n_target=n_target, n_target_sites=n_ts,
                min_target_sites=BBSE_MIN_TARGET_SITES))
    pos_sites = int((stats[1] > 0).sum())
    neg_sites = int(((stats[0] - stats[1]) > 0).sum())
    if min(pos_sites, neg_sites) < BBSE_MIN_AUX_SITES:
        return _decline("bbse-aux-clustering",
                        bbse_diagnostics(n_target=n_target))
    pred_t = head.predict(target_x)
    q_t = float(np.asarray(pred_t, dtype=float).mean())

    def params(cols):
        s = stats[:, cols].sum(axis=1)
        n_, pos, p1p, p1n = s
        neg = n_ - pos
        if pos < 1 or neg < 1:
            return None
        return p1n / neg, p1p / pos, pos / n_

    point = params(np.arange(n_sites))

    valid = []
    n_attempts = 0
    while len(valid) < BBSE_BOOT and n_attempts < BBSE_BOOT_MAX_ATTEMPTS:
        b = params(rng.integers(0, n_sites, n_sites))
        n_attempts += 1
        if b is not None:
            valid.append(b)
    if point is None or len(valid) < BBSE_BOOT:
        return _decline("bbse-degenerate-bootstrap", bbse_diagnostics(
            n_target=n_target, q_target=q_t,
            n_boot=len(valid), n_attempts=n_attempts))

    boots = np.array(valid)
    lvl = BBSE_DELTA_CONF / BBSE_BONFERRONI
    lo = np.quantile(boots, lvl / 2.0, axis=0)
    hi = np.quantile(boots, 1.0 - lvl / 2.0, axis=0)
    q_lo, q_hi, n_target_sites = _q_interval(pred_t, target_site_id, lvl, rng)

    diag = bbse_diagnostics(
        q_target=q_t, q_ci=(q_lo, q_hi),
        n_target=n_target, n_target_sites=n_target_sites,
        c0=float(point[0]), c1=float(point[1]),
        pi_s=float(point[2]),
        c0_ci=(float(lo[0]), float(hi[0])),
        c1_ci=(float(lo[1]), float(hi[1])),
        pi_s_ci=(float(lo[2]), float(hi[2])),
        gap_lo=float(lo[1] - hi[0]),
        n_boot=len(valid), n_attempts=n_attempts)

    if lo[1] - hi[0] < BBSE_GAP_FLOOR:
        return _decline("bbse-ill-conditioned", diag)

    # written as "not (...)" so that a missing value also declines
    if not (lo[0] <= q_lo and q_hi <= hi[1]):
        return _decline("bbse-misspecified", diag)

    rho_lo, rho_hi, rho_point = rho_box_interval(q_lo, q_hi, q_t, lo, hi,
                                                 point)
    diag.update(rho_lo=rho_lo, rho_hi=rho_hi, rho_point=rho_point)

    if score_aux is None:
        score_aux = head.score(aux.x)
    if err_aux is None:
        err_aux = head.predict(aux.x) != aux.y
    w_pt = np.where(aux.y, rho_point, 1.0)
    wmax_pt = max(1.0, rho_point)
    orders = {}
    for alpha in ALPHA_LADDER:
        atoms = influence_atoms(score_aux, err_aux, aux.site_id, n_sites,
                                TAU_GRID, alpha, M_INFLUENCE,
                                weights=w_pt, wmax=wmax_pt)
        orders[alpha] = walk_order(atoms)

    return BBSEFit(False, "", rho_lo, rho_hi, rho_point, diag, orders)


def certify_bbse(head: "Head", fit: BBSEFit, cal: "Cohort", alpha, *,
                 score=None, err=None) -> dict:
    """The threshold walk at one budget, tested at both ends of the odds ratio.

    Both ends are enough: the sign of E[Z] - alpha is linear in rho, so if both
    ends are within budget, everything between them is.
    """
    if fit.declined:
        return dict(certified=[], tau_idx=None, tau=None, reason=fit.reason)

    n_cal_sites = cal.n_sites
    if score is None:
        score = head.score(cal.x)
    if err is None:
        err = head.predict(cal.x) != cal.y
    atom_sets = []
    for rho in (fit.rho_lo, fit.rho_hi):
        # reweight deaths by rho, which turns source into target prevalence
        w = np.where(cal.y, rho, 1.0)
        atom_sets.append(influence_atoms(score, err, cal.site_id, n_cal_sites,
                                         TAU_GRID, alpha, M_INFLUENCE,
                                         weights=w, wmax=max(1.0, rho)))
    endpoint_rngs = (
        certification_rng(alpha, MODE_BBSE, "lo"),
        certification_rng(alpha, MODE_BBSE, "hi"),
    )

    certified = []
    # a threshold must pass at both ends
    for t in fit.walk_orders[alpha]:
        ok = all(wsr_reject(atoms[t], alpha, BBSE_DELTA_BET, rng=r)
                 for atoms, r in zip(atom_sets, endpoint_rngs))
        if ok:
            certified.append(int(t))
        else:
            break

    if not certified:
        return dict(certified=[], tau_idx=None, tau=None, reason="failsafe")

    deployed = min(certified, key=lambda t: TAU_GRID[t])
    return dict(certified=certified, tau_idx=deployed,
                tau=float(TAU_GRID[deployed]), reason=None)
