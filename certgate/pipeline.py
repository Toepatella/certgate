"""run_certgate: from three hospital-disjoint cohorts and a target pool to a report.

Inputs are checked before anything is fitted. The calibration hospitals are used
only to test thresholds.
"""

import hashlib

import numpy as np

from certgate.constants import (SEED, ALPHA_LADDER, DELTA, M_INFLUENCE,
                                TAU_GRID, MIN_CAL_CLUSTERS, MIN_ANSWERABLE,
                                MODE_BASELINE, MODE_BBSE)
from certgate.validate import (Cohort, CohortError, assert_site_disjoint,
                               densify_sites, normalized_label)
from certgate.model import fit_head
from certgate.certify import (influence_atoms, walk_order, margin_floor,
                              fixed_sequence_walk, certification_rng)
from certgate.shift import (_decline, bbse_diagnostics, fit_bbse,
                            certify_bbse)
from certgate.report import build_report, provenance


def _feasibility(head, aux, alpha, n_carrying) -> dict:
    """How close the auxiliary hospitals suggest this budget is to certifying.

    margin approximates the largest margin from pooled records (eicu_margin.py
    gives the exact one); floor is the information floor. Never blocks a
    certificate.
    """
    score = head.score(aux.x)
    err = head.predict(aux.x) != aux.y
    sizes = aux.site_sizes.astype(np.float64)
    e_g_over_m = float(np.mean(np.minimum(sizes, M_INFLUENCE) / M_INFLUENCE))
    best = None
    for tau in TAU_GRID:
        ans = score >= tau
        cov = float(ans.mean())
        if cov == 0.0:
            continue
        risk = float(err[ans].mean())
        cand = cov * (alpha - risk) * e_g_over_m
        best = cand if best is None else max(best, cand)
    floor = float(margin_floor(n_carrying, DELTA, alpha)) if n_carrying > 0 \
        else None
    ratio = (float(best / floor) if (best is not None and floor is not None
                                     and floor > 0) else None)
    return dict(margin=(None if best is None else float(best)),
                floor=floor, ratio=ratio)


def _baseline_walk(cal, order, alpha, score, err) -> dict:
    """The main walk at one budget. Independent of the target pool."""
    atoms = influence_atoms(score, err, cal.site_id, cal.n_sites, TAU_GRID,
                            alpha, M_INFLUENCE)
    rng = certification_rng(alpha, MODE_BASELINE)
    certified, deployed = fixed_sequence_walk(atoms, order, alpha, DELTA,
                                              TAU_GRID, rng=rng)
    return dict(certified=certified,
                tau_idx=deployed,
                tau=(None if deployed is None else float(TAU_GRID[deployed])),
                reason=(None if deployed is not None else "failsafe"))


def _bbse_seed_rng(target_x, dense_target_sites=None):
    """Random stream for the label-shift bootstrap, fixed by the target data.

    The target's name plays no part, so renaming it cannot change a result.
    """
    h = hashlib.sha256()
    arr = np.ascontiguousarray(target_x)
    h.update(arr.dtype.str.encode())
    h.update(repr(arr.shape).encode())
    h.update(arr.tobytes())
    if dense_target_sites is not None:
        sid = np.ascontiguousarray(dense_target_sites)
        h.update(sid.dtype.str.encode())
        h.update(repr(sid.shape).encode())
        h.update(sid.tobytes())
    d = h.digest()
    return np.random.default_rng(np.random.SeedSequence(
        [SEED, MODE_BBSE, int.from_bytes(d[:4], "big"),
         int.from_bytes(d[4:8], "big")]))


def _validate_call(train, aux, cal, target_x, target_label,
                   target_site_id, oracle_target_y, alphas, modes):
    """Refuse bad input: unknown budgets or modes, a fitting cohort with one
    outcome class, hospitals shared between cohorts or with the target, missing
    values, or mismatched predictors. Returns the converted target arrays.
    """
    bad = [a for a in alphas if a not in ALPHA_LADDER]
    if bad or not alphas:
        raise ValueError(
            f"run_certgate: alphas must be a non-empty subset of the frozen "
            f"ladder {ALPHA_LADDER}, got {alphas} (reason=alpha-not-in-ladder)")
    bad_modes = [m for m in modes if m not in ("baseline", "bbse")]
    if bad_modes or not modes:
        raise ValueError(
            f"run_certgate: modes must be a non-empty subset of "
            f"('baseline', 'bbse'), got {modes} (reason=unknown-mode) -- a "
            f"misspelled mode must never yield an all-declined report "
            f"indistinguishable from a statistical decline")
    # only a target pool may lack one of the outcome classes
    for name, coh in (("train", train), ("aux", aux), ("cal", cal)):
        if not (bool(coh.y.any()) and bool((~coh.y).any())):
            raise CohortError(
                f"run_certgate: fitting cohort {name!r} contains a single "
                f"class -- the require_both_classes=False relaxation is "
                f"sanctioned for TARGET pools only (reason=single-class-"
                f"fitting-cohort)")
    if isinstance(target_x, Cohort):
        raise ValueError(
            "run_certgate: target_x must be the raw feature matrix, not a "
            "Cohort -- pass target.x (and its per-record raw site labels as "
            "target_site_id) (reason=target-is-cohort)")
    try:
        target_x = np.asarray(target_x, dtype=np.float64)
    except (TypeError, ValueError) as e:
        raise ValueError(
            "run_certgate: target_x is not convertible to a float64 feature "
            "matrix (reason=target-not-numeric)") from e
    n_target_rows = int(target_x.shape[0]) if target_x.ndim >= 1 else 0
    if oracle_target_y is not None:
        oy = np.asarray(oracle_target_y)
        if oy.ndim != 1 or oy.dtype.kind != "b" or oy.shape[0] != n_target_rows:
            raise ValueError(
                f"run_certgate: oracle_target_y must be a 1-D bool array of "
                f"length {n_target_rows}, got ndim={oy.ndim} "
                f"dtype={oy.dtype} len={oy.shape[0] if oy.ndim else 0} "
                f"(reason=bad-oracle-labels)")
        oracle_target_y = oy

    assert_site_disjoint(train=train, aux=aux, cal=cal)

    # names are compared after normalising case, spaces and number formats
    norm_cohort_labels = {normalized_label(s): s
                          for s in (set(train.site_labels)
                                    | set(aux.site_labels)
                                    | set(cal.site_labels))}
    if normalized_label(target_label) in norm_cohort_labels:
        raise CohortError(
            f"run_certgate: target_label {str(target_label)!r} names a "
            f"train/aux/cal site "
            f"({norm_cohort_labels[normalized_label(target_label)]!r} under "
            f"the canonical normal form) -- the target pool must be "
            f"site-disjoint from every fitting and calibration split")
    dense_target_sites = None
    target_site_labels = None
    if target_site_id is not None:
        sid_arr = np.asarray(target_site_id)
        if sid_arr.ndim != 1 or sid_arr.shape[0] != n_target_rows:
            raise CohortError(
                f"run_certgate: target_site_id must be 1-D with one entry per "
                f"target record ({n_target_rows}), got ndim="
                f"{sid_arr.ndim} len={sid_arr.shape[0] if sid_arr.ndim else 0} "
                f"(reason=bad-target-site-id) -- a partial column must never "
                f"satisfy the disjointness gate")
        dense_target_sites, target_site_labels = densify_sites(target_site_id)
        overlap = {normalized_label(s) for s in target_site_labels} \
            & set(norm_cohort_labels)
        if overlap:
            raw = sorted(norm_cohort_labels[k] for k in overlap)
            raise CohortError(
                f"run_certgate: target sites {raw!r} appear in train/aux/cal "
                f"(compared under the canonical normal form) -- the target "
                f"pool must be site-disjoint from every fitting and "
                f"calibration split")

    if not np.isfinite(target_x).all():
        raise ValueError(
            "run_certgate: target_x contains non-finite values "
            "(reason=nonfinite-features)")

    d_train = train.d
    if target_x.ndim != 2 or target_x.shape[1] != d_train:
        raise ValueError(
            f"run_certgate: target_x must be 2-D with {d_train} feature columns "
            f"(train.d), got shape {tuple(target_x.shape)} "
            "(reason=feature-width-mismatch)")
    if aux.d != d_train or cal.d != d_train:
        raise ValueError(
            f"run_certgate: aux and cal feature width must match train.d={d_train}, "
            f"got aux.d={aux.d}, cal.d={cal.d} "
            "(reason=feature-width-mismatch)")
    return (target_x, oracle_target_y, n_target_rows,
            dense_target_sites, target_site_labels)


def _bind_provenance(train, aux, cal, target_x, dense_target_sites,
                     target_site_labels, target_label, modes, alphas):
    """Hash every input and setting the certificate depends on."""
    prov_arrays = dict(
        train_x=np.asarray(train.x), train_y=np.asarray(train.y),
        train_site_id=np.asarray(train.site_id),
        aux_x=np.asarray(aux.x), aux_y=np.asarray(aux.y),
        aux_site_id=np.asarray(aux.site_id),
        cal_x=np.asarray(cal.x), cal_y=np.asarray(cal.y),
        cal_site_id=np.asarray(cal.site_id),
        target_x=target_x)
    if dense_target_sites is not None:
        prov_arrays["target_site_id"] = dense_target_sites
        prov_arrays["target_site_labels"] = np.frombuffer(
            "\x00".join(target_site_labels).encode(), dtype=np.uint8)
    return provenance(target_label=str(target_label),
                      modes=list(modes), alphas=[float(a) for a in alphas],
                      **prov_arrays)


def run_certgate(train, aux, cal, target_x, *, target_label="target",
                 target_site_id=None, alphas=ALPHA_LADDER,
                 oracle_target_y=None, modes=("baseline", "bbse")) -> dict:
    """Certify a target pool and return the full report.

    train fits the model, aux orders the thresholds, cal tests them. target_x
    holds the target records' predictors and target_site_id their hospitals
    (None for a single hospital). modes picks the main walk ("baseline"), the
    label-shift mode ("bbse") or both; where both certify, the higher threshold
    is deployed. oracle_target_y, the true outcomes, is used for diagnostics
    only.

    With fewer than 50 calibration hospitals holding records, or fewer than 10
    target records, the report gives the reason and certifies nothing.
    """
    modes = tuple(modes)
    alphas = tuple(alphas)
    (target_x, oracle_target_y, n_target_rows,
     dense_target_sites, target_site_labels) = _validate_call(
        train, aux, cal, target_x, target_label, target_site_id,
        oracle_target_y, alphas, modes)
    prov = _bind_provenance(train, aux, cal, target_x, dense_target_sites,
                            target_site_labels, target_label, modes,
                            alphas)

    n_carrying = int((cal.site_sizes > 0).sum())
    # placeholder when the label-shift mode does not run
    empty_bbse = _decline("not-run", bbse_diagnostics())

    if n_carrying < MIN_CAL_CLUSTERS:
        return build_report(target_label=target_label, head=None, cal=cal,
                            target_x=target_x, mode_results={},
                            feasibility={}, bbse_fit=empty_bbse,
                            provenance_block=prov,
                            oracle_y=oracle_target_y,
                            gate_reason="insufficient-clusters",
                            target_site_id_supplied=dense_target_sites is not None)

    if n_target_rows < MIN_ANSWERABLE:
        return build_report(target_label=target_label, head=None, cal=cal,
                            target_x=target_x, mode_results={},
                            feasibility={}, bbse_fit=empty_bbse,
                            provenance_block=prov,
                            oracle_y=oracle_target_y,
                            gate_reason="pool-too-small",
                            target_site_id_supplied=dense_target_sites is not None)

    head = fit_head(train)
    score_aux = head.score(aux.x)
    err_aux = head.predict(aux.x) != aux.y
    score_cal = head.score(cal.x)
    err_cal = head.predict(cal.x) != cal.y
    walk_orders, feasibility = {}, {}
    for alpha in alphas:
        atoms_aux = influence_atoms(score_aux, err_aux, aux.site_id,
                                    aux.n_sites, TAU_GRID, alpha, M_INFLUENCE)
        walk_orders[alpha] = walk_order(atoms_aux)
        feasibility[str(alpha)] = _feasibility(head, aux, alpha, n_carrying)

    run_bbse = "bbse" in modes
    if run_bbse:
        bbse_fit = fit_bbse(head, aux, target_x,
                            _bbse_seed_rng(target_x, dense_target_sites),
                            target_site_id=dense_target_sites,
                            score_aux=score_aux, err_aux=err_aux)
    else:
        bbse_fit = empty_bbse

    mode_results = {}
    for alpha in alphas:
        per = {}
        if "baseline" in modes:
            per["baseline"] = _baseline_walk(cal, walk_orders[alpha], alpha,
                                             score_cal, err_cal)
        if run_bbse:
            per["bbse"] = certify_bbse(head, bbse_fit, cal, alpha,
                                       score=score_cal, err=err_cal)
        mode_results[alpha] = per

    return build_report(target_label=target_label, head=head, cal=cal,
                        target_x=target_x, mode_results=mode_results,
                        feasibility=feasibility, bbse_fit=bbse_fit,
                        provenance_block=prov, oracle_y=oracle_target_y,
                        gate_reason=None,
                        target_site_id_supplied=dense_target_sites is not None,
                        pi_train=float(np.mean(train.y)))
