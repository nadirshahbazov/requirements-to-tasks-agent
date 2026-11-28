# Requirements-to-Tasks Agent

Requirements-to-Tasks Agent turns a text or Markdown specification into source-linked requirements, questions, stories, acceptance criteria and a task plan. It tracks which decisions and tasks change across revisions.

![Requirements-to-Tasks Agent showing the built-in example](docs/screenshots/workflow.png)

## Start in offline mode

Install Python 3.12 and [uv](https://docs.astral.sh/uv/), then run from this repository.

```sh
uv sync --frozen
uv run requirements-agent serve --host 127.0.0.1 --port 8000
```

Open [the local application](http://127.0.0.1:8000). The default **Offline rules**
mode uses deterministic logic and requires no API key. **Live AI** is optional.

Select **Try example** to import an invoice-approval specification. The first plan
keeps the approval threshold and reporting target open. Enter a clarification and
regenerate to see its evidence. Import `examples/invoice_approval_v2.md` as a revision
to see the new EUR 2,000 threshold, the earlier answer in history and the added audit
export requirement.

For a command-line demonstration that writes no data to the server:

```sh
uv run requirements-agent demo --output-dir ./demo-output
```

## CLI and HTTP

```sh
uv run requirements-agent analyze examples/invoice_approval_v1.md --provider demo --output ./plan.json
uv run requirements-agent validate ./plan.json --source examples/invoice_approval_v1.md
uv run requirements-agent answer ./plan.json --answers examples/clarification_answers.json --output ./answered.json
uv run requirements-agent revise ./answered.json --source examples/invoice_approval_v2.md --output ./revised.json
uv run requirements-agent export ./revised.json --format md --output ./plan.md
```

Run `uv run requirements-agent --help` for commands and `--help` on a subcommand for
its options. CLI exports use UTF-8 on stdout and in files. The running app provides [local OpenAPI documentation](http://127.0.0.1:8000/docs)
and [health](http://127.0.0.1:8000/healthz).

For a reusable assistant procedure, see the [Skill Scout acceptance criteria example](https://github.com/nadirshahbazov/skill-scout/tree/main/examples/skills/draft-acceptance-criteria).

## Docker

```sh
docker compose up --build
```

Compose publishes to loopback on port 8000. If running all three portfolio
apps together, keep the CSV agent on 8000, use 8001 for requirements, and
8002 for SQL. Pass `--port` to the CLI or set `HOST_PORT` for Compose.

## Live AI

Configure `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL` and,
when required, `LLM_API_KEY` in the server process environment. Choose a model
supported by your provider. Keep the key out of browser forms. See
[provider setup and verification](docs/PROVIDERS.md).

## Supported inputs and limits

Accepts UTF-8 text and Markdown, up to 256 KiB, 60,000 Unicode characters,
2,000 lines and 100 requirements. Offline rules recognize explicit requirement
labels, bullets and documented English/German obligation forms. Unresolved values
produce a provisional plan. A ready plan passes structural checks and has no
recorded blockers. Business interpretation still requires human judgment.

JSON includes normalized source, revision and identity information. It is intended
for exact interchange and CLI continuation. Markdown is readable review output.
Spreadsheet CSV neutralizes unsafe text prefixes. Treat saved exports as source data.

## Kurz auf Deutsch

Die Anwendung erzeugt aus Textanforderungen einen nachvollziehbaren Aufgabenplan.
Quellenstellen, offene Fragen und Änderungen zwischen Versionen bleiben sichtbar.
Der Offline-Modus benötigt keinen API-Schlüssel.

## Verification and design

```sh
uv sync --frozen --group dev
uv run playwright install chromium
uv run ruff check .
uv run ruff format --check .
uv run pytest
uv run python evals/run.py
uv build
```

On Linux, add `--with-deps` to the Playwright install command when system
browser dependencies are missing. See [contributing](CONTRIBUTING.md) for the
container smoke command.

[Architecture](docs/ARCHITECTURE.md) · [Evaluation](docs/EVALUATION.md) ·
[Delivery report](docs/DELIVERY_REPORT.md) · [Specification](docs/IMPLEMENTATION_SPEC.md) ·
[Demo script](docs/PORTFOLIO.md) · [data model](docs/DATA_MODEL.md)

The independent MIT-licensed implementation draws inspiration from [Claude Task Master](https://github.com/eyaltoledano/claude-task-master).
