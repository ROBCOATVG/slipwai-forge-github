"""`scripts/forge.py` against a stand-in `gh` on `PATH`: what the keel's `trunk_remote.publish` does with `gh`
today (`gh repo view`, then `gh repo create <owner/name> --private`), moved here (forge plan 26.1c), what aws's
`bootstrap.py` and `deploy.py` do with it for a target (26.3a), and held to contract 1's JSON and exit codes.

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
        self.fed = home / "gh-stdin.json"
        self.bin.mkdir()
        self.work.mkdir()
        self.calls.write_text("[]", encoding="utf-8")
        self.fed.write_text("[]", encoding="utf-8")
        self.answers: dict[str, dict] = {}
        self.env = {**os.environ, "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"}
        self.gh()

    def gh(self, **answers: dict) -> None:
        """A `gh` answering each call as told, and recording every argv and what it was given on stdin.

        A call is keyed by its first two words (`repo_view`, `secret_set`), or for `gh api` by
        `api <METHOD> <path>`. Unanswered: `repo view` says the repository is not there, everything else
        succeeds with nothing to say."""
        self.answers.update(answers)
        program = self.bin / "gh-stub.py"
        program.write_text(f"""import json, sys
argv = sys.argv[1:]
given = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
calls = json.load(open({str(self.calls)!r}))
calls.append(argv)
json.dump(calls, open({str(self.calls)!r}, "w"))
fed = json.load(open({str(self.fed)!r}))
fed.append(given)
json.dump(fed, open({str(self.fed)!r}, "w"))
if argv[:1] == ["api"]:
    method = argv[argv.index("--method") + 1] if "--method" in argv else "GET"
    key = "api " + method + " " + next(word for word in argv if word.startswith("repos/"))
else:
    key = "_".join(argv[:2])
missing = "GraphQL: Could not resolve to a Repository with the name 'x'. (repository)"
default = {{"repo_view": {{"exit": 1, "stderr": missing}},
           "run_list": {{"stdout": {json.dumps(json.dumps(RUNS))}}}}}
answer = {{**default, **{json.dumps(self.answers)}}}.get(key, {{}})
sys.stdout.write(answer.get("stdout", ""))
sys.stderr.write(answer.get("stderr", ""))
raise SystemExit(answer.get("exit", 0))
""", encoding="utf-8")
        launcher = self.bin / "gh"
        launcher.write_text(f"#!{sys.executable}\nexec(open({str(program)!r}).read())\n", encoding="utf-8")
        launcher.chmod(0o755)
        if os.name == "nt":
            (self.bin / "gh.cmd").write_text(f'@"{sys.executable}" "{program}" %*\r\n', encoding="utf-8")

    def forge(self, *argv: str, remote: str | None = "https://github.com/me/demo.git",
              stdin: str = "") -> tuple[int, Any, str]:
        given = ("--remote", remote) if remote else ()
        done = subprocess.run([sys.executable, str(SCRIPT), *argv, *given], cwd=self.work, env=self.env,
                              input=stdin or "", capture_output=True, text=True, timeout=60, check=False)
        try:
            out: Any = json.loads(done.stdout) if done.stdout.strip() else None
        except ValueError:
            out = done.stdout
        return done.returncode, out, done.stderr

    def called(self) -> list[list[str]]:
        return json.loads(self.calls.read_text(encoding="utf-8"))

    def stdin_of_calls(self) -> list[str]:
        return json.loads(self.fed.read_text(encoding="utf-8"))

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
                                   "capabilities": ["dispatch", "environments", "failed-log", "secrets",
                                                    "variables"]})
        self.assertEqual(self.called(), [])

    def test_a_remote_that_names_no_owner_and_name_is_refused(self) -> None:
        self.assertEqual(self.forge("describe", remote="https://github.com/me")[0], 1)

    def test_describe_agrees_with_the_manifest(self) -> None:
        manifest = json.loads((SCRIPT.parent.parent / "forge.json").read_text(encoding="utf-8"))
        _, out, _ = self.forge("describe")
        self.assertEqual((out["ci"], out["identity"], sorted(out["capabilities"])),
                         (manifest["ci"], manifest["identity"], sorted(manifest["capabilities"])))

    def test_a_verb_not_in_the_contract_or_a_word_too_many_exits_2(self) -> None:
        for argv in (("no-such-verb",), ("ensure-repo", "--public"), ("ensure-repo", "extra"),
                     ("set-variable", "ONLY_NAME"), ("dispatch",), ("failed-log",),
                     ("failed-log", "--url", "https://github.com/me/demo/pulls/3"),
                     ("set-variable", "not-a-name", "1"), ("dispatch", "deploy.yml", "--input", "novalue")):
            self.assertEqual(self.forge(*argv, stdin="")[:2], (2, None), argv)
        self.assertEqual(self.called(), [])

    def test_failed_log_is_gh_run_view_of_the_run_the_url_names_printed_as_text(self) -> None:
        self.gh(run_view={"stdout": "verify\tTest\tFAIL: test_x\n"})
        code, out, err = self.forge("failed-log", "--url", "https://github.com/me/demo/actions/runs/123456")
        self.assertEqual((code, out), (0, "verify\tTest\tFAIL: test_x\n"), err)
        self.assertEqual(self.called(), [["run", "view", "123456", "--log-failed", "--repo", "me/demo"]])

    def test_failed_log_reads_a_job_url_by_its_run(self) -> None:
        code, _, err = self.forge("failed-log", "--url", "https://github.com/me/demo/actions/runs/77/job/9")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.called()[0][:3], ["run", "view", "77"])

    def test_failed_log_signed_out_exits_4_naming_the_sign_in(self) -> None:
        self.gh(run_view={"exit": 4, "stderr": "To get started with GitHub CLI, please run:  gh auth login"})
        code, _, err = self.forge("failed-log", "--url", "https://github.com/me/demo/actions/runs/1")
        self.assertEqual(code, 4)
        self.assertTrue(err.strip().endswith("gh auth login"), err)

    def test_set_variable_is_gh_variable_set_on_the_repository_or_an_environment(self) -> None:
        self.assertEqual(self.forge("set-variable", "AWS_REGION", "eu-west-2")[:2], (0, {}))
        self.assertEqual(self.forge("set-variable", "ROLE", "arn:x", "--environment", "production")[:2], (0, {}))
        self.assertEqual(self.called(), [
            ["variable", "set", "AWS_REGION", "--body", "eu-west-2", "--repo", "me/demo"],
            ["variable", "set", "ROLE", "--body", "arn:x", "--repo", "me/demo", "--env", "production"]])

    def test_a_variable_gh_refuses_is_one_line_ending_in_the_fix(self) -> None:
        self.gh(variable_set={"exit": 1, "stderr": "HTTP 403: Resource not accessible"})
        code, _, err = self.forge("set-variable", "A", "1")
        self.assertEqual(code, 1)
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertTrue(err.strip().endswith("check gh's scopes"), err)

    def test_a_secret_goes_from_stdin_to_gh_s_stdin_and_never_into_argv_or_a_line(self) -> None:
        secret = "s3cr3t-value-never-shown"
        code, out, err = self.forge("set-secret", "DEPLOY_KEY", "--environment", "staging", stdin=secret + "\n")
        self.assertEqual((code, out), (0, {}), err)
        self.assertEqual(self.called(), [["secret", "set", "DEPLOY_KEY", "--repo", "me/demo", "--env", "staging"]])
        self.assertEqual(self.stdin_of_calls(), [secret])
        self.assertNotIn(secret, err)
        self.gh(secret_set={"exit": 1, "stderr": "HTTP 422: nope"})
        code, out, err = self.forge("set-secret", "DEPLOY_KEY", stdin=secret)
        self.assertEqual(code, 1)
        self.assertNotIn(secret, err + str(out))
        self.assertIn("value withheld", err)
        self.assertNotIn(secret, json.dumps(self.called()))

    def test_a_secret_with_no_value_on_stdin_is_a_usage_refusal(self) -> None:
        self.assertEqual(self.forge("set-secret", "DEPLOY_KEY", stdin="")[:2], (2, None))
        self.assertEqual(self.called(), [])

    def test_ensure_environment_makes_it_and_names_the_branch_that_deploys(self) -> None:
        at = "repos/me/demo/environments/production"
        self.gh(**{f"api GET {at}": {"exit": 1, "stderr": "gh: Not Found (HTTP 404)"},
                   f"api GET {at}/deployment-branch-policies": {"stdout": '{"branch_policies": []}'}})
        code, out, err = self.forge("ensure-environment", "production")
        self.assertEqual((code, out), (0, {"created": True}), err)
        calls = self.called()
        self.assertEqual([call[2:4] for call in calls],
                         [["GET", at], ["PUT", at], ["GET", f"{at}/deployment-branch-policies"],
                          ["POST", f"{at}/deployment-branch-policies"]])
        self.assertEqual([json.loads(given) if given else None for given in self.stdin_of_calls()], [
            None, {"deployment_branch_policy": {"protected_branches": False, "custom_branch_policies": True}},
            None, {"name": "main", "type": "branch"}])

    def test_an_environment_already_guarded_is_not_rewritten(self) -> None:
        at = "repos/me/demo/environments/staging"
        self.gh(**{f"api GET {at}": {"stdout": json.dumps({"deployment_branch_policy": {
                       "protected_branches": False, "custom_branch_policies": True}})},
                   f"api GET {at}/deployment-branch-policies": {"stdout": json.dumps({"branch_policies": [
                       {"name": "trunk", "type": "branch"}]})}})
        code, out, err = self.forge("ensure-environment", "staging", "--branch", "trunk")
        self.assertEqual((code, out), (0, {"created": False}), err)
        self.assertEqual([call[2] for call in self.called()], ["GET", "GET"])

    def test_an_environment_gh_cannot_make_is_one_line_ending_in_the_fix(self) -> None:
        at = "repos/me/demo/environments/production"
        self.gh(**{f"api GET {at}": {"exit": 1, "stderr": "gh: Not Found (HTTP 404)"},
                   f"api PUT {at}": {"exit": 1, "stderr": "gh: Upgrade to GitHub Pro (HTTP 422)"}})
        code, _, err = self.forge("ensure-environment", "production")
        self.assertEqual(code, 1)
        self.assertEqual(len(err.strip().splitlines()), 1)
        self.assertIn("Settings > Environments", err)

    def test_an_enterprise_server_api_call_names_its_host(self) -> None:
        self.forge("ensure-environment", "production", remote="https://ghe.example/me/demo")
        self.assertEqual(self.called()[0][:3], ["api", "--hostname", "ghe.example"])

    def test_dispatch_is_gh_workflow_run_with_its_ref_and_inputs(self) -> None:
        code, out, err = self.forge("dispatch", "production.yml", "--ref", "main", "--input", "commit=abc",
                                    "--input", "note=a=b")
        self.assertEqual((code, out), (0, {}), err)
        self.assertEqual(self.called(), [["workflow", "run", "production.yml", "--repo", "me/demo", "--ref", "main",
                                          "-f", "commit=abc", "-f", "note=a=b"]])

    def test_a_dispatch_gh_refuses_ends_in_the_fix(self) -> None:
        self.gh(workflow_run={"exit": 1, "stderr": "could not find any workflows named production.yml"})
        code, _, err = self.forge("dispatch", "production.yml")
        self.assertEqual(code, 1)
        self.assertIn("could not find any workflows", err)
        self.assertTrue(err.strip().endswith("start it from the Actions tab"), err)

    def test_oidc_subject_asks_github_for_the_prefix(self) -> None:
        prefix = "repo:me@1/demo@2"
        self.gh(**{"api GET repos/me/demo/actions/oidc/customization/sub": {
            "stdout": json.dumps({"use_default": False, "sub_claim_prefix": prefix})}})
        code, out, err = self.forge("oidc-subject")
        self.assertEqual((code, out), (0, {"issuer": "https://token.actions.githubusercontent.com",
                                           "audience": "https://github.com/me", "subject_prefix": prefix}), err)

    def test_oidc_subject_falls_back_to_the_name_form_and_says_so(self) -> None:
        self.gh(**{"api GET repos/me/demo/actions/oidc/customization/sub": {
            "exit": 1, "stderr": "gh: Resource not accessible by integration (HTTP 403)"}})
        code, out, err = self.forge("oidc-subject")
        self.assertEqual((code, out["subject_prefix"]), (0, "repo:me/demo"), err)
        self.assertIn("answering repo:me/demo", err)

    def test_oidc_subject_signed_out_is_a_refusal_never_a_guess(self) -> None:
        self.gh(**{"api GET repos/me/demo/actions/oidc/customization/sub": {
            "exit": 4, "stderr": "To get started with GitHub CLI, please run:  gh auth login"}})
        code, out, err = self.forge("oidc-subject")
        self.assertEqual((code, out), (4, None))
        self.assertTrue(err.strip().endswith("gh auth login"), err)

    def test_an_enterprise_server_issues_its_own_tokens(self) -> None:
        code, out, err = self.forge("oidc-subject", remote="https://ghe.example/me/demo")
        self.assertEqual(code, 0, err)
        self.assertEqual((out["issuer"], out["audience"]), ("https://ghe.example/_services/token",
                                                            "https://ghe.example/me"))


if __name__ == "__main__":
    unittest.main()
