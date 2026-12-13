"""The constants fixed before any result was read (Supplementary Table S2).

tests/test_constants.py compares each with its literal value.
"""

import numpy as np

SEED = 20260721
SPLIT_FRACTIONS = (0.40, 0.20, 0.40)  # training, auxiliary, calibration hospitals
ALPHA_LADDER = (0.05, 0.10)  # the two error budgets
DELTA = 0.05  # chance that a certificate is wrong
BBSE_DELTA_CONF = 0.025  # label-shift mode: share for its intervals
BBSE_DELTA_BET = 0.025  # and for its betting test
BBSE_BONFERRONI = 4  # number of intervals
M_INFLUENCE = 100  # no hospital counts for more records than this
TAU_GRID = np.linspace(0.55, 0.99, 23)  # candidate thresholds
WSR_LAMBDA_CAP = 0.9  # largest bet is 0.9 / (1 - alpha)
WSR_VAR_FLOOR = 1e-8
WSR_MU0, WSR_S2_0 = 0.5, 0.25  # starting mean and variance
MIN_CAL_CLUSTERS = 50  # calibration hospitals with records
MIN_ANSWERABLE = 10  # records in the target pool
BBSE_GAP_FLOOR = 0.10  # decline below this confusion-rate gap
BBSE_MIN_TARGET_SITES = 10  # decline with 2 to 9 target hospitals
BBSE_BOOT = 2000  # valid bootstrap resamples needed
BBSE_BOOT_MAX_ATTEMPTS = 4000
PI_CLIP = 1e-4
SD_REL_TOL = 1e-9  # a predictor this constant is not scaled
HEAD_C = 1.0  # L2-regularised logistic model
HEAD_MAX_ITER = 2000
MODE_BASELINE, MODE_BBSE = 0, 1
