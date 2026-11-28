"""Exercise real HTTP persistence and standalone CLI entry points."""

import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from requirements_to_tasks_agent.app import create_app
from requirements_to_tasks_agent.provider import Settings
from requirements_to_tasks_agent.storage import Store

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def test_api_import_mark_compare_export_and_delete(tmp_path):
    store = Store(tmp_path)
    with TestClient(create_app(store, Settings()), base_url="http://localhost") as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/readyz").json()["live_provider_configured"] is False
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        initial = "# 🧭 Scope\r\nEditors can archive drafts.\r\nCustom retention convention."
        response = client.post(
            "/api/workspaces", json={"title": "Archive", "source_text": initial, "mode": "demo"}
        )
        assert response.status_code == 201
        prefix = f"/api/workspaces/{response.json()['id']}"
        source = client.get(f"{prefix}/source/rev-0001").json()
        assert source["lines"][1] == {
            "number": 2,
            "start": len("# 🧭 Scope\n"),
            "end": len("# 🧭 Scope\nEditors can archive drafts."),
            "text": "Editors can archive drafts.",
        }
        first = client.post(f"{prefix}/analyze").json()["plan"]
        assert first["status"] == "ready"
        assert first["requirements"][0]["actor"] == "Editors"
        marked = client.post(
            f"{prefix}/requirements",
            json={"start": source["lines"][2]["start"], "end": source["lines"][2]["end"]},
        )
        assert marked.status_code == 201
        assert (
            marked.json()["requirement"]["source_spans"][0]["quote"]
            == "Custom retention convention."
        )
        revised = client.post(
            f"{prefix}/revisions", json={"source_text": "# Scope\nEditors can archive drafts."}
        )
        assert revised.status_code == 201
        next_plan = client.post(f"{prefix}/analyze").json()["plan"]
        assert [item["state"] for item in next_plan["changes"]["requirements"]] == [
            "unchanged",
            "removed",
        ]
        explicit = client.get(f"{prefix}/changes?from_plan=1&to_plan=3")
        assert explicit.status_code == 200
        assert [
            (row["requirement_id"], row["state"]) for row in explicit.json()["requirements"]
        ] == [
            ("R-0001", "unchanged"),
        ]
        for format, content_type in (
            ("json", "application/json"),
            ("md", "text/markdown"),
            ("csv", "text/csv"),
        ):
            export = client.get(f"{prefix}/export?format={format}&plan_version=1")
            assert export.headers["content-type"].startswith(content_type)
            assert "plan-1" in export.headers["content-disposition"]
        assert (
            client.get(f"{prefix}/export?format=json&plan_version=1")
            .json()["source"]["text"]
            .startswith("# 🧭")
        )
        assert list(tmp_path.glob("*.json"))
        assert client.delete(prefix).json() == {"deleted": True}
        assert not list(tmp_path.glob("*.json"))
        assert client.get(prefix).status_code == 410
        assert client.get(prefix).json()["code"] == "WORKSPACE_EXPIRED"


def test_api_rejects_bad_upload_foreign_origin_and_live_configuration(tmp_path):
    with TestClient(create_app(Store(tmp_path), Settings()), base_url="http://localhost") as client:
        cases = [
            (("bad.csv", b"a,b"), 415, "UNSUPPORTED_FILE"),
            (("bad.md", b"\xff"), 415, "INVALID_ENCODING"),
            (("bad.md", b"x" * (256 * 1024 + 1)), 413, "INPUT_TOO_LARGE"),
        ]
        for file, status, code in cases:
            response = client.post(
                "/api/workspaces/upload",
                data={"title": "Invalid"},
                files={"file": file},
            )
            assert response.status_code == status
            assert response.json()["code"] == code
            assert response.json()["request_id"]
        payload = {
            "title": "Archive",
            "source_text": "A curator must index each file.",
            "mode": "openai_compatible",
        }
        cross_origin = client.post(
            "/api/workspaces", json=payload, headers={"Origin": "https://example.invalid"}
        )
        assert cross_origin.status_code == 403
        created = client.post("/api/workspaces", json=payload)
        prefix = f"/api/workspaces/{created.json()['id']}"
        failure = client.post(f"{prefix}/analyze")
        assert failure.status_code == 502
        assert failure.json()["code"] == "PROVIDER_NOT_CONFIGURED"
        retained = client.get(prefix).json()
        assert retained["status"] == "failed"
        assert retained["mode"] == "openai_compatible"
        recovered = client.post(f"{prefix}/analyze", json={"mode": "demo"})
        assert recovered.json()["plan"]["mode"] == "demo"
        assert recovered.json()["plan"]["requirements"][0]["actor"] == "curator"


def test_expired_workspace_removes_runtime_data(tmp_path):
    store = Store(tmp_path, ttl=0)
    with TestClient(create_app(store, Settings()), base_url="http://localhost") as client:
        response = client.post(
            "/api/workspaces",
            json={"title": "Expiry", "source_text": "Editors can archive drafts."},
        )
        prefix = f"/api/workspaces/{response.json()['id']}"
        assert client.get(prefix).json()["code"] == "WORKSPACE_EXPIRED"
        assert not list(tmp_path.glob("*.json"))


def test_cli_file_commands_and_exit_codes(tmp_path):
    def cli(*args, ioencoding=None):
        return subprocess.run(
            [sys.executable, "-m", "requirements_to_tasks_agent.cli", *(str(arg) for arg in args)],
            cwd=tmp_path,
            capture_output=True,
            check=False,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": ioencoding} if ioencoding else None,
        )

    v1 = EXAMPLES / "invoice_approval_v1.md"
    v2 = EXAMPLES / "invoice_approval_v2.md"
    plan_path = tmp_path / "plan.json"
    answered_path = tmp_path / "answered.json"
    revised_path = tmp_path / "revised.json"
    md_path = tmp_path / "plan.md"

    assert "revise" in cli("--help").stdout
    assert cli("analyze", v1, "--provider", "demo", "--output", plan_path).returncode == 0
    assert cli("analyze", v1, "--provider", "demo", "--output", plan_path).returncode == 2
    assert cli("validate", plan_path, "--source", v1).stdout.strip() == "Plan valid."
    assert cli("validate", plan_path, "--source", v2).returncode == 2
    assert (
        cli(
            "answer",
            plan_path,
            "--answers",
            EXAMPLES / "clarification_answers.json",
            "--output",
            answered_path,
        ).returncode
        == 0
    )
    assert cli("revise", answered_path, "--source", v2, "--output", revised_path).returncode == 0
    assert cli("export", revised_path, "--format", "md", "--output", md_path).returncode == 0
    assert "EUR 2,000" in md_path.read_text(encoding="utf-8")
    revised = json.loads(revised_path.read_text(encoding="utf-8"))
    assert revised["answer_applicability"][0]["disposition"] == "superseded"
    export = cli("export", revised_path, ioencoding="cp1252")
    assert export.returncode == 0, export.stderr
    exported_source = json.loads(export.stdout)["source"]
    assert exported_source["revision_id"] == "rev-0002"
    assert exported_source["text"] == revised["source"]["text"]
    assert "📋" in exported_source["text"]
    demo = cli("demo")
    assert demo.returncode == 0
    assert "Offline rules | ready" in demo.stderr
    assert (tmp_path / "demo-output/plan-v2.csv").exists()
    assert cli("demo").returncode == 2
    assert cli("demo", "--overwrite").returncode == 0


def test_rejected_selection_keeps_the_previous_plan_and_allows_retry(tmp_path):
    store = Store(tmp_path)
    source = "\n".join(
        f"REQ-{number}: Reviewers must check category {number}." for number in range(1, 101)
    )
    context = "Additional background information."
    source += f"\n{context}"
    with TestClient(create_app(store, Settings()), base_url="http://localhost") as client:
        created = client.post(
            "/api/workspaces", json={"title": "Full workspace", "source_text": source}
        )
        route = f"/api/workspaces/{created.json()['id']}"
        initial = client.post(f"{route}/analyze")
        assert initial.status_code == 200
        rejected = client.post(
            f"{route}/requirements",
            json={"start": len(source) - len(context), "end": len(source)},
        )
        assert rejected.status_code == 413
        assert rejected.json()["code"] == "INPUT_TOO_LARGE"
        state = client.get(route).json()
        assert state["status"] == "ready"
        assert state["plan"] == initial.json()["plan"]

        invalid_answer = client.post(
            f"{route}/answers",
            json={
                "answers": [{"question_id": "Q-9999", "text": "A nonexistent answer."}],
            },
        )
        assert invalid_answer.status_code == 400
        assert client.get(route).json()["status"] == "ready"

        retry = client.post(f"{route}/analyze")
        assert retry.status_code == 200
        assert len(retry.json()["plan"]["requirements"]) == 100
        assert retry.json()["plan_version"] == 2

        assert client.delete(route).json() == {"deleted": True}
        assert not list(tmp_path.iterdir())
