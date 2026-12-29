"""OpenTelemetry GenAI semantic-convention names used by AgentCore Evaluations.

https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/supported-frameworks-generic.html
"""

# THE most important line in this repo.
# AgentCore Evaluations routes spans by instrumentation scope name. A scope that does not start with
# "opentelemetry.instrumentation." (or "openinference.instrumentation.") is ignored, even if every
# attribute is perfect. Rename it and Evaluate returns a ValidationException.
SCOPE_NAME = "opentelemetry.instrumentation.genai.python"
SCOPE_VERSION = "1.0.0"

# Span classification: invoke_agent (one per user turn), chat (one per model call), execute_tool (one per tool call).
OPERATION_NAME = "gen_ai.operation.name"
OP_INVOKE_AGENT = "invoke_agent"
OP_CHAT = "chat"
OP_EXECUTE_TOOL = "execute_tool"

# Session grouping. Every span in a conversation must carry the same session.id.
SESSION_ID = "session.id"
CONVERSATION_ID = "gen_ai.conversation.id"

PROVIDER_NAME = "gen_ai.provider.name"
AGENT_NAME = "gen_ai.agent.name"
REQUEST_MODEL = "gen_ai.request.model"
REQUEST_MAX_TOKENS = "gen_ai.request.max_tokens"
RESPONSE_MODEL = "gen_ai.response.model"
RESPONSE_FINISH_REASONS = "gen_ai.response.finish_reasons"
USAGE_INPUT_TOKENS = "gen_ai.usage.input_tokens"
USAGE_OUTPUT_TOKENS = "gen_ai.usage.output_tokens"

# Content stays ON the span ("unified telemetry"), so one log group holds everything evaluators need.
SYSTEM_INSTRUCTIONS = "gen_ai.system_instructions"
TOOL_DEFINITIONS = "gen_ai.tool.definitions"
INPUT_MESSAGES = "gen_ai.input.messages"
OUTPUT_MESSAGES = "gen_ai.output.messages"
TASK_INPUT = "gen_ai.task.input"    # user prompt on the invoke_agent span
TASK_OUTPUT = "gen_ai.task.output"  # final answer on the invoke_agent span

# Tool calls.
TOOL_NAME = "gen_ai.tool.name"
TOOL_CALL_ID = "gen_ai.tool.call.id"
TOOL_CALL_ARGUMENTS = "gen_ai.tool.call.arguments"
TOOL_CALL_RESULT = "gen_ai.tool.call.result"

# Resource attributes. Online evaluation only discovers sessions whose resource says it is a GenAI agent.
# ADOT sets aws.service.type for you; plain OpenTelemetry does not.
RESOURCE_SERVICE_TYPE = "aws.service.type"
SERVICE_TYPE_AGENT = "gen_ai_agent"
