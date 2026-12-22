# Evaluation results

### 1. Named test days (utility U, higher is better)

| Test day | first-fit | random search | ours: greedy + orders | ours + local search |
|---|---|---|---|---|
| Light day | 0.700 | 1.000 | 1.000 | 1.000 |
| Lecture in peak | 0.787 | 0.887 | 0.887 | 0.887 |
| Exam day (8h) | 0.812 | 0.869 | 0.869 | 0.869 |
| Fragmented day | 0.850 | 0.850 | 0.850 | 0.850 |
| Overloaded | 0.625 | 0.875 | 0.875 | 0.875 |
| Deadline pressure | 0.704 | 0.789 | 0.914 | 0.914 |

### 2. 100 random test days (seeds 0-99)

| Method | mean U | sd U | tasks placed | deadlines met | hard min in peak | fatigue excess (min) | s/day |
|---|---|---|---|---|---|---|---|
| first-fit | 0.639 | 0.154 | 96% | 70% | 19% | 22 | 0.00 |
| random search | 0.786 | 0.132 | 95% | 85% | 43% | 1 | 0.03 |
| ours: greedy + orders | 0.799 | 0.131 | 96% | 87% | 45% | 1 | 0.08 |
| ours + local search | 0.800 | 0.132 | 96% | 87% | 45% | 1 | 0.09 |

| Comparison | wins | ties | losses | mean gain in U |
|---|---|---|---|---|
| ours + local search vs first-fit | 88 | 12 | 0 | +0.161 |
| ours + local search vs random search | 40 | 60 | 0 | +0.014 |
| ours + local search vs ours: greedy + orders | 2 | 98 | 0 | +0.001 |

### 3. Learner on a synthetic user (30 runs x 40 days, rating noise sd 0.5)

True best window is 14:00-17:00 (true rating 4.50).

| EXPLORE | mean rating over 40 days | sd | runs ending within 1 h of 14:00 |
|---|---|---|---|
| 0.0 | 3.74 | 0.26 | 15/30 |
| 0.5 | 4.05 | 0.12 | 30/30 |
| 1.0 | 4.05 | 0.11 | 27/30 |
| 2.0 | 3.97 | 0.16 | 24/30 |

