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
Per-workspace locking and atomic writes protect storage updates. Opaque workspace
IDs and same-origin request checks protect the local browser workflow.

## Trust and operations

FastAPI serves same-origin HTML, CSS and JavaScript. The CLI uses the same domain
service as the API. The local server bounds requests, rejects cross-origin browser
access, assigns request IDs and returns safe error envelopes. Secrets stay in the
server environment. Default logs omit user source and model payloads.

The package includes the browser resources and bundled demo inputs. A lock file
pins the resolved dependency set. CI verifies offline behavior, package builds
and browser flows using synthetic fixtures. Deployment is local by default.
