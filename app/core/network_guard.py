"""Auto-split from start.py (classes: NetworkGuard)."""

import os
import socket
import subprocess
import sys
import time

from app import _state
from app.core import settings_repo


class NetworkGuard:
    """Блокировка / разблокировка интернета на время теста.

    Все методы — статические; `NetworkGuard.block_internet` / `NetworkGuard.unblock_internet` вызываются
    при запуске и завершении программы, `NetworkGuard.check_internet` крутится в фоне как
    демон-поток если в таблице ``settings`` (ключ ``internet_control``) записана единица.
    """

    RULE_BLOCK = "OGE_BlockInternet"
    RULE_ALLOW_LAN = "OGE_AllowLAN"

    @staticmethod
    def _rule_exists(name: str) -> bool:
        """Есть ли правило брандмауэра с таким именем."""
        if sys.platform != "win32":
            return False
        try:
            result = subprocess.run(
                [
                    "netsh", "advfirewall", "firewall", "show", "rule",
                    f"name={name}",
                ],
                check=False,
                capture_output=True,
            )
        except Exception:
            return False
        output = (result.stdout or b"") + (result.stderr or b"")
        return name.encode() in output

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
        Если правил блокировки нет (контроль интернета выключен), ничего
        не делает и не пишет запись в журнал.
        """
        try:
            if sys.platform != "win32":
                return

            blocked = NetworkGuard._rule_exists(
                NetworkGuard.RULE_BLOCK
            ) or NetworkGuard._rule_exists(NetworkGuard.RULE_ALLOW_LAN)
            if not blocked:
                return

            subprocess.run([
                'netsh', 'advfirewall', 'firewall', 'delete', 'rule',
                f'name={NetworkGuard.RULE_BLOCK}'
            ], check=False, capture_output=True)

            subprocess.run([
                'netsh', 'advfirewall', 'firewall', 'delete', 'rule',
                f'name={NetworkGuard.RULE_ALLOW_LAN}'
            ], check=False, capture_output=True)

            utils = getattr(_state, "utils", None)
            if utils is not None:
                utils.filelog("Блокировка интернета снята")
        except Exception as e:
            print(f"Ошибка снятия блокировки интернета: {e}")

    @staticmethod
    def block_internet():
        """Блокирует интернет через Windows Firewall, оставляя локальную сеть.

        На не-Windows системах функция корректно завершается без ошибки —
        блокировка через ``netsh`` доступна только в Windows.
        """
        try:

            if settings_repo.get_int_setting(_state.filepath, "internet_control", 0) != 1:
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
                f'name={NetworkGuard.RULE_BLOCK}',
                'dir=out',
                'action=block',
                'remoteip=0.0.0.0-255.255.255.255'
            ], check=False, capture_output=True)


            subprocess.run([
                'netsh', 'advfirewall', 'firewall', 'add', 'rule',
                f'name={NetworkGuard.RULE_ALLOW_LAN}',
                'dir=out',
                'action=allow',
                'remoteip=192.168.0.0/16,10.0.0.0/8,172.16.0.0/12,127.0.0.1'
            ], check=False, capture_output=True)

            _state.utils.filelog("Интернет заблокирован (локальная сеть разрешена)")
        except Exception as e:
            print(f"Ошибка блокировки интернета: {e}")

