"""Голосовой ввод ответов через speech_recognition + Google Web Speech API."""

import threading
import speech_recognition as sr


_recognizer = sr.Recognizer()
_recognizer.energy_threshold = 4000
_recognizer.dynamic_energy_threshold = True
_recognizer.pause_threshold = 1.5

_is_listening = False
_stop_event = threading.Event()


def _recognize(mic_index: int | None = None) -> str:
    """Записывает голос с микрофона и распознаёт речь.

    Возвращает распознанный текст или пустую строку при ошибке.
    """
    try:
        with sr.Microphone(device_index=mic_index) as source:
            _recognizer.adjust_for_ambient_noise(source, duration=0.3)
            audio = _recognizer.listen(source, timeout=8, phrase_time_limit=6)
    except sr.WaitTimeoutError:
        return ""
    except Exception:
        return ""

    try:
        text = _recognizer.recognize_google(audio, language="ru-RU")
        return text.strip().lower()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        return ""
    except Exception:
        return ""


def start_recording(
    on_result,
    on_error=None,
    mic_index: int | None = None,
):
    """Запускает запись в фоне.

    on_result(text) — вызывается в потоке Tk при успешном распознавании.
    on_error()      — вызывается, если распознать не удалось (тишина/шум).
    """
    global _is_listening
    if _is_listening:
        return
    _is_listening = True

    def _worker():
        try:
            text = _recognize(mic_index)
            if text:
                on_result(text)
            else:
                if on_error:
                    on_error()
        finally:
            global _is_listening
            _is_listening = False

    t = threading.Thread(target=_worker, daemon=True)
    t.start()


def is_listening() -> bool:
    return _is_listening
