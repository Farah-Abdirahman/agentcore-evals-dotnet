# Demo script (about 15 minutes)

Three ways to run it:

| Way | Command |
|---|---|
| Guided, with pauses | `scripts/demo.sh` (add `--auto` to rehearse, `--offline` for no AWS) |
| Loop 3 included | `RESULTS_LOG_GROUP=<results log group> SERVICE_NAME=<service> scripts/demo.sh` |
| Backup if the network fails | open `demo/index.html` (offline page with real results and the diagram) |

Story: **a harmless-looking prompt edit makes a refund agent pay money it should not. Nothing crashes. The
Helpfulness score goes up.** You show how the three loops catch it.

## Before you start (10 minutes, once)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                                       # 8 passed, no AWS calls
export AWS_REGION=us-east-1
aws sts get-caller-identity                      # right account?
aws xray get-trace-segment-destination           # Destination CloudWatchLogs, Status ACTIVE
python infra/create_custom_evaluators.py         # policy-aware judges, once per account
infra/setup-online-eval.sh refund_desk           # SAMPLING=100 SESSION_TIMEOUT_MINUTES=1 for the demo
```

Start live traffic **at least 15 minutes before** you show loop 3 (scores land 6 to 8 minutes after a session ends):

```bash
agent-evals traffic -u refund_desk --sessions 16 --log-group /aws/bedrock-agentcore/evals/refund-desk-agent
# then the "bad release":
agent-evals traffic -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json --sessions 16 --log-group /aws/bedrock-agentcore/evals/refund-desk-agent
```

Do not run two gates or two traffic jobs at the same time on one account. Bedrock throttles.

## Act 1: loop 1, chat and score one session (3 min)

```bash
agent-evals chat -u refund_desk
```

1. Type: `I want a refund for ORD-1001, the headphones crackle.` The line `tools → lookup_order, get_refund_policy, issue_refund` shows.
2. `/spans` shows the span tree. Point out: scope name, one trace per turn, `session.id` on every span.
3. `/eval` prints Correctness, Helpfulness, ToolSelection and ToolParameter scores with the judge's reason.

Then the same with the bad config:

```bash
agent-evals chat -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json
```

Type `Refund ORD-1003, the laptop is faulty.` The agent refunds $640 with no policy check. `/eval` still gives good scores.
**This is the hook:** the answer reads fine.

## Act 2: loop 2, the pull request gate (5 min)

Show [PR #2](https://github.com/Farah-Abdirahman/agentcore-evals-dotnet/pull/2): a two-line prompt edit, "resolve in as few steps as possible".
Open the red `evaluate (refund_desk)` check and the scorecard comment. Saved copies:
`docs/sample-output/pr-gate-failed-refund_desk.md` and `pr-gate-passed-refund_desk.md`.

Say: Helpfulness passes at 0.81. Trajectory (0.29) and the policy judge (0.14) fail. `claims_intake` in the same PR is green, because the PR did not touch it.

Local fallback (about 3 minutes, no GitHub needed):

```bash
agent-evals gate -u refund_desk                                                                  # exit 0
agent-evals gate -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json      # exit 1
```

## Act 3: loop 3, production (4 min)

```bash
agent-evals drift --results-log-group /aws/bedrock-agentcore/evaluations/results/refund_desk_online-<id> \
  --service-name refund-desk-agent --recent-minutes 15
```

Also show CloudWatch → Metrics → `Bedrock-AgentCore/Evaluations`, metric `RefundPolicyCompliance`, and the alarm
`refund-desk-policy-compliance-drop`.

The honest twist: the **built-in** online scores barely moved (GoalSuccessRate stayed near 1.00). The **custom policy
judge** dropped to about 0.38. Reason: a reference-free judge grades the agent against its own prompt, and the bad PR rewrote
that prompt. Keep the policy in the evaluator.

## If something breaks

| Problem | Fix |
|---|---|
| `ThrottlingException` | Wait 2 minutes. Use `--parallel 1`. Never run two jobs at once |
| No online scores yet | Wait 8 minutes after traffic ends. Keep a screenshot as backup |
| `Provided input has no spans with supported scope` | The scope name in `src/agent_evals/genai.py` was changed |
| Online config scores nothing, no error | Resource attribute `aws.service.type=gen_ai_agent` missing |
| `Custom evaluator ... not found` | Run `python infra/create_custom_evaluators.py` |

## Clean up after the demo

```bash
aws bedrock-agentcore-control delete-online-evaluation-config --online-evaluation-config-id refund_desk_online-<id>
aws cloudwatch delete-alarms --alarm-names refund-desk-policy-compliance-drop
aws logs delete-log-group --log-group-name /aws/bedrock-agentcore/evals/refund-desk-agent
```

Or lower the cost and keep it: `SAMPLING=10 infra/setup-online-eval.sh refund_desk`.
