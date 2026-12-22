"""Install the locked Linux llama.cpp release and only its server dependencies."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile


def download(row, path):
    subprocess.run([
        "curl", "--fail", "--silent", "--show-error", "--location",
        "--proto", "=https", "--proto-redir", "=https",
        "--connect-timeout", "20", "--max-time", "240",
        "--retry", "3", "--retry-all-errors", "--output", str(path), row["url"],
    ], check=True)
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if path.stat().st_size != row["bytes"] or digest != row["sha256"]:
        raise ValueError(f"{row['name']}: release asset does not match the lock")


def unpack_libraries(archive, libraries):
    with tarfile.open(archive, "r:gz") as entries:
        for entry in entries:
            relative = PurePosixPath(entry.name)
            name = relative.name
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Invalid llama.cpp archive path")
            if name != "llama-server" and not re.fullmatch(r"lib[\w+.-]+\.so(?:\.[\d.]+)?", name):
                continue
            if entry.isdir():
                continue
            output = libraries / name
            if output.is_symlink() or output.exists():
                raise ValueError(f"Duplicate llama.cpp file: {name}")
            if entry.issym():
                target = PurePosixPath(entry.linkname)
                if target.is_absolute() or ".." in target.parts or target.name == name:
                    raise ValueError(f"Invalid llama.cpp library link: {name}")
                output.symlink_to(target.name)
            elif entry.isfile() or entry.islnk():
                with entries.extractfile(entry) as stream, output.open("xb") as dest:
                    shutil.copyfileobj(stream, dest)
                output.chmod(0o755 if name == "llama-server" else 0o644)
            else:
                raise ValueError(f"Unexpected llama.cpp library archive entry: {name}")


def install(release, target, fetch=download):
    libraries = target / "lib"
    libraries.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="llama-release-") as temp:
        archive = Path(temp) / "asset.tar.gz"
        for row in release["assets"]:
            fetch(row, archive)
            unpack_libraries(archive, libraries)
            archive.unlink()
    for entry in libraries.iterdir():
        if entry.is_symlink() and not entry.is_file():
            raise ValueError(f"Missing llama.cpp symlink target: {entry.name}")
    for name in ("llama-server", "libggml-cuda.so", "libcudart.so.12"):
        if not (libraries / name).is_file():
            raise ValueError(f"Required llama.cpp release file missing: {name}")
    binary = target / "bin" / "llama-server"
    binary.parent.mkdir()
    binary.write_text(
        '#!/bin/sh\nexport LD_LIBRARY_PATH="/opt/llama/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\n'
        'exec /opt/llama/lib/llama-server "$@"\n',
        encoding="utf-8",
    )
    binary.chmod(0o755)


if __name__ == "__main__":
    release = json.loads(Path("/tmp/llama-release.json").read_bytes())
    install(release, Path("/opt/llama"))
