"""Image conversion edge cases from real photos: EXIF rotation, 16-bit / float pictures,
stripping metadata, very large pictures."""

import io

import numpy as np
import pytest
from PIL import Image

from tests.conftest import convert
from umc.converters.imaging import open_image
from umc.core.errors import ConversionError


def _icc() -> bytes:
    from PIL import ImageCms

    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def _rotated_photo(path):
    """40 × 20 JPEG, red left / blue right, tagged "rotate 90° clockwise" (orientation 6),
    with a GPS block."""
    img = Image.new("RGB", (40, 20), "blue")
    img.paste((255, 0, 0), (0, 0, 20, 20))
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "TestCam"
    exif.get_ifd(0x8825)[1] = "N"  # GPSLatitudeRef
    img.save(path, exif=exif.tobytes(), icc_profile=_icc(), quality=95)
    return path


@pytest.mark.parametrize("fmt", ["png", "jpg", "webp", "heic", "avif", "tiff"])
def test_exif_rotated_photo_comes_out_upright_with_metadata_kept(tmp_path, fmt):
    src = _rotated_photo(tmp_path / "photo.jpg")
    [out] = convert([src], fmt, tmp_path / "out")  # keep_metadata is on by default
    back = open_image(out)
    assert back.size == (20, 40)
    assert back.getexif().get(0x0112, 1) == 1
    assert back.getexif().get(0x010F) == "TestCam"
    # Rotated clockwise: the red left half is now on top.
    top = back.convert("RGB").getpixel((10, 5))
    assert top[0] > 200 and top[2] < 60


def test_exif_rotation_off_keeps_tag_and_pixels(tmp_path):
    src = _rotated_photo(tmp_path / "photo.jpg")
    [out] = convert([src], "png", tmp_path / "out", auto_rotate=False)
    back = Image.open(out)
    assert back.size == (40, 20) and back.getexif().get(0x0112) == 6


@pytest.mark.parametrize("fmt", ["heic", "png", "jpg", "webp", "avif", "tiff"])
def test_keep_metadata_off_strips_exif_gps_and_profile(tmp_path, fmt):
    src = _rotated_photo(tmp_path / "photo.jpg")
    [out] = convert([src], fmt, tmp_path / "out", keep_metadata=False)
    back = open_image(out)
    assert back.size == (20, 40)  # still upright
    exif = back.getexif()
    assert 0x010F not in exif and 0x8825 not in exif
    assert not back.info.get("icc_profile")


def test_keep_metadata_on_keeps_profile_in_png(tmp_path):
    src = _rotated_photo(tmp_path / "photo.jpg")
    [out] = convert([src], "png", tmp_path / "out")
    assert Image.open(out).info.get("icc_profile") == _icc()


def _grey16(path, value=32768):
    Image.fromarray(np.full((8, 8), value, dtype=np.uint16)).save(path)
    return path


@pytest.mark.parametrize("fmt", ["jpg", "webp", "avif", "bmp", "gif", "heic"])
def test_16_bit_grey_is_scaled_not_clipped(tmp_path, fmt):
    src = _grey16(tmp_path / "deep.png")
    assert Image.open(src).mode in ("I;16", "I")
    [out] = convert([src], fmt, tmp_path / "out")
    v = open_image(out).convert("L").getpixel((4, 4))
    assert 115 <= v <= 140, v


def test_16_bit_grey_png_to_png_stays_16_bit(tmp_path):
    src = _grey16(tmp_path / "deep.png", 1234)
    [out] = convert([src], "png", tmp_path / "out")
    back = Image.open(out)
    assert back.mode in ("I;16", "I") and back.getpixel((0, 0)) == 1234


def test_float_tiff_is_scaled_not_black(tmp_path):
    src = tmp_path / "f.tif"
    Image.fromarray(np.full((8, 8), 0.5, dtype=np.float32)).save(src)
    [out] = convert([src], "jpg", tmp_path / "out")
    v = Image.open(out).convert("L").getpixel((4, 4))
    assert 115 <= v <= 140, v


def test_to_8bit_rules():
    from umc.converters.imaging import to_8bit

    def px(arr):
        return to_8bit(Image.fromarray(arr)).getpixel((0, 0))

    assert px(np.array([[65535, 0]], dtype=np.uint16)) == 255
    assert px(np.array([[200, 0]], dtype=np.int32)) == 200  # already 8-bit range
    assert px(np.array([[40000, 0]], dtype=np.int32)) == 156  # a 16-bit range
    assert px(np.array([[1.0, 0.0]], dtype=np.float32)) == 255  # 0…1 floats
    assert px(np.array([[10.0, 30.0]], dtype=np.float32)) == 10  # within 0…255
    assert px(np.array([[-1000.0, 1000.0]], dtype=np.float32)) == 0  # by its own range
    rgb = Image.new("RGB", (2, 2), "red")
    assert to_8bit(rgb) is rgb


def test_big_picture_under_the_editor_limit_opens(tmp_path):
    # 15 000 × 13 000 = 195 MP: over Pillow's default bomb limit (179 MP), under the editor's.
    src = tmp_path / "big.png"
    buf = io.BytesIO()
    Image.new("1", (15000, 13000), 1).save(buf, format="PNG")
    src.write_bytes(buf.getvalue())
    img = open_image(src)
    assert img.size == (15000, 13000)


def test_too_big_picture_says_so(tmp_path, monkeypatch):
    src = tmp_path / "big.png"
    Image.new("L", (100, 100)).save(src)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(ConversionError, match="too large"):
        open_image(src)


def test_camera_photo_to_compressed_tiff_saves(tmp_path):
    # libtiff refused EXIF sub-directories: every real camera photo failed → TIFF (LZW).
    src = tmp_path / "cam.jpg"
    exif = Image.Exif()
    exif[0x010F] = "TestCam"
    exif.get_ifd(0x8769)[0x9003] = "2024:05:01 10:00:00"
    Image.new("RGB", (8, 8), "red").save(src, exif=exif.tobytes())
    [out] = convert([src], "tiff", tmp_path / "out")
    assert Image.open(out).getexif().get(0x010F) == "TestCam"
    [plain] = convert([src], "tiff", tmp_path / "plain", tiff_compression="none")
    assert Image.open(plain).getexif().get_ifd(0x8769).get(0x9003) == "2024:05:01 10:00:00"


def _cmyk_icc() -> bytes:
    """A profile whose header says CMYK (Pillow can't make a real one)."""
    icc = bytearray(_icc())
    icc[16:20] = b"CMYK"
    return bytes(icc)


def _cmyk_photo(path):
    Image.new("CMYK", (16, 16), (0, 200, 200, 0)).save(path, icc_profile=_cmyk_icc())
    return path


def test_icc_fits_rules():
    from umc.converters.imaging import icc_color_space, icc_fits

    assert icc_color_space(_icc()) == "RGB" and icc_color_space(_cmyk_icc()) == "CMYK"
    assert icc_color_space(b"junk") is None
    assert icc_fits(_icc(), "RGBA") and not icc_fits(_icc(), "L")
    assert not icc_fits(_cmyk_icc(), "RGB") and icc_fits(_cmyk_icc(), "CMYK")
    grey = bytearray(_icc())
    grey[16:20] = b"GRAY"
    assert icc_fits(bytes(grey), "L") and not icc_fits(bytes(grey), "RGB")


@pytest.mark.parametrize("fmt", ["png", "webp", "tiff"])
def test_cmyk_profile_not_put_on_rgb_output(tmp_path, fmt):
    src = _cmyk_photo(tmp_path / "cmyk.jpg")
    assert Image.open(src).info.get("icc_profile") == _cmyk_icc()
    [out] = convert([src], fmt, tmp_path / "out")
    back = Image.open(out)
    assert back.mode != "CMYK"
    assert not back.info.get("icc_profile")


def test_rgb_profile_not_put_on_grey_output(tmp_path):
    src = _rotated_photo(tmp_path / "photo.jpg")
    [out] = convert([src], "png", tmp_path / "out", grayscale=True)
    back = Image.open(out)
    assert back.mode in ("L", "LA") and not back.info.get("icc_profile")


def test_editor_drops_cmyk_profile(tmp_path):
    from umc.editor.io import open_files
    from umc.editor.save import save_document

    src = _cmyk_photo(tmp_path / "cmyk.jpg")
    doc, errors = open_files([src])
    assert not errors and doc.icc_profile is None
    doc.icc_profile = _cmyk_icc()  # e.g. set by older code: still never written
    dest = tmp_path / "saved.png"
    save_document(doc, dest, "png")
    assert not Image.open(dest).info.get("icc_profile")


def test_editor_keeps_rgb_profile(tmp_path):
    from umc.editor.io import open_files

    src = _rotated_photo(tmp_path / "photo.jpg")
    doc, _ = open_files([src])
    assert doc.icc_profile == _icc()
