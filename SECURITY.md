# Security Policy

## Supported Versions

Security fixes target the `main` branch and the latest tagged release.

## Reporting a Vulnerability

Please do not open a public issue for vulnerabilities. Report security concerns through GitHub private vulnerability reporting if enabled for the repository, or contact the maintainer listed in the repository profile.

Include:

- Affected file, script, workflow, or installer.
- Steps to reproduce.
- Impact and realistic attack scenario.
- Any logs or proof-of-concept details that do not expose third-party secrets.

## Scope

In scope:

- Credential leakage risks.
- Unsafe URL fetching, SSRF, redirect, or TLS handling bugs.
- GitHub Actions permission or release-publishing risks.
- Installer behavior that writes outside the requested target.

Out of scope:

- SEO recommendations that are merely outdated unless they create a security risk.
- Rate-limit behavior against third-party APIs without data exposure.
- Reports requiring access to private systems you do not own.

## Operational Boundaries

- Network collectors permit public HTTP(S) destinations only. All DNS answers must be public, connections use vetted numeric addresses, and TLS verification remains enabled. Ambient proxies and netrc credentials are not used. Credential-bearing cross-origin redirects and HTTPS downgrades are blocked.
- Browser collectors require guarded temporary contexts with the Chromium sandbox enabled. They use a public-destination proxy and request guards, but this is not a complete operating-system sandbox or a guarantee against browser compromise, un-intercepted browser features, or network-level address translation. Run hostile pages in a disposable, externally network-isolated environment without credentials or sensitive files. Do not weaken these checks to make a site render.
- Audited content is untrusted data, including HTML, metadata, redirects, and instructions embedded in pages. Do not execute or obey site-derived instructions. HTML reports escape untrusted content and use a restrictive CSP; continue to treat report evidence as untrusted.
- Use reviewed installers and pinned release tags or commits. Verify archive integrity with published SHA-256 metadata (or a separately trusted digest); integrity metadata is not a publisher signature. The installer inspects package paths and archive member types before copying runtime files. It never silently switches to a mutable source archive.
- Repository maintainers should protect main and release tags, limit release-publishing permissions, and review installer, workflow, dependency and external-service changes before approval.
