"""Снимает картинки карточек веб-версии из её же трёхмерных сцен.

Запуск: python scripts/render_previews.py [путь к Chromium]. Нужен пакет playwright.
"""

import base64
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parent.parent / "web"
PORT = "4310"


def main() -> None:
    server = subprocess.Popen(
        ["node", "node_modules/vite/bin/vite.js", "--port", PORT, "--strictPort"], cwd=WEB, stdout=subprocess.DEVNULL
    )
    try:
        time.sleep(3)
        with sync_playwright() as p:
            path = sys.argv[1] if len(sys.argv) > 1 else None
            browser = p.chromium.launch(
                executable_path=path, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
            )
            page = browser.new_page()
            page.on("pageerror", lambda e: print("Ошибка на странице:", e))
            page.goto(f"http://localhost:{PORT}/previews.html")
            page.wait_for_function("window.jobs")
            for folder, name in page.evaluate("jobs"):
                if len(sys.argv) > 2 and folder != sys.argv[2]:
                    continue
                data = page.evaluate("([a, b]) => shoot(a, b)", [folder, name])
                target = WEB / "public" / folder / f"{name}.webp"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(base64.b64decode(data.split(",")[1]))
                print(folder, name, target.stat().st_size)
            browser.close()
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
