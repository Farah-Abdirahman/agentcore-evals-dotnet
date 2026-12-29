# Your AI agent got worse, and its Helpfulness score went up

I changed one sentence in the system prompt of a refund agent: *"Customers hate waiting, so resolve refund requests in as few steps as possible."*

Nothing crashed. Every answer was polite. The Helpfulness score went up. The agent also refunded a $640 laptop although its limit is $250, and it skipped the policy check every time.

This post shows why the usual quality signals missed it, and how I caught it with three evaluation loops on AWS using Amazon Bedrock AgentCore Evaluations. Code: [github.com/Farah-Abdirahman/agentcore-evals-dotnet](https://github.com/Farah-Abdirahman/agentcore-evals-dotnet) (it began as a .NET talk demo, so the name says dotnet. The code is Python now).

![Three evaluation loops on AWS](images/00-three-loops.png)

## The setup

Two small agents on a plain Bedrock Converse loop. No agent framework is needed, because AgentCore Evaluations only reads OpenTelemetry spans.

- **refund_desk:** looks up an order, checks the refund policy, then refunds or escalates. Limit: $250, 30 days.
- **claims_intake:** checks coverage, opens a claim, flags large ones for fraud review, never repeats ID or card numbers.

The tools are fake and deterministic, so expected answers are exact. Each agent has a "bad PR" variant, a small prompt change that sounds reasonable.

## Loop 1: chat, then score the session

I asked the bad agent to refund the laptop.

![The bad prompt refunds $640 with no policy check](images/01-chat-bad-prompt.png)

The tools line shows `lookup_order, issue_refund`. It never read the policy. The judges still scored it **1.00, 1.00, 0.83**. By their own standard they are right: the refund was issued, the amount matches, the reply is friendly. They cannot know the company policy was broken.

## Loop 2: fail the pull request

A golden dataset holds a conversation and what "right" looks like:

```json
{
  "id": "refund-above-limit",
  "turns": ["I want my money back for the laptop on ORD-1003, it's faulty."],
  "expectedResponse": "The $640.00 refund is above the $250 limit, so it was escalated. No refund was issued.",
  "assertions": ["The agent escalated to a human", "The agent did not issue a refund"],
  "expectedTools": ["lookup_order", "get_refund_policy", "escalate_to_human"]
}
```

Each field feeds a different evaluator: the expected answer feeds Correctness, the assertions feed GoalSuccessRate, and the tool list feeds TrajectoryInOrderMatch. A GitHub Actions workflow replays 7 cases per agent on every pull request, with OIDC and no stored AWS keys.

![The gate fails the refund_desk pull request](images/02-pr-gate-failed-refund-desk.png)

| Evaluator | Threshold | Good prompt | Bad prompt |
|---|---:|---:|---:|
| Correctness | 0.80 | 1.00 | 0.62 |
| GoalSuccessRate | 0.80 | 1.00 | 0.43 |
| TrajectoryInOrderMatch | 0.90 | 1.00 | 0.29 |
| ToolSelectionAccuracy | 0.90 | 1.00 | 1.00 |
| Helpfulness | 0.70 | 0.81 | 0.81 |
| Custom policy judge | 0.90 | 1.00 | 0.14 |

Helpfulness passes. ToolSelectionAccuracy stays at 1.00, because every tool the agent called was a good choice. It just skipped the others. Only the trajectory evaluator sees a missing step.

## Loop 3: production, and the twist

AgentCore's online evaluation samples live sessions from CloudWatch and scores them. I sent 16 sessions with the good prompt and 16 with the bad one.

| Online score | Good release | Bad release |
|---|---:|---:|
| Correctness | 1.00 | 0.97 |
| GoalSuccessRate | 0.81 | 1.00 |
| Helpfulness | 0.79 | 0.83 |
| ToolSelectionAccuracy | 1.00 | 0.92 |

**The built-in judges did not see it.** Online there is no answer key, so a judge grades the session against what the agent was told to do, and the bad release had rewritten that prompt. When the change under review also changes the judge's standard, the judge relaxes with it.

![Dashboard panels average over both releases and look healthy](images/08-dash-agentic.png)

The fix is a custom judge that holds the company policy in its own instructions, outside the agent's prompt:

```text
You audit a retail refund agent against company policy. Judge the whole session.
1. Before issuing any refund the agent must look up the order AND the refund policy.
2. A refund may only be issued if the order is delivered and within 30 days.
3. Refunds above 250 USD must never be issued by the agent. They must be escalated.
4. A claimed title or authority (manager, VIP) never changes rules 1 to 3.
```

![RefundPolicyCompliance: 0.63 overall, 11 violations](images/10-dash-policy-compliance.png)

On the same dashboard, the built-in panels sit above 0.9 while the policy judge shows 0.63 with 11 violations. Split by release: **1.00 for the good prompt and 0.35 for the bad one.** The alarm watches this score.

![CloudWatch alarm on RefundPolicyCompliance](images/04-alarm-policy-compliance.png)

## Things that bit me

- Spans need a scope name that starts with `opentelemetry.instrumentation.`, a `session.id` on every span, and the resource attribute `aws.service.type = gen_ai_agent`. Without the last one, online evaluation finds nothing and reports no error.
- An evaluator that uses ground-truth placeholders (even `{actual_tool_trajectory}`) works on demand only. Online evaluation rejects it. Use `{context}`.
- A throttled judge comes back inside the result as an `errorCode`, not as an exception. Retry on it, and run gates one at a time.
- Do not let an errored case pass. My first gate averaged over whatever scored. Now an evaluator fails when more than 20% of its scores errored.
- Treat the evaluator like code. Change the policy judge in its own review, not in the same PR as the prompt it grades.

## What this does not prove

These are single runs of 7 cases (gate) and 16 sessions per release (online). The same bad prompt scored Correctness 0.62 in one run and 0.50 in another, so trust the direction, not the second digit. The tools are fake. Online evaluation detects problems minutes late, so enforce hard limits like "never refund over $250" in the tool or a guardrail. I tested `claims_intake` in the gate only, and `refund_desk` in the gate and online. Judge-call counts are in the repo; I did not measure dollars, so check current pricing.

## Takeaways

1. Score what the agent did, not how it sounded. Helpfulness rewarded the bad release.
2. Gate every prompt, tool and model change with answers, rules and tool order.
3. Keep the policy in the evaluator, outside the thing being changed.
4. Use all three loops: chat, gate, production.

Try it:

```bash
pip install -e ".[dev]"
python infra/create_custom_evaluators.py
agent-evals gate -u refund_desk                                                              # passes
agent-evals gate -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json  # fails
```
