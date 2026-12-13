"""The two measurements used to check certificates."""
import numpy as np
from scipy.stats import binom, binomtest

from certgate.harness import wilson_lcb, hard_violation, exceedance_reference


def test_hard_violation_criterion():
    """Violated exactly when the Wilson lower bound exceeds alpha."""
    alpha = 0.10
    assert not hard_violation(np.array([], dtype=bool), alpha)   # empty set
    # 3/20 = 15% raw > alpha, but the LCB is ~0.062 < alpha: not hard
    e = np.zeros(20, dtype=bool)
    e[:3] = True
    assert wilson_lcb(3, 20) < alpha
    assert abs(wilson_lcb(3, 20) - 0.0616) < 1e-4
    assert not hard_violation(e, alpha)
    # 60/200 = 30%: LCB ~0.25 > alpha: hard
    e2 = np.zeros(200, dtype=bool)
    e2[:60] = True
    assert wilson_lcb(60, 200) > alpha
    assert hard_violation(e2, alpha)


def test_exceedance_reference_matches_brute_force():
    """P(K/n > alpha) at the boundary p = alpha, against brute force."""
    for n, alpha in ((30, 0.10), (100, 0.10), (100, 0.05), (37, 0.10)):
        k_thresh = int(np.floor(alpha * n + 1e-9))
        brute = sum(binom.pmf(k, n, alpha) for k in range(k_thresh + 1, n + 1))
        assert abs(exceedance_reference(n, alpha) - brute) < 1e-10
    # n=100, alpha=0.10: K > 10 strictly (10/100 == alpha is not an exceedance)
    assert abs(exceedance_reference(100, 0.10)
               - float(binom.sf(10, 100, 0.10))) < 1e-12
    assert exceedance_reference(0, 0.10) == 0.0


def test_wilson_lcb_matches_the_scipy_reference_implementation():
    """Cross-check against SciPy, not a closed form re-typed in this file."""
    for level in (0.95, 0.90):
        two_sided = 1.0 - 2.0 * (1.0 - level)
        for k, n in ((0, 50), (1, 7), (3, 50), (10, 100), (25, 100),
                     (99, 100), (100, 100)):
            ours = wilson_lcb(k, n, level=level)
            ref = binomtest(k, n).proportion_ci(
                confidence_level=two_sided, method="wilson").low
            assert abs(ours - ref) < 1e-12, (k, n, level, ours, ref)
