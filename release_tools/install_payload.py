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
