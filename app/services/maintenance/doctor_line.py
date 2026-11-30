"""One line of doctor output: ``PASS|WARN|FAIL  <name>: <message>``."""

from __future__ import annotations

from dataclasses import dataclass

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


@dataclass(frozen=True)
class Line:
    level: str
    name: str
    message: str

    def __str__(self) -> str:
        return f"{self.level:<5} {self.name}: {self.message}"
