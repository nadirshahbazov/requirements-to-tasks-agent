"""Translate supported clauses into traceable draft implementation work."""

from collections import defaultdict
from collections.abc import Sequence

from .identity import Identity
from .schemas import Criterion, Dependency, Evidence, Question, Requirement, Story, Task
from .source_spans import source_evidence

ProposalRows = tuple[list[Story], list[Criterion], list[Task], list[Dependency]]


def ready_evidence(requirement: Requirement, questions: Sequence[Question]) -> list[Evidence]:
    decisions = [
        item
        for question in questions
        if question.blocking and question.state == "answered"
        for item in question.evidence
        if item.kind == "clarification"
    ][:99]
    # Keep the exact decision evidence when repeated clauses fill the source-span budget.
    source = [source_evidence(span) for span in requirement.source_spans[: 100 - len(decisions)]]
    return [*source, *decisions]


def indexed_questions(questions: list[Question]) -> dict[str, list[Question]]:
    result = defaultdict(list)
    for question in questions:
        for identity in question.requirement_ids:
            result[identity].append(question)
    return result


def propose(
    requirements: list[Requirement], questions: list[Question], identity: Identity
) -> ProposalRows:
    stories, criteria, tasks, dependencies = [], [], [], []
    by_requirement = indexed_questions(questions)
    for requirement in requirements:
        key = requirement.id
        related = by_requirement[key]
        blockers = [
            question.id for question in related if question.blocking and question.state == "open"
        ]
        evidence = ready_evidence(requirement, related)
        resolved = "\n".join(
            [
                requirement.description,
                *(
                    f"Clarification: {item.quote}"
                    for item in evidence
                    if item.kind == "clarification"
                ),
            ]
        )
        exclusion = requirement.type == "exclusion"
        if not exclusion:
            stories.append(
                Story(
                    id=identity.allocate("stories", f"{key}:requirement"),
                    actor=requirement.actor,
                    goal=requirement.description,
                    benefit=None,
                    requirement_ids=[key],
                    purpose="requirement",
                    rationale="Summarizes the supported requirement for implementation planning.",
                )
            )
        criterion = Criterion(
            id=identity.allocate("criteria", f"{key}:behavior"),
            requirement_ids=[key],
            condition=(
                "Inspect the delivered scope."
                if exclusion
                else "Exercise the behavior with inputs that meet all source conditions."
            ),
            outcome=None if blockers else resolved[:4000],
            evidence=evidence,
            readiness="needs_refinement" if blockers else "ready",
            blocked_by=blockers,
            purpose="behavior",
        )
        criteria.append(criterion)
        implementation = (
            None
            if exclusion
            else Task(
                id=identity.allocate("tasks", f"{key}:implement"),
                title=f"Implement {key}",
                description=f"{resolved}\nPreserve the source conditions and constraints."[:4000],
                kind="implementation",
                requirement_ids=[key],
                criterion_ids=[criterion.id],
                rationale="Deliver the supported behavior within the linked requirement's scope.",
                blockers=blockers,
                purpose="implement",
            )
        )
        verification = Task(
            id=identity.allocate("tasks", f"{key}:verify"),
            title=f"Validate {key}",
            description=(
                f"Confirm the released scope respects this exclusion: {resolved}"
                if exclusion
                else f"Cover success, applicable boundaries, and prohibited outcomes: {resolved}"
            )[:4000],
            kind="validation",
            requirement_ids=[key],
            criterion_ids=[criterion.id],
            rationale="Verify the observable outcome against the source and clarifications.",
            blockers=blockers,
            purpose="verify",
        )
        if implementation is not None:
            tasks.append(implementation)
            dependencies.append(
                Dependency(
                    predecessor_id=implementation.id,
                    successor_id=verification.id,
                    reason="Acceptance verification exercises the implemented behavior.",
                )
            )
        tasks.append(verification)
    return stories, criteria, tasks, dependencies
