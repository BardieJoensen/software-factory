"""The runner's own clone of the repository, and the git work on it.

Every call is an argv list, never a shell. The GitHub token reaches git only
through the environment of the one subprocess, by way of a credential helper.
"""

import subprocess

from factory.runner.config import Config

# Reads the token from the environment git was started with. The token is never
# part of a URL or an argument, so `ps`, the logs and error messages do not show it.
CREDENTIAL_HELPER = (
    "credential.helper=!f() { echo username=x-access-token;"
    ' echo "password=$RUNNER_GITHUB_TOKEN"; }; f'
)
AUTHOR = [
    "-c",
    "user.name=software-factory runner",
    "-c",
    "user.email=runner@software-factory.invalid",
]


class GitError(Exception):
    pass


class Repo:
    def __init__(self, config: Config) -> None:
        self.config = config

    def git(
        self, *args: str, network: bool = False, check: bool = True
    ) -> subprocess.CompletedProcess:
        # Hooks are switched off: the agent could have written one into the clone.
        command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
        # The developer's own git config is not read: it can hold a credential helper
        # with their broad token (`gh auth git-credential`) or rewrite the remote's URL.
        env = {
            **self.config.child_environment,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
        }
        if network and self.config.github_token:
            command += ["-c", "credential.helper=", "-c", CREDENTIAL_HELPER]
            env["RUNNER_GITHUB_TOKEN"] = self.config.github_token
        done = subprocess.run(
            command + list(args),
            cwd=self.config.work if self.config.work.exists() else self.config.home,
            env=env,
            capture_output=True,
            text=True,
        )
        if check and done.returncode != 0:
            message = f"git {args[0]} failed: {done.stderr.strip()[-300:]}"
            if self.config.github_token:
                message = message.replace(self.config.github_token, "***")
            raise GitError(message)
        return done

    def out(self, *args: str) -> str:
        return self.git(*args).stdout.strip()

    def has_ref(self, ref: str) -> bool:
        return self.git("rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0

    def count(self, base: str, branch: str) -> int:
        """How many commits `branch` has that `base` lacks."""
        return int(self.out("rev-list", "--count", f"{base}..{branch}"))

    def prepare(self, branch: str) -> None:
        """Put the clone on `branch`: the remote's copy if there is one, else a new one off main."""
        if not (self.config.work / ".git").exists():
            self.git("clone", self.config.remote, str(self.config.work), network=True)
        self.git("fetch", "origin", "--prune", network=True)
        self.git("reset", "--hard")
        self.git("clean", "-fd")  # not -x: the ignored .venv stays
        start = (
            f"origin/{branch}" if self.has_ref(f"refs/remotes/origin/{branch}") else "origin/main"
        )
        self.git("checkout", "-B", branch, start)

    def finish(self, branch: str, title: str) -> tuple[str | None, int]:
        """Commit what the agent left, push the branch if it is ahead of the remote's.

        Returns the commit that is on the remote (or None) and how many commits
        the branch has beyond main.
        """
        self.git("add", "-A")
        if self.git("diff", "--cached", "--quiet", check=False).returncode == 1:
            subject = f"{branch}: {' '.join(title.split())}"
            self.git(*AUTHOR, "commit", "-m", subject)
        on_remote = self.has_ref(f"refs/remotes/origin/{branch}")
        ahead = self.count(f"origin/{branch}" if on_remote else "origin/main", branch)
        if ahead > 0:
            self.git("push", "origin", f"refs/heads/{branch}:refs/heads/{branch}", network=True)
        commit = self.out("rev-parse", branch) if ahead > 0 or on_remote else None
        return commit, self.count("origin/main", branch)
