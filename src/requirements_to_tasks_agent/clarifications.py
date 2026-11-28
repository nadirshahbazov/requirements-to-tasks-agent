"""Immutable answer events and plan-specific applicability."""

from collections.abc import Sequence
from datetime import UTC, datetime

from .errors import AppError
from .identity import Identity
from .ingestion import digest
from .offline_planner import (
    MEASURE,
    UNKNOWN_ACTOR,
    UNSET,
    normalize_clause,
    numeric_values,
    threshold_answer_values,
    threshold_values,
)
from .schemas import Answer, AnswerApplicability, AnswerInput, Plan, Requirement, Source
from .source_spans import answer_evidence, source_evidence


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


def fingerprint(requirement: Requirement) -> str:
    return digest(normalize_clause(requirement.description))


def record_answers(
    previous: Plan | None, submissions: Sequence[AnswerInput], source: Source, identity: Identity
) -> list[Answer]:
    saved = list(previous.clarification_answers) if previous else []
    prior = {question.id: question for question in previous.questions} if previous else {}
    requirements = {item.id: item for item in previous.requirements} if previous else {}
    seen = set()
    for item in submissions:
        question = prior.get(item.question_id)
        if not question or question.state != "open" or item.question_id in seen:
            raise AppError("UNKNOWN_REFERENCE", "Choose each known, open question at most once.")
        if not item.text.strip():
            raise AppError("INVALID_INPUT", "A clarification answer needs meaningful text.")
        seen.add(item.question_id)
        saved.append(
            Answer(
                id=identity.allocate("answers"),
                question_id=question.id,
                text=item.text,
                created_at=timestamp(),
                source_revision_id=source.revision_id,
                requirement_ids=question.requirement_ids,
                purpose=question.purpose,
                requirement_fingerprints={
                    key: fingerprint(requirements[key]) for key in question.requirement_ids
                },
            )
        )
    if len(saved) > 1_000:
        raise AppError(
            "INPUT_TOO_LARGE", "The workspace supports at most 1,000 clarification events.", 413
        )
    return saved


def disposition(
    answer: Answer,
    current: dict[str, Requirement],
    source: Source,
    previous: AnswerApplicability | None = None,
) -> AnswerApplicability:
    linked = [current[key] for key in answer.requirement_ids if key in current]
    unchanged = all(
        answer.requirement_fingerprints[item.id] == fingerprint(item) for item in linked
    ) and len(linked) == len(answer.requirement_ids)
    exact = answer_evidence(answer)
    if unchanged and (previous is None or previous.disposition in {"active", "carried-forward"}):
        kind = "active" if source.revision_id == answer.source_revision_id else "carried-forward"
        evidence = [exact]
    else:
        explicit = [
            item
            for item in linked
            if item.extraction_status == "supported"
            and (
                (answer.purpose == "threshold" and threshold_values(item.description))
                or (answer.purpose == "quality-target" and MEASURE.search(item.description))
            )
        ]
        kind = "superseded" if explicit else "stale"
        evidence = [exact, *(source_evidence(item.source_spans[0]) for item in explicit)]
    return AnswerApplicability(
        answer_id=answer.id,
        disposition=kind,
        requirement_ids=answer.requirement_ids,
        evidence=evidence,
    )


def conflict(answer: Answer, linked: list[Requirement]) -> bool:
    if answer.purpose == "source-conflict":
        return True
    if answer.purpose not in {"threshold", "quality-target"}:
        return False
    is_threshold = answer.purpose == "threshold"
    answer_values = set(
        threshold_answer_values(answer.text) if is_threshold else numeric_values(answer.text)
    )
    if not answer_values:
        return False
    for item in linked:
        source_values = set(
            threshold_values(item.description) if is_threshold else numeric_values(item.description)
        )
        if (
            source_values
            and not source_values & answer_values
            and not UNSET.search(item.description)
        ):
            return True
    return False


def resolves(answer: Answer) -> bool:
    """Unparseable refinements stay as recorded answers with the question open."""
    if answer.purpose == "threshold":
        return bool(threshold_answer_values(answer.text))
    if answer.purpose == "quality-target":
        return bool(MEASURE.search(answer.text)) and not UNSET.search(answer.text)
    if answer.purpose == "actor":
        return not (UNKNOWN_ACTOR.search(answer.text) or UNSET.search(answer.text))
    return True
