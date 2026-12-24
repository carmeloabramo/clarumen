# Security policy

## Reporting a vulnerability

Please **don't open a public issue** for a security problem. Report it
privately through GitHub instead: on this repository, go to the **Security**
tab and choose **Report a vulnerability**.

Include what you found, how to reproduce it, and what an attacker could do
with it. You should get a reply within a week. Clarumen is maintained by one
person in their spare time, so a fix may take longer; you'll be kept up to
date and credited in the release notes unless you'd rather not be.

## Supported versions

Only the latest release and `main` get security fixes.

## Scope

Clarumen is self-hosted software. In scope: the backend API, the web app, the
MCP server and its OAuth flow, and the Docker and TrueNAS setup in this repo.
Out of scope: how a particular install is configured (for example, exposing
the app to the internet without TLS), and third-party services such as the
LLM provider.

## For people running Clarumen

- Generate every secret fresh (`SESSION_SECRET`, `DATA_ENCRYPTION_KEY`, the
  database password). Never reuse the examples.
- Keep the app on your LAN or behind a VPN. If you expose the MCP connector,
  expose only its paths, as described in
  [`docs/32-self-hosting.md`](docs/32-self-hosting.md).
- Pull new images regularly; fixes ship as new image tags.
