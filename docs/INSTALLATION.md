# Установка

## Требования

| | Минимум |
| --- | --- |
| Система | Windows 10/11 x64 или Linux x86_64 с glibc 2.39 и новее (для готовой сборки) |
| Память | 4 ГБ, для MediaPipe свободно не меньше 1 ГБ |
| Диск | 1 ГБ |
| Камера | любая веб-камера, желательно 720p и 30 кадров в секунду |

Видеокарта не нужна.

## Готовая сборка

**Windows.** Запустите `AI-Coach-1.2.0-setup.exe` или распакуйте `AI-Coach-1.2.0-windows-x64-portable.zip` и откройте
`AI-Coach.exe`. Сборка не подписана,
SmartScreen предложит «Подробнее → Выполнить в любом случае». Перед этим сверьте SHA-256 из `SHA256SUMS`.

**Linux.** Распакуйте `AI-Coach-1.2.0-linux-x86_64.tar.gz` и запустите `./AI-Coach/AI-Coach`. Нужны библиотеки
`libegl1 libgl1 libgles2 libxcb-cursor0`.

В той же папке лежит `ai-coach-cli` — командная строка.

**Телефоны и веб.** См. [WEB_ANDROID.md](WEB_ANDROID.md).

## Из исходного кода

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

## Модель

Без модели работают демонстрация, история и исследования на записях поз. Для камеры и видео загрузите её на экране
«Настройки → Модели» или командой `ai-coach models download pose_landmarker_lite`. Для компьютера без интернета
скачайте файл на другом компьютере и положите в каталог, указанный в «Настройках».

## Проверка и удаление

`ai-coach doctor` показывает версии, модель, камеру и базу. Для удаления удалите папку программы и каталог данных.
