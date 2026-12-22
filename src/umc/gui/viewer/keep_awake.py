"""Keep the screen on while a video plays.

Linux: ``org.freedesktop.ScreenSaver.Inhibit`` (GNOME, KDE, Xfce … answer it) over a session-bus
connection of our own. The desktop ends the request when that connection closes, so letting go =
closing it; a crash can't leave the screen on for ever either. Windows: the thread's execution
state. Elsewhere nothing happens."""

from __future__ import annotations

import logging
import sys

log = logging.getLogger(__name__)

CONNECTION = "universal-edit-keep-awake"
SERVICE = "org.freedesktop.ScreenSaver"
OBJECT = "/org/freedesktop/ScreenSaver"
ES_CONTINUOUS, ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED = 0x80000000, 0x1, 0x2


class KeepAwake:
    def __init__(self) -> None:
        self.on = False

    def set(self, on: bool) -> None:
        if on == self.on:
            return
        self.on = on
        try:
            if sys.platform.startswith("linux"):
                self._linux(on)
            elif sys.platform == "win32":
                self._windows(on)
        except Exception:  # a nicety: playing must go on without it
            log.exception("viewer: can't change the screen's sleep")

    def _linux(self, on: bool) -> None:
        from PySide6.QtDBus import QDBusConnection, QDBusMessage

        if not on:
            QDBusConnection.disconnectFromBus(CONNECTION)
            return
        bus = QDBusConnection.connectToBus(QDBusConnection.BusType.SessionBus, CONNECTION)
        if not bus.isConnected():
            log.info("viewer: no session bus, the screen may go to sleep")
            return
        call = QDBusMessage.createMethodCall(SERVICE, OBJECT, SERVICE, "Inhibit")
        call.setArguments(["Universal Edit", "Playing a video"])
        bus.send(call)  # no waiting for the answer

    def _windows(self, on: bool) -> None:
        import ctypes

        state = ES_CONTINUOUS
        if on:
            state |= ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(state))
