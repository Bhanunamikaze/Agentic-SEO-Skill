# Installation

This page mirrors the README installation detail, but keeps it organized by target and workflow.

Example existing release package: `v3.0.1`

Release page:

https://github.com/Bhanunamikaze/Agentic-SEO-Skill/releases/tag/v3.0.1

## IDE Targets

The installer writes the skill in each IDE's native format.

| Target | Install location | Native format |
|---|---|---|
| `claude` | `~/.claude/skills/seo` | Skill directory |
| `codex` | `~/.codex/skills/seo` | Skill directory |
| `antigravity` | `<project>/.agent/skills/seo` | Skill directory |
| `cowork` | `<project>/.claude/skills/seo` | Project-scoped skill |
| `cursor` | `<project>/.cursor/rules/seo.mdc` plus `.cursor/skills/seo/` | Cursor MDC rule |
| `windsurf` | `<project>/.windsurf/rules/seo.md` plus `.windsurf/skills/seo/` | Windsurf rule |
| `continue` | `<project>/.continue/prompts/seo.prompt` plus `.continue/skills/seo/` | Continue prompt |
| `copilot` | `<project>/.github/copilot-instructions.md` plus `.github/skills/seo/` | Copilot repo instructions |
| `cline` | `<project>/.clinerules` plus `.cline/skills/seo/` | Cline project rules |
| `global` | Claude plus Codex | User-wide install |
| `project` | Antigravity, Cowork, Cursor, Windsurf, Continue, Copilot, Cline | Project-local install |
| `all` | Global plus project targets | Every supported target |

## Quick Install From Release

Download the standalone installer from a reviewed commit and inspect it before execution. Online installs use the latest packaged release unless an exact release tag is specified. No mutable source archive or branch fallback is used.

### Linux and macOS

```bash
REF=REVIEWED_COMMIT   # Replace with the full reviewed Git commit SHA.
curl --fail --location --remote-name "https://raw.githubusercontent.com/Bhanunamikaze/Agentic-SEO-Skill/${REF}/install.sh"
less install.sh
bash install.sh --online --ref v3.0.1 --target codex
```

Other targets: `claude`, `global`, `project`, `all`. With no `--target`, online mode installs to every supported target. It implies `--force`; select a target if you do not intend to replace existing skills everywhere.

### Windows PowerShell

```powershell
$ref = 'REVIEWED_COMMIT'
Invoke-WebRequest "https://raw.githubusercontent.com/Bhanunamikaze/Agentic-SEO-Skill/$ref/install.ps1" -OutFile install.ps1
notepad install.ps1
powershell -File .\install.ps1 --online --ref v3.0.1 --target codex
```

Each packaged release is verified before any skill target is touched. New releases publish SHA256SUMS; existing releases may instead carry a GitHub release asset SHA-256 digest. Both sources must agree when both exist. If neither provides a checksum, use an independently verified `--sha256 <digest>` or a reviewed local checkout, not an unverified automatic fallback. Archive entries are bounded, inspected and extracted only into a new directory, with links and unsafe paths rejected.

## Install From Source

Use source installs when developing the skill or testing unreleased changes.

```bash
git clone https://github.com/Bhanunamikaze/Agentic-SEO-Skill.git
cd Agentic-SEO-Skill
```

Claude:

```bash
bash install.sh --target claude
```

Codex:

```bash
bash install.sh --target codex
```

Project-scoped Cowork:

```bash
bash install.sh --target cowork --project-dir /path/to/your/project
```

Cursor:

```bash
bash install.sh --target cursor --project-dir /path/to/your/project
```

Windsurf:

```bash
bash install.sh --target windsurf --project-dir /path/to/your/project
```

Continue:

```bash
bash install.sh --target continue --project-dir /path/to/your/project
```

Copilot:

```bash
bash install.sh --target copilot --project-dir /path/to/your/project
```

Cline:

```bash
bash install.sh --target cline --project-dir /path/to/your/project
```

Antigravity:

```bash
bash install.sh --target antigravity --project-dir /path/to/your/project
```

All project-local IDEs:

```bash
bash install.sh --target project --project-dir /path/to/your/project
```

Every target:

```bash
bash install.sh --target all --project-dir /path/to/your/project
```

## Pinned Remote Source

Explicit remote source installation requires an HTTPS repository URL and reviewed full Git commit SHA. Alternatively clone manually, inspect, and use `--repo-path`. Running a standalone installer without `--online` or a source checkout now fails closed rather than cloning a mutable branch.

```bash
bash install.sh --source remote --ref REVIEWED_COMMIT --target codex
```

## Installer Flags

| Flag | Default | Purpose |
|---|---|---|
| `--target <name>` | `claude` | Pick one target. With `--online` and no target, defaults to `all`. |
| `--project-dir <path>` | current directory | Destination project for project-local targets. |
| `--skill-name <name>` | `seo` | Override the installed skill folder name for skill-directory targets. |
| `--online` | off | Fetch and SHA-256-verify the packaged GitHub release. |
| `--ref <release-tag\|commit-sha>` | latest release for online | Exact release tag for online mode; full 40-character Git SHA for explicit remote source. |
| `--sha256 <digest>` | — | Optional independently verified SHA-256 for the online archive. |
| `--repo-url <url>` | upstream repo | Override the remote source repository. |
| `--source <auto|local|remote>` | `auto` | Force source resolution mode. |
| `--repo-path <path>` | empty | Use a specific local checkout as the install source. |
| `--install-deps` | off | Install Python dependencies used by common scripts. |
| `--install-playwright` | off | Install Playwright and Chromium for screenshots and rendered checks. |
| `--force` | off | Overwrite an existing installed skill. Online mode implies force for extracted payloads. |
| `-h`, `--help` | off | Show installer usage. |

## Optional Dependencies

Core scripts use Python plus common parsing and network libraries.

From a source checkout:

```bash
python3 -m pip install -r requirements.txt
```

Minimal manual install:

```bash
python3 -m pip install requests beautifulsoup4 lxml
```

Visual analysis requires Playwright:

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
```

The installer can do this automatically:

```bash
bash install.sh --target codex --install-deps --install-playwright
```

## Verify Installation

Ask your IDE or agent one of these:

```text
Run an SEO audit on https://example.com.
```

```text
Check schema markup on my homepage and generate corrected JSON-LD.
```

```text
Analyze Core Web Vitals for https://example.com and prioritize fixes.
```

```text
Run GitHub SEO analysis for owner/repo and produce GITHUB-SEO-REPORT.md and GITHUB-ACTION-PLAN.md.
```

For Codex, you can explicitly invoke:

```text
$seo audit https://example.com
```

## What Gets Installed

Installed skill bundles need only:

- `SKILL.md`
- `scripts/`
- `resources/`

Repository-only files are not required inside the skill runtime:

- `tests/`
- `.github/`
- `wiki/`
- governance docs
- generated reports
- local `tmp/` output

Release packaging uses this runtime allowlist so installed skills stay small and predictable.

## Common Issues

### Existing Skill Directory

If the target already exists, rerun with:

```bash
bash install.sh --target codex --force
```

### Browser Checks Fail

Install Playwright and Chromium:

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
```

### GitHub or PageSpeed API Limits

API failures do not mean the installation failed. They should be reported as environment limitations during audits.

### Windows Execution Policy

If PowerShell blocks local scripts, run PowerShell as a user with script execution allowed, or use:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 --online --target codex
```

