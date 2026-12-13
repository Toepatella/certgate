"""Turn the eICU tables into a cohort, 161 predictors and hospital splits.

The rules are those of EICU-PROTOCOL.md, fixed before the data were read. In
order:

  read_table      one gzipped table, as columns of text
  choose_cohort   adults with a known outcome, first unit stay per admission
  load            the predictors, the outcome and the APACHE-IVa prediction
  split_hospitals 24 held-out hospitals; the rest 40/20/40
  impute          missing values become the training hospitals' mean

Nothing is guessed. Data that break a rule, or that look like a different or
damaged extract, stop the run with an EicuError.
"""

import csv
import gzip
import os
from collections import Counter
from dataclasses import dataclass

import numpy as np
from scipy.stats import rankdata

from certgate.constants import MIN_CAL_CLUSTERS, SEED, SPLIT_FRACTIONS

csv.field_size_limit(10 ** 7)                        # some text cells are long


class EicuError(ValueError):
    """The data break a rule of the protocol."""


def refuse_if(problem, message):
    if problem:
        raise EicuError(message)


# ---- the protocol's constants -----------------------------------------------

LABEL = "hospitaldischargestatus"                    # "Expired" or "Alive"
MIN_AGE = 18
MASKED_AGE, MASKED_AGE_VALUE = "> 89", 90.0          # as eICU writes it
MISSING_CODE = -1.0                                  # APACHE's code for missing
N_TARGET_HOSPITALS = 24
SPLIT_STREAM = 9
MIN_HOSPITALS = 149                                  # leaves 50 to calibrate on
MAX_BAD_SHARE = 0.01                                 # unreadable or odd cells
MAX_OTHER_SHARE = 0.05                               # unlisted category levels
MAX_PREVALENCE_RATIO = 2.0                           # leak rule, see load()
MIN_STRATUM = 100                                    # smallest group compared
PREDICTION_HOUR = 24.0

# row counts of eICU v2.0 as published
REFERENCE = dict(patient=200859, apacheApsVar=171177, apachePredVar=171177,
                 apachePatientResult=297064, hospitals=208, patients=139367)

# values outside these ranges are treated as missing
HEIGHT_CM, WEIGHT_KG = (100.0, 250.0), (20.0, 300.0)
PRE_ICU_HOURS = (0.0, 720.0)
FIO2_FRACTION, FIO2_PERCENT = (0.21, 1.0), (21.0, 100.0)
TEMP_CELSIUS, TEMP_FAHRENHEIT = (25.0, 45.0), (77.0, 113.0)

APS = ("intubated", "vent", "dialysis", "eyes", "motor", "verbal", "meds",
       "urine", "wbc", "temperature", "respiratoryrate", "sodium", "heartrate",
       "meanbp", "ph", "hematocrit", "creatinine", "albumin", "pao2", "pco2",
       "bun", "glucose", "bilirubin", "fio2")
APV = ("graftcount", "thrombolytics", "aids", "hepaticfailure", "lymphoma",
       "metastaticcancer", "leukemia", "immunosuppression", "cirrhosis",
       "electivesurgery", "activetx", "readmit", "ima", "midur", "ventday1",
       "oobventday1", "oobintubday1", "diabetes", "ejectfx")
ADMIT_SOURCE = ("Acute Care/Floor", "Chest Pain Center", "Direct Admit",
                "Emergency Department", "Floor", "ICU", "ICU to SDU",
                "Observation", "Operating Room", "Other", "Other Hospital",
                "Other ICU", "PACU", "Recovery Room", "Step-Down Unit (SDU)",
                "", "OTHER")
# "" is an empty cell; "OTHER" collects levels that are not listed
CATEGORIES = dict(
    gender=("Female", "Male", "Other", "Unknown", "", "OTHER"),
    ethnicity=("African American", "Asian", "Caucasian", "Hispanic",
               "Native American", "Other/Unknown", "", "OTHER"),
    hospitaladmitsource=ADMIT_SOURCE,
    unitadmitsource=ADMIT_SOURCE,
    unittype=("CCU-CTICU", "CSICU", "CTICU", "Cardiac ICU", "MICU",
              "Med-Surg ICU", "Neuro ICU", "SICU", "", "OTHER"),
    unitstaytype=("admit", "readmit", "stepdown/other", "transfer", "",
                  "OTHER"))

# Columns that may never be predictors.
LEAKS = (
    # the outcome, or recorded after it
    "diedinhospital", "actualhospitalmortality", "actualicumortality",
    "hospitaldischargestatus", "unitdischargestatus",
    "hospitaldischargelocation", "unitdischargelocation", "dischargelocation",
    "hospitaldischargeoffset", "unitdischargeoffset", "hospitaldischargetime24",
    "unitdischargetime24", "dischargeweight", "actualiculos",
    "actualhospitallos", "unabridgedunitlos", "unabridgedhosplos",
    "actualventdays", "unabridgedactualventdays", "var03hspxlos",
    "saps3today", "saps3yesterday",
    # the hospital's identity, or a stand-in for it
    "hospitalid", "wardid", "hospitaldischargeyear",
    # the score being compared against, and its inputs
    "predictedhospitalmortality", "predictedicumortality", "predictediculos",
    "predictedhospitallos", "predventdays", "apachescore",
    "acutephysiologyscore",
    # timing not known
    "physicianspeciality", "physicianinterventioncategory",
    # not leaks, but not usable: free text, and constant after the first-stay rule
    "apacheadmissiondx", "unitvisitnumber")

PATIENT_COLUMNS = ("patientunitstayid", "patienthealthsystemstayid",
                   "uniquepid", "hospitalid", "age", "admissionheight",
                   "admissionweight", "hospitaladmitoffset", "unitvisitnumber",
                   "unitdischargeoffset", LABEL) + tuple(CATEGORIES)


# ---- predictor names --------------------------------------------------------

def _with_flag(names):
    return [n for name in names for n in (name, name + "__missing")]


FEATURES = tuple(
    _with_flag(["age", "admissionheight", "admissionweight", "pre_icu_hours"])
    + ["age_masked"]
    + [f"{c}={level or 'EMPTY'}" for c, levels in CATEGORIES.items()
       for level in levels]
    + _with_flag("aps_" + c for c in APS) + _with_flag("apv_" + c for c in APV)
    + ["aps_present", "apv_present"])
MISSINGNESS = tuple(n for n in FEATURES if n.endswith("__missing")
                    or n in ("aps_present", "apv_present"))


def check_no_leak(names):
    """Refuse a predictor built from any column in LEAKS."""
    for name in names:
        source = name.split("=")[0].removesuffix("__missing")
        source = source.removeprefix("aps_").removeprefix("apv_")
        refuse_if(source in LEAKS, f"{name} comes from {source}, which may "
                                   f"never be a predictor")


check_no_leak(FEATURES)


# ---- reading ----------------------------------------------------------------

def read_table(folder, table, columns):
    """The named columns of one table, as {column: list of text cells}.

    Columns are found by name, in any order and any letter case.
    """
    wanted = f"{table}.csv.gz".lower()
    files = [f for f in os.listdir(folder) if f.lower() == wanted]
    refuse_if(not files, f"{table}.csv.gz is not in {folder}")
    try:
        with gzip.open(os.path.join(folder, files[0]), "rt",
                       encoding="utf-8-sig", newline="") as fh:
            rows = csv.reader(fh)
            header = [h.strip().lower() for h in next(rows, [])]
            missing = set(columns) - set(header)
            refuse_if(missing, f"{table} has no column {sorted(missing)}")
            refuse_if(len(set(header)) < len(header),
                      f"{table} repeats a column name")
            where = [header.index(c) for c in columns]
            cells = [[row[i].strip() if i < len(row) else "" for i in where]
                     for row in rows if any(row)]
    except (EOFError, OSError, UnicodeDecodeError) as e:
        raise EicuError(f"{table} cannot be read: {e}") from e
    return dict(zip(columns, map(list, zip(*cells)))) if cells else {
        c: [] for c in columns}


def numbers(cells, what):
    """Text cells as floats; an empty cell is NaN.

    Refuses a column where more than 1% of cells are neither: the extract then
    writes missing values in some other way.
    """
    out, unreadable = np.full(len(cells), np.nan), 0
    for i, cell in enumerate(cells):
        if cell:
            try:
                out[i] = float(cell)
            except ValueError:
                unreadable += 1
    refuse_if(unreadable > MAX_BAD_SHARE * len(cells),
              f"{what}: {unreadable} of {len(cells)} cells are not numbers")
    out[~np.isfinite(out)] = np.nan
    return out


def identifiers(cells, what):
    """Text cells as whole numbers; None where there is none.

    Refuses a column where more than 1% are written otherwise, such as 12.0:
    its rows would silently match nothing.
    """
    out = [int(c) if c.lstrip("-").isdigit() else None for c in cells]
    odd = sum(v is None and c != "" for v, c in zip(out, cells))
    refuse_if(odd > MAX_BAD_SHARE * len(cells),
              f"{what}: {odd} of {len(cells)} identifiers are not whole numbers")
    return out


def within(values, window):
    """Values inside the window; the rest become missing."""
    lo, hi = window
    return np.where((values >= lo) & (values <= hi), values, np.nan)


# ---- the cohort -------------------------------------------------------------

def parse_age(cell):
    """Age in years, 90 for "> 89", None if it is missing or unreadable."""
    if cell == MASKED_AGE:
        return MASKED_AGE_VALUE
    return float(int(cell)) if cell.isdigit() else None


def choose_cohort(patient):
    """The rows of the patient table that make the cohort, and the cohort flow.

    No filter on length of stay, on stays per hospital or on APACHE data: each
    would change the hospital population that is averaged over.
    """
    status, hospital = patient[LABEL], patient["hospitalid"]
    levels = set(status) - {"Expired", "Alive", ""}
    refuse_if(levels, f"{LABEL} has unexpected values {sorted(levels)[:5]}")
    stay = identifiers(patient["patientunitstayid"], "patientunitstayid")
    known = [s for s in stay if s is not None]
    refuse_if(len(set(known)) < len(known), "a patientunitstayid is repeated")

    flow = []

    def step(name, rows):
        deaths = sum(status[i] == "Expired" for i in rows)
        flow.append(dict(step=name, n_stays=len(rows),
                         n_sites=len({hospital[i] for i in rows}),
                         n_positive=deaths,
                         prevalence=round(deaths / len(rows), 6) if rows else None))
        return rows

    rows = step("raw-unit-stays", list(range(len(status))))
    rows = step("site-parseable", [i for i in rows if hospital[i].isdigit()])
    rows = step("outcome-known", [i for i in rows if status[i]])
    age = [parse_age(a) for a in patient["age"]]
    rows = step("adult", [i for i in rows if age[i] is not None
                          and age[i] >= MIN_AGE and stay[i] is not None])
    adults = rows

    # The first unit stay of each hospital admission: lowest visit number, then
    # earliest. Offsets count back from unit admission, so earliest is highest.
    visit = numbers(patient["unitvisitnumber"], "unitvisitnumber")
    offset = numbers(patient["hospitaladmitoffset"], "hospitaladmitoffset")
    last = np.inf
    first = {}
    for i in rows:
        admission = patient["patienthealthsystemstayid"][i] or f"stay {stay[i]}"
        key = (np.nan_to_num(visit[i], nan=last),
               np.nan_to_num(-offset[i], nan=last), stay[i], i)
        first[admission] = min(first.get(admission, key), key)
    rows = step("first-stay", sorted(key[-1] for key in first.values()))
    refuse_if(not rows, "no stay meets the cohort rules")
    step("primary-cohort", rows)
    return rows, flow, adults


# ---- the predictors ---------------------------------------------------------

def link(stays, table_stays, table_ids, use=None):
    """For each cohort stay, its row in an APACHE table, or -1.

    A stay with several rows keeps the one with the smallest identifier.
    """
    best = {}
    for row, stay in enumerate(table_stays):
        if stay is not None and (use is None or use[row]):
            key = (table_ids[row], row)
            best[stay] = min(best.get(stay, key), key)
    return np.array([best[s][1] if s in best else -1 for s in stays])


def clean_apache(name, values):
    """Apply the protocol's ranges and unit conversions to one APACHE column."""
    if name == "fio2":                               # fraction, or percent
        return np.where(np.isnan(within(values, FIO2_FRACTION)),
                        within(values, FIO2_PERCENT) / 100.0, values)
    if name == "temperature":                        # Celsius, or Fahrenheit
        lo, hi = TEMP_CELSIUS
        flo, fhi = TEMP_FAHRENHEIT
        return np.where((values > lo) & (values < hi), values,
                        np.where((values > flo) & (values < fhi),
                                 (values - 32.0) * 5.0 / 9.0, np.nan))
    return np.where(values < 0.0, np.nan, values)


def prevalence_ratio(died, missing):
    """Deaths among stays without a value over deaths among stays with it."""
    n, k = int(missing.sum()), int((~missing).sum())
    ratio = None
    if n and k and died[~missing].any():
        ratio = round(float(died[missing].mean() / died[~missing].mean()), 4)
    return dict(n_missing=n, prevalence_ratio=ratio,
                gate_applies=min(n, k) >= MIN_STRATUM)


@dataclass
class Cohort:
    """One row per stay. x has NaN where a value is missing."""
    x: np.ndarray                    # predictors, in the order of FEATURES
    died: np.ndarray
    hospital: np.ndarray             # "hosp-<id>"
    apache_iva: np.ndarray           # predicted risk of death, NaN if none
    flow: list                       # Table 1
    profile: dict                    # facts about the data that the paper quotes


def load(folder, arm="primary", check_reference=True):
    """Read the tables and build the cohort.

    arm="apache-complete" keeps only stays with complete APACHE records, the
    sensitivity analysis. check_reference refuses data that are not eICU v2.0 as
    published; turn it off for mock data.
    """
    refuse_if(arm not in ("primary", "apache-complete"), f"unknown arm {arm}")
    patient = read_table(folder, "patient", PATIENT_COLUMNS)
    keep, flow, adults = choose_cohort(patient)
    stays = [int(patient["patientunitstayid"][i]) for i in keep]
    died = np.array([patient[LABEL][i] == "Expired" for i in keep])
    hospital = np.array([f"hosp-{int(patient['hospitalid'][i])}" for i in keep])

    def column(name):
        cells = [patient[name][i] for i in keep]
        return cells if name in CATEGORIES else numbers(cells, name)

    made = {}

    def add(name, values):
        made[name] = values
        made[name + "__missing"] = np.isnan(values)

    age_cells = [patient["age"][i] for i in keep]
    add("age", np.array([parse_age(a) for a in age_cells]))
    made["age_masked"] = np.array([a == MASKED_AGE for a in age_cells])
    add("admissionheight", within(column("admissionheight"), HEIGHT_CM))
    add("admissionweight", within(column("admissionweight"), WEIGHT_KG))
    add("pre_icu_hours",
        within(-column("hospitaladmitoffset") / 60.0, PRE_ICU_HOURS))

    for name, levels in CATEGORIES.items():
        cells = [c if c in levels else "OTHER" for c in column(name)]
        share = cells.count("OTHER") / len(cells)
        refuse_if(share > MAX_OTHER_SHARE,
                  f"{share:.1%} of {name} is not among the listed levels")
        for level in levels:
            made[f"{name}={level or 'EMPTY'}"] = np.array(
                [c == level for c in cells])

    rows_read = dict(patient=len(patient[LABEL]))
    missing_at_all, cells_read, odd_negatives = {}, {}, {}
    for table, prefix, names in (("apacheApsVar", "aps_", APS),
                                 ("apachePredVar", "apv_", APV)):
        key = table.lower() + "id"
        t = read_table(folder, table, ("patientunitstayid", key) + names)
        rows_read[table] = len(t[key])
        at = link(stays, identifiers(t["patientunitstayid"], table + " stay id"),
                  np.nan_to_num(numbers(t[key], key), nan=np.inf))
        present = at >= 0
        made[prefix + "present"] = present
        missing_at_all[prefix + "present"] = ~present
        for name in names:
            values = numbers(t[name], f"{table}.{name}")
            values[values == MISSING_CODE] = np.nan
            odd = int((values < 0.0).sum())
            refuse_if(odd > MAX_BAD_SHARE * len(values),
                      f"{table}.{name}: {odd} negative values that are not -1")
            if prefix == "aps_":
                cells_read[name] = dict(n=len(values), n_other_negative=odd)
            values = np.where(present, values[at], np.nan)
            missing_at_all[f"{prefix}{name}__missing"] = np.isnan(values)
            add(prefix + name, clean_apache(name, values))

    # A stay that ends early, often in death, has no day-1 APACHE row, so a
    # missing row could give the outcome away.
    by_missing = {name: prevalence_ratio(died, m)
                  for name, m in missing_at_all.items()}
    for name in ("aps_present", "apv_present"):
        g = by_missing[name]
        refuse_if(len(died) >= MIN_STRATUM
                  and len(died) - g["n_missing"] < MIN_STRATUM,
                  f"almost no stay has a row in the {name[:3]} table")
        refuse_if(arm == "primary" and g["gate_applies"]
                  and g["prevalence_ratio"] > MAX_PREVALENCE_RATIO,
                  f"stays with no {name[:3]} row die {g['prevalence_ratio']} "
                  f"times as often: the missing row gives the outcome away")

    r = read_table(folder, "apachePatientResult",
                   ("apachepatientresultsid", "patientunitstayid",
                    "apacheversion", "predictedhospitalmortality"))
    rows_read["apachePatientResult"] = len(r["apacheversion"])
    result_stay = identifiers(r["patientunitstayid"], "result stay id")
    result_id = np.nan_to_num(numbers(r["apachepatientresultsid"], "result id"),
                              nan=np.inf)
    versions = [link(stays, result_stay, result_id,
                     [v == version for v in r["apacheversion"]])
                for version in ("IVa", "IV")]
    at = np.where(versions[0] >= 0, versions[0], versions[1])
    predicted = numbers(r["predictedhospitalmortality"], "predicted mortality")
    apache_iva = within(np.where(at >= 0, predicted[at], np.nan), (0.0, 1.0))

    has_result = link(stays, result_stay, result_id) >= 0
    complete = made["aps_present"] & made["apv_present"] & np.isfinite(apache_iva)
    for name, rows in (("apache-aps-linked", made["aps_present"]),
                       ("apache-result-linked", has_result),
                       ("apache-complete-arm", complete)):
        flow.append(dict(step=name, n_stays=int(rows.sum()),
                         n_sites=len(set(hospital[rows])),
                         n_positive=int(died[rows].sum()),
                         prevalence=round(float(died[rows].mean()), 6)
                         if rows.any() else None))

    if check_reference:
        got = dict(rows_read, hospitals=len(set(patient["hospitalid"])),
                   patients=len(set(patient["uniquepid"]) - {""}))
        wrong = {k: (got[k], n) for k, n in REFERENCE.items() if got[k] != n}
        refuse_if(wrong, f"not eICU v2.0 as published (found, expected): {wrong}")

    hours = column("unitdischargeoffset") / 60.0
    profile = dict(
        cross_site_patients=shared_patients(patient, adults),
        site_stay_counts={"primary-cohort": dict(
            n_sites=len(set(hospital)),
            n_below_500=sum(n < 500 for n in Counter(hospital).values()))},
        sentinels=dict(apacheApsVar=cells_read),
        apache_coverage_by_site=dict(apachePatientResult=dict(
            n_sites_zero=len(set(hospital) - set(hospital[has_result])))),
        outcome_stratified_missingness=by_missing,
        apache_absent_los=dict(los_window={
            "cohort": dict(frac_lt_24h=share_ending_early(hours)),
            "deaths": dict(frac_lt_24h=share_ending_early(hours[died]))}))

    x = np.column_stack([made[name] for name in FEATURES]).astype(np.float64)
    if arm == "apache-complete":
        x, died, hospital, apache_iva = (
            a[complete] for a in (x, died, hospital, apache_iva))
    return Cohort(x, died, hospital, apache_iva, flow, profile)


def share_ending_early(hours):
    """Share of stays that ended before the prediction time, hour 24."""
    known = hours[np.isfinite(hours)]
    return round(float((known < PREDICTION_HOUR).mean()), 6) if len(known) else None


def shared_patients(patient, rows):
    """Patients seen at more than one hospital. They are reported, not removed:
    removing them would change the hospitals."""
    seen = {}
    for i in rows:
        if patient["uniquepid"][i]:
            seen.setdefault(patient["uniquepid"][i], set()).add(
                patient["hospitalid"][i])
    several = sum(len(h) > 1 for h in seen.values())
    return dict(n_uniquepid=len(seen), n_uniquepid_multi_hospital=several,
                share=several / len(seen) if seen else None)


# ---- splitting and filling --------------------------------------------------

def split_hospitals(hospital, replicate):
    """Rows of the training, auxiliary, calibration and held-out hospitals for
    one re-split. Whole hospitals only."""
    names = sorted(set(hospital))
    refuse_if(len(names) < MIN_HOSPITALS,
              f"{len(names)} hospitals; {MIN_HOSPITALS} are needed to leave "
              f"{MIN_CAL_CLUSTERS} for calibration")
    rng = np.random.default_rng(
        np.random.SeedSequence([SEED, SPLIT_STREAM, replicate]))
    order = [names[i] for i in rng.permutation(len(names))]
    target, rest = order[:N_TARGET_HOSPITALS], order[N_TARGET_HOSPITALS:]
    a = int(len(rest) * SPLIT_FRACTIONS[0])
    b = a + int(len(rest) * SPLIT_FRACTIONS[1])
    parts = dict(train=rest[:a], aux=rest[a:b], cal=rest[b:], target=target)
    return {part: np.flatnonzero(np.isin(hospital, members))
            for part, members in parts.items()}


def impute(x, train_rows):
    """Fill missing values with the training hospitals' mean, or 0 if a column
    has no training value. No other hospital's data are used."""
    x = x.copy()
    for j in np.flatnonzero(np.isnan(x).any(axis=0)):
        column = x[:, j]
        seen = column[train_rows]
        seen = seen[np.isfinite(seen)]
        column[np.isnan(column)] = seen.mean() if len(seen) else 0.0
    return x


def auc(score, outcome):
    """Area under the ROC curve; None if only one outcome is present."""
    n1 = int(outcome.sum())
    n0 = len(outcome) - n1
    if not n0 or not n1:
        return None
    ranks = rankdata(score)
    return float((ranks[outcome].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


# ---- the predictions, as registered before the data were read ----------------

PREDICTIONS = (
    ("P1", "At 208 hospitals (75 calibration sites), alpha = 0.10 certifies on "
     "the pooled arm and alpha = 0.05 does not, in >= 15 of the 20 replicates. "
     "Basis: E4's synthetic frontier -- alpha=0.10 certifies from ~150 sites, "
     "alpha=0.05 first appears ~300 and is reliable only by 400."),
    ("P2", "The per-site dispersion diagnostic on the pooled target pool at the "
     "deployed tau (_per_site_exceed_frac) is > 0.02 and lands in [0.05, 0.30] "
     "-- real hospitals are more heterogeneous than the synthetic generator at "
     "s_u = 0.5 (which gave 0.02) and closer to its s_u = 2.0 arm (0.10)."),
    ("P3", "BBSE contributes no certificate: it declines on >= 90% of the 25 "
     "pools per replicate, with bbse-misspecified or bbse-ill-conditioned the "
     "modal reason. Basis: E2's 200/200 declines, plus the coarse 2000-draw q_t "
     "tail widening the 16-corner box. Falsified if BBSE certifies a tau the "
     "baseline walk does not."),
    ("P4", "APACHE-absence features (aps_present, apv_present, or an "
     "aps_*__missing / apv_*__missing sibling) appear in the top 3 of the "
     "abstention gap_ranking on the pooled arm. Basis: absence is "
     "site-correlated by the dataset authors' own account."),
    ("P5", "The per-hospital arm returns pool-too-small for >= 1 and <= 6 of the "
     "24 target hospitals (heavy-tailed hospital sizes; ~78% of hospitals have "
     "< 500 stays)."),
    ("P6", "Mean coverage at the operative rung on the pooled arm is in "
     "[0.60, 0.95]."),
    ("P7", "Primary-cohort size lands in [130 000, 175 000] stays across 208 "
     "sites, and apache-result-linked retains <= 195 sites -- i.e. the "
     "APACHE-result restriction visibly deletes >= 13 hospitals."))
