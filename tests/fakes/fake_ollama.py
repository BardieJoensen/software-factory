"""A fake Ollama for the gate.

It answers `POST /api/chat` with what a test told it to say and records every
request, so a test can assert what the factory sent to the model. A test gives
rules; the first rule that matches the request's model and user message wins.
Endpoints under `/_` are for the tests and do not exist on Ollama.

Run it: `python -m tests.fakes.fake_ollama --port 8902`
"""

import argparse
import json
from typing import Any

from flask import Flask, Response, jsonify, request

app = Flask(__name__)

# {"model": name or None, "text": part of the user message or None, "status": 200, "content": "..."}
RULES: list[dict[str, Any]] = []
# every chat request, in order: {"model", "system", "user", "format", "think", "options"}
LOG: list[dict[str, Any]] = []


def _text(content: Any) -> str:
    """A message's text. Clients send a string or a list of parts."""
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return str(content)


@app.post("/api/chat")
def chat() -> Response:
    body = request.get_json(force=True)
    model = body.get("model", "")
    messages = body.get("messages", [])
    user = "\n".join(_text(m["content"]) for m in messages if m["role"] == "user")
    LOG.append(
        {
            "model": model,
            "system": "\n".join(_text(m["content"]) for m in messages if m["role"] == "system"),
            "user": user,
            "format": body.get("format"),
            "think": body.get("think"),
            "options": body.get("options", {}),
        }
    )
    answer = next(
        (
            rule
            for rule in RULES
            if rule.get("model") in (None, model) and (rule.get("text") or "") in user
        ),
        {"status": 404, "content": ""},
    )
    if answer["status"] != 200:
        error = {"error": f"the fake was told to fail for {model!r}"}
        return Response(json.dumps(error), answer["status"], mimetype="application/json")

    last = {
        "model": model,
        "created_at": "2026-12-10T12:00:00Z",
        "message": {"role": "assistant", "content": ""},
        "done": True,
        "done_reason": "stop",
        "total_duration": 1,
        "load_duration": 1,
        "prompt_eval_count": 1,
        "prompt_eval_duration": 1,
        "eval_count": 1,
        "eval_duration": 1,
    }
    if not body.get("stream", True):
        last["message"]["content"] = answer["content"]
        return jsonify(last)
    # Ollama streams one JSON object per line: the text, then a closing object.
    first = {
        "model": model,
        "created_at": last["created_at"],
        "message": {"role": "assistant", "content": answer["content"]},
        "done": False,
    }
    lines = json.dumps(first) + "\n" + json.dumps(last) + "\n"
    return Response(lines, mimetype="application/x-ndjson")


@app.get("/api/tags")
def tags() -> Response:
    names = sorted({rule["model"] for rule in RULES if rule.get("model")})
    return jsonify(models=[{"name": name, "model": name} for name in names])


@app.post("/_seed")
def seed() -> Response:
    RULES.clear()
    LOG.clear()
    RULES.extend(request.get_json(force=True)["rules"])
    return jsonify(ok=True)


@app.get("/_state")
def state() -> Response:
    return jsonify(log=LOG)


@app.get("/_health")
def health() -> Response:
    return jsonify(status="ok")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    app.run(host="127.0.0.1", port=parser.parse_args().port, threaded=True)
