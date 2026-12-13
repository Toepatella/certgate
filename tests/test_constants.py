"""Every fixed constant against its literal value (Supplementary Table S2).

The values were fixed before results were read. A red test here means that the
method or the protocol changed, not that the test needs updating.
"""

import numpy as np
import pytest

from certgate import constants, reliability, shift
from certgate.data import SimConfig
from experiments import eicu_etl as etl
from experiments import run_eicu, run_synthetic

METHOD = dict(
    SEED=20260721, SPLIT_FRACTIONS=(0.40, 0.20, 0.40), ALPHA_LADDER=(0.05, 0.10),
    DELTA=0.05, M_INFLUENCE=100, WSR_LAMBDA_CAP=0.9, WSR_VAR_FLOOR=1e-8,
    WSR_MU0=0.5, WSR_S2_0=0.25, MIN_CAL_CLUSTERS=50, MIN_ANSWERABLE=10,
    BBSE_DELTA_CONF=0.025, BBSE_DELTA_BET=0.025, BBSE_BONFERRONI=4,
    BBSE_GAP_FLOOR=0.10, BBSE_MIN_TARGET_SITES=10, BBSE_BOOT=2000,
    BBSE_BOOT_MAX_ATTEMPTS=4000, PI_CLIP=1e-4, SD_REL_TOL=1e-9, HEAD_C=1.0,
    HEAD_MAX_ITER=2000, MODE_BASELINE=0, MODE_BBSE=1)

PANEL = dict(
    PANEL_SEED=20260731, DECISION_THRESHOLD=0.5, N_BOOT=2000, CI_LEVEL=0.95,
    DEFAULT_BIN_EDGES=(0.0, 0.02, 0.05, 0.10, 0.20, 0.35, 0.55, 1.01),
    BOOT_MAX_ATTEMPTS=4000, MIN_SITES_FOR_CI=10, LOGIT_EPS=1e-6,
    IRLS_MAX_ITER=100, IRLS_TOL=1e-8, IRLS_MAX_ABS_COEF=30.0,
    IRLS_MIN_WEIGHT=1e-10, IRLS_MIN_RECORDS=20, ROUND_DP=6)

SIMULATION = dict(
    ANCHOR_SITES=208, EVAL_SITES=200, FULL_SWEEP=(60, 100, 150, 208, 300, 400),
    E1_SU_SWEEP=(0.5, 1.0, 2.0), SHIFT_BASE=0.22,
    E2_SHIFT_SWEEP=(0.095, 0.13, 0.16, 0.19, 0.22), CONCEPT_INTERCEPT=2.0,
    E7_RECORD_SAMPLE=2000, E7_SU_ARM=(0.5, 2.0),
    E8_COMPARATORS=("wsr", "hoeffding", "mpeb", "t", "site_boot"), E8_BOOT=1000,
    E8_NOISE_SWEEP=(0.01, 0.02, 0.03, 0.035, 0.04), E8_NOISE_R=300,
    E8_HEAD_ARMS=("gbm", "degraded"), E8_GBM_MAX_ITER=200,
    E8_DEGRADED_ZERO_FEATURES=2)

PROTOCOL = dict(
    EICU_LABEL_COLUMN="hospitaldischargestatus", EICU_POSITIVE_LABEL="Expired",
    EICU_NEGATIVE_LABEL="Alive", EICU_MIN_AGE=18, EICU_AGE_MASK_TOKEN="> 89",
    EICU_AGE_MASK_VALUE=90.0, EICU_SENTINEL_MISSING=-1.0,
    EICU_IMPUTE_FALLBACK=0.0, EICU_APACHE_VERSION_PREFERENCE=("IVa", "IV"),
    EICU_MAX_OUTCOME_PREVALENCE_RATIO=2.0, EICU_MIN_OUTCOME_STRATUM=100,
    EICU_FEATURE_AUC_REVIEW=0.75, EICU_MAX_UNPARSEABLE_SHARE=0.01,
    EICU_MAX_OTHER_SHARE=0.05, EICU_MAX_CROSS_SITE_PATIENT_SHARE=0.01,
    EICU_N_TARGET_SITES=24, EICU_SPLIT_NAMESPACE=9, EICU_SPLIT_REPLICATES=20,
    EICU_MIN_TOTAL_SITES=149, EICU_N_FEATURES=161,
    EICU_WINDOW_HEIGHT_CM=(100.0, 250.0), EICU_WINDOW_WEIGHT_KG=(20.0, 300.0),
    EICU_WINDOW_PRE_ICU_HRS=(0.0, 720.0), EICU_WINDOW_FIO2_FRAC=(0.21, 1.0),
    EICU_WINDOW_FIO2_PCT=(21.0, 100.0), EICU_WINDOW_TEMP_C=(25.0, 45.0),
    EICU_WINDOW_TEMP_F=(77.0, 113.0), EICU_REFERENCE_SITES=208,
    EICU_REFERENCE_PATIENTS=139367, EICU_REFERENCE_UNIT_STAYS=200859,
    EICU_PATIENT_NUMERIC=("age", "admissionheight", "admissionweight",
                          "pre_icu_hours"),
    EICU_APS_NUMERIC=(
        "intubated", "vent", "dialysis", "eyes", "motor", "verbal", "meds",
        "urine", "wbc", "temperature", "respiratoryrate", "sodium", "heartrate",
        "meanbp", "ph", "hematocrit", "creatinine", "albumin", "pao2", "pco2",
        "bun", "glucose", "bilirubin", "fio2"),
    EICU_APV_NUMERIC=(
        "graftcount", "thrombolytics", "aids", "hepaticfailure", "lymphoma",
        "metastaticcancer", "leukemia", "immunosuppression", "cirrhosis",
        "electivesurgery", "activetx", "readmit", "ima", "midur", "ventday1",
        "oobventday1", "oobintubday1", "diabetes", "ejectfx"))

CRITERIA = dict(
    EICU_FB_MIN_COVERAGE=0.20, EICU_FD_COVERAGE_ALARM=0.90,
    EICU_FD_RM_ALARM=0.01, EICU_FE_MIN_SITES=200, EICU_LEAK_AUC_CEILING=0.90,
    EICU_LEAK_ABLATION_MAX_DROP=0.05, EICU_MAX_OUTPUT_LEN=512,
    EICU_TIMING_UNVERIFIED=(
        "activetx", "thrombolytics", "graftcount", "electivesurgery",
        "ventday1", "oobventday1", "oobintubday1", "ima", "midur"),
    EICU_SUBGROUP_AGE_BANDS=((18, 45), (45, 65), (65, 75), (75, 200)))


@pytest.mark.parametrize("module, values", [
    (constants, METHOD), (reliability, PANEL), (run_synthetic, SIMULATION),
    (etl, PROTOCOL), (run_eicu, CRITERIA)],
    ids=["method", "calibration panel", "simulation", "protocol", "criteria"])
def test_constants_equal_their_literals(module, values):
    assert {k: getattr(module, k) for k in values} == values


def test_threshold_grid():
    grid = constants.TAU_GRID
    assert len(grid) == 23 and np.allclose(grid, 0.55 + 0.02 * np.arange(23))


def test_the_confidence_shares_add_up():
    assert constants.BBSE_DELTA_CONF + constants.BBSE_DELTA_BET == constants.DELTA
    assert shift.BBSE_MIN_AUX_SITES == 10


def test_simulated_hospitals():
    assert vars(SimConfig()) == dict(d=8, sep=2.2, base_rate=0.095, s_u=0.5,
                                     size_mu=6.0, size_sigma=1.1, size_lo=20,
                                     size_hi=5000)


def test_the_predictor_list_has_its_fixed_make_up():
    """161 columns, 49 of them missingness or presence indicators, and 36
    columns that can never be predictors."""
    names = etl.FEATURE_NAMES
    assert len(names) == len(set(names)) == 161
    flags = [n for n in names if n.endswith("__missing")
             or n in ("aps_present", "apv_present")]
    assert len(flags) == 49
    assert len({c for c, _ in etl.EICU_LEAK_DENYLIST}) == 36
