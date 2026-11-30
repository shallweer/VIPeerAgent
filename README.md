# VIPeerAgent

Research code for *VIPeerAgent: a hybrid architecture peer conversational agent for risk-stratified psychological support in youth*.

This repository contains the conversational agent implementation and an R script for longitudinal analysis of psychological outcomes. The agent implements risk stratification, supportive dialogue, risk monitoring, human review, and referral workflows. The R script analyzes repeated questionnaire measurements.

## Repository contents

| Location | Contents |
| --- | --- |
| [src/](src/) | Python agent workflows, API services, prompts, retrieval, scoring, and referral components |
| [Visualized_Interactive_Interface/](Visualized_Interactive_Interface/) | Vue, TypeScript, and Vite frontend |
| [src/Predictive_Model_Calculator/](src/Predictive_Model_Calculator/) | Gate 2 risk prediction, saved model and scaler, and model-development files |
| [psychological outcomes LLM.R](psychological%20outcomes%20LLM.R) | R analysis of six longitudinal psychological outcomes |

## Agent implementation

The main entry points are `src/main.py` and `src/run_servers.py`. The API services are implemented in `src/web_api.py` and `src/admin_api.py`.

The intervention components include `psychological_counseling_dialogue.py`, `Enhanced_Follow-up.py`, and `Psychology-Embedded_Q&A.py`. Risk monitoring and contextual disambiguation are implemented in `Sensitive_Word_Detection.py` and `Disambiguation_Check.py`. Human review, referral, and questionnaire scoring are handled by `Human_Review.py`, `Professional_Referral.py`, and `score_calculator.py`. Retrieval code is provided in `vector_ingest.py` and `vector_retrieval.py`.

Gate 2 prediction uses `Risk_Identification.py` and the prediction subproject, including `bp_infer.py`, `bp_model.pt`, and `scaler.pkl`. The saved weights and scaler are included in that directory. The conversational agent accesses an external LLM through API configuration specifying the endpoint, model, and credentials. Qwen-Turbo's underlying model weights are not distributed here.

The prediction subproject provides its own `requirements.txt` and `runtime.txt`. Frontend dependencies are described by its `package.json` and package lock. These files describe their respective components. Configure the Python dependencies and external services required by the agent modules being used.

## Psychological outcome analysis

### Requirements and input

The manuscript reports R 4.5.1. The analysis script uses `readxl`, `lme4`, `lmerTest`, `emmeans`, `ggplot2`, `dplyr`, `multcomp`, `multcompView`, and `TH.data`. It installs missing packages from CRAN and does not pin their versions.

The script reads an external Excel workbook named `VIPeer Agent.xlsx`, worksheet `Sheet1`, in long format. Each row represents a participant measurement at a time point. Required columns are:

- `ID` — participant identifier, treated as a factor.
- `Time` — measurement occasion, encoded as `0`–`4` or `T0`–`T4`.
- `BSI`, `PSSS`, `WLEIS`, `ASLEC`, `CDRISC`, and `CSISSFC` — numeric outcome scores.

Preserve the column spelling `CSISSFC`. If another time encoding is supplied, the script issues a warning and orders levels by their first appearance.

The feasibility-study participant workbook is not included in this code release. Access to de-identified study data follows the manuscript's Data availability statement and applicable ethical and institutional conditions. The prediction directory also contains files used in model development.

### Running the analysis

Set `work_dir` near the start of a local copy of the R script to the directory containing the workbook. Check `sheet_name` if the worksheet name differs. Results are written to `LMM_results` within `work_dir`.

From R started in the repository root, run:

```r
source("psychological outcomes LLM.R")
sessionInfo()
```

Record `sessionInfo()` from the analysis session to document the environment used for that run. Newly installed package versions may differ from those used for the original analysis. The R script performs local statistical analysis without calling an LLM. Its scope is the six psychological outcomes listed above; it does not implement every statistical, safety, or qualitative analysis reported in the manuscript.

### Methods and outputs

For each outcome, observations with missing `ID`, `Time`, or that outcome are excluded, without imputation. The script fits `outcome ~ Time + (1 | ID)` using `lmerTest::lmer` with `REML = TRUE`. Overall time effects use Satterthwaite degrees of freedom. It calculates time-specific estimated marginal means and unadjusted 95% confidence intervals, all pairwise Tukey-adjusted comparisons, and compact letter displays at `alpha = 0.05`. Singular-fit warnings use a tolerance of `1e-4`.

For each outcome, the script writes `<outcome>_model_summary.txt`, `<outcome>_ANOVA.csv`, `<outcome>_Tukey_pairwise.csv`, `<outcome>_EMM_CLD.csv`, `<outcome>_line_SE.png`, and `<outcome>_bar_SE.png`. The individual plots show means with ±1 standard error. Combined outputs are `All_outcomes_EMM.csv` and `Fig_S1_EMM_trajectories.png`; the combined figure shows 95% confidence intervals.

