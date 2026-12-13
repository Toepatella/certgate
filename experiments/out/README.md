# Saved results

Every number in the paper follows from these files; `python -m experiments.paper_numbers` checks it. The scripts
that wrote them refuse to write here again.

| File | Written by |
|---|---|
| `E1` to `E8` `.csv` | `run_synthetic` |
| `boundary_level.csv` | `boundary_level` |
| `label_shift_intervals.csv` | `label_shift_intervals` |
| `EICU_*` except those below | `run_eicu`, 20 re-splits |
| `EICU_preflight.json` | `run_eicu --preflight` |
| `EICU_sens_*.csv` | `run_eicu --arm apache-complete`, 20 re-splits |
| `EICU_margin_exact.csv` | `eicu_margin` |
| `predictions.md` | `settle_predictions` |

**History.** The certified run was made on 31 July 2026; a repeat on 10 August gave the same numbers, and
`EICU_certificate.json` is from it. Added later, and post hoc: the calibration panel, `EICU_subgroups.csv`, the share of
stays ending before hour 24 in `EICU_preflight.json`, and the scores in `EICU_comparator.csv` other than APACHE-IVa's
among answered stays. In December 2026 the eICU code was rewritten to be shorter. The new code gives every value here
exactly, over all 20 re-splits and in the sensitivity arm, and fields that the paper does not use were dropped.

**Correction.** The share of deaths among answered stays that the label-shift mode implies was computed with the wrong
prior until October 2026. `bbse_true_class` in `EICU_certificate.json` still holds the old value, 0.0307. The right one is
0.0323, and today's code gives it. No certified result and no number in the paper uses it.

**Masked for privacy.** On 12 December 2026, hospital-level rows were removed and counts of 1 to 10 patients masked; the
rule is at the top of `experiments/release_rule.py`. Some subgroup rates are masked too, so part of Table 3 can be
recomputed only with access to eICU: `run_eicu --private-out DIR` writes the full subgroup table, and
`paper_numbers --subgroups DIR/EICU_subgroups.csv` checks it.
