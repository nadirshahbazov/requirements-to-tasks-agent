"""Bounded execution of extraction, clarification, planning and validation."""

import json
from collections import defaultdict
from collections.abc import Sequence
from time import monotonic

from pydantic import ValidationError

from .change_impact import calculate_change_impact
from .clarifications import conflict, disposition, record_answers, resolves, timestamp
from .errors import AppError
from .identity import Identity, assign_requirements
from .live_planner import LivePlanner, ProposalDraft, convert_proposals
from .offline_planner import Clause, ambiguity, candidates, numeric_values
from .proposals import propose
from .provider import Provider, Settings
from .schemas import AnswerInput, Assumption, Mode, Plan, Question, RunMetadata, Source, Validation
from .source_spans import answer_evidence, source_evidence
from .validation import validate_plan


def _questions(requirements, clauses: list[Clause], identity: Identity) -> list[Question]:
    questions = []
    labels = defaultdict(list)
    for requirement, clause in zip(requirements, clauses, strict=True):
        if requirement.external_id:
            labels[requirement.external_id].append(requirement)
        for purpose, question, reason, blocking in ambiguity(clause):
            questions.append(
                Question(
                    id=identity.allocate("questions", f"{requirement.id}:{purpose}"),
                    requirement_ids=[requirement.id],
                    question=question[:4000],
                    reason=reason,
                    evidence=[source_evidence(part) for part in requirement.source_spans],
                    purpose=purpose,
                    blocking=blocking,
                )
            )
    for label, group in labels.items():
        if len(group) < 2 and len(group[0].source_spans) == 1:
            continue
        linked = [item.id for item in group]
        conflicting_values = len(set(numeric_values(item.description) for item in group)) > 1
        questions.append(
            Question(
                id=identity.allocate("questions", f"{label}:source-conflict"),
                requirement_ids=linked,
                question=f"Which statement defines {label}?",
                reason=(
                    "Potential contradiction: the same label has different numeric values."
                    if conflicting_values
                    else "The same source requirement ID appears more than once."
                ),
                evidence=[source_evidence(span) for item in group for span in item.source_spans][
                    :100
                ],
                purpose="source-conflict",
                blocking=len(group) > 1,
            )
        )
    return questions


def _linked_from_quotes(quotes, requirements):
    return [
        item
        for item in requirements
        if any(quote in span.quote for span in item.source_spans for quote in quotes)
    ][:10]


def _apply_answers(questions, answers, applicability, requirements):
    latest = {answer.question_id: answer for answer in answers}
    for index, question in enumerate(questions):
        answer = latest.get(question.id)
        if not answer or applicability[answer.id].disposition in {"superseded", "stale"}:
            continue
        linked = [requirements[identity] for identity in question.requirement_ids]
        exact = answer_evidence(answer)
        if conflict(answer, linked):
            questions[index] = question.model_copy(
                update={
                    "reason": "The clarification conflicts with explicit source evidence. Reconcile the source before relying on this answer.",
                    "evidence": [*question.evidence[:99], exact],
                }
            )
        elif not resolves(answer):
            questions[index] = question.model_copy(
                update={
                    "reason": "The answer was recorded. The question still needs an explicit measurable value or role.",
                    "evidence": [*question.evidence[:99], exact],
                }
            )
        else:
            questions[index] = question.model_copy(
                update={
                    "answer_id": answer.id,
                    "state": "answered",
                    "evidence": [*question.evidence[:99], exact],
                }
            )


def analyze(
    workspace_id: str,
    source: Source,
    mode: Mode = "demo",
    previous: Plan | None = None,
    answers: Sequence[AnswerInput] = (),
    marked: Sequence[tuple[int, int]] = (),
    provider: Provider | None = None,
) -> Plan:
    started = monotonic()
    if previous is not None:
        previous = validate_plan(previous)
    identity = Identity(previous.identity_registry if previous else None)
    clauses = candidates(source, tuple(marked))
    draft_questions, draft_assumptions = [], []
    live = None
    if mode == "openai_compatible":
        if provider is None:
            from dataclasses import replace

            provider = Provider(
                replace(Settings.from_env(), provider=mode),
                max_calls=6,
                deadline_seconds=180,
            )
        live = LivePlanner(provider)
        clauses, draft_questions, draft_assumptions = live.extract(source, clauses)

    requirements = assign_requirements(clauses, previous, identity)
    by_id = {item.id: item for item in requirements}
    questions = _questions(requirements, clauses, identity)
    assumptions = []
    model_question_keys = set()
    for entry, quotes in draft_questions:
        linked = _linked_from_quotes(quotes, requirements)
        if not linked:
            continue
        linked_ids = [item.id for item in linked]
        key = f"{','.join(linked_ids)}:live-{entry.purpose}"
        if key in model_question_keys:
            continue
        model_question_keys.add(key)
        questions.append(
            Question(
                id=identity.allocate("questions", key),
                requirement_ids=linked_ids,
                question=entry.question,
                reason=entry.reason,
                evidence=[source_evidence(item.source_spans[0]) for item in linked],
                purpose=f"live-{entry.purpose}"[:250],
                blocking=entry.blocking,
            )
        )
    for index, (entry, quotes) in enumerate(draft_assumptions):
        linked = _linked_from_quotes(quotes, requirements)
        if linked:
            linked_ids = [item.id for item in linked]
            assumptions.append(
                Assumption(
                    id=identity.allocate("assumptions", f"{','.join(linked_ids)}:live-{index}"),
                    requirement_ids=linked_ids,
                    value=entry.value,
                    reason=entry.reason,
                    origin="model_proposal",
                )
            )

    history = record_answers(previous, answers, source, identity)
    prior_applicability = (
        {row.answer_id: row for row in previous.answer_applicability} if previous else {}
    )
    applicability = {
        answer.id: disposition(answer, by_id, source, prior_applicability.get(answer.id))
        for answer in history
    }
    _apply_answers(questions, history, applicability, by_id)
    stories, criteria, tasks, dependencies = propose(requirements, questions, identity)
    if live and requirements:
        reference_data = {
            "requirements": [row.model_dump() for row in requirements],
            "clarifications": [
                row.model_dump()
                for row in history
                if applicability[row.id].disposition in {"active", "carried-forward"}
            ],
        }

        def accept(draft):
            # Rejected drafts cannot consume identity counters or change continuity state.
            tentative = Identity(identity.previous)
            tentative.counters = identity.counters.copy()
            tentative.active = {key: rows.copy() for key, rows in identity.active.items()}
            tentative.continuity = identity.continuity.copy()
            converted = convert_proposals(draft, requirements, questions, tentative)
            limits = (100, 200, 200, 500)
            groups = (stories, criteria, tasks, dependencies)
            if any(
                len(base) + len(extra) > limit
                for base, extra, limit in zip(groups, converted, limits, strict=True)
            ):
                raise AppError(
                    "INVALID_PROVIDER_OUTPUT", "Draft proposals exceed the plan record limits.", 502
                )
            if set(tentative.continuity).intersection(identity.continuity) != set(
                identity.continuity
            ):
                raise AppError(
                    "INVALID_PROVIDER_OUTPUT", "Draft proposals reused a reserved purpose.", 502
                )
            if any(
                tentative.continuity[key] != value for key, value in identity.continuity.items()
            ):
                raise AppError(
                    "INVALID_PROVIDER_OUTPUT", "Draft proposals reused a reserved purpose.", 502
                )
            return converted, tentative

        extra, identity = live.propose(
            "Propose additional implementation work using the zero-based requirement indexes from "
            "the user input and zero-based references within your proposal arrays. Additional "
            "proposals must have unique specific purpose keys, and avoid purpose keys behavior, "
            "requirement, implement and verify. Acceptance criterion outcomes must reproduce "
            "the exact source requirement or exact clarification. Use [] if additional work "
            "is unnecessary. Excluded scope cannot be added. Dependencies must be acyclic.",
            json.dumps(reference_data, ensure_ascii=False),
            ProposalDraft,
            accept,
        )
        for group, more in zip((stories, criteria, tasks, dependencies), extra, strict=True):
            group.extend(more)

    notes = ["Structural checks do not establish semantic correctness or business approval."]
    if not requirements:
        notes.append(
            "No supported requirement pattern was found. Label a clause REQ-01 or mark a source span."
        )
    if len(questions) > 100:
        raise AppError(
            "INPUT_TOO_LARGE", "A plan supports at most 100 clarification questions.", 413
        )
    status = (
        "provisional"
        if not requirements
        or any(question.blocking and question.state == "open" for question in questions)
        else "ready"
    )
    metadata = RunMetadata(
        provider=mode,
        model=provider.settings.model if live and provider else None,
        provider_calls=provider.calls if live and provider else 0,
        elapsed_ms=round((monotonic() - started) * 1_000),
        usage=provider.usage if live and provider else None,
    )
    try:
        plan = Plan(
            workspace_id=workspace_id,
            source_revision_id=source.revision_id,
            source_sha256=source.sha256,
            plan_version=(previous.plan_version + 1) if previous else 1,
            mode=mode,
            status=status,
            created_at=timestamp(),
            source=source,
            identity_registry=identity.registry([answer.id for answer in history]),
            requirements=requirements,
            questions=questions,
            assumptions=assumptions,
            clarification_answers=history,
            answer_applicability=list(applicability.values()),
            stories=stories,
            criteria=criteria,
            tasks=tasks,
            dependencies=dependencies,
            validation=Validation(notes=notes),
            run_metadata=metadata,
        )
    except ValidationError as error:
        raise AppError(
            "INVALID_PLAN", "The plan exceeds supported structure or record limits."
        ) from error
    plan = validate_plan(plan)
    return plan.model_copy(update={"changes": calculate_change_impact(previous, plan)})
