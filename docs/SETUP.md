# Setting up the live factory

The steps the developer does once on the laptop. Nothing here is done by an agent: the live n8n, the tokens and the firewall are the developer's (D004, D012). The workflows in the repository are inactive; they are imported and switched on by hand.

## 1. Two GitHub tokens

Fine-grained, both for `BardieJoensen/software-factory` only (GitHub, Settings, Developer settings, Fine-grained tokens):

- **n8n's token**: Issues read and write, Pull requests read and write. It changes labels and comments and opens pull requests; it cannot change code.
- **the runner's token**: Contents read and write. It pushes the branch `issue-N`; it cannot change issues.

## 2. The agent's own login

In a terminal, `claude setup-token`. The token it prints is for the factory's agent only (D011).

## 3. The runner's settings

`~/.config/software-factory/runner.env`, readable by you only (`chmod 600`; the runner refuses it otherwise):

```
FACTORY_OWNER=BardieJoensen
RUNNER_SECRET=<openssl rand -hex 32>
RUNNER_REMOTE=https://github.com/BardieJoensen/software-factory.git
RUNNER_GITHUB_TOKEN=<the runner's token>
CLAUDE_CODE_OAUTH_TOKEN=<from claude setup-token>
RUNNER_HOST=172.17.0.1
```

`RUNNER_HOST` is where `host.docker.internal` points inside the n8n container (D049). Check with `docker exec n8n grep host.docker.internal /etc/hosts`.

Optional: `RUNNER_TIME_LIMIT` (the agent's limit, 1800 s), `RUNNER_CHECK_LIMIT` (each tier of the runner's own checks, 900 s), `RUNNER_AGENT_MODEL` (`sonnet`). The first checks download the project's packages into the agent's own HOME, so the first task takes a minute longer.

Know before the first task: until S07, the code the agent writes (its tests, and the checks that run them) runs as your user and can read what you can, including this file (`docs/GATE.md`, D055). The factory acts only on your own issues, and the tokens are narrow; that is the protection for now.

### Container mode (S07)

To run the agent and its checks in a container instead of as your user, add to `runner.env`:

```
RUNNER_AGENT_MODE=container
```

The first start builds the `factory-agent` image (about a minute) and starts the proxy container `factory-agent-proxy-<id>` on the internal network `factory-agents-<id>` (`<id>` is a short hash of the runner's home). In container mode the runner's own checks run tier 1 of the gate only, because the container has no Docker for tier 2; CI runs the full gate on the pull request. Each container starts with an empty HOME, so every task's checks download the project's packages again (about a minute). If Claude Code needs a host the proxy refuses, the runner's log shows the 403; add the host to `RUNNER_PROXY_ALLOW` (comma-separated `host:port`). Run one task in container mode before the demo.

## 4. One firewall rule

n8n's Docker network may reach the runner's port, and nothing else is opened:

```
sudo ufw allow in from 172.19.0.0/16 to 172.17.0.1 port 8377 proto tcp comment 'n8n to the factory runner'
```

`172.19.0.0/16` is n8n's network: `docker network inspect n8n_default --format '{{(index .IPAM.Config 0).Subnet}}'`.

## 5. Start the runner, and check the route

```
scripts/runner.sh
docker exec n8n wget -qO- http://host.docker.internal:8377/health
```

The second command must print `{"status":"ok"}`. Keep the runner's terminal open while the factory works.

## 6. Credentials and workflows into n8n

Copy `factory/n8n-credentials.example.json` to `~/.config/software-factory/n8n-credentials.json`, fill in the three values marked PASTE, then:

```
chmod 600 ~/.config/software-factory/n8n-credentials.json
docker cp ~/.config/software-factory/n8n-credentials.json n8n:/tmp/creds.json
docker exec n8n n8n import:credentials --input=/tmp/creds.json
docker exec n8n rm /tmp/creds.json
for f in refine start-task track-prs collect-results; do
  docker cp factory/n8n/$f.json n8n:/tmp/$f.json
  docker exec n8n n8n import:workflow --input=/tmp/$f.json
  docker exec n8n rm /tmp/$f.json
done
```

The credentials get the ids the workflows name, so no node needs a credential picked by hand. Read each workflow in the editor, then switch it on. Before an import, compare `docker exec n8n n8n --version` with the version the gate pins (`tests/loop/conftest.py`).

## 7. The first task

Open an issue with a rough idea and the label `Ideas`. Within two minutes `refine` comments a specification and sets `Ready for approval`. Comment to change it, or set `Approved`. From there the factory runs the task and comes back with a pull request, a question or the reason it is stuck.
