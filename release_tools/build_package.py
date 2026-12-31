"""Build and verify deterministic archives of the tracked runtime payload."""
import argparse
import gzip
import io
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from install_payload import TAG, REPOSITORY, REQUIRED, safe_extract, sha256, validate_local


def tracked_files(root):
    output = subprocess.check_output(
        ["git", "-C", str(root), "ls-tree", "-r", "-z", "HEAD", "--", *REQUIRED]
    )
    for raw in output.split(b"\0"):
        if not raw:
            continue
        metadata, name = raw.split(b"\t", 1)
        mode, kind, blob = metadata.split()
        relative = name.decode("utf-8")
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError("Tracked runtime payload contains nonregular or conflicted entries")
        parts = Path(relative).parts
        if any(part.startswith(".") or part in {"__pycache__", "tmp", "tests"} for part in parts) or (relative.endswith(".pyc") or Path(relative).name == "plan.md"):
            raise ValueError("Unexpected hidden/generated file in tracked runtime payload")
        content = subprocess.check_output(["git", "-C", str(root), "cat-file", "blob", blob.decode("ascii")])
        yield relative, int(mode[-3:], 8), content


def build(root, output, repository, tag):
    if not REPOSITORY.fullmatch(repository) or not TAG.fullmatch(tag) or not tag.startswith("v"):
        raise ValueError("Invalid release repository or tag")
    root = Path(root).resolve()
    output = Path(output)
    if output.exists():
        raise ValueError("Release output must be a new directory")
    validate_local(root)
    # Package the immutable commit blobs, never files changed by test runs.
    files = sorted(tracked_files(root))
    expected = {name: sha256(content) for name, _, content in files}
    if "SKILL.md" not in expected:
        raise ValueError("Tracked skill manifest missing")
    output.mkdir(parents=True)
    stem = f"{repository.split('/')[1]}-{tag}"
    zip_path = output / (stem + ".zip")
    tar_path = output / (stem + ".tar.gz")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, mode, content in files:
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100000 | mode) << 16
            zf.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)
    with tar_path.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tf:
            for name, mode, content in files:
                entry = tarfile.TarInfo(name)
                entry.mode = mode
                entry.size = len(content)
                tf.addfile(entry, io.BytesIO(content))
    # Validate each package through the actual standalone installer's extractor.
    with tempfile.TemporaryDirectory() as tmp:
        for archive, kind in ((zip_path, "zip"), (tar_path, "tar.gz")):
            extracted = safe_extract(archive.read_bytes(), kind, Path(tmp) / kind)
            actual = {p.relative_to(extracted).as_posix(): sha256(p.read_bytes())
                      for p in extracted.rglob("*") if p.is_file()}
            if actual != expected:
                raise ValueError("Shipped package content differs from tracked payload")
    (output / "SHA256SUMS").write_text(
        "".join(f"{sha256(p.read_bytes())}  {p.name}\n" for p in sorted((zip_path, tar_path))),
        encoding="ascii", newline="\n",
    )
    print(f"Verified {len(expected)} runtime files in both archives")
    for name in expected:
        print(name)
    return zip_path, tar_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--tag", required=True)
    args = parser.parse_args()
    build(args.root, args.output, args.repository, args.tag)


if __name__ == "__main__":
    main()
