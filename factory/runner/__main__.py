"""Start the runner: `uv run python -m factory.runner`."""

import os

from factory.runner.app import create_app


def main() -> None:
    host = os.environ.get("RUNNER_HOST", "127.0.0.1")
    port = int(os.environ.get("RUNNER_PORT", "8377"))
    create_app().run(host=host, port=port)


if __name__ == "__main__":
    main()
