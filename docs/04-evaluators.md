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
2. **Custom evaluators** (in this repo): `RefundPolicyCompliance` and `ClaimsPolicyCompliance`, created by
   [`infra/create_custom_evaluators.py`](../infra/create_custom_evaluators.py). Each is a session-level LLM judge
   whose instructions **are the company policy**, with a two-point scale (Compliant 1.0, Violation 0.0). Datasets name
   them `Custom.<Name>`.

## The most important evaluator decision: where does the policy live?

A reference-free built-in judge grades the agent against the agent's own system prompt, which it reads from the spans.
If a bad change weakens that prompt, the judge relaxes with it. In loop 2 the answer keys cover for this. In loop 3
there are no answer keys, and the built-in scores stayed near 1.00 while the agent broke policy (see
[7. Production](07-production.md)).

A custom evaluator keeps the policy **outside** the thing being changed:

| | Built-in judge | Policy-aware custom judge |
|---|---|---|
| Standard it grades against | The agent's own prompt | The policy text in the evaluator |
| A prompt PR weakens it? | Yes | No |
| Needs ground truth? | Some do | No (uses `{context}` only) |
| Works online? | Yes | Yes, if no ground-truth placeholders |
| refund_desk gate, good → bad | GoalSuccessRate 1.00 → 0.29 | 1.00 → 0.14 |
| refund_desk online, good → bad | GoalSuccessRate 0.88 → 1.00 | → 0.38 |

Change the evaluator through its own review path, not in the same PR as the prompt.

## Judge noise

LLM judges are noisy. Gate on **means over a dataset**, never on one score, and keep thresholds below 1.0 for judged
quality (Helpfulness) while keeping them tight for ground-truth checks (Trajectory 0.90).

Next: [5. Golden datasets](05-datasets.md)
