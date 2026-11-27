# Requirements planning benchmark

Run `uv run python evals/run.py`. The runner prints a summary, writes
`artifacts/evaluation.json` and exits nonzero if a required case fails. Use
`--output` to choose a different path.

The 30 synthetic inputs and their development/held-out assignment are in
`cases.jsonl`. The assertions and rationales are in `expected/labels.json`.
An implementation agent authored these labels from the written requirements
and verified the fixture coordinates separately from the application. No
human review or independent live model evaluation is claimed. The ten
held-out inputs are excluded from examples and provider prompts used for
development.

Deterministic cases check exact counts, quotes, offsets, states, identifiers,
graph relations, structured exports and machine-readable failures. The
semantic checks apply the labelled rubric to facts present in the
interpreted requirement, story, criterion or task. The harness checks
preservation of named constraints and marked exclusions. It cannot score
arbitrary paraphrases or establish business approval.

A separate structure audit recomputes Unicode source evidence, clarification
text equality, identifier resolution and cycle presence for accepted plans.
Each reported metric includes its numerator and denominator. Requirement
coverage uses the required number of supported items in count-labelled
cases. Unsupported scope uses implementation tasks in explicitly
exclusion-labelled fixtures. The stable identity metric uses designated
moved and reliably matched requirements and unchanged child artifacts.
The value-preservation metric uses the labelled quantities, units,
conditions and negations. For visual escaping and UTF-16 highlighting, use
the Playwright suite in addition to this benchmark.

The default run is offline. Malformed JSON, timeout and rate-limit fixtures
use an isolated mock transport. Select `--provider openai_compatible` only
with an authorized configured provider to compare the same labels with a
live run. The provider fixtures remain transport mocks in either mode.
