import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import warnings
import zipfile
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "release_tools"))
import install_payload as payload

REPO = "Bhanunamikaze/Agentic-SEO-Skill"
TAG = "v3.0.1"
NAME = "Agentic-SEO-Skill-v3.0.1.zip"
PREFIX = f"https://github.com/{REPO}/releases/download/{TAG}/"
API = f"https://api.github.com/repos/{REPO}/releases"
FILES = {"SKILL.md": b"skill", "scripts/a.py": b"print('ok')",
         "resources/help.md": b"reference"}


def zip_bytes(files=FILES):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return out.getvalue()


def tar_bytes(files=FILES, extra=None):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        if extra:
            tf.addfile(extra)
    return out.getvalue()


def served_release(*, manifest=True, digest=True, content=None):
    asset = zip_bytes()
    body = {"tag_name": TAG, "draft": False, "assets": [
        {"name": NAME, "browser_download_url": PREFIX + NAME, "size": len(asset)}
    ]}
    if digest:
        body["assets"][0]["digest"] = "sha256:" + hashlib.sha256(asset).hexdigest()
    manifest_data = (hashlib.sha256(asset).hexdigest() + "  " + NAME + "\n").encode()
    if manifest:
        body["assets"].append({"name": "SHA256SUMS", "browser_download_url": PREFIX + "SHA256SUMS",
                               "digest": "sha256:" + hashlib.sha256(manifest_data).hexdigest()})
    routes = {
        API + "/latest": json.dumps(body).encode(),
        API + "/tags/" + TAG: json.dumps(body).encode(),
        PREFIX + NAME: asset if content is None else content,
        PREFIX + "SHA256SUMS": manifest_data,
    }
    return body, routes, asset


def mocked_fetch(routes, urls):
    def get(url, limit):
        urls.append(url)
        data = routes[url]
        assert len(data) <= limit
        return data
    return get


def test_installer_helpers_are_identical_to_reviewed_module():
    canonical = (ROOT / "release_tools/install_payload.py").read_text().rstrip()
    sh = (ROOT / "install.sh").read_text().split("<<'SEO_PAYLOAD_HELPER'\n")[1].split("\nSEO_PAYLOAD_HELPER\n")[0]
    ps = (ROOT / "install.ps1").read_text().split("$payloadHelper = @'\n")[1].split("\n'@\n")[0]
    assert sh == ps == canonical
    assert "archive/refs/heads" not in (ROOT / "install.sh").read_text()
    assert "archive/refs/heads" not in (ROOT / "install.ps1").read_text()


def test_release_download_pins_explicit_tag_and_verifies_manifest():
    _, routes, original = served_release()
    urls = []
    data = payload.download_release(REPO, TAG, "zip", get=mocked_fetch(routes, urls))
    assert data == original
    assert urls == [API + "/tags/" + TAG, PREFIX + "SHA256SUMS", PREFIX + NAME]


def test_legacy_release_can_use_github_asset_digest():
    _, routes, original = served_release(manifest=False)
    urls = []
    assert payload.download_release(REPO, "", "zip", get=mocked_fetch(routes, urls)) == original
    assert urls == [API + "/latest", PREFIX + NAME]


def test_missing_checksum_fails_closed_unless_user_supplies_independent_digest():
    _, routes, original = served_release(manifest=False, digest=False)
    urls = []
    with pytest.raises(ValueError, match="No verified checksum"):
        payload.download_release(REPO, TAG, "zip", get=mocked_fetch(routes, urls))
    assert urls == [API + "/tags/" + TAG]
    assert payload.download_release(REPO, TAG, "zip", payload.sha256(original), mocked_fetch(routes, [])) == original


def test_tampered_archive_and_manifest_fail_before_install():
    body, routes, original = served_release()
    routes[PREFIX + NAME] = b"x" + original[1:]
    with pytest.raises(ValueError, match="checksum mismatch"):
        payload.download_release(REPO, TAG, "zip", get=mocked_fetch(routes, []))
    routes[PREFIX + "SHA256SUMS"] = b"0" * 64 + b"  " + NAME.encode() + b"\n"
    with pytest.raises(ValueError, match="checksum mismatch"):
        payload.download_release(REPO, TAG, "zip", get=mocked_fetch(routes, []))


def test_release_asset_identity_and_redirect_allowlist():
    body, routes, _ = served_release()
    body["assets"][0]["browser_download_url"] = "https://other.example/package.zip"
    routes[API + "/tags/" + TAG] = json.dumps(body).encode()
    urls = []
    with pytest.raises(ValueError, match="does not match"):
        payload.download_release(REPO, TAG, "zip", get=mocked_fetch(routes, urls))
    assert urls == [API + "/tags/" + TAG]
    for bad in ("https://github.com.evil.example/a", "http://github.com/a", "https://user@github.com/a"):
        with pytest.raises(ValueError):
            payload.valid_url(bad)


@pytest.mark.parametrize("bad", [
    "../outside", "/absolute", "C:/drive", "scripts/../escape", "scripts\\evil",
    "scripts/a.py:stream", "scripts/CON.txt", "scripts/file. ", "resources/.git/../evil",
    "unrelated.txt", "scripts/A.PY",
])
def test_zip_rejects_unsafe_members_before_creating_destination(tmp_path, bad):
    dest = tmp_path / "dest"
    # ZipInfo normalizes platform path separators on Windows while writing.
    # Construct the malformed central/local member name literally instead.
    if chr(92) in bad:
        clean = bad.replace(chr(92), "/")
        archive = zip_bytes({**FILES, clean: b"bad"})
        assert archive.count(clean.encode()) == 2
        archive = archive.replace(clean.encode(), bad.encode())
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            assert bad in [item.orig_filename for item in zf.infolist()]
    else:
        archive = zip_bytes({**FILES, bad: b"bad"})
    with pytest.raises(ValueError):
        payload.safe_extract(archive, "zip", dest)
    assert not dest.exists()
    assert not (tmp_path / "outside").exists()


def test_zip_symlink_and_duplicate_fail_closed(tmp_path):
    for symlink in (True, False):
        archive = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(archive, "w") as zf:
                for name, data in FILES.items():
                    zf.writestr(name, data)
                if symlink:
                    info = zipfile.ZipInfo("scripts/link")
                    info.create_system = 3
                    info.external_attr = (stat.S_IFLNK | 0o777) << 16
                    zf.writestr(info, "../outside")
                else:
                    zf.writestr("scripts/a.py", b"duplicate")
        dest = tmp_path / str(symlink)
        with pytest.raises(ValueError):
            payload.safe_extract(archive.getvalue(), "zip", dest)
        assert not dest.exists()


@pytest.mark.parametrize("member_type", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.FIFOTYPE])
def test_tar_rejects_links_and_special_types(tmp_path, member_type):
    info = tarfile.TarInfo("scripts/link")
    info.type = member_type
    info.linkname = "../outside"
    dest = tmp_path / "dest"
    with pytest.raises(ValueError):
        payload.safe_extract(tar_bytes(extra=info), "tar.gz", dest)
    assert not dest.exists()


def test_tar_traversal_and_expansion_limit(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        payload.safe_extract(tar_bytes({**FILES, "../../outside": b"bad"}), "tar.gz", tmp_path / "bad")
    monkeypatch.setattr(payload, "MAX_EXPANDED", 3)
    with pytest.raises(ValueError, match="expansion limit"):
        payload.safe_extract(tar_bytes(FILES), "tar.gz", tmp_path / "large")


@pytest.mark.parametrize("kind,creator", [("zip", zip_bytes), ("tar.gz", tar_bytes)])
@pytest.mark.parametrize("wrapper", ["", "Agentic-SEO-Skill-v3.0.1/"])
def test_verified_archive_extracts_only_expected_runtime_files(tmp_path, kind, creator, wrapper):
    dest = payload.safe_extract(creator({wrapper + key: val for key, val in FILES.items()}), kind, tmp_path / "dest")
    assert {p.relative_to(dest).as_posix(): p.read_bytes() for p in dest.rglob("*") if p.is_file()} == FILES


def test_local_install_source_rejects_symlink(tmp_path):
    for name, data in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    try:
        (tmp_path / "scripts/link").symlink_to(tmp_path / "resources/help.md")
    except OSError:
        pytest.skip("Symlink creation unavailable on this platform")
    with pytest.raises(ValueError, match="Symbolic links"):
        payload.validate_local(tmp_path)


def test_native_local_installer_smoke(tmp_path):
    project = tmp_path / "test project"
    project.mkdir()
    if os.name == "nt":
        pwsh = shutil.which("pwsh") or shutil.which("powershell")
        if not pwsh:
            pytest.skip("PowerShell unavailable")
        command = [pwsh, "-NoProfile", "-File", str(ROOT / "install.ps1")]
    else:
        bash = shutil.which("bash")
        if not bash:
            pytest.skip("Bash unavailable")
        command = [bash, str(ROOT / "install.sh")]
    result = subprocess.run(command + ["--repo-path", str(ROOT), "--target", "antigravity",
                                      "--project-dir", str(project)],
                            cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", timeout=60)
    assert result.returncode == 0, result.stderr
    installed = project / ".agent/skills/seo"
    assert (installed / "SKILL.md").read_bytes() == (ROOT / "SKILL.md").read_bytes()
    assert (installed / "scripts/article_seo.py").is_file()
    assert (installed / "resources/skills/seo-page.md").is_file()
    assert not (installed / "release_tools").exists()


def test_standalone_linux_installer_never_falls_back_to_unpinned_remote(tmp_path):
    if os.name == "nt" or not shutil.which("bash"):
        pytest.skip("Bash required")
    installer = tmp_path / "install.sh"
    shutil.copyfile(ROOT / "install.sh", installer)
    result = subprocess.run(["bash", str(installer), "--target", "antigravity", "--project-dir", str(tmp_path)],
                            cwd=tmp_path, capture_output=True, text=True, timeout=10)
    assert result.returncode != 0
    assert "local checkout not found" in result.stderr
    assert not (tmp_path / ".agent").exists()
