"""Publish one staged onedir build. Never archive the installed user directory."""
from pathlib import Path
from hashlib import file_digest
import re
import shutil
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "PoE2Track-Windows-x64.zip"


def publish(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a numeric major.minor.patch version")
    work = ROOT / "build" / version
    stage = work / "stage" / "PoE2Track"
    release = ROOT / "dist" / version
    app = release / "PoE2Track"
    for path in (stage, app):
        if path.resolve() != path:
            raise ValueError(f"Refusing a redirected release path: {path}")
    for file in ("PoE2Track.exe", "_internal/builds/flash.zip", "_internal/builds/bleed.zip",
                 "_internal/data/crest.ico", "_internal/demo.xml"):
        if not (stage / file).is_file():
            raise FileNotFoundError(stage / file)
    shutil.copyfile(ROOT / "README.md", stage / "README.md")
    archive = work / ARCHIVE
    with ZipFile(archive, "w", ZIP_DEFLATED) as out:
        for src in sorted(stage.rglob("*")):
            if src.name.casefold() in {"local.json", "local.tmp", "preview"} or src.resolve() != src:
                raise ValueError(f"Unexpected private or redirected file in staging: {src}")
            if src.is_file():
                out.write(src, src.relative_to(stage.parent))

    checksum = work / "SHA256.txt"
    with archive.open("rb") as stream:
        checksum.write_text(file_digest(stream,"sha256").hexdigest()+"  "+ARCHIVE+"\n", encoding="ascii")

    # Leave user files (local.json, imported builds, previews) in place. Swap
    # the complete runtime so a rebuild cannot mix old and new dependencies.
    app.mkdir(parents=True, exist_ok=True)
    rollback = Path(tempfile.mkdtemp(prefix="rollback-", dir=work))
    changes = []
    try:
        for src, dst in ((stage / "PoE2Track.exe", app / "PoE2Track.exe"),
                         (stage / "_internal", app / "_internal"),
                         (stage / "README.md", app / "README.md"),
                         (archive, release / ARCHIVE),
                         (checksum, release / checksum.name)):
            if dst.resolve() != dst:
                raise ValueError(f"Unexpected redirected file in release: {dst}")
            if dst.exists():
                previous = rollback / dst.name
                dst.rename(previous)
                changes.append((previous, dst))
            src.rename(dst)
            changes.append((dst, src))
    except BaseException:
        # If Windows locks a file mid-copy, retain any unrecovered files in rollback.
        for current, original in reversed(changes):
            current.rename(original)
        rollback.rmdir()
        raise
    if rollback.resolve().parent != work:
        raise ValueError("Unexpected rollback path")
    shutil.rmtree(rollback)
    print(app / "PoE2Track.exe")
    print(release / ARCHIVE)


if __name__ == "__main__":
    publish(sys.argv[1])
