# `add_scripts/`

Папка с одноразовыми/служебными скриптами, которые не запускаются из самого
приложения, а вызываются вручную из CLI.

## Текущие скрипты

### `migrate_statistic_to_db.py`

Перенос данных из старого файла `fle/variant/statistic.txt` в таблицу
`test_history` в `fle/database.db`. Идемпотентен (записи с уже существующим
`id` пропускаются).

```bash
# обычный запуск (использует пути по умолчанию)
python add_scripts/migrate_statistic_to_db.py

# проверить, сколько строк будет перенесено, без записи
python add_scripts/migrate_statistic_to_db.py --dry-run

# свои пути
python add_scripts/migrate_statistic_to_db.py \
    --txt /path/to/statistic.txt \
    --db /path/to/database.db

# полностью переписать test_history (ОПАСНО, спросит подтверждение)
python add_scripts/migrate_statistic_to_db.py --reset
```

Параллельно с этим скриптом авто-миграция запускается автоматически при
старте приложения через `SkillReports.auto_sync_on_start` —
`test_history_repo.migrate_from_statistic_txt`.
