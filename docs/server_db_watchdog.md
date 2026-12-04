# Сторож базы на сервере

Этот документ — для администратора файлового сервера. Он объясняет, как
включить программу, которая сама замечает зависшую блокировку `database.db`
и, если разрешено, снимает её на стороне сервера.

## Главное

Блокировку SQLite держит **файловый сервер**, а не клиент. Поэтому программа
на ученическом ПК не может снять чужую блокировку: она видит только
`database is locked`. Сторож нужно запускать **на том компьютере/сервере,
где лежит общая папка** `fle`.

Есть три уровня:

| Сервер | Что делать | Нужна ли отдельная программа |
| --- | --- | --- |
| Samba (Linux) | `deadtime = 10` (10 минут), `keepalive = 30` в `smb.conf` | Нет, это встроено |
| Windows Server | PowerShell-сторож + Планировщик заданий | Да, `tools/server_db_watchdog.ps1` |
| Linux/Samba, если `deadtime` не хватает | Bash-сторож + systemd | Да, `tools/server_db_watchdog.sh` |

Если после зависания `database.db` не отпускается даже после перезагрузки
ученического ПК, держит уже сам `smbd`. Для этого случая есть скрипт
`tools/server/offlineoge-dblock-fix` и таймер systemd — см.
[`smb_restart.md`](smb_restart.md).
Он проверяет `BEGIN IMMEDIATE` и перезапускает службу только тогда, когда
запись действительно не проходит.

Сторож **не чинит схему базы** и не заменяет обновление до 4.1.26. Он лечит
только осиротевшую блокировку SMB-сессии. Сама очередь результатов
описана в [`writer_queue.md`](writer_queue.md).

## Что делает сторож

Раз в `IntervalSeconds` (по умолчанию 30 с) он смотрит на
`database.db-journal`:

- журнала нет — всё спокойно;
- журнал горячий и **не меняется** дольше `StuckSeconds` (по умолчанию
  300 с) — значит запись зависла;
- журнал есть, но не горячий (нулевой заголовок) и **не меняется** дольше
  `StuckSeconds` — тоже подозрительно: SQLite может считать его обычным
  остатком, а SMB-хэндл всё ещё держать базу.

В режиме наблюдения сторож только пишет об этом в журнал. С
`-AutoClose` (Windows) или `AUTO_CLOSE=1` (Linux) он дополнительно:

- Windows: находит SMB-хэндлы именно `database.db` и
  `database.db-journal` и закрывает их через `Close-SmbOpenFile`;
- Samba: закрывает шару через `smbcontrol smbd close-share`.

Автозакрытие на Linux применяется только к **горячему** журналу. Застарелый
негорячий журнал сторож только показывает в логе: сначала проверьте
SMB-хэндлы вручную, чтобы не оборвать активную операцию.

После этого сервер отпускает блокировку, а SQLite при следующем
подключении откатывает горячий журнал.

## Вариант 1. Samba: встроенный deadtime (рекомендуется)

В `/etc/samba/smb.conf`, секция `[global]`:

```ini
deadtime = 10
keepalive = 30
posix locking = yes
```

Применить:

```bash
sudo testparm -s
sudo systemctl reload smbd
testparm -sv 2>/dev/null | grep -Ei 'deadtime|keepalive'
```

`deadtime` закрывает сессию, которая молчит 10 минут (значение Samba задаётся
в минутах). Активный ученик не
отключается: отсчёт идёт от последней операции. Это самый простой способ,
и отдельный сторож обычно не нужен.

## Вариант 2. Windows Server: PowerShell-сторож

Файл: `tools/server_db_watchdog.ps1`. Скопируйте его на сервер, например в
`C:\OfflineOGE\server_db_watchdog.ps1`.

`DataPath` — **локальный** путь сервера к папке `fle`, а не `Y:` с клиента:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File C:\OfflineOGE\server_db_watchdog.ps1 `
  -DataPath "D:\share\OfflineOGE\fle" -Once
```

Это одна проверка без автозакрытия. Рядом появится
`server_db_watchdog.log`. Если база свободна, будет только строка «Старт».
Если журнал горячий и старый — предупреждение с именем ПК/пользователя,
если у задачи есть права на `Get-SmbOpenFile`.

### Постоянная работа

Сначала только наблюдение:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File C:\OfflineOGE\server_db_watchdog.ps1 `
  -DataPath "D:\share\OfflineOGE\fle" `
  -IntervalSeconds 30 -StuckSeconds 300
```

Чтобы не держать окно, создайте задание от имени `SYSTEM` (PowerShell
запускать от администратора):

```powershell
$script = 'C:\OfflineOGE\server_db_watchdog.ps1'
$data   = 'D:\share\OfflineOGE\fle'

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
  -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -DataPath `"$data`" -IntervalSeconds 30 -StuckSeconds 300"

$trigger = New-ScheduledTaskTrigger -AtStartup

$principal = New-ScheduledTaskPrincipal `
  -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest

$settings = New-ScheduledTaskSettingsSet `
  -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
  -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask `
  -TaskName 'OfflineOGE DB Watchdog' `
  -Action $action -Trigger $trigger -Principal $principal `
  -Settings $settings -Force

Start-ScheduledTask -TaskName 'OfflineOGE DB Watchdog'
```

Проверить журнал:

```powershell
Get-Content C:\OfflineOGE\server_db_watchdog.log -Tail 50 -Encoding UTF8
```

`Get-SmbOpenFile` и `Close-SmbOpenFile` требуют прав администратора. Если
сторож пишет «доступ запрещён», он всё равно ведёт наблюдение по журналу,
но закрывать хэндлы не сможет — запускайте задание от `SYSTEM`.

### Включить автозакрытие

Сначала проверьте в режиме «показать, но не закрывать»:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File C:\OfflineOGE\server_db_watchdog.ps1 `
  -DataPath "D:\share\OfflineOGE\fle" `
  -AutoClose -DryRun -StuckSeconds 300 -Once
```

Если в журнале появились правильные ПК/файлы, уберите `-DryRun` и добавьте
`-AutoClose` в аргументы задания. Начните с `StuckSeconds 300` (5 минут):
слишком маленький порог закроет нормальную длинную операцию.

## Вариант 3. Linux/Samba: Bash-сторож

Файл: `tools/server_db_watchdog.sh`. Он нужен, только если `deadtime` не
решает проблему или требуется журнал/автодействие.

```bash
sudo install -m 0755 tools/server_db_watchdog.sh /usr/local/sbin/offlineoge-db-watchdog.sh
sudo DATA_PATH=/srv/share/OfflineOGE/fle ONCE=1 \
  LOG_PATH=/var/log/offlineoge-db-watchdog.log \
  /usr/local/sbin/offlineoge-db-watchdog.sh
```

По умолчанию только наблюдение. Служба systemd
`/etc/systemd/system/offlineoge-db-watchdog.service`:

```ini
[Unit]
Description=OfflineOGE database lock watchdog
After=network.target smbd.service

[Service]
Type=simple
Environment=DATA_PATH=/srv/share/OfflineOGE/fle
Environment=INTERVAL_SECONDS=30
Environment=STUCK_SECONDS=300
Environment=AUTO_CLOSE=0
Environment=SHARE_NAME=uchenik
Environment=LOG_PATH=/var/log/offlineoge-db-watchdog.log
ExecStart=/usr/local/sbin/offlineoge-db-watchdog.sh
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now offlineoge-db-watchdog
sudo journalctl -u offlineoge-db-watchdog -n 50 --no-pager
```

Автозакрытие включается только после проверки:

```ini
Environment=AUTO_CLOSE=1
```

`SHARE_NAME` — имя шары из `smb.conf` (например, `uchenik`). Команда
`smbcontrol smbd close-share` закрывает шару **у всех** клиентов; это
крайняя мера. Предпочтительнее `deadtime`.

## Риски и ограничения

- **Текущая операция может потеряться.** Если закрыть хэндл посреди
  транзакции, последнее сохранение ученика не попадёт в базу. SQLite
  откатит журнал, но это не «сохранение любой ценой». Поэтому по умолчанию
  сторож только пишет в журнал.
- **Не ставьте порог 10–30 секунд.** Нормальная запись может быть долгой
  (импорт, массовая правка). 300 секунд — разумный старт.
- **Сторож видит только горячий журнал.** Если блокировку держит процесс без
  журнала (редкий случай), помогут `deadtime`, `smbstatus --locks` или
  перезагрузка конкретного ПК.
- **Сторож не работает на NAS**, если туда нельзя поставить службу. Для NAS
  используйте настройки SMB (idle timeout) или ручное закрытие сессии.
- **Сторож не заменяет 4.1.26.** Проблема с миграцией схемы и конкуренцией
  за запись лечится версией программы, а не закрытием хэндлов.

## Если сервер — Windows, но папка на NAS

Скрипт нужно запускать на самом NAS, а не на Windows-клиенте: у клиента нет
доступа к SMB-хэндлам сервера. Если NAS не позволяет службы, остаются
штатные настройки SMB и ручное закрытие сессии в веб-панели.

## Проверка

С любого ПК с Python:

```powershell
python tools\db_lock_status.py --data "Y:\vs\output\start\_internal\fle"
```

Скрипт покажет, свободна ли база, кто пишет и есть ли горячий журнал. На
сервере смотрите журнал сторожа и `smbstatus --locks` (Samba) или
`Get-SmbOpenFile` (Windows Server).
