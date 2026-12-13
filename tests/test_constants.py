"""Every fixed constant against its literal value (Supplementary Table S2).

The values were fixed before results were read. A red test here means that the
method or the protocol changed, not that the test needs updating.
"""

import hashlib

import numpy as np
import pytest

from certgate import calibration, constants, shift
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
    SEED=20260731, BIN_EDGES=(0.0, 0.02, 0.05, 0.10, 0.20, 0.35, 0.55, 1.01),
    THRESHOLD=0.5, N_BOOT=2000, MAX_ATTEMPTS=4000, MIN_HOSPITALS=10,
    LOGIT_EPS=1e-6, FIT_TOL=1e-8, FIT_MAX_ITER=100)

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
    LABEL="hospitaldischargestatus", MIN_AGE=18, MASKED_AGE="> 89",
    MASKED_AGE_VALUE=90.0, MISSING_CODE=-1.0, N_TARGET_HOSPITALS=24,
    SPLIT_STREAM=9, MIN_HOSPITALS=149, MAX_BAD_SHARE=0.01, MAX_OTHER_SHARE=0.05,
    MAX_PREVALENCE_RATIO=2.0, MIN_STRATUM=100, PREDICTION_HOUR=24.0,
    HEIGHT_CM=(100.0, 250.0), WEIGHT_KG=(20.0, 300.0),
    PRE_ICU_HOURS=(0.0, 720.0), FIO2_FRACTION=(0.21, 1.0),
    FIO2_PERCENT=(21.0, 100.0), TEMP_CELSIUS=(25.0, 45.0),
    TEMP_FAHRENHEIT=(77.0, 113.0),
    REFERENCE=dict(patient=200859, apacheApsVar=171177, apachePredVar=171177,
                   apachePatientResult=297064, hospitals=208, patients=139367))

ANALYSIS = dict(
    TIMING_UNVERIFIED=(
        "activetx", "thrombolytics", "graftcount", "electivesurgery",
        "ventday1", "oobventday1", "oobintubday1", "ima", "midur"),
    AUC_REVIEW=0.75, MIN_CELL=100,
    AGE_BANDS=((18, 45), (45, 65), (65, 75), (75, 200)))


@pytest.mark.parametrize("module, values", [
    (constants, METHOD), (calibration, PANEL), (run_synthetic, SIMULATION),
    (etl, PROTOCOL), (run_eicu, ANALYSIS)],
    ids=["method", "calibration panel", "simulation", "protocol", "analysis"])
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
    assert len(etl.FEATURES) == len(set(etl.FEATURES)) == 161
    assert len(etl.MISSINGNESS) == 49
    assert len(etl.LEAKS) == len(set(etl.LEAKS)) == 36


def test_the_predictor_names_are_the_protocols():
    """In order: the model, and so every eICU number, depends on it."""
    assert hashlib.sha256("\n".join(etl.FEATURES).encode()).hexdigest() == (
        "fe32479375fdc02e6943c5821bb1189eb0a003d2dba0ea1fa0a15f96f830a9cd")
