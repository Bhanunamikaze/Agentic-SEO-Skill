# Release and Packaging

## Current Release

Current release: `v3.0.1`

https://github.com/Bhanunamikaze/Agentic-SEO-Skill/releases/tag/v3.0.1

Published assets:

- `Agentic-SEO-Skill-v3.0.1.zip`
- `Agentic-SEO-Skill-v3.0.1.tar.gz`

## Tag-Based Packaging

The package workflow runs for tags matching:

```text
v*
```

The latest existing release exposes archive SHA-256 digests in GitHub asset metadata. New releases also publish a `SHA256SUMS` file. The workflow validates the exact tagged commit on main, runs tests before packaging immutable tracked blobs, inspects and compares both archives, then passes only verified artifacts to a separate publisher with write permission. Protect release tags in repository settings.

Only tag a reviewed, CI-passing commit already on main:

```bash
git switch main
git pull --ff-only
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

## Runtime Allowlist

Release packages include only:

- `SKILL.md`
- `scripts/`
- `resources/`

This keeps installed skills small and avoids shipping repository-only files.

## Excluded From Release Assets

These are intentionally not part of the installed skill bundle:

- `tests/`
- `.github/`
- README and governance files
- `pyproject.toml`
- local `tmp/` outputs
- generated audit reports
- caches and bytecode

## CI Checks

The CI workflow validates:

- Offline regression suite, Windows installer smoke test, and package dry run
- Python script compilation
- Skill inventory drift
- Reference freshness markers

Reference freshness warnings are acceptable for stale but still valid references. Missing, invalid, or future-dated markers fail CI.

