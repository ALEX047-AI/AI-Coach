# Отправка проекта AI-Coach в репозиторий от имени владельца.
# Запускается файлами «1_Отправить_команде.cmd» и «2_Отправить_комиссии.cmd».
param([Parameter(Mandatory = $true)][ValidateSet("team", "commission")][string]$Target, [string]$Url = "", [string]$Message = "", [switch]$Yes)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$names = @{ team = "команды"; commission = "комиссии" }
$tree = Join-Path $here ("репозиторий_" + $names[$Target])
$plan = Join-Path $here ("комментарии_" + $names[$Target] + ".txt")
$settingsFile = Join-Path $here "настройки.txt"
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Stop-Here([string]$text) { Write-Host ""; Write-Host $text -ForegroundColor Yellow; exit 1 }
function Git {
    # Git пишет ход работы в поток ошибок, это не ошибка: решает только код возврата.
    $ErrorActionPreference = "Continue"
    & git.exe -C $tree -c core.quotepath=off @args
    if ($LASTEXITCODE -ne 0) { Stop-Here "Git остановился на команде: git $($args[0]). Ничего не потеряно: исправьте причину из сообщения выше и запустите ещё раз." }
}
function Has-Commits {
    $ErrorActionPreference = "Continue"
    & git.exe -C $tree rev-parse -q --verify HEAD | Out-Null
    return $LASTEXITCODE -eq 0
}
function Save-Commit([string]$text) {
    $ErrorActionPreference = "Continue"
    & git.exe -C $tree diff --cached --quiet
    if ($LASTEXITCODE -eq 0) { return }
    $file = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($file, $text, $utf8)
    Git commit -q -F $file
    Remove-Item $file
    Write-Host ("  + " + ($text -split "`n")[0]) -ForegroundColor Green
}
function Read-Plan {
    $steps = @(); $step = $null
    foreach ($line in [IO.File]::ReadAllLines($plan, $utf8)) {
        if ($line.StartsWith("# ")) { $step = @{ title = $line.Substring(2).Trim(); body = @(); paths = @() }; $steps += $step }
        elseif ($line.StartsWith("+ ") -and $step) { $step.paths += $line.Substring(2).Trim() }
        elseif ($line.Trim() -and $step) { $step.body += $line.Trim() }
    }
    return ,$steps
}

if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) { Stop-Here "Сначала установите Git: https://git-scm.com/download/win , затем запустите этот файл ещё раз." }
if (-not (Test-Path $tree)) { Stop-Here "Нет папки $tree" }

$settings = [ordered]@{}
foreach ($line in [IO.File]::ReadAllLines($settingsFile, $utf8)) {
    if ($line -match '^\s*([^#=]+?)\s*=\s*(.*?)\s*$') { $settings[$Matches[1]] = $Matches[2] }
}
$urlKey = "репозиторий_" + $names[$Target]
if ($Url) { $settings[$urlKey] = $Url }
while (-not $settings[$urlKey]) {
    Write-Host "Создайте на GitHub пустой репозиторий: https://github.com/new"
    $settings[$urlKey] = (Read-Host "Вставьте адрес репозитория для $($names[$Target]) и нажмите Enter").Trim()
}
$address = $settings[$urlKey]

Write-Host ""
Write-Host "Репозиторий: $address"
Write-Host "Автор:       $($settings['имя']) <$($settings['почта'])>"

$first = -not (Test-Path (Join-Path $tree ".git"))
if ($first) {
    # Клон берёт формат хешей и то, что GitHub уже положил в репозиторий, например README.
    $copy = Join-Path ([IO.Path]::GetTempPath()) ("ai-coach-" + [Guid]::NewGuid().ToString("N"))
    $ErrorActionPreference = "Continue"
    & git.exe clone -q --no-checkout $address $copy
    $code = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($code -ne 0) { Stop-Here "Репозиторий не открылся. Проверьте адрес, доступ и интернет, затем запустите ещё раз." }
    Copy-Item (Join-Path $copy ".git") $tree -Recurse -Force
    Remove-Item $copy -Recurse -Force
    # Адрес запоминается только после удачного входа.
    $lines = foreach ($line in [IO.File]::ReadAllLines($settingsFile, $utf8)) { if ($line -match "^\s*$urlKey\s*=") { "$urlKey = $address" } else { $line } }
    [IO.File]::WriteAllLines($settingsFile, [string[]]$lines, (New-Object System.Text.UTF8Encoding($true)))
    if (Has-Commits) {
        Git reset -q
        $ErrorActionPreference = "Continue"
        & git.exe -C $tree checkout-index -a -q
        $ErrorActionPreference = "Stop"
    } else { Git symbolic-ref HEAD refs/heads/main }
}
Git config user.name $settings["имя"]
Git config user.email $settings["почта"]
Git config core.autocrlf false
Git config core.longpaths true
Git remote set-url origin $address

$sent = Join-Path $tree ".git\отправлено.txt"
if (-not (Test-Path $sent)) {
    $steps = Read-Plan
    Write-Host ""
    Write-Host "Будут созданы коммиты. Комментарии можно изменить в файле $(Split-Path -Leaf $plan):"
    $steps | ForEach-Object { Write-Host "  - $($_.title)" }
    if (-not $Yes) { Read-Host "Enter: отправить. Закройте окно, если хотите сначала изменить комментарии" | Out-Null }
    foreach ($step in $steps) {
        foreach ($path in $step.paths) { if (Test-Path (Join-Path $tree $path)) { Git add -- $path } }
        if (-not $step.paths) { Git add -A }
        foreach ($sh in @(& git.exe -C $tree diff --cached --name-only --diff-filter=A -- "*.sh")) { Git update-index --chmod=+x -- $sh }
        Save-Commit (($step.title, "", ($step.body -join "`n")) -join "`n").Trim()
    }
} else {
    Git add -A
    $ErrorActionPreference = "Continue"
    & git.exe -C $tree -c core.quotepath=off diff --cached --stat
    & git.exe -C $tree diff --cached --quiet
    $changed = $LASTEXITCODE -ne 0
    $ErrorActionPreference = "Stop"
    if ($changed) {
        while (-not $Message) { $Message = (Read-Host "Что изменилось? Напишите комментарий и нажмите Enter").Trim() }
        Save-Commit $Message
    } else { Write-Host "Новых изменений в файлах нет." }
}

Write-Host ""
Write-Host "Отправляю. Если откроется окно GitHub, войдите в свою учётную запись."
Git push -u origin HEAD
[IO.File]::WriteAllText($sent, (Get-Date -Format "dd.MM.yyyy HH:mm"), $utf8)
Write-Host ""
Write-Host "Готово: $($address -replace '\.git$', '')" -ForegroundColor Green
