"""Deterministic plan interchange and spreadsheet-safe task exports."""

import csv
import io
import unicodedata

from .errors import AppError
from .schemas import Plan

EXPORT_FORMATS = {
    "json": ("application/json; charset=utf-8", "json"),
    "md": ("text/markdown; charset=utf-8", "md"),
    "csv": ("text/csv; charset=utf-8", "csv"),
    "requirements-csv": ("text/csv; charset=utf-8", "csv"),
}


def spreadsheet_safe(value: str) -> str:
    for char in value:
        if char.isspace() or unicodedata.category(char) in {"Cc", "Cf"}:
            continue
        return "'" + value if char in "=+-@" else value
    return value


def _csv(plan: Plan, requirements: bool = False) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    if requirements:
        writer.writerow(["id", "description", "type", "actor", "source_lines", "status"])
        for requirement in plan.requirements:
            writer.writerow(
                spreadsheet_safe(value)
                for value in [
                    requirement.id,
                    requirement.description,
                    requirement.type,
                    requirement.actor or "",
                    " ".join(
                        f"{span.line_start}-{span.line_end}" for span in requirement.source_spans
                    ),
                    requirement.extraction_status,
                ]
            )
    else:
        writer.writerow(
            [
                "id",
                "title",
                "description",
                "kind",
                "origin",
                "requirement_ids",
                "criterion_ids",
                "dependencies",
                "blockers",
            ]
        )
        for task in plan.tasks:
            writer.writerow(
                spreadsheet_safe(value)
                for value in [
                    task.id,
                    task.title,
                    task.description,
                    task.kind,
                    task.origin,
                    " ".join(task.requirement_ids),
                    " ".join(task.criterion_ids),
                    " ".join(
                        edge.predecessor_id
                        for edge in plan.dependencies
                        if edge.successor_id == task.id
                    ),
                    " ".join(task.blockers),
                ]
            )
    return out.getvalue()


def _text(text: str | None) -> str:
    if not text:
        return "Unresolved"
    safe = (
        text.replace("\\", "\\\\").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
    for char in "`[]*_!|":
        safe = safe.replace(char, "\\" + char)
    return " ".join(safe.splitlines())


def _markdown(plan: Plan) -> str:
    mode = "Offline rules" if plan.mode == "demo" else "Live AI"
    out = [
        "# Requirements implementation plan",
        "",
        f"**{mode}** · **{plan.status}** · Source `{plan.source_revision_id}` · "
        f"Plan {plan.plan_version}",
        "",
    ]

    def section(title: str, items):
        out.extend([f"## {title}", ""])
        out.extend(list(items) or ["None recorded."])
        out.append("")

    section(
        "Requirements",
        (
            f"- **{r.id}** · {r.type} · {r.extraction_status} — {_text(r.description)} "
            f"(lines {', '.join(f'{span.line_start}–{span.line_end}' for span in r.source_spans)})"
            for r in plan.requirements
        ),
    )
    section(
        "Questions",
        (
            f"- **{q.id}** · {q.state} · {', '.join(q.requirement_ids)} — {_text(q.question)}"
            + (f" · Answer `{q.answer_id}`" if q.answer_id else "")
            for q in plan.questions
        ),
    )
    section(
        "Assumptions",
        (
            f"- **{a.id}** · {a.state} · {a.origin} — {_text(a.value)}. {_text(a.reason)}"
            for a in plan.assumptions
        ),
    )
    section(
        "Clarification history",
        (
            f"- **{a.id}** · {a.source_revision_id} · {a.question_id} — {_text(a.text)} "
            f"({next((item.disposition for item in plan.answer_applicability if item.answer_id == a.id), 'unresolved')})"
            for a in plan.clarification_answers
        ),
    )
    section(
        "Stories",
        (
            f"- **{s.id}** · Proposed · {', '.join(s.requirement_ids)} — "
            f"Actor {_text(s.actor)}. Goal {_text(s.goal)}. Benefit {_text(s.benefit)}."
            for s in plan.stories
        ),
    )
    section(
        "Acceptance criteria",
        (
            f"- **{c.id}** · {c.readiness} · {', '.join(c.requirement_ids)} — {_text(c.condition)} "
            f"Expected: {_text(c.outcome)}."
            + (f" Blocked by {', '.join(c.blocked_by)}." if c.blocked_by else "")
            + "".join(
                f" Evidence: {_text(evidence.quote)}"
                + (
                    f" (lines {evidence.span.line_start}–{evidence.span.line_end})"
                    if evidence.span
                    else f" ({evidence.answer_id})"
                )
                for evidence in c.evidence
            )
            for c in plan.criteria
        ),
    )
    section(
        "Tasks",
        (
            f"- **{t.id}** · {t.kind} · Proposed · {', '.join(t.requirement_ids)} "
            f"· {', '.join(t.criterion_ids)} — {_text(t.title)}. {_text(t.description)}"
            + (f" Blocked by {', '.join(t.blockers)}." if t.blockers else "")
            for t in plan.tasks
        ),
    )
    section(
        "Dependencies",
        (
            f"- **{d.predecessor_id} → {d.successor_id}** — {_text(d.reason)}"
            for d in plan.dependencies
        ),
    )
    section(
        "Validation",
        [
            "- Evidence, references, identity registry and dependency graph passed structural checks.",
            *(f"- {_text(note)}" for note in plan.validation.notes),
            f"- Topological order: {', '.join(plan.validation.topological_order) or 'empty'}.",
        ],
    )
    return "\n".join(out)


def render(plan: Plan, format: str) -> str:
    if format == "json":
        return plan.model_dump_json(indent=2) + "\n"
    if format == "md":
        return _markdown(plan)
    if format in {"csv", "requirements-csv"}:
        return _csv(plan, requirements=format == "requirements-csv")
    raise AppError("INVALID_EXPORT_FORMAT", "Choose json, md, csv, or requirements-csv.")
