#!/usr/bin/env bash
# Сборка исследовательской программы AI-Coach (Python) для Linux x86_64. Запуск из любого каталога: scripts/build_linux.sh
set -euo pipefail
cd "$(dirname "$0")/.."

py=.venv-build/bin/python
[ -x "$py" ] || python3.12 -m venv .venv-build
"$py" -m pip install --quiet -c requirements.lock ".[build,movenet]"
"$py" -m PyInstaller packaging/ai-coach.spec --noconfirm

# Готовая программа запускается без среды разработки во временном каталоге данных.
data=$(mktemp -d)
trap 'rm -rf "$data"' EXIT
dist/AI-Coach/ai-coach-cli --data-dir "$data" demo squat.normal --save
dist/AI-Coach/ai-coach-cli --data-dir "$data" export last --format html -o "$data/report.html"

version=$("$py" -c "import ai_coach; print(ai_coach.__version__)")
tar -C dist -czf "dist/AI-Coach-Lab-$version-linux-x86_64.tar.gz" AI-Coach
(cd dist && sha256sum "AI-Coach-Lab-$version-linux-x86_64.tar.gz")
