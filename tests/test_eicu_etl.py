"""Loading eICU: no leak reaches the predictors, odd values are handled as the
protocol says, and data that look wrong are refused. Runs on made-up rows."""

import csv
import gzip

import numpy as np
import pytest
from sklearn.metrics import roc_auc_score

from experiments import eicu_etl as etl

PATIENT = dict(
    dict.fromkeys(etl.PATIENT_COLUMNS, ""), age="60", hospitalid="1",
    hospitaldischargestatus="Alive", unitvisitnumber="1",
    hospitaladmitoffset="-120", unitdischargeoffset="3000", gender="Female",
    admissionheight="170", admissionweight="80")


def write(folder, table, rows):
    with gzip.open(folder / f"{table}.csv.gz", "wt", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def build(tmp_path):
    """Load a small data set: each argument is a list of changes to a row."""
    def build(patients, aps=None, apv=None, results=({},), **kw):
        n = len(patients)
        write(tmp_path, "patient", [
            dict(PATIENT, patientunitstayid=i, patienthealthsystemstayid=i,
                 uniquepid=f"p{i}", **{}) | p for i, p in enumerate(patients, 1)])
        for table, names, rows in (("apacheApsVar", etl.APS, aps),
                                   ("apachePredVar", etl.APV, apv)):
            write(tmp_path, table, [
                {table.lower() + "id": i, "patientunitstayid": i,
                 **dict.fromkeys(names, "1")} | row
                for i, row in enumerate([{}] * n if rows is None else rows, 1)])
        write(tmp_path, "apachePatientResult", [
            dict(apachepatientresultsid=i, patientunitstayid=i,
                 apacheversion="IVa", predictedhospitalmortality="0.2") | row
            for i, row in enumerate(results, 1)])
        return etl.load(tmp_path, check_reference=False, **kw)
    return build


def value(cohort, name, row=0):
    return cohort.x[row, etl.FEATURES.index(name)]


# ---- leaks ------------------------------------------------------------------

@pytest.mark.parametrize("name", etl.LEAKS)
def test_no_leak_can_become_a_predictor(name):
    etl.check_no_leak(etl.FEATURES)
    for form in (name, f"aps_{name}", f"apv_{name}__missing", f"{name}=x"):
        with pytest.raises(etl.EicuError, match="never be a predictor"):
            etl.check_no_leak(etl.FEATURES + (form,))


def test_a_missing_apache_row_that_gives_the_outcome_away_is_refused(build):
    died = [dict(hospitaldischargestatus="Expired")]
    patients = died * 60 + [{}] * 60 + died * 20 + [{}] * 180
    rows = [{} for _ in patients]
    for i in range(120):                          # the first 120 have no row
        rows[i] = dict(patientunitstayid=10_000 + i)
    with pytest.raises(etl.EicuError, match="gives the outcome away"):
        build(patients, aps=rows)


# ---- the cohort -------------------------------------------------------------

def test_who_is_in_the_cohort(build):
    c = build([{}, dict(age="17"), dict(age=""), dict(age="> 89"),
               dict(hospitaldischargestatus="")])
    assert [s["n_stays"] for s in c.flow[:6]] == [5, 5, 4, 2, 2, 2]
    assert value(c, "age", 1) == 90.0 and value(c, "age_masked", 1) == 1.0


def test_the_first_unit_stay_of_an_admission_is_kept(build):
    """Lowest visit number; then the earliest, whose offset is the highest."""
    same = dict(patienthealthsystemstayid="7")
    c = build([dict(same, age="50", unitvisitnumber="2"),
               dict(same, age="51", hospitaladmitoffset="-22"),
               dict(same, age="52", hospitaladmitoffset="-14")])
    assert len(c.died) == 1 and value(c, "age") == 52.0


def test_the_outcome_has_two_values(build):
    with pytest.raises(etl.EicuError, match="unexpected values"):
        build([{}, dict(hospitaldischargestatus="Unknown")])


def test_a_repeated_stay_is_refused(build):
    with pytest.raises(etl.EicuError, match="repeated"):
        build([dict(patientunitstayid=5), dict(patientunitstayid=5)])


def test_the_share_of_stays_ending_before_hour_24(build):
    c = build([dict(unitdischargeoffset="1439"), dict(unitdischargeoffset="1440"),
               dict(unitdischargeoffset="60", hospitaldischargestatus="Expired")])
    window = c.profile["apache_absent_los"]["los_window"]
    assert window["cohort"]["frac_lt_24h"] == 0.666667
    assert window["deaths"]["frac_lt_24h"] == 1.0


# ---- values -----------------------------------------------------------------

def test_empty_cells_and_minus_one_are_both_missing(build):
    c = build([{}, {}], aps=[dict(sodium="-1"), dict(sodium="")])
    for row in (0, 1):
        assert np.isnan(value(c, "aps_sodium", row))
        assert value(c, "aps_sodium__missing", row) == 1.0
    assert value(c, "aps_glucose") == 1.0
    assert value(c, "aps_glucose__missing") == 0.0


def test_other_negative_values(build):
    """One in 200 is made missing and counted; more than 1% is refused."""
    c = build([{}] * 200, aps=[dict(urine="-50")] + [{}] * 199)
    assert np.isnan(value(c, "aps_urine"))
    assert c.profile["sentinels"]["apacheApsVar"]["urine"]["n_other_negative"] == 1
    with pytest.raises(etl.EicuError, match="negative values"):
        build([{}] * 200, aps=[dict(urine="-50")] * 3 + [{}] * 197)


@pytest.mark.parametrize("column, cell, want", [
    ("fio2", "0.21", 0.21), ("fio2", "21", 0.21), ("fio2", "50", 0.5),
    ("fio2", "5", None), ("temperature", "37", 37.0),
    ("temperature", "98.6", 37.0), ("temperature", "60", None)])
def test_units_are_converted_and_odd_values_dropped(build, column, cell, want):
    got = value(build([{}], aps=[{column: cell}]), "aps_" + column)
    assert np.isnan(got) if want is None else np.isclose(got, want)


def test_values_outside_the_patient_ranges_are_missing(build):
    c = build([dict(admissionweight="544", admissionheight="0",
                    hospitaladmitoffset="60")])
    for name in ("admissionweight", "admissionheight", "pre_icu_hours"):
        assert np.isnan(value(c, name)) and value(c, name + "__missing") == 1.0


def test_several_apache_rows(build):
    """The smallest identifier wins; version IVa comes before IV."""
    c = build([{}], aps=[dict(apacheapsvarid=9, sodium="140"),
                         dict(apacheapsvarid=2, sodium="130",
                              patientunitstayid=1)],
              results=[dict(apacheversion="IV", predictedhospitalmortality="0.9"),
                       dict(patientunitstayid=1)])
    assert value(c, "aps_sodium") == 130.0 and c.apache_iva[0] == 0.2


# ---- data that look wrong ---------------------------------------------------

def test_unlisted_category_levels_are_refused_above_five_percent(build):
    c = build([dict(gender="F")] + [{}] * 39)
    assert value(c, "gender=OTHER") == 1.0
    with pytest.raises(etl.EicuError, match="gender is not among"):
        build([dict(gender="F")] * 3 + [{}] * 37)


def test_another_way_of_writing_missing_values_is_refused(build):
    with pytest.raises(etl.EicuError, match="are not numbers"):
        build([{}, {}], aps=[dict(sodium="\\N"), {}])


def test_identifiers_written_as_decimals_are_refused(build):
    """They would match no stay, and every APACHE value would go missing."""
    with pytest.raises(etl.EicuError, match="not whole numbers"):
        build([{}, {}], aps=[dict(patientunitstayid="1.0"),
                             dict(patientunitstayid="2.0")])


def test_an_absent_table_or_column_is_refused(build, tmp_path):
    build([{}])
    with pytest.raises(etl.EicuError, match="no column"):
        etl.read_table(tmp_path, "patient", ("no_such_column",))
    with pytest.raises(etl.EicuError, match="is not in"):
        etl.read_table(tmp_path, "labs", ("x",))


def test_data_that_are_not_eicu_as_published_are_refused(build, tmp_path):
    build([{}])
    with pytest.raises(etl.EicuError, match="not eICU v2.0"):
        etl.load(tmp_path)


# ---- splits, filling, AUC ---------------------------------------------------

def test_splits_keep_hospitals_whole():
    hospital = np.array([f"hosp-{i}" for i in range(207) for _ in range(3)])
    parts = etl.split_hospitals(hospital, 4)
    names = {k: set(hospital[v]) for k, v in parts.items()}
    assert {k: len(v) for k, v in names.items()} == dict(
        train=73, aux=36, cal=74, target=24)
    assert len(set().union(*names.values())) == 207
    again = etl.split_hospitals(hospital, 4)
    assert all((parts[k] == again[k]).all() for k in parts)
    assert (parts["cal"] != etl.split_hospitals(hospital, 5)["cal"]).any()


def test_every_allowed_split_leaves_fifty_calibration_hospitals():
    for n in range(etl.MIN_HOSPITALS, 260):
        parts = etl.split_hospitals(np.array([f"h{i}" for i in range(n)]), 0)
        assert len(parts["cal"]) >= 50
    with pytest.raises(etl.EicuError, match="are needed"):
        etl.split_hospitals(np.array([f"h{i}" for i in range(148)]), 0)


def test_filling_uses_training_hospitals_only():
    x = np.array([[1.0, np.nan], [3.0, np.nan], [np.nan, 5.0], [100.0, np.nan]])
    got = etl.impute(x, np.array([0, 1]))
    assert (got == [[1, 0], [3, 0], [2, 5], [100, 0]]).all()


def test_auc_matches_scikit_learn():
    rng = np.random.default_rng(3)
    score = rng.integers(0, 12, 500) / 12.0               # many ties
    died = rng.random(500) < score
    assert np.isclose(etl.auc(score, died), roc_auc_score(died, score))
    assert etl.auc(score, np.zeros(500, bool)) is None
