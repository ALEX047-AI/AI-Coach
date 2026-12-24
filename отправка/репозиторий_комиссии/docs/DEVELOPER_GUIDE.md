# Руководство разработчика

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -c requirements.lock -e ".[dev,movenet]"
ai-coach --data-dir /tmp/ai-coach demo squat.normal
pytest -n auto && ruff check . && mypy
```

Устройство системы описано в [ARCHITECTURE.md](ARCHITECTURE.md). Направление зависимостей проверяет
`tests/unit/test_architecture.py`.

## Добавить упражнение

1. Опишите `ExerciseDefinition` в `exercises/library.py`: точки, ракурсы, измерения, пороги с допустимыми пределами,
   автомат, правила, подготовку, ограничения.
2. Если нужно новое измерение, добавьте функцию в `biomechanics/measurements.py` с единицей и подписью.
3. Опишите движение синтетической модели в `synthetic/body.py` и сценарии в `synthetic/scenarios.py` с ожидаемым
   ответом, рассчитанным вручную.
4. Добавьте тексты событий в `feedback/catalog.py` и переводы в `resources/i18n/en.json`.
5. Обновите документ: `python scripts/build_exercise_docs.py`.

Тесты перебирают библиотеку сами и потребуют все обязательные сценарии.

## Другие точки расширения

| Что | Где |
| --- | --- |
| Детектор позы | класс `PoseDetector` в `vision/detectors.py`, запись в `vision/models.py` |
| Источник кадров | протокол `FrameSource` в `vision/sources.py` |
| AI-провайдер | `AIProvider` в `ai/base.py`, выбор в `ai/service.py` |
| Миграция базы | новая запись в конце списка миграций `storage/database.py` |
| Экран | наследник базового экрана в `ui/screens`, регистрация в `ui/main_window.py` |

## Правила кода

- Тексты интерфейса пишутся по-русски через `tr("…")`; английский добавляется в таблицу, тест найдёт пропуск.
- Долгая работа идёт в потоке через `ui/workers.py`, виджеты меняются только из главного потока.
- Ошибка пользователю — наследник `AICoachError` с кодом, понятным текстом и действием.
- Отсутствующее измерение — `None` со статусом, не ноль.
- Коммиты: `feat(область): что изменилось`, на русском языке.
