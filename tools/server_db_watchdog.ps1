<#
.SYNOPSIS
    Сторож общей базы OfflineOGE для Windows Server.

.DESCRIPTION
    Раз в IntervalSeconds проверяет, не остался ли на database.db «горячий»
    журнал SQLite. Если журнал не меняется дольше StuckSeconds, значит запись
    зависла и её держит SMB-сессия. В режиме наблюдения сторож только пишет
    в журнал; с -AutoClose он закрывает SMB-хэндлы именно database.db и
    database.db-journal, чтобы сервер отпустил блокировку.

    Закрытие хэндла — крайняя мера: текущая незавершённая операция будет
    потеряна. База при этом не должна испортиться: SQLite откатит журнал при
    следующем подключении. Поэтому по умолчанию AutoClose выключен.

    Скрипт запускается на самом файловом сервере, а не на клиенте: с клиента
    чужую блокировку снять нельзя.

.PARAMETER DataPath
    Локальная папка данных на сервере, где лежат database.db и database.db-journal.

.PARAMETER AutoClose
    Разрешить принудительно закрывать SMB-хэндлы после StuckSeconds.

.PARAMETER DryRun
    Показать, что было бы закрыто, но не закрывать.

.PARAMETER Once
    Сделать одну проверку и выйти (удобно для теста и Task Scheduler).

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\server_db_watchdog.ps1 `
        -DataPath 'D:\share\OfflineOGE\fle' -Once

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File .\server_db_watchdog.ps1 `
        -DataPath 'D:\share\OfflineOGE\fle' -AutoClose -StuckSeconds 300
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$DataPath,

    [ValidateRange(5, 86400)]
    [int]$IntervalSeconds = 30,

    [ValidateRange(30, 86400)]
    [int]$StuckSeconds = 300,

    [switch]$AutoClose,
    [switch]$DryRun,
    [switch]$Once,

    [string]$LogPath = ''
)

$ErrorActionPreference = 'Stop'

if (-not $LogPath) {
    # $PSScriptRoot в Windows PowerShell 5.1 бывает пустым в блоке param.
    $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
    $LogPath = Join-Path $scriptDir 'server_db_watchdog.log'
}

$Database = Join-Path $DataPath 'database.db'
$JournalPath = "$Database-journal"
$JournalMagic = 'D9D505F920A163D7'

function Write-WatchLog {
    param([string]$Message)
    $line = '{0:yyyy-MM-dd HH:mm:ss} {1}' -f (Get-Date), $Message
    try {
        Add-Content -LiteralPath $LogPath -Value $line -Encoding UTF8
    } catch {
        # Журнал не должен ронять сторож.
    }
    Write-Host $line
}

function Get-JournalState {
    if (-not (Test-Path -LiteralPath $JournalPath -PathType Leaf)) {
        return $null
    }
    $item = Get-Item -LiteralPath $JournalPath
    $buffer = New-Object byte[] 20
    $read = 0
    try {
        $stream = [System.IO.File]::Open(
            $JournalPath,
            [System.IO.FileMode]::Open,
            [System.IO.FileAccess]::Read,
            [System.IO.FileShare]::ReadWrite
        )
        try {
            $read = $stream.Read($buffer, 0, $buffer.Length)
        } finally {
            $stream.Dispose()
        }
    } catch {
        # Файл могли удалить между Test-Path и Open — это нормально.
        return $null
    }

    $hot = $false
    if ($read -ge 20) {
        $magic = (($buffer[0..7] | ForEach-Object { $_.ToString('X2') }) -join '')
        $records =
            ([uint32]$buffer[8] -shl 24) -bor
            ([uint32]$buffer[9] -shl 16) -bor
            ([uint32]$buffer[10] -shl 8) -bor
            ([uint32]$buffer[11])
        $pages =
            ([uint32]$buffer[16] -shl 24) -bor
            ([uint32]$buffer[17] -shl 16) -bor
            ([uint32]$buffer[18] -shl 8) -bor
            ([uint32]$buffer[19])
        $hot = ($magic -eq $JournalMagic) -and ($records -gt 0) -and ($pages -gt 0)
    }

    return [pscustomobject]@{
        Hot        = $hot
        Length     = $item.Length
        Modified   = $item.LastWriteTime
        Signature  = ('{0}:{1}' -f $item.Length, $item.LastWriteTimeUtc.Ticks)
    }
}

$script:SmbAccessError = $null

function Get-NormalizedPath {
    param([string]$Path)
    if (-not $Path) { return '' }
    if ($Path.StartsWith('\??\')) { $Path = $Path.Substring(4) }
    try {
        return [System.IO.Path]::GetFullPath($Path)
    } catch {
        return $Path
    }
}

$DatabaseFull = Get-NormalizedPath $Database
$JournalFull = Get-NormalizedPath $JournalPath

function Get-DatabaseHandles {
    try {
        # Требуются права администратора; у обычного пользователя будет отказ.
        $handles = @(Get-SmbOpenFile -ErrorAction Stop | Where-Object {
            $path = Get-NormalizedPath ([string]$_.Path)
            if (-not $path) { return $false }
            # Сравниваем полный путь, а не имя: иначе можно закрыть чужой
            # database.db из резервной копии или другой шары.
            return (($path -ieq $DatabaseFull) -or ($path -ieq $JournalFull))
        })
        $script:SmbAccessError = $null
        return $handles
    } catch {
        $script:SmbAccessError = $_.Exception.Message
        return @()
    }
}

function Format-Handles {
    param($Handles)
    if (-not $Handles -or $Handles.Count -eq 0) {
        if ($script:SmbAccessError) {
            return "нет доступа к SMB-хэндлам: $script:SmbAccessError"
        }
        return 'SMB-хэндлов нет'
    }
    return (($Handles | ForEach-Object {
        $client = $_.ClientComputerName
        $user = $_.ClientUserName
        $path = Split-Path -Leaf $_.Path
        ' {0}/{1} ({2})' -f $client, $user, $path
    }) -join ';')
}

if (-not (Test-Path -LiteralPath $Database -PathType Leaf)) {
    Write-WatchLog "База не найдена: $Database"
    exit 2
}

Write-WatchLog "Старт: база=$Database, интервал=${IntervalSeconds}s, порог=${StuckSeconds}s, AutoClose=$($AutoClose.IsPresent), DryRun=$($DryRun.IsPresent)"

$stuckSince = $null
$lastSignature = ''
$lastWarningSignature = ''
$smbPermissionWarned = $false

while ($true) {
    $journalState = Get-JournalState

    if ($journalState -and $journalState.Hot) {
        if ($journalState.Signature -ne $lastSignature) {
            $lastSignature = $journalState.Signature
            # Возраст считаем от изменения журнала на сервере: если сторож
            # запустился уже после зависания, ждать ещё StuckSeconds не нужно.
            $stuckSince = if ($journalState.Modified) { $journalState.Modified } else { Get-Date }
        }

        $stuckFor = if ($stuckSince) { ((Get-Date) - $stuckSince).TotalSeconds } else { 0 }
        $handles = @(Get-DatabaseHandles)
        if ($script:SmbAccessError -and -not $smbPermissionWarned) {
            $smbPermissionWarned = $true
            Write-WatchLog "Get-SmbOpenFile недоступен: $script:SmbAccessError. Нужны права администратора; сейчас доступен только журнал."
        }

        if ($stuckFor -ge $StuckSeconds) {
            if ($lastWarningSignature -ne $journalState.Signature) {
                $lastWarningSignature = $journalState.Signature
                Write-WatchLog (
                    'ГОРЯЧИЙ журнал не меняется {0:N0} с (порог {1} с), файл {2}, размер {3} Б. Хэндлы:{4}' -f
                    $stuckFor, $StuckSeconds, $JournalPath, $journalState.Length, (Format-Handles $handles)
                )
            }

            if ($AutoClose -and $handles.Count -gt 0) {
                foreach ($handle in $handles) {
                    $client = $handle.ClientComputerName
                    $user = $handle.ClientUserName
                    $fileId = $handle.FileId
                    if ($DryRun) {
                        Write-WatchLog ("DryRun: закрыл бы хэндл {0} ({1}/{2})" -f $fileId, $client, $user)
                        continue
                    }
                    try {
                        Close-SmbOpenFile -FileId $fileId -Force -ErrorAction Stop
                        Write-WatchLog ("Закрыт SMB-хэндл {0} ({1}/{2})" -f $fileId, $client, $user)
                    } catch {
                        Write-WatchLog ("Не удалось закрыть хэндл {0} ({1}/{2}): {3}" -f $fileId, $client, $user, $_.Exception.Message)
                    }
                }

                if (-not $DryRun) {
                    Start-Sleep -Seconds 2
                    $after = Get-JournalState
                    if ($after -and $after.Hot) {
                        Write-WatchLog 'После закрытия хэндлов журнал всё ещё горячий — возможно, держит локальный процесс сервера.'
                    } else {
                        Write-WatchLog 'После закрытия хэндлов горячий журнал исчез (или стал безопасным остатком).'
                    }
                }
            }
        }
    } else {
        $stuckSince = $null
        $lastSignature = ''
        $lastWarningSignature = ''
    }

    if ($Once) {
        break
    }
    Start-Sleep -Seconds $IntervalSeconds
}

exit 0
