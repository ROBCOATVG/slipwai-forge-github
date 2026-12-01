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
| `scripts/forge.py` held to its exit codes against a stub `gh` | `tests/` |

## `scripts/forge.py`

Run from the repository's root; `--remote <url>` goes after the verb and stands in for `origin`.

| Verb | What it does |
|---|---|
| `describe` | `{"contract": 1, "forge", "host", "api", "repository", "identity", "ci", "capabilities"}`, with no network and no `gh` |
| `ensure-repo [--private]` | `gh repo view`; only "Could not resolve to a Repository" is "not there", and then `gh repo create <owner/name> --private` (`--public` without the flag). Prints `{"repository", "created"}` |
| `ci-runs --branch <b> --limit <n>` | `gh run list --json status,conclusion,headSha,workflowName,url`, passed through |
| anything else contract 1 names | exit 3 at this version |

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
