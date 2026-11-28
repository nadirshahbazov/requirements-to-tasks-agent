# Project demonstration

Requirements-to-Tasks Agent turns a text or Markdown specification into source-linked requirements, questions, stories, acceptance criteria and a task plan. It tracks which decisions and tasks change across revisions.

See [architecture](ARCHITECTURE.md) for the validation boundaries and
[evaluation](EVALUATION.md) for the measured fixture results.

## Two-minute walkthrough

Start the local server and open its printed URL on the same computer. The
built-in invoice example runs with Offline rules and needs no API key.
[Quick start offline](GETTING_STARTED.md#quick-start-offline)

1. Select **Try example**, then click a numbered line reference to highlight its
   source. Show the approval threshold question and the provisional plan.
2. Answer with `EUR 1,000` and select **Save answer and regenerate**.
3. Expand **Import a new revision** under **Source** and select **Use example
   revision**. Show the new EUR 2,000 threshold, the superseded answer, the
   retained requirement ID, and the affected tasks in **Changes**.
4. Select **Download JSON** to export the revised plan with its source evidence.
