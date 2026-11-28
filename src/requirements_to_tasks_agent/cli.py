"""Standalone requirements-agent commands using the same services as the HTTP app."""

import argparse
import json
import sys
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

import uvicorn
from pydantic import TypeAdapter, ValidationError

from .errors import AppError
from .eval_runner import evaluate
from .exports import EXPORT_FORMATS, render
from .ingestion import MAX_BYTES, ingest
from .orchestrator import analyze
from .provider import ProviderError, Settings
from .schemas import AnswerInput, Plan
from .validation import validate_plan

PROVIDERS = ("demo", "openai_compatible")


def _read(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise AppError("INPUT_TOO_LARGE", "The input file exceeds the supported size.", 413)
    return data


def _source(path: Path, revision: str = "rev-0001"):
    return ingest(_read(path, MAX_BYTES), path.name, revision)


def _plan(path: Path) -> Plan:
    return validate_plan(Plan.model_validate_json(_read(path, 64 * 1024 * 1024)))


def _answers(data: bytes) -> list[AnswerInput]:
    answers = TypeAdapter(list[AnswerInput]).validate_json(data, strict=True)
    if not 1 <= len(answers) <= 100:
        raise AppError("INPUT_TOO_LARGE", "Supply between one and 100 clarification answers.")
    return answers


def _write(path: Path, content: str, overwrite: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w" if overwrite else "x", encoding="utf-8", newline="") as stream:
        stream.write(content)


def _write_stdout(content: str) -> None:
    # Keep redirected output UTF-8 and preserve the export's line endings.
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:
        sys.stdout.write(content)
    else:
        stream.write(content.encode("utf-8"))


def _report(plan: Plan) -> None:
    mode = "Offline rules" if plan.mode == "demo" else "Live AI"
    unresolved = sum(question.state == "open" for question in plan.questions)
    print(
        f"{mode} | {plan.status} | {len(plan.requirements)} requirements | "
        f"{unresolved} open questions",
        file=sys.stderr,
    )


def _output(plan: Plan, path: Path | None, overwrite: bool, format: str = "json") -> None:
    _report(plan)
    content = render(plan, format)
    if path:
        _write(path, content, overwrite)
        print(path, file=sys.stderr)
    else:
        _write_stdout(content)


def _bundled(filename: str) -> bytes:
    return files(__package__).joinpath("examples", filename).read_bytes()


def _demo(args) -> None:
    workspace = f"w-{uuid4().hex}"
    first = ingest(_bundled("invoice_approval_v1.md"), "invoice_approval_v1.md")
    initial = analyze(workspace, first)
    clarified = analyze(
        workspace,
        first,
        previous=initial,
        answers=_answers(_bundled("clarification_answers.json")),
    )
    second = ingest(_bundled("invoice_approval_v2.md"), "invoice_approval_v2.md", "rev-0002")
    revised = analyze(workspace, second, previous=clarified)
    outputs = {
        "plan-v1.json": render(initial, "json"),
        "plan-answered.json": render(clarified, "json"),
        "plan-v2.json": render(revised, "json"),
        "plan-v2.md": render(revised, "md"),
        "plan-v2.csv": render(revised, "csv"),
        "changes.json": revised.changes.model_dump_json(indent=2) + "\n",
    }
    for name in outputs:
        path = args.output_dir / name
        if not args.overwrite and path.exists():
            raise FileExistsError(path)
    for name, content in outputs.items():
        path = args.output_dir / name
        _write(path, content, args.overwrite)
        _write_stdout(f"{path}\n")
    _report(revised)


def _with_output(parser: argparse.ArgumentParser):
    parser.add_argument("--output", type=Path, help="Write to a file. Defaults to stdout.")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output file.")


def _parser():
    parser = argparse.ArgumentParser(
        prog="requirements-agent",
        description="Generate and inspect source-linked requirements plans.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Start the local browser app.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    demo = sub.add_parser("demo", help="Run the bundled example in Offline rules mode.")
    demo.add_argument("--output-dir", type=Path, default=Path("./demo-output"))
    demo.add_argument("--overwrite", action="store_true")
    new = sub.add_parser("analyze", help="Plan a new .txt or .md document.")
    new.add_argument("source", type=Path)
    new.add_argument("--provider", choices=PROVIDERS)
    _with_output(new)
    validate = sub.add_parser("validate", help="Validate a JSON plan and optional matching source.")
    validate.add_argument("plan", type=Path)
    validate.add_argument("--source", type=Path)
    export = sub.add_parser(
        "export", help="Export a saved plan without guessing at missing values."
    )
    export.add_argument("plan", type=Path)
    export.add_argument("--format", choices=EXPORT_FORMATS, default="json")
    _with_output(export)
    answer = sub.add_parser("answer", help="Apply a JSON list of exact clarification answers.")
    answer.add_argument("plan", type=Path)
    answer.add_argument("--answers", required=True, type=Path)
    answer.add_argument("--provider", choices=PROVIDERS)
    _with_output(answer)
    revise = sub.add_parser("revise", help="Create a plan from a revised document.")
    revise.add_argument("plan", type=Path)
    revise.add_argument("--source", required=True, type=Path)
    revise.add_argument("--provider", choices=PROVIDERS)
    _with_output(revise)
    bench = sub.add_parser("evaluate", help="Run the independently labelled fixture benchmark.")
    bench.add_argument("--cases", type=Path, default=Path("evals/cases.jsonl"))
    bench.add_argument("--provider", choices=PROVIDERS, default="demo")
    _with_output(bench)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "serve":
            uvicorn.run(
                "requirements_to_tasks_agent.app:app",
                host=args.host,
                port=args.port,
                access_log=False,
            )
        elif args.command == "demo":
            _demo(args)
        elif args.command == "analyze":
            mode = args.provider or Settings.from_env().provider
            if mode not in PROVIDERS:
                raise AppError("PROVIDER_NOT_CONFIGURED", "Choose demo or openai_compatible.", 502)
            plan = analyze(f"w-{uuid4().hex}", _source(args.source), mode=mode)
            _output(plan, args.output, args.overwrite)
        elif args.command == "evaluate":
            summary = evaluate(args.cases, args.provider)
            content = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
            if args.output:
                _write(args.output, content, args.overwrite)
            else:
                _write_stdout(content)
            return 1 if summary["failed"] else 0
        else:
            plan = _plan(args.plan)
            if args.command == "validate":
                if args.source and _source(args.source).sha256 != plan.source_sha256:
                    raise AppError(
                        "INVALID_SOURCE_SPAN",
                        "The supplied source differs from the stored revision.",
                    )
                _report(plan)
                print("Plan valid.")
            elif args.command == "export":
                _output(plan, args.output, args.overwrite, args.format)
            elif args.command == "answer":
                new = analyze(
                    plan.workspace_id,
                    plan.source,
                    args.provider or plan.mode,
                    previous=plan,
                    answers=_answers(_read(args.answers, 512 * 1024)),
                )
                _output(new, args.output, args.overwrite)
            elif args.command == "revise":
                prior = plan.source_revision_id.removeprefix("rev-")
                number = int(prior) + 1 if prior.isdecimal() else plan.plan_version + 1
                source = _source(args.source, f"rev-{number:04d}")
                new = analyze(plan.workspace_id, source, args.provider or plan.mode, previous=plan)
                _output(new, args.output, args.overwrite)
    except (ProviderError, AppError) as error:
        print(f"{error.code}: {error.message}", file=sys.stderr)
        return 3 if isinstance(error, ProviderError) or error.status_code >= 500 else 2
    except FileExistsError:
        print("OUTPUT_EXISTS: Add --overwrite to replace an existing output.", file=sys.stderr)
        return 2
    except (OSError, ValidationError, ValueError):
        print("INVALID_INPUT: Check the input file, JSON schema, or output path.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
