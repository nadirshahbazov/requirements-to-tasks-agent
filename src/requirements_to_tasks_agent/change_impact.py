"""Compare retained plans while preserving before/after evidence."""

from .offline_planner import normalize_clause
from .schemas import Changes, Impact, Plan


def _linked(plan: Plan | None, group: str, requirement_id: str) -> dict:
    return {
        row.id: row
        for row in (getattr(plan, group) if plan else [])
        if requirement_id in row.requirement_ids
    }


def _purpose_value(row):
    content = row.model_dump(exclude={"evidence"})
    if hasattr(row, "evidence"):
        content["evidence"] = [
            (item.kind, item.answer_id, item.span.quote if item.span else item.quote)
            for item in row.evidence
        ]
    return content


def _affected(
    previous: Plan | None, current: Plan, group: str, identity: str, changed: bool
) -> list[str]:
    old, new = _linked(previous, group, identity), _linked(current, group, identity)
    if changed:
        return list(dict.fromkeys([*old, *new]))
    return [
        item_id
        for item_id in dict.fromkeys([*old, *new])
        if item_id not in old
        or item_id not in new
        or _purpose_value(old[item_id]) != _purpose_value(new[item_id])
    ]


def calculate_change_impact(previous: Plan | None, current: Plan) -> Changes:
    old = {item.id: item for item in previous.requirements} if previous else {}
    new = {item.id: item for item in current.requirements}
    dropped_unlabelled = any(
        item.external_id is None and item.id not in new for item in old.values()
    )
    added_unlabelled = any(item.external_id is None and item.id not in old for item in new.values())
    impacts = []
    for identity in dict.fromkeys([*new, *old]):
        before, after = old.get(identity), new.get(identity)
        if before is None:
            state = "added"
        elif after is None:
            state = "removed"
        elif normalize_clause(before.description) != normalize_clause(after.description):
            state = "changed"
        else:
            state = "unchanged"
        impacts.append(
            Impact(
                requirement_id=identity,
                state=state,
                before=before.source_spans if before else [],
                after=after.source_spans if after else [],
                story_ids=_affected(previous, current, "stories", identity, state != "unchanged"),
                criterion_ids=_affected(
                    previous, current, "criteria", identity, state != "unchanged"
                ),
                task_ids=_affected(previous, current, "tasks", identity, state != "unchanged"),
                unresolved_relationship=bool(
                    (
                        after
                        and after.external_id is None
                        and state == "added"
                        and dropped_unlabelled
                    )
                    or (
                        before
                        and before.external_id is None
                        and state == "removed"
                        and added_unlabelled
                    )
                ),
            )
        )
    prior_answers = (
        {row.answer_id: row.disposition for row in previous.answer_applicability}
        if previous
        else {}
    )
    return Changes(
        from_revision_id=previous.source_revision_id if previous else None,
        to_revision_id=current.source_revision_id,
        from_plan_version=previous.plan_version if previous else None,
        to_plan_version=current.plan_version,
        requirements=impacts,
        clarification_changes=[
            row
            for row in current.answer_applicability
            if prior_answers.get(row.answer_id) != row.disposition
        ],
    )
