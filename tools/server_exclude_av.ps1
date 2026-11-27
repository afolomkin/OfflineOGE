# Исключения Microsoft Defender для папки данных OfflineOGE.
#
# Запускать НА ФАЙЛОВОМ СЕРВЕРЕ (SCHOOL-SERVER) от имени администратора.
# Папка данных — это та, где лежат database.db, drafts.db, locks, update:
# на сервере у неё свой локальный путь (например, D:\vs\output\start\_internal\fle),
# а не Y:\..., потому что Y: — это сетевой диск на клиенте.
#
#   powershell -ExecutionPolicy Bypass -File server_exclude_av.ps1 `
#       -Path 'D:\vs\output\start\_internal\fle'
#
# Проверить, что исключения применились:
#   Get-MpPreference | Select-Object -ExpandProperty ExclusionPath
#
# Зачем: антивирус проверяет каждый файл, который SQLite открывает и
# переписывает на шаре (database.db, -journal). На 100-Мбитной сети это
# добавляет секунды к commit, из-за чего замок записи выглядит зависшим.
# Исключение не отключает защиту: остальные папки сканируются как обычно.

param(
    [Parameter(Mandatory = $true)]
    [string[]] $Path,

    # Дополнительно исключить сам процесс программы и её папку на клиентах,
    # если скрипт запускают и там (необязательно).
    [string[]] $Process = @(),

    [switch] $WhatIfOnly
)

$ErrorActionPreference = 'Stop'

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Нужны права администратора: запустите PowerShell «от имени администратора».'
    }
}

Assert-Admin

if (-not (Get-Command Get-MpPreference -ErrorAction SilentlyContinue)) {
    throw 'Microsoft Defender не найден. Если на сервере другой антивирус, добавьте папку в его исключения вручную.'
}

foreach ($folder in $Path) {
    if (-not (Test-Path -LiteralPath $folder)) {
        throw "Папка не найдена: $folder. Укажите локальный путь на сервере, а не сетевой диск Y:."
    }
    $full = (Resolve-Path -LiteralPath $folder).Path
    if ($WhatIfOnly) {
        Write-Host "[what-if] Add-MpPreference -ExclusionPath '$full'"
    } else {
        Add-MpPreference -ExclusionPath $full
        Write-Host "Исключение добавлено: $full"
    }
}

foreach ($name in $Process) {
    if ($WhatIfOnly) {
        Write-Host "[what-if] Add-MpPreference -ExclusionProcess '$name'"
    } else {
        Add-MpPreference -ExclusionProcess $name
        Write-Host "Исключён процесс: $name"
    }
}

Write-Host ''
Write-Host 'Текущие исключения путей:'
(Get-MpPreference).ExclusionPath | ForEach-Object { Write-Host "  $_" }
