# Сторонние компоненты

Версии относятся к окружению, в котором проверялась версия 2.0.0. Полные тексты лицензий лежат в каталогах
`*.dist-info` установленных пакетов; в готовой сборке это `_internal/*.dist-info`.

| Компонент | Версия | Лицензия | Назначение |
| --- | --- | --- | --- |
| Qt и PySide6 Essentials | 6.12.1 | LGPL-3.0 | интерфейс; библиотеки подключаются динамически |
| MediaPipe | 1.5.0 | Apache-2.0 | распознавание позы |
| OpenCV (opencv-contrib-python) | 5.1.0 | Apache-2.0; FFmpeg внутри пакета — LGPL-2.1 | камера, видео, изображения |
| NumPy | 2.5.5 | BSD-3-Clause и совместимые | вычисления |
| pyqtgraph | 0.14.0 | MIT | графики |
| Pydantic | 2.14.4 | MIT | проверка данных |
| HTTPX | 0.29.0 | BSD-3-Clause | запросы к AI-провайдерам, загрузка моделей |
| keyring | 25.7.0 | MIT | хранение ключей |
| platformdirs | 4.16.0 | MIT | пользовательские каталоги |
| psutil | 7.2.2 | BSD-3-Clause | сведения о компьютере, память |
| AI Edge LiteRT (необязательно) | 2.5.0 | Apache-2.0 | запуск MoveNet для сравнения |
| Inter | 4 | SIL Open Font License 1.1 | шрифт интерфейса, текст в `resources/fonts/OFL.txt` |

## Веб-версия, программа для Windows и Linux, Android и iPhone

| Компонент | Версия | Лицензия | Назначение |
| --- | --- | --- | --- |
| MediaPipe Tasks Vision | 1.5.0 | Apache-2.0 | распознавание позы в браузере, текст в `vision/MEDIAPIPE_LICENSE.txt` |
| Preact | 11.3.0 | MIT | интерфейс |
| three.js | 0.188.0 | MIT | трёхмерная графика |
| Electron (в нём Chromium и Node.js) | 45.8.2 | MIT и другие, полный список в `LICENSES.chromium.html` | окно программы для Windows и Linux |
| MakeHuman: сетка тела, скелет, веса и цели | данные из `makehuman/data` | CC0 1.0 | основа трёхмерной фигуры `body.bin`; код MakeHuman не используется |
| AndroidX WebKit | 1.18.0 | Apache-2.0 | открытие файлов приложения в WebView |

TypeScript, Vite, Vitest, Playwright, axe-core и @electron/packager нужны только для сборки и проверок.

## Модели

Файлы моделей в репозиторий не входят. В сборку веб-версии и APK они включены (Pose Landmarker, Apache-2.0).
Настольная программа загружает их по нажатию кнопки с официальных
адресов Google и сверяет SHA-256. Источники и суммы приведены в `models/README.md`.

## Видео и данные

Видео `datasets/media/squat_548443.mp4` и позы в `datasets/real_poses` получены из роликов DVIDS с отметкой
PUBLIC DOMAIN. Ссылки приведены в `datasets/README.md`. Использование этих материалов не означает одобрения
со стороны Министерства обороны США.
