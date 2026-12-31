#!/usr/bin/env bash

set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/Bhanunamikaze/Agentic-SEO-Skill.git}"
GITHUB_REPO="${GITHUB_REPO:-Bhanunamikaze/Agentic-SEO-Skill}"
GITHUB_REF="${GITHUB_REF:-}"
EXPECTED_SHA256=""
SKILL_NAME="seo"
TARGET="claude"
TARGET_EXPLICIT=0
PROJECT_DIR="$(pwd)"
PROJECT_DIR_EXPLICIT=0
FORCE=0
INSTALL_DEPS=0
INSTALL_PLAYWRIGHT=0
ONLINE_MODE=0
SOURCE_MODE="auto"
REPO_PATH=""
TEMP_DIR=""

# Payload paths copied into each install destination.
# docs/ and tests/ are intentionally excluded — docs/ only holds README
# screenshots, and tests/ is for repository CI rather than installed skills.
REQUIRED_PATHS=(
    "SKILL.md"
    "scripts"
    "resources"
)

usage() {
    cat <<'EOF'
Agentic SEO Skill Installer

Installs the SEO analysis skill for AI coding assistants and agent IDEs.

Each IDE target installs the skill in that IDE's native format:
  claude / codex / antigravity  ->  skills/ directory  (native skill support)
  cowork                        ->  <project>/<skill>.plugin  (Cowork plugin file; import via Cowork UI)
  cursor                        ->  .cursor/rules/seo.mdc  (Cursor MDC rule)
  windsurf                      ->  .windsurf/rules/seo.md (Windsurf rule)
  copilot                       ->  .github/copilot-instructions.md
  cline                         ->  .clinerules       (Cline project instructions)
  continue                      ->  .continue/prompts/seo.prompt (slash command)

Usage:
  bash install.sh [options]

Options:
  --target <target>
      Install target (default: claude). Valid targets:
        claude       -> ~/.claude/skills/seo
        codex        -> ~/.codex/skills/seo
        antigravity  -> <project>/.agent/skills/seo
        cowork       -> <project>/seo.plugin  (Cowork plugin file; import via Cowork UI)
        cursor       -> <project>/.cursor/rules/seo.mdc
        windsurf     -> <project>/.windsurf/rules/seo.md
        continue     -> <project>/.continue/prompts/seo.prompt
        copilot      -> <project>/.github/copilot-instructions.md
        cline        -> <project>/.clinerules
        global       -> claude + codex (user-wide)
        project      -> antigravity + cowork + cursor + windsurf + continue + copilot + cline
        all          -> global + project (every target)

  --project-dir <path>         Project directory for project-local installs (default: cwd)
  --skill-name <name>          Installed folder name for skills-dir targets (default: seo)
  --repo-url <url>             Git URL for remote source installs
  --source <auto|local|remote> Source mode (default: auto)
  --repo-path <path>           Use a specific local checkout as the install source
  --online                     Fetch latest release archive from GitHub instead of cloning.
                               When no --target is supplied, defaults to --target all.
  --ref <release-tag|commit>   Exact release tag for --online; full Git SHA for --source remote.
  --sha256 <hex>              Independently obtained SHA-256 for the chosen online package.
  --install-deps               Install Python dependencies (requests, beautifulsoup4)
  --install-playwright         Also install Playwright + Chromium
  --force                      Overwrite an existing installed skill
  -h, --help                   Show this help

Examples:
  bash install.sh --target claude
  bash install.sh --target global
  bash install.sh --target project --project-dir /path/to/your/project
  bash install.sh --target cursor  --project-dir /path/to/your/project
  bash install.sh --target all     --project-dir /path/to/your/project
  bash install.sh --online
  bash install.sh --online --ref v3.0.1

Safer remote install:
  Download the installer from a reviewed commit, inspect it, then run:
  bash install.sh --online --target claude
EOF
}

cleanup() {
    if [[ -n "${TEMP_DIR}" && -d "${TEMP_DIR}" ]]; then
        rm -rf "${TEMP_DIR}"
    fi
}

trap cleanup EXIT

require_cmd() {
    local cmd="$1"
    if ! command -v "${cmd}" >/dev/null 2>&1; then
        echo "Error: required command not found: ${cmd}" >&2
        exit 1
    fi
}

resolve_dir() {
    local dir="$1"
    if [[ ! -d "${dir}" ]]; then
        echo "Error: directory not found: ${dir}" >&2
        exit 1
    fi
    (cd "${dir}" && pwd)
}

# ── Skills-directory copy (Claude / Codex / Antigravity / Cowork) ────────────

copy_skill() {
    local src="$1"
    local dest="$2"
    local label="$3"

    if [[ -e "${dest}" && "${FORCE}" -ne 1 ]]; then
        echo "  Warning: ${label} target already exists: ${dest}" >&2
        echo "  Use --force to overwrite." >&2
        return 1
    fi

    local required_path
    for required_path in "${REQUIRED_PATHS[@]}"; do
        if [[ ! -e "${src}/${required_path}" ]]; then
            echo "  Error: required skill path not found: ${src}/${required_path}" >&2
            return 1
        fi
    done

    mkdir -p "$(dirname "${dest}")"
    if [[ -e "${dest}" ]]; then
        rm -rf "${dest}"
    fi
    mkdir -p "${dest}"

    if command -v rsync >/dev/null 2>&1; then
        local p
        for p in "${REQUIRED_PATHS[@]}"; do
            rsync -a \
                --exclude ".git/" \
                --exclude ".github/" \
                --exclude "__pycache__/" \
                --exclude "*.pyc" \
                --exclude "seo-report-*.html" \
                --exclude "plan.md" \
                --exclude "tests/" \
                --exclude "tmp/" \
                "${src}/${p}" "${dest}/"
        done
    else
        (
            cd "${src}"
            tar \
                --exclude=".git" \
                --exclude=".git/*" \
                --exclude=".github" \
                --exclude=".github/*" \
                --exclude="__pycache__" \
                --exclude="*/__pycache__" \
                --exclude="*.pyc" \
                --exclude="seo-report-*.html" \
                --exclude="plan.md" \
                --exclude="tests" \
                --exclude="tests/*" \
                --exclude="tmp" \
                --exclude="tmp/*" \
                -cf - \
                "${REQUIRED_PATHS[@]}"
        ) | (
            cd "${dest}"
            tar -xf -
        )
    fi

    find "${dest}" -type d -name "__pycache__" -prune -exec rm -rf {} + 2>/dev/null || true
    find "${dest}" -type f -name "*.pyc" -delete 2>/dev/null || true
    find "${dest}" -type f -name "seo-report-*.html" -delete 2>/dev/null || true

    echo "  Installed for ${label}: ${dest}"
}

# ── Root resolution helpers ───────────────────────────────────────────────────

global_root_for_tool() {
    local tool="$1"
    case "${tool}" in
        claude)      printf '%s\n' "${CLAUDE_HOME:-${HOME}/.claude}" ;;
        codex)       printf '%s\n' "${CODEX_HOME:-${HOME}/.codex}" ;;
        antigravity) printf '%s\n' "${HOME}/.gemini/antigravity" ;;
        *)           return 1 ;;
    esac
}

workspace_root_for_tool() {
    local tool="$1"
    case "${tool}" in
        antigravity)
            if [[ "${TARGET}" == "antigravity" || "${PROJECT_DIR_EXPLICIT}" -eq 1 || -d "${PROJECT_DIR}/.agent" ]]; then
                printf '%s\n' "${PROJECT_DIR}/.agent"
                return 0
            fi
            ;;
        claude)
            if [[ "${PROJECT_DIR_EXPLICIT}" -eq 1 && -d "${PROJECT_DIR}/.claude" ]]; then
                printf '%s\n' "${PROJECT_DIR}/.claude"
                return 0
            fi
            ;;
        codex)
            if [[ "${PROJECT_DIR_EXPLICIT}" -eq 1 && -d "${PROJECT_DIR}/.codex" ]]; then
                printf '%s\n' "${PROJECT_DIR}/.codex"
                return 0
            fi
            ;;
    esac
    return 1
}

install_tool_auto() {
    local tool="$1"
    local install_root="" label=""
    if install_root="$(workspace_root_for_tool "${tool}")"; then
        label="${tool}-local"
    else
        install_root="$(global_root_for_tool "${tool}")"
        label="${tool}-global"
    fi
    copy_skill "${SRC_DIR}" "${install_root}/skills/${SKILL_NAME}" "${label}"
}

install_tool_global() {
    local tool="$1"
    local global_root
    global_root="$(global_root_for_tool "${tool}")"
    copy_skill "${SRC_DIR}" "${global_root}/skills/${SKILL_NAME}" "${tool}-global"
}

# ── IDE-native format installers ─────────────────────────────────────────────

# Shared invocation summary written into IDE-specific rule / prompt files.
_skill_invocation_text() {
    cat <<'SKILL_CONTENT'
# Agentic SEO Skill

You have access to the Agentic SEO analysis skill (16 sub-skills, 10 specialist agents, 89 scripts).

## When to activate

Activate whenever the user asks to:
- Perform an SEO analysis / audit on a URL, blog post, or GitHub repository
- Review technical SEO (crawlability, indexability, Core Web Vitals, security headers)
- Evaluate content quality, E-E-A-T, or AI-content signals
- Validate / generate Schema.org JSON-LD
- Analyse sitemaps, hreflang, image SEO, internal/external link profiles
- Optimise for Generative Engine Optimisation (GEO) or Answer Engine Optimisation (AEO)
- Audit a GitHub repository's metadata, README, community profile, or search ranking
- Generate a prioritised SEO action plan

## Invocation

| Command | Sub-Skill | Description |
|---------|-----------|-------------|
| `seo audit <url>`       | Full audit          | Evidence-backed site/page audit            |
| `seo page <url>`        | Page deep-dive      | Single-page SEO analysis                   |
| `seo article <url>`     | Article SEO         | Content optimisation for a blog post       |
| `seo technical <url>`   | Technical SEO       | Crawl, index, CWV, AI crawler checks       |
| `seo content <url>`     | Content / E-E-A-T   | Quality, expertise, trust scoring          |
| `seo schema <url>`      | Schema.org          | JSON-LD detection, validation, generation  |
| `seo sitemap <url>`     | Sitemaps            | XML sitemap validation and quality gates   |
| `seo images <url>`      | Images              | Alt text, formats, lazy loading, CLS       |
| `seo geo <url>`         | GEO                 | AI Overviews / ChatGPT / Perplexity        |
| `seo aeo <url>`         | AEO                 | Featured snippets, PAA, Knowledge Panel    |
| `seo links <url>`       | Link profile        | Internal/backlink + anchor analysis        |
| `seo hreflang <url>`    | International       | hreflang validation                        |
| `seo github <repo>`     | GitHub SEO          | Repo metadata, README, community, traffic  |
| `seo plan <topic>`      | Strategic plan      | Topical clusters, industry templates       |

## Workflow

Apply the rubric in `resources/references/llm-audit-rubric.md`:
1. Collect page evidence (`read_url_content` first; bundled scripts as needed).
2. Reason from explicit proof — every finding cites evidence.
3. Label confidence: Confirmed / Likely / Hypothesis.
4. Prioritise by impact and effort.
5. Produce a structured action plan (`FULL-AUDIT-REPORT.md` + `ACTION-PLAN.md`).

Read **SKILL.md** for the full multi-phase workflow.
SKILL_CONTENT
}

# Cursor — .cursor/rules/seo.mdc  (MDC frontmatter format)
install_cursor() {
    local rules_dir="${PROJECT_DIR}/.cursor/rules"
    local mdc_file="${rules_dir}/seo.mdc"

    if [[ -f "${mdc_file}" && "${FORCE}" -ne 1 ]]; then
        echo "  Warning: Cursor rule already exists: ${mdc_file} (use --force to overwrite)"
        return 0
    fi

    mkdir -p "${rules_dir}"

    {
        cat <<'MDC_HEADER'
---
description: "Agentic SEO skill. Activate when the user asks to perform SEO analysis, audit a URL/repo, review technical SEO, schema, Core Web Vitals, E-E-A-T, GEO, AEO, or hreflang."
globs: []
alwaysApply: false
---
MDC_HEADER
        _skill_invocation_text
    } > "${mdc_file}"

    echo "  Installed Cursor rule: ${mdc_file}"

    copy_skill "${SRC_DIR}" "${PROJECT_DIR}/.cursor/skills/${SKILL_NAME}" "Cursor (.cursor/skills/)" || true
}

# Windsurf — .windsurf/rules/seo.md
install_windsurf() {
    local rules_dir="${PROJECT_DIR}/.windsurf/rules"
    local rule_file="${rules_dir}/seo.md"

    if [[ -f "${rule_file}" && "${FORCE}" -ne 1 ]]; then
        echo "  Warning: Windsurf rule already exists: ${rule_file} (use --force to overwrite)"
        return 0
    fi

    mkdir -p "${rules_dir}"
    _skill_invocation_text > "${rule_file}"

    echo "  Installed Windsurf rule: ${rule_file}"

    copy_skill "${SRC_DIR}" "${PROJECT_DIR}/.windsurf/skills/${SKILL_NAME}" "Windsurf (.windsurf/skills/)" || true
}

# Continue.dev — .continue/prompts/seo.prompt  (slash command format)
install_continue() {
    local prompts_dir="${PROJECT_DIR}/.continue/prompts"
    local prompt_file="${prompts_dir}/seo.prompt"

    if [[ -f "${prompt_file}" && "${FORCE}" -ne 1 ]]; then
        echo "  Warning: Continue prompt already exists: ${prompt_file} (use --force to overwrite)"
        return 0
    fi

    mkdir -p "${prompts_dir}"

    cat > "${prompt_file}" <<'PROMPT_FILE'
name: seo
description: Run Agentic SEO analysis on the supplied URL, blog post, or GitHub repository
---
You have the Agentic SEO skill loaded.

{{{ input }}}

Use the full SEO workflow:
1. Identify the audit target (URL, page, article, or GitHub repo) from the user's request.
2. Collect evidence first (`read_url_content`, then bundled scripts as needed).
3. Run the appropriate sub-skill (audit / page / article / technical / content / schema /
   sitemap / images / geo / aeo / links / hreflang / github / plan).
4. Apply the llm-audit-rubric: evidence -> impact -> fix, with confidence labels.
5. Produce FULL-AUDIT-REPORT.md and ACTION-PLAN.md with prioritised fixes.

Read SKILL.md for the complete multi-phase workflow.
PROMPT_FILE

    echo "  Installed Continue.dev prompt: ${prompt_file}"

    copy_skill "${SRC_DIR}" "${PROJECT_DIR}/.continue/skills/${SKILL_NAME}" "Continue.dev (.continue/skills/)" || true
}

# GitHub Copilot — .github/copilot-instructions.md
install_copilot() {
    local github_dir="${PROJECT_DIR}/.github"
    local instructions_file="${github_dir}/copilot-instructions.md"
    mkdir -p "${github_dir}"

    local skill_block
    skill_block="$(
        printf '%s\n\n' '---'
        _skill_invocation_text
    )"

    if [[ -f "${instructions_file}" ]]; then
        if grep -q "Agentic SEO Skill" "${instructions_file}" 2>/dev/null; then
            echo "  GitHub Copilot instructions already contain Agentic SEO Skill (skipping)"
        else
            printf '\n%s\n' "${skill_block}" >> "${instructions_file}"
            echo "  Updated GitHub Copilot instructions: ${instructions_file}"
        fi
    else
        printf '%s\n' "${skill_block}" > "${instructions_file}"
        echo "  Created GitHub Copilot instructions: ${instructions_file}"
    fi

    copy_skill "${SRC_DIR}" "${github_dir}/skills/${SKILL_NAME}" "GitHub Copilot (.github/skills/)" || true
}

# Claude Cowork — packages the skill as a .plugin file (zip) for import via Cowork UI
# Structure: .claude-plugin/plugin.json  +  skills/<name>/  (no flat .claude/skills/ copy)
install_cowork() {
    local plugin_file="${PROJECT_DIR}/${SKILL_NAME}.plugin"

    if [[ -f "${plugin_file}" && "${FORCE}" -ne 1 ]]; then
        echo "  Warning: Cowork plugin already exists: ${plugin_file}" >&2
        echo "  Use --force to overwrite." >&2
        return 1
    fi

    mkdir -p "${PROJECT_DIR}"

    local build_dir
    build_dir="$(mktemp -d)"

    # Build required plugin directory layout
    mkdir -p "${build_dir}/.claude-plugin"
    mkdir -p "${build_dir}/skills/${SKILL_NAME}"

    # Manifest — .claude-plugin/plugin.json (NOT plugin.json at root)
    cat > "${build_dir}/.claude-plugin/plugin.json" <<EOF
{
  "name": "${SKILL_NAME}",
  "version": "1.0.0",
  "description": "LLM-first SEO audits for websites, blog posts, and GitHub repos"
}
EOF

    # Populate skill files into the plugin's skills/ directory
    if ! copy_skill "${SRC_DIR}" "${build_dir}/skills/${SKILL_NAME}" "Cowork plugin build"; then
        rm -rf "${build_dir}"
        return 1
    fi

    # Package as .plugin (zip archive)
    if command -v zip >/dev/null 2>&1; then
        (cd "${build_dir}" && zip -rq "${plugin_file}" . \
            --exclude "*.DS_Store" \
            --exclude "__pycache__/*" \
            --exclude "*.pyc")
    else
        python3 - "${build_dir}" "${plugin_file}" <<'PYEOF'
import zipfile, os, sys
build_dir, plugin_file = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(plugin_file, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(build_dir):
        dirs[:] = [d for d in dirs if d != '__pycache__']
        for fname in files:
            if fname.endswith('.pyc'):
                continue
            abs_path = os.path.join(root, fname)
            zf.write(abs_path, os.path.relpath(abs_path, build_dir))
PYEOF
    fi

    rm -rf "${build_dir}"
    echo "  Created Cowork plugin: ${plugin_file}"
    echo ""
    echo "  To install in Cowork:"
    echo "    1. Open claude.ai → Cowork"
    echo "    2. Go to Customize → Plugins → Install from file"
    echo "    3. Select: ${plugin_file}"
}

# Cline — .clinerules  (project-level instruction file)
install_cline() {
    local rules_file="${PROJECT_DIR}/.clinerules"
    local marker="<!-- agentic-seo-skill -->"

    if [[ -f "${rules_file}" ]] && grep -q "agentic-seo-skill" "${rules_file}" 2>/dev/null; then
        if [[ "${FORCE}" -ne 1 ]]; then
            echo "  Warning: .clinerules already contains Agentic SEO entry (use --force to overwrite)"
            return 0
        fi
        python3 - "${rules_file}" <<'CLINE_CLEAN'
import re
import sys
from pathlib import Path
path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
text = re.sub(r'<!-- agentic-seo-skill -->.*?<!-- /agentic-seo-skill -->\n?', '', text, flags=re.DOTALL)
path.write_text(text, encoding="utf-8")
CLINE_CLEAN
    fi

    {
        printf '\n%s\n' "${marker}"
        _skill_invocation_text
        printf '<!-- /agentic-seo-skill -->\n'
    } >> "${rules_file}"

    echo "  Updated .clinerules: ${rules_file}"

    copy_skill "${SRC_DIR}" "${PROJECT_DIR}/.cline/skills/${SKILL_NAME}" "Cline (.cline/skills/)" || true
}

# ── Argument parsing ──────────────────────────────────────────────────────────

while [[ $# -gt 0 ]]; do
    case "$1" in
        --target)              TARGET="${2:-}"; TARGET_EXPLICIT=1; shift 2 ;;
        --project-dir)         PROJECT_DIR="${2:-}"; PROJECT_DIR_EXPLICIT=1; shift 2 ;;
        --skill-name)          SKILL_NAME="${2:-}"; shift 2 ;;
        --repo-url)            REPO_URL="${2:-}"; shift 2 ;;
        --source)              SOURCE_MODE="${2:-}"; shift 2 ;;
        --repo-path)           REPO_PATH="${2:-}"; shift 2 ;;
        --ref)                 GITHUB_REF="${2:-}"; [[ -n "${GITHUB_REF}" ]] || { echo "Missing --ref value" >&2; exit 1; }; shift 2 ;;
        --sha256)              EXPECTED_SHA256="${2:-}"; [[ -n "${EXPECTED_SHA256}" ]] || { echo "Missing --sha256 value" >&2; exit 1; }; shift 2 ;;
        --install-deps)        INSTALL_DEPS=1; shift ;;
        --install-playwright)  INSTALL_PLAYWRIGHT=1; INSTALL_DEPS=1; shift ;;
        --online)              ONLINE_MODE=1; FORCE=1; shift ;;
        --force)               FORCE=1; shift ;;
        -h|--help)             usage; exit 0 ;;
        *)                     echo "Unknown option: $1" >&2; usage; exit 1 ;;
    esac
done

VALID_TARGETS="claude codex antigravity cowork cursor windsurf continue copilot cline global project all"
if ! echo "${VALID_TARGETS}" | grep -qw "${TARGET}"; then
    echo "Error: invalid --target: ${TARGET}" >&2
    echo "Valid targets: ${VALID_TARGETS}" >&2
    exit 1
fi

if [[ "${SOURCE_MODE}" != "auto" && "${SOURCE_MODE}" != "local" && "${SOURCE_MODE}" != "remote" ]]; then
    echo "Error: invalid --source: ${SOURCE_MODE}" >&2
    exit 1
fi

if [[ "${ONLINE_MODE}" -eq 1 && "${TARGET_EXPLICIT}" -ne 1 ]]; then
    TARGET="all"
fi

require_cmd bash
require_cmd python3

SCRIPT_PATH="${BASH_SOURCE[0]-$0}"
SCRIPT_DIR="$(cd "$(dirname "${SCRIPT_PATH}")" && pwd)"
SRC_DIR=""
SHOULD_CLONE=0

# This helper is embedded so a reviewed standalone installer needs no mutable
# secondary script download. Keep it byte-identical to release_tools/install_payload.py.
package_helper() {
    python3 -I - "$@" <<'SEO_PAYLOAD_HELPER'
"""Stdlib-only installer payload verifier. Embedded identically in both installers."""
import hashlib
import hmac
import io
import json
import os
import re
import shutil
import stat
import sys
import tarfile
import urllib.error
import urllib.parse
import urllib.request
import unicodedata
import zipfile
from pathlib import Path

MAX_PACKAGE = 64 * 1024 * 1024
MAX_EXPANDED = 128 * 1024 * 1024
MAX_FILE = 32 * 1024 * 1024
MAX_MEMBERS = 4000
DIGEST = re.compile(r"[0-9a-fA-F]{64}\Z")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
HOSTS = {"api.github.com", "github.com", "release-assets.githubusercontent.com",
         "objects.githubusercontent.com", "github-releases.githubusercontent.com"}
REQUIRED = ("SKILL.md", "scripts", "resources")
BAD_WINDOWS_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{i}" for prefix in ("COM", "LPT") for i in range(1, 10)
} | {"COM\u00b9", "COM\u00b2", "COM\u00b3", "LPT\u00b9", "LPT\u00b2", "LPT\u00b3"}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def valid_url(url):
    p = urllib.parse.urlsplit(url)
    if (p.scheme != "https" or p.hostname not in HOSTS or p.username is not None
            or p.password is not None or p.port not in (None, 443)):
        raise ValueError("Unexpected download origin")


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        valid_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    valid_url(url)
    opener = urllib.request.build_opener(SafeRedirect())
    request = urllib.request.Request(url, headers={"User-Agent": "Agentic-SEO-Skill-Installer"})
    with opener.open(request, timeout=30) as response:
        valid_url(response.geturl())
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Download exceeds size limit")
    return data


def asset_digest(asset):
    raw = asset.get("digest")
    if raw is None or raw == "":
        return ""
    if not isinstance(raw, str) or not raw.startswith("sha256:") or not DIGEST.fullmatch(raw[7:]):
        raise ValueError("Invalid release asset digest")
    return raw[7:].lower()


def verify_digest(data, expected):
    if not expected or not hmac.compare_digest(sha256(data), expected.lower()):
        raise ValueError("SHA-256 checksum mismatch")


def select_asset(release, name, repo, tag):
    matches = [a for a in release.get("assets", []) if isinstance(a, dict) and a.get("name") == name]
    if len(matches) > 1:
        raise ValueError("Duplicate release asset")
    if not matches:
        return None
    asset = matches[0]
    expected = f"https://github.com/{repo}/releases/download/{tag}/{name}"
    if asset.get("browser_download_url") != expected:
        raise ValueError("Release asset URL does not match the requested repository, tag and filename")
    return asset


def parse_manifest(data, name):
    matches = []
    for line in data.decode("ascii").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *]([A-Za-z0-9_.-]+)", line)
        if not match:
            raise ValueError("Malformed SHA256SUMS")
        if match[2] == name:
            matches.append(match[1].lower())
    if len(matches) != 1:
        raise ValueError("SHA256SUMS lacks exactly one entry for the selected package")
    return matches[0]


def download_release(repo, ref, kind, expected="", get=fetch):
    if not REPOSITORY.fullmatch(repo) or any(p in {".", ".."} for p in repo.split("/")):
        raise ValueError("Invalid GitHub repository")
    if ref and not TAG.fullmatch(ref):
        raise ValueError("--ref requires an exact release tag (not a branch or arbitrary URL)")
    if expected and not DIGEST.fullmatch(expected):
        raise ValueError("--sha256 requires 64 hexadecimal digits")
    if kind not in ("zip", "tar.gz"):
        raise ValueError("Invalid archive type")
    endpoint = ("releases/tags/" + urllib.parse.quote(ref, safe="")) if ref else "releases/latest"
    release = json.loads(get(f"https://api.github.com/repos/{repo}/{endpoint}", 2 * 1024 * 1024))
    tag = release.get("tag_name", "")
    if not isinstance(tag, str) or not TAG.fullmatch(tag) or (ref and ref != tag) or release.get("draft"):
        raise ValueError("Unexpected release identity")
    name = f"{repo.split('/')[1]}-{tag}.{kind}"
    asset = select_asset(release, name, repo, tag)
    if not asset:
        raise ValueError("No matching packaged release asset; use a reviewed local checkout instead")
    digest = asset_digest(asset)
    manifest_asset = select_asset(release, "SHA256SUMS", repo, tag)
    manifest_hash = ""
    if manifest_asset:
        manifest_data = get(manifest_asset["browser_download_url"], 65536)
        if asset_digest(manifest_asset):
            verify_digest(manifest_data, asset_digest(manifest_asset))
        manifest_hash = parse_manifest(manifest_data, name)
    values = [x.lower() for x in (digest, manifest_hash, expected) if x]
    if not values or len(set(values)) != 1:
        raise ValueError("No verified checksum or conflicting release checksums; use --sha256 with an independently verified digest or a reviewed local checkout")
    if not manifest_asset:
        print("Legacy release: using GitHub's asset SHA-256 or your explicitly supplied checksum.", file=sys.stderr)
    data = get(asset["browser_download_url"], MAX_PACKAGE)
    size = asset.get("size")
    if isinstance(size, int) and len(data) != size:
        raise ValueError("Release asset size mismatch")
    verify_digest(data, values[0])
    print(f"Verified release {tag}: {name} (SHA-256 {values[0]})", file=sys.stderr)
    return data


def clean_parts(name):
    # Validate using portable Windows/Linux filename rules before writing anything.
    if not isinstance(name, str) or "\\" in name or name.startswith("/") or "\x00" in name:
        raise ValueError("Unsafe archive member path")
    name = name.rstrip("/")
    while name.startswith("./"):
        name = name[2:]
    if name in ("", "."):
        return ()
    parts = tuple(name.split("/"))
    for part in parts:
        if (part in ("", ".", "..") or part.endswith((" ", "."))
                or any(c in '<>:"|?*' or ord(c) < 32 or ord(c) == 127 for c in part)
                or part.split(".")[0].upper() in BAD_WINDOWS_NAMES):
            raise ValueError("Unsafe archive member path")
    return parts


def collect_members(archive, kind):
    if kind == "zip":
        source = archive.infolist()
    else:
        source = archive
    members = []
    total = 0
    for count, item in enumerate(source):
        if count >= MAX_MEMBERS:
            raise ValueError("Archive has too many entries")
        if kind == "zip":
            # Reject Unix symlinks and other special modes; Windows reparse attribute too.
            mode = item.external_attr >> 16
            typ = stat.S_IFMT(mode)
            is_dir = item.is_dir()
            if typ not in (0, stat.S_IFDIR if is_dir else stat.S_IFREG) or item.external_attr & 0x400:
                raise ValueError("Unsupported archive member type")
            if item.flag_bits & 1:
                raise ValueError("Encrypted archive member")
            raw_name = item.orig_filename
            size = item.file_size
        else:
            if not (item.isfile() or item.isdir()) or getattr(item, "sparse", None):
                raise ValueError("Unsupported archive member type")
            is_dir = item.isdir()
            raw_name = item.name
            size = item.size
        path = clean_parts(raw_name)
        if not path:
            if not is_dir or size:
                raise ValueError("Invalid archive root")
            continue
        if size < 0 or size > MAX_FILE or (is_dir and size):
            raise ValueError("Archive member exceeds size limit")
        total += size
        if total > MAX_EXPANDED:
            raise ValueError("Archive exceeds expansion limit")
        members.append((path, is_dir, size, item))
    return members


def validated_entries(members):
    # Accept legacy single wrapper directory and the current flat archive.
    roots = {path[0] for path, *_ in members}
    strip = 0 if "SKILL.md" in roots else 1
    if strip and len(roots) != 1:
        raise ValueError("Invalid release package root")
    entries = []
    seen = {}
    explicit = set()
    for path, is_dir, size, item in members:
        path = path[strip:]
        if not path:
            if not is_dir:
                raise ValueError("Invalid release wrapper")
            continue
        if any(part.startswith(".") or part in {"__pycache__", "tests", "tmp"} for part in path) or path[-1].endswith(".pyc") or path[-1] == "plan.md" or (path[-1].startswith("seo-report-") and path[-1].endswith(".html")):
            raise ValueError("Unexpected hidden/generated file in release package")
        if path[0] not in REQUIRED or (path[0] == "SKILL.md" and (len(path) != 1 or is_dir)):
            raise ValueError("Release archive includes a path outside the runtime allowlist")
        if path[0] in ("scripts", "resources") and len(path) == 1 and not is_dir:
            raise ValueError("Required payload directory is not a directory")
        # Case-insensitive duplicate and ancestor checks prevent Windows aliases.
        for i in range(1, len(path) + 1):
            prefix = path[:i]
            key = tuple(unicodedata.normalize('NFC', p).casefold() for p in prefix)
            desired_directory = i < len(path) or is_dir
            if key in seen and seen[key] != (prefix, desired_directory):
                raise ValueError("Archive path/type collision")
            seen[key] = (prefix, desired_directory)
        key = tuple(unicodedata.normalize('NFC', p).casefold() for p in path)
        if key in explicit:
            raise ValueError("Duplicate archive path")
        explicit.add(key)
        entries.append((path, is_dir, size, item))
    if (("SKILL.md",), False) not in seen.values() or any(
            ((name,), True) not in seen.values() for name in ("scripts", "resources")):
        raise ValueError("Release archive does not contain a complete skill")
    if any(not any(not is_dir and p[0] == name for p, is_dir, *_ in entries) for name in ("scripts", "resources")):
        raise ValueError("Release archive contains an empty runtime directory")
    return entries


def validate_local(root):
    root = Path(root)
    def check(path, expected=None):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Symbolic links/junctions are not supported in skill payloads")
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise ValueError("Unsupported file type in skill payload")
        if expected == "directory" and not stat.S_ISDIR(info.st_mode):
            raise ValueError("Missing required payload directory")
        if expected == "file" and not stat.S_ISREG(info.st_mode):
            raise ValueError("Missing required payload file")
        if expected != "root":
            clean_parts(path.name)
    check(root, "root")
    check(root / "SKILL.md", "file")
    for name in ("scripts", "resources"):
        directory = root / name
        check(directory, "directory")
        for current, dirs, files in os.walk(directory, followlinks=False):
            for child in dirs + files:
                check(Path(current) / child)


def safe_extract(data, kind, destination):
    destination = Path(destination)
    # Extraction is only into a new directory; manual extraction never brings in
    # links or executes archive content, and uses exclusive file creation.
    if destination.exists() or destination.is_symlink():
        raise ValueError("Extraction destination already exists")
    if len(data) > MAX_PACKAGE:
        raise ValueError("Archive exceeds size limit")
    opener = zipfile.ZipFile(io.BytesIO(data)) if kind == "zip" else tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    with opener as archive:
        entries = validated_entries(collect_members(archive, kind))
        destination.mkdir(mode=0o700)
        try:
            for path, is_dir, size, item in entries:
                target = destination.joinpath(*path)
                if is_dir:
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                source = archive.open(item) if kind == "zip" else archive.extractfile(item)
                if source is None:
                    raise ValueError("Cannot read archive member")
                with source, target.open("xb") as output:
                    remaining = size
                    while remaining:
                        chunk = source.read(min(remaining, 65536))
                        if not chunk:
                            raise ValueError("Truncated archive member")
                        output.write(chunk)
                        remaining -= len(chunk)
                    if source.read(1):
                        raise ValueError("Archive member exceeds declared size")
                if os.name != "nt":
                    # No setuid, setgid, sticky or executable bits from untrusted metadata.
                    mode = item.external_attr >> 16 if kind == 'zip' else item.mode
                    executable = path[0] == 'scripts' and target.suffix in ('.sh', '.py') and mode & 0o111
                    target.chmod(0o755 if executable else 0o644)
            validate_local(destination)
        except BaseException:
            shutil.rmtree(destination)
            raise
    return destination


def main():
    try:
        mode = sys.argv[1]
        if mode == "local":
            validate_local(sys.argv[2])
        elif mode == "name":
            if len(clean_parts(sys.argv[2])) != 1:
                raise ValueError("Invalid skill directory name")
        elif mode == "online":
            repo, ref, kind, checksum, destination = sys.argv[2:]
            data = download_release(repo, '' if ref == '-' else ref, kind, '' if checksum == '-' else checksum)
            print(safe_extract(data, kind, destination).resolve())
        else:
            raise ValueError("Invalid package verification mode")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, tarfile.TarError,
            zipfile.BadZipFile, urllib.error.URLError) as exc:
        print(f"Error: package verification failed ({exc})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
SEO_PAYLOAD_HELPER
}

# ── Source resolution ─────────────────────────────────────────────────────────

if [[ ! "${SKILL_NAME}" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$ || "${SKILL_NAME}" == *. ]]; then
    echo "Error: --skill-name must be one portable directory component" >&2
    exit 1
fi
package_helper name "${SKILL_NAME}"
if [[ "${GITHUB_REF}" == "-" || ( -n "${EXPECTED_SHA256}" && ! "${EXPECTED_SHA256}" =~ ^[0-9a-fA-F]{64}$ ) ]]; then
    echo "Error: invalid release ref or checksum" >&2
    exit 1
fi
if [[ -n "${EXPECTED_SHA256}" && "${ONLINE_MODE}" -ne 1 ]]; then
    echo "Error: --sha256 applies only to --online" >&2
    exit 1
fi

if [[ "${ONLINE_MODE}" -eq 1 ]]; then
    if [[ -n "${REPO_PATH}" || "${SOURCE_MODE}" != "auto" ]]; then
        echo "Error: --online cannot be combined with another source mode" >&2
        exit 1
    fi
    TEMP_DIR="$(mktemp -d)"
    SRC_DIR="$(package_helper online "${GITHUB_REPO}" "${GITHUB_REF}" tar.gz "${EXPECTED_SHA256}" "${TEMP_DIR}/extracted")"
    echo "Using verified release source: ${SRC_DIR}"
elif [[ -n "${REPO_PATH}" ]]; then
    SRC_DIR="$(resolve_dir "${REPO_PATH}")"
    echo "Using repo path source: ${SRC_DIR}"
elif [[ "${SOURCE_MODE}" == "remote" ]]; then
    SHOULD_CLONE=1
elif [[ "${SOURCE_MODE}" == "local" || -f "${SCRIPT_DIR}/SKILL.md" ]]; then
    SRC_DIR="${SCRIPT_DIR}"
    echo "Using local source: ${SRC_DIR}"
else
    echo "Error: local checkout not found; pass --online for a verified release or --repo-path for a reviewed checkout." >&2
    exit 1
fi

if [[ "${SHOULD_CLONE}" -eq 1 ]]; then
    require_cmd git
    if [[ ! "${GITHUB_REF}" =~ ^[0-9a-fA-F]{40}$ || "${REPO_URL}" != https://* ]]; then
        echo "Error: --source remote requires an HTTPS repo URL and --ref with a reviewed full 40-character commit SHA." >&2
        exit 1
    fi
    TEMP_DIR="$(mktemp -d)"
    SRC_DIR="${TEMP_DIR}/repo"
    git init -q "${SRC_DIR}"
    git -C "${SRC_DIR}" -c protocol.allow=never -c protocol.https.allow=always fetch --no-tags --depth 1 --no-recurse-submodules -- "${REPO_URL}" "${GITHUB_REF}"
    if [[ "$(git -C "${SRC_DIR}" rev-parse FETCH_HEAD)" != "$(printf '%s' "${GITHUB_REF}" | tr 'A-F' 'a-f')" ]]; then
        echo "Error: fetched commit identity mismatch" >&2
        exit 1
    fi
    git -C "${SRC_DIR}" -c core.hooksPath=/dev/null checkout --detach FETCH_HEAD
    echo "Using pinned remote source: ${SRC_DIR}"
fi

# Validate source before any target is touched, even for explicit local installs.
package_helper local "${SRC_DIR}"

if [[ ! -f "${SRC_DIR}/SKILL.md" ]]; then
    echo "Error: SKILL.md not found in source directory: ${SRC_DIR}" >&2
    exit 1
fi

echo ""
echo "Installing Agentic SEO Skill"
echo "Target:     ${TARGET}"
echo "Skill name: ${SKILL_NAME}"
echo ""

# ── Install per target ────────────────────────────────────────────────────────

case "${TARGET}" in
    claude)      install_tool_auto "claude" ;;
    codex)       install_tool_auto "codex" ;;
    antigravity) install_tool_auto "antigravity" ;;
    cowork)      install_cowork ;;
    cursor)      install_cursor ;;
    windsurf)    install_windsurf ;;
    continue)    install_continue ;;
    copilot)     install_copilot ;;
    cline)       install_cline ;;
    global)
        install_tool_global "claude" || true
        install_tool_global "codex"  || true
        ;;
    project)
        install_tool_auto "antigravity" || true
        install_cowork                  || true
        install_cursor                  || true
        install_windsurf                || true
        install_continue                || true
        install_copilot                 || true
        install_cline                   || true
        ;;
    all)
        install_tool_global "claude"    || true
        install_tool_global "codex"     || true
        install_tool_auto "antigravity" || true
        install_cowork                  || true
        install_cursor                  || true
        install_windsurf                || true
        install_continue                || true
        install_copilot                 || true
        install_cline                   || true
        ;;
esac

# ── Python dependencies ───────────────────────────────────────────────────────

if [[ "${INSTALL_DEPS}" -eq 1 ]]; then
    echo ""
    echo "Installing Python dependencies..."
    DEPS_OK=0
    if [[ -f "${SRC_DIR}/requirements.txt" ]] && python3 -m pip install --user -r "${SRC_DIR}/requirements.txt"; then
        echo "  Installed dependencies from requirements.txt"
        DEPS_OK=1
    elif python3 -m pip install --user requests beautifulsoup4 lxml; then
        echo "  Installed requests + beautifulsoup4 + lxml"
        DEPS_OK=1
    else
        echo "  Warning: could not auto-install Python dependencies. Install manually:"
        echo "    python3 -m pip install --user requests beautifulsoup4 lxml"
    fi

    if [[ "${INSTALL_PLAYWRIGHT}" -eq 1 ]]; then
        if python3 -m pip install --user playwright && python3 -m playwright install chromium; then
            echo "  Installed Playwright + Chromium"
        else
            echo "  Warning: could not auto-install Playwright. Install manually:"
            echo "    python3 -m pip install --user playwright && python3 -m playwright install chromium"
        fi
    fi
fi

echo ""
echo "Install complete."
echo ""
echo "Next steps:"
echo "  1. Restart your IDE/agent session to pick up the skill."
echo "  2. Ask: 'perform seo analysis on https://example.com'"
echo "  3. Or:  'seo github https://github.com/owner/repo'"
