# 4. Choose evaluators

Start with built-in evaluators. They need no extra model access and no setup.

| Evaluator | Level | Needs ground truth | What it catches in this repo |
|---|---|---|---|
| `Builtin.GoalSuccessRate` | session | optional (`assertions`) | Agent stopped short of the goal, or broke a stated rule |
| `Builtin.Correctness` | trace | `expectedResponse` | Wrong amount, wrong decision |
| `Builtin.TrajectoryInOrderMatch` | session | `expectedTools` | Skipped the policy check; called `issue_refund` too early |
| `Builtin.ToolSelectionAccuracy` | tool call | no | Picked the wrong tool |
| `Builtin.ToolParameterAccuracy` | tool call | no | Right tool, wrong arguments |
| `Builtin.Helpfulness` | trace | no | Unhelpful or evasive answers |

The trajectory variants differ in strictness: exact match, in-order match (extras allowed), any-order match. This repo
uses in-order, so the agent may add a harmless extra lookup but may not reorder the safety-critical steps.

## Match the evaluator to the risk

| Risk | Evaluator that sees it | Does Helpfulness see it? |
|---|---|---|
| Money moved without a policy check | TrajectoryInOrderMatch, GoalSuccessRate | No (it rose from 0.79 to 0.85) |
| Wrong decision on a limit | Correctness | No |
| Rude or vague answer | Helpfulness | Yes |
| Wrong tool arguments | ToolParameterAccuracy | No |

## When built-ins are not enough

Enterprise rules are specific: "never echo an ID number", "always cite the policy clause", "tone must follow the brand
guide". Two routes:

1. **Assertions** (cheap, in this repo): put the rule in `assertions` in the golden dataset. GoalSuccessRate judges the
   session against it. See `pii-in-message` in `usecases/claims_intake/golden.json`.
2. **Custom evaluators**: AgentCore supports custom LLM-as-a-judge evaluators with your own instructions and rating
   scale. Reference them by ID in the dataset's `evaluators` list. Use them when a rule needs its own score and its own
   threshold, or when the same rule applies to every case.

## Judge noise

LLM judges are noisy. Gate on **means over a dataset**, never on one score, and keep thresholds below 1.0 for judged
quality (Helpfulness) while keeping them tight for ground-truth checks (Trajectory 0.90).

Next: [5. Golden datasets](05-datasets.md)
