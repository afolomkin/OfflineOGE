# Автоматический перезапуск Samba (таймер systemd)

Иногда `database.db` остаётся заблокированной сессией `smbd`: клиент уже
закрыт или перезагружен, а сервер всё ещё считает, что файл кем-то занят.
Перезагрузка ученического ПК не помогает. Единственное известное лечение —
`systemctl restart smbd` на сервере.

Кнопки «Перезапустить Samba» в админ-панели больше нет: она зависела от
SSH-ключа и настроек на компьютере администратора и часто отказывалась
работать. Вместо неё на сервере ставится таймер systemd. Он сам проверяет
базу и перезапускает Samba только тогда, когда запись действительно не
проходит.

## 1. Сервер: скрипт

Скопируйте `tools/server/offlineoge-dblock-fix` на сервер:

```bash
sudo install -m 0755 tools/server/offlineoge-dblock-fix \
  /usr/local/sbin/offlineoge-dblock-fix
```

Если скрипт уже был установлен раньше, замените его этой версией: в ней
появилась проверка возраста `write.lock`, без которой зависший клиент со
свежим heartbeat мог бесконечно откладывать перезапуск.

Проверьте путь к базе (по умолчанию `/srv/offlineoge/base/database.db`,
переопределяется `--path` или переменной `OFFLINEOGE_DB`):

```bash
sudo /usr/local/sbin/offlineoge-dblock-fix --check --path /srv/share/OfflineOGE/fle/database.db
echo $?   # 0 — база свободна, 1 — запись не проходит, 2 — файл не найден
```

Код 2 означает, что путь к базе указан неверно: исправьте `--path` (или
`OFFLINEOGE_DB`), иначе таймер будет перезапускать Samba впустую.

Скрипт ничего не пишет в базу: он делает `BEGIN IMMEDIATE` и сразу
`ROLLBACK`.

Последней строкой скрипт печатает `RESULT=<код>`: `free`, `restarted`,
`forced`, `waiting`, `cooldown`, `failed`, `missing`, `check_free`,
`check_busy`. При ручном запуске её можно не читать: обычные сообщения идут
выше.

## 2. Сервер: таймер systemd

`/etc/systemd/system/offlineoge-dblock-fix.service`:

```ini
[Unit]
Description=OfflineOGE: снять зависший замок базы
After=network.target smbd.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/offlineoge-dblock-fix --now --grace 90 --path /srv/share/OfflineOGE/fle/database.db --locks /srv/share/OfflineOGE/fle/locks
```

`/etc/systemd/system/offlineoge-dblock-fix.timer`:

```ini
[Unit]
Description=Проверять замок базы OfflineOGE каждые 20 секунд

[Timer]
OnBootSec=60
OnUnitActiveSec=20
AccuracySec=5

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now offlineoge-dblock-fix.timer
systemctl list-timers offlineoge-dblock-fix.timer
sudo journalctl -u offlineoge-dblock-fix.service -n 50 --no-pager
```

Таймер запускается от root, поэтому `sudoers` и SSH-ключи не нужны.

## 3. Как это работает

Таймер сам проверяет базу `BEGIN IMMEDIATE`; если запись проходит, он
ничего не делает. Пока база занята, скрипт смотрит на `--locks`: свежий
heartbeat текущего `write.lock` означает, что запись держит живой клиент, и
перезапуска не будет — иначе оборвалась бы его транзакция. Зависший замок
heartbeat не обновляет. Отдельная страховка — возраст самого `write.lock`:
если он старше 5 минут (`--max-lock-age`), клиент считается зависшим даже
при свежем heartbeat. Так выглядит копия, застрявшая в `commit()`: её
фоновый поток продолжает писать heartbeat, а запись в базу стоит. Вторая
страховка — `--grace 90`: перезапуск случится, только если база не принимает
запись непрерывно 90 секунд. Повторный перезапуск — не чаще, чем раз в
2 минуты (защита от шторма).

Если на сервере уже стоит сторож из
[`server_db_watchdog.md`](server_db_watchdog.md), таймер можно не ставить:
сторож закрывает зависшие SMB-хэндлы, а таймер — более грубая, но надёжная
мера именно для `smbd`.

## Ограничения

- Перезапуск Samba на 1–2 секунды прерывает доступ к общей папке у всех.
  Поэтому это таймер с проверкой, а не действие по каждой ошибке.
- Незавершённая операция в момент перезапуска может потеряться (SQLite
  откатит журнал). Уже сданные результаты лежат в `drafts`/`inbox` и
  досылаются после восстановления.
- На NAS без SSH и systemd таймер не поставить: используйте настройки SMB
  или веб-панель NAS.
