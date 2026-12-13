"""The risk model: a logistic regression that standardises its own inputs.

The certificate is valid however good or bad the model is.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
from sklearn.linear_model import LogisticRegression

from certgate.constants import HEAD_C, HEAD_MAX_ITER, SD_REL_TOL

if TYPE_CHECKING:
    from certgate.validate import Cohort


def _sigmoid(z):
    """Logistic function, accurate in both tails."""
    z = np.asarray(z, dtype=np.float64)
    # np.where computes both branches; the unused one may overflow
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        return np.where(z >= 0, 1.0 / (1.0 + np.exp(-z)), np.exp(z) / (1.0 + np.exp(z)))


@dataclass
class Head:
    """A fitted model. All methods take raw, unstandardised predictors."""

    coef: np.ndarray
    intercept: float
    mu: np.ndarray
    sd: np.ndarray

    def logit(self, x):
        x = np.asarray(x, dtype=np.float64)
        z = (x - self.mu) / self.sd
        return self.intercept + z @ self.coef

    def predict_proba(self, x):
        return _sigmoid(self.logit(x))

    def predict(self, x):
        return self.predict_proba(x) >= 0.5

    def score(self, x):
        """Confidence: the larger of the predicted risk and one minus it."""
        p1 = self.predict_proba(x)
        return np.maximum(p1, 1.0 - p1)


def fit_head(train: "Cohort") -> Head:
    """Fit the L2-regularised logistic model on standardised predictors.

    A predictor that is constant in the training data is not scaled.
    """
    x = np.asarray(train.x, dtype=np.float64)
    mu = x.mean(axis=0)
    sd = x.std(axis=0)
    sd_safe = np.where(sd > SD_REL_TOL * np.maximum(1.0, np.abs(mu)), sd, 1.0)
    z = (x - mu) / sd_safe
    clf = LogisticRegression(C=HEAD_C, max_iter=HEAD_MAX_ITER)
    clf.fit(z, np.asarray(train.y))
    coef = clf.coef_.ravel().astype(np.float64)
    intercept = float(clf.intercept_[0])
    return Head(coef=coef, intercept=intercept, mu=mu, sd=sd_safe)
