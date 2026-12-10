"""The runner's HTTP API. n8n calls it; it starts the coding agent.

Only the health check exists so far. The task endpoints arrive with basic B.
"""

from flask import Flask, Response, jsonify


def create_app() -> Flask:
    app = Flask(__name__)

    @app.get("/health")
    def health() -> Response:
        return jsonify({"status": "ok"})

    return app
