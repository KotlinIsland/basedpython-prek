# /// script
# requires-python = ">=3.12"
# dependencies = ["packaging==25.0"]
# ///
"""mirror each new basedpython release on pypi as a commit `mirror: X` and a tag `vX`

every pin of the basedpython version moves together, and the `uv` pin follows the latest uv
released before that basedpython release. the script reads the current version from the pins
themselves, and refuses to run if one is missing or they disagree

    uv run mirror.py                        # commit and tag every newer release, oldest first
    uv run mirror.py --version 0.0.9        # commit and tag just that release
    uv run mirror.py --dry-run              # print what each newer release would change
    uv run mirror.py --dry-run --version X  # print what X would change, X need not exist

nothing is pushed: when `GITHUB_OUTPUT` is set, the tags to push are written to it
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from packaging.version import Version

ROOT = Path(__file__).parent


@dataclass(frozen=True)
class Pin:
    """one place a version is written, as a pattern whose `version` group is the version"""

    path: str
    pattern: re.Pattern[str]

    def find(self, contents: dict[str, str]) -> re.Match[str]:
        matches = list(self.pattern.finditer(contents[self.path]))
        if len(matches) != 1:
            raise SystemExit(
                f"error: {self.path} has {len(matches)} matches for `{self.pattern.pattern}`, "
                "where it should have exactly one"
            )
        return matches[0]

    def replace(self, contents: dict[str, str], version: Version) -> None:
        self.find(contents)
        contents[self.path] = self.pattern.sub(
            lambda m: f"{m['before']}{version}{m['after']}", contents[self.path]
        )


def pin(path: str, before: str, after: str) -> Pin:
    return Pin(
        path,
        re.compile(rf"(?P<before>{before})(?P<version>[^\s\"]+)(?P<after>{after})", re.MULTILINE),
    )


BASEDPYTHON_PINS = (
    pin("pyproject.toml", r'^version = "', '"'),
    pin("pyproject.toml", r'"basedpython==', '"'),
    pin(".pre-commit-hooks.yaml", r"--with basedpython==", r"\s"),
    pin("README.md", r'rev = "v', '"'),
)
UV_PIN = pin("pyproject.toml", r'"uv==', '"')
PATHS = tuple(dict.fromkeys(p.path for p in (*BASEDPYTHON_PINS, UV_PIN)))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--version", type=Version, help="mirror only this basedpython release")
    parser.add_argument("--dry-run", action="store_true", help="print the changes, touch nothing")
    args = parser.parse_args()

    contents = {path: (ROOT / path).read_text() for path in PATHS}
    current = current_version(contents)
    UV_PIN.find(contents)

    basedpython_releases = get_releases("basedpython")
    if args.version is None:
        targets = sorted(v for v in basedpython_releases if v > current and not v.is_prerelease)
    elif args.version <= current:
        raise SystemExit(f"error: {args.version} is not newer than the current {current}")
    elif args.version not in basedpython_releases and not args.dry_run:
        raise SystemExit(f"error: basedpython {args.version} is not on pypi")
    else:
        targets = [args.version]

    if not targets:
        print(f"basedpython {current} is the latest release, nothing to mirror")
        return

    existing = subprocess.run(
        ["git", "tag", "--list", *(f"v{v}" for v in targets)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    if existing and not args.dry_run:
        raise SystemExit(f"error: these tags already exist: {', '.join(existing)}")

    uv_releases = get_releases("uv")
    for version in targets:
        # a version only a dry run knows of has not been released yet, so any uv release precedes it
        released_at = basedpython_releases.get(version, datetime.now(UTC))
        uv_version = max(v for v, at in uv_releases.items() if at <= released_at)
        before = dict(contents)
        for p in BASEDPYTHON_PINS:
            p.replace(contents, version)
        UV_PIN.replace(contents, uv_version)
        if current_version(contents) != version:
            raise SystemExit(f"error: the pins did not all move to {version}")

        if args.dry_run:
            print(f"# mirror: {version} (uv {uv_version})")
            for path in PATHS:
                sys.stdout.writelines(
                    difflib.unified_diff(
                        before[path].splitlines(keepends=True),
                        contents[path].splitlines(keepends=True),
                        f"a/{path}",
                        f"b/{path}",
                    )
                )
            continue

        for path in PATHS:
            (ROOT / path).write_text(contents[path])
        git("add", "--", *PATHS)
        git("commit", "--message", f"mirror: {version}")
        git("tag", f"v{version}")

    if not args.dry_run and (output := os.environ.get("GITHUB_OUTPUT")):
        with open(output, "a") as f:
            print(f"tag_refs={' '.join(f'refs/tags/v{v}' for v in targets)}", file=f)


def current_version(contents: dict[str, str]) -> Version:
    """the basedpython version every pin names, refusing pins that disagree"""
    found = [(p.path, p.find(contents)) for p in BASEDPYTHON_PINS]
    if len({m["version"] for _, m in found}) != 1:
        listing = "\n".join(f"  {path}: {m[0].strip()}" for path, m in found)
        raise SystemExit(f"error: the basedpython pins disagree:\n{listing}")
    return Version(found[0][1]["version"])


def get_releases(package: str) -> dict[Version, datetime]:
    """every release of `package` on pypi with a file that is not yanked, and its first upload"""
    with urllib.request.urlopen(f"https://pypi.org/pypi/{package}/json", timeout=30) as response:
        releases = json.load(response)["releases"]
    return {
        Version(version): min(datetime.fromisoformat(f["upload_time_iso_8601"]) for f in files)
        for version, all_files in releases.items()
        if (files := [f for f in all_files if not f["yanked"]])
    }


def git(*args: str) -> None:
    subprocess.run(["git", *args], cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
