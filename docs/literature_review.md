# Literature review: working notes

Starting reading list for the literature-review stage (proposal §17). Check each citation
against the original source before using it in the report.

## AutoML
- Feurer, M. et al. (2015). *Efficient and Robust Automated Machine Learning* (auto-sklearn). NeurIPS.
- Olson, R. S. & Moore, J. H. (2016). *TPOT: A Tree-based Pipeline Optimization Tool for Automating Machine Learning*. AutoML Workshop.
- Hutter, F., Kotthoff, L. & Vanschoren, J. (eds.) (2019). *Automated Machine Learning: Methods, Systems, Challenges*. Springer.

## LLM-based data science / research agents
- Lu, C. et al. (2024). *The AI Scientist: Towards Fully Automated Open-Ended Scientific Discovery*. arXiv:2408.06292.
- Huang, Q. et al. (2024). *MLAgentBench: Evaluating Language Agents on Machine Learning Experimentation*. ICML.
- Chan, J. S. et al. (2024). *MLE-bench: Evaluating Machine Learning Agents on Machine Learning Engineering*. arXiv:2410.07095.
- Hong, S. et al. (2024). *Data Interpreter: An LLM Agent for Data Science*. arXiv:2402.18679.
- Hollmann, N., Müller, S. & Hutter, F. (2023). *Large Language Models for Automated Data Science: Introducing CAAFE for Context-Aware Automated Feature Engineering*. NeurIPS.

## Leakage and reproducibility
- Kaufman, S., Rosset, S., Perlich, C. & Stitelman, O. (2012). *Leakage in Data Mining: Formulation, Detection, and Avoidance*. ACM TKDD 6(4).
- Kapoor, S. & Narayanan, A. (2023). *Leakage and the Reproducibility Crisis in Machine-Learning-Based Science*. Patterns 4(9).
- Pineau, J. et al. (2021). *Improving Reproducibility in Machine Learning Research (A Report from the NeurIPS 2019 Reproducibility Program)*. JMLR 22.
- Cawley, G. C. & Talbot, N. L. C. (2010). *On Over-fitting in Model Selection and Subsequent Selection Bias in Performance Evaluation*. JMLR 11.

## Datasets
- Moro, S., Cortez, P. & Rita, P. (2014). *A Data-Driven Approach to Predict the Success of Bank Telemarketing*. Decision Support Systems 62.
- Cortez, P., Cerdeira, A., Almeida, F., Matos, T. & Reis, J. (2009). *Modeling Wine Preferences by Data Mining from Physicochemical Properties*. Decision Support Systems 47(4).

## Themes to cover
1. What AutoML automates (model + hyperparameter search) and what it does not (experimental validity).
2. LLM agents for ML: capability vs reliability; how benchmarks measure them.
3. Types of leakage (Kapoor & Narayanan's taxonomy) and which ones can be detected automatically.
4. Reproducibility practice: seeds, configs, environment capture, repeated evaluation.
5. Gap: automation that makes experimental reliability a first-class output. This is the project's contribution.
