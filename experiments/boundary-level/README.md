# boundary-level/: the betting test with the true mean exactly at the budget

**Status: POST-HOC (2026-12-12).** Certifies nothing; no certified quantity descends from it.

    python -m experiments.boundary_level --out DIR

`E[Z] = alpha` in every setting, so the null hypothesis is true and every certificate is wrong. The share of
repetitions that certify estimates the test's level, which must not exceed 5%. The validity grid cannot show this:
its true error sits far below the 10% budget. Settings and the rule "report the highest rate, whatever it is" were
committed in SPEC.md (da0b5c6) before this run. The summary-law settings repeat an unreleased check of 2026-12-06
and reproduce its counts exactly; the three hospital laws are new.

| Part | Settings | Highest share certifying | Exact 95% interval |
|---|---|---|---|
| Single test | 87 (400,000 repetitions each) | 0.0454 | 0.0448 to 0.0461 |
| Walk over 23 thresholds | 4 (20,000 each) | 0.0473 | 0.0444 to 0.0503 |
| Control: walk ordered by the calibration summaries, which the method forbids | 2 (20,000 each) | 0.3991 (lowest 0.3532) | 0.3923 to 0.4059 |

In 62 of the 87 single-test settings no repetition certified: the test is conservative when the summaries vary
little, and with 50 hospitals it cannot certify the 5% budget even if every summary is zero (10 of the 62). Files: `BOUNDARY_level.csv` (one row per setting), `BOUNDARY_level.json` (headline and `_run`).
