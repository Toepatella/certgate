"""Draw the paper's data figures at print size from the released result files.

    python paper/figures-src/render_figures.py --out DIR [--font Arial]

Reads experiments/out/ and never writes there. Each figure is saved as a vector
PDF and a 300 dpi PNG, at most 6.3 inches wide, to be placed at natural size.
Before drawing, each function checks the numbers the paper quotes for that
figure (the string literals below, as printed in paper/draft.md) against the
data, and stops on a mismatch. Figure 1 is the schematic in pipeline.tex.
"""

import argparse
import csv
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                      # noqa: E402
import numpy as np                                   # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "experiments" / "out"
sys.path.insert(0, str(ROOT))
from certgate.harness import SIZE_BINS, exceedance_reference  # noqa: E402

WIDTH = 6.3                                          # inches
BLUE, ORANGE = "#0072B2", "#D55E00"                  # colour-blind safe
PALE_BLUE, GREY = "#A9CCE3", "#595959"
TOLERANCE = 0.05                                     # permitted exceedance rate

STYLE = {
    "font.family": "DejaVu Sans",                    # ships with matplotlib
    "font.size": 7.5, "axes.titlesize": 8, "axes.labelsize": 7.5,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7.5,
    "pdf.fonttype": 42, "axes.linewidth": 0.6, "lines.linewidth": 1.2,
    "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "axes.spines.top": False, "axes.spines.right": False,
    "hatch.linewidth": 0.6, "legend.frameon": False,
}


# ---- helpers ---------------------------------------------------------------

def rows(name, **where):
    """Rows of a released CSV whose columns equal the given strings."""
    with open(DATA / f"{name}.csv", encoding="utf-8", newline="") as f:
        return [r for r in csv.DictReader(f)
                if all(r[k] == v for k, v in where.items())]


def true(rs, key):
    return [r for r in rs if r[key] == "True"]


def col(rs, key):
    return np.array([float(r[key]) for r in rs])


def share(rs, key):
    """Share of rows where key is true; NaN (nothing drawn) without rows."""
    return len(true(rs, key)) / len(rs) if rs else np.nan


def check(what, value, quoted):
    """Stop unless value, rounded as the paper prints it, is what it quotes."""
    if isinstance(quoted, str):
        value = f"{value:.{len(quoted.partition('.')[2])}f}"
    if value != quoted:
        raise SystemExit(f"{what}: data give {value}, the paper says {quoted}")


def panel(ax, letter, title):
    ax.set_title(f"$\\bf{{{letter}}}$  {title}", loc="left")


def level(ax, y, text, at="right", ls="--"):
    """Horizontal reference line, named on the line or beyond its right end."""
    ax.axhline(y, color="black", lw=0.8, ls=ls, zorder=1)
    x, dy, ha, va = {"right": (0.99, 2, "right", "bottom"),
                     "left": (0.02, 2, "left", "bottom"),
                     "outside": (1.01, 0, "left", "center")}[at]
    ax.annotate(text, (x, y), xycoords=ax.get_yaxis_transform(), xytext=(0, dy),
                textcoords="offset points", ha=ha, va=va, fontsize=7)


# ---- eICU ------------------------------------------------------------------

def fig2():
    """EICU_pooled.csv: certificates on the 20 re-splits."""
    five, ten = rows("EICU_pooled", alpha="0.05"), rows("EICU_pooled", alpha="0.1")
    certified = true(ten, "certified")
    answered = col(certified, "coverage").mean()
    average = col(certified, "rm_fresh")
    above = col(certified, "per_site_exceed_frac")
    check("re-splits certified, 10%", (len(certified), len(ten)), (20, 20))
    check("re-splits certified, 5%", (len(true(five, "certified")), len(five)), (0, 20))
    check("mean answered fraction", answered, "0.890")
    check("mean R_M", average.mean(), "0.0478")
    check("lowest R_M", average.min(), "0.0348")
    check("highest R_M", average.max(), "0.0593")
    check("re-splits with R_M above 10%", int((average > 0.10).sum()), 0)
    check("mean share of hospitals above 10%", above.mean(), "0.027")

    fig = plt.figure(figsize=(WIDTH, 3.5), layout="constrained")
    grid = fig.add_gridspec(2, 2, width_ratios=[1, 2.1])
    a = fig.add_subplot(grid[:, 0])
    b = fig.add_subplot(grid[0, 1])
    c = fig.add_subplot(grid[1, 1], sharex=b)

    a.bar([1], [share(ten, "certified")], 0.85, color=PALE_BLUE, edgecolor=BLUE)
    a.plot([1], [answered], "D", color=ORANGE, ms=6)
    a.text(1, 1.02, "certified on\n20 of 20", ha="center", va="bottom")
    a.text(1, answered - 0.04, "mean\nanswered\nfraction\n0.890", ha="center", va="top")
    a.text(0, 0.02, "certified on\n0 of 20", ha="center", va="bottom")
    a.set(xlim=(-0.5, 1.5), ylim=(0, 1.15), xlabel="Budget",
          ylabel="Certify rate (bar), answered fraction (diamond)")
    a.set_xticks([0, 1], ["5%", "10%"])
    a.set_yticks(np.arange(0, 1.01, 0.2))
    panel(a, "a", "Certificates")

    resplit = col(certified, "replicate") + 1        # files count from 0
    b.plot(resplit, average, "o", color=BLUE, ms=4.5)
    level(b, 0.10, "10%\nbudget", at="outside", ls=":")
    level(b, 0.05, "5%\nbudget", at="outside")
    b.set(ylim=(0, 0.118), ylabel="Certified\naverage")
    b.tick_params(labelbottom=False)
    panel(b, "b", "Certified average on held-out hospitals, 10% budget")

    c.vlines(resplit, 0, above, color=ORANGE, lw=1.2)
    c.plot(resplit, above, "s", color=ORANGE, ms=4.5, clip_on=False, zorder=3)
    c.set(ylim=(0, 0.1), xlabel="Re-split", ylabel="Share of\nhospitals")
    c.set_xticks([1, 5, 10, 15, 20])
    panel(c, "c", "Held-out hospitals with error above 10%")
    return fig


def fig3():
    """EICU_hospital_summary.json: hospital pools at the 10% budget, grouped
    by size so that nothing drawn belongs to one hospital."""
    with open(DATA / "EICU_hospital_summary.json",
              encoding="utf-8") as f:
        doc = json.load(f)
    d = doc["budgets"]["0.1"]
    bands = d["by_size"]
    q = d["answered_error"]
    check("pools reached", (d["n_pools_certified"], doc["n_pools"]), (477, 480))
    check("hospitals in the pools", d["n_hospitals_certified"], 184)
    check("pools above 10%", d["n_above_budget"], 13)
    check("hospitals above 10%", d["n_hospitals_above_budget"], 6)
    check("clear exceedances", d["n_clearly_above"], 7)
    check("hospitals clearly above", d["n_hospitals_clearly_above"], 2)
    check("pools above 20%", sum(b["n_above_twice_budget"] for b in bands), 3)
    check("clear exceedances by size",
          [b["n_clearly_above"] for b in bands], [0, 7, 0, 0, 0])
    check("fewest hospitals in a group", min(b["n_hospitals"] for b in bands), 27)
    check("median error", q["p50"], "0.0448")
    check("10th percentile of error", q["p10"], "0.0188")
    check("90th percentile of error", q["p90"], "0.0776")

    fig, (a, b) = plt.subplots(1, 2, figsize=(WIDTH, 3.2), layout="constrained")
    x = np.arange(len(bands))
    for ax, key in ((a, "answered_error"), (b, "answered_fraction")):
        p = {k: np.array([g[key][k] for g in bands])
             for k in ("p10", "p25", "p50", "p75", "p90")}
        ax.vlines(x, p["p10"], p["p90"], color=BLUE, lw=1.2)
        ax.bar(x, p["p75"] - p["p25"], bottom=p["p25"], width=0.5,
               facecolor=PALE_BLUE, edgecolor=BLUE, lw=0.8, zorder=2)
        ax.hlines(p["p50"], x - 0.25, x + 0.25, color="black", lw=1.6, zorder=3)
        ax.set_xticks(x, [g["records"].replace(" to ", "\u2013")
                          .replace("1000 or more", "1,000+") for g in bands])
        ax.set(xlabel="Records in the held-out hospital pool",
               xlim=(-0.6, len(bands) - 0.4))
    level(a, 0.10, "10% budget")
    for i, g in enumerate(bands):
        a.text(i, 0.172, f"{g['n_pools']}\n{g['n_above_budget']}\n"
               f"{g['n_clearly_above']}", ha="center", va="top", fontsize=7,
               linespacing=1.35)
    a.text(-0.72, 0.172, "pools\nabove 10%\nclearly above", ha="right",
           va="top", fontsize=7, linespacing=1.35)
    a.set(ylim=(0, 0.175), ylabel="Error among answered stays")
    a.set_yticks([0, 0.05, 0.10])
    b.set(ylim=(0.6, 1.005), ylabel="Answered fraction")
    panel(a, "a", "Error")
    panel(b, "b", "Answered fraction")
    return fig


PREDICTORS = {       # eICU column -> plain name, after the eICU documentation
    "aps_motor": "Glasgow Coma Scale, motor",
    "aps_eyes": "Glasgow Coma Scale, eyes",
    "aps_fio2": "Inspired oxygen fraction",
    "aps_ph": "Arterial pH",
    "aps_pco2": "Arterial carbon dioxide",
    "aps_temperature": "Temperature",
    "aps_albumin": "Serum albumin",
    "aps_intubated": "Intubated at worst blood gas",
    "apv_oobintubday1": "Intubated at any time, day 1",
    "apv_oobventday1": "Ventilated at any time, day 1",
    "aps_heartrate__missing": "Heart rate not recorded",
    "unitstaytype=stepdown/other": "Step-down or other unit stay",
}


def fig_s1():
    """EICU_diagnostics.json: the ten largest contribution gaps per re-split."""
    doc = json.loads((DATA / "EICU_diagnostics.json").read_text(encoding="utf-8"))
    block = doc["abstention_gap_ranking"]            # 10% budget only
    ranking = [block[f"replicate{r}_alpha0.1"]["ranking"] for r in range(20)]
    gaps, top = {}, {}
    for j, ranked in enumerate(ranking):
        for rank, r in enumerate(ranked, 1):
            gaps.setdefault(r["feature"], []).append(r["gap"])
            if rank <= 3:
                top.setdefault(r["feature"], {})[j] = (rank, r["gap"] > 0)
    check("rankings", len(block), 20)
    check("motor score first", [v[0] for v in top["aps_motor"].values()], [1] * 20)
    check("motor score mean gap", np.mean(gaps["aps_motor"]), "-0.31")

    fig, (a, b) = plt.subplots(2, 1, figsize=(WIDTH, 5.5), layout="constrained",
                               height_ratios=[10, 9.5])
    leading = sorted(gaps, key=lambda f: (-len(gaps[f]), np.mean(gaps[f])))[:10]
    for y, f in enumerate(leading):
        a.plot(gaps[f], [y] * len(gaps[f]), "-o", color=BLUE, lw=0.6, ms=3.5,
               mfc="none", mew=0.7)
        a.plot([np.mean(gaps[f])], [y], "D", color="black", ms=5)
        a.text(1.05, y, len(gaps[f]), va="center_baseline", ha="center",
               transform=a.get_yaxis_transform())
    a.text(1.05, -0.75, "re-splits", va="bottom", ha="center",
           transform=a.get_yaxis_transform())
    a.axvline(0, color="black", lw=0.8, ls="--")
    a.set(ylim=(9.6, -0.6), xlim=(-0.48, 0.02),
          xlabel="Mean absolute contribution, answered minus deferred (logit units)")
    a.set_yticks(range(10), [PREDICTORS[f] for f in leading])
    panel(a, "a", "Contribution gap of ten leading predictors")

    members = sorted(top, key=lambda f: (-len(top[f]), np.mean(gaps[f])))
    shade = {1: BLUE, 2: PALE_BLUE, 3: "#EAF2F8"}
    for y, f in enumerate(members):
        for j, (rank, positive) in top[f].items():
            b.add_patch(plt.Rectangle(
                (j + 0.54, y - 0.46), 0.92, 0.92, fc=shade[rank],
                ec="black" if positive else GREY, lw=1.5 if positive else 0.4))
            b.text(j + 1, y, f"{rank}+" if positive else rank, ha="center",
                   va="center_baseline", color="white" if rank == 1 else "black")
        b.text(1.05, y, len(top[f]), va="center_baseline", ha="center",
               transform=b.get_yaxis_transform())
    b.text(1.05, -0.75, "re-splits", va="bottom", ha="center",
           transform=b.get_yaxis_transform())
    b.set(xlim=(0.4, 20.6), ylim=(len(members) - 0.4, -0.6), xlabel="Re-split")
    b.set_xticks([1, 5, 10, 15, 20])
    b.set_yticks(range(len(members)), [PREDICTORS[f] for f in members])
    panel(b, "b", "Three leading predictors per re-split, by rank")
    return fig


def fig_s2():
    """EICU_reliability_panel.json: calibration curves and Brier differences."""
    doc = json.loads((DATA / "EICU_reliability_panel.json").read_text(encoding="utf-8"))
    panels = sorted(doc["panels"], key=lambda p: p["replicate"])
    brier = [p["brier"]["reference"] for p in panels]
    diff = np.array([r["brier_difference"] for r in brier])
    lo, hi = (np.array([r["ci"]["brier_difference"][end] for r in brier])
              for end in ("lo", "hi"))
    check("panels, intervals",
          (len(panels), sum(r["ci"]["brier_difference"] is not None for r in brier)), (20, 20))
    check("published split, stays with APACHE-IVa", brier[0]["n_available"], 10404)
    check("published split, Brier difference", diff[0], "0.000975")
    check("published split, lower limit", lo[0], "0.000136")
    check("published split, upper limit", hi[0], "0.001684")
    for scope, mean, published in (("answered", "0.0065", "0.004757"),
                                   ("declined", "0.0305", "0.022430")):
        error = [p["ece"][scope]["ece"] for p in panels]
        check(f"calibration error, {scope}, mean", np.mean(error), mean)
        check(f"calibration error, {scope}, published", error[0], published)

    fig, (a, b) = plt.subplots(1, 2, figsize=(WIDTH, 3.3), layout="constrained")
    a.plot([0, 1], [0, 1], color="black", ls=":", lw=0.9)
    a.text(0.91, 0.95, "perfect calibration", ha="right", va="center")
    for scope, name, style, colour in (("answered", "answered", "o-", BLUE),
                                       ("declined", "deferred", "s--", ORANGE)):
        for i, p in enumerate(panels):
            bins = [r for r in p["reliability"][scope] if r["observed"] is not None]
            x = [r["mean_predicted"] for r in bins]
            y = [r["observed"] for r in bins]
            if i == 0:
                a.plot(x, y, style, color=colour, ms=4.5, zorder=3, clip_on=False,
                       label=f"{name}, published split")
            else:
                a.plot(x, y, style[0], color=colour, ms=2.6, mfc="none", mew=0.5,
                       label=f"{name}, other re-splits" if i == 1 else None)
    a.set(xlim=(0, 1), ylim=(0, 1), xlabel="Mean predicted risk of death",
          ylabel="Observed death rate")
    panel(a, "a", "Calibration")

    resplit = np.arange(1, 21)
    # a percentile interval need not contain its point estimate: clamp at zero
    bars = np.maximum([diff - lo, hi - diff], 0)
    b.errorbar(resplit[1:], diff[1:], bars[:, 1:], fmt="o", color=GREY, ms=4,
               mfc="white", capsize=2, lw=0.9, label="other re-splits")
    b.errorbar(resplit[:1], diff[:1], bars[:, :1], fmt="o", color="black", ms=4.5,
               capsize=2, lw=1.2, label="published split")
    b.axhline(0, color="black", lw=0.8, ls="--")
    b.set(xlabel="Re-split", ylabel="Brier score, APACHE-IVa minus model")
    b.set_xticks([1, 5, 10, 15, 20])
    panel(b, "b", "Paired Brier difference")
    for ax in (a, b):
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.17), ncol=2,
                  columnspacing=1, handletextpad=0.4, fontsize=7)
    fig.suptitle("Post hoc and descriptive; certifies nothing", fontsize=7.5)
    return fig


# ---- simulation ------------------------------------------------------------

def fig4():
    """E8_comparators.csv, E8_noise.csv, E8_heads.csv."""
    hospitals = [60, 100, 150, 208, 300, 400]
    bounds = (("wsr", "Betting test\n(finite-sample)"),
              ("hoeffding", "Hoeffding\n(finite-sample)"),
              ("mpeb", "Empirical\nBernstein\n(finite-sample)"),
              ("t", "Student-t\n(asymptotic)"),
              ("site_boot", "Hospital\nbootstrap\n(asymptotic)"))
    runs = rows("E8_comparators")
    rate = {(m, al): [share([r for r in runs if (r["method"], r["alpha"], r["n_sites"])
                             == (m, al, str(n))], "certified") for n in hospitals]
            for m, _ in bounds for al in ("0.1", "0.05")}
    exceed = {(m, al): share([r for r in true(runs, "certified")
                              if (r["method"], r["alpha"]) == (m, al)], "rm_exceed")
              for m, _ in bounds for al in ("0.1", "0.05")}
    check("draws per point", len(runs), 200 * 6 * 5 * 2)
    check("betting test, 10%", rate["wsr", "0.1"], [0, 0, 1, 1, 1, 1])
    check("betting test, 5%", rate["wsr", "0.05"], [0, 0, 0, 0, 56 / 200, 1])
    check("empirical Bernstein, 10%", rate["mpeb", "0.1"], [0, 0, 0, 0, 0, 1])
    check("empirical Bernstein, 5%", rate["mpeb", "0.05"], [0] * 6)
    for al in ("0.1", "0.05"):
        check("Hoeffding", rate["hoeffding", al], [0] * 6)
        check("Student-t", rate["t", al], [1] * 6)
        check("hospital bootstrap", rate["site_boot", al], [1] * 6)
        check("betting test, exceedance", exceed["wsr", al], 0)
    check("bootstrap exceedance, 5%", exceed["site_boot", "0.05"], "0.049")
    check("Student-t exceedance, 5%", exceed["t", "0.05"], "0.051")

    noise = ["0.01", "0.02", "0.03", "0.035", "0.04"]
    by_noise = [rows("E8_noise", eta=e, alpha="0.1") for e in noise]
    noise_rate = [share(d, "certified") for d in by_noise]
    noise_exceed = [share(true(d, "certified"), "rm_exceed") for d in by_noise]
    check("draws per noise level", [len(d) for d in by_noise], [300] * 5)
    check("certify rate, least noise", noise_rate[0], "1.0")
    check("certify rate, most noise", noise_rate[-1], "0.02")
    check("exceedance under noise", noise_exceed, [0] * 5)

    by_model = [rows("E8_heads", head=h, alpha="0.1")
                for h in ("linear", "gbm", "degraded")]
    model_rate = [share(d, "certified") for d in by_model]
    model_answered = [col(true(d, "certified"), "coverage").mean() for d in by_model]
    check("draws per model", [len(d) for d in by_model], [200] * 3)
    check("certify rate by model", model_rate, [1, 1, 1])
    check("exceedance by model",
          [share(true(d, "certified"), "rm_exceed") for d in by_model], [0] * 3)
    check("answered fraction, logistic", model_answered[0], "0.98")
    check("answered fraction, predictor-denied", model_answered[2], "0.88")

    fig = plt.figure(figsize=(WIDTH, 4.7), layout="constrained")
    upper, lower = fig.subfigures(2, 1, height_ratios=[1, 1.15])
    axes = upper.subplots(1, 5, sharey=True)
    for ax, (m, name) in zip(axes, bounds):
        # the open square surrounds the dot wherever the two budgets coincide
        ax.plot(hospitals, rate[m, "0.1"], "-o", color=BLUE, ms=3, zorder=3,
                clip_on=False, label="10% budget")
        ax.plot(hospitals, rate[m, "0.05"], "--s", color=ORANGE, ms=5.5, lw=1, zorder=3,
                mfc="none", clip_on=False, label="5% budget")
        ax.set_title(name, fontsize=7.5)
        ax.set(xlim=(30, 420), ylim=(0, 1))
        ax.set_xticks([100, 200, 300, 400])
    axes[0].set_ylabel("Certify rate")
    axes[2].set_xlabel("Simulated hospitals in total (40% calibrate)")
    upper.suptitle(r"$\bf{a}$  Alternative bounds", x=0.07, ha="left", fontsize=8)
    upper.legend(*axes[0].get_legend_handles_labels(), ncol=2,
                 loc="outside lower center")

    b, c = lower.subplots(1, 2)
    x = [float(e) for e in noise]
    b.plot(x, noise_rate, "-o", color=BLUE, ms=4.5, clip_on=False)
    b.plot(x, noise_exceed, "--s", color=ORANGE, ms=6, mfc="none", clip_on=False)
    b.text(0.0305, 0.80, "certify rate", ha="right")
    b.text(0.0095, -0.05, "share of certificates above budget", va="top")
    level(b, TOLERANCE, "permitted 5%", at="left")
    b.set(xlim=(0.009, 0.041), ylim=(-0.14, 1.05), xlabel="Label-noise rate",
          ylabel="Rate")
    b.set_xticks([0.01, 0.02, 0.03, 0.04])
    b.set_yticks(np.arange(0, 1.01, 0.2))
    panel(b, "b", "Label noise, 10% budget")

    place = np.arange(3)
    for dx, height, kw, name in (
            (-0.19, model_rate, dict(color=BLUE), "certify rate"),
            (0.19, model_answered, dict(color="white", edgecolor=ORANGE,
                                        hatch="////"), "mean answered fraction")):
        c.bar(place + dx, height, 0.34, label=name, **kw)
        for i, h in enumerate(height):
            c.text(i + dx, h + 0.015, f"{h:.2f}", ha="center", fontsize=7)
    c.set(ylim=(0, 1.1), ylabel="Rate or fraction")
    c.set_yticks(np.arange(0, 1.01, 0.2))
    c.set_xticks(place, ["logistic\n", "gradient-\nboosted", "predictor-\ndenied"])
    c.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2,
             columnspacing=1)
    panel(c, "c", "Model, 10% budget")
    return fig


def fig_s3():
    """E1_validity.csv: the validity check at three heterogeneity scales."""
    default = true(rows("E1_validity", s_u="0.5", alpha="0.1"), "certified")
    check("certificates, 5%",
          len(true(rows("E1_validity", s_u="0.5", alpha="0.05"), "certified")), 0)
    check("certificates, 10%", len(default), 200)
    check("certificates with R_M above 10%", len(true(default, "rm_exceed")), 0)
    check("draws with realised error above 10%", len(true(default, "exceed")), 16)
    check("mean answered fraction", np.mean([float(r["coverage"]) for r in default]),
          "0.9828")
    check("mean R_M", col(default, "rm_fresh").mean(), "0.0567")

    observed, reference = [], []
    for lo, hi in SIZE_BINS:
        group = [r for r in default if lo <= int(r["n_answered"]) < hi]
        observed.append(share(group, "exceed"))
        reference.append(np.mean([exceedance_reference(int(r["n_answered"]), 0.10)
                                  for r in group]))
    check("observed, 100 to under 300 cases", observed[2], "0.0556")
    check("reference, 100 to under 300 cases", reference[2], "0.4838")

    scales = ["0.5", "1.0", "2.0"]
    certs = [true(rows("E1_validity", s_u=s, alpha="0.1"), "certified") for s in scales]
    average_above = [share(d, "rm_exceed") for d in certs]
    one_above = [share(d, "hard") for d in certs]
    check("R_M above budget, by scale", average_above, [0, 0, 0])
    for value, quoted in zip(one_above, ("0.02", "0.10", "0.095")):
        check("one hospital clearly above, by scale", value, quoted)
    for d, quoted in zip(certs, ("0.055", "0.1285", "0.1634")):
        check("mean share of hospitals above", col(d, "per_site_exceed_frac").mean(),
              quoted)

    fig, (a, b, c) = plt.subplots(1, 3, figsize=(WIDTH, 2.8), layout="constrained",
                                  width_ratios=[1, 1.45, 1.3])
    a.plot([1], [share(default, "rm_exceed")], "o", color=BLUE, ms=5, clip_on=False,
           zorder=3)
    a.text(1, 0.003, "0 of 200", ha="center", va="bottom")
    a.text(0, 0.003, "none\nissued", ha="center", va="bottom")
    level(a, TOLERANCE, "permitted 5%")
    a.set(xlim=(-0.5, 1.5), ylim=(0, 0.12), xlabel="Budget",
          ylabel="Share of certificates above budget")
    a.set_xticks([0, 1], ["5%", "10%"])
    panel(a, "a", "Certified average")

    b.plot(range(4), reference, "--s", color=GREY, ms=4.5, mfc="white")
    b.plot(range(4), observed, "-o", color=BLUE, ms=4.5, clip_on=False, zorder=3)
    b.text(1.5, 0.505, "binomial reference", ha="center", va="bottom")
    b.text(1.5, 0.14, "observed", ha="center", va="bottom")
    b.set(ylim=(0, 0.6), xlim=(-0.3, 3.3), xlabel="Answered cases at the hospital",
          ylabel="Share of draws with error above 10%")
    b.set_xticks(range(4), ["under\n30", "30 to\n99", "100 to\n299", "300 or\nmore"])
    panel(b, "b", "One fresh hospital")

    x = [float(s) for s in scales]
    c.plot(x, one_above, "--s", color=ORANGE, ms=4.5)
    c.plot(x, average_above, "-o", color=BLUE, ms=4.5, clip_on=False, zorder=3)
    c.text(1.52, 0.103, "one hospital, clearly\nabove (diagnostic)", ha="center",
           va="bottom")
    c.text(1.25, 0.004, "certified average", ha="center", va="bottom")
    level(c, TOLERANCE, "permitted 5%")
    c.set(ylim=(0, 0.12), xlim=(0.4, 2.1), xlabel="Heterogeneity scale",
          ylabel="Share above 10% budget")
    c.set_xticks(x)
    panel(c, "c", "By heterogeneity")
    return fig


def fig_s4():
    """E3_concept_shift.csv: a changed predictor-outcome relation."""
    five = rows("E3_concept_shift", alpha="0.05")
    ten = rows("E3_concept_shift", alpha="0.1")
    clearly = share(true(ten, "certified"), "hard")
    check("certificates", (len(true(five, "certified")), len(true(ten, "certified"))),
          (0, 200))
    check("fresh hospital clearly above 10%", clearly, "0.700")
    check("certificates with R_M above 10%", share(ten, "rm_exceed"), 1)
    check("threshold set by the secondary mode",
          sum(r["deploy_mode"] == "bbse" for r in ten), 8)

    fig, ax = plt.subplots(figsize=(WIDTH, 1.5), layout="constrained")
    ax.barh([1], [clearly], 0.55, color=ORANGE)
    ax.text(clearly + 0.01, 1, f"{clearly:.3f}", va="center")
    ax.text(TOLERANCE + 0.01, 0, "no certificate issued", va="center")
    ax.axvline(TOLERANCE, color="black", ls="--", lw=0.8)
    ax.text(TOLERANCE + 0.01, 1.52, "5%, for reference only", va="center")
    ax.set(xlim=(0, 1), ylim=(-0.5, 1.75),
           xlabel="Share of draws whose fresh hospital clearly exceeded the budget")
    ax.set_yticks([0, 1], ["5% budget", "10% budget"])
    return fig


def fig_s5():
    """E7_comparator.csv: hospital-level against record-level test."""
    units = [(s, u) for s in ("0.5", "2.0") for u in ("site", "record")]
    runs = {(al, s, u): rows("E7_comparator", alpha=al, s_u=s, unit=u)
            for al in ("0.05", "0.1") for s, u in units}
    certs = {k: true(d, "certified") for k, d in runs.items()}
    count = {k: (len(true(d, "rm_exceed")), len(d)) for k, d in certs.items()}
    check("draws per setting", {len(d) for d in runs.values()}, {200})
    check("5%, hospital-level, scale 0.5", count["0.05", "0.5", "site"], (0, 0))
    check("5%, hospital-level, scale 2.0", count["0.05", "2.0", "site"], (0, 0))
    check("5%, record-level, scale 0.5", count["0.05", "0.5", "record"], (7, 200))
    check("5%, record-level, scale 2.0", count["0.05", "2.0", "record"], (19, 198))
    check("certify rate, scale 2.0", share(runs["0.05", "2.0", "record"], "certified"),
          "0.99")
    check("exceedance, scale 0.5", share(certs["0.05", "0.5", "record"], "rm_exceed"),
          "0.035")
    check("exceedance, scale 2.0", share(certs["0.05", "2.0", "record"], "rm_exceed"),
          "0.096")

    fig, axes = plt.subplots(1, 2, figsize=(WIDTH, 3.1), layout="constrained",
                             sharey=True)
    place = np.array([0, 1, 2.3, 3.3])
    for ax, al, letter, title in zip(axes, ("0.05", "0.1"), "ab",
                                     ("5% budget", "10% budget")):
        for dx, data, key, kw, name in (
                (-0.2, runs, "certified", dict(color=PALE_BLUE, edgecolor=BLUE),
                 "certify rate"),
                (0.2, certs, "rm_exceed", dict(color=ORANGE, edgecolor="black",
                                               hatch="////"),
                 "share of certificates above budget")):
            height = [share(data[al, s, u], key) for s, u in units]
            ax.bar(place + dx, height, 0.36, lw=0.6, label=name, **kw)
            for x, h, issued in zip(place, height, (certs[al, s, u] for s, u in units)):
                if issued:          # value above its bar, clear of the 5% line
                    ax.text(x + (0.04 if dx > 0 else dx), 0.01 + max(h, TOLERANCE),
                            round(h, 3), ha="left" if dx > 0 else "center",
                            va="bottom", fontsize=7)
                elif dx > 0:
                    ax.text(x, 0.01 + TOLERANCE, "none\nissued", ha="center",
                            va="bottom", fontsize=7)
        level(ax, TOLERANCE, "permitted\n5%", at="outside")
        ax.set(xlim=(-0.5, 3.8), ylim=(0, 1.1))
        ax.set_xticks(place, ["hospital-\nlevel", "record-\nlevel"] * 2)
        for x, s in ((0.5, "0.5"), (2.8, "2.0")):
            ax.text(x, -0.2, f"heterogeneity\nscale {s}", ha="center", va="top",
                    transform=ax.get_xaxis_transform())
        panel(ax, letter, title)
    axes[0].set_ylabel("Rate")
    fig.legend(*axes[0].get_legend_handles_labels(), ncol=2,
               loc="outside lower center")
    return fig


FIGURES = {"Fig2": fig2, "Fig3": fig3, "Fig4": fig4, "FigS1": fig_s1,
           "FigS2": fig_s2, "FigS3": fig_s3, "FigS4": fig_s4, "FigS5": fig_s5}


def render_all(outdir, font=None):
    """Draw every figure into outdir; return {figure id: path of its PDF}."""
    outdir = Path(outdir).resolve()
    if outdir.is_relative_to(ROOT / "experiments"):
        raise SystemExit("refusing to write inside experiments/")
    outdir.mkdir(parents=True, exist_ok=True)
    paths = {}
    with matplotlib.rc_context():
        matplotlib.rcdefaults()                      # ignore personal settings
        matplotlib.rcParams.update(STYLE)
        if font:
            matplotlib.rcParams.update({
                "font.family": font, "mathtext.fontset": "custom",
                "mathtext.rm": font, "mathtext.it": f"{font}:italic",
                "mathtext.bf": f"{font}:bold"})
        for name, draw in FIGURES.items():
            fig = draw()
            paths[name] = outdir / f"{name}.pdf"
            fig.savefig(paths[name], metadata={"CreationDate": None})
            fig.savefig(paths[name].with_suffix(".png"), dpi=300)
            plt.close(fig)
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", required=True, help="directory to write into")
    parser.add_argument("--font", help="lettering other than DejaVu Sans")
    args = parser.parse_args()
    for name, path in render_all(args.out, args.font).items():
        print(name, path)
