# Структура пакета `app/`

Этот файл — карта модульного варианта `OfflineOGE`. Точка входа —
корневой `start.py`, который зовёт `app.main_qt` (PySide6):

```
python start.py
```

Интерфейс целиком на Qt; Tk в приложении не используется (Tk остаётся только
в отдельном инструменте `task_factory/viewer_tk.py`, который запускается сам
по себе и в поставку приложения не входит).

## Оглавление

- [Корень `app/` — точка входа и общее состояние](#корень-app--точка-входа-и-общее-состояние)
- [`app/ui_qt/` — интерфейс на PySide6](#appui_qt--интерфейс-на-pyside6)
- [`app/core/` — сервисы без UI](#appcore--сервисы-без-ui)
- [`app/ui_qt/student/` — кабинет ученика и переписка](#appui_qtstudent--кабинет-ученика-и-переписка)
- [`app/stats/` — статистика и аналитика](#appstats--статистика-и-аналитика)
- [`app/skills/` — навыки (микроцели)](#appskills--навыки-микроцели)
- [`app/editors/` — редакторы данных](#appeditors--редакторы-данных)
- [`app/testing/` — логика прохождения тестов](#apptesting--логика-прохождения-тестов)
- [`app/ui_qt/admin/` — администраторские страницы](#appui_qtadmin--администраторские-страницы)

---

## Корень `app/` — точка входа и общее состояние

| Файл | Что внутри |
|---|---|
| `main_qt.py` | **Точка входа Qt.** `_bootstrap_state()` читает `set.txt` (путь к рабочему каталогу), поднимает интервал дат графиков (`graph_start_date`/`graph_end_date`) из таблицы `settings` базы `database.db` и инициализирует `_state.utils`; `main()` проверяет единственный экземпляр (`single_instance.ensure_single_instance` с Qt-колбэками), гоняет мастер первого запуска (`ui_qt/first_run.py`) и поднимает `QApplication` + `MainWindow`. Запуск: `python start.py`. |
| `_state.py` | **Единственный источник истины для мутируемых глобалов.** Хранит `filepath`, `key`, `filename`, `vers`, `utils`, `skill_manager`, `SCALE_FACTOR`, рантайм-состояние тестов (`active_task`, `start_time`, `task_elapsed_time`, `total_score`, `grade`, …), `pending_test_data` (передача параметров запускаемого варианта между `ui_qt/testing/session.py` и `ui_qt/testing/test_window.py`) и поля формы ввода ученика. Все модули обращаются сюда как `from app import _state`. |
| `version.py` | `APP_VERSION` — версия сборки, которую показывает главное окно и сравнивает автообновление. |

---

## `app/ui_qt/` — интерфейс на PySide6

Весь интерфейс приложения: главное окно, центры статистики и администрирования,
редакторы, дизайн-система. Пакета `app/ui/` больше нет.

| Модуль | Класс | Назначение |
|---|---|---|
| `ui_qt/main_window.py` | `MainWindow` | Главное окно: сайдбар (Тестирование / Статистика / Администратор), правая панель графиков, переходы между разделами. |
| `ui_qt/theme.py` | `Theme` | Палитра и шрифты Qt-интерфейса (цвета, размеры, отступы) — единственный источник стиля. |
| `ui_qt/gui_metrics.py` | — (модуль функций) | Замеры времени отклика GUI и декоратор `measure`. |
| `ui_qt/effects.py` | `EffectOverlay` | Декоративные эффекты главной страницы (снег, бабочки, солнышко, «барби»), снеговик и чтение/запись выбора в `settings` (`ui_effect`, `ui_snowman`). |
| `ui_qt/new_year.py` | `NewYearOverlay` | «Новогоднее настроение» в окне тестирования: Дед Мороз ходит, ползёт и ставит лестницу; режим хранится в `settings` (`ui_test_newyear`). |
| `ui_qt/stats/window.py` | `StatsWindow` | «Центр статистики»: дерево отчётов слева, страница отчёта справа; 33 страницы (`ui_qt/stats/*.py`). |
| `ui_qt/admin/window.py` | `AdminWindow` | Qt-админка: сайдбар и 12 разделов-страниц (`ui_qt/admin/*.py`), плюс отдельные окна «Редактор навыков» и «Редактор заданий» (`ui_qt/editors/`). |
| `ui_qt/editors/tasks_editor.py` | `TasksEditorQt` | Редактор «Задания для тестов»: таблица заданий, предпросмотр, редактирование ответа и уровней, управление ошибками. |
| `ui_qt/editors/task_dialogs.py` | — (модуль функций) | Qt-диалоги редактора заданий: добавление задания и управление ошибками с пересчётом оценок в `test_history`. |
| `ui_qt/editors/skills_editor.py` | `SkillsEditorQt`, `VisualizationDialog` | Редактор маркировки навыков заданий на Qt: таблица навыков, привязка к заданиям, предпросмотр, визуализация. |
| `ui_qt/admin/queue.py` | `QueuePage` | Раздел «Очередь сдачи»: локальные записи, не ушедшие в общую базу (`core/result_queue.py`), и карантин просроченных. |
| `ui_qt/design/widgets.py` | — (модуль функций) | Кнопки, карточки, таблицы, `maximize_window`, фильтр подгонки окна под экран. |
| `ui_qt/design/charts.py` | — (модуль функций) | Обёртки matplotlib для Qt (`FigureCanvasQTAgg`), палитры графиков. |
| `ui_qt/testing/test_window.py` | `TestWindow` | Прохождение варианта ОГЭ: рендер заданий, ввод ответов, таймер, черновик, подсчёт балла и сохранение в `test_history`. |
| `ui_qt/student/*.py` | `CabinetWindow`, `StudentPicker`, `TestReviewDialog` | Кабинет ученика, выбор ученика, разбор работы, карточка учителя, радар навыков. |
| `ui_qt/first_run.py` | `ensure_first_run` | Мастер первого запуска: выбор папки данных, если `set.txt` ещё нет. |

---

## `app/core/` — сервисы без UI

Всё, что **не** про окошки: утилиты, загрузка данных, сеть, сообщения.

| Модуль | Класс | Назначение |
|---|---|---|
| `core/utils.py` | `Utils` | Утилитные функции: логирование действий (`filelog` — пишет в таблицу `app_log` в `logs.db`), регистрация ошибок ученика (`oshibki` — пишет в таблицу `task_mistakes`), расчёт оценки по баллу (`calculate_grade`), форматирование времени, работа с путями и файлами. |
| `core/data_manager.py` | `DataManager` | Централизованная загрузка и кэширование данных: `get_students()`, `get_stats()` и т. п. Все тяжёлые чтения с диска инкапсулированы тут. |
| `core/db_pragma.py` | — (модуль функций) | PRAGMA-настройки соединений SQLite (`apply_open_pragmas`): применяются один раз при открытии соединения в пуле, включая возврат базы из WAL на сетевую папку. |
| `core/ref_cache.py` | — (модуль функций) | Кэш редко меняющихся справочных выборок из базы: ключ — (путь к файлу базы, имя набора), свежесть проверяется по `PRAGMA data_version` и mtime; сброс — `invalidate`. |
| `core/schema_probe.py` | — (модуль функций) | Отпечаток файла базы для кэша «схема этой базы уже проверена», чтобы подмена базы из `backup/` не оставляла устаревший положительный результат. |
| `core/settings_repo.py` | — (модуль функций) | Тонкие обёртки над таблицей `settings` (ключ → значение) в `database.db`: `get_setting`, `set_setting`, `get_int_setting`, `get_date_range`, `set_date_range`, `ensure_settings_table`. Заменяет собой бывшие текстовые `settings.txt`, `internet.txt`, `teoriya/perm.txt`. |
| `core/log_repo.py` | — (модуль функций) | Журнал и накопитель ошибок ученика в отдельной базе `logs.db`: таблицы `app_log` (заменяет `log.txt`, пишется через `Utils.filelog`) и `task_mistakes` (заменяет `oshibki.txt`, пишется через `Utils.oshibki` и читается редактором ответов через `count_mistakes_per_task`/`delete_mistakes_by_path`/`delete_all_mistakes`). При первом запуске старые строки из `database.db` копируются в `logs.db`. |
| `core/test_history_repo.py` | — (модуль функций) | Хранилище истории пройденных тестов в таблице `test_history` (`database.db`). Реализует генерацию случайного `id` варианта (с защитой от коллизий), запись результата теста, чтение записей и слой обратной совместимости `iter_legacy_lines()` — генератор строк в формате удалённого `variant/statistic.txt` для существующих парсеров. |
| `core/plant_progress.py` | — (модуль функций) | Правила сада растений: одно число `students.plant_stage` (0…28) хранит суммарный прогресс, а «выращено растений», стадия текущего и остаток тестов считаются из него на чтении. Новых записей в базу не добавляет. |
| `core/network_guard.py` | `NetworkGuard` | Блокирует/разблокирует интернет на время теста (чтобы ученик не гуглил ответы). Флаг включения читается из таблицы `settings` (`internet_control`). |
| `core/messaging.py` | `MessageManager` | Работа с SQLite-базой переписки учитель ↔ ученики: `get_connection`, CRUD-операции над сообщениями, маркировка прочитано/не прочитано. |

---

## `app/ui_qt/student/` — кабинет ученика и переписка

Окна для ученика поверх `core/messaging.py`, `core/student_profile_repo.py`
и `core/plant_progress.py`.

| Модуль | Класс | Назначение |
|---|---|---|
| `ui_qt/student/cabinet.py` | `CabinetWindow` | Кабинет ученика: сводка, рекомендации, навыки, сад из четырёх растений, переписка с учителем (пузыри, изображения из банка заданий). |
| `ui_qt/student/plant_garden.py` | — (модуль функций) | Ряд из четырёх растений для кабинета и карточки учителя: выращенные, текущее и серые силуэты будущих; метаданные берёт из `ui_qt/plant_images.py`, вектор рисует `ui_qt/plant_art.py`. |
| `ui_qt/student/picker.py` | `StudentPicker` | Модальный выбор ученика (вход в кабинет, запуск варианта). |
| `ui_qt/student/test_review.py` | `TestReviewDialog` | Разбор пройденной работы по заданиям. |
| `ui_qt/student/skill_radar.py` | — (модуль функций) | Радар микронавыков ученика (matplotlib). |
| `ui_qt/student/teacher_card.py` | — (модуль функций) | Карточка учителя и общий сад прогресса (`ui_qt/plant_images.py`, `ui_qt/student/plant_garden.py`). |
| `ui_qt/admin/messages.py` | `MessagesPage` | Переписка учителя: список учеников слева, лента сообщений справа. |

---

## `app/stats/` — статистика и аналитика

Данные отчётов отделены от страниц: `app/stats/data/` считает, `app/ui_qt/stats/`
показывает. Окно-хаб — `StatsWindow` (33 страницы, `ui_qt/stats/*.py`).

| Модуль | Класс | Назначение |
|---|---|---|
| `stats/data/*.py` | — (модули функций) | Расчётные слои отчётов без UI: `class_summary`, `student_summary`, `task_summary`, `class_dynamics`, `theory`, `skills`, `pdf_reports`, `exam_protocol`, `weekly_summary`, `time_check` и т. д. Не импортируют Tk/customtkinter и UI-слои. |
| `stats/scope.py` | — (модуль функций) | Общие рамки отчёта: выбранный период, класс, ученик. |
| `ui_qt/stats/common.py` | — (модуль функций) | Общие элементы страниц статистики: шапка, карточки, таблицы, графики. |
| `ui_qt/stats/skills_coverage.py` | `SkillsCoveragePage` | Отчёт про «проблемные» навыки — где мало заданий в банке. |
| `ui_qt/stats/skills_usage.py` | `SkillsUsagePage` | Отчёт по использованию микронавыков в банке заданий. |

---

## `app/skills/` — навыки (микроцели)

Чистая логика графиков навыков без UI (Qt-редактор перенесён в `app/ui_qt/editors/skills_editor.py`).

| Модуль | Класс | Назначение |
|---|---|---|
| `skills/skill_charts.py` | — (модуль функций) | Построение HTML-графиков статистики навыков (Plotly): `build_chart`, `available_chart_types`, `ChartError`. Модуль чистый — без Qt и без `app.ui_qt`; путь к файлу отдаёт вызывающему, открытие браузера решает UI. |

---

## `app/editors/` — логика импорта данных

Чистая логика без UI (Qt-редактор заданий и диалоги перенесены в `app/ui_qt/editors/`).

| Модуль | Класс | Назначение |
|---|---|---|
| `editors/student_import.py` | — (модуль функций) | Чистый разбор импорта учеников из таблиц (`.xlsx`), без UI-зависимостей; вызывается страницей «Пользователи» Qt-админки. |

---

## `app/testing/` — логика прохождения тестов

Данные и правила тестирования без UI; сами окна лежат в `ui_qt/testing/`.

| Модуль | Класс | Назначение |
|---|---|---|
| `testing/adaptive_variant.py` | — (модуль функций) | Подбор заданий адаптивного варианта по уровню ученика. |
| `testing/practice_variant.py` | — (модуль функций) | Сборка тренировочного варианта из банка заданий. |
| `testing/recommendations.py` | — (модуль функций) | Рекомендации ученику по слабым микронавыкам. |
| `testing/compliments.py` | — (модуль функций) | Тексты поощрений после работы. |

---

## `app/ui_qt/admin/` — администраторские страницы

Под паролем: всё, что касается управления приложением. 12 разделов-страниц
(`records`, `students`, `drafts`, `priority_skills`, `presence`, `queue`,
`health`, `logs`, `messages`, `level_recalc`, `level_reset`, `settings`),
собираются `AdminWindow` по таблице `PAGE_MODULES`.

| Модуль | Класс | Назначение |
|---|---|---|
| `ui_qt/admin/records.py` | `RecordsPage` | Рабочая область «Записи»: список учеников слева, задания с изображением и ответами справа, вкладка «Все поля», вызов черновика. |
| `ui_qt/admin/students.py` | `StudentsPage` | Раздел «Пользователи» — таблица учеников, добавление/удаление, импорт из `.xlsx`. |
| `ui_qt/admin/queue.py` | `QueuePage` | Раздел «Очередь сдачи»: локальные записи, не ушедшие в общую базу (`core/result_queue.py`), и карантин просроченных записей. |
| `ui_qt/admin/health.py` | `HealthPage` | «Здоровье базы»: размеры файлов, целостность, обслуживание. |
| `ui_qt/admin/settings_page.py` | `SettingsPage` | «Настройка»: путь к данным, интервал графиков, интернет-контроль. |
| `ui_qt/admin/level_recalc.py` | `LevelRecalcPage` | Пересчёт уровней заданий по статистике решений за период. |

---

## Зависимости между слоями

Сверху вниз — от низкоуровневого к высокоуровневому. Каждый слой использует всё, что выше.

```
  core/ (utils, data_manager, db_pragma, ref_cache, schema_probe,
         network_guard, messaging, single_instance)
      ↑
  skills/, editors/, testing/, stats/data/
      ↑
  ui_qt/ ((main_window), design, theme, stats/, admin/, testing/,
          student/, main_charts)
      ↑
  main_qt.py (bootstrap + single instance + QApplication)
      ↑
  start.py (входная точка репозитория)
```

Обратные зависимости (например, `core/` импортирует `ui_qt/`) отсутствуют. Общее состояние — только через `app/_state.py`.

---

## Пара слов о `_state.py`

Исторически `start.py` полагался на ~30 модульных глобалов (`filepath`, `key`, `utils`, `nachalo`, `SCALE_FACTOR`, `skill_manager`, поля формы `surname_var` / `name_var` / …, рантайм-состояние теста `active_task` / `start_time` / `total_score` / `grade` / …). При сплите все эти имена вынесены в `app/_state.py`, а внутри классов обращения автоматически переписаны на `_state.X` — так семантика глобального состояния сохранилась, но разрешение имён больше не зависит от того, в каком файле лежит класс.

Если понадобится добавить новый разделяемый глобал — его место там же, рядом с уже существующими.
