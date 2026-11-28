# Delivery report

Version `v0.1.0`. Verified application code commit `7ddb56de908926bdca2d90cfc4311091a3e92287`.
See [evaluation](EVALUATION.md) for the fixture methodology and specific results.

| Requirement | Workflow | Implementation under `src/requirements_to_tasks_agent/` | Verification | Observed result |
| --- | --- | --- | --- | --- |
| C 01–17, 27–30 | Input, spans, ambiguity, exclusions and safe exports | `ingestion.py, source_spans.py, offline_planner.py, exports.py` | Independent fixture cases and browser evidence | Passed |
| C 18–21, 26 | Invalid model results, evidence and reference rejection, graph cycles and budget | `live_planner.py, validation.py, provider.py` | Negative controlled-transport and graph cases | Passed |
| C 22–25 | Stable identity, revision impact, exact answers and supersession | `identity.py, change_impact.py, clarifications.py` | Independent fixture cases and clarification/revision browser path | Passed |
| C §11–12 | Shared API/CLI workflow, local storage, JSON/Markdown/CSV | `app.py, cli.py, storage.py, static/app.js` | Command integration, Chromium and installed wheel | Passed |
| A §§4, 7–8 | Reproducible distribution and ordinary quality checks | `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml` | Frozen dependencies, Ruff, pytest, sdist/wheel and fresh wheel install | Passed |
| A §§5, 7 | Real provider adapter and response validation | `provider.py` | Controlled compatible HTTP responses and errors | Passed with simulated transport |
| A §§4, 10 | Local container packaging | `Dockerfile`, `compose.yaml`, `scripts/container-smoke.sh` | Nonroot startup, health, domain API, demo and shutdown | Passed |
| A §§9–10 | Public repository and versioned release | GitHub | Creation, push, public clone, Actions and release publication | See the [repository](https://github.com/nadirshahbazov/requirements-to-tasks-agent), [workflow](https://github.com/nadirshahbazov/requirements-to-tasks-agent/actions/workflows/ci.yml) and [release](https://github.com/nadirshahbazov/requirements-to-tasks-agent/releases/tag/v0.1.0). |

## Observed checks

- Offline core: passed with synthetic data.
- Pytest: 65 of 65 passed, including 3 Chromium workflows. Browser tests used real Chromium against a locally running server.
- Evaluation: 30 of 30 labelled cases. Recorded results apply to the supported fixture scope.
- Ruff lint and formatting: passed.
- Distribution: built a wheel and source distribution. Installed the wheel into a clean
  virtual environment outside the checkout and exercised its demo, a fresh input,
  health endpoint, packaged browser assets and OpenAPI schema.
- Clean source checkout: Passed in a fresh clone of the local Git repository. Public-clone evidence is recorded in the release notes.
- Docker: Passed. The Docker build used a trusted CA supplied as a BuildKit
  secret because this environment's HTTPS proxy uses an additional trust root.
- Live provider: not run — no authorized provider available.
- GitHub Actions: See the [CI run history](https://github.com/nadirshahbazov/requirements-to-tasks-agent/actions/workflows/ci.yml) for commit-level results.
- Secret review: Gitleaks and inspection of tracked paths. Synthetic examples and
  screenshots are the only application data included.

The local web server is intended for loopback use. See the
[implementation specification](IMPLEMENTATION_SPEC.md) for limits and
[provider documentation](PROVIDERS.md) for live data handling.
