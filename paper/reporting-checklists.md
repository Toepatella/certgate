# Reporting checklists: TRIPOD+AI, TRIPOD+AI for Abstracts and TRIPOD-Cluster

<!-- Build, from the repository root, in Git Bash:
pandoc paper/reporting-checklists.md -o paper/build/out/CertGate_checklists.pdf --pdf-engine=pdflatex -V papersize=letter -V geometry:"landscape,margin=1.8cm" -V fontsize=10pt -V "header-includes=\renewcommand{\arraystretch}{1.25}"
Section numbers are those of the typeset manuscript; re-check them, and every status, if the text changes. -->

This file states where each reporting item is addressed in the article "Hospital-level finite-sample certification of answered-case error for selective clinical prediction models, with an evaluation in 207 intensive-care hospitals" and its Supplement, and what is missing. The versions used are the TRIPOD+AI checklist dated 11 January 2024 (doi:10.1136/bmj-2023-078378), its undated companion TRIPOD+AI for Abstracts, and the TRIPOD-Cluster checklist (doi:10.1136/bmj-2022-071018).

Topics are paraphrased; the guidelines hold the full item texts. "Partly" means that at least one element named by the item is absent. Parts, and tables and figures whose numbers begin with S, are in the Supplement.

## TRIPOD+AI

| Item | Topic | Where reported | Status | What is missing, or why not applicable |
|---|----------------|------------------------|-------|------------------------|
| 1 | Title: model study, population, outcome | Title | Partly | The title names the intensive-care setting and the evaluation, not the predicted outcome (in-hospital death). |
| 2 | Abstract | Abstract | Partly | See the abstract checklist below, items 1, 3, 5, 7, 8, 10 and 11. |
| 3a | Healthcare context, rationale, existing models | 1 Introduction; 2 Related Work; 3.5 Model and performance measures | Partly | The model is not called prognostic in words, and the existing score (APACHE-IVa) is named only from Methods onwards. |
| 3b | Target population, purpose, intended users | Statement of Significance; 1 Introduction; 3.3 Participants, outcome and prediction time; 3.5 Model and performance measures; 5.4 Implications for use | Reported | |
| 3c | Known health inequalities | Not addressed; gap listed in part K | Not reported | No background on inequalities between sociodemographic groups. |
| 4 | Objectives; development, evaluation or both | Abstract; 1 Introduction | Partly | Objectives are given for the certificate; the text does not say in words that a model is both developed and evaluated. |
| 5a | Data sources, rationale, representativeness | 3.2 Data source and protocol; 3.6 Hospital splits and sample size; 5.4 Implications for use; 5.5 Limitations | Reported | |
| 5b | Dates of data collection and follow-up | 3.2 Data source and protocol | Partly | Calendar years only (2014-2015); the end of follow-up is implied by the outcome, not stated. |
| 6a | Setting, number and location of centres | 3.2 Data source and protocol; 4.1 Participants; Table 1 | Reported | |
| 6b | Eligibility criteria | 3.3 Participants, outcome and prediction time; Table 1; part F | Reported | |
| 6c | Treatments received and their handling | 3.4 Predictors and missing data; 5.5 Limitations; part F | Partly | Treatment flags are stated to be predictors; treatments are not summarised, and their effect on the outcome is not discussed. |
| 7 | Pre-processing and quality checks | 3.2 Data source and protocol; 3.4 Predictors and missing data; 4.7 Pre-declared screens; part F, Table S6 | Partly | Whether preparation was alike across sociodemographic groups is not stated; the plausibility limits are in the protocol file, not in the article. |
| 8a | Outcome, time horizon, assessment | 3.3 Participants, outcome and prediction time | Partly | The reason for choosing this outcome, and whether it was recorded alike across groups, are not stated. |
| 8b | Outcome assessors | None | Not applicable | Vital status at hospital discharge is not a subjective assessment. |
| 8c | Blinding of outcome assessment | None | Not applicable | The outcome was recorded in routine care before this study. |
| 9a | Choice and pre-selection of predictors | 3.2 Data source and protocol; 3.4 Predictors and missing data | Partly | The list was fixed in the protocol; how its columns were chosen or excluded is not stated in the article. |
| 9b | Predictor definitions and timing | 3.4 Predictors and missing data; 5.5 Limitations; part F | Partly | Predictor groups are named, but the column list is in the protocol file only; nine APACHE fields have no verified measurement time. |
| 9c | Predictor assessors | Not addressed; gap listed in part K | Not reported | Who scored the Glasgow Coma Scale, which needs judgement at the bedside, is not described. |
| 10 | Study size and justification | 3.6 Hospital splits and sample size; 3.9 Validity, processing order and the information floor; 4.2 The certificate; Table S3 | Partly | The number of calibration hospitals is justified; the size of the development data is not. |
| 11 | Missing data and omitted data | 3.4 Predictors and missing data; 4.1 Participants; Table 1; part F | Reported | |
| 12a | Use and partition of the data | 3.6 Hospital splits and sample size; Figure 1 | Reported | |
| 12b | Handling of predictors | 3.4 Predictors and missing data; 3.5 Model and performance measures | Reported | |
| 12c | Model type, rationale, building, tuning, internal validation | 3.5 Model and performance measures; 3.6 Hospital splits and sample size; Table S2 | Partly | No reason is given for choosing a logistic model. |
| 12d | Heterogeneity across clusters | 3.5 Model and performance measures; 3.7 The certified quantity; 3.12 Checks on eICU | Reported | |
| 12e | Performance measures, plots, comparison | 3.5 Model and performance measures; 3.12 Checks on eICU; 3.15 Statistical reporting; part B | Partly | Sensitivity, specificity and predictive values (Table S4) are not named in Methods; no measure of clinical utility was used. |
| 12f | Model updating | 3.5 Model and performance measures (none used) | Reported | |
| 12g | How predictions were calculated | 3.1 Setting; 3.5 Model and performance measures; 3.6 Hospital splits and sample size; Code availability | Reported | |
| 13 | Class-imbalance methods | 3.5 Model and performance measures (none used) | Reported | |
| 14 | Approaches to fairness | 3.4 Predictors and missing data (sex and ethnicity are predictors); 4.5 Who is deferred; Table 3; 5.4 Implications for use | Partly | Subgroups were examined after the fact; the article does not say that no fairness method was used in fitting the model. |
| 15 | Model output and thresholds | 3.1 Setting; 3.10 The threshold walk and the two budgets; 5.5 Limitations | Partly | The choice of answering threshold is described in full; the 0.5 decision threshold is called inherited, without further reason. |
| 16 | Development against evaluation data | 3.3 Participants, outcome and prediction time; 3.6 Hospital splits and sample size (one cohort, one set of definitions, disjoint hospitals) | Reported | |
| 17 | Ethics approval and consent | Ethics statement | Partly | Author to complete: the outcome of the ethics determination. Consent is addressed. |
| 18a | Funding | Funding | Reported | |
| 18b | Conflicts of interest | Declaration of competing interest | Reported | |
| 18c | Protocol access | 3.2 Data source and protocol; Registration; Data availability; part F | Reported | |
| 18d | Registration | Abstract; 3.2 Data source and protocol; 5.5 Limitations; Registration (stated as not registered) | Reported | |
| 18e | Data availability | Data availability | Reported | |
| 18f | Code availability | Code availability; part I | Reported | |
| 19 | Patient and public involvement | Patient and public involvement (heading only) | Not reported | Author to complete: the statement on involvement. |
| 20a | Participant flow | 4.1 Participants; Table 1 | Reported | |
| 20b | Participant characteristics and missing data | 4.1 Participants; Table 1; Table 3 | Partly | No table of baseline characteristics, overall or by type of hospital; gap stated in 5.5 Limitations. |
| 20c | Evaluation against development distributions | Not addressed; gap listed in part K | Not reported | Predictor and outcome distributions are not compared between development and held-out hospitals. |
| 21 | Participants and events per analysis | 3.6 Hospital splits and sample size; 4.2 The certificate; 4.4 What is deferred | Partly | No counts of records and deaths per training, auxiliary and calibration split; gap stated in 5.5 Limitations. |
| 22 | Full model specification | 3.5 Model and performance measures; Code availability; part I | Partly | No coefficients are printed, as Methods states; the code refits the 20 models only for holders of the credentialed data. |
| 23a | Performance with intervals, including subgroups | 4.6 Model performance; Tables 2 and 3; Tables S4 and S5; Figure S2 | Partly | No interval on the AUC and no whole-pool calibration (stated in 5.5 Limitations); subgroup rows have no intervals, discrimination or calibration. |
| 23b | Performance heterogeneity across clusters | 4.3 Dispersion across hospitals; Figures 2c and 3 | Reported | |
| 24 | Results of model updating | 3.5 Model and performance measures | Not applicable | No model updating was used. |
| 25 | Interpretation, including fairness | 4.5 Who is deferred; 5.1 Principal findings; 5.2 What the certificate is for; 5.3 Relation to existing work; 5.4 Implications for use | Reported | |
| 26 | Limitations | 5.5 Limitations | Reported | |
| 27a | Poor or unavailable input data in use | 3.4 Predictors and missing data; 5.5 Limitations | Partly | The study's own filling rule is given; how a user should assess and handle poor or missing inputs is not. |
| 27b | User interaction and expertise | 5.4 Implications for use | Partly | Users are named; the expertise they need and who handles the input data are not. |
| 27c | Next steps and generalisability | 5.4 Implications for use; 5.5 Limitations; 6 Conclusion | Reported | |

## TRIPOD+AI for Abstracts

| Item | Topic | Where reported | Status | What is missing |
|---|----------------|------------------------|-------|------------------------|
| 1 | Title | Title | Partly | The predicted outcome (in-hospital death) is not named. |
| 2 | Context and rationale | Abstract, Objective | Reported | |
| 3 | Objectives; development, evaluation or both | Abstract, Objective | Partly | Evaluation of the certificate is stated; that a model is also developed is not. |
| 4 | Data sources | Abstract, Methods | Reported | |
| 5 | Eligibility and setting | Abstract, Methods | Partly | Adult age, one stay per admission, country and years are not given. |
| 6 | Outcome and time horizon | Abstract, Methods | Reported | |
| 7 | Model type, building steps, internal validation | Abstract, Methods and Results | Partly | The logistic model and the hospital-disjoint re-splits are named; the model-building steps are not summarised. |
| 8 | Performance measures | Abstract, Methods and Results | Partly | Answered-case error, answered fraction and AUC are named; calibration measures are not. |
| 9 | Participants and outcome events | Abstract, Methods | Reported | |
| 10 | Predictors in the model | Not addressed | Not reported | No predictor or group of predictors is mentioned. |
| 11 | Performance estimates with intervals | Abstract, Methods and Results | Partly | The AUC and the answered-case error are given without an interval or a range. |
| 12 | Overall interpretation | Abstract, Conclusion | Reported | |
| 13 | Registration | Abstract, Methods (stated as not registered) | Reported | |

## TRIPOD-Cluster

| Item | Topic | Where reported | Status | What is missing, or why not applicable |
|---|----------------|------------------------|-------|------------------------|
| 1 | Title: model study, population, outcome | Title | Partly | The predicted outcome (in-hospital death) is not named. |
| 2 | Abstract | Abstract | Partly | Predictors are not mentioned; participants are described without age or the rule of one stay per admission. |
| 3a | Medical context, rationale, existing models, design | 1 Introduction; 2 Related Work; 3.5 Model and performance measures | Partly | The model is not called prognostic in words, and the existing score (APACHE-IVa) is named only from Methods onwards. |
| 3b | Objectives; development, validation or both | Abstract; 1 Introduction | Partly | The text does not say in words that a model is both developed and validated. |
| 4a | Eligibility of participants and datasets | 3.3 Participants, outcome and prediction time; Table 1; part F | Reported | |
| 4b | Origin and collection of the data | 3.2 Data source and protocol; 5.5 Limitations; Ethics statement; Data availability | Reported | |
| 5 | Sample size | 3.6 Hospital splits and sample size; 3.9 Validity, processing order and the information floor; Table S3 | Partly | The number of calibration hospitals is justified; the size of the development data is not. |
| 6a | Outcome definition | 3.3 Participants, outcome and prediction time | Reported | |
| 6b | Predictor definitions and timing | 3.4 Predictors and missing data; 5.5 Limitations; part F | Partly | Predictor groups are named, but the column list is in the protocol file only; nine APACHE fields have no verified measurement time. |
| 7a | Data preparation, linkage, quality checks | 3.2 Data source and protocol; 3.4 Predictors and missing data; 4.1 Participants; 4.7 Pre-declared screens; Table 1 | Reported | |
| 7b | Method for risk of bias by cluster | Not addressed; gap listed in part K | Not reported | Risk of bias and applicability were not assessed hospital by hospital. |
| 7c | Differences from the development data | 3.3 Participants, outcome and prediction time; 3.6 Hospital splits and sample size (one cohort, one set of definitions, disjoint hospitals) | Reported | |
| 7d | Missing data | 3.4 Predictors and missing data; 4.1 Participants | Reported | |
| 8a | Handling of predictors | 3.4 Predictors and missing data; 3.5 Model and performance measures | Reported | |
| 8b | Model type, building, validation | 3.5 Model and performance measures; 3.6 Hospital splits and sample size; Table S2 | Reported | |
| 8c | Heterogeneity in model parameters | 3.5 Model and performance measures (pooled model, no hospital effect) | Reported | |
| 8d | How predictions were calculated | 3.1 Setting; 3.5 Model and performance measures; 3.6 Hospital splits and sample size; Code availability | Reported | |
| 8e | Performance measures and comparison | 3.5 Model and performance measures; 3.12 Checks on eICU; 3.15 Statistical reporting | Partly | Sensitivity, specificity and predictive values (Table S4) are not named in Methods. |
| 8f | Heterogeneity in performance: methods | 3.12 Checks on eICU | Reported | |
| 8g | Model updating | 3.5 Model and performance measures (none used) | Reported | |
| 9 | Planned subgroup and sensitivity analyses | 3.12 Checks on eICU; part F; Table 3 (subgroups labelled post hoc) | Reported | |
| 10a | Clusters and participants, source to analysis | 3.6 Hospital splits and sample size; 4.1 Participants; Table 1 | Reported | |
| 10b | Characteristics overall and by setting | 4.1 Participants; Table 1; Table 3 | Partly | No table of baseline characteristics, and the hospitals are not characterised; the former is stated in 5.5 Limitations. |
| 10c | Validation against development distributions | Not addressed; gap listed in part K | Not reported | Predictor and outcome distributions are not compared between development and held-out hospitals. |
| 11 | Risk-of-bias results by cluster | Not addressed; gap listed in part K | Not reported | No such assessment was made (item 7b). |
| 12a | Heterogeneity results that changed the model | 3.2 Data source and protocol; 3.5 Model and performance measures | Not applicable | The predictor list was fixed in the protocol and the model is pooled; no heterogeneity result altered either. |
| 12b | Final model and its use | 3.5 Model and performance measures (omission stated) | Not reported | No coefficients or intercepts are printed; there are 20 fitted models, none proposed for clinical use. |
| 13a | Performance with intervals, overall and by cluster | 4.3 Dispersion across hospitals; 4.6 Model performance; Table 2; Figure 3; Table S5 | Partly | No interval on the AUC; error by hospital is shown by size group, without intervals; no discrimination or calibration by hospital (listed in part K). |
| 13b | Heterogeneity in performance: results | 4.3 Dispersion across hospitals; Figures 2c and 3 | Reported | |
| 14 | Results of model updating | 3.5 Model and performance measures | Not applicable | No model updating was used. |
| 15 | Subgroup and sensitivity results | 4.5 Who is deferred; 4.8 Predictions and sensitivity analysis; Tables 2 and 3 | Reported | |
| 16a | Interpretation, including heterogeneity | 5.1 Principal findings; 5.2 What the certificate is for; 5.3 Relation to existing work; 5.4 Implications for use | Reported | |
| 16b | Comparison with development and earlier validations | 4.6 Model performance; 4.7 Pre-declared screens | Partly | APACHE-IVa is compared on the same held-out pools; training performance and earlier validations of mortality models are not discussed. |
| 16c | Strengths and limitations | 5.1 Principal findings; 5.2 What the certificate is for; 5.5 Limitations | Reported | |
| 17 | Potential use and generalisability | 5.4 Implications for use; 5.5 Limitations; 6 Conclusion | Reported | |
| 18 | Supplementary resources | Registration; Data availability; Code availability; part I | Reported | |
| 19 | Funding | Funding | Reported | |
