# The coding agent's container: Python, uv, git and Claude Code, and nothing else.
# The runner builds it (`docker build -t factory-agent`) when it is missing or this file changed.
FROM python:3.12-slim-bookworm

# git: the gate lists files with it. curl: only to install Claude Code, removed again.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

# uv, pinned.
COPY --from=ghcr.io/astral-sh/uv:0.12.8 /uv /usr/local/bin/uv

# Claude Code, pinned to the version the developer tested with. Anthropic's installer puts the
# one-file build in /root/.local/bin; it is copied to /usr/local/bin where every user finds it.
RUN curl -fsSL https://claude.ai/install.sh | bash -s 2.1.347 \
    && cp -L /root/.local/bin/claude /usr/local/bin/claude \
    && rm -rf /root/.local /root/.claude /root/.claude.json /root/.cache \
    && apt-get purge -y --auto-remove curl \
    && claude --version

# A user, so tools that look up who they are find an answer. The runner starts the container with
# the developer's own uid and gid (`--user`), so files in the checkout keep their owner.
RUN useradd --uid 1000 --create-home --shell /bin/bash agent

# uv: no Python downloads (the network allows only PyPI), and copy rather than hard-link,
# because the cache (in HOME) and the checkout are on different file systems.
# Claude Code: no self-update. The runner sets the proxy and the other variables.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    DISABLE_AUTOUPDATER=1

WORKDIR /home/agent
