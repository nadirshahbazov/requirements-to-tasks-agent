"""Exercise the requirements orchestration with controlled provider responses."""

import json

import httpx
from fastapi.testclient import TestClient

from requirements_to_tasks_agent.app import create_app
from requirements_to_tasks_agent.provider import Provider, Settings
from requirements_to_tasks_agent.storage import Store

SOURCE = "REQ-01: An operator can freeze a batch."
SETTINGS = Settings(base_url="http://127.0.0.1:9911/v1", model="synthetic-test-model")


def app_with_drafts(tmp_path, drafts):
    calls = []
    remaining = iter(drafts)

    def respond(request):
        calls.append(json.loads(request.content))
        draft = next(remaining)
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(draft)}}],
                "usage": {"prompt_tokens": 30, "completion_tokens": 20, "total_tokens": 50},
            },
        )

    def provider(settings):
        return Provider(settings, max_calls=6, transport=httpx.MockTransport(respond))

    return create_app(Store(tmp_path), SETTINGS, provider), calls


def create(client, mode):
    response = client.post(
        "/api/workspaces",
        json={"title": "Batch control", "source_text": SOURCE, "mode": mode},
    )
    assert response.status_code == 201
    return f"/api/workspaces/{response.json()['id']}"


def model_task(purpose):
    return {
        "requirement_index": 0,
        "criterion_indexes": [],
        "purpose": purpose,
        "title": "Review the state transition",
        "description": "Review how freezing interacts with permitted batch operations.",
        "kind": "analysis",
        "rationale": "Surface technical questions during implementation.",
    }


def test_live_grounded_proposals_and_actual_usage_with_mock_transport(tmp_path):
    extraction = {"requirements": [{"start": 0, "end": len(SOURCE), "quote": SOURCE}]}
    proposals = {"tasks": [model_task("transition-review")]}
    app, calls = app_with_drafts(tmp_path, [extraction, proposals])
    with TestClient(app, base_url="http://localhost") as client:
        route = create(client, "openai_compatible")
        response = client.post(f"{route}/analyze")
        assert response.status_code == 200
        plan = response.json()["plan"]

    assert suggestions(calls[0])[-1]["content"] == SOURCE
    assert "An operator can freeze a batch." in suggestions(calls[1])[-1]["content"]
    assert plan["mode"] == "openai_compatible"
    assert plan["run_metadata"]["model"] == "synthetic-test-model"
    assert plan["run_metadata"]["provider_calls"] == 2
    assert plan["run_metadata"]["usage"]["total_tokens"] == 100
    task = next(row for row in plan["tasks"] if row["purpose"] == "transition-review")
    assert task["origin"] == "implementation_proposal"
    assert task["requirement_ids"] == ["R-0001"]
    assert plan["requirements"][0]["source_spans"][0]["quote"] == SOURCE


def suggestions(payload):
    return payload["messages"]


def test_live_cyclic_draft_gets_one_repair_and_retains_prior_plan(tmp_path):
    extraction = {"requirements": []}
    cycle = {
        "tasks": [model_task("prepare"), model_task("review")],
        "dependencies": [
            {"predecessor_index": 0, "successor_index": 1, "reason": "Review follows preparation."},
            {"predecessor_index": 1, "successor_index": 0, "reason": "Preparation follows review."},
        ],
    }
    app, calls = app_with_drafts(tmp_path, [extraction, cycle, cycle])
    with TestClient(app, base_url="http://localhost") as client:
        route = create(client, "demo")
        initial = client.post(f"{route}/analyze").json()["plan"]
        response = client.post(f"{route}/analyze", json={"mode": "openai_compatible"})
        assert response.status_code == 502
        error = response.json()
        assert error["code"] == "GRAPH_CYCLE"
        assert error["message"].count("→") == 2
        assert client.get(route).json()["status"] == "failed"
        assert client.get(f"{route}/export").json() == initial

    assert len(calls) == 3
    assert "GRAPH_CYCLE" in suggestions(calls[-1])[-1]["content"]


def test_incomplete_threshold_answer_remains_visible_and_unresolved(tmp_path):
    app = create_app(Store(tmp_path), Settings())
    with TestClient(app, base_url="http://localhost") as client:
        response = client.post(
            "/api/workspaces",
            json={
                "title": "Threshold",
                "source_text": "REQ-01: Reviewers must verify batches over a threshold.",
            },
        )
        route = f"/api/workspaces/{response.json()['id']}"
        client.post(f"{route}/analyze")
        reply = {"question_id": "Q-0001", "text": "The value is still undecided."}
        response = client.post(f"{route}/answers", json={"answers": [reply]})
        assert response.status_code == 200
        plan = response.json()["plan"]
        assert plan["status"] == "provisional"
        assert plan["clarification_answers"][0]["text"] == reply["text"]
        assert plan["questions"][0]["state"] == "open"
        assert plan["criteria"][0]["blocked_by"] == ["Q-0001"]
        assert plan["criteria"][0]["outcome"] is None
