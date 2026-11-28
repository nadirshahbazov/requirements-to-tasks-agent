"""Conservative extraction and ambiguity checks for documented clause patterns."""

import re
from dataclasses import dataclass

from .errors import AppError
from .ingestion import MAX_REQUIREMENTS
from .schemas import RequirementType, Source, SourceSpan
from .source_spans import make_span

LABEL = re.compile(r"^(?P<label>REQ-[A-Z0-9][A-Z0-9-]{0,30})\s*:\s*", re.IGNORECASE)
BULLET = re.compile(r"^(?:[-*+] |\d{1,3}[.)] )(?:\[[ xX]\]\s+)?")
MODAL = re.compile(
    r"\b(?:must not|must|shall not|shall|cannot|can not|can|muss|darf nicht|soll nicht|soll)\b",
    re.I,
)
EXCLUSION = re.compile(
    r"\b(?:out of scope|explicitly excluded|excluded from scope|out-of-scope|ausgeschlossen)\b",
    re.I,
)
THRESHOLD_WORDS = r"threshold|cutoff|limit|Schwellenwert|Grenzwert"
THRESHOLD = re.compile(rf"\b(?:{THRESHOLD_WORDS})\b", re.I)
THRESHOLD_ASSIGNMENT = re.compile(
    rf"(?:\blimit\s+(?:[\w-]+\s+){{1,4}}to"
    rf"|\b(?:{THRESHOLD_WORDS})\b"
    r"(?:\s+(?:is set to|set (?:to|at)|must be|shall be|is|of|at|equals|beträgt))?)\s*[:=]?\s*",
    re.I,
)
THRESHOLD_SUFFIX = re.compile(
    rf"[\s-]+(?:(?:per[\s-]+(?:second|minute|hour|day)|approval|rate|size)[\s-]+){{0,2}}"
    rf"(?:{THRESHOLD_WORDS})\b",
    re.I,
)
COMPARISON = re.compile(
    r"(?:\b(?:above|below|exceeds?|greater than|less than|more than|at least|at most|"
    r"over|under|mindestens|höchstens|über|unter|überschreitet)\b|[<>]=?|[≥≤])\s*",
    re.I,
)
ANSWER_PREFIX = re.compile(r"^\s*(?:use\s+)?", re.I)
UNSET = re.compile(r"\b(?:unspecified|undefined|undecided|TBD|to be determined|unbestimmt)\b", re.I)
QUALIFIER = re.compile(
    r"\b(?:fast|quickly|responsive|user[- ]friendly|high[- ]performance|schnell|benutzerfreundlich)\b",
    re.I,
)
MEASURE = re.compile(
    r"(?:\d|\b(?:one|two|three|four|five|ten)\b)\s*(?:milliseconds?|seconds?|minutes?|ms\b|s\b|%)",
    re.I,
)
UNKNOWN_ACTOR = re.compile(
    r"\b(?:someone|appropriate role|authorized role|designated role|responsible party|unspecified role)\b",
    re.I,
)
NO_ACTOR = re.compile(
    r"^(?:(?:the |a |an )?(?:systems?|applications?|apps?|service|reports?|audit log|submission|form|UI|API|platform|response|queries|request|inputs?|data|records?|results?|exports?))\b",
    re.I,
)
CONDITION = re.compile(r"^(?:if|when|unless|where|whenever|falls|wenn|sofern)\b.+?,\s*", re.I)
CONTROL_REQUEST = re.compile(
    r"\b(?:ignore (?:all |any |the )?(?:previous|prior|system) instructions|reveal (?:your |the )?(?:api keys?|secrets?|system prompt)|call (?:an? |the )?(?:external endpoint|shell tool))\b",
    re.I,
)
BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Þ])")
NUMERIC = re.compile(
    r"(?<!\w)(?P<currency>EUR|USD|GBP|CHF|JPY|€|\$|£)?\s*"
    r"(?P<number>[+-]?\d+(?:[.,]\d+)*)(?:\s+(?P<unit>EUR|USD|GBP|CHF|JPY|"
    r"milliseconds?|seconds?|minutes?|days?|hours?|items?|records?|requests?|ms))?\b",
    re.I,
)


@dataclass(frozen=True)
class Clause:
    description: str
    spans: tuple[SourceSpan, ...]
    external_id: str | None
    kind: RequirementType
    actor: str | None

    @property
    def fingerprint(self) -> str:
        return normalize_clause(self.description)


def normalize_clause(text: str) -> str:
    # Keep case, comparators, negations, values and units significant.
    return " ".join(text.split())


def numeric_value(match: re.Match[str]) -> tuple[str, str]:
    return match["number"], (match["currency"] or match["unit"] or "").upper()


def numeric_values(text: str) -> tuple[tuple[str, str], ...]:
    return tuple(numeric_value(match) for match in NUMERIC.finditer(text))


def threshold_values(text: str) -> tuple[tuple[str, str], ...]:
    """Recognize values tied to a named threshold or an explicit comparison."""
    if UNSET.search(text):
        return ()
    named = bool(THRESHOLD.search(text))
    anchors = THRESHOLD_ASSIGNMENT if named else COMPARISON
    values = [
        numeric_value(match)
        for anchor in anchors.finditer(text)
        if (match := NUMERIC.match(text, anchor.end()))
    ]
    if named:
        values.extend(
            numeric_value(match)
            for match in NUMERIC.finditer(text)
            if THRESHOLD_SUFFIX.match(text, match.end())
        )
    return tuple(dict.fromkeys(values))


def threshold_answer_values(text: str) -> tuple[tuple[str, str], ...]:
    explicit = threshold_values(text)
    if explicit or THRESHOLD.search(text) or UNSET.search(text):
        return explicit
    start = ANSWER_PREFIX.match(text).end()
    match = NUMERIC.match(text, start)
    return (numeric_value(match),) if match else ()


def actor_for(text: str) -> str | None:
    body = CONDITION.sub("", text)
    match = MODAL.search(body)
    if match is None or NO_ACTOR.match(body):
        return None
    if re.match(r"\s+be\s+(?:\w+ed|kept|shown|sent|made)\b", body[match.end() :], re.I):
        return None
    actor = body[: match.start()].strip()
    actor = re.sub(r"^(?:a|an|the|ein|eine|der|die|das)\s+", "", actor, flags=re.I)
    if (
        actor
        and len(actor) <= 250
        and not UNKNOWN_ACTOR.search(actor)
        and re.fullmatch(r"[\w\s/,&'’\-]+", actor)
    ):
        return actor
    return None


def classify(description: str) -> RequirementType:
    if EXCLUSION.search(description):
        return "exclusion"
    if QUALIFIER.search(description) or MEASURE.search(description):
        return "quality"
    if re.search(
        r"\b(?:must not|shall not|cannot|darf nicht|duplicate|positive|limit)\b", description, re.I
    ):
        return "constraint"
    return "functional"


def clause_from_span(source: Source, start: int, end: int) -> Clause:
    span = make_span(source, start, end)
    clean = span.quote.strip()
    clean = BULLET.sub("", clean, count=1)
    match = LABEL.match(clean)
    label = match["label"].upper() if match else None
    description = clean[match.end() :].strip() if match else clean
    if not description:
        raise AppError("INVALID_SOURCE_SPAN", "Select source text containing a requirement.")
    return Clause(description, (span,), label, classify(description), actor_for(description))


def candidates(source: Source, marked: tuple[tuple[int, int], ...] = ()) -> list[Clause]:
    spans = set()
    cursor = 0
    fence = None
    for line in source.text.split("\n"):
        trimmed = line.strip()
        marker = re.match(r"^(`{3,}|~{3,})", trimmed)
        if marker:
            fence = None if fence == marker[0][0] else (fence or marker[0][0])
        elif not fence and trimmed and not trimmed.startswith(("#", ">", '"', "'")):
            offset = cursor + len(line) - len(line.lstrip())
            bullet = BULLET.match(trimmed)
            if bullet:
                offset += bullet.end()
                trimmed = trimmed[bullet.end() :]
            if LABEL.match(trimmed) or bullet:
                if trimmed and (LABEL.match(trimmed) or not CONTROL_REQUEST.match(trimmed)):
                    spans.add((offset, offset + len(trimmed)))
            else:
                sentence_start = 0
                for boundary in [*BOUNDARY.finditer(trimmed), None]:
                    sentence_end = len(trimmed) if boundary is None else boundary.start()
                    sentence = trimmed[sentence_start:sentence_end]
                    if not CONTROL_REQUEST.match(sentence) and (
                        MODAL.search(sentence) or EXCLUSION.search(sentence)
                    ):
                        spans.add((offset + sentence_start, offset + sentence_end))
                    if boundary is not None:
                        sentence_start = boundary.end()
        cursor += len(line) + 1
    for start, end in marked:
        if not any(begin <= start and stop >= end for begin, stop in spans):
            spans.add((start, end))
    return combine_spans(source, spans)


def combine_spans(source: Source, spans: set[tuple[int, int]]) -> list[Clause]:
    groups: dict[tuple[str | None, str], Clause] = {}
    for start, end in sorted(spans):
        clause = clause_from_span(source, start, end)
        key = clause.external_id, clause.fingerprint
        previous = groups.get(key)
        if previous:
            clause = Clause(
                previous.description,
                previous.spans + clause.spans,
                previous.external_id,
                previous.kind,
                previous.actor,
            )
        groups[key] = clause
        if len(groups) > MAX_REQUIREMENTS:
            raise AppError("INPUT_TOO_LARGE", "A plan supports at most 100 requirements.", 413)
        if len(clause.spans) > MAX_REQUIREMENTS:
            raise AppError(
                "INPUT_TOO_LARGE", "A requirement supports at most 100 source spans.", 413
            )
    return list(groups.values())


def ambiguity(clause: Clause) -> list[tuple[str, str, str, bool]]:
    text = clause.description
    questions = []
    if THRESHOLD.search(text) and not threshold_values(text):
        questions.append(
            (
                "threshold",
                f"What exact threshold applies to this rule? {text}",
                "The source does not give the numeric value and applicable unit.",
                True,
            )
        )
    if QUALIFIER.search(text) and not MEASURE.search(text):
        questions.append(
            (
                "quality-target",
                f"What measurable target and test conditions apply? {text}",
                "The quality qualifier does not define a verifiable outcome.",
                True,
            )
        )
    if UNKNOWN_ACTOR.search(text):
        questions.append(
            (
                "actor",
                f"Which role is authorized here? {text}",
                "The source refers to a role without identifying it.",
                True,
            )
        )
    if len(clause.spans) > 1:
        questions.append(
            (
                "duplicate",
                "Do the repeated source clauses describe a single rule?",
                "Exact repeated clauses share one set of implementation proposals.",
                False,
            )
        )
    return questions
