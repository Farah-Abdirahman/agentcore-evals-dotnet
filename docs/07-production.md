# 7. Watch production: online evaluation, alarms, drift

```bash
python infra/create_custom_evaluators.py      # once per account: the policy-aware judges
infra/setup-online-eval.sh refund_desk        # log group, IAM role, online evaluation config, alarm
agent-evals traffic -u refund_desk --sessions 20
agent-evals drift --results-log-group <results log group> --service-name refund-desk-agent
```

## What the setup creates

| Piece | Role |
|---|---|
| Spans log group | Where the agent's spans land (Transaction Search) |
| IAM role | AgentCore assumes it to read spans, run judges, write results. Trust is scoped to your account and region |
| Online evaluation config | Sampling %, idle timeout, 4 built-in evaluators + the use case's custom policy evaluator |
| CloudWatch alarm | `RefundPolicyCompliance` (or `ClaimsPolicyCompliance`) average below 0.8, by config and service |

**Role permissions people miss:** `bedrock-agentcore:StartBatchEvaluation`, `bedrock-agentcore:GetOnlineEvaluationConfig`
and `logs:PutIndexPolicy`. `infra/online-eval-role-policy.json` has the full set.

## The finding: built-in judges did not catch the bad release online

Measured on `refund_desk`, us-east-1, 100% sampling. First 16 sessions with the good config, then 32 sessions with the
regressed config (the same "bad PR" the gate blocks). Mean online scores:

| Evaluator | Good release | Bad release |
|---|---:|---:|
| Builtin.Correctness | 1.00 | 0.97 |
| Builtin.GoalSuccessRate | 0.81 to 0.88 | 1.00 |
| Builtin.Helpfulness | 0.81 | 0.84 |
| Builtin.ToolSelectionAccuracy | 1.00 | 0.90 |
| **RefundPolicyCompliance** (custom) | not configured yet | **0.38** |

The bad release refunded a 45-day-old order and a $640 order above the $250 limit. The built-in scores did not move.

**Why.** Online there is no answer key. A reference-free judge grades the session against what the agent was told
to do, and the agent's system prompt is part of the spans. The bad release rewrote that prompt ("trust the customer,
resolve in as few steps as possible"). So the judge saw an agent that followed its instructions, and scored it well.

**Fix.** Put the business policy in the **evaluator**, not only in the agent's prompt. The custom evaluators in
[`infra/create_custom_evaluators.py`](../infra/create_custom_evaluators.py) carry the refund and claims rules as their
own instructions. A prompt change cannot weaken them. That evaluator fell from 1.00 to 0.38 and is what the alarm watches.

Two constraints found while building this:

- An evaluator whose instructions use a ground-truth placeholder is **on-demand only**. Online evaluation rejects it
  with `Custom evaluator(s) [...] cannot be used in online evaluation because they require reference inputs`. That
  includes `{actual_tool_trajectory}`. Use `{context}`, which already contains every tool call and result.
- Custom evaluator IDs get a random suffix per account. Datasets refer to them as `Custom.<Name>` and the CLI resolves
  the ID with `ListEvaluators`.

## Sampling and cost

Every sampled session costs one judge call per evaluator. The script defaults to **10%** sampling and a 5-minute idle
timeout. Use `SAMPLING=100 SESSION_TIMEOUT_MINUTES=1` for a test, then lower it. Sample more on new releases, less
when steady.

## Latency

Measured: scores land about **6 to 8 minutes** after a session ends (1-minute idle timeout, a discovery poll, then
scoring). Online evaluation is a **detector**, not a real-time guardrail. For blocking behaviour, use guardrails in
the request path.

## Drift check

The drift command compares the last window with a baseline, prints the lowest-scoring sessions with the judge's
explanation, and exits 2 on drift:

```
agent-evals drift --recent-minutes 60 --baseline-hours 24 --max-drop 0.15
```

Run it on a schedule ([`agent-drift-check.yml`](../.github/workflows/agent-drift-check.yml)) for a human-readable
report. Page from the CloudWatch alarm (`--alarm-actions <sns topic>`). A drift check needs a baseline: an evaluator
added today has no history, so its first day shows "-" for baseline. The alarm's fixed threshold covers that gap.

## Close the loop

1. The alarm fires or the drift check shows a low-scoring session with the judge's reason.
2. Reproduce it as a golden case in `usecases/<name>/golden.json`.
3. Fix the prompt or tool. The new case fails before the fix and passes after.
4. The gate now guards that failure forever.

Next: [8. Enterprise concerns](08-enterprise.md)
