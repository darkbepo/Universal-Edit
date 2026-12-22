"""Holds the app's windows: converter windows and the one viewer window.

The viewer's Convert / Edit move its file into a converter window (a free one, else a new one);
"Open with" from a second start arrives through ``single_instance``."""

from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, Qt

from umc.gui.single_instance import InstanceServer

log = logging.getLogger(__name__)

GROUP_SECONDS = 3.0  # right-clicked files arriving this close together share one window
# Explorer starts one copy per selected file: files to view arriving this close together are shown
# as one list. Linux file managers hand all of them to one start, so nothing is guessed there.
VIEW_GROUP_SECONDS = 1.0 if sys.platform == "win32" else 0.0
ACTIVATION_SECONDS = GROUP_SECONDS + 2  # how long a handed-over start's token may raise a window


class AppController(QObject):
    def __init__(self, listen: bool = True, lock=None) -> None:
        super().__init__()
        self.windows: list = []  # MainWindow (imported on first use: the viewer starts faster)
        self.viewer = None
        self._viewed: list[Path] = []  # the files last opened in the viewer, and when
        self._view_time = 0.0
        self._convert_window = None  # where right-clicked files went last, and when
        self._convert_time = 0.0
        self.quick = None  # the Quick Convert window (one, reused)
        self.updates = None  # update_dialog.BackgroundCheck, once started
        self._activation: dict[str, str] = {}  # the handing-over start's tokens (Wayland)
        self._activation_until = 0.0
        self.server = InstanceServer(self)
        self.server.message_received.connect(self._on_message)
        if listen:
            self.server.start(lock)

    def _on_message(self, msg: dict) -> None:
        tokens = msg.get("activation")
        self._activation = (
            {k: v for k, v in tokens.items() if isinstance(v, str) and v}
            if isinstance(tokens, dict)
            else {}
        )
        # Kept a few seconds, not just for this call: right-clicked files are grouped for 3 s
        # before their window shows, and that window needs the token too.
        self._activation_until = time.monotonic() + ACTIVATION_SECONDS
        self._dispatch(msg)

    def _dispatch(self, msg: dict) -> None:
        if isinstance(msg.get("view"), str):
            self.view(msg["view"])
        elif isinstance(msg.get("view"), list):
            self.view_files([p for p in msg["view"] if isinstance(p, str)])
        elif isinstance(msg.get("convert"), list):
            self.convert([p for p in msg["convert"] if isinstance(p, str)])
        elif isinstance(msg.get("quick"), dict):
            q = msg["quick"]
            paths = q.get("paths")
            if isinstance(q.get("target"), str) and isinstance(paths, list):
                self.quick_convert(q["target"], [p for p in paths if isinstance(p, str)])
        elif isinstance(msg.get("choose"), list):
            self.quick_choose([p for p in msg["choose"] if isinstance(p, str)])

    # ------------------------------------------------------------ updates
    def start_update_check(self) -> None:
        """Once a day (installed builds): look for updates and show "Update available"."""
        from umc.gui.update_dialog import BackgroundCheck

        if self.updates is None:
            self.updates = BackgroundCheck(self)
            self.updates.found.connect(self._update_found)
        self.updates.start()

    def _update_found(self, report) -> None:
        for w in self.windows:
            w.show_update(report)

    # ------------------------------------------------------------ Quick Convert
    def _quick_window(self):
        if self.quick is None:
            from umc.gui.quick_convert import QuickConvertWindow

            self.quick = QuickConvertWindow()
            self.quick.open_in_app.connect(self.convert)
        return self.quick

    def quick_choose(self, paths: list[str]) -> None:
        """Thunar / Nemo "Quick Convert…": pick the format in a small window."""
        w = self._quick_window()
        if w.done:
            w.items.clear()  # a new round: last time's results aren't listed again
            w.index = 0
        w.choose(paths)  # (while files are converting, the picker comes once they're done)
        self._bring_forward(w)

    def quick_convert(self, target_id: str, paths: list[str]) -> None:
        """Right-click "Quick Convert → <format>": converted at once, next to the originals.
        Every file goes to the one Quick Convert window (Explorer starts us once per file)."""
        w = self._quick_window()
        w.add(target_id, paths)  # after a finished round, add starts a new list
        self._bring_forward(w)

    # ------------------------------------------------------------ viewer
    def view(self, path: str | Path) -> None:
        self.view_files([path])

    def view_files(self, paths: list[str | Path]) -> None:
        """One file: shown with its folder. Several: shown together, whatever their folders."""
        files = list(dict.fromkeys(Path(p) for p in paths if Path(p).is_file()))
        if not files:
            log.warning("viewer: none of these is a file: %s", paths)
            self.show_main()
            return
        more = bool(self._viewed) and time.monotonic() - self._view_time < VIEW_GROUP_SECONDS
        if more:
            files = list(dict.fromkeys(self._viewed + files))
        self._viewed = files
        if self.viewer is None:
            from umc.gui.viewer.viewer_window import ViewerWindow

            self.viewer = ViewerWindow()
            self.viewer.convert_requested.connect(lambda p: self._move_to_main(p, "convert"))
            self.viewer.edit_requested.connect(lambda p: self._move_to_main(p, "edit"))
            self.viewer.properties_requested.connect(lambda p: self._move_to_main(p, "properties"))
        if len(files) == 1:
            self.viewer.open_path(files[0])
        else:
            self.viewer.open_together(files, more)
        self._bring_forward(self.viewer)
        self._view_time = time.monotonic()  # the first window can take a while to make

    # ------------------------------------------------------------ converter windows
    def free_main(self):
        """A converter window with nothing going on, else a new one."""
        for w in self.windows:  # a closed (hidden) window is reused too
            if not w.files and not w.busy and w._current_editor() is None:
                return w
        from umc.gui.main_window import MainWindow

        w = MainWindow()
        self.windows.append(w)
        if self.updates is not None and self.updates.report is not None:
            w.show_update(self.updates.report)
        return w

    def show_main(self, files: list[str] | None = None):
        w = self.free_main()
        if files:
            w.add_files(files)
        self._bring_forward(w)
        return w

    def convert(self, paths: list[str]) -> None:
        """Right-click "Quick Convert → Open in Universal Edit…" (Linux: "Convert with Universal
        Edit" in Open with). Explorer starts us once per selected file,
        so files arriving close together join the same converter window."""
        now = time.monotonic()
        w = self._convert_window
        if w is not None and now - self._convert_time < GROUP_SECONDS and not w.busy:
            w.add_files(paths)
            self._bring_forward(w)
        else:
            w = self.show_main(paths)
        self._convert_window, self._convert_time = w, now

    def _move_to_main(self, path: Path, mode: str) -> None:
        w = self.show_main([str(path)])
        if mode == "edit":
            w.enter_edit()
        elif mode == "properties":
            w.enter_properties()
        if self.viewer is not None:
            self.viewer.close()

    def _bring_forward(self, w) -> None:
        """Show ``w`` in front. On Wayland a program may only take the focus with a token from
        the start that asked for it: the second start's XDG_ACTIVATION_TOKEN (sent with its
        message) is put in our environment for this one show / activation — Qt's Wayland plugin
        reads it from there (a new window when it maps, a shown one in activateWindow)."""
        token = ""
        if time.monotonic() < self._activation_until:
            token = self._activation.get("XDG_ACTIVATION_TOKEN", "")
        self._activation = {}  # one token, one window
        if token:
            os.environ["XDG_ACTIVATION_TOKEN"] = token
        try:
            if w.isMinimized():  # back as it was: maximised stays maximised
                w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
            w.show()
            w.raise_()
            w.activateWindow()
        finally:
            if token:
                os.environ.pop("XDG_ACTIVATION_TOKEN", None)
