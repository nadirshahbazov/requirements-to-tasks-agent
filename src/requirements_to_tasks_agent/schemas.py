"""Strict wire and interchange models for requirements planning."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9-]{0,63}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=4_000)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=250)]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Mode = Literal["demo", "openai_compatible"]
WorkspaceStatus = Literal["imported", "analyzing", "provisional", "ready", "failed", "expired"]
RequirementType = Literal["functional", "constraint", "quality", "exclusion"]
Disposition = Literal["active", "carried-forward", "stale", "superseded"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Source(Record):
    revision_id: Identifier
    filename: ShortText
    text: Annotated[str, StringConstraints(min_length=1, max_length=60_000)]
    sha256: Digest


class SourceSpan(Record):
    source_revision_id: Identifier
    start: int = Field(ge=0, lt=60_000)
    end: int = Field(gt=0, le=60_000)
    quote: Text
    line_start: int = Field(ge=1, le=2_000)
    line_end: int = Field(ge=1, le=2_000)


class Evidence(Record):
    kind: Literal["source", "clarification"]
    span: SourceSpan | None = None
    answer_id: Identifier | None = None
    quote: Text


class Requirement(Record):
    id: Identifier
    description: Text
    type: RequirementType
    source_spans: list[SourceSpan] = Field(min_length=1, max_length=100)
    actor: ShortText | None = None
    extraction_status: Literal["supported", "duplicate", "ambiguous"] = "supported"
    external_id: Identifier | None = None


class Question(Record):
    id: Identifier
    requirement_ids: list[Identifier] = Field(min_length=1, max_length=100)
    question: Text
    reason: Text
    evidence: list[Evidence] = Field(min_length=1, max_length=100)
    state: Literal["open", "answered", "resolved"] = "open"
    answer_id: Identifier | None = None
    purpose: ShortText
    blocking: bool = True


class Assumption(Record):
    id: Identifier
    value: Text
    reason: Text
    requirement_ids: list[Identifier] = Field(min_length=1, max_length=100)
    origin: Literal["offline_proposal", "model_proposal"]
    state: Literal["unconfirmed", "confirmed", "rejected"] = "unconfirmed"


class Story(Record):
    id: Identifier
    requirement_ids: list[Identifier] = Field(min_length=1, max_length=100)
    actor: ShortText | None = None
    goal: Text | None = None
    benefit: Text | None = None
    status: Literal["proposed"] = "proposed"
    purpose: ShortText
    origin: Literal["implementation_proposal"] = "implementation_proposal"
    rationale: Text


class Criterion(Record):
    id: Identifier
    requirement_ids: list[Identifier] = Field(min_length=1, max_length=100)
    condition: Text
    outcome: Text | None
    evidence: list[Evidence] = Field(min_length=1, max_length=100)
    readiness: Literal["ready", "needs_refinement"]
    blocked_by: list[Identifier] = Field(default_factory=list, max_length=100)
    purpose: ShortText


class Task(Record):
    id: Identifier
    title: ShortText
    description: Text
    kind: Literal["implementation", "validation", "analysis"]
    requirement_ids: list[Identifier] = Field(min_length=1, max_length=100)
    criterion_ids: list[Identifier] = Field(default_factory=list, max_length=200)
    origin: Literal["implementation_proposal"] = "implementation_proposal"
    rationale: Text
    blockers: list[Identifier] = Field(default_factory=list, max_length=100)
    purpose: ShortText


class Dependency(Record):
    predecessor_id: Identifier
    successor_id: Identifier
    reason: Text
    origin: Literal["implementation_proposal"] = "implementation_proposal"


class Answer(Record):
    id: Identifier
    question_id: Identifier
    text: Text
    created_at: ShortText
    source_revision_id: Identifier
    requirement_ids: list[Identifier] = Field(min_length=1, max_length=100)
    purpose: ShortText
    requirement_fingerprints: dict[Identifier, Digest] = Field(max_length=100)


class AnswerApplicability(Record):
    answer_id: Identifier
    disposition: Disposition
    requirement_ids: list[Identifier] = Field(min_length=1, max_length=100)
    evidence: list[Evidence] = Field(default_factory=list, max_length=100)


class Validation(Record):
    valid: Literal[True] = True
    topological_order: list[Identifier] = Field(default_factory=list, max_length=200)
    notes: list[Text] = Field(default_factory=list, max_length=100)


class Registry(Record):
    next_counters: dict[str, int] = Field(default_factory=dict, max_length=12)
    active_ids: dict[str, list[Identifier]] = Field(default_factory=dict, max_length=12)
    retired_ids: dict[str, list[Identifier]] = Field(default_factory=dict, max_length=12)
    continuity: dict[str, Identifier] = Field(default_factory=dict, max_length=2_000)


class RunMetadata(Record):
    provider: Mode
    model: ShortText | None = None
    elapsed_ms: int = Field(default=0, ge=0)
    provider_calls: int = Field(default=0, ge=0, le=6)
    usage: dict[str, int | None] | None = Field(default=None, max_length=10)


class Impact(Record):
    requirement_id: Identifier
    state: Literal["added", "removed", "changed", "unchanged"]
    before: list[SourceSpan] = Field(default_factory=list, max_length=100)
    after: list[SourceSpan] = Field(default_factory=list, max_length=100)
    story_ids: list[Identifier] = Field(default_factory=list, max_length=200)
    criterion_ids: list[Identifier] = Field(default_factory=list, max_length=400)
    task_ids: list[Identifier] = Field(default_factory=list, max_length=400)
    unresolved_relationship: bool = False


class Changes(Record):
    from_revision_id: Identifier | None = None
    to_revision_id: Identifier
    from_plan_version: int | None = Field(default=None, ge=1)
    to_plan_version: int = Field(ge=1)
    requirements: list[Impact] = Field(default_factory=list, max_length=200)
    clarification_changes: list[AnswerApplicability] = Field(default_factory=list, max_length=1_000)


class Plan(Record):
    schema_version: Literal["1.0"] = "1.0"
    workspace_id: Identifier
    source_revision_id: Identifier
    source_sha256: Digest
    plan_version: int = Field(ge=1)
    mode: Mode
    status: Literal["provisional", "ready"]
    created_at: ShortText
    source: Source
    identity_registry: Registry
    requirements: list[Requirement] = Field(max_length=100)
    questions: list[Question] = Field(max_length=100)
    assumptions: list[Assumption] = Field(max_length=100)
    clarification_answers: list[Answer] = Field(max_length=1_000)
    answer_applicability: list[AnswerApplicability] = Field(max_length=1_000)
    stories: list[Story] = Field(max_length=100)
    criteria: list[Criterion] = Field(max_length=200)
    tasks: list[Task] = Field(max_length=200)
    dependencies: list[Dependency] = Field(max_length=500)
    validation: Validation
    run_metadata: RunMetadata
    changes: Changes | None = None


class AnswerInput(Record):
    question_id: Identifier
    text: Text
