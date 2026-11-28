"""FastAPI routes for the local source-linked planning application."""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from importlib.resources import files
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from .change_impact import calculate_change_impact
from .errors import AppError
from .exports import EXPORT_FORMATS, render
from .ingestion import BOUNDS, MAX_BYTES, ingest
from .orchestrator import analyze
from .provider import Provider, Settings
from .schemas import AnswerInput, Identifier, Mode, Record, ShortText
from .source_spans import make_span
from .storage import Store, Workspace
from .web import install_http_guards

PACKAGE = Path(__file__).resolve().parent


class CreateBody(Record):
    title: ShortText
    source_text: str
    mode: Mode | None = None


class RunBody(Record):
    mode: Mode | None = None


class RevisionBody(Record):
    source_text: str
    filename: ShortText = "revision.md"


class MarkBody(Record):
    start: int = Field(ge=0, lt=60_000)
    end: int = Field(gt=0, le=60_000)


class AnswersBody(Record):
    answers: list[AnswerInput] = Field(min_length=1, max_length=100)


def example(name: str) -> bytes:
    return files(__package__).joinpath("examples", name).read_bytes()


def _metadata(workspace: Workspace, plan: bool = True) -> dict:
    return {
        "id": workspace.id,
        "title": workspace.title,
        "mode": workspace.mode,
        "status": workspace.status,
        "source_revision_id": workspace.source.revision_id,
        "bounds": BOUNDS,
        "revisions": [
            {"id": source.revision_id, "filename": source.filename, "sha256": source.sha256}
            for source in workspace.revisions
        ],
        "plan_versions": [
            {
                "version": row.plan_version,
                "source_revision_id": row.source_revision_id,
                "status": row.status,
            }
            for row in workspace.plans
        ],
        "plan": workspace.plan if plan else None,
    }


def create_app(
    store: Store | None = None,
    settings: Settings | None = None,
    provider_factory: Callable[[Settings], Provider] | None = None,
) -> FastAPI:
    store = store or Store()
    settings = settings or Settings.from_env()
    if settings.provider not in {"demo", "openai_compatible"}:
        raise ValueError("LLM_PROVIDER must be demo or openai_compatible.")
    default_mode: Mode = "openai_compatible" if settings.provider == "openai_compatible" else "demo"
    live_settings = replace(settings, provider="openai_compatible")

    async def expire_workspaces() -> None:
        while True:
            await asyncio.to_thread(store.expire)
            await asyncio.sleep(300)

    @asynccontextmanager
    async def lifespan(_app):
        cleanup = asyncio.create_task(expire_workspaces())
        try:
            yield
        finally:
            cleanup.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup

    application = FastAPI(
        title="Requirements-to-Tasks Agent",
        version="0.1.1",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    install_http_guards(application, max_body_bytes=1_600_000)
    application.mount("/static", StaticFiles(directory=PACKAGE / "static"), name="static")

    @application.get("/", include_in_schema=False, response_class=HTMLResponse)
    def home():
        return (PACKAGE / "templates/index.html").read_text(encoding="utf-8")

    @application.get("/healthz")
    def health():
        return {"status": "ok"}

    @application.get("/readyz")
    def readiness():
        return {
            "offline_core_ready": True,
            "live_provider_configured": live_settings.live_available,
            "default_mode": default_mode,
        }

    @application.get("/api/examples/{version}")
    def load_example(version: Literal["v1", "v2"]):
        name = f"invoice_approval_{version}.md"
        return {
            "title": "Invoice approval",
            "filename": name,
            "source_text": example(name).decode(),
        }

    @application.post("/api/workspaces", status_code=201)
    def create(body: CreateBody):
        source = ingest(body.source_text)
        return _metadata(store.create(body.title, source, body.mode or default_mode), plan=False)

    @application.post("/api/workspaces/upload", status_code=201)
    def upload(
        file: Annotated[UploadFile, File()],
        title: Annotated[ShortText, Form()],
        mode: Annotated[Mode | None, Form()] = None,
    ):
        source = ingest(file.file.read(MAX_BYTES + 1), file.filename or "document.md")
        return _metadata(store.create(title, source, mode or default_mode), plan=False)

    def run(
        workspace: Workspace,
        answers: tuple[AnswerInput, ...] = (),
        *,
        new_mark: tuple[int, int] | None = None,
    ):
        if len(workspace.plans) >= 100:
            raise AppError(
                "INPUT_TOO_LARGE",
                "A workspace retains up to 100 plans. Import into a new workspace.",
                413,
            )
        revision = workspace.source.revision_id
        marks = list(workspace.marked.get(revision, ()))
        if new_mark is not None and new_mark not in marks:
            marks.append(new_mark)

        try:
            provider = (
                (
                    provider_factory(live_settings)
                    if provider_factory
                    else Provider(live_settings, max_calls=6, deadline_seconds=180)
                )
                if workspace.mode == "openai_compatible"
                else None
            )
            plan = analyze(
                workspace.id,
                workspace.source,
                workspace.mode,
                workspace.plan,
                answers,
                marks,
                provider,
            )
        except AppError as error:
            if error.status_code >= 500:
                workspace.status = "failed"
                store.save(workspace)
            raise

        if new_mark is not None:
            workspace.marked[revision] = marks
        workspace.plans.append(plan)
        workspace.status = plan.status
        return {"plan_version": plan.plan_version, "status": plan.status, "plan": plan}

    @application.post("/api/workspaces/{identity}/analyze")
    def execute(identity: str, body: RunBody | None = None):
        with store.access(identity) as workspace:
            if body and body.mode:
                workspace.mode = body.mode
            return run(workspace)

    @application.get("/api/workspaces/{identity}")
    def inspect(identity: str):
        with store.access(identity, write=False) as workspace:
            return _metadata(workspace)

    @application.get("/api/workspaces/{identity}/source/{revision}")
    def read_source(identity: str, revision: Identifier):
        with store.access(identity, write=False) as workspace:
            source = next(
                (item for item in workspace.revisions if item.revision_id == revision), None
            )
            if source is None:
                raise AppError("UNKNOWN_REFERENCE", "This source revision is unavailable.", 404)
            lines = []
            start = 0
            for number, line in enumerate(source.text.split("\n"), 1):
                lines.append(
                    {"number": number, "start": start, "end": start + len(line), "text": line}
                )
                start += len(line) + 1
            return {"source": source, "lines": lines}

    @application.post("/api/workspaces/{identity}/requirements", status_code=201)
    def mark_requirement(identity: str, body: MarkBody):
        with store.access(identity) as workspace:
            span = make_span(workspace.source, body.start, body.end)
            if not span.quote.strip():
                raise AppError("INVALID_SOURCE_SPAN", "Select meaningful text in the source.")
            spans = workspace.marked.get(workspace.source.revision_id, ())
            pair = span.start, span.end
            if len(spans) >= 100 and pair not in spans:
                raise AppError(
                    "INPUT_TOO_LARGE", "You can mark up to 100 source spans per revision.", 413
                )
            result = run(workspace, new_mark=pair)
            record = next(
                (
                    req
                    for req in result["plan"].requirements
                    if any(
                        item.start <= span.start and item.end >= span.end
                        for item in req.source_spans
                    )
                ),
                None,
            )
            return {"requirement": record, **result}

    @application.post("/api/workspaces/{identity}/answers")
    def clarify(identity: str, body: AnswersBody):
        with store.access(identity) as workspace:
            if (
                workspace.plan is None
                or workspace.plan.source_revision_id != workspace.source.revision_id
            ):
                raise AppError(
                    "UNKNOWN_REFERENCE",
                    "Analyze the current source before answering its questions.",
                )
            return run(workspace, tuple(body.answers))

    @application.post("/api/workspaces/{identity}/revisions", status_code=201)
    def revise(identity: str, body: RevisionBody):
        with store.access(identity) as workspace:
            if len(workspace.revisions) >= 50:
                raise AppError("INPUT_TOO_LARGE", "A workspace retains up to 50 revisions.", 413)
            revision_id = f"rev-{len(workspace.revisions) + 1:04d}"
            source = ingest(body.source_text, body.filename, revision_id)
            workspace.revisions.append(source)
            workspace.status = "imported"
            return _metadata(workspace)

    @application.get("/api/workspaces/{identity}/changes")
    def changes(
        identity: str,
        from_plan: int | None = None,
        to_plan: int | None = None,
        from_revision: Identifier | None = None,
        to_revision: Identifier | None = None,
    ):
        with store.access(identity, write=False) as workspace:
            current = _retained(workspace, to_plan, to_revision)
            if from_plan is not None or from_revision is not None:
                previous = _retained(workspace, from_plan, from_revision)
                if previous.plan_version >= current.plan_version:
                    raise AppError(
                        "INVALID_INPUT", "Select an earlier plan as the comparison baseline."
                    )
            else:
                previous = next(
                    (
                        part
                        for part in workspace.plans
                        if part.plan_version == current.plan_version - 1
                    ),
                    None,
                )
            return calculate_change_impact(previous, current)

    @application.get("/api/workspaces/{identity}/export")
    def export(identity: str, format: str = "json", plan_version: int | None = None):
        if format not in EXPORT_FORMATS:
            raise AppError("INVALID_EXPORT_FORMAT", "Choose json, md, csv, or requirements-csv.")
        with store.access(identity, write=False) as workspace:
            plan = _retained(workspace, plan_version)
            content_type, extension = EXPORT_FORMATS[format]
            name = f"requirements-{plan.source_revision_id}-plan-{plan.plan_version}"
            if format == "requirements-csv":
                name += "-source-rows"
            return Response(
                render(plan, format),
                headers={
                    "content-type": content_type,
                    "content-disposition": f'attachment; filename="{name}.{extension}"',
                },
            )

    @application.delete("/api/workspaces/{identity}")
    def remove(identity: str):
        store.delete(identity)
        return {"deleted": True}

    return application


def _retained(workspace: Workspace, version: int | None, revision: str | None = None):
    for plan in reversed(workspace.plans):
        if (version is None or plan.plan_version == version) and (
            revision is None or plan.source_revision_id == revision
        ):
            return plan
    raise AppError("UNKNOWN_REFERENCE", "No plan matches the selected version.", 404)


app = create_app()
