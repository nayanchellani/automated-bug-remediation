# Changelog

This log summarizes user-visible changes. See [commit history](https://github.com/nayanchellani/automated-bug-remediation/commits/main/) for individual changes.

## Unreleased

Back up PostgreSQL and rebuild both services with `docker compose up -d --build`. The API applies migration `015_dependency_kind` on startup. Re-upload older snapshots to refresh dependency classifications and lockfile coverage.

For rollback, stop API writes and back up the database. Run `alembic downgrade 014_snapshot_index` with the new backend before restoring the previous application version. The downgrade removes local-package and lock-coverage metadata. It aborts if any stored value exceeds the old limits. Preserve long values and restore the pre-upgrade backup if needed.

### Added

- `pnpm-lock.yaml` support (lockfile versions 6 and 9), including workspaces and transitive packages.
- Configurable host ports for Docker Compose.

### Changed

- The dashboard uses shadcn components for the snapshot file tree and code blocks. Code has syntax highlighting and copy buttons, and incidents highlight the failing line. The file tree supports the keyboard. Rebuild the frontend image to install the new packages.
- The API and dashboard listen on 127.0.0.1 only. Set `BIND_ADDRESS` to change this.
- Dependency audits name the cause, files and fix for unchecked packages. Local packages are listed separately. An audit based only on `package.json` is now partial, because transitive packages are not checked, so it no longer gives a health score.
- New passwords need 8–1,024 characters. Sign-in accepts up to 1,024 characters. Emails match without case.

### Fixed

- Incomplete pnpm graphs mark audits partial. Workspace manifests retain direct dependencies missing from the lock.
- Login and signup display validation messages without rendering raw API objects.
- TypeScript declaration checks respect lexical scope. Python checks distinguish moved references from unrelated edits on the same line.
- Full scans retire their own expired results and preserve standalone scans.

- The dashboard no longer shows "Copied" when copying an API key, generated patch or diff fails. It shows an error with the text selected for manual copying, and ignores new copy clicks until the current copy finishes. Copying in dialogs also works over plain HTTP ([#4](https://github.com/nayanchellani/automated-bug-remediation/issues/4)).
- Python source context could select a nested or earlier function. Long functions could let a repair edit code outside them.
- Python repairs that introduce undefined names no longer pass static checks.
- Events with NUL characters or out-of-range line numbers, and very long package names, versions or paths, caused server errors.
- Scans hid that findings were cut off, and reported decorators, Flow types and exported TypeScript enums as errors.
- Full scans never removed old audits and scans. Deleting a project left its source archives on disk.
- Findings in folders that start with a dot were not matched to incidents.

### Security

- Login and registration are limited to 20 attempts per minute for each IP address, and unknown emails also trigger password verification.

## [0.1.0](https://github.com/nayanchellani/automated-bug-remediation/releases/tag/v0.1.0)

### Added

- Capture Python, Node.js and browser errors. Group related events and match them to uploaded source snapshots by release.
- Inspect pinned dependencies against OSV advisories and review JavaScript and TypeScript findings in the dashboard.
- Retrieve project documentation for incident context and request a proposed patch from a configured AI provider. Verification is static. Developers review and test patches before applying them.
- Integrate Python exception capture with ASGI, Flask and Django applications.
- Add an MIT license, contributor and security guidance, a code of conduct and GitHub issue and pull request templates.

### Changed

- Replace manual document indexing with opt-in background indexing on upload. Reuse unchanged embeddings and keep search and incident context specific to each snapshot. Existing installations need migration `014_snapshot_index` and project-level opt-in.
- Separate project key permissions and strengthen checks on incoming requests, source uploads and proposed repairs.

### Security

- Switch snapshot uploads to a ZIP writer that avoids the vulnerable glob matching dependency. Update affected dependencies in the dashboard and Express demo.

See [known issues](progress.md#open-issues) for current limitations.
