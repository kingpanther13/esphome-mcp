# ESPHome MCP

## Supported releases

- Support only current stable releases of Home Assistant Core, Supervisor, ESPHome Device Builder and the HA-MCP integration used in HAOS tests. Use the latest stable HAOS release that publishes the required OVA image.
- Follow the installed Device Builder's native MCP schemas. Test upcoming changes on beta builds to catch regressions early. Keep stable as the support target and avoid compatibility branches for older releases.
- Treat routine minimum-version bumps as maintenance. A version bump alone does not warrant checking **Breaking change** in the PR template.
- Keep the Core requirement in `hacs.json`, the README and the HAOS image builder in sync.

## Native Device Builder tools

Native ESPHome MCP tools always take precedence. Discover the installed catalog
with `esp_native_tools` and check the schema before implementing or changing a
tool. When a native tool duplicates an existing `esp_*` tool, keep the public
wrapper and have it call the native tool through the shared native MCP client.
Translate arguments and results as needed. Keep only behavior the native tool
doesn't provide, such as Home Assistant registry context. Never replay a failed
native write through another transport.

## GitHub branch checks

Run tests, linters and builds in GitHub Actions. Use a separate verification
branch in the owned repo or an Actions-enabled fork. Set `repo` to the repository
that owns `remote`. A manual workflow compares against the destination's
`origin/master`. When using a fork, fast-forward its `master` to upstream
before starting work and again before dispatching checks. If the sync fails,
resolve the divergence without force-pushing the fork's default branch.

```sh
upstream=kingpanther13/esphome-mcp
repo=$upstream  # Set to OWNER/esphome-mcp when testing on a fork.
remote=origin
branch=ci/my-change
if [ "$repo" != "$upstream" ]; then
  gh repo sync "$repo" --source "$upstream" --branch master || exit 1
fi
git fetch "$remote" master
git switch -c "$branch" FETCH_HEAD
```

Commit the candidate on that branch. If upstream has moved, incorporate the
new baseline before verifying. Then push and dispatch the checks.

```sh
if [ "$repo" != "$upstream" ]; then
  gh repo sync "$repo" --source "$upstream" --branch master || exit 1
fi
git push "$remote" "HEAD:refs/heads/$branch"
gh workflow run pr.yml -R "$repo" --ref "$branch"
gh workflow run validate.yml -R "$repo" --ref "$branch"
gh workflow run e2e-component.yml -R "$repo" --ref "$branch"
gh run list -R "$repo" --branch "$branch" --commit "$(git rev-parse HEAD)"
```

Watch each returned ID with `gh run watch RUN_ID -R "$repo" --interval 90 --exit-status`.
Use `gh run view RUN_ID -R "$repo" --log-failed` to diagnose failures. Wait for
CI to finish, bundle the fixes, and repeat on the verification branch. Push the
verified commit to the PR branch. Use the repository PR template and open a
draft. Monitor PR checks, comments, reviews and inline threads on the latest
commit, including collapsed review sections. Verify findings on the dev VM
before changing behavior. Normal PR CI also runs the beta Core lane.

## Live HAOS development

Use [the ESPHome HAOS guide](docs/dev-ha-env.md). For a branch already pushed
as above, generate a fresh private key outside the checkout and start the
embedded HAOS fixture. Omit `core_version` for the pinned stable Core.

```sh
umask 077
envdir=$(mktemp -d)
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:4096 -out "$envdir/key.pem"
gh workflow run e2e-component.yml -R "$repo" --ref "$branch" \
  -f dev_minutes=240 \
  -f public_key="$(openssl pkey -in "$envdir/key.pem" -pubout | openssl base64 -A)"
```

When the run reaches **Keep running**, set `run` to its ID. Keep the key,
decrypted URLs and session data private. In a synced HA-MCP checkout, use
[its documented shim](https://github.com/homeassistant-ai/ha-mcp/blob/master/docs/dev-ha-env.md)
with this run's URL file only.

```sh
gh run download "$run" -R "$repo" -n dev-ha-env-urls -D "$envdir"
openssl pkeyutl -decrypt -inkey "$envdir/key.pem" -pkeyopt rsa_padding_mode:oaep \
  -in "$envdir/dev-ha-env-urls.enc" -out "$envdir/urls.txt"
uv run python .github/dev-ha-env/mcpshim.py "$envdir/urls.txt" tools
uv run python .github/dev-ha-env/mcpshim.py "$envdir/urls.txt" call esp_overview '{}'
uv run python .github/dev-ha-env/mcpshim.py "$envdir/urls.txt" call esp_native_tools '{}'
```

Exercise the changed paths one call at a time. Verify edits by reading them
back and restore test data. Never use a personal MCP connection for these
checks. The dev holder skips the test suite, so run regular CI separately.
Leave the dev environment running unless the user explicitly asks to stop it.
