# Модели распознавания позы

Файлы моделей в Git не хранятся. Их загружает приложение («Настройки → Модели») или команда:

```bash
ai-coach models download pose_landmarker_lite
ai-coach models list
```

| Идентификатор | Источник | Точек | Размер, байт | SHA-256 |
| --- | --- | --- | --- | --- |
| `pose_landmarker_lite` | [Google, Pose Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker) | 33 | 5 777 746 | `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a` |
| `pose_landmarker_full` | то же | 33 | 9 398 198 | `5134a3aad27a58b93da0088d431f366da362b44e3ccfbe3462b3827a839011b1` |
| `pose_landmarker_heavy` | то же | 33 | 30 664 242 | `64437af838a65d18e5ba7a0d39b465540069bc8aae8308de3e318aad31fcbc7b` |
| `movenet_lightning` | [Google, MoveNet](https://www.kaggle.com/models/google/movenet) | 17 | 4 758 512 | `0fac2226112d0371903ca86e3853cec24ef603a0b2f96f589b180f0ebdd135ab` |

Google не публикует контрольные суммы этих файлов. Суммы вычислены при первой загрузке с официальных
адресов и закреплены в коде: файл с другой суммой не используется. Лицензия всех моделей: Apache-2.0.

Файлы лежат в каталоге данных пользователя, путь показывает `ai-coach doctor`. Для MoveNet нужно
дополнение: `pip install "ai-coach[movenet]"`.
