# 3. Trace first: spans are the only input

AgentCore Evaluations never sees your agent. It reads **OpenTelemetry spans**. So the framework does not matter
(Strands, LangGraph, your own loop), but the span shape does. The code lives in
[`src/agent_evals/agent.py`](../src/agent_evals/agent.py) and [`genai.py`](../src/agent_evals/genai.py).

## The shape (verified against the live Evaluate API)

```
invoke_agent RefundDesk            one per user turn, = one trace
 ├── chat us.anthropic.claude-…    model call that decides to use a tool
 ├── execute_tool lookup_order
 ├── chat …
 ├── execute_tool get_refund_policy
 ├── execute_tool issue_refund
 └── chat …                        model call that writes the answer
```

1. **Scope name** must start with `opentelemetry.instrumentation.` or `openinference.instrumentation.`. Otherwise
   Evaluate fails with `Provided input has no spans with supported scope`, even with perfect attributes.
2. **`gen_ai.operation.name`** on every span: `invoke_agent`, `chat` or `execute_tool`.
3. **`session.id`** on every span. Traces (turns) group into sessions.
4. **Content on the span**: `gen_ai.task.input/output` on `invoke_agent`; `gen_ai.input.messages`,
   `gen_ai.output.messages`, `gen_ai.system_instructions`, `gen_ai.tool.definitions` on `chat`;
   `gen_ai.tool.name`, `.call.id`, `.call.arguments`, `.call.result` on `execute_tool`.
5. **Resource attribute `aws.service.type = gen_ai_agent`** (plus `service.name`). Online evaluation discovers sessions
   with a query that filters on it. ADOT sets it automatically. Plain OpenTelemetry does not, and without it the online
   config polls, matches nothing and reports no error. Batch evaluation does not apply the filter, which hides the bug.

## Two destinations, one set of spans

| Destination | Used by | How |
|---|---|---|
| In-memory `SessionSpanRecorder` | Loop 1 and 2 | Evaluate API called immediately, no ingestion delay |
| CloudWatch OTLP endpoint → Transaction Search | Loop 3 | `https://xray.<region>.amazonaws.com/v1/traces`, SigV4-signed in process |

The SigV4 signing is about 20 lines (`_SigV4Auth` in `telemetry.py`) on top of the standard OTLP HTTP exporter. If you
already run an ADOT collector, point the exporter at it instead (`infra/otel-collector.yaml`).

## Enterprise note: spans contain data

The spans carry prompts, tool arguments and tool results. In regulated workloads that means customer data in a log
group. Decide before you ship: log-group KMS key, retention, who can read it, and whether to redact. See
[8. Enterprise concerns](08-enterprise.md).

Next: [4. Choose evaluators](04-evaluators.md)
