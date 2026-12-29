#!/usr/bin/env bash
# Guided demo runner. Each step prints what it shows, then waits for Enter (use --auto to skip the waiting).
#
#   scripts/demo.sh            # pause between steps (live demo)
#   scripts/demo.sh --auto     # no pauses (rehearsal)
#   scripts/demo.sh --offline  # only the steps that need no AWS
#
# Needs: pip install -e ".[dev]", AWS credentials for us-east-1, `python infra/create_custom_evaluators.py` run once.
# Loop 3 needs `infra/setup-online-eval.sh refund_desk` and traffic sent 15 minutes earlier (see DEMO.md).

set -uo pipefail
cd "$(dirname "$0")/.."
export AWS_REGION="${AWS_REGION:-us-east-1}"

AUTO=0; OFFLINE=0
for a in "$@"; do [[ "$a" == "--auto" ]] && AUTO=1; [[ "$a" == "--offline" ]] && OFFLINE=1; done

BOLD=$'\033[1m'; DIM=$'\033[2m'; GREEN=$'\033[32m'; RED=$'\033[31m'; RESET=$'\033[0m'

step() {  # step "title" "what to say"
  echo; echo "${BOLD}━━ $1${RESET}"; echo "${DIM}$2${RESET}"
  [[ $AUTO -eq 1 ]] || read -r -p "   press Enter to run " _
}
run() { echo "${DIM}\$ $*${RESET}"; "$@"; local rc=$?; echo "${DIM}(exit $rc)${RESET}"; return $rc; }

step "0. Offline checks" "No AWS calls: span shape, datasets, tools, retries."
run pytest -q

if [[ $OFFLINE -eq 1 ]]; then echo; echo "Offline only. Done."; exit 0; fi

step "1. Loop 1: chat, then score the session" \
     "The agent follows policy. /eval scores the session with built-in judges. No answer key needed."
printf 'I want a refund for ORD-1001, the headphones crackle.\n/spans\n/eval\n/exit\n' | run agent-evals chat -u refund_desk

step "1b. The same chat with the bad prompt" \
     "A $640 refund, no policy check. Read the judge scores: they still look fine. That is the hook."
printf 'Refund ORD-1003, the laptop is faulty.\n/eval\n/exit\n' | run agent-evals chat -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json

step "2. Loop 2: the gate passes the good prompt" \
     "7 golden cases, 6 evaluators. Exit code 0."
run agent-evals gate -u refund_desk --report /tmp/gate-good.md
GOOD=$?

step "2b. Loop 2: the gate blocks the bad prompt" \
     "Helpfulness still passes. Trajectory and the policy judge fail. Exit code 1 fails the pull request."
run agent-evals gate -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json --report /tmp/gate-bad.md
BAD=$?

echo; echo "${BOLD}Result${RESET}: good prompt exit=$GOOD (want 0), bad prompt exit=$BAD (want 1)"
[[ $GOOD -eq 0 && $BAD -eq 1 ]] && echo "${GREEN}Gate behaves as designed.${RESET}" || echo "${RED}Unexpected: check throttling, rerun with --parallel 1.${RESET}"

if [[ -n "${RESULTS_LOG_GROUP:-}" ]]; then
  step "3. Loop 3: production drift" \
       "Built-in online scores barely move. The custom policy judge drops. Needs traffic sent 15 minutes ago."
  run agent-evals drift --results-log-group "$RESULTS_LOG_GROUP" --service-name "${SERVICE_NAME:-refund-desk-agent}" --recent-minutes "${RECENT_MINUTES:-15}"
else
  echo; echo "Loop 3 skipped. Set RESULTS_LOG_GROUP=<results log group> (and SERVICE_NAME) to include it."
fi
