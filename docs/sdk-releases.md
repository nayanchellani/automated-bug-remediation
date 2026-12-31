# SDK release checklist

The npm and PyPI distributions share the name `triage-engine-sdk` and have independent versions. Keep the Python import `triage` and JavaScript browser subpath `triage-engine-sdk/browser`. Both packages provide a command named `triage`. Use `python -m triage.cli` for Python and the project's local `npx triage` for Node.

## Automated releases

Before the first automated release, configure both registries to trust GitHub Actions for owner `nayanchellani` and repository `automated-bug-remediation`. Use these exact filenames and environments. The GitHub environments allow only their respective release tags.

| Registry | Workflow filename | Environment | Tag pattern |
| --- | --- | --- | --- |
| [npm package settings](https://www.npmjs.com/package/triage-engine-sdk/access) | `publish-node.yml` | `npm` | `sdk-node-v*` |
| [PyPI project publishing](https://pypi.org/manage/project/triage-engine-sdk/settings/publishing/) | `publish-python.yml` | `pypi` | `sdk-python-v*` |

Enable the Publish permission for npm. Use [npm trusted publishing](https://docs.npmjs.com/trusted-publishers/) and [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/) so GitHub can request short-lived credentials. No registry secrets are needed in the repository.

1. Bump the selected version in `sdk-node/package.json` or `sdk-python/pyproject.toml`. For npm, refresh the SDK and demo lockfiles. Run [SDK tests](../CONTRIBUTING.md#check-the-affected-component) and merge the version change to `main`.
2. Check that CI passed and the version is new. In PowerShell 7 at the repository root, run the following for **one** SDK. Pushing the tag triggers a public release.

```powershell
git fetch origin main
# Choose node or python
$sdk = 'node'
if ($sdk -eq 'node') {
    $version = (git show origin/main:sdk-node/package.json | ConvertFrom-Json).version
} elseif ($sdk -eq 'python') {
    $version = git show origin/main:sdk-python/pyproject.toml | python -c 'import sys,tomllib;print(tomllib.loads(sys.stdin.read())["project"]["version"])'
} else { throw 'Unknown SDK' }
if (-not $version) { throw 'Missing SDK version' }
$tag = "sdk-$sdk-v$version"
git tag $tag origin/main
if ($LASTEXITCODE -eq 0) { git push origin "refs/tags/$tag" }
```

3. Check [Actions](https://github.com/nayanchellani/automated-bug-remediation/actions). The workflow verifies that the tagged commit belongs to the history of `main` and that the version matches. It builds and tests the selected SDK. A separate job publishes the tested files without checking out source. Branch pushes and pull requests only run CI.

## Manual release fallback

Use PowerShell 7 at the repository root in a clean checkout. Do not start a manual upload while an automated release is running for the same version.

## Build and inspect

Use a fresh output directory for each release. Avoid uploading all files from a previous build. The Python commands assume an active, isolated virtual environment.

```powershell
$out = Join-Path $PWD 'dist/sdk-release'
if (Test-Path $out) { throw 'Choose an unused release directory.' }
New-Item -ItemType Directory -Path $out | Out-Null
Push-Location sdk-node
try {
    npm pack --pack-destination $out
} finally {
    Pop-Location
}
python -m pip install build twine
python -m build --outdir $out sdk-python
```

For an existing build, set `$out` to its directory and start here.

```powershell
$npm = Get-Item "$out/triage-engine-sdk-*.tgz"
$wheel = Get-Item "$out/triage_engine_sdk-*.whl"
$source = Get-Item "$out/triage_engine_sdk-*.tar.gz"
if ($npm.Count -ne 1 -or $wheel.Count -ne 1 -or $source.Count -ne 1) {
    throw 'Expected one npm package, one wheel and one source archive.'
}
tar -tf $npm.FullName
tar -tf $source.FullName
python -m zipfile -l $wheel.FullName
python -m twine check --strict $wheel.FullName $source.FullName
npm publish $npm.FullName --access public --dry-run
```

Check the versions, README, license, entry points and file lists. Verify the artifacts in clean consumer environments before release. A dry run cannot confirm registry permissions or reserve a name.

## Publish reviewed artifacts

Only run these commands when ready to release publicly. Run each separately and verify the registry and account first. Complete npm two-factor authentication when prompted. For PyPI, supply the token at the Twine prompt. Keep credentials out of scripts and shell history.

```powershell
npm whoami --registry=https://registry.npmjs.org/
npm publish $npm.FullName --registry=https://registry.npmjs.org/ --access public
```

```powershell
python -m twine upload --repository-url https://upload.pypi.org/legacy/ $wheel.FullName $source.FullName
```

Confirm the published versions with `npm view triage-engine-sdk version` and `python -m pip index versions triage-engine-sdk`. Test installation from each registry in fresh environments.
