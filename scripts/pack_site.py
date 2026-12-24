"""Собирает архив сайта: папка для хостинга и запуск на своём компьютере.

python scripts/pack_site.py ИМЯ_АРХИВА      (сначала соберите web/dist)
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = """AI-Coach, сайт.

Открыть на своём компьютере: дважды щёлкнуть «Запустить сайт.cmd» (нужен Python 3), откроется http://localhost:8765
Разместить в интернете: загрузить содержимое папки site на любой хостинг с HTTPS. Подробно: docs/WEB.md.
Просто открыть index.html двойным щелчком нельзя: браузер не даёт камеру файлам с диска.
"""
START = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul && (py -3 serve.py site) || (python serve.py site)
pause
"""


def main() -> None:
    name = sys.argv[1]
    site = ROOT / "web" / "dist"
    if not (site / "index.html").exists():
        sys.exit("Сначала соберите сайт: cd web && npm ci && npm run assets && npm run build")
    target = ROOT / "dist" / f"{name}.zip"
    target.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("AI-Coach-site/README.txt", README.replace("\n", "\r\n").encode("utf-8-sig"))
        z.writestr("AI-Coach-site/Запустить сайт.cmd", START.replace("\n", "\r\n"))
        z.write(ROOT / "web" / "scripts" / "serve.py", "AI-Coach-site/serve.py")
        for file in sorted(p for p in site.rglob("*") if p.is_file()):
            z.write(file, f"AI-Coach-site/site/{file.relative_to(site).as_posix()}")
    print(target)


if __name__ == "__main__":
    main()
