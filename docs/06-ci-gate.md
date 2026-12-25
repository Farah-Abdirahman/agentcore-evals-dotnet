# 6. Gate pull requests

```bash
agent-evals gate -u refund_desk                                                   # baseline
agent-evals gate -u refund_desk --config usecases/refund_desk/variants/agent.regressed.json   # the bad PR
```

The gate replays each golden case in a fresh session, records spans in memory, calls Evaluate with ground truth, and
exits 1 if any evaluator's mean is below its threshold. A run takes a few minutes. Cost: about 42 judge calls per use
case per PR (7 cases × 6 evaluators). The custom evaluators must exist first: `python infra/create_custom_evaluators.py`, and the CI role needs `bedrock-agentcore:ListEvaluators`.

## GitHub Actions

[`.github/workflows/agent-quality-gate.yml`](../.github/workflows/agent-quality-gate.yml) runs one job per use case
(matrix), posts a sticky scorecard comment per use case, and fails the check. Mark it **required** in branch
protection. The workflow triggers on changes under `usecases/` and `src/`, which includes prompt and tool-description
edits: the files that change behaviour without changing code.

**No AWS keys in GitHub.** `infra/setup-github-oidc.sh <owner>/<repo>` creates an OIDC provider and a role that only
your repository can assume. The role may call Bedrock models, `bedrock-agentcore:Evaluate`, and read the evaluation
results log groups, nothing else.

```bash
infra/setup-github-oidc.sh <owner>/<repo>
gh variable set AWS_EVAL_ROLE_ARN --body <role arn> --repo <owner>/<repo>
```

## Practical points

- **Throttling.** Bedrock throttles parallel runs. Each case retries in a fresh session up to 3 times with back-off. Use
  `--parallel 2` if you share the account. Do not run two gates at once in the same account and region. The workflow uses `max-parallel: 1` for this reason.
- **Same input, different path.** Use a low `temperature` in `agent.json` for gate runs when you need stability, and
  judge on means.
- **Offline tests first.** `pytest` checks span shape, dataset consistency and tools with no AWS calls. Fast, free,
  catches the "renamed the scope" class of mistake.
- **What to gate.** Prompt, tool descriptions, tool code, model ID. Swapping the model (a cheaper one, a new version) is
  a behaviour change. Treat it like a prompt change.

Next: [7. Production](07-production.md)
