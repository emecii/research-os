# Security reports

[Report a vulnerability privately on GitHub](https://github.com/emecii/research-os/security/advisories/new). Please do not open a public issue or pull request with sensitive details.

Include the affected commit or build, platform, deployment mode, expected access boundary and observed impact. A minimal reproduction using synthetic data is ideal. Redact credentials, guest links, provider logs, notebook contents and personal identifiers. Test only in an environment you control.

Examples include cross-lab access, a revoked link that still works, private text entering a handoff, or an agent gaining execution privileges without approval.

If a credential or review link was exposed, revoke it promptly through the issuing service or the [lab access controls](docs/access.md). For a guest snapshot, use **Dashboard → Revoke link**. Removing a post does not recall downloaded copies.

## Release scope

Research OS is a pilot. Include whether you used current `main`, a specific Mac preview or a self-hosted server. There is no guaranteed response time or backport schedule. Keep local demo servers on loopback. Review [deployment boundaries](docs/deployment.md) before connecting a shared lab.
