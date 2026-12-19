"""Calibre's ``ebook-convert`` (GPL-3, run as a separate program) for Kindle formats: MOBI, AZW3.

Detected rather than bundled (like LibreOffice): private tools folder → PATH → standard install
locations. Missing → the "Install it for me" dialog (tools/installer.py).
"""

from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path

from umc.core.errors import ToolMissingError
from umc.core.paths import find_in_tools
from umc.tools import process, sandbox

DOWNLOAD_URL = "https://calibre-ebook.com/download"
_EXE = "ebook-convert.exe" if process.IS_WINDOWS else "ebook-convert"
_EXTRA = [
    os.path.join(
        os.environ.get("PROGRAMFILES", r"C:\Program Files"), "Calibre2", "ebook-convert.exe"
    ),
    "/Applications/calibre.app/Contents/MacOS/ebook-convert",
]
FLATPAK_ID = "com.calibre_ebook.calibre"


def ebook_convert_path() -> str | None:
    found = find_in_tools("calibre", _EXE) or process.find_executable(["ebook-convert"], _EXTRA)
    # Flatpak: its exported launcher opens the Calibre window; ebook-convert is run through
    # ``flatpak run --command`` (command_for).
    return found or (None if process.IS_WINDOWS else sandbox.find_flatpak(FLATPAK_ID))


def command_for(exe: str) -> list[str]:
    """How to start ebook-convert found at ``exe``."""
    app = sandbox.flatpak_app(exe)
    if app is not None:
        return [shutil.which("flatpak") or "flatpak", "run", "--command=ebook-convert", app]
    return [exe]


def is_available() -> bool:
    return ebook_convert_path() is not None


def convert(
    src: Path,
    dest: Path,
    *,
    cancel_event: threading.Event,
    title: str = "",
    authors: str = "",
    exe: str | None = None,
) -> Path:
    exe = exe or ebook_convert_path()
    if exe is None:
        raise ToolMissingError(
            "Calibre", DOWNLOAD_URL, f"save e-books as {dest.suffix[1:].upper()}"
        )
    if sandbox.reachable_dir(exe) is None:
        _run(exe, src, dest, cancel_event, title, authors)
        return dest
    # A flatpak Calibre has its own /tmp: work in a folder it can reach, then move the result.
    with sandbox.work_dir(exe, "umc-calibre-") as work:
        staged = sandbox.stage_input(exe, src, work)
        out = work / "out" / dest.name
        out.parent.mkdir()
        _run(exe, staged, out, cancel_event, title, authors)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(out), dest)
    return dest


def _run(
    exe: str, src: Path, dest: Path, cancel_event: threading.Event, title: str, authors: str
) -> None:
    cmd = [*command_for(exe), str(src), str(dest)]
    if title.strip():
        cmd += ["--title", title.strip()]
    if authors.strip():
        cmd += ["--authors", authors.strip()]
    env_note = "Calibre couldn't convert this e-book."
    process.run(cmd, cancel_event=cancel_event, timeout=1800, error_message=env_note)
