"""The certificate: per-hospital summaries, the betting test and the threshold walk.

See the paper's Methods, from "The certified quantity" to "The threshold walk
and the two budgets", and the proof in supplement A.
"""

import hashlib

import numpy as np

from .constants import (SEED, ALPHA_LADDER, WSR_LAMBDA_CAP, WSR_VAR_FLOOR,
                        WSR_MU0, WSR_S2_0)


def influence_atoms(score, err, site_id, n_sites, tau_grid, alpha, M,
                    weights=None, wmax=1.0):
    """Per-hospital summaries Z_c in [0, 1], one row per threshold.

        Z_c = g_c / (M n_c) * sum over records of ans_i (err_i - alpha) + alpha

    with g_c = min(n_c, M). The mean of Z is at most alpha exactly when the
    certified quantity R_M is. A hospital that answers nothing gives exactly
    alpha and still counts as one hospital.

    weights, in [0, wmax], reweight records for the label-shift mode.
    """
    score = np.asarray(score, dtype=float)
    if not np.isfinite(score).all():
        raise ValueError(
            "influence_atoms: score contains non-finite values "
            "(reason=nonfinite-score)")
    sizes = np.bincount(site_id, minlength=n_sites).astype(float)
    # a hospital without records gets zero weight, so its summary is alpha
    g_over_Mn = np.where(sizes > 0,
                         np.minimum(sizes, M) / (M * np.maximum(sizes, 1.0)),
                         0.0)
    base = np.where(err, 1.0 - alpha, -alpha)
    if weights is not None:
        w = np.asarray(weights, dtype=float)
        if (not np.isfinite(w).all()) or w.min() < 0.0 or w.max() > wmax + 1e-12:
            raise ValueError(
                "influence_atoms: weights must be finite and in [0, wmax] "
                "(reason=bad-weights)")
        base = base * (w / wmax)
    out = np.empty((len(tau_grid), n_sites))
    for t, tau in enumerate(tau_grid):
        ans = score >= tau
        s = np.bincount(site_id, weights=base * ans, minlength=n_sites)
        out[t] = g_over_Mn * s + alpha
    return out


def wsr_reject(z, alpha, delta, rng=None):
    """Betting test of "the mean of z is at least alpha"; True certifies.

    The wealth starts at 1 and is multiplied by 1 + lam (alpha - z_t) for each
    hospital in turn. If the mean really is alpha or more, the chance that it
    ever reaches 1/delta is at most delta (Ville's inequality). Each bet lam
    uses only earlier hospitals, through their running mean and variance.

    rng draws the order in which the hospitals are processed.
    """
    z = np.asarray(z, dtype=float)
    if rng is not None:
        z = rng.permutation(z)
    n = len(z)
    log_inv_delta = np.log(1.0 / delta)
    log_wealth = 0.0
    mu, s2, cnt = WSR_MU0, WSR_S2_0, 1.0
    lam_cap = WSR_LAMBDA_CAP / (1.0 - alpha)
    for t in range(n):
        lam = min(np.sqrt(2.0 * log_inv_delta / (max(s2, WSR_VAR_FLOOR) * n)),
                  lam_cap)
        log_wealth += np.log(max(1.0 + lam * (alpha - z[t]), 1e-300))
        if log_wealth >= log_inv_delta:
            return True
        cnt += 1.0
        mu += (z[t] - mu) / cnt
        s2 += ((z[t] - mu) ** 2 - s2) / cnt
    return False


def margin_floor(n, delta, alpha):
    """Information floor ln(1/delta) (1 - alpha) / n.

    With a margin below it, no valid test can be sure of certifying. Reported
    as a diagnostic; it never blocks a certificate.
    """
    return np.log(1.0 / delta) * (1.0 - alpha) / n


def walk_order(atoms_aux):
    """Threshold order for the walk: largest estimated margin first.

    Uses the auxiliary hospitals only. Because the calibration hospitals play
    no part in the order, testing many thresholds costs no confidence.
    """
    return np.argsort(atoms_aux.mean(axis=1))


def fixed_sequence_walk(atoms, order, alpha, delta, tau_grid, rng=None):
    """Test thresholds in the given order and stop at the first failure.

    Returns the certified threshold indices and the one to deploy: the lowest
    certified threshold, which answers the most cases (None if there is none).
    """
    certified = []
    for t in order:
        if wsr_reject(atoms[t], alpha, delta, rng=rng):
            certified.append(int(t))
        else:
            break
    if not certified:
        return [], None
    deployed = min(certified, key=lambda t: tau_grid[t])
    return certified, deployed


def certification_rng(alpha, mode_idx, stream=""):
    """The random stream that orders the calibration hospitals.

    Fixed by the protocol seed, the budget, the mode and a stream name, so it
    cannot be chosen after seeing data. The target's name is left out on
    purpose: one calibration set gives one threshold for every target.
    """
    h = hashlib.sha256(str(stream).encode()).digest()
    return np.random.default_rng(np.random.SeedSequence(
        [SEED, ALPHA_LADDER.index(alpha), mode_idx,
         int.from_bytes(h[:4], "big"), int.from_bytes(h[4:8], "big")]))
