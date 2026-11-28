"""Drive the actual local application in Chromium."""

import json
import os
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from playwright.sync_api import expect

from requirements_to_tasks_agent.app import create_app
from requirements_to_tasks_agent.provider import Provider, Settings
from requirements_to_tasks_agent.storage import Store

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
pytestmark = pytest.mark.e2e


@pytest.fixture
def app_url(tmp_path):
    def fail(_request):
        return httpx.Response(429, headers={"Retry-After": "0"})

    def provider(settings):
        return Provider(
            settings,
            max_calls=6,
            timeout_seconds=2,
            deadline_seconds=5,
            transport=httpx.MockTransport(fail),
        )

    app = create_app(
        Store(tmp_path),
        Settings(base_url="http://127.0.0.1:9911/v1", model="browser-test-provider"),
        provider_factory=provider,
    )
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{port}"
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.025)
            assert server.started
            yield url
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def test_example_evidence_clarification_revision_and_exports(page, app_url, tmp_path):
    page.set_viewport_size({"width": 1400, "height": 1050})
    page.goto(app_url)
    page.get_by_role("button", name="Try example").click()
    expect(page.get_by_text("rev-0001 · provisional · plan 1", exact=True)).to_be_visible()
    expect(page.get_by_text("What exact threshold", exact=False)).to_be_visible()
    expect(page.get_by_text("What measurable target", exact=False)).to_be_visible()
    page.get_by_role("button", name="Line 3", exact=True).click()
    expect(page.locator("#source-lines mark")).to_have_text(
        "REQ-01: A finance clerk can submit an invoice."
    )
    if os.environ.get("AGENT_CAPTURE_SCREENSHOT") == "1":
        screenshot = ROOT / "docs/screenshots/workflow.png"
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=screenshot)

    page.get_by_role("button", name="Stories & criteria").click()
    expect(page.get_by_role("heading", name="Acceptance criteria")).to_be_visible()
    expect(
        page.get_by_text(
            "Submission must include a supplier ID, invoice number, and a strictly positive amount.",
            exact=True,
        )
    ).to_be_visible()
    page.get_by_role("button", name="Overview").click()
    threshold = "Managers must approve invoices above EUR 1,000."
    answer = page.get_by_label("Answer Q-0001")
    answer.fill(threshold)
    answer.locator("..").get_by_role("button", name="Save answer and regenerate").click()
    expect(page.get_by_text("rev-0001 · provisional · plan 2", exact=True)).to_be_visible()
    expect(page.get_by_text(f"ANS-0001 · {threshold}", exact=True)).to_be_visible()

    page.get_by_text("Import a new revision", exact=True).click()
    page.get_by_label("Or upload a new .txt or .md revision").set_input_files(
        EXAMPLES / "invoice_approval_v2.md"
    )
    page.get_by_role("button", name="Analyze revision").click()
    expect(page.get_by_text("rev-0002 · provisional · plan 3", exact=True)).to_be_visible()
    expect(page.get_by_text("R-0004 · changed", exact=True)).to_be_visible()
    expect(page.get_by_text("R-0009 · added", exact=True)).to_be_visible()
    expect(page.get_by_text("ANS-0001 · superseded", exact=True)).to_be_visible()
    expect(page.get_by_text("R-0003 · unchanged", exact=True)).to_be_visible()
    for label, suffix in [("Download JSON", "json"), ("Markdown", "md"), ("Task CSV", "csv")]:
        with page.expect_download() as saved:
            page.get_by_role("link", name=label, exact=True).click()
        output = tmp_path / saved.value.suggested_filename
        saved.value.save_as(output)
        assert output.suffix == f".{suffix}"
        assert "EUR 2,000" in output.read_text(encoding="utf-8")
        if suffix == "json":
            exported = json.loads(output.read_text())
            assert exported["source"]["revision_id"] == "rev-0002"
            assert len(exported["requirements"]) == 9


def test_new_source_mobile_unicode_html_and_selection(page, app_url):
    page.set_viewport_size({"width": 430, "height": 850})
    page.goto(app_url)
    page.get_by_label("Project title").fill("Archive service")
    page.get_by_label("Paste requirements").fill(
        'REQ-21: A curator can archive 📁 <img src="/unexpected" onerror="window.injected=1">.\n'
        "Context convention for local collections."
    )
    page.get_by_role("button", name="Create plan", exact=True).click()
    expect(page.get_by_text("rev-0001 · ready · plan 1", exact=True)).to_be_visible()
    expect(page.get_by_text("R-0001 · A curator can archive", exact=False)).to_be_visible()
    page.get_by_role("button", name="Line 1", exact=True).click()
    expect(page.locator("mark")).to_contain_text('📁 <img src="/unexpected"')
    assert page.locator("img").count() == 0
    assert page.evaluate("window.injected || null") is None
    assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")

    page.locator(".line-text").last.evaluate(
        "(line) => { const range = document.createRange(); range.selectNodeContents(line); "
        "const selected = window.getSelection(); selected.removeAllRanges(); selected.addRange(range); }"
    )
    page.get_by_role("button", name="Mark selection as requirement").click()
    expect(
        page.get_by_text("R-0002 · Context convention for local collections.", exact=True)
    ).to_be_visible()


def test_provider_failure_requires_explicit_offline_recovery(page, app_url):
    page.goto(app_url)
    page.get_by_label("Planning mode").select_option("openai_compatible")
    expect(page.locator("#active-mode")).to_have_text("Live AI")
    page.get_by_label("Paste requirements").fill(
        "REQ-31: Reviewers must attest to a saved decision."
    )
    page.get_by_role("button", name="Create plan", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("PROVIDER_RATE_LIMIT")
    expect(page.get_by_text("rev-0001 · failed", exact=True)).to_be_visible()
    expect(page.locator("#active-mode")).to_have_text("Live AI")
    page.get_by_role("button", name="Run Offline rules", exact=True).click()
    expect(page.get_by_text("rev-0001 · ready · plan 1", exact=True)).to_be_visible()
    expect(page.locator("#active-mode")).to_have_text("Offline rules")
    expect(page.get_by_text("R-0001 · Reviewers must attest", exact=False)).to_be_visible()


def test_reload_reopens_the_workspace_in_the_current_tab(page, app_url):
    page.goto(app_url)
    page.get_by_role("button", name="Try example").click()
    expect(page.get_by_text("rev-0001 · provisional · plan 1", exact=True)).to_be_visible()

    page.reload()
    expect(page.get_by_text("rev-0001 · provisional · plan 1", exact=True)).to_be_visible()
    expect(page.get_by_label("Numbered source text")).to_contain_text("A finance clerk can submit")
    expect(page.get_by_role("link", name="Download JSON")).to_be_visible()

    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Delete workspace", exact=True).click()
    expect(page.get_by_role("heading", name="Import requirements")).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="Import requirements")).to_be_visible()
