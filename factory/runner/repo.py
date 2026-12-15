"""The runner's own clone of the repository, and the git work on it.

Every call is an argv list, never a shell. The GitHub token reaches git only
through the environment of the one subprocess, by way of a credential helper.
"""

import contextlib
import os
import shutil
import signal
import stat
import subprocess
from dataclasses import dataclass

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


@dataclass(frozen=True)
class Result:
    returncode: int
    stdout: str
    stderr: str


def subcommand(args: tuple[str, ...]) -> str:
    """The git command's name, after any `-c name=value` pairs."""
    rest = list(args)
    while rest[:1] == ["-c"]:
        rest = rest[2:]
    return rest[0] if rest else "?"


def error_message(args: tuple[str, ...], stderr: str, token: str | None) -> str:
    """What a failed git command said, with the token masked before anything is cut."""
    if token:
        stderr = stderr.replace(token, "***")
    return f"git {subcommand(args)} failed: {stderr.strip()[-300:]}"


class Repo:
    def __init__(self, config: Config) -> None:
        self.config = config

    def git(self, *args: str, network: bool = False, check: bool = True) -> Result:
        # Hooks are switched off: the agent could have written one into the clone.
        command = ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
        command += ["-c", "core.fsmonitor=false"]
        if args[0] != "clone":
            # The git directory lives outside the checkout and is named on every call, so
            # nothing the agent writes into the checkout (a `.git` file, a config) is obeyed.
            command += ["--git-dir", str(self.config.git_dir)]
            command += ["--work-tree", str(self.config.work)]
        # The developer's own git config is not read: it can hold a credential helper
        # with their broad token (`gh auth git-credential`) or rewrite the remote's URL.
        env = {
            **self.config.child_environment,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            # A transfer slower than 1 kB/s for a minute is given up.
            "GIT_HTTP_LOW_SPEED_LIMIT": "1000",
            "GIT_HTTP_LOW_SPEED_TIME": "60",
        }
        if network and self.config.github_token:
            command += ["-c", "credential.helper=", "-c", CREDENTIAL_HELPER]
            env["RUNNER_GITHUB_TOKEN"] = self.config.github_token
        process = subprocess.Popen(
            command + list(args),
            cwd=self.config.work if self.config.work.exists() else self.config.home,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,  # so a stalled command and its helpers stop together
        )
        try:
            stdout, stderr = process.communicate(timeout=self.config.git_timeout)
        except subprocess.TimeoutExpired:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise GitError(
                f"git {subcommand(args)} did not finish in {self.config.git_timeout} s"
            ) from None
        if check and process.returncode != 0:
            raise GitError(error_message(args, stderr, self.config.github_token))
        return Result(process.returncode, stdout, stderr)

    def out(self, *args: str) -> str:
        return self.git(*args).stdout.strip()

    def head(self) -> str:
        return self.out("rev-parse", "HEAD")

    def has_ref(self, ref: str) -> bool:
        return self.git("rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0

    def count(self, base: str, branch: str) -> int:
        """How many commits `branch` has that `base` lacks."""
        return int(self.out("rev-list", "--count", f"{base}..{branch}"))

    def changed_files(self, branch: str) -> list[tuple[str, str]]:
        """(status, path) for each file `branch` changed since it left main: A, M, D or T.

        --no-renames: a rename shows as a delete and an add, so renaming a test away is seen.
        """
        diff = self.git("diff", "--name-status", "--no-renames", "-z", f"origin/main...{branch}")
        names = diff.stdout.split("\0")[:-1]  # -z ends every name with a NUL
        return list(zip(names[0::2], names[1::2], strict=True))

    def point_to_git_dir(self) -> None:
        """Write the checkout's `.git` file again, whatever the agent left in its place.

        A plain write would follow a symlink the agent planted (and overwrite the file it
        points to, a secret's, say) or block for good on a named pipe. So whatever is there
        goes first, without being opened (a directory is removed whole), and the new file is
        created exclusively and never through a link.
        """
        path = self.config.work / ".git"
        with contextlib.suppress(FileNotFoundError):
            if stat.S_ISDIR(os.lstat(path).st_mode):
                shutil.rmtree(path)
            else:
                path.unlink()
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(path, flags, 0o644), "w") as pointer:
            pointer.write(f"gitdir: {self.config.git_dir}\n")

    def prepare(self, branch: str) -> None:
        """Put the clone on `branch`: the remote's copy if there is one, else a new one off main."""
        if not self.config.git_dir.exists():
            shutil.rmtree(self.config.work, ignore_errors=True)
            separate = f"--separate-git-dir={self.config.git_dir}"
            self.git("clone", separate, self.config.remote, str(self.config.work), network=True)
        self.point_to_git_dir()  # in case the agent changed it
        self.git("fetch", "origin", "--prune", network=True)
        self.git("reset", "--hard")
        self.git("clean", "-fd")  # not -x: the ignored .venv stays
        start = (
            f"origin/{branch}" if self.has_ref(f"refs/remotes/origin/{branch}") else "origin/main"
        )
        self.git("checkout", "-B", branch, start)

    def only_the_commit(self) -> None:
        """Leave the clone holding exactly HEAD, for the checks.

        The pointer to the git directory goes back (the agent may have changed it, and the
        gate runs git), and every file git does not track goes, ignored ones too: a
        conftest.py hidden by .gitignore, or a .venv the agent changed, would decide what
        the checks see. The gate builds its own .venv again.
        """
        self.point_to_git_dir()
        self.git("reset", "--hard")
        self.git("clean", "-ffdx")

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
