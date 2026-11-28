# Architecture

```text
Browser or CLI → normalized source → extraction and proposals → evidence and graph validation
                                                                     ↓
                         JSON / Markdown / CSV ← versioned plan ← stable identities and change impact
```

Source normalization converts line breaks to LF and computes SHA-256. Evidence uses
zero-based, half-open Unicode spans with line numbers derived from those spans. The
browser translates those offsets for highlighting. The source stays authoritative.

The offline planner recognizes bounded patterns and labels implementation work as a
proposal. Live semantic proposals go through structural and evidence checks before
being assigned server-owned identities. The graph validator checks endpoints and
cycles and returns a topological order. Unresolved questions remain visible in
provisional exports.

Workspace revisions and immutable answer events remain separate. Identity matching
uses unique explicit source IDs and unchanged normalized clauses. The revision
report surfaces changed requirements, affected tasks and clarification applicability.
A number resolves a threshold question when a supported pattern ties it to the
threshold. An unrelated deadline leaves the question open. Acceptance criteria
keep the source rule and add accepted clarifications as separate exact evidence.

Per-workspace locking and atomic writes protect storage updates. POSIX uses
`flock` and Windows uses an exclusive byte-range lock. Successful reads extend
inactivity using the workspace file timestamp without rewriting its contents.
Same-origin request checks protect the local browser workflow, and the current
tab remembers the opaque workspace ID so it can reopen the plan after a refresh.

## Trust and operations

FastAPI serves same-origin HTML, CSS and JavaScript. The CLI uses the same domain
service as the API. The local server bounds requests, rejects cross-origin browser
access, assigns request IDs and returns safe error envelopes. Secrets stay in the
server environment. Default logs omit user source and model payloads.

The package includes the browser resources and bundled demo inputs. A lock file
pins the resolved dependency set. CI verifies offline behavior, package builds
and browser flows using synthetic fixtures. Deployment is local by default.
