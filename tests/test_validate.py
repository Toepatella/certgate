"""Input checks: one hospital can never count as two, and bad data is refused."""
import numpy as np
import pytest

from certgate.validate import (Cohort, CohortError, coerce_labels,
                               densify_sites, make_cohort, assert_site_disjoint)


def _ok_kwargs(n=6, d=3, n_sites=3):
    x = np.arange(n * d, dtype=np.float64).reshape(n, d)
    y = (np.arange(n) % 2 == 0)                  # alternating, both classes, len n
    site_id = np.repeat(np.arange(n_sites), n // n_sites)
    return dict(x=x, y=y, site_id=site_id)


def test_nan_x_rejected():
    kw = _ok_kwargs()
    kw["x"] = kw["x"].copy()
    kw["x"][0, 0] = np.nan
    with pytest.raises(CohortError, match="non-finite"):
        make_cohort(**kw)


def test_int_labels_rejected_by_make_cohort_but_mapped_by_coerce():
    kw = _ok_kwargs()
    raw = np.array([1, 2, 1, 2, 1, 2])
    with pytest.raises(CohortError):
        make_cohort(x=kw["x"], y=raw, site_id=kw["site_id"])
    mapped = coerce_labels(raw, 2)
    assert mapped.dtype == bool
    assert mapped.tolist() == [False, True, False, True, False, True]


def test_nan_raw_labels_raise():
    with pytest.raises(CohortError):
        coerce_labels(np.array([1.0, np.nan, 2.0]), 2.0)


def test_disjointness_catches_overlap_and_passes_on_disjoint():
    a = make_cohort(**_ok_kwargs())
    a = Cohort(x=a.x, y=a.y, site_id=a.site_id, site_labels=("s0", "s1", "s2"))
    b = Cohort(x=a.x, y=a.y, site_id=a.site_id, site_labels=("s2", "s3", "s4"))
    with pytest.raises(CohortError, match="s2"):
        assert_site_disjoint(a=a, b=b)
    c = Cohort(x=a.x, y=a.y, site_id=a.site_id, site_labels=("t0", "t1", "t2"))
    assert_site_disjoint(a=a, c=c)               # disjoint -> no raise


def test_both_classes_required():
    kw = _ok_kwargs()
    kw["y"] = np.ones(6, dtype=bool)             # one class only
    with pytest.raises(CohortError, match="both classes"):
        make_cohort(**kw)


def test_target_pool_exempt_from_both_classes():
    """An all-negative target pool is legitimate at ~9.5% prevalence."""
    kw = _ok_kwargs()
    kw["y"] = np.zeros(6, dtype=bool)            # all-negative pool
    with pytest.raises(CohortError, match="both classes"):
        make_cohort(**kw)                        # strict default unchanged
    coh = make_cohort(**kw, require_both_classes=False)
    assert coh.n == 6 and not coh.y.any()

    # and the generator passes the flag through for single-site target draws
    from certgate.data import SimConfig, draw_cohort
    rng = np.random.default_rng(0)
    for _ in range(50):                          # small pools: all-negative likely
        t = draw_cohort(SimConfig(), 1, rng, site_label_prefix="tp",
                        require_both_classes=False)
        assert t.n >= 1                          # never raises, whatever the draw


def test_dirty_site_ids_whitespace_merges_to_one_site():
    """'H1' and 'H1 ' are one hospital with a dirty column, not two clusters."""
    dense, labels = densify_sites(np.array(["H1", "H1 ", "H2"], dtype=object))
    assert labels == ("H1", "H2")
    assert dense.tolist() == [0, 0, 1]


def test_dirty_site_ids_case_collision_raises():
    with pytest.raises(CohortError, match="cosmetic"):
        densify_sites(np.array(["h1", "H1", "H2"], dtype=object))


def test_numeric_int_float_ids_merge_to_one_site():
    """Actual numerics 1 and 1.0 are unambiguously the same id."""
    dense, labels = densify_sites(np.array([1, 1.0, 2, 2.0], dtype=object))
    assert labels == ("1", "2")
    assert dense.tolist() == [0, 0, 1, 1]


def test_missing_site_ids_rejected():
    """None, NaN and empty site ids never become a pseudo-site."""
    with pytest.raises(CohortError, match="None"):
        densify_sites(np.array(["A", None], dtype=object))
    with pytest.raises(CohortError, match="NaN"):
        densify_sites(np.array(["A", float("nan")], dtype=object))
    with pytest.raises(CohortError, match="empty"):
        densify_sites(np.array(["A", "   "], dtype=object))


def test_column_shaped_arrays_rejected():
    """A column-shaped array is a typed CohortError at the boundary."""
    for field in ("y", "site_id"):
        kw = _ok_kwargs()
        kw[field] = kw[field].reshape(-1, 1)
        with pytest.raises(CohortError, match="1-D"):
            make_cohort(**kw)


# ---- verification F2: cross-cohort identity uses the same normal form ------

def test_disjointness_catches_case_variant_overlap():
    """'h1' vs 'H1' must raise between cohorts, not only inside one."""
    kw = _ok_kwargs()
    base = make_cohort(**kw)
    a = Cohort(x=base.x, y=base.y, site_id=base.site_id,
               site_labels=("s-0008", "s-0010", "s-0012"))
    b = Cohort(x=base.x, y=base.y, site_id=base.site_id,
               site_labels=("S-0008", "S-0010", "S-0012"))
    with pytest.raises(CohortError, match="share sites"):
        assert_site_disjoint(a=a, b=b)
    c = Cohort(x=base.x, y=base.y, site_id=base.site_id,
               site_labels=("t-1", "t-2", "t-3"))
    assert_site_disjoint(a=a, c=c)               # genuinely disjoint: no raise
