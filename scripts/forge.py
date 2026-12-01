#!/usr/bin/env python3
"""GitHub: the forge, as a project and a target ask it. Contract 1.

Run from the repository's root as `python3 scripts/forge.py <verb> [arguments] [--remote <url>]`. It reads
`origin` as typed (`git config --get remote.origin.url`, never an `insteadOf` rewrite), or the `--remote`
it is given, and prints JSON on stdout and nothing else there.

Every call to GitHub goes through `gh`, signed in with `gh auth login`: no token is read or passed here, so
none can reach argv or a log line. On GitHub Enterprise Server the repository is named `host/owner/name`,
which `gh` takes, and `gh auth login --hostname <host>` signs in to it.

The standard library only, one file, no `/dev/tty`: it runs inside a generated project, where no slipwai is
installed, on Linux, macOS and Windows under Git Bash. `gh` is found with `shutil.which`, so `gh.exe` and a
`gh.cmd` are found where Windows keeps them.

Exit codes: 0 done; 1 failed, with one line on stderr ending in what fixes it; 2 usage; 3 this forge does
not do that; 4 the forge could not be reached or `gh` is not signed in, naming `gh auth login`.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import urllib.parse

CONTRACT = 1
FORGE = "github"
#: The one host this forge claims outright; any other is GitHub Enterprise Server, reached the same way.
GITHUB = "github.com"
SIGN_IN = "gh auth login"
#: Facts about this forge, said here as `forge.json` says them: `describe` answers them with no network.
IDENTITY = "oidc"
CI = {"dialect": "actions", "directory": ".github/workflows"}
CAPABILITIES: list[str] = []
#: The verbs contract 1 names that this package does not do yet (26.3a). Each exits 3: a caller skips it.
NOT_HERE = ("failed-log", "set-variable", "set-secret", "ensure-environment", "dispatch", "oidc-subject")
#: The fields of one run: `gh run list --json`'s own, which are the harbourmaster's shape already.
RUN = "status,conclusion,headSha,workflowName,url"
#: An scp-like remote, `git@host:owner/name.git`, which has no scheme for `urlsplit` to read.
SCP = re.compile(r"^(?:[^@/]+@)?(?P<host>[^:/]+):(?P<path>[^/].*)$")
#: What `gh repo view` says of a repository that is not there, and the only answer that is "not there".
MISSING = re.compile(r"Could not resolve to a Repository|HTTP 404", re.IGNORECASE)
#: What `gh` says when it has no credential, or the one it has is refused.
SIGNED_OUT = re.compile(r"gh auth login|not logged in|authentication|HTTP 401|bad credentials", re.IGNORECASE)
#: What `gh` says when GitHub could not be reached at all.
UNREACHABLE = re.compile(r"error connecting|dial tcp|no such host|timeout|connection refused", re.IGNORECASE)


class Refused(Exception):
    """A failure this script says in one line, with the exit code that classifies it."""

    def __init__(self, line: str, code: int = 1) -> None:
        super().__init__(line)
        self.code = code


def origin(given: str | None) -> str:
    """The remote this repository is on: the one given, or `origin` exactly as it was typed."""
    if given:
        return given
    try:
        said = subprocess.run(["git", "config", "--get", "remote.origin.url"], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, check=False)
    except OSError:
        said = None
    if said is None or said.returncode != 0 or not said.stdout.strip():
        raise Refused("this repository has no origin: git remote add origin <url>, or pass --remote <url>")
    return said.stdout.strip()


def parsed(remote: str) -> tuple[str, str, str]:
    """(scheme, host with any port, `owner/name`) of a remote, whichever of the three ways it is written."""
    split = urllib.parse.urlsplit(remote)
    if split.scheme in ("http", "https", "ssh") and split.hostname:
        scheme = split.scheme if split.scheme != "ssh" else "https"
        netloc = split.hostname + (f":{split.port}" if split.port and split.scheme != "ssh" else "")
        path = split.path
    elif match := SCP.match(remote):
        scheme, netloc, path = "https", match["host"], match["path"]
    else:
        raise Refused(f"{remote} is not a remote this forge reads: give an https or ssh URL with --remote <url>")
    path = path.strip("/")
    path = path[:-4] if path.endswith(".git") else path
    if path.count("/") != 1 or not all(path.split("/")):
        raise Refused(f"{remote} does not name owner/name on GitHub: git remote set-url origin <url>")
    return scheme, netloc, path


def host_of(netloc: str) -> str:
    return urllib.parse.urlsplit(f"//{netloc}").hostname or netloc


def api_of(scheme: str, netloc: str) -> str:
    """Where GitHub's REST API is: `api.github.com`, or `/api/v3` on an Enterprise Server."""
    return "https://api.github.com" if host_of(netloc) == GITHUB else f"{scheme}://{netloc}/api/v3"


def named(netloc: str, path: str) -> str:
    """The repository as `gh` takes it: `owner/name` on github.com, `host/owner/name` elsewhere."""
    return path if host_of(netloc) == GITHUB else f"{netloc}/{path}"


def gh(*argv: str) -> subprocess.CompletedProcess[str]:
    """`gh`, found the way Windows finds it too, with nothing on standard input."""
    program = shutil.which("gh")
    if program is None:
        raise Refused("gh is not installed: install it from https://cli.github.com, then gh auth login")
    try:
        return subprocess.run([program, *argv], capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL, check=False)
    except OSError as error:
        raise Refused(f"gh could not be started ({error}): reinstall it from https://cli.github.com") from None


def last_line(done: subprocess.CompletedProcess[str]) -> str:
    lines = [line.strip() for line in (done.stderr or done.stdout or "").splitlines() if line.strip()]
    return lines[-1][:300] if lines else f"exit {done.returncode}"


def failed(done: subprocess.CompletedProcess[str], doing: str, fix: str) -> Refused:
    """What a `gh` that did not succeed is, classified by what it said."""
    said = f"{done.stderr}\n{done.stdout}"
    if SIGNED_OUT.search(said):
        return Refused(f"gh is not signed in, or GitHub refused it, while {doing} ({last_line(done)}): "
                       f"{SIGN_IN}", 4)
    if UNREACHABLE.search(said):
        return Refused(f"GitHub could not be reached while {doing} ({last_line(done)}): check the network, "
                       f"then {SIGN_IN} if it persists", 4)
    return Refused(f"{doing} failed ({last_line(done)}): {fix}")


def describe(remote: str) -> dict:
    """Which forge, which repository, and the facts about the forge. No network, and no `gh`."""
    scheme, netloc, path = parsed(remote)
    return {"contract": CONTRACT, "forge": FORGE, "host": host_of(netloc), "api": api_of(scheme, netloc),
            "repository": path, "identity": IDENTITY, "ci": CI, "capabilities": CAPABILITIES}


def ensure_repo(remote: str, private: bool) -> dict:
    """The repository, created only where `gh repo view` says it is not there. Anything else — `gh` signed
    out, GitHub unreachable — is a refusal, never a create: the repository may well exist."""
    _, netloc, path = parsed(remote)
    repository = named(netloc, path)
    viewed = gh("repo", "view", repository, "--json", "name")
    if viewed.returncode == 0:
        return {"repository": path, "created": False}
    if not MISSING.search(f"{viewed.stderr}\n{viewed.stdout}"):
        raise failed(viewed, f"asking GitHub for {path}",
                     f"nothing was created; run it again once gh repo view {repository} answers")
    made = gh("repo", "create", repository, "--private" if private else "--public")
    if made.returncode != 0:
        raise failed(made, f"creating {path}", "create it, empty, on GitHub, then git push -u origin main")
    return {"repository": path, "created": True}


def ci_runs(remote: str, branch: str, limit: int) -> list[dict]:
    """`gh run list` on a branch, newest first, passed through: it is the harbourmaster's shape already."""
    _, netloc, path = parsed(remote)
    listed = gh("run", "list", "--branch", branch, "--limit", str(limit), "--json", RUN,
                "--repo", named(netloc, path))
    if listed.returncode != 0:
        raise failed(listed, f"listing the runs of {path}", "read the runs on GitHub, or run it again")
    try:
        runs = json.loads(listed.stdout)
    except ValueError:
        raise Refused(f"gh run list for {path} printed something that is not JSON: upgrade gh") from None
    if not isinstance(runs, list):
        raise Refused(f"gh run list for {path} printed something that is not a list of runs: upgrade gh")
    return runs[:limit]


def arguments(argv: list[str]) -> tuple[str, dict[str, str]]:
    """The verb and its flags, or a usage refusal (exit 2). `--remote` may come anywhere after the verb."""
    usage = "forge.py <describe|ensure-repo|ci-runs> [--private] [--branch <b>] [--limit <n>] [--remote <url>]"
    if not argv:
        raise Refused(f"usage: {usage}", 2)
    verb, rest = argv[0], argv[1:]
    flags: dict[str, str] = {}
    while rest:
        word = rest.pop(0)
        if word == "--private":
            flags["private"] = "yes"
        elif word in ("--remote", "--branch", "--limit") and rest:
            flags[word[2:]] = rest.pop(0)
        else:
            raise Refused(f"{verb} does not take {word}: {usage}", 2)
    return verb, flags


def main(argv: list[str]) -> int:
    try:
        if argv[:1] and argv[0] in NOT_HERE:
            raise Refused(f"{FORGE} does not do {argv[0]} at this version; a caller skips it here", 3)
        verb, flags = arguments(argv)
        if verb not in ("describe", "ensure-repo", "ci-runs"):
            raise Refused(f"{verb} is not a verb of contract {CONTRACT}: describe, ensure-repo or ci-runs", 2)
        limit = flags.get("limit", "20")
        if not str(limit).isdigit() or int(limit) < 1:
            raise Refused("--limit is a whole number of runs, at least 1", 2)
        remote = origin(flags.get("remote"))
        if verb == "describe":
            said: object = describe(remote)
        elif verb == "ensure-repo":
            said = ensure_repo(remote, bool(flags.get("private")))
        else:
            said = ci_runs(remote, flags.get("branch", "main"), int(limit))
    except Refused as refused:
        print(f"forge.py: {refused}", file=sys.stderr)
        return refused.code
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
