<p align="center"><img src="assets/logo.svg" width="96" alt="Логотип AI-Coach"></p>

# AI-Coach

Приложение смотрит на упражнение через камеру или видео, считает повторения и объясняет замечания числами. Есть
программа для Windows и Linux, веб-версия и приложения для Android и iPhone. Видео не покидает устройство.

![Разбор видео: скелет, лента повторений и итог](docs/images/motion.png)

## Возможности

- **Двенадцать упражнений**: приседания, отжимания, выпады, планка, подъёмы рук в стороны и вверх, сгибание рук,
  наклоны, подъёмы коленей, Jumping Jacks, ягодичный мостик, подъёмы на носки.
- **Живая тренировка** с камеры: скелет, фаза, счёт, качество наблюдения, голосовые подсказки.
- **Разбор видео** по кадрам: графики углов, лента событий, сравнение повторений, разметка.
- **Программы тренировок**, история, аналитика, отчёты HTML, CSV, JSON и PNG.
- **Веб-версия и телефоны**: недельная цель, личные рекорды, картинка с итогом, работа без сети.
- **Помощник**: локальные правила без сети; по желанию Ollama, Mistral или OpenAI-совместимый сервер.
- **Исследования**: эксперименты с эталоном, сравнение моделей и фильтров, измерение скорости.
- Русский и английский язык, тёмная и светлая темы, командная строка.

| Живая тренировка (демонстрация) | Отчёт |
| --- | --- |
| ![Живая тренировка](docs/images/live.png) | ![Отчёт](docs/images/report.png) |
| **Аналитика** | **Исследования** |
| ![Аналитика](docs/images/analytics.png) | ![Сравнение фильтров](docs/images/lab.png) |

Снимки сделаны с работающей программы командой `python scripts/make_screenshots.py`. Человек на снимке — из ролика
архива DVIDS, отметка PUBLIC DOMAIN.

## Быстрый старт

Нужен Python 3.12.

```bash
python3.12 -m venv .venv && . .venv/bin/activate      # Windows: py -3.12 -m venv .venv; .venv\Scripts\activate
pip install -c requirements.lock .
ai-coach demo squat.normal                            # проверка без камеры и модели
ai-coach models download pose_landmarker_lite         # модель позы, 5,8 МБ
ai-coach gui
```

Готовые сборки и подробности: [INSTALLATION.md](docs/INSTALLATION.md).

Веб-версия, Android и iPhone: [WEB_ANDROID.md](docs/WEB_ANDROID.md).

| Тренировка в телефоне | Итог | История |
| --- | --- | --- |
| ![Тренировка](docs/images/web-train.png) | ![Итог](docs/images/web-result.png) | ![История](docs/images/web-history.png) |

## Демонстрация

В окне: «Живая тренировка → Показать демонстрацию». Движение синтетическое и так подписано. С настоящим видео:

```bash
ai-coach analyze-video datasets/media/squat_548443.mp4 -e squat -o report.html
```

## Как это устроено

```mermaid
flowchart LR
    A[Камера, видео, запись поз] --> B[Модель позы]
    B --> C[Качество наблюдения и фильтр]
    C --> D[Углы и расстояния]
    D --> E[Автомат упражнения и правила]
    E --> F[Счёт, замечания, отчёт]
```

Python 3.12, PySide6, MediaPipe, OpenCV, NumPy, PyQtGraph, SQLite, Pydantic, HTTPX. Один алгоритм обслуживает камеру,
файлы, командную строку и исследования: [ARCHITECTURE.md](docs/ARCHITECTURE.md). Веб-версия и телефоны используют его
перенос на TypeScript, совпадение с Python проверяется тестами: [ADR 007](docs/adr/007-web-core.md).

## Что измерено

На семи роликах с разметкой, 34 повторения: precision 1,00, recall 0,97, средняя ошибка 0,14 повторения на запись.
Разметку сделала языковая модель, выборка мала, а исполнители подготовлены, поэтому это проверка работоспособности, а не
ожидаемая точность дома. Условия и ложные срабатывания: [RESEARCH_METHODOLOGY.md](docs/RESEARCH_METHODOLOGY.md).

## Тестирование

```bash
pip install -c requirements.lock -e ".[dev]"
pytest -n auto
```


## Ограничения

AI-Coach не медицинское изделие и не замена тренеру. Одна камера не даёт точных трёхмерных углов, пороги заданы как
инженерные параметры. Версия не проверялась с физической камерой и на настоящих телефонах. Полный список:
[LIMITATIONS.md](docs/LIMITATIONS.md).

## Документация

| Тема | Документы |
| --- | --- |
| Продукт | [Обзор](docs/PROJECT_OVERVIEW.md), [описание](docs/PRODUCT_SPECIFICATION.md), [обзор решений](docs/EXISTING_SOLUTIONS.md), [планы](docs/ROADMAP.md), [выпуск](docs/RELEASE_NOTES.md) |
| Использование | [Установка](docs/INSTALLATION.md), [веб, Android, iPhone](docs/WEB_ANDROID.md), [руководство](docs/USER_GUIDE.md), [приватность](docs/PRIVACY.md), [ограничения](docs/LIMITATIONS.md) |
| Алгоритмы | [Зрение](docs/COMPUTER_VISION.md), [измерения](docs/BIOMECHANICS.md), [автоматы](docs/EXERCISE_ENGINE.md), [упражнения](docs/EXERCISE_LIBRARY.md), [помощник](docs/AI_INTEGRATION.md) |
| Устройство | [Архитектура](docs/ARCHITECTURE.md), [данные](docs/DATA_MODEL.md), [хранение](docs/STORAGE.md), [интерфейс](docs/UI_UX.md), [дизайн](docs/DESIGN_SYSTEM.md), [безопасность](docs/SECURITY.md), [решения](docs/adr) |
| Проверка | [Тесты](docs/TESTING.md), [приёмка](docs/TEST_PROTOCOL.md), [скорость](docs/PERFORMANCE.md), [исследование](docs/RESEARCH_METHODOLOGY.md) |
| Разработка | [Руководство](docs/DEVELOPER_GUIDE.md), [сборка](docs/BUILD_GUIDE.md) |

## Команда

Александр Сухарев и Артём Платонов. Распределение обязанностей подтвердит команда. Код и документы
подготовлены с помощью языковой модели Claude.

## Лицензия

Все права сохранены до решения владельца, см. [LICENSE](LICENSE). Сторонние компоненты:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
