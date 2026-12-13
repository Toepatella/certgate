# hospital-summary/: the per-hospital eICU arm, grouped so that no hospital is described

**Status: POST-HOC (2026-12-12).** Certifies nothing. `EICU_hospital_summary.json` replaces
`experiments/out/EICU_per_site.csv`, which held one row per hospital and is no longer released. It gives counts of
hospital pools and, for five size bands of 27 or more hospitals, quantiles of error and answered fraction. The paper's
Figure 3 and the settlement of predictions P3 and P5 read it.

    python -m experiments.release_rule --per-hospital PRIVATE/EICU_per_site.csv --out DIR     # needs the private table
    python -m experiments.release_rule --check                                                # anyone can run this

## The rule, and why

The author applied the strictest reading of the data use agreement without waiting for PhysioNet's answer: nothing
released describes one hospital, and no count of 1 to 10 patients is printed. The rule is SPEC "Public-release rule";
`experiments/release_rule.py` applies it and `tests/test_release_rule.py` enforces it. Three things remain by choice:
the single malformed cell that protocol amendment A6 discloses; the number of stays with unrecorded sex, which
subtraction gives; and counts of right and wrong predictions over a whole 24-hospital pool, even when one is 10 or less.

Masked subgroup rates mean that the subgroup means in the paper's Table 3 no longer recompute from
`EICU_subgroups.csv`. They are in `../out-derived-r2/fixpass_numbers.json` and regenerate with data credentials.

## What changed in the released files

These files were removed or masked on 2026-12-12. No certified number, threshold or error rate that the paper quotes
changed. In `out-derived*/` the block naming two hospitals became a count. Hashes are the first 16 digits of SHA-256
with LF line endings.

| File under `experiments/` | Before | Action | After |
|---|---|---|---|
| `out/EICU-SUMMARY.md` | `61f069eae68956b4` | masked | `53cc68960faf6dee` |
| `out/EICU_diagnostics.json` | `0fbc62397112f137` | masked | `c983a62264d85070` |
| `out/EICU_per_site.csv` | `c98590c4ffeabbc7` | removed | |
| `out/EICU_per_site.png` | `2fc75bdcd01a7481` | removed | |
| `out/EICU_preflight.json` | `3a2732f891c56ad7` | masked | `3a1942edce408f50` |
| `out-derived/fixpass_numbers.json` | `d026792c5670ac5b` | masked | `b77070cd24d78b6f` |
| `out-derived-r2/fixpass_numbers.json` | `34c152e0de8491e7` | masked | `a56760c43b2ba582` |
| `out-faithfulness/EICU-SUMMARY.md` | `97275a02c583f568` | masked | `262756c836b9925b` |
| `out-faithfulness/EICU_diagnostics.json` | `b7fed778bf70a61d` | masked | `75d3fbcf48eabbb9` |
| `out-faithfulness/EICU_per_site.csv` | `5b0f5b412293d069` | removed | |
| `out-faithfulness/EICU_per_site.png` | `b4fdaf447b8aa42e` | removed | |
| `out-faithfulness/EICU_subgroups.csv` | `a34ba7cae82be760` | masked | `5dd9a1d532a3edc9` |
| `out-panel/EICU-SUMMARY.md` | `833657c9f870d73c` | masked | `045e36ea72bc83a7` |
| `out-panel/EICU_diagnostics.json` | `b7fed778bf70a61d` | masked | `75d3fbcf48eabbb9` |
| `out-panel/EICU_per_site.csv` | `5b0f5b412293d069` | removed | |
| `out-panel/EICU_per_site.png` | `b4fdaf447b8aa42e` | removed | |
| `out-rev2/EICU-SUMMARY.md` | `023bbc4f5c5a7e06` | masked | `bbccbf5731deefa2` |
| `out-rev2/EICU_diagnostics.json` | `8528d0327aff7ae7` | masked | `e01fab5c33996ffb` |
| `out-rev2/EICU_per_site.csv` | `8c28bd395889921c` | removed | |
| `out-rev2/EICU_per_site.png` | `2fc75bdcd01a7481` | removed | |
| `out-rev2/EICU_subgroups.csv` | `6026c6fdc5dd8426` | masked | `f2de0748a247b1b7` |
| `out-sens/EICU-SUMMARY.md` | `081e492142cf4430` | masked | `bd28883786838fd9` |
| `out-sens/EICU_diagnostics.json` | `f56c2ebdd8b4be66` | masked | `e37214d7badd8f32` |
| `out-sens/EICU_per_site.csv` | `80b0f94db529cd67` | removed | |
| `out-sens/EICU_per_site.png` | `4cb21e9223b260b6` | removed | |
| `out-subgroups/EICU-SUMMARY.md` | `f08672b071b71b27` | masked | `290db73b043aab70` |
| `out-subgroups/EICU_diagnostics.json` | `0fbc62397112f137` | masked | `c983a62264d85070` |
| `out-subgroups/EICU_per_site.csv` | `c98590c4ffeabbc7` | removed | |
| `out-subgroups/EICU_per_site.png` | `2fc75bdcd01a7481` | removed | |
| `out-subgroups/EICU_subgroups.csv` | `c29dce247bcfaefd` | masked | `e87686b9b01d2bc6` |
| `out-timing/EICU_preflight.json` | `83c8a4725904f0ff` | masked | `4bceb9698aa5b4c7` |

## Commit IDs

The public history was rewritten to remove the same data from old commits. The protocol commit `9f25b49` precedes the
data and keeps its ID. Later commits have new ones, so an ID quoted in a file, and the `git_sha` in a `_run` stamp, may
be an old one. Those quoted in the documents:

| Quoted | In the public history |
|---|---|
| `219d704` | `b431a82` |
| `9419e10` | `a91c6e3` |
| `97fa990` | `dd57158` |
| `ea08c9f` | `bba8b4b` |
| `da0b5c6` | `593322f` |
