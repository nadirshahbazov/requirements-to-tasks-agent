"""Server-owned, monotonic identifiers and conservative continuity matching."""

from collections import Counter

from .offline_planner import Clause, normalize_clause
from .schemas import Plan, Registry, Requirement

PREFIXES = {
    "requirements": "R",
    "questions": "Q",
    "assumptions": "A",
    "stories": "S",
    "criteria": "C",
    "tasks": "T",
    "answers": "ANS",
}


class Identity:
    def __init__(self, previous: Registry | None):
        self.previous = previous or Registry()
        self.counters = self.previous.next_counters.copy()
        self.active = {kind: [] for kind in PREFIXES}
        self.continuity: dict[str, str] = {}

    def allocate(self, kind: str, key: str | None = None, retained: str | None = None) -> str:
        continuity_key = f"{kind}:{key}" if key is not None else None
        identity = retained or self.previous.continuity.get(continuity_key or "")
        if identity is None or identity in self.active[kind]:
            next_counter = self.counters.get(kind, 1)
            self.counters[kind] = next_counter + 1
            identity = f"{PREFIXES[kind]}-{next_counter:04d}"
        self.active[kind].append(identity)
        if continuity_key is not None:
            self.continuity[continuity_key] = identity
        return identity

    def registry(self, answers: list[str]) -> Registry:
        self.active["answers"] = answers
        retired = {
            kind: sorted(
                set(self.previous.retired_ids.get(kind, []))
                | (set(self.previous.active_ids.get(kind, [])) - set(active))
            )
            for kind, active in self.active.items()
        }
        return Registry(
            next_counters=self.counters,
            active_ids=self.active,
            retired_ids=retired,
            continuity=self.continuity,
        )


def assign_requirements(
    clauses: list[Clause], previous: Plan | None, identity: Identity
) -> list[Requirement]:
    old = previous.requirements if previous else []
    current_labels = Counter(
        clause.external_id for clause in clauses for _ in clause.spans if clause.external_id
    )
    old_labels = Counter(
        requirement.external_id
        for requirement in old
        for _ in requirement.source_spans
        if requirement.external_id
    )
    current_fingerprints = Counter((clause.external_id, clause.fingerprint) for clause in clauses)
    old_by_fingerprint = {
        (requirement.external_id, normalize_clause(requirement.description)): requirement
        for requirement in old
    }
    old_unique_labels = {
        requirement.external_id: requirement
        for requirement in old
        if requirement.external_id and old_labels[requirement.external_id] == 1
    }
    requirements = []
    for clause in clauses:
        ambiguous = bool(clause.external_id and current_labels[clause.external_id] > 1)
        retained = old_unique_labels.get(clause.external_id) if not ambiguous else None
        fingerprint_key = (clause.external_id, clause.fingerprint)
        if retained is None and current_fingerprints[fingerprint_key] == 1:
            retained = old_by_fingerprint.get(fingerprint_key)
        requirements.append(
            Requirement(
                id=identity.allocate("requirements", retained=retained.id if retained else None),
                description=clause.description,
                type=clause.kind,
                source_spans=list(clause.spans),
                actor=clause.actor,
                extraction_status="ambiguous" if ambiguous else "supported",
                external_id=clause.external_id,
            )
        )
    return requirements
