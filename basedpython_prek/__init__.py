"""run `buff` and `by` from the basedpython release this hook repository pins

the first run downloads the release archive for the platform from the basedpython github
release, checks it against the checksum pinned in `_release.py`, and unpacks it into the hook's
own environment, where later runs find it
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from basedpython_prek._release import REPOSITORY, SHA256, VERSION

# `platform.machine()` spellings, per system, of each architecture a release builds for
_ARCHITECTURES = {
    "x86_64": "x86_64",
    "amd64": "x86_64",
    "aarch64": "aarch64",
    "arm64": "aarch64",
    "i386": "i686",
    "i686": "i686",
    "x86": "i686",
    "armv7l": "armv7",
    "armv8l": "armv7",
    "armv6l": "arm",
    "ppc64le": "powerpc64le",
    "riscv64": "riscv64gc",
    "s390x": "s390x",
}


def buff() -> None:
    _exec(_executable("buff"), sys.argv[1:])


def by() -> None:
    _exec(_executable("by"), sys.argv[1:])


def by_check() -> None:
    # prek runs a hook with the hook's own environment activated, and `by` would resolve
    # imports against that one. `uv run` syncs the project's environment and runs `by` in it
    from uv import find_uv_bin

    _exec(find_uv_bin(), ["run", "--quiet", "--", str(_executable("by")), "check", *sys.argv[1:]])


def _exec(program: str | Path, args: list[str]) -> None:
    if os.name == "nt":
        # windows has no exec: a replaced process would detach from the console prek waits on
        sys.exit(subprocess.call([str(program), *args]))
    os.execv(program, [str(program), *args])


def _executable(name: str) -> Path:
    """the path of `name` from the pinned release, downloading the release on first use"""
    archive = _archive_name()
    exe = f"{name}.exe" if archive.endswith(".zip") else name
    home = Path(sys.prefix) / "share" / "basedpython-prek" / VERSION
    unpacked = home / archive.split(".", 1)[0]
    if not unpacked.is_dir():
        _install(archive, home, unpacked)
    found = [path for path in unpacked.rglob(exe) if path.is_file()]
    if len(found) != 1:
        sys.exit(f"basedpython-prek: {unpacked} has {len(found)} files named `{exe}`, not one")
    return found[0]


def _archive_name() -> str:
    system = platform.system()
    machine = platform.machine()
    arch = _ARCHITECTURES.get(machine.lower())
    if system == "Darwin":
        target = f"{arch}-apple-darwin"
    elif system == "Windows":
        target = f"{arch}-pc-windows-msvc"
    elif system == "Linux":
        abi = "eabihf" if arch in ("armv7", "arm") else ""
        libc = "gnu" if platform.libc_ver()[0] == "glibc" else "musl"
        target = f"{arch}-unknown-linux-{libc}{abi}"
    else:
        target = None
    if arch is not None and target is not None:
        extension = "zip" if system == "Windows" else "tar.gz"
        archive = f"basedpython-{target}.{extension}"
        if archive in SHA256:
            return archive
    sys.exit(
        f"basedpython-prek: basedpython {VERSION} has no build for {system} on {machine}"
        f"{' with musl' if system == 'Linux' and platform.libc_ver()[0] != 'glibc' else ''}. "
        f"the builds it has are listed at https://github.com/{REPOSITORY}/releases/tag/{VERSION}"
    )


def _install(archive: str, home: Path, unpacked: Path) -> None:
    url = f"https://github.com/{REPOSITORY}/releases/download/{VERSION}/{archive}"
    print(f"basedpython-prek: downloading {url}", file=sys.stderr)
    home.mkdir(parents=True, exist_ok=True)
    # several hooks can start at once, each downloading on its own: each unpacks into a
    # directory of its own and renames it into place, and one that finds it there already
    # leaves the other's
    with tempfile.TemporaryDirectory(dir=home) as scratch:
        downloaded = Path(scratch) / archive
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=60) as response, downloaded.open("wb") as f:
                while chunk := response.read(1 << 20):
                    digest.update(chunk)
                    f.write(chunk)
        except OSError as error:
            sys.exit(f"basedpython-prek: could not download {url}: {error}")
        if digest.hexdigest() != SHA256[archive]:
            sys.exit(
                f"basedpython-prek: {url} has sha256 {digest.hexdigest()}, "
                f"where basedpython {VERSION} has {SHA256[archive]}"
            )
        staged = Path(scratch) / "unpacked"
        if archive.endswith(".zip"):
            with zipfile.ZipFile(downloaded) as zf:
                zf.extractall(staged)
        else:
            with tarfile.open(downloaded) as tf:
                if hasattr(tarfile, "data_filter"):
                    tf.extractall(staged, filter="data")
                else:
                    tf.extractall(staged)
        try:
            staged.rename(unpacked)
        except OSError:
            if not unpacked.is_dir():
                raise
            shutil.rmtree(staged, ignore_errors=True)
