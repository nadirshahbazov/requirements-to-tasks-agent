# Setup guide

Run Requirements-to-Tasks Agent on your computer with the default Offline rules.

## Quick start offline

Install Git, Python 3.12, and uv. Offline rules require no API key. [Git](https://git-scm.com/downloads) · [Python](https://www.python.org/downloads/) · [uv](https://docs.astral.sh/uv/getting-started/installation/)

1. **Download and install.** Run these commands in a terminal.

   ```sh
   git clone https://github.com/nadirshahbazov/requirements-to-tasks-agent.git
   cd requirements-to-tasks-agent
   uv sync --frozen --no-dev
   ```

2. **Start the local server.**

   ```sh
   uv run --frozen --no-dev requirements-agent serve --host 127.0.0.1 --port 8000
   ```

   Wait for `Uvicorn running on http://127.0.0.1:8000`. Keep that terminal open
   while you use the app. Press **Ctrl+C** there to stop it.

3. **Open the app on the same computer.** Enter `http://127.0.0.1:8000` in your
   browser. The page shows **Offline rules** with the default settings. Select
   **Try example** to see the first invoice plan, or paste your own text and
   choose **Offline rules** under **Planning mode**.

### If the page does not open

Check that the server terminal is still running and that its printed address
matches your browser address. `127.0.0.1` means the machine running the browser.
If you started the server remotely, use a browser there or run the setup on
your computer.

If the terminal reports that port 8000 is in use, start the app on another free
port and use that port in the browser.

```sh
uv run --frozen --no-dev requirements-agent serve --host 127.0.0.1 --port 8766
```

With that command, open `http://127.0.0.1:8766` after the startup line appears.
For a connection check, add `/healthz` to the address shown in the terminal.
The running app returns `{"status":"ok"}`.

## Example walkthrough

1. Select **Try example**. The provisional plan has an open approval threshold
   and reporting target. Click a line reference to highlight the supporting text.
2. Answer the threshold question with `EUR 1,000` and select **Save answer and
   regenerate**. The plan retains the answer as evidence.
3. Under **Source**, expand **Import a new revision** and select **Use example
   revision**. **Changes** shows the new EUR 2,000 threshold, the superseded
   answer, and the added audit export requirement.
4. Select **Download JSON**, **Markdown**, or **Task CSV** for the revised plan.

## Command line and API

Run the demo from a terminal to write the sample plans without starting a server.

```sh
uv run --frozen --no-dev requirements-agent demo --output-dir ./demo-output
```

```sh
uv run --frozen --no-dev requirements-agent analyze examples/invoice_approval_v1.md --provider demo --output ./plan.json
uv run --frozen --no-dev requirements-agent validate ./plan.json --source examples/invoice_approval_v1.md
uv run --frozen --no-dev requirements-agent answer ./plan.json --answers examples/clarification_answers.json --output ./answered.json
uv run --frozen --no-dev requirements-agent revise ./answered.json --source examples/invoice_approval_v2.md --output ./revised.json
uv run --frozen --no-dev requirements-agent export ./revised.json --format md --output ./plan.md
```

Run `uv run --frozen --no-dev requirements-agent --help` for commands and
`--help` on a subcommand for its options. CLI exports use UTF-8 on stdout and
in files. Add `/docs` to the running server address for its OpenAPI
documentation.

## Docker

```sh
docker compose up --build
```

Compose publishes to `http://127.0.0.1:8000`. Set `HOST_PORT` to change the
published port. If you run the three portfolio apps together, you can use port
8000 for CSV, 8001 for requirements, and 8002 for SQL on the same computer.
Use `--port` for the CLI server or `HOST_PORT` for Compose, and open the matching
address in your browser.

## Live AI

Configure `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL` and,
when required, `LLM_API_KEY` in the server process environment. Choose a model
supported by your provider. Keep the key out of browser forms. See
[provider setup and verification](PROVIDERS.md).

## Developer checks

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
browser dependencies are missing. See [contributing](../CONTRIBUTING.md) for the
container smoke command.
