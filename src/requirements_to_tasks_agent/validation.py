"""Deterministic evidence, reference and DAG validation for accepted plans."""

from collections import deque
from collections.abc import Iterable

from .errors import AppError
from .identity import PREFIXES
from .ingestion import digest, ingest
from .schemas import Dependency, Evidence, Plan
from .source_spans import verify_span


def _unknown(message: str = "A plan reference does not resolve.") -> AppError:
    return AppError("UNKNOWN_REFERENCE", message)


def _unique_ids(records: Iterable) -> set[str]:
    identities = [item.id for item in records]
    if len(set(identities)) != len(identities):
        raise AppError("DUPLICATE_ID", "Plan records contain a repeated identifier.")
    return set(identities)


def _all_refs(references: Iterable[str], allowed: set[str]) -> None:
    if not set(references) <= allowed:
        raise _unknown()


def topological_order(task_ids: list[str], dependencies: list[Dependency]) -> list[str]:
    outgoing: dict[str, list[str]] = {identity: [] for identity in task_ids}
    incoming = dict.fromkeys(task_ids, 0)
    seen: set[tuple[str, str]] = set()
    for edge in dependencies:
        pair = edge.predecessor_id, edge.successor_id
        _all_refs(pair, set(outgoing))
        if pair in seen:
            raise AppError("DUPLICATE_DEPENDENCY", "A task dependency is recorded twice.")
        seen.add(pair)
        outgoing[edge.predecessor_id].append(edge.successor_id)
        incoming[edge.successor_id] += 1
    ready = deque(identity for identity in task_ids if incoming[identity] == 0)
    ordered = []
    while ready:
        identity = ready.popleft()
        ordered.append(identity)
        for after in outgoing[identity]:
            incoming[after] -= 1
            if incoming[after] == 0:
                ready.append(after)
    if len(ordered) != len(task_ids):
        # Each remaining node has an incoming edge from another remaining node.
        remaining = {identity for identity in task_ids if incoming[identity]}
        predecessor = {
            after: before for before, after in sorted(seen) if {before, after} <= remaining
        }
        path = [next(identity for identity in task_ids if identity in remaining)]
        while predecessor[path[-1]] not in path:
            path.append(predecessor[path[-1]])
        cycle = path[path.index(predecessor[path[-1]]) :]
        cycle = [cycle[0], *reversed(cycle[1:]), cycle[0]]
        raise AppError("GRAPH_CYCLE", f"Task dependency cycle: {' → '.join(cycle)}.")
    return ordered


def validate_plan(plan: Plan) -> Plan:
    source = plan.source
    normalized = ingest(source.text, source.filename, source.revision_id)
    if (
        normalized != source
        or plan.source_sha256 != digest(source.text)
        or (plan.source_revision_id != source.revision_id)
    ):
        raise AppError(
            "INVALID_SOURCE_SPAN", "The source revision or source digest is inconsistent."
        )

    records = {
        kind: getattr(plan, kind if kind != "answers" else "clarification_answers")
        for kind in PREFIXES
    }
    ids = {kind: _unique_ids(items) for kind, items in records.items()}
    answers = {answer.id: answer for answer in plan.clarification_answers}
    applicable = {item.answer_id: item for item in plan.answer_applicability}
    if set(applicable) != ids["answers"] or len(applicable) != len(plan.answer_applicability):
        raise _unknown("Clarification applicability must cover every immutable answer.")

    def verify_evidence(evidence: Evidence, *, accept_inactive: bool = False) -> None:
        if (
            evidence.kind == "source"
            and evidence.span
            and evidence.answer_id is None
            and evidence.quote == evidence.span.quote
        ):
            verify_span(source, evidence.span)
            return
        answer = answers.get(evidence.answer_id or "")
        if (
            evidence.kind == "clarification"
            and evidence.span is None
            and answer
            and (evidence.quote == answer.text)
            and (
                accept_inactive
                or applicable[answer.id].disposition in {"active", "carried-forward"}
            )
        ):
            return
        raise AppError(
            "INVALID_SOURCE_SPAN", "An evidence quote does not match its source or answer."
        )

    all_requirement_ids = ids["requirements"] | set(
        plan.identity_registry.retired_ids.get("requirements", [])
    )
    all_question_ids = ids["questions"] | set(
        plan.identity_registry.retired_ids.get("questions", [])
    )
    for answer in plan.clarification_answers:
        _all_refs(answer.requirement_ids, all_requirement_ids)
        _all_refs([answer.question_id], all_question_ids)
        if set(answer.requirement_ids) != set(answer.requirement_fingerprints):
            raise _unknown("An answer does not identify all the original supporting requirements.")
    for row in plan.answer_applicability:
        _all_refs(row.requirement_ids, all_requirement_ids)
        for evidence in row.evidence:
            verify_evidence(evidence, accept_inactive=True)

    for requirement in plan.requirements:
        for span in requirement.source_spans:
            verify_span(source, span)
    for kind in ("questions", "assumptions", "stories", "criteria", "tasks"):
        for item in records[kind]:
            _all_refs(item.requirement_ids, ids["requirements"])
    for question in plan.questions:
        if question.answer_id is not None:
            _all_refs([question.answer_id], ids["answers"])
            answer = answers[question.answer_id]
            if question.state != "answered" or question.id != answer.question_id:
                raise _unknown("The answer does not belong to the recorded question.")
        elif question.state == "answered":
            raise _unknown("An answered question needs the answer identifier.")
        for evidence in question.evidence:
            verify_evidence(evidence)
    for criterion in plan.criteria:
        _all_refs(criterion.blocked_by, ids["questions"])
        for evidence in criterion.evidence:
            verify_evidence(evidence)
        if criterion.readiness == "ready" and (not criterion.outcome or criterion.blocked_by):
            raise AppError(
                "INVALID_PLAN",
                "A ready acceptance criterion needs an observable outcome and no blocker.",
            )
        if criterion.readiness == "needs_refinement" and not criterion.blocked_by:
            raise AppError(
                "INVALID_PLAN", "An unresolved criterion must identify its blocking question."
            )
    for task in plan.tasks:
        _all_refs(task.criterion_ids, ids["criteria"])
        _all_refs(task.blockers, ids["questions"])
        scoped = [
            requirement
            for requirement in plan.requirements
            if requirement.id in task.requirement_ids
        ]
        if task.kind == "implementation" and any(
            requirement.type == "exclusion" for requirement in scoped
        ):
            raise AppError(
                "INVALID_PLAN", "Implementation work cannot add expressly excluded scope."
            )
    order = topological_order([task.id for task in plan.tasks], plan.dependencies)
    if plan.status == "ready" and (
        not plan.requirements
        or any(question.blocking and question.state == "open" for question in plan.questions)
        or any(criterion.readiness != "ready" for criterion in plan.criteria)
    ):
        raise AppError(
            "INVALID_PLAN", "A plan with unresolved requirements or criteria is provisional."
        )

    registry = plan.identity_registry
    for kind, prefix in PREFIXES.items():
        active, retired = registry.active_ids.get(kind, []), registry.retired_ids.get(kind, [])
        expected_next = registry.next_counters.get(kind, 1)
        if (
            set(active) != ids[kind]
            or len(active) != len(set(active))
            or set(active) & set(retired)
        ):
            raise AppError(
                "INVALID_PLAN", "Active, retired and existing plan identities are inconsistent."
            )
        if any(
            not identity.removeprefix(f"{prefix}-").isdigit()
            or not identity.startswith(f"{prefix}-")
            or not 0 < int(identity.removeprefix(f"{prefix}-")) < expected_next
            for identity in [*active, *retired]
        ):
            raise AppError("INVALID_PLAN", "The server identity counter and records disagree.")
    for key, identity in registry.continuity.items():
        kind, _, _ = key.partition(":")
        if identity not in ids.get(kind, set()):
            raise AppError("INVALID_PLAN", "A continuity key does not identify an active record.")
    return plan.model_copy(
        update={
            "validation": plan.validation.model_copy(update={"topological_order": order}),
        }
    )
