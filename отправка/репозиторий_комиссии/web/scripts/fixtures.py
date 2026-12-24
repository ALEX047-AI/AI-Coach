"""Готовит записи для браузерных проверок: поток «камеры» MJPEG и файл WebM из открытого ролика.

Chromium из Playwright не читает H.264, поэтому исходный MP4 перекодируется локально.
    python web/scripts/fixtures.py РОЛИК.mp4 ПАПКА [ffmpeg]
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import cv2


def main() -> None:
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    capture = cv2.VideoCapture(str(source))
    fps = capture.get(cv2.CAP_PROP_FPS)
    mjpeg = out / "camera.mjpeg"
    with mjpeg.open("wb") as f:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            height = round(frame.shape[0] * 640 / frame.shape[1] / 2) * 2
            small = cv2.resize(frame, (640, height), interpolation=cv2.INTER_AREA)
            f.write(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes())
    if len(sys.argv) > 3:
        source = ["-f", "image2pipe", "-c:v", "mjpeg", "-r", str(fps), "-i", str(mjpeg)]
        target = ["-c:v", "libvpx", "-b:v", "2M", "-deadline", "realtime", str(out / "squat.webm")]
        subprocess.run([sys.argv[3], "-y", "-loglevel", "error", *source, *target], check=True)


if __name__ == "__main__":
    main()
