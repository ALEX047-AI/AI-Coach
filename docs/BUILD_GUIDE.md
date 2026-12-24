# Сборка

## Программа для Windows и Linux

```bash
(cd web && npm ci && npm run assets && npm run build)
cd desktop && npm ci
node pack.js win32        # или linux; результат в dist/app
ISCC.exe /DAppVersion=2.0.0 desktop\setup.iss          # установщик, нужен Inno Setup 6
node check.js ПРОГРАММА ПАПКА_СНИМКОВ [camera.mjpeg]   # запуск, 3D, полигон, камера, данные после перезапуска
```

Окно открывает файлы веб-части с диска. Сеть страницы закрыта, разрешены камера, полноэкранный режим и запрет
гашения экрана. Собрать версию для Windows можно и в Linux.

Дальше — сборка исследовательской «Лаборатории» на Python.

## Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1 -Installer   # нужен Inno Setup 6
```

Результат: `dist\AI-Coach\`, архив `dist\AI-Coach-Lab-2.0.0-windows-x64-portable.zip`, с параметром — установщик.

## Linux

```bash
scripts/build_linux.sh
```

Сборку Linux запускайте на самой старой системе, которую хотите поддержать: программа требует glibc не старше той, на
которой собрана.

Оба сценария создают отдельное окружение по `requirements.lock`, собирают программу и запускают её: демонстрация и
экспорт отчёта. Если шаг не прошёл, сценарий останавливается.

## Устройство

`packaging/ai-coach.spec` собирает два запускаемых файла, окно и командную строку, с общими библиотеками. MediaPipe,
ресурсы и модули Qt, которые PyQtGraph загружает по имени, перечислены явно. Модели в сборку не входят.

## Состояние проверки

| Сборка | Проверено |
| --- | --- |
| Программа 2.0 | собирается и проверяется в `build.yml` в Windows Server и Ubuntu 22.04: установка, запуск, 3D, счёт с записи вместо камеры, удаление |
| Лаборатория, Linux x86_64 | собрана и запущена без среды разработки: диагностика, демонстрация, разбор видео настоящей моделью, окно |
| Windows x64 | собрана Python для Windows под Wine 11 в Linux; под Wine работают командная строка и окно, пройдены все экраны |
| Windows x64 на настоящей Windows | собрана и проверена в GitHub Actions (`build.yml`): тесты, установщик, установка, запуск окна, удаление |
| Установщик Inno Setup | собран в GitHub Actions и под Wine; установка и удаление проверены в настоящей Windows |
| Android и iPhone | собраны и проверены в эмуляторе и симуляторе (`mobile.yml`), см. [WEB_ANDROID.md](WEB_ANDROID.md) |
