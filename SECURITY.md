# Security policy

Triage Engine targets local development. The current main branch is the focus for fixes. There are no designated long-term support releases or guaranteed backports.

## Report privately

Email the maintainer using the email link on [Nayan Chellani’s GitHub profile](https://github.com/nayanchellani). Use the subject **Triage Engine security report**. Keep vulnerability details out of public issues, pull requests and discussions.

Include the affected component, commit or SDK version, environment, impact and minimal steps to reproduce in an isolated project you control. Use synthetic events and redacted configuration. If sensitive evidence is essential, arrange a secure transfer first.

Never include live API keys, session tokens, database URLs, source ZIPs, unredacted logs or customer data. If a credential has already been exposed, revoke or rotate it immediately with its issuer.

## Handling reports

The maintainer can request clarification, reproduce the issue and coordinate disclosure with the reporter. Please agree on disclosure timing privately. This project has no guaranteed response time.

## Deployment precautions

- Keep development services and databases private. Scope project keys to the permissions each integration needs.
- Inspect files before snapshot upload. Filename filtering cannot detect every embedded secret.
- Review provider settings before sending code or documents for analysis. Treat incoming browser telemetry as untrusted.
- Inspect suggested repairs and run regression tests before applying them.

See [documented limitations](README.md#limits-and-test-evidence) for deployment and test constraints.
