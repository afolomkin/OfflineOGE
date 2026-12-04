"""Одна запущенная копия OfflineOGE на компьютер.

Второй запуск не открывает второе главное окно и ничего не спрашивает:

* если уже работает копия с окном — окно разворачивается и поднимается,
  а новый процесс молча выходит;
* если копия висит в памяти без окна или не отвечает — она закрывается,
  и запуск продолжается.

Так ученик не может случайно закрыть работающую программу во время теста
или открыть два перекрывающихся окна. При автообновлении старая копия
закрывается принудительно, чтобы новая версия точно стартовала.

Запущенные копии отмечаются маленькими JSON-файлами в общей для компьютера
папке ``%PUBLIC%\\OfflineOGE\\instances``. В файле хранится PID и время
создания процесса: старые записи не блокируют запуск, а чужой процесс,
которому достался тот же PID, не будет завершён по ошибке.
"""

from __future__ import annotations

import atexit
import ctypes
import json
import os
import signal
import socket
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from typing import Callable

_IS_WINDOWS = sys.platform == "win32"

#: Сколько секунд ждать, пока старая копия завершится при автообновлении.
_UPDATE_RESTART_WAIT = 15.0
#: Допустимое расхождение времени создания процесса, секунд.
_CREATED_TOLERANCE = 10.0
#: Сколько ждать освобождения стартового мьютекса.
_STARTUP_MUTEX_WAIT_MS = 15_000
#: Сколько ждать освобождения мьютекса при проверке перед обновлением.
_UPDATE_MUTEX_WAIT_MS = 2_000
#: Возраст копии, которую ещё можно считать «стартующей»: её окно может
#: появиться через несколько секунд после регистрации.
_STARTING_GRACE_SECONDS = 60.0
#: Сколько ждать появления окна у только что запущенной копии.
_STARTING_WINDOW_WAIT = 20.0
#: Сколько ждать ответа окна при проверке, не завис ли процесс.
_WINDOW_PING_TIMEOUT_MS = 400

_claim: "InstanceClaim | None" = None
_instances_cache: "str | None" = None
_startup_handle = None
_startup_owned = False

if _IS_WINDOWS:
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    _WNDENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
    )

    _kernel32.CreateMutexW.argtypes = [
        wintypes.LPVOID,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    ]
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD
    _kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
    _kernel32.ReleaseMutex.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.GetCurrentProcess.argtypes = []
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.GetExitCodeProcess.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    _kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
        ctypes.POINTER(wintypes.FILETIME),
    ]
    _kernel32.GetProcessTimes.restype = wintypes.BOOL
    _kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateProcess.restype = wintypes.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    _kernel32.CreateToolhelp32Snapshot.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.Process32FirstW.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_PROCESSENTRY32W),
    ]
    _kernel32.Process32FirstW.restype = wintypes.BOOL
    _kernel32.Process32NextW.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_PROCESSENTRY32W),
    ]
    _kernel32.Process32NextW.restype = wintypes.BOOL

    _user32.MessageBoxW.argtypes = [
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.UINT,
    ]
    _user32.MessageBoxW.restype = ctypes.c_int
    _user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
    _user32.EnumWindows.restype = wintypes.BOOL
    _user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    _user32.PostMessageW.restype = wintypes.BOOL
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.IsIconic.restype = wintypes.BOOL
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.ShowWindow.restype = wintypes.BOOL
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.SetForegroundWindow.restype = wintypes.BOOL
    _user32.BringWindowToTop.argtypes = [wintypes.HWND]
    _user32.BringWindowToTop.restype = wintypes.BOOL
    _user32.SendMessageTimeoutW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
        wintypes.UINT,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    _user32.SendMessageTimeoutW.restype = ctypes.c_size_t

_MUTEX_NAME = "Global\\OfflineOGE.SingleInstance.Startup"
_LOCAL_MUTEX_NAME = "Local\\OfflineOGE.SingleInstance.Startup"
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROCESS_TERMINATE = 0x0001
_STILL_ACTIVE = 259
_WAIT_OBJECT_0 = 0
_WAIT_ABANDONED = 0x80
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_TH32CS_SNAPPROCESS = 0x2
_WM_CLOSE = 0x0010
_WM_NULL = 0x0000
_SMTO_BLOCK = 0x0001
_SMTO_ABORTIFHUNG = 0x0002
_SW_SHOW = 5
_SW_RESTORE = 9
_MB_ICONWARNING = 0x00000030


@dataclass
class InstanceInfo:
    """Одна работающая копия программы."""

    pid: int
    created_at: float = 0.0
    path: str = ""
    version: str = ""
    started_at: float = 0.0
    exe: str = ""
    source: str = "registry"
    #: Дополнительные процессы одной копии (например, bootloader onefile).
    extra: tuple[tuple[int, float], ...] = ()

    @property
    def processes(self) -> tuple[tuple[int, float], ...]:
        return ((self.pid, self.created_at), *self.extra)

    @property
    def pids(self) -> tuple[int, ...]:
        return tuple(pid for pid, _ in self.processes)


@dataclass
class InstanceClaim:
    """Файл-отметка текущего процесса; удаляется при выходе."""

    path: str
    pid: int
    released: bool = False

    def release(self) -> None:
        if self.released:
            return
        self.released = True
        if self.path:
            try:
                os.remove(self.path)
            except OSError:
                pass


def _candidate_dirs() -> list[str]:
    dirs: list[str] = []
    public = os.environ.get("PUBLIC")
    if public:
        dirs.append(os.path.join(public, "OfflineOGE", "instances"))
    program_data = os.environ.get("PROGRAMDATA")
    if program_data:
        dirs.append(os.path.join(program_data, "OfflineOGE", "instances"))
    dirs.append(os.path.join(tempfile.gettempdir(), "OfflineOGE", "instances"))
    # Без повторов: PUBLIC и PROGRAMDATA могут указывать в одно место.
    result: list[str] = []
    seen: set[str] = set()
    for path in dirs:
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def _instances_dir() -> str:
    """Общая папка для отметок. Пустая строка — защита недоступна."""
    global _instances_cache
    if _instances_cache is not None:
        return _instances_cache
    for path in _candidate_dirs():
        try:
            os.makedirs(path, exist_ok=True)
            probe = os.path.join(path, f".probe_{os.getpid()}_{uuid.uuid4().hex}")
            with open(probe, "w", encoding="utf-8") as stream:
                stream.write("")
            os.remove(probe)
        except OSError:
            continue
        _instances_cache = path
        return path
    _instances_cache = ""
    return ""


def _filetime_to_unix(value: "wintypes.FILETIME") -> float:
    ticks = (int(value.dwHighDateTime) << 32) | int(value.dwLowDateTime)
    if not ticks:
        return 0.0
    return ticks / 10_000_000 - 11_644_473_600


def _process_creation_time_handle(handle) -> float:
    if not _IS_WINDOWS:
        return 0.0
    creation = wintypes.FILETIME()
    exit_time = wintypes.FILETIME()
    kernel = wintypes.FILETIME()
    user = wintypes.FILETIME()
    ok = _kernel32.GetProcessTimes(
        handle,
        ctypes.byref(creation),
        ctypes.byref(exit_time),
        ctypes.byref(kernel),
        ctypes.byref(user),
    )
    return _filetime_to_unix(creation) if ok else 0.0


def _process_creation_time(pid: int) -> float:
    if not _IS_WINDOWS:
        return 0.0
    handle = _kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return 0.0
    try:
        return _process_creation_time_handle(handle)
    finally:
        _kernel32.CloseHandle(handle)


def _image_path_from_handle(handle) -> str:
    if not _IS_WINDOWS:
        return ""
    size = wintypes.DWORD(32768)
    buffer = ctypes.create_unicode_buffer(size.value)
    if _kernel32.QueryFullProcessImageNameW(
        handle, 0, buffer, ctypes.byref(size)
    ):
        return buffer.value
    return ""


def _process_image_path(pid: int) -> str:
    if not _IS_WINDOWS:
        return ""
    handle = _kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return ""
    try:
        return _image_path_from_handle(handle)
    finally:
        _kernel32.CloseHandle(handle)


def _same_path(left: str, right: str) -> bool:
    if not left or not right:
        return False
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(
        os.path.abspath(right)
    )


def _is_process_alive(pid: int, created_at: float = 0.0, exe: str = "") -> bool:
    if pid <= 0:
        return False
    if not _IS_WINDOWS:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True
    handle = _kernel32.OpenProcess(
        _PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        # Нет прав на чтение (например, копия запущена от администратора):
        # считаем живой, чтобы не открыть вторую копию молча.
        return ctypes.get_last_error() == 5
    try:
        code = wintypes.DWORD()
        if not _kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        if code.value != _STILL_ACTIVE:
            return False
        actual_created = _process_creation_time_handle(handle)
        if (
            created_at
            and actual_created
            and abs(actual_created - created_at) > _CREATED_TOLERANCE
        ):
            return False
        if exe:
            image = _image_path_from_handle(handle)
            if image and not _same_path(image, exe):
                return False
        return True
    finally:
        _kernel32.CloseHandle(handle)


def _is_info_alive(info: InstanceInfo) -> bool:
    return any(
        _is_process_alive(pid, created_at, info.exe)
        for pid, created_at in info.processes
    )


def _remove_file(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _load_instance(path: str) -> InstanceInfo | None:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
        pid = int(data["pid"])
        if pid <= 0:
            return None
        return InstanceInfo(
            pid=pid,
            created_at=float(data.get("created_at") or 0),
            path=path,
            version=str(data.get("version") or ""),
            started_at=float(data.get("started_at") or 0),
            exe=str(data.get("exe") or ""),
            source="registry",
        )
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _register_self(directory: str, version: str) -> InstanceClaim:
    pid = os.getpid()
    filename = f"instance_{pid}_{uuid.uuid4().hex}.json"
    path = os.path.join(directory, filename)
    temporary = path + ".tmp"
    data = {
        "pid": pid,
        "created_at": _process_creation_time(pid),
        "started_at": time.time(),
        "version": version,
        "exe": os.path.abspath(sys.executable),
        "host": socket.gethostname(),
        "user": _current_user(),
    }
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    os.replace(temporary, path)
    return InstanceClaim(path=path, pid=pid)


def _current_user() -> str:
    try:
        import getpass

        return getpass.getuser()
    except Exception:
        return ""


def _scan_registry(
    directory: str,
    *,
    exclude_pids: set[int],
    cleanup: bool = True,
) -> list[InstanceInfo]:
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    found: dict[int, InstanceInfo] = {}
    for name in names:
        if not name.startswith("instance_") or not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        info = _load_instance(path)
        if info is None:
            continue
        if info.pid in exclude_pids:
            continue
        if _is_info_alive(info):
            found.setdefault(info.pid, info)
        elif cleanup:
            _remove_file(path)
    return list(found.values())


def _iter_processes():
    if not _IS_WINDOWS:
        return
    snapshot = _kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == _INVALID_HANDLE_VALUE:
        return
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not _kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return
        while True:
            yield (
                int(entry.th32ProcessID),
                int(entry.th32ParentProcessID),
                str(entry.szExeFile),
            )
            if not _kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        _kernel32.CloseHandle(snapshot)


def _find_legacy_processes(registry_pids: set[int]) -> list[InstanceInfo]:
    """Находит копии, запущенные до появления файлов-отметок.

    Сравниваем полный путь exe, поэтому чужие процессы с тем же именем
    не затрагиваются. Текущий процесс и его непосредственный родитель
    (bootloader PyInstaller onefile) пропускаются.
    """
    if not _IS_WINDOWS or not getattr(sys, "frozen", False):
        return []
    current_exe = os.path.abspath(sys.executable)
    current_name = os.path.basename(current_exe).lower()
    processes = list(_iter_processes())
    all_children: dict[int, list[int]] = {}
    for pid, ppid, _name in processes:
        all_children.setdefault(ppid, []).append(pid)
    # Не трогаем себя, своего родителя-bootloader и свои дочерние процессы
    # (например, проверку обновления).
    skip = {os.getpid(), os.getppid()}
    stack = [os.getpid()]
    while stack:
        parent = stack.pop()
        for child in all_children.get(parent, []):
            if child not in skip:
                skip.add(child)
                stack.append(child)
    candidates: dict[int, tuple[int, float]] = {}
    for pid, ppid, name in processes:
        if pid in skip or name.lower() != current_name:
            continue
        if not _same_path(_process_image_path(pid), current_exe):
            continue
        candidates[pid] = (ppid, _process_creation_time(pid))
    if not candidates:
        return []

    children: dict[int, list[int]] = {}
    for pid, (ppid, _created) in candidates.items():
        children.setdefault(ppid, []).append(pid)

    result: list[InstanceInfo] = []
    for root, (_ppid, root_created) in candidates.items():
        if _ppid in candidates:
            continue
        tree: list[int] = []
        stack = [root]
        while stack:
            pid = stack.pop()
            tree.append(pid)
            stack.extend(children.get(pid, []))
        if any(pid in registry_pids for pid in tree):
            # Эту копию уже нашли по файлу-отметке.
            continue
        extra = tuple(
            (pid, candidates[pid][1]) for pid in tree if pid != root
        )
        result.append(
            InstanceInfo(
                pid=root,
                created_at=root_created,
                exe=current_exe,
                source="process",
                extra=extra,
            )
        )
    return result


def _live_instances(directory: str, *, cleanup: bool = True) -> list[InstanceInfo]:
    # Отметку родителя-старой копии (например, при автообновлении) видеть
    # нужно, иначе новый exe запустится рядом с ещё не закрытым старым.
    registry = _scan_registry(
        directory,
        exclude_pids={os.getpid()},
        cleanup=cleanup,
    )
    registry_pids = {info.pid for info in registry}
    legacy = _find_legacy_processes(registry_pids)
    merged: dict[int, InstanceInfo] = {}
    for info in registry + legacy:
        merged.setdefault(info.pid, info)
    return sorted(
        merged.values(),
        key=lambda item: (item.started_at or 0.0, item.pid),
    )


def _acquire_startup_mutex(timeout_ms: int):
    if not _IS_WINDOWS:
        return 1
    handle = _kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    if not handle:
        # В некоторых сессиях глобальный объект недоступен. Локальный
        # мьютекс всё равно сериализует запуск, а общий список копий
        # лежит в %PUBLIC% и виден всем пользователям.
        handle = _kernel32.CreateMutexW(None, False, _LOCAL_MUTEX_NAME)
    if not handle:
        return None
    result = _kernel32.WaitForSingleObject(handle, timeout_ms)
    if result in (_WAIT_OBJECT_0, _WAIT_ABANDONED):
        return handle
    _kernel32.CloseHandle(handle)
    return None


def _release_startup_mutex(handle) -> None:
    if not _IS_WINDOWS or not handle:
        return
    _kernel32.ReleaseMutex(handle)
    _kernel32.CloseHandle(handle)


def begin_startup() -> bool:
    """Занимает стартовый слот ещё до проверки обновления.

    Держим его до регистрации в ``ensure_single_instance``: так два
    одновременных запуска не начнут обновление и регистрацию наперегонки.
    """
    global _startup_handle, _startup_owned
    if _startup_owned:
        return True
    handle = _acquire_startup_mutex(_STARTUP_MUTEX_WAIT_MS)
    if handle is None:
        return False
    _startup_handle = handle
    _startup_owned = True
    atexit.register(_release_startup_guard)
    return True


def _release_startup_guard() -> None:
    global _startup_handle, _startup_owned
    handle = _startup_handle
    _startup_handle = None
    _startup_owned = False
    if handle is not None:
        _release_startup_mutex(handle)


def _post_close(pid: int) -> None:
    if not _IS_WINDOWS:
        return

    def callback(hwnd, _lparam):
        window_pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
        if window_pid.value == pid:
            _user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        return True

    _user32.EnumWindows(_WNDENUMPROC(callback), 0)


def _visible_windows(pid: int) -> list[int]:
    """Видимые окна процесса с заголовком — главное окно копии."""
    if not _IS_WINDOWS or pid <= 0:
        return []
    found: list[int] = []

    def callback(hwnd, _lparam):
        window_pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
        if window_pid.value != pid:
            return True
        if not _user32.IsWindowVisible(hwnd):
            return True
        if _user32.GetWindowTextLengthW(hwnd) <= 0:
            return True
        found.append(hwnd)
        return True

    _user32.EnumWindows(_WNDENUMPROC(callback), 0)
    return found


def _window_responds(hwnd: int) -> bool:
    """Отвечает ли окно на сообщение (не завис ли его процесс)."""
    if not _IS_WINDOWS:
        return False
    result = ctypes.c_size_t()
    try:
        return bool(
            _user32.SendMessageTimeoutW(
                hwnd,
                _WM_NULL,
                0,
                0,
                _SMTO_BLOCK | _SMTO_ABORTIFHUNG,
                _WINDOW_PING_TIMEOUT_MS,
                ctypes.byref(result),
            )
        )
    except Exception:  # noqa: BLE001 — проверка не должна мешать запуску
        return False


def _bring_to_front(hwnd: int) -> None:
    """Разворачивает и поднимает окно уже работающей копии."""
    if not _IS_WINDOWS:
        return
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, _SW_RESTORE)
        else:
            _user32.ShowWindow(hwnd, _SW_SHOW)
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
    except Exception:  # noqa: BLE001 — фокус не важнее запуска
        pass


def _focus_running(instances: list[InstanceInfo]) -> bool:
    """Поднимает живую копию с отвечающим окном.

    ``False`` — ни у одной копии нет окна (или все окна зависли), значит
    это остатки в памяти, которые нужно закрыть.
    """
    for info in instances:
        for pid in info.pids:
            for hwnd in _visible_windows(pid):
                if _window_responds(hwnd):
                    _bring_to_front(hwnd)
                    return True
    return False


def _wait_for_window(instances: list[InstanceInfo], timeout: float) -> bool:
    """Ждёт, пока стартующая копия покажет окно и ответит на него."""
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        if _focus_running(instances):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


def _started_recently(
    info: InstanceInfo,
    limit: float = _STARTING_GRACE_SECONDS,
) -> bool:
    """Копия могла запуститься только что и ещё не показать окно."""
    return bool(info.started_at) and (time.time() - info.started_at) < limit


def _terminate_process(pid: int) -> bool:
    if pid <= 0:
        return False
    if not _IS_WINDOWS:
        try:
            os.kill(pid, signal.SIGTERM)
            return True
        except OSError:
            return False
    handle = _kernel32.OpenProcess(
        _PROCESS_TERMINATE | _PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        pid,
    )
    if not handle:
        return False
    try:
        return bool(_kernel32.TerminateProcess(handle, 1))
    finally:
        _kernel32.CloseHandle(handle)


def _wait_until_dead(instances: list[InstanceInfo], timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(_is_info_alive(info) for info in instances):
            return True
        time.sleep(0.2)
    return not any(_is_info_alive(info) for info in instances)


def _cleanup_files(instances: list[InstanceInfo]) -> None:
    for info in instances:
        if info.path and not _is_info_alive(info):
            _remove_file(info.path)


def _close_instances(instances: list[InstanceInfo]) -> bool:
    for info in instances:
        for pid in info.pids:
            _post_close(pid)
    if _wait_until_dead(instances, 3.0):
        _cleanup_files(instances)
        return True

    for info in instances:
        for pid, created_at in info.processes:
            if _is_process_alive(pid, created_at, info.exe):
                _terminate_process(pid)
    if _wait_until_dead(instances, 3.0):
        _cleanup_files(instances)
        return True

    _cleanup_files(instances)
    return not any(_is_info_alive(info) for info in instances)


def describe_instances(instances: list[InstanceInfo]) -> str:
    lines: list[str] = []
    for info in instances[:6]:
        parts = [f"PID {info.pid}"]
        if info.version:
            parts.append(f"версия {info.version}")
        if info.started_at:
            parts.append(
                "запущена "
                + time.strftime("%H:%M", time.localtime(info.started_at))
            )
        if info.source == "process":
            parts.append("старая версия")
        lines.append(" · ".join(parts))
    if len(instances) > 6:
        lines.append(f"… и ещё {len(instances) - 6}")
    return "\n".join(lines)


def _notify_native(title: str, text: str) -> None:
    if _IS_WINDOWS:
        _user32.MessageBoxW(None, text, title, 0x00000000 | _MB_ICONWARNING)
        return
    # Показывать нечем (нет Qt-колбэка) — остаётся консоль/журнал.
    print(f"[single_instance] {title}: {text}")


def _notify(
    callback: Callable[[str, str], None] | None,
    title: str,
    text: str,
) -> None:
    if callback is not None:
        try:
            callback(title, text)
            return
        except Exception:
            pass
    _notify_native(title, text)


def update_would_conflict() -> bool:
    """Есть ли уже работающая копия (проверка перед автообновлением)."""
    directory = _instances_dir()
    if not directory:
        return False
    if _startup_owned:
        # Стартовый слот уже наш (begin_startup) — не берём его повторно.
        try:
            return bool(_live_instances(directory, cleanup=True))
        except Exception as exc:
            print(f"[single_instance] проверка запущенных копий: {exc}")
            return False
    mutex = _acquire_startup_mutex(_UPDATE_MUTEX_WAIT_MS)
    if mutex is None:
        # Другая копия сейчас регистрируется — обновление лучше отложить.
        return True
    try:
        return bool(_live_instances(directory, cleanup=True))
    except Exception as exc:
        print(f"[single_instance] проверка запущенных копий: {exc}")
        return False
    finally:
        _release_startup_mutex(mutex)


def ensure_single_instance(
    version: str = "",
    *,
    confirm: Callable[[list[InstanceInfo]], bool] | None = None,
    notify: Callable[[str, str], None] | None = None,
) -> bool:
    """Проверяет и занимает единственный слот запуска.

    Обычный второй запуск ничего не спрашивает:

    * работает копия с окном — оно поднимается, а этот процесс выходит;
    * копия висит без окна или не отвечает — она закрывается, запуск идёт
      дальше.

    ``confirm`` оставлен для явного диалога (диагностика, отладка).
    ``False`` — запуск нужно прекратить. ``True`` — можно продолжать.
    """
    global _claim
    if _claim is not None:
        if _startup_owned:
            _release_startup_guard()
        return True

    directory = _instances_dir()
    if not directory:
        print(
            "[single_instance] общая папка недоступна — "
            "защита от второго запуска отключена"
        )
        if _startup_owned:
            _release_startup_guard()
        return True

    owned = _startup_owned and _startup_handle is not None
    mutex = (
        _startup_handle
        if owned
        else _acquire_startup_mutex(_STARTUP_MUTEX_WAIT_MS)
    )
    if mutex is None:
        # Первая копия как раз регистрируется: новое окно не нужно, а
        # диалог только мешает. Выходим молча — рабочий экземпляр появится.
        print("[single_instance] запуск уже идёт — этот процесс закрывается")
        return False

    try:
        restart = os.environ.get("OFFLINEOGE_UPDATE_RESTART") == "1"
        instances = _live_instances(directory, cleanup=True)
        if instances and restart:
            # Автообновление запускает новый exe, пока старый ещё завершается.
            if _wait_until_dead(instances, _UPDATE_RESTART_WAIT):
                instances = _live_instances(directory, cleanup=True)

        if instances:
            if confirm is not None:
                # Явный диалог — только если вызывающий его передал.
                if not confirm(instances):
                    return False
                if not _close_instances(instances):
                    return _cannot_close(notify)
            elif restart:
                # Новая версия должна стартовать: старую копию закрываем.
                if not _close_instances(instances):
                    return _cannot_close(notify)
            elif not _IS_WINDOWS:
                # Без Win32 не умеем ни поднять чужое окно, ни отличить
                # зависшую копию от живой — молча выходим, не убивая её.
                print("[single_instance] программа уже запущена")
                return False
            else:
                # Живая копия с окном — поднимаем её, второй экземпляр не нужен.
                if _focus_running(instances):
                    return False
                # Копия могла только что запуститься и ещё не показать окно.
                if any(_started_recently(info) for info in instances):
                    if _wait_for_window(instances, _STARTING_WINDOW_WAIT):
                        return False
                # Окна так и нет — это зависшая копия: закрываем и стартуем.
                if not _close_instances(instances):
                    return _cannot_close(notify)

            instances = _live_instances(directory, cleanup=True)
            if instances:
                return _cannot_close(notify)

        try:
            _claim = _register_self(directory, version)
        except OSError as exc:
            # Не блокируем работу из-за прав на общую папку.
            print(f"[single_instance] не удалось создать отметку запуска: {exc}")
            return True
        atexit.register(_release_claim)
        return True
    finally:
        if owned:
            _release_startup_guard()
        else:
            _release_startup_mutex(mutex)


def _cannot_close(notify: Callable[[str, str], None] | None) -> bool:
    """Сообщает, что старая копия не закрылась, и запрещает запуск."""
    _notify(
        notify,
        "Не удалось закрыть старую копию",
        "Программа уже запущена и не отвечает. Закройте её через "
        "Диспетчер задач и попробуйте снова.",
    )
    return False


def _release_claim() -> None:
    global _claim
    if _claim is not None:
        _claim.release()
        _claim = None


__all__ = [
    "InstanceInfo",
    "begin_startup",
    "describe_instances",
    "ensure_single_instance",
    "update_would_conflict",
]