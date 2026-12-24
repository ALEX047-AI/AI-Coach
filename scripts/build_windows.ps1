# Сборка исследовательской программы AI-Coach (Python) для Windows 10/11 x64.
# Запуск из корня проекта:  powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
# Параметр -Installer дополнительно собирает установщик (нужен Inno Setup 6).
param([switch]$Installer)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

function Step($text, [scriptblock]$body) {
    Write-Host "== $text"
    & $body
    if ($LASTEXITCODE -ne 0) { throw "Шаг «$text» завершился с кодом $LASTEXITCODE" }
}

$py = ".venv-build\Scripts\python.exe"
if (-not (Test-Path $py)) { Step "Окружение" { py -3.12 -m venv .venv-build } }
Step "Зависимости" { & $py -m pip install --quiet -c requirements.lock ".[build,movenet]" }
Step "Сборка" { & $py -m PyInstaller packaging\ai-coach.spec --noconfirm }

# Готовая программа запускается без среды разработки во временном каталоге данных.
$data = Join-Path $env:TEMP "ai-coach-build-check"
Step "Проверка: демонстрация" { & dist\AI-Coach\ai-coach-cli.exe --data-dir $data demo squat.normal --save }
Step "Проверка: отчёт" { & dist\AI-Coach\ai-coach-cli.exe --data-dir $data export last --format html -o "$data\report.html" }
Remove-Item -Recurse -Force $data

$version = (Select-String -Path src\ai_coach\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
$zip = "dist\AI-Coach-Lab-$version-windows-x64-portable.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path dist\AI-Coach -DestinationPath $zip
if ($Installer) {
    $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    if (-not (Test-Path $iscc)) { throw "Inno Setup 6 не найден: $iscc" }
    Step "Установщик" { & $iscc packaging\ai-coach.iss }
}
Get-ChildItem dist -File | Get-FileHash -Algorithm SHA256 | Format-Table Hash, @{n="File";e={Split-Path $_.Path -Leaf}} -AutoSize
