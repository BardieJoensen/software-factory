"""A fake GitHub REST API for the gate.

It implements only the calls the factory's workflows make, keeps everything in
memory, and records every change so a test can assert what the factory did.
Endpoints under `/_` are for the tests and do not exist on the real GitHub.

Run it: `python -m tests.fakes.fake_github --port 8901`
"""

import argparse
from datetime import UTC, datetime
from typing import Any

from flask import Flask, Response, jsonify, request

app = Flask(__name__)

# number -> issue, in the shape GitHub returns
ISSUES: dict[int, dict[str, Any]] = {}
# number -> comments
COMMENTS: dict[int, list[dict[str, Any]]] = {}
# number -> pull request, in the shape GitHub returns
PULLS: dict[int, dict[str, Any]] = {}
# every write, in order: {"issue": n, "action": "labels" | "comment", ...}
LOG: list[dict[str, Any]] = []
# the login the token belongs to; comments are written as this user
TOKEN_USER = {"login": "nobody"}


def _label(name: str) -> dict[str, str]:
    return {"name": name}


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _issue(raw: dict[str, Any]) -> dict[str, Any]:
    issue = {
        "number": raw["number"],
        "title": raw.get("title", f"Issue {raw['number']}"),
        "body": raw.get("body", ""),
        "state": raw.get("state", "open"),
        "user": {"login": raw["author"]},
        "labels": [_label(name) for name in raw.get("labels", [])],
        # GitHub moves this on every label change and comment.
        "updated_at": raw.get("updated_at") or _now(),
    }
    if raw.get("pull_request"):
        # The real issues endpoint also lists pull requests, marked with this key.
        issue["pull_request"] = {"url": "https://example.invalid/pull"}
    return issue


def _pull(raw: dict[str, Any]) -> dict[str, Any]:
    merged = bool(raw.get("merged"))
    return {
        "number": raw["number"],
        "title": raw.get("title", f"Pull request {raw['number']}"),
        "body": raw.get("body", ""),
        # A merged pull request is closed, as on GitHub.
        "state": "closed" if merged else raw.get("state", "open"),
        "user": {"login": raw["author"]},
        "head": {"ref": raw["head"], "repo": {"full_name": "BardieJoensen/software-factory"}},
        "base": {"ref": "main"},
        "merged_at": "2026-12-15T10:00:00Z" if merged else None,
    }


@app.before_request
def require_token() -> Response | None:
    if request.path.startswith("/_"):
        return None
    if not request.headers.get("Authorization"):
        return Response('{"message": "Requires authentication"}', 401, mimetype="application/json")
    return None


@app.get("/repos/<owner>/<repo>/issues")
def list_issues(owner: str, repo: str) -> Response:
    # Label names are not case-sensitive on GitHub.
    wanted = [name.lower() for name in request.args.get("labels", "").split(",") if name]
    state = request.args.get("state", "open")
    found = []
    # Newest first, as on GitHub. Issue numbers grow with time.
    for number in sorted(ISSUES, reverse=True):
        issue = ISSUES[number]
        names = {label["name"].lower() for label in issue["labels"]}
        if state != "all" and issue["state"] != state:
            continue
        if all(name in names for name in wanted):
            found.append(issue)
    per_page = min(int(request.args.get("per_page", 30)), 100)
    page = int(request.args.get("page", 1))
    return jsonify(found[(page - 1) * per_page : page * per_page])


@app.get("/repos/<owner>/<repo>/pulls")
def list_pulls(owner: str, repo: str) -> Response:
    state = request.args.get("state", "open")
    # `head=owner:branch`, as on GitHub.
    head = request.args.get("head", "").partition(":")[2]
    # Newest first, as on GitHub (sorted by creation, descending).
    found = [
        PULLS[number]
        for number in sorted(PULLS, reverse=True)
        if (state == "all" or PULLS[number]["state"] == state)
        and (not head or PULLS[number]["head"]["ref"] == head)
    ]
    per_page = min(int(request.args.get("per_page", 30)), 100)
    page = int(request.args.get("page", 1))
    return jsonify(found[(page - 1) * per_page : page * per_page])


@app.post("/repos/<owner>/<repo>/pulls")
def create_pull(owner: str, repo: str) -> Response:
    body = request.get_json(force=True)
    for field in ("title", "head", "base"):
        if not isinstance(body.get(field), str) or not body[field]:
            return Response('{"message": "Validation Failed"}', 422, mimetype="application/json")
    if any(p["head"]["ref"] == body["head"] and p["state"] == "open" for p in PULLS.values()):
        # GitHub refuses a second open pull request for the same branch.
        return Response(
            '{"message": "A pull request already exists"}', 422, mimetype="application/json"
        )
    # Pull requests and issues share one sequence of numbers on GitHub.
    number = max([*ISSUES, *PULLS, 0]) + 1
    PULLS[number] = _pull(
        {"number": number, "head": body["head"], "author": TOKEN_USER["login"], **body}
    )
    issue = body["head"].removeprefix("issue-")
    LOG.append(
        {
            "issue": int(issue) if issue.isdigit() else None,
            "action": "pull",
            "pull": number,
            "head": body["head"],
            "base": body["base"],
            "title": body["title"],
            "body": body.get("body", ""),
        }
    )
    return jsonify(PULLS[number]), 201


@app.get("/repos/<owner>/<repo>/issues/<int:number>")
def get_issue(owner: str, repo: str, number: int) -> Response:
    if number not in ISSUES:
        return Response('{"message": "Not Found"}', 404, mimetype="application/json")
    return jsonify(ISSUES[number])


@app.patch("/repos/<owner>/<repo>/issues/<int:number>")
def edit_issue(owner: str, repo: str, number: int) -> Response:
    body = request.get_json(force=True)
    if number in PULLS and set(body) <= {"labels"}:
        # A pull request is an issue to GitHub's labels: the issues API sets them.
        if not all(isinstance(name, str) for name in body.get("labels", [])):
            return Response('{"message": "Validation Failed"}', 422, mimetype="application/json")
        PULLS[number]["labels"] = [_label(name) for name in body.get("labels", [])]
        LOG.append({"issue": number, "action": "labels", "labels": list(body.get("labels", []))})
        return jsonify(PULLS[number])
    if number not in ISSUES:
        return Response('{"message": "Not Found"}', 404, mimetype="application/json")
    issue = ISSUES[number]
    if "labels" in body:
        if not all(isinstance(name, str) for name in body["labels"]):
            return Response('{"message": "Validation Failed"}', 422, mimetype="application/json")
        # As on GitHub, a PATCH with labels replaces the whole list.
        issue["labels"] = [_label(name) for name in body["labels"]]
        issue["updated_at"] = _now()
        LOG.append({"issue": number, "action": "labels", "labels": list(body["labels"])})
    if "state" in body:
        issue["state"] = body["state"]
        LOG.append({"issue": number, "action": "state", "state": body["state"]})
    return jsonify(issue)


@app.get("/repos/<owner>/<repo>/issues/<int:number>/comments")
def list_comments(owner: str, repo: str, number: int) -> Response:
    return jsonify(COMMENTS.get(number, []))


@app.post("/repos/<owner>/<repo>/issues/<int:number>/comments")
def create_comment(owner: str, repo: str, number: int) -> Response:
    if number not in ISSUES:
        return Response('{"message": "Not Found"}', 404, mimetype="application/json")
    body = request.get_json(force=True)
    comments = COMMENTS.setdefault(number, [])
    comment = {
        "id": number * 1000 + len(comments) + 1,
        "body": body["body"],
        "user": dict(TOKEN_USER),
    }
    comments.append(comment)
    ISSUES[number]["updated_at"] = _now()
    LOG.append({"issue": number, "action": "comment", "body": body["body"]})
    return jsonify(comment), 201


@app.post("/_seed")
def seed() -> Response:
    """Replace all state.

    Body: {"token_user": login, "issues": [...], "comments": {n: [...]}, "pulls": [...]}.
    """
    body = request.get_json(force=True)
    ISSUES.clear()
    COMMENTS.clear()
    PULLS.clear()
    LOG.clear()
    TOKEN_USER["login"] = body["token_user"]
    for raw in body.get("issues", []):
        ISSUES[raw["number"]] = _issue(raw)
    for raw in body.get("pulls", []):
        PULLS[raw["number"]] = _pull(raw)
    for number, comments in body.get("comments", {}).items():
        COMMENTS[int(number)] = [
            {
                "id": int(number) * 1000 + i + 1,
                "body": c["body"],
                # GitHub's schema allows a comment without a user.
                "user": {"login": c["author"]} if c.get("author") else None,
            }
            for i, c in enumerate(comments)
        ]
    return jsonify({"issues": len(ISSUES)})


@app.post("/_comment")
def developer_comments() -> Response:
    """The developer writes a comment, mid-test. Not a factory write, so not in the log."""
    body = request.get_json(force=True)
    comments = COMMENTS.setdefault(body["number"], [])
    comments.append(
        {
            "id": body["number"] * 1000 + len(comments) + 1,
            "body": body["body"],
            "user": {"login": body["author"]},
        }
    )
    return jsonify({"comments": len(comments)})


@app.post("/_labels")
def developer_labels() -> Response:
    """The developer sets the labels, mid-test (to approve a task again, for example)."""
    body = request.get_json(force=True)
    ISSUES[body["number"]]["labels"] = [_label(name) for name in body["labels"]]
    return jsonify(ISSUES[body["number"]])


@app.get("/_state")
def state() -> Response:
    return jsonify({"issues": ISSUES, "comments": COMMENTS, "pulls": PULLS, "log": LOG})


@app.get("/_health")
def health() -> Response:
    return jsonify({"status": "ok"})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    app.run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
