# Структура пакета `app/`

Этот файл — карта модульного варианта `OfflineOGE`. Тот же функционал
реализован внутри монолитного `start.py` (лежит в корне репо без изменений
как резервный вариант), но пользоваться удобнее этой раскладкой:

```
python -m app.main
```

## Оглавление

- [Корень `app/` — точка входа и общее состояние](#корень-app--точка-входа-и-общее-состояние)
- [`app/ui/` — базовая UI-инфраструктура](#appui--базовая-ui-инфраструктура)
- [`app/core/` — сервисы без UI](#appcore--сервисы-без-ui)
- [`app/chat/` — переписка ученик ↔ учитель](#appchat--переписка-ученик--учитель)
- [`app/stats/` — статистика и аналитика](#appstats--статистика-и-аналитика)
- [`app/skills/` — навыки (микроцели)](#appskills--навыки-микроцели)
- [`app/editors/` — редакторы данных](#appeditors--редакторы-данных)
- [`app/testing/` — прохождение тестов](#apptesting--прохождение-тестов)
- [`app/admin/` — администраторские окна](#appadmin--администраторские-окна)

---

## Корень `app/` — точка входа и общее состояние

| Файл | Что внутри |
|---|---|
| `main.py` | **Точка входа.** Показывает splash, читает `set.txt` (путь к рабочему каталогу), поднимает интервал дат графиков (`graph_start_date`/`graph_end_date`) из таблицы `settings` базы `database.db`, загружает тяжёлые зависимости (tkinter, customtkinter, matplotlib, PIL, pandas, plotly, reportlab, cryptography, …), инициализирует `_state.utils` и карту кириллических keysym, после чего зовёт `_main_body.main()`. Запуск: `python -m app.main`. |
| `_main_body.py` | Функция `main()` — строит главное окно `nachalo` (`ctk.CTk()`), размещает боковые кнопки (Тестирование / Статистика / Пользователи / Задания / Проверка времени / Пересчёт уровня / Администратор), задаёт `on_button_click` с проверкой активного теста и подключает `MainPanel`. |
| `_state.py` | **Единственный источник истины для мутируемых глобалов.** Хранит `filepath`, `key`, `filename`, `vers`, `utils`, `nachalo`, `skill_manager`, `SCALE_FACTOR`, `CYRILLIC_KEYSYM_TO_CHAR`, рантайм-состояние тестов (`active_task`, `start_time`, `task_elapsed_time`, `total_score`, `grade`, …), `pending_test_data` (передача параметров запускаемого варианта между `training.py` и `oge_variant.py`) и поля формы ввода ученика. Все модули обращаются сюда как `from app import _state`. |
| `_deps.py` | Единая точка `from … import *` для всех внешних библиотек, чтобы каждый класс-модуль не повторял по 30 импортов. |
| `splash.py` | Окно загрузки + `update_progress(percent, text)` — вызывается из `main.py` между группами импортов. |

---

## `app/ui/` — базовая UI-инфраструктура

Слой, от которого зависят почти все остальные окна: темы, базовые миксины,
просмотр изображений, главная правая панель.

| Модуль | Класс | Назначение |
|---|---|---|
| `ui/theme.py` | `Theme` | Централизация настроек стиля (шрифты, цвета, флаги `IS_LINUX`/`IS_WINDOWS`) для кросс-платформенности. |
| `ui/toplevel_mixin.py` | `SafeCTkToplevelMixin` | Миксин для безопасной работы с `CTkToplevel` (safe-`grab_set`, фикс фокуса и т. п.). |
| `ui/toplevel_mixin.py` | `BaseWindow` | Базовый класс для всех окон приложения (общее поведение close/center). |
| `ui/image_viewer.py` | `ImageViewer` | Окно просмотра изображения задания в полном размере с возможностью рисования (canvas-черновик). |
| `ui/image_viewer.py` | `TaskImageSelector` | Окно выбора изображения конкретного задания из тестов ученика. |
| `ui/main_panel.py` | `MainPanel` | Графики в правой части главного окна: средний балл по ученикам, средний балл по классу, общая динамика. Построено на `matplotlib`. |

---

## `app/core/` — сервисы без UI

Всё, что **не** про окошки: утилиты, загрузка данных, сеть, сообщения.

| Модуль | Класс | Назначение |
|---|---|---|
| `core/utils.py` | `Utils` | Утилитные функции: логирование действий (`filelog` — пишет в таблицу `app_log` в `database.db`), регистрация ошибок ученика (`oshibki` — пишет в таблицу `task_mistakes`), проверка единственного экземпляра приложения (`check_single_instance`), расчёт оценки по баллу (`calculate_grade`), форматирование времени, вспомогательные UI-хелперы (`safe_grab_set`), работа с путями и файлами. |
| `core/data_manager.py` | `DataManager` | Централизованная загрузка и кэширование данных: `get_students()`, `get_stats()` и т. п. Все тяжёлые чтения с диска инкапсулированы тут. |
| `core/settings_repo.py` | — (модуль функций) | Тонкие обёртки над таблицей `settings` (ключ → значение) в `database.db`: `get_setting`, `set_setting`, `get_int_setting`, `get_date_range`, `set_date_range`, `ensure_settings_table`. Заменяет собой бывшие текстовые `settings.txt`, `internet.txt`, `teoriya/perm.txt`. |
| `core/log_repo.py` | — (модуль функций) | Журнал и накопитель ошибок ученика в SQLite. Таблицы `app_log` (заменяет `log.txt`, пишется через `Utils.filelog`) и `task_mistakes` (заменяет `oshibki.txt`, пишется через `Utils.oshibki` и читается редактором ответов через `count_mistakes_per_task`/`delete_mistakes_by_path`/`delete_all_mistakes`). |
| `core/test_history_repo.py` | — (модуль функций) | Хранилище истории пройденных тестов в таблице `test_history` (`database.db`). Реализует генерацию случайного `id` варианта (с защитой от коллизий), запись результата теста, чтение записей и слой обратной совместимости `iter_legacy_lines()` — генератор строк в формате удалённого `variant/statistic.txt` для существующих парсеров. |
| `core/network_guard.py` | `NetworkGuard` | Блокирует/разблокирует интернет на время теста (чтобы ученик не гуглил ответы). Флаг включения читается из таблицы `settings` (`internet_control`). |
| `core/messaging.py` | `MessageManager` | Работа с SQLite-базой переписки учитель ↔ ученики: `get_connection`, CRUD-операции над сообщениями, маркировка прочитано/не прочитано. |

---

## `app/chat/` — переписка ученик ↔ учитель

Надстройка над `core/messaging.py` — конкретные окна чата.

| Модуль | Класс | Назначение |
|---|---|---|
| `chat/student_chat.py` | `StudentChatWindow` | Окно чата ученика с учителем (Telegram-стиль). Рендерит сообщения пузырями, умеет отправлять изображения из банка заданий. |
| `chat/teacher_messages.py` | `TeacherMessagesPanel` | Панель переписки учителя — список учеников слева, лента сообщений справа; многочатовость как в Telegram. |
| `chat/student_picker.py` | `StudentPickerWindow` | Модальное окно выбора ученика для начала новой переписки. |

---

## `app/stats/` — статистика и аналитика

Встраиваемые панели и единое окно-хаб для всего, что показывает цифры по результатам тестов.

| Модуль | Класс | Назначение |
|---|---|---|
| `stats/hub.py` | `StatisticsHubWindow` | **Центральное окно** доступа ко всем видам статистики. Слева меню-дерево, справа — текущая панель. Переключает между `ClassSummaryPanel`, `StudentSummaryPanel`, `TaskSummaryPanel`, `ClassDynamicsPanel`, `TheoryAnalysisPanel`, `StudentSkillsPanel`, `ClassSkillsPanel`, `TeacherMessagesPanel` и т. д. |
| `stats/class_summary.py` | `ClassSummaryPanel` | Встраиваемая панель сводной статистики класса. |
| `stats/student_summary.py` | `StudentSummaryPanel` | Индивидуальный анализ ученика: его прогресс, баллы, время. |
| `stats/task_summary.py` | `TaskSummaryPanel` | Статистика по конкретным заданиям: heat-map, по ученику, рост класса. |
| `stats/class_dynamics.py` | `ClassDynamicsPanel` | Динамика оценок класса за выбранный период. |
| `stats/theory.py` | `TheoryAnalysisPanel` | Анализ использования теории за 2 периода. |
| `stats/theory.py` | `TheoryGraphPanel` | График использования теории (сравнение 2 периодов). |
| `stats/theory_report.py` | `TheoryUsageReportPanel` | Отчёт по использованию теории по заданиям — сводка для класса и индивидуальная для ученика. Встраивается в админ-панель. |

---

## `app/skills/` — навыки (микроцели)

Работа с навыками заданий: маркировка, отчёты, динамика, история, аналитика.

| Модуль | Класс | Назначение |
|---|---|---|
| `skills/labeler.py` | `SkillLabeler` | Редактор маркировки навыков заданий с визуальной аналитикой (какие задания каким навыкам соответствуют). |
| `skills/reports.py` | `SkillReports` | Управление отчётами по навыкам учеников — централизованная логика построения `pd.DataFrame`'ов, подсчёта статусов («Освоен» / «В процессе» / «Не начат»). Экземпляр лежит в `_state.skill_manager`. |
| `skills/student_panel.py` | `StudentSkillsPanel` | Встраиваемая панель навыков одного ученика. |
| `skills/class_panel.py` | `ClassSkillsPanel` | Встраиваемая панель навыков всего класса. |
| `skills/usage_report.py` | `SkillsUsageReportPanel` | Отчёт по использованию микронавыков: сколько раз каждый встречался в базе заданий. |
| `skills/low_coverage.py` | `LowCoverageSkillsReportPanel` | Отчёт про «проблемные» навыки — где мало заданий в банке. |
| `skills/dynamics.py` | `SkillDynamicsWindow` | Динамика навыков ученика между двумя датами. |
| `skills/analytics.py` | `SkillAnalyticsWindow` | Агрегированная аналитика навыков (для учителя/администратора). |
| `skills/task_list.py` | `TaskListWindow` | Просмотр всех заданий выбранного `task_type`. |

---

## `app/editors/` — редакторы данных

Окна для ручного редактирования содержимого базы.

| Модуль | Класс | Назначение |
|---|---|---|
| `editors/students_editor.py` | `StudentsEditorWindow` | Окно редактирования таблицы учеников. |
| `editors/answers_editor.py` | `AnswersEditorDialog` | Большой редактор банка ответов и заданий ОГЭ: таблица ответов, редактор изображений, импорт/экспорт. Запускается через парольный диалог. |
| `editors/time_check.py` | `TimeCheckWindow` | Окно «Проверка времени» — сводка по времени выполнения тестов с возможностью отметить контрольное окно. |

---

## `app/testing/` — прохождение тестов

Сам процесс тестирования — от выбора варианта до оценки.

| Модуль | Класс | Назначение |
|---|---|---|
| `testing/training.py` | `TrainingWindow` | Окно режима «Тестирование» — выбор класса, ученика, варианта; запускает `OgeVariantWindow` для конкретного ученика. |
| `testing/oge_variant.py` | `OgeVariantWindow` | Полный сценарий прохождения варианта ОГЭ: рендер заданий, ввод ответов, таймер, черновик, блокировка сети через `NetworkGuard`, подсчёт балла, выставление оценки, сохранение результата в таблицу `test_history` (`database.db`). |

---

## `app/admin/` — администраторские окна

Под паролем: всё, что касается управления приложением.

| Модуль | Класс | Назначение |
|---|---|---|
| `admin/panel.py` | `AdminPanelWindow` | Главное администраторское окно: настройки, навыки, экспорт, управление БД, отчёты для учителя. Содержит внутри `PasswordDialog` (вход) и `RecordEditor` (табличный редактор записей). |
| `admin/level_recalc.py` | `RecalcPasswordWindow` | Маленькое окно ввода пароля, после проверки открывает `LevelRecalcWindow`. |
| `admin/level_recalc.py` | `LevelRecalcWindow` | Процедура пересчёта уровней заданий по статистике решений за период. |

---

## Зависимости между слоями

Сверху вниз — от низкоуровневого к высокоуровневому. Каждый слой использует всё, что выше.

```
  ui/ (theme, toplevel_mixin, image_viewer, main_panel)
  core/ (utils, data_manager, network_guard, messaging)
      ↑
  skills/, chat/, editors/
      ↑
  stats/, testing/, admin/
      ↑
  _main_body.py (main window)
      ↑
  main.py (splash + bootstrap)
```

Обратные зависимости (например, `ui/` импортирует `admin/`) отсутствуют. Общее состояние — только через `app/_state.py`.

---

## Пара слов о `_state.py`

Исторически `start.py` полагался на ~30 модульных глобалов (`filepath`, `key`, `utils`, `nachalo`, `SCALE_FACTOR`, `skill_manager`, поля формы `surname_var` / `name_var` / …, рантайм-состояние теста `active_task` / `start_time` / `total_score` / `grade` / …). При сплите все эти имена вынесены в `app/_state.py`, а внутри классов обращения автоматически переписаны на `_state.X` — так семантика глобального состояния сохранилась, но разрешение имён больше не зависит от того, в каком файле лежит класс.

Если понадобится добавить новый разделяемый глобал — его место там же, рядом с уже существующими.
