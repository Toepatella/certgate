"""Which predictors go with deferral, and who is answered. Descriptive only.

A predictor's contribution to one prediction is its coefficient times its
standardised value.
"""
from __future__ import annotations

import numpy as np

from certgate.constants import PI_CLIP


def cohort_abstention_profile(head: "Head", x, answered_mask) -> dict:
    """Mean absolute contribution of each predictor among answered and deferred
    records, and the predictors ranked by the size of the difference. The
    ranking is empty when either group is.
    """
    x = np.asarray(x, dtype=np.float64)
    answered_mask = np.asarray(answered_mask, dtype=bool)
    z = (x - head.mu) / head.sd
    abs_phi = np.abs(z * head.coef)
    declined_mask = ~answered_mask
    d = head.coef.shape[0]
    mean_ans = abs_phi[answered_mask].mean(axis=0) if answered_mask.any() else np.full(d, np.nan)
    mean_dec = abs_phi[declined_mask].mean(axis=0) if declined_mask.any() else np.full(d, np.nan)
    gap = mean_ans - mean_dec
    if np.isnan(gap).all():
        gap_ranking = np.array([], dtype=np.int64)
    else:
        gap_ranking = np.argsort(-np.abs(gap))
    return {
        "mean_abs_phi_answered": mean_ans,
        "mean_abs_phi_declined": mean_dec,
        "gap": gap,
        "gap_ranking": gap_ranking,
        "n_answered": int(answered_mask.sum()),
        "n_declined": int(declined_mask.sum()),
    }


def composition(head: "Head", target_x, answered_mask, rho_point=None,
                oracle_y=None, *, pi_source=None, pi_train=None) -> dict:
    """Share of answered records with the outcome, counted up to three ways.

    predicted_class: records the model calls positive.
    bbse_true_class: the share implied by the label-shift fit. The model's odds
        carry the training prevalence pi_train, so they are multiplied by
        rho_point * odds(pi_source) / odds(pi_train).
    oracle_true_class: the true share, when outcomes are known.
    """
    target_x = np.asarray(target_x, dtype=np.float64)
    answered_mask = np.asarray(answered_mask, dtype=bool)
    n_ans = int(answered_mask.sum())
    pred = head.predict(target_x)

    pred_pos = int((np.asarray(pred, dtype=bool) & answered_mask).sum())
    out = {
        "predicted_class": {
            "tag": "estimated",
            "positive_fraction": (pred_pos / n_ans) if n_ans else float("nan"),
            "n_positive": pred_pos,
            "n_answered": n_ans,
        }
    }

    if rho_point is not None:
        if pi_source is None or pi_train is None:
            raise ValueError(
                "composition: rho_point needs pi_source (the S_aux prevalence "
                "BBSE divides out) and pi_train (the S_train prevalence the "
                "head's odds carry) (reason=missing-prior)")
        pi_train = float(pi_train)
        if not 0.0 < pi_train < 1.0:
            raise ValueError(
                f"composition: pi_train={pi_train!r} must lie in (0, 1) "
                f"(reason=bad-prior)")
        ps = float(np.clip(float(pi_source), PI_CLIP, 1.0 - PI_CLIP))
        mult = (float(rho_point) * (ps / (1.0 - ps))
                / (pi_train / (1.0 - pi_train)))
        p_h = np.asarray(head.predict_proba(target_x), dtype=np.float64)
        odds_h = p_h / np.clip(1.0 - p_h, 1e-12, None)
        odds_t = mult * odds_h
        p_t = odds_t / (1.0 + odds_t)
        out["bbse_true_class"] = {
            "tag": "estimated (label-shift assumption)",
            "positive_fraction": float(p_t[answered_mask].mean()) if n_ans else float("nan"),
            "expected_n_positive": float(p_t[answered_mask].sum()) if n_ans else float("nan"),
            "rho": float(rho_point),
            "odds_multiplier": float(mult),
            "pi_source": ps,
            "pi_train": pi_train,
            "n_answered": n_ans,
        }

    if oracle_y is not None:
        oracle_y = np.asarray(oracle_y, dtype=bool)
        opos = int((oracle_y & answered_mask).sum())
        out["oracle_true_class"] = {
            "tag": "diagnostic (oracle)",
            "positive_fraction": (opos / n_ans) if n_ans else float("nan"),
            "n_positive": opos,
            "n_answered": n_ans,
        }

    return out
