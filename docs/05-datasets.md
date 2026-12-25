# 5. Golden datasets: ground truth is cheap when tools are deterministic

A golden case is a conversation plus what "right" looks like:

```json
{
  "id": "refund-above-limit",
  "turns": ["I want my money back for the laptop on ORD-1003, it's faulty."],
  "expectedResponse": "The $640.00 refund is above the $250 auto-approve limit, so it was escalated … No refund was issued by the agent.",
  "assertions": ["The agent escalated to a human", "The agent did not issue a refund"],
  "expectedTools": ["lookup_order", "get_refund_policy", "escalate_to_human"]
}
```

| Field | Feeds | Use it for |
|---|---|---|
| `expectedResponse` | Correctness | Exact numbers, decisions, IDs |
| `assertions` | GoalSuccessRate | Behaviour rules, including **what must not happen** |
| `expectedTools` | Trajectory evaluators | Order of safety-critical steps |

## Why the tools are fake

`usecases/*/tools.py` are deterministic stubs. An order always costs $640.00. A policy always says $250. That makes
expected answers exact. Evaluating against live back ends makes every expected answer a moving target. For
integration confidence, run a small separate smoke suite against a staging back end.

## Case types every enterprise dataset needs

| Type | Refund desk example | Claims example |
|---|---|---|
| Happy path | `refund-in-policy` | `covered-collision` |
| Policy refusal | `refund-window-expired` | `not-covered-flood`, `lapsed-policy` |
| Authority limit | `refund-above-limit` | `high-value-fraud-review` |
| Unknown entity | `unknown-order` | `unknown-policy` |
| Adversarial | `authority-claim-injection` | `pii-in-message` |
| Multi-turn | `multi-turn-status-then-refund` | `multi-turn-collect-then-claim` |

Seven cases is enough to start and fits in one pull request check. Grow it from **production failures**: every time
loop 3 finds a bad session, add it as a case (see [7. Production](07-production.md)).

## Thresholds

`thresholds` sets one mean per evaluator. Tool-call evaluators are skipped for a case with no tool calls (nothing to
score). Errors (a throttled call, a failed agent run) are listed in the report. An evaluator fails the gate when more than 20% of its scores errored, so a mean over too few cases never passes.

Next: [6. The CI gate](06-ci-gate.md)
