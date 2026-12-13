"""Loading data, with strict checks.

Hospitals are the unit of independence, so one hospital split in two by a
spelling difference would make a certificate too easy to earn. Doubtful input is
refused, never guessed at.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

import numpy as np

_INT_LEXEME = re.compile(r"^[+-]?\d+$")


class CohortError(ValueError):
    """Raised when input breaks a rule; the message says which."""


def _nrows(a) -> int:
    """Length of the first axis; 0 for a scalar."""
    arr = np.asarray(a)
    return int(arr.shape[0]) if arr.ndim >= 1 else 0


@dataclass(frozen=True)
class Cohort:
    """Records from several hospitals: predictors x, outcomes y, hospital of each record."""

    x: np.ndarray
    y: np.ndarray
    site_id: np.ndarray
    site_labels: tuple[str, ...]

    def __post_init__(self):
        x, y, site_id = self.x, self.y, self.site_id
        if not (isinstance(x, np.ndarray) and x.ndim == 2):
            raise CohortError("Cohort: x must be a 2-D ndarray (n, d)")
        if x.dtype != np.float64:
            raise CohortError("Cohort: x must be float64")
        if not np.isfinite(x).all():
            raise CohortError("Cohort: x contains non-finite values (NaN/inf)")
        if not (isinstance(y, np.ndarray) and y.ndim == 1
                and y.dtype.kind == "b"):
            raise CohortError("Cohort: y must be a 1-D bool ndarray")
        if not (isinstance(site_id, np.ndarray) and site_id.ndim == 1
                and site_id.dtype.kind in ("i", "u")):
            raise CohortError("Cohort: site_id must be a 1-D integer ndarray")
        if not (x.shape[0] == y.shape[0] == site_id.shape[0]):
            raise CohortError("Cohort: length mismatch between x, y, site_id")
        labels = self.site_labels
        if not (isinstance(labels, tuple)
                and all(isinstance(s, str) for s in labels)):
            raise CohortError("Cohort: site_labels must be a tuple of str")
        if len(set(labels)) != len(labels):
            raise CohortError(
                "Cohort: site_labels must be unique -- a repeated label "
                "declares one physical site spanning two independent clusters")
        if site_id.size:
            if int(site_id.min()) < 0 or int(site_id.max()) >= len(labels):
                raise CohortError(
                    "Cohort: site_id must lie in [0, len(site_labels))")

    @property
    def n(self) -> int:
        return int(self.x.shape[0])

    @property
    def d(self) -> int:
        return int(self.x.shape[1])

    @property
    def n_sites(self) -> int:
        return len(self.site_labels)

    @property
    def site_sizes(self) -> np.ndarray:
        """Records per hospital."""
        return np.bincount(self.site_id, minlength=self.n_sites)


def coerce_labels(raw, positive_label, allow_absent_positive: bool = False) -> np.ndarray:
    """Turn a two-valued outcome column into booleans.

    Refuses missing values, a third value, or an absent positive label, which is
    usually a typing error. allow_absent_positive accepts a target pool in which
    nobody had the outcome.
    """
    arr = np.asarray(raw)
    if arr.ndim != 1:
        raise CohortError("coerce_labels: labels must be 1-D")
    flat = arr.ravel()
    kind = arr.dtype.kind
    if kind in ("f", "c"):
        if not np.isfinite(arr).all():
            raise CohortError("coerce_labels: non-finite (NaN/inf) label value present; labels must be complete")
    elif kind == "O":
        for v in flat.tolist():
            if v is None:
                raise CohortError("coerce_labels: missing (None) label value present")
            if isinstance(v, float) and np.isnan(v):
                raise CohortError("coerce_labels: NaN label value present")
    pos_mask = np.asarray(arr == positive_label, dtype=bool)
    if not pos_mask.any():
        if not allow_absent_positive:
            raise CohortError(f"coerce_labels: positive_label {positive_label!r} not present among labels")
        observed = set(flat.tolist())
        if len(observed) > 1:
            raise CohortError(
                f"coerce_labels: positive_label {positive_label!r} absent and "
                f"{len(observed)} distinct label values present; the all-negative "
                f"opt-in admits only a single observed value, got "
                f"{sorted(map(repr, observed))!r}")
        return pos_mask
    other_set = set(flat[~pos_mask].tolist())
    if len(other_set) > 1:
        raise CohortError(
            f"coerce_labels: more than two distinct label values -- "
            f"positive {positive_label!r} plus {sorted(map(repr, other_set))!r}")
    return pos_mask


def _canonical_site_id(s) -> str:
    """A hospital identifier as clean text: 1 and 1.0 agree, and invisible
    characters and outer spaces are removed. Missing identifiers are refused.
    """
    if s is None:
        raise CohortError(
            "densify_sites: missing (None) site id -- site identity is the "
            "unit of statistical independence and must be complete")
    if isinstance(s, (float, np.floating)):
        if np.isnan(s):
            raise CohortError(
                "densify_sites: NaN site id -- site identity must be complete")
        f = float(s)
        if not np.isfinite(f):
            raise CohortError(
                "densify_sites: non-finite site id -- site identity must be "
                "complete")
        if abs(f) >= 2.0 ** 53:
            raise CohortError(
                f"densify_sites: float site id {f!r} at or beyond 2**53 -- "
                f"integer resolution is lost at this magnitude and distinct "
                f"sites could silently merge; supply the id as int or string")
        return str(int(f)) if f.is_integer() else repr(f)
    if isinstance(s, (int, np.integer)) and not isinstance(s, bool):
        return str(int(s))
    text = unicodedata.normalize("NFKC", str(s))
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = text.strip()
    if not text:
        raise CohortError(
            "densify_sites: empty/whitespace-only site id -- site identity "
            "must be complete")
    return text


def _normalized_site_id(canonical: str) -> str:
    """A looser form, ignoring case and number format, used only to detect two
    spellings of one hospital.
    """
    t = canonical.casefold()
    if _INT_LEXEME.match(t):
        return str(int(t))
    try:
        f = float(t)
    except ValueError:
        return t
    if np.isfinite(f) and abs(f) < 2.0 ** 53:
        return str(int(f)) if f.is_integer() else repr(f)
    return t


def normalized_label(s) -> str:
    """The form in which hospitals are compared between cohorts."""
    return _normalized_site_id(_canonical_site_id(s))


def densify_sites(raw_site_ids) -> tuple[np.ndarray, tuple[str, ...]]:
    """Number the hospitals 0 to K - 1; returns the numbers and the names.

    Refuses a column in which two names differ only in case, spacing or number
    format.
    """
    labels_str = np.array([_canonical_site_id(s) for s in raw_site_ids],
                          dtype=object)
    uniq = np.unique(labels_str)
    by_norm: dict[str, list[str]] = {}
    for lab in uniq.tolist():
        by_norm.setdefault(_normalized_site_id(lab), []).append(lab)
    collisions = {k: v for k, v in by_norm.items() if len(v) > 1}
    if collisions:
        detail = "; ".join(f"{sorted(v)!r}" for v in collisions.values())
        raise CohortError(
            f"densify_sites: distinct site ids that differ only cosmetically "
            f"(case/whitespace/numeric spelling): {detail} -- the site column "
            f"is dirty; clean it rather than letting one hospital split into "
            f"multiple 'independent' clusters")
    label_to_idx = {lab: i for i, lab in enumerate(uniq.tolist())}
    dense = np.array([label_to_idx[s] for s in labels_str.tolist()], dtype=np.int64)
    return dense, tuple(str(u) for u in uniq.tolist())


def make_cohort(x, y, site_id, site_labels=None, expect_features=None,
                require_both_classes=True) -> Cohort:
    """Build a cohort after checking lengths, types, missing values and classes."""
    if not (_nrows(x) == _nrows(y) == _nrows(site_id)):
        raise CohortError("make_cohort: length mismatch between x, y, site_id")

    try:
        x = np.asarray(x, dtype=np.float64)
    except (ValueError, TypeError) as e:
        raise CohortError("make_cohort: x must be float64-convertible") from e
    if x.ndim != 2:
        raise CohortError("make_cohort: x must be 2-D (n, d)")
    if not np.isfinite(x).all():
        raise CohortError("make_cohort: x contains non-finite values (NaN/inf)")

    y = np.asarray(y)
    if y.ndim != 1:
        raise CohortError(
            "make_cohort: y must be 1-D; an (n,1) column broadcasts predict!=y "
            "into an (n,n) matrix downstream")
    if y.dtype.kind != "b":
        raise CohortError("make_cohort: y must be bool dtype; use coerce_labels to map raw labels")

    site_id = np.asarray(site_id)
    if site_id.ndim != 1:
        raise CohortError("make_cohort: site_id must be 1-D")
    if site_id.dtype.kind not in ("i", "u"):
        raise CohortError("make_cohort: site_id must be integer dtype; use densify_sites")
    site_id = site_id.astype(np.int64)
    if site_id.size == 0 or site_id.min() < 0:
        raise CohortError("make_cohort: site_id must be non-empty and >= 0")
    max_id = int(site_id.max())
    present = np.bincount(site_id, minlength=max_id + 1)
    if (present == 0).any():
        raise CohortError("make_cohort: site_id not dense; missing index in 0..max; use densify_sites")
    n_sites = max_id + 1

    if site_labels is None:
        site_labels = tuple(str(i) for i in range(n_sites))
    else:
        site_labels = tuple(str(s) for s in site_labels)
        if len(site_labels) != n_sites:
            raise CohortError(
                f"make_cohort: site_labels length {len(site_labels)} != number of dense sites {n_sites}")
        if len(set(site_labels)) != n_sites:
            dupes = sorted({s for s in site_labels if site_labels.count(s) > 1})
            raise CohortError(
                f"make_cohort: repeated site_labels {dupes!r} -- a repeated "
                f"label declares one physical site, which cannot span two "
                f"independent clusters")

    if expect_features is not None and x.shape[1] != expect_features:
        raise CohortError(f"make_cohort: expected {expect_features} features, got {x.shape[1]}")

    if require_both_classes and not (bool(y.any()) and bool((~y).any())):
        raise CohortError("make_cohort: both classes must be present (found only one)")

    return Cohort(x=x, y=y, site_id=site_id, site_labels=site_labels)


def from_raw(x, y_raw, positive_label, site_ids_raw, *,
             require_both_classes: bool = True) -> Cohort:
    """Build a cohort from raw outcomes and hospital identifiers.

    require_both_classes=False is for target pools only.
    """
    y = coerce_labels(y_raw, positive_label,
                      allow_absent_positive=not require_both_classes)
    dense, labels = densify_sites(site_ids_raw)
    return make_cohort(x, y, dense, site_labels=labels,
                       require_both_classes=require_both_classes)


def assert_site_disjoint(**named) -> None:
    """Refuse cohorts that share a hospital, under any spelling."""
    items = list(named.items())
    norm = [(name, {normalized_label(s): s for s in c.site_labels})
            for name, c in items]
    for i in range(len(norm)):
        name_a, map_a = norm[i]
        for j in range(i + 1, len(norm)):
            name_b, map_b = norm[j]
            overlap = set(map_a) & set(map_b)
            if overlap:
                pairs = sorted((map_a[k], map_b[k]) for k in overlap)
                raise CohortError(
                    f"assert_site_disjoint: cohorts {name_a!r} and {name_b!r} "
                    f"share sites (raw label pairs, compared under the "
                    f"canonical normal form) {pairs!r}")
