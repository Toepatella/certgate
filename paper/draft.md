# Hospital-level finite-sample certification of answered-case error for selective clinical prediction models, with an evaluation in 207 intensive-care hospitals

Tony Zhang$^{1}$

$^{1}$ Department of Physiology and Pharmacology, Western University, London, Ontario, Canada

**Corresponding author:** Tony Zhang, tzhan659@uwo.ca

---

**Abstract**

**Objective:** Error guarantees for answer-or-defer clinical prediction models usually treat records as independent, although records cluster within hospitals. We evaluate a hospital-level certificate.

**Methods:** A betting test on one bounded summary per calibration hospital certifies, in finite samples, that answered-case error, averaged over hospitals with capped influence, is at most a 5% or 10% budget, assuming hospitals are independent draws from one population. <!--echo:D-assumption-exact--> Confidence is 0.95 per budget, 0.90 for the strictest budget certified. <!--echo:D-joint-090--> We evaluated the certificate in simulation and on in-hospital mortality predicted at the close of intensive-care day 1 in the eICU Collaborative Research Database (164,322 stays, 207 hospitals, 14,603 deaths; logistic model, AUC 0.859). The protocol was committed before data download but not registered. <!--echo:D-freeze-limits-->

**Results:** In simulation, 0 of 200 certificates exceeded the 10% budget; 97.5% did when the population's outcome prevalence changed, 100% when its predictor-outcome relation changed. <!--echo:D-shift-voids--> A record-level test granted the 5% budget the hospital-level test refused; under strong heterogeneity, 9.6% of its certificates exceeded that budget (permitted 5%; 3.5% at default heterogeneity). Among finite-sample bounds, betting certified the 10% budget from 150 simulated hospitals, empirical Bernstein from 400. On eICU, the 10% budget was certified on all 20 hospital-disjoint re-splits of one cohort (mean 89.0% of held-out stays answered); the 5% budget was refused with 74 calibration hospitals. <!--echo:D-5pct-refused--> <!--label:D-resplits-not-independent--> No single hospital is bounded: 7 of 477 held-out hospital pools (two hospitals) had a 95% lower bound on error above 10%. <!--echo:D-population-average--> On the published re-split, mortality was 0.0458 among answered stays (whole pool 0.0898), where the model's error was 0.0419; always predicting survival would err on 0.0458. <!--echo:D-tradeoff--> <!--echo:D-certificate-purpose-->

**Conclusion:** With strong simulated heterogeneity, a record-level test over-certified a budget the hospital-level test refused. A 10% certificate appears issuable with 74 calibration hospitals. It bounds an average over hospitals; deferral lowers the error averaged.

**Keywords** Selective prediction · Risk control · Clustered data · Distribution-free inference · Multi-hospital validation · Intensive care · Mortality prediction

---

# 1 Introduction

A risk model is rarely used only where it was built. Hospitals that contributed no data deploy it, and it returns a probability for every patient. A selective gate lets the model answer the cases it is confident about and defer the rest to a clinician [@chow1970reject; @elyaniv2010selective]. A hospital that uses such a gate needs a certificate: a high-confidence upper bound on the error rate among the answered cases. With data spread over many hospitals, that bound can fail without the deployed system showing it.

Records from one hospital share case mix, coding and instrumentation, and outcome prevalence differs between hospitals. The hospital, not the record, is therefore the unit of independence. Reporting guidance and validation practice for clinical prediction models already treat the hospital or practice as the cluster but report performance estimates, not certificates [@tripodcluster2023; @internalexternal2021]. A certificate that treats records as exchangeable can fail on groups absent from calibration, as an audit found in simulation and on sound detectors [@zhou2026falsesense], or on clustered records, as a medical question-answering study reported [@khanmohammadi2026adapt].

The certificate studied here compresses each calibration hospital into one bounded per-hospital summary, in which no hospital counts for more than a fixed number of patients. A sequential betting test accumulates evidence hospital by hospital and certifies only if it crosses a preset bar [@waudbysmith2024betting; @ville1939]. The operating threshold is found by walking a fixed sequence of candidate thresholds, which spends no extra confidence on repeated looks [@angelopoulos2021ltt; @westfall2001fixedsequence]. The certificate states that, with stated confidence, the capped-influence hospital average of the error among answered cases is at most a chosen budget. It holds under one sampling assumption on the hospitals, stated in Methods. <!--label:D-assumption-exact--> The parts are known; this paper combines them with the hospital as the unit.

In simulation, where the generating model is known, we examined validity, behaviour outside the assumption, the same test with the record as the unit, alternative bounds and the number of hospitals needed. We then applied the certificate to in-hospital mortality in the eICU Collaborative Research Database, under a protocol fixed before the data were accessed. With 74 calibration hospitals (207 in the cohort), a certificate at the 10% budget appears issuable: it was issued on all 20 hospital-disjoint re-splits of one cohort, with 89.0% of held-out stays answered on average. The certified 10% budget is above the cohort's in-hospital mortality (0.0889), and on the published split a rule that predicts survival for everyone also has error below 10%. The certificate is therefore not evidence that the model has skill; it gives a hospital network a checked upper bound on a capped hospital average of answered-case error. <!--D:D-certificate-purpose--> Under the stated assumption, the bound holds on average over hospitals like those calibrated on, and a stricter budget is refused when the available hospitals cannot support it. The certificate is not evidence of clinical benefit. Reporting was guided by TRIPOD+AI and TRIPOD-Cluster [@collins2024tripodai; @tripodcluster2023]; completed checklists are in a supplementary file.

**Statement of Significance**

| | |
|---|---|
| Problem or Issue | Error guarantees for answer-or-defer clinical prediction models usually treat patient records as independent, although records cluster within hospitals and models are deployed hospital by hospital. |
| What is Already Known | Finite-sample certificates of the error among answered cases exist for independent records, and one has been applied to intensive-care mortality models with patients as the unit. Certificates with a cluster as the unit have appeared elsewhere, for documents, questions and language-model sessions. |
| What this Paper Adds | A certificate with the hospital as the unit: under one stated assumption, a betting test bounds the error among answered cases, averaged over hospitals with capped influence. A 10% budget was certified with 74 calibration hospitals; in simulation, the record-level version over-certified under strong heterogeneity. The certificate's limits are reported. |
| Who would benefit | Informatics teams and hospital networks validating risk models across hospitals, and methodologists working with clustered clinical data. |

# 2 Related Work

Selective prediction lets a model defer [@chow1970reject; @elyaniv2010selective], and finite-sample, high-probability risk certificates are established for independent records, including for the error among answered cases [@geifman2017selective; @bates2021rcps; @angelopoulos2021ltt]. One such certificate has been applied to intensive-care mortality models at a 10% budget, including on eICU [@yu2026governing]. Its exchangeable unit is the patient and never the hospital, which makes it the clinical contrast for our record-level comparison. Distribution-free inference with the cluster as the unit is established, mainly for prediction sets [@dunn2023hierarchical; @lee2025hierarchical; @park2022pac]. In biomedical informatics, selective classification has been tuned and evaluated empirically [@peluso2024deep; @saglam2026selective; @zhan2026peer].

In 2026, selective certificates with a cluster as the unit appeared outside multi-hospital clinical risk modelling [@gurram2026perfield; @yin2026calibrate; @gan2026certified; @khanmohammadi2026adapt; @guo2026session]. One is a document-level tier for receipt extraction, built on a Hoeffding bound and reported by its author as near-vacuous [@gurram2026perfield]. Another is a question-level betting bound on medical visual question-answering benchmarks, where the cluster is several models' answers to one question [@khanmohammadi2026adapt]. A third is a session-level fixed-sequence rule for language-model answering [@guo2026session]. It certifies a joint accepted-and-wrong rate, not the error among answers. Several papers also state that record-level certificates overstate what clustered data support [@gurram2026perfield; @khanmohammadi2026adapt; @gan2026certified; @he2026pathosafe; @xiang2026accuracy; @hajishafiezahramini2026trust].

This paper takes the hospital as the unit for a clinical risk model. Its statistical components have partial precedent: a cluster-averaged error among answered cases, a betting bound over per-cluster summaries, and a fixed-sequence walk. The estimand here averages the error among answered cases over hospitals, with a cap on any one hospital's influence. Under a pre-specified protocol with one amendment disclosed in Methods, a betting test with a fixed-sequence threshold walk certified the looser of two budgets, 10%, on that hospital average with 74 calibration hospitals in a 207-hospital intensive-care cohort. <!--label:D-amendment-A6--> The supplement describes the literature search and its window.

# 3 Methods

## Setting

Cases come from many hospitals. A risk model gives each case a predicted risk, and a case with risk at least 0.5 is called a death. The confidence score, the larger of the risk and one minus the risk, lies between 0.5 and 1. A case is answered when its score is at or above a threshold and deferred otherwise. The answered fraction is the share of cases answered; error is symmetric 0-1 error among answered cases. A certificate is a statement, holding with stated probability over the draw of calibration hospitals, about a hospital-population average (Figure 1).

## Data source and protocol

The data source, the eICU Collaborative Research Database v2.0 (eICU below), holds 200,859 intensive-care stays, 2014-2015, at 208 US hospitals in one vendor's critical-care telehealth programme [@pollard2018eicu; @pollard2019eicudb]. Access is credentialed [@pollard2019eicudb; @pollard2026physionet]; only aggregate outputs are released. The protocol was committed (9f25b49, 2026-07-30) before download but not registered with a third party; a commit in the author's own repository is weaker than a registry timestamp, and the download time is not recorded. <!--D:D-freeze-limits--> It fixed the cohort rules, predictor list, splits, predictions and failure criteria. One protocol amendment followed the data read: one malformed negative value among roughly 4.1 million cells was handled under an already frozen tolerance for unparseable values, with no new constant and no number moved. <!--D:D-amendment-A6--> It was committed 4 h 18 min after the protocol commit, on the author's own clock. Analyses added after the data read are labelled post hoc (Supplementary Table S1). <!--label:D-posthoc-label-->

## Participants, outcome and prediction time

The unit is each adult (18 or older) hospital admission's first intensive-care stay; the cluster is the hospital. The outcome is in-hospital death, from one documented column. The prediction time is the close of intensive-care day 1, or the stay's end if earlier. <!--label:D-day1-instrument--> Three common filters were deliberately omitted (length-of-stay floor, minimum stays per hospital, APACHE completeness); each would change the hospital population averaged over.

## Predictors and missing data

Predictors are 161 pre-specified columns, 49 of them missingness or presence indicators. They cover APACHE day-1 worst values, comorbidity and treatment flags, age, height, weight and pre-ICU time. They also include sex, ethnicity, admission source, unit type and stay type. Sentinel codes and values outside pre-specified plausibility windows were set to missing, and oxygen fractions recorded as percentages were converted. Missing values are filled with the training-hospital mean beside a missingness indicator. Ages over 89, masked by the distributor, are set to 90 with an indicator.

## Model and performance measures

The model is an L2-regularised logistic regression (inverse regularisation strength C = 1.0) on standardised predictors, pooled, with no hospital effect. Refitting on each re-split's training hospitals gave 20 fitted models, none proposed for clinical use; no coefficients are printed. No class-imbalance method, recalibration or model updating was used. Under the assumption stated below, the certificate's validity does not depend on model quality. Performance measures were the area under the ROC curve (AUC) [@hanley1982roc], the Brier score [@brier1950], and calibration slope, intercept and expected calibration error on seven fixed bins. APACHE-IVa, a later release of APACHE IV [@zimmerman2006apache], used as shipped, was the existing day-1 score. To describe deferral, predictors were ranked by the answered-minus-deferred difference in mean absolute contribution to the logit. <!--label:D-ranking-descriptive-->

## Hospital splits and sample size

Each of 20 re-splits of one hospital list held out 24 target hospitals and divided the other 183 into 73 training, 36 auxiliary and 74 calibration hospitals (40%, 20% and 40% of these, not of records). Nothing fitted sees calibration outcomes, and overlapping sets abort the run. The certificate's constants were fixed before results were read, which does not make them optimal (basis: Supplementary Table S2). The effective sample size is the number of calibration hospitals. The protocol's prediction of which budget would be certified rested on a simulated sweep over hospital counts (Supplementary Table S3).

## The certified quantity

Hospital sizes are heavy-tailed, so hospital $c$ receives an influence weight $g_c=\min(n_c,M)$ with $M=100$; $n_c$ counts its records, answered or not. The certified quantity is

$$R_M = \frac{\sum_c g_c\, a_c\, e_c}{\sum_c g_c\, a_c},$$

where $a_c$ is the hospital's answered fraction and $e_c$ its answered-case error rate. The weight depends on size only; the cap scales a hospital's whole contribution and never censors errors. $R_M$ is not the plain average of hospital error rates: each is weighted by capped size and answered fraction. Nor does it bound the error pooled over patients, which is higher when large hospitals err more.

Certification uses one bounded number per calibration hospital, the per-hospital summary

$$Z_c = \frac{g_c}{M\, n_c}\sum_{i \in c} \text{ans}_i\,(\text{err}_i - \alpha) + \alpha \;\in\; [0, 1],$$

where $\text{ans}_i$ and $\text{err}_i$ flag answered and wrong records and $\alpha$ is the budget. Because $Z_c-\alpha=g_c a_c(e_c-\alpha)/M$, $\mathbb{E}[Z] \le \alpha \iff R_M \le \alpha$ whenever $\mathbb{E}[g_c a_c] > 0$. A hospital answering nothing contributes exactly $\alpha$ and still counts as one. Capping each hospital's observed errors instead can certify wrongly (supplement).

## The betting test

Certification is a finite-sample betting test [@waudbysmith2024betting] of the null hypothesis that the mean summary is at least the budget, $\mathbb{E}[Z]\ge\alpha$.

> **Assumption 1 (calibration sampling).** The calibration hospitals are independent and identically distributed draws from the hospital population over which the estimand $R_M$ above is defined. In particular it implies the weaker condition the argument actually uses: given the hospitals already processed (the history $\mathcal{F}_{t-1}$), the next hospital's atom has the population mean, $\mathbb{E}[Z_t \mid \mathcal{F}_{t-1}] = \mathbb{E}[Z]$.

The "atom" is the per-hospital summary $Z_c$. The guarantee assumes the calibration hospitals are independent draws from the population a new hospital comes from; the certificate's statement (quoted below) calls this exchangeability. <!--D:D-assumption-exact--> They are also assumed independent of the training and auxiliary hospitals, from which they are disjoint by design.

The wealth and bet are

$$K_t = \prod_{s \le t}\bigl(1 + \lambda_s(\alpha - Z_s)\bigr), \qquad \lambda_t = \min\!\left(\sqrt{\frac{2\ln(1/\delta)}{\hat{\sigma}^2_{t-1}\, n}},\; \frac{0.9}{1-\alpha}\right),$$

with $K_t$ the wealth after $t$ of $n$ calibration hospitals and $\lambda_t$ the fraction staked on hospital $t$. The running variance $\hat{\sigma}^2_{t-1} = \bigl(\tfrac{1}{4} + \sum_{i<t}(Z_i - \hat{\mu}_i)^2\bigr)/t$, floored at $10^{-8}$, and running mean $\hat{\mu}_i = \bigl(\tfrac{1}{2} + \sum_{j \le i} Z_j\bigr)/(i+1)$ use only summaries already processed. The start values $(0.5, 0.25)$, mean then variance, count as one pseudo-observation; the bet cap is $0.9/(1-\alpha)$. The test starts with unit wealth, stakes a fraction on each hospital's summary landing below the budget, and certifies if and only if the wealth ever reaches $1/\delta$, with $\delta=0.05$.

## Validity, processing order and the information floor

Under Assumption 1 and the null hypothesis, the wealth cannot grow in expectation: each bet uses only earlier hospitals and its cap keeps the wealth positive. Ville's inequality bounds the chance of ever reaching $1/\delta$ by $\delta$ [@ville1939] (proof in the supplement).

The processing order is pseudo-random, seeded by the protocol seed and the budget, never by outcome data or a target identifier. A new order is drawn for each threshold tested.

The margin $m$ is the budget minus the mean per-hospital summary, in summary units. Any valid level-$\delta$ test of a bounded mean certifies with probability at most $\delta(1+m/(1-\alpha))^n\le\delta\exp(nm/(1-\alpha))$. The right-hand bound is below one exactly when $m$ is below the information floor $\ln(1/\delta)(1-\alpha)/n$, a feasibility diagnostic, not a requirement.

## The threshold walk and the two budgets

The threshold grid has 23 equally spaced values from 0.55 to 0.99 (step 0.02). It is walked in a fixed order, by margin estimated on the auxiliary hospitals only, largest first. The order need not be monotone in the threshold; ties follow the sorting routine's default order. Each threshold is tested at the full $\delta$ and the walk stops at the first failure, so the looks cost no confidence: a stopped fixed sequence spends the level once [@angelopoulos2021ltt; @westfall2001fixedsequence]. The lowest certified threshold, answering the most cases, is deployed.

Two budgets, 5% and 10%, are walked separately. Under Assumption 1, each certificate is valid with probability at least 0.95; because the reported budget is the strictest of two that certifies, its claim holds jointly, by the union bound, with probability at least $1-2\delta=0.90$. <!--D:D-joint-090--> The procedure refuses to run with fewer than 50 calibration hospitals carrying records or a target pool under 10 records.

## What the certificate states

The certificate's statement for the published eICU split at the 10% budget is quoted as emitted, typography aside.

> Under the tagged assumption (exchangeability), with probability >= 0.95 over the draw of calibration sites, the M=100 influence-weighted answered-set risk, averaged over the population of sites from which the calibration sites were drawn, is <= 0.1. This bounds a site-population average, NOT any individual site's answered error rate: under between-site heterogeneity individual sites can exceed alpha while the average stays within budget, at a rate this certificate does not measure or bound. It is NOT a bound on this batch's realized error count, which exceeds alpha at binomial-dispersion rates even under a valid certificate. In the exchangeable mode the certified thresholds are a function of the calibration draw alone -- one 1-0.05 event shared by every target pool the certificate is applied to. The operative rung is the strictest certified alpha, a data-driven selection over the {0.05, 0.1} ladder; the selected claim holds jointly at probability >= 0.90. Concept shift and combined shift are OUT OF SCOPE and undetectable from unlabeled data -- the certificate is void there.

In plain words, with 95% confidence (90% for the reported budget): counting each hospital as at most 100 patients, across hospitals like those calibrated on, the share of answered cases called wrongly is at most the budget. "Tagged assumption (exchangeability)" and "In the exchangeable mode" refer to Assumption 1. A "site" is a hospital, the "M=100 influence-weighted answered-set risk" is $R_M$, "alpha" (0.1) is the 10% budget, and "binomial-dispersion rates" means chance variation in a finite batch. Because the certified threshold depends on the calibration hospitals alone, the 0.95 statement is made once and "shared by every target pool". The "ladder" of "rungs" is the two budgets, 5% and 10%; the "operative rung" is the reported budget, whose 0.90 is the joint confidence defined above. <!--label:D-joint-090-->

"Combined shift" is a change in outcome prevalence together with a change in the predictor-outcome relation (concept shift). <!--AUTHOR: confirm this gloss of "combined shift"--> Under Assumption 1 the certificate bounds a population parameter, not the number of errors in any realised batch, which can exceed the budget by chance even when the certificate is valid. <!--D:D-parameter-not-count--> A change in outcome prevalence alone is not named; Results reports it under "Outside the assumption". <!--label:D-shift-voids-->

## Checks on eICU

Each re-split's certificate was scored on its own held-out pool of 24 hospitals ($R_M$ against the budget), the pre-declared validity criterion. It was also applied to each held-out hospital, a diagnostic of dispersion with no target. <!--label:D-population-average--> A hospital or pool clearly exceeds the budget when the one-sided 95% Wilson lower bound on its own answered-case error is above it [@wilson1927]. Pre-declared leak screens, seven predictions and five failure criteria are reported against what was observed. The pre-declared screen on outcome prevalence by missingness covered only the two whole-row APACHE presence flags. <!--label:D-overcap-indicators--> A declared sensitivity arm kept only stays with complete APACHE records, a different hospital population.

## Simulation design

Each simulated cohort had 208 hospitals of unequal size, base prevalence 0.095 and a hospital random effect (scale 0.5) on outcome log-odds; predictors given the outcome were distributed identically across hospitals. Checks used 200 independent draws by default, hospital-disjoint 40/20/40 splits and a logistic model. Each certificate was scored on a fresh pool of 200 hospitals, an estimate of the population $R_M$; the target is at most a share $\delta$ of certified draws with $R_M$ there above the budget. Meeting it rules out only gross violation; the guarantee rests on the test under Assumption 1. Two diagnostics have no target: the share of draws where a single fresh hospital clearly exceeds the budget, and the mean share of pool hospitals above it. Checks covered validity, also at scales 1.0 and 2.0; prevalence shift (base rate 0.095 to 0.22); and concept shift, a changed predictor-outcome relation strong enough to push error above the budget. Others were the same test with each record as the unit (2,000-record subsamples), four alternative bounds at 60 to 400 simulated hospitals in total [@hoeffding1963; @maurerpontil2009; @student1908; @efron1979], label noise, two alternative models and influence caps from 25 to 5000.

## Secondary mode

Beside the walk above (the main walk), the software by default runs a secondary, label-shift mode that lets outcome prevalence differ; the higher threshold is deployed where both certify. No claim rests on it; it issued no certificate on eICU. "Default two-mode pipeline" marks results from archived simulation runs of both modes. There the secondary mode raised the deployed threshold on six, eleven and eight of 200 validity draws (scales 0.5, 1.0 and 2.0) and eight of 200 concept-shift draws. <!--D:D-two-mode--> The alternative-bounds and record-level comparisons and the influence-cap check ran the main walk alone; the secondary mode declined every draw of the prevalence-shift check.

## Statistical reporting

Intervals on rates are exact (Clopper-Pearson) 95% intervals [@clopperpearson1934]; some, computed from released per-draw counts, are marked post hoc. Those over the 20 re-splits are labelled nominal: re-splits partition one hospital list and are not independent. <!--label:D-resplits-not-independent--> Discrimination and calibration over re-splits are means with ranges, not confidence intervals. "Published split" means the one seeded re-split whose full certificate is released; its calibration intervals are percentile intervals from 2,000 hospital-bootstrap resamples.

## Software and AI-assisted code

The analysis code was written and edited with a large language model (Anthropic Claude) as a coding assistant, to the author's specification, and verified by the author through tests, fixed constants and byte-identical reruns. <!--D:D-ai-code--> Every released eICU output passes a check refusing record-level or hospital-level content.

# 4 Results

## Participants

Of 200,859 stays, 164,322 first stays at 207 hospitals formed the cohort, with 14,603 in-hospital deaths (Table 1). The cohort's mortality was 0.0889. The model is a retrospective day-1 instrument: 30.0% of stays, and 30.6% of stays ending in death, left intensive care before hour 24 (post hoc), so no real-time answer would have existed for them. <!--D:D-day1-instrument--> Across the 207 hospitals, the per-hospital mean share of missing values over the imputable predictor columns, before imputation, averaged 0.23 (median 0.20). Four blood-gas values were unrecorded on 78% of stays, and 6,919 stays had no day-1 APACHE row. In all, 3,996 patient identifiers appeared at more than one hospital (share 0.029, a lower bound); they were left unfiltered because a filter would be correlated with hospital. <!--D:D-cross-hospital-patients-->

## The certificate

The 10% budget was certified on all 20 re-splits (mean threshold 0.793; mean answered fraction 0.890; Table 2, Figure 2). The 5% budget was refused on all 20 re-splits: with 74 calibration hospitals its best estimated margin, 0.0171, was 0.44 times the information floor of 0.0385. <!--D:D-5pct-refused--> At the 10% budget the margin, 0.0458, was 1.26 times its floor of 0.0364. Both are exact values from a post hoc replay on the published split's auxiliary hospitals. The released certificate records a slightly different proxy (Supplementary Table S1). <!--label:D-margin-proxy--> Were 0.0171 the true margin, any valid test at this level would certify less than one time in five. On the published split the threshold was 0.850; 12,964 of 15,169 held-out stays were answered (0.855), with error among them 0.0419.

Scored on its own 24 held-out hospitals, $R_M$ averaged 0.0478 over the 20 re-splits (range 0.0348 to 0.0593). It exceeded 10% on 0 of 20 (exact 95% interval 0 to 0.168, nominal), the pre-declared validity criterion. The 20 re-splits partition one list of hospitals; they are not independent draws, cannot resolve a 0.05 rate, and bound gross violation only. <!--D:D-resplits-not-independent--> The validity evidence is the proof, not this count.

## Dispersion across hospitals

Applied to each held-out hospital, the certificates reached 477 of 480 hospital pools (Figure 3), where error among answered stays had median 0.0448 and interdecile range 0.0188 to 0.0776. The certificate bounds an average over the hospital population, not any single hospital: 7 of 477 pools, on two hospitals, clearly exceeded 10%; three pools had error above 20%. <!--D:D-population-average--> The rate, 0.0147, has a nominal exact 95% interval of 0.0059 to 0.030: the 477 pools are 184 hospitals recurring across re-splits. All seven pools held 100 to 249 records.

## What is deferred

On the published split, mortality was 0.0458 among answered stays against 0.0898 in the whole held-out pool, and 56% of deaths were deferred. The model predicted death for 63 of 12,964 answers (0.49%). On the same answered stays, always predicting survival would err on 0.0458 against the model's 0.0419; the model called 537 of the 594 deaths survivors. Always predicting survival for the whole pool also had error below 10%. <!--D:D-tradeoff--> The deferred 14.5% of that split's stays held 768 of the pool's 1,362 deaths. Mortality among them was 0.35. Deferring where deaths concentrate lowers the error among answered stays: with nothing deferred, the model's error averaged 0.0789 over the 20 re-splits (maximum 0.0902, post hoc), against 0.0478. Post hoc over the 20 re-splits, mortality averaged 0.0524 among answered stays, range 0.0388 to 0.0643, against 0.0874 in the pool, range 0.0788 to 0.1038; median sensitivity among answered stays was 0.1255 (range 0.096 to 0.1956; Supplementary Table S4).

## Who is deferred

Deferral and error rose with age (18 to 44 against 75 and over: mean deferred share 3.7% against 17.9%; mean error among answered stays 0.019 against 0.075, 3.9-fold); error among deferred stays is unresolved for the smallest ethnic strata. <!--D:D-age-gradient--> Deferred-stay cells under 100 records were suppressed on 20 of 20 re-splits for Native American, 19 for Asian and 15 for Hispanic patients. Every stratum mean of error among answered stays was under 10% (Table 3). Of 570 resolved stratum-by-re-split cells, 8 exceeded it (maximum 0.1203), six of them step-down-unit admissions (6 of 17 cells). In a descriptive, post hoc ranking, the Glasgow Coma Scale motor score most separated deferred from answered stays on all 20 re-splits (mean gap -0.31 logit units; Supplementary Figure S1); the ranking certifies nothing, and no clinician has rated it. <!--D:D-ranking-descriptive-->

## Model performance

Over the 20 re-splits the model's AUC on the whole held-out pool averaged 0.859 (range 0.843 to 0.871); APACHE-IVa averaged 0.860 on the 82.2% of records carrying its prediction. Among answered stays APACHE-IVa's AUC was the higher (0.820 against 0.810; denominators differ, Table 2). Mean calibration slope was 0.98 among answered stays and 0.86 among deferred stays, and mean expected calibration error 0.0065 against 0.0305 (Supplementary Table S5, Supplementary Figure S2). On the published split's 10,404 answered stays carrying an APACHE-IVa prediction, the paired Brier difference, APACHE-IVa minus the model, was 0.000975 (95% percentile hospital-bootstrap interval within one shared resample, 0.000136 to 0.001684), too small to carry clinical meaning. These post hoc figures are orientation, not a contest: the model was fitted on this cohort, APACHE-IVa was not.

## Pre-declared screens

No failure criterion fired; each leak screen was inside its pre-declared threshold (Supplementary Table S6). The model's AUC on the calibration hospitals averaged 0.862 over the re-splits. Removing the 49 missingness and presence columns cost at most 0.0063 of AUC. No single predictor reached the univariate AUC level pre-declared for review. For the day-1 APACHE row, the ratio of outcome prevalence, stays without the row over stays with it, was 0.506 against a pre-declared cap of 2.0. Absence still encodes stay length, so this is a caution, not a clearance. Two missingness indicators exceeded that cap (missing ejection fraction 4.333; missing elective-surgery flag 2.6552). The protocol's abort rule covered the two whole-row flags only, so both indicators remain in the model. The removal check above limits what they add to AUC; it does not exclude leakage. <!--D:D-overcap-indicators-->

## Predictions and sensitivity analysis

Of seven pre-declared predictions, three held, one held in part (207 hospitals against a pre-declared 208) and three failed, each in the benign direction. <!--D:D-prediction-tally--> The settlement, made after the fact, changes no certified number (Supplementary Table S6). Those that held were certification at 10% and refusal at 5% on 20 of 20 re-splits (pre-declared: at least 15), a mean answered fraction of 0.890, inside the pre-declared 0.60 to 0.95, and no secondary-mode certificate. The failures were a mean share of held-out hospitals above the budget of 0.027 (pre-declared: 0.05 to 0.30) and fewer per-hospital refusals than pre-declared. The third was an APACHE-absence indicator among the three leading predictors of deferral on only 2 of 20 re-splits, both times opposite to a leak. In the sensitivity arm (complete APACHE records: 190 hospitals, 135,127 stays, a different hospital population), the 10% budget was certified on 19 of 20 re-splits, with mean answered fraction 0.838 over those 19, and the 5% on none.

## Validity in simulation

Under Assumption 1 the 10% budget was certified on all 200 simulated draws and the 5% budget on none (default two-mode pipeline; Methods, "Secondary mode"). <!--label:D-two-mode--> On 0 of 200 did fresh-pool $R_M$ exceed 10% (exact 95% interval 0 to 0.018), at mean answered fraction 0.9828 at one fresh hospital per draw (operating characteristics: Supplementary Table S7). Mean fresh-pool $R_M$ was 0.0567, so far below the budget that this count is a weak test of error control. A harder check put the true mean exactly at the budget, where every certificate is wrong. The single test then certified on at most 4.5% of repetitions over 87 settings and the full walk on at most 4.7%, against a permitted 5% (post hoc; supplement, part A). Without the secondary mode (main walk alone), all 200 draws still certified without exceedance, at mean $R_M$ 0.0572 (Supplementary Table S8, $M=100$ row). At heterogeneity scales 1.0 and 2.0 no draw exceeded the budget, while the share of draws whose single fresh hospital clearly exceeded it went from 0.02 at the default scale to 0.10 and 0.095 (Supplementary Figure S3).

## Outside the assumption

Under the prevalence shift (population prevalence 0.104 to 0.231, above the base rates because of the hospital random effect), the main walk certified all 200 draws at the 10% budget. Of these certificates 97.5% exceeded the budget on a fresh shifted pool (exact 95% interval 0.943 to 0.992); a single fresh hospital clearly exceeded it on 39.5% of draws. One change in the predictor-outcome relation raised mean answered-case error at each draw's fresh hospital to 0.161. All 200 draws certified and 100% of certificates exceeded the budget, exact 95% interval 0.982 to 1 (default two-mode pipeline). <!--label:D-two-mode--> The certificate is void when outcome prevalence or the predictor-outcome relation changes in the hospital population as a whole: a changed relation cannot be detected from unlabelled data, and a prevalence change is not checked by the main walk (Supplementary Figure S4). <!--D:D-shift-voids-->

## Record-level comparison

The betting test was rerun on the same draws with each record as unit ($M=1$), on 2,000-record calibration and auxiliary subsamples (about 24 times the number of calibration hospitals). The hospital-level walk refused the 5% budget on all 400 draws at heterogeneity scales 0.5 and 2.0; the record-level test granted it at certify rates of 1.0 and 0.99 (Supplementary Figure S5). Of its certificates, 3.5% and 9.6% had fresh-pool $R_M$ above the budget, against a tolerance of 5% (7 of 200 and 19 of 198 certified draws; exact 95% intervals 0.014 to 0.071 and 0.059 to 0.146, post hoc). The 3.5% is within tolerance as a point estimate; the clear failure belongs to strong heterogeneity, scale 2.0. At the 10% budget no certificate of either test exceeded it.

## Alternative bounds and hospitals needed

Four other one-sided bounds were run at the default heterogeneity scale on identical per-hospital summaries, walk order and stopping rule (Figure 4a). Hoeffding [@hoeffding1963] and empirical Bernstein [@maurerpontil2009] are finite-sample; Student-t [@student1908] and a hospital bootstrap [@efron1979] are asymptotic. Hospital counts are totals, of which 40% calibrate; the 50-hospital minimum was not applied here. Among the finite-sample bounds compared, the betting test certified with the fewest simulated hospitals: the 10% budget on every draw from 150 in total and on none at 60 or 100. Empirical Bernstein reached 10% only at 400; Hoeffding never certified. The betting test certified the 5% budget, below the simulated outcome rate, on no draw at 208 hospitals or fewer, on 56 of 200 at 300 and on all 200 at 400 (separate default-pipeline sweep: Supplementary Table S3). <!--label:D-certificate-purpose-->

The two asymptotic bounds certified every budget at every hospital count and carry no finite-sample guarantee. At the 5% budget, pooled over the six counts, their certificates exceeded it on 0.049 of draws for the hospital bootstrap and 0.051 for Student-t. Both are about the 5% tolerance, not a breach (exact 95% intervals, post hoc: bootstrap 0.038 to 0.063, Student-t 0.039 to 0.065). The betting test showed no exceedance at either budget, nor did any bound at 10%.

## Influence cap and stress checks

With the cap $M$ varied from 25 to 5000 through the main walk alone, no value certified more often than the fixed $M=100$ (Supplementary Table S8). The 10% budget was certified on every draw up to $M=500$, on 6 of 200 at $M=1000$ and none at $M=5000$, where the quantity becomes record-weighted; the 5% budget at no $M$. At the 10% budget, as label noise rose from 0.01 to 0.04 the certify rate fell from 1.0 to 0.02 without exceedance (Figure 4b; 300 draws per level). A gradient-boosted model and a model denied two of the four informative predictors certified every draw without exceedance, the latter at an answered fraction of 0.88 against 0.98 (Figure 4c).

# 5 Discussion

## Principal findings

The certificate bounds the error among answered cases with the hospital as the unit, and is valid in finite samples under one stated assumption (Assumption 1). <!--label:D-assumption-exact--> Under strong simulated heterogeneity, the same test applied to records over-certified a 5% budget that the hospital-level test refused. On eICU, with 74 calibration hospitals (207 in the cohort), a certificate at the 10% budget appears issuable: it was issued on all 20 re-splits of this one cohort; the 5% budget was refused. <!--echo:D-5pct-refused--> A hospital network receives a retrospective answer-or-defer rule for day 1 and, under that assumption, a bound on its hospital-averaged error among answered cases.

## What the certificate is for

The certified 10% budget is above the cohort's mortality (0.0889), and on the published split predicting survival for everyone also has error below 10%. <!--echo:D-tradeoff--> The certificate is therefore not evidence of model skill, which is read from discrimination and calibration. <!--echo:D-certificate-purpose--> It is a documented bound, under Assumption 1, on the error of released answers, averaged across hospitals like those calibrated on. With too few hospitals it is refused, not weakened.

Capacity is counted in hospitals: 74 calibration hospitals on eICU, not the records they hold. A refusal calls for more calibration hospitals or a better model, not a budget chosen afterwards.

## Relation to existing work

The certificate complements clustered validation, which estimates performance [@tripodcluster2023], and record-level selective certificates, including one applied to eICU mortality models with patients as the unit [@yu2026governing]. In our simulation, a record-level certificate over-certified under strong heterogeneity. Certificates with a cluster as the unit exist in other settings [@gurram2026perfield; @khanmohammadi2026adapt; @guo2026session].

## Implications for use

The claim covers a hospital only as a member of the population the calibration hospitals were drawn from; Limitations state what that leaves unbounded. <!--label:D-population-average--> Ordinary differences between hospitals are part of the population averaged over. The certificate is void if the hospital population itself has shifted in prevalence or in how predictors relate to outcome (documentation practice, treatment thresholds, motor-score recording under sedation). <!--echo:D-shift-voids--> The eICU certificate describes 2014-2015 eICU hospitals; present-day use must calibrate on contemporary hospitals.

Deferrals would fall disproportionately on the oldest patients. <!--echo:D-age-gradient--> Whether that workload is acceptable is the hospital's decision, and reports should give the answered fraction by subgroup beside error. Its users are informatics teams and clinicians who review deferred stays.

## Limitations

The evidence is one cohort and its re-splits, which are not independent; the next evidence is a second multi-hospital cohort, not more re-splits. <!--echo:D-resplits-not-independent--> In simulation the 10% budget was certified at 150 hospitals in total and not at 100. A systematic review identified eICU as the only data set covering many hospitals among freely available adult intensive-care data sets [@jagesar2025sharing]. The guarantee rests on Assumption 1 (hospitals as independent draws from one population), which was not tested on eICU. <!--echo:D-assumption-exact--> Dependence shared by some hospitals could arise from patients seen at more than one hospital (see Participants), transfer networks, common ownership or shared data pipelines; none was quantified. <!--echo:D-cross-hospital-patients-->

No single hospital is bounded. <!--echo:D-population-average--> A per-hospital guarantee would need a bound on an upper quantile of hospital risk and substantially more hospitals. The model is a retrospective day-1 instrument; error among stays still in intensive care at hour 24 was not evaluated separately. <!--echo:D-day1-instrument--> The error counts missed deaths and false alarms alike at an inherited 0.5 decision threshold, nothing is certified about sensitivity, and the false-negative rate among answered stays that died ranged from 0.80 to 0.90 across the 20 re-splits (not pre-specified). <!--D:D-symmetric-error-->

The ranking of predictors by where the gate defers is descriptive; no clinician has rated it and its effect on decisions is untested. <!--echo:D-ranking-descriptive--> No healthcare professional evaluated the results. Nine APACHE fields, among them ventilation, intubation and active treatment, have no verified measurement time, so leakage from after day 1 is not excluded. The expected calibration error is a biased plug-in estimate. <!--echo:D-calibration-plugin--> We report no table of baseline characteristics, no confidence interval on the area under the ROC curve, no counts of records and deaths per training, auxiliary and calibration split, and no whole-pool calibration.

No covariate-shift correction or out-of-range screen is applied. The label-shift mode is not relied on: three of its four intervals are asymptotic and fell short of their nominal level in a supplementary check. <!--echo:D-labelshift-interval--> Apart from the influence cap, the fixed constants were not varied. The protocol was committed in the author's own repository and not registered (Methods, "Data source and protocol"). <!--echo:D-freeze-limits--> The eICU certificate concerns the hospital population the cohort samples (hospitals in that telehealth programme), not the finite eICU list or United States hospitals generally.

# 6 Conclusion

A hospital-level certificate of error among answered cases was issued at the 10% budget on all 20 hospital-disjoint re-splits of one eICU cohort, with 89.0% of held-out stays answered on average; the 5% budget was refused. <!--echo:D-5pct-refused--> Deferring stays where deaths concentrate lowers the error among answers. <!--echo:D-tradeoff--> The certificate bounds an average over a population of hospitals, assuming the calibration hospitals are independent draws from it, and bounds no single hospital. <!--echo:D-population-average--> <!--echo:D-assumption-exact--> It does not survive a population-wide change in prevalence or in the predictor-outcome relation. <!--echo:D-shift-voids--> Validity does not depend on the model; whether a certificate is issued depends on the model's error and the number of hospitals. The procedure applies to any risk model that gives a confidence score, wherever calibration data from enough separate hospitals are available centrally.

# Supplementary Information

## A. Proof of validity, the information floor, and a counterexample

We show that the crossing rule $\sup_t K_t \ge 1/\delta$ (Methods, under the betting test) is a finite-sample level-$\delta$ test of $H_0: \mathbb{E}[Z] \ge \alpha$.

*(i) Boundedness.* Each term of the inner sum in $Z_c$ lies in $[-\alpha, 1-\alpha]$, so the prefactor $g_c/(M n_c)$ scales the sum into $[-\alpha\, g_c/M,\ (1-\alpha)\, g_c/M] \subseteq [-\alpha, 1-\alpha]$ because $g_c \le M$; adding $\alpha$ places $Z_c \in [0,1]$.

*(ii) Null equivalence.* Both $R_M = \mathbb{E}[g_c a_c e_c] / \mathbb{E}[g_c a_c]$ and $\mathbb{E}[Z]$ are expectations over the population of hospitals from which the calibration hospitals are drawn. By the identity $Z_c - \alpha = g_c a_c (e_c - \alpha)/M$ of Methods, $\mathbb{E}[Z] - \alpha = \mathbb{E}[g_c a_c (e_c - \alpha)]/M$. Its sign is the sign of $\mathbb{E}[g_c a_c e_c] - \alpha\,\mathbb{E}[g_c a_c]$ and hence, whenever $\mathbb{E}[g_c a_c] > 0$, of $R_M - \alpha$. If $\mathbb{E}[g_c a_c] = 0$, no hospital answers almost surely, every summary equals $\alpha$, every wealth factor is 1, and the test cannot certify. Testing $\mathbb{E}[Z] \ge \alpha$ is therefore exactly testing $R_M \ge \alpha$, for the population average and for no individual hospital.

*(iii) Supermartingale.* This step uses Assumption 1. Without it, a hospital-specific mean $\mu_t < \alpha$ gives a factor with conditional expectation $1 + \lambda_t(\alpha - \mu_t) > 1$ even when the population average satisfies $H_0$. The bet $\lambda_t$ is predictable, a function only of summaries already processed, so it is $\mathcal{F}_{t-1}$-measurable and factors out:

$$\mathbb{E}\bigl[1 + \lambda_t(\alpha - Z_t) \mid \mathcal{F}_{t-1}\bigr] = 1 + \lambda_t\bigl(\alpha - \mathbb{E}[Z_t \mid \mathcal{F}_{t-1}]\bigr) = 1 + \lambda_t\bigl(\alpha - \mathbb{E}[Z]\bigr) \le 1,$$

the last inequality because $\lambda_t > 0$ and $\mathbb{E}[Z] \ge \alpha$ under $H_0$. The cap at $0.9/(1-\alpha)$ also keeps every realised factor $1 + \lambda_t(\alpha - Z_t) \ge 0.1 > 0$, so $K_t$ is a nonnegative supermartingale with $K_0 = 1$. The processing order enters only through predictability: any order fixed without reference to the calibration summaries preserves it.

*(iv) Ville.* For such a process, $P(\sup_t K_t \ge 1/\delta) \le \delta$ [@ville1939], so the crossing rule has finite-sample level $\delta$. It needs no asymptotics and no assumption beyond (i) and Assumption 1. At the boundary, $\mathbb{E}[Z] = \alpha$, every certificate is wrong, and a post hoc simulation counted how often one is issued. It covered both budgets, 50, 74, 83 and 160 hospitals, eight laws for the summaries, and three for hospitals of simulated size whose error rates average the budget. Each of the 87 settings had 400,000 repetitions. The highest rate was 4.54% (exact 95% interval 4.48% to 4.61%), at the 10% budget with 160 hospitals, a few of them always wrong. In 62 settings no repetition certified: the test is conservative when the summaries vary little, and with 50 hospitals it cannot certify the 5% budget even if every summary is zero. The walk over 23 thresholds certified on at most 4.7% of 20,000 repetitions (4.44% to 5.03%). Ordering that walk by the calibration hospitals, which the method forbids, raised the rate to 35% or more, so the check can detect a broken level.

*The threshold walk and the two budgets.* The threshold order is fixed on the auxiliary hospitals, independently of the calibration summaries; each threshold is tested at the full $\delta$, and the walk stops at its first failure. If the walk certifies any threshold whose null hypothesis is true, it has rejected the earliest such threshold in the order. Under Assumption 1 and by (iv), that happens with probability at most $\delta$, so the level is spent once [@angelopoulos2021ltt; @westfall2001fixedsequence]. The two budgets are separate tests, and reporting the stricter one that certifies costs the union bound: the reported claim holds jointly with probability at least $1-2\delta = 0.90$.

*The information floor.* Let the summaries have law $P$ with mean $\alpha - m$, $m > 0$. Let $Q$ draw from $P$ with probability $1-\varepsilon$ and return the value 1 otherwise, with $\varepsilon = m/(1-\alpha+m)$. Then $Q$ has mean $\alpha$, satisfying $H_0$, and $Q^{\otimes n} \ge (1-\varepsilon)^n P^{\otimes n}$ setwise. Every valid level-$\delta$ test certifies under $P$ with probability at most $\delta(1-\varepsilon)^{-n} = \delta(1+m/(1-\alpha))^n \le \delta e^{nm/(1-\alpha)}$. The last bound is below one exactly when $m < \ln(1/\delta)(1-\alpha)/n$. The middle bound reaches one at $m^\ast = (1-\alpha)(\delta^{-1/n}-1)$, attained whenever $m^\ast \le \alpha$, that is, $n \ge \ln(1/\delta)/\ln(1/(1-\alpha))$. At $\delta = 0.05$ that is 59 or more hospitals at the 5% budget and 29 at the 10% budget. Below these counts no valid test at this level can certify with certainty, even when every summary is zero: the probability is at most $\delta(1-\alpha)^{-n} < 1$. These are limits for any valid test, not this test's own minimum number of hospitals, which is not reported.

With 74 calibration hospitals the floor is 0.0364 at the 10% budget and 0.0385 at the 5% budget; the exact margins on the published split, post hoc, were 0.0458 and 0.0171.

*A counterexample for capping observed errors.* Take 140 hospitals of 20 records with zero errors beside 10 hospitals of 2,000 records at 20% error, everything answered, for a record-weighted error of 17.5%. Truncating each hospital's realised signed contribution $T_c = e^{\text{cnt}}_c(1-\alpha) - (n_c - e^{\text{cnt}}_c)\,\alpha$ at 1 caps the ten large hospitals' adverse evidence at $+1$, while every error-free hospital keeps its full $-1$. An empirical-Bernstein upper bound [@maurerpontil2009] on the truncated contributions certifies the 5% budget at $\delta = 0.05$. The certificate is false: the record-weighted error is 3.5 times the budget, and $R_M$ is 5.3%, also above it. With influence weights the summaries have mean above $\alpha$, and the betting test does not reject.

## B. Fixed constants

**Table S2. Fixed constants, role and basis.** A unit test compares every value with its literal. Fixing a value before results were read shows that it was not tuned, not that it is optimal. Only $M$ is varied (Table S8; 1 in the record-level comparison).

| Constant | Value | Role | Basis for the value |
|-----|-----|-------|--------------|
| Protocol seed | 20260721 | root of every random stream in the simulations, the eICU run and the certification package, except the post hoc calibration panel's, through NumPy `SeedSequence` (part I) | arbitrary by design; the only requirement is that it is fixed in advance and never re-drawn |
| Split fractions | 0.40 / 0.20 / 0.40 | hospital-disjoint training / auxiliary / calibration shares | set a priori, not optimised: fitting and certification take equal shares, and the auxiliary set the smallest, since it only orders the walk and fits the secondary mode's correction |
| Budgets $\alpha$ | $\{0.05,\ 0.10\}$ | the two certified budgets | conventional error budgets; Table S3 shows which is reachable at which number of hospitals |
| Confidence $\delta$ | 0.05 | certificate error probability | convention |
| Influence cap $M$ | 100 | $g_c = \min(n_c, M)$ | places the estimand near the equal-weight-per-hospital end of the range that runs to equal weight per record: $\approx 90\%$ of simulated hospitals are capped. Varied in Table S8 |
| Threshold grid | 23 points, $0.55$ to $0.99$ step $0.02$ | candidate operating points | starts at 0.55 because the confidence score lies in $[0.5,1]$ and a threshold of 0.5 answers everything. The walk spends no $\delta$ on grid size, so resolution leaves the level unchanged but not the outcome: each added threshold walked before the deployed one is one more test that can stop the walk, and a finer grid can move the deployed threshold either way |
| Bet cap | $0.9/(1-\alpha)$ | keeps every wealth factor $\ge 0.1 > 0$ | required for the *nonnegativity* that Ville's inequality needs (part A, steps iii and iv), not for the supermartingale inequality itself; carried over unchanged from an earlier implementation |
| Variance floor | $10^{-8}$ | guards a zero variance estimate | numerical |
| Starting mean and variance $(\hat\mu_0, \hat\sigma^2_0)$ | $(0.5,\ 0.25)$ | running-moment initialisation, counted as one pseudo-observation | the maximum-variance start for a $[0,1]$ variable; being data-independent is what keeps $\lambda_t$ predictable |
| Minimum calibration hospitals | 50 record-carrying | hard gate | adequacy of the number of hospitals, deliberately distinct from the betting test's information floor; the two failures have different remedies |
| Minimum target pool | 10 records | hard gate | no answered-case error rate is meaningful below it; the procedure refuses rather than emit one |
| Model $C$ / maximum iterations | 1.0 / 2,000 | L2-regularised logistic model | library default regularisation; the iteration cap is set for convergence, not selected |

*Secondary mode.* Its confidence is split evenly, 0.025 for its four intervals and 0.025 for its test, with 2,000 bootstrap resamples within 4,000 attempts. It declines below a confusion-rate gap of 0.10 or with two to nine target hospitals. One floor was added post hoc: it declines when fewer than ten auxiliary hospitals carry either outcome class. No reported number moved.

*Fixed after the data had been seen.* The calibration panel's constants enter no certificate. Its seven probability bins have edges 0, 0.02, 0.05, 0.10, 0.20, 0.35, 0.55 and 1.01, a sentinel above 1. Its intervals are two-sided 0.95 percentile intervals from 2,000 hospital-bootstrap resamples within 4,000 attempts. Its slope-intercept fit is reported only once the step falls below $10^{-8}$ within 100 iterations.

## C. The secondary label-shift mode

The secondary mode assumes that only outcome prevalence differs between a target hospital and the calibration hospitals; the distribution of predictors given the outcome must be the same. It estimates the target prevalence from the model's positive-call rate on unlabelled target records and reweights calibration records by outcome class. Where both modes certify, the higher threshold is deployed. No claim in this paper rests on the mode.

For a single target hospital, three of the secondary mode's four intervals are asymptotic. A post hoc simulation check measured the joint miscoverage of all four at 0.042 to 0.056 against a nominal 0.025 at most. <!--D:D-labelshift-interval--> The shortfall touches no eICU certificate, because the mode issued none.

Under the simulated prevalence shift it declined all 200 draws: 194 because no threshold certified and 6 because its inputs failed a range check. On eICU it fitted all 20 pooled held-out sets and certified nothing; the estimated prevalence odds ratio was 0.668 on the published split and ranged from 0.668 to 1.744. The pre-declared prediction that it would contribute no certificate held. Its pre-declared most common reason for declining held on only 7 of 20 re-splits (Table S6).

In the archived simulation runs the mode raised the deployed threshold, to between 0.61 and 0.85, on six of 200 validity draws at the default heterogeneity scale. It did so on eleven and eight of 200 validity draws at scales 1.0 and 2.0, and on eight of 200 concept-shift draws. The released file of the hospital-count sweep records no mode.

## D. Sensitivity to the influence cap

Table S8 replays all 200 archived validity draws (heterogeneity scale 0.5) through the main walk alone. Each row re-derives the walk order and the walk at its own $M$, and scores $R_M$ at that $M$ on the fresh 200-hospital pool. The $M=100$ row is the main-walk-alone counterpart of the validity result: all 200 draws certified at the 10% budget, none exceeded it, and mean fresh-pool $R_M$ was 0.0572. The default two-mode pipeline gave 0.0567 on the same pools. The difference comes from the six draws whose archived threshold was the secondary mode's.

**Table S8. Influence-cap sweep, main walk alone (200 draws per row).** The fixed value is $M=100$. "Records beyond cap" is the share of calibration records above $M$, not the share of hospitals capped. A dash means nothing certified. The mean answered fraction is the answered share of evaluation-pool records. Its $M=100$ entry, 0.9838, is a different statistic from the validity result's 0.9828, the mean over each draw's single fresh hospital; the two are not comparable.

| $M$ | Records beyond cap | 10% budget: certify rate | Mean threshold | Mean answered fraction | Mean $R_M$ at this $M$ | Share with $R_M$ above 10% | 5% budget: certify rate |
|---|---|---|---|---|---|---|---|
| 25 | 0.964 | 1.00 | 0.552 | 0.9843 | 0.0574 | 0.00 | 0.0 |
| 50 | 0.929 | 1.00 | 0.552 | 0.9843 | 0.0574 | 0.00 | 0.0 |
| **100** | 0.861 | 1.00 | 0.554 | 0.9838 | 0.0572 | 0.00 | 0.0 |
| 200 | 0.743 | 1.00 | 0.566 | 0.9799 | 0.0558 | 0.00 | 0.0 |
| 500 | 0.499 | 1.00 | 0.688 | 0.9388 | 0.0421 | 0.00 | 0.0 |
| 1000 | 0.289 | 0.03 | 0.827 | 0.8714 | 0.0270 | 0.00 | 0.0 |
| 5000 | 0.000 | 0.00 | — | — | — | — | 0.0 |

## E. Simulation detail

By default each simulated cohort has 208 hospitals, with clipped-lognormal sizes of about 20 to 5,000 records, and eight predictors, four of them informative. The distribution of predictors given the outcome is the same at every hospital; prevalence differs between hospitals through the random effect.

**Table S3. Hospital-count sweep in simulation (default two-mode pipeline; 200 draws per point).** <!--label:D-two-mode--> Certify rate and, over certifying draws at that pipeline's deployed thresholds, mean answered fraction at one fresh hospital per draw; a dash means nothing certified. Hospitals are counted in total. Refusals at 60 and 100 hospitals come from the rule requiring 50 calibration hospitals. The 0.285 at 300 hospitals is this sweep's rate; Figure 4 plots separate draws. The first pre-declared prediction (Table S6) cites this sweep.

| Hospitals | 10% budget: certify rate | 10% budget: answered fraction | 5% budget: certify rate | 5% budget: answered fraction |
|---|---|---|---|---|
| 60 | 0.0 | — | 0.0 | — |
| 100 | 0.0 | — | 0.0 | — |
| 150 | 1.0 | 0.9372 | 0.0 | — |
| 208 | 1.0 | 0.9818 | 0.0 | — |
| 300 | 1.0 | 0.9754 | 0.285 | 0.7296 |
| 400 | 1.0 | 0.9641 | 1.0 | 0.8516 |

**Table S7. Operating characteristics in simulation at the 10% budget (default-pipeline values).** <!--label:D-two-mode--> Records are pooled over the 200 fresh pools of the validity check at the model's 0.5 threshold.

| Set | Records | TP / FP / FN / TN | Positive fraction | Error | Sensitivity | Specificity | PPV | NPV |
|---|---|---|---|---|---|---|---|---|
| Answered | 27,972,430 | 1,487,807 / 366,089 / 1,218,592 / 24,899,942 | 0.0968 | 0.0567 | 0.550 | 0.986 | 0.803 | 0.953 |
| Deferred | 517,230 | 128,494 / 109,406 / 125,909 / 153,421 | 0.4919 | 0.4550 | 0.505 | 0.584 | 0.540 | 0.549 |

**Figure S3. Validity in simulation.** (a) Share of certificates whose fresh-pool $R_M$, the certified average, exceeded the budget, with the permitted 5% (dashed); none was issued at the 5% budget. (b) Share of draws whose realised answered-case error at one fresh hospital exceeded 10%, by number of answered cases, against a binomial reference (2, 24, 54 and 120 draws from left to right; 0.0556 against 0.4838 for 100 to under 300 cases). On 16 of the 200 draws that error was above 10%, which is chance and dispersion at one hospital, not a breach of the certified average. (c) At the 10% budget, by heterogeneity scale, the share of certificates whose fresh-pool $R_M$ exceeded the budget and the share of draws whose fresh hospital clearly exceeded it. The permitted 5% (dashed black) applies to the certified average only; the single-hospital share is a diagnostic with no target. These are default-pipeline values, as are the mean shares of pool hospitals above the budget at the three scales: 0.055, 0.1285 and 0.1634. <!--label:D-two-mode-->

**Figure S4. Concept shift in simulation; the certificate is expected to fail.** Share of draws whose single fresh hospital clearly exceeded the budget: 70.0% at the 10% budget, a default-pipeline value (the secondary mode set the threshold on eight of 200 draws). <!--label:D-two-mode--> No certificate was issued at the 5% budget. The dashed line is a visual reference only. Exceedance on the certified quantity (100% of certificates) is not plotted.

**Figure S5. Record-level comparison in simulation (200 draws per setting).** Certify rate (light bars) and share of certificates whose fresh-pool $R_M$ exceeded the budget (dark hatched bars), for the hospital-level walk and the record-level test at two heterogeneity scales, at the 5% budget (a) and the 10% budget (b). The dashed line is the permitted 5%. At the 5% budget the hospital-level walk issued no certificate, and 3.5% and 9.6% of the record-level certificates exceeded the budget.

## F. Protocol material for the eICU study

*Omitted cohort filters.* There is no length-of-stay floor: conditioning on survival to a horizon removes the patients who die fastest, and does so differently by hospital. There is no minimum number of stays per hospital: a 500-stay minimum leaves 99 of the 207 hospitals, about 30 calibration hospitals, below the 50 the procedure requires. The primary analysis has no APACHE-availability filter: 17 of the 207 hospitals have no APACHE result rows, so the filter would delete whole hospitals and change the population averaged over.

*Chronology.* The repository begins at the protocol commit (9f25b49, 2026-07-30) and has no earlier history. The amendment was committed 4 h 18 min after that commit and the certified run 4 h 31 min after it, on the author's own clock. Later edits to the protocol file, including dated errata, are in the repository history.

**Table S6. Predictions, failure criteria and screens: pre-declared against observed.** Settled after the data were read; the settlement changes no certified number. The codes in the first column are the protocol's.

| Item | Pre-declared | Observed | Outcome |
|------|-------|------|---|
| P1 | 10% budget certified and 5% not, on at least 15 of 20 re-splits | 20 of 20 | held |
| P2 | mean share of held-out hospitals above the budget inside 0.05 to 0.30 | 0.027; inside on 2 of 20 re-splits | failed, benign |
| P3 | secondary mode contributes no certificate | none | held |
| P4 | an APACHE-absence indicator among the three leading predictors of deferral | on 2 of 20 re-splits, both in the direction opposite to a leak | failed, benign |
| P5 | per-hospital refusal for one to six of the 24 held-out hospitals | three of 480 pools | failed, benign |
| P6 | mean answered fraction inside 0.60 to 0.95 | 0.890 | held |
| P7 | 208 hospitals; at most 195 with APACHE results; cohort size inside its interval | 207; 190; 164,322 stays | held in part |
| Failure: validity | $R_M$ above the budget on more than 0.05 of certified re-splits | 0 of 20 | not fired |
| Failure: feasibility | no budget certified, or too few stays answered | 10% on 20 of 20; 0.890 answered | not fired |
| Failure: protocol integrity | any integrity check of the run fails | none failed | not fired |
| Failure: leak | either AUC screen below, or the 5% budget certified with near-zero error | screens passed; 5% never certified | not fired |
| Failure: population | cohort hospitals materially below 208 | 207 | not fired |
| Screen: model AUC on calibration hospitals | ceiling 0.90 | mean 0.862; range 0.854 to 0.867 | inside |
| Screen: AUC cost of removing the 49 missingness and presence columns | cap 0.05 | at most 0.0063 | inside |
| Screen: univariate AUC, each of 161 predictors | review above 0.75 | none above; nine columns of unverified timing 0.41 to 0.69 | inside |
| Screen: outcome prevalence, stays without the day-1 APACHE row over stays with it | cap 2.0 on the ratio; whole-row flags only | 0.506 | inside |

The secondary mode's pre-declared reason for declining held on 7 of 20 re-splits; one prediction was re-read as a leak alarm before the data were read; one prediction's comparison values were mis-quoted and corrected in a dated erratum. <!--D:D-registered-detail--> The re-read prediction is the APACHE-absence one: with the leak screens clear, its failure is the healthy reading. The mis-quoted values belong to the prediction on the share of hospitals above the budget; they were single-hospital rates of clear exceedance, a different statistic. Like for like, eICU's 0.027 sits below the generator's 0.055, and the verdict is unchanged. The nine columns are APACHE fields (`activetx`, `thrombolytics`, `graftcount`, `electivesurgery`, `ventday1`, `oobventday1`, `oobintubday1`, `ima`, `midur`). Passing the univariate screen clears them under the protocol's rule but does not establish their timing. The protocol's conditional second sensitivity arm was not triggered: the prevalence ratio stayed under its cap and no leak alarm fired on any re-split.

## G. Post-hoc analyses and corrections

Analyses added after the data were read are labelled post hoc and listed in Table S1, with the file each comes from; none changes a certified number. <!--D:D-posthoc-label--> The margins quoted in Results are exact post hoc values; the released certificate records a proxy (0.0462 and 0.0166) that puts each budget on the same side of its floor. <!--D:D-margin-proxy--> The 10% budget's exact margin, 0.0458, and the published split's mortality among answered stays, 0.0458, are different quantities that happen to coincide.

**Table S1. Post-hoc analyses and corrections.** "After" means after the eICU data were read.

| What | When | Released file | Effect on a certified number |
|-------|---|------|---|
| Protocol amendment (one malformed value; Methods) <!--label:D-amendment-A6--> | after | `EICU-PROTOCOL.md` | none |
| Stays leaving intensive care before hour 24 (30.0%; of deaths 30.6%) | after | `experiments/out/EICU_preflight.json` | none |
| Exact margins (0.0458; 0.0171) beside the released proxy (0.0462; 0.0166) | after | `experiments/out/EICU_margin_exact.csv` | none |
| Whole-pool discrimination rows and the model's answered-stay rows (Table 2; Table S5) | after | `experiments/out/EICU_comparator.csv` | none |
| Subgroup table (Table 3) | after | `experiments/out/EICU_subgroups.csv` | none |
| Calibration panel (Figure S2; Table S5) | after | `experiments/out/EICU_reliability_panel.json` | none |
| Operating characteristics among answered stays (Table S4); error with nothing deferred | after | `experiments/out/EICU_reliability_panel.json` | none |
| Ranking of predictors by deferral (Figure S1) | after | `experiments/out/EICU_diagnostics.json` | none |
| Exact intervals on simulation rates marked post hoc | after the results | per-draw counts in `experiments/out/` | none |
| Settlement of the seven predictions (Table S6) | after | `experiments/out/predictions.md` | none |
| Correction: one prediction's pre-declared comparison values were mis-quoted | after; dated erratum | `EICU-PROTOCOL.md` | none; verdict unchanged |
| Hospital pools grouped by size (Figure 3), from the per-hospital table the protocol lists, which is not released | after | `experiments/out/EICU_hospital_summary.json` | none |
| Secondary mode: added floor of ten auxiliary hospitals per outcome class | after the results | `certgate/shift.py` | none |
| Betting test with the true mean exactly at the budget (part A) | after the results | `experiments/out/boundary_level.csv` | none |
| Secondary mode: simulation check of its four intervals (part C) | after | `experiments/out/label_shift_intervals.csv` | none |

## H. Extended eICU results

**Table S4. Operating characteristics among answered stays, 20 eICU re-splits (post hoc).** Derived from the released calibration-panel file at the model's 0.5 threshold. FNR: false-negative rate.

| Scope | Metric | Min | Median | Max |
|---|---|---|---|---|
| answered | sensitivity | 0.096 | 0.1255 | 0.1956 |
| answered | specificity | 0.9951 | 0.998 | 0.9995 |
| answered | PPV | 0.6446 | 0.7667 | 0.9048 |
| answered | NPV | 0.9447 | 0.9521 | 0.9661 |
| answered | FNR | 0.8044 | 0.8745 | 0.904 |

**Table S5. Discrimination and calibration, 20 eICU re-splits (descriptive).** Top row: pre-declared leak screen. The two APACHE-IVa rows among answered stays are protocol outputs; the other rows are post hoc. Calibration error uses seven fixed bins; slope and intercept share one fit.

| Set | Statistic | Mean | SD | Min | Max |
|---|---|---|---|---|---|
| calibration hospitals | model AUC | 0.8618 | 0.0037 | 0.8544 | 0.8672 |
| held-out pool | model AUC | 0.8593 | 0.0062 | 0.8429 | 0.8707 |
| held-out pool | model Brier | 0.0616 | 0.0036 | 0.0561 | 0.0693 |
| held-out pool, APACHE subset | APACHE-IVa AUC | 0.8601 | 0.0067 | 0.8480 | 0.8711 |
| held-out pool, APACHE subset | APACHE-IVa Brier | 0.0630 | 0.0031 | 0.0584 | 0.0687 |
| answered stays | model AUC | 0.8098 | 0.0145 | 0.7649 | 0.8326 |
| answered stays | model Brier | 0.0428 | 0.0053 | 0.0328 | 0.0503 |
| answered stays, APACHE subset | APACHE-IVa AUC | 0.8203 | 0.0077 | 0.8053 | 0.8365 |
| answered stays, APACHE subset | APACHE-IVa Brier | 0.0437 | 0.0055 | 0.0317 | 0.0505 |
| answered stays | calibration slope | 0.9795 | 0.0644 | 0.8664 | 1.0978 |
| answered stays | calibration intercept | $-0.0607$ | 0.2156 | $-0.4759$ | 0.3057 |
| answered stays | expected calibration error | 0.0065 | 0.0022 | 0.0032 | 0.0110 |
| deferred stays | calibration slope | 0.8619 | 0.0790 | 0.7151 | 1.0028 |
| deferred stays | calibration intercept | $-0.1097$ | 0.1439 | $-0.3748$ | 0.1294 |
| deferred stays | expected calibration error | 0.0305 | 0.0126 | 0.0102 | 0.0525 |

On the published split (post hoc), expected calibration error was 0.004757 among answered stays (95% percentile hospital-bootstrap interval 0.002591 to 0.009664) against 0.022430 among deferred stays. The answered-stay slope was 1.082649 (0.991115 to 1.233626), and the paired Brier difference (Figure S2) 0.000975. The expected calibration error is a biased plug-in estimate, and its interval covers the biased quantity. <!--D:D-calibration-plugin-->

**Figure S2. Calibration panel on eICU (post hoc, descriptive; certifies nothing).** (a) Calibration curves of answered and deferred stays; the published split is joined, the other re-splits are small open symbols, in the lowest-risk bins hidden beneath it. The published split is re-split 1 (replicate 0 in the released files). (b) Paired Brier difference per re-split, APACHE-IVa minus the model, among answered stays with an APACHE-IVa prediction, with hospital-bootstrap intervals; the published split is filled.

**Figure S1. Where the gate defers on eICU (descriptive, post hoc).** (a) Answered-minus-deferred difference in mean absolute contribution to the logit for ten leading predictors; negative means larger among deferred stays. Circles are re-splits, diamonds their means; the right-hand column counts the re-splits that ranked the predictor among their ten largest differences, the only ones plotted. (b) Each re-split's three leading predictors, ranked by absolute difference (1 is the largest); a plus sign and heavy outline mark a contribution larger among answered stays. The right-hand column counts the re-splits. The timing of the two "at any time, day 1" fields is unverified (part F). No number here is certified. <!--label:D-ranking-descriptive-->

## I. Reproducibility and AI-assisted code

Every result regenerates from the released code under the environment pinned in `requirements.txt`; identical inputs give byte-identical certificates on the same platform. Every write of the eICU pipeline passes a gate that refuses record-level keys and arrays longer than 512 elements. What is released must also pass `experiments/release_rule.py`: no row, value or plotted point describes one hospital, and counts of 1 to 10 patients are masked. Two exceptions remain: counts of right and wrong predictions over a whole 24-hospital pool, and the number of stays with unrecorded sex, which subtraction gives. Some subgroup rates are masked for the same reason, so the means of Table 3 regenerate only with data credentials. Without data credentials a reader can regenerate every simulation figure and table, the derivations from released aggregates (Tables S4, S7 and S8; Figures 3 and S1), and a pipeline run on mock data with the eICU schema. The eICU results need credentialed data.

The processing order of the calibration hospitals comes from a generator seeded by the protocol seed and the budget; the software also passes a mode index and a hashed analysis tag, both fixed in advance. A fresh order is drawn for each threshold tested, in the sequence the walk tests them. Another seed could move the deployed threshold, but not the validity. No outcome data and no target identifier enter the seed (`certification_rng`, `fixed_sequence_walk` and `wsr_reject` in `certgate/certify.py`). The walk order is a default sort of the mean per-hospital summaries on the auxiliary hospitals (`walk_order` in the same file), so ties in the estimated margin follow the sorting routine's default order; no explicit rule is set.

The analysis code and its tests were written with a large language model (Anthropic Claude) as a coding assistant, to the author's specification, and verified by the author in three ways. <!--label:D-ai-code--> Unit tests compare every fixed constant with its literal value, fix the certificate's statement as an exact string, and record the confidence spent at each call of the test. A replay reproduces the certified threshold of every archived validity draw at the default heterogeneity scale deployed by the main walk (194 of 194). A re-run of the eICU pipeline reproduces the released certificate exactly, apart from its timestamp and one diagnostic of the secondary mode. That diagnostic, the share of deaths among answered stays implied by the mode, was corrected after release; no number in this paper uses it.

These are the main commands, run from the repository root. `OUT` is any directory outside `experiments/`, so no saved output is overwritten; `EXTRACT` is the credentialed data. The commands without `--out` only print.

```
python -m experiments.paper_numbers      # recomputes the printed numbers from the saved results
python -m experiments.run_synthetic --out OUT/sim      # simulation
python -m experiments.simulation_tables      # Tables S7, S8
python -m experiments.boundary_level --out OUT/boundary      # boundary check, part A
python -m experiments.label_shift_intervals --out OUT/intervals      # interval check, part C
python -m experiments.run_eicu --data EXTRACT --replicates 20 --out OUT/eicu      # eICU (credentialed)
python -m experiments.run_eicu --data EXTRACT --preflight --out OUT/profile      # data profile (credentialed)
python -m experiments.run_eicu --data EXTRACT --arm apache-complete --replicates 20 --out OUT/sens      # sensitivity arm (credentialed)
python -m experiments.eicu_margin --data EXTRACT --out OUT/margin      # exact margins (credentialed)
python -m experiments.settle_predictions --out OUT/predictions      # Table S6
python paper/figures-src/render_figures.py --out OUT/figures      # Figures 2 to 4, S1 to S5, from released data
CERTGATE_EICU=1 python -m pytest tests/test_eicu_mock.py      # mock eICU run; no certificate expected
```

## J. Literature search

The search, the screening and the reading were done by language-model agents (Anthropic Claude) that the author directed, not by human reviewers. The search was run on 6 December 2026 in ten lanes: arXiv keyword families, forward- and co-citation searches, conference proceedings and OpenReview, PubMed and Europe PMC, target-journal searches, a status check of cited preprints, and semantic and web search. The window opened on 1 June 2026; forward-citation searches covered all years. These counts describe the search, not the study. The main round returned 254 records, 245 of them in neither the bibliography nor an earlier search. At least one of two screening agents advanced 220. Then 41 papers, five already held, were assigned to full reading, with disputed classifications put to a further agent. The unit of independence was checked separately for 35, two of them among the 41 and three then read in full. A second round by two agents and a closing round by three followed. Most full texts were read through a summarising tool.

## K. Reporting checklists (separate file)

Completed TRIPOD+AI (with its abstract list) and TRIPOD-Cluster checklists, with section references, are supplied as a separate supplementary file [@collins2024tripodai; @tripodcluster2023]. They record the stated reporting gaps: no table of baseline characteristics, no confidence interval on the AUC, and no counts of records and deaths per split. Also not reported are who scored the bedside predictors, a comparison of development and evaluation distributions, risk of bias by hospital, per-hospital discrimination or calibration, and background on health inequalities.

# CRediT authorship contribution statement

**Tony Zhang:** Conceptualization, Methodology, Software, Formal analysis, Investigation, Writing – original draft, Writing – review & editing. <!--AUTHOR: confirm these roles; add Data curation, Validation or Visualization only if you would defend them; Supervision and Funding acquisition do not apply-->

# Declaration of competing interest

The author declares no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper. <!--AUTHOR: the journal wants this declaration generated with the publisher's declarations tool and uploaded as a Word file; make this text match that file-->

# Funding

This research did not receive any specific grant from funding agencies in the public, commercial, or not-for-profit sectors.

# Ethics statement

The simulated cohorts involve no human participants and no patient data. The eICU analysis is a retrospective secondary analysis of the eICU Collaborative Research Database v2.0, a de-identified database of intensive-care stays that PhysioNet distributes under credentialed access [@pollard2018eicu; @pollard2026physionet]. The data descriptor states that all tables are de-identified to the Safe Harbor provision of the US Health Insurance Portability and Accountability Act, with the re-identification risk certified as meeting Safe Harbor standards [@pollard2018eicu]. It also states that hospital and unit identifiers were removed to protect the privacy of contributing institutions and providers. The database's tables carry pseudonymous hospital codes in their place. The author completed the required human-subjects research training and signed the data use agreement, which prohibits sharing access to the data and attempting re-identification. No individual consent was sought for this secondary analysis of de-identified data. Approval from the Western University research ethics board has not been sought for this analysis, and no determination or exemption has been obtained. The records were de-identified before the author had access to them, and the analysis involved no contact with patients and no identifying information. In the author's assessment it posed no material risk to the privacy of individuals. <!--D:D-ethics-pending--> <!--AUTHOR: blocking for submission. Confirm that the reasons given are yours. Ask the board for a written determination, then replace these sentences with the outcome, its date and its reference number. If the outcome is an exemption, the journal requires the reason for the exemption and a confirmation that participant rights and privacy were protected. Do not write "exempt" before the board has-->

# Registration

This study was not registered with a third-party registry. The protocol was committed to the author's repository, now public (9f25b49, 2026-07-30), before the data were downloaded; Methods, under data source and protocol, states the limits of that record. <!--label:D-freeze-limits-->

# Patient and public involvement

No patients or members of the public were involved in the design, conduct, reporting or dissemination of this study.

# Data availability

The analysis code, the protocol and the aggregate outputs are public in the repository named under Code availability, and so is the manuscript source. The eICU Collaborative Research Database v2.0 is not openly available and cannot be redistributed by the author [@pollard2019eicudb]. PhysioNet grants credentialed access (https://physionet.org/content/eicu-crd/2.0/) to any researcher who completes the required human-subjects training and signs the data use agreement [@pollard2019eicudb; @pollard2026physionet]. As the author's own policy under that agreement, files derived from individual records are treated the same way, so only aggregate outputs are released. No released row, value or plotted point describes a single hospital, and counts of 1 to 10 patients are masked, with the exceptions listed in the supplement, part I. The simulated cohorts regenerate from the public code.

# Code availability

The code is publicly available at https://github.com/Toepatella/certgate under the MIT licence and archived at Zenodo (DOI: 10.5281/zenodo.22148739). The software environment is pinned. The repository holds only what this paper reports and what is needed to run and check it. <!--AUTHOR: this is the concept DOI as the earlier draft printed it; choose the concept or the version DOI, and make sure the archived release it resolves to contains this manuscript's code-->

# Acknowledgements

The author thanks the eICU Collaborative Research Database team and PhysioNet for making the database available. <!--AUTHOR: if a clinician or statistician reads the paper before submission, acknowledge them here with their permission-->

# Declaration of generative AI and AI-assisted technologies in the manuscript preparation process

During the preparation of this work the author used large language models (Anthropic Claude) extensively as coding assistants, as drafting assistants for the manuscript text, to search, screen and read the literature (Supplementary Information, part J), and to simulate reviewers and run consistency checks. The coding use is described in Methods, under software and AI-assisted code. <!--label:D-ai-code--> The tools also formatted the references, each of which was checked against its publisher, index or preprint record. The author specified the methods and analyses and checked the outputs. No language model is an author. After using these tools, the author reviewed and edited the content as needed and takes full responsibility for the content of the published article. <!--AUTHOR: this statement is true only after you have personally read and edited every section; keep prompts and drafts-->

# Figures

**Figure 1. The certification procedure.** Hospitals, never records, are split into training (40%), auxiliary (20%) and calibration (40%) sets. Each calibration hospital gives one bounded summary. For each budget (0.05 or 0.10), the betting test walks the candidate thresholds (0.55 to 0.99) in a fixed order. A case is answered when its score is at or above the certified threshold, and deferred otherwise.

**Figure 2. The certificate on eICU over 20 hospital-disjoint re-splits of one cohort.** (a) Certify rate and, at the 10% budget, mean answered fraction on the held-out pools; compare Figure 4a. (b) The certified hospital average, $R_M$, of each re-split's 10%-budget certificate on its held-out hospitals, with the 10% budget (dotted) and, for reference only, the 5% budget (dashed), at which no certificate was issued. (c) For the same certificates, the share of held-out hospitals with error among answered stays above 10%; mean 0.027, not bounded by the certificate.

**Figure 3. Hospital pools on eICU at the 10% budget, grouped by size.** (a) Error among answered stays in the held-out hospital pools of the 20 re-splits of one cohort. Boxes are the middle half of the pools, black lines medians, and vertical lines the 10th to 90th percentiles; every group holds at least 27 hospitals. Of the 477 pools, 13 lie above 10%, on six hospitals, and seven clearly exceed it, on two. The certificate bounds none of them. <!--label:D-population-average--> (b) Answered fraction in the same pools. No single hospital is shown.

**Figure 4. Alternative bounds and stress checks in simulation.** (a) Certify rate against simulated hospitals in total, one plot per bound; solid lines with dots are the 10% budget, dashed lines with open squares the 5%. A dot inside a square means the two budgets coincide: Hoeffding is at zero throughout, and Student-t and the hospital bootstrap certify throughout. The betting-test curves come from this comparison's own draws, not the default-pipeline sweep of Supplementary Table S3. (b) Certify rate and share of certificates above the budget, against label noise; the dashed black line is the permitted 5%; at the highest noise the two nearly coincide (certify rate 0.02). (c) Certify rate and mean answered fraction for the logistic, gradient-boosted and predictor-denied models. Points summarise 200 draws (b: 300).

# Tables

**Table 1. Cohort flow in eICU.** Each step records stays, hospitals and deaths, so an outcome-related exclusion would show as a change in prevalence. The last three rows are diagnostic and were never applied as filters; they show what requiring APACHE data would remove.

| Step | Stays | Hospitals | Deaths | Prevalence |
|-------|---|---|---|---|
| raw unit stays | 200,859 | 208 | 18,004 | 0.0896 |
| hospital code readable | 200,859 | 208 | 18,004 | 0.0896 |
| outcome known | 199,108 | 207 | 18,004 | 0.0904 |
| adult | 198,490 | 207 | 17,982 | 0.0906 |
| first stay per admission | 164,322 | 207 | 14,603 | 0.0889 |
| **primary cohort** | **164,322** | **207** | **14,603** | **0.0889** |
| *(diagnostic)* APACHE-APS linked | 157,403 | 207 | 14,285 | 0.0908 |
| *(diagnostic)* APACHE-result linked | 138,496 | 190 | 12,270 | 0.0886 |
| *(diagnostic)* APACHE complete | 135,127 | 190 | 11,959 | 0.0885 |

**Table 2. Certification on eICU over 20 hospital-disjoint re-splits of one cohort, each holding out 24 hospitals.** A dash marks a quantity undefined without a certificate. Mean error among answered stays and mean $R_M$ both read 0.0478 but are distinct quantities.

| | 5% budget | 10% budget |
|------|--|--|
| Re-splits certifying (of 20)^a^ | 0 | 20 |
| Mean deployed threshold | — | 0.793 |
| Mean answered fraction | — | 0.890 |
| Mean error among answered stays | — | 0.0478 |
| Mean $R_M$ on the held-out pool | — | 0.0478 |
| Re-splits with $R_M$ above the budget (exact 95% interval)^b^ | — | 0 of 20 [0, 0.168] |
| Mean share of held-out hospitals above the budget | — | 0.0271 |
| Hospital pools reached (of 480; no per-hospital certificate)^c^ | 0 | 477 |
| Share of hospital pools clearly exceeding the budget (diagnostic)^c^ | — | 0.0147 |
| APACHE-IVa AUC among answered stays (records carrying a prediction)^e^ | — | 0.820 |
| Model AUC among answered stays^e^ | — | 0.810 |
| APACHE-IVa AUC on the whole held-out pool (records carrying a prediction)^e^ | — | 0.860 |
| Model AUC on the whole held-out pool^e^ | — | 0.859 |
| Sensitivity arm, complete APACHE records (190 hospitals): re-splits certifying (of 20)^d^ | 0 | 19 |
| Sensitivity arm: mean answered fraction^d^ | — | 0.838 |

^a^ Confidence: 0.95 per budget, 0.90 for the reported 10% budget (Methods). <!--label:D-joint-090-->

^b^ Nominal interval: the re-splits share one hospital list. <!--label:D-resplits-not-independent-->

^c^ Diagnostic with no target: 7 of 477 pools (0.0147) clearly exceeded 10%. <!--label:D-population-average-->

^d^ Sensitivity arm, a different hospital population: 190 hospitals, 135,127 stays, 67 calibration hospitals.

^e^ APACHE-IVa is scored on the 82.2% of records carrying its prediction; its rows and the model's share no denominator. Whole-pool rows and the model's answered-stay AUC are post hoc.

**Table 3. Answered fraction and error among answered stays by subgroup on eICU (post hoc).** Statistics are over the 20 re-splits of one cohort. A cell is one stratum on one re-split; cells under 100 records are suppressed, never set to zero. The last column counts cells above 10% among those carrying an error rate. See "Who is deferred". <!--label:D-age-gradient--> Sex and ethnicity are the categories eICU records, which labels White patients "Caucasian"; no result is adjusted for socioeconomic status, which was not used. Full table: `experiments/out/EICU_subgroups.csv`.

| Dimension | Level | Mean records | Answered fraction (mean) | Answered fraction (minimum) | Error among answered stays (mean; maximum) | Cells above 10% (of cells with an error rate)^a^ |
|----|-----|---|---|---|-----|----|
| age band | 18–44 | 2,840 | 0.9631 | 0.9203 | 0.0194; 0.0281 | 0 of 20 |
| age band | 45–64 | 6,555 | 0.9192 | 0.8608 | 0.0391; 0.0491 | 0 of 20 |
| age band | 65–74 | 4,375 | 0.8875 | 0.8063 | 0.0497; 0.0637 | 0 of 20 |
| age band | 75+ | 5,498 | 0.8208 | 0.6885 | 0.0750; 0.0897 | 0 of 20 |
| sex | Female | 8,916 | 0.8900 | 0.8034 | 0.0489; 0.0597 | 0 of 20 |
| sex | Male | 10,345 | 0.8908 | 0.8121 | 0.0468; 0.0552 | 0 of 20 |
| ethnicity | African American | 1,941 | 0.8982 | 0.8036 | 0.0422; 0.0598 | 0 of 20 |
| ethnicity | Asian | 311 | 0.8748 | 0.7968 | 0.0466; 0.0727 | 0 of 20 |
| ethnicity | White | 15,081 | 0.8895 | 0.8062 | 0.0488; 0.0568 | 0 of 20 |
| ethnicity | Hispanic | 661 | 0.8947 | 0.8123 | 0.0462; 0.0690 | 0 of 20 |
| ethnicity | Native American | 130 | 0.8887 | 0.8489 | 0.0408; 0.0765 | 0 of 12 |
| ethnicity | Other or unknown | 900 | 0.8902 | 0.8180 | 0.0458; 0.0707 | 0 of 20 |
| admit source | Recovery Room | 656 | 0.9733 | 0.9435 | 0.0200; 0.0361 | 0 of 20 |
| admit source | Operating Room | 1,691 | 0.9642 | 0.8950 | 0.0261; 0.0354 | 0 of 20 |
| admit source | Acute Care/Floor | 416 | 0.8582 | 0.6880 | 0.0599; 0.1085 | 1 of 20 |
| admit source | Floor | 1,624 | 0.7962 | 0.6826 | 0.0747; 0.0994 | 0 of 20 |
| admit source | Other Hospital | 292 | 0.8054 | 0.7017 | 0.0660; 0.1056 | 1 of 17 |
| admit source | Step-Down Unit | 246 | 0.7396 | 0.6135 | 0.0840; 0.1203 | 6 of 17 |
| APACHE day-1 row | present | 18,539 | 0.8862 | 0.7947 | 0.0478; 0.0575 | 0 of 20 |
| APACHE day-1 row | absent | 728 | 0.9910 | 0.9492 | 0.0506; 0.0917 | 0 of 20 |

^a^ The text's 8 of 570 cells above 10% are counted on the five dimensions pinned for this analysis on 2026-08-20: of 900 cells, 330 are suppressed and 570 resolve (563 with an error rate). These include unit type and the remaining admission-source and unrecorded levels, not shown, and exclude the APACHE-row rows, so 570 cannot be recounted here. The 8 are six step-down-unit cells and two in other admission-source rows.

# References
