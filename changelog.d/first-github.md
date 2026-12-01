MINOR

**GitHub ships as a forge package: `scripts/forge.py` at contract 1, through `gh`.** `describe` answers which
forge, host, API and repository a remote names with no network; `ensure-repo` creates the repository with
`gh repo create <owner/name> --private` only where `gh repo view` says it is not there, as the keel's
`trunk_remote.publish` has always done; `ci-runs` is `gh run list --json status,conclusion,headSha,workflowName,url`
passed through. Every other verb of the contract exits 3 for now. `forge.json` claims `github.com`, names `gh`
and `gh auth login` as the credential, and says a pipeline here signs in to a cloud by OIDC.

**Catch-up:** nothing; this is the first release of github.
