# Промпт для GPT 5.5: Мгновенный запуск тестирования OfflineOGE (fapp/Flet)

## Контекст проекта

**OfflineOGE** — десктопное приложение для подготовки к ОГЭ по математике.
Оптимизируется **только Flet-вариант** (`fapp/`). Классический tkinter (`app/`) НЕ трогать.

**Точка входа:** `start_flet.py` → `fapp.main.main()` → `ft.app(target=_flet_target)`

## Архитектура fapp

```
fapp/
├── main.py              # Entry point, _bootstrap_state(), _early_preload()
├── router.py            # Маршрутизация: /, /testing, /stats, /admin
├── state.py             # AppState (filepath, vers, extra: dict)
├── theme.py             # Цветовая схема
├── services/
│   ├── db.py            # Утилиты БД (get_setting)
│   ├── data_cache.py    # Кэш студентов (TTL 24ч, thread-safe)
│   └── admin.py         # Админ-сервисы
└── views/
    ├── main_view.py     # Главный экран с кнопками навигации
    ├── testing_view.py  # ЭКРАН ТЕСТИРОВАНИЯ (SetupPanel → ActiveTestArea)
    ├── testing/
    │   └── services.py  # Логика тестов: build_session, finish_session, etc.
    ├── stats_view.py    # Статистика
    └── admin/           # Админ-панель
```

## Текущий поток запуска тестирования

1. `python start_flet.py` → `fapp.main.main()`
2. `_bootstrap_state()` — читает set.txt, заполняет state
3. `_early_preload()` в отдельном потоке — кэширует студентов, task_count, flet_charts
4. `ft.app(target=_flet_target)` — стартует Flet
5. `router.install(page)` — рендерит главный экран
6. Пользователь кликает "Тестирование" → `page.go("/testing")`
7. Router показывает loading_panel, затем импортирует `build_testing_view`
8. `TestingController.__init__` — читает студентов из data_cache, группирует, читает сессии
9. `SetupPanel.render()` — показывает форму выбора ученика
10. Пользователь выбирает ученика → `start_test()` → `services.build_session()`
11. `build_session()` → `generate_variant_images()` — генерирует вариант (БД + os.listdir × 10)

## Проблема: запуск тестирования НЕ мгновенный

**Что уже сделано хорошо:**
- `_early_preload()` в `fapp/main.py:60-82` — фоновый прогрев студентов и task_count
- `data_cache.py` — TTL-кэш студентов с thread-safe lock
- `services.py:_get_task_cache()` — кэш tasks + task_skills в `state.extra`
- `router.py` — показывает loading_panel пока импортирует view
- `services.py:282-286` — ThreadPoolExecutor для параллельного os.listdir

**Что осталось оптимизировать:**

### 1. Импорт testing_view при навигации (router.py:126-129)
При `page.go("/testing")` происходит:
```python
page.views.append(_route_loading_view(...))  # loading
page.update()                                # update
from fapp.views.testing_view import build_testing_view  # IMPОRT
page.views.pop()
page.views.append(build_testing_view(page))  # BUILD
```
Импорт `testing_view` тянет за собой:
- `PIL` (в `_DraftDialog.__init__`, testing_view.py:1272)
- `flet.canvas` (testing_view.py:1271)
- `fapp.views.stats._form` (testing_view.py:23-30) — styled_dropdown, secondary_button и т.д.
- `fapp.views._loading`, `fapp.views._dialogs`

### 2. TestingController инициализация (testing_view.py:68-89)
При создании контроллера:
- `data_cache.get_students()` — уже закэшировано, OK
- `services.group_students()` — быстрая операция, OK
- `services.get_sessions()` — чтение JSON файла, OK
- Но всё это синхронно в main thread

### 3. build_session — генерация варианта (services.py:329-360)
Самая тяжёлая операция:
- `_get_task_cache()` — если не закэширован, 2 SQL запроса к БД
- `generate_variant_images()` — 10 параллельных os.listdir + weighted choice
- `generate_variant_number()` — подбор уникального номера варианта

### 4. PIL импортируется при каждом входе в тестирование
`_DraftDialog.__init__` делает `from PIL import Image, ImageDraw` (testing_view.py:1272).
Это происходит даже если пользователь НЕ открывает черновик.

## Задача

**Сделать субсекундный (< 500 мс) запуск экрана тестирования от клика до SetupPanel.**

## Конкретные шаги оптимизации

### Шаг 1: Предзагрузка testing-specific данных в _early_preload

В `fapp/main.py:60-82` добавить прогрев:
```python
def _early_preload() -> None:
    # ... существующий код ...

    # Прогрев кэша задач для тестирования
    try:
        from fapp.views.testing.services import _get_task_cache
        _get_task_cache(fp)  # закэширует tasks + task_skills в state.extra
    except Exception:
        pass

    # Прогрев sessions
    try:
        from fapp.views.testing.services import get_sessions
        state.extra["testing_sessions"] = get_sessions(fp)
    except Exception:
        pass

    # Прогрев answer_map
    try:
        from app.core.tasks_repository import get_answer_map
        get_answer_map(fp)  # если есть кэширование
    except Exception:
        pass
```

### Шаг 2: Перенести PIL импорт в момент использования

В `testing_view.py` строка 1272:
```python
# БЫЛО:
def __init__(self, page: ft.Page, *, image_src: str | None = None) -> None:
    import flet.canvas as cv
    from PIL import Image, ImageDraw

# СТАЛО: импорт только при первом открытии черновика
def __init__(self, page: ft.Page, *, image_src: str | None = None) -> None:
    import flet.canvas as cv
    self._cv = cv
    self._image = None  # ленивый импорт
    self._image_draw = None

def _ensure_pil(self):
    if self._image is None:
        from PIL import Image, ImageDraw
        self._image = Image
        self._image_draw = ImageDraw
```

### Шаг 3: Асинхронная инициализация TestingController

Вместо синхронного чтения данных в `__init__`:
```python
class TestingController:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self.state = ViewState()
        self.content = ft.Container(expand=True)
        self._data_ready = asyncio.Event()
        # Не блокируем — данные загрузятся в build_view

    async def _load_data(self) -> None:
        loop = asyncio.get_event_loop()
        cached_students = await loop.run_in_executor(
            None, data_cache.get_students, state.filepath
        )
        self.students = [...]
        self.grouped = services.group_students(self.students)
        cached = state.extra.get("testing_sessions")
        if cached is None:
            cached = await loop.run_in_executor(
                None, services.get_sessions, state.filepath
            )
            state.extra["testing_sessions"] = cached
        self.sessions = cached
        self._data_ready.set()

    def build_view(self) -> ft.View:
        # Запускаем загрузку, но сразу показываем skeleton
        asyncio.create_task(self._load_data())
        self.render_selector()  # покажет SetupPanel с loading состоянием
        return ft.View(...)
```

### Шаг 4: Предзагрузка варианта при выборе ученика

Когда пользователь выбрал ученика в SetupPanel — начать генерацию варианта заранее:
```python
# В _update_selected, когда student определён:
if student:
    # Фоновая предзагрузка варианта
    self._prefetch_future = asyncio.to_thread(
        services.build_session, state.filepath, student, restore=False, test_date=test_date
    )
```

### Шаг 5: Убрать styled_dropdown импорты из testing_view

`fapp.views.stats._form` содержит styled_dropdown, secondary_button и т.д.
Эти компоненты нужны только для SetupPanel. Варианты:
- Вынести их в отдельный `fapp.views._components` (лёгкий импорт)
- Или создать упрощённые версии только для тестирования

### Шаг 6: Кэш os.listdir результатов

В `services.py:272-286` os.listdir вызывается каждый раз при генерации варианта.
Добавить кэш:
```python
_dir_cache: dict[str, tuple[float, list[str]]] = {}  # path -> (mtime, files)

def _list_dir_cached(directory_path: str) -> list[str]:
    try:
        mtime = os.path.getmtime(directory_path)
        cached = _dir_cache.get(directory_path)
        if cached and cached[0] == mtime:
            return cached[1]
    except OSError:
        pass
    files = [f for f in os.listdir(directory_path) if os.path.isfile(os.path.join(directory_path, f))]
    _dir_cache[directory_path] = (mtime, files)
    return files
```

### Шаг 7: Добавить замер времени

В `router.py` добавить логирование:
```python
def render(route: str | None) -> None:
    import time
    t0 = time.perf_counter()
    # ... render logic ...
    elapsed = time.perf_counter() - t0
    print(f"[perf] render {route}: {elapsed*1000:.0f}ms", file=sys.stderr)
```

## Целевые метрики

| Метрика | Было (оценка) | Цель |
|---------|---------------|------|
| Клик → SetupPanel | 1000-3000 мс | < 500 мс |
| Выбор ученика → вариант готов | 500-2000 мс | < 300 мс (prefetch) |
| Память при входе в тестирование | ~200 MB | < 150 MB |

## Критерии приёмки

1. [ ] Клик "Тестирование" → SetupPanel виден < 500 мс
2. [ ] PIL импортируется ТОЛЬКО при открытии черновика
3. [ ] Кэш задач预热 в _early_preload при старте приложения
4. [ ] os.listdir результатов кэшируется между генерациями
5. [ ] `python start_flet.py` работает без ошибок
6. [ ] `python start.py` НЕ сломан (не трогать app/)

## Запреты

- НЕ трогать `app/` — только `fapp/`
- НЕ удалять существующий функционал
- НЕ добавлять новые внешние зависимости
- НЕ менять структуру БД
- НЕ ломать `python start.py`

## Файлы для изменения

1. `fapp/main.py` — расширить `_early_preload()`
2. `fapp/router.py` — добавить perf-лог, оптимизировать импорт
3. `fapp/views/testing_view.py` — ленивый PIL, асинхронная инициализация
4. `fapp/views/testing/services.py` — кэш os.listdir
5. `fapp/services/data_cache.py` — возможно, расширить для task_cache
