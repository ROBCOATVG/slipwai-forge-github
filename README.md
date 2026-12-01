# slipwai-forge-github

GitHub as a slipwai forge: where a project's repository lives and its Actions CI runs, on github.com or a
GitHub Enterprise Server. Every call goes through the `gh` command line, signed in once with
`gh auth login`, so no token passes through slipwai. `slipwai forge install github`.

## What is in it

| Part | Where |
|---|---|
| The manifest: claims `github.com`, names `gh` as the credential, says a pipeline here signs in by OIDC, and the CI dialect | `forge.json` |
| `FORGE`: the script a project is given, and `gh` as the tool it needs | `slipwai_forge_github/__init__.py` |
| Every call to GitHub, standard library only, contract 1 | `scripts/forge.py` |
| What `gh` answers, for the conformance suite's stub | `conformance/stand-in.json` |
| `scripts/forge.py`, every verb, held to its exit codes against a stub `gh` | `tests/` |

## `scripts/forge.py`

Run from the repository's root; `--remote <url>` goes after the verb and stands in for `origin`.

| Verb | What it does |
|---|---|
| `describe` | `{"contract": 1, "forge", "host", "api", "repository", "identity", "ci", "capabilities"}`, with no network and no `gh` |
| `ensure-repo [--private]` | `gh repo view`; only "Could not resolve to a Repository" is "not there", and then `gh repo create <owner/name> --private` (`--public` without the flag). Prints `{"repository", "created"}` |
| `ci-runs --branch <b> --limit <n>` | `gh run list --json status,conclusion,headSha,workflowName,url`, passed through |
| `failed-log --url <run url>` | `gh run view <id> --log-failed --repo <owner/name>` for the run the URL names; the log as text, not JSON |
| `set-variable <NAME> <value> [--environment <e>]` | `gh variable set <NAME> --body <value>`, on the repository or that environment. Prints `{}` |
| `set-secret <NAME> [--environment <e>]` | The value on standard input (one trailing newline dropped), handed to `gh secret set` on its standard input. Prints `{}` |
| `ensure-environment <name> [--branch main]` | `gh api` PUT `repos/<o>/<n>/environments/<name>` on custom branch policies, then that branch as the only one that deploys. An environment already on custom policies is not rewritten. Prints `{"created"}` |
| `dispatch <workflow> [--ref <r>] [--input k=v]…` | `gh workflow run <workflow>`, each input as `-f k=v`. Prints `{}` |
| `oidc-subject` | `{"issuer", "audience", "subject_prefix"}`: `https://token.actions.githubusercontent.com` (an Enterprise Server's own `/_services/token`), the audience a token carries when a job names none, and the `sub` prefix from `repos/<o>/<n>/actions/oidc/customization/sub`, else `repo:<owner>/<name>` with a line on stderr |

`forge.json`'s `capabilities` are `dispatch`, `environments`, `failed-log`, `secrets` and `variables`; with
`"identity": "oidc"`, `oidc-subject` is owed too.

A secret is never in argv, where every process on the machine can read it, and never in a line this prints:

```sh
printf %s "$DEPLOY_KEY" | python3 scripts/forge.py set-secret DEPLOY_KEY --environment production
```

Exit codes: 0 done; 1 failed, one line on stderr ending in the fix; 2 usage; 3 not done here; 4 `gh` signed
out, refused, or GitHub unreachable, ending in `gh auth login`.

## Checking it

```sh
slipwai package check .
make test
```

CI runs both against the keel's `main`, on Linux and Windows, and the shared package conformance against
the newest published keel and `main`. Until the forge kind (slipwai#182) is in a published keel, the
published-keel row is red.
