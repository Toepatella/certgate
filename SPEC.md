# SPEC — engineering contract (builders: follow exactly; deviations require editing this file first)

The statistical core was ported from a previously audited reference implementation (it survived adversarial review); this SPEC's interfaces, hardening, and constants are authoritative everywhere they differ from any predecessor. Python 3.13 / numpy 2.5 / scikit-learn 1.9. All sklearn/scipy imports at module top level (never inside functions — audit F16).

**2026-07-25 audit revision (CODE-AUDIT.md V1–V27).** This revision corrects two defects this SPEC itself mandated: (V1) the guarantee text claimed a per-target-site bound where the certified estimand is the influence-weighted answered risk *averaged over the site population* — the statement now names the population-average estimand and carries a mandatory between-site-dispersion clause; (V2) BBSE treated the target predicted-positive rate `q_t` as exact — it now receives a confidence share (`BBSE_BONFERRONI = 4`, 16-corner box). Also: the WSR permutation seed no longer depends on the target label (V3 — restores the true shared-event property in baseline mode), site identity is canonicalized and near-duplicate ids are rejected loudly (V4/V5/V10), and the provenance block binds labels, site partitions, shape, and dtype (V11).

## Module DAG

```
constants.py                      (no deps)
validate.py    -> constants       (Cohort container + loud input contract)
data.py        -> constants, validate      (synthetic generator + site splits)
model.py       -> constants                (logistic head, internal guarded standardization)
certify.py     -> constants                (atoms, WSR, walk, floor, seed rule)
shift.py       -> constants, certify, validate, model   (BBSE mode)
explain.py     -> constants, model         (attributions, abstention explanations, composition)
harness.py     -> constants                (Wilson LCB, hard-violation scoring, binomial reference)
reliability.py -> (numpy + stdlib ONLY; NO certgate dep -- never sees a Head or a Cohort)
report.py      -> constants, certify, explain            (tiers, guarantee text, provenance)
pipeline.py    -> everything               (run_certgate orchestration)
```

## Frozen constants (`constants.py`) — every value pinned literally by `tests/test_constants.py`

```python
SEED = 20260721
SPLIT_FRACTIONS = (0.40, 0.20, 0.40)     # S_train / S_aux / S_cal, site-disjoint
ALPHA_LADDER = (0.05, 0.10)
DELTA = 0.05
BBSE_DELTA_CONF = 0.025                  # BBSE box confidence share
BBSE_DELTA_BET = 0.025                   # BBSE betting-test share (sum = DELTA)
BBSE_BONFERRONI = 4                      # box covers (c0, c1, pi_source, q_target) — audit V2
BBSE_MIN_TARGET_SITES = 10               # q cluster-bootstrap floor (verification F1): a
                                         # percentile bootstrap over 2-9 target sites cannot
                                         # approach nominal coverage (measured rho-miss up to
                                         # 46% at K=2 vs nominal 2.5%); 2 <= K < floor
                                         # declines "bbse-target-clustering"; K=1/None takes
                                         # the exact Clopper-Pearson path
M_INFLUENCE = 100
TAU_GRID = np.linspace(0.55, 0.99, 23)
WSR_LAMBDA_CAP = 0.9                     # lambda cap = 0.9 / (1 - alpha)
WSR_VAR_FLOOR = 1e-8
WSR_MU0, WSR_S2_0 = 0.5, 0.25
MIN_CAL_CLUSTERS = 50                    # RECORD-CARRYING calibration clusters (audit B-5)
MIN_ANSWERABLE = 10                      # registered target-pool floor (audit B-6)
BBSE_GAP_FLOOR = 0.10                    # worst-case (c1 - c0) below this -> decline
BBSE_BOOT = 2000                         # required VALID resamples
BBSE_BOOT_MAX_ATTEMPTS = 4000            # total attempts before declining (audit B-8)
PI_CLIP = 1e-4
SD_REL_TOL = 1e-9                        # guarded standardization (audit F06: relative, not ==0)
HEAD_C = 1.0
HEAD_MAX_ITER = 2000
MODE_BASELINE, MODE_BBSE = 0, 1
```

**Basis for the values (panel item S2-13).** Pinning attests only that a value was fixed before any result was read. The per-constant rationale is tabulated in `paper/draft.md` Table S2 (Table S1 before 2026-12) and must stay consistent with this block. `M_INFLUENCE` parameterizes the certified estimand R_M itself, and its sensitivity is measured, not asserted: re-running E1's `s_u=0.5` arm in baseline mode at M ∈ {25, 50, 100, 200, 500, 1000, 5000} (walk order and calibration walk re-derived at each M, each certificate rescored against R_M *at that same M*) gives certify rates 1.0/1.0/1.0/1.0/1.0/0.03/0.0 at α=0.10 and 0.0 everywhere at α=0.05 — the certify rate holds at 1.0 through M = 500 and collapses above it (0.03 at M = 1000, 0.0 at M = 5000), while mean coverage is ≈0.984 for M ≤ 100 and then falls (0.980 at 200, 0.939 at 500, 0.871 at 1000); across this sweep certify rate and coverage are non-increasing in M, so no cap above the frozen value certifies more (a reading of the table's entries, not a guarantee). See `paper/draft.md` SI Table S8. Any change to `M_INFLUENCE` must re-run that sweep. It is not the only constant that moves what certifies — `DELTA`, `ALPHA_LADDER`, `SPLIT_FRACTIONS` (through n_cal) and `MIN_CAL_CLUSTERS` do too, through the confidence, the budget and the design rather than the estimand — but it is the only one swept.

## `validate.py`

```python
class CohortError(ValueError): ...       # every rejection is loud, typed, and message-named

@dataclass(frozen=True)
class Cohort:
    x: np.ndarray          # (n, d) float64, all finite
    y: np.ndarray          # (n,) dtype bool STRICTLY
    site_id: np.ndarray    # (n,) int64, dense 0..n_sites-1, every index present
    site_labels: tuple[str, ...]   # original identifiers, index-aligned to dense ids, UNIQUE
    # properties: n, d, n_sites, site_sizes (ALWAYS np.bincount(site_id, minlength=n_sites)
    #             — never an independent input; audit F38)
    # __post_init__ (audit V15): the documented contract is enforced on DIRECT construction
    # too, not only through make_cohort — x 2-D float64 finite; y 1-D bool; site_id 1-D
    # int64 with 0 <= site_id < len(site_labels); lengths aligned; site_labels unique
    # (a repeated label declares one physical site spanning two clusters — V5) and str.
    # NOTE: __post_init__ does NOT require every dense index to carry records — a Cohort
    # with trailing empty sites is a legitimate state (how the record-carrying cluster
    # gate is exercised; see test_pipeline). Density-with-every-index-present remains a
    # make_cohort INPUT rule. This keeps the carrying gate real on the direct path (V12).

def coerce_labels(raw, positive_label, allow_absent_positive=False) -> np.ndarray[bool]
    # explicit two-value map; raises CohortError on any value outside {positive, the one other
    # observed value}, on NaN, and on missing values. Never guesses. (audit F05/F35/F37)
    # allow_absent_positive (opt-in; wired from from_raw require_both_classes=False, TARGET
    # pools ONLY): when the positive label is ABSENT *and* exactly one other value is observed,
    # return all-False instead of raising -- a legitimately all-negative target pool at ~9.5%
    # prevalence (the same relaxation make_cohort's require_both_classes grants). The strict
    # default stays strict (typo protection); >1 distinct observed value, NaN, and None still
    # raise even when opted in.

def densify_sites(raw_site_ids) -> tuple[np.ndarray, tuple[str, ...]]
    # canonical order = np.unique over CANONICALIZED id forms; returns dense ids + labels
    # (audit F39; hardened by audit V4/V10 — site identity is the unit of statistical
    # independence, so cosmetic noise in the site column must never fabricate clusters):
    #  - REJECT (CohortError) None, float NaN, empty/whitespace-only string ids, and float
    #    ids at or beyond 2**53 (integer resolution lost — a lossy label must never be
    #    emitted silently; verification F3) — missing or ambiguous site identity must never
    #    become a bona fide pseudo-cluster (V10);
    #  - canonical form (verification F1: Unicode-hardened): NFKC-normalize, delete every
    #    format-category (Cf) character (ZWSP/BOM/soft-hyphen/ZWJ/LRM/word-joiner — the
    #    invisible-suffix channel that silently split sites), THEN strip surrounding
    #    whitespace; integral numeric ids (int, or float with integral value below 2**53)
    #    map to the integer string, so 0 and 0.0 collide as one site (the pandas
    #    float-dtype column case);
    #  - COLLISION CHECK (V4): normalize each canonical label further (casefold + numeric-
    #    lexeme collapse using EXACT integer arithmetic for integer lexemes — float64
    #    round-tripping falsely collided distinct 18+-digit surrogate keys, verification
    #    N4); if two DISTINCT canonical labels share a normalized form ('H1' vs 'h1 ',
    #    '1' vs '1.0' as strings), raise CohortError naming the colliding ids — the caller's
    #    site column is dirty and the code never guesses which merge was intended. Loud,
    #    because the cluster count feeds MIN_CAL_CLUSTERS and the WSR effective n.
    # The same normal form governs CROSS-cohort identity (verification F2): dirt that is
    # loud inside one cohort must not slip between cohorts.

def make_cohort(x, y, site_id, site_labels=None, expect_features=None,
                require_both_classes=True) -> Cohort
    # loud checks, in order: length alignment; x 2D float64-convertible & np.isfinite all;
    # y bool dtype (else "use coerce_labels") AND 1-D (audit V17 — an (n,1) bool column must
    # be a typed CohortError at the boundary, not a broadcast MemoryError downstream);
    # site_id integer AND 1-D, >=0, dense with every index 0..max present (else "use
    # densify_sites"); site_labels UNIQUE (audit V5 — a repeated label is the caller
    # declaring two dense clusters are one physical site; the library must refuse, not
    # silently hold the declaration and ignore it); expect_features match; both classes present.
    # require_both_classes=False exempts the both-classes check ONLY: fitting cohorts
    # (train/aux/cal) keep the strict default because single-class data breaks the head fit
    # and BBSE site stats; a TARGET POOL may legitimately be all-negative at ~9.5%
    # prevalence (small single-site pools) and must flow through, not crash — its labels
    # are oracle/harness-only and never fitted on.

def from_raw(x, y_raw, positive_label, site_ids_raw, *, require_both_classes=True) -> Cohort
    # coerce + densify + make. require_both_classes passes through to make_cohort AND opts
    # coerce_labels into allow_absent_positive (= not require_both_classes): the sole sanctioned
    # path for an all-negative TARGET pool to flow in from raw inputs. Fitting cohorts keep the
    # strict default (single-class data breaks the head fit / BBSE site stats); a target pool
    # may legitimately be all-negative and must flow through, not crash.

def assert_site_disjoint(**named) -> None
    # pairwise-disjoint site_labels across named cohorts, compared under the SAME
    # canonical+normalized form densify_sites uses (verification F2 — raw string equality
    # let a case-variant respelling of S_cal pass as S_aux, voiding the walk order's
    # S_cal-independence); raises CohortError naming the RAW overlapping labels
    # (audit F03 — this is the assertion v1 promised and never had)
```

## `data.py` — simplified generator (port v1 semantics; drop covariate/missingness/policy paths)

```python
@dataclass SimConfig: d=8; sep=2.2; base_rate=0.095; s_u=0.5;
                      size_mu=6.0; size_sigma=1.1; size_lo=20; size_hi=5000
# direction v = normalized ones on first d//2 dims; mu_y = (+/- sep/2) * v
# site: n_c = floor(clip(exp(N(size_mu, size_sigma^2)), size_lo, size_hi)); u_c ~ N(0, s_u^2);
#       pi_c = sigmoid(logit(base) + u_c)

def draw_cohort(cfg, n_sites, rng, *, label_base_rate=None, concept_intercept=0.0,
                site_label_prefix="s", require_both_classes=True) -> Cohort
    # require_both_classes passes through to make_cohort; experiments drawing single-site
    # TARGET pools set it False (an all-negative target batch is a legitimate scenario).
    # label-shift path (class-conditional, exact) when no concept tilt;
    # marginal-then-posterior path for concept tilt (v1 generator.py:130-159 semantics);
    # label_base_rate composing with concept tilt raises ValueError (unidentifiable regime).
    # site_labels = f"{prefix}-{i:04d}" -> guarantees disjointness across prefixes.

def split_sites(cohort, rng) -> (train, aux, cal)   # SPLIT_FRACTIONS by site count, disjoint
def subset_sites(cohort, keep_dense_ids) -> Cohort  # renumbers densely, keeps labels
```

## `model.py`

```python
@dataclass Head: coef (d,); intercept: float; mu (d,); sd (d,)   # sd pre-guarded
    def logit(x): return intercept + ((x - mu) / sd) @ coef
    def predict_proba(x) -> p1;  predict(x) -> bool (p1 >= 0.5);  score(x) -> np.maximum(p1, 1-p1)

def fit_head(train: Cohort) -> Head
    # z-standardize with mu/sd from train; sd_safe = np.where(sd > SD_REL_TOL * np.maximum(1.0,
    # np.abs(mu)), sd, 1.0)   <- relative-tolerance guard (audit F06);
    # sklearn LogisticRegression(C=HEAD_C, max_iter=HEAD_MAX_ITER) on z.
```

## `certify.py` — port the audited v1 math with hardening

```python
def influence_atoms(score, err, site_id, n_sites, tau_grid, alpha, M, weights=None, wmax=1.0)
    # v1 testbed/certify.py:16-49 math verbatim (neutral atoms Z=alpha for empty sites) PLUS:
    # raise ValueError if weights is not None and (not np.isfinite(weights).all()
    # or min<0 or max>wmax+1e-12)          <- NaN bypass closed (audit F08)
    # raise ValueError if not np.isfinite(score).all()  <- NaN scores loud (audit F36)

def wsr_reject(z, alpha, delta, rng) -> bool          # v1 constants exactly (WSR_* above)
def margin_floor(n, delta, alpha) -> float            # ln(1/delta) * (1-alpha) / n
def walk_order(atoms_aux) -> np.ndarray               # argsort of mean atom (ascending)
def fixed_sequence_walk(atoms, order, alpha, delta, tau_grid, rng) -> (list[int], int|None)
    # deployed = maximum-coverage = LOWEST tau in the certified prefix. This names no
    # pool and needs none: {x : s(x) >= tau} is nested and decreasing in tau, so the
    # lowest certified tau maximises coverage on EVERY pool at once (panel item S2-2).
    # Three-level deployment rule, stated here once because the paper asserts it:
    #   within a mode  -> lowest certified tau      (this function)
    #   across modes   -> LARGEST of the modes' own deployed taus  (report._combine_alpha)
    #   across rungs   -> strictest certified alpha (report.build_report, ladder order)
    # The first two do not conflict: max-coverage inside each mode, most-conservative
    # between them, so the deployed tau is never laxer than a certifying mode alone.
    # Reported coverage is a DIFFERENT quantity, measured on the target pool after
    # tau* is fixed (report.build_report: (score_t >= tau).mean()).

def certification_rng(alpha, mode_idx, stream="") -> np.random.Generator
    # sha256 ONLY (audit B-10): h = sha256(str(stream).encode()).digest();
    # SeedSequence([SEED, ALPHA_LADDER.index(alpha), mode_idx,
    #               int.from_bytes(h[:4]), int.from_bytes(h[4:8])])
    # No int() fast path exists -> no numeric aliasing, no OverflowError (audit F43/F57).
    # The TARGET LABEL is NOT part of the seed (audit V3): baseline atoms are
    # target-independent, so seeding the permutation from the target label gave every
    # target a separately-randomized test of identical calibration data — the deployed
    # threshold moved with the spelling of a free-text identifier, and the printed
    # shared-1-delta-event clause was false. `stream` distinguishes only the BBSE
    # endpoint walks ("lo" / "hi"); baseline passes the default "". One calibration
    # draw now yields literally one shared event across all target pools (baseline mode).
```

## `shift.py` — BBSE with six declines (empty-target, target-clustering, aux-clustering, degenerate-bootstrap, ill-conditioned, misspecified)

```python
@dataclass BBSEFit: declined: bool; reason: str; rho_lo, rho_hi, rho_point: float;
                    diagnostics: dict; walk_orders: dict[float, np.ndarray]

# DIAGNOSTICS KEY STABILITY (fixture audit 2026-07-25 — audit-V25's stable-key
# discipline extended to the bbse sub-dict): EVERY BBSEFit.diagnostics — full
# fit, every decline path, and pipeline's not-run placeholder — carries the
# SAME 17-key set {n_target, n_target_sites, min_target_sites, q_target, q_ci,
# c0, c1, pi_s, c0_ci, c1_ci, pi_s_ci, gap_lo, n_boot, n_attempts, rho_lo,
# rho_hi, rho_point}, with None for whatever that branch did not compute — a
# consumer indexing any key gets None, never KeyError. Constructed only via
# the bbse_diagnostics(**known) helper, which rejects unknown keys loudly.

def bbse_diagnostics(**known) -> dict     # stable-key template; unknown keys raise

def fit_bbse(head, aux: Cohort, target_x, rng, target_site_id=None,
             *, score_aux=None, err_aux=None) -> BBSEFit   # precomputed by run_certgate
    # per-site stats (n, pos, pred1&pos, pred1&neg) via bincount weights (y bool guaranteed).
    # point (c0, c1, pi_s) from pooled aux. Bootstrap: loop drawing site-index resamples;
    # a resample is VALID iff pooled pos>=1 and neg>=1; collect until BBSE_BOOT valid or
    # BBSE_BOOT_MAX_ATTEMPTS total -> declined, reason="bbse-degenerate-bootstrap"
    # (never quantile over a reduced count — audit F40/B-8). diagnostics records n_attempts.
    # S_aux cluster floor (POST-HOC, PIN AMENDMENT 2026-10-29; audit NUM-1), checked after the
    # two target-side declines and before any bootstrap: decline "bbse-aux-clustering" when
    # fewer than BBSE_MIN_AUX_SITES = 10 S_aux sites carry a POSITIVE record or fewer than 10
    # carry a NEGATIVE one, i.e. min(#sites with pos >= 1, #sites with neg >= 1) < 10. Per
    # class, because c1 draws only on the positive-carrying sites and c0 only on the
    # negative-carrying ones: with one such site every valid resample gives that rate's
    # point estimate — a zero-width interval the validity check above never sees, which
    # certified silently — and a few cannot approach nominal coverage (the verification-F1
    # lesson, on the other bootstrap). Ten record-carrying sites with positives in only one
    # still decline; empty site labels carry neither class (audit B-5), so aux.n_sites is
    # never the count. The decline does no resampling (n_boot / n_attempts None) and its
    # diagnostics are bbse_diagnostics(n_target=...), the 17-key set unchanged.
    # BBSE_MIN_AUX_SITES is module-local to shift.py, NOT constants.py (the a-priori
    # pre-extract surface; precedent reliability.MIN_SITES_FOR_CI), and pinned by
    # test_constants.py equal to BBSE_MIN_TARGET_SITES, whose value it inherits rather than
    # a tuned one. The check draws no random number, so every fit above the floor is
    # byte-identical. No released fit moves: a replay of every synthetic label-shift stream
    # found >= 28 S_aux sites carrying each class, and a 20-re-split eICU re-run on the
    # restricted extract reproduced all 20 released BBSE fits exactly (on eICU's 36 S_aux
    # hospitals the floor would need 27 of them without a death). The floor removes the degenerate regime only: the asymptotic shortfall
    # of the box above it (V8) is unchanged.
    #
    # q_t (audit V2 — THE V2 LESSON: q_t is a noisy ESTIMATE of the target population
    # predicted-positive rate, not an observed constant; treating it as exact issued false
    # certificates at up to 3x delta under pure label shift, attributable to q_t sampling
    # error by control). Empty target pool -> decline "bbse-empty-target" immediately (V14).
    # q_t gets its own confidence share at level (BBSE_DELTA_CONF / BBSE_BONFERRONI):
    # Target parameter (audit multisite-q): K = 1 (or None) -> the declared site's own
    # predicted-positive rate; K >= BBSE_MIN_TARGET_SITES -> the record-pooled rate
    # E[k_c]/E[n_c] of the site population the K declared sites were drawn from.
    #  - target_site_id is None or names ONE site: exact two-sided Clopper-Pearson on
    #    k = predict(target_x).sum() (finite-sample; valid for records iid within one site).
    #    None is the caller DECLARING the pool is a single site — a multi-site pool with
    #    unknown clustering under-covers its site-population rate here and MUST supply
    #    target_site_id.
    #  - 2 <= K < BBSE_MIN_TARGET_SITES sites: decline "bbse-target-clustering"
    #    (verification F1 — a percentile bootstrap over so few clusters cannot approach
    #    nominal coverage: measured rho-miss up to 46% at K=2 and 10% at K=3 against a
    #    nominal 2.5%, producing certify-and-violate at 3.4x delta where the bet has power).
    #  - K >= BBSE_MIN_TARGET_SITES: cluster bootstrap over target sites (BBSE_BOOT
    #    resamples, percentile interval; asymptotic like the S_aux box, and below nominal
    #    at K = 10-40 per audit multisite-q) — q needs no validity constraint, every
    #    resample counts.
    # Box: per-parameter percentiles at level (BBSE_DELTA_CONF / BBSE_BONFERRONI) over
    # FOUR parameters (c0, c1, pi_source, q_target); joint miscoverage <= BBSE_DELTA_CONF
    # by Bonferroni.
    # Decline order: bbse-empty-target -> bbse-target-clustering -> bbse-aux-clustering
    # -> degenerate-bootstrap -> "bbse-ill-conditioned"
    # if lo_c1 - hi_c0 < BBSE_GAP_FLOOR -> "bbse-misspecified" unless the WHOLE q interval
    # sits inside the box range: (lo_c0 <= q_lo and q_hi <= hi_c1) (audit F41/B-9, widened
    # by V2; the `not (...)` form is NaN-safe — a NaN q declines instead of flowing through).
    # Then rho interval = min/max over the 16 corners of rho(c0,c1,pi_s; q) for
    # q in {q_lo, q_hi} x the 8 (c0,c1,pi_s) corners, with pi_t clipped to
    # [PI_CLIP, 1-PI_CLIP]. Corner coverage of the box interior: pi_t=(q-c0)/(c1-c0) is
    # monotone in each of q, c0, c1 on the gated region (c1-c0 >= BBSE_GAP_FLOOR > 0), rho
    # is monotone in pi_t and pi_s, and the clip preserves monotonicity, so extremes over
    # the 4-D box are attained at corners. The clip's effect (verification F2-bbse,
    # precision): coverage of the unclipped odds ratio holds whenever the true pi_t lies in
    # [PI_CLIP, 1-PI_CLIP]; outside that range the exposure is bounded at the PI_CLIP odds
    # scale (~1e-4 shift in an affine-in-rho statistic — no realistic certificate moves).
    # walk_orders per alpha from aux atoms weighted
    # w=(1 if ~y else rho_point), wmax=max(1, rho_point).
    # diagnostics additionally records q_ci, n_target, n_target_sites.

def certify_bbse(head, fit, cal: Cohort, alpha, *, score=None, err=None) -> dict
    # target_label removed (audit V3). score/err: optional precomputed head.score(cal.x)
    # and head.predict(cal.x) != cal.y -- run_certgate computes them once per run and
    # passes them down; standalone callers omit them and they are computed here.
    # decline passthrough; else dual-endpoint walk at BBSE_DELTA_BET: per threshold, reject
    # must hold at BOTH rho_lo and rho_hi atom sets. Soundness (R1, REDTEAM.md): under the
    # per-endpoint normalization wmax=max(1,rho) the atom mean is PIECEWISE in rho (kink at
    # rho=1; an interior max is possible), but the statistic is scale-invariant, so
    # sign(E[Z]-alpha) = sign(A + rho*B) with (A,B) rho-free — affine in rho. Hence
    # {rho: E[Z] <= alpha} is convex: both endpoints certifying covers every interior rho,
    # and any violating rho in the box forces a violating endpoint whose level-delta_bet
    # test controls false certification — pinned by tests incl. an interval straddling
    # rho=1 on the production wmax path.
    # Endpoint rngs: certification_rng(alpha, MODE_BBSE, "lo") and "hi" (deterministic,
    # order-independent, target-label-free — audit V3; the fit itself remains legitimately
    # target-dependent through the q_t interval, which is why the shared-event clause is
    # claimed for baseline mode only).
    # Result dict: certified(list), tau_idx, tau, reason(None|str) -- exactly the four
    # keys the pipeline and the report read (2026-08-25 simplification: alpha/n_cal/
    # n_cal_carrying/diagnostics were emitted and never read; diagnostics lives on the
    # BBSEFit the caller already holds).
```

## `explain.py`

```python
def global_importance(head) -> np.ndarray          # standardized coefs = head.coef (already std-space)
def local_attribution(head, x_row) -> dict(base, phi, logit, p1)
    # phi_j = coef_j * z_j: exact INTERVENTIONAL Shapley values for the linear head with
    # the S_train-mean baseline (Linear SHAP; audit V20). The value function and baseline
    # MUST be named wherever exactness is claimed: under correlated features the
    # CONDITIONAL Shapley values differ, and the efficiency identity
    # sum(phi)+base == logit does not distinguish the two (both satisfy it).
def abstention_explanation(head, x_row, tau_star) -> dict
    # answering requires |logit| >= L* = logit(tau_star) = np.log(tau_star/(1-tau_star));
    # margin_to_answer = L* - abs(logit(x)); declined = margin > 0, which equals head.score(x) < tau_star in exact
    # arithmetic -- in float64 the two can disagree, either way, within rounding of |logit| = L* (summation order,
    # sigmoid rounding; see _EPS_ANSWER_LOGIT); signed contributions toward/away from confidence.
def cohort_abstention_profile(head, x, answered_mask) -> dict
    # mean |phi_j| answered vs declined + gap ranking. When EITHER population is empty the
    # gap is undefined: gap_ranking is an EMPTY array, never argsort of all-NaN (which
    # returns the identity permutation and fabricates feature 0 as top driver — audit V22).
def gaussian_conditional_shapley_matrix(coef, cov) -> np.ndarray   # (k, k)
    # 2026-08-21 (post-hoc value-function contrast; see the eICU section). For the linear
    # logit w.z with z ~ N(0, cov) the CONDITIONAL Shapley values (Aas, Jullum & Loland
    # 2021) are themselves LINEAR in z: v(S) = c + a_S.z with a_S[S] = w_S +
    # cov_SS^{-1} cov_SSbar w_Sbar (Gaussian conditional mean; pinv for a singular
    # block), a_S[Sbar] = 0, so phi_cond = z @ B.T with
    #   B[j,:] = sum_{S not containing j} |S|!(k-|S|-1)!/k! (a_{S+j} - a_S),
    # enumerated EXACTLY over all 2^k coalitions (k <= ~16). Columns of B sum to w
    # (efficiency: sum_j phi_j = w.z) and B == diag(w) when cov == I (interventional == conditional under
    # independence) -- both pinned by tests/test_explain.py. numpy only.
def counterfactual_to_answer(head, x_row, tau_star) -> dict
    # Minimal counterfactuals into the answer region (2026-07-31; the contrastive
    # form the reject-explanation literature is ahead on — R3-15/R3-16). The head is
    # linear in z = (x-mu)/sd, so the smallest standardized-L2 move that makes a declined
    # case answerable on its current side (s = sign(logit), tie at 0 -> +1; s is also
    # returned as `direction`) is closed-form:
    #   delta_z* = s*m*coef/||coef||^2, distance m/||coef||_2, m = max(L* - |logit|, 0);
    # the single-feature counterfactual is delta_z_j = s*m/coef_j (raw delta_x_j =
    # sd_j*delta_z_j), +inf where coef_j == 0 (for either s), ranked ascending |delta_z_j| over the
    # finite entries. The REPORTED distances (l2_distance_z, opposite_side_distance_z)
    # are exact real-arithmetic minima. The RETURNED deltas (delta_*_min_l2 AND
    # single_feature_delta_*) carry an
    # additional _EPS_ANSWER_LOGIT = 1e-9 of logit-space headroom (i.e. they are
    # computed from m + 1e-9), because a delta that lands EXACTLY on |logit| = L* is
    # DECLINED by the deployed float64 answering rule head.score(x) >= tau on a
    # measurable fraction of cases: sigmoid(log(tau/(1-tau))) < tau in float64 for 6 of
    # the 23 frozen TAU_GRID thresholds (each by 1 ULP), summation-order noise between
    # the attribution sum and Head.logit's BLAS dot reaches ~3e-14, and the raw-space
    # round trip adds ~1e-12 — an exact landing failed the deployed rule on 18.2% of
    # the fixture head's declined cases (adversarial verification 2026-07-31). The
    # 1e-9 headroom dominates every measured shortfall while moving the realized
    # confidence by < 3e-10. flip_verified re-evaluates THE DEPLOYED RULE
    # head.score(x + delta_x_min_l2) >= tau_star with NO tolerance — the exact
    # comparison pipeline.py answers with; a permissive |logit|-with-tolerance check
    # is exactly what let the boundary defect through. confidence_at_flip is the
    # REALIZED head.score at the flipped point (>= tau_star, within ~3e-10 above it:
    # still the weakest answerable answer, and saying so is part of the artifact's
    # honesty) and answered_class_on_flip the current side's predicted class; BOTH are
    # None unless (declined and flip_verified). opposite_side_distance_z =
    # (L* + |logit|)/||coef|| (formula pinned by test) is reported so the same-side
    # minimum is visibly minimal (crossing sides answers as the OTHER class).
    # Answered cases return zero deltas, distance 0, and an EMPTY ranking — never the
    # argsort-of-degenerate identity permutation (audit V22 pattern); an all-zero head
    # (coef == 0) cannot flip: distance inf, flip_verified False, empty ranking.
    # These are SCORE-SPACE recourse statements about the gate, never causal or
    # clinically achievable actions: features are not independently manipulable (a
    # __missing indicator cannot "move 0.4"), and the artifact answers "what would the
    # gate need", not "what should the clinician do". That caveat travels with the
    # artifact wherever it is displayed.
def composition(head, target_x, answered_mask, rho_point=None, oracle_y=None, *,
                pi_source=None, pi_train=None) -> dict
    # three tagged objects (audit F25): predicted-class (estimated);
    # BBSE-implied true-class if rho given (estimated, tagged): pi_t from the (c0,c1,q)
    # inversion, applied as a prior shift of the HEAD's posterior. The logistic head is fit
    # on S_train with an unpenalized intercept, so its odds carry pi_train (the S_train
    # record prevalence, train.y.mean()); each record's odds are multiplied by
    # odds(pi_t)/odds(pi_train) = rho_point * odds(pi_source)/odds(pi_train), pi_source the
    # S_aux prevalence rho_point divides out (the fit's diagnostics key "pi_s"), clipped
    # INSIDE composition to [PI_CLIP, 1-PI_CLIP] exactly as rho_box_interval clips it (hence
    # the explain -> constants edge). rho_point without both priors raises ValueError
    # "(reason=missing-prior)"; pi_train outside (0, 1) raises "(reason=bad-prior)".
    # Multiplying by rho_point alone left odds(pi_train)/odds(pi_source) in every record
    # (audit BBSE-1, PIN AMENDMENT 2026-10-29). bbse_true_class carries rho, the clipped
    # pi_source, pi_train and the resulting odds_multiplier. Only this posterior update
    # changes: certify_bbse, the fit_bbse walk orders and the estimated-tier S_cal weights
    # reweight records with population-level class weights, where (1, rho) is already right;
    # oracle (diagnostic) if oracle_y given.
    # build_report supplies rho_point (with pi_source from the fit and pi_train from
    # run_certgate) whenever the BBSE fit did NOT decline, regardless of
    # which mode won deployment (verification N5): the BBSE-implied view is an estimated/
    # diagnostic quantity, not part of the certificate, and gating it on deploy_mode=="bbse"
    # silently degraded the documented three-way composition to two-way everywhere BBSE
    # declines-but-fits or loses the OR-combination.
```

## `harness.py` (validation instrumentation — labels say exactly what is computed; audit F29 lesson)

```python
def wilson_lcb(k, n, level=0.95) -> float          # one-sided lower bound on binomial p
def hard_violation(err_answered: np.ndarray, alpha) -> bool   # wilson_lcb(sum, len) > alpha
def exceedance_reference(n_answered, alpha) -> float   # binomial P(rate > alpha) at boundary p=alpha
SIZE_BINS = ((0,30), (30,100), (100,300), (300, np.inf))
```

## `reliability.py` — post-hoc selective reliability panel (descriptive; certifies nothing)

ADDED 2026-08-01, **after** the eICU-CRD v2.0 extract was read. This module is a DESCRIPTIVE
DIAGNOSTIC in the `harness.py` register: it measures, it never certifies. It is not part of the
pre-extract protocol freeze (commit `9f25b491b2554d0a4bd7aaaf44081c185d01715f`), nothing in
`pipeline.py` or `report.py` imports it, and it settles none of `EICU-PROTOCOL.md`'s frozen
predictions P1–P7 or failure criteria F-A–F-E. `EICU-PROTOCOL.md` is NOT edited by this work —
it was frozen pre-extract and that ordering is the whole of its pre-registration value, so no
future pass may "tidy" the panel into it. Every number this module produces from the real
extract carries `POST_HOC_LABEL` (A6 discipline).

PORTED from the verified reference implementation in `selective-reliability-panel/srp` (581 tests
green, deterministic). The port is **byte-exact**: identical input arrays must give an identical
panel dict, including every bootstrap endpoint. One deliberate code divergence (2026-10-29, RP-4,
audit reliability-11; PIN AMENDMENT 2026-10-29): `calibration_pair`'s resample closure counts
`separable` and `single-class` refits toward `truncated-resamples` instead of topping them up;
wherever no calibration resample refit returns either status — every released panel artifact and
the `PANEL_DICT_SHA256` fixture among them — the dict is srp's. The srp sandbox is not edited.
Byte-exact refers to the CODE: the
comments and docstrings were rewritten for readability 2026-08-24 and no longer match
the sandbox text, so a re-pipe-back would overwrite that prose. Three consequences are
binding.

* The digest prefix stays the byte literal `b"srp/1"` and `SCHEMA_VERSION` stays the string
  `"srp/1"`. Renaming either moves EVERY confidence interval in the panel, because the prefix is
  the first thing hashed into `input_digest` and the digest seeds every stream.
* The root seed stays `PANEL_SEED = 20260731` — srp's own, NOT `constants.SEED = 20260721`. This is
  the one sanctioned second root seed in the repository. It is *renamed, not re-pointed*:
  re-pointing it at `constants.SEED` would silently discard the external verification that is the
  whole reason to port rather than re-derive. Determinism is unaffected (identical inputs still
  give byte-identical output, no wall clock enters any artifact) and no certified quantity
  descends from it — the panel is downstream of the certificate and feeds nothing back.
* NO key in the emitted dict is renamed. `tests/test_reliability_panel.py` pins the sha256 of the
  emitted dict on a frozen fixture against a literal produced by the sandbox implementation; a
  rename breaks that pin, which is a design change, not a nuisance.

Third-party imports: `numpy` ONLY, at module top level (audit F16). The module has NO certgate
dependency — it never sees a `Head`, a `Cohort`, or the certified path — so it is a DAG leaf.
`head` is reached only by duck typing inside `panel_from_head`.

**THE conflation trap, stated once and closed structurally.** `Head.predict_proba(x)` returns
`p1 = P(y=1|x)`; `Head.score(x) = max(p1, 1-p1) ∈ [0.5, 1]` is the SELECTIVE-GATING confidence.
The panel bins and regresses `p1`; the answered mask is `score >= tau_star`. Feeding `score` as
`p` passes `validate_inputs` silently — it is finite and in [0,1] — and produces a fully populated
but meaningless panel: the five bins wholly below 0.5 are empty and the calibration slope is inverted.
There is no automatic guard inside the statistics, so the guard is structural at the boundary:
`panel_from_head` is the ONLY entry point the drivers use, and it computes both quantities itself.
A driver never constructs `p`.

```python
class PanelError(ValueError): ...        # the single exception type; every rejection typed + named

# --- frozen panel constants (module-level, pinned by tests/test_constants.py — literally, ----
# --- except POST_HOC_LABEL, which is pinned by substance: wording may improve w/o a red) -----
# NOT in constants.py: that block is the A-PRIORI pre-extract surface of the certified protocol
# and these values were frozen AFTER the extract was seen. SIZE_BINS in harness.py is the
# precedent for a module-local frozen tuple in the core package.
SCHEMA_VERSION   = "srp/1"      # emitted verbatim AND hashed as the digest prefix -- see above
PANEL_SEED       = 20260731     # srp's root seed; first entropy word of every SeedSequence
DEFAULT_BIN_EDGES = (0.0, 0.02, 0.05, 0.10, 0.20, 0.35, 0.55, 1.01)
                                # 7 bins. 1.01 is a SENTINEL, never a bound: it is what lets
                                # p == 1.0 land in the last bin under the strict `<` test.
                                # bin_bounds clamps the EMITTED hi with min(hi, 1.0) so the last
                                # bin READS [0.55, 1.0]. Replacing 1.01 with 1.0 silently drops
                                # every p == 1.0 record and breaks "per-bin counts sum to n".
                                # IDENTICAL to the explain dashboard's edges because the dashboard
                                # IMPORTS this tuple (examples/explain_dashboard.py) rather than
                                # restating it -- the two instruments cannot drift by construction.
                                # It was formerly a second literal there, held in step by a test
                                # that parsed that file as SOURCE TEXT; the test now asserts the
                                # literal has NOT been reintroduced.
DECISION_THRESHOLD = 0.5        # yhat = (p >= this). Equals Head.predict's rule, so
                                # skill.<scope>.model_error_rate IS the certgate answered error
                                # rate on that scope. UNRELATED to the caller's gate tau.
LOGIT_EPS        = 1e-6         # |logit| <= 13.815510557964274, so p == 0.0/1.0 stay usable
IRLS_MAX_ITER    = 100          # cap; reaching it reports 'not-converged', never a number
IRLS_TOL         = 1e-8         # converged when max(abs(FULL Newton step)) falls below
IRLS_MAX_ABS_COEF = 30.0        # reporting range; 'separable' is decided BEFORE iterating
IRLS_MIN_WEIGHT  = 1e-10        # floor on mu*(1-mu); invertible normal matrix WITHOUT a ridge
IRLS_MIN_RECORDS = 20           # below this the two-parameter fit is not worth reporting
N_BOOT           = 2000         # required VALID resample draws per statistic
BOOT_MAX_ATTEMPTS = 4000        # == 2 * N_BOOT. NEVER read at runtime: the enforced budget is
                                # the RELATION 2 * n_boot resolved in site_bootstrap_ci, so a
                                # lowered n_boot gets a proportionally lowered budget and
                                # settings.boot_max_attempts echoes 2*n_boot, not this constant.
CI_LEVEL         = 0.95
MIN_SITES_FOR_CI = 10           # cluster floor, checked against n_sites_carrying BEFORE any
                                # resampling work (n_attempts == 0). Same lesson as
                                # BBSE_MIN_TARGET_SITES: a percentile bootstrap over fewer
                                # carrying sites cannot approach nominal coverage.
ROUND_DP         = 6            # applied ONCE, at emit time. settings is EXEMPT and has to be:
                                # LOGIT_EPS and IRLS_TOL both collapse to 0.0 at 6 dp.
FIG_DPI          = 110          # matches every existing experiment figure
CI_STATUSES  = ("ok", "empty-bin", "too-few-sites", "degenerate-resamples",
                "undefined-point", "truncated-resamples")     # exhaustive
FIT_STATUSES = ("ok", "too-few-records", "single-class", "degenerate-design", "separable",
                "coef-out-of-range", "not-converged", "singular")   # exhaustive
POST_HOC_LABEL = "[MEASURE] POST-HOC (2026-08-01): ..."       # verbatim text in the module

# --- boundary (validate.py idiom: loud, typed, documented ORDER, never coerces) --------------
@dataclass(frozen=True, eq=False)
class PanelInputs: p; answered; site_id; y; p_ref; decision_threshold; bin_edges
                                # properties: n, n_sites (= site_id.max()+1), n_bins
def validate_inputs(p, answered, site_id, y, p_ref=None, *, decision_threshold, bin_edges)
    # NINE checks, order is contract: (1) array-length alignment FIRST, so two simultaneous
    # defects report the structural one; (2) p 1-D float64-convertible, all finite, in [0,1]
    # with NO tolerance; (3) answered STRICTLY bool dtype; (4) y STRICTLY bool dtype;
    # (5) site_id integer dtype, >= 0, DENSE (bincount gap check) -- rejected loudly, never
    # remapped: a silent remap changes which records move together under the cluster
    # bootstrap; (6) n >= 1; (7) decision_threshold finite, in the OPEN (0,1); (8) bin_edges
    # len>=2, strictly increasing, edges[0] <= 0.0, edges[-1] > 1.0; (9) p_ref 1-D, no +/-Inf,
    # finite entries in [0,1]. NaN is accepted in p_ref (means "absent") and NOWHERE else.
    # site_id dtype is PRESERVED exactly as supplied -- the digest is over raw bytes.

# --- determinism (the ONLY place a Generator is constructed) ---------------------------------
def input_digest(inputs) -> str          # 64-char lowercase sha256 over CONTENT ONLY
    # byte order: b"srp/1"; p; answered viewed as uint8; site_id; y; then p_ref or b"|noref";
    # then repr(float(threshold)); then repr(tuple(float(e) for e in edges)). Each array is
    # absorbed as dtype.str + repr(shape) + contiguous bytes. Free-text labels are DELIBERATELY
    # excluded (same rule as certify.certification_rng, audit V3): a cosmetic rename must never
    # move a reported number. An int32 and an int64 site index are DIFFERENT inputs.
def derive_rng(digest, stat_key) -> np.random.Generator
    # sha256(digest + b"|" + stat_key) -> SeedSequence([PANEL_SEED, 4 x uint32]). The WHOLE
    # stat_key is hashed, never a prefix, so 'bin1' and 'bin11' cannot collide. A full panel
    # opens AT MOST 2 * n_bins + 13 streams -- 27 at the default 7-bin edges -- over the keys
    # '<scope>/reliability/bin<b>' (2 x n_bins), '<scope>/ece' (2), '<scope>/calibration' (2),
    # 'answered/brier_primary', 'answered/brier_reference' (2), '<scope>/skill' (3 scopes),
    # 'contrast/skill' (1) and '<scope>/composition' (3). It is a CEILING, not a count: an empty
    # bin and an undefined-point block are decided before any rng is constructed and open none,
    # so the realised number is data-dependent. Pinned by
    # test_reliability_panel.py::test_stream_count_is_the_documented_ceiling.

# --- binning + CSR grouping -------------------------------------------------------------------
def assign_bins(p, bin_edges) -> np.ndarray      # int64; searchsorted(side="right") - 1;
                                # p < edges[0] or p >= edges[-1] -> -1 (lower-closed/upper-open)
def bin_bounds(bin_edges) -> list[tuple[float, float]]        # hi clamped with min(hi, 1.0)
def group_by_site(site_id, n_sites) -> (order, starts)
                                # order = argsort(kind="stable") -- platform independent, input
                                # order preserved within a site; starts is (n_sites+1,) so a site
                                # carrying no record is an EMPTY SPAN, never a missing one
def gather_sites(order, starts, idx) -> np.ndarray            # vectorised block expansion

# --- the one bootstrap driver ------------------------------------------------------------------
def null_ci(status, n_sites_carrying=0) -> dict
                                # EVERY block carries the same five keys whether or not an
                                # interval exists: ci, ci_status, n_boot_valid, n_attempts,
                                # n_sites_carrying
def site_bootstrap_ci(statistic, names, n_sites, n_sites_carrying, *, rng,
                      n_boot=N_BOOT, max_attempts=None, ci_level=CI_LEVEL,
                      min_sites=MIN_SITES_FOR_CI) -> dict
    # ONE STAGE, SITE UNIT: idx = rng.integers(0, n_sites, n_sites) -- n_sites indices drawn
    # WITH replacement from the FULL site population. Whole record blocks move; a site drawn
    # twice contributes twice to numerator AND denominator. Two-stage (sites then records) is
    # FORBIDDEN. The site population is FIXED: sites carrying no record in the current scope or
    # bin STAY in the draw and n_sites_carrying is a REPORTED count only -- passing carrying as
    # n_sites would redefine the population per bin and the bins would stop being averages over
    # the same thing.
    # TOP-UP-OR-DECLINE (audit F40/B-8, V21): budget = 2*n_boot when max_attempts is None;
    # while collected < n_boot and attempts < budget: draw, charge the budget, evaluate. A draw
    # is UNUSABLE if the statistic returns None, returns the wrong arity, or returns ANY
    # non-finite value -- discarded and redrawn, never quantiled. On shortfall: ci=None,
    # ci_status='degenerate-resamples', with the HONEST n_boot_valid and n_attempts == budget.
    # A reduced draw count is NEVER quantiled.
    # carrying < min_sites -> null_ci('too-few-sites', carrying) BEFORE any work (n_attempts==0,
    # the closure is never called). Otherwise ONE call:
    # np.quantile(draws, [(1-lvl)/2, 1-(1-lvl)/2], axis=0, method="linear") over the whole
    # (n_boot, n_names) matrix -- all names from the SAME valid draws, so exact relations
    # between names survive. No BCa, no studentisation, no bias correction.
    # statistic protocol: Callable[[np.ndarray], tuple[float, ...] | None]; None declares the
    # draw INVALID. Each statistic's validity predicate is stated at its definition and differs
    # by estimand -- choosing the wrong predicate biases the interval.

# --- item 1/3: reliability curve + expected calibration error ---------------------------------
def reliability_curve(p, y, site_id, n_sites, *, digest, scope, bin_edges, n_boot, ci_level,
                      min_sites) -> list[dict]
    # EXACTLY len(bin_edges)-1 records per scope, ascending. Per bin: per-site denom/numer via
    # bincount; point observed = numer.sum()/denom.sum() -- a RECORD-WEIGHTED ratio of sums, NOT
    # a per-site average. mean_predicted = p[mask].mean(). The resample closure INDEXES the
    # precomputed per-site vectors and never re-bins: quantile edges per draw would make the
    # bins a random object. Validity predicate: denom[idx].sum() > 0.
    # Empty bin: n=0, mean_predicted/observed/ci = None, ci_status='empty-bin',
    # n_sites_carrying = 0 (the record reports boot's count, not the local one), NO resampling.
def expected_calibration_error(...) -> dict
    # COUNT-WEIGHTED PLUG-IN over NON-EMPTY bins only, from (n_sites, n_bins) sufficient
    # statistics built on the flattened index site_id*n_bins + bins:
    #   ece = sum_{c>0} (c/total) * |sum_p/c - sum_y/c|,  total = c.sum() -> weights sum to 1.
    # Empty bins are EXCLUDED, not folded in as a zero gap. Point = _ece_from_sums on the COLUMN
    # sums, arithmetically identical to the per-record plug-in.
# BOTH raise PanelError naming the FIRST offending index and value if assign_bins returned -1.
# Not a filter and not a fold into a neighbour: dropping changes the denominator and folding
# corrupts the flattened (site, bin) index arithmetic. Unreachable through the entry point.

# --- item 2: weak calibration (IRLS logistic of y on the clipped logit of p) -------------------
def clipped_logit(p, eps=LOGIT_EPS) -> np.ndarray
def fit_calibration_line(p, y, *, eps, max_iter, tol, max_abs_coef, min_weight, min_records)
        -> dict(slope, intercept, status, iterations, n, n_positive)
    # FOUR pre-loop guards, IN ORDER, each returning iterations=0 and slope=intercept=None:
    #   n < 20 -> 'too-few-records'; 0 or n positives -> 'single-class'; max(z)-min(z) == 0.0
    #   exactly -> 'degenerate-design'; Albert-Anderson overlap -> 'separable'.
    # 'separable' is decided BEFORE iterating and is the ONLY source of that status, because the
    # loop cannot name it. Fed separated data, Newton stops on a wrong status that depends on the
    # class gap: records close to the cut give large steps and 'coef-out-of-range' (asserting a
    # finite MLE exists); across a wide gap the working weights sink to the floor, the full step
    # stays small but above tol, and the fit crawls to 'not-converged'. Either names the wrong
    # defect.
    # Loop: mu = sigmoid(linear); w = clip(mu*(1-mu), IRLS_MIN_WEIGHT, None);
    #   step = solve(X.T @ (w[:,None]*X), X.T @ (y-mu)); LinAlgError or non-finite -> 'singular';
    #   step-halving up to 30 tries accepting the first finite candidate deviance
    #   <= deviance + 1e-12, exhaustion -> 'singular'.
    # TERMINATION ORDER IS LOAD-BEARING: the |beta| > 30 check runs BEFORE the convergence check
    # in the same iteration ('coef-out-of-range', iterations > 0); convergence is judged on the
    # FULL Newton step, never the halved one. Swapping the two lines lets |beta| just over 30
    # report 'ok'. NO ridge, NO shrinkage, NO fallback slope anywhere.
    # Overflow-free primitives are mandatory: _sigmoid branches on t >= 0, so its exp only sees
    # non-positive input, and _deviance uses np.logaddexp -- a naive 1/(1+exp(-t)) overflows
    # exp, with a RuntimeWarning, for t < -log(DBL_MAX) ~ -709.78.
def calibration_pair(...) -> dict
    # The ONLY statistic whose resample MATERIALISES the drawn record blocks (gather_sites) and
    # refits from scratch; every other statistic indexes precomputed per-site sums.
    # Point status != 'ok' -> null_ci('undefined-point', carrying), no resampling at all.
    # TRUNCATED-RESAMPLES (RP-4): a refit returning 'coef-out-of-range', 'separable' or
    # 'single-class' is a VALUE-dependent rejection -- its estimate lies beyond the reporting
    # range, and the last two have no finite MLE at all (across separated classes the slope runs
    # to +/-inf; with one class the Newton path would drive the intercept to -/+inf). The driver
    # tops it up (the closure returned None) and a closure counter records it; the block is then
    # OVERWRITTEN post hoc with ci=None, ci_status='truncated-resamples', carrying n_boot_valid /
    # n_attempts / n_sites_carrying through UNCHANGED (the attempt counts remain honest). A
    # quantile over the retained draws would DELETE the tail of the resampling distribution, not
    # merely thin it. 'too-few-records' and 'degenerate-design' (structural) and 'not-converged'
    # and 'singular' (numerical, on a resample whose MLE is finite) are topped up, nothing more.
    # 'separable' and 'single-class' joined the truncating set 2026-10-29 (audit reliability-11,
    # PIN AMENDMENT 2026-10-29) -- the one code divergence from srp.

# --- item 4: Brier, answered subset only ------------------------------------------------------
def brier_block(p, y, site_id, n_sites, p_ref, *, digest, n_boot, ci_level, min_sites) -> dict
    # primary_answered: per-site sums of (p-y)^2 over ALL answered records; validity predicate
    # counts[idx].sum() > 0. n == 0 -> value None, null_ci('undefined-point', carrying).
    # reference: DENOMINATOR-MATCHED. available = isfinite(p_ref) on the answered subset; the
    # denominator for BOTH brier_reference and brier_primary_matched is the per-site sum of that
    # availability mask, so the pair shares one mask exactly. brier_difference is a SINGLE
    # statistic returned as the third element of a 3-tuple from ONE stream -- never a subtraction
    # of two marginal interval endpoints, which ignores their dependence, is typically far wider,
    # and has no coverage claim. n_sites_carrying for this section is taken on the AVAILABILITY mask, so the
    # reference can be floor-suppressed while the primary is not. available_share exposes the
    # denominator gap. NEVER difference the reference against primary_answered.value (wider
    # denominator); notes[4] states the prohibition verbatim.
    # p_ref None -> reference: None (an explicit null VALUE, not a missing key).
    # n_available == 0 -> the whole reference block is nulls, never an empty-slice mean.

# --- item 5: the cherry-picking decomposition -------------------------------------------------
def skill_decomposition(...) -> dict
    # CONSTANT-MAJORITY BASELINE per scope: yhat = (p >= threshold);
    # constant_predictor_error_rate = min(positive_rate, 1-positive_rate);
    # skill_margin = constant_error_rate - model_error_rate (baseline MINUS model, so positive
    # means the scorer beats the trivial rule). constant_predictor_class = (positive_rate > 0.5)
    # -- STRICT, so an exact 0.5 tie predicts NEGATIVE. The baseline is recomputed inside every
    # resample and its class may FLIP between draws; that variation belongs to the statistic and
    # freezing the class from the point estimate removes real variation from the interval.
def skill_contrast(p, y, answered, site_id, n_sites, ...) -> dict
    # Takes FULL arrays, not scope-restricted. answered_minus_all and answered_minus_declined as
    # TWO names in ONE shared stream. Point = _margins(np.arange(n_sites)) -- each site once.
    # Validity: total_a > 0 and (if any declined) total_d > 0. Floor uses
    # min(carrying_a, carrying_d), or carrying_a alone when nothing is declined -- in which case
    # only ('answered_minus_all',) is resampled and answered_minus_declined is a null POINT, not
    # zero. THE ONLY block that does not emit n_sites_carrying.
    # THIS IS THE HEADLINE STATISTIC: at single-digit prevalence a low answered error rate is
    # also what a constant always-negative rule achieves (METHODS "Loss"), so meeting alpha is
    # not by itself evidence the gate is doing anything. skill_margin is what distinguishes a
    # scorer that earned its answered set from one that merely selected an easy one.
def composition_block(...) -> dict
    # predicted_positive_fraction = mean(p >= threshold) and observed_positive_fraction = mean(y)
    # as TWO names in ONE stream, plus the raw integer counts. Emitted for answered/declined/all.
    # This is the CI-bearing, three-SCOPE sibling of explain.composition's answered-only point
    # estimate; explain.composition is unchanged (report.py depends on it) and the two must
    # agree on the answered predicted-positive fraction -- pinned by test.

# --- the orchestrator -------------------------------------------------------------------------
def selective_reliability_panel(p, answered, site_id, y, p_ref=None, *, decision_threshold,
                                bin_edges, n_boot, ci_level, min_sites, round_dp,
                                timestamp=None) -> dict
    # Validates once, digests once, calls every statistics module, then ONE recursive emit pass.
    # TWELVE top-level keys, ALWAYS all present: schema_version, generated_utc, input_digest,
    # settings, counts, reliability, calibration, ece, brier, skill, composition, notes.
    # Optional content degrades to an explicit null VALUE, never by key omission -- a reader must
    # never have to tell "absent" from "undefined" by probing for a KeyError.
    # SCOPES DIFFER BY ITEM and that is deliberate: reliability/calibration/ece are
    # answered+declined only; skill/composition carry all three plus skill.contrast; brier is
    # answered-only.
    # generated_utc is None unless a timestamp is passed, so default output is byte-identical and
    # NO WALL CLOCK enters any emitted artifact.
    # EMIT PASS branch order is load-bearing: None|str passthrough, then bool BEFORE int (Python
    # bool is an int subclass -- reversing it turns constant_predictor_class and
    # reference_supplied into 0/1), dict, list|tuple, int, float -> round(v, round_dp) if finite
    # ELSE None. So NaN/Inf can never reach the emitted dict and json.dumps(allow_nan=False)
    # succeeds on every legal input, including all-answered, none-answered, single-class and
    # two-site pools. Rounding happens EXACTLY ONCE: a second pass at the summary level makes the
    # last decimal irreproducible.
    # settings (14 keys) is assembled AFTER the emit pass and is EXEMPT from rounding.
    # notes is the SIX mandatory disclosures, emitted verbatim; dropping one is a contract change.

# --- certgate adapters (added by the port; not in srp) ----------------------------------------
def panel_from_head(head, x, y, site_id, tau_star, *, answered_mask=None, p_ref=None,
                    **panel_kwargs) -> dict
    # THE ONLY entry point the drivers use, and the structural close of the conflation trap:
    #   p        = np.asarray(head.predict_proba(x), dtype=np.float64)      <- the BINNED quantity
    #   answered = head.score(x) >= float(tau_star)                          <- the GATE
    # The caller never constructs p. When answered_mask IS supplied (the deployed mask, e.g.
    # report["answered_mask"]) AND tau_star is not None, the two are cross-checked with
    # np.array_equal and a mismatch raises PanelError(reason=deployed-mask-mismatch) -- which is
    # what catches a mask re-derived from a tau ROUNDED to 6 dp (it disagrees with the deployed
    # one at the boundary). tau_star=None is the legal no-rung-certified case: the supplied
    # all-False mask is used as given and the answered scope is empty.
def panel_reliability_rows(panel) -> list[dict]
    # flattens reliability.{answered,declined} to CSV rows; ci -> ci_lo/ci_hi, None -> blank cell
def panel_headline(panel) -> dict
    # the ~8 scalars a summary block carries. Values are ALREADY rounded to ROUND_DP by the emit
    # pass -- callers must NOT round again (round-once).

PANEL_CURVE_SCOPES = ("answered", "declined")   # the scopes the curve is drawn for; `all` is
                                                # deliberately absent (reliability/ece/calibration
                                                # are answered+declined only)
def panel_ci_halfwidths(point, ci, ci_status="ok") -> tuple[float, float]
    # (lo, hi) error-bar half-widths around `point`, CLAMPED at 0.0, and (0.0, 0.0) -- an
    # interval-free marker, never a fabricated zero-width interval -- whenever ci is absent,
    # point is None, or ci_status is not 'ok'.
    # THE CLAMP IS LOAD-BEARING, not cosmetic. A percentile interval is NOT required to straddle
    # its own point estimate: site_bootstrap_ci quantiles the resampling distribution and promises
    # no such thing, and for a paired ratio-of-sums over a few dozen sites
    # (brier.reference.brier_difference above all) the point can land outside. matplotlib RAISES
    # ValueError on a negative yerr rather than warning, and run_eicu._reliability_figure runs
    # inside run_certification BEFORE the summary payload is assembled -- so an unclamped
    # half-width let a DESCRIPTIVE figure abort a certified 20-replicate run after every
    # certification arm had been paid for. That is the RP-8 rule one layer further out than the
    # `except rp.PanelError` guard around the panel computation.
def panel_reliability_series(panel, scope) -> tuple[list, list, list, list]
    # the plottable (xs, ys, lo, hi) for one scope: ONE definition of the drawing contract, shared
    # by run_synthetic._e6_reliability_figure and run_eicu._reliability_figure so the two cannot
    # drift (they already had). Empty bins are ABSENT, never plotted as a zero; an interval is
    # drawn only when its ci_status is 'ok'; half-widths go through panel_ci_halfwidths. All four
    # lists are empty when the scope reaches no bin (the legal all-answered / all-declined shapes).
```

**Drivers and aggregate-only conformance.** Two drivers consume the panel, both through
`panel_from_head`: `experiments/run_synthetic.py::run_E6` (synthetic; three files
`E6_reliability.{csv,json,png}`, FOUR added keys in E6's summary block — the three panel scalars
plus `panel_post_hoc = E6_POST_HOC_NOTE`, because `summary.md` is the artifact the paper is
written from and three new numbers inside a published-grid block must not appear there without
the marker saying they were added after E1–E7 were published; the note in `E6_reliability.json`
alone does not reach that reader — and NO new `_rng`
stream — the panel self-seeds from a digest of its own input bytes, so every published E1–E7
number is byte-identical) and `experiments/run_eicu.py`'s POOLED target arm only (K = 24 >=
`MIN_SITES_FOR_CI`; the per-hospital arm is K = 1, where every interval would be floor-suppressed
at 24x the cost). The panel is **aggregate-only by construction** — the longest sequence anywhere
is the 8-element `bin_edges` echo and the 7-element per-scope reliability list, and nothing
per-record is ever emitted — but construction does not exempt the writer: both eICU writes go
through the gated writers and therefore through `run_eicu.assert_aggregate_only`
(`EICU_FORBIDDEN_OUT_KEYS`, arrays capped at 512). The `panels` list in
`EICU_reliability_panel.json` is gated **per payload** (`_write_json(..., per_item_keys=("panels",))`),
the same way `_write_table` gates CSV rows and for the same reason `assert_aggregate_only`'s own
docstring gives: it holds one aggregate payload per replicate, so its LENGTH is a replicate count,
while any single payload carrying 512+ values would still be record-level by construction and
still aborts. The key itself stays in the gated envelope under a placeholder, so
`EICU_FORBIDDEN_OUT_KEYS` is still checked against it — only the length cap is relaxed, and only
for the named key. Each item under a `per_item_keys` key MUST be a dict (amended 2026-08-10):
the per-item gate is a no-op on scalars, so a flat list of floats under the named key — the
record-level shape the gate exists to stop — previously passed ungated; a non-dict item now
aborts with the same loudness as a forbidden key. Gated as one sequence it tripped the cap at `--replicates 600` and took a
certified run down on a purely descriptive artifact. That removes the POST-HOC panel from the
failure mode without claiming the runner is safe at that scale: `EICU_diagnostics.json` carries
per-replicate lists of the same shape (`bbse`, `composition_three_way`), is written first and is
still gated whole, so it aborts there instead — pre-existing, and a property of the certified
run's own diagnostics rather than of this descriptive layer. No record-level derivative is written anywhere;
the probability vector, the mask and `p_ref` live only in the process, which is why the panel is
recomputed rather than cached.

**A DESCRIPTIVE layer may never abort the certified run (RP-8, 2026-08-01).** `validate_inputs` is
deliberately intolerant — `p_ref` must be NaN or a probability in [0, 1], with no tolerance — and
that intolerance sits DOWNSTREAM of every certification call in `run_eicu`, after all the work for
a replicate and before any artifact is written. A single defective comparator cell would therefore
have taken the certificate down with it. Two independent repairs, both required:

* `eicu_etl.build_raw` maps a finite `apachePatientResult.predictedhospitalmortality` outside
  [0, 1] to NaN, counted in `meta["comparator_out_of_range"]` and announced as a `[MEASURE]`
  warning, in the same register as the `-1` sentinel map. The map is applied BEFORE the
  `complete` mask is formed, so `_comparator_row`'s AUC/Brier, the `apache-complete` arm and the
  panel all share ONE definition of "comparator available" — previously the comparator AUC was
  computed on a cell the panel would reject. Verified on the released extract: 0 of 297,064 rows
  are out of range (the only non-`-1` special value is none), so the map moves no published
  number; it is a guard against the A6 failure mode (`apacheApsVar.urine` held exactly one
  negative-not-`-1` cell in ~4.1M), not a correction of this extract.
* `run_eicu` wraps the `panel_from_head` call in `except Exception` (amended 2026-08-10; it was
  `except rp.PanelError` and that was a hole in RP-8's own principle: the 2026-08-10 audit
  demonstrated two escapes that are not `PanelError` — a length-mismatched `answered_mask` raises
  a bare numpy broadcast `ValueError` from inside the gate cross-check's count, and a duck-typed
  head without `predict_proba` raises `AttributeError` — either of which would have taken a
  20-replicate certified run down from inside the descriptive layer, the exact failure RP-8
  exists to prevent). The catch appends the message to `warnings` and continues WITHOUT that
  replicate's panel; when the exception is not a `PanelError` the warning names the exception
  TYPE and calls it out as a wiring defect to investigate, because only `PanelError` is an
  *expected* rejection — the broadened catch changes who survives the crash, not whether the
  defect is visible. Belt and braces is correct here: the ETL map fixes the one channel we can
  name, and the wrapper bounds the blast radius of every channel we cannot. The panel is
  descriptive; a defect in it is a missing diagnostic, never a lost certificate. It is the ONLY
  place panel exceptions are swallowed — `run_E6` does NOT wrap, because any panel exception on
  synthetic data is a wiring bug and must be loud. The swallow is never silent: the message goes
  to `warnings` (hence `EICU_diagnostics.json` and the EICU-POOLED block) AND to stderr, and
  `EICU-RELIABILITY.n_panels < replicates` is the arithmetic record that a replicate produced
  none. (Known cosmetic nit, accepted rather than fixed: with a column-shaped mask the
  broadcast in `reliability.py`'s mismatch counter inflates the record count in the error
  MESSAGE; the abort itself is correct, and a cosmetic nit does not justify editing
  `certgate/reliability.py`'s CODE — byte-exact port, `PANEL_DICT_SHA256`; the one sanctioned code
  divergence is RP-4's refit classification in `calibration_pair`.)

## `report.py`

```python
def provenance(**arrays_and_meta) -> dict
    # package versions (importlib.metadata: numpy, scipy, scikit-learn), python version,
    # SEED, sha256 content hash of each input array, UTC timestamp (audit F49).
    # CONTENT BINDING (audit V11): the digest of every ndarray covers dtype.str + shape +
    # raw bytes (a reshaped/transposed matrix must not be provenance-identical), and the
    # pipeline passes EVERY array the certificate depends on: the three cohorts' x, y AND
    # site_id, plus target_x (and, when supplied, the dense target_site_id AND its
    # canonical labels — two different labelings share the same dense array) — flipping one
    # calibration label must change the recorded hashes. The RUN CONFIGURATION binds too
    # (verification N8): modes and alphas go into provenance meta, since two runs whose
    # certified tiers differ must never share a byte-identical reproducibility record.
    # The BBSE bootstrap seed (pipeline._bbse_seed_rng) derives from sha256 of the TARGET
    # DATA (dtype + shape + bytes of target_x, plus the dense target site partition when
    # supplied), NEVER from the free-text target label (verification G-2 — label-seeding
    # moved the deployed threshold and 2.3% of answered records under a cosmetic
    # respelling of byte-identical data). Byte-identical pools get byte-identical fits;
    # distinct pools get distinct streams.
def build_report(..., pi_train=None) -> dict
    # pi_train (= float(np.mean(train.y)), passed by run_certgate) feeds only the composition's
    # BBSE view (audit BBSE-1, PIN AMENDMENT 2026-10-29).
    # tiers: certified rows per alpha (status/tau/modes/statement/
    # mode_outcomes — a per-mode outcome map {mode: 'covering' | 'certified-not-covering' |
    # <decline reason>} present on CERTIFIED rows too, so a certified row still records why
    # the non-deploying mode did not contribute; on real data BBSE silently not contributing
    # is the interesting signal — fixture audit 2026-07-25),
    # estimated (deploy-mode-weighted RECORD-POOLED answered-set risk on S_cal at the operative
    # tau, sum(w*ans*err)/sum(w*ans) with no influence cap — NOT R_M, whose S_cal plug-in is
    # diagnostic rm_vs_unweighted.r_m — with a cluster-bootstrap CI over S_cal sites at fixed
    # tau and, under BBSE, fixed rho_point (audit CORE-5); v1 report.py:14-35 pattern,
    # labeled with its weighting; render_text prints it as "[estimated] record-pooled
    # answered-set risk on S_cal (<weighting>-weighted)"; top-up-or-decline resampling per
    # audit F40/B-8 — never quantile over a silently reduced draw count — and NaN, never 0.0,
    # for an empty
    # answered set (audit V21)), diagnostic (coverage, feasibility margin/floor AT TRUE
    # n_cal_carrying per rung (audit F51; margin/ratio are None — JSON null — when no
    # threshold attains coverage, never -inf (audit V16)), capped-influence record share
    # (sum_c max(n_c - M, 0)/sum_c n_c: the record mass beyond the cap) +
    # R_M-vs-record-pooled-risk gap, both sides under the deploy-mode weights so the gap
    # isolates the influence cap and is exactly 0 when no calibration site exceeds M
    # ('unweighted' = not influence-weighted; audit F26, CORE-9), composition, abstention
    # profile), decline
    # partition {answered, below_tau, failsafe | pool-too-small | insufficient-clusters}
    # summing exactly to n_target. GATED EXITS emit the SAME diagnostic key set as full
    # reports, with None for what is uncomputable without a head (audit V25);
    # capped_influence_share IS computable there and is computed.
    # GUARANTEE TEXT (audit F01/F02 lessons, corrected by audit V1/V3/V13/V27 and
    # verification G-1/G-3/G-7 — these clauses are verbatim requirements and
    # tests/test_report.py freezes the exact string PER MODE COMBINATION):
    #  - the certified estimand is MODE-DEPENDENT (G-1 — naming the calibration-population
    #    unweighted risk on a BBSE row emitted a demonstrably false certificate under a
    #    downward prevalence shift): under exchangeability, the M-influence-weighted
    #    answered-set risk averaged over the site population from which the calibration
    #    sites were drawn, probability over the calibration draw; under label shift, the
    #    SAME population risk REWEIGHTED to the target class prevalence identified by the
    #    BBSE correction, probability over the JOINT draw of the calibration sites, the
    #    auxiliary split and the target pool (G-3). Never "at this target site" (V1).
    #    rho's SOURCE odds are those of the RECORD-POOLED prevalence pi_rec = E[n_c pi_c]/E[n_c]
    #    (pi_source), while R_M weights sites by g_c: the reweighted class mix has odds
    #    rho * odds(pi_g), pi_g = E[g_c pi_c]/E[g_c] -- the target prevalence EXACTLY where
    #    pi_g = pi_rec, otherwise that shifted prevalence (paper 3.6). BBSE rows state this
    #    as their own closing sentence after the box clause (audit BBSE-3, PIN AMENDMENT
    #    2026-10-29).
    #  - MANDATORY dispersion clause (V1), with the same force as the binomial clause:
    #    the bound is a site-population average and does NOT bound any individual site's
    #    answered error rate; under between-site heterogeneity the fraction of sites
    #    exceeding alpha is governed by that dispersion, which the certificate neither
    #    measures nor bounds
    #  - not a bound on this batch's realized error count (unchanged)
    #  - baseline-only (V3, narrowed by G-7): the CERTIFIED THRESHOLDS are a function of
    #    the calibration draw alone — one shared 1-delta event across all target pools
    #    (the report object as a whole is target-dependent through coverage/diagnostics;
    #    the clause claims only the thresholds). OMITTED whenever BBSE covers the row (the
    #    fit depends on the target pool through q_t — no shared event exists)
    #  - operative-rung selection clause (V27): the operative rung is the strictest
    #    certified alpha, a data-driven selection over the two-rung ladder; the selected
    #    claim holds jointly at probability >= 1 - 2*DELTA = 0.90
    #  - "under the tagged assumption (exchangeability | label shift)"; concept/combined shift
    #    OUT OF SCOPE and undetectable from unlabeled data — certificate void there
    #  - BBSE rows add (V2/V13 — the old "single non-finite-sample step" claim was false
    #    while q_t was unbudgeted): the [rho_lo, rho_hi] box covers FOUR estimated
    #    parameters (c0, c1, pi_source, q_target) at Bonferroni delta_conf; the
    #    (c0, c1, pi_source) intervals are percentile cluster bootstraps over S_aux —
    #    asymptotic, with realized joint coverage at small cluster counts measurably below
    #    nominal (METHODS reports the measured value); the q_target interval is
    #    finite-sample Clopper-Pearson for single-site pools (an asymptotic percentile
    #    cluster bootstrap for multi-site pools, so all four intervals are asymptotic there;
    #    audit BBSE-2); delta_conf is spent on these boxes, not on the calibration draw;
    #    then the record-pooled source-odds sentence (estimand bullet above). Verbatim, as
    #    certgate/report.py emits them (PIN AMENDMENT 2026-10-29), the box clause now ends
    #    "...the q_target interval is finite-sample Clopper-Pearson for single-site pools and
    #    an asymptotic percentile cluster bootstrap for multi-site pools." and the BBSE row
    #    closes with "Under label shift the odds ratio rho takes its source odds from
    #    pi_source, the record-pooled source prevalence, while the estimand weights sites by
    #    influence, so the reweighted risk is at the target class prevalence exactly where
    #    the record-pooled and influence-weighted source prevalences coincide, and otherwise
    #    at the prevalence whose odds are rho times those of the influence-weighted source
    #    prevalence." The baseline-only statement is unchanged.
def render_text(report) -> str   # surfaces n_boot alongside the estimated-tier CI (V21)
```

## `pipeline.py`

```python
def run_certgate(train, aux, cal, target_x, *, target_label="target",
                 target_site_id=None, alphas=ALPHA_LADDER, oracle_target_y=None,
                 modes=("baseline","bbse")) -> dict
    # 0. loud boundary validation (audit V18/V19/V23):
    #    - modes: non-empty subset of ("baseline","bbse"), else ValueError — a misspelled
    #      mode must never yield an all-declined report indistinguishable from a
    #      statistical decline;
    #    - train/aux/cal each contain both classes (CohortError otherwise) — the
    #      require_both_classes=False relaxation is sanctioned for TARGET pools only and
    #      this is where roles are known;
    #    - target_x must be a feature MATRIX, not a Cohort (the natural mistake —
    #      the other three positional args ARE Cohorts): typed ValueError
    #      "(reason=target-is-cohort)" telling the caller to pass target.x; any
    #      other non-numeric target_x raises "(reason=target-not-numeric)" —
    #      never a raw numpy float()-conversion TypeError (fixture audit
    #      2026-07-25);
    #    - oracle_target_y, when supplied: 1-D, bool dtype, length == n_target, else
    #      ValueError — never np.asarray-coerced (a float probability array silently
    #      became an all-True composition).
    # 1. assert_site_disjoint(train=train, aux=aux, cal=cal)      (audit F03)
    # 1b. TARGET disjointness (audit V9; hardened by verification F2/F4/N3): target_site_id,
    #    when supplied, must be 1-D and length-aligned with target_x (typed error at the
    #    boundary, BEFORE any densify/fit — the only alignment check previously lived inside
    #    fit_bbse and fired on the BBSE path only). The canonical+normalized form of
    #    str(target_label) must not match any cohort site label under the SAME normal form
    #    densify_sites uses (raw equality let 's-0000 ' and case variants slip); when
    #    target_site_id is supplied its normalized labels are likewise asserted disjoint
    #    from all three cohorts. The diagnostic tier records target_site_id_supplied so a
    #    report whose record-level target identity was never checked is distinguishable.
    #    A target whose own records sit in S_cal gets a threshold selected partly on
    #    itself — the exact leak F03 exists to prevent, on the one split F03 did not cover.
    # 2. np.isfinite(target_x).all() or raise                     (audit F36)
    # 2b. feature-column alignment: target_x is 2-D AND target_x.shape[1] == train.d; aux.d
    #    and cal.d also == train.d (all scored by the head fit on train). Loud ValueError
    #    "(reason=feature-width-mismatch)", else a mismatch surfaces only as a raw numpy
    #    broadcast error inside head.score. (real-data column alignment)
    # 3. carrying = (cal.site_sizes > 0).sum(); if carrying < MIN_CAL_CLUSTERS ->
    #    report reason "insufficient-clusters" (record-carrying count — audit B-5)
    # 4. if len(target_x) < MIN_ANSWERABLE -> report reason "pool-too-small" (audit B-6)
    # 5. fit_head(train); aux atoms -> walk_order; feasibility (margin = record-pooled proxy
    #    max_tau cov*(alpha-risk)*E[g/M], not the aux atom mean; floor@n_carrying; ratio)
    #    per alpha — the feasibility dict is keyed by str(alpha) ("0.05"/"0.1"),
    #    not float, so a saved report JSON-round-trips without key-type drift (fixture
    #    audit 2026-07-25); fit_bbse once (passing the densified target_site_id for the
    #    q_t interval — audit V2)
    # 6. per alpha: baseline walk (certification_rng(alpha, MODE_BASELINE) — target-label-
    #    free, audit V3); bbse dual-endpoint walk; OR-rule: deployed = max over certifying
    #    modes of each mode's own deployed (lowest certified) tau; a mode is listed only if it certified the deployed tau_idx
    #    (v1 M1, native here)
    # 7. operative rung = strictest certified alpha; answered = score >= tau*;
    #    decline partition; explain artifacts; build_report with provenance
```

## Tests (`tests/`) — suite must run < ~3 min

The 2026-07-25 audit (V6) demonstrated that 14 of 14 load-bearing mutations outside the
betting statistic survived the then-69-test suite. The suite now also pins the accounting,
the data discipline, the guarantee text, and the harness — the specific killers are listed
per file below; regressions to any of them are regressions to V6.

- `test_constants.py` — literal equality for EVERY constant above (tuples compared to literal
  tuples; TAU_GRID: len==23, first==0.55, last==0.99). This is audit F13's fix, native.
  ALSO pins (audit V7 lesson — undeclared generator parameters): the experiment-grid
  constants in `experiments/run_synthetic.py` (SHIFT_BASE, CONCEPT_INTERCEPT, ANCHOR_SITES,
  E1_SU_SWEEP, QUICK_SWEEP, FULL_SWEEP, E2_SHIFT_SWEEP, E7_RECORD_SAMPLE, E7_SU_ARM), the
  ABSENCE of any experiment-local `sep` override
  (no SHIFT_SEP attribute — every experiment runs the documented SimConfig generator), and
  the SimConfig generator defaults (d=8, sep=2.2, base_rate=0.095, s_u=0.5).
  ALSO pins the eighteen ported panel constants plus `PANEL_SEED` in `certgate/reliability.py`
  (literal, except `POST_HOC_LABEL`, which is pinned by substance so wording can improve without
  a false red), the relation `BOOT_MAX_ATTEMPTS == 2 * N_BOOT`, the literal ORDER of
  `PANEL_RELIABILITY_FIELDS` (added 2026-08-10 — the released `EICU_reliability.csv` column
  order was previously only set-compared, so a reorder shipped silently), and the NEGATIVE pin
  that no panel constant entered `certgate/constants.py` — the frozen-constants block stays the
  a-priori pre-extract surface.
- `test_harness.py` — (audit V6 #6/#7: harness.py computes every violation number in the
  paper and had zero tests) `wilson_lcb` against the closed form and monotonicity in k;
  `hard_violation` boundary cases including the empty answered set; `exceedance_reference`
  against brute-force binomial enumeration including integer-boundary alpha*n.
- `test_reliability_panel.py` — the post-hoc panel, at `FAST_N_BOOT = 48` and a fixed timestamp
  so the whole file adds < ~8 s. The 14-record / 5-site ANALYTIC fixture computes every number by
  hand in the file (ECE 0.136, Brier 0.29204, the answered skill triple with an exact 0.5
  positive-rate tie predicting NEGATIVE under the STRICT `>`, both contrasts, the
  denominator-matched reference pair) and, being below `MIN_SITES_FOR_CI`, suppresses all 18
  intervals at zero bootstrap cost. THE mutation-killer for the conflation trap: a panel built on
  `head.predict_proba(x)` has non-zero occupancy in a bin whose upper bound is <= 0.5 while one
  built on `head.score(x)` has zero occupancy in EVERY such bin, and `panel_from_head` reproduces
  the former's `input_digest` exactly. Also: the 1.01 sentinel (p == 1.0 lands in the last bin;
  `bin_bounds` READS [0.55, 1.0]; an out-of-span p raises naming the FIRST offending index);
  `panel_from_head`'s deployed-mask cross-check, including the `deployed-mask-mismatch` raise on a
  mask re-derived from a ROUNDED tau and the legal `tau_star=None` all-False case; a line-by-line
  bootstrap REPLAY against an independently constructed `derive_rng`; the site interval > 3x a
  record interval under clustering (RP-2); exact top-up attempt arithmetic including the runtime
  `2*n_boot` relation at a non-default `n_boot`; the floor suppressing BEFORE the closure is ever
  called (`n_attempts == 0`); all 8 `FIT_STATUSES` reachable by construction with `separable` and
  `coef-out-of-range` DISTINCT; the IRLS termination ORDER (range check before convergence, on the
  FULL Newton step); `truncated-resamples` suppressing both calibration intervals with the attempt
  counts carried through unchanged (RP-4), on `coef-out-of-range`, `separable` and `single-class`
  resample refits alike; the SELECTED-vs-ACCURATE headline regression (two
  constructions with indistinguishable answered error rates and OPPOSITE skill margins);
  no-NaN / round-once / bool-stays-bool over the adversarial fixture family with `settings` EXEMPT;
  determinism and digest sensitivity (moves on one `np.nextafter` bit, a flipped label or gate
  bit, int32-vs-int64 site ids; invariant to copies and strided views); a pinned sha256 of the
  emitted dict on a frozen fixture, produced by the SANDBOX implementation, which is how the
  byte-exact numerical equivalence survives without importing `srp`; an AST check that the module
  imports numpy only, at top level, with NO `from certgate ...` import of any kind; the E6 wiring
  (mask, binned quantity, `panel_reliability_rows`' 14 rows, agreement with
  `explain.composition`'s answered predicted-positive fraction to 1e-9, summary round-trip); the
  eICU compliance gate over a wrapped payload; the documented stream-count CEILING
  (`2 * n_bins + 13`, 27 at the default edges) measured by instrumenting `derive_rng`, with the
  realised count strictly below it when a bin is empty; and a BEHAVIOURAL pin that
  `examples/explain_dashboard.py` and the panel bin the same probabilities the same way — it
  renders a real dashboard and asserts its emitted `reliability` block agrees with
  `panel_from_head`'s answered scope on boundaries, per-bin membership counts and
  `mean_predicted`, plus a cheap AST guard that the removed `edges = [...]` literal has not been
  reintroduced. (The dashboard now IMPORTS `DEFAULT_BIN_EDGES`; a shared constant alone would
  not stop the two from binning a different quantity or a different scope, which is what the
  membership assertions catch.)
- `test_validate.py` — each loud rejection: NaN x; float y; {1,2} labels rejected by make_cohort
  but mapped by coerce_labels(pos=2); NaN in raw labels raises; gappy site ids rejected +
  densify_sites round-trip; length mismatch; disjointness assert catches an overlap and
  passes on disjoint; site_sizes always equals bincount.
- `test_certify.py` — atom range [0,1] with empty-site neutral atoms == alpha; the v1 Hole-1
  regression (140 clean + 10 heavy/20%-error sites: truncated-contribution reading certifies,
  influence weighting refuses — ported from ../xAI-projtect-v1/tests/test_certify.py); the M-cap boundedness
  killer (audit V6 #1): with site sizes spanning ~20..3000 against M=100, atoms stay in
  [0,1] — removing np.minimum(sizes, M) lifts the error-heavy 3000-record sites' atoms to
  0.01*(600*0.95 - 2400*0.05) + 0.05 = 4.55, breaking the [0,1] boundedness Ville's
  inequality requires, and this test fails; WSR boundary type-I at (n=80, 800 reps, fixed
  seed) <= 0.08 — coarse: on {0,1} atoms the rate hangs on the step at which an all-zero run
  first crosses 1/delta, and a 1/(2*delta) bar (level 0.0756) passes it — so the same test
  pins the crossing steps exactly (rng=None): 66 for alpha=0.05 and 33 for alpha=0.10 on an
  all-zero run, no recovery by n=80 from one loss among the first 66 atoms at alpha=0.05,
  and recovery at step 58 from a loss at step 20 at alpha=0.10 (audit NUM-2); power > 0.9
  under a clear margin; walk stops at
  first failure; NaN weight raises (the NaN-score arm was cut in the 2026-08-20 slim pass: unreachable through the boundary); certification_rng: identical streams
  for repeated calls, distinct streams across alphas / mode indices / "lo" vs "hi",
  and NO dependence on any target identifier (audit V3).
- `test_shift.py` — pure label shift (base 0.095 -> 0.22): rho interval covers true rho and
  certify_bbse certifies-or-declines but the *baseline* walk certifies-and-violates
  (falsifiability first — verify the shift moves answered risk above alpha before counting);
  degenerate 10-site pool (no positives) -> "bbse-aux-clustering", and, with the S_aux floor
  monkeypatched to 0 so the guard behind it stays pinned, "bbse-degenerate-bootstrap";
  S_aux of 1, 3 or 9 sites holding both classes, 12 record-carrying sites with positives
  in one, and a one-site S_aux padded with empty labels -> "bbse-aux-clustering", while
  10 such sites fit (audit NUM-1); weak head -> "bbse-ill-conditioned";
  q_t forced outside box -> "bbse-misspecified"; linearity: statistic affine in rho at fixed
  wmax to ~1e-12; dual-endpoint soundness on the production wmax=max(1,rho) path across an
  interval straddling rho=1 ((mean-alpha)*max(1,rho) affine; raw atom mean visibly kinked).
  The certify_bbse dual-endpoint LOOP is pinned directly (REVIEW-FABLE B-1, in git history): with one endpoint
  favorable and the other poisonous the walk must decline in BOTH orientations (catches a
  single-endpoint regression on either side), while collapsing the interval onto the favorable
  endpoint certifies (power check -- the decline is attributable to the other endpoint);
  the loop fixture supplies a MULTI-element walk order so break-vs-continue is
  distinguishable (V6 #8). Audit-V2 additions: empty target pool -> "bbse-empty-target";
  the q-interval->rho propagation regression — with the (c0, c1, pi_s) box held degenerate
  at truth, >= 400 simulated pools' Clopper-Pearson q intervals propagated through the
  16-corner rho interval miss rho_true at most at the nominal per-parameter level + MC
  tolerance (fails against the old point-q_t code, which misses on every draw of this
  fixture because q_true = 0.1875 lies off the k/100 lattice of q_hat);
  the certified-BBSE row in the pure-label-shift test asserts NO certify-and-violate on
  the fixture draw (replacing the assertion V6 found vacuous). Stable-diagnostics killer
  (fixture audit 2026-07-25): full fit, empty-target, target-clustering and aux-clustering
  declines all emit bbse_diagnostics()'s exact key set. The shortfall test
  (test_bootstrap_shortfall_declines_not_reduced_quantile, name kept for CODE-AUDIT V6 #10)
  runs on ten sites with positives in one, the S_aux floor lowered to 0, so ~35% of
  site-resamples are invalid and the valid count lands near 1,370 of 2,000 at a 2,100-attempt
  budget.
- `test_explain.py` — sum(phi) + base == logit to 1e-10; abstention margin > 0 iff declined on the
  fixture (no case within float64 rounding of the bar);
  composition three objects present with correct tags; counterfactual_to_answer: the
  minimal-L2 and top single-feature deltas FLIP the case under the DEPLOYED rule
  head.score(x_cf) >= tau (no tolerance) — including at every float64-hostile grid
  threshold, computed from TAU_GRID with model._sigmoid (sigmoid(L*) < tau, each by 1 ULP:
  0.63, 0.73, 0.89, TAU_GRID[19] = 0.9299999999999999, 0.95, 0.97 on the reference
  platform; the literal 0.93 is not a grid value), for every declined case, the
  regression for the 2026-07-31 boundary finding — while (1 - 1e-4) of either delta still
  declines under the same
  rule; no standardized move of norm below the reported exact minimum flips in ANY
  direction (Cauchy–Schwarz, checked over random directions); the delta's norm exceeds
  the reported exact minimum by exactly the documented headroom; coef_j == 0 gives inf
  and is excluded from the ranking; answered cases return zero deltas, an EMPTY ranking
  and None flip fields; the all-zero head reports distance inf with flip_verified
  False; opposite_side_distance_z equals (L* + |logit|)/||coef|| to 1e-12 (formula
  pinned, not just the ordering).
- `test_report.py` — unit-pins `_combine_alpha`'s OR-rule delta accounting (REVIEW-FABLE A-1, in git history)
  against DIVERGENT mode results: deploy = max tau across modes' own deployed thresholds; a
  mode appears in `modes` ONLY if the deployed tau_idx is in its own certified list (subset-
  prefix -> both covered; declined-with-None -> excluded; disjoint-prefix -> deploy mode alone
  even though the other mode certified something); no certifying mode -> status "declined"
  with per-mode reasons. mode_outcomes is pinned against the SAME divergent fixtures
  (covering / certified-not-covering / decline-reason passthrough — fixture audit 2026-07-25).
- `test_experiments.py` — (verification N2) the instruments that produce the paper's numbers:
  `_rm_on_pool` against a two-site hand-computed pool (E1's conformance instrument after the
  audit-V1 rescoring), `_per_site_exceed_frac`, `_rate`'s None-vs-0.0 distinction (zero-certificate
  cells stay honest), and `_existing_summary_blocks`/`_write_summary` surviving a partial rerun.
- `test_report_estimated.py` — (verification N1) the V21/V16 fixes stay red-on-revert:
  `_bootstrap_estimate`'s top-up-or-decline discipline, the NaN-not-0.0 empty answered set,
  `_feasibility`'s None-not-inf sentinels, and `render_text` surfacing n_boot.
- `test_fixture_integration.py` — the HOSTILE-EXTRACT fixture (fixture audit 2026-07-25):
  `experiments/synth_fixture.py` (10-table gzip-CSV corpus with every documented wart:
  signed-minute offsets, '> 89' ordinal trap, per-column text booleans, NOT-NULL-empty
  fields, heavy-tailed sessions-per-site, exact+near duplicates, embedded newlines;
  `--signal` plants a latent severity z driving entry metrics / attr_band / measurement
  values AND close_state at ~9% prevalence with u_site ~ N(0, 0.5^2)) feeds
  `experiments/fixture_etl.py` (hostile CSV -> finite float64 features + raw site labels)
  into `from_raw` -> `run_certgate`. Always-on smoke (~seconds, small scale): the pipeline
  reaches an HONEST outcome — a certificate not grossly violated on the oracle pool (Wilson
  LCB of the answered error <= alpha: a gross-violation screen, not a validity check) or a
  decline — with the partition
  summing and the report rendering. Full-scale arm (20800 sessions / 208 heavy-tailed
  sites) is gated behind CERTGATE_FIXTURE=1 so the default suite stays fast. The fixture
  generator is byte-deterministic (gzip mtime=0; per-(table,session) RNG streams make
  --tables a byte-identical projection).
- `test_realdata_path.py` — first end-to-end exercise of the RAW loader: draw synthetic sites,
  DE-STRUCTURE to raw string labels + raw string site ids, rebuild each split through
  `from_raw`, assert per-record (y, site-label) equivalence + site-disjointness, then
  `run_certgate` to a certified rung (alpha=0.10) with the partition summing to n_target.
  Covers the wrong-width target hitting the GAP-1
  `feature-width-mismatch` gate, and the all-negative TARGET pool flowing via
  `from_raw(..., require_both_classes=False)`. Unit tests pin coerce_labels' opt-in:
  strict default still raises on absent positive; opt-in returns all-False on a single observed
  value; opt-in still raises on >1 distinct value when the positive is absent and on three
  distinct values when it is present. The {1,2}/positive_label=2 mapping and NaN rejection
  are pinned in test_validate.py; coerce_labels checks NaN before the opt-in.
- `test_pipeline.py` — end-to-end at 208 sites in-dist: alpha=0.10 certifies with coverage
  > 0.5, report partition sums to n; overlapping cal/train raises CohortError; two identical
  runs -> byte-identical certified tiers (determinism); cal with 45 carrying + 20 empty sites
  -> "insufficient-clusters" (gate counts carrying only); 5-record target -> "pool-too-small";
  provenance block present with all keys (x, y, site_id for all three cohorts + target)
  AND content-bound: flipping one calibration label changes the recorded hashes (V6 #9/V11).
  Audit-V6 killers: TARGET-LABEL INVARIANCE — baseline-mode reports are byte-identical
  across target_label spellings (V3; fails on the old label-seeded permutation);
  DELTA-ACCOUNTING SPY — a recording wrapper around wsr_reject observes exactly {DELTA}
  spent on the baseline path and {BBSE_DELTA_BET} on the BBSE path (V6 #2/#3);
  WALK-ORDER PROVENANCE — the order handed to fixed_sequence_walk equals the S_aux-derived
  walk_order recomputed independently (V6 #5). Boundary killers: unknown/empty modes raise;
  single-class fitting cohort raises; malformed oracle_target_y raises; a target_label
  colliding with a calibration site raises (V9). The GUARANTEE-TEXT FREEZE — the emitted
  statement for a known (alpha, modes) pair compared as an EXACT string, so any silent
  weakening of a mandated clause fails (V6 #13/#14) — moved to `test_report.py` in the
  2026-08-20 slim pass and lives there now. Fixture-audit killers (2026-07-25):
  target_x passed as a Cohort raises "(reason=target-is-cohort)"; feasibility is keyed by
  str(alpha) and JSON-round-trips unchanged; diagnostic['bbse'] carries bbse_diagnostics()'s
  exact key set under both modes=("baseline","bbse") and modes=("baseline",).

## Experiments (`experiments/run_synthetic.py`)

**Companion: `experiments/panel_s2_tables.py`** (panel items S2-13, S2-28). Read-only analysis
producing `paper/draft.md` SI Tables S8 (influence-cap sensitivity) and S7 (answered/declined
operating characteristics), plus Section 3.3's cap arithmetic and the record-level-vs-`R_M`
gaps. CLI: `python -m experiments.panel_s2_tables [R]`; prints JSON, writes nothing into
`experiments/out/`. Reseeds every draw through the same rule `run_synthetic._rng` uses, so it
reproduces the grid's cohorts without re-running it, and self-checks against the released
`E1_validity.csv` (at M=100 it must reproduce every baseline-deploying draw's tau exactly —
currently 194/194, 0 mismatches). OPEN: not yet folded into `run_synthetic.py`'s CSV/summary
writers, so `python -m experiments.run_synthetic` alone does NOT regenerate SI Tables S7 and S8;
the paper gives both commands (SI part I).

**Companion: `experiments/comparators.py`** (revision-2, E8 arm A). Pure alternative-bound
arithmetic: `mpeb_ucb` (moved verbatim from the test-local reference in `tests/test_certify.py`,
which now imports it, so the truncation negative control and the comparator can never drift),
one-sided `hoeffding_ucb`, `t_ucb`, and `site_bootstrap_ucb` (resamples SITES, never records —
RP-2). A DAG leaf over numpy/scipy; `certgate/` never imports it, and each bound's docstring
states its validity class (Hoeffding/MP-EB finite-sample for bounded means; t exact only under
normality; percentile bootstrap asymptotic).

**Companion: `experiments/panel_confusion_tables.py`** (revision-2 item 3a, the eICU half of
panel S2-28). Read-only stdout-JSON derivation of per-re-split answered/declined/all confusion
tables (sens/spec/PPV/NPV/FNR) for all 20 re-splits from the RELEASED
`experiments/out/EICU_reliability_panel.json` — the composition and skill blocks determine the
2x2 exactly at the panel's own 0.5 decision threshold. Touches no extract, re-runs nothing,
writes nothing; refuses to emit unless every reconstructed cell lands within tolerance of an
integer AND the hand-verified replicate-0 2x2 reproduces (reason=self-check-failed). Point
rates and counts only — the panel bootstraps no sensitivity statistic, so this table carries
NO intervals, and every emitted object leads with the panel's own POST_HOC label.

**Public-release rule: `experiments/release_rule.py`** (2026-12-12). Author's decision: act as if PhysioNet
does not allow hospital-level rows to be public. Nothing released may describe one hospital or a handful of
patients: (1) no row, value or plotted point for a single hospital (no code, size, attribute or rate, no largest or
smallest hospital value); (2) no count of 1 to 10 patients, nor one that the numbers beside it give by
subtraction or multiplication; (3) no largest or smallest patient measurement. Counts of hospitals and statistics of
a re-split's whole 24-hospital pool stay, including its counts of right and wrong predictions when one is 10 or less.
Two exceptions: the malformed cell of amendment A6, and stays with unrecorded sex, which subtraction gives. The runner writes the per-hospital table
only to `--private-out`, and releases `EICU_hospital_summary.json` in its place: the arm grouped into five size bands.
The frozen `experiments/out*/` eICU files were masked once by `--apply` (files and hashes:
`experiments/hospital-summary/README.md`); this is the one sanctioned change to them since release. No certified
number changes. Enforced by `tests/test_release_rule.py`.

**Companion: `experiments/boundary_level.py`** (post-hoc, 2026-12-12) → `experiments/boundary-level/`.
Measures the level of the betting test with the null exactly at its boundary, `E[Z] = alpha`, where every
certificate is wrong; the validity grid cannot show this because its true error sits far below 10%. Frozen
before the run: both budgets; n in {50, 74, 83, 160}; the summary laws and the three hospital laws named in the
module docstring; 400,000 repetitions per single-test cell and 20,000 per 23-threshold walk; seed 20261206. The
summary-law cells repeat a check first run on 2026-12-06; the hospital laws were added here before they had been
run. Report the highest rate over all cells, whatever it is, and the control, which must break the level.
Imports constants and decides nothing. CLI: `python -m experiments.boundary_level --out DIR`; pinned by
`tests/test_boundary_level.py`.

**Companions: the 2026-10-29 post-hoc sidecars** (PIN AMENDMENT 2026-10-29). Each corrects or
re-scores a released number WITHOUT touching it: it writes only into its own NEW directory,
carries a POST-HOC README and a `_run` stamp, refuses to write into any released `out*/`
directory, and refuses to emit unless its replay reproduces the released values it builds on.
No certified quantity, tier, walk order or guarantee string moves in any of them.

* `experiments/rescore_e6_composition.py` → `experiments/out-e6-composition/`
  (`E6_composition_corrected.json`). Replays E6 in memory exactly as `run_E6` does (`_rng(6)`,
  `_draw_split` on `ANCHOR_SITES`, the 40-site target pool, `run_certgate` with
  `target_site_id` and `oracle_target_y`) and recomputes the BBSE-implied composition both ways:
  the released rho-only multiplier and the corrected `rho_point * odds(pi_source)/odds(pi_train)`
  (audit BBSE-1; `explain.composition` above). Refuses to write (reason=replay-mismatch) unless
  `rho_point`, the predicted-class and oracle-class blocks and the released bbse_true_class
  values reproduce `experiments/out/E6_composition.json` with exact float equality. CLI:
  `python -m experiments.rescore_e6_composition [--out DIR]`; pinned by
  `tests/test_sidecar_e6_composition.py`.
* `experiments/out-e8a-rescore/` — the E8 comparator suite's certified rows replayed and
  scored against the population R_M, which this generator's linear head gives in closed form,
  beside the released fresh-pool scores (audit synthetic-1). Refuses to emit unless the replay
  reproduces the released `rm_fresh` of every certified row of
  `experiments/out/E8_comparators.csv`. Produced by `experiments/rescore_e8a.py`; CLI:
  `python -m experiments.rescore_e8a [--out DIR]`; pinned by `tests/test_sidecar_e8a.py`.
* `experiments/out-e9-exact/` — the closed-form estimands behind the paper's Section 4.14
  narrative (on this generator `P(x|y)` is site-invariant, so `FNR_M`, `FNR_M^+` and `R_M`
  reduce to per-head closed forms; see "Outcome-weighted atoms", Budgets). Produced by
  `experiments/rescore_e9_exact.py`; CLI: `python -m experiments.rescore_e9_exact [--out DIR]`;
  pinned by `tests/test_sidecar_e9_exact.py`.
* `experiments/out-derived-r2/` — `python -m experiments.derive_fixpass_numbers` now writes
  here by default; `experiments/out-derived/` keeps the released 2026-09-07 derivation and is in
  the script's frozen-directory list. The corrected derivation reads the appended
  `out-rev2/EICU_comparator.csv` columns (refusing with reason=rev2-columns-missing when a
  present comparator file lacks them), rounds once at output (three ratios move in the last
  digit), and corrects the `e1` note; its README lists every field that differs from
  `out-derived/`.
* `experiments/out-eicu-composition/` — the corrected eICU composition and the exact S_aux
  atom-unit margin, computed by a data-use-agreement holder from the restricted extract on all
  20 re-splits of the primary arm (`pi_train` and the atom margin are in no released artifact).
  Produced by `experiments/eicu_composition_margin.py` (`python -m
  experiments.eicu_composition_margin --data <DATA_DIR> --replicates 20 [--out DIR]`, DUA
  holder only); pinned by `tests/test_sidecar_eicu_composition.py`, whose genuine-run arm is
  gated behind CERTGATE_EICU=1.

CLI: `python -m experiments.run_synthetic [--quick] [--only E1,E4] [--out experiments/out]`.
`--quick`: R=10 draws, sweep {60, 208, 400}. Full: R=200, sweep {60, 100, 150, 208, 300, 400}.

**One generator (audit V7).** EVERY experiment runs the documented `SimConfig()` defaults
(sep=2.2 etc.); experiment-local generator overrides are limited to the shift/tilt parameters
each experiment is *about* (`SHIFT_BASE`, `CONCEPT_INTERCEPT`) plus E1's declared `E1_SU_SWEEP`,
all pinned by `tests/test_constants.py`. A separation constant that silently differs between
experiments made two headline numbers non-reproducible from the stated setup — never again.
Revision-2 extends the same rule, the same way: E8 arm B's declared label-noise sweep
`E8_NOISE_SWEEP` is a symmetric flip applied IDENTICALLY to every cohort of that arm (an
aleatoric floor the experiment is *about*, not a generator fork — exchangeability holds by
construction), and E8 arm C's transformations are head-side only (a GBM head; the standard
linear head with its first `E8_DEGRADED_ZERO_FEATURES` features zeroed at fit AND score time);
all pinned by the appended revision-2 constant tests, with every existing pin untouched.

E1 validity (in-dist), rescored per audit V1: the CONFORMANCE metric scores the aggregate
estimand the test certifies — per draw, the certified tau is applied to a fresh 200-site eval
pool and the influence-weighted answered risk R_M is computed on it (a finite-pool plug-in of
the population R_M, with sampling noise of its own); conformance = fraction of CERTIFIED draws
with pool R_M > alpha (target <= DELTA). The test itself bounds the joint
P(certify and population R_M >= alpha) <= DELTA; the conditional rate equals the joint rate
(= rm_exceed_rate x certify_rate) when every draw certifies and is never below it otherwise
(audit synthetic-2; the emitted `conformance_metric` string is unchanged). The single-fresh-site hard-violation rate
(harness.hard_violation) is RETAINED but relabeled a PER-SITE DISPERSION DIAGNOSTIC with no
delta target attached — under between-site heterogeneity it rises with s_u while the
certified aggregate stays within budget, which is exactly what E1's s_u sensitivity arm
(`E1_SU_SWEEP = (0.5, 1.0, 2.0)`) reports. Exceedance vs binomial reference by SIZE_BINS
unchanged. · E2 label shift (baseline fails / BBSE corrects-or-declines; targets are single-site
pools, so target_site_id stays None — the caller's declaration of a single site — and
the q_t interval takes its finite-sample Clopper-Pearson path). E2 additionally sweeps the
shift magnitude (panel S2-6/S2-7): `E2_SHIFT_SWEEP = (0.095, 0.13, 0.16, 0.19, 0.22)` at
R//2 draws per non-anchor magnitude on the streams `_rng(2, 100 + m, r)` (m the index into
E2_SHIFT_SWEEP), so the 0.22 anchor keeps its full-R `_rng(2, r)` stream and its published
numbers byte-identical. Because SeedSequence zero-pads short entropy, `_rng(2, 100 + m, 0)`
equals the anchor's `_rng(2, 100 + m)`: draw 0 of each of the four sweep arms reuses anchor
draw 100 + m's source cohort, split, head and baseline certificate, and its target and
evaluation pools differ only through the base rate. Within an arm the draws are on distinct
streams, so each arm's rates and intervals stand; the arms are not mutually independent at
those four draws;
the 0.095 point is the null-shift arm (BBSE behaviour when nothing is wrong). CSV rows
carry `target_base`. E2 AND E3 are additionally rescored to the aggregate estimand the
way E1 was (draft-sync flag, 2026-07-30): each certified tau is scored against a fresh
`E1_EVAL_SITES`-site pool drawn under the SAME shift (label-shifted for E2, concept-tilted
for E3) — `rm_fresh`/`rm_exceed` columns beside the per-site Wilson diagnostic. The eval
pool is drawn AFTER each draw's pre-existing stream consumption, so every anchor number
stays byte-identical.
· E3 concept-shift negative control (tilt chosen + VERIFIED to push true answered risk > alpha
at certifiable coverage before counting violations; ENFORCED -- a tilt failing verification
aborts E3 loudly with reason=e3-control-not-poisonous rather than emitting violation rates)
· E4 site-count sweep (certify rate +
coverage per alpha rung vs n_sites) · E5 explainability case studies (JSON + one figure;
NaN-free payload, empty-population gap ranking emitted as null — audit V22). E5 adds a
REPLICATION arm (panel S1-4): R draws on the streams `_rng(5, r)`. Because SeedSequence
zero-pads short entropy, `_rng(5, 0)` is the case-study stream `_rng(5)`: replication draw 0
is the case-study draw (tau* = 0.55, 200 answered, 2 declined) and the other R - 1 draws are
fresh. The case-study stream itself is untouched, so its published numbers stay
byte-identical;
per draw, the abstention profile is computed at that draw's deployed tau on its target
pool; the summary reports the pooled declined count, per-feature answered-vs-declined gap
means with normal 95% CIs over the gap-defined draws, and the top-gap-feature frequency.
The replication arm also runs the FUNCTIONALLY-GROUNDED counterfactual evaluation
(2026-07-31; the R3-09 protocol): for every declined case in a certified draw, the
top-ranked single-feature delta from `counterfactual_to_answer` is applied and checked
against the DEPLOYED rule `head.score(x_cf) >= tau` (expected ~1.0 — the exactness claim,
now measured in-harness rather than only unit-tested), against a control that spends the
SAME standardized budget |delta_z| in the most favorable direction on a uniformly random
feature (stream `_rng(5, r, 1)`, so the case-study and replication streams are untouched).
For the linear head the single-feature ranking is the descending-|coef| order of that draw's
head, the same for every declined case. The top move flips by construction (closed form plus
the _EPS_ANSWER_LOGIT headroom). An equal-|delta_z| move on a feature with strictly smaller
|coef| shifts the logit by |coef_j|/|coef_top| of the padded margin and falls short of it,
except on margins below the 1e-9 headroom scale. The control therefore flips essentially only
when the uniform draw lands on the top-ranked feature: 1/d = 0.125 in expectation (released:
0.115 = 304/2,644). The two rates verify the closed form under the deployed rule; their gap is
1 - 1/d by construction, not evidence that the ranking carries information (CORRECTED
2026-10-29, audit synthetic-8; the summary keys and the released numbers are unchanged).
Both rates and the evaluated-case count land in `replication.counterfactual_eval`
inside `E5_explain.json` and the summary block.
A NULL RESULT — no stable single driver — is the expected outcome for the symmetric
generator (features 0-3 share one signal direction) and must be reported as such, never
dressed up. · E6 per-site fairness table + composition (multi-site target passes
target_site_id) · E7 record-as-unit comparator (panel S1-13): on its own draws
(`_rng(7, su_idx, r)`, arms `E7_SU_ARM = (0.5, 2.0)`), certify the SAME calibration data
two ways — (i) the site-unit walk, and (ii) a record-as-unit walk: influence_atoms over an
`E7_RECORD_SAMPLE = 2000`-record subsample of S_cal with per-record ids and M=1 (the plain
record-level betting certifier; walk order from an equal-size S_aux record subsample) —
then score BOTH at their deployed taus against the influence-weighted R_M of one shared
fresh 200-site pool. The record-unit certifier treats within-site-correlated records as
independent draws — the exact anti-conservatism the site-as-unit design exists to prevent;
the deliverable is certify rate + R_M-exceed rate per unit x rung x s_u arm.
· E8 certificate stress & comparator suite (revision-2; every stream begins `_rng(8, arm, ...)`
and every walk permutation uses a NEW `certification_rng` stream string except ARM C's
same-draws linear reference rows, which walk the deployed baseline stream "" exactly as
`run_certgate`'s baseline mode does; `certification_rng` builds a fresh generator per call, so
no E1–E7 draw or permutation is consumed and every published number stays byte-identical; design probes recorded
in `paper/review/revision2/PHASE0-PROBES.md`, kept in git history and readable with `git show 9419e10^:paper/review/revision2/PHASE0-PROBES.md`; removed from HEAD at submission). ARM A comparator bounds (review weakness 1):
draws `_rng(8, 0, n_idx, r)` over the E4 sweep at R=200; per rung, compute the IDENTICAL
cal/aux atoms once and walk them five ways — WSR (stream "e8-comp") and the four
`experiments/comparators.py` bounds — under the same `walk_order` and the same
stop-at-first-failure rule, via a LOCAL walk loop (the `_e7_walk` pattern;
`fixed_sequence_walk` is not modified and gains no injection point — the delta-accounting spy
must keep working). Each deployed tau is rescored on one shared fresh `E1_EVAL_SITES` pool
(`rm_fresh`/`rm_exceed`); bootstrap bound resamples on `_rng(8, 0, n_idx, r, 1)` with
`E8_BOOT = 1000`. PRE-COMMITTED two-sided reading, fixed here before any full run: if WSR's
certify-rate frontier weakly dominates, the capacity frontier is real and WSR is the best
available engine; if a finite-sample-valid bound matches or beats it, the frontier is a
property of the atoms, robust to the bound choice — either outcome closes the comparator gap,
and choosing the framing after seeing the data is the failure mode this sentence exists to
prevent. Validity gate: every finite-sample bound's rm_exceed rate must sit at or below DELTA
within its exact binomial interval. (2026-10-29 note, post-hoc, audit synthetic-7; the sentence
is kept as written: `experiments/run_synthetic.py` emits no such interval for E8, so the gate is
read post hoc. `experiments/out-e8a-rescore/E8a_rescore.json` (`counts`) gives each method's
exceedances under the released fresh-pool scoring and the population R_M with exact
Clopper-Pearson 95% intervals: every finite-sample bound records 0 exceedances in every
certified cell under both scorings, and Hoeffding certifies none.)
ARM B label-noise stress frontier (review weakness 4; the originally planned near-alpha window
is INFEASIBLE — the walk adapts by deploying higher tau, and within ~floor of alpha the
information floor caps every valid test's certify probability below one at this scale; PHASE0-PROBES.md (in git history) records the probe): flip
every cohort's labels (train/aux/cal/eval identically) at rate eta over
`E8_NOISE_SWEEP = (0.01, 0.02, 0.03, 0.035, 0.04)`, streams `_rng(8, 1, eta_idx, r)` with
flips on `_rng(8, 1, eta_idx, r, 1)` and walk stream "e8-noise", at `E8_NOISE_R = 300`.
Deliverable: certify rate, coverage, deployed-R_M distribution, and rm_exceed vs DELTA per
eta. Success criterion, both-sided and fixed in advance: exceedance stays <= DELTA at every
eta where certificates issue while the certify rate collapses as the aleatoric floor
approaches the certifiable boundary — decline-before-violate, measured; an exceedance above
DELTA that survives the estimand/measurement/stream triage is a stop-ship validity finding
and becomes the headline, never a suppressed cell.
ARM C alternative heads (panel S2-26/S2-27): `E8_HEAD_ARMS = ("gbm", "degraded")` at the
208-site anchor, R=200, draws `_rng(8, 2, head_idx, r)`, walks "e8-head-gbm" /
"e8-head-degraded" (the same-draws linear reference rows walk the baseline stream ""). Heads: `HistGradientBoostingClassifier(max_iter=E8_GBM_MAX_ITER)` (sklearn
already pinned — no new dependency), and the standard linear head with its first
`E8_DEGRADED_ZERO_FEATURES = 2` features zeroed at fit AND score time. Both run the E7-pattern
local path (head fit outside the library; atoms + walk consume only scores/errors/site ids);
`run_certgate` gains NO head-injection point, and `explain.py` is out of scope for both heads
— the summary states `explain_supported: false`, which IS the scoped Contribution-3 answer.
Temperature miscalibration is deliberately NOT an arm, and the reason is validity, not
invariance: the certificate holds for any head fixed without reference to S_cal, calibrated or
not. The operating point is NOT invariant. Temperature scaling p_T = sigmoid(logit(p)/T), T > 0,
keeps y_hat and the order of max(p, 1-p), but TAU_GRID is fixed in score units, so grid point
tau_k answers |logit p| >= T*logit(tau_k) — in general a different family of candidate answered
sets — and the certified prefix, deployed set and coverage can move (tau = 0.55 cuts at
|logit p| >= 0.201 at T = 1 and 0.401 at T = 2). A monotone recalibration f that is not
symmetric about 1/2 (f(1-p) != 1-f(p): Platt scaling with an intercept, isotonic regression)
in general also reorders max(p, 1-p), and one whose 1/2-crossing is not at p = 1/2 also moves
the y_hat = 1[p >= 1/2] boundary, hence err. That operating-point effect is not simulated.
Correction (2026-10-29, audit synthetic-4): this paragraph previously called any monotone
recalibration "a relabeling of the same answered sets" and said the paper states this
analytically; the first is false on the fixed grid, and the second has been stale since 219d704
trimmed that passage from the paper. The released E8 note in `experiments/out/summary.md`
(arm C: "temperature miscalibration is analytically a no-op for the gate") is superseded by this
paragraph; it and the `run_synthetic.py` string that emits it stay byte-identical. Pinned by
`tests/test_certify.py::test_temperature_rescaling_keeps_labels_but_moves_grid_answered_sets`.
· E9 power frontiers (revision-2; streams `_rng(9, arm, ...)`). ARM A BBSE label-shift power
frontier (review weakness 3; P0.2 pilot in PHASE0-PROBES.md, in git history): at the anchor shift
`SHIFT_BASE`, sweep the SOURCE-site count `E9_SOURCE_SWEEP = (208, 600, 900, 1200)` x
declared-target modes `E9_TARGET_MODES = ("single-site-cp", "k40-boot")`
(`E9_TARGET_K = 40`) at `E9_R = 50`, draws `_rng(9, 0, n_idx, mode_idx, r)`; the standard
pipeline runs in bbse mode only (its internal "lo"/"hi" walk streams unchanged), and every
certificate is rescored against a fresh 200-site pool drawn under the SAME shift (E2's
aggregate-estimand precedent). Deliverable per cell: certify rate, decline-reason
composition, median [rho_lo, rho_hi] width, deployed tau, rm_exceed vs DELTA. Two-sided
reading fixed in advance: the pilot's monotone k40 frontier (0 at 600 to ~1 at 1200) either
replicates at R=50 — extending the sites-are-capacity story to the corrected mode, with the
paper's shift contribution restated as "certifies under genuine shift given capacity,
declines below it" — or it does not, and the measured threshold ships as the honest price.
The pilot also showed isolated fresh-pool exceedances in the single-site-declaration mode
(1-in-few-certificates at R=20, statistically unresolved); the released arm REPORTS that
mode's exceedance rate with its exact binomial interval either way — if it lands above
DELTA, the finding ("a single-site declaration under-covers where the multi-site bootstrap
does not") is a result, not a nuisance. (Note 2026-10-29, post-hoc: that rate is conditional
on certification and scored on a fresh-pool plug-in drawn at the population shift, so a value
above DELTA does not by itself establish under-coverage; the guarantee bounds the joint
certify-and-exceed probability for the estimand the certificate names. The released reading
is the rescoring in `experiments/out-e9a-rescore/`, paper Section 4.14, and the closed-form
estimands behind that narrative are in `experiments/out-e9-exact/`.) E2's per-magnitude BBSE certify rates (already in the
released artifact) are surfaced in the paper regardless. ARM B outcome-weighted FNR frontier:
see the "Outcome-weighted atoms" section; `E9_FNR_LADDER = (0.4, 0.5, 0.55, 0.6)` x
`E9_FNR_SWEEP = (208, 400, 600)` at R=200, draws `_rng(9, 1, n_idx, r)`, walks from
`_e9_fnr_rng`. Runtime note superseding the earlier target: with E9-A the new long pole
(~500 BBSE pipelines at up to 1200 sites), the full revision-2 grid targets < ~2.5 h; E1–E7
alone keep their < ~45 min envelope.
Outputs: CSV per experiment + PNG figures (matplotlib, no seaborn) + a summary.md.
SERIALIZATION (panel S1-11/S2-24): every per-draw CSV carries `decline_reason`; E2 bbse
rows carry the fit diagnostics (rho_lo/rho_hi/rho_point/gap_lo/q_target/n_target_sites);
each run writes `out/provenance.json` (python + package versions, protocol seed, selected
experiments, run mode, UTC stamp) beside summary.md.
summary.md (audit V26): every experiment block records its own run mode, R, and a UTC
timestamp; sections preserved from an earlier run are visibly marked "(preserved)" in the
section header; the summary is written in a finally block so an aborted run cannot leave
fresh CSVs beside a silently stale summary. `out/provenance.json` describes the MOST RECENT run
ONLY — including a partial `--only` rerun, where `meta.selected` names just the recomputed
experiments — so the authoritative per-experiment provenance is the `_run` stamp inside each
summary.md block, not this file. Everything seeded from constants.SEED, with the SINGLE documented
exception of the post-hoc reliability panel: it self-seeds from `sha256` of its own input bytes
rooted at `reliability.PANEL_SEED = 20260731` (see the `reliability.py` section — renamed from the
sandbox's own seed, never re-pointed), consumes no `_rng` draw, and no certified quantity descends
from it. Runs deterministically either way; full grid target < ~45 min (E1's eval pools and s_u arm
added ~50%).

## Outcome-weighted atoms — the experimental FNR certificate (revision-2, E9 arm B)

**Estimand.** The influence-weighted false-negative rate among ANSWERED POSITIVES, a
ratio-of-expectations over the site draw exactly parallel to `R_M`:
`FNR_M = E[g_c · fn_c / n_c] / E[g_c · ap_c / n_c]`, where `fn_c` counts answered false
negatives, `ap_c` answered positives and `n_c` all records at site `c` (so `fn_c / n_c` plays
the role of `a_c e_c` in `R_M`; corrected 2026-10-29, audit FNR-2 — the count form
`E[g_c · fn_c] / E[g_c · ap_c]` written here before is a different functional, and the code
and released artifacts always used this one). NO library change produces its atom:
`influence_atoms(score, err, site_id, n_sites, tau_grid, b, M, weights=y, wmax=1.0)` — the
per-record base collapses to `ans_i · y_i · (err_i − b)`, and `err_i ∧ y_i` is exactly the
false-negative indicator, so `E[Z] <= b  iff  FNR_M <= b` whenever `E[g_c · ap_c] > 0`
(the same sign identity as the `R_M` atom; the conformance identity was verified to 1e-17 at
design time and is pinned on unequal site sizes either side of the cap by
`tests/test_e9b_positives.py::test_shipped_fnr_atom_sign_identity`, which also shows the count
form is a different number).

**Validity.** Boundedness survives unchanged: the weighted inner sum stays within
`[-b·n_c, (1-b)·n_c]` and the `g_c/(M·n_c)` prefactor scales it into `[0,1]` after the `+b`
shift. The influence weight REMAINS `g_c = min(n_c, M)` on the FULL site size — renormalizing
by per-site answered positives would make the weight outcome-dependent and void the
outcome-independence requirement on `g_c`. Sites with no answered positives enter as neutral
atoms `Z_c = b`, exactly as record-less sites do for `R_M`.

**Budgets and randomness.** Budgets live on their own ladder `E9_FNR_LADDER = (0.4, 0.5,
0.55, 0.6)` — chosen to bracket the design-time truth (~0.45 on the synthetic grid, which is
`FNR_M` at the LOWEST grid threshold, tau = 0.55; PHASE0-PROBES.md, in git history).
CORRECTED 2026-10-29 (audit FNR-1; the ladder is unchanged): this paragraph called 0.4 "a
built-in always-refuses negative control for the shipped normalisation"; it is not a null-true
control. On this generator `P(x|y)` is the same at every site, so given the head `FNR_M(tau)`
and the positives-normalised `FNR_M^+(tau)` both equal the head's answered false-negative rate
among positives, `Phi((-L-m)/s) / [Phi((-L-m)/s) + Phi((m-L)/s)]` with `L = logit(tau)` and
`(m, s)` the mean and sd of the decision logit given `y = 1`. Over the 600 frozen arm-B heads
(`_rng(9, 1, n_idx, r)`) it falls as tau rises in 599 (one 208-site head rises slightly), from a
mean of ~0.45 at tau = 0.55 to ~0.36 at tau = 0.99, and lies below 0.4 at some grid threshold in
529, so the null `FNR_M(tau) >= 0.4` is false at high thresholds in most draws. The six
certificates the positives atom issued at 0.4 (`experiments/out-e9b-positives/`) all hold against
it (0.356–0.392 at their thresholds; pinned by
`tests/test_e9b_positives.py::test_b04_certificates_hold_against_closed_form_estimand`). The
shipped normalisation's 0 of 600 at 0.4 is a power limit, not a structural refusal: its
population atom margin stays below `margin_floor(n_carrying, DELTA, 0.4)` in every arm-B draw by
a wide factor; and where the null does hold, a level-DELTA walk refuses with probability
>= 1 - DELTA, not always. The 599/529/~0.36 figures are audit replays of the frozen heads; the
closed-form estimands behind the Section 4.14 narrative are released post hoc in
`experiments/out-e9-exact/`. The frozen `experiments/out/summary.md` E9 note ("0.4 is the
built-in always-refuses negative control") keeps the withdrawn wording, byte-identical, as does
the `run_synthetic.py` string that emits it. `ALPHA_LADDER` and
`certify.certification_rng` are UNTOUCHED: walk permutations come from an experiment-local
`_e9_fnr_rng(budget, stream)` in `run_synthetic.py` that mirrors `certification_rng`'s
sha256 construction but indexes `E9_FNR_LADDER`. Each budget is tested by its own walk at the
full DELTA and reported rung-by-rung; no combined operative-rung selection is defined for the
experimental certificate.

**Scope and report shape.** Synthetic certification only. The result is an
`fnr_certificate` object inside E9's CSV/summary — an EXPERIMENTAL secondary certificate,
never the deployed report: no new mode token flows through `report._statement` (it would
KeyError, and the frozen guarantee strings are pinned), and a production `_fnr_statement` is
explicitly future work. On eICU the counterpart is DESCRIPTIVE only — the derived answered-set
FNR from `experiments/panel_confusion_tables.py` under the panel's POST_HOC label. The claim
this machinery supports is a FRONTIER and a PRICE — where a class-conditional budget first
becomes issuable, and that a budget below ~0.55 issues in at most a stray draw at realistic
site counts — never a tight FNR guarantee.

## Real-data protocol (eICU-CRD v2.0) — `experiments/eicu_*.py`

The full frozen protocol is `EICU-PROTOCOL.md` (pre-registration: written and
committed BEFORE the extract was read; its scientific value depends entirely on
that ordering). This section is the binding engineering contract.

```
eicu_mock.py  -> (stdlib only)             schema-faithful mock corpus, byte-deterministic
eicu_etl.py   -> constants (SEED, SPLIT_FRACTIONS, MIN_CAL_CLUSTERS) + numpy
run_eicu.py   -> eicu_etl, run_synthetic (_rm_on_pool/_per_site_exceed_frac/_write_csv/_rate),
                 pipeline, validate, model, harness, report, explain, reliability
```

The imported helpers above are bound by IDENTITY, never re-implemented — `tests/test_eicu_run.py`
asserts `run_eicu._write_csv is run_synthetic._write_csv` so a clone cannot drift silently. The
same rule covers the rank AUC (amended 2026-08-10): `run_eicu._auc = eicu_etl._rank_auc` is an
identity binding, pinned by the same test — it was previously a byte-equivalent 22-line clone,
the one helper that had escaped this discipline.

`reliability` is imported by BOTH experiment drivers (`run_eicu.py` and `run_synthetic.py`, the
latter for `run_E6`) and by neither core module: it is a DAG leaf with no `from certgate ...`
import of any kind, so the dependency runs one way only. The top-of-SPEC Module DAG states the
same edge; the two listings must agree.

**Dependency rule (audit F16).** `eicu_etl.py` is **stdlib + numpy ONLY**; `eicu_mock.py`
is **stdlib only**. `pandas` and `pyarrow` are installed in the dev environment and are
NOT in `requirements.txt`; importing either is a hard test failure. All third-party
imports at module top level. Because `eicu_mock.py` may not import `eicu_etl` (that would
pull numpy into a stdlib-only module), the five `EICU_LEVELS_*` tuples and
`EICU_MIN_TOTAL_SITES` are DUPLICATED there as `EICU_MOCK_LEVELS_*` /
`EICU_MOCK_MIN_TOTAL_SITES`, and `tests/test_eicu_mock.py` asserts the level copies equal the
ETL's (`tests/test_constants.py::test_eicu_mock_constants_pinned` pins
`EICU_MOCK_MIN_TOTAL_SITES == EICU_MIN_TOTAL_SITES`). The duplication is sanctioned because it
is tested.

**Protocol constants** live at module top of `experiments/eicu_etl.py` (mock generator
parameters at module top of `experiments/eicu_mock.py`), and every one is pinned
literally by `tests/test_constants.py` — the `run_synthetic.py` precedent, extended.
`certgate/constants.py` is NOT touched: no eICU constant enters the core package.

```python
EICU_N_FEATURES = 161            # exact feature width; FEATURE_NAMES is built by
                                 # concatenating the same tuples used to one-hot, so
                                 # names and columns cannot drift
EICU_N_TARGET_SITES = 24         # >= 2 * BBSE_MIN_TARGET_SITES for the pooled arm;
                                 # leaves 184 -> cal = 75 at 208 hospitals
EICU_MIN_TOTAL_SITES = 149       # SUFFICIENT floor: at and above it the 40/20/40
                                 # remainder always yields MIN_CAL_CLUSTERS = 50
                                 # calibration sites. Not the TIGHT floor -- int()
                                 # truncation makes the count non-monotone in the
                                 # total (148 -> 51, 149 -> 50); the tight
                                 # breakpoint is 146, so this keeps 3 sites of slack
EICU_SPLIT_NAMESPACE = 9         # SeedSequence([SEED, 9, replicate]) -- the split rng
EICU_SPLIT_REPLICATES = 20       # independent re-splits for the validity-replication arm
EICU_MAX_OTHER_SHARE = 0.05      # frozen categorical vocabulary: drift past this raises
EICU_SENTINEL_MISSING = -1.0     # the UNDOCUMENTED APACHE sentinel (the column docs say
                                 # "set to NULL when not present"; the released CSVs use -1)
EICU_MIN_AGE = 18 ; EICU_AGE_MASK_TOKEN = "> 89" ; EICU_AGE_MASK_VALUE = 90.0
EICU_POSITIVE_LABEL = "Expired" ; EICU_LABEL_COLUMN = "hospitaldischargestatus"
EICU_SITE_PREFIX = "hosp-" ; EICU_POOLED_TARGET_LABEL = "eicu-target-pool"
EICU_APACHE_VERSION_PREFERENCE = ("IVa", "IV")
EICU_ARMS = ("primary", "apache-linked", "apache-complete")
EICU_MAX_UNPARSEABLE_SHARE = 0.01          # a NULL token that is not '' (Postgres text
                                 # format writes \N) turns 43 APACHE numerics into 100%
                                 # missing; build_raw ABORTS above this share
EICU_MAX_OUTCOME_PREVALENCE_RATIO = 2.0    # APACHE-row PRESENCE is jointly site- AND
                                 # OUTCOME-informative (day-1 rows do not exist for stays
                                 # that end before the window closes); above this contrast
                                 # the presence flags are an outcome proxy and build_raw
                                 # ABORTS in the primary arm
EICU_MIN_OUTCOME_STRATUM = 100   # the ratio gate needs both strata populated to mean anything
EICU_ATTRITION_STEPS, EICU_LEAK_DENYLIST, EICU_LEVELS_*, EICU_WINDOW_*,
EICU_APS_NUMERIC (24), EICU_APV_NUMERIC (19), EICU_REFERENCE_ROW_COUNTS
```

**Reason tags are a CLOSED set** (`EicuError`'s docstring is the vocabulary; tests match on
the substrings): `missing-table` · `duplicate-header` · `missing-column` ·
`undecodable-table` · `truncated-table` · `unknown-outcome-level` · `unknown-arm` ·
`categorical-level-drift` · `unexpected-negative-sentinel` · `unrecognised-null-token` ·
`unparseable-join-key` · `apache-coverage-collapse` ·
`outcome-informative-missingness` · `duplicate-stay-id` ·
`reference-row-count-mismatch` · `too-few-sites` · `too-few-cal-clusters` ·
`impute-fit-empty` · `nonfinite-after-impute` · `leak-column-in-features` ·
`feature-width-mismatch` · `record-level-output` · `hospitalid-unparseable` ·
`empty-cohort`. **Every read-boundary failure is typed**: a non-UTF-8 byte
(`undecodable-table`) and a truncated/corrupt gzip (`truncated-table`) are caught in
`read_table`/`_read_header` and re-raised naming the table and the path — a bare
`UnicodeDecodeError` names neither, and on a five-table extract the operator cannot tell
which file failed.

**Cohort (executable predicates, in order).** site-parseable → outcome-known
(`hospitaldischargestatus in {'Alive','Expired'}`; `''` DROPS, any third value raises
`reason=unknown-outcome-level`) → adult (`age >= 18`, with `'> 89'` KEPT as `90.0` plus
an `age_masked` indicator — dropping it removes a mortality-enriched, SITE-CORRELATED
stratum) → first ICU stay per `patienthealthsystemstayid` (min `unitvisitnumber`,
tie-broken by **max** `hospitaladmitoffset` — the offsets are NEGATIVE and the earliest
stay has the HIGHEST one, then min `patientunitstayid` for determinism). `patientunitstayid`
is the PRIMARY KEY of `patient`: a repeat raises `reason=duplicate-stay-id`. Silently
resolving it is not an option, because the two cohort scans resolve a duplicate
differently — scan A's `stay_meta[stay_id] = ...` keeps the LAST row's label and site while
scan B's `if stay_id in row_of: continue` keeps the FIRST row's features — so one patient's
covariates would be filed under another row's outcome and another row's hospital, with the
collapse mis-accounted as a first-stay drop. **No LOS floor**
(immortal-time selection, site-heterogeneous, and not neutralised by the feature
denylist). **No minimum-stays-per-hospital filter** (a `>= 500` filter leaves ~46
hospitals → ~18 calibration clusters → `insufficient-clusters`). **No APACHE filter in
the primary arm** — see below.

**Label** is `patient.hospitaldischargestatus`, positive `"Expired"`, emitted as raw
two-valued strings and mapped by `coerce_labels`/`from_raw`. Never a hand-built bool
array. `require_both_classes=False` is used for TARGET pools only.

**Site = `patient.hospitalid`**, emitted as `f"hosp-{int(hospitalid)}"` — one canonical
spelling per hospital, so `densify_sites`' cosmetic-collision raise cannot fire on our own
output. `hospitalid` and `wardid` are on the feature denylist: a head that can read the
site off the feature vector destroys the between-site generalisation the certificate
rests on.

**Features: deny by default.** An explicit allowlist of source columns (`patient`
admission-time; `apacheApsVar` 24 day-1 physiology; `apachePredVar` 19 day-1
comorbidity/treatment), each numeric imputed with an immediately-adjacent 0/1
`<name>__missing` sibling, each categorical one-hot over a FROZEN level tuple ending in
an `OTHER` bucket. `EICU_LEAK_DENYLIST` is a tuple of `(column, reason)` pairs and
`assert_no_leak_columns` is a TEST, not a comment — it additionally runs at IMPORT over
`FEATURE_NAMES`, so a leak cannot even be imported, let alone certified.

**`apachePatientResult` and `hospital` contribute NO features.** `apachePatientResult` is
the APACHE-IVa comparator and a coverage diagnostic only: 8.65% of the 208 hospitals have
ZERO rows in it, so any feature drawn from it forces either a cohort restricted to
APACHE-covered stays — which DELETES ~18 hospitals and CHANGES THE SITE POPULATION the
certificate's site-population-average estimand refers to (audit V1's estimand is a
population average; silently changing the population silently changes the claim) — or a
column that is a perfect site indicator. `hospital`'s `numbedscategory`/`teachingstatus`/
`region` are site-CONSTANT: their coefficients would be identified from ~75 between-site
observations, and they are the cleanest available site proxies. Both are reported as
strata and as an ATTRITION LEDGER (`EICU_ATTRITION_STEPS`, recording `n_stays` AND
`n_sites` per step), never applied as a filter.

**The `-1` sentinel is dual-channel and first-class.** For every allowlisted APACHE
numeric, BOTH `''` (the documented SQL NULL: the MIT-LCP loader is `NULL ''`) AND the
literal `-1` map to missing. Handling only one poisons the matrix with a finite `-1`.
Any negative mass NOT at exactly `-1.0` maps to missing and is counted; it raises
`reason=unexpected-negative-sentinel` when a column's share of such cells exceeds the
frozen `EICU_MAX_UNPARSEABLE_SHARE = 0.01` — every allowlisted column has non-negative
physiological support, so an unrecognised negative at any material rate is a new sentinel
and must abort, not flow. Below the threshold the cells still become missing (they always
did) and `preflight`/`build_raw` emit a `[MEASURE]` warning naming column, count and
share. **This threshold is protocol amendment A6 (2026-07-31), the one POST-HOC amendment
and the only one that relaxes a refusal** — the released extract carries exactly one such
cell in ~4.1M (one cohort stay carried a large negative urine value; the identifier and the raw value are withheld from the released text) against a
support otherwise contiguous and non-negative (min 0, median 1447.6, max withheld). §5.3
of `EICU-PROTOCOL.md` pre-specified that the "value < 0 ⇒ missing" rule is adopted *only
after the histogram proves the support is contiguous and non-negative*; that histogram was
run and it does. The abort was a look-at-this gate, not a correctness gate: the value maps
to NaN either way, so **no computed number changes** — but every figure derived from this
extract carries the post-hoc label per `EICU-PROTOCOL.md` §0. `fio2` and `temperature` carry the
two frozen, NON-OVERLAPPING unit normalisations (fraction/percent; Celsius/Fahrenheit),
counted in `meta["unit_conversions"]`; anything outside both windows becomes missing.
**The `fio2` windows are lower-CLOSED** — `EICU_WINDOW_FIO2_FRAC = (0.21, 1.0)` and
`EICU_WINDOW_FIO2_PCT = (21.0, 100.0)` applied as `lo <= v <= hi`, the percent branch
tested after the fraction branch so `21.0` is unambiguous. `fio2 = 0.21` (equivalently
`21`) is ROOM AIR: a physiologically valid, modal observation, and discarding it as
missing would convert the commonest value of a ventilation-linked column — and
ventilation status is site-correlated — into exactly the informative-missingness channel
this protocol undertakes to guard. The temperature windows stay lower-OPEN (`25.0 < v <
45.0`; there is no convention value at either endpoint, only implausible physiology), and
`preflight` warns when out-of-both-windows mass is non-trivial rather than leaving the
loss buried in a `unit_conversions` counter.

**A NULL token that is not `''` must ABORT, not flow — in EVERY allowlisted numeric, not
only the APACHE block.** The `-1` gate protects one direction; the opposite direction had
no guard. A re-export whose NULL token is Postgres text-format `\N` (or `NULL`/`NA`)
parses as `unparseable` in every allowlisted numeric, so all 43 APACHE parents become
100% NaN, all 43 `__missing` siblings become the constant 1.0, `model.SD_REL_TOL`'s
guard zeroes 86 of 161 coefficients, and a certificate is issued about a model that saw
no physiology at all — with an empty `warnings` list. `_parse_apache_cell` AND
`_parse_windowed` therefore retain a bounded counter of the offending TOKENS, and
`build_raw` raises `reason=unrecognised-null-token` when ANY allowlisted numeric's
unparseable share exceeds `EICU_MAX_UNPARSEABLE_SHARE = 0.01`, naming `'\\N'` rather than
a count. The first version of this gate was APACHE-scoped (`aps_`/`apv_` keys only): the
identical token in a `patient` numeric (`admissionheight`, `admissionweight`,
`hospitaladmitoffset` → the `pre_icu_hours` feature) flowed silently to a column constant
at the imputation fallback — and because `hospitaladmitoffset` doubles as §2.1's
first-stay tie-breaker, its loss also silently changed WHICH stays entered the cohort,
with no trace in the attrition ledger (2026-07-31 arrival-day audit, E-22). `preflight`
reports the same shares for both blocks and lists them in `invalid_conditions`.

**An absent or UNLINKED APACHE block must ABORT, not certify.** The null-token gate is
token-shaped: it fires only when cells are READ and fail to parse. The identical end
state — 89 of 161 feature columns constant, both presence flags dead — is reachable
through doors that read nothing at all: a `patientunitstayid` join key re-exported as
`141258.0` (the single commonest pandas/Postgres float round-trip artifact) or in
scientific notation; a header-only child table; a key shift that leaves every row count
intact while nothing joins — the last invisible to `EICU_REFERENCE_ROW_COUNTS` by
construction. Each route was demonstrated to certify with an EMPTY warnings list,
`preflight` at 0 blocking conditions, and BOTH E-9 legs silent — `gate_applies` false
because the present stratum was empty, so TOTAL absence bypassed the
outcome-informative-missingness gate that partial absence trips (2026-07-31 arrival-day
audit, E-21). Two legs close it: (1) `build_raw` and `preflight` count non-empty
`patientunitstayid` tokens that fail integer parse in each child table and raise
`reason=unparseable-join-key` past `EICU_MAX_UNPARSEABLE_SHARE`, naming the table and
the offending tokens; (2) in the primary arm, when the cohort is large enough that the
E-9 gate is supposed to be evaluable (`n_cohort ≥ EICU_MIN_OUTCOME_STRATUM`) but a
presence stratum cannot reach the floor (`n_present < EICU_MIN_OUTCOME_STRATUM`),
`build_raw` raises `reason=apache-coverage-collapse` — E-9 may never again be bypassed
by total absence. No new constant is introduced: both legs reuse the frozen
`EICU_MAX_UNPARSEABLE_SHARE` and `EICU_MIN_OUTCOME_STRATUM`, and the scale condition is
what keeps the gate silent on the tiny single-trap corpora whose semantics other tests
own. `preflight` projects both raises in `invalid_conditions`.

**APACHE missingness is jointly SITE- and OUTCOME-informative, and the outcome half is a
LEAK.** This is the load-bearing correction of the 2026-07-30 audit. The day-1 APACHE
variables are defined over the first 24 hours, so a stay that ends *because the patient
died* before the window closes carries no `apacheApsVar`/`apachePredVar` row at all.
`aps_present`/`apv_present` and the 43 `__missing` siblings are therefore not merely a
site proxy (threat T-3) — they are a partial outcome proxy, and NONE of the declared
defenses sees it: the 36-entry denylist is by column NAME and absence has no column, the
`-1` gate is about values, the drift gate is about categoricals, and the old F-D
(`alpha == 0.05` AND `coverage > 0.90` AND `R_M < 0.01`) passes underneath a leak that
certifies `alpha = 0.10` at coverage 0.86. Measured in-harness on a mock corpus with
outcome-correlated APACHE-row absence planted at rate `p` and nothing else changed
(180 hospitals / 9000 stays; out-of-sample calibration-split AUC, and the AUC of the same
head with the 49 missingness/presence columns ablated):

| corpus | aps coverage | prevalence ratio absent : present | head AUC | ablated AUC | drop |
|---|---|---|---|---|---|
| clean | 0.862 | 1.11 | 0.597 | 0.613 | −0.016 |
| p = 0.10 | 0.853 | 1.87 | 0.608 | 0.600 | +0.008 |
| p = 0.20 | 0.845 | 2.66 | 0.631 | 0.595 | +0.035 |
| p = 0.30 | 0.835 | 3.86 | 0.671 | 0.589 | +0.082 |
| p = 0.75 | 0.803 | 14.51 | 0.835 | 0.587 | +0.248 |

Coverage — the only quantity the old protocol printed — moves by 0.06 across the whole
range and is indistinguishable from the released extract's 171177/200859 = 0.852. Three
gates at three sensitivities replace it, and all three are pre-registered:

1. **Outcome-stratified missingness, measured** (preflight and `meta`). `preflight` gains
   `outcome_stratified_missingness`: for `aps_present`, `apv_present` and every
   allowlisted APACHE column's missing indicator, the cohort outcome prevalence in the
   missing and non-missing strata and their ratio. Every `EICU_ATTRITION_STEPS` entry
   additionally records **`n_positive`** (hence the step's prevalence), so the ledger
   itself shows the `apache-aps-linked` prevalence collapse.
2. **Abort** (`build_raw`, primary arm). If either presence flag's absent:present
   prevalence ratio exceeds `EICU_MAX_OUTCOME_PREVALENCE_RATIO = 2.0` with both strata at
   least `EICU_MIN_OUTCOME_STRATUM = 100` stays, raise
   `reason=outcome-informative-missingness`. The message names both remedies rather than
   inviting a threshold edit: run the declared `apache-linked` arm, or drop the flags.
   **The abort is deliberately NARROWER than gate 1's measurement, and the difference must
   stay stated rather than discovered.** `_outcome_missingness(y_raw, aps_present,
   apv_present)` returns exactly TWO entries, so the abort ranges over the two presence
   flags; `preflight` measures the same contrast for 45 indicators (those two plus all 43
   `<col>__missing` siblings). The two halves of the channel are gated by different
   instruments on purpose: whole-row absence moves the presence flags and is caught here,
   at build time, before a matrix exists; CELL-level outcome-correlated missingness leaves
   the flags untouched by construction and is caught by gate 3's ablation leg, which is why
   that leg exists and why `tests/test_eicu_etl.py` plants a cell-level corpus
   (`mock_leak_subcap`) that this abort provably cannot see. A `[MEASURE]` warning naming a
   `__missing` sibling over the cap beside an EMPTY `reference_check.invalid_conditions` is
   therefore conformant output, not a gate that failed to fire — and the released extract
   produced exactly that (`apv_ejectfx__missing` 4.333, `apv_electivesurgery__missing`
   2.655, both presence flags 0.506, gate-3 ablation drop 0.0036 against its 0.05 cap).
   Widening the abort to all 45 indicators is a SPEC change and would need its own
   false-positive analysis: a `__missing` ratio is a per-column statistic over a stratum
   the cohort does not control, and 43 of them at a 2.0 cap is a different multiple-testing
   problem from 2.
3. **Runtime leak alarm** (`run_eicu`, criterion F-D, rewritten). F-D no longer depends on
   `alpha` or `coverage`. It fires on the head's own out-of-sample discrimination against
   `EICU_LEAK_AUC_CEILING = 0.90` (APACHE-IVa, a purpose-built day-1 score, reaches
   ~0.87 on this outcome; a 161-column logistic head that beats 0.90 from the same inputs
   is a leak before it is a result), and on the missingness-ablation delta against
   `EICU_LEAK_ABLATION_MAX_DROP = 0.05`. Both numbers are computed every replicate and
   written to `EICU_pooled.csv` and `EICU_diagnostics.json`, so the check exists on the
   real extract and not only inside pytest.

**The declared `apache-linked` arm** (`EICU_ARMS[1]`) is the escape that pays the cost
explicitly: restrict to stays carrying BOTH APACHE tables, so the presence flags are
constant and information-free. It is an immortal-time-selected cohort — that is the price,
it is stated, and its `n_sites` and prevalence are reported beside the primary arm's
wherever it appears. It is never the headline. (`apache-complete` remains the stricter
comparator-availability arm and additionally deletes the ~18 zero-coverage hospitals.)

**Prediction P4 is a LEAK SIGNATURE, not a confirmation.** P4 predicted `aps_present` /
`apv_present` in the top 3 of the abstention `gap_ranking`. On the leaked corpus that is
exactly what `EICU_diagnostics.json` returns (`aps_present` gap −1.21 at rank 1). P4 is
therefore reported jointly with gates 1–3 and is settled as CONFIRMED only when those pass;
otherwise it is reported as evidence FOR the leak.

**Site-informative missingness is MEASURED, never imputed away.** CertGate v2 scope-cut
covariate-shift mode; the dataset authors state that data completion varies by hospital.
`preflight` therefore emits `sentinel_site_dispersion` (per-site `-1` rate: mean, sd,
p10/p50/p90) and `apache_coverage_by_site` per table, plus the length-of-stay distribution
of APACHE-absent versus APACHE-present stays (`apache_absent_los`) — the measurement that
distinguishes the site channel from the outcome channel — and the protocol registers both
as stated threats to validity.

**Every allowlisted feature is screened against the outcome before certification.** The
denylist applies a "leak-suspect: timing relative to outcome unverified" standard to two
`apachePatientResult` columns, so it must apply it to the nine `apachePredVar`
treatment/intervention flags too (`activetx`, `thrombolytics`, `graftcount`,
`electivesurgery`, `ventday1`, `oobventday1`, `oobintubday1`, `ima`, `midur`) — `activetx`
most of all, since active-treatment-versus-comfort-measures is a decision made during the
stay and adjacent to death by definition. Resolving that from DDL comments is not
available on a dataset whose sentinel convention the DDL already gets wrong, so it is
resolved from the DATA, before any certificate: `eicu_etl.outcome_screen(x_raw, meta)`
returns, per feature, the outcome prevalence by stratum (binary) or top-vs-bottom decile
(continuous) and a univariate AUC, and `run_eicu` writes it to `EICU_diagnostics.json` and
flags every feature past `EICU_FEATURE_AUC_REVIEW = 0.75` for re-audit before the numbers
are reported. Columns whose timing cannot be cited carry that fact in
`EICU-PROTOCOL.md` §5.4a, not in silence.

**Imputation is fit on S_train rows ONLY** (`impute(x_raw, fit_idx=idx['train'])`).
Pooled-matrix means would let the target pool's covariate distribution into the training
features — a transductive leak no downstream gate catches. An all-NaN-within-train column
falls back to `EICU_IMPUTE_FALLBACK = 0.0`, counted.

**Split is BY SITE** (`SPLIT_FRACTIONS` imported, never re-literalled): hold out
`EICU_N_TARGET_SITES = 24`, then 40/20/40 on the remainder. At 208 hospitals that is
train 73 / aux 36 / **cal 75** against `MIN_CAL_CLUSTERS = 50`. `site_split` raises
`reason=too-few-sites` below `EICU_MIN_TOTAL_SITES` and `reason=too-few-cal-clusters` if
the calibration count falls short, and asserts PAIRWISE disjointness (a triple-intersection
assert is strictly weaker). `replicate` indexes an independent re-split from
`SeedSequence([SEED, EICU_SPLIT_NAMESPACE, replicate])`; `replicate=0` is the published
primary split.

**Target pools, two arms, both run.** (i) Per-hospital: one pool per held-out hospital,
`target_site_id` SUPPLIED with K == 1 — statistically the same exact Clopper–Pearson `q_t`
path `None` takes, plus full id validation, record-level disjointness against
train/aux/cal, and provenance binding. (ii) Pooled: all 24 hospitals,
`target_site_id` supplied with K = 24 >= `BBSE_MIN_TARGET_SITES`, so `q_t` takes the
cluster bootstrap. `target_site_id` is NEVER omitted: omitting it declares a single site
and silently substitutes an interval that under-covers a multi-hospital pool.

**Aggregate-only outputs.** `run_eicu.assert_aggregate_only` refuses any payload carrying
`EICU_FORBIDDEN_OUT_KEYS` or any array longer than `EICU_MAX_OUTPUT_LEN = 512`, and every
write goes through it. The data directory is gitignored; no record-level artifact may
reach `experiments/out/` (PhysioNet Credentialed Health Data License 1.5.0 + DUA 1.5.0
restrict derived record-level artifacts). `run_eicu` writes its own `EICU-SUMMARY.md`
with sections `## EICU-<NAME>` and NEVER writes `summary.md` — `_existing_summary_blocks`'
regex is `^## (E\d)`, a single digit, so an eICU section there would be silently clobbered.
`EICU_SUMMARY_SECTIONS` is the frozen 6-tuple `("EICU-PREFLIGHT", "EICU-PREDICTIONS",
"EICU-POOLED", "EICU-PERSITE", "EICU-COMPARATOR", "EICU-RELIABILITY")` and `_write_summary`
emits ONLY the names in it (`else: continue`), so a block added to `_certification_blocks`
without the tuple edit is silently dropped with no error. The panel section is POST-HOC and is
appended LAST — never inserted — so every `EICU-SUMMARY.md` written before 2026-08-01,
including those in `experiments/out/` and `experiments/out-sens/`, still parses and preserves.

**PIN AMENDMENT (2026-08-20, revision-2), same house rule.** `EICU_SUMMARY_SECTIONS` gains a
seventh entry, `"EICU-SUBGROUPS"`, APPENDED LAST for the post-hoc subgroup descriptives below;
ordering again SPEC (this paragraph) → `experiments/run_eicu.py` → `tests/test_constants.py`.
Every artifact written under the 6-tuple still parses and preserves.

**POST-HOC subgroup descriptives (revision-2 item 3b; panel item S2-36).** Per replicate, on
the POOLED target arm at the deployed operative tau, `run_eicu` computes coverage and
answered/declined error and observed-positive rates for ONE MARGINAL subgroup dimension at a
time — `EICU_SUBGROUP_DIMS = ("age_band", "gender", "ethnicity", "hospitaladmitsource",
"unittype")` with `EICU_SUBGROUP_AGE_BANDS = ((18, 45), (45, 65), (65, 75), (75, 200))` — never
crossed, never per-hospital x subgroup. Masks come from the target cohort's own allowlisted
feature columns (one-hot equality; age banded only on rows whose `age__missing` sibling is 0),
so NO ETL or allowlist change exists. Cells whose scope count falls below the REUSED frozen
floor `eicu_etl.EICU_MIN_OUTCOME_STRATUM` (= 100; A5/A6 discipline: no new constant) emit
`None` rates with a suppression status — never `0.0` — and the summary counts
`n_cells_suppressed` so suppression is arithmetically visible; suppression on the answered
scope at ~9% prevalence is EXPECTED and is itself the equity disclosure. Everything descends
from data seen after the freeze: the block is labeled by `EICU_SUBGROUP_LABEL`, carried in TWO
enumerated places ((1) a leading `post_hoc` column on every `EICU_subgroups.csv` row, (2) the
`post_hoc` field of the `EICU-SUBGROUPS` summary block), certifies nothing, and settles none of
P1–P7 / F-A–F-E. The dims/bands/label are pinned by an APPENDED post-hoc constants test that
carries no pre-registration claim (the reliability-panel precedent).

**PIN AMENDMENT (2026-08-21, venue-fit pass), same house rule.** `EICU_SUMMARY_SECTIONS` gains an
eighth entry, `"EICU-FAITHFULNESS"`, APPENDED LAST for the post-hoc attribution value-function
contrast below; ordering again SPEC (this paragraph) → `experiments/run_eicu.py` →
`tests/test_constants.py`. Every artifact written under the 7-tuple still parses and preserves.

**POST-HOC attribution value-function contrast (2026-08-21; decision-letter item 9 /
revision-plan S1-12 "faithfulness").** The deployed attributions are the INTERVENTIONAL Shapley
values of the linear logit with the S_train-mean baseline (`explain.py`, audit V20), and that
section already records that the CONDITIONAL values differ under correlated features. ICU
features are correlated, so `run_eicu` measures the size of the dependence instead of asserting
it away. Per replicate, on the POOLED target arm at the deployed operative tau: take the
`EICU_FAITHFULNESS_TOP_K = 10` features with the largest interventional answered-minus-declined
|gap| — the SAME selection rule and depth as the `abstention_gap_ranking` the runner already
emits, so the sub-game is exactly the driver set a reader sees (a sub-game on those k
features; the other features enter every coalition value as their fixed interventional
contribution and cancel in every marginal), estimate their standardized covariance on S_TRAIN
ONLY (the same split the baseline mean comes from; never the target
pool), and compute the conditional Shapley values under the Gaussian conditional value function
(Aas, Jullum & Løland 2021) EXACTLY by enumerating all 2^k coalitions —
`explain.gaussian_conditional_shapley_matrix(coef_k, cov_k)` returns the k x k matrix B with
`phi_cond = z_k @ B.T`, columns summing to `coef_k` (efficiency, `sum_j phi_j = w.z`) and `B == diag(coef_k)` when the
covariance is the identity (the two value functions coincide under independence; both pinned
by test). The block emits, per selected feature, mean |phi| on the answered and declined sets
and the answered-minus-declined gap under BOTH value functions, the rank of each feature as an
abstention driver under each, and three scalars: the Spearman correlation of the two gap
orderings, the top driver under each, and the largest off-diagonal |correlation| among the k
features with the pair that attains it and the full k x k training correlation matrix (the premise,
measured; 100 aggregate numbers). The interventional half is recomputed independently and
cross-checked feature by feature against the `abstention_gap_ranking` already in
`EICU_diagnostics.json` (`max_abs_diff_vs_abstention_ranking`, rounding only; `n_cross_checked`
must equal k). Design log: the first cut (2026-08-21, same day, before any number was quoted)
selected the k largest-|coefficient| features; on the real extract that set was dominated by
missingness indicators with near-zero gaps and overlapped the emitted driver ranking on ONE
feature, so the cross-check covered n = 1 and the block was not measuring the reading it
exists to test. The selection was changed to the driver set and the run repeated; the top
driver (GCS motor) was the same under both value functions under either selection. Binary and `__missing` indicator
features inside the top-k are covered by the Gaussian APPROXIMATION the cited method makes,
and the block says so in its label. Everything descends from data seen after the freeze: the
block is labeled by `EICU_FAITHFULNESS_LABEL`, carried in TWO enumerated places ((1) a leading
`post_hoc` column on every `EICU_faithfulness.csv` row, (2) the `post_hoc` field of the
`EICU-FAITHFULNESS` summary block), certifies nothing, settles none of P1–P7 / F-A–F-E, and
consumes no `_rng` draw — every certified quantity is byte-identical with and without it. `k`
and the label are pinned by an APPENDED post-hoc constants test that carries no
pre-registration claim (the subgroups precedent).

CLARIFICATION (2026-10-29, append-only; audit explain-2): the Gaussian conditional value
function is exact only if the k drivers are jointly Gaussian. On eICU no driver is: the
binary indicators, the ordinal GCS scores with most stays at the ceiling, and the
arterial-gas values, mean-imputed (a point mass at z = 0) on most stays. The APPROXIMATION
named in `EICU_FAITHFULNESS_LABEL` therefore covers the whole sub-game, not only the binary
and `__missing` indicators, and the contrast shows robustness to a Gaussian-conditional value
function, not to the exact conditional one. The label string is frozen into the released
`out-faithfulness/` and `out-rev2/` CSVs and is unchanged.

**PIN AMENDMENT (2026-09-04, fix pass), same house rule.** `EICU_SUBGROUP_DIMS` gains a sixth
entry, `"aps_present"`, APPENDED LAST — `("age_band", "gender", "ethnicity",
"hospitaladmitsource", "unittype", "aps_present")` — so the post-hoc subgroup descriptives
above also stratify the pooled target arm by whether a day-1 apacheApsVar row exists (levels
`present` / `absent`); ordering again SPEC (this paragraph) → `experiments/run_eicu.py` →
`tests/test_constants.py`. The mask is the target cohort's own allowlisted `aps_present`
presence column (0/1, finite by construction), so NO ETL or allowlist change exists, the
frozen floor and the null-not-zero suppression rule apply unchanged, and the dimension is
marginal like the other five (never crossed, never per-hospital x subgroup). The `absent`
level is glossed in the block as APACHE-ineligible admission types together with stays that
ended before the day-1 window closed and hospitals that did not file APACHE rows — the three
reasons a row can be missing — not as "early discharge". Every artifact written under the
5-tuple still parses: the new rows are APPENDED after the `unittype` rows of each replicate,
so a projection of `EICU_subgroups.csv` onto the five old dimensions is byte-identical to the
frozen `experiments/out-subgroups/` file (gate 2 of the fix pass, `experiments/gate2_diff.py`).
The same pass adds only APPENDED columns and keys elsewhere on the eICU path — `EICU_comparator.csv`
(head and APACHE-IVa AUC/Brier on the whole pool and the answered set), `EICU_per_site.csv`
(`share_75plus`; no longer released, see "Public-release rule"), `EICU_diagnostics.json` (`los_under_24h`, `top_driver_coef_rank`), the
EICU-POOLED / EICU-PERSITE / EICU-COMPARATOR blocks, and the preflight `apache_absent_los`
block (`n_lt_24h` / `frac_lt_24h` and a nested `los_window` sub-block for the whole cohort and
its deaths) — none of which consumes an `_rng` draw or enters any certified quantity; the
projected diff onto the frozen columns and keys is the proof. `--out` became REQUIRED on the
`run_eicu` CLI in the same pass, so no invocation can land in `experiments/out/` by default.

**PIN AMENDMENT (2026-10-29, math-exactness pass), same house rule.** A mathematical audit of
the whole repository found precision defects, verified one by one; none invalidates a
certificate. The pins and contracts below change; ordering again SPEC (this paragraph and the
sections it names) → code → tests. Every change is POST-HOC — after submission and after the
real extract was read — and none is in the archived release (10.5281/zenodo.22148739). No file
under `experiments/out*/` is edited or regenerated: corrections to released artifacts are dated
errata in `CODE-AUDIT.md` (and, for the pre-registration, dated erratum blockquotes in
`EICU-PROTOCOL.md`, never edits of registered text), and corrected numbers live only in the new
sidecar directories named under "Companions: the 2026-10-29 post-hoc sidecars".

* **New constant and decline (`shift.py`; audit NUM-1).** `BBSE_MIN_AUX_SITES = 10`,
  module-local to `certgate/shift.py`, NOT in `constants.py`;
  `tests/test_constants.py::test_bbse_min_aux_sites` pins it at 10, equal to `BBSE_MIN_TARGET_SITES`, and absent from
  `constants.py`. `fit_bbse` declines `"bbse-aux-clustering"` when fewer than 10 S_aux sites
  carry a positive record or fewer than 10 carry a negative one (per class; the S_aux paragraph
  of the `shift.py` section). The decline order is now bbse-empty-target →
  bbse-target-clustering → bbse-aux-clustering → bbse-degenerate-bootstrap →
  bbse-ill-conditioned → bbse-misspecified. The check draws no random number, can only
  withdraw a label-shift certificate, and leaves the 17-key diagnostics set unchanged.
* **BBSE guarantee text (`report._statement`; audits BBSE-2, BBSE-3).** The box clause now ends
  "the q_target interval is finite-sample Clopper-Pearson for single-site pools and an
  asymptotic percentile cluster bootstrap for multi-site pools." and every BBSE row closes with
  "Under label shift the odds ratio rho takes its source odds from pi_source, the record-pooled
  source prevalence, while the estimand weights sites by influence, so the reweighted risk is
  at the target class prevalence exactly where the record-pooled and influence-weighted source
  prevalences coincide, and otherwise at the prevalence whose odds are rho times those of the
  influence-weighted source prevalence." `tests/test_report.py`'s `_FROZEN_BOTH_010` and
  `_FROZEN_BBSE_010` carry the exact new strings; `_FROZEN_BASELINE_010` is unchanged. Every
  released certificate carries only the baseline statement, so no released text moves.
* **`explain.composition` (audit BBSE-1).** Signature `composition(head, target_x,
  answered_mask, rho_point=None, oracle_y=None, *, pi_source=None, pi_train=None)`; the
  BBSE-implied view multiplies the head's odds by `rho_point * odds(clip(pi_source, PI_CLIP,
  1 - PI_CLIP)) / odds(pi_train)`, raising `(reason=missing-prior)` without both priors and
  `(reason=bad-prior)` for pi_train outside (0, 1); `bbse_true_class` gains `odds_multiplier`,
  `pi_source` and `pi_train`. `build_report` gains `pi_train=None`, `run_certgate` passes
  `float(np.mean(train.y))`, and the Module DAG gains the edge explain → constants. A re-run of
  E6 or of the eICU runner therefore moves `diagnostic.composition.bbse_true_class` (an
  intended, declared delta; the certified path does not move); the corrected E6 values are in
  `experiments/out-e6-composition/`, the eICU ones in `experiments/out-eicu-composition/`.
* **Report diagnostics (audits CORE-5, CORE-8, CORE-9).** The estimated tier is named for what
  it is, the record-pooled answered-set risk on S_cal, not R_M, and `render_text` prints
  "[estimated] record-pooled answered-set risk on S_cal (<weighting>-weighted)" (console only).
  `rm_vs_unweighted.unweighted_risk` now carries the same deploy-mode weights as `r_m`
  (bit-identical under baseline deployment, where w = 1). Key names are unchanged everywhere.
* **`reliability.calibration_pair` (audit reliability-11).** `separable` and `single-class`
  resample refits truncate (`truncated-resamples`) like `coef-out-of-range`: the one recorded
  code divergence from the srp sandbox, which is not edited. `PANEL_DICT_SHA256` is unchanged
  and no released panel block had a top-up, so no released panel moves.
* **`model._sigmoid` (audit NUM-13).** `np.errstate(over="ignore", under="ignore",
  invalid="ignore")` around the unchanged expression; output verified bit-identical.
* **Deployed-tau rule for rescoring and dashboards (audits explain-5, explain-13, EICU-11).**
  Every re-scoring of a certified threshold uses the deployed float64 `TAU_GRID` double, never
  a display-rounded tau: `run_eicu._eval_rung` carries `tau_raw` (deployed) beside `tau`
  (6 dp, tables only), and `_rm_on_pool`, `_per_site_exceed_frac` and the abstention ranking
  re-score at `tau_raw`; `rescore_e9a` snaps the 2-dp CSV tau back to the grid double; the mock
  dashboard passes the deployed double as `tau_star` (its certificate keeps `tau` rounded for
  display plus `tau_idx`; the page's `TAU_TXT` is display-only and every comparison uses
  `TAU`). The dashboard histogram and threshold explorer are computed by `build_dashboard`
  from the deployed float64 mask (`hist`, and `explore_answered` = the count of
  `score >= k/100` for k = 55..99), replacing the 4-dp `all_scores` payload; the abstention
  profile takes `gap_ranking` from the library. The dashboard certificate dict renames `mode`
  to `deploy_mode` and gains `tagged_assumption` and `joint_confidence_over_ladder`
  (`1 - len(ALPHA_LADDER)*DELTA` = 0.9). `run_eicu._failure_criteria` compares exact values
  (display values are rounded only for display) and adds the non-CSV pooled-row flags
  `rm_fd_alarm`, `leak_auc_alarm`, `leak_ablation_alarm`; the `EICU_pooled.csv` schema is
  unchanged. `fig_eicu_abstention_drivers.load_rankings` keeps one ranking per replicate, at
  its strictest alpha.
* **Settlement fixes (`settle_predictions.py`; audit EICU-12, EICU-3).** P6 is scored on the
  mean coverage at each re-split's operative rung; P3's falsification rule (BBSE covering
  without baseline, or `bbse:certified-not-covering`) is checked on all 25 pools of every
  re-split at both rungs, counted once per pool; P4 counts one ranking per re-split against
  the registered absence set (the `aps_`/`apv_` `__missing` siblings,
  `derive_fixpass_numbers.is_apache_absence`), with a tightened emitted clause label; P2
  tolerates an uncertified re-split and stays on alpha = 0.10. An in-memory settlement
  differs from the released `out-settled/` only in `_run` and the P4 clause label; no released
  verdict or number changes, and `out-settled/` is not re-emitted.
* **Derivation fixes.** `derive_fixpass_numbers` reads the appended `EICU_comparator.csv`
  columns (not `EICU_pooled.csv`), rounds once at output, carries seven pins (not six), writes
  `out-derived-r2/` by default and lists `out-derived/` as frozen.
  `panel_confusion_tables._agg` takes min/median/max of exact count ratios, rounded once.
  `probe_bbse_coverage` classifies clip-bound fits from the box corner (`pi_t > 1 - PI_CLIP`),
  so a re-run would emit the `clip_bound_rule` key and a `rho_hi_clip_bound` CSV column
  (`out-bbse-probe/` is untouched; the script refuses its released directory). `panel_s2_tables`'
  stdout JSON gains `share_sites_above_M_exact`. The eICU ETL and mock `too-few-sites`
  messages now describe a sufficient floor; reason tags are unchanged.
* **Documentation-only contract corrections** recorded in place, each dated 2026-10-29: the
  M-sweep reading and Table S1 basis (top of SPEC); the `FNR_M` definition and its sign-identity
  pin; the FNR Budgets paragraph (0.4 is not a null-true control); E8 ARM C (temperature moves
  the operating point, not validity); E1's conformance metric (conditional on certification,
  scored on a finite-pool plug-in); the E2/E5 seed-stream aliasing at trailing zeros; the E5
  counterfactual control (its gap is 1 - 1/d by construction); the mock-corpus floor arithmetic
  (atom units, 213 hospitals, Bayes-optimal AUC 0.748); the eICU faithfulness CLARIFICATION.
* **New tests** (the self-describing suite counts are re-derived by the release gate, not
  here). `test_constants.py`: `test_bbse_min_aux_sites`, `test_report_bootstrap_resamples_pinned`.
  `test_shift.py`: `test_few_aux_sites_decline_bbse_aux_clustering`,
  `test_degenerate_ten_site_pool` (replaces `test_degenerate_three_site_pool`),
  `test_multi_site_q_interval_targets_the_site_population`,
  `test_rho_truth_is_the_declared_sites_own`, `test_rho_box_interval_clip_semantics`,
  `test_clip_bound_endpoint_can_certify`, `test_bbse_reweighted_class_mix_is_influence_weighted`,
  `test_gap_gate_is_worst_case_not_point`, `test_q_interval_partial_overlap_misspecified`.
  `test_certify.py`: `test_margin_floor_is_a_first_order_lower_bound`,
  `test_neutral_atom_moves_bets_both_ways`, `test_certification_rng_matches_documented_construction`,
  `test_wsr_variance_is_predictable_plugin`,
  `test_temperature_rescaling_keeps_labels_but_moves_grid_answered_sets`,
  `test_weight_cap_divides_atom_margin`, `test_walk_order_key_is_atom_margin`.
  `test_harness.py`: `test_exceedance_reference_small_n_lattice`,
  `test_exceedance_reference_is_a_homogeneous_yardstick`. `test_report.py`:
  `test_capped_influence_share_is_record_mass_beyond_cap`,
  `test_deploys_max_of_mode_choices_not_union_max`. `test_report_estimated.py`:
  `test_estimated_point_is_record_pooled_not_rm`,
  `test_rm_gap_isolates_the_influence_cap_under_bbse_weights`. `test_pipeline.py`:
  `test_one_site_aux_declines_bbse_not_the_run`,
  `test_feasibility_margin_is_the_record_pooled_proxy`. `test_explain.py`:
  `test_composition_bbse_divides_out_the_train_prior`,
  `test_composition_bbse_view_requires_both_priors`,
  `test_single_feature_ranking_is_abs_coef_order_and_off_top_equal_budget_never_flips`,
  `test_cohort_gap_factorises_as_abs_standardized_coef`,
  `test_counterfactual_formulas_use_standardized_coef_under_nonunit_sd`,
  `test_declined_flag_is_the_logit_test_at_the_float64_bar`,
  `test_value_and_missing_sibling_are_uncorrelated_on_s_train`,
  `test_sigmoid_is_silent_and_exact_at_extreme_logits`,
  `test_dashboard_histogram_and_explorer_follow_the_deployed_rule`.
  `test_reliability_panel.py`: `test_separable_and_single_class_refits_truncate_rather_than_top_up`,
  `test_separation_precheck_names_the_defect_the_loop_cannot`,
  `test_ece_plugin_bias_sign_depends_on_site_size_gap_covariance`,
  `test_clipped_logit_saturation_value`, `test_irls_weight_floor_emits_no_status`,
  `test_brier_difference_can_equal_endpoint_difference`, `test_skill_contrast_mixing_identity`,
  `test_dashboard_profile_ranks_by_abs_gap`. `test_e9b_positives.py`:
  `test_shipped_fnr_atom_sign_identity`,
  `test_b04_certificates_hold_against_closed_form_estimand`,
  `test_fnr_estimands_coincide_on_generator`. `test_experiments.py`:
  `test_rm_exceed_rate_is_conditional_on_certified_draws`,
  `test_rm_population_value_is_m_invariant_on_generator`, `test_cap_share_closed_form`,
  `test_table_s4_rows_count_bbse_deploying_draws`,
  `test_seed_streams_alias_at_trailing_zero`. `test_comparators.py`:
  `test_t_and_bootstrap_pinned_and_every_ucb_above_the_mean`. `test_eicu_run.py`:
  `test_pooled_rescoring_uses_the_raw_deployed_tau`,
  `test_failure_criteria_thresholds_strictness_and_operative_row`,
  `test_dashboard_skips_cross_check_off_replicate0_or_off_primary`,
  `test_dashboard_answered_risk_names_bbse_weighting`,
  `test_abstention_figure_reads_one_ranking_per_replicate`. `test_eicu_mock.py`:
  `test_mock_page_deploys_the_unrounded_certified_tau`,
  `test_mock_page_banner_carries_selected_claim_joint_level`,
  `test_committed_mock_dashboard_certificate_states_joint_level`. `test_eicu_etl.py`:
  `test_imputed_rows_standardize_to_zero`, and
  `test_site_split_refuses_below_the_sufficient_site_floor` (renamed from
  `test_site_split_refuses_a_population_it_cannot_calibrate`). `test_sidecars.py`: the
  derivation, settlement and probe pins — `test_derive_reads_rev2_comparator_columns`,
  `test_rev2_sections_refuses_comparator_without_appended_columns`,
  `test_derive_rounds_only_outputs`, `test_derive_sens_decline_reasons_are_counts`,
  `test_e1_note_says_table_s4_replays_every_draw`,
  `test_confusion_table_summary_rounds_exact_ratios_once`,
  `test_table_s8_means_round_once_from_released_counts`,
  `test_settle_p3_rule_reads_per_site_pools_and_both_rungs`,
  `test_p4_matcher_is_the_registered_set`, `test_p4_counts_one_ranking_per_replicate`,
  `test_settle_p6_scores_the_registered_mean`,
  `test_settle_p2_tolerates_an_uncertified_resplit`,
  `test_p2_registered_basis_vs_settling_statistic`,
  `test_e9a_rescore_is_a_proxy_for_the_latent_prevalence_estimand`,
  `test_probe_release_level_reads_from_rho_coverage`,
  `test_probe_joint_miss_is_sum_of_parameter_misses`,
  `test_probe_clip_bound_reads_the_box_not_a_rho_hi_threshold`,
  `test_e5_modal_share_chance_reference`, `test_e5_chance_reference_in_paper_text`, and the
  write guards `test_runner_refuses_its_released_directory` and
  `test_every_sidecar_guard_refuses_every_other_output_dir` (every experiments/out*/ directory is
  frozen to every script but its own). Tests extended in place, names kept:
  `test_wsr_boundary_type_I_at_n80` (exact crossing-step pins),
  `test_bootstrap_shortfall_declines_not_reduced_quantile` (ten-site fixture, floor lowered),
  `test_counterfactual_flips_at_float_hostile_thresholds` (hostile set computed from
  `TAU_GRID`), `test_q_interval_propagation_regression`, `test_mcap_supplies_ville_boundedness`,
  `test_atom_range_and_empty_site_neutral`, `test_composition_three_tagged_objects` and
  `test_composition_three_way_whenever_bbse_fit_holds`. New files
  `tests/test_sidecar_e6_composition.py`, `test_sidecar_e8a.py`, `test_sidecar_e9_exact.py`,
  `test_sidecar_eicu_composition.py` pin the sidecars' self-checks, frozen-directory refusals
  and released counts.

**PIN AMENDMENT (2026-08-01), recorded because the house rule forbids silent edits to a pinned
literal.** `EICU_SUMMARY_SECTIONS` was a 5-tuple until this date; the reliability-panel work
APPENDED `"EICU-RELIABILITY"` as a sixth entry. This is the one pre-existing pinned value the
panel work changes and the ordering was SPEC (this paragraph) → `experiments/run_eicu.py` →
`tests/test_constants.py`. It is an APPEND, never an insert or a re-order, so every artifact
written under the 5-tuple still parses and round-trips; no other pinned literal was touched, and
the eighteen panel constants (nineteen names counting `PANEL_SEED`) live in
`certgate/reliability.py`, deliberately OUTSIDE the `constants.py` frozen block, which is the
a-priori pre-extract surface. This amendment is an
ENGINEERING pin, not a protocol amendment: `EICU-PROTOCOL.md` §§2–13 are untouched and its
amendment log (A1–A6) correctly does not mention it.

The panel arm is DESCRIPTIVE: it runs on the pooled target arm only, alters no certified
quantity, and settles none of the frozen predictions P1–P7 or failure criteria F-A–F-E.
`reliability.POST_HOC_LABEL` is carried by FIVE artifacts, enumerated rather than claimed in
general, because a label is a hand-appended string and nothing inherits it: (1) the run
`warnings`, hence `EICU_diagnostics.json` and the EICU-POOLED block; (2) the top-level `post_hoc`
key of `EICU_reliability_panel.json`; (3) the `post_hoc` field of the `EICU-RELIABILITY` summary
block; (4) the `suptitle` of `EICU_reliability_panel.png` — a real-extract figure carries it on
its FACE; and (5) a LEADING `post_hoc` column on every row of `EICU_reliability.csv`. (5) exists
because a CSV of real-extract per-bin observed rates is the artifact most easily detached from
its directory, and a per-row column is the only carrier that survives that detachment; the cost
is one repeated ASCII string per row and it is worth paying.

**The `EICU-RELIABILITY` block carries its disclosures WITH its numbers.** `EICU-SUMMARY.md` is
the human-facing artifact and the panel's own `notes` travel only inside
`EICU_reliability_panel.json`, one copy per payload, so a summary reader would otherwise see the
numbers without the estimand text that governs them. The block therefore emits, beside the
distributions:

* `notes` — `list(reliability.NOTES)` verbatim. Mandatory, and `notes[1]` in particular: every
  interval is a MARGINAL percentile interval with no joint-coverage claim, so two endpoints are
  never differenced. The block prints `brier_reference`, `brier_primary_matched` and
  `brier_difference` side by side, which is exactly the arrangement `notes[1]` and `notes[4]`
  exist to govern.
* `replicate_spread_note` — the `_summary_stats` spreads (sd / p10 / p50 / p90) across replicates
  are SPLIT-TO-SPLIT variation on ONE hospital population and ONE extract, NOT sampling
  uncertainty. The replicates are re-splits, not independent draws — the same non-independence
  `_failure_criteria` already states for F-A — and the cluster-bootstrap `ci` fields are the only
  intervals in the block with a coverage claim.
* `brier_reference_ci_replicate0` — the WHOLE three-name interval dict from the shared reference
  stream (`brier_reference`, `brier_primary_matched`, `brier_difference`). The key is named for
  what it holds. It must NOT be named `brier_difference_ci_...`: that name invites a reader to
  read the first nested interval as the paired-difference interval, which is the confusion
  `notes[4]` and `brier_difference_note` exist to prevent. The paired interval is the
  `brier_difference` member inside it.
eICU CSVs are written ASCII-STRICT (deliberate deviation from `run_synthetic._write_csv`'s
locale default): every eICU cell is ASCII by construction, so a non-ASCII cell is an
upstream protocol violation and a crash is correct where a mojibake cell is not.

**Preflight is mandatory and non-certifying.** `python -m experiments.run_eicu --data DIR
--preflight` validates row counts against `EICU_REFERENCE_ROW_COUNTS` / 208 sites /
139,367 patients (`expect_reference=True` turns a mismatch into
`reason=reference-row-count-mismatch`), profiles every sentinel channel, measures the
attrition ledger and the per-site missingness dispersion, tabulates the categorical
level sets against the frozen tuples, and WRITES THE A-PRIORI PREDICTIONS — before any
certificate exists. It builds no features and certifies nothing.

**The reference-identity quantities are counted at S0, over EVERY `patient` row, before
any predicate.** `EICU_REFERENCE_PATIENTS = 139367` / `EICU_REFERENCE_SITES = 208` /
`EICU_REFERENCE_UNIT_STAYS = 200859` are the dataset's WHOLE-TABLE headline counts, so
comparing them against post-filter counts makes `preflight(expect_reference=True)` — the
mandatory first command on arrival day — abort on the genuine, correct extract (1,751
stays carry a blank outcome and 618 more fail the adult step; a patient whose every stay is
dropped leaves the count, so the post-filter patient count lands low — 1.14% on the released
extract, 137,773 of 139,367, against a worst case of (1,751 + 618)/139,367 = 1.70%). On abort NOTHING is written: no
`EICU_preflight.json`, no ledger, no histograms; and the natural workaround
`--no-reference-check` disables the entire T-6 wrong-download guard. `preflight` therefore
reports `n_uniquepid` / `n_hospitals` / `n_rows` as RAW S0 counts and the post-filter
counts under the distinct keys `n_uniquepid_cohort` / `n_hospitals_cohort` — dataset
identity and cohort diagnostic are different quantities and are named differently.

**Preflight never aborts on a condition it exists to PROFILE.** A single unexpected
`hospitaldischargestatus` token used to raise `unknown-outcome-level` from inside the row
loop, discarding the value counts already accumulated — so the step whose job is to
tabulate value sets against the frozen expectations produced no profile at all, and the
operator learned the token but not its count, its site distribution, or anything else in
the file. `_select_cohort` takes `strict_outcome` (default `True`); `preflight` passes
`False`, collects unknown levels into a bounded counter, counts those stays as an
`outcome-unknown-level` drop, and emits them in `patient.hospitaldischargestatus`, a
`[MEASURE]` warning and an `invalid_conditions` entry naming the raise `build_raw` WILL
make. `build_raw`'s raise is unchanged. Error messages name the function that actually
raised, never a hard-coded `build_raw`.

**`header_case_as_read` is a DECIDABLE verdict.** The old rule ("camel iff every name
carries an uppercase character") called a fully camelCase header `mixed` on four of five
tables, because single-token names (`age`, `gender`, `ph`, `urine`, `region`) cannot
express case — and `mixed` reads as "some columns were re-cased and some were not", a
materially different and misleading diagnosis in the exact direction T-6 exists to detect.
The verdict is now: `lower` iff no name carries an uppercase character (the released
extract); `camel` iff at least one does and every name is alphanumeric (a case-varied
rendering of the same names); `mixed` iff at least one name carries an uppercase character
AND at least one carries a separator (`_`), i.e. a re-export from a different tool. The
raw header and `n_names_with_uppercase` are reported beside the verdict so the operator
sees the evidence, and `tests/test_eicu_etl.py` pins the expected value PER TABLE for
both mock header modes rather than accepting any of the three.

**Tests** (`tests/test_eicu_mock.py` / `tests/test_eicu_etl.py` / `tests/test_eicu_run.py`
over the shared `tests/_eicu_helpers.py`, mirroring `test_fixture_integration.py`).
The single `tests/test_eicu_path.py` was split into those three files on 2026-08-25, every
test relocated verbatim. The suite is: an
always-on small arm (180 mock hospitals / 9000 stays) asserting an HONEST outcome — a
certificate that is not grossly violated on the oracle target pool (one-sided 95% Wilson
LCB of the answered error <= its own alpha; a gross-violation screen, not a validity check:
the certificate bounds R_M over the site population at 1 - delta), or a decline —
never asserting that certification happens; plus a full-scale arm (208 hospitals /
200,859 stays) gated behind `CERTGATE_EICU=1`. The split arithmetic leaves 63
RECORD-CARRYING calibration clusters (`EICU_MOCK_MIN_STAYS_PER_SITE = 12` guarantees no
empty calibration site), so the `MIN_CAL_CLUSTERS = 50` gate is deterministically
satisfied and the walk is reached rather than gated. **The mock corpus does not certify AT
THE FROZEN CORPUS SIZES — a measured outcome on the frozen seeds that the floor comparison
below anticipates but does not force — and the scope of that claim is the frozen sizes, not
"any corpus size".** At the frozen `EICU_MOCK_SIGNAL_B = 0.85` the outcome's population
Bayes-optimal AUC (the true risk a + B*z + u_site) is 0.748 and a score recovering z exactly
reaches 0.715 (`Phi(B/sqrt(2)) = 0.73` is only the rare-event binormal approximation); the
fitted head reaches 0.60 out of sample at the small arm and 0.69 at the full arm. An ORACLE
ranking by true risk has record-unit margin `max_tau cov*(alpha - risk)` = 0.0354 at
alpha = 0.10, which in the atom units of `certify.margin_floor` (times the calibration
hospitals' mean `min(n_c,100)/100`, 0.394 and 0.945 on replicate 0) is about 0.0140 and
0.0335, against `certify.margin_floor(n_carrying, DELTA, 0.10)` = 0.0428 at the small arm's
63 calibration clusters and 0.0359 at the 75 a 208-hospital split yields; and
`run_certgate` declines (measured: head margins 0.0064 and 0.0238) every rung at
`EICU_MOCK_SMALL_SITES = 180` and at `EICU_MOCK_FULL_SITES = 208`, so the default suite
exercises the DECLINE branch. Below the floor a valid test may still certify, but never with
certainty: at atom-unit margin m any valid level-delta test certifies with probability at most
delta*(1 + m/(1-alpha))^n (`margin_floor` is the first-order term of the certainty
threshold, not an impossibility bound). **`margin_floor` scales as 1/n_carrying, so the
comparison does NOT generalise:** where the floor falls below the oracle's atom-unit margin
depends on stays per hospital as well as on the hospital count — `n_carrying = 77` (first
reached at 213 hospitals under `site_split`; 214 gives 76, every total from 215 up at least
77) only if every calibration site carries at least 100 stays, about 134 at 900 hospitals /
90,000 stays — and a 900-hospital, 90,000-stay mock certifies alpha = 0.10 with the
pre-registered constant untouched, while a 1,500-hospital, 30,000-stay mock still declines
(its fitted head, not its oracle, falls short). Any text telling an
operator to "expect a decline" must name the corpus size it means; an operator who runs a
larger mock, sees a certificate, and concludes the pipeline is broken has been misled by
the documentation, not by the code. The certified branch is therefore reached in the
suite by an off-default large-site arm (`CERTGATE_EICU_LARGE=1`) rather than left
unexercised. Two panel-side consequences follow and are tested directly rather than by
running the driver: `_reliability_figure` is UNREACHABLE from the always-on arm (which runs
`quick=True`, and every figure is skipped under `--quick`), so it gets its own unit test over
two constructed payloads — one ordinary, one all-declined with `reference: None` — asserting the
PNG is written. On an EMPTY payload list `_reliability_figure` writes nothing — and (amended
2026-08-10) it must also DELETE a pre-existing `EICU_reliability_panel.png` at that path first:
re-running into the same `--out` after every panel was skipped under RP-8 previously left the
PREVIOUS run's curves on disk beside an `EICU-SUMMARY.md` reporting `n_panels: 0`, a stale
figure masquerading as current output. The comparator range map is tested on a planted corpus carrying a
`predictedhospitalmortality` of `1.4`, asserting the cell becomes NaN, the count lands in
`meta["comparator_out_of_range"]`, a `[MEASURE]` warning names it, and — the point of the
map — that the same cell is absent from `complete` and therefore from both the comparator
scoring and the panel's `p_ref`. Raising `EICU_MOCK_SIGNAL_B` toward `synth_fixture.SIGNAL_B = 2.0` is one
further option, not the only one; either is a SPEC + `test_constants` decision, not one
the generator may make on its own. The mock (`experiments/eicu_mock.py`)
uses REAL eICU column names and DDL column order and plants every documented wart (dual
`-1`/`''` sentinels, `'> 89'`, negative admit offsets with the earliest stay highest,
multi-row `apachePatientResult` across `'IV'`/`'IVa'`, site-correlated APACHE coverage
including zero-coverage hospitals, heavy-tailed hospital sizes, duplicate stay ids,
cross-hospital `uniquepid`, BOM, embedded newlines, mixed `fio2`/temperature units, mixed
`teachingstatus` renderings). It is byte-deterministic: `gzip.GzipFile(filename="",
mtime=0, fileobj=...)` + `io.TextIOWrapper(newline="")`, per-`(table, stay)` RNG streams
and per-table id counters, so a `--tables` subset is a byte-identical projection.

## Audit-lesson conformance (verifier checklist)

F01→BBSE-asymptotic disclosure in guarantee text (per V13: four-parameter box named; the
"single non-finite-sample step" phrasing is RETIRED) · F02→concept-shift out-of-scope wording ·
F03→assert_site_disjoint at entry (extended to the target split by V9) ·
F05/F35/F37→strict bool labels + coerce_labels ·
F06→relative-tol sd guard · F07/B-5→record-carrying cluster gate · F08→isfinite weights ·
F13→test_constants literal pins · F15/F34→40/20/40 split + {0.05,0.10} ladder + E4 frontier +
expectation documented · F16→top-level imports + pinned requirements · F25→3-way composition ·
F26→capped-influence share + weighting-gap diagnostic · F36→isfinite scores/features loud ·
F38→site_sizes derived only · F39→densify + dense assertion · F40/B-8→bootstrap top-up-or-
decline · F41/B-9→q_t range decline · F42/B-6→MIN_ANSWERABLE registered + "pool-too-small" ·
F43/B-10→sha256-only seed rule · F49→provenance block (content-bound per V11) ·
F51→floor at true carrying n per rung · F57→no int() path.

2026-07-25 audit (CODE-AUDIT.md) conformance:
V1→population-average estimand named + mandatory dispersion clause + E1 rescored with s_u
sensitivity · V2→q_t confidence share, BBSE_BONFERRONI=4, 16 corners, widened NaN-safe gate ·
V3→target-label-free permutation seed + baseline-only shared-event clause ·
V4/V10→site-id canonicalization, missing-id rejection, near-duplicate collision raise ·
V5→unique site_labels enforced · V6→mutation killers: harness tests, delta spy, M-cap
boundedness, guarantee-text freeze, multi-element BBSE walk fixture, walk-order provenance,
provenance content binding · V7→one generator across all experiments, grid constants pinned ·
V8→box under-coverage disclosed with measured value in METHODS (finite-sample WSR-inversion
box remains future work) · V9→target site-disjointness · V11→provenance binds y/site_id/
shape/dtype · V14→bbse-empty-target decline · V15→Cohort.__post_init__ · V16→feasibility
None-not-inf · V17→1-D y/site_id enforced · V18→both-classes recheck at run_certgate ·
V19→oracle_target_y validated · V20→interventional Shapley named · V21→estimated-tier
top-up-or-decline + NaN-not-0.0 · V22→empty-population gap ranking empty · V23→modes
validated · V24→dead deploy_mode parameter removed from _statement · V25→stable gated-report
key set · V26→summary blocks stamped + preserved-marking + finally · V27→operative-rung
selection clause at 1-2*DELTA.

2026-07-30 real-data protocol conformance: E-1→cohort predicates executable and
pre-registered · E-2→deny-by-default feature allowlist with a tested leak denylist ·
E-3→dual (-1 / '') sentinel policy · E-4→APACHE coverage measured as attrition, never
applied as a filter in the primary arm · E-5→imputation fit on S_train only ·
E-6→categorical drift gate at EICU_MAX_OTHER_SHARE · E-7→aggregate-only outputs
(assert_aggregate_only) · E-8→per-site missingness dispersion reported, not imputed away.

2026-07-31 real-data ingest audit conformance (three adversarial verifiers):
E-9→APACHE missingness is jointly site- AND OUTCOME-informative; measured
(outcome_stratified_missingness, n_positive per attrition step, apache_absent_los),
gated (outcome-informative-missingness at EICU_MAX_OUTCOME_PREVALENCE_RATIO), and the
declared apache-linked arm pays the immortal-time cost explicitly · E-10→F-D rewritten as
an alpha- and coverage-independent runtime leak alarm (EICU_LEAK_AUC_CEILING,
EICU_LEAK_ABLATION_MAX_DROP), computed every replicate on the real extract, not only in
pytest; the mock probe's ceiling is set from the stated Bayes-optimal AUC, not 25 points
above it · E-11→patientunitstayid is a PRIMARY KEY (duplicate-stay-id); the two cohort
scans may not disagree about which duplicate wins · E-12→P4 is a LEAK SIGNATURE, reported
jointly with E-9's gates, never a standalone confirmation · E-13→reference-identity counts
taken at S0, cohort counts named separately, so the mandatory first command does not abort
on the correct extract · E-14→every read-boundary failure typed and named
(undecodable-table, truncated-table) · E-15→a NULL token that is not '' aborts
(unrecognised-null-token at EICU_MAX_UNPARSEABLE_SHARE) · E-16→preflight profiles what it
exists to profile: an unknown outcome level is collected and reported, never raised from
inside the scan · E-17→header_case_as_read is decidable and pinned per table ·
E-18→fio2 windows lower-CLOSED: room air is an observation, not a missing value ·
E-19→every allowlisted feature screened against the outcome (outcome_screen) before any
certificate, so "is this column post-hoc?" is answered from data, not from DDL comments ·
E-20→claims about what the mock does are scoped to the corpus size they were measured at
(margin_floor scales as 1/n_carrying; the crossing point is n_carrying = 77 only when every
calibration site carries >= 100 stays — in atom units it depends on stays per hospital too,
about 134 at 900 hospitals / 90,000 stays; corrected 2026-10-29) ·
E-21→an absent or UNLINKED APACHE block aborts, never certifies (unparseable-join-key at
the read boundary; apache-coverage-collapse whenever a cohort large enough to evaluate
E-9 has a presence stratum below EICU_MIN_OUTCOME_STRATUM — total absence may not bypass
the leak gate that partial absence trips) · E-22→the unrecognised-null-token gate covers
every allowlisted numeric including the patient block, whose hospitaladmitoffset doubles
as the first-stay tie-breaker.

2026-08-01 post-hoc reliability-panel conformance: RP-1→the panel bins `predict_proba` (p1),
never `score` (max(p1, 1-p1)); both drivers go through `panel_from_head`, which computes BOTH
quantities itself so no caller ever supplies `p` · RP-2→one-stage SITE bootstrap only
(`rng.integers(0, n_sites, n_sites)`), never records — a record bootstrap would reintroduce
inside the diagnostic layer exactly the failure E7 exists to demonstrate · RP-3→top-up-or-decline
on every statistic; a reduced draw count is never quantiled; `n_boot_valid` / `n_attempts` are
reported so the shortfall is visible · RP-4→a `coef-out-of-range`, `separable` or `single-class`
resample refit is a VALUE-dependent rejection (an estimate beyond the reporting range; the last
two have no finite MLE): both calibration intervals are suppressed `truncated-resamples`, never topped up into a quantile
that has deleted its own tail · RP-5→no NaN in any emitted artifact; undefined is `None` with the
reason in the adjacent `ci_status`, and `None` is distinct from `0.0` · RP-6→every real-extract
panel artifact carries `POST_HOC_LABEL`; the panel alters no certified quantity and settles no
frozen prediction · RP-7→the deployed answered mask is never re-derived from a rounded tau:
`panel_from_head` cross-checks a supplied mask against `head.score(x) >= tau_star` at the RAW
operative tau and raises `deployed-mask-mismatch` · RP-8→a DESCRIPTIVE layer may never abort the
certified run: `eicu_etl.build_raw` maps an out-of-range comparator probability to NaN (counted,
warned, applied before the `complete` mask so every consumer shares one availability definition)
AND `run_eicu` catches `PanelError` around the panel call, warns to `warnings` + stderr, and
continues — the shortfall is visible as `n_panels < replicates` · RP-9→the post-hoc marker travels
with the numbers in every HUMAN-facing artifact, not only the machine one: `E6_POST_HOC_NOTE` in
E6's `summary.md` block, `POST_HOC_LABEL` in all five eICU carriers, and `reliability.NOTES` +
`replicate_spread_note` inside the `EICU-RELIABILITY` block so the estimand disclosures are not
left behind in `EICU_reliability_panel.json`.
