"""Start the runner: `uv run python -m factory.runner`."""

import sys

from factory.runner.app import create_app
from factory.runner.config import Config, ConfigError
from factory.runner.container import DockerError


def main() -> None:
    try:
        config = Config.from_env()
    except ConfigError as problem:
        print(f"runner: {problem}", file=sys.stderr)
        sys.exit(2)
    try:
        app = create_app(config)
    except DockerError as problem:  # container mode: no image, network or proxy
        print(f"runner: {problem}", file=sys.stderr)
        sys.exit(2)
    app.run(host=config.host, port=config.port)


if __name__ == "__main__":
    main()
