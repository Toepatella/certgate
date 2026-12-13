# The seven eICU predictions, scored

Scored after the data were read, from the saved results. It changes no certified number.

## P1: held

> At 208 hospitals (75 calibration sites), alpha = 0.10 certifies on the pooled arm and alpha = 0.05 does not, in >= 15 of the 20 replicates. Basis: E4's synthetic frontier -- alpha=0.10 certifies from ~150 sites, alpha=0.05 first appears ~300 and is reliable only by 400.

| Clause | Predicted | Observed | Met |
|---|---|---|---|
| 10% budget certified | >= 15 of 20 re-splits | 20 of 20 | yes |
| 5% budget not certified | >= 15 of 20 re-splits | 20 of 20 | yes |

## P2: failed

> The per-site dispersion diagnostic on the pooled target pool at the deployed tau (_per_site_exceed_frac) is > 0.02 and lands in [0.05, 0.30] -- real hospitals are more heterogeneous than the synthetic generator at s_u = 0.5 (which gave 0.02) and closer to its s_u = 2.0 arm (0.10).

| Clause | Predicted | Observed | Met |
|---|---|---|---|
| share of held-out hospitals above the budget | 0.05 to 0.30 | inside on 2 of 20 re-splits; mean 0.0271 | no |
| the same share | above 0.02 | 11 of 20 re-splits | yes |

## P3: held

> BBSE contributes no certificate: it declines on >= 90% of the 25 pools per replicate, with bbse-misspecified or bbse-ill-conditioned the modal reason. Basis: E2's 200/200 declines, plus the coarse 2000-draw q_t tail widening the 16-corner box. Falsified if BBSE certifies a tau the baseline walk does not.

| Clause | Predicted | Observed | Met |
|---|---|---|---|
| certificates from the label-shift mode | none | 0 over 500 pools at both budgets | yes |
| its most common reason for declining | misspecified or ill-conditioned (does not decide) | 7 of 20 re-splits | no |

## P4: failed

> APACHE-absence features (aps_present, apv_present, or an aps_*__missing / apv_*__missing sibling) appear in the top 3 of the abstention gap_ranking on the pooled arm. Basis: absence is site-correlated by the dataset authors' own account.

| Clause | Predicted | Observed | Met |
|---|---|---|---|
| an APACHE-absence indicator among the three leading predictors of deferral | every re-split | 2 of 20, 0 of them in the direction of a leak | no |

## P5: failed

> The per-hospital arm returns pool-too-small for >= 1 and <= 6 of the 24 target hospitals (heavy-tailed hospital sizes; ~78% of hospitals have < 500 stays).

| Clause | Predicted | Observed | Met |
|---|---|---|---|
| held-out hospitals refused as too small | 1 to 6 of 24 | inside on 3 of 20 re-splits; 3 of 480 pools in all | no |

## P6: held

> Mean coverage at the operative rung on the pooled arm is in [0.60, 0.95].

| Clause | Predicted | Observed | Met |
|---|---|---|---|
| mean answered fraction | 0.60 to 0.95 | 0.8904 | yes |

## P7: held in part

> Primary-cohort size lands in [130 000, 175 000] stays across 208 sites, and apache-result-linked retains <= 195 sites -- i.e. the APACHE-result restriction visibly deletes >= 13 hospitals.

| Clause | Predicted | Observed | Met |
|---|---|---|---|
| stays in the cohort | 130,000 to 175,000 | 164,322 | yes |
| hospitals in the cohort | 208 | 207 | no |
| hospitals with APACHE results | at most 195 | 190 | yes |

## Failure criteria

| Criterion | Fires when | Observed | Fired |
|---|---|---|---|
| validity | R_M above the 10% budget on more than 5% of certified re-splits | 0 of 20 | no |
| feasibility | no budget certified, or fewer than 20% of stays answered | 10% on 20 of 20; 0.890 answered | no |
| leak | AUC above 0.90 on calibration hospitals; more than 0.05 of it lost without the missingness columns; or the 5% budget certified with over 90% answered and R_M below 1% | highest AUC 0.867; largest loss 0.0063; 0 such certificates | no |
| population | fewer than 200 hospitals | 207 | no |

The remaining criterion, protocol integrity, is that the run breaks no rule: run_eicu stops without writing a certificate if it does.

P2's quoted wording compares with the wrong simulation number: 0.02 and 0.10 are rates of single hospitals clearly exceeding the budget. The matching share was 0.055 in the simulation. The protocol carries a dated erratum; the verdict is the same.
