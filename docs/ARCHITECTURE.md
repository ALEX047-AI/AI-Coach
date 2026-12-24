# Архитектура

AI-Coach — модульный монолит: один процесс, одна кодовая база, строгие направления зависимостей. Серверов,
очередей и контейнеров нет, потому что программа работает на одном компьютере для одного пользователя.

## Системный контекст

```mermaid
flowchart LR
    user([Пользователь]) --> app[AI-Coach]
    cam[[Веб-камера]] --> app
    files[[Видео, фото, записи поз]] --> app
    app --> data[(Каталог данных пользователя)]
    google[Официальные адреса моделей Google] -. по нажатию кнопки .-> app
    app -. если включено .-> llm[Ollama, Mistral или OpenAI-совместимый сервер]
    app --> keyring[Хранилище ключей системы]
```

Пунктиром показаны все сетевые обращения. Без них работает всё, кроме загрузки модели и внешнего помощника.

## Компоненты

```mermaid
flowchart LR
    subgraph Представление
        ui[ui: экраны и компоненты]
        cli[cli: командная строка]
    end
    subgraph Сценарии
        container[app/container: сборка сервисов]
        session[application: AnalysisSession, экспорт, сравнение]
        workouts[workouts: программы и проведение]
        analytics[analytics: показатели]
        research[research: эксперименты]
        ai[ai: помощник и провайдеры]
    end
    subgraph Ядро
        exercises[exercises: определения, автоматы, правила]
        feedback[feedback: сообщения]
        bio[biomechanics: геометрия, измерения, фильтры]
        domain[domain: типы, модели, ошибки]
    end
    subgraph Внешний мир
        vision[vision: источники, детекторы, модели]
        storage[storage: SQLite]
        infra[infrastructure: пути, настройки, ключи, журнал]
    end
    ui --> container
    cli --> container
    container --> session & workouts & analytics & research & ai
    container --> vision & storage & infra
    session --> exercises & feedback & bio
    exercises --> bio --> domain
    feedback --> domain
    vision --> domain
    storage --> domain
```

Правила зависимостей проверяет тест `tests/unit/test_architecture.py`:

- `domain` не импортирует другие модули проекта;
- `biomechanics`, `exercises` и `feedback` не знают о Qt, OpenCV, MediaPipe, базе и сети;
- только `ui` импортирует PySide6;
- циклических импортов между пакетами верхнего уровня в ядре нет.

## Поток данных

```mermaid
flowchart TB
    src[FrameSource] -->|VideoFrame| det[PoseDetector]
    det -->|PoseFrame, сырые точки| flt[PoseFilter]
    flt -->|сглаженные точки| mea[MeasurementEngine]
    mea -->|MotionSample| eng[ExerciseEngine]
    flt --> qual[ObservationAssessor]
    mea --> qual
    qual -->|пригодность, ракурс| eng
    eng -->|повторения, события| fb[FeedbackEngine]
    fb -->|сообщения| ui[Экран]
    eng --> rec[ExerciseSession]
    rec --> db[(SQLite)]
    db --> an[Аналитика, отчёт, помощник]
```

Живая тренировка, разбор файла, командная строка и эксперименты проходят через один класс `AnalysisSession`.
Поэтому результат записи не зависит от того, где её анализировали. Это проверяет тест
`test_paths_agree`.

## Обработка видео

```mermaid
flowchart TB
    subgraph Поток захвата
        read[Чтение кадра] --> latest{{Последний кадр}}
        read --> writer[Запись файла, если разрешена]
    end
    subgraph Рабочий поток
        latest --> infer[Инференс модели]
        infer --> process[AnalysisSession.process]
        process --> update{{LiveUpdate}}
    end
    subgraph Поток интерфейса
        signal[Сигнал об обновлении] --> take[Взять последнее обновление]
        update --> take
        take --> draw[Кадр, скелет, счёт, подсказка]
    end
```

Между потоками лежит не очередь, а одна ячейка с последним кадром. Если модель не успевает, старые кадры
заменяются новыми и подсказка не отстаёт от движения. При разборе файла действует обратное правило: обрабатывается
каждый кадр, а скорость не важна.

## Последовательность живого подхода

```mermaid
sequenceDiagram
    actor U as Пользователь
    participant L as LiveScreen
    participant R as WorkoutRunner
    participant W as LiveWorker
    participant S as AnalysisSession
    participant D as SQLite
    U->>L: Начать
    L->>W: открыть камеру и модель
    W-->>L: кадры и пригодность наблюдения
    L->>R: наблюдение пригодно
    R-->>L: обратный отсчёт
    L->>W: start_session
    loop каждый кадр
        W->>S: process(pose)
        S-->>W: фаза, счёт, событие, сообщение
        W-->>L: LiveUpdate
    end
    R-->>L: цель подхода достигнута
    L->>W: end_session
    L->>D: сохранить сеанс одной транзакцией
    R-->>L: отдых или итог
```

## Обработка ошибок

Каждая ожидаемая ошибка наследует `AICoachError` и несёт четыре поля: код, техническую причину для журнала, текст
для пользователя и действие. Интерфейс показывает только последние три. Неожиданное исключение попадает в журнал,
а окно остаётся открытым.

| Код | Область |
| --- | --- |
| `AIC-CAM` | камера |
| `AIC-VID` | видеофайл или изображение |
| `AIC-MDL`, `AIC-MDL-MISSING`, `AIC-MDL-CORRUPT`, `AIC-MDL-INIT`, `AIC-MDL-RUNTIME` | модель |
| `AIC-POS` | распознавание позы |
| `AIC-ANL` | анализ |
| `AIC-DB` | база данных |
| `AIC-CFG` | настройки и пороги |
| `AIC-AI`, `AIC-AI-KEY` | помощник |
| `AIC-EXP` | экспорт |

## Решения

Основные решения записаны в [adr](adr): модульный монолит, модель позы, автоматы вместо обученного классификатора,
SQLite, локальный помощник, PySide6, перенос ядра на TypeScript, оболочки телефонов, трёхмерная часть, программа на Electron.

## Программа, веб-версия и телефоны

| Каталог | Назначение |
| --- | --- |
| `web/src/core` | перенос ядра с Python: измерения, фильтр, автоматы, правила |
| `web/src/generated` | упражнения, пороги, тексты и фигура, созданные сценариями на Python |
| `web/src/three` | фигура, движения, снаряды, площадка, прохождение; не знает об экранах и хранилище |
| `web/src/app` | тренировка, камера, полигон, план, достижения, IndexedDB |
| `web/src/ui` | экраны на Preact |
| `desktop`, `android`, `ios` | окна, которые открывают собранную веб-часть и дают ей камеру, голос и файлы |

Счёт не зависит от трёхмерной части: если WebGL недоступен, тренировка идёт как обычно. Каталог `three` загружается, только
когда на экране появляется сцена.
