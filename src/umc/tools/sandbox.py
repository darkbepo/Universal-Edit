"""Programs installed as a snap or a flatpak (Linux): finding them and giving them files.

Both run in a sandbox. A snap has its own ``/tmp`` and can't see hidden folders in the home
folder, so our ``/tmp/umc-*`` work folders and ``~/.local/share/UniversalEdit`` are invisible to
it. A flatpak also has its own ``/tmp``. Each can always reach one folder of its own at the same
path as outside: ``~/snap/<name>/common`` and ``~/.var/app/<app id>``. Work for them (input copy,
output folder, LibreOffice profile) is staged there.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

FLATPAK_SYSTEM_EXPORTS = Path("/var/lib/flatpak/exports/bin")


def _home() -> Path:
    return Path(os.path.expanduser("~"))


def flatpak_launchers(app_id: str) -> list[Path]:
    """Where a flatpak's exported launcher lives: the user's install first, then the system's."""
    data = os.environ.get("XDG_DATA_HOME") or str(_home() / ".local" / "share")
    return [Path(data) / "flatpak" / "exports" / "bin" / app_id, FLATPAK_SYSTEM_EXPORTS / app_id]


def find_flatpak(app_id: str) -> str | None:
    """The exported launcher of an installed flatpak app, or None."""
    if not shutil.which("flatpak"):
        return None
    return next((str(p) for p in flatpak_launchers(app_id) if p.is_file()), None)


def flatpak_app(path: str | Path) -> str | None:
    """The app id when ``path`` is a flatpak's exported launcher (…/flatpak/exports/bin/<id>)."""
    p = Path(path)
    if p.parent.name == "bin" and p.parent.parent.name == "exports" and "flatpak" in p.parts:
        return p.name
    return None


def snap_name(path: str | Path) -> str | None:
    """The snap's name when ``path`` is a snap command (``/snap/bin/libreoffice`` → libreoffice;
    commands are ``<snap>`` or ``<snap>.<app>``, all links to ``/usr/bin/snap``)."""
    p = Path(path)
    in_snap_bin = p.parent == Path("/snap/bin")
    if not in_snap_bin:
        try:
            in_snap_bin = p.is_symlink() and p.resolve().name == "snap"
        except OSError:
            in_snap_bin = False
    return p.name.split(".")[0] if in_snap_bin else None


def reachable_dir(path: str | Path) -> Path | None:
    """A folder the sandboxed program at ``path`` can read and write at the same path, or None
    when it isn't sandboxed (any folder will do)."""
    if snap := snap_name(path):
        return _home() / "snap" / snap / "common"
    if app := flatpak_app(path):
        return _home() / ".var" / "app" / app / "cache"
    return None


@contextlib.contextmanager
def work_dir(program: str | Path, prefix: str) -> Iterator[Path]:
    """A temporary folder ``program`` can reach; removed afterwards."""
    base = reachable_dir(program)
    if base is not None:
        base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=prefix, dir=base) as tmp:
        yield Path(tmp)


def stage_input(program: str | Path, src: Path, work: Path) -> Path:
    """``src`` itself, or a copy inside ``work`` when ``program`` is sandboxed (it may not see
    where ``src`` is: /tmp, a hidden folder). The copy keeps the name (outputs are named by it)."""
    if reachable_dir(program) is None:
        return src
    folder = work / "in"
    folder.mkdir(exist_ok=True)
    staged = folder / src.name
    shutil.copyfile(src, staged)
    return staged
