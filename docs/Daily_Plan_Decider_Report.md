# Daily Plan Decider

A utility-based planning agent with feedback learning and an LLM interface

**Developer:** Otmane Moundji Rouh Elkamel  
**Course:** Fundamentals of AI  
**Under the supervision of:** Professor Adel Abdelli

### Abstract

The Daily Plan Decider is a Python agent that builds a day plan from a person's circumstances: fixed commitments, tasks with deadlines and priorities, sleep, and the hours when they focus best. It is a utility-based agent. A scoring function U (fit to peak hours, deadlines, coverage, preferences and rest) ranks candidate plans, which are produced by greedy placement, a search over task orders and a local-search refinement. A learning component estimates the user's productive hours from daily ratings, and an exploration bonus makes it test unfamiliar hours. The Gemini language model is used only for language: it parses a free-text description of the day, interprets change requests, and explains each plan using facts computed in Python. On 100 seeded test days the planner reaches a mean utility of 0.800, against 0.639 for a naive baseline and 0.786 for random search, and never loses to random search. In a simulation, exploration lets the learner find the best hours in 27 of 30 runs instead of 15 of 30. The system has a terminal and a web interface and 54 automated tests.

**Keywords:** utility-based agent, planning, local search, exploration, large language model.

### 1\. Problem and goal

A good day plan has to balance fixed commitments, sleep, the hours when a person focuses best, deadlines, preferences and fatigue. The Daily Plan Decider is a Python agent, with a command-line and a web interface, that builds a daily plan from these circumstances, explains it, accepts changes in plain language, and improves its estimate of the user's peak hours from daily feedback.

**Requirement met:** the course asks for an AI component in a Python project. The project contains three: utility-based planning (search), a learning component (feedback with exploration), and an LLM interface (Gemini) used for language only.

**Background.** A utility-based agent chooses the action, here a whole plan, that maximizes a utility function, and its task environment is described with the PEAS framework [1]. Local search, or hill climbing, improves a candidate solution by small moves that raise the score [1]. The learner updates its estimates with an exponential moving average [2] and

chooses what to try next with an exploration bonus in the style of upper-confidence-bound algorithms for bandit problems [2, 3]. The language model is a hosted service, the Gemini API [4], and the web interface is built with Streamlit [5] and Altair [6].

### 2\. Agent design

|PEAS|In this project|
|-|-|
|Performance measure|Plan utility U (section 3)|
|Environment|One day: awake hours, fixed commitments, tasks,<br>and the user's hidden productivity by hour|
|Actuators|The printed plan, the explanation, the change<br>prompt|
|Sensors|Typed task descriptions, profile, end-of-day<br>ratings, change requests|

**Agent type:** utility-based agent with a learning element. It scores candidate plans with U, keeps the best one, and updates its model of the user (peak hours) from feedback.

#### **Architecture**

|Module|Role|
|-|-|
|`models.py`|Task, Block (fixed commitment), Profile|
|`config.py`|Time helpers, weights, limits|
|`utility.py`|U(plan) and the fatigue measure|
|`splitting.py`|Splits long tasks into sessions|
|`scheduler.py`|Greedy slot placement, search over task orders,<br>local-search refinement|
|`learner.py`|Peak-hour estimates, exploration, saved state|
|`llm.py`|Gemini calls: parse a day, interpret a change,<br>explain a plan|
|`replan.py`|Validates and applies change operations|
|`viewmodel.py`|Converts between screen tables and planner<br>objects, and runs the planner for the web interface|
|`cli.py`,<br>`main.py`|Command-line interface|
|`app.py`|Web interface (Streamlit): tables, AI box, timeline,<br>change-request box, feedback tab|

**Design principle: the LLM proposes data, Python decides.** Every task, commitment and change the LLM proposes is parsed, validated and applied by deterministic code, so the planner stays predictable and testable. The explanation is free text and is not checked by code.

### 3\. Formal model

#### **Notation.**

* Task t = (d, kind, deadline, period, w): duration d in minutes, kind in {hard, light}, optional deadline, optional preferred period (morning 06:00-12:00, afternoon 12:00-18:00, evening 18:00-24:00), priority w in {1, 2, 3} (low, normal, high).
* Block b = (start, end): a fixed commitment such as a class.
* Profile = (wake, sleep, peak window).
* Plan = a start time s for each placed task.

**Constraints.** Every task lies inside the awake hours. Start times are on a 15-minute clock grid (08:00, 08:15, ...). Between any two items there are at least 10 minutes, and at least 30 minutes between two hard tasks. Blocks are never overlapped.

#### **Utility function** (H = hard tasks, an empty denominator counts as 1):

```
U = 0.30·peak + 0.25·dl + 0.20·cov + 0.10·pref + 0.15·rest
```

```
peak = Σ over placed hard t of w·|task ∩ peak window| / Σ over hard t of w·d
dl   = (placed tasks with deadline met) / (tasks with a deadline)
cov  = Σ over placed t of w·d / Σ over all t of w·d
```

```
pref = (placed tasks starting in their preferred period) / (tasks with a
preference)
```

```
rest = 1 − X / (placed hard minutes)
       X = hard minutes beyond 240 inside a streak
       streak = run of hard tasks whose gaps are all shorter than 60 min
```

**Worked example.** Peak 08:00-14:00, three 120-minute hard tasks, no deadlines or preferences.

|Plan|Sessions|peak|rest|U|
|-|-|-|-|-|
|Planner's|08:00-10:00,|(120+120+30)/360 =|1 (streaks of|0.30·0.750 + 0.25 +|
|choice|10:30-12:30,|0.750|240 and 120|0.20 + 0.10 + 0.15·1 =|
||13:30-15:30||min)|**0.925**|
|Six-hour|08:00-10:00,|(120+120+60)/360 =|1 − 120/360 =|0.30·0.833 + 0.25 +|
|chain|10:30-12:30,|0.833|0.667|0.20 + 0.10 +|
||13:00-15:00|||0.15·0.667 =**0.900**|

The chain scores better on peak hours but loses more on rest, so the planner takes the full 60-minute break.

### 4\. Planning algorithm

1. **Split.** A task longer than 120 min (hard) or 180 min (light) becomes n = ceil(d / limit) sessions of about equal size, each keeping the deadline, preference and priority.
2. **Candidate orders.** The priority order first (high priority, hard before light, earlier deadline), then every permutation when there are 6 sessions or fewer, otherwise random shuffles (2000 by default).
3. **Greedy placement** for one order: for each task in turn, scan all grid slots, drop those that break a constraint, score the rest with `slot_score` , and take the best (ties go to the earliest slot).
4. **Select.** Compute U for the plan of every order and keep the best.
5. **Local search.** Try to improve the best plan: move or insert one task, or re-place two tasks together (using the 12 best-looking slots of each), and keep a change only if U rises. It stops when nothing helps, so U never goes down.

`slot_score` mirrors U for one task: for a hard task, 0.30·(minutes in peak / d) − 0.15·min(1, extra fatigue / d); for a light task, −0.05·(minutes in peak / d) to keep peak hours free; plus 0.25 if the deadline is met and 0.10 if the start is in the preferred period.

**Cost.** About 64 slots per task, so a day takes roughly 0.09 s on average. Greedy placement is myopic; searching over orders and the local search compensate (the local search improved 2 of the 100 evaluation days), but the result is still not guaranteed optimal.

### 5\. Learning component

**State.** For each clock hour h: an estimate est[h] of productivity (scale 1-5) and a count n[h] of ratings. Only hard tasks are rated, after the day, with `python main.py feedback` . **Update rule** (for every hour the rated task covers):

```
est[h] ← (1 − α)·est[h] + α·rating      α = 0.3, prior est = 3.0 (neutral)
n[h]   ← n[h] + 1
```

**Peak suggestion.** The window of the same length as the last one that maximizes the sum of

```
score(h) = est[h] + c / √(n[h] + 1)        c = 1  (UCB-style exploration)
```

Setting c = 0 gives pure exploitation. The user can always type their own peak hours, so exploration only changes the suggested default.

**Worked example.** A study session 09:00-11:00 is rated 1: est[9] = est[10] = 0.7·3.0 + 0.3·1 = 2.4. An hour tried once with est 3.0 scores 3.0 + 1/√2 = 3.71, while an untried hour scores 3.0 + 1/√1 = 4.00, so the agent suggests the untried window.

**Why exploration.** Without it the agent only learns about hours it already uses, so it can settle in a mediocre window (results in section 7).

### 6\. LLM layer (Gemini, free tier)

|Function|Input|Output|Safeguard|
|-|-|-|-|
|`parse_day`|One sentence about<br>the day|JSON with tasks<br>and commitments|Every field validated,<br>bad entries skipped,<br>the user confirms with<br>`Correct? [Y/n]` (terminal)<br>or reviews the tables (web)|
|`interpret_change`|A change request<br>such as 'the lecture<br>is cancelled'|A list of operations|`replan.py`validates<br>and applies them,<br>invalid ones are<br>ignored, the user<br>confirms with<br>`Apply?`<br>`[Y/n]`|
|`explain_plan`|Facts computed in Python|3-4 sentences|The prompt gives verified facts and forbids anything else|

**Robustness.** JSON mode with fence stripping, a 60-second timeout with one automatic retry, and automatic fallback to manual entry on any failure (timeout, quota, invalid JSON). The API key is read from the environment variable `GEMINI_API_KEY` (the web sidebar also accepts it) and is never stored in code. The model used is `gemini-3.5-flash-lite` .

**Finding: the explanation hallucinated.** The first version gave Gemini only the schedule. It wrote that a study session was placed to maximize cognitive efficiency during peak hours, although only 50 of its 120 minutes were inside peak hours, and it added 'recovery after sleep' for the gym with no basis in the data. The fix is `plan_facts()` : Python computes minutes in peak per hard task, deadline met or missed, preference respected, tasks that did not fit, peak time taken by fixed commitments, and fatigue excess. The prompt allows only those facts and forbids words like 'optimal' unless every hard task is fully inside peak hours. This reduced but did not eliminate the problem: in a later run the model claimed a deadline was met for a task that had none. The facts now state when a task has no deadline, and explanations should still be checked against the plan. The wording of final explanations was not measured statistically.

### 7\. Evaluation

**Method.** Three planners (plus one variant) obey the same constraints and plan the same sessions: *first-fit* (tasks in the given order, each at the earliest free slot), *random search* (500 random plans, keep the best U) and *ours* (greedy placement plus order search); a fourth variant, ours + local search, adds hill climbing with single and pair moves, keeping a change only if U rises. Test days: 6 named days and 100 random days (seeded, so results are reproducible): wake 06:00-08:00, sleep 22:00-23:30, a 3-hour peak, 0-3 classes, 3-6 tasks of 30-240 min (50% hard, 30% with a deadline, 25% with a preference, priorities 1- 3).

#### **Results on 100 random days**

|Method|Mean U|sd|Tasks placed|Deadlines met|Hard min in peak|Fatigue excess|s/day|
|-|-|-|-|-|-|-|-|
|First-fit|0.639|0.154|96%|70%|19%|22 min|0.00|
|Random search|0.786|0.132|95%|85%|43%|1 min|0.03|
|Ours (greedy +<br>orders)|0.799|0.131|96%|87%|45%|1 min|0.08|
|**Ours + local search**|**0.800**|0.132|96%|**87%**|**45%**|1 min|0.09|

|Comparison|Wins|Ties|Losses|Mean gain in U|
|-|-|-|-|-|
|Ours + local search vs first-fit|88|12|0|+0.161|
|Ours + local search vs random search|40|60|0|+0.014|
|Ours + local search vs ours (greedy + orders)|2|98|0|+0.001|

**Reading.** Most of the gain comes from planning at all (+0.161 over the naive method). Against a strong random search the gain is small (+0.014) because the days are small and 500 random tries often find the same plan; ours wins 40 days and loses none, and it is deterministic. The local search changes only 2 of the 100 days (+0.001 on average): greedy placement with order search already reaches nearly everything that single and pair moves can find, but the local search removes the one day that the random search had won.

#### **Named test days (U)**

|Test day|First-<br>fit|Random<br>search|Ours (greedy +<br>orders)|Ours + local<br>search|
|-|-|-|-|-|
|Light day|0.700|1.000|1.000|1.000|
|Lecture in peak|0.787|0.887|0.887|0.887|
|Exam day (8 h)|0.812|0.869|0.869|0.869|
|Fragmented day|0.850|0.850|0.850|0.850|
|Overloaded|0.625|0.875|0.875|0.875|
|Deadline|0.704|0.789|**0.914**|**0.914**|
|pressure|||||

The deadline-pressure day shows the clearest advantage: several conflicting constraints that random sampling rarely satisfies together. The local search changes none of these six days.

**Learner.** A synthetic user whose hidden best window is 14:00-17:00 (true rating 4.5), 30 runs of 40 days, rating noise sd 0.5, starting from 09:00-12:00.

|EXPLORE (c)|Mean rating|sd|Runs ending within 1 h of 14:00|
|-|-|-|-|
|0.0 (no exploration)|3.74|0.26|15/30|
|0.5|4.05|0.12|30/30|
|1.0 (default)|4.05|0.11|27/30|
|2.0|3.97|0.16|24/30|

Exploration clearly helps: without it only half of the runs find the best window. With noise-free ratings c = 0.5 got stuck, so c = 1.0 was kept as the more robust default.

Unit tests. 54 tests all pass (26 of them cover the web interface and its helpers): plans stay inside awake hours and respect breaks, commitments and deadlines; priority and splitting behave as designed; the fatigue formula gives exact values; replanning never mutates its inputs; the learner follows its update rule; the explanation facts are exact; the LLM parser rejects invalid data; the local search never lowers U; start times stay on the clock grid.

### 8\. User interfaces

The same planner, learner and language layer are available through two interfaces, so no logic is duplicated.

**Terminal** ( `python main.py` ). It asks for the day settings, then for the day in one sentence (or in a manual format), shows the plan, accepts change requests in words, and saves the plan so that `python main.py feedback` can rate it later.

**Web interface** ( `streamlit run app.py` ). The page has the following parts.

|Part|What it does|
|-|-|
|Sidebar|24-hour dial, wake, bed and peak hours,<br>the learner's suggestion, optional key|
|Step 1: AI box|Turns a sentence about the day into editable tables|
|Step 2: tables|Tasks (minutes, type, deadline, preferred period,<br>priority) and fixed commitments, edited like a<br>spreadsheet|
|Step 3: plan|Utility, sessions placed, share of hard work in peak<br>hours, a timeline with the peak band, an agenda list<br>and the explanation|
|Change box|A request in words becomes a list of operations, is<br>shown for confirmation, then applied and re-<br>planned|
|Feedback tab|Ratings of the saved plan and a chart of what the<br>agent has learned for each hour|

**Design choices.** All screen code is separate from the planner (the planner never imports Streamlit), and the conversion functions live in `viewmodel.py` so they can be unit tested. Text typed by the user is escaped before it is shown in custom HTML. Every AI feature is optional and falls back to the tables. A change is never applied before the user confirms it.

Figures 1 to 4 (screenshots of the web interface) are in Appendix D.

### 9\. Limitations and future work

* Placement is a heuristic (greedy placement, order search and local search), so plans are not guaranteed optimal.
* Evaluation uses synthetic days and a synthetic user; there is no study with real users, and LLM parsing accuracy was not measured.
* A rating covers a whole task and is credited to every hour of it, so the learner can settle near the best window instead of exactly on it.
* Utility weights and limits (30, 60, 240 minutes, session lengths) are hand-chosen constants, not learned.
* Only hard tasks count toward fatigue; lectures and light tasks do not.
* In the web interface a plan must be saved explicitly before it can be rated, and change requests in words need a Gemini key (the tables can always be edited by hand).
* One day at a time; the day must end by midnight (no night schedules); commitments are not saved and tasks that did not fit are not carried to the next day.

**Future work:** learn the utility weights from feedback, per-hour ratings, a backlog across days, clarifying questions when a request is vague, and a user study.

### 10\. Conclusion

The project shows that a small utility-based agent can plan a realistic day, and that a language model is most useful here as an interface rather than as the planner. The planner keeps all hard constraints on the 40 random days checked by the unit tests, scores 0.161 higher than a naive baseline on average, and never loses to a strong random search, which makes it dependable and easy to explain; the local search is a safety net that changed only 2 of 100 days. The learner shows why exploration matters: without it only half of the simulated runs found the best hours, with it 27 of 30 did.

Three lessons stand out. First, keeping the language model out of the decisions makes the system testable, because every change it proposes is validated by code. Second, an explanation layer needs verified facts: the first version invented reasons, and computing the facts in Python reduced this, although explanations still need checking. Third, small design choices such as priority-weighted utility terms, fatigue rules and a clean time grid matter to the user as much as the search algorithm does.

The results are limited by synthetic test days and a simulated user, so the natural next steps are a trial with real users and learning the utility weights from feedback (section 9).

### References

1. Russell, S. and Norvig, P. (2020). Artificial Intelligence: A Modern Approach, 4th edition. Pearson.
2. Sutton, R. S. and Barto, A. G. (2018). Reinforcement Learning: An Introduction, 2nd edition. MIT Press.
3. Auer, P., Cesa-Bianchi, N. and Fischer, P. (2002). Finite-time analysis of the multiarmed bandit problem. Machine Learning, 47(2-3), 235-256.
4. Google. Gemini API documentation. https://ai.google.dev/gemini-api/docs
5. Streamlit documentation. https://docs.streamlit.io
6. VanderPlas, J. et al. (2018). Altair: Interactive statistical visualizations for Python. Journal of Open Source Software, 3(32), 1057.

### Appendix A. Demo outline (about 10 minutes)

|Time|Step|Command or input|Show|Key point|
|-|-|-|-|-|
|1 min|Introduce|none|Architecture table,<br>the principle 'LLM<br>proposes, Python<br>decides'|Three AI<br>components|
|2<br>min|Plain-<br>language<br>planning|`python main.py`,<br>then: Lecture 9 to<br>10:30, study graph<br>theory 2h before<br>6pm, gym in the<br>evening|'Understood' list,<br>plan table, 'Why this<br>plan'|LLM understands,<br>planner decides,<br>explanation uses<br>verified facts|
|1 min|Replanning|the lecture is<br>cancelled|New plan with a<br>higher U|Operations are<br>validated and<br>confirmed|
|2<br>min|Priority,<br>splitting,<br>fatigue|exam prep 8 hours,<br>gym optional in the<br>evening|Four sessions with<br>breaks of 30, 60 and<br>30 min|Long tasks split,<br>fatigue rules<br>respected|
|1 min|Works<br>without the<br>LLM|Unset the key, run<br>`python main.py`,<br>Enter to skip<br>commitments, then<br>`Study, 120, hard,`<br>`18:00`|Manual mode|Graceful fallback|
|1 min|Learning|`python main.py`<br>`feedback`, rate 1,<br>rerun|New suggested<br>peak hours|Exploration of<br>untried hours|
|1 min|Evidence|`python`<br>`evaluate.py 100` and<br>`python -m`<br>`pytest`|Results tables, '54<br>passed'|Numbers, not claims|
|1 min|Limitations|Section 9|Two or three honest<br>limits|Shows critical<br>thinking|

**Preparation.** Set `GEMINI_API_KEY` before starting, run the whole demo once, and keep `results.md` open as a backup. If the network fails, the program falls back to manual entry automatically.

**Web interface option.** Run `streamlit run app.py` instead of `python main.py` . The sidebar holds the day settings and the Gemini key, the AI box fills the task and commitment tables, the plan appears as a timeline with the peak hours shaded, and the Feedback tab replaces `python main.py feedback` . Every planning and feedback step above works there, including replanning by sentence: type the change in the 'Want to change something?' box under the plan, check what the AI understood, and press 'Apply change'.

#### **Likely questions**

|Question|Answer|
|-|-|
|Why not let the LLM make the whole plan?|It can break constraints and is not<br>reproducible, and our own test showed it<br>invents reasons; here it only handles<br>language.|
|Why is this an agent?|It has sensors, actuators and a performance<br>measure (PEAS), chooses actions by utility,<br>and learns from feedback.|
|Is the planner optimal?|No, it is a heuristic. On the 100 test days it<br>matched or beat random search every time<br>(40 wins, 60 ties, 0 losses), and a local-<br>search step repairs cases where greedy<br>placement is shortsighted.|
|Why only +0.014 over random search?|The days are small; the larger gain is over the<br>naive baseline (+0.161) and in constrained<br>days such as deadline pressure.|
|How do you know the learner works on real<br>people?|Only on a simulated user; a real user study is<br>future work.|
|How were the weights chosen?|By hand; learning them from feedback is<br>listed as future work.|
|What if Gemini is unavailable?|Timeouts, quota errors and invalid JSON all<br>trigger a fallback to manual entry.|

### Appendix B. Reproducing the results

```
cd daily_planner
pip install -r requirements.txt   # only for the web interface
streamlit run app.py              # web interface
python main.py                    # plan a day in the terminal
python main.py feedback           # rate yesterday's plan
python evaluate.py 100            # full evaluation (about 20 s)
pip install pytest                # needed for the tests
python -m pytest                  # 54 tests
```

The planner, learner and terminal version use only the Python standard library; the web interface needs Streamlit. For the LLM layer set `GEMINI_API_KEY` (optional `GEMINI_MODEL` , `GEMINI_TIMEOUT` ); `python check_gemini.py` diagnoses connection problems.

### Appendix C. Parameters

|Parameter|Value|Where|
|-|-|-|
|Grid step|15 min|`scheduler.py`|
|Break between items|10 min|`scheduler.py`|
|Break between hard tasks|30 min|`config.py`|
|Fatigue reset break|60 min|`config.py`|
|Hard streak limit|240 min|`config.py`|
|Max session|120 min (hard), 180 min<br>(light)|`config.py`|
|Utility weights|0.30 / 0.25 / 0.20 / 0.10 /<br>0.15|`config.py`|
|Learning rateα|0.3|`learner.py`|
|Neutral prior|3.0|`learner.py`|
|Exploration weight c|1.0|`learner.py`|
|Orders searched when more than 6 sessions|2000 (500 in the<br>evaluation)|`scheduler.py`|
|Local search: best slots tried per task in pair moves|12|`scheduler.py`|
|Local search: maximum passes|10|`scheduler.py`|
|LLM timeout|60 s with one retry|`llm.py`|

## **Appendix D. Updates to the web interface and input checks**

Changes made after the first version of this report (8 December):

* Redesigned sidebar with a 24-hour dial showing awake time and peak hours.
* A 00:00 bedtime is accepted as the end of the day.
* A peak entirely outside the awake hours blocks planning; a partly outside one gives a warning.
* Warnings for commitments outside the awake hours and for deadlines too early to meet.
* The suggested peak no longer starts before the wake-up time.
* The terminal version checks the order of wake, bed and peak times.
* Quick-add button labels are no longer cut off.

**Remaining limits.** Night schedules are not supported, and a commitment must end by 23:59.

**Testing.** There are now 54 automated tests, run with `python -m pytest` (install pytest first). The evaluation was run again after these changes and its utility and learner results are unchanged.

![Figure 1](figure1.png)

Figure 1. Tasks, commitments, metrics and timeline for the example day.

![Figure 2](figure2.png)

Figure 2. The Agenda tab for the example day.

![Figure 3](figure_why.png)

Figure 3. The AI explanation of the plan ("Why this plan").

![Figure 4](figure3.png)

Figure 4. The Feedback tab, with sample ratings for illustration.


