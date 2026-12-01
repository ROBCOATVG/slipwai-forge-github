"""`scripts/forge.py` against a stand-in `gh` on `PATH`: what the keel's `trunk_remote.publish` does with `gh`
today (`gh repo view`, then `gh repo create <owner/name> --private`), moved here (forge plan 26.1c), and held
to contract 1's JSON and exit codes.

game-club-manager-new was given `https://github.com/luke-gee/game-club-manager` on the board, and nothing ever
created it. These cases are the ones that made the keel create it, asked of the script a project is now given.

Standard library only, as the script is: no keel, no account, no network.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "forge.py"
RUNS = [{"status": "completed", "conclusion": "success", "headSha": "a" * 40, "workflowName": "verify",
         "url": "https://github.com/me/demo/actions/runs/2"},
        {"status": "in_progress", "conclusion": "", "headSha": "b" * 40, "workflowName": "verify",
         "url": "https://github.com/me/demo/actions/runs/1"}]


class ForgeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        home = Path(self.dir.name)
        self.bin, self.work, self.calls = home / "bin", home / "work", home / "gh-calls.json"
        self.bin.mkdir()
        self.work.mkdir()
        self.calls.write_text("[]", encoding="utf-8")
        self.answers: dict[str, dict] = {}
        self.env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"}
        self.gh()

    def gh(self, **answers: dict) -> None:
        """A `gh` answering each subcommand pair (`repo_view`, `repo_create`, `run_list`) as told, and recording
        every argv. Unanswered: `repo view` says the repository is not there, everything else succeeds."""
        self.answers.update(answers)
        program = self.bin / "gh-stub.py"
        program.write_text(f"""import json, sys
argv = sys.argv[1:]
calls = json.load(open({str(self.calls)!r}))
calls.append(argv)
json.dump(calls, open({str(self.calls)!r}, "w"))
missing = "GraphQL: Could not resolve to a Repository with the name 'x'. (repository)"
default = {{"repo_view": {{"exit": 1, "stderr": missing}},
           "run_list": {{"stdout": {json.dumps(json.dumps(RUNS))}}}}}
answer = {{**default, **{json.dumps(self.answers)}}}.get("_".join(argv[:2]), {{}})
sys.stdout.write(answer.get("stdout", ""))
sys.stderr.write(answer.get("stderr", ""))
raise SystemExit(answer.get("exit", 0))
""", encoding="utf-8")
        launcher = self.bin / "gh"
        launcher.write_text(f"#!{sys.executable}\nexec(open({str(program)!r}).read())\n", encoding="utf-8")
        launcher.chmod(0o755)
        if os.name == "nt":
            (self.bin / "gh.cmd").write_text(f'@"{sys.executable}" "{program}" %*\r\n', encoding="utf-8")

    def forge(self, *argv: str, remote: str | None = "https://github.com/me/demo.git") -> tuple[int, Any, str]:
        given = ("--remote", remote) if remote else ()
        done = subprocess.run([sys.executable, str(SCRIPT), *argv, *given], cwd=self.work, env=self.env,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, check=False)
        try:
            out: Any = json.loads(done.stdout) if done.stdout.strip() else None
        except ValueError:
            out = done.stdout
        return done.returncode, out, done.stderr

    def called(self) -> list[list[str]]:
        return json.loads(self.calls.read_text(encoding="utf-8"))

    def test_a_repository_that_is_not_there_is_created_private(self) -> None:
        code, out, err = self.forge("ensure-repo", "--private")
        self.assertEqual((code, out), (0, {"repository": "me/demo", "created": True}), err)
        self.assertEqual(self.called(), [["repo", "view", "me/demo", "--json", "name"],
                                         ["repo", "create", "me/demo", "--private"]])

    def test_a_repository_that_is_there_is_not_created(self) -> None:
        self.gh(repo_view={"stdout": '{"name": "demo"}'})
        code, out, err = self.forge("ensure-repo", "--private")
        self.assertEqual((code, out), (0, {"repository": "me/demo", "created": False}), err)
        self.assertEqual([argv[:2] for argv in self.called()], [["repo", "view"]])

    def test_gh_signed_out_creates_nothing_and_exits_4_naming_the_sign_in(self) -> None:
        self.gh(repo_view={"exit": 4, "stderr": "To get started with GitHub CLI, please run:  gh auth login"})
        code, out, err = self.forge("ensure-repo", "--private")
        self.assertEqual((code, out), (4, None))
        self.assertTrue(err.strip().endswith("gh auth login"), err)
        self.assertEqual([argv[:2] for argv in self.called()], [["repo", "view"]])

    def test_anything_but_not_there_creates_nothing(self) -> None:
        self.gh(repo_view={"exit": 1, "stderr": "HTTP 502: Bad Gateway"})
        code, _, err = self.forge("ensure-repo", "--private")
        self.assertEqual(code, 1)
        self.assertIn("nothing was created", err)
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertEqual([argv[:2] for argv in self.called()], [["repo", "view"]])

    def test_a_create_that_fails_is_said_in_one_line_ending_in_the_fix(self) -> None:
        self.gh(repo_create={"exit": 1, "stderr": "HTTP 403: no"})
        code, _, err = self.forge("ensure-repo", "--private")
        self.assertEqual(code, 1)
        self.assertIn("HTTP 403: no", err)
        self.assertTrue(err.strip().endswith("git push -u origin main"), err)

    def test_an_enterprise_server_repository_is_named_with_its_host(self) -> None:
        code, out, err = self.forge("ensure-repo", "--private", remote="git@ghe.example:me/demo.git")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.called()[-1], ["repo", "create", "ghe.example/me/demo", "--private"])

    def test_no_gh_installed_is_said_with_where_to_get_it(self) -> None:
        self.env["PATH"] = str(self.work)
        code, _, err = self.forge("ensure-repo", "--private")
        self.assertEqual(code, 1)
        self.assertIn("https://cli.github.com", err)

    def test_ci_runs_is_gh_run_list_passed_through(self) -> None:
        code, out, err = self.forge("ci-runs", "--branch", "trunk", "--limit", "7")
        self.assertEqual((code, out), (0, RUNS), err)
        self.assertEqual(self.called(), [["run", "list", "--branch", "trunk", "--limit", "7", "--json",
                                          "status,conclusion,headSha,workflowName,url", "--repo", "me/demo"]])

    def test_describe_runs_no_gh_and_reads_every_way_a_remote_is_written(self) -> None:
        for remote in ("https://github.com/me/demo.git", "git@github.com:me/demo.git",
                       "ssh://git@github.com/me/demo", "https://github.com/me/demo/"):
            code, out, err = self.forge("describe", remote=remote)
            self.assertEqual(code, 0, err)
            self.assertEqual(out, {"contract": 1, "forge": "github", "host": "github.com",
                                   "api": "https://api.github.com", "repository": "me/demo", "identity": "oidc",
                                   "ci": {"dialect": "actions", "directory": ".github/workflows"},
                                   "capabilities": []})
        self.assertEqual(self.called(), [])

    def test_a_remote_that_names_no_owner_and_name_is_refused(self) -> None:
        self.assertEqual(self.forge("describe", remote="https://github.com/me")[0], 1)

    def test_a_verb_not_claimed_exits_3_and_one_not_in_the_contract_exits_2(self) -> None:
        for verb in ("failed-log", "set-variable", "set-secret", "ensure-environment", "dispatch", "oidc-subject"):
            self.assertEqual(self.forge(verb)[:2], (3, None), verb)
        self.assertEqual(self.forge("no-such-verb")[:2], (2, None))
        self.assertEqual(self.forge("ensure-repo", "--public")[:2], (2, None))
        self.assertEqual(self.called(), [])


if __name__ == "__main__":
    unittest.main()
