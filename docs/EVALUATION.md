# Evaluation

Run the labelled benchmark from the project root with Python 3.12.

```sh
uv sync --frozen --group dev
uv run --frozen python evals/run.py
uv run --frozen requirements-agent evaluate --cases evals/cases.jsonl --provider demo
```

The Python runner writes `artifacts/evaluation.json` and exits nonzero if
a required case fails. Input and expected values are committed separately
in [cases.jsonl](../evals/cases.jsonl) and [labels.json](../evals/expected/labels.json).
The author marked 20 cases for development and 10 as held out from examples
and provider prompt development. The labels were authored and checked
against the product contract by an implementation agent. They have no
independent human review.

## Observed result

On 27 November 2026, all **30 of 30 cases** passed locally in offline mode
for the v0.1.0 implementation. Provider transport scenarios used isolated
HTTP mocks. The [delivery report](DELIVERY_REPORT.md) records the release
verification and its revision.

| Observation | Result | Denominator |
| --- | ---: | --- |
| Labelled requirement coverage | 28 / 28 | Expected supported requirements in count-labelled cases |
| Unsupported implementation scope | 0 / 2 | Implementation tasks in designated exclusion or untrusted-context cases |
| Valid evidence | 80 / 80 | Evaluated source and clarification evidence records |
| Unresolved references | 0 / 278 | Evaluated requirement, task, criterion, question and clarification links |
| Cyclic accepted graphs | 0 / 24 | Evaluated accepted plans |
| Supported stable identities retained | 8 / 8 | Labelled requirements and child artifacts in revision fixtures |
| Values, negations and conditions preserved | 20 / 20 | Designated phrases in interpreted records |

The benchmark covers ordinary input, exact Unicode evidence, omissions,
exclusions, formula and Markdown export, cycles, duplicate or conflicting
clauses, answer provenance, revision continuity and failed provider
responses. The canonical invoice example has a separate
[expected outcome fixture](../examples/expected/invoice.json) used by
domain unit tests.

These results describe the scoped fixtures and structural validation.
Wording checks assess the designated aspects of these examples and are
sensitive to paraphrases. The benchmark does not measure real-world
accuracy, human acceptance or productivity.

A real-provider evaluation was **not run — no authorized provider available**.
The same labels can be evaluated with `--provider openai_compatible` when
a live provider has been configured and authorized. The deliberate mock
failure cases still exercise their controlled transport in that mode.

[Fixture methodology](../evals/README.md)
