MINOR

**`scripts/forge.py` does the rest of contract 1 through `gh`, so a target asks the forge instead of carrying
its own GitHub code.** `failed-log --url <run url>` is `gh run view <id> --log-failed` for the run the URL
names, printed as text, which is what the mender reads. `set-variable` is `gh variable set`; `set-secret` takes
the value on standard input and hands it to `gh secret set` on its standard input, so it is never in argv or a
printed line. `ensure-environment <name> [--branch main]` makes an environment that deploys from that branch
alone, as aws's `ensure_environments` does: an environment already on custom branch policies is not
rewritten. `dispatch <workflow> [--ref r] [--input k=v]` is `gh workflow run`. `oidc-subject` says the issuer,
the default audience and the `sub` prefix GitHub puts in a pipeline's token, asked of the repository's OIDC
customization and falling back to `repo:owner/name` with a line on stderr. `forge.json` now claims
`dispatch`, `environments`, `failed-log`, `secrets` and `variables`.

**Catch-up:** nothing; a target starts asking for these verbs from its own release (forge plan 26.3b, 26.3c).
