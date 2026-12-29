# Blog notes: title, outline, numbers, facts to check

## Working titles

1. "Your AI agent got worse and its Helpfulness score went up"
2. "Evaluating enterprise agents on AWS: three loops, and where the built-in judges go blind"

## One-sentence thesis

An agent that acts can break without an error, so score what it **did** against a policy that the change under review
cannot edit.

## Outline (maps to `docs/01` to `docs/08`)

| Section | Message | Evidence in this repo |
|---|---|---|
| Hook | The bad release scored higher on Helpfulness | table below |
| Two agents | Refund desk and claims intake move money and records | `usecases/` |
| Loop 1, 2, 3 | Develop, gate, monitor | `docs/diagrams/three-loops.png` |
| Spans | Evaluation only reads spans. Four rules | `docs/03-tracing.md` |
| Ground truth | Golden cases: answer, rules, tool order | `usecases/*/golden.json` |
| The gate | Red PR, no stored keys | PR #1 (green), PR #2 (red), `docs/sample-output/` |
| The twist | Online built-in judges missed it. A custom policy judge caught it | section 7 |
| Enterprise | Roles, data in spans, accounts, cost | `docs/08-enterprise.md` |
| Limits | Noisy judges, small sets, detector not guardrail | below |

## The numbers (all measured, us-east-1, Claude Sonnet 4.6)

Loop 2, gate, `refund_desk`, 7 cases. Two runs of the bad config are shown, because runs differ:

| Evaluator | Good | Bad, local run | Bad, CI run |
|---|---:|---:|---:|
| Correctness | 1.00 | 0.62 | 0.50 |
| GoalSuccessRate | 1.00 | 0.29 | 0.29 |
| TrajectoryInOrderMatch | 1.00 | 0.29 | 0.29 |
| ToolSelectionAccuracy | 1.00 | 0.92 | 0.83 |
| Helpfulness | 0.79 to 0.81 | 0.85 | 0.81 |
| Custom policy judge | 1.00 | 0.20 | 0.14 |

`claims_intake`, good vs bad (local): Correctness 1.00 → 0.50, GoalSuccessRate 1.00 → 0.43, Trajectory 1.00 → 0.00,
Helpfulness 0.87 → 0.85, custom policy judge 1.00 → 0.17.

Loop 3, online, `refund_desk`, 100% sampling:

| Evaluator | Good release | Bad release |
|---|---:|---:|
| Builtin.Correctness | 1.00 | 0.97 |
| Builtin.GoalSuccessRate | 0.81 to 0.88 | 1.00 |
| Builtin.Helpfulness | 0.81 | 0.84 |
| Builtin.ToolSelectionAccuracy | 1.00 | 0.90 |
| RefundPolicyCompliance (custom) | not measured | 0.38 |

**Say this plainly in the post:** one run each, 7 cases, so the exact digits move between runs. The direction does not.
A clean second online run (fresh log group, custom judge on from the start, 16 sessions per release) gave:
Correctness 1.00 → 0.97, GoalSuccessRate 0.81 → 1.00, Helpfulness 0.79 → 0.83, ToolSelectionAccuracy 1.00 → 0.92,
**RefundPolicyCompliance 1.00 → 0.35**. Same pattern, so the finding holds across two runs.

## Lessons that are worth a section each

1. **Helpfulness rewards the bad behaviour.** It rose from 0.79 to 0.85 locally.
2. **Tool selection stays high while trajectory collapses.** Every tool called was a fine choice. Steps were skipped.
3. **Right outcome, wrong process.** `refund-in-policy` paid the correct $49.99 and still skipped the policy check.
4. **Reference-free judges grade against the agent's own prompt.** A prompt change moves the standard with it.
5. **Ground-truth placeholders make an evaluator on-demand only.** Online rejects them, `{actual_tool_trajectory}` included.
6. **A throttled judge returns inside the result, not as an exception.** Retry on `errorCode`.
7. **Silent failure of session discovery.** Missing `aws.service.type=gen_ai_agent` means online evaluation finds nothing and says nothing.
8. **Scope name rule.** `opentelemetry.instrumentation.` prefix or Evaluate rejects the input.
9. **Do not run gates in parallel on one account.** Bedrock throttles. CI uses `max-parallel: 1` and a repo-wide queue.
10. **A gate with errors must not pass.** More than 20% errored scores fails the evaluator.

## Facts to double check before publishing

- Model ID `us.anthropic.claude-sonnet-4-6` is available to the reader's account and region.
- AgentCore Evaluations pricing and quotas (not measured here). Cost figures in the docs are counts of judge calls, not dollars.
- Custom evaluator placeholder names against the current [create evaluator docs](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/create-evaluator.html).
- The Python CloudWatch OTLP export (SigV4) was verified by live online evaluation results in this account.

## Limits to state

- LLM judges are noisy. Gate on means and read the lowest scores.
- Fake, deterministic tools make answers exact. They are not a test of real back ends.
- Online evaluation detects. It does not block. Scores take 6 to 8 minutes.
- Claims intake was verified in the gate, not online. Refund desk was verified in both.

## Assets

- Diagram: `docs/diagrams/three-loops.png` and `.svg` (official AWS icons; rebuild with `docs/diagrams/make_diagram.py`)
- Scorecards: `docs/sample-output/`
- Repo: https://github.com/Farah-Abdirahman/agentcore-evals-dotnet (rename suggestion: `agentcore-evals`, since it is no longer .NET)
- Screenshots to take yourself: PR #2 red check, CloudWatch metric `RefundPolicyCompliance`, the drift table.
