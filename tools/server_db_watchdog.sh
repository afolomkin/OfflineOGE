#!/usr/bin/env bash
#
# Сторож общей базы OfflineOGE для Linux/Samba.
#
# Запускается на самом файловом сервере. Раз в INTERVAL_SECONDS смотрит,
# не остался ли на database.db журнал SQLite и не висит ли на нём блокировка
# Samba. Горячий журнал и застарелый негорячий журнал (нулевой заголовок,
# но файл не меняется) считаются подозрительными. По умолчанию сторож только
# пишет в журнал. С AUTO_CLOSE=1 закрывает шару SHARE_NAME через smbcontrol,
# если **горячий** журнал не меняется дольше STUCK_SECONDS.
#
# Внимание: закрытие шары — крайняя мера, текущая незавершённая операция
# будет потеряна. SQLite откатит журнал при следующем подключении, но
# несохранённая работа ученика пропадёт. Сначала погоняйте в режиме
# наблюдения (AUTO_CLOSE=0).
#
# Для Samba обычно достаточно встроенного deadtime = 10 (минут) в smb.conf:
# он сам закрывает молчащие сессии. Этот скрипт нужен, если deadtime
# не помогает или нужен журнал/автодействие.
#
# Пример:
#   DATA_PATH=/srv/share/OfflineOGE/fle \
#   INTERVAL_SECONDS=30 STUCK_SECONDS=300 \
#   ./server_db_watchdog.sh
#
#   ONCE=1 DRY_RUN=1 DATA_PATH=... ./server_db_watchdog.sh
#
# systemd:
#   см. docs/server_db_watchdog.md

set -u

: "${DATA_PATH:?Укажите DATA_PATH — локальную папку с database.db на сервере}"

DB="${DATA_PATH%/}/database.db"
JOURNAL="${DB}-journal"
INTERVAL_SECONDS="${INTERVAL_SECONDS:-30}"
STUCK_SECONDS="${STUCK_SECONDS:-300}"
AUTO_CLOSE="${AUTO_CLOSE:-0}"
DRY_RUN="${DRY_RUN:-0}"
ONCE="${ONCE:-0}"
SHARE_NAME="${SHARE_NAME:-}"
LOG_PATH="${LOG_PATH:-/var/log/offlineoge-db-watchdog.log}"
DB_NAME="$(basename "$DB")"

last_signature=""
warned_signature=""

log() {
    local line
    line="$(date '+%Y-%m-%d %H:%M:%S') $*"
    if [ -n "$LOG_PATH" ]; then
        printf '%s\n' "$line" >>"$LOG_PATH" 2>/dev/null || true
    fi
    if command -v logger >/dev/null 2>&1; then
        logger -t offlineoge-db -- "$*" 2>/dev/null || true
    fi
    printf '%s\n' "$line"
}

read_u32be() {
    local offset="$1" bytes
    bytes="$(od -An -tx1 -j "$offset" -N 4 "$JOURNAL" 2>/dev/null | tr -d ' \n')"
    [ "${#bytes}" -eq 8 ] || return 1
    printf '%d' "0x$bytes"
}

journal_is_hot() {
    [ -f "$JOURNAL" ] || return 1
    [ -s "$JOURNAL" ] || return 1

    local magic
    magic="$(od -An -tx1 -N8 "$JOURNAL" 2>/dev/null | tr -d ' \n')"
    [ "$magic" = "d9d505f920a163d7" ] || return 1

    # Пустой/обнулённый заголовок после удачного commit — не горячий.
    local records pages
    records="$(read_u32be 8)" || return 1
    pages="$(read_u32be 16)" || return 1
    [ "$records" -gt 0 ] 2>/dev/null || return 1
    [ "$pages" -gt 0 ] 2>/dev/null || return 1
    return 0
}

journal_age() {
    local mtime now
    mtime="$(stat -c %Y "$JOURNAL" 2>/dev/null || echo 0)"
    now="$(date +%s)"
    if [ "$mtime" -le 0 ] 2>/dev/null; then
        echo 0
    else
        echo $((now - mtime))
    fi
}

journal_signature() {
    stat -c '%s:%Y' "$JOURNAL" 2>/dev/null || echo ""
}

samba_lock_line() {
    command -v smbstatus >/dev/null 2>&1 || {
        echo "smbstatus не установлен"
        return 0
    }
    smbstatus --locks -d 0 2>/dev/null | grep -F "$DB_NAME" | head -n 3 | tr '\n' ' ' || true
}

close_share() {
    if [ "$DRY_RUN" = "1" ]; then
        log "DryRun: закрыл бы шару '$SHARE_NAME' (AUTO_CLOSE=1)"
        return 0
    fi
    if [ -z "$SHARE_NAME" ]; then
        log "AUTO_CLOSE=1, но SHARE_NAME не задан — закрывать нечего. Укажите имя шары."
        return 0
    fi
    if ! command -v smbcontrol >/dev/null 2>&1; then
        log "smbcontrol не найден — не могу закрыть шару '$SHARE_NAME'."
        return 0
    fi
    if smbcontrol smbd close-share "$SHARE_NAME" 2>/dev/null; then
        log "Закрыта шара '$SHARE_NAME' (Samba отпустит блокировку)."
    else
        log "Не удалось закрыть шару '$SHARE_NAME' через smbcontrol."
    fi
}

if [ ! -f "$DB" ]; then
    log "База не найдена: $DB"
    exit 2
fi

log "Старт: база=$DB, интервал=${INTERVAL_SECONDS}s, порог=${STUCK_SECONDS}s, AutoClose=$AUTO_CLOSE, DryRun=$DRY_RUN"

while true; do
    if journal_is_hot; then
        signature="$(journal_signature)"
        age="$(journal_age)"

        if [ "$age" -ge "$STUCK_SECONDS" ]; then
            if [ "$warned_signature" != "hot:$signature" ]; then
                warned_signature="hot:$signature"
                log "ГОРЯЧИЙ журнал не меняется ${age}s (порог ${STUCK_SECONDS}s), файл $JOURNAL, размер $(stat -c %s "$JOURNAL" 2>/dev/null || echo '?') Б. Блокировки Samba: $(samba_lock_line)"
                if [ "$AUTO_CLOSE" = "1" ]; then
                    close_share
                else
                    log "Режим наблюдения: хэндлы не закрываю. Для автодействия задайте AUTO_CLOSE=1 и SHARE_NAME."
                fi
            fi
        fi
        last_signature="$signature"
    elif [ -f "$JOURNAL" ] && [ -s "$JOURNAL" ]; then
        # Нулевой заголовок не даёт SQLite считать журнал горячим, но SMB-хэндл
        # может продолжать держать базу. Такой случай тоже нужно показывать.
        signature="$(journal_signature)"
        age="$(journal_age)"

        if [ "$age" -ge "$STUCK_SECONDS" ]; then
            if [ "$warned_signature" != "nonhot:$signature" ]; then
                warned_signature="nonhot:$signature"
                log "НЕГОРЯЧИЙ журнал не меняется ${age}s (порог ${STUCK_SECONDS}s), файл $JOURNAL, размер $(stat -c %s "$JOURNAL" 2>/dev/null || echo '?') Б. Блокировки Samba: $(samba_lock_line)"
                log "Режим наблюдения: негорячий журнал автоматически не закрываю. Проверьте SMB-хэндлы вручную; AUTO_CLOSE применяется только к горячему журналу."
            fi
        fi
        last_signature="$signature"
    else
        last_signature=""
        warned_signature=""
    fi

    if [ "$ONCE" = "1" ]; then
        break
    fi
    sleep "$INTERVAL_SECONDS"
done

exit 0
