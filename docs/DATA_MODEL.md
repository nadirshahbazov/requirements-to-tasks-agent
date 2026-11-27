# Plans and source evidence

The JSON export is the interchange format for analysis, validation,
clarification, revision and subsequent export. It includes the current
normalized source document and exact user answers. Consider both when
choosing where to save or share an export.

| Record | Evidence and relationship |
| --- | --- |
| Source revision | UTF-8 text with LF line endings, a SHA-256 digest and an opaque revision ID |
| Requirement | Server-assigned ID, description, optional source label and actor, classification, and exact source spans |
| Question | Linked requirements, reason for asking, evidence, state and optional clarification ID |
| Assumption | Proposed value and rationale, linked requirements, origin and confirmation state |
| Story | Proposed actor, goal and benefit, linked requirements, purpose and rationale |
| Acceptance criterion | Observable outcome and test condition when ready, evidence and links to blocking questions when unresolved |
| Implementation or validation task | Title, documented purpose, requirement and criterion links, blockers and proposal provenance |
| Task dependency | Predecessor, successor, reason and proposal provenance |
| Clarification answer | Immutable exact text with its original question, revision and requirement associations |
| Identity registry | Next counters, active and retired IDs, and continuity mappings |
| Change impact | Before/after evidence, requirement state, affected artifacts and changes in answer applicability |

Proposal records use `origin="implementation_proposal"`, linked requirement IDs
and a rationale. A proposal's relationship to a source clause is distinct from a
source quotation. Ready criteria have an observable expected outcome. An
unmeasurable criterion identifies its blocking questions and a provisional plan
can still be exported.

## Source coordinates

`source_spans` use zero-based, half-open Unicode code-point offsets into the
normalized revision text and one-based inclusive line numbers for display. For
a source containing the following sentence with no final line break, the
stored quote is the complete sentence and the range is `[0, 51)`.

> A finance clerk can submit an invoice for approval.

The validator checks quote equality and calculates line numbers from the
normalized source. Browser selection and highlighting account for JavaScript
UTF-16 indices. For example, an initial `🧾` advances a code-point offset by one
and a JavaScript string index by two.

## Revision continuity

An unchanged normalized clause can retain its ID after moving. A unique,
consistent label such as `REQ-17` can retain an ID across edits. When a
rewrite has no reliable match, the old identity is retired and the changed
clause receives a new one. Related stories, criteria and tasks can retain
their IDs when the requirement and the artifact's purpose still match.

Each stored plan is a snapshot. Change impact tracks added, removed, changed
and unchanged requirements, their original and new source spans and which
children were affected. The task graph must have unique edges, known endpoints
and no cycles. Validation produces a topological order.

The original answer event remains in history. Its applicability to the next
plan is recorded separately:

| State | Effect in the current plan |
| --- | --- |
| Active | The user supplied the answer for this plan and its relevant conditions apply |
| Carried forward | The linked source and relevant conditions are unchanged |
| Stale | The linked clause changed and the earlier answer needs reconciliation |
| Superseded | The revised source gives the applicable value and the impact record preserves both evidence references |

Structural validation proves referential consistency and quote equality.
Business interpretation and the suitability of implementation proposals still
require domain judgment.

[Implementation specification](IMPLEMENTATION_SPEC.md)
