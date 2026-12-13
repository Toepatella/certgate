"""The eICU analysis, run on mock data.

The small mock runs by default and is too small to certify. Set CERTGATE_EICU=1
for a mock of eICU's size, and CERTGATE_EICU_LARGE=1 for one large enough to
certify the 10% budget.
"""

import json
import os

import numpy as np
import pytest

from certgate.constants import TAU_GRID
from certgate.model import Head, fit_head
from certgate.validate import from_raw
from experiments import eicu_mock, release_rule, run_eicu
from experiments import eicu_etl as etl
from experiments.common import read_csv


def run_on_mock(folder, *size):
    data, out = str(folder / "mock"), str(folder / "out")
    eicu_mock.main(["--out", data, *size])
    run_eicu.main(["--data", data, "--out", out, "--no-reference-check",
                   "--private-out", str(folder / "private")])
    return out


@pytest.fixture(scope="module")
def small(tmp_path_factory):
    return run_on_mock(tmp_path_factory.mktemp("small"))


def test_a_small_data_set_is_refused_not_certified(small):
    assert [r["certified"] for r in read_csv(small + "/EICU_pooled.csv")] \
        == ["False", "False"]
    with open(small + "/EICU_certificate.json", encoding="utf-8") as fh:
        doc = json.load(fh)
    assert doc["operative"] is None and doc["n_answered"] == 0


def test_nothing_about_one_hospital_is_written(small):
    release_rule.assert_releasable(small)
    for name in os.listdir(small):
        with open(os.path.join(small, name), encoding="utf-8") as fh:
            assert "hosp-" not in fh.read(), name


@pytest.mark.skipif(not os.environ.get("CERTGATE_EICU"),
                    reason="about 5 minutes; set CERTGATE_EICU=1")
def test_a_mock_of_eicu_size(tmp_path):
    out = run_on_mock(tmp_path, "--stays", "200859", "--sites", "208")
    assert [r["certified"] for r in read_csv(out + "/EICU_pooled.csv")] \
        == ["False", "False"]


@pytest.mark.skipif(not os.environ.get("CERTGATE_EICU_LARGE"),
                    reason="about 3 minutes; set CERTGATE_EICU_LARGE=1")
def test_a_larger_mock_certifies_the_ten_percent_budget(tmp_path):
    out = run_on_mock(tmp_path, "--stays", "90000", "--sites", "900")
    strict, loose = read_csv(out + "/EICU_pooled.csv")
    assert strict["certified"] == "False" and loose["certified"] == "True"
    assert float(loose["rm_fresh"]) <= 0.10
    assert read_csv(out + "/EICU_subgroups.csv")


def test_mock_data_are_the_same_every_time(tmp_path):
    for d in "ab":
        eicu_mock.main(["--out", str(tmp_path / d), "--stays", "2000",
                        "--sites", "150"])
    for name in sorted(os.listdir(tmp_path / "a")):
        if name.endswith(".gz"):
            assert (tmp_path / "a" / name).read_bytes() \
                == (tmp_path / "b" / name).read_bytes()


def test_the_mock_uses_the_loaders_levels_and_minimum():
    mock = {k.removeprefix("EICU_MOCK_LEVELS_"): v
            for k, v in vars(eicu_mock).items() if "LEVELS_" in k}
    for name, levels in etl.CATEGORIES.items():
        short = name.upper().replace("HOSPITAL", "").replace("UNITADMIT", "ADMIT")
        assert mock[short] == levels, name
    assert eicu_mock.EICU_MOCK_MIN_TOTAL_SITES == etl.MIN_HOSPITALS


def pool(x, died=None):
    class Pool:
        pass
    p = Pool()
    p.x, p.n = x, len(x)
    p.y = np.zeros(len(x), bool) if died is None else died
    return p


def test_scoring_uses_the_exact_threshold():
    """0.83 on the grid is stored as 0.8300000000000001, so a score of exactly
    0.83 is deferred. A rounded threshold would answer it."""
    tau = float(TAU_GRID[14])
    head = Head(coef=np.ones(1), intercept=0.0, mu=np.zeros(1), sd=np.ones(1))
    report = dict(reason=None, certified=[dict(
        alpha=0.1, status="certified", tau=tau, mode_outcomes={})])
    x = np.array([[1.585627263740381], [3.0], [0.1]])
    assert round(tau, 6) == 0.83 and head.score(x)[0] == 0.83
    got = run_eicu.outcome(head, report, 0.1, pool(x, x[:, 0] > 1))
    assert got["n_answered"] == 1 and got["tau"] == tau


def test_subgroups_use_recorded_ages_and_leave_small_cells_blank():
    x = np.zeros((330, len(etl.FEATURES)))
    col = etl.FEATURES.index
    x[:, col("age")] = np.repeat([30.0, 50.0, 80.0], [150, 150, 30])
    x[:10, col("age__missing")] = 1.0                    # filled with a mean
    x[:, col("gender=Female")] = 1.0

    class Model:
        def predict(self, x):
            return np.zeros(len(x), bool)
    answered = np.arange(330) % 5 > 0
    rows = {(r["dim"], r["level"]): r for r in run_eicu.subgroup_rows(
        Model(), pool(x, np.arange(330) % 10 == 1), answered)}
    young, old = rows["age_band", "18-44"], rows["age_band", "75+"]
    assert (young["n"], young["n_answered"]) == (140, 112)
    assert young["answered_err_rate"] == 0.125
    assert young["declined_err_rate"] is None             # 28 deferred
    assert old["n"] == 30 and old["status"] == "suppressed-below-floor"
    assert old["answered_err_rate"] is None


def test_the_leak_check_sees_a_missingness_column_that_tracks_death():
    """Without the missingness columns the model loses what the leak gave it."""
    rng = np.random.default_rng(1)

    def made_up(prefix):
        died = rng.random(4000) < 0.2
        x = rng.normal(0.0, 1.0, (4000, len(etl.FEATURES)))
        x[:, etl.FEATURES.index("aps_ph__missing")] = died ^ (rng.random(4000) < 0.1)
        return from_raw(x, died, True, [f"{prefix}{i % 40}" for i in range(4000)])
    train, cal = made_up("a"), made_up("b")
    with_leak = etl.auc(fit_head(train).predict_proba(cal.x), cal.y)
    assert with_leak - run_eicu.auc_without_missingness(train, cal) > 0.05


@pytest.mark.parametrize("doc", [
    {"rows": [{"stay_id": 4}]}, {"risk": [0.1] * 513}, {"a": {"x": [1.0]}}])
def test_patient_level_output_is_refused(tmp_path, doc):
    with pytest.raises(SystemExit, match="patient-level"):
        release_rule.write_json(str(tmp_path / "EICU_x.json"), doc)
