"""Read ``requirements.lock`` for the release build (SPEC §15.1, §15.3 step 2).

- ``parse``: one ``Entry`` per requirement (name, pin or URL, hashes, environment marker).
- ``for_platform``: the entries a target computer installs. ``pip download --platform`` evaluates markers
  against the build computer, not the target, so the build evaluates them itself and downloads with
  ``--no-deps``.
- ``offline_lock``: the lock shipped in the package. A direct URL (the spaCy model) becomes a plain pin
  with the same hashes, so ``pip install --no-index --find-links wheelhouse/<platform> --require-hashes``
  works without the internet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from packaging.markers import Marker

PLATFORMS: dict[str, dict[str, str]] = {
    # wheelhouse name -> pip --platform tag + the marker environment of that computer
    "win_amd64": {"tag": "win_amd64", "sys_platform": "win32", "platform_system": "Windows",
                  "platform_machine": "AMD64", "os_name": "nt"},
    "macosx_arm64": {"tag": "macosx_13_0_arm64", "sys_platform": "darwin", "platform_system": "Darwin",
                     "platform_machine": "arm64", "os_name": "posix"},
    "macosx_x86_64": {"tag": "macosx_13_0_x86_64", "sys_platform": "darwin", "platform_system": "Darwin",
                      "platform_machine": "x86_64", "os_name": "posix"},
    "linux_x86_64": {"tag": "manylinux2014_x86_64", "sys_platform": "linux", "platform_system": "Linux",
                     "platform_machine": "x86_64", "os_name": "posix"},
}  # fmt: skip
PYTHON = {"python_version": "3.12", "python_full_version": "3.12.0", "implementation_name": "cpython",
          "platform_python_implementation": "CPython"}  # fmt: skip
_HEAD = re.compile(
    r"^(?P<name>[A-Za-z0-9._-]+)\s*(?P<spec>==\s*\S+|@\s*\S+)\s*(?:;\s*(?P<marker>[^\\]+?))?\s*\\?$"
)
_HASH = re.compile(r"--hash=(sha256:[0-9a-f]{64})")
_URL_VERSION = re.compile(r"-(\d+(?:\.\d+)+)-py")


@dataclass
class Entry:
    name: str
    spec: str  # "==1.2.3" or "@ https://..."
    marker: str | None = None
    hashes: list[str] = field(default_factory=list)

    @property
    def url(self) -> str | None:
        return self.spec[1:].strip() if self.spec.startswith("@") else None

    def pin(self) -> str:
        if self.url is None:
            return f"{self.name}{self.spec.replace(' ', '')}"
        found = _URL_VERSION.search(self.url)
        if not found:
            raise ValueError(f"cannot read a version from the URL requirement {self.name}")
        return f"{self.name}=={found.group(1)}"

    def lines(self, offline: bool) -> list[str]:
        head = self.pin() if offline else f"{self.name} {self.spec}"
        if self.marker:
            head += f" ; {self.marker}"
        hashes = [f"    --hash={h} \\" for h in self.hashes[:-1]] + [f"    --hash={self.hashes[-1]}"]
        return [head + " \\", *hashes]


def parse(path: Path) -> list[Entry]:
    entries: list[Entry] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if not raw[0].isspace():
            m = _HEAD.match(line)
            if not m:
                raise ValueError(f"unexpected lock line: {line[:60]}")
            marker = m.group("marker").strip() if m.group("marker") else None
            entries.append(Entry(m.group("name"), m.group("spec"), marker))
        elif entries:
            entries[-1].hashes += _HASH.findall(line)
    missing = [e.name for e in entries if not e.hashes]
    if missing:
        raise ValueError(f"lock entries without hashes: {missing}")
    return entries


def for_platform(entries: list[Entry], platform: str) -> list[Entry]:
    env = {**PYTHON, **{k: v for k, v in PLATFORMS[platform].items() if k != "tag"}}
    return [e for e in entries if e.marker is None or Marker(e.marker).evaluate(env)]


def write(entries: list[Entry], path: Path, offline: bool, header: str) -> Path:
    out = [f"# {header}"]
    for e in entries:
        out += e.lines(offline)
    path.write_bytes(("\n".join(out) + "\n").encode("utf-8"))
    return path


def offline_lock(entries: list[Entry], path: Path) -> Path:
    header = "requirements.lock for offline install (direct URLs pinned; same hashes as the source lock)"
    return write(entries, path, True, header)
