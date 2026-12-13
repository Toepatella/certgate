"""Two measurements used to check certificates. Neither affects one.

hard_violation asks whether one pool's error is clearly above the budget. The
certificate does not bound single hospitals, so this is a diagnostic.
exceedance_reference gives how often a pool whose true error equals the budget
lands above it by chance.
"""

import numpy as np
from scipy.stats import binom, norm

SIZE_BINS = ((0, 30), (30, 100), (100, 300), (300, np.inf))


def wilson_lcb(k, n, level=0.95):
    """One-sided Wilson lower bound on the proportion k / n."""
    if n <= 0:
        return 0.0
    z = float(norm.ppf(level))
    phat = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = phat + z2 / (2.0 * n)
    half = z * np.sqrt(phat * (1.0 - phat) / n + z2 / (4.0 * n * n))
    lower = (center - half) / denom
    return float(min(1.0, max(0.0, lower)))


def hard_violation(err_answered, alpha):
    """True when the 95% Wilson lower bound on the error is above alpha."""
    err_answered = np.asarray(err_answered)
    n = int(err_answered.shape[0])
    k = int(np.count_nonzero(err_answered))
    return bool(wilson_lcb(k, n) > alpha)


def exceedance_reference(n_answered, alpha):
    """Chance that n records, each wrong with probability alpha, give a rate above alpha."""
    if n_answered <= 0:
        return 0.0
    k_thresh = int(np.floor(alpha * n_answered + 1e-9))
    return float(binom.sf(k_thresh, n_answered, alpha))
