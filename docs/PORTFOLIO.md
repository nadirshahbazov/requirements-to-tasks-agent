# Project demonstration

Requirements-to-Tasks Agent turns a text or Markdown specification into source-linked requirements, questions, stories, acceptance criteria and a task plan. It tracks which decisions and tasks change across revisions.

See [architecture](ARCHITECTURE.md) for the validation boundaries and
[evaluation](EVALUATION.md) for the measured fixture results.

## Two-minute walkthrough

Open the invoice example and click a requirement's source reference. Inspect an
unresolved threshold question, answer it and regenerate. Load revision 2 and show the
superseded answer, retained requirement ID and affected tasks. Export the new plan.

The sample runs with `requirements-agent serve` and the default offline configuration.
