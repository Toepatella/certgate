"""Score the predictions and failure criteria set before the eICU data were read.

    python -m experiments.settle_predictions --out DIR

The protocol (EICU-PROTOCOL.md, section 9) fixed the predictions; the data
check copied them into EICU_preflight.json before any certificate existed. This
script, written afterwards, scores each one clause by clause from the saved
results and writes predictions.md, the basis of Table S6. The failure criteria
(section 10) are checked the same way.

How a verdict is reached. A quantity that exists once per re-split is scored on
the majority of the twenty. A prediction holds if every clause holds, fails if
its main clause fails, and holds in part if only another clause fails. P3 names
its own rule in the protocol: it fails only if the label-shift mode certifies
something the main walk does not, so its other clause is reported but does not
decide.
"""

import argparse
import collections
import os

import numpy as np

from experiments.common import output_dir, read_csv, read_json
from experiments.release_rule import outcome_rows

N = 20                                              # re-splits


def majority(k):
    return k > N / 2


def p1(strict, loose):
    yes = sum(r["certified"] == "True" for r in loose)
    no = sum(r["certified"] != "True" for r in strict)
    return [("10% budget certified", ">= 15 of 20 re-splits", f"{yes} of {N}",
             yes >= 15),
            ("5% budget not certified", ">= 15 of 20 re-splits", f"{no} of {N}",
             no >= 15)]


def p2(loose):
    share = [float(r["per_site_exceed_frac"]) for r in loose]
    inside = sum(0.05 <= v <= 0.30 for v in share)
    above = sum(v > 0.02 for v in share)
    return [("share of held-out hospitals above the budget", "0.05 to 0.30",
             f"inside on {inside} of {N} re-splits; mean {np.mean(share):.4f}",
             majority(inside)),
            ("the same share", "above 0.02",
             f"{above} of {N} re-splits", majority(above))]


def label_shift_reason(row):
    """Why the label-shift mode issued nothing on this pool. None means that
    it did certify. Cells read "mode:reason", joined by "|"; a certified row
    lists only the modes that do not back its threshold."""
    cell = row.get("reason") or row.get("decline_reason") or ""
    if "pool-too-small" in cell:
        return "pool-too-small"
    reasons = dict(part.split(":", 1) for part in cell.split("|") if ":" in part)
    reason = reasons.get("bbse")
    return None if reason in (None, "certified-not-covering") else reason


def p3(pooled, pools):
    issued = sum(label_shift_reason(r) is None for r in pooled + pools)
    modal = 0
    for rep in range(N):
        rows = [r for r in pooled + pools
                if r["replicate"] == str(rep) and r["alpha"] == "0.1"]
        reasons = collections.Counter(label_shift_reason(r) for r in rows)
        reasons.pop("pool-too-small", None)
        modal += reasons.most_common(1)[0][0] in ("bbse-misspecified",
                                                  "bbse-ill-conditioned")
    return [("certificates from the label-shift mode", "none",
             f"{issued} over {len(pooled + pools) // 2} pools at both budgets",
             issued == 0),
            ("its most common reason for declining", "misspecified or "
             "ill-conditioned (does not decide)", f"{modal} of {N} re-splits",
             majority(modal))]


def apache_absence(feature):
    return feature in ("aps_present", "apv_present") or (
        feature.startswith(("aps_", "apv_")) and feature.endswith("__missing"))


def p4(diagnostics):
    hits = [[f for f in ranking["ranking"][:3] if apache_absence(f["feature"])]
            for ranking in diagnostics["abstention_gap_ranking"].values()]
    k = sum(bool(h) for h in hits)
    leakward = sum(f["gap"] < 0 for h in hits for f in h)
    return [("an APACHE-absence indicator among the three leading predictors "
             "of deferral", "every re-split",
             f"{k} of {N}, {leakward} of them in the direction of a leak",
             majority(k))]


def p5(pools):
    counts = [sum(r["replicate"] == str(rep) and r["alpha"] == "0.1"
                  and r["reason"] == "pool-too-small" for r in pools)
              for rep in range(N)]
    inside = sum(1 <= c <= 6 for c in counts)
    return [("held-out hospitals refused as too small", "1 to 6 of 24",
             f"inside on {inside} of {N} re-splits; {sum(counts)} of "
             f"{N * 24} pools in all", majority(inside))]


def p6(loose):
    mean = np.mean([float(r["coverage"]) for r in loose])
    return [("mean answered fraction", "0.60 to 0.95", f"{mean:.4f}",
             0.60 <= mean <= 0.95)]


def p7(flow):
    cohort, linked = flow["primary-cohort"], flow["apache-result-linked"]
    stays, sites = int(cohort["n_stays"]), int(cohort["n_sites"])
    return [("stays in the cohort", "130,000 to 175,000", f"{stays:,}",
             130_000 <= stays <= 175_000),
            ("hospitals in the cohort", "208", str(sites), sites == 208),
            ("hospitals with APACHE results", "at most 195", linked["n_sites"],
             int(linked["n_sites"]) <= 195)]


def settle():
    """{prediction: (verdict, clauses)}; the main clause comes first."""
    pooled = read_csv("out/EICU_pooled.csv")
    strict = [r for r in pooled if r["alpha"] == "0.05"]
    loose = [r for r in pooled if r["alpha"] == "0.1"]
    pools = outcome_rows(read_json("out/EICU_hospital_summary.json"))
    flow = {r["step"]: r for r in read_csv("out/EICU_attrition.csv")}
    clauses = dict(P1=p1(strict, loose), P2=p2(loose), P3=p3(pooled, pools),
                   P4=p4(read_json("out/EICU_diagnostics.json")), P5=p5(pools),
                   P6=p6(loose), P7=p7(flow))
    out = {}
    for name, rows in clauses.items():
        met = [c[3] for c in rows]
        verdict = ("held" if all(met) or (name == "P3" and met[0]) else
                   "held in part" if met[0] else "failed")
        out[name] = verdict, rows
    return out


def failure_criteria():
    """[(criterion, when it fires, observed, fired)]"""
    pooled = read_csv("out/EICU_pooled.csv")
    issued = [r for r in pooled if r["certified"] == "True"]
    loose = [r for r in issued if r["alpha"] == "0.1"]
    above = sum(r["rm_exceed"] == "True" for r in loose)
    answered = np.mean([float(r["coverage"]) for r in loose]) if loose else 0.0
    auc = max(float(r["head_auc_oos"]) for r in pooled)
    drop = max(float(r["ablation_drop"]) for r in pooled)
    too_good = [r for r in issued if r["alpha"] == "0.05"
                and float(r["coverage"]) > 0.90 and float(r["rm_fresh"]) < 0.01]
    sites = int(read_csv("out/EICU_attrition.csv", step="primary-cohort")[0]
                ["n_sites"])
    return [
        ("validity", "R_M above the 10% budget on more than 5% of certified "
         "re-splits", f"{above} of {len(loose)}", above > 0.05 * len(loose)),
        ("feasibility", "no budget certified, or fewer than 20% of stays "
         "answered", f"10% on {len(loose)} of {N}; {answered:.3f} answered",
         not loose or answered < 0.20),
        ("leak", "AUC above 0.90 on calibration hospitals; more than 0.05 of it "
         "lost without the missingness columns; or the 5% budget certified with "
         "over 90% answered and R_M below 1%",
         f"highest AUC {auc:.3f}; largest loss {drop:.4f}; {len(too_good)} such "
         f"certificates", auc > 0.90 or drop > 0.05 or bool(too_good)),
        ("population", "fewer than 200 hospitals", str(sites), sites < 200)]


def report(settled):
    wording = read_json("out/EICU_preflight.json")["predictions"]
    lines = ["# The seven eICU predictions, scored", "",
             "Scored after the data were read, from the saved results. It "
             "changes no certified number.", ""]
    for name, (verdict, rows) in settled.items():
        lines += [f"## {name}: {verdict}", "", f"> {wording[name]}", "",
                  "| Clause | Predicted | Observed | Met |", "|---|---|---|---|"]
        lines += [f"| {c} | {want} | {got} | {'yes' if ok else 'no'} |"
                  for c, want, got, ok in rows]
        lines.append("")
    lines += ["## Failure criteria", "", "| Criterion | Fires when | Observed "
              "| Fired |", "|---|---|---|---|"]
    lines += [f"| {c} | {when} | {got} | {'yes' if fired else 'no'} |"
              for c, when, got, fired in failure_criteria()]
    lines += ["", "The remaining criterion, protocol integrity, is that the run "
              "breaks no rule: run_eicu stops without writing a certificate if "
              "it does.", "", "P2's quoted wording compares with the wrong simulation number: "
              "0.02 and 0.10 are rates of single hospitals clearly exceeding "
              "the budget. The matching share was 0.055 in the simulation. "
              "The protocol carries a dated erratum; the verdict is the same.",
              ""]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    out = output_dir(ap.parse_args(argv).out)
    text = report(settle())
    with open(os.path.join(out, "predictions.md"), "w", encoding="utf-8",
              newline="\n") as fh:
        fh.write(text)
    print(text)


if __name__ == "__main__":
    main()
