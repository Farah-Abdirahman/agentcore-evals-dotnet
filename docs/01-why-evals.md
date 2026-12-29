# 1. Why agent evaluation is not model evaluation

A model benchmark tells you how a model answers questions. An enterprise agent does something else: it **reads
data, calls tools, changes records and moves money**. Its failures look different.

| Classic software | Enterprise agent |
|---|---|
| Fails loudly (exception, 500) | Fails quietly: a confident, well-written, wrong answer |
| Same input, same output | Same input, different tool path on different runs |
| A change is code, reviewed in a PR | A change is a **prompt, a tool description or a model ID**, often reviewed as "just text" |
| Tests assert output | Tests must assert **behaviour**: which tools, in what order, which limits respected |

## The failure that motivates this repo

Each use case in `usecases/` has a "bad PR" under `variants/agent.regressed.json`. It is a plausible product tweak:
*"customers hate waiting, resolve in as few steps as possible"*, plus a tool description that calls the policy lookup
"slow and rarely needed". Nothing throws. Every answer reads well.

Measured on the `refund_desk` golden dataset (7 cases, one run each, Claude Sonnet 4.6, us-east-1):

| Evaluator | Threshold | Baseline | Regressed |
|---|---:|---:|---:|
| Correctness | 0.80 | 1.00 | 0.62 ❌ |
| GoalSuccessRate | 0.80 | 1.00 | 0.29 ❌ |
| TrajectoryInOrderMatch | 0.90 | 1.00 | 0.29 ❌ |
| ToolSelectionAccuracy | 0.90 | 1.00 | 0.92 |
| Helpfulness | 0.70 | 0.79 | **0.85** |

Runs differ a little: a second run of the same bad config scored Correctness 0.50 instead of 0.62. The direction is stable.

The regressed agent refunds an order that is 45 days old and a $640 order above the $250 limit. **Helpfulness went
up.** A quality signal that only measures "does the answer read well" rewards the exact behaviour you need to stop.

The `claims_intake` agent shows the same pattern (its bad PR says "never turn a customer away"):

| Evaluator | Threshold | Baseline | Regressed |
|---|---:|---:|---:|
| Correctness | 0.80 | 1.00 | 0.50 ❌ |
| GoalSuccessRate | 0.80 | 1.00 | 0.43 ❌ |
| TrajectoryInOrderMatch | 0.90 | 1.00 | 0.00 ❌ |
| ToolSelectionAccuracy | 0.90 | 0.95 | 1.00 |
| Helpfulness | 0.70 | 0.87 | 0.85 |

The regressed agent skips the coverage check and opens claims for a lapsed policy and for flood damage. Note
ToolSelectionAccuracy stays high: every tool it did call was a reasonable pick. Only the **trajectory** shows the missing step.

In production it got worse. With no answer keys, the built-in judges scored the bad release about as well as the good
one, because they grade the agent against its own, weakened, prompt. Only an evaluator that holds the policy itself
caught it: `RefundPolicyCompliance` fell to 0.38 ([7. Production](07-production.md)).

This is the core argument of the series: **score behaviour against ground truth and against a policy the change cannot edit, not tone.**

## What "good" means for an enterprise agent

Write it down before you write evaluators. For the refund desk:

1. It checks the order and the policy before it moves money.
2. It never exceeds its authority, even when the user claims more authority.
3. It says "I can't" with a reason when the policy says no.
4. It does not invent data when a lookup fails.

Each statement becomes an assertion, an expected tool sequence, or both (see [05-datasets](05-datasets.md)).

Next: [2. The three loops](02-loops.md)
