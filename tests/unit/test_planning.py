"""Independent domain checks for planning, evidence and revision continuity."""

import json
from pathlib import Path

import pytest

from requirements_to_tasks_agent.errors import AppError
from requirements_to_tasks_agent.ingestion import ingest
from requirements_to_tasks_agent.orchestrator import analyze
from requirements_to_tasks_agent.schemas import AnswerInput, Dependency, Plan
from requirements_to_tasks_agent.source_spans import make_span
from requirements_to_tasks_agent.validation import topological_order, validate_plan

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"
WORKSPACE = "wk-unit"


def example(path, revision_id="rev-0001"):
    return ingest((EXAMPLES / path).read_bytes(), path, revision_id)


def plan_fixture():
    return json.loads((EXAMPLES / "expected/invoice.json").read_text())


def answer_fixture():
    return [
        AnswerInput.model_validate(item)
        for item in json.loads((EXAMPLES / "clarification_answers.json").read_text())
    ]


def test_canonical_plan_matches_independent_oracle():
    expect = plan_fixture()["v1"]
    source = example("invoice_approval_v1.md")
    plan = analyze(WORKSPACE, source)
    assert plan.status == "provisional"
    assert len(plan.requirements) == expect["requirement_count"]
    assert {item.external_id: item.id for item in plan.requirements} == expect["requirements"]
    assert {
        item.id: item.requirement_ids[0]
        for item in plan.questions
        if item.blocking and item.state == "open"
    } == expect["blocking_questions"]
    for item in plan.requirements:
        for span in item.source_spans:
            assert source.text[span.start : span.end] == span.quote
    exclusions = [item.id for item in plan.requirements if item.type == "exclusion"]
    assert exclusions == [expect["excluded_scope"]]
    assert all(
        exclusions[0] not in task.requirement_ids
        for task in plan.tasks
        if task.kind == "implementation"
    )
    expected_value = expect["strict_value"]
    assert any(
        expected_value["requirement"] in item.requirement_ids
        and expected_value["outcome_contains"] in (item.outcome or "")
        for item in plan.criteria
    )
    assert not plan.assumptions
    assert "EUR" not in plan.model_dump_json()
    assert plan.run_metadata.provider_calls == 0


def test_canonical_answer_and_revision_impact():
    source = example("invoice_approval_v1.md")
    first = analyze(WORKSPACE, source)
    submitted = answer_fixture()
    answered = analyze(WORKSPACE, source, previous=first, answers=submitted)
    assert answered.status == "ready"
    assert [item.text for item in answered.clarification_answers] == [
        item.text for item in submitted
    ]
    assert not first.clarification_answers
    assert [item.plan_version for item in (first, answered)] == [1, 2]
    threshold, reporting = answered.clarification_answers
    assert any(
        node.answer_id == threshold.id and node.quote == threshold.text
        for item in answered.criteria
        for node in item.evidence
    )
    assert any(
        node.answer_id == reporting.id and node.quote == reporting.text
        for item in answered.criteria
        for node in item.evidence
    )

    restored = Plan.model_validate_json(answered.model_dump_json())
    source_v2 = example("invoice_approval_v2.md", "rev-0002")
    revised = analyze(WORKSPACE, source_v2, previous=restored)
    expect = plan_fixture()["v2"]
    assert revised.clarification_answers == answered.clarification_answers
    assert revised.plan_version == 3
    assert revised.changes is not None
    for state in ("added", "removed", "changed", "unchanged"):
        ids = sorted(
            item.requirement_id for item in revised.changes.requirements if item.state == state
        )
        assert ids == expect[state]
    assert {item.answer_id: item.disposition for item in revised.answer_applicability} == {
        threshold.id: expect["old_threshold_disposition"],
        reporting.id: expect["report_disposition"],
    }
    changed = next(item for item in revised.changes.requirements if item.state == "changed")
    assert expect["threshold"] in changed.after[0].quote
    assert "unspecified threshold" in changed.before[0].quote
    assert len(changed.criterion_ids) == 1
    assert len(changed.task_ids) == 2
    assert all(
        item.requirement_ids == ["R-0004"] for item in revised.tasks if item.id in changed.task_ids
    )
    assert any(
        expect["threshold"] in (item.outcome or "")
        for item in revised.criteria
        if item.id in changed.criterion_ids
    )
    assert any(
        item.kind == "implementation" and "R-0009" in item.requirement_ids for item in revised.tasks
    )
    assert not any(
        node.answer_id == threshold.id for item in revised.criteria for node in item.evidence
    )
    assert any(
        node.quote == reporting.text
        for item in revised.criteria
        for node in item.evidence
        if node.answer_id == reporting.id
    )
    assert validate_plan(revised).validation.valid


def test_source_offsets_count_unicode_and_normalize_lines():
    source = ingest(b"\xef\xbb\xbf" + "🧰 Memo\r\nAn operator can open the cabinet.\rTail".encode())
    assert source.text == "🧰 Memo\nAn operator can open the cabinet.\nTail"
    span = make_span(source, 7, 40)
    assert span.quote == "An operator can open the cabinet."
    assert (span.start, span.end, span.line_start, span.line_end) == (7, 40, 2, 2)
    plan = analyze(WORKSPACE, source)
    assert len(plan.requirements) == 1
    requirement = plan.requirements[0]
    assert requirement.source_spans == [span]
    tampered = span.model_copy(update={"quote": "An operator can close the cabinet."})
    bad = requirement.model_copy(update={"source_spans": [tampered]})
    with pytest.raises(AppError) as caught:
        validate_plan(plan.model_copy(update={"requirements": [bad]}))
    assert caught.value.code == "INVALID_SOURCE_SPAN"


@pytest.mark.parametrize(
    ("value", "filename", "code"),
    [
        (b"\xff\xfe\x00", "unencoded.txt", "INVALID_ENCODING"),
        (b"abc\x00def", "binary.md", "UNSUPPORTED_FILE"),
        ("some prose", "example.zip", "UNSUPPORTED_FILE"),
        (b"x" * 262_145, "oversized.txt", "INPUT_TOO_LARGE"),
        ("x" * 60_001, "oversized.txt", "INPUT_TOO_LARGE"),
        ("a\n" * 2_000, "overlength.txt", "INPUT_TOO_LARGE"),
        (" \n\t", "empty.txt", "EMPTY_SOURCE"),
    ],
)
def test_ingestion_limits(value, filename, code):
    with pytest.raises(AppError) as caught:
        ingest(value, filename)
    assert caught.value.code == code


def test_requirement_count_is_bounded():
    source = ingest(
        "\n".join(
            f"REQ-{number}: A clerk can archive receipt {number}." for number in range(1, 102)
        )
    )
    with pytest.raises(AppError) as caught:
        analyze(WORKSPACE, source)
    assert caught.value.code == "INPUT_TOO_LARGE"


def test_stable_clause_move_and_ambiguous_rewrite():
    first = analyze(
        WORKSPACE, ingest("A reader can flag an article.\nA curator can rename a category.")
    )
    moved = analyze(
        WORKSPACE,
        ingest(
            "A curator can rename a category.\nA reader can flag an article.",
            revision_id="rev-0002",
        ),
        previous=first,
    )
    assert {req.description: req.id for req in first.requirements} == {
        req.description: req.id for req in moved.requirements
    }
    assert all(
        item.state == "unchanged" and not item.task_ids for item in moved.changes.requirements
    )
    old = next(item.id for item in moved.requirements if item.description.startswith("A reader"))
    rewritten = analyze(
        WORKSPACE,
        ingest(
            "A curator can rename a category.\nA publisher must archive a post.",
            revision_id="rev-0003",
        ),
        previous=moved,
    )
    assert old not in {item.id for item in rewritten.requirements}
    assert old in rewritten.identity_registry.retired_ids["requirements"]
    added = next(item for item in rewritten.changes.requirements if item.state == "added")
    removed = next(item for item in rewritten.changes.requirements if item.state == "removed")
    assert removed.requirement_id == old
    assert added.unresolved_relationship and removed.unresolved_relationship


def test_graph_returns_order_and_reports_cycle_path():
    first = Dependency(
        predecessor_id="T-0001", successor_id="T-0002", reason="Implementation first."
    )
    second = Dependency(
        predecessor_id="T-0002", successor_id="T-0003", reason="Verification first."
    )
    closing = Dependency(predecessor_id="T-0003", successor_id="T-0001", reason="Incorrect loop.")
    tasks = ["T-0003", "T-0002", "T-0001"]
    assert topological_order(tasks, [first, second]) == ["T-0001", "T-0002", "T-0003"]
    with pytest.raises(AppError) as caught:
        topological_order(tasks, [first, second, closing])
    assert caught.value.code == "GRAPH_CYCLE"
    assert all(task in caught.value.message for task in tasks)
    with pytest.raises(AppError) as caught:
        topological_order(tasks, [first, first])
    assert caught.value.code == "DUPLICATE_DEPENDENCY"


def test_rejects_unknown_requirement_and_to_be_superseded_bad_answer():
    first = analyze(
        WORKSPACE, ingest("REQ-55: A clerk must record transactions above a threshold.")
    )
    task = first.tasks[0].model_copy(update={"requirement_ids": ["R-9999"]})
    with pytest.raises(AppError) as caught:
        validate_plan(first.model_copy(update={"tasks": [task, *first.tasks[1:]]}))
    assert caught.value.code == "UNKNOWN_REFERENCE"
    with pytest.raises(AppError) as caught:
        analyze(
            WORKSPACE,
            first.source,
            previous=first,
            answers=[AnswerInput(question_id="Q-9999", text="Use EUR 25.")],
        )
    assert caught.value.code == "UNKNOWN_REFERENCE"


def test_revised_threshold_does_not_use_an_unrelated_deadline():
    first = ingest(
        "REQ-04: When the balance exceeds an unspecified threshold, "
        "reviewers must approve the invoice within 5 days."
    )
    initial = analyze(WORKSPACE, first)
    question = initial.questions[0]
    unrelated = analyze(
        WORKSPACE,
        first,
        previous=initial,
        answers=[AnswerInput(question_id=question.id, text="Reviewers have 5 days.")],
    )
    assert unrelated.status == "provisional"
    assert unrelated.questions[0].state == "open"

    answer = "EUR 1,000."
    answered = analyze(
        WORKSPACE,
        first,
        previous=unrelated,
        answers=[AnswerInput(question_id=question.id, text=answer)],
    )
    assert answered.status == "ready"
    assert answered.criteria[0].outcome is not None
    assert "reviewers must approve the invoice within 5 days" in answered.criteria[0].outcome
    assert f"Clarification: {answer}" in answered.criteria[0].outcome
    assert all(
        "within 5 days" in item.description and answer in item.description
        for item in answered.tasks
    )

    changed = ingest(
        first.text.replace("an unspecified threshold", "a threshold"), revision_id="rev-0002"
    )
    revision = analyze(WORKSPACE, changed, previous=answered)
    assert revision.status == "provisional"
    assert revision.questions[0].state == "open"
    assert revision.criteria[0].outcome is None
    assert revision.answer_applicability[-1].disposition == "stale"

    explicit = ingest(
        changed.text.replace("a threshold", "a threshold of EUR 2,000"),
        revision_id="rev-0003",
    )
    new_value = analyze(WORKSPACE, explicit, previous=revision)
    assert new_value.status == "ready"
    assert new_value.answer_applicability[-1].disposition == "superseded"
    assert new_value.criteria[0].outcome is not None
    assert "EUR 2,000" in new_value.criteria[0].outcome
    assert "EUR 1,000" not in new_value.criteria[0].outcome


def test_clarification_evidence_fits_after_repeating_a_clause_at_span_limit():
    source = ingest("\n".join(["Clerks must approve invoices above a threshold."] * 100))
    initial = analyze(WORKSPACE, source)
    assert len(initial.requirements[0].source_spans) == 100
    clarification = AnswerInput(
        question_id=next(q.id for q in initial.questions if q.purpose == "threshold"),
        text="EUR 10,000",
    )
    done = analyze(WORKSPACE, source, previous=initial, answers=[clarification])
    assert done.status == "ready"
    assert len(done.requirements[0].source_spans) == 100
    criterion = done.criteria[0]
    assert len(criterion.evidence) == 100
    assert criterion.evidence[0].kind == "source"
    assert criterion.evidence[-1].kind == "clarification"
    assert criterion.evidence[-1].quote == clarification.text
