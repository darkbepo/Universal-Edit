"""Find a font by family name (bundled DejaVu first, then the system's fonts).

Every face of a collection (.ttc: Noto Sans CJK SC / TC / KR … share one file) and every named
instance of a variable font (Ubuntu Sans, Cantarell: Bold is an instance, not a file) is a
``Face`` of its own. The index is built once, on a background thread when ``warm_up`` was
called (the editors do, so the first text click doesn't wait for hundreds of fonts).
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Face:
    path: Path
    index: int = 0  # the face inside a collection (.ttc / .otc)
    variation: str | None = None  # a variable font's named instance ("Bold")

    def load(self, size: int):
        """This face as a Pillow font at ``size`` px (raises OSError like ImageFont.truetype)."""
        from PIL import ImageFont

        font = ImageFont.truetype(str(self.path), size, index=self.index)
        if self.variation:
            font.set_variation_by_name(self.variation)
        return font


_index: dict[str, dict[str, Face]] | None = None  # family (lower) → style (lower) → face
_lock = threading.Lock()
COLLECTIONS = (".ttc", ".otc")
REGULAR = ("regular", "book", "normal", "roman", "medium")


def font_dirs() -> list[Path]:
    from umc.converters.subtitles import fonts_dir

    dirs: list[Path] = []
    bundled = fonts_dir()
    if bundled:
        dirs.append(bundled)
    home = Path.home()
    if sys.platform == "win32":
        dirs.append(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        dirs += [Path("/Library/Fonts"), Path("/System/Library/Fonts"), home / "Library/Fonts"]
    else:
        data_home = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
        dirs += [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            data_home / "fonts",
            home / ".local/share/fonts",
            home / ".fonts",
        ]
    seen: set[Path] = set()
    out = []
    for d in dirs:
        if d.is_dir() and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def _faces(p: Path):
    """(family, style, Face) for every face in a font file."""
    from PIL import ImageFont

    count = 64 if p.suffix.lower() in COLLECTIONS else 1  # (a collection's faces, at most)
    for i in range(count):
        try:
            font = ImageFont.truetype(str(p), 12, index=i)
        except Exception:
            return  # past the last face, or not a font
        family, style = font.getname()
        if not family:
            continue
        yield family, style or "", Face(p, i)
        try:
            names = font.get_variation_names()
        except Exception:  # not a variable font
            continue
        for raw in names:
            name = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
            if name:
                yield family, name, Face(p, i, name)


def _build_index() -> dict[str, dict[str, Face]]:
    index: dict[str, dict[str, Face]] = {}
    for d in font_dirs():
        for p in sorted(d.rglob("*")):
            if p.suffix.lower() not in (".ttf", ".otf", *COLLECTIONS):
                continue
            for family, style, face in _faces(p):
                index.setdefault(family.lower(), {}).setdefault(style.lower(), face)
    return index


def _get_index() -> dict[str, dict[str, Face]]:
    global _index
    with _lock:
        if _index is None:
            _index = _build_index()
            log.info("font index: %d families", len(_index))
        return _index


def warm_up() -> None:
    """Build the index on a background thread (no-op once built or building)."""
    if _index is None:
        threading.Thread(target=_get_index, name="font-index", daemon=True).start()


def reset() -> None:
    """Forget the index (tests; fonts installed meanwhile)."""
    global _index
    with _lock:
        _index = None


def find_font(family: str, bold: bool, italic: bool) -> Face | None:
    styles = _get_index().get(family.strip().lower())
    if not styles:
        return None
    wanted = " ".join(w for w, on in (("bold", bold), ("italic", italic)) if on)
    if wanted:
        for key in (wanted, wanted.replace("italic", "oblique")):
            if key in styles:
                return styles[key]
    for key in REGULAR:
        if key in styles:
            return styles[key]
    return next(iter(styles.values()))
