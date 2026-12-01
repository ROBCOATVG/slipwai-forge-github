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

A secret (`set-secret`) is read from standard input and handed to `gh` on its standard input: it is never
in argv, where every process on the machine can read it, and never in anything this script prints.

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
CAPABILITIES = ["dispatch", "environments", "failed-log", "secrets", "variables"]
#: Each verb of contract 1: how many words it takes before its flags, and the flags it takes. `--remote` is
#: taken by every verb; `--input` may be given more than once.
VERBS: dict[str, tuple[int, tuple[str, ...]]] = {
    "describe": (0, ()),
    "ensure-repo": (0, ("--private",)),
    "ci-runs": (0, ("--branch", "--limit")),
    "failed-log": (0, ("--url",)),
    "set-variable": (2, ("--environment",)),
    "set-secret": (1, ("--environment",)),
    "ensure-environment": (1, ("--branch",)),
    "dispatch": (1, ("--ref", "--input")),
    "oidc-subject": (0, ()),
}
#: Flags that stand alone; every other flag takes the word after it.
SWITCHES = ("--private",)
#: What a variable or secret may be called on GitHub, and so what reaches a URL or argv as a name.
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
#: The run a run's URL names: `https://github.com/owner/name/actions/runs/<id>`, with or without more after.
RUN_ID = re.compile(r"/runs/(\d+)(?:/|$|\?|#)")
#: Who issues a pipeline's OIDC token on github.com; an Enterprise Server issues its own.
ISSUER = "https://token.actions.githubusercontent.com"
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


def gh(*argv: str, given: str | None = None) -> subprocess.CompletedProcess[str]:
    """`gh`, found the way Windows finds it too, with `given` on its standard input or nothing there."""
    program = shutil.which("gh")
    if program is None:
        raise Refused("gh is not installed: install it from https://cli.github.com, then gh auth login")
    try:
        if given is not None:
            return subprocess.run([program, *argv], input=given, capture_output=True, text=True,
                                  errors="replace", check=False)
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


def hostname(netloc: str) -> list[str]:
    """`gh api`'s `--hostname`, for an Enterprise Server; github.com needs none."""
    return [] if host_of(netloc) == GITHUB else ["--hostname", netloc]


def api(netloc: str, method: str, path: str, payload: dict | None = None) -> subprocess.CompletedProcess[str]:
    """A REST call through `gh api`, with any body on standard input. The path has no leading `/`: nothing
    on Windows may read it as a file."""
    return gh("api", *hostname(netloc), "--method", method, path, *(["--input", "-"] if payload is not None else []),
              given=json.dumps(payload) if payload is not None else None)


def decoded(done: subprocess.CompletedProcess[str]) -> dict:
    try:
        found = json.loads(done.stdout) if done.stdout.strip() else {}
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def failed_log(remote: str, url: str) -> str:
    """The failed jobs' log of the run a URL names, as `gh run view <id> --log-failed` prints it."""
    _, netloc, path = parsed(remote)
    run = RUN_ID.search(url)
    if not run:
        raise Refused(f"{url} names no run: give the run's URL, .../actions/runs/<id>", 2)
    viewed = gh("run", "view", run.group(1), "--log-failed", "--repo", named(netloc, path))
    if viewed.returncode != 0:
        raise failed(viewed, f"reading run {run.group(1)}'s failed log on {path}",
                     f"read it on GitHub at {url}")
    return viewed.stdout


def checked_name(name: str, what: str) -> str:
    if not NAME.match(name):
        raise Refused(f"{name!r} is not a {what} name GitHub takes: letters, digits and _, not first a digit", 2)
    return name


def set_variable(remote: str, name: str, value: str, environment: str | None) -> dict:
    """`gh variable set`, on the repository or one of its environments. A variable is not a secret: its value
    is shown on GitHub to anybody who can read the repository's settings."""
    _, netloc, path = parsed(remote)
    where = ["--env", environment] if environment else []
    done = gh("variable", "set", checked_name(name, "variable"), "--body", value, "--repo", named(netloc, path),
              *where)
    if done.returncode != 0:
        raise failed(done, f"setting variable {name} on {path}",
                     "set it under Settings > Secrets and variables > Actions, or check gh's scopes")
    return {}


def secret_value() -> str:
    """The secret, from standard input; one line ending is dropped, as `echo` adds one. Never a terminal:
    this script reads no `/dev/tty`, and a prompt nobody answers is a hung bootstrap."""
    if sys.stdin is None or sys.stdin.isatty():
        raise Refused("set-secret reads the value from standard input: printf %s \"$VALUE\" | python3 "
                      "scripts/forge.py set-secret <NAME>", 2)
    value = sys.stdin.read()
    value = value[:-2] if value.endswith("\r\n") else value[:-1] if value.endswith("\n") else value
    if not value:
        raise Refused("set-secret was given no value on standard input: pipe the value in, never in argv", 2)
    return value


def set_secret(remote: str, name: str, environment: str | None) -> dict:
    """`gh secret set`, the value on its standard input and never in argv."""
    _, netloc, path = parsed(remote)
    value = secret_value()
    where = ["--env", environment] if environment else []
    done = gh("secret", "set", checked_name(name, "secret"), "--repo", named(netloc, path), *where, given=value)
    if done.returncode != 0:
        raise failed(done, f"setting secret {name} on {path} (value withheld)",
                     "set it under Settings > Secrets and variables > Actions, or check gh's scopes")
    return {}


def ensure_environment(remote: str, environment: str, branch: str) -> dict:
    """An environment that deploys from `branch` and nothing else, as aws's `ensure_environments` makes it.

    Read before writing, because the PUT is a replace: an environment already on custom branch policies is
    one this made, and maybe one somebody has since given reviewers or a wait timer, so it is left as it is
    and only its branch list is checked. `custom_branch_policies`, never `protected_branches`, which admits
    whatever branches happen to be protected — none, in a repository just made. Prints whether the
    environment was not there before."""
    _, netloc, path = parsed(remote)
    at = f"repos/{path}/environments/{urllib.parse.quote(environment, safe='')}"
    fix = "set it under Settings > Environments, or check gh's scopes (a private repository needs a paid plan)"
    found = api(netloc, "GET", at)
    said = f"{found.stderr}\n{found.stdout}"
    if found.returncode != 0 and not re.search(r"HTTP 404|Not Found", said):
        raise failed(found, f"reading the {environment} environment of {path}", fix)
    created = found.returncode != 0
    policy = decoded(found).get("deployment_branch_policy") or {}
    if not (isinstance(policy, dict) and policy.get("custom_branch_policies")):
        made = api(netloc, "PUT", at, {"deployment_branch_policy": {"protected_branches": False,
                                                                   "custom_branch_policies": True}})
        if made.returncode != 0:
            raise failed(made, f"making the {environment} environment of {path}", fix)
    policies = f"{at}/deployment-branch-policies"
    listed = api(netloc, "GET", policies)
    if listed.returncode != 0:
        raise failed(listed, f"reading which branches deploy to {environment} on {path}", fix)
    held = decoded(listed).get("branch_policies") or []
    if branch not in [one.get("name") for one in held if isinstance(one, dict)]:
        added = api(netloc, "POST", policies, {"name": branch, "type": "branch"})
        if added.returncode != 0:
            raise failed(added, f"naming {branch} as the branch that deploys to {environment} on {path}", fix)
    return {"created": created}


def dispatch(remote: str, workflow: str, ref: str | None, inputs: list[str]) -> dict:
    """`gh workflow run`, with each `--input k=v` as `-f k=v`; without `--ref`, the default branch's file."""
    _, netloc, path = parsed(remote)
    fields: list[str] = []
    for given in inputs:
        if "=" not in given or not given.split("=", 1)[0]:
            raise Refused(f"--input {given} is not key=value", 2)
        fields += ["-f", given]
    done = gh("workflow", "run", workflow, "--repo", named(netloc, path), *(["--ref", ref] if ref else []),
              *fields)
    if done.returncode != 0:
        raise failed(done, f"starting {workflow} on {path}",
                     f"{workflow} must be on the default branch with a workflow_dispatch trigger; start it from "
                     f"the Actions tab")
    return {}


def oidc_subject(remote: str) -> dict:
    """Who issues a pipeline's token, the audience it carries when a job asks for none, and the prefix of its
    `sub` claim, as aws's `github_subject_prefix` reads it.

    Usually `repo:owner/name`, but an organisation can have the immutable form on, and then it is
    `repo:owner@<id>/name@<id>`. So it is asked, from the repository's OIDC customization; where that cannot
    be read the name form is answered and stderr says so — a wrong guess is a pipeline that cannot assume the
    role, with a trust that reads correctly. A signed-out `gh` is a refusal, never a guess."""
    _, netloc, path = parsed(remote)
    default = f"repo:{path}"
    asked = api(netloc, "GET", f"repos/{path}/actions/oidc/customization/sub")
    if asked.returncode != 0 and (SIGNED_OUT.search(asked.stderr) or UNREACHABLE.search(asked.stderr)):
        raise failed(asked, f"reading {path}'s OIDC subject", SIGN_IN)
    prefix = decoded(asked).get("sub_claim_prefix") if asked.returncode == 0 else None
    if not isinstance(prefix, str) or not prefix:
        if asked.returncode != 0:
            print(f"forge.py: could not read {path}'s OIDC subject prefix ({last_line(asked)}); answering "
                  f"{default}: check gh api repos/{path}/actions/oidc/customization/sub", file=sys.stderr)
        prefix = default
    host = host_of(netloc)
    issuer = ISSUER if host == GITHUB else f"https://{netloc}/_services/token"
    owner = path.split("/", 1)[0]
    return {"issuer": issuer, "audience": f"https://{netloc}/{owner}", "subject_prefix": prefix}


def arguments(argv: list[str]) -> tuple[str, list[str], dict[str, str], list[str]]:
    """The verb, its words, its flags and its `--input`s, or a usage refusal (exit 2). Flags and `--remote`
    may come anywhere after the verb; after `--`, every word is one of the verb's own."""
    usage = f"forge.py <{'|'.join(VERBS)}> [words] [flags] [--remote <url>], each verb's as the README says"
    if not argv:
        raise Refused(f"usage: {usage}", 2)
    verb, rest = argv[0], argv[1:]
    if verb not in VERBS:
        raise Refused(f"{verb} is not a verb of contract {CONTRACT}: {', '.join(VERBS)}", 2)
    count, takes = VERBS[verb]
    words: list[str] = []
    flags: dict[str, str] = {}
    inputs: list[str] = []
    ended = False
    while rest:
        word = rest.pop(0)
        if ended or not word.startswith("--"):
            words.append(word)
        elif word == "--":
            ended = True
        elif word in SWITCHES and word in takes:
            flags[word[2:]] = "yes"
        elif word in (*takes, "--remote") and rest:
            if word == "--input":
                inputs.append(rest.pop(0))
            else:
                flags[word[2:]] = rest.pop(0)
        else:
            raise Refused(f"{verb} does not take {word}: {usage}", 2)
    if len(words) != count:
        raise Refused(f"{verb} takes {count} word{'s' if count != 1 else ''} before its flags, not {len(words)}: "
                      f"{usage}", 2)
    return verb, words, flags, inputs


def run(argv: list[str]) -> object:
    """The verb, done: JSON for every verb but `failed-log`, whose answer is the log as text."""
    verb, words, flags, inputs = arguments(argv)
    limit = flags.get("limit", "20")
    if not str(limit).isdigit() or int(limit) < 1:
        raise Refused("--limit is a whole number of runs, at least 1", 2)
    if verb == "failed-log" and not flags.get("url"):
        raise Refused("failed-log takes --url <run url>", 2)
    remote = origin(flags.get("remote"))
    if verb == "describe":
        return describe(remote)
    if verb == "ensure-repo":
        return ensure_repo(remote, bool(flags.get("private")))
    if verb == "ci-runs":
        return ci_runs(remote, flags.get("branch", "main"), int(limit))
    if verb == "failed-log":
        return failed_log(remote, flags["url"])
    if verb == "set-variable":
        return set_variable(remote, words[0], words[1], flags.get("environment"))
    if verb == "set-secret":
        return set_secret(remote, words[0], flags.get("environment"))
    if verb == "ensure-environment":
        return ensure_environment(remote, words[0], flags.get("branch", "main"))
    if verb == "dispatch":
        return dispatch(remote, words[0], flags.get("ref"), inputs)
    return oidc_subject(remote)


def main(argv: list[str]) -> int:
    try:
        said = run(argv)
    except Refused as refused:
        print(f"forge.py: {refused}", file=sys.stderr)
        return refused.code
    if isinstance(said, str):
        sys.stdout.write(said)
    else:
        print(json.dumps(said))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
