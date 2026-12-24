"""Достаёт снимки экрана из журнала проверки: python scripts/ci_shots.py ЖУРНАЛ ПАПКА."""

from __future__ import annotations

import base64
import re
import sys
from pathlib import Path


def main(log: str, folder: str) -> None:
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    name, parts = "", []
    for line in Path(log).read_text(encoding="utf-8", errors="replace").splitlines():
        line = re.sub(r"^\S+Z ", "", line).strip()
        if line.startswith("SHOT-BEGIN "):
            name, parts = line.removeprefix("SHOT-BEGIN "), []
        elif line == "SHOT-END" and name:
            (out / f"{name}.jpg").write_bytes(base64.b64decode("".join(parts)))
            print(name)
            name = ""
        elif name:
            parts.append(line)


if __name__ == "__main__":
    main(*sys.argv[1:3])
