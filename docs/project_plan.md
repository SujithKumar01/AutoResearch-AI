# Project plan

The official plan is the **Gantt chart** (`autoresearch_gantt.pdf`, provided with the course): 26 October 2026 –
**4 January 2027**, four two-week sprints, milestones M1 9 Nov · M2 23 Nov · M3 7 Dec · M4 21 Dec · Final 4 Jan.

- Task-by-task status, evidence and next steps: `progress-report-1/Status_Sheet.xlsx`
- How the platform work fits into the sprints, risks and definition of done: `ROADMAP.md` §2
- Latest progress report: `progress-report-1/Progress_Report_1.docx`

| Sprint | Dates | Gantt tasks | Status (8 Nov 2026) |
|---|---|---|---|
| Sprint 1 | 26 Oct – 09 Nov | Dataset familiarisation, profiling & EDA · Repository setup (GitHub) & VS Code workspace · Baseline cleaning & scikit-learn preprocessing design | 2 done, GitHub push pending |
| Sprint 2 | 09 Nov – 23 Nov | Automatic task detection · Baseline models · Automated metric evaluation engine | Done early |
| Sprint 3 | 23 Nov – 07 Dec | Advanced models (RF, XGBoost) · Reliability & leakage checks · Reproducibility logging | Done early (prototype) |
| Sprint 4 | 07 Dec – 21 Dec | Streamlit dashboard · Report generator (PDF/Markdown) · Comparison vs. manual baseline | Dashboard done; PDF + final comparison to do |
| Final period | 22 Dec – 04 Jan | Final report writing, review & submission | Not started |

## Research questions → evidence

| RQ | Question | Evidence in this repo |
|---|---|---|
| RQ1 | How far can the workflow automate tabular ML experimentation? | Agent trace in every run: which stages ran automatically vs needed user input. |
| RQ2 | How does it compare with a conventional workflow? | `baseline/conventional_workflow.py` vs `scripts/evaluate.py` → `reports/evaluation_summary.md`; final matched study in Sprint 4 |
| RQ3 | Do the checks reduce leakage / inconsistent evaluation? | Injected-problem scenarios + leaky-protocol demo in `scripts/evaluate.py` |
| RQ4 | How useful is the generated report? | User study in Sprint 4 (5–10 participants: report vs raw notebook output; time, accuracy, short survey) |

## Open decisions

- Keep `duration` in Bank Marketing? Recommended: report both, and use "without duration" as the realistic setting.
- Wine Quality: red only, white only, or combined (currently combined with a `wine_type` column).
- Who owns which sprint task (assign in the status sheet).
