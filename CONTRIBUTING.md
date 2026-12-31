# Contributing to Triage Engine

Start with a small, reproducible case. For example, if two incidents are grouped incorrectly, show the expected and observed groups using invented events and release IDs.

- For a suspected vulnerability, follow [SECURITY.md](SECURITY.md) before opening an issue.
- Check [known issues](progress.md#open-issues) and search existing issues. For a new SDK or a change to the event format, describe the use case and compatibility requirements first.
- Follow the [code of conduct](CODE_OF_CONDUCT.md). Use synthetic examples throughout, including screenshots and test fixtures.

## Set up a change

Fork the repository, clone your fork and create a focused branch. From the checkout root in PowerShell, run the following, choosing a descriptive branch name.

```powershell
git switch -c fix/incident-grouping
```

Follow [local setup](README.md#local-setup) for the full stack. For a single SDK or UI change, start with the relevant checks below. Use Node.js 22 and npm for JavaScript projects. Run Python checks in an isolated Python 3.12 environment. The npm ci command replaces node_modules in its target directory.

## Check the affected component

Run each block from the repository root. Include a regression test for a bug when possible.

### Python SDK

```powershell
python -m pip install ./sdk-python
python -m unittest discover -s sdk-python/tests -v
```

See [SDK instructions](sdk-python/README.md) for optional framework integrations. Maintainers can follow the [SDK release checklist](docs/sdk-releases.md) to package either SDK.

### Node and browser SDK

```powershell
npm ci --prefix sdk-node
npm run build --prefix sdk-node
npm test --prefix sdk-node
```

### Dashboard

```powershell
npm ci --prefix frontend
npm run lint --prefix frontend
npm run build --prefix frontend
```

### Backend

**Database tests drop mapped tables.** Use only a disposable pgvector database whose name ends in `_test` and differs from the application database. Verify the connection before testing. Follow [test precautions](README.md#limits-and-test-evidence) and leave TRIAGE_LIVE_DEMO unset for routine checks. Live tests can send source to a provider and incur costs.

After configuring the backend and its test database, run these commands in PowerShell.

```powershell
npm ci --prefix backend/analyzer
Push-Location backend
try {
    python -m pip install -r requirements.txt
    python -m pytest
} finally {
    Pop-Location
}
```

## Open a pull request

Keep unrelated formatting changes out of the diff. Link the issue, describe the behavior change and list the checks you actually ran. Explain any skipped coverage. For schema or SDK changes, describe backwards compatibility, migrations and rollback. Update the [changelog](CHANGELOG.md) for user-visible changes.

Review staged files for secrets, real stack traces and source archives before pushing. Check generated patches manually and exercise changed behavior. Static checks alone cannot establish that a repair works.
