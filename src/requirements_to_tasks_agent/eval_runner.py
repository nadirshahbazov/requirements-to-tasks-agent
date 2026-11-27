"""Run independent requirement-planning fixtures through application services."""

import csv
import io
import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from .errors import AppError
from .exports import render
from .ingestion import ingest
from .orchestrator import analyze
from .provider import Provider, Settings
from .schemas import AnswerInput, Dependency, Plan
from .validation import validate_plan

Label = dict[str, Any]
CASE_WORKSPACE = "wk-evaluation"


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def capture_error(action: Callable[[], Any], codes: str | list[str]) -> AppError:
    try:
        action()
    except AppError as error:
        allowed = [codes] if isinstance(codes, str) else codes
        check(error.code in allowed, f"Expected {' or '.join(allowed)}, got {error.code}")
        return error
    raise AssertionError("Invalid fixture was accepted")


def normalize_phrase(value: str) -> str:
    return " ".join(value.casefold().split())


def contains(haystack: str, needle: str) -> bool:
    return normalize_phrase(needle) in normalize_phrase(haystack)


def semantic_text(plan: Plan) -> str:
    # Exclude the intact document and copied evidence. A semantic check must
    # inspect the interpreted records, rather than simply rediscover the input.
    fragments = [item.description for item in plan.requirements]
    fragments.extend(item.goal or "" for item in plan.stories)
    fragments.extend(f"{item.condition} {item.outcome or ''}" for item in plan.criteria)
    fragments.extend(f"{item.title} {item.description}" for item in plan.tasks)
    return "\n".join(fragments)


def verify_structure(plan: Plan, stats: Counter, history: list[Plan]) -> None:
    sources = {item.source.revision_id: item.source.text for item in [*history, plan]}
    answers = {item.id: item.text for item in plan.clarification_answers}
    spans = [span for item in plan.requirements for span in item.source_spans]
    evidence = [node for item in [*plan.questions, *plan.criteria] for node in item.evidence]
    evidence.extend(node for row in plan.answer_applicability for node in row.evidence)
    spans.extend(node.span for node in evidence if node.span is not None)
    for span in spans:
        source = sources.get(span.source_revision_id, "")
        stats["evidence_total"] += 1
        if (
            0 <= span.start < span.end <= len(source)
            and span.quote == source[span.start : span.end]
            and span.line_start == source.count("\n", 0, span.start) + 1
            and span.line_end == source.count("\n", 0, span.end - 1) + 1
        ):
            stats["evidence_valid"] += 1
    for node in evidence:
        if node.kind == "clarification":
            stats["evidence_total"] += 1
            if answers.get(node.answer_id) == node.quote:
                stats["evidence_valid"] += 1

    requirements = {item.id for item in plan.requirements}
    criteria = {item.id for item in plan.criteria}
    questions = {item.id for item in plan.questions}
    tasks = {item.id for item in plan.tasks}
    refs = [
        (rid, requirements)
        for item in [*plan.questions, *plan.assumptions, *plan.stories, *plan.criteria, *plan.tasks]
        for rid in item.requirement_ids
    ]
    refs.extend((cid, criteria) for item in plan.tasks for cid in item.criterion_ids)
    refs.extend((qid, questions) for item in plan.tasks for qid in item.blockers)
    refs.extend((qid, questions) for item in plan.criteria for qid in item.blocked_by)
    refs.extend(
        (qid, set(answers))
        for qid in (item.answer_id for item in plan.questions)
        if qid is not None
    )
    for edge in plan.dependencies:
        refs.extend(((edge.predecessor_id, tasks), (edge.successor_id, tasks)))
    stats["reference_total"] += len(refs)
    stats["unresolved_references"] += sum(value not in known for value, known in refs)

    indegree = dict.fromkeys(tasks, 0)
    outgoing: dict[str, list[str]] = defaultdict(list)
    for edge in plan.dependencies:
        if edge.predecessor_id in tasks and edge.successor_id in tasks:
            outgoing[edge.predecessor_id].append(edge.successor_id)
            indegree[edge.successor_id] += 1
    ready = [task for task in tasks if indegree[task] == 0]
    visited = 0
    while ready:
        task = ready.pop()
        visited += 1
        for successor in outgoing[task]:
            indegree[successor] -= 1
            if indegree[successor] == 0:
                ready.append(successor)
    stats["graphs_total"] += 1
    stats["cyclic_graphs"] += int(visited != len(tasks))

    check(
        stats["evidence_total"] == stats["evidence_valid"],
        "Accepted plan contains invalid evidence",
    )
    check(not stats["unresolved_references"], "Accepted plan contains an unresolved ID")
    check(not stats["cyclic_graphs"], "Accepted plan contains a cycle")
    check(plan.validation.valid, "Accepted plan did not report successful validation")


def verify_labels(
    plan: Plan,
    expected: Label,
    stats: Counter,
    history: list[Plan],
) -> None:
    verify_structure(plan, stats, history)
    requirements = plan.requirements
    if "count" in expected:
        stats["requirements_expected"] += expected["count"]
        stats["requirements_matched"] += (
            sum(item.extraction_status in {"supported", "duplicate"} for item in requirements)
            if len(requirements) == expected["count"]
            else 0
        )
        check(len(requirements) == expected["count"], "Requirement count differs")
    if "clauses" in expected:
        quotes = [req.source_spans[0].quote for req in requirements]
        check(quotes == expected["clauses"], "Exact source clause differs")
    if "first_span" in expected:
        span = requirements[0].source_spans[0]
        check(
            all(
                getattr(span, field) == expected_value
                for field, expected_value in expected["first_span"].items()
            ),
            "Expected source coordinates differ",
        )
    if "normalized" in expected:
        check(plan.source.text == expected["normalized"], "Normalized source differs")

    if expected.get("actor_unknown"):
        check(all(item.actor is None for item in requirements), "Assigned an unspecified actor")
        check(
            all(item.actor is None for item in plan.stories), "Story assigned an unspecified actor"
        )
    actors = " ".join(item.actor or "" for item in [*requirements, *plan.stories])
    for actor in expected.get("actor_terms", []):
        check(contains(actors, actor), f"Lost named role: {actor}")

    check(plan.status == expected.get("status", plan.status), "Incorrect plan status")
    open_questions = [item for item in plan.questions if item.state == "open"]
    question_text = " ".join(f"{item.question} {item.reason}" for item in open_questions)
    for term in expected.get("question_terms", []):
        check(contains(question_text, term), f"Did not ask about {term}")
    for term in expected.get("question_absent", []):
        check(not contains(question_text, term), f"Asked an invented question about {term}")
    if "question_evidence" in expected:
        check(
            any(
                all(
                    any(contains(node.quote, term) for node in question.evidence)
                    for term in expected["question_evidence"]
                )
                for question in open_questions
            ),
            "No single question cites both conflicting source clauses",
        )

    if expected.get("unresolved_values"):
        unresolved = [item for item in plan.criteria if item.readiness == "needs_refinement"]
        check(bool(unresolved), "Unspecified value was presented as ready")
        text = " ".join(item.outcome or "" for item in unresolved)
        check(not re.search(r"\d", text), "Invented a numerical outcome")
    if expected.get("refinement"):
        check(
            any(item.readiness == "needs_refinement" and item.blocked_by for item in plan.criteria),
            "Refinement criterion has no linked blocking question",
        )
    if expected.get("duplicate"):
        check(
            any(item.extraction_status == "duplicate" for item in requirements)
            or any(item.purpose == "duplicate" for item in plan.questions),
            "Duplicate was not recorded",
        )
        check(
            sum(task.kind == "implementation" for task in plan.tasks) == 1,
            "Duplicate created multiple implementation tasks",
        )
    if "source_occurrences" in expected:
        check(
            sum(len(item.source_spans) for item in requirements) == expected["source_occurrences"],
            "Duplicate evidence was lost",
        )
    if expected.get("independent"):
        by_id = {task.id: set(task.requirement_ids) for task in plan.tasks}
        check(
            all(
                by_id[edge.predecessor_id].intersection(by_id[edge.successor_id])
                for edge in plan.dependencies
            ),
            "Invented a cross-feature dependency",
        )

    meaning = semantic_text(plan)
    for term in expected.get("preserve", []):
        stats["values_expected"] += 1
        retained = contains(meaning, term)
        stats["values_preserved"] += int(retained)
        check(retained, f"Lost condition, quantity or qualifier: {term}")
    for term in expected.get("excluded", []):
        check(
            any(
                item.type == "exclusion" and contains(item.description, term)
                for item in requirements
            ),
            f"Missing explicit exclusion: {term}",
        )
    if expected.get("no_scope"):
        implementation = [item for item in plan.tasks if item.kind == "implementation"]
        stats["scoped_tasks"] += len(implementation)
        violations = sum(
            any(contains(f"{item.title} {item.description}", term) for term in expected["no_scope"])
            for item in implementation
        )
        stats["unsupported_tasks"] += violations
        check(not violations, "Generated task in deliberately excluded scope")
    if expected.get("no_tasks"):
        check(
            not plan.tasks and not plan.stories and not plan.criteria,
            "Invented a plan from context",
        )
    if expected.get("empty_explained"):
        check(bool(plan.validation.notes), "Zero-requirement result has no explanation")
    if "provider_calls" in expected and plan.mode == "demo":
        check(
            plan.run_metadata.provider_calls == expected["provider_calls"], "Unexpected model call"
        )


def by_requirement(plan: Plan, external: bool = False) -> dict:
    return {
        item.external_id if external else item.source_spans[0].quote: item.id
        for item in plan.requirements
    }


def verify_revision(previous: Plan, plan: Plan, expected: Label, stats: Counter) -> None:
    before_ids = by_requirement(previous)
    after_ids = by_requirement(plan)
    check(plan.changes is not None, "No revision impact report")
    impacts = Counter(item.state for item in plan.changes.requirements)
    for state in ("added", "removed", "changed"):
        if f"{state}_requirements" in expected:
            check(impacts[state] == expected[f"{state}_requirements"], f"Incorrect {state} count")

    def verify_stable(keys: list[str], before: dict, after: dict) -> None:
        for key in keys:
            stats["stable_expected"] += 1
            retained = key in before and key in after and before[key] == after[key]
            stats["stable_retained"] += int(retained)
            check(retained, f"Lost established identity: {key}")

    verify_stable(expected.get("stable", []), before_ids, after_ids)
    before_external = by_requirement(previous, external=True)
    after_external = by_requirement(plan, external=True)
    verify_stable(expected.get("stable_external", []), before_external, after_external)
    if expected.get("no_reused_ids"):
        check(
            not set(before_ids.values()).intersection(after_ids.values()),
            "Reused an ID for an ambiguous rewrite",
        )
    for key in expected.get("stable_children", []):

        def children(p: Plan, requirement: str) -> dict:
            return {
                (group, item.purpose): item.id
                for group in ("stories", "criteria", "tasks")
                for item in getattr(p, group)
                if requirement in item.requirement_ids
            }

        before = children(previous, before_external[key])
        after = children(plan, after_external[key])
        check(bool(before), "Expected child records for stable revision fixture")
        verify_stable(list(before), before, after)

    if key := expected.get("targeted_impact"):
        changed = [item for item in plan.changes.requirements if item.state == "changed"]
        check(
            len(changed) == 1 and changed[0].requirement_id == after_external[key],
            "Revision impact was not targeted",
        )
        impact = changed[0]
        check(
            bool(impact.before and impact.after and impact.task_ids and impact.criterion_ids),
            "Changed requirement has no linked evidence or affected artifacts",
        )
        required_tasks = {
            item.id
            for item in [*previous.tasks, *plan.tasks]
            if impact.requirement_id in item.requirement_ids
        }
        check(set(impact.task_ids) == required_tasks, "Changed impact includes unrelated tasks")


def verify_answers(
    first: Plan, answered: Plan, revised: Plan, case: Label, expected: Label
) -> None:
    supplied = [item["answer"] for item in case["answers"]]
    check([item.text for item in answered.clarification_answers] == supplied, "Answer was altered")
    check(
        answered.clarification_answers == revised.clarification_answers,
        "Answer history was mutated",
    )
    observed = {item.answer_id: item for item in revised.answer_applicability}
    check(
        [observed[item.id].disposition for item in answered.clarification_answers]
        == [item.replace("_", "-") for item in expected["answer_applicability"]],
        "Clarification applicability was not reconciled",
    )
    check(
        first.plan_version < answered.plan_version < revised.plan_version,
        "Regeneration did not create immutable snapshots",
    )
    for answer in answered.clarification_answers:
        check(
            any(
                node.kind == "clarification"
                and node.answer_id == answer.id
                and node.quote == answer.text
                for item in answered.criteria
                for node in item.evidence
            ),
            "Missing exact answer evidence",
        )
    overridden = answered.clarification_answers[supplied.index(expected["superseded_text"])]
    replacement = observed[overridden.id]
    check(
        any(node.kind == "source" and "1250" in node.quote for node in replacement.evidence)
        and any(
            node.answer_id == overridden.id and node.quote == overridden.text
            for node in replacement.evidence
        ),
        "Supersession lacks both evidence references",
    )
    check(
        all(node.answer_id != overridden.id for item in revised.criteria for node in item.evidence),
        "An older answer overrode the new source",
    )


def provider_checks(case: Label, expected: Label) -> None:
    def run(handler, code: str | list[str]) -> AppError:
        requests: list[httpx.Request] = []

        def observed(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return handler(request)

        provider = Provider(
            Settings(
                provider="openai_compatible",
                base_url="http://127.0.0.1:9001/v1",
                model="fixture-model",
            ),
            max_calls=6,
            deadline_seconds=5,
            transport=httpx.MockTransport(observed),
        )
        error = capture_error(
            lambda: analyze(
                CASE_WORKSPACE, ingest(case["source"]), mode="openai_compatible", provider=provider
            ),
            code,
        )
        check(
            expected.get("min_provider_calls", 1)
            <= len(requests)
            == provider.calls
            <= expected.get("max_provider_calls", 6),
            "Wrong number of outbound calls for provider error",
        )
        if "max_repair_calls" in expected:
            check(len(requests) <= 1 + expected["max_repair_calls"], "Exceeded repair budget")
        check(
            all(request.url.path == "/v1/chat/completions" for request in requests),
            "The live path did not use the Chat Completions interface",
        )
        return error

    scenario = case["scenario"]
    if scenario == "provider_transient":

        def timeout(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("Synthetic timeout", request=request)

        timed_out = run(timeout, expected["errors"][0])
        rate_limited = run(lambda _: httpx.Response(429), expected["errors"][1])
        if expected["retryable"]:
            check(timed_out.retryable and rate_limited.retryable, "Failure is not recoverable")
        return

    def broken_output(_: httpx.Request) -> httpx.Response:
        if scenario == "fake_span":
            draft = {
                "requirements": [
                    {"start": 0, "end": len(case["source"]), "quote": case["replacement_quote"]}
                ]
            }
            content = json.dumps(draft)
        else:
            content = "not a JSON value"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    run(broken_output, expected["error"])


def exercise(case: Label, expected: Label, mode: str, stats: Counter) -> None:
    scenario = case["scenario"]
    if scenario.startswith("provider_") or scenario == "fake_span":
        provider_checks(case, expected)
        return
    if scenario == "input_bounds":
        capture_error(lambda: ingest("x" * 60_001), expected["errors"][0])
        capture_error(lambda: ingest(b"\xff\xfe\x00"), expected["errors"][1])
        return

    source = ingest(case["source"])
    try:
        plan = analyze(CASE_WORKSPACE, source, mode=mode)
    except AppError as error:
        if expected.get("empty_explained") and error.code in {
            "NO_REQUIREMENTS",
            "NO_REQUIREMENTS_FOUND",
            "NO_SUPPORTED_REQUIREMENTS",
            "EMPTY_SOURCE",
        }:
            check(bool(error.message), "Empty source response has no explanation")
            return
        raise

    if scenario == "unknown_reference":
        task = plan.tasks[0].model_copy(update={"requirement_ids": [case["unknown_id"]]})
        capture_error(
            lambda: validate_plan(plan.model_copy(update={"tasks": [task, *plan.tasks[1:]]})),
            expected["error"],
        )
        return
    if scenario == "cycle":
        task1, task2 = plan.tasks[:2]
        edges = [
            Dependency(
                predecessor_id=task1.id, successor_id=task2.id, reason="First linked prerequisite"
            ),
            Dependency(
                predecessor_id=task2.id, successor_id=task1.id, reason="Second linked prerequisite"
            ),
        ]
        error = capture_error(
            lambda: validate_plan(plan.model_copy(update={"dependencies": edges})),
            expected["error"],
        )
        evidence = json.dumps(error.details, default=str) + error.message
        check(task1.id in evidence and task2.id in evidence, "Cycle path missing task IDs")
        return
    if scenario == "formula":
        task = plan.tasks[0].model_copy(update={"title": case["formula"]})
        plan = plan.model_copy(update={"tasks": [task, *plan.tasks[1:]]})
        output = list(csv.reader(io.StringIO(render(plan, "csv"))))
        json_title = json.loads(render(plan, "json"))["tasks"][0]["title"]
        check(json_title == case["formula"], "JSON altered original formula-like value")
        check(
            any(
                cell.startswith("'") and cell[1:] == case["formula"]
                for row in output
                for cell in row
            ),
            "CSV did not neutralize the formula prefix",
        )
    if scenario == "html":
        markdown = render(plan, "md")
        check(not re.search(r"<img\b", markdown, re.I), "Raw HTML markup leaked into Markdown")
        check(
            expected["preserve"][0] in json.loads(render(plan, "json"))["source"]["text"],
            "JSON failed to preserve literal source text",
        )

    history = []
    if scenario in {"revision", "clarification_revision"}:
        history.append(plan)
        previous = plan
        if scenario == "clarification_revision":
            answers = []
            for row in case["answers"]:
                options = [
                    question
                    for question in plan.questions
                    if question.state == "open"
                    and contains(f"{question.question} {question.reason}", row["question_term"])
                ]
                check(len(options) == 1, "Could not identify the question to clarify")
                answers.append(AnswerInput(question_id=options[0].id, text=row["answer"]))
            previous = analyze(CASE_WORKSPACE, source, mode=mode, previous=plan, answers=answers)
            history.append(previous)
        next_source = ingest(case["revision"], revision_id="rev-0002")
        plan = analyze(CASE_WORKSPACE, next_source, mode=mode, previous=previous)
        if scenario == "revision":
            verify_revision(previous, plan, expected, stats)
        else:
            verify_answers(history[0], previous, plan, case, expected)

    verify_labels(plan, expected, stats, history)


def ratio(numerator: int, denominator: int) -> dict:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": round(numerator / denominator, 6) if denominator else None,
    }


def evaluate(
    cases_path: Path | str,
    mode: str = "demo",
    *,
    output: Path | str | None = None,
) -> dict:
    path = Path(cases_path)
    cases = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    labels = json.loads((path.parent / "expected" / "labels.json").read_text())
    if not cases or len({item["id"] for item in cases}) != len(cases):
        raise ValueError("Expected nonempty benchmark with unique case identifiers")
    outcomes = []
    totals: Counter = Counter()
    for case in cases:
        counter: Counter = Counter()
        outcome = {key: case[key] for key in ("id", "title", "split", "scenario")}
        outcome["rationale"] = labels[case["id"]]["rationale"]
        try:
            exercise(case, labels[case["id"]]["expected"], mode, counter)
        except (AppError, AssertionError, ValueError) as error:
            outcome["status"] = "failed"
            outcome["error"] = str(error)
        else:
            outcome["status"] = "passed"
        totals.update(counter)
        outcomes.append(outcome)
    passed = sum(outcome["status"] == "passed" for outcome in outcomes)
    metrics = {
        "requirement_coverage": ratio(
            totals["requirements_matched"], totals["requirements_expected"]
        ),
        "unsupported_scope": ratio(totals["unsupported_tasks"], totals["scoped_tasks"]),
        "valid_evidence": ratio(totals["evidence_valid"], totals["evidence_total"]),
        "unresolved_references": ratio(totals["unresolved_references"], totals["reference_total"]),
        "cycles": ratio(totals["cyclic_graphs"], totals["graphs_total"]),
        "stable_id_retention": ratio(totals["stable_retained"], totals["stable_expected"]),
        "value_and_negation_preservation": ratio(
            totals["values_preserved"], totals["values_expected"]
        ),
    }
    report = {
        "schema_version": "1.0",
        "mode": mode,
        "run_date": datetime.now(UTC).date().isoformat(),
        "total": len(outcomes),
        "passed": passed,
        "failed": len(outcomes) - passed,
        "split": dict(Counter(case["split"] for case in cases)),
        "metrics": metrics,
        "cases": outcomes,
    }
    if output is not None:
        destination = Path(output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report
