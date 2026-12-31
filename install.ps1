#!/usr/bin/env pwsh

$ErrorActionPreference = 'Stop'

$REPO_URL        = if ($env:REPO_URL) { $env:REPO_URL } else { 'https://github.com/Bhanunamikaze/Agentic-SEO-Skill.git' }
$GITHUB_REPO     = if ($env:GITHUB_REPO) { $env:GITHUB_REPO } else { 'Bhanunamikaze/Agentic-SEO-Skill' }
$GITHUB_REF      = if ($env:GITHUB_REF)  { $env:GITHUB_REF }  else { '' }
$EXPECTED_SHA256 = ''
$SKILL_NAME      = 'seo'
$TARGET          = 'claude'
$TARGET_EXPLICIT = $false
$PROJECT_DIR     = (Get-Location).Path
$PROJECT_DIR_EXPLICIT = $false
$FORCE           = $false
$INSTALL_DEPS    = $false
$INSTALL_PLAYWRIGHT = $false
$ONLINE_MODE     = $false
$SOURCE_MODE     = 'auto'
$REPO_PATH       = ''
$TEMP_DIR        = $null

# docs/ and tests/ are intentionally excluded — docs/ only holds README
# screenshots, and tests/ is for repository CI rather than installed skills.
$REQUIRED_PATHS  = @('SKILL.md', 'scripts', 'resources')

# Shared invocation block written into every IDE-native format file.
$SKILL_INVOCATION_TEXT = @'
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
5. Produce a structured action plan (FULL-AUDIT-REPORT.md + ACTION-PLAN.md).

Read **SKILL.md** for the full multi-phase workflow.
'@

function Show-Usage {
@'
Agentic SEO Skill Installer (Windows / PowerShell)

Each IDE target installs the skill in that IDE's native format:
  claude / codex / antigravity  ->  skills\ directory  (native skill support)
  cowork                        ->  <project>\<skill>.plugin  (Cowork plugin file; import via Cowork UI)
  cursor                        ->  .cursor\rules\seo.mdc   (MDC rule)
  windsurf                      ->  .windsurf\rules\seo.md  (Windsurf rule)
  copilot                       ->  .github\copilot-instructions.md
  cline                         ->  .clinerules
  continue                      ->  .continue\prompts\seo.prompt

Usage:
  pwsh ./install.ps1 [options]

Options:
  --target <target>
      Install target (default: claude). Valid targets:
        claude       ->  ~\.claude\skills\seo
        codex        ->  ~\.codex\skills\seo
        antigravity  ->  <project>\.agent\skills\seo
        cowork       ->  <project>\seo.plugin  (Cowork plugin file; import via Cowork UI)
        cursor       ->  <project>\.cursor\rules\seo.mdc
        windsurf     ->  <project>\.windsurf\rules\seo.md
        continue     ->  <project>\.continue\prompts\seo.prompt
        copilot      ->  <project>\.github\copilot-instructions.md
        cline        ->  <project>\.clinerules
        global       ->  claude + codex (user-wide)
        project      ->  antigravity + cowork + cursor + windsurf + continue + copilot + cline
        all          ->  global + project (every target)

  --project-dir <path>         Project directory for project-local installs (default: cwd)
  --skill-name <name>          Installed folder name for skills-dir targets (default: seo)
  --repo-url <url>             Git URL for remote source installs
  --source <auto|local|remote> Source mode (default: auto)
  --repo-path <path>           Use a specific local checkout as the install source
  --online                     Fetch latest release zip from GitHub instead of cloning.
                               When no --target is supplied, defaults to --target all.
  --ref <release-tag|commit>   Exact release tag for --online; full Git SHA for --source remote.
  --sha256 <hex>              Independently obtained SHA-256 for the chosen online package.
  --install-deps               Install Python dependencies (requests, beautifulsoup4)
  --install-playwright         Also install Playwright + Chromium
  --force                      Overwrite an existing installed skill
  -h, --help                   Show this help

Examples:
  pwsh ./install.ps1 --target claude
  pwsh ./install.ps1 --target global
  pwsh ./install.ps1 --target project --project-dir C:\path\to\your\project
  pwsh ./install.ps1 --target cursor  --project-dir C:\path\to\your\project
  pwsh ./install.ps1 --target all     --project-dir C:\path\to\your\project
  pwsh ./install.ps1 --online
  pwsh ./install.ps1 --online --ref v3.0.1
'@ | Write-Host
}

function Require-Cmd {
    param([Parameter(Mandatory = $true)][string]$Cmd)
    if (-not (Get-Command -Name $Cmd -ErrorAction SilentlyContinue)) {
        throw "Error: required command not found: $Cmd"
    }
}

# Resolve a usable Python interpreter. Windows installs usually have `python` or
# the `py` launcher, not `python3`. Returns @{ Command = '...'; PrefixArgs = @() }
# so callers can do: & $py.Command @($py.PrefixArgs + @('-m','pip', ...))
$script:PYTHON_CACHE = $null
function Resolve-Python {
    if ($script:PYTHON_CACHE) { return $script:PYTHON_CACHE }
    foreach ($name in @('python3','python')) {
        if (Get-Command -Name $name -ErrorAction SilentlyContinue) {
            $script:PYTHON_CACHE = @{ Command = $name; PrefixArgs = @() }
            return $script:PYTHON_CACHE
        }
    }
    if (Get-Command -Name 'py' -ErrorAction SilentlyContinue) {
        $script:PYTHON_CACHE = @{ Command = 'py'; PrefixArgs = @('-3') }
        return $script:PYTHON_CACHE
    }
    throw "Error: no Python interpreter found. Install Python 3.8+ (tried: python3, python, py)"
}

function Resolve-Dir {
    param([Parameter(Mandatory = $true)][string]$Dir)
    if (-not (Test-Path -LiteralPath $Dir -PathType Container)) {
        throw "Error: directory not found: $Dir"
    }
    return (Resolve-Path -LiteralPath $Dir).Path
}

function Get-RelativePathCompat {
    param(
        [Parameter(Mandatory = $true)][string]$BasePath,
        [Parameter(Mandatory = $true)][string]$Path
    )
    $baseFull = [System.IO.Path]::GetFullPath($BasePath)
    $pathFull = [System.IO.Path]::GetFullPath($Path)
    $relativeMethod = [System.IO.Path].GetMethod(
        'GetRelativePath',
        [System.Reflection.BindingFlags]::Public -bor [System.Reflection.BindingFlags]::Static,
        $null,
        [Type[]]@([string], [string]),
        $null
    )
    if ($relativeMethod) {
        return [System.IO.Path]::GetRelativePath($baseFull, $pathFull)
    }
    if (-not $baseFull.EndsWith([System.IO.Path]::DirectorySeparatorChar) -and
        -not $baseFull.EndsWith([System.IO.Path]::AltDirectorySeparatorChar)) {
        $baseFull += [System.IO.Path]::DirectorySeparatorChar
    }
    $baseUri = [System.Uri]$baseFull
    $pathUri = [System.Uri]$pathFull
    $relativeUri = $baseUri.MakeRelativeUri($pathUri)
    $relative = [System.Uri]::UnescapeDataString($relativeUri.ToString())
    return $relative.Replace('/', [System.IO.Path]::DirectorySeparatorChar)
}

function Test-IsExcluded {
    param(
        [Parameter(Mandatory = $true)][string]$RelativePath,
        [Parameter(Mandatory = $true)][bool]$IsDirectory
    )
    $rel = $RelativePath.Replace('\', '/')
    if ($rel.StartsWith('./')) { $rel = $rel.Substring(2) }
    while ($rel.StartsWith('/')) { $rel = $rel.Substring(1) }
    if ([string]::IsNullOrWhiteSpace($rel) -or $rel -eq '.') { return $false }
    $segments = $rel.Split('/', [System.StringSplitOptions]::RemoveEmptyEntries)

    if ($segments -contains '.git') { return $true }
    if ($segments -contains '.github') { return $true }
    if ($segments -contains 'tests') { return $true }
    if ($segments -contains 'tmp') { return $true }
    if ($segments -contains '__pycache__') { return $true }

    if (-not $IsDirectory) {
        $name = [System.IO.Path]::GetFileName($rel)
        if ($name -like '*.pyc') { return $true }
        if ($name -like 'seo-report-*.html') { return $true }
        if ($name -eq 'plan.md') { return $true }
    }
    return $false
}

# ── Skills-directory copy (Claude / Codex / Antigravity / Cowork) ────────────

function Copy-Skill {
    param(
        [Parameter(Mandatory = $true)][string]$Src,
        [Parameter(Mandatory = $true)][string]$Dest,
        [Parameter(Mandatory = $true)][string]$Label
    )

    if ((Test-Path -LiteralPath $Dest) -and (-not $FORCE)) {
        Write-Warning "  $Label target already exists: $Dest`n  Use --force to overwrite."
        return
    }

    foreach ($req in $REQUIRED_PATHS) {
        $srcPath = Join-Path $Src $req
        if (-not (Test-Path -LiteralPath $srcPath)) {
            throw "Error: required skill path not found: $srcPath"
        }
    }

    $destParent = Split-Path -Path $Dest -Parent
    if ($destParent -and -not (Test-Path -LiteralPath $destParent)) {
        New-Item -ItemType Directory -Path $destParent -Force | Out-Null
    }
    if (Test-Path -LiteralPath $Dest) {
        Remove-Item -LiteralPath $Dest -Recurse -Force
    }
    New-Item -ItemType Directory -Path $Dest -Force | Out-Null

    foreach ($req in $REQUIRED_PATHS) {
        $srcReq = Join-Path $Src $req
        if (Test-Path -LiteralPath $srcReq -PathType Container) {
            $destReq = Join-Path $Dest $req
            New-Item -ItemType Directory -Path $destReq -Force | Out-Null
            Get-ChildItem -LiteralPath $srcReq -Force -Recurse | ForEach-Object {
                $item = $_
                $relative = Get-RelativePathCompat -BasePath $srcReq -Path $item.FullName
                $isDir = $item.PSIsContainer
                if (Test-IsExcluded -RelativePath $relative -IsDirectory $isDir) { return }
                $targetPath = Join-Path $destReq $relative
                if ($isDir) {
                    if (-not (Test-Path -LiteralPath $targetPath)) {
                        New-Item -ItemType Directory -Path $targetPath -Force | Out-Null
                    }
                }
                else {
                    $targetParent = Split-Path -Path $targetPath -Parent
                    if ($targetParent -and -not (Test-Path -LiteralPath $targetParent)) {
                        New-Item -ItemType Directory -Path $targetParent -Force | Out-Null
                    }
                    Copy-Item -LiteralPath $item.FullName -Destination $targetPath -Force
                }
            }
        }
        else {
            Copy-Item -LiteralPath $srcReq -Destination (Join-Path $Dest $req) -Force
        }
    }

    Write-Host "  Installed for ${Label}: $Dest"
}

# ── Root resolution helpers ───────────────────────────────────────────────────

function Get-GlobalRootForTool {
    param([Parameter(Mandatory = $true)][string]$Tool)
    switch ($Tool) {
        'claude'      { if ($env:CLAUDE_HOME) { return $env:CLAUDE_HOME } else { return (Join-Path $HOME '.claude') } }
        'codex'       { if ($env:CODEX_HOME)  { return $env:CODEX_HOME  } else { return (Join-Path $HOME '.codex')  } }
        'antigravity' { return (Join-Path $HOME '.gemini/antigravity') }
        default       { throw "Error: unsupported tool: $Tool" }
    }
}

function Get-WorkspaceRootForTool {
    param([Parameter(Mandatory = $true)][string]$Tool)
    switch ($Tool) {
        'antigravity' {
            if ($TARGET -eq 'antigravity' -or $PROJECT_DIR_EXPLICIT -or
                (Test-Path -LiteralPath (Join-Path $PROJECT_DIR '.agent') -PathType Container)) {
                return (Join-Path $PROJECT_DIR '.agent')
            }
        }
        'claude' {
            if ($PROJECT_DIR_EXPLICIT -and
                (Test-Path -LiteralPath (Join-Path $PROJECT_DIR '.claude') -PathType Container)) {
                return (Join-Path $PROJECT_DIR '.claude')
            }
        }
        'codex' {
            if ($PROJECT_DIR_EXPLICIT -and
                (Test-Path -LiteralPath (Join-Path $PROJECT_DIR '.codex') -PathType Container)) {
                return (Join-Path $PROJECT_DIR '.codex')
            }
        }
    }
    return $null
}

function Install-ToolAuto {
    param(
        [Parameter(Mandatory = $true)][string]$Src,
        [Parameter(Mandatory = $true)][string]$Tool,
        [Parameter(Mandatory = $true)][string]$SkillName
    )
    $wsRoot = Get-WorkspaceRootForTool -Tool $Tool
    if ($wsRoot) {
        $installRoot = $wsRoot
        $label = "${Tool}-local"
    }
    else {
        $installRoot = Get-GlobalRootForTool -Tool $Tool
        $label = "${Tool}-global"
    }
    $dest = Join-Path (Join-Path $installRoot 'skills') $SkillName
    Copy-Skill -Src $Src -Dest $dest -Label $label
}

function Install-ToolGlobal {
    param(
        [Parameter(Mandatory = $true)][string]$Src,
        [Parameter(Mandatory = $true)][string]$Tool,
        [Parameter(Mandatory = $true)][string]$SkillName
    )
    $installRoot = Get-GlobalRootForTool -Tool $Tool
    $dest = Join-Path (Join-Path $installRoot 'skills') $SkillName
    Copy-Skill -Src $Src -Dest $dest -Label "${Tool}-global"
}

# ── IDE-native format installers ─────────────────────────────────────────────

# Cursor — .cursor\rules\seo.mdc  (MDC frontmatter format)
function Install-Cursor {
    param([Parameter(Mandatory = $true)][string]$Src)
    $rulesDir = Join-Path $PROJECT_DIR '.cursor/rules'
    $mdcFile  = Join-Path $rulesDir 'seo.mdc'

    if ((Test-Path -LiteralPath $mdcFile -PathType Leaf) -and (-not $FORCE)) {
        Write-Warning "  Cursor rule already exists: $mdcFile (use --force to overwrite)"
    }
    else {
        New-Item -ItemType Directory -Path $rulesDir -Force | Out-Null
        $header = @'
---
description: "Agentic SEO skill. Activate when the user asks to perform SEO analysis, audit a URL/repo, review technical SEO, schema, Core Web Vitals, E-E-A-T, GEO, AEO, or hreflang."
globs: []
alwaysApply: false
---

'@
        Set-Content -LiteralPath $mdcFile -Value ($header + $SKILL_INVOCATION_TEXT)
        Write-Host "  Installed Cursor rule: $mdcFile"
    }

    $dest = Join-Path (Join-Path $PROJECT_DIR '.cursor/skills') $SKILL_NAME
    try { Copy-Skill -Src $Src -Dest $dest -Label 'Cursor (.cursor/skills/)' } catch { Write-Warning "Skipped skill copy: $_" }
}

# Windsurf — .windsurf\rules\seo.md
function Install-Windsurf {
    param([Parameter(Mandatory = $true)][string]$Src)
    $rulesDir  = Join-Path $PROJECT_DIR '.windsurf/rules'
    $ruleFile  = Join-Path $rulesDir 'seo.md'

    if ((Test-Path -LiteralPath $ruleFile -PathType Leaf) -and (-not $FORCE)) {
        Write-Warning "  Windsurf rule already exists: $ruleFile (use --force to overwrite)"
    }
    else {
        New-Item -ItemType Directory -Path $rulesDir -Force | Out-Null
        Set-Content -LiteralPath $ruleFile -Value $SKILL_INVOCATION_TEXT
        Write-Host "  Installed Windsurf rule: $ruleFile"
    }

    $dest = Join-Path (Join-Path $PROJECT_DIR '.windsurf/skills') $SKILL_NAME
    try { Copy-Skill -Src $Src -Dest $dest -Label 'Windsurf (.windsurf/skills/)' } catch { Write-Warning "Skipped skill copy: $_" }
}

# Continue.dev — .continue\prompts\seo.prompt
function Install-Continue {
    param([Parameter(Mandatory = $true)][string]$Src)
    $promptsDir = Join-Path $PROJECT_DIR '.continue/prompts'
    $promptFile = Join-Path $promptsDir 'seo.prompt'

    if ((Test-Path -LiteralPath $promptFile -PathType Leaf) -and (-not $FORCE)) {
        Write-Warning "  Continue prompt already exists: $promptFile (use --force to overwrite)"
    }
    else {
        New-Item -ItemType Directory -Path $promptsDir -Force | Out-Null
        $promptContent = @'
name: seo
description: Run Agentic SEO analysis on the supplied URL, blog post, or GitHub repository
---
You have the Agentic SEO skill loaded.

{{{ input }}}

Use the full SEO workflow:
1. Identify the audit target (URL, page, article, or GitHub repo) from the user's request.
2. Collect evidence first (read_url_content, then bundled scripts as needed).
3. Run the appropriate sub-skill (audit / page / article / technical / content / schema /
   sitemap / images / geo / aeo / links / hreflang / github / plan).
4. Apply the llm-audit-rubric: evidence -> impact -> fix, with confidence labels.
5. Produce FULL-AUDIT-REPORT.md and ACTION-PLAN.md with prioritised fixes.

Read SKILL.md for the complete multi-phase workflow.
'@
        Set-Content -LiteralPath $promptFile -Value $promptContent
        Write-Host "  Installed Continue.dev prompt: $promptFile"
    }

    $dest = Join-Path (Join-Path $PROJECT_DIR '.continue/skills') $SKILL_NAME
    try { Copy-Skill -Src $Src -Dest $dest -Label 'Continue.dev (.continue/skills/)' } catch { Write-Warning "Skipped skill copy: $_" }
}

# GitHub Copilot — .github\copilot-instructions.md
function Install-Copilot {
    param([Parameter(Mandatory = $true)][string]$Src)
    $githubDir       = Join-Path $PROJECT_DIR '.github'
    $instructionFile = Join-Path $githubDir 'copilot-instructions.md'
    New-Item -ItemType Directory -Path $githubDir -Force | Out-Null

    if (Test-Path -LiteralPath $instructionFile -PathType Leaf) {
        $existing = Get-Content -LiteralPath $instructionFile -Raw -ErrorAction SilentlyContinue
        if ($existing -like '*Agentic SEO Skill*') {
            Write-Host "  GitHub Copilot instructions already contain Agentic SEO Skill (skipping)"
        }
        else {
            Add-Content -LiteralPath $instructionFile -Value ("`n---`n`n" + $SKILL_INVOCATION_TEXT)
            Write-Host "  Updated GitHub Copilot instructions: $instructionFile"
        }
    }
    else {
        Set-Content -LiteralPath $instructionFile -Value $SKILL_INVOCATION_TEXT
        Write-Host "  Created GitHub Copilot instructions: $instructionFile"
    }

    $dest = Join-Path (Join-Path $githubDir 'skills') $SKILL_NAME
    try { Copy-Skill -Src $Src -Dest $dest -Label 'GitHub Copilot (.github/skills/)' } catch { Write-Warning "Skipped skill copy: $_" }
}

# Claude Cowork — packages the skill as a .plugin file (zip) for import via Cowork UI
# Structure: .claude-plugin\plugin.json  +  skills\<name>\  (not .claude\skills\)
function Install-Cowork {
    param([Parameter(Mandatory = $true)][string]$Src)
    $pluginFile = Join-Path $PROJECT_DIR "$SKILL_NAME.plugin"

    if ((Test-Path -LiteralPath $pluginFile -PathType Leaf) -and (-not $FORCE)) {
        Write-Warning "  Cowork plugin already exists: $pluginFile`n  Use --force to overwrite."
        return
    }

    # Build plugin structure in a temp directory
    $buildDir = Join-Path ([System.IO.Path]::GetTempPath()) ([System.Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path (Join-Path $buildDir '.claude-plugin') -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $buildDir "skills\$SKILL_NAME") -Force | Out-Null

    # Manifest goes in .claude-plugin\plugin.json (NOT at the plugin root)
    $manifest = "{`n  `"name`": `"$SKILL_NAME`",`n  `"version`": `"1.0.0`",`n  `"description`": `"LLM-first SEO audits for websites, blog posts, and GitHub repos`"`n}"
    Set-Content -LiteralPath (Join-Path $buildDir '.claude-plugin\plugin.json') -Value $manifest -Encoding UTF8

    # Populate skill files using Copy-Skill (handles all exclusions)
    Copy-Skill -Src $Src -Dest (Join-Path $buildDir "skills\$SKILL_NAME") -Label 'Cowork plugin build'

    # Ensure output directory exists
    if (-not (Test-Path -LiteralPath $PROJECT_DIR)) {
        New-Item -ItemType Directory -Path $PROJECT_DIR -Force | Out-Null
    }
    if (Test-Path -LiteralPath $pluginFile) { Remove-Item -LiteralPath $pluginFile -Force }

    # Compress-Archive rejects non-.zip extensions; ZipFile has no such restriction
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory($buildDir, $pluginFile)

    Remove-Item -LiteralPath $buildDir -Recurse -Force -ErrorAction SilentlyContinue

    Write-Host "  Created Cowork plugin: $pluginFile"
    Write-Host ''
    Write-Host '  To install in Cowork:'
    Write-Host '    1. Open claude.ai -> Cowork'
    Write-Host '    2. Go to Customize -> Plugins -> Install from file'
    Write-Host "    3. Select: $pluginFile"
}

# Cline — .clinerules
function Install-Cline {
    param([Parameter(Mandatory = $true)][string]$Src)
    $rulesFile = Join-Path $PROJECT_DIR '.clinerules'
    $marker    = '<!-- agentic-seo-skill -->'

    if ((Test-Path -LiteralPath $rulesFile -PathType Leaf) -and
        ((Get-Content -LiteralPath $rulesFile -Raw) -like '*agentic-seo-skill*')) {
        if (-not $FORCE) {
            Write-Warning "  .clinerules already contains Agentic SEO Skill (use --force to overwrite)"
            return
        }
        else {
            $text = Get-Content -LiteralPath $rulesFile -Raw
            $text = [regex]::Replace($text, '<!-- agentic-seo-skill -->.*?<!-- /agentic-seo-skill -->\r?\n?', '', [System.Text.RegularExpressions.RegexOptions]::Singleline)
            Set-Content -LiteralPath $rulesFile -Value $text
        }
    }

    $block = "`n${marker}`n" + $SKILL_INVOCATION_TEXT + "`n<!-- /agentic-seo-skill -->`n"
    Add-Content -LiteralPath $rulesFile -Value $block
    Write-Host "  Updated .clinerules: $rulesFile"

    $dest = Join-Path (Join-Path $PROJECT_DIR '.cline/skills') $SKILL_NAME
    try { Copy-Skill -Src $Src -Dest $dest -Label 'Cline (.cline/skills/)' } catch { Write-Warning "Skipped skill copy: $_" }
}

# ── Argument parsing ──────────────────────────────────────────────────────────

$idx = 0
while ($idx -lt $args.Count) {
    $arg = $args[$idx]
    switch ($arg) {
        '--target' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --target' }
            $TARGET = $args[$idx + 1]; $TARGET_EXPLICIT = $true; $idx += 2; continue
        }
        '--project-dir' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --project-dir' }
            $PROJECT_DIR = $args[$idx + 1]; $PROJECT_DIR_EXPLICIT = $true; $idx += 2; continue
        }
        '--skill-name' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --skill-name' }
            $SKILL_NAME = $args[$idx + 1]; $idx += 2; continue
        }
        '--repo-url' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --repo-url' }
            $REPO_URL = $args[$idx + 1]; $idx += 2; continue
        }
        '--source' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --source' }
            $SOURCE_MODE = $args[$idx + 1]; $idx += 2; continue
        }
        '--repo-path' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --repo-path' }
            $REPO_PATH = $args[$idx + 1]; $idx += 2; continue
        }
        '--ref' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --ref' }
            $GITHUB_REF = $args[$idx + 1]; $idx += 2; continue
        }
        '--sha256' {
            if (($idx + 1) -ge $args.Count) { throw 'Error: missing value for --sha256' }
            $EXPECTED_SHA256 = $args[$idx + 1]; $idx += 2; continue
        }
        '--install-deps'       { $INSTALL_DEPS = $true; $idx += 1; continue }
        '--install-playwright' { $INSTALL_PLAYWRIGHT = $true; $INSTALL_DEPS = $true; $idx += 1; continue }
        '--online'             { $ONLINE_MODE = $true; $FORCE = $true; $idx += 1; continue }
        '--force'              { $FORCE = $true; $idx += 1; continue }
        '-h'                   { Show-Usage; exit 0 }
        '--help'               { Show-Usage; exit 0 }
        default {
            Show-Usage
            throw "Unknown option: $arg"
        }
    }
}

$VALID_TARGETS = @('claude','codex','antigravity','cowork','cursor','windsurf','continue','copilot','cline','global','project','all')
if ($TARGET -notin $VALID_TARGETS) {
    throw "Error: invalid --target: $TARGET`nValid targets: $($VALID_TARGETS -join ', ')"
}
if ($SOURCE_MODE -notin @('auto','local','remote')) {
    throw "Error: invalid --source: $SOURCE_MODE"
}
if ($ONLINE_MODE -and (-not $TARGET_EXPLICIT)) { $TARGET = 'all' }

$PY = Resolve-Python

$SCRIPT_DIR  = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$SRC_DIR     = ''
$SHOULD_CLONE = $false

# This helper is embedded so a reviewed standalone installer needs no mutable
# secondary script download. Keep it byte-identical to release_tools/install_payload.py.
$payloadHelper = @'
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
'@

function Invoke-PackageHelper {
    param([string[]] $Arguments)
    $payloadHelper | & $PY.Command @($PY.PrefixArgs) -I - @Arguments
    if ($LASTEXITCODE -ne 0) { throw 'Error: package verification failed; no target files modified' }
}
# ── Source resolution ─────────────────────────────────────────────────────────

if ($SKILL_NAME -notmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$' -or $SKILL_NAME.EndsWith('.')) {
    throw 'Error: --skill-name must be one portable directory component'
}
Invoke-PackageHelper -Arguments @('name', $SKILL_NAME)
if ($GITHUB_REF -eq '-' -or ($EXPECTED_SHA256 -and $EXPECTED_SHA256 -notmatch '^[0-9a-fA-F]{64}$')) { throw 'Error: invalid release ref or checksum' }
if ($EXPECTED_SHA256 -and -not $ONLINE_MODE) { throw 'Error: --sha256 applies only to --online' }

try {
    if ($ONLINE_MODE) {
        if ($REPO_PATH -or $SOURCE_MODE -ne 'auto') { throw 'Error: --online cannot be combined with another source mode' }
        $TEMP_DIR = Join-Path ([System.IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $TEMP_DIR | Out-Null
        # PS 5.1 can drop empty native arguments; use a sentinel and normalize it in the helper.
        $refArg = if ($GITHUB_REF) { $GITHUB_REF } else { '-' }
        $shaArg = if ($EXPECTED_SHA256) { $EXPECTED_SHA256 } else { '-' }
        $SRC_DIR = Invoke-PackageHelper -Arguments @('online', $GITHUB_REPO, $refArg, 'zip', $shaArg, (Join-Path $TEMP_DIR 'extracted'))
        Write-Host "Using verified release source: $SRC_DIR"
    }
    elseif (-not [string]::IsNullOrWhiteSpace($REPO_PATH)) {
        $SRC_DIR = Resolve-Dir -Dir $REPO_PATH
        Write-Host "Using repo path source: $SRC_DIR"
    }
    elseif ($SOURCE_MODE -eq 'remote') { $SHOULD_CLONE = $true }
    elseif ($SOURCE_MODE -eq 'local' -or (Test-Path -LiteralPath (Join-Path $SCRIPT_DIR 'SKILL.md') -PathType Leaf)) {
        $SRC_DIR = $SCRIPT_DIR
        Write-Host "Using local source: $SRC_DIR"
    }
    else { throw 'Error: local checkout not found; pass --online for a verified release or --repo-path for a reviewed checkout.' }

    if ($SHOULD_CLONE) {
        if ($GITHUB_REF -notmatch '^[0-9a-fA-F]{40}$' -or $REPO_URL -notmatch '^https://') {
            throw 'Error: --source remote requires an HTTPS repo URL and --ref with a reviewed full 40-character commit SHA.'
        }
        $gitCmd = Get-Command -Name 'git' -CommandType Application -ErrorAction Stop | Select-Object -First 1
        $gitExe = $gitCmd.Source
        $TEMP_DIR = Join-Path ([System.IO.Path]::GetTempPath()) ([Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $TEMP_DIR | Out-Null
        $SRC_DIR = Join-Path $TEMP_DIR 'repo'
        & $gitExe init -q $SRC_DIR
        if ($LASTEXITCODE -ne 0) { throw 'Error: git initialization failed' }
        & $gitExe -C $SRC_DIR -c protocol.allow=never -c protocol.https.allow=always fetch --no-tags --depth 1 --no-recurse-submodules -- $REPO_URL $GITHUB_REF
        if ($LASTEXITCODE -ne 0) { throw 'Error: pinned Git fetch failed' }
        $actual = & $gitExe -C $SRC_DIR rev-parse FETCH_HEAD
        if ($LASTEXITCODE -ne 0 -or $actual -ne $GITHUB_REF) { throw 'Error: fetched commit identity mismatch' }
        & $gitExe -C $SRC_DIR -c core.hooksPath=NUL checkout --detach FETCH_HEAD
        if ($LASTEXITCODE -ne 0) { throw 'Error: checkout failed' }
        Write-Host "Using pinned remote source: $SRC_DIR"
    }

    Invoke-PackageHelper -Arguments @('local', $SRC_DIR)
    if (-not (Test-Path -LiteralPath (Join-Path $SRC_DIR 'SKILL.md') -PathType Leaf)) {
        $listing = ''
        if (Test-Path -LiteralPath $SRC_DIR -PathType Container) {
            $entries = Get-ChildItem -LiteralPath $SRC_DIR -Force -ErrorAction SilentlyContinue |
                Select-Object -First 15 |
                ForEach-Object { $_.Name }
            if ($entries) { $listing = "`n  Source dir contents (first 15): $($entries -join ', ')" }
            else { $listing = "`n  Source dir is empty." }
        }
        else {
            $listing = "`n  Source dir does not exist on disk."
        }
        throw "Error: SKILL.md not found in source directory: $SRC_DIR$listing"
    }

    Write-Host ''
    Write-Host 'Installing Agentic SEO Skill'
    Write-Host "Target:     $TARGET"
    Write-Host "Skill name: $SKILL_NAME"
    Write-Host ''

    # ── Install per target ────────────────────────────────────────────────────

    switch ($TARGET) {
        'claude'      { Install-ToolAuto  -Src $SRC_DIR -Tool 'claude'      -SkillName $SKILL_NAME }
        'codex'       { Install-ToolAuto  -Src $SRC_DIR -Tool 'codex'       -SkillName $SKILL_NAME }
        'antigravity' { Install-ToolAuto  -Src $SRC_DIR -Tool 'antigravity' -SkillName $SKILL_NAME }
        'cowork'      { Install-Cowork    -Src $SRC_DIR }
        'cursor'      { Install-Cursor    -Src $SRC_DIR }
        'windsurf'    { Install-Windsurf  -Src $SRC_DIR }
        'continue'    { Install-Continue  -Src $SRC_DIR }
        'copilot'     { Install-Copilot   -Src $SRC_DIR }
        'cline'       { Install-Cline     -Src $SRC_DIR }
        'global' {
            try { Install-ToolGlobal -Src $SRC_DIR -Tool 'claude' -SkillName $SKILL_NAME } catch { Write-Warning "Skipped claude-global: $_" }
            try { Install-ToolGlobal -Src $SRC_DIR -Tool 'codex'  -SkillName $SKILL_NAME } catch { Write-Warning "Skipped codex-global: $_" }
        }
        'project' {
            try { Install-ToolAuto -Src $SRC_DIR -Tool 'antigravity' -SkillName $SKILL_NAME } catch { Write-Warning "Skipped antigravity: $_" }
            try { Install-Cowork   -Src $SRC_DIR }                                            catch { Write-Warning "Skipped cowork: $_" }
            try { Install-Cursor   -Src $SRC_DIR }                                            catch { Write-Warning "Skipped cursor: $_" }
            try { Install-Windsurf -Src $SRC_DIR }                                            catch { Write-Warning "Skipped windsurf: $_" }
            try { Install-Continue -Src $SRC_DIR }                                            catch { Write-Warning "Skipped continue: $_" }
            try { Install-Copilot  -Src $SRC_DIR }                                            catch { Write-Warning "Skipped copilot: $_" }
            try { Install-Cline    -Src $SRC_DIR }                                            catch { Write-Warning "Skipped cline: $_" }
        }
        'all' {
            try { Install-ToolGlobal -Src $SRC_DIR -Tool 'claude' -SkillName $SKILL_NAME }   catch { Write-Warning "Skipped claude-global: $_" }
            try { Install-ToolGlobal -Src $SRC_DIR -Tool 'codex'  -SkillName $SKILL_NAME }   catch { Write-Warning "Skipped codex-global: $_" }
            try { Install-ToolAuto -Src $SRC_DIR -Tool 'antigravity' -SkillName $SKILL_NAME } catch { Write-Warning "Skipped antigravity: $_" }
            try { Install-Cowork   -Src $SRC_DIR }                                            catch { Write-Warning "Skipped cowork: $_" }
            try { Install-Cursor   -Src $SRC_DIR }                                            catch { Write-Warning "Skipped cursor: $_" }
            try { Install-Windsurf -Src $SRC_DIR }                                            catch { Write-Warning "Skipped windsurf: $_" }
            try { Install-Continue -Src $SRC_DIR }                                            catch { Write-Warning "Skipped continue: $_" }
            try { Install-Copilot  -Src $SRC_DIR }                                            catch { Write-Warning "Skipped copilot: $_" }
            try { Install-Cline    -Src $SRC_DIR }                                            catch { Write-Warning "Skipped cline: $_" }
        }
    }

    # ── Python dependencies ───────────────────────────────────────────────────

    if ($INSTALL_DEPS) {
        Write-Host ''
        Write-Host 'Installing Python dependencies...'

        # Direct invocation so pip's progress is visible. Splat the prefix
        # args (e.g. '-3' for the `py` launcher) ahead of the pip command.
        $reqPath = Join-Path $SRC_DIR 'requirements.txt'
        $depsInstalled = $false

        if (Test-Path -LiteralPath $reqPath) {
            & $PY.Command @($PY.PrefixArgs) -m pip install --user -r $reqPath
            if ($LASTEXITCODE -eq 0) {
                Write-Host '  Installed dependencies from requirements.txt'
                $depsInstalled = $true
            }
        }
        if (-not $depsInstalled) {
            & $PY.Command @($PY.PrefixArgs) -m pip install --user requests beautifulsoup4 lxml
            if ($LASTEXITCODE -eq 0) {
                Write-Host '  Installed requests + beautifulsoup4 + lxml'
                $depsInstalled = $true
            }
        }
        if (-not $depsInstalled) {
            $pyCli = ($PY.Command + ' ' + ($PY.PrefixArgs -join ' ')).Trim()
            Write-Warning "  Could not auto-install Python dependencies. Install manually:`n    $pyCli -m pip install --user requests beautifulsoup4 lxml"
        }

        if ($INSTALL_PLAYWRIGHT) {
            $playwrightOk = $false
            & $PY.Command @($PY.PrefixArgs) -m pip install --user playwright
            if ($LASTEXITCODE -eq 0) {
                & $PY.Command @($PY.PrefixArgs) -m playwright install chromium
                $playwrightOk = ($LASTEXITCODE -eq 0)
            }
            if ($playwrightOk) {
                Write-Host '  Installed Playwright + Chromium'
            }
            else {
                $pyCli = ($PY.Command + ' ' + ($PY.PrefixArgs -join ' ')).Trim()
                Write-Warning "  Could not auto-install Playwright. Install manually:`n    $pyCli -m pip install --user playwright`n    $pyCli -m playwright install chromium"
            }
        }
    }

    Write-Host ''
    Write-Host 'Install complete.'
    Write-Host ''
    Write-Host 'Next steps:'
    Write-Host '  1. Restart your IDE/agent session to pick up the skill.'
    Write-Host "  2. Ask: 'perform seo analysis on https://example.com'"
    Write-Host "  3. Or:  'seo github https://github.com/owner/repo'"
}
finally {
    if ($TEMP_DIR -and (Test-Path -LiteralPath $TEMP_DIR)) {
        Remove-Item -LiteralPath $TEMP_DIR -Recurse -Force -ErrorAction SilentlyContinue
    }
}
