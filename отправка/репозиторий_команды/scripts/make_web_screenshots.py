"""Снимки программы для документов: python scripts/make_web_screenshots.py ПАПКА [chromium]. Нужна сборка web/dist.

История на снимках примерная: её создаёт этот сценарий, к результатам испытаний она не относится.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
BASE = "http://localhost:4321/"
SEED = (Path(__file__).parent / "web_screenshots_seed.js").read_text(encoding="utf-8")
FLAGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
SETTINGS = """localStorage.setItem("ai-coach.settings", '{"theme":"dark","welcomed":true}')"""
#: Имя снимка, адрес, кнопки, которые нужно нажать, и ожидание перед снимком в секундах.
DESKTOP = [
    ("app-home", "home", [], 3),
    ("app-body", "exercise/squat", ["Разобрать"], 3),
    ("app-arena", "course/ready-obstacles", [], 3),
    ("app-run", "run/ready-room", ["Посмотреть демонстрацию"], 12),
    ("app-progress", "history", [], 2),
]
PHONE = [
    ("phone-home", "home", [], 3),
    ("phone-train", "train/squat", ["Посмотреть демонстрацию"], 9),
    ("phone-body", "exercise/push_up", ["Разобрать"], 3),
    ("phone-arena", "course/ready-obstacles", [], 3),
]


def shoot(page: Page, out: Path, shots: list[tuple[str, str, list[str], int]]) -> None:
    page.goto(f"{BASE}#/help")
    page.evaluate(SEED)
    for name, address, buttons, seconds in shots:
        page.goto(f"{BASE}#/{address}")
        for button in buttons:
            page.get_by_role("button", name=button).first.click()
        page.wait_for_timeout(seconds * 1000)
        page.screenshot(path=out / f"{name}.jpg", type="jpeg", quality=88)


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    command = ["node", "node_modules/vite/bin/vite.js", "preview", "--port", "4321", "--strictPort", "--bypass-lock"]
    server = subprocess.Popen(command, cwd=WEB, stdout=subprocess.DEVNULL)
    try:
        time.sleep(2)
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=sys.argv[2] if len(sys.argv) > 2 else None, args=FLAGS)
            for size, scale, shots in (((1360, 860), 1.5, DESKTOP), ((390, 844), 2, PHONE)):
                viewport = {"width": size[0], "height": size[1]}
                page = browser.new_page(viewport=viewport, device_scale_factor=scale, locale="ru-RU")
                page.add_init_script(
                    """localStorage.setItem("ai-coach.settings", '{"theme":"dark","welcomed":true}')"""
                )
                shoot(page, out, shots)
            browser.close()
    finally:
        server.terminate()


if __name__ == "__main__":
    main()
