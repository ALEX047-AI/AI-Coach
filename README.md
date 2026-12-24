<p align="center"><img src="assets/logo.svg" width="96" alt="Логотип AI-Coach"></p>

# AI-Coach

Тренер, который видит движение: камера считает повторения и объясняет замечания числами, трёхмерный человек показывает
упражнение со всех сторон, а тренировку можно построить как полосу препятствий. Одна программа для Windows, Linux,
браузера, Android и iPhone. Видео не покидает устройство.

![Упражнение: трёхмерный человек, разобранный на части, и работающие мышцы](docs/images/app-body.jpg)

## Возможности

- **Счёт с камеры**: двенадцать упражнений, фаза движения, одна подсказка с измеренным значением и порогом, голос.
- **3D-человек**: вращение, замедление, разборка на 35 частей, работающие мышцы, угол в суставе.
- **Полигон**: 17 видов снарядов и станций со своими размерами, цветом и упражнением; покрытие, свет, маршрут, проверка
  расстояний, пять готовых трасс, сохранение в файл.
- **Прохождение**: фигура бежит по вашей трассе, на станциях повторения считает камера.
- **Двойник и повтор**: фигура повторяет ваше движение во время подхода и в отчёте.
- **План и прогресс**: личный план на неделю, карта нагрузки, календарь, рекорды, достижения.
- **Видеофайл**: счёт и график по готовой записи.
- Русский и английский язык, тёмная и светлая темы, работа без интернета.

| Полигон | Прохождение |
| --- | --- |
| ![Редактор полигона](docs/images/app-arena.jpg) | ![Станция полигона](docs/images/app-run.jpg) |
| **Главная** | **Прогресс** |
| ![Главный экран](docs/images/app-home.jpg) | ![Карта нагрузки и календарь](docs/images/app-progress.jpg) |

| Телефон: главная | Подход | Разборка | Полигон |
| --- | --- | --- | --- |
| ![Главная](docs/images/phone-home.jpg) | ![Подход](docs/images/phone-train.jpg) | ![Разборка](docs/images/phone-body.jpg) | ![Полигон](docs/images/phone-arena.jpg) |

Снимки сделаны с работающей программы командой `python scripts/make_web_screenshots.py`. История на них примерная.

## Быстрый старт

Готовые сборки и подробности: [INSTALLATION.md](docs/INSTALLATION.md). Из исходного кода нужен Node.js 22:

```bash
cd web && npm ci && npm run assets && npm run build
npm run preview                    # http://localhost:4173, камера не обязательна
```

Без камеры нажмите «Посмотреть демонстрацию»: движение синтетическое и так подписано.

### Лаборатория на Python

Исследовательская часть проекта: описания упражнений и пороги, эксперименты с эталоном, сравнение моделей и фильтров,
командная строка и своё окно.

```bash
python3.12 -m venv .venv && . .venv/bin/activate      # Windows: py -3.12 -m venv .venv; .venv\Scripts\activate
pip install -c requirements.lock .
ai-coach analyze-video datasets/media/squat_548443.mp4 -e squat -o report.html   # модель: ai-coach models download pose_landmarker_lite
ai-coach gui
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

Программа написана на TypeScript с Preact, three.js и MediaPipe; для компьютера её открывает Electron, для телефонов —
небольшие оболочки на Java и Swift. Пороги и правила приходят из Лаборатории на Python, совпадение расчётов проверяется
тестами: [ARCHITECTURE.md](docs/ARCHITECTURE.md), [ADR 007](docs/adr/007-web-core.md).

## Что измерено

На семи роликах с разметкой, 34 повторения: precision 1,00, recall 0,97, средняя ошибка 0,14 повторения на запись.
Разметку сделала языковая модель, выборка мала, а исполнители подготовлены, поэтому это проверка работоспособности, а не
ожидаемая точность дома. Условия и ложные срабатывания: [RESEARCH_METHODOLOGY.md](docs/RESEARCH_METHODOLOGY.md).

## Тестирование

```bash
(cd web && npm test && npm run e2e)
pip install -c requirements.lock -e ".[dev]" && pytest -n auto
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
