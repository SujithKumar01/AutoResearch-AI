# AutoResearch AI, Explained Simply

*A guide to the whole project that anyone can read, even a 10-year-old. No computer knowledge needed.*

Written for: Ruchitha Sidde and Sujith Kumar Thangella's master's capstone project
Supervisor: Dr. Humera Noor Minhas · November 2026

---

## How to read this

Every idea starts with a picture from everyday life, then explains what it means in the project. Words in **bold**
are explained in the [word list](#part-9-word-list) at the end. You can read from start to finish, or jump to the part
you are curious about.

| Part | What it is about |
|---|---|
| [1. The big idea](#part-1-the-big-idea) | What this project is, in one minute |
| [2. Data and learning](#part-2-data-and-learning-from-examples) | What data is and how a computer "learns" |
| [3. Doing it fairly](#part-3-doing-it-fairly-no-cheating) | Tests, cheating, and how we stop it |
| [4. Making it better](#part-4-making-the-guesses-better) | Tricks that help the computer guess better |
| [5. Checking our own work](#part-5-checking-our-own-work) | Why we double-check everything |
| [6. Building the platform](#part-6-building-the-platform) | The website, the helpers behind it, and keeping it safe |
| [7. What we found](#part-7-what-we-found) | Results, and where the project is now |
| [8. How to run it](#part-8-how-to-run-it) | The commands to start everything, step by step |
| [9. Word list](#part-9-word-list) | Every special word, explained |

---

## Part 1: The big idea

### The story in one minute

Imagine a big notebook full of information. Each line is about a different bank customer: their age, their job,
how much money they have. The last column says whether they said **"yes"** to opening a savings account.

Now a new customer walks in. Can we **guess** whether they will say yes?

A person would look at many old examples and spot patterns: *"Customers who were called more than once often say
yes."* A computer can do the same thing, much faster, by looking at thousands of examples. That is called
**machine learning**.

Doing this well is tricky, though. It is easy to make mistakes that make the computer look smarter than it really is.
It's like a student who saw the exam answers beforehand: they get 100%, but they didn't really learn anything.

**AutoResearch AI is a helper that does all the careful steps for you, and checks that nothing unfair happened.**

### What it does, step by step

1. You give it a table of data, like a spreadsheet.
2. It **looks at the table carefully**: what kind of information is in each column, and what is missing.
3. It works out **what kind of question** you are asking: a yes/no question, or a "how much?" question.
4. It **prepares the data**, filling gaps and fixing mistakes.
5. It **trains** several different "guessing machines" (called **models**) and sees which one guesses best.
6. It **checks for cheating and other problems**.
7. It **writes a report** in plain words.

### What makes it special

Lots of tools try to get the highest score. Our tool also asks a second question:

> **"Can we trust this score?"**

That is the heart of the project: **reliable** machine learning, meaning results you can believe.

### The four questions we want to answer

Every research project asks questions. Ours are:

1. **How much can be done automatically?** Which steps can the computer do by itself, and when does a person need
   to help?
2. **Is it better than doing it by hand?** We compare our tool with the normal way a student would do it.
3. **Do the safety checks actually catch problems?** We hide problems in the data on purpose and see if the tool
   finds them.
4. **Are the reports useful to people?** We plan to ask classmates to read the reports and tell us. (This one is
   still to do.)

---

## Part 2: Data and learning from examples

### What is data?

**Data** is information written down. In this project, data is always a **table**, like a school register.

| Name | Age | Hours studied | Passed the test? |
|---|---|---|---|
| Amy | 10 | 5 | Yes |
| Ben | 11 | 1 | No |
| Cara | 10 | 4 | Yes |

- Each **row** is one thing: here, one student.
- Each **column** is one kind of information: name, age, and so on.
- The column we want to guess is called the **target**. Here it's "Passed the test?".
- The other columns are clues, called **features**.

We save these tables as **CSV files**. CSV just means the values are separated by commas, like
`Amy,10,5,Yes`.

### How does a computer "learn"?

Think about learning to tell **cats from dogs**. Nobody gave you a rulebook. You saw lots of cats and lots of dogs,
and your brain noticed patterns: pointy ears, whiskers, the way they move.

A computer learns the same way. We show it many rows where we already know the answer, and it finds patterns that
connect the clues to the answer. This is called **training**. The thing that comes out of training, the
"pattern-finder", is called a **model**.

### Two kinds of questions

| Kind | The question | Example | Called |
|---|---|---|---|
| Pick a group | "Which box does this go in?" | Will this customer say yes or no? | **Classification** |
| Guess a number | "How much?" | What score (3 to 9) will this wine get? | **Regression** |

Our tool works out which kind it is by itself. A column with "yes/no" is a classification question. A column with
many different numbers is a regression question.

### Our three practice datasets

| Dataset | What it is about | Rows | Question |
|---|---|---|---|
| **Bank Marketing** | A Portuguese bank phoned customers | 41,188 | Will they open a savings account? (yes/no) |
| **Wine Quality** | Chemical tests of red and white wines | 6,497 | What quality score did tasters give? (a number) |
| **Customer churn** | Phone company customers | 7,043 | Will the customer leave? (yes/no) |

### Many kinds of "guessing machines" (models)

There are different ways to find patterns, like there are different ways to solve a puzzle.

| Model | Simple picture |
|---|---|
| **Baseline (dummy)** | A lazy guesser that always says the most common answer. Every real model must beat it. |
| **Logistic / Linear regression** | Draws one straight line to separate or predict. Simple and quick. |
| **Decision tree** | A game of "20 questions": *Is age over 30? Yes → Was the call long? No → probably "no".* |
| **Random forest** | Hundreds of decision trees vote, and the most popular answer wins. Like asking a whole class instead of one person. |
| **Extra trees** | A forest whose trees are built more randomly, which can make them less stubborn. |
| **Gradient boosting** (HistGB, XGBoost, LightGBM) | Trees built one after another, each one fixing the mistakes of the one before. Like a team where every new player covers the last player's weak spot. |
| **Ensemble** | We take the three best models and let them vote together. |

We always include the **lazy guesser**. If a fancy model can't beat it, the fancy model learned nothing useful.

---

## Part 3: Doing it fairly (no cheating!)

This is the most important part of the whole project.

### Practice questions and the real exam

A teacher gives you **practice questions** to learn from. Later there is a **real exam** with questions you have
never seen. The exam shows what you really learned.

We do the same with data:

- We split the table into two piles.
  - **Training set (80%)**: the practice questions. The model learns from these.
  - **Test set (20%)**: the real exam. It is locked away until the very end.
- The test set is used **once**, to give the final score.

### What is "cheating" in machine learning?

It's called **data leakage**: information leaking into training that the model should not have. Some examples:

| Kind of cheating | Picture | Example |
|---|---|---|
| **Seeing the answers** | A copy of the answer key is stapled to the practice sheet | A column that is secretly a copy of the target |
| **Peeking at the exam** | You looked at the exam questions while practising | Preparing the data using the test rows too |
| **The same question twice** | The exam repeats a practice question word for word | Identical rows in both training and test piles |
| **Information from the future** | Knowing the football score before the match starts | Bank Marketing's "call duration": you only know how long a call lasted *after* it ended, when you already know the answer |

A model that cheats gets an amazing score in the lab and then fails badly in real life.

### How our tool stops cheating

We protect in **four layers**, like a castle with walls, guards, alarms and a final human check.

1. **Prevention (walls).** We build the steps so cheating is impossible.
   - All data preparation happens *inside* the training process, using only the practice pile.
   - The exam pile is locked away and opened once.
   - Every choice (which model, which settings) is made using practice data only.
2. **Detection (alarms).** We test for signs of cheating.
   - If **one single column alone** can guess the answer almost perfectly, that's suspicious. The alarm goes off.
   - We look for rows that appear in both piles.
3. **Warnings (yellow lights).** Things that *might* be a problem get flagged for a person to look at.
4. **Human review.** Some things only a person can know, like whether a column was recorded *after* the outcome.
   The tool says honestly when it can't tell.

**Honesty rule:** we never claim to catch *all* cheating. The "call duration" column is a good example. Numbers alone
can't reveal that it comes from the future, so the tool lets a person remove it.

### An experiment that proves the point

We made a table of **completely random nonsense**, where there is nothing to learn. The fair score should be 50%,
the same as flipping a coin.

- Done the **sloppy way** (preparing data with the exam rows mixed in), the computer claimed **84%**. It fooled itself.
- Done **our way**, it reported **55%**, close to the truth.

That is why we are so strict.

### Practising more than once: cross-validation

Imagine practising with **five different practice tests** instead of one, then averaging your marks. That gives a
fairer idea of how good you are than one lucky (or unlucky) test.

This is called **cross-validation**. We split the practice pile into 5 parts. We train on 4 parts and test on the
5th, and repeat this 5 times so each part gets a turn. The average is our main score for comparing models. The real
exam is still kept for the end.

### How do we give a score?

Different questions need different ways of marking.

**For yes/no questions**, imagine **fishing for "yes" fish** in a lake full of "no" fish:

| Score | Question it answers | Fishing picture |
|---|---|---|
| **Accuracy** | How many guesses were right overall? | Of all fish you sorted, how many went in the right bucket? |
| **Recall** | Of all the real "yes" fish, how many did we catch? | How much of the "yes" fish did your net catch? |
| **Precision** | Of the fish we called "yes", how many really were? | How much of your catch is the fish you wanted, not old boots? |
| **F1** | A balance of recall and precision | A good catch *and* a clean net |
| **ROC-AUC** | How well we put "yes" fish ahead of "no" fish in a line | 0.5 = random, 1.0 = perfect |

**Why accuracy can trick you:** in the bank data, 89 out of 100 customers said "no". A lazy guesser that *always*
says "no" is 89% accurate, yet it never finds a single "yes" customer! So when one answer is rare, our tool
automatically uses **F1** instead, and explains why.

**For "how much?" questions:**

| Score | Meaning |
|---|---|
| **MAE** | On average, how far off were our guesses? |
| **RMSE** | Like MAE, but big mistakes count extra |
| **R²** | How much of the ups and downs we explained. 1 = perfect, 0 = no better than always guessing the average. |

---

## Part 4: Making the guesses better

### Fixing messy columns

Real tables are often messy. Our tool repairs them in a **copy**; the original file is never changed.

| Problem | Example | What we do |
|---|---|---|
| Numbers saved as words | "29.85" stored as text | Turn them back into numbers |
| Blank or "N/A" or "?" | Missing answers written in different ways | Mark them all as "missing" |
| A 0/1 column | SeniorCitizen = 0 or 1 | Treat it as a yes/no **group**, not an amount |
| Dates saved as text | "2021-03-04" | Split into year, month, day and weekday |
| An ID number on every row | customerID | Leave it out. It's a name tag, not a clue, and it can cause cheating. |
| The same value in every row | Everyone has "country = UK" | Leave it out, because it can't help |

**A real story from this project:** in the churn file, the tool first thought SeniorCitizen (0 or 1) was an amount,
and it threw away TotalCharges because the numbers were stored as text. After we taught it to fix these, the score
went up (F1 from 0.578 to 0.604). Good cleaning matters!

### Filling in the gaps (missing values)

Sometimes a box in the table is empty. Imagine a class quiz where one student forgot to write their height. How
should we fill it in?

| Method | Simple picture | When we use it |
|---|---|---|
| **Mean** | Use the class average height | Nothing else helps guess it, and the numbers are evenly spread |
| **Median** | Use the middle height (not pulled by one giant) | Nothing else helps guess it, and there are some very big or small values |
| **Mode** | Use the most common answer | For groups, like "favourite colour", with few gaps |
| **"Missing" group** | Make "didn't answer" its own answer | For groups with many gaps, because not answering can mean something |
| **KNN** | Copy from the 5 most similar students | When other columns help, in a curvy way |
| **MICE** | Guess from all the other columns, round after round | When other columns help, in a straight-line way |
| **Model-based** | Train a little model just to fill the gap | When other columns help a lot |

**How the tool chooses:** first it asks, *"Can the other columns predict this one?"* If yes, it uses a smart guess
(KNN, MICE or model-based). If no, it uses the simple average or middle value.

We tested this by **hiding values on purpose**, so we knew the true answers:

- Simple averages were wrong by about **1.0** (on our scale).
- Smart guesses were wrong by only about **0.6**, much better.
- When a value was missing *for a reason* (for example, high values were hidden more often), **no method** could
  recover it. So we also add a little "this was missing" tick box, because the fact that it is blank can itself be a
  clue.

### When one answer is rare: SMOTE

Imagine a game where only **1 in 10** players is on the red team. A model might just learn to always say "blue"!

Three fixes:

- **Class weights.** Mistakes on the rare red team count extra, like a bonus round.
- **SMOTE.** Create **new, realistic red-team examples** by blending two real red-team players who are similar.
  Like mixing two shades of red paint to get a new red.
- **Let the computer decide.** Try both and keep whichever works better in practice.

**Important:** we only create new examples from the **practice pile**, never the exam. Otherwise that would be
cheating too.

### Turning the knobs: tuning

Every model has **settings**, like the knobs on a radio: how deep a tree can grow, how many trees to use, how fast
to learn. **Tuning** means trying 15 different knob positions for each model and keeping the best. This is checked
with cross-validation on practice data only.

We limit the search on purpose. Trying forever would be slow and could fool us, like a student who memorises every
practice question instead of understanding.

### Asking a team: the ensemble

Instead of trusting one expert, we ask the **three best models** and combine their answers. Teams often make fewer
silly mistakes than one person alone.

### Moving the line: the decision threshold

A yes/no model really gives a **chance**, like "this customer is 62% likely to say yes". Normally we say "yes" if
the chance is over **50%**.

But when "yes" is rare, moving that line can help a lot. On the bank data, the best line was **62%**. With that
change and the other improvements, the model found **80 out of every 100** "yes" customers, instead of 58.

There is a **trade-off**, like a fishing net with smaller holes. You catch more of the fish you want, but also a few
more old boots. The tool aims for the balance you choose.

---

## Part 5: Checking our own work

### Why double-check?

A science experiment is only useful if you can **trust it** and **repeat it**. So after training, our tool runs
about **18 checks**, each marked **pass**, **warn** or **fail**, with a sentence explaining why. Here are some:

| Check | The question it asks |
|---|---|
| Target not used as a clue | Did we accidentally give the model the answer? |
| Single-column scan | Does one column alone guess suspiciously well? |
| Train/test kept apart | Are any rows in both the practice and exam piles? |
| Fair metric | Are we using accuracy when one answer is rare? |
| Beats the lazy guesser | Did the model learn anything at all? |
| Overfitting | Does it do great in practice but badly on the exam (memorising instead of learning)? |
| Practice agrees with exam | Was the exam score just lucky or unlucky? |
| Same seed, same result | If we do it again exactly the same way, do we get exactly the same answer? |
| Stable across splits | Does the result change a lot if we shuffle the piles differently? |

### Repeating results: reproducibility

A good recipe gives the same cake every time. A good experiment should give the same result every time.

Computers use "random" choices: how to shuffle, which rows go where. We control this with a **seed**, a number that
makes the "random" choices the same every time. Same seed means same shuffle, which means the same result.

We also write down **everything**:

- the exact data file, with a **fingerprint** (a SHA-256 code that changes if even one letter of the file changes)
- every setting
- every software version
- the computer it ran on

When someone runs an experiment again, the platform will sort the result into one of four kinds:

| Result | Meaning |
|---|---|
| **Exact** | Exactly the same, to the last digit |
| **Within tolerance** | Tiny differences too small to matter |
| **Different** | Something really changed |
| **Inconclusive** | We can't tell why, for example because the computer or software changed |

### The report

At the end, the tool writes a **report in plain words**:

- what the data looked like and what was fixed
- why it chose the scoring method it used
- which model won, and **why**
- the scores, and every check with its explanation
- everything needed to repeat the experiment
- limitations, meaning what we could not check

---

## Part 6: Building the platform

So far we have described the **brain**: the part that does the machine learning. That brain first lived in a simple
one-person app (the **prototype**). Now we are building a full **platform**, a proper website that many people can
use safely at the same time, like a real company's product.

### A restaurant picture of the whole system

Think of the platform as a **busy restaurant**:

| Restaurant | Our platform | What it really is |
|---|---|---|
| The dining room and menu | The **website** you see | Next.js (the web app) |
| The waiter | Takes your order, checks you're allowed, brings back food | The **API** (FastAPI) |
| The order tickets on a rail | Jobs waiting their turn | The **queue** (Redis) |
| The kitchen cooks | Do the slow, heavy cooking in the back | The **workers** (Celery) |
| The recipe book and records office | Remembers every customer, order and result | The **database** (PostgreSQL) |
| The big storeroom | Keeps the big boxes: data files, models, reports | **Object storage** (S3 / SeaweedFS) |
| The head chef's lab notebook | Notes every experiment and its results | **MLflow** |
| The manager with a checklist | Plans the meal, asks you before cooking, checks the food | The **agent** |

**Why have workers in the back?** Training models can take minutes. If the waiter cooked every meal himself, nobody
else could order! So the waiter writes a ticket, puts it on the rail, and comes back to you right away. A cook in the
kitchen picks it up, and the website shows the progress live.

**What if a ticket gets lost?** We write the order in the **records book first** (the database), and only then put
the ticket on the rail. A checker looks every 30 seconds for any order that never reached the kitchen. This is called
the **outbox**. (While testing, we found a real bug where tickets went to the wrong rail. We fixed it and added a test
so it can't happen again.)

### The agent: a careful assistant

The **agent** is like a careful assistant with a **checklist of 14 steps**:

1. Get ready.
2. Look at the data.
3. Check the data.
4. Understand the question.
5. Plan the experiment.
6. **Ask you for permission.**
7. Prepare the data.
8. Choose the models.
9. Run the experiment.
10. Evaluate the results.
11. Run the safety checks.
12. Write the report.
13. Finish: done!
14. Or: stop and explain what went wrong.

You could type, *"Predict which customers will subscribe. Catching the yes customers matters most."* The agent
writes a plan, estimates how long it will take, and **waits for you to say yes** before doing anything big. You can
approve, reject, change or retry the plan.

**Rules the agent must follow:**

- It follows the checklist **in order**. It can't skip steps or the permission question.
- **Every number comes from real calculations**, never invented.
- It **never runs computer code that it made up**. It can only use a fixed set of safe, pre-built tools, like a cook
  who may only use the kitchen's own utensils.
- It **works without any AI chatbot at all**. An AI language model is optional and only helps with understanding your
  sentence and explaining results. For that we chose **Ollama**, which is free and runs on your own Mac, so your data
  never leaves it.

*(The agent is planned for Phase 5. The checklist and rules are already designed.)*

### Keeping everyone safe: security

Many people share the platform, so it needs locks and keys.

| Real-life picture | What we built |
|---|---|
| **Your own locked room** | Each team has a **workspace**. Nobody outside can see inside, not even whether something exists. If you try, you just get "not found". |
| **Different keys for different people** | **Roles**: *viewer* can look, *member* can upload and run, *admin* manages people, *owner* controls everything. |
| **Secret password, stored safely** | Passwords are never stored. We keep a **scrambled fingerprint** (Argon2id). Even we can't read your password. |
| **A wristband at a theme park** | After you sign in you get a short-lived wristband (15 minutes), swapped automatically for a new one. If a stolen old wristband is ever used again, **all the wristbands from that sign-in are cancelled**. |
| **A secret handshake** | Every action that changes something needs a matching secret code (CSRF protection), so other websites can't trick your browser into doing things. |
| **A bouncer** | Too many wrong passwords means a timeout. Too many attempts means "slow down". |
| **Checking bags at the door** | Uploads are checked: no programs, no zip files, no huge files, no sneaky filenames. |
| **A visitor book that can't be erased** | The **audit log** records who did what. Not even the database owner can delete it. |
| **Even the walls are locked** | The database itself refuses to link one team's data to another team's, even if our code had a mistake. |

We test this a lot. One test pretends to be a stranger and tries **every single page** with someone else's
information. It must always get "not found". It does.

### The website you see

| Page | What you do there |
|---|---|
| **Sign up / Sign in** | Make an account. You get your own workspace. |
| **Projects** | Make folders for each question you are working on. |
| **Project page** | Upload CSV files. A progress bar shows the upload. |
| **Dataset page** | See the quality score (0–100) with reasons, warnings, the likely target, every column with "used as" and "why", fixes made, a preview, a download of the original, and older versions. |
| **System status** | A health check showing every part of the platform is running. |

The **quality score** starts at 100, and points are taken away for problems: many empty boxes, repeated rows, ID
columns and so on. Every point taken away is listed with its reason, so the score is never a mystery.

### Lunchboxes for software: Docker

Moving a program to another computer can break it, because "it worked on my machine!" **Docker** packs each part
(website, waiter, cooks, database…) into its own **container**, like a lunchbox with everything inside. The same
lunchboxes run the same way on a laptop or in the cloud.

We made them fit on a **MacBook Air with 16 GB of memory**. The whole platform uses about 1–2 GB while resting.

### Robots that check our homework: tests and CI

Every time we change something, **automatic tests** check that everything still works.

| Kind of test | Picture | How many now |
|---|---|---|
| **Unit tests** | Checking each Lego brick | 93 (including 17 from the prototype) |
| **Integration tests** | Checking bricks fit together, with the real database and storage | 26 |
| **End-to-end tests** | A robot clicks through the website like a real person | 2 full journeys |
| **Security tests** | A pretend burglar tries to get in | Part of the 26 above |

There are also "spell checkers" for code: **Ruff** for style and **MyPy** for type mistakes. **CI** is a robot on
GitHub that will run all of this automatically every time code is shared.

### Building in stages: the phases

Like building a house, we build in order. The foundations come first, and the house stays usable after each stage.

| Phase | What | Status |
|---|---|---|
| 0 | Draw the plans (architecture) | ✅ Done |
| 1 | Foundations: website, API, database, storage, workers | ✅ Done |
| 2 | Accounts, teams, projects, uploading and checking data | ✅ Done |
| 3 | Running ML experiments on the platform | Next |
| 4 | Reliability: leakage findings, repeat-checks | Planned |
| 5 | The agent with the permission step | Planned |
| 6 | Full dashboards and charts | Planned |
| 7 | Research comparison and the user study | Planned |
| 8 | Hardening: more security, monitoring, deployment | Planned |
| 9 | Final report, presentation and demo | By 4 January 2027 |

---

## Part 7: What we found

### Results with the prototype

| Dataset | Before improvements | After improvements | In plain words |
|---|---|---|---|
| **Bank Marketing** | F1 0.624, found 58% of "yes" customers | **F1 0.671, found 80%** | Catches many more customers who would say yes |
| **Wine Quality** | R² 0.498 | **R² 0.525** | Explains a bit more of the tasters' scores. Taste is personal, so about 0.5 is normal. |
| **Customer churn** | F1 0.578 | **F1 0.633** | Better, mostly thanks to fixing column types and handling the rare "leavers" |

### Did the safety checks work?

We **hid problems on purpose** to test the alarms:

| Hidden problem | Did the tool catch it? |
|---|---|
| A secret copy of the answer column | ✅ Yes, it **failed** the experiment |
| A column almost equal to the answer | ✅ Yes, it **failed** the experiment |
| Many repeated rows in practice and exam | ✅ Yes, a **warning** |
| A clean dataset with no problems | ✅ Correctly **passed** |
| "Call duration" (information from the future) | ❌ Not caught by numbers alone. This is an honest limitation, so a person must remove it. |

### Is it repeatable?

Running the same experiment twice with the same seed gave **exactly the same answer**. With different seeds, the
answers changed only a little, and the same model won every time.

### Compared with doing it by hand

A typical by-hand approach scored **F1 0.578** on Bank Marketing. Our tool scored **0.671**. More importantly, it
also gave fair practice scores, stability checks, the lazy-guesser comparison and safety checks, which the by-hand way
didn't have.

### Honest limits

- It works on **tables** only: no photos, sound or videos.
- It can't always tell when a column comes **from the future**. A person must check.
- If data is missing **for a hidden reason**, no filling method can truly recover it.
- It uses a **fixed set of models**, on purpose, so the search stays fair and controlled.
- The platform is "production-**oriented**", not finished commercial software. Real companies would also need things
  like backups, 24/7 support, and legal and privacy work.

### Still to do

- Run experiments from the platform (Phase 3).
- Add the agent with the permission step (Phase 5).
- Run the **user study**: do people find the reports useful?
- Write the final report and prepare the demo.

---

## Part 8: How to run it

Think of this as the **recipe card**. The full recipe book, with every option, what you should see at each step, and
what to do when something goes wrong, is the separate guide **HOW_TO_RUN** (`docs/HOW_TO_RUN.md` and
`docs/HOW_TO_RUN.docx`).

### Before the first run (once per computer)

1. Install the tools: **Homebrew**, **Docker Desktop** (give it at least 8 GB of memory in its settings), **uv**,
   **Node.js 24** and **libomp**. For example: `brew install uv node@24 libomp`.
2. Open the **Terminal** app and type:

```bash
cd ~/Documents/AutoResearch-AI
make sync                                # installs Python and all packages
make env                                 # creates the secret settings file (.env)
cd apps/web && npm install && cd ../..   # installs the website's packages
uv run python scripts/download_data.py   # downloads the Bank and Wine datasets
```

### Run the prototype (the original one-person app)

```bash
make prototype   # then open http://localhost:8502
```

Choose a dataset in the sidebar, pick the column to guess, and press **Run AutoResearch**. Or use the command line:

```bash
uv run python scripts/run_experiment.py --data data/raw/winequality-combined.csv --target quality
```

### Run the platform (the new website)

**The easy way:** everything in containers (the "lunchboxes"):

```bash
make stack-up     # then open http://localhost:3100
make stack-down   # stop it when you are finished
```

**The developer way:** the helpers in Docker, the website and API on your Mac, so changes appear instantly:

```bash
make infra-up    # database, queue, storage, MLflow
make bootstrap   # prepare the database and storage
make api         # Terminal 1: the "waiter" on http://localhost:8100
make worker      # Terminal 2: the "cook"
make web         # Terminal 3: the website on http://localhost:3100
```

Then open **http://localhost:3100**, create an account, make a project and upload a CSV file.

### Check that everything works

```bash
make test               # 93 quick tests
make test-integration   # 26 tests with the real database (needs make infra-up)
make check              # all the quality checks together
```

---

## Part 9: Word list

| Word | Simple meaning |
|---|---|
| **Agent** | A computer assistant that follows a checklist, uses safe tools, and asks before doing big things |
| **API** | The "waiter" between the website and the rest of the system |
| **Audit log** | A diary of who did what, which can't be erased |
| **Baseline (dummy) model** | A lazy guesser that always gives the most common answer; real models must beat it |
| **Classification** | Guessing which group something belongs to (yes/no, cat/dog) |
| **Column / row** | Column = one kind of information; row = one thing (one customer, one wine) |
| **Container (Docker)** | A "lunchbox" holding a program and everything it needs |
| **Cross-validation** | Practising with several different practice tests and averaging the marks |
| **CSRF protection** | A secret handshake so other websites can't trick your browser |
| **CSV file** | A table saved as text, with commas between values |
| **Data** | Information written down, here as a table |
| **Data leakage** | "Cheating": the model sees information it shouldn't |
| **Database** | An organised place that remembers everything (our "records office") |
| **Decision threshold** | The chance above which we say "yes" (normally 50%) |
| **Ensemble** | A team of models that vote together |
| **Feature** | A clue column used to make the guess |
| **Fingerprint (SHA-256)** | A code that changes if even one letter of a file changes; proves which file was used |
| **Imputation** | Filling in empty boxes in the table |
| **Machine learning** | Computers learning patterns from examples instead of fixed rules |
| **Metric** | A way of giving a score (accuracy, recall, F1, R²…) |
| **Model** | The "pattern-finder" that makes guesses after training |
| **Ollama** | Free software that runs an AI language model on your own computer |
| **Overfitting** | Memorising the practice questions instead of really learning |
| **Platform** | The full website and its helpers, used by many people |
| **Precision** | Of everything we called "yes", how much really was yes |
| **Prototype** | The first, simpler version used to try out the idea |
| **Queue** | A line of jobs waiting their turn (the "ticket rail") |
| **Recall** | Of all the real "yes" cases, how many we found |
| **Regression** | Guessing a number ("how much?") |
| **Reliability** | Being able to trust the result |
| **Reproducibility** | Getting the same result when you do it again the same way |
| **Role** | What you're allowed to do in a workspace (viewer, member, admin, owner) |
| **Seed** | A number that makes "random" choices the same every time |
| **SMOTE** | Making new, realistic examples of a rare group by blending similar ones |
| **Target** | The column we want to guess |
| **Test set** | The locked "real exam" part of the data, used once |
| **Training / training set** | Learning from examples / the "practice questions" |
| **Tuning** | Trying different knob settings to find the best ones |
| **Worker** | A "cook" in the back that does slow jobs like training |
| **Workspace** | Your team's own locked room on the platform |

---

### The whole project in five sentences

1. **AutoResearch AI** takes a table of data and learns to make guesses from it, automatically.
2. It does this **fairly**: it never lets the model peek at the exam, and it checks itself for cheating.
3. It explains **every decision in plain words**, and anyone can repeat the experiment to get the same answer.
4. It is becoming a **safe, shared website** where teams can upload data, run experiments, and approve an assistant's
   plans before it acts.
5. The big idea: **a good score is not enough. You must also be able to trust it.**
