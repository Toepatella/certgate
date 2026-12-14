"""Recompute the numbers the paper prints from the saved results.

Every number is checked twice: the saved file must give it, rounded as the
paper rounds it, and paper/draft.md must contain it. One mismatch stops the
script. Nothing is written.

    python -m experiments.paper_numbers
    python -m experiments.paper_numbers --subgroups FILE

Some cells of the released subgroup table are masked to protect small groups,
so the rows of Table 3 that use them need the unmasked table, which
run_eicu --private-out writes for a holder of the eICU data.

Tables S7 and S8 are checked by simulation_tables.py, the numbers drawn in the
figures by render_figures.py, and Table S6 is scored by settle_predictions.py.
"""

import argparse
import os
import re
import sys
from decimal import ROUND_HALF_UP, Decimal

import numpy as np

from certgate.certify import margin_floor
from experiments.eicu_etl import MISSINGNESS
from experiments.common import HERE, exact_interval, read_csv, read_json
from experiments.label_shift_intervals import population_prevalence

DRAFT = os.path.join(HERE, "..", "paper", "draft.md")
BUDGET = 0.10


# ---- reading ----------------------------------------------------------------

def column(rows, key):
    return np.array([float(r[key]) for r in rows if r[key] != ""])


def true(rows, key):
    return [r for r in rows if r[key] == "True"]


# ---- checking ---------------------------------------------------------------

with open(DRAFT, encoding="utf-8") as _fh:
    PAPER = re.sub(r"<!--.*?-->", "", _fh.read(), flags=re.S)
N_CHECKED = 0


def as_printed(value, quoted):
    """value written the way the quoted string is: percent, commas, decimals."""
    body = quoted.rstrip("%")
    if quoted.endswith("%"):
        value = value * 100
    decimals = len(body.partition(".")[2])
    value = Decimal(repr(round(float(value), 10))).quantize(
        Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    return f"{value:,}" + ("%" if quoted.endswith("%") else "")


def check(what, value, quoted):
    global N_CHECKED
    got = as_printed(value, quoted)
    if got.replace(",", "") != quoted.replace(",", ""):
        raise SystemExit(f"{what}: saved results give {got}, "
                         f"the paper says {quoted}")
    if not re.search(r"(?<![\d.])" + re.escape(quoted) + r"(?!\d)", PAPER):
        raise SystemExit(f"{what}: {quoted} is not in the paper")
    N_CHECKED += 1
    print(f"  {quoted:>10}  {what}")


def check_interval(what, k, n, lo, hi):
    a, b = exact_interval(k, n)
    check(f"{what}, {k} of {n}, interval low", a, lo)
    check(f"{what}, {k} of {n}, interval high", b, hi)


def table(title):
    """Body rows of the table whose bold caption starts with title, as cells."""
    lines = PAPER[PAPER.index(f"**{title}"):].splitlines()
    start = next(i for i, s in enumerate(lines) if s.startswith("|"))
    rows = []
    for s in lines[start + 2:]:
        if not s.startswith("|"):
            break
        rows.append([re.sub(r"[*$]|\^\w\^", "", c).strip()
                     for c in s.strip().strip("|").split("|")])
    return rows


def check_cells(what, cells, values):
    """One table row: every printed number against its saved value."""
    global N_CHECKED
    printed = re.findall(r"-?\d[\d,]*\.?\d*", " ".join(cells))
    got = [as_printed(v, p) for v, p in zip(values, printed)]
    if len(printed) != len(values) or any(
            g.replace(",", "") != p.replace(",", "")
            for g, p in zip(got, printed)):
        raise SystemExit(f"{what}: saved results give {got}, "
                         f"the paper says {printed}")
    N_CHECKED += len(values)
    print(f"  {len(values):>3} cells  {what}")


# ---- eICU -------------------------------------------------------------------

def cohort():
    print("Participants, Table 1")
    flow = {r["step"]: r for r in read_csv("out/EICU_attrition.csv")}
    steps = ("raw-unit-stays", "site-parseable", "outcome-known", "adult",
             "first-stay", "primary-cohort", "apache-aps-linked",
             "apache-result-linked", "apache-complete-arm")
    for cells, step in zip(table("Table 1."), steps, strict=True):
        r = flow[step]
        check_cells(f"Table 1, {step}", cells[1:], [
            int(r["n_stays"]), int(r["n_sites"]), int(r["n_positive"]),
            float(r["prevalence"])])

    pre = read_json("out/EICU_preflight.json")
    window = pre["apache_absent_los"]["los_window"]
    check("stays ending before hour 24", window["cohort"]["frac_lt_24h"], "30.0%")
    check("deaths ending before hour 24", window["deaths"]["frac_lt_24h"], "30.6%")
    cells_read = sum(v["n"] for v in pre["sentinels"]["apacheApsVar"].values())
    check("cells read, millions", cells_read / 1e6, "4.1")
    missing = pre["outcome_stratified_missingness"]
    n = int(flow["primary-cohort"]["n_stays"])
    for c in ("fio2", "ph", "pco2", "pao2"):
        check(f"{c} unrecorded", missing[f"aps_{c}__missing"]["n_missing"] / n,
              "78%")
    check("stays with no day-1 APACHE row",
          missing["aps_present"]["n_missing"], "6,919")
    cross = pre["cross_site_patients"]
    check("patients at more than one hospital",
          cross["n_uniquepid_multi_hospital"], "3,996")
    check("their share", cross["share"], "0.029")
    check("hospitals without APACHE results", pre["apache_coverage_by_site"]
          ["apachePatientResult"]["n_sites_zero"], "17")
    sizes = pre["site_stay_counts"]["primary-cohort"]
    check("hospitals with 500 stays or more",
          sizes["n_sites"] - sizes["n_below_500"], "99")
    spread = read_json("out/EICU_diagnostics.json")["site_missingness_dispersion"]
    check("missing share per hospital, mean", spread["mean"], "0.23")
    check("missing share per hospital, median", spread["p50"], "0.20")


def certificate():
    print("The certificate, Table 2")
    strict = read_csv("out/EICU_pooled.csv", alpha="0.05")
    loose = read_csv("out/EICU_pooled.csv", alpha="0.1")
    assert len(true(strict, "certified")) == 0 and len(strict) == 20
    assert len(true(loose, "certified")) == 20 and len(loose) == 20
    assert not true(loose, "rm_exceed")
    rm = column(loose, "rm_fresh")
    check("mean threshold", column(loose, "tau").mean(), "0.793")
    check("mean answered fraction", column(loose, "coverage").mean(), "0.890")
    check("mean answered fraction, abstract", column(loose, "coverage").mean(),
          "89.0%")
    check("mean error among answered stays",
          column(loose, "answered_err_rate").mean(), "0.0478")
    check("mean R_M", rm.mean(), "0.0478")
    check("lowest R_M", rm.min(), "0.0348")
    check("highest R_M", rm.max(), "0.0593")
    check_interval("re-splits with R_M above 10%", 0, 20, "0", "0.168")
    check("share of hospitals above 10%",
          column(loose, "per_site_exceed_frac").mean(), "0.0271")

    first = loose[0]
    check("published split, threshold", float(first["tau"]), "0.850")
    check("published split, answered fraction", float(first["coverage"]), "0.855")
    check("published split, held-out stays", int(first["n_target"]), "15,169")
    check("published split, answered stays", int(first["n_answered"]), "12,964")
    check("published split, error", float(first["answered_err_rate"]), "0.0419")

    hospitals = int(first["n_cal_carrying"])
    check("calibration hospitals", hospitals, "74")
    cert = read_json("out/EICU_certificate.json")["diagnostic"]["feasibility"]
    exact = {r["alpha"]: r for r in read_csv(
        "out/EICU_margin_exact.csv", replicate="0")}
    for alpha, margin, floor, ratio, proxy in (
            (0.05, "0.0171", "0.0385", "0.44", "0.0166"),
            (0.10, "0.0458", "0.0364", "1.26", "0.0462")):
        r = exact[str(alpha)]
        check(f"margin at {alpha}", float(r["margin_atom"]), margin)
        check(f"floor at {alpha}", margin_floor(hospitals, 0.05, alpha), floor)
        check(f"margin over floor at {alpha}", float(r["ratio_atom"]), ratio)
        check(f"released proxy at {alpha}", cert[str(alpha)]["margin"], proxy)
    # "any valid test at this level would certify less than one time in five"
    m = float(exact["0.05"]["margin_atom"])
    assert 0.05 * (1 + m / 0.95) ** hospitals < 0.2
    # fewest hospitals at which a perfect record can certify with certainty
    for alpha, fewest in ((0.05, "59"), (0.10, "29")):
        check(f"fewest hospitals at {alpha}",
              np.ceil(np.log(20) / -np.log(1 - alpha)), fewest)


def dispersion():
    print("Dispersion across hospitals")
    d = read_json("out/EICU_hospital_summary.json")
    b = d["budgets"]["0.1"]
    check("pools", d["n_pools"], "480")
    check("pools reached", b["n_pools_certified"], "477")
    check("pools refused", d["n_pools"] - b["n_pools_certified"], "3")
    check("hospitals in them", b["n_hospitals_certified"], "184")
    check("median error", b["answered_error"]["p50"], "0.0448")
    check("10th percentile", b["answered_error"]["p10"], "0.0188")
    check("90th percentile", b["answered_error"]["p90"], "0.0776")
    check("pools clearly above 10%", b["n_clearly_above"], "7")
    check("their share", 7 / 477, "0.0147")
    check_interval("pools clearly above 10%", 7, 477, "0.0059", "0.030")
    band = [s for s in b["by_size"] if s["n_clearly_above"]]
    assert [s["records"] for s in band] == ["100 to 249"]


def confusion(panel, scope):
    """Counts on one scope of one re-split, from the calibration panel.

    The panel stores the error rate to six decimals, so errors = rate * n is a
    whole number up to rounding."""
    c, s = panel["composition"][scope], panel["skill"][scope]
    n, called, died = c["n"], c["n_predicted_positive"], c["n_observed_positive"]
    errors = round(s["model_error_rate"] * n)
    assert abs(errors - s["model_error_rate"] * n) < 0.05
    tp, odd = divmod(called + died - errors, 2)
    assert odd == 0
    return dict(tp=tp, fp=called - tp, fn=died - tp,
                tn=n - called - died + tp, n=n)


def deferral():
    print("What is deferred, Table S4")
    panels = read_json("out/EICU_reliability_panel.json")["panels"]
    first = confusion(panels[0], "answered")
    deferred = confusion(panels[0], "declined")
    pool = confusion(panels[0], "all")

    def died(c):
        return c["tp"] + c["fn"]

    check("mortality among answered", died(first) / first["n"], "0.0458")
    check("mortality in the pool", died(pool) / pool["n"], "0.0898")
    check("share of deaths deferred", died(deferred) / died(pool), "56%")
    check("deaths called among answered", first["tp"] + first["fp"], "63")
    check("their share", (first["tp"] + first["fp"]) / first["n"], "0.49%")
    check("deaths called survivors", first["fn"], "537")
    check("deaths among answered", died(first), "594")
    check("share of stays deferred", deferred["n"] / pool["n"], "14.5%")
    check("deaths deferred", died(deferred), "768")
    check("deaths in the pool", died(pool), "1,362")
    check("mortality among deferred", died(deferred) / deferred["n"], "0.35")

    everyone = [confusion(p, "all") for p in panels]
    answered = [confusion(p, "answered") for p in panels]
    error = [(c["fp"] + c["fn"]) / c["n"] for c in everyone]
    check("error with nothing deferred, mean", np.mean(error), "0.0789")
    check("error with nothing deferred, highest", max(error), "0.0902")
    for name, sets, mean, lo, hi in (
            ("answered", answered, "0.0524", "0.0388", "0.0643"),
            ("pool", everyone, "0.0874", "0.0788", "0.1038")):
        rate = [died(c) / c["n"] for c in sets]
        check(f"mortality, {name}, mean", np.mean(rate), mean)
        check(f"mortality, {name}, lowest", min(rate), lo)
        check(f"mortality, {name}, highest", max(rate), hi)

    rates = dict(
        sensitivity=[c["tp"] / died(c) for c in answered],
        specificity=[c["tn"] / (c["tn"] + c["fp"]) for c in answered],
        PPV=[c["tp"] / (c["tp"] + c["fp"]) for c in answered],
        NPV=[c["tn"] / (c["tn"] + c["fn"]) for c in answered],
        FNR=[c["fn"] / died(c) for c in answered])
    check("false-negative rate, lowest", min(rates["FNR"]), "0.80")
    check("false-negative rate, highest", max(rates["FNR"]), "0.90")
    for cells in table("Table S4."):
        v = rates[cells[1]]
        check_cells(f"Table S4, {cells[1]}", cells[2:],
                    [min(v), np.median(v), max(v)])


TABLE3_LEVELS = {
    "Other or unknown": "Other/Unknown", "Step-Down Unit": "Step-Down Unit (SDU)",
    "White": "Caucasian"}                          # eICU's own label
TABLE3_DIMS = {"age band": "age_band", "sex": "gender", "ethnicity": "ethnicity",
               "admit source": "hospitaladmitsource",
               "APACHE day-1 row": "aps_present"}


def subgroups(unmasked):
    print("Who is deferred, Table 3")
    rows = read_csv(unmasked or "out/EICU_subgroups.csv")
    cells_of = {}
    for r in rows:
        cells_of.setdefault((r["dim"], r["level"]), []).append(r)
    skipped, means = [], {}
    for cells in table("Table 3."):
        level = cells[1].replace("–", "-")
        key = TABLE3_DIMS[cells[0]], TABLE3_LEVELS.get(level, level)
        group = cells_of[key]
        rated = [r for r in group if r["answered_err_rate"] != ""]
        if any(r["answered_err_rate"] == "masked" or
               (r["status"] == "ok" and r["n_answered"] == "") for r in group):
            skipped.append(cells[1])
            continue
        # whole counts, because the table stores rates to four decimals
        answered = [int(r["n_answered"]) / int(r["n"]) for r in group
                    if r["coverage"] != ""]
        error = [round(float(r["answered_err_rate"]) * int(r["n_answered"]))
                 / int(r["n_answered"]) for r in rated]
        means[cells[1]] = 1 - np.mean(answered), np.mean(error)
        check_cells(f"Table 3, {cells[1]}", cells[2:], [
            column(group, "n").mean(), np.mean(answered), min(answered),
            np.mean(error), max(error), sum(e > BUDGET for e in error),
            len(error)])
    young, old = means["18–44"], means["75+"]
    check("deferred share, 18 to 44", young[0], "3.7%")
    check("deferred share, 75 and over", old[0], "17.9%")
    check("error, 18 to 44", young[1], "0.019")
    check("error, 75 and over", old[1], "0.075")
    check("ratio of the two errors", old[1] / young[1], "3.9")

    for level, quoted in (("Native American", 20), ("Asian", 19),
                          ("Hispanic", 15)):
        n = sum(r["declined_err_rate"] == ""
                for r in cells_of["ethnicity", level])
        assert n == quoted, (level, n)
    five = [r for r in rows if r["dim"] != "aps_present"]
    ok = [r for r in five if r["status"] == "ok"]
    over = [r for r in ok if r["answered_err_rate"] not in ("", "masked")
            and float(r["answered_err_rate"]) > BUDGET]
    check("cells", len(five), "900")
    check("cells resolved", len(ok), "570")
    check("cells suppressed", len(five) - len(ok), "330")
    check("cells with an error rate",
          sum(r["answered_err_rate"] != "" for r in ok), "563")
    check("cells above 10%", len(over), "8")
    check("highest", column(over, "answered_err_rate").max(), "0.1203")
    sdu = [r for r in over if r["level"] == "Step-Down Unit (SDU)"]
    assert len(sdu) == 6
    if skipped:
        print(f"  not checked, masked in the released table: "
              f"{', '.join(skipped)} (see --subgroups)")


def model_performance():
    print("Model performance, Table S5")
    runs = read_csv("out/EICU_comparator.csv")
    pooled = read_csv("out/EICU_pooled.csv", alpha="0.1")
    panels = read_json("out/EICU_reliability_panel.json")["panels"]

    def cal(scope, key):
        return np.array([p["calibration"][scope][key] for p in panels])

    def ece(scope):
        return np.array([p["ece"][scope]["ece"] for p in panels])

    rows = [column(pooled, "head_auc_oos")]
    rows += [column(runs, k) for k in (
        "head_auc_pool", "head_brier_pool", "apache_iva_auc_pool",
        "apache_iva_brier_pool", "head_auc_answered", "head_brier_answered",
        "apache_iva_auc_answered", "apache_iva_brier_answered")]
    for scope in ("answered", "declined"):
        rows += [cal(scope, "slope"), cal(scope, "intercept"), ece(scope)]
    for cells, v in zip(table("Table S5."), rows, strict=True):
        check_cells(f"Table S5, {cells[0]}, {cells[1]}", cells[2:],
                    [v.mean(), v.std(ddof=1), v.min(), v.max()])
    check("model AUC", rows[1].mean(), "0.859")
    check("its lowest", rows[1].min(), "0.843")
    check("its highest", rows[1].max(), "0.871")
    check("calibration slope, answered", rows[9].mean(), "0.98")
    check("calibration slope, deferred", rows[12].mean(), "0.86")
    check("APACHE-IVa AUC", rows[3].mean(), "0.860")
    check("model AUC, answered", rows[5].mean(), "0.810")
    check("APACHE-IVa AUC, answered", rows[7].mean(), "0.820")
    check("records carrying an APACHE-IVa prediction",
          np.mean(column(runs, "n_apache_available_pool")
                  / column(pooled, "n_target")), "82.2%")

    p = panels[0]
    ref = p["brier"]["reference"]
    check("published split, stays with APACHE-IVa", ref["n_available"], "10,404")
    check("published split, Brier difference", ref["brier_difference"], "0.000975")
    for part, quoted in (("lo", "0.000136"), ("hi", "0.001684")):
        check(f"its interval, {part}", ref["ci"]["brier_difference"][part], quoted)
    ans = p["ece"]["answered"]
    check("published split, calibration error", ans["ece"], "0.004757")
    check("its interval, low", ans["ci"]["lo"], "0.002591")
    check("its interval, high", ans["ci"]["hi"], "0.009664")
    check("published split, deferred", p["ece"]["declined"]["ece"], "0.022430")
    slope = p["calibration"]["answered"]
    check("published split, slope", slope["slope"], "1.082649")
    check("its interval, low", slope["ci"]["slope"]["lo"], "0.991115")
    check("its interval, high", slope["ci"]["slope"]["hi"], "1.233626")


def screens():
    print("Pre-declared screens, sensitivity arm")
    pooled = read_csv("out/EICU_pooled.csv", alpha="0.1")
    auc = column(pooled, "head_auc_oos")
    check("AUC on calibration hospitals, mean", auc.mean(), "0.862")
    check("lowest", auc.min(), "0.854")
    check("highest", auc.max(), "0.867")
    check("largest AUC cost of the missingness columns",
          column(pooled, "ablation_drop").max(), "0.0063")
    diag = read_json("out/EICU_diagnostics.json")
    check("missingness and presence columns", len(MISSINGNESS), "49")
    check("predictors", diag["outcome_screen"]["n_features"], "161")
    assert diag["outcome_screen"]["n_flagged"] == 0
    timing = diag["outcome_screen"]["timing_unverified_auc"].values()
    check("unverified timing, lowest AUC", min(timing), "0.41")
    check("unverified timing, highest AUC", max(timing), "0.69")
    missing = read_json("out/EICU_preflight.json")[
        "outcome_stratified_missingness"]
    over = {k for k, v in missing.items()
            if v["gate_applies"] and (v["prevalence_ratio"] or 0) > 2.0}
    assert over == {"apv_ejectfx__missing", "apv_electivesurgery__missing"}
    for name, quoted in (("aps_present", "0.506"),
                         ("apv_ejectfx__missing", "4.333"),
                         ("apv_electivesurgery__missing", "2.6552")):
        check(f"prevalence ratio, {name}", missing[name]["prevalence_ratio"],
              quoted)

    arm = read_csv("out/EICU_sens_pooled.csv", alpha="0.1")
    issued = true(arm, "certified")
    assert (len(issued), len(arm)) == (19, 20)
    assert not true(read_csv("out/EICU_sens_pooled.csv", alpha="0.05"),
                    "certified")
    check("sensitivity arm, answered fraction",
          column(issued, "coverage").mean(), "0.838")
    check("sensitivity arm, calibration hospitals",
          int(arm[0]["n_cal_carrying"]), "67")


# ---- simulation -------------------------------------------------------------

def simulation():
    print("Validity, shift and record-level comparison")
    runs = read_csv("out/E1_validity.csv", alpha="0.1", s_u="0.5")
    assert len(true(runs, "certified")) == 200 and not true(runs, "rm_exceed")
    assert not true(read_csv("out/E1_validity.csv", alpha="0.05"), "certified")
    check("mean answered fraction", column(runs, "coverage").mean(), "0.9828")
    check("mean R_M", column(runs, "rm_fresh").mean(), "0.0567")
    check_interval("certificates above 10%", 0, 200, "0", "0.018")
    for scale, hard in (("0.5", "0.02"), ("1.0", "0.10"), ("2.0", "0.095")):
        rows = read_csv("out/E1_validity.csv", alpha="0.1", s_u=scale)
        assert not true(rows, "rm_exceed")
        check(f"fresh hospital clearly above, scale {scale}",
              len(true(rows, "hard")) / 200, hard)

    # draws on which the secondary mode set the deployed threshold
    counts = [len(read_csv("out/E1_validity.csv", alpha="0.1", s_u=s,
                           deploy_mode="bbse")) for s in ("0.5", "1.0", "2.0")]
    counts.append(len(read_csv("out/E3_concept_shift.csv", alpha="0.1",
                               deploy_mode="bbse")))
    assert counts == [6, 11, 8, 8], counts
    assert "six, eleven and eight of 200 validity draws" in PAPER
    raised = column([r for r in runs if r["deploy_mode"] == "bbse"], "tau")
    check("its lowest threshold", raised.min(), "0.61")
    check("its highest threshold", raised.max(), "0.85")

    shift = read_csv("out/E2_label_shift.csv", alpha="0.1", target_base="0.22")
    main = [r for r in shift if r["mode"] == "baseline"]
    second = [r for r in shift if r["mode"] == "bbse"]
    above = len(true(main, "rm_exceed"))
    assert len(true(main, "certified")) == 200 == len(main)
    check("prevalence shift, certificates above 10%", above / 200, "97.5%")
    check_interval("prevalence shift", above, 200, "0.943", "0.992")
    check("prevalence shift, fresh hospital clearly above",
          len(true(main, "hard")) / 200, "39.5%")
    assert not true(second, "certified") and len(second) == 200
    reasons = [r["bbse_reason"] for r in second]
    check("secondary mode, no threshold certified", reasons.count("failsafe"),
          "194")
    check("secondary mode, inputs failed a check",
          reasons.count("bbse-misspecified"), "6")
    check("population prevalence before", population_prevalence(0.095), "0.104")
    check("population prevalence after", population_prevalence(0.22), "0.231")
    fits = read_csv("out/label_shift_intervals.csv", declined="False")
    miss = [np.mean([r["covers_joint4"] == "False" for r in fits
                     if r["n_aux"] == n]) for n in ("36", "42", "74")]
    check("joint miscoverage, lowest", min(miss), "0.042")
    check("joint miscoverage, highest", max(miss), "0.056")
    odds = [b["rho_point"] for b in
            read_json("out/EICU_diagnostics.json")["bbse"]]
    check("eICU prevalence odds ratio, published split", odds[0], "0.668")
    check("lowest", min(odds), "0.668")
    check("highest", max(odds), "1.744")

    concept = read_csv("out/E3_concept_shift.csv", alpha="0.1")
    assert len(true(concept, "rm_exceed")) == 200 == len(concept)
    check("concept shift, mean error",
          column(concept, "answered_err_rate").mean(), "0.161")
    check_interval("concept shift", 200, 200, "0.982", "1")
    check("concept shift, fresh hospital clearly above",
          len(true(concept, "hard")) / 200, "70.0%")

    unit = read_csv("out/E7_comparator.csv")
    assert not [r for r in unit if r["unit"] == "site" and r["alpha"] == "0.05"
                and r["certified"] == "True"]
    assert not [r for r in unit if r["alpha"] == "0.1"
                and r["rm_exceed"] == "True"]
    for scale, rate, share, k, n, lo, hi in (
            ("0.5", "1.0", "3.5%", 7, 200, "0.014", "0.071"),
            ("2.0", "0.99", "9.6%", 19, 198, "0.059", "0.146")):
        rows = [r for r in unit if r["unit"] == "record"
                and r["alpha"] == "0.05" and r["s_u"] == scale]
        issued = true(rows, "certified")
        assert (len(true(issued, "rm_exceed")), len(issued)) == (k, n)
        check(f"record-level certify rate, scale {scale}", n / len(rows), rate)
        check(f"record-level above 5%, scale {scale}", k / n, share)
        check_interval(f"record-level, scale {scale}", k, n, lo, hi)


def bounds():
    print("Alternative bounds, Table S3")
    strict = read_csv("out/E8_comparators.csv", alpha="0.05")
    for method, rate, lo, hi in (("site_boot", "0.049", "0.038", "0.063"),
                                 ("t", "0.051", "0.039", "0.065")):
        issued = [r for r in strict if r["method"] == method
                  and r["certified"] == "True"]
        above = len(true(issued, "rm_exceed"))
        check(f"{method}, certificates above 5%", above / len(issued), rate)
        check_interval(method, above, len(issued), lo, hi)
    assert not true(read_csv("out/E8_comparators.csv", alpha="0.1"), "rm_exceed")
    betting = [r for r in strict if r["method"] == "wsr"
               and r["n_sites"] == "300" and r["certified"] == "True"]
    check("betting test, 5% budget at 300 hospitals", len(betting), "56")

    for cells in table("Table S3."):
        values = [int(cells[0])]
        for alpha in ("0.1", "0.05"):
            rows = read_csv("out/E4_site_sweep.csv", n_sites=cells[0],
                            alpha=alpha)
            issued = true(rows, "certified")
            values.append(len(issued) / len(rows))
            if issued:
                values.append(column(issued, "coverage").mean())
        check_cells(f"Table S3, {cells[0]} hospitals", cells, values)


def boundary():
    print("Boundary check, supplement A")
    rows = read_csv("out/boundary_level.csv")
    single = [r for r in rows if r["part"] == "single test"]
    walks = [r for r in rows if r["part"] == "walk"]
    check("settings", len(single), "87")
    check("settings with no certificate",
          sum(r["certified"] == "0" for r in single), "62")
    for name, group, rate, lo, hi in (
            ("single test", single, "4.54%", "4.48%", "4.61%"),
            ("whole walk", walks, "4.7%", "4.44%", "5.03%")):
        worst = max(group, key=lambda r: float(r["rate"]))
        check(f"highest rate, {name}", float(worst["rate"]), rate)
        check("its interval, low", float(worst["ci95_lo"]), lo)
        check("its interval, high", float(worst["ci95_hi"]), hi)
    control = [r for r in rows if r["part"] == "walk control"]
    check("the control's lowest rate", min(column(control, "rate")), "35%")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--subgroups", metavar="FILE",
                    help="unmasked EICU_subgroups.csv (eICU data holders)")
    args = ap.parse_args(argv)
    cohort()
    certificate()
    dispersion()
    deferral()
    subgroups(args.subgroups and os.path.abspath(args.subgroups))
    model_performance()
    screens()
    simulation()
    bounds()
    boundary()
    print(f"{N_CHECKED} numbers match the saved results and the paper")


if __name__ == "__main__":
    sys.exit(main())
