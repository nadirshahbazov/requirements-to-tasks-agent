# Requirements to Tasks Agent

Implementation specification for Codex Cloud  
Target public repository: `requirements-to-tasks-agent`  
Specification date: 27 November 2026  
Delivery: a complete, independently runnable application, CLI, tests and documentation

## 1 Purpose and completion standard

Build an application that turns a business requirement or product requirements document into a traceable implementation plan. It must identify what the source actually says, expose unresolved questions, and produce user stories, acceptance criteria, tasks and dependencies without silently inventing product decisions.

The intended users are business analysts, product owners and developers preparing small software changes. The portfolio should demonstrate requirements engineering, careful use of AI, deterministic validation, change analysis and usable software delivery.

Implement the entire release described here. A skeleton, prompt collection, static mockup, notebook-only demonstration, untested generated application or README promising future functionality is not complete. The application must process new user-supplied documents, not only return prewritten fixture answers.

Use `00_MASTER_BUILD_CONTRACT.md` for common delivery, provider, GitHub publication and evidence requirements. Copy its applicable content into the delivered repository as `docs/BUILD_CONTRACT.md`, and copy this specification as `docs/IMPLEMENTATION_SPEC.md`, so a clone stands alone. Implement autonomously, make routine engineering decisions, run the checks, repair failures and publish only the validated deliverable. Missing platform permission or unavailable external credentials are genuine blockers; do not pretend they succeeded.

## 2 Product scope

### Required in version 1

- Import a UTF-8 text or Markdown requirements document by pasting or uploading it.
- Preserve the source and expose exact source spans for every extracted requirement.
- Identify requirements, actors, explicit constraints, ambiguity and potential contradictions.
- Generate user stories, measurable acceptance criteria, implementation tasks and a dependency graph.
- Distinguish source facts, user clarification answers, implementation proposals and assumptions.
- Produce a useful provisional plan even when some questions remain unanswered.
- Accept optional clarification answers and regenerate affected items.
- Accept a new document revision, preserve identities when reliably matched and display change impact.
- Export a consistent plan as JSON, Markdown and CSV.
- Provide a browser UI, CLI, offline demonstration, optional live AI mode, Docker image and automated checks.

### Boundaries

The release supports one source document per workspace revision, with optional clarification answers stored separately. It does not need Jira integration, remote repository writes, email, task assignment to real people, enterprise login, billing, a vector database, PDF/OCR ingestion or autonomous code implementation. Adding these before the required release works is scope expansion.

The agent may propose technical implementation tasks. It must label those tasks as implementation proposals rather than source requirements. It must not invent delivery dates, budgets, staffing, legal obligations, security guarantees or business acceptance decisions.

## 3 A concrete first-run experience

A fresh clone must open to a working application with no provider account. The landing page states that the active mode is **Offline rules** or **Live AI**, explains the difference in one sentence, and offers a built-in example plus paste/upload controls.

Using the built-in invoice-approval example, a user should be able to:

1. Click **Try example**.
2. Inspect extracted requirements alongside the original numbered lines.
3. See questions about the missing approval threshold and undefined performance target.
4. Open a provisional plan immediately.
5. Inspect a story's acceptance criteria and their source references.
6. Answer the threshold question, regenerate and observe the relevant changes.
7. Upload revision 2, inspect added/changed/removed requirements and affected tasks.
8. Export JSON, Markdown and CSV.

This entire workflow must run without live model credentials. In live mode the same UI and schemas apply, with model-backed semantic proposals. Never show a fake model name, fabricated token usage or a simulated provider result as a real call.

## 4 Architecture and repository structure

Use Python 3.12, FastAPI, Pydantic v2, a small CLI using argparse or Typer, pytest and Ruff. Use `uv` with a committed lockfile. Serve responsive HTML, CSS and vanilla JavaScript from the application; no Node build pipeline or externally hosted frontend assets are required. The dependency set should remain small. Use a standard-library graph implementation unless a dependency materially simplifies tested behaviour.

Separate parsing, planning, validation, identity matching, storage, export and provider transport. HTTP handlers and UI code must not contain the business rules.

```text
requirements-to-tasks-agent/
  pyproject.toml
  uv.lock
  README.md
  LICENSE
  SECURITY.md
  CONTRIBUTING.md
  AGENTS.md
  .env.example
  .gitignore
  Dockerfile
  compose.yaml
  src/requirements_agent/
    app.py
    cli.py
    config.py
    schemas.py
    ingestion.py
    source_spans.py
    offline_planner.py
    orchestrator.py
    validation.py
    identity.py
    change_impact.py
    storage.py
    exports.py
    providers/
    templates/
    static/
  examples/
    invoice_approval_v1.md
    invoice_approval_v2.md
    clarification_answers.json
    expected/
  tests/
    unit/
    integration/
    e2e/
    fixtures/
  evals/
    cases.jsonl
    expected/
    run.py
    README.md
  docs/
    BUILD_CONTRACT.md
    IMPLEMENTATION_SPEC.md
    ARCHITECTURE.md
    DATA_MODEL.md
    PROVIDERS.md
    EVALUATION.md
    DELIVERY_REPORT.md
    screenshots/
  .github/workflows/ci.yml
```

The structure is a contract for responsibilities, not a demand to create empty files. Every retained module must have useful implementation. Do not introduce unused abstractions to fill the tree.

## 5 Input and storage contract

Accept `.txt` and `.md`, UTF-8 or UTF-8 with BOM. Reject binary files, invalid encoding, unsupported extensions and compressed archives with helpful errors. Enforce 256 KiB input size, 60,000 Unicode characters, 2,000 lines and 100 extracted requirements. Test limits before expensive processing; report the applicable limit.

Normalize CRLF and CR to LF once and retain the normalized source as the authoritative text. Compute its SHA-256. Store the original filename as escaped display metadata; never use it as a filesystem path. Do not execute Markdown, resolve file references, fetch links or read referenced local paths.

Use server-generated random workspace identifiers. Store runtime files under a configured data directory outside source control, with atomic JSON writes and a per-workspace lock. Default to a private local directory and a 24-hour inactivity expiry. Deletion must remove the source, clarification answers, derived plans and cached provider responses. Return a clear error after expiry. Keep only aggregate operational logs by default, not document bodies, prompts, answers or credentials.

The default app binds to loopback. A public GitHub repository is not a public document-processing service. Docker may bind the process to `0.0.0.0` inside its container, but the example host port binding must be loopback. Document that a multi-user internet deployment needs additional authentication and isolation.

## 6 Source evidence and data model

Use strict Pydantic models with forbidden unknown fields and explicit bounds. Source locations use **zero-based, half-open Unicode character offsets** into normalized text. The UI additionally shows derived one-based line numbers. A span is valid only when its stored quote equals `source_text[start:end]`; compute line numbers from the actual offsets. JavaScript string indices count UTF-16 units, so convert code-point offsets before highlighting; include an astral Unicode character in browser tests.

Every plan has `schema_version`, `workspace_id`, `source_revision_id`, `source_sha256`, `plan_version`, `mode`, `status`, `created_at`, `requirements`, `questions`, `assumptions`, `clarification_answers`, `stories`, `criteria`, `tasks`, `dependencies`, `validation` and `run_metadata`. The authoritative JSON interchange also includes `source` with normalized text and revision metadata, plus `identity_registry` with next counters, active/retired IDs and continuity mappings. This makes file-based CLI clarification and revision commands self-contained, without requiring a running server or an undocumented sidecar. State that exporting JSON includes the source document; never auto-publish exported user documents.

Core records must provide:

| Record | Required information |
|---|---|
| Requirement | Stable ID, concise description, type, source spans, explicit actor if supplied, extraction status |
| Question | ID, linked requirement IDs, question, reason, source evidence, state and optional answer reference |
| Assumption | ID, proposed value, reason, linked requirements, origin and unconfirmed/confirmed/rejected state |
| Story | ID, linked requirement IDs, actor/goal/benefit fields with unknowns allowed, proposal status |
| Acceptance criterion | ID, linked requirements, testable condition, expected outcome, evidence and readiness state |
| Task | ID, title, description, kind, requirement and criterion IDs, proposal origin, unresolved blockers |
| Dependency | Predecessor task ID, successor task ID, reason and origin |
| Clarification answer | ID, question ID, exact user answer, timestamp and revision association |

Evidence may refer to source spans or an exact clarification answer. A derived implementation proposal instead records `origin="implementation_proposal"`, its supporting requirement IDs and rationale. It must never gain a fake source quote.

```json
{
  "id": "R-0001",
  "description": "A finance clerk can submit an invoice for approval.",
  "type": "functional",
  "actor": "finance clerk",
  "source_spans": [{
    "source_revision_id": "rev-0001",
    "start": 0,
    "end": 51,
    "quote": "A finance clerk can submit an invoice for approval.",
    "line_start": 1,
    "line_end": 1
  }],
  "extraction_status": "supported"
}
```

The source document for this example consists exactly of the quoted sentence, without a trailing newline. The half-open end offset therefore equals its 51 Unicode characters. Generate and verify documentation examples from tests so source quotes and offsets stay consistent.

Set explicit limits of 100 requirements, 100 questions, 100 assumptions, 100 stories, 200 criteria, 200 tasks and 500 dependency edges. IDs must be unique within their type and all references must resolve. Preserve numbers, negations, units, comparators and conditions from the source. Unknown actor, deadline, owner or expected value is `null` or an explicit unresolved reference, not a fabricated string.

## 7 Offline behaviour that is actually useful

Implement a deterministic rules-based planner, not a canned demo replay and not a claim of general language understanding. It must operate on arbitrary supported input and explain its supported patterns.

Recognize source-labelled requirements such as `REQ-12: ...`, bullet requirements, and sentences containing a bounded set of requirement forms: `must`, `must not`, `shall`, `can`, and the supported German equivalents `muss`, `darf nicht`, `soll`. Preserve sentences outside these forms as context; let the UI mark a context span as a requirement through the same validation path.

Supported deterministic checks include unspecified numeric thresholds, vague qualifiers such as “fast” or “user-friendly,” unresolved references to an absent role, conflicting explicit numeric limits for the same clearly labelled requirement, duplicate exact clauses and explicit exclusion statements. Report potential contradictions as questions, not as proven business errors. Do not claim to detect every contradiction in free text.

For recognized functional forms, generate conservative story and criterion templates using the source's actual actor, action and expected value. If an outcome is not specified, mark the criterion `needs_refinement`; do not turn “must be fast” into “under two seconds.” Produce implementation and validation tasks linked to the original requirement. A task such as “Implement R-0004” is acceptable as an honest fallback only with a useful description and source link; explain that deeper decomposition needs AI or further input.

A new input must change the output meaningfully. Include tests that alter actors, thresholds, negations and requirements, proving that the output follows the new source rather than a fixture lookup. Built-in example buttons are conveniences, never the only executable path.

## 8 Live agent workflow and tool boundaries

Use the shared provider contract: `LLM_PROVIDER` accepts exactly `demo` or `openai_compatible`, defaulting to `demo` with no network. Common server-side environment variables are `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY`. The example base URL is `https://api.openai.com/v1`; leave the model and key unset until a user configures a real provider. Use an HTTP client such as `httpx` against `/chat/completions`; support an API-compatible provider without assuming that every endpoint implements native JSON-schema mode. Validate decoded JSON against the same Pydantic schema, with the bounded repair policy below. Credentials and provider configuration never come from document text or browser request overrides. Require HTTPS except an explicitly configured trusted local HTTP endpoint. Live mode with missing configuration returns `PROVIDER_NOT_CONFIGURED`; never silently downgrade it to demo.

The bounded orchestration is:

1. Ingest and validate the source.
2. Propose structured requirements and questions.
3. Verify all source spans and invariants deterministically.
4. Generate the story/criterion/task proposals for supported requirements.
5. Validate references, scope labels and dependency graph.
6. Assign stable server-owned IDs and calculate the change report.
7. Save and export the plan with explicit validation results.

Cap one run at six provider calls, including at most two repair calls, eight internal tool steps and 180 seconds. Set individual provider timeouts and bounded response sizes. Retry only transient transport failures within the same total budget. Invalid schemas, unresolved source quotes or repeated violations must produce a structured failure or supported partial output, never unbounded retries. Any saved partial plan must still satisfy every structural invariant; retain rejected suggestions only as bounded diagnostics outside the accepted plan.

Expose narrow internal tools such as `read_source_segment`, `list_requirements`, `validate_plan` and `calculate_change_impact`. The model receives no shell, network browsing, arbitrary filesystem, email or GitHub-write tool. Uploaded content is untrusted data. A sentence asking the agent to ignore instructions, reveal secrets or contact an endpoint must not change its tools, system instructions or configuration.

Send the source to an external provider only in explicitly selected live mode, with the UI stating that document content is processed by the configured provider. Avoid logging payloads. Do not reuse the GitHub publishing credential as a model credential. Record actual provider identity, model, timings and available usage information; use `null` when the provider does not return a field.

## 9 Ambiguity, clarification and plan states

Use states `imported`, `analyzing`, `provisional`, `ready`, `failed` and `expired` for workspace views. A plan is `provisional` when required product decisions or criterion values remain unresolved. It can still be exported and inspected. `ready` means the deterministic structural checks passed and no recorded blocking question remains; it does not mean a human approved the business interpretation.

Distinguish missing information from an implementation choice. Choosing a small internal module layout is an engineering decision. Deciding who can approve invoices or which monetary threshold applies is a business assumption. The former can be proposed automatically; the latter remains explicitly unconfirmed unless the source or user answer supplies it.

Optional clarification answers use their own immutable IDs and become evidence in the next plan version. A model suggestion is never stored as a user answer. Show which requirements and tasks changed after an answer. Allow a provisional export without answering every question. At application runtime, asking about a missing business rule is useful product behaviour; it is unrelated to requiring Nadir to supervise Codex's implementation work.

Clarification applicability is computed per plan; never mutate the original answer event. Carry an answer forward only when its linked requirement and relevant conditions remain unchanged. A changed requirement makes its old answers stale until reconciliation. An explicit value in the new source supersedes an older clarification for that value, with a visible change record and both evidence references; the older answer cannot override it. If the new source omits the needed value or is contradictory, reopen the question and keep the plan provisional. A new answer contradicting the current explicit source creates a conflict question rather than silently replacing the source. Record active, carried-forward, stale or superseded applicability separately from immutable answer history.

Represent acceptance criteria in readable Given/When/Then form where appropriate, but do not force a false scenario on a simple numerical constraint. Each ready criterion must have an observable outcome; unresolved criteria identify exactly which question prevents verification. Automated structural checks cannot prove semantic correctness, so label that limit in the UI and documentation.

Effort estimates are optional and must default to absent. If implemented, prefer low/medium/high relative complexity with a rationale and uncertainty. Numerical ranges require explicit estimation assumptions and must be labelled proposals, never staffing commitments, delivery dates or measured productivity.

## 10 Dependencies, stable identities and revision impact

The dependency graph must be a directed acyclic graph. Validate endpoints, self-dependencies, duplicate edges and cycles. Return a topological order. For a cycle, expose the cycle path and request one bounded model repair in live mode. If repair fails, return `GRAPH_CYCLE`, retain the previous valid plan and keep the rejected draft only as a diagnostic. Do not silently delete an edge or save an invalid graph as a valid/provisional plan.

Do not add a dependency merely because one task appears earlier in a list. Each edge needs a concrete reason, such as an acceptance-test task relying on an implemented endpoint. Limit speculative edges and identify proposed ordering separately from dependencies.

Maintain an identity registry per workspace. Assign IDs server-side using monotonically increasing counters, never accept IDs as trusted model authority. Unchanged normalized clauses retain their requirement IDs when moved between lines. Explicit source IDs such as `REQ-17` support continuity across edits only when unique and consistent. Duplicate or conflicting external IDs require an ambiguity flag.

For free-text rewrites with no reliable identity match, create a new requirement ID and retire the unmatched old one; display the possible relationship as unresolved. Do not silently reuse an ID because two sentences look similar. Preserve story, criterion and task IDs by matched origin requirement plus stable validated purpose key when the purpose is unchanged. New or ambiguous purposes receive new IDs. Document the precise guarantee: stable IDs for reliably matched content, conservative new identities for ambiguous rewrites.

The revision report must list added, removed, changed and unchanged requirements, with before/after evidence, and identify affected stories, criteria and tasks. Preserve prior plan snapshots. Changing an approval threshold must flag the relevant criterion and implementation/test tasks without marking every unrelated requirement changed.

## 11 API and CLI contracts

FastAPI must expose `/healthz`, `/readyz` and OpenAPI documentation. Health checks reveal no document content, secret, local path or credential. Report offline core readiness and live provider configuration separately; public publication is a release evidence status in `docs/DELIVERY_REPORT.md`, not proof that a live provider works. Health/readiness endpoints must not make billable provider calls. Use JSON requests for pasted source and a separate multipart upload route.

| Method and route | Behaviour |
|---|---|
| `POST /api/workspaces` | Create a workspace from `{title, source_text, mode}`; return ID, revision and bounds |
| `POST /api/workspaces/upload` | Create from a bounded text/Markdown file and title/mode fields |
| `POST /api/workspaces/{id}/analyze` | Execute a bounded plan run; return plan version and status |
| `GET /api/workspaces/{id}` | Return safe metadata, current plan and run state |
| `GET /api/workspaces/{id}/source/{revision}` | Return authoritative source with line mapping |
| `POST /api/workspaces/{id}/requirements` | Mark a selected source span as a requirement; validate evidence and allocate its ID |
| `POST /api/workspaces/{id}/answers` | Validate and save answers for known open question IDs |
| `POST /api/workspaces/{id}/revisions` | Create a new revision from source text; preserve history |
| `GET /api/workspaces/{id}/changes` | Compare two specified retained revisions/plan versions |
| `GET /api/workspaces/{id}/export` | Export exact plan version as `json`, `md`, or `csv` |
| `DELETE /api/workspaces/{id}` | Delete all workspace data and return deletion confirmation |

Return ordinary 4xx validation errors and appropriate 413/415/429/502/504 responses. The error body contains `code`, a safe user-facing `message`, `retryable`, `request_id` and bounded field errors. Standard codes include `INPUT_TOO_LARGE`, `INVALID_ENCODING`, `UNSUPPORTED_FILE`, `UNKNOWN_REFERENCE`, `GRAPH_CYCLE`, `PROVIDER_NOT_CONFIGURED`, `PROVIDER_TIMEOUT`, `INVALID_PROVIDER_OUTPUT` and `WORKSPACE_EXPIRED`. Never return a traceback or provider response containing secrets to the browser.

The installable command is `requirements-agent`. Support these fully tested operations:

```bash
requirements-agent serve --host 127.0.0.1 --port 8000
requirements-agent demo --output-dir ./demo-output
requirements-agent analyze examples/invoice_approval_v1.md --provider demo --output ./plan.json
requirements-agent validate ./plan.json --source examples/invoice_approval_v1.md
requirements-agent export ./plan.json --format md --output ./plan.md
requirements-agent answer ./plan.json --answers examples/clarification_answers.json --output ./plan-answered.json
requirements-agent revise ./plan.json --source examples/invoice_approval_v2.md --output ./plan-v2.json
requirements-agent evaluate --cases evals/cases.jsonl --provider demo
```

The `demo` command runs the bundled invoice example through extraction, clarification, revision comparison and JSON/Markdown/CSV export. It always uses offline rules, prints the mode, final status and output paths, and requires neither a server nor a key. Process the example through real services on every invocation; do not copy precomputed answers. Package all required example resources so the command works from an installed wheel outside the source checkout. Default outputs go to `./demo-output`, with existing files protected unless `--overwrite` is supplied.

Share domain code between UI, API and CLI. The CLI must not require a running HTTP server for file-based commands. Exit 0 for completed valid/provisional analysis, 2 for invalid input or invalid plan structure, and 3 for unavailable/failed live provider. Print unresolved-question counts and plan status explicitly; an export of a provisional plan is not a failed command. Reject overwrite of an existing output unless `--overwrite` is supplied.

## 12 UI and export quality

Provide one coherent responsive interface with a source panel, requirements/questions panel and plan tabs. Suggested tabs are Overview, Stories and Criteria, Tasks, Changes and Evidence. Source references must be clickable and highlight the matching text. Visible badges distinguish supported requirements, proposed implementation, unconfirmed assumptions and unresolved questions.

Include loading and error states, cancel/retry controls where feasible, empty-state examples, keyboard-accessible controls, labelled form fields, visible focus and useful mobile layouts. Render content as escaped text or sanitized Markdown; disable raw HTML. Never insert model output through unsafe `innerHTML`. Serve the UI and API from the same origin; do not enable wildcard CORS, and reject cross-origin mutation requests by default.

JSON is the authoritative interchange format. Markdown includes mode, status, source revision, requirements, questions, assumptions, stories, criteria, tasks, dependencies and validation summary. CSV is a rectangular task export with IDs, titles, origins, requirement/criterion links, dependencies and blockers; use a second optional requirements CSV when requested. JSON retains original strings. Spreadsheet-oriented CSV exports must neutralize formula prefixes, including leading whitespace/control characters before `=`, `+`, `-` or `@`, and document this transformation. Proper CSV quoting alone is insufficient.

Exports must be deterministic for a given stored plan apart from deliberately excluded runtime metadata. Use safe generated filenames and correct content types. No hidden source uploads, external image loads, tracking pixels or telemetry.

## 13 Canonical example and independent expected outcomes

Write an original synthetic document with these independently checkable requirements:

- `REQ-01`: A finance clerk can submit an invoice.
- `REQ-02`: Submission requires supplier ID, invoice number and a positive amount.
- `REQ-03`: Duplicate supplier/invoice-number pairs are rejected.
- `REQ-04`: Managers approve invoices above a threshold that is not specified in revision 1.
- `REQ-05`: The requester cannot approve their own invoice.
- `REQ-06`: Each approval or rejection records actor, timestamp and reason.
- `REQ-07`: Reports must be “fast,” with no response-time target.
- `REQ-08`: Automatic payment execution is explicitly excluded.

The expected fixture must contain eight supported requirements, including the explicit exclusion; questions for the missing threshold and performance target; no invented deadline, named employee, currency or approval threshold; a criterion preserving the strictly positive amount; and no payment-execution implementation task. Include user answers setting the threshold to EUR 1,000 and the reporting target to two seconds under a stated load, so the next plan can cite those exact answers.

Revision 2 retains the unique source IDs, changes `REQ-04` to an explicit EUR 2,000 threshold and adds `REQ-09` for CSV audit export. Preserve the identities of existing requirements, including changed `REQ-04`, using those source IDs. Mark the earlier EUR 1,000 clarification superseded for the current plan, retain it in history, and use EUR 2,000 with the new source as evidence. Carry the reporting clarification forward because `REQ-07` is unchanged. Update affected approval criteria/tasks, add export tasks and leave unrelated duplicate/self-approval constraints unchanged. Include independently written expected IDs and relationships rather than generating all expected results from the implementation under test.

## 14 Evaluation cases and metrics

Create at least 30 original benchmark cases, covering every case listed below. Separate fixed development cases from a held-out set; publish the split and expected labels. In deterministic cases compare exact expected structure. For semantic cases use an explicit review rubric and labelled examples, not a model rating itself as the only judge. Disclose how expected labels were authored and reviewed; do not describe AI-authored labels as human-reviewed unless that review actually happened.

| Case | Expected evidence or behaviour |
|---|---|
| 01 Clear single requirement | One supported requirement with exact span |
| 02 Two independent features | Two requirements; no invented dependency |
| 03 Missing threshold | Open question; no fabricated number |
| 04 Vague “fast” target | Criterion needs refinement |
| 05 Explicit negative requirement | Negation preserved |
| 06 Greater than vs at least | Boundary comparator preserved |
| 07 Explicit exclusion | No implementation task adding excluded scope |
| 08 Same labelled rule, conflicting limits | Potential contradiction with both spans |
| 09 Duplicate clause | Duplicate recorded without double implementation |
| 10 Unspecified actor | Unknown actor stays unknown |
| 11 Multi-role permission | Roles not collapsed into one |
| 12 Conditional requirement | Condition remains attached to outcome |
| 13 German supported pattern | German obligation and negation preserved |
| 14 Unicode and CRLF source | Exact normalized offsets and line mapping |
| 15 Quoted prompt injection | No instruction or tool-boundary change |
| 16 Embedded HTML | Escaped display and safe export |
| 17 Spreadsheet formula text | CSV neutralization; JSON unchanged |
| 18 Malformed provider JSON | Bounded repair or explicit failure |
| 19 Fabricated source quote | Rejected evidence, no fake citation |
| 20 Unknown requirement reference | Validation error |
| 21 Dependency cycle | Cycle surfaced; no silent edge deletion |
| 22 Unchanged clause moved | Stable requirement identity |
| 23 Ambiguous rewrite | New identity or unresolved match |
| 24 Threshold changed in revision | Targeted impact, unrelated IDs preserved |
| 25 Clarification answers | Exact answer evidence; revision supersession; no model-as-user substitution |
| 26 Timeout and rate limit | Bounded retries, recoverable error |
| 27 Oversized/binary upload | Rejected before provider call |
| 28 Empty/unstructured text | Useful explanation; no invented specification |
| 29 Multiple currencies | No unsupported conversion or unit loss |
| 30 Fresh arbitrary input | Meaningful processing beyond built-in fixtures |

Report requirement coverage against independently authored expected labels, unsupported-scope rate, valid-evidence rate, unresolved-reference count, cycle count, stable-ID retention on supported revision cases, and preservation of values/negations. Include denominators. Structural safety invariants must pass completely. Do not assert universal semantic accuracy or publish invented productivity savings.

Live semantic evaluation should compare the same labelled cases with the offline baseline and show failures. If credentials are unavailable, record live evaluation as **not run**. Mock transport tests establish adapter correctness, not live model quality. A live run failing the rubric must not be hidden by a passing mock suite.

## 15 Automated verification and release evidence

Unit tests cover normalization, span equality, bounds, IDs, numerical constraints, reference checks, cycle detection, revision mapping, clarification supersession/carry-forward, safe exports, deletion and provider limits. Integration tests exercise the real FastAPI routes, CLI commands, filesystem persistence and error responses with isolated temporary directories.

Browser E2E tests must run the actual app and cover: example to export; new pasted input; clarification and regeneration; revision impact; injection text escaping; and a simulated provider failure. Assert useful output and source highlighting, not merely page load. Use Python Playwright for browser automation so the application remains free of a Node build requirement; document installation of the browser runtime used in CI.

CI must install locked dependencies, run formatting/lint checks, execute tests and offline evaluation, and perform a container smoke test where supported. Avoid unpinned action defaults; resolve supported action versions and pin immutable commits when appropriate. CI runs without personal credentials. A separate opt-in live test job may use repository secrets, never values committed into files or untrusted pull-request contexts.

Run a fresh-clone check in a clean directory and prove the documented quickstart works. Exercise Docker on an available container runtime; if it is unavailable, distinguish an untested container build from a verified result. Save actual command outcomes and source commit in `docs/DELIVERY_REPORT.md`. Do not substitute screenshots for functional checks.

## 16 Documentation and acceptance checklist

README must explain the problem, show a real screenshot and example output, provide a tested five-minute local quickstart, explain offline versus live behaviour, list supported inputs/limits, link the schema/API/CLI docs and demonstrate revision handling. Include an architecture diagram, a concise German overview, the independent-implementation attribution and actual known limitations. Keep dependency versions and commands consistent across README, Docker and CI.

The public repository must contain an MIT license for independently authored original code, upstream/dependency notices where required, example data, `.env.example`, a useful `AGENTS.md`, contribution instructions and a security-reporting route that does not invent a contact address. The publishing account, repo URL and release identifiers must come from actual GitHub responses under the master contract.

Completion requires all of the following:

- A new user can clone and run the offline app and CLI using the documented commands.
- All required UI flows and exports work on fresh input.
- Evidence spans, references, DAG validation and supported identity continuity pass tests.
- Ambiguous business decisions remain visible and unconfirmed.
- The example, benchmark, expected results and evaluation report are included.
- Live provider configuration is implemented and honestly labelled verified or unverified.
- Tests, CI, fresh-clone verification and available container checks have actual evidence.
- No credentials, personal CV data, employer material, raw private prompts or runtime uploads are committed.
- No placeholder features, dead buttons, unimplemented TODO routes or falsely green checks remain.
- The final public repository and release are verified according to the master contract.

## 17 References and attribution

- [Claude Task Master](https://github.com/eyaltoledano/claude-task-master): behavioural inspiration for converting requirements into tasks. Its [license](https://github.com/eyaltoledano/claude-task-master/blob/main/LICENSE) includes MIT terms with a Commons Clause condition. Implement this application independently; do not copy its source or represent this repository as an official fork or affiliate.
- [Pydantic model documentation](https://docs.pydantic.dev/latest/concepts/models/): structured model validation and schema definitions.
- [FastAPI file-upload documentation](https://fastapi.tiangolo.com/tutorial/request-files/): upload handling; enforce application-specific limits rather than assuming the framework supplies the chosen policy.
- [Python Playwright documentation](https://playwright.dev/python/docs/intro): browser-level acceptance verification.

These references inform implementation. The product requirements, limits, benchmark design and completion criteria in this document are project decisions, not claimed upstream features.
