"""Exact Unicode code-point source locations and evidence constructors."""

from .errors import AppError
from .schemas import Answer, Evidence, Source, SourceSpan


def make_span(source: Source, start: int, end: int) -> SourceSpan:
    if not 0 <= start < end <= len(source.text) or end - start > 4_000:
        raise AppError("INVALID_SOURCE_SPAN", "Select between 1 and 4,000 source characters.")
    return SourceSpan(
        source_revision_id=source.revision_id,
        start=start,
        end=end,
        quote=source.text[start:end],
        line_start=source.text.count("\n", 0, start) + 1,
        line_end=source.text.count("\n", 0, end - 1) + 1,
    )


def verify_span(source: Source, span: SourceSpan) -> None:
    if span != make_span(source, span.start, span.end):
        raise AppError(
            "INVALID_SOURCE_SPAN", "A source quote or location does not match its revision."
        )


def read_source_segment(source: Source, start: int, end: int) -> str:
    return make_span(source, start, end).quote


def source_evidence(span: SourceSpan) -> Evidence:
    return Evidence(kind="source", quote=span.quote, span=span)


def answer_evidence(answer: Answer) -> Evidence:
    return Evidence(kind="clarification", quote=answer.text, answer_id=answer.id)
