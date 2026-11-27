"""Check the container's built-in browser workflow over HTTP."""

import json
import sys
from http.cookiejar import CookieJar
from urllib.request import HTTPCookieProcessor, Request, build_opener

url = sys.argv[1]
client = build_opener(HTTPCookieProcessor(CookieJar()))
headers = {}


def request(path, *, method="GET", body=None):
    data = None
    request_headers = dict(headers)
    if body is not None:
        data = json.dumps(body).encode()
        request_headers["Content-Type"] = "application/json"
    with client.open(
        Request(url + path, data=data, headers=request_headers, method=method), timeout=30
    ) as response:
        return response.read() if response.status != 204 else None


assert b"</html>" in request("/")
assert b"--ink" in request("/static/base.css")

example = json.loads(request("/api/examples/v1"))
workspace = json.loads(
    request(
        "/api/workspaces",
        method="POST",
        body={
            "title": example["title"],
            "source_text": example["source_text"],
            "mode": "demo",
        },
    )
)
workspace_id = workspace["id"]
result = json.loads(request(f"/api/workspaces/{workspace_id}/analyze", method="POST"))
assert result["status"] == "provisional"
assert len(result["plan"]["requirements"]) == 8
assert len(result["plan"]["questions"]) == 2
request(f"/api/workspaces/{workspace_id}", method="DELETE")
print("Container browser assets and requirements evidence passed.")
