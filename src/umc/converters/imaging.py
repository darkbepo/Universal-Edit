"""Pillow helpers shared by the image-based converters."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from PIL import Image, ImageColor, ImageOps

from umc.core.errors import ConversionError

# Pillow warns above MAX_IMAGE_PIXELS and refuses above twice it ("decompression bomb"). Its
# default (89 MP → refused above 179 MP) turned away pictures the image editor accepts
# (``editor.document.MAX_PIXELS``, 250 MP): refuse only above 500 MP.
OPEN_MAX_PIXELS = 250_000_000
Image.MAX_IMAGE_PIXELS = OPEN_MAX_PIXELS
TOO_LARGE = "“{name}” is too large to open (more than {mp} million pixels)."


@cache
def _register_plugins() -> None:
    Image.init()  # populate Image.SAVE with every built-in plugin
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except Exception:  # optional dependency
        pass


RAW_EXTS = {
    ".cr2",
    ".cr3",
    ".crw",
    ".nef",
    ".nrw",
    ".arw",
    ".srf",
    ".sr2",
    ".dng",
    ".orf",
    ".raf",
    ".rw2",
    ".pef",
    ".srw",
    ".x3f",
    ".3fr",
    ".iiq",
    ".mrw",
    ".kdc",
    ".dcr",
    ".erf",
    ".mef",
    ".mos",
}


def _open_raw(path: Path) -> Image.Image:
    """Develop a camera RAW file with LibRaw (camera white balance, sRGB, 8-bit)."""
    import rawpy

    with rawpy.imread(str(path)) as raw:
        rgb = raw.postprocess(use_camera_wb=True, output_bps=8)
    return Image.fromarray(rgb)


def open_image(path: Path) -> Image.Image:
    _register_plugins()
    try:
        if path.suffix.lower() in RAW_EXTS:
            return _open_raw(path)
        if path.suffix.lower() == ".ora":
            from umc.editor.ora import read_ora

            return read_ora(path).composite()
        img = Image.open(path)
        img.load()
        return img
    except Image.DecompressionBombError as exc:
        raise _too_large(path) from exc
    except Exception as exc:
        raise ConversionError(f"Couldn't open “{path.name}” as an image.") from exc


def _too_large(path: Path) -> ConversionError:
    mp = 2 * (Image.MAX_IMAGE_PIXELS or OPEN_MAX_PIXELS) // 1_000_000
    return ConversionError(TOO_LARGE.format(name=path.name, mp=f"{mp:,}".replace(",", " ")))


def open_image_lazy(path: Path) -> Image.Image:
    """Open without decoding pixels (for reading size/metadata). RAW files are developed."""
    _register_plugins()
    if path.suffix.lower() in RAW_EXTS:
        return open_image(path)
    try:
        return Image.open(path)
    except Image.DecompressionBombError as exc:
        raise _too_large(path) from exc
    except Exception as exc:
        raise ConversionError(f"Couldn't open “{path.name}” as an image.") from exc


def can_save(pil_format: str) -> bool:
    _register_plugins()
    return pil_format.upper() in Image.SAVE


# Colour space an ICC profile is written for (header bytes 16-19) per Pillow mode it can go on.
_ICC_SPACE_OF_MODE = {
    **dict.fromkeys(("RGB", "RGBA", "RGBa", "RGBX", "P", "PA"), "RGB"),
    **dict.fromkeys(("L", "LA", "La", "1", "I", "F", "I;16", "I;16L", "I;16B", "I;16N"), "GRAY"),
    "CMYK": "CMYK",
    "LAB": "Lab",
}


def icc_color_space(icc: bytes | None) -> str | None:
    """The colour space an ICC profile describes ("RGB", "GRAY", "CMYK" …), or None when the
    bytes aren't a readable profile."""
    if not icc or len(icc) < 128 or icc[36:40] != b"acsp":
        return None
    try:
        return icc[16:20].decode("ascii").strip() or None
    except UnicodeDecodeError:
        return None


def icc_fits(icc: bytes | None, mode: str) -> bool:
    """Whether ``icc`` may be embedded in a picture of Pillow ``mode`` (a CMYK or grey profile
    on an RGB picture makes an invalid file). Modes we don't know keep a readable profile."""
    space = icc_color_space(icc)
    if space is None:
        return False
    want = _ICC_SPACE_OF_MODE.get(mode)
    return want is None or space == want


def parse_color(value: str, default: str = "#ffffff") -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(value or default)[:3]
    except ValueError:
        return ImageColor.getrgb(default)[:3]


DEEP_MODES = ("I", "F", "I;16", "I;16L", "I;16B", "I;16N", "I;16S")


def to_8bit(img: Image.Image) -> Image.Image:
    """A 16-bit / 32-bit integer / float grey picture as 8-bit "L" (anything else as it is).

    Pillow's own ``convert`` clips those to 0…255, so a 16-bit scan or photo turned white.
    I;16 is divided by 256; "I" and "F" pictures are kept when they already lie in 0…255, a
    0…65535 "I" counts as 16-bit, a 0…1 float is multiplied by 255, anything else is spread
    over its own range."""
    if img.mode not in DEEP_MODES:
        return img
    import numpy as np

    a = np.asarray(img).astype(np.float64)
    lo, hi = (float(a.min()), float(a.max())) if a.size else (0.0, 0.0)
    if img.mode.startswith("I;16"):
        a = a / 256
    elif img.mode == "F" and lo >= 0 and hi <= 1:
        a = a * 255
    elif lo >= 0 and hi <= 255:
        pass
    elif img.mode == "I" and lo >= 0 and hi <= 65535:
        a = a / 256
    elif hi > lo:
        a = (a - lo) * (255 / (hi - lo))
    else:
        a = np.zeros_like(a)
    out = Image.fromarray(np.clip(np.rint(a), 0, 255).astype(np.uint8), "L")
    out.info = dict(img.info)
    return out


def flatten(img: Image.Image, background: str) -> Image.Image:
    """Composite transparency onto a solid background and return an RGB image."""
    img = to_8bit(img)
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, parse_color(background))
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return img.convert("RGB")


def fit_into(img: Image.Image, size: tuple[int, int], mode: str, background: str) -> Image.Image:
    """Place ``img`` on a ``size`` canvas.

    mode: "letterbox" (fit, keep aspect, pad), "crop" (fill, keep aspect, crop) or "stretch".
    """
    img = flatten(img, background)
    if mode == "stretch":
        return img.resize(size, Image.Resampling.LANCZOS)
    if mode == "crop":
        return ImageOps.fit(img, size, Image.Resampling.LANCZOS)
    contained = ImageOps.contain(img, size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", size, parse_color(background))
    canvas.paste(contained, ((size[0] - contained.width) // 2, (size[1] - contained.height) // 2))
    return canvas
