# 2. Three evaluation loops

One evaluation cannot cover an agent's life. Use three loops, each with a different speed, cost and question.

| Loop | When | Question | Ground truth | Command | Runs on |
|---|---|---|---|---|---|
| 1. Develop | While you edit the prompt | "Did that help?" | none (judge only) | `agent-evals chat` → `/eval` | Your laptop |
| 2. Gate | Every pull request | "Is this change safe to merge?" | golden dataset | `agent-evals gate` | CI (GitHub Actions, CodeBuild) |
| 3. Monitor | Continuously in production | "Is it still good, now?" | none (sampled live traffic) | online evaluation + `agent-evals drift` | AWS |

![Three loops](diagrams/three-loops.png)

```
 laptop            pull request                 production
 ┌────────┐        ┌───────────────┐            ┌────────────────────────────┐
 │ chat   │        │ gate          │            │ agent ──OTLP──► CloudWatch │
 │ /eval  │        │ golden cases  │            │        Transaction Search  │
 └───┬────┘        └──────┬────────┘            │              │             │
     │                    │                     │   online evaluation config │
     ▼                    ▼                     │   (sampling, evaluators)   │
 Evaluate API       Evaluate API + ground truth │              │             │
 (in-memory spans)  (in-memory spans)           │   results log group+metrics│
                                                │              │             │
                                                │   alarm / drift check      │
                                                └────────────────────────────┘
```

## Why you need all three

- **Loop 2 alone** misses what the golden set does not cover, and cannot see model or data changes after release.
- **Loop 3 alone** finds problems after customers hit them. Without answer keys, the judge accepts plausible guesses.
- **Loop 1 alone** is a vibe check.

Observed in this repo: with the regressed `refund_desk` config, ground-truth **Correctness** (loop 2) drops to 0.62
because the expected refund amount and action are known. In loop 3 there is no answer key, and the built-in judges
**did not move** (GoalSuccessRate stayed at 1.00) because they grade the agent against its own, weakened, prompt.
Only a custom evaluator that carries the business policy caught it online (1.00 → 0.38). See
[7. Production](07-production.md).

## Evaluator levels

| Level | Scores | Examples |
|---|---|---|
| Session | one score per conversation | GoalSuccessRate, TrajectoryInOrderMatch |
| Trace | one score per user turn | Correctness, Helpfulness |
| Tool call | one score per tool span | ToolSelectionAccuracy, ToolParameterAccuracy |

Next: [3. Trace first](03-tracing.md)
