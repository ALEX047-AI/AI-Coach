# Установка

## Требования

| | Минимум |
| --- | --- |
| Система | Windows 10/11 x64 или Linux x86_64 (Ubuntu 22.04 и новее) |
| Память | 4 ГБ, для MediaPipe свободно не меньше 1 ГБ |
| Диск | 1 ГБ |
| Камера | любая веб-камера, желательно 720p и 30 кадров в секунду |

Без видеокарты всё работает, но трёхмерная графика будет менее плавной.

## Готовая сборка

**Windows.** Запустите `AI-Coach-2.0.0-setup.exe` или распакуйте `AI-Coach-2.0.0-windows-x64-portable.zip` и откройте
`AI-Coach.exe`. Сборка не подписана,
SmartScreen предложит «Подробнее → Выполнить в любом случае». Перед этим сверьте SHA-256 из `SHA256SUMS`.

**Linux.** Распакуйте `AI-Coach-2.0.0-linux-x64.tar.gz` и запустите `./AI-Coach/ai-coach`.

Модель распознавания уже внутри, интернет не нужен. Версия 1.x остаётся на месте и удаляется отдельно.

**Телефоны и веб.** См. [WEB_ANDROID.md](WEB_ANDROID.md).

## Программа из исходного кода

Нужен Node.js 22.

```bash
(cd web && npm ci && npm run assets && npm run build)
cd desktop && npm ci && node pack.js linux     # или win32; результат в dist/app
```

## Лаборатория на Python

Программа для исследований: эксперименты с эталоном, сравнение моделей и фильтров, командная строка.

Нужен Python 3.12 (поддерживаются 3.11–3.13).

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -c requirements.lock .
ai-coach gui
```

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -c requirements.lock .
ai-coach gui
```

С `uv`: `uv venv --python 3.12 && uv pip install -c requirements.lock .`

MoveNet ставится дополнительно: `pip install -c requirements.lock ".[movenet]"`.

## Модель для Лаборатории

Без модели работают демонстрация, история и исследования на записях поз. Для камеры и видео загрузите её на экране
«Настройки → Модели» или командой `ai-coach models download pose_landmarker_lite`. Для компьютера без интернета
скачайте файл на другом компьютере и положите в каталог, указанный в «Настройках».

## Проверка и удаление

`ai-coach doctor` показывает версии, модель, камеру и базу. Программа 2.0 удаляется через «Параметры → Приложения». История
остаётся в `%APPDATA%\AI-Coach` (Linux: `~/.config/AI-Coach`); удалите этот каталог, если она не нужна.
