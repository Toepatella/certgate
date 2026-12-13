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

**Added after the first run.** The certified run was made on 31 July 2026; a repeat on 10 August gave the same numbers,
and `EICU_certificate.json` is from it. A third run on 5 September gave the same values and added fields, all post hoc: seven columns in `EICU_comparator.csv`
from `head_auc_pool` on, the whole of `EICU_subgroups.csv`, `los_under_24h` and `top_driver_coef_rank` in
`EICU_diagnostics.json`, and `los_window` in `EICU_preflight.json`.

**Correction.** The share of deaths among answered stays that the label-shift mode implies was computed with the wrong
prior until October 2026. `bbse_true_class` in `EICU_certificate.json` (0.0307 on the published split) and
`bbse_implied_positive_fraction` in `EICU_diagnostics.json` still hold the old values. The right ones (0.0323 on the
published split) are in `EICU_composition_corrected.csv`, and today's code gives them. No certified result and no
number in the paper uses either.

**Masked for privacy.** On 12 December 2026, hospital-level rows were removed and counts of 1 to 10 patients masked; the
rule is at the top of `experiments/release_rule.py`. Some subgroup rates are masked too, so part of Table 3 can be
recomputed only with access to eICU: `run_eicu --private-out DIR` writes the full subgroup table, and
`paper_numbers --subgroups DIR/EICU_subgroups.csv` checks it.
