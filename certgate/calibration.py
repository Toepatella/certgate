"""The calibration panel (Table S5, Figure S2). Added after the eICU data were
read; descriptive, and no part of the certificate.

For the answered and the deferred records of one held-out pool it reports
whether predicted risks match observed death rates. For the answered records it
also gives the Brier score of a reference model minus this model's, on the
records that have a reference prediction.

Intervals resample hospitals, not records: 2,000 draws of the pool's hospitals
with replacement, and the middle 95% of the recomputed statistic.
"""

import hashlib

import numpy as np

SEED = 20260731                                # its own; not the protocol seed
BIN_EDGES = (0.0, 0.02, 0.05, 0.10, 0.20, 0.35, 0.55, 1.01)   # 1.01 keeps risk 1
THRESHOLD = 0.5                                # predicted death at this risk
N_BOOT, MAX_ATTEMPTS = 2000, 4000
MIN_HOSPITALS = 10                             # no interval with fewer
LOGIT_EPS = 1e-6                               # risks are kept this far from 0, 1
FIT_TOL, FIT_MAX_ITER = 1e-8, 100


# ---- resampling hospitals ---------------------------------------------------

def input_digest(p, answered, site, y, p_ref):
    """A hash of everything the panel depends on. It seeds the resampling, so
    the same input always gives the same intervals."""
    h = hashlib.sha256(b"srp/1")
    for a in (p, answered.view(np.uint8), site, y, p_ref):
        h.update(a.dtype.str.encode() + repr(a.shape).encode() + a.tobytes())
    h.update(repr(THRESHOLD).encode() + repr(BIN_EDGES).encode())
    return h.hexdigest()


def stream(digest, name):
    """The random stream of one statistic."""
    key = hashlib.sha256(f"{digest}|{name}".encode()).digest()
    return np.random.default_rng(np.random.SeedSequence(
        [SEED] + [int.from_bytes(key[i:i + 4], "big") for i in (0, 4, 8, 12)]))


def interval(statistic, site, n_sites, rng):
    """95% interval of a statistic over resampled hospitals, or None.

    statistic takes how often each hospital was drawn. It returns None for a
    draw on which it is undefined, which is drawn again, and NaN when it cannot
    be computed, which gives up the interval.
    """
    if len(np.unique(site)) < MIN_HOSPITALS:
        return None
    draws = []
    for _ in range(MAX_ATTEMPTS):
        drawn = rng.integers(0, n_sites, n_sites)
        value = statistic(np.bincount(drawn, minlength=n_sites))
        if value is not None:
            draws.append(value)
        if len(draws) == N_BOOT:
            break
    if len(draws) < N_BOOT or not np.isfinite(draws).all():
        return None
    lo, hi = np.quantile(draws, [0.025, 0.975], axis=0)
    return lo, hi


def per_hospital(values, site, n_sites):
    return np.bincount(site, weights=values, minlength=n_sites)


# ---- the statistics ---------------------------------------------------------

def curve(p, y):
    """Mean predicted risk and observed death rate in each of the seven bins."""
    which = np.searchsorted(BIN_EDGES, p, side="right") - 1
    out = []
    for b in range(len(BIN_EDGES) - 1):
        inside = which == b
        out.append(dict(
            n=int(inside.sum()),
            mean_predicted=float(p[inside].mean()) if inside.any() else None,
            observed=float(y[inside].mean()) if inside.any() else None))
    return out


def calibration_error(p, y, site, n_sites):
    """Expected calibration error: the average gap between predicted risk and
    death rate over the bins, weighted by records. Returned as a function of how
    often each hospital is drawn."""
    n_bins = len(BIN_EDGES) - 1
    cell = site * n_bins + np.searchsorted(BIN_EDGES, p, side="right") - 1

    def total(values):
        return np.bincount(cell, weights=values, minlength=n_sites * n_bins
                           ).reshape(n_sites, n_bins)
    n, risk, deaths = total(np.ones(len(p))), total(p), total(y)

    def error(times):
        count = times @ n
        if count.sum() == 0:
            return None
        gap = np.abs(times @ risk - times @ deaths)
        return gap.sum() / count.sum()
    return error


def fit_line(p, y, weight):
    """Intercept and slope of a logistic regression of the outcome on the log-odds
    of the predicted risk, by Newton's method. NaN if it does not converge."""
    p = np.clip(p, LOGIT_EPS, 1 - LOGIT_EPS)
    x = np.column_stack([np.ones(len(p)), np.log(p / (1 - p))])
    beta = np.zeros(2)
    for _ in range(FIT_MAX_ITER):
        with np.errstate(over="ignore"):
            mu = 1 / (1 + np.exp(-x @ beta))
        curvature = x.T @ ((weight * mu * (1 - mu))[:, None] * x)
        try:
            step = np.linalg.solve(curvature, x.T @ (weight * (y - mu)))
        except np.linalg.LinAlgError:
            break
        beta = beta + step
        if np.abs(step).max() < FIT_TOL:
            return beta
    return np.full(2, np.nan)


def brier_difference(p, y, site, n_sites, p_ref):
    """Reference model's Brier score minus this model's, on the records that
    have a reference prediction. A function of the hospitals drawn."""
    have = np.isfinite(p_ref)
    n = per_hospital(have.astype(float), site, n_sites)
    ref = per_hospital(np.where(have, (np.nan_to_num(p_ref) - y) ** 2, 0.0),
                       site, n_sites)
    own = per_hospital(np.where(have, (p - y) ** 2, 0.0), site, n_sites)

    def difference(times):
        if times @ n == 0:
            return None
        return (times @ ref - times @ own) / (times @ n)
    return difference


# ---- the panel --------------------------------------------------------------

def _rounded(v):
    return round(float(v), 6) if v is not None and np.isfinite(v) else None


def _ends(ci, i=None):
    """An interval as {"lo", "hi"}, for the i-th value of a pair if given."""
    if ci is None:
        return None
    lo, hi = ci if i is None else (ci[0][i], ci[1][i])
    return dict(lo=_rounded(lo), hi=_rounded(hi))


def panel(head, target, answered, p_ref):
    """The panel for one held-out pool.

    answered is the mask the certificate deployed, all False if nothing was
    certified. p_ref holds the reference model's risks, NaN where it has none.
    """
    p, y, site = head.predict_proba(target.x), target.y, target.site_id
    n_sites = target.n_sites
    digest = input_digest(p, answered, site, y, p_ref)
    everyone = np.ones(n_sites, dtype=int)
    groups = dict(answered=answered, declined=~answered,
                  all=np.ones(len(p), dtype=bool))
    out = dict(reliability={}, calibration={}, ece={}, skill={}, composition={})
    for name, inside in groups.items():
        died, called = y[inside], p[inside] >= THRESHOLD
        n = int(inside.sum())
        out["skill"][name] = dict(model_error_rate=_rounded(
            (called != died).mean()) if n else None)
        out["composition"][name] = dict(n=n, n_predicted_positive=int(called.sum()),
                                        n_observed_positive=int(died.sum()))

    for name in ("answered", "declined"):
        inside = groups[name]
        pp, yy, ss = p[inside], y[inside].astype(float), site[inside]
        error = calibration_error(pp, yy, ss, n_sites)
        line = fit_line(pp, yy, np.ones(len(pp)))
        point = error(everyone)
        out["reliability"][name] = [
            dict(n=b["n"], mean_predicted=_rounded(b["mean_predicted"]),
                 observed=_rounded(b["observed"])) for b in curve(pp, yy)]
        out["ece"][name] = dict(ece=_rounded(point))
        out["calibration"][name] = dict(slope=_rounded(line[1]),
                                        intercept=_rounded(line[0]))
        if name == "answered":                   # the intervals the paper prints
            ci = interval(error, ss, n_sites, stream(digest, "answered/ece"))
            out["ece"][name]["ci"] = _ends(ci)
            ci = None if not np.isfinite(line).all() else interval(
                lambda times: fit_line(pp, yy, times[ss]), ss, n_sites,
                stream(digest, "answered/calibration"))
            out["calibration"][name]["ci"] = None if ci is None else dict(
                slope=_ends(ci, 1), intercept=_ends(ci, 0))

    pp, yy, ss, ref = (a[answered] for a in (p, y.astype(float), site, p_ref))
    have = np.isfinite(ref)
    difference = brier_difference(pp, yy, ss, n_sites, ref)
    out["brier"] = dict(reference=dict(
        n_available=int(have.sum()),
        brier_difference=_rounded(difference(everyone)),
        ci=dict(brier_difference=_ends(interval(
            difference, ss[have], n_sites,
            stream(digest, "answered/brier_reference"))))))
    return out
