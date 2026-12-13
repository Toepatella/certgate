"""The mock eICU data, and a full run on it (set CERTGATE_EICU=1)."""

import json
import os

import pytest

from certgate.constants import MIN_CAL_CLUSTERS
from experiments import eicu_etl as etl
from experiments import eicu_mock as mock

from _eicu_helpers import (TINY_SITES, TINY_STAYS, _assert_honest, _gz_hashes, _run_eicu)


@pytest.fixture(scope="module")
def mock_tiny(tmp_path_factory):
    """Two byte-identical runs plus a --tables projection, same seed."""
    base = tmp_path_factory.mktemp("eicu_tiny")
    cfgs = {}
    for key, tables in (("a", None), ("b", None),
                        ("subset", ["patient", "hospital"])):
        out = str(base / key)
        kw = dict(stays=TINY_STAYS, sites=TINY_SITES, signal=False, out=out)
        if tables is not None:
            kw["tables"] = tables
        mock.generate(mock.MockConfig(**kw))
        cfgs[key] = out
    return cfgs


def test_mock_is_byte_deterministic(mock_tiny):
    """Two runs at the same seed give byte-identical .csv.gz files."""
    ha, hb = _gz_hashes(mock_tiny["a"]), _gz_hashes(mock_tiny["b"])
    assert ha, "no .csv.gz files written"
    assert ha == hb


def test_mock_level_tuples_match_the_etl_tuples():
    """eicu_mock cannot import eicu_etl, so its level tuples are pinned."""
    for suffix in ("GENDER", "ETHNICITY", "ADMITSOURCE", "UNITTYPE",
                   "UNITSTAYTYPE"):
        assert (getattr(mock, f"EICU_MOCK_LEVELS_{suffix}")
                == getattr(etl, f"EICU_LEVELS_{suffix}")), suffix


@pytest.mark.skipif(os.environ.get("CERTGATE_EICU") != "1",
                    reason="full-scale eICU mock arm; set CERTGATE_EICU=1")
def test_full_scale_mock_reaches_an_honest_outcome(tmp_path):
    """The real eICU scale: 208 hospitals, 200,859 unit stays, ~35 MB of gzip."""
    out = str(tmp_path / "eicu_full")
    manifest = mock.generate(mock.MockConfig(stays=mock.EICU_MOCK_FULL_STAYS,
                                             sites=mock.EICU_MOCK_FULL_SITES,
                                             out=out))
    assert manifest["sites"] == mock.EICU_MOCK_FULL_SITES == 208
    assert manifest["stays_requested"] == mock.EICU_MOCK_FULL_STAYS == 200859

    rep, ctx = _run_eicu(out)
    outcome = _assert_honest(rep, ctx)
    assert outcome in ("certified", "declined")
    assert rep["diagnostic"]["n_cal_carrying"] >= MIN_CAL_CLUSTERS
    assert len(ctx["sets"]["cal"]) == 75           # 208 - 24 = 184 -> 73/36/75

    # the report round-trips to JSON with the stable shapes: str(0.10) is "0.1"
    ser = json.dumps({k: v for k, v in rep["diagnostic"].items()
                      if k not in ("abstention_profile", "composition")},
                     default=str)
    assert json.loads(ser)["feasibility"].keys() == {"0.05", "0.1"}

    bd = rep["diagnostic"]["bbse"]
    assert bd is None or bd["n_target_sites"] in (None,
                                                  etl.EICU_N_TARGET_SITES)


@pytest.mark.skipif(os.environ.get("CERTGATE_EICU_LARGE") != "1",
                    reason="large-site eICU mock arm; set CERTGATE_EICU_LARGE=1")
def test_large_mock_reaches_the_certified_branch():
    """margin_floor scales as 1/n_carrying."""
    import tempfile
    from certgate.certify import margin_floor
    from certgate.constants import DELTA

    # the arithmetic the claim rests on
    assert margin_floor(63, DELTA, 0.10) > 0.0354     # record-unit floor arithmetic only
    assert margin_floor(75, DELTA, 0.10) > 0.0354     # record-unit floor arithmetic only
    assert margin_floor(77, DELTA, 0.10) < 0.0354     # record-unit floor arithmetic only
    # the atom-unit crossing: record-unit margin times the mean atom weight
    assert min(n for n in range(50, 400)
               if margin_floor(n, DELTA, 0.10) < 0.5679 * 0.035434) == 134

    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "eicu_large")
        mock.generate(mock.MockConfig(stays=90000, sites=900, out=out))
        rep, ctx = _run_eicu(out)
        outcome = _assert_honest(rep, ctx)
        assert outcome in ("certified", "declined")
        assert rep["diagnostic"]["n_cal_carrying"] > 134, (
            "this arm is pointless unless it clears the atom-unit crossing "
            "(about 134 calibration clusters at this size)")
