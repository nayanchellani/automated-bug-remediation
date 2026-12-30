# Changelog

This log summarizes user-visible changes. See [commit history](https://github.com/nayanchellani/automated-bug-remediation/commits/main/) for individual changes.

## Unreleased

### Fixed

- The dashboard no longer shows "Copied" when copying an API key, generated patch or diff fails. It shows an error with the text selected for manual copying, and ignores new copy clicks until the current copy finishes. Copying in dialogs also works over plain HTTP ([#4](https://github.com/nayanchellani/automated-bug-remediation/issues/4)).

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
