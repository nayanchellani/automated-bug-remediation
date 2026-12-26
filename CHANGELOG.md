# Changelog

This log summarizes user-visible changes. See [commit history](https://github.com/nayanchellani/automated-bug-remediation/commits/main/) for individual changes.

## Unreleased

### Added

- Capture Python, Node.js and browser errors. Group related events and match them to uploaded source snapshots by release.
- Inspect pinned dependencies against OSV advisories and review JavaScript and TypeScript findings in the dashboard.
- Retrieve project documentation for incident context and request a proposed patch from a configured AI provider. Verification is static. Developers review and test patches before applying them.
- Integrate Python exception capture with ASGI, Flask and Django applications.
- Add an MIT license, contributor and security guidance, a code of conduct and GitHub issue and pull request templates.

### Changed

- Separate project key permissions and strengthen checks on incoming requests, source uploads and proposed repairs.

See [known issues](progress.md#open-issues) for current limitations.
