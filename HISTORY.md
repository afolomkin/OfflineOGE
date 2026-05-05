# История миграции UI на Flet

> Этот файл — единственный источник истины для **новых сессий Devin**:
> сюда заносим, какие экраны переехали с tkinter на Flet, какие ещё нет,
> какие архитектурные решения зафиксированы.
>
> Формат: каждый этап — отдельный раздел. Новые записи **сверху**.

---

## Зафиксированные решения

* Новый UI собирается в пакете `fapp/`. Старый `app/` **не трогаем**
  до конца миграции — он остаётся работающим эталоном и fallback'ом.
* Точка входа классического UI — `start.py` (без изменений).
  Точка входа Flet-варианта — **отдельный** `start_flet.py`.
  «Одна буква» из исходного плана отложена до этапа 6 (полная замена).
* Flet работает в режиме **desktop** (`ft.AppView.FLET_APP`) — нативное
  окно, без браузера.
* Python: **3.11+** (Flet 0.84+).
* Зависимость: `flet`. Если в репо появится `requirements.txt` /
  `pyproject.toml` — добавить туда. Сейчас ставится вручную:
  `pip install flet`.
* `fapp/services/` повторно использует `app/core/*` (БД, настройки,
  NetworkGuard) — UI-нейтральная логика не дублируется.
* `app/_state.py` (с tk-объектами) и `fapp/state.py` (без tk) — два
  независимых хранилища. На этапе 6 объединяем.
* Сайдбарные кнопки, ещё не мигрированные на Flet, показывают
  snackbar-заглушку. Полный функционал доступен по `python start.py`.

---

## Этап 1.1.1 — hotfix совместимости с новыми Flet/Flutter

**Симптомы (отчёт пользователя на Этапе 1.0)**

```
RuntimeWarning: coroutine 'Window.center' was never awaited
embedder.cc (2575): 'FlutterEngineRemoveView' returned 'kInvalidArguments'.
Remove view info was invalid. The implicit view cannot be removed.
```

Этап 0 на той же машине запускался без ошибок — проблема всплыла
после введения маршрутизации.

**Что починено**

* `fapp/main.py`: убран синхронный вызов `page.window.center()` —
  в Flet ≥0.25 он стал корутиной, и из обычной функции его дёргать
  нельзя. Размер окна задаётся явно (1440×900), позиционированием
  управляет WM.
* `fapp/router.py`: переписан под **каноничный Flet-паттерн** — в стек
  `page.views` всегда первым кладётся корневой `/`, и только потом
  любой sub-view (`/stats`). Раньше я очищал стек и клал только
  активный View; новый Flutter-embedder воспринимал это как попытку
  удалить implicit view → ошибка `FlutterEngineRemoveView ...
  kInvalidArguments`.
* `fapp/views/_dialogs.py` (новый): кросс-версионные обёртки
  `open_dialog(page, dialog)` / `close_dialog(page, dialog)` /
  `show_snackbar(page, msg)`, работающие через `page.overlay` —
  не зависят от удалённых в новых версиях `page.show_dialog` /
  `page.pop_dialog`.
* `fapp/views/about_dialog.py`: `show_about` теперь использует
  `open_dialog`, кнопка «Закрыть» — `close_dialog`.
* `fapp/views/main_view.py`: snackbar-заглушки идут через
  `show_snackbar`; `exit_handler` больше не дёргает
  `page.window.close()` (тоже корутина в новых версиях) — просто
  `sys.exit(0)`, окно закрывается вместе с процессом.

**Регрессии**

* Поведение на старом Flet 0.84 (наша sandbox-версия) сохранено —
  все mock-Page тесты проходят: routing /↔/stats, view-pop, открытие
  About-диалога.

---

## Этап 1.1 — ещё 3 панели «Статистики» на Flet

**Что сделано**

* На Flet перенесены ещё **3 панели** хаба «Статистика» (всего теперь
  5 из 9 живые, 4 — placeholder):
  1. **Проверка времени** (`fapp/views/stats/time_check.py`) —
     цветная таблица решений за период с подсветкой быстрых ответов.
     Логика подсчёта `is_too_fast` / `is_wrong` совпадает с
     `app/editors/time_check.py`. Вместо tk-grid'а собрано
     `Row(Container, …)` с явными ширинами столбцов.
  2. **Анализ использования теории** (`fapp/views/stats/theory_analysis.py`) —
     сравнение двух периодов через `iter_legacy_lines`,
     результат — `ft.DataTable` с колонкой «Тренд» (рост/снижение/без
     изменений) и итоговой строкой снизу.
  3. **Навыки класса** (`fapp/views/stats/class_skills.py`) —
     агрегаты по ученикам выбранного класса (Освоено, В процессе,
     Средний %), читает `students.skills` JSON напрямую через sqlite,
     ровно как `ClassSkillsPanel._on_class_selected`.
* В `fapp/views/stats_view.py` соответствующие три пункта меню
  (`theory_analysis`, `class_skills`, `time_check`) переключены с
  `build_stub_panel(...)` на полноценные билдеры.

**Что пока НЕ сделано (остаётся 4 placeholder'а)**

* «Статистика класса» (`ClassSummary` — 971 строка, heatmap'ы matplotlib).
* «Статистика по заданиям» (`TaskSummary` — несколько вкладок + графики).
* «Индивидуальный анализ» (`StudentSummary` — 714 строк, plotly + matplotlib).
* «График использования теории» (`TheoryGraphPanel` — matplotlib).

  Эти панели — следующая итерация (1.2/1.3): для них планируем либо
  собирать через `flet_charts`, либо рендерить matplotlib → PNG →
  `ft.Image` (см. архитектурную заметку Этапа 1.0).

**Прочее**

* Сортировка таблиц по клику и экспорт CSV (есть в старых
  `ClassSkillsPanel._sort_tree` / `_export_csv`) — пока не
  реализованы; добавим точечно по запросу.

---

## Этап 1.0 — каркас «Статистика» + 2 живые панели

**Что сделано**

* Введена маршрутизация Flet через `ft.View` + `page.go(...)`:
  * `fapp/router.py` — единый обработчик `on_route_change` /
    `on_view_pop`. Сейчас зарегистрированы роуты `/` (главное окно) и
    `/stats` (хаб «Статистика»).
  * `fapp/main.py` теперь дёргает `router.install(page)` вместо прямой
    сборки одного экрана.
  * `build_main_view` и `build_stats_view` возвращают `ft.View`
    (раньше main_view добавлял всё на `page` напрямую).
* `fapp/views/stats_view.py` — Flet-зеркало `StatisticsHubWindow`:
  узкий левый сайдбар с 9 пунктами меню (как в старом хабе),
  активный пункт подсвечивается `Theme.PRIMARY_LIGHT`, hover-эффект,
  кнопка «← На главную» внизу сайдбара.
* Кнопка «Статистика» в главном сайдбаре теперь действительно
  открывает `/stats` (раньше показывала snackbar-заглушку).
* На Flet перенесены **2 панели** (выбраны как самые
  изолированные / без matplotlib и Treeview-сортировки):
  1. **Динамика класса** (`fapp/views/stats/class_dynamics.py`) —
     фильтры «класс / период», для каждого ученика рисуется свой
     `flet_charts.LineChart` (вместо matplotlib + scrollable Tk
     canvas). Логика чтения `test_history` через
     `app.core.test_history_repo.iter_legacy_lines` — **тот же**
     парсер, что и в старом UI.
  2. **Навыки ученика** (`fapp/views/stats/student_skills.py`) —
     четыре каскадных Dropdown (класс → фамилия → имя → отчество),
     отчёт через `SkillReports._get_report_data(...)` (чтобы данные
     были 1:1 со старым окном), отображение через `ft.DataTable`
     с цветовой маркировкой статуса и фильтрами «Задание / Статус».
* `fapp/views/stats/_stub.py` — единый «coming soon» placeholder
  для остальных 7 пунктов хаба. Когда панель будет переписана —
  просто заменим в `_menu_items()` builder с `build_stub_panel(...)`
  на полноценный билдер, без правок `stats_view.py`.
* `fapp/services/db.py` — UI-нейтральные хелперы (`load_class_list`,
  `calculate_grade`, `db_path`), чтобы Flet-панели не лезли в
  `Utils` (классу нужен tk-root).

**Что пока НЕ сделано**

* 7 из 9 панелей хаба показывают placeholder: «Статистика класса»,
  «Статистика по заданиям», «Индивидуальный анализ», «Анализ
  использования теории», «График использования теории», «Навыки
  класса», «Проверка времени». План — по 1-2 панели на следующие PR
  (Этапы 1.1, 1.2, …).
* Сортировка таблицы в «Навыки ученика» по клику на заголовок (в
  старом UI она есть через `_sort_tree`) — пока не реализована.
* В «Динамика класса» нет визуальной горизонтальной линии среднего
  и подписей-меток на точках — ради простоты порта; добавим, если
  пользователь попросит.

**Архитектурные заметки**

* Дальнейшие подэкраны статистики складываем в `fapp/views/stats/*` —
  один файл = одна панель. `stats_view.py` остаётся тонким shell'ом.
* Для всего, что хочет сложный matplotlib (`ClassSummary`,
  `TaskSummary` heatmap'ы), допускаем PNG-рендер matplotlib →
  `ft.Image` на этапах 1.x — это всё ещё быстрее, чем тащить
  `FigureCanvasTkAgg` под Flet.

---

## Этап 0 — каркас и главное окно (мерж: PR #53)

**Что сделано**

* Создан пакет `fapp/`:
  * `fapp/__init__.py`, `fapp/main.py` — bootstrap + `ft.app(...)`.
  * `fapp/state.py` — dataclass `AppState` (filepath, vers, диапазон дат).
  * `fapp/theme.py` — палитра/шрифты, зеркало `app/ui/theme.py`.
  * `fapp/services/stats.py` — `gather_solutions_statistics()`,
    выдранная из `MainPanel.gather_solutions_statistics` (60-/30-дневные
    проценты решаемости заданий 1..10) — теперь чистая функция, без UI.
  * `fapp/views/main_view.py` — главное окно: тёмный сайдбар (логотип,
    «Тестирование», «Статистика», «Администратор», «Выход»), правая
    панель с графиком.
  * `fapp/views/about_dialog.py` — модалка «Оффлайн ОГЭ» (авторы +
    описание + версия). Открывается кликом по логотипу.
  * `fapp/views/charts_panel.py` — нативный `ft.BarChart`: решаемость
    заданий 1..10 за два соседних 30-дневных периода (аналог `ax1`
    из старого `MainPanel`). Остальные 5 подграфов придут позднее.
* Добавлен `start_flet.py` в корне репо — параллельно к `start.py`.
* Добавлен этот `HISTORY.md`.

**Что пока НЕ сделано (нужно в следующих этапах)**

* Левый верхний график (`ax1`) на Flet есть, остальные пять (`ax2`..`ax6`)
  старого `MainPanel` ещё нет: лидеры обучения, динамика класса по
  оценкам, средний балл по классам, распределение оценок,
  средний балл по ученикам.
* Кнопки «Тестирование» / «Статистика» / «Администратор» — заглушки.
* Глобальный hot-key `Esc`/`Alt+F4` для выхода (в старом UI они есть
  через WM_CLOSE).
* Перетаскивание окна за заголовок (старое окно имеет
  `overrideredirect(True)` + ручной drag) — Flet desktop рисует своё
  системное обрамление, отдельный drag не нужен.

**Архитектурные заметки**

* `fapp.state.state` — глобальный singleton с состоянием. Локальные
  состояния view'ов (фильтры, выбранный ученик и т. п.) храним внутри
  замыканий или на `page.session`, чтобы не засорять глобал.
* Графики делаем нативными (`ft.BarChart`, `ft.LineChart`) везде, где
  возможно — это быстрее matplotlib и без PNG-конвертации.
  Для очень специфичных matplotlib-визуализаций (heatmap, plotly)
  на этапе их миграции допускается рендер в PNG → `ft.Image`.

---

## План следующих этапов

| Этап | Содержание |
|---|---|
| 1 | Хаб «Статистика» (`StatisticsHubWindow` → Flet view). Левое меню + панели: ClassSummary, StudentSummary, TaskSummary, ClassDynamics, Theory, StudentSkills, ClassSkills. |
| 2 | «Тестирование» (`TrainingWindow` + `OgeVariantWindow`). Самое тяжёлое: рендер заданий, изображения, таймер, черновик-canvas, NetworkGuard, ввод ответов. |
| 3 | «Администратор» (`AdminPanel` + `RecordEditor` + `LevelRecalc`). |
| 4 | Редакторы (`StudentsEditor`, `AnswersEditor`, `TimeCheck`) и навыки (Labeler, Reports, Dynamics, Analytics, UsageReport, LowCoverage). |
| 5 | Чат (`StudentChat`, `TeacherMessages`, `StudentPicker`). |
| 6 | Удаление `app/ui` (tk-зависимостей), чистка `_deps.py`, **переключение** `start.py` на `fapp.main` (та самая «одна буква» — `app.main` → `fapp.main`). Финальная оптимизация (preload, кеш, lazy import тяжёлых модулей). |

---
