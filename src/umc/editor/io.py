"""Open the files the user added as one layered document."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageOps

from umc.core.errors import ConversionError
from umc.editor.document import Document, check_size
from umc.editor.layer import Layer

log = logging.getLogger(__name__)

ONLY_FIRST_FRAME = "“{name}” has {n} frames: only the first one is opened."
ONLY_FIRST_PAGE = "“{name}” has {n} pages: only the first one is opened."


@dataclass
class Opened:
    """What :func:`load_layers` learnt besides the layers: notices for the status line, and the
    first photo's colour profile / EXIF (see ``Document.icc_profile``)."""

    notes: list[str] = field(default_factory=list)
    icc_profile: bytes | None = None
    exif: bytes | None = None
    has_metadata: bool = False  # set once the first picture has been looked at


def _upright_exif(img: Image.Image) -> bytes | None:
    """``img``'s EXIF with the orientation set to 1 (the layer is already turned upright)."""
    exif = img.getexif()
    if not len(exif):
        return None
    copy = Image.Exif()
    copy.load(exif.tobytes())
    if 0x0112 in copy:
        copy[0x0112] = 1
    return copy.tobytes()


def _frames_note(p: Path, img: Image.Image) -> str | None:
    """A notice when ``img`` is an animation or a multi-page TIFF (only frame 1 is a layer).
    Other formats' extra frames aren't the user's pictures (icon sizes, a phone JPEG's MPO
    preview / depth image), so they say nothing."""
    n = getattr(img, "n_frames", 1)
    if n <= 1:
        return None
    if img.format == "TIFF":
        return ONLY_FIRST_PAGE.format(name=p.name, n=n)
    if img.format in ("GIF", "WEBP", "PNG", "AVIF"):
        return ONLY_FIRST_FRAME.format(name=p.name, n=n)
    return None


def load_layers(
    paths: list[Path], opened: Opened | None = None
) -> tuple[list[Layer], tuple[int, int], list[str]]:
    """Layers for ``paths`` (first file at the bottom), the largest size, and error messages.
    ``opened`` collects notices and the first picture's metadata."""
    from umc.converters.imaging import icc_fits, open_image
    from umc.editor.ora import read_ora

    layers: list[Layer] = []
    errors: list[str] = []
    width = height = 0
    for p in map(Path, paths):
        try:
            if p.suffix.lower() == ".ora":
                doc = read_ora(p)
                layers.extend(doc.layers)
                width, height = max(width, doc.width), max(height, doc.height)
                if opened is not None:
                    opened.has_metadata = True  # the bottom is a layered file: nothing to keep
                continue
            raw = open_image(p)
            img = ImageOps.exif_transpose(raw)
            check_size(img.width, img.height)
            layers.append(Layer(p.stem, img))
            width, height = max(width, img.width), max(height, img.height)
            if opened is not None:
                note = _frames_note(p, raw)
                if note:
                    opened.notes.append(note)
                if not opened.has_metadata:
                    opened.has_metadata = True
                    icc = raw.info.get("icc_profile") or None
                    # The composite is RGB(A): a CMYK / grey profile would be invalid on it.
                    opened.icc_profile = icc if icc_fits(icc, "RGBA") else None
                    opened.exif = _upright_exif(raw)
        except ConversionError as exc:
            log.warning("editor: couldn't open %s: %s", p, exc)
            msg = str(exc)
            errors.append(msg if p.name in msg else f"Couldn't open “{p.name}”: {msg}")
        except Exception as exc:
            log.exception("editor: couldn't open %s", p)
            errors.append(f"Couldn't open “{p.name}” as an image.")
            del exc
    return layers, (width, height), errors


def open_files(paths: list[Path], notes: list[str] | None = None) -> tuple[Document, list[str]]:
    """The document for ``paths`` and error messages; ``notes`` gets the notices (only the
    first frame of an animation kept, …)."""
    opened = Opened()
    layers, (width, height), errors = load_layers(paths, opened)
    if not layers:
        detail = f" {errors[0]}" if len(errors) == 1 else ""
        raise ConversionError("None of the files could be opened as an image." + detail)
    check_size(width, height)
    if notes is not None:
        notes.extend(opened.notes)
    doc = Document(width, height, layers, active=len(layers) - 1)
    doc.icc_profile, doc.exif = opened.icc_profile, opened.exif
    return doc, errors
