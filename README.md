# Evaluating Enterprise Agentic AI on AWS (Amazon Bedrock AgentCore Evaluations, Python)

Code and write-up for evaluating **agents that act**: they read records, call tools and change state.
Two enterprise use cases, three evaluation loops, one small Python package.

| Use case | What the agent does | What can go wrong |
|---|---|---|
| [`refund_desk`](usecases/refund_desk) | Retail support: looks up orders, applies refund policy, issues refunds or escalates | Refunds money outside policy or above its limit |
| [`claims_intake`](usecases/claims_intake) | Insurance first notice of loss: checks coverage, opens claims, flags fraud review, handles personal data | Opens claims for uncovered losses, echoes personal identifiers |

| Loop | Question | Command |
|---|---|---|
| 1. Develop | Did my change help? | `agent-evals chat -u refund_desk` then `/eval` |
| 2. Gate | Is this PR safe to merge? | `agent-evals gate -u refund_desk` |
| 3. Monitor | Is production still good? | `infra/setup-online-eval.sh refund_desk`, `agent-evals traffic`, `agent-evals drift` |

No agent framework is used on purpose: the agent is a Bedrock Converse loop plus about 30 lines of OpenTelemetry.
AgentCore Evaluations only reads **spans**, so the same approach works with Strands, LangGraph or your own code.

![Three evaluation loops on AWS](docs/diagrams/three-loops.png)

## The blog series

1. [Why agent evaluation is not model evaluation](docs/01-why-evals.md)
2. [Three evaluation loops](docs/02-loops.md)
3. [Trace first: spans are the only input](docs/03-tracing.md)
4. [Choose evaluators](docs/04-evaluators.md)
5. [Golden datasets](docs/05-datasets.md)
6. [Gate pull requests](docs/06-ci-gate.md)
7. [Watch production](docs/07-production.md)
8. [Enterprise concerns](docs/08-enterprise.md)

Running a live demo: [DEMO.md](DEMO.md), `scripts/demo.sh`, or the offline page `demo/index.html`. Writing about it: [docs/BLOG-NOTES.md](docs/BLOG-NOTES.md).

## Quick start

Requirements: Python 3.11+, AWS credentials with Bedrock access in `us-east-1`, model access to
`us.anthropic.claude-sonnet-4-6`, and **CloudWatch Transaction Search enabled** for loop 3
(`aws xray get-trace-segment-destination` should show `CloudWatchLogs / ACTIVE`).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                   # offline: span shape, datasets, tools. No AWS calls.
python infra/create_custom_evaluators.py # once per account: the policy-aware judges

agent-evals gate -u refund_desk          # passes
agent-evals gate -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json   # fails, exit 1
```

## Layout

```
src/agent_evals/       framework-agnostic library + CLI
  genai.py             GenAI span constants (scope name, attributes)
  telemetry.py         tracer, in-memory span recorder, SigV4 OTLP export to CloudWatch
  agent.py             Bedrock Converse loop with invoke_agent / chat / execute_tool spans
  evaluator.py         Evaluate API client and ground-truth builder
  gate.py              loop 2: golden dataset, thresholds, report
  traffic.py drift.py  loop 3: simulated traffic, drift check
usecases/<name>/       agent.json, tools.py, golden.json, traffic.json, variants/agent.regressed.json
infra/                 online evaluation setup, GitHub OIDC role, optional OTel collector
.github/workflows/     PR gate (matrix over use cases), hourly drift check
docs/                  the blog series
tests/                 offline tests
```

## Add your own use case

Create `usecases/<name>/` with `agent.json`, `tools.py` (a `TOOLS` list), `golden.json` and `traffic.json`.
`agent-evals gate -u <name>` picks it up. Add the name to the matrix in `agent-quality-gate.yml`.

## Cost and cleanup

The gate costs about 42 judge calls per use case per run. Online evaluation costs one judge call per evaluator per
sampled session; the setup script defaults to 10% sampling.

```bash
aws bedrock-agentcore-control delete-online-evaluation-config --online-evaluation-config-id <id>
aws cloudwatch delete-alarms --alarm-names refund-desk-goal-success-drop refund-desk-policy-compliance-drop
aws iam delete-role-policy --role-name OnlineEvaluation-refund-desk --policy-name online-evaluation
aws iam delete-role --role-name OnlineEvaluation-refund-desk
aws logs delete-log-group --log-group-name /aws/bedrock-agentcore/evals/refund-desk-agent
aws bedrock-agentcore-control delete-evaluator --evaluator-id <RefundPolicyCompliance id>   # and ClaimsPolicyCompliance
```

The earlier .NET travel-agent demo from the conference talk is preserved in git history (tag `dotnet-talk`).
All orders, policies, people and amounts here are made-up sample data.
