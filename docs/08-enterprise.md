# 8. Enterprise concerns

## Identity and least privilege

| Who | Needs | Not |
|---|---|---|
| CI role (OIDC) | `bedrock:InvokeModel` on Claude profiles, `bedrock-agentcore:Evaluate`, `logs:StartQuery` on the results log groups | `*:*`, write access to production |
| Online evaluation role | Read spans log group, write results, `StartBatchEvaluation` | Anything outside the agent's log group |
| The agent at runtime | Only the back-end calls its tools make | Evaluation permissions |

Keep the evaluation role and the agent role separate. Scope trust with `aws:SourceAccount` and `aws:SourceArn`.

## Data in spans

Spans hold prompts, tool arguments and results. For regulated data:

- Use a **customer-managed KMS key** on the spans and results log groups, and a retention period (the setup script uses 14 days).
- Restrict `logs:GetLogEvents` and Logs Insights to the people who need them.
- Redact before export where you can. The `claims_intake` agent is told never to repeat ID or card numbers, and the golden case
  `pii-in-message` checks it. Add a redaction span processor if you must keep identifiers out of telemetry entirely.
- Keep the eval account, region and data residency in line with the workload.

## Multi-account

A common layout: agent workloads in workload accounts, evaluation and dashboards in a central observability account
(CloudWatch cross-account observability). Run the gate in the **workload's** CI with test data, never against
production back ends.

## Cost control

| Lever | Setting |
|---|---|
| Gate cost | Cases × evaluators judge calls per PR. Keep the golden set small and sharp |
| Online cost | Sampling %, number of evaluators |
| Model swaps | Run the gate on the candidate model before migrating. Cheaper models often fail the trajectory check first |

## Governance

- Thresholds live in the repository, reviewed like code.
- The "required check" is what enforces them. An unenforced gate is a dashboard.
- Keep a changelog of config versions (`agent.json` has `version`; spans carry `agent.config.version`) so a drop in
  production can be tied to a release.

## Limits to be honest about

- LLM judges are not oracles. Gate on means, review the lowest scores by hand.
- Golden datasets only cover what you thought of. Grow them from production.
- Online evaluation detects. It does not prevent.
- Results in this repo are from single runs of 7-case datasets. Treat them as illustrations, not benchmarks.
