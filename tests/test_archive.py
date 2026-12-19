import tarfile
import zipfile
from pathlib import Path

import pytest

from tests.conftest import convert
from umc.core.detect import MediaFamily, detect
from umc.core.errors import ConversionError
from umc.core.registry import targets_for
from umc.tools import archive

FIXTURES = Path(__file__).parent / "fixtures"
needs_bsdtar = pytest.mark.skipif(archive.bsdtar_path() is None, reason="bsdtar not installed")


@pytest.fixture(scope="module")
def sample_zip(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("arc")
    p = d / "photos 2026.zip"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("readme.txt", "hello ÆØÅ\n")
        zf.writestr("sub/deep/data.bin", bytes(range(256)) * 40)
        zf.writestr("empty-dir/", "")
    return p


def _names(path: Path, password: str = "") -> set[str]:
    ext = detect(path).ext
    return set(archive.list_names(path, ext, password))


def test_detects_archives_and_double_extensions(tmp_path, sample_zip):
    f = tmp_path / "backup.TAR.GZ"
    with tarfile.open(f, "w:gz") as tf:
        tf.add(sample_zip, arcname="x.zip")
    d = detect(f)
    assert (d.family, d.ext, d.stem) == (MediaFamily.ARCHIVE, "tar.gz", "backup")
    assert detect(sample_zip).family == MediaFamily.ARCHIVE
    (tmp_path / "noext").write_bytes(sample_zip.read_bytes())
    assert detect(tmp_path / "noext").ext == "zip"


@pytest.mark.parametrize("fmt", ["7z", "tar", "tar.gz", "tar.xz", "tar.bz2"])
def test_zip_converts_to_every_format(sample_zip, tmp_path, fmt):
    [out] = convert([sample_zip], fmt, tmp_path)
    assert out.name == f"photos 2026.{fmt}"
    assert _names(out) == {"readme.txt", "sub/deep/data.bin"}
    [back] = convert([out], "zip", tmp_path / "back")
    with zipfile.ZipFile(back) as zf:
        assert zf.read("sub/deep/data.bin") == bytes(range(256)) * 40
        assert zf.read("readme.txt").decode() == "hello ÆØÅ\n"


def test_extract_into_folder(sample_zip, tmp_path):
    [folder] = convert([sample_zip], "archive:extract", tmp_path)
    assert folder.is_dir() and folder.name == "photos 2026"
    assert (folder / "sub" / "deep" / "data.bin").stat().st_size == 256 * 40
    [again] = convert([sample_zip], "archive:extract", tmp_path)
    assert again.name == "photos 2026 (1)"  # never merges into an existing folder


def test_store_vs_maximum(sample_zip, tmp_path):
    [stored] = convert([sample_zip], "7z", tmp_path / "s", level="store")
    [small] = convert([sample_zip], "7z", tmp_path / "m", level="maximum")
    assert small.stat().st_size < stored.stat().st_size


@pytest.mark.parametrize("fmt", ["zip", "7z"])
def test_password_round_trip(sample_zip, tmp_path, fmt):
    src = sample_zip if fmt == "7z" else convert([sample_zip], "tar", tmp_path / "t")[0]
    [locked] = convert([src], fmt, tmp_path, password="s3cret ÆØÅ")
    with pytest.raises(ConversionError, match="password"):
        convert([locked], "archive:extract", tmp_path / "no")
    [folder] = convert([locked], "archive:extract", tmp_path / "yes", source_password="s3cret ÆØÅ")
    assert (folder / "readme.txt").read_text(encoding="utf-8") == "hello ÆØÅ\n"


def test_zip_password_uses_aes(sample_zip, tmp_path):
    src = convert([sample_zip], "tar", tmp_path / "t")[0]
    [locked] = convert([src], "zip", tmp_path, password="pw")
    with zipfile.ZipFile(locked) as zf:
        info = zf.getinfo("readme.txt")
        assert info.flag_bits & 0x1 and info.compress_type == 99  # 99 = WinZip AES


def test_7z_hides_file_names(sample_zip, tmp_path):
    [locked] = convert([sample_zip], "7z", tmp_path, password="pw", encrypt_names=True)
    assert b"readme" not in locked.read_bytes()
    with pytest.raises(ConversionError):
        convert([locked], "archive:extract", tmp_path / "x")


def test_unsafe_entries_are_not_written_outside(tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../escaped.txt", "x")
        zf.writestr("/abs.txt", "x")
        link = zipfile.ZipInfo("link")
        link.external_attr = 0o120777 << 16
        zf.writestr(link, "/etc/passwd")
        zf.writestr("ok.txt", "fine")
    [folder] = convert([evil], "archive:extract", tmp_path / "out")
    assert (
        not (tmp_path / "out" / "escaped.txt").exists() and not (tmp_path / "escaped.txt").exists()
    )
    assert sorted(p.name for p in folder.rglob("*") if p.is_file()) == ["abs.txt", "ok.txt"]
    assert not (folder / "link").exists()


@needs_bsdtar
@pytest.mark.parametrize("name", ["sample-rar4.rar", "sample-rar5.rar"])
def test_rar_can_be_read(tmp_path, name):
    files = targets_for([detect(FIXTURES / name)])
    assert "rar" not in {t.id for t in files}  # read-only: RAR can't be written
    [out] = convert([FIXTURES / name], "zip", tmp_path)
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
    rar4 = {"test.txt", "testdir/test.txt", "testemptydir/"}  # its empty folder is kept
    assert names == (rar4 if "rar4" in name else {"test.bin"})


@needs_bsdtar
def test_only_link_errors_are_tolerated(monkeypatch):
    # Windows' tar.exe can't create the RAR4 sample's symlink as a normal user; links are dropped
    # anyway, so that alone must not fail the extraction — but any other error still must.
    tool = archive.bsdtar_path()
    rar4 = FIXTURES / "sample-rar4.rar"
    link_only = (
        "testlink: Can't create '\\\\?\\C:\\tmp\\.umc-extract\\testlink': Invalid argument\n"
        "tar.exe: Error exit delayed from previous errors"
    )
    assert archive._only_link_errors(tool, rar4, link_only)
    real_file = link_only.replace("testlink", "test.txt")
    assert not archive._only_link_errors(tool, rar4, real_file)
    assert not archive._only_link_errors(tool, rar4, link_only + "\ntar.exe: Damaged archive")


def test_pack_any_files(media, tmp_path):
    files = [media / "img0.png", media / "doc.md", media / "img1.png"]
    [out] = convert(files, "pack:zip", tmp_path)
    assert out.name == "img0 + 2 more.zip"
    assert _names(out) == {"img0.png", "doc.md", "img1.png"}
    [named] = convert(files[:1], "pack:tar.gz", tmp_path, archive_name="My: backup")
    assert named.name == "My backup.tar.gz"


def test_pack_targets_not_offered_for_archives(sample_zip):
    ids = {t.id for t in targets_for([detect(sample_zip)])}
    assert "archive:extract" in ids and not any(i.startswith("pack:") for i in ids)


unix_only = pytest.mark.skipif(__import__("os").name == "nt", reason="Unix permissions")


@pytest.fixture
def scripts(tmp_path) -> Path:
    """A folder with an executable script (set-uid too, which must never come back), a plain
    file and a script readable only by its owner."""
    import os

    d = tmp_path / "src"
    d.mkdir()
    (d / "run.sh").write_text("#!/bin/sh\necho hi\n")
    os.chmod(d / "run.sh", 0o4755)
    (d / "notes.txt").write_text("plain\n")
    os.chmod(d / "notes.txt", 0o644)
    (d / "mine.sh").write_text("#!/bin/sh\n")
    os.chmod(d / "mine.sh", 0o700)
    return d


def _modes(folder: Path) -> dict[str, int]:
    return {p.name: p.stat().st_mode & 0o7777 for p in folder.rglob("*") if p.is_file()}


@unix_only
@pytest.mark.parametrize("fmt", ["zip", "tar.gz", "7z"])
def test_extracting_keeps_the_executable_bit(scripts, tmp_path, fmt):
    """Owner's report: a zip extracted on Linux lost its scripts' executable bit."""
    import os
    import threading

    names = ["run.sh", "notes.txt", "mine.sh"]
    arc = tmp_path / f"s.{fmt}"
    archive.create([(scripts / n, n) for n in names], arc, fmt, "normal", "", False,
                   lambda _f: None, threading.Event())  # fmt: skip
    out = tmp_path / "out"
    old = os.umask(0o022)
    try:
        archive.extract(arc, fmt, out, "", lambda _f: None, threading.Event())
    finally:
        os.umask(old)
    modes = _modes(out)
    assert modes["run.sh"] & 0o111 == 0o111 and not modes["run.sh"] & 0o7000  # no set-uid
    assert modes["notes.txt"] & 0o111 == 0
    assert modes["mine.sh"] & 0o100  # the owner can still run it


@unix_only
def test_a_zip_from_windows_gets_no_executable_bits(tmp_path):
    import threading

    arc = tmp_path / "win.zip"
    with zipfile.ZipFile(arc, "w") as zf:
        info = zipfile.ZipInfo("tool.exe")
        info.create_system = 0  # made on Windows
        info.external_attr = 0o755 << 16  # nonsense there: must be ignored
        zf.writestr(info, b"MZ")
    out = tmp_path / "out"
    archive.extract(arc, "zip", out, "", lambda _f: None, threading.Event())
    assert (out / "tool.exe").stat().st_mode & 0o111 == 0


@unix_only
def test_repacking_keeps_the_executable_bit(scripts, tmp_path):
    import threading

    arc = tmp_path / "s.zip"
    archive.create([(scripts / "run.sh", "bin/run.sh")], arc, "zip", "normal", "", False,
                   lambda _f: None, threading.Event())  # fmt: skip
    [tar] = convert([arc], "tar.gz", tmp_path / "re")
    out = tmp_path / "out"
    archive.extract(tar, "tar.gz", out, "", lambda _f: None, threading.Event())
    assert (out / "bin" / "run.sh").stat().st_mode & 0o111 == 0o111


def _dirs(path: Path) -> set[str]:
    ext = detect(path).ext
    return {e.name.rstrip("/") for e in archive.entries(path, ext).entries if e.is_dir}


@pytest.mark.parametrize("fmt", ["7z", "tar.gz"])
def test_repacking_keeps_empty_folders(sample_zip, tmp_path, fmt):
    [out] = convert([sample_zip], fmt, tmp_path)
    assert "empty-dir" in _dirs(out)
    [back] = convert([out], "zip", tmp_path / "back")
    with zipfile.ZipFile(back) as zf:
        assert "empty-dir/" in zf.namelist()
    [locked] = convert([sample_zip], "7z", tmp_path / "locked", password="pw")
    assert "readme.txt" in _names(locked, "pw")
