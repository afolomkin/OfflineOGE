"""Auto-split from start.py (classes: NetworkGuard)."""

from app._deps import *  # noqa: F401,F403
from app import _state


class NetworkGuard:
    """Блокировка / разблокировка интернета на время теста.

    Все методы — статические; `NetworkGuard.block_internet` / `NetworkGuard.unblock_internet` вызываются
    при запуске и завершении программы, `NetworkGuard.check_internet` крутится в фоне как
    демон-поток если в `internet.txt` записана единица.
    """

    @staticmethod
    def check_internet():
        """Проверяет internet."""
        while True:
            try:
                host = socket.gethostbyname("ya.ru")
                s = socket.create_connection((host, 80), 2)
                s.close()
                print("Интернет появился! Остановка программы.")
                os._exit(1)
            except socket.error:
                print("Интернет отсутствует. Повторная проверка через 5 секунд.")
                time.sleep(5)

    @staticmethod
    def unblock_internet():
        """Снимает блокировку интернета.

        На не-Windows системах функция корректно завершается без ошибки —
        снятие блокировки через ``netsh`` доступно только в Windows.
        """
        try:
            if sys.platform != "win32":
                return


            subprocess.run([
                'netsh', 'advfirewall', 'firewall', 'delete', 'rule',
                'name=OGE_BlockInternet'
            ], check=False, capture_output=True)

            subprocess.run([
                'netsh', 'advfirewall', 'firewall', 'delete', 'rule',
                'name=OGE_AllowLAN'
            ], check=False, capture_output=True)

            _state.utils.filelog("Блокировка интернета снята")
        except Exception as e:
            print(f"Ошибка снятия блокировки интернета: {e}")

    @staticmethod
    def block_internet():
        """Блокирует интернет через Windows Firewall, оставляя локальную сеть.

        На не-Windows системах функция корректно завершается без ошибки —
        блокировка через ``netsh`` доступна только в Windows.
        """
        try:

            internet_path = os.path.join(_state.filepath, "internet.txt")
            if os.path.exists(internet_path):
                with open(internet_path, "r", encoding="utf-8") as f:
                    value = f.read().strip()
                    if value != '1':
                        return
            else:
                return

            if sys.platform != "win32":

                try:
                    _state.utils.filelog(
                        "Блокировка интернета пропущена: поддерживается только на Windows"
                    )
                except Exception:
                    pass
                return


            subprocess.run([
                'netsh', 'advfirewall', 'firewall', 'add', 'rule',
                'name=OGE_BlockInternet',
                'dir=out',
                'action=block',
                'remoteip=0.0.0.0-255.255.255.255'
            ], check=False, capture_output=True)


            subprocess.run([
                'netsh', 'advfirewall', 'firewall', 'add', 'rule',
                'name=OGE_AllowLAN',
                'dir=out',
                'action=allow',
                'remoteip=192.168.0.0/16,10.0.0.0/8,172.16.0.0/12,127.0.0.1'
            ], check=False, capture_output=True)

            _state.utils.filelog("Интернет заблокирован (локальная сеть разрешена)")
        except Exception as e:
            print(f"Ошибка блокировки интернета: {e}")

