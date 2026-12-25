#!/usr/bin/env bash
# Loop 3 setup: continuous quality monitoring of production traffic for one use case.
#
# Creates (idempotently):
#   1. the CloudWatch log group the agent writes spans to
#   2. an IAM execution role that AgentCore Evaluations assumes to read spans and write results
#   3. an online evaluation config (built-in evaluators; sampling and idle timeout from env)
#   4. a CloudWatch alarm on the GoalSuccessRate score
#
# Usage:  infra/setup-online-eval.sh <usecase>      e.g. refund_desk | claims_intake
# Env overrides: AWS_REGION, SERVICE_NAME, LOG_GROUP, ROLE_NAME, CONFIG_NAME, SAMPLING, SESSION_TIMEOUT_MINUTES
#
# Sampling defaults to 10%. Every sampled session costs one judge-model call per evaluator.
# For a quick test use SAMPLING=100 SESSION_TIMEOUT_MINUTES=1.

set -euo pipefail

USECASE="${1:?usage: setup-online-eval.sh <usecase>  (refund_desk | claims_intake)}"
SLUG="${USECASE//_/-}"
REGION="${AWS_REGION:-us-east-1}"
ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
SERVICE_NAME="${SERVICE_NAME:-$SLUG-agent}"
LOG_GROUP="${LOG_GROUP:-/aws/bedrock-agentcore/evals/$SLUG-agent}"
ROLE_NAME="${ROLE_NAME:-OnlineEvaluation-$SLUG}"
CONFIG_NAME="${CONFIG_NAME:-${USECASE}_online}"
SAMPLING="${SAMPLING:-10}"
SESSION_TIMEOUT_MINUTES="${SESSION_TIMEOUT_MINUTES:-5}"
HERE="$(cd "$(dirname "$0")" && pwd)"

echo "Account $ACCOUNT · region $REGION · service.name $SERVICE_NAME"

# 1. Log group for spans -------------------------------------------------------------------------
aws logs create-log-group --region "$REGION" --log-group-name "$LOG_GROUP" 2>/dev/null && echo "Created log group $LOG_GROUP" || echo "Log group $LOG_GROUP exists"
aws logs put-retention-policy --region "$REGION" --log-group-name "$LOG_GROUP" --retention-in-days 14

# 2. Execution role ------------------------------------------------------------------------------
TRUST=$(sed -e "s/{{ACCOUNT}}/$ACCOUNT/g" -e "s/{{REGION}}/$REGION/g" "$HERE/online-eval-role-trust.json")
POLICY=$(sed -e "s/{{ACCOUNT}}/$ACCOUNT/g" -e "s/{{REGION}}/$REGION/g" -e "s#{{LOG_GROUP}}#$LOG_GROUP#g" "$HERE/online-eval-role-policy.json")

if aws iam get-role --role-name "$ROLE_NAME" >/dev/null 2>&1; then
  echo "Role $ROLE_NAME exists"
else
  aws iam create-role --role-name "$ROLE_NAME" --assume-role-policy-document "$TRUST" \
    --description "AgentCore Evaluations online evaluation for the $USECASE agent" >/dev/null
  echo "Created role $ROLE_NAME"
fi
aws iam put-role-policy --role-name "$ROLE_NAME" --policy-name online-evaluation --policy-document "$POLICY"
ROLE_ARN="arn:aws:iam::$ACCOUNT:role/$ROLE_NAME"
echo "Waiting for IAM propagation…"; sleep 10

# 3. Online evaluation config --------------------------------------------------------------------
EXISTING=$(aws bedrock-agentcore-control list-online-evaluation-configs --region "$REGION" \
  --query "onlineEvaluationConfigs[?onlineEvaluationConfigName=='$CONFIG_NAME'].onlineEvaluationConfigId | [0]" --output text 2>/dev/null || echo "None")

if [[ "$EXISTING" != "None" && -n "$EXISTING" ]]; then
  CONFIG_ID="$EXISTING"
  echo "Online evaluation config $CONFIG_NAME exists ($CONFIG_ID)"
else
  CONFIG_ID=$(aws bedrock-agentcore-control create-online-evaluation-config --region "$REGION" \
    --online-evaluation-config-name "$CONFIG_NAME" \
    --description "Continuous quality monitoring for the $USECASE agent" \
    --rule "{\"samplingConfig\":{\"samplingPercentage\":$SAMPLING},\"sessionConfig\":{\"sessionTimeoutMinutes\":$SESSION_TIMEOUT_MINUTES}}" \
    --data-source-config "{\"cloudWatchLogs\":{\"logGroupNames\":[\"$LOG_GROUP\"],\"serviceNames\":[\"$SERVICE_NAME\"]}}" \
    --evaluators '[{"evaluatorId":"Builtin.Correctness"},{"evaluatorId":"Builtin.Helpfulness"},{"evaluatorId":"Builtin.GoalSuccessRate"},{"evaluatorId":"Builtin.ToolSelectionAccuracy"}]' \
    --evaluation-execution-role-arn "$ROLE_ARN" \
    --enable-on-create \
    --query onlineEvaluationConfigId --output text)
  echo "Created online evaluation config $CONFIG_NAME ($CONFIG_ID)"
fi

RESULTS_LOG_GROUP=$(aws bedrock-agentcore-control get-online-evaluation-config --region "$REGION" \
  --online-evaluation-config-id "$CONFIG_ID" --query outputConfig.cloudWatchConfig.logGroupName --output text)

# 4. Alarm on GoalSuccessRate ----------------------------------------------------------------------
# Without an answer key an LLM judge accepts plausible guesses, so Correctness barely moves online.
# GoalSuccessRate is the signal that drops when the agent skips tools or checks. Ground-truth Correctness belongs in the CI gate.
# Scores are metrics in Bedrock-AgentCore/Evaluations (metric name = evaluator id), with onlineEvaluationConfigId and
# service.name dimensions. Alarming on both keeps batch-job scores out of the production signal.
aws cloudwatch put-metric-alarm --region "$REGION" \
  --alarm-name "$SLUG-goal-success-drop" \
  --alarm-description "Average GoalSuccessRate of sampled $USECASE sessions fell below 0.8" \
  --namespace "Bedrock-AgentCore/Evaluations" \
  --metric-name "Builtin.GoalSuccessRate" \
  --dimensions "Name=onlineEvaluationConfigId,Value=$CONFIG_ID" "Name=service.name,Value=$SERVICE_NAME" \
  --statistic Average --period 300 --evaluation-periods 1 \
  --threshold 0.8 --comparison-operator LessThanThreshold \
  --treat-missing-data notBreaching
echo "Alarm $SLUG-goal-success-drop configured (add --alarm-actions <sns-topic-arn> to get paged)."

cat <<EOF

Done.
  Spans log group          $LOG_GROUP
  Online eval config id    $CONFIG_ID
  Results log group        $RESULTS_LOG_GROUP

Next:
  agent-evals traffic -u $USECASE --sessions 10
  agent-evals drift --results-log-group "$RESULTS_LOG_GROUP" --service-name "$SERVICE_NAME"
EOF
