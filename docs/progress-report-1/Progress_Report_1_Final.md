# AutoResearch AI: First Progress Report

*Design and Evaluation of an Autonomous Data Science Agent for Reliable Machine Learning Experimentation*

PW26 – DSC03 Capstone Project 120A · Ruchitha Sidde (24019945) and Sujith Kumar Thangella (98816465) ·
Supervisor: Dr. Humera Noor Minhas · 8 November 2026

---

## 1. Where we are

We're at the end of Sprint 1, and overall we're in a good place. Most of what the Gantt chart planned for the whole
project already works in a first version. That includes the automatic profiling and cleaning, the model training, the
reliability checks and the Streamlit dashboard. We got there faster than expected because we built the core
experiment engine early and tested it on the two datasets from our proposal straight away.

One Sprint 1 task isn't finished yet: publishing the code on GitHub. The repository and the VS Code workspace are set
up on our machine, and we'll push everything before the M1 milestone on 9 November.

Since we had time left, we also started turning the prototype into a proper web platform with user accounts, projects
and dataset uploads. We describe that briefly in section 3. It's extra work and doesn't replace anything in the plan.

## 2. Project status by the Gantt chart

| Sprint | Task | Status | Comment |
|---|---|---|---|
| **Sprint 1** (26 Oct – 9 Nov) | Dataset familiarisation, profiling & basic EDA | Completed | Both UCI datasets are downloaded and profiled. For every column we record its type, how much is missing, and whether it is used or dropped. |
| | Repository setup (GitHub) & VS Code workspace | In progress | The local repository, project structure and VS Code workspace are ready. The push to GitHub happens before 9 Nov. |
| | Baseline cleaning & scikit-learn preprocessing design | Completed | All preprocessing sits inside a scikit-learn pipeline, so nothing from the test data leaks into training. Badly stored columns are fixed and missing values are filled column by column. |
| **Sprint 2** (9 – 23 Nov) | Automatic task detection | Completed | The tool tells classification from regression by itself, and the user can override it. |
| | Baseline models (Logistic/Linear Regression, Decision Tree) | Completed | The baseline models run on both datasets, alongside a simple "dummy" model that every real model has to beat. |
| | Automated metric evaluation engine | In progress | The main metric is chosen automatically (for example F1 when one class is rare). We are still testing it on both datasets with cross-validation and a held-out test set. |
| **Sprint 3** (23 Nov – 7 Dec) | Advanced models (Random Forest, XGBoost) | Not started | Planned for Sprint 3. |
| | Reliability & data leakage check modules | Not started | Planned for Sprint 3. |
| | Reproducibility logging (seeds, config capture) | Not started | Planned for Sprint 3. |
| **Sprint 4** (7 – 21 Dec) | Streamlit interactive dashboard | Not started | Planned for Sprint 4. |
| | Experiment summary report generator (PDF/Markdown) | Not started | Planned for Sprint 4. |
| | Comparative evaluation vs. manual ML baseline | Not started | Planned for Sprint 4. |
| **Final period** (22 Dec – 4 Jan) | Final report writing, review & submission | Not started | Planned for the final period, ending with submission on 4 January. |

## 3. What we've built and what we found

**First results.** We compared our tool with a normal hand-written workflow, the kind most students would write:

| Dataset | Hand-written workflow | Our tool, default settings | Our tool, after improvements |
|---|---|---|---|
| Bank Marketing (will a customer subscribe?) | F1 0.578 | F1 0.624 | F1 0.671 |
| Wine Quality (quality score) | R² 0.502 | R² 0.498 | R² 0.525 |

On the bank data, the improved version finds 80 out of every 100 customers who said yes, up from 58. The wine scores
are modest, but that's normal for this dataset, because taste ratings are partly subjective.

**Do the checks actually catch problems?** We hid problems in the data on purpose to find out. A copied answer column
and a column that was almost identical to the answer were both flagged as failures. Duplicated rows between training
and test data gave a warning, and a clean dataset passed. The one thing the checks can't catch on their own is a
column that is only known after the outcome, like call duration in the bank data. We document that limitation, and
the user can exclude such columns.

**A result that surprised us.** On a dataset of pure random noise, where the honest answer is 50%, a common mistake
(choosing features before cross-validation) produced 84% accuracy. Doing the same steps the correct way gave 55%. It
showed us clearly why the evaluation set-up matters as much as the model.

**Missing values.** We removed values on purpose so we knew the true answers. When other columns could predict the
missing one, smarter filling methods (KNN, MICE or a small model) had about 40% lower error than simply using the
average.

**Repeatability.** Running the same experiment twice with the same seed gave exactly the same numbers.

**Extra work: the web platform.** We started building a multi-user version of the tool:

- a FastAPI back end, a PostgreSQL database, background workers, file storage and MLflow
- a Next.js website where you can create an account, set up projects, and upload CSV files that are versioned and
  profiled in the background

It currently has 93 unit tests, 26 integration tests and 2 browser tests, all passing. One of them checks that no
user can reach another user's data.

## 4. Plan for the next sprints

- **By 9 Nov (M1):** push the code to GitHub.
- **Sprint 2 (to 23 Nov):** connect the experiment engine to the website, so experiments can be started there, with
  live progress and MLflow tracking.
- **Sprint 3 (to 7 Dec):** bring the reliability and reproducibility checks to the platform, and add a simple
  assistant that proposes an experiment plan and waits for the user's approval before running it.
- **Sprint 4 (to 21 Dec):**
  - PDF export of the report
  - the final, fully matched comparison with the hand-written workflow
  - a small user study where classmates tell us whether the reports are actually useful
- **Final period (to 4 Jan):** write, review and submit the final report. We stop adding features on 22 December.

## 5. Five companies that need what we're building

Our use case is automated machine learning on tabular data that you can actually trust. That means the experiment
runs by itself, but it also checks for leakage and other evaluation mistakes, and it can be repeated. We looked for
companies working on exactly this, mostly in Germany. All links were checked on 8 November 2026.

**1. QuantPi** (Saarbrücken and Berlin, Germany). QuantPi calls itself "the validation layer for enterprise AI." It
tests AI systems before and after they go live and gives companies statistical evidence that a model is safe to
release. That's very close to the reliability side of our project.

- Website: https://www.quantpi.com
- LinkedIn: https://www.linkedin.com/company/quantpi/
- Careers: http://careers.quantpi.com/


**2. Validaitor** (Karlsruhe, Germany). A spin-off from the Karlsruhe Institute of Technology. Their platform tests AI
models for quality, robustness and compliance, for example with the EU AI Act. They're essentially doing quality
assurance for machine learning, which is the problem our checks try to solve for tabular experiments.

- Website: https://www.validaitor.com/testing
- LinkedIn: https://www.linkedin.com/company/validaitor/
- Careers: https://www.validaitor.com/jobs


**3. appliedAI Initiative** (Munich and Heilbronn, Germany). A European initiative for applied and
trustworthy AI. They build and evaluate AI systems together with industry partners. Teams like theirs need ML
experiments that are repeatable and checked, which is what our tool automates. When we checked, they had a matching
open role.

- Website: https://www.appliedai-institute.de/en/about-us/
- Job posting (Principal AI Engineer, Industrial AI Engineering): https://appliedai.jobs.personio.de/job/2807097
- Student role (Working Student, AI Engineering & Product Development): https://appliedai.jobs.personio.de/job/2690896


**4. Databricks** (offices in Munich and Berlin). Databricks AutoML builds baseline models automatically, and their
managed MLflow keeps track of every experiment. Automated model building, experiment tracking and repeatability are
the heart of our project, and we use MLflow ourselves.

- AutoML: https://www.databricks.com/product/automl
- MLflow: https://www.databricks.com/product/managed-mlflow
- LinkedIn: https://www.linkedin.com/company/databricks
- Careers in Germany: https://www.databricks.com/company/careers/open-positions?location=Germany


**5. Giskard** (Paris, France). Giskard makes an open-source tool that scans ML models for problems such as data
leakage, bias and weak robustness. Automatically detecting leakage and evaluation mistakes is exactly what our
reliability checks do.

- Website: https://www.giskard.ai
- Jobs: https://www.welcometothejungle.com/en/companies/giskard/jobs


Apart from appliedAI, none of these companies had a matching job ad open on the day we checked. Hiring pages change
quickly, so we'll check again before the final submission.

## 6. Three people we'd like to learn from on LinkedIn

We picked people who write about our own field: building, testing and running machine-learning models properly. We
avoided general "AI influencers".

**Sebastian Raschka** · https://www.linkedin.com/in/sebastianraschka/

He's an ML researcher and the author of *Machine Learning with PyTorch and Scikit-Learn*. He also wrote a well-known
paper on model evaluation and cross-validation, which is basically the theory behind our reliability checks.

*What we like about his writing:* he explains one idea at a time, usually with a small diagram or a few lines of
code, so you actually learn something from the post itself.

**Chip Huyen** · https://www.linkedin.com/in/chiphuyen/

She wrote *Designing Machine Learning Systems* and *AI Engineering*, has worked at NVIDIA and Snorkel AI, and taught
ML systems design at Stanford. She writes about what happens when models leave the lab, which is where most of the
problems we're trying to catch show up.

*What we like about her writing:* she bases her points on real projects and is honest about trade-offs. Her posts read
like short, well-organised essays rather than hype.

**Maria Vechtomova** · https://www.linkedin.com/in/maria-vechtomova/

She's an MLOps tech lead and co-founder of Marvelous MLOps, based in Europe. She writes about making ML work
repeatable and well-engineered: experiment tracking, standards and reproducibility. These are the same things we're
building into our platform.

*What we like about her writing:* it's practical. She shows how her team actually does something, often as a short
checklist you can apply the same day.

## 7. LinkedIn posts

We'll each post from our own account.

### Sujith's post

I always assumed a high accuracy score meant a model was good. Our capstone project has been teaching me otherwise.

Ruchitha Sidde and I are building AutoResearch AI for our master's capstone at [University name]. It's a tool that
takes a table of data and runs a full machine-learning experiment on its own. More importantly, it then checks whether
the result can be trusted.

The moment that changed how I think about this: we gave it a dataset of pure random noise. There's nothing to learn
there, so the honest score is 50%. A very common shortcut, picking the "best" features before cross-validation,
reported 84%. Done properly, it came out at 55%. Same data, same model, very different story.

So after every experiment the tool runs a set of checks. Does one column give the answer away? Do the same rows sneak
into both the training and test data? Is accuracy hiding the fact that one class is rare? Do we get the same result if
we run it again?

On the bank marketing dataset it now finds about 80% of the customers who said yes, up from 58%. When we hid problems
in the data on purpose, the checks caught them. The one exception is a column that's only known after the outcome,
which still needs a human to spot.

Next up is bringing all of this into a web platform so a team can upload data and rerun any experiment exactly.

Thanks to Dr. Humera Noor Minhas for the guidance so far.

#MachineLearning #MLOps #DataScience

### Ruchitha's post

Real data is a lot messier than the datasets in tutorials, and how you clean it can quietly change your results.

For our capstone at [University name], Sujith Kumar Thangella and I are building AutoResearch AI, a tool that turns a
raw CSV file into a complete machine-learning experiment and explains each decision it makes. Two things from our
first sprint stuck with me.

First, columns don't always mean what they look like. In a customer churn dataset, "SeniorCitizen" was stored as 0 and
1, so it looked like a number, but it's really a yes/no answer. "TotalCharges" was stored as text, with blank spaces
for new customers. Once the tool learned to spot and fix cases like these, and to say why, the F1 score went from
0.578 to 0.604 without any tuning.

Second, "just fill the gaps with the average" is often the wrong move. We removed values on purpose so we'd know the
real answers. When other columns could predict the missing one, smarter methods were about 40% closer to the truth.
So now the tool checks how predictable each column is before deciding how to fill it.

Next we're comparing our automated approach with a normal hand-written workflow, using the same data splits and the
same tuning budget, to see where automation really helps.

Thank you to Dr. Humera Noor Minhas for her support.

#DataScience #MachineLearning #DataQuality

## 8. Our use of AI

We used an AI coding assistant (Claude Code) throughout the project to write and test code and to draft
documentation. We decided what to build, reviewed and tested the results ourselves, and made the design choices. All
numbers in this report come from actually running the code. The full conversation with the AI is attached separately
as *AI_Chat_Log.docx*, as requested.
