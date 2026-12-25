# 7. Watch production: online evaluation, alarms, drift

```bash
infra/setup-online-eval.sh refund_desk        # log group, IAM role, online evaluation config, alarm
agent-evals traffic -u refund_desk --sessions 20
agent-evals drift --results-log-group <results log group> --service-name refund-desk-agent
```

## What the setup creates

| Piece | Role |
|---|---|
| Spans log group | Where the agent's spans land (Transaction Search) |
| IAM role | AgentCore assumes it to read spans, run judges, write results. Trust is scoped to your account and region |
| Online evaluation config | Sampling %, idle timeout, which evaluators |
| CloudWatch alarm | `Builtin.GoalSuccessRate` average below 0.8, by config and service |

**Role permissions people miss:** `bedrock-agentcore:StartBatchEvaluation`, `bedrock-agentcore:GetOnlineEvaluationConfig`
and `logs:PutIndexPolicy`. `infra/online-eval-role-policy.json` has the full set.

## Sampling and cost

Every sampled session costs one judge call per evaluator. The script defaults to **10%** sampling and a 5-minute idle
timeout. Use `SAMPLING=100 SESSION_TIMEOUT_MINUTES=1` for a test, then lower it. Sample more on new releases, less
when steady.

## Latency

A session is scored after it has been idle for the timeout, plus a discovery poll (about 5 minutes), plus scoring.
Expect results several minutes after the session ends. Online evaluation is a **detector**, not a real-time guardrail.
For blocking behaviour, use guardrails in the request path.

## Alarm on the right score

Without answer keys, the judge accepts plausible answers. Alarm on **GoalSuccessRate**; keep ground-truth Correctness
in the gate. The drift command compares the last window with a baseline, prints the lowest-scoring sessions with the
judge's explanation, and exits 2 on drift:

```
agent-evals drift --recent-minutes 60 --baseline-hours 24 --max-drop 0.15
```

Run it on a schedule ([`agent-drift-check.yml`](../.github/workflows/agent-drift-check.yml)) for a human-readable
report. Page from the CloudWatch alarm (`--alarm-actions <sns topic>`).

## Close the loop

1. Drift check shows a low-scoring session and the judge's reason.
2. Reproduce it as a golden case in `usecases/<name>/golden.json`.
3. Fix the prompt or tool. The new case fails before the fix and passes after.
4. The gate now guards that failure forever.

Next: [8. Enterprise concerns](08-enterprise.md)
