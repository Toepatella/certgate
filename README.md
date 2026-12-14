# CertGate

Code, protocol and results for *Hospital-level finite-sample certification of answered-case error for selective clinical prediction models, with an evaluation in 207 intensive-care hospitals* (Tony Zhang, Western University).

A clinical risk model can answer the cases it is confident about and defer the rest. CertGate issues a certificate for the cases it answers: their error rate, averaged over hospitals, is at most a chosen budget, with 95% confidence for each budget tested. It treats the hospital, not the patient, as the unit of independence. When the data cannot support a budget, it refuses.

On the eICU database, with 74 calibration hospitals, the 10% budget was certified on all 20 re-splits of the hospitals, answering 89.0% of held-out stays on average. The 5% budget was refused every time. The certificate bounds an average over hospitals, not any single hospital, and it says nothing about whether the model has skill.

## Run it

Python 3.13.

```bash
pip install -r requirements.txt
python -m pytest tests -q                  # about 1 minute
python -m experiments.paper_numbers        # checks the paper's numbers against the saved results
```

`OUT` below is any folder outside `experiments/`, which holds the saved results.

| Command | Gives |
|---|---|
| `python -m experiments.run_synthetic --out OUT` | all simulations (about 40 minutes; `--quick` for one) |
| `python -m experiments.simulation_tables` | Tables S7 and S8 |
| `python -m experiments.boundary_level --out OUT` | the check with the true error at the budget (supplement A) |
| `python -m experiments.label_shift_intervals --out OUT` | the check of the label-shift intervals (supplement C) |
| `python -m experiments.settle_predictions --out OUT` | Table S6 |
| `python paper/figures-src/render_figures.py --out OUT` | Figures 2 to 4 and S1 to S5 |
| `python -m experiments.run_eicu --data EXTRACT --replicates 20 --out OUT` | every eICU result (about 30 minutes) |
| `... run_eicu --data EXTRACT --preflight --out OUT` | the profile of the data, before any certificate |
| `... run_eicu --data EXTRACT --arm apache-complete --replicates 20 --out OUT` | the sensitivity arm |
| `python -m experiments.eicu_margin --data EXTRACT --out OUT` | the exact margins |
| `python paper/make_submission.py` | the manuscript and supplement PDFs (needs pandoc and LaTeX) |
| `python paper/make_plos.py --template DIR` | the PLOS ONE submission files (needs PLOS's LaTeX template in `DIR`) |

Without access to eICU, `python -m experiments.eicu_mock --out MOCK` writes made-up data with the same tables, which `run_eicu --data MOCK --no-reference-check` accepts.

## Where things are

- `certgate/`: the method. Start with `certify.py`, then `pipeline.py`.
- `experiments/`: the simulations and the eICU analysis. Saved results are in `experiments/out/`.
- `EICU-PROTOCOL.md`: the eICU protocol, committed before the data were downloaded.
- `paper/`: the manuscript source, `draft.md`, and the build.
- `tests/`: checks of the certificate, the data-leak rules, patient privacy and the paper's numbers.

## Data

eICU v2.0 needs credentialed access from [PhysioNet](https://physionet.org/content/eicu-crd/2.0/) and cannot be shared here. The saved results hold no patient or hospital rows; `experiments/release_rule.py` states the rule and checks it.

## Citation

See `CITATION.cff`. Archived at Zenodo, DOI [10.5281/zenodo.22148739](https://doi.org/10.5281/zenodo.22148739). MIT licence.
