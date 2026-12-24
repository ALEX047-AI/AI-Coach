# Модель данных

Сохраняемые объекты описаны моделями Pydantic в `domain/models.py`: при чтении и записи проверяются типы, диапазоны и
неизвестные поля. Объекты горячего пути (точки, измерения, фазы) — неизменяемые dataclass.

## Объекты одного кадра

| Объект | Содержание |
| --- | --- |
| `VideoFrame` | изображение, номер, `media_time`, время захвата |
| `PoseFrame` | точки, размер кадра, имя детектора, время инференса |
| `MotionSample` | именованные измерения с уверенностью и статусом |
| `ObservationQuality` | пригодность, ракурс, причина |

## Сохраняемые объекты

```mermaid
erDiagram
    profiles ||--o{ workout_sessions : "проводит"
    profiles ||--o{ exercise_sessions : "выполняет"
    workout_plans ||..o{ workout_sessions : "по программе"
    workout_sessions ||--o{ exercise_sessions : "подходы"
    exercise_sessions ||--o{ repetitions : "содержит"
    exercise_sessions ||--o{ events : "содержит"
    exercise_sessions ||--o{ aggregates : "содержит"
    exercise_sessions ||--o| pose_series : "ряд поз"
    exercise_sessions {
        text id PK
        text origin
        text config_hash
        text config_values
        int frames_usable
        text detector
    }
    repetitions {
        text session_id PK
        int idx PK
        text status
        real peak_value
        real outbound_s
        real return_s
    }
    events {
        int id PK
        text code
        real media_time
        real observed
        real expected_min
        real expected_max
    }
```

Таблицы без внешних связей:

| Таблица | Ключ | Содержание |
| --- | --- | --- |
| `exercise_configs` | упражнение и профиль настроек | изменённые пороги |
| `experiments` | `id` | вид, состояние, параметры, окружение и результат опыта |
| `annotations` | `id` | разметка и источник, к которому она относится |
| `benchmarks` | `id` | сценарий и замеры |
| `video_metadata` | SHA-256 файла | частота, длительность, размер кадра, кодек |

## Происхождение данных

Поле `origin` принимает значения `camera`, `video`, `replay`, `synthetic`. История, аналитика и помощник по умолчанию
берут только `camera` и `video`. Демонстрация и повторный анализ видны, если выбрать их в фильтре.

## Сопоставимость

`config_hash` — короткий хеш всех порогов упражнения. Аналитика предупреждает, если в выборке есть сеансы с разными
порогами или моделями: разница может объясняться настройкой, а не движением.

## Форматы файлов

| Файл | Поле `schema` | Назначение |
| --- | --- | --- |
| `*.json`, `*.json.gz` | `ai-coach/pose-sequence` | запись поз для повторного анализа |
| `*.json` | `ai-coach/ground-truth` | ручная разметка, поле `annotator` обязательно |
| `*.json` | `ai-coach/session` | сеанс целиком |
| `*.json` | `ai-coach/user-data` | все данные пользователя |
| `*.csv` | — | повторения или ряд измерений, UTF-8 с BOM для Excel |
| `*.html` | — | отчёт для печати без внешних ссылок |

Разметка содержит интервалы трёх видов: `exercise` (участок упражнения), `repetition`, `event`. Эталонные измерения
записываются ключами `измерение.minimum`, `измерение.maximum`, `измерение.mean`.
