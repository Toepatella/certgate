"""The report: the certificate and its wording, estimates and diagnostics.

Every block has a tier, so that an estimate is never read as a guarantee.
"""

import datetime
import hashlib
import importlib.metadata
import platform

import numpy as np

from certgate.constants import (SEED, ALPHA_LADDER, BBSE_DELTA_CONF, DELTA,
                                M_INFLUENCE, TAU_GRID)
from certgate.explain import composition, cohort_abstention_profile

_PACKAGES = ("numpy", "scipy", "scikit-learn")
_ASSUMPTION = {"baseline": "exchangeability", "bbse": "label shift"}


def provenance(**arrays_and_meta) -> dict:
    """Versions, seed, a hash of every array passed in, and a time stamp."""
    versions = {}
    for pkg in _PACKAGES:
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            versions[pkg] = "unknown"
    input_hashes, meta = {}, {}
    for name, obj in arrays_and_meta.items():
        if isinstance(obj, np.ndarray):
            arr = np.ascontiguousarray(obj)
            h = hashlib.sha256()
            h.update(arr.dtype.str.encode())
            h.update(repr(arr.shape).encode())
            h.update(arr.tobytes())
            input_hashes[name] = h.hexdigest()
        else:
            meta[name] = obj
    return {
        "python": platform.python_version(),
        "packages": versions,
        "seed": int(SEED),
        "input_hashes": input_hashes,
        "meta": meta,
        "timestamp_utc": datetime.datetime.now(
            datetime.timezone.utc).isoformat(),
    }


def _statement(alpha: float, modes) -> str:
    """The certificate's wording. tests/test_report.py fixes the exact text."""
    assumption = " or ".join(_ASSUMPTION[m] for m in modes)
    if "bbse" in modes and "baseline" in modes:
        head_clause = (
            f"With confidence >= {1.0 - DELTA:.2f}, the M={M_INFLUENCE} "
            f"influence-weighted answered-set risk is <= {alpha} under the "
            f"tagged assumption ({assumption}): under exchangeability this is "
            f"the risk averaged over the population of sites from which the "
            f"calibration sites were drawn (probability over the calibration "
            f"draw); under label shift it is that population risk reweighted "
            f"to the target class prevalence identified by the BBSE "
            f"correction (probability over the joint draw of the calibration "
            f"sites, the auxiliary split and the target pool).")
    elif "bbse" in modes:
        head_clause = (
            f"Under the tagged assumption ({assumption}), with probability "
            f">= {1.0 - DELTA:.2f} over the joint draw of the calibration "
            f"sites, the auxiliary split and the target pool, the "
            f"M={M_INFLUENCE} influence-weighted answered-set risk, averaged "
            f"over the site population and reweighted to the target class "
            f"prevalence identified by the BBSE correction, is <= {alpha}.")
    else:
        head_clause = (
            f"Under the tagged assumption ({assumption}), with probability "
            f">= {1.0 - DELTA:.2f} over the draw of calibration sites, the "
            f"M={M_INFLUENCE} influence-weighted answered-set risk, averaged "
            f"over the population of sites from which the calibration sites "
            f"were drawn, is <= {alpha}.")
    parts = [
        head_clause,
        "This bounds a site-population average, NOT any individual site's "
        "answered error rate: under between-site heterogeneity individual "
        "sites can exceed alpha while the average stays within budget, at a "
        "rate this certificate does not measure or bound.",
        "It is NOT a bound on this batch's realized error count, which exceeds "
        "alpha at binomial-dispersion rates even under a valid certificate.",
    ]
    # the main walk ignores the target, so one certificate serves every pool
    if "bbse" not in modes:
        parts.append(
            "In the exchangeable mode the certified thresholds are a function "
            f"of the calibration draw alone -- one 1-{DELTA:.2f} event shared "
            f"by every target pool the certificate is applied to.")
    parts.append(
        f"The operative rung is the strictest certified alpha, a data-driven "
        f"selection over the {{{ALPHA_LADDER[0]}, {ALPHA_LADDER[1]}}} ladder; "
        f"the selected claim holds jointly at probability "
        f">= {1.0 - len(ALPHA_LADDER) * DELTA:.2f}.")
    parts.append(
        "Concept shift and combined shift are OUT OF SCOPE and undetectable "
        "from unlabeled data -- the certificate is void there.")
    if "bbse" in modes:
        parts.append(
            "The [rho_lo, rho_hi] box covers FOUR estimated parameters "
            f"(c0, c1, pi_source, q_target) at Bonferroni "
            f"delta_conf={BBSE_DELTA_CONF}, spent over the auxiliary (S_aux) "
            "site split and the target pool, not the calibration draw named "
            "above. The (c0, c1, pi_source) intervals are percentile cluster "
            "bootstraps -- asymptotic, with realized joint coverage at small "
            "cluster counts measurably below nominal (see METHODS); the "
            "q_target interval is finite-sample Clopper-Pearson for "
            "single-site pools and an asymptotic percentile cluster "
            "bootstrap for multi-site pools.")
        parts.append(
            "Under label shift the odds ratio rho takes its source odds from "
            "pi_source, the record-pooled source prevalence, while the "
            "estimand weights sites by influence, so the reweighted risk is "
            "at the target class prevalence exactly where the record-pooled "
            "and influence-weighted source prevalences coincide, and "
            "otherwise at the prevalence whose odds are rho times those of "
            "the influence-weighted source prevalence.")
    return " ".join(parts)


def _bootstrap_estimate(head, cal, tau, weights=None, n_boot=500,
                        max_attempts=None):
    """Estimated error among answered calibration records, with a hospital
    bootstrap interval. Pooled over records, so it is not R_M. Missing, never
    zero, when nothing is answered.
    """
    rng = np.random.default_rng(SEED)
    score = head.score(cal.x)
    err = head.predict(cal.x) != cal.y
    ans = score >= tau
    w = np.ones(cal.n, dtype=np.float64) if weights is None else np.asarray(
        weights, dtype=np.float64)
    n_sites = cal.n_sites
    num = np.bincount(cal.site_id, weights=w * ans * err, minlength=n_sites)
    den = np.bincount(cal.site_id, weights=w * ans, minlength=n_sites)
    total_den = den.sum()
    point = float(num.sum() / total_den) if total_den > 0 else float("nan")
    draws = []
    n_attempts = 0
    if max_attempts is None:
        max_attempts = 2 * n_boot
    while len(draws) < n_boot and n_attempts < max_attempts:
        idx = rng.integers(0, n_sites, n_sites)
        n_attempts += 1
        d = den[idx].sum()
        if d > 0:
            draws.append(num[idx].sum() / d)
    if len(draws) >= n_boot:
        lo, hi = (float(v) for v in np.quantile(draws, [0.025, 0.975]))
    else:
        lo = hi = float("nan")
    return dict(tier="estimated", point=point, ci95=(lo, hi),
                n_boot=len(draws), n_attempts=n_attempts)


def _rm_vs_unweighted(head, cal, tau, weights=None) -> dict:
    """R_M on the calibration hospitals beside the error pooled over records."""
    score = head.score(cal.x)
    err = (head.predict(cal.x) != cal.y).astype(np.float64)
    ans = (score >= tau).astype(np.float64)
    sizes = cal.site_sizes.astype(np.float64)
    per_site_infl = np.where(sizes > 0,
                             np.minimum(sizes, M_INFLUENCE)
                             / np.maximum(sizes, 1.0), 0.0)
    infl = per_site_infl[cal.site_id]
    w = np.ones(cal.n, dtype=np.float64) if weights is None else np.asarray(
        weights, dtype=np.float64)
    num = float(np.sum(infl * ans * err * w))
    den = float(np.sum(infl * ans * w))
    r_m = num / den if den > 0 else float("nan")
    pooled_den = float(np.sum(w * ans))
    unweighted = (float(np.sum(w * ans * err)) / pooled_den
                  if pooled_den > 0 else float("nan"))
    return dict(r_m=r_m, unweighted_risk=unweighted, gap=r_m - unweighted)


def _capped_influence_share(cal) -> float:
    """Share of calibration records beyond the influence cap."""
    sizes = cal.site_sizes.astype(np.float64)
    excess = np.maximum(sizes - M_INFLUENCE, 0.0).sum()
    total = sizes.sum()
    return float(excess / total) if total > 0 else 0.0


def _combine_alpha(mode_results_alpha: dict) -> dict:
    """Combine the two modes at one budget: deploy the higher threshold, and name
    every mode that certified it.
    """
    cert = {m: r for m, r in mode_results_alpha.items()
            if r.get("tau_idx") is not None}
    if not cert:
        return dict(status="declined",
                    reasons={m: r.get("reason")
                             for m, r in mode_results_alpha.items()})
    deploy = max(cert, key=lambda m: cert[m]["tau"])
    didx = cert[deploy]["tau_idx"]
    covered = sorted(m for m, r in cert.items() if didx in r["certified"])
    outcomes = {}
    for m, r in mode_results_alpha.items():
        if r.get("tau_idx") is None:
            outcomes[m] = r.get("reason") or "declined"
        elif didx in r["certified"]:
            outcomes[m] = "covering"
        else:
            outcomes[m] = "certified-not-covering"
    return dict(status="certified", tau=float(TAU_GRID[didx]), tau_idx=int(didx),
                deploy_mode=deploy, modes=covered, mode_outcomes=outcomes)


def build_report(*, target_label, head, cal, target_x, mode_results,
                 feasibility, bbse_fit, provenance_block,
                 oracle_y=None, gate_reason=None,
                 target_site_id_supplied=False, pi_train=None) -> dict:
    """Assemble the report for one target pool.

    gate_reason is set when the run was refused before fitting; the report then
    answers nothing. The reported budget is the strictest one certified.
    """
    target_x = np.asarray(target_x, dtype=np.float64)
    n_target = int(target_x.shape[0])
    n_cal = int(cal.n_sites)
    n_carrying = int((cal.site_sizes > 0).sum())

    if gate_reason is not None:
        partition = _partition(n_target, structural_reason=gate_reason)
        diagnostic = dict(tier="diagnostic", n_target=n_target, coverage=0.0,
                          n_cal=n_cal, n_cal_carrying=n_carrying,
                          feasibility=feasibility, gate_reason=gate_reason,
                          capped_influence_share=_capped_influence_share(cal),
                          rm_vs_unweighted=None, composition=None,
                          abstention_profile=None, bbse=None,
                          target_site_id_supplied=bool(target_site_id_supplied))
        return dict(target_label=str(target_label), reason=gate_reason,
                    certified=[], operative=None, estimated=None,
                    diagnostic=diagnostic, decline_partition=partition,
                    answered_mask=np.zeros(n_target, dtype=bool),
                    provenance=provenance_block)

    score_t = head.score(target_x)

    certified_tier, operative = [], None
    for alpha in (a for a in ALPHA_LADDER if a in mode_results):
        combined = _combine_alpha(mode_results[alpha])
        row = dict(alpha=float(alpha), tier="certified", **combined)
        if combined["status"] == "certified":
            row["coverage"] = float((score_t >= combined["tau"]).mean())
            row["statement"] = _statement(alpha, combined["modes"])
            if operative is None:
                operative = dict(alpha=float(alpha), tau=combined["tau"],
                                 tau_idx=combined["tau_idx"],
                                 deploy_mode=combined["deploy_mode"],
                                 modes=combined["modes"])
        certified_tier.append(row)

    if operative is not None:
        answered = score_t >= operative["tau"]
        partition = _partition(n_target, answered=int(answered.sum()),
                               below_tau=int((~answered).sum()))
    else:
        answered = np.zeros(n_target, dtype=bool)
        partition = _partition(n_target, structural_reason="failsafe")

    estimated = None
    rm_gap = None
    if operative is not None:
        weights = None
        if operative["deploy_mode"] == "bbse" and not bbse_fit.declined:
            weights = np.where(cal.y, bbse_fit.rho_point, 1.0)
        estimated = _bootstrap_estimate(head, cal, operative["tau"],
                                        weights=weights)
        estimated["weighting"] = operative["deploy_mode"]
        rm_gap = _rm_vs_unweighted(head, cal, operative["tau"],
                                   weights=weights)
    # shown whenever the label-shift fit exists, even if it did not certify
    rho_pt = bbse_fit.rho_point if not bbse_fit.declined else None
    pi_src = (bbse_fit.diagnostics.get("pi_s") if rho_pt is not None
              else None)

    comp = composition(head, target_x, answered, rho_point=rho_pt,
                       oracle_y=oracle_y, pi_source=pi_src, pi_train=pi_train)
    abst = cohort_abstention_profile(head, target_x, answered)

    diagnostic = dict(
        tier="diagnostic",
        n_target=n_target,
        coverage=float(answered.mean()) if n_target else 0.0,
        n_cal=n_cal,
        n_cal_carrying=n_carrying,
        feasibility=feasibility,
        capped_influence_share=_capped_influence_share(cal),
        rm_vs_unweighted=rm_gap,
        composition=comp,
        abstention_profile=abst,
        bbse=bbse_fit.diagnostics,
        target_site_id_supplied=bool(target_site_id_supplied),
    )

    return dict(target_label=str(target_label), reason=None,
                certified=certified_tier, operative=operative,
                estimated=estimated, diagnostic=diagnostic,
                decline_partition=partition, answered_mask=answered,
                provenance=provenance_block)


def _partition(n_target, *, answered=0, below_tau=0,
               structural_reason=None) -> dict:
    """Every target record counted once: answered, or why it was not."""
    part = {"answered": 0, "below_tau": 0, "failsafe": 0,
            "pool-too-small": 0, "insufficient-clusters": 0}
    if structural_reason is not None:
        part[structural_reason] = int(n_target)
    else:
        part["answered"] = int(answered)
        part["below_tau"] = int(below_tau)
    assert sum(part.values()) == int(n_target), \
        "decline partition must sum to n_target"
    return part


def render_text(report: dict) -> str:
    """The report as a few lines of text."""
    lines = [f"=== target {report['target_label']} ==="]
    if report.get("reason"):
        lines.append(f"  [gate] {report['reason']} "
                     f"(n_cal_carrying="
                     f"{report['diagnostic'].get('n_cal_carrying')})")
    for row in report["certified"]:
        if row["status"] == "certified":
            lines.append(
                f"  [certified] alpha={row['alpha']:.2f}: tau={row['tau']:.3f} "
                f"via {row['deploy_mode']} (modes {','.join(row['modes'])}, "
                f"coverage {row['coverage']:.2f})")
        else:
            rs = ",".join(f"{m}:{r}" for m, r in row["reasons"].items())
            lines.append(f"  [declined ] alpha={row['alpha']:.2f}: {rs}")
    if report.get("estimated"):
        e = report["estimated"]
        lines.append(
            f"  [estimated] record-pooled answered-set risk on S_cal "
            f"({e['weighting']}-weighted) "
            f"{e['point']:.4f} (95% cluster-bootstrap "
            f"{e['ci95'][0]:.4f}-{e['ci95'][1]:.4f}, n_boot={e['n_boot']})")
    d = report["diagnostic"]
    lines.append(f"  [diagnostic] coverage {d['coverage']:.2f}, "
                 f"n_cal_carrying {d['n_cal_carrying']}")
    db = report["decline_partition"]
    lines.append("  [partition] " + ", ".join(f"{k} {v}" for k, v in db.items()))
    return "\n".join(lines)
