"""Файлы значка приложения из единственного источника — LOGO в ai_coach.ui.icons.

Запуск: python scripts/make_icons.py
"""

import os
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtWidgets import QApplication

from ai_coach.ui.icons import LOGO, render

OUT = Path(__file__).resolve().parents[1] / "packaging"
SIZES = (16, 24, 32, 48, 64, 128, 256)


def png(size: int) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    render(LOGO, size, 1.0).save(buffer, "PNG")
    return bytes(buffer.data().data())


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv)
    (OUT / "ai-coach.svg").write_text(LOGO + "\n", encoding="utf-8")
    (OUT / "ai-coach.png").write_bytes(png(256))
    images = [png(s) for s in SIZES]
    head, body, offset = struct.pack("<HHH", 0, 1, len(SIZES)), b"", 6 + 16 * len(SIZES)
    for size, data in zip(SIZES, images, strict=True):
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    (OUT / "ai-coach.ico").write_bytes(head + body)
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
