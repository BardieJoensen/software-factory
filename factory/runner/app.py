"""The runner's HTTP API. n8n calls it; it starts the coding agent."""

import hmac
from typing import Any

from flask import Flask, Response, jsonify, request

from factory.runner.config import Config
from factory.runner.runs import Busy, Runs, Task

MAX_ISSUE = 2**31 - 1


def check_task(body: Any) -> str | None:
    """Why the request body is not a task, or None if it is."""
    if not isinstance(body, dict):
        return "the body must be a JSON object"
    issue = body.get("issue")
    if not isinstance(issue, int) or isinstance(issue, bool) or not 1 <= issue <= MAX_ISSUE:
        return f"issue must be a whole number from 1 to {MAX_ISSUE}"
    for name in ("title", "author", "spec"):
        if not isinstance(body.get(name), str) or not body[name].strip():
            return f"{name} must be a non-empty string"
    comments = body.get("comments", [])
    if not isinstance(comments, list):
        return "comments must be a list"
    for comment in comments:
        if not isinstance(comment, dict) or not all(
            isinstance(comment.get(key), str) for key in ("author", "body")
        ):
            return "each comment needs an author and a body, both strings"
    return None


def create_app(config: Config) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1_000_000
    runs = Runs(config)

    @app.before_request
    def require_the_secret() -> tuple[Response, int] | None:
        if request.path == "/health":
            return None
        sent = request.headers.get("Authorization", "").encode()
        if hmac.compare_digest(sent, f"Bearer {config.secret}".encode()):
            return None
        return jsonify({"error": "unauthorized"}), 401

    @app.get("/health")
    def health() -> Response:
        return jsonify({"status": "ok"})

    @app.post("/tasks")
    def post_task() -> tuple[Response, int]:
        body = request.get_json(silent=True)
        problem = check_task(body)
        if problem:
            return jsonify({"error": problem}), 400
        if body["author"] != config.owner:
            return jsonify({"error": "only the owner's tasks are run"}), 403
        # Defence in depth: n8n filters the comments too.
        comments = [c for c in body.get("comments", []) if c["author"] == config.owner]
        task = Task(body["issue"], body["title"], body["spec"], comments)
        try:
            run_id = runs.start(task)
        except Busy as busy:
            return jsonify({"error": "busy", "issue": busy.issue}), 409
        return jsonify({"run_id": run_id, "issue": task.issue, "branch": task.branch}), 202

    @app.get("/results")
    def results() -> Response:
        return jsonify({"runs": runs.store.recent(100)})

    @app.get("/results/<int:issue>")
    def result(issue: int) -> tuple[Response, int]:
        run = runs.store.latest(issue) if issue <= MAX_ISSUE else None
        if run is None:
            return jsonify({"error": "no run for this issue"}), 404
        return jsonify(run), 200

    return app
