"""LibreOffice / Calibre installed as a snap or a flatpak (Linux): found, and given files in a
folder their sandbox can reach."""

import sys
import threading
from pathlib import Path

import pytest

from umc.tools import calibre, libreoffice, sandbox

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="snap / flatpak are Linux")


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    return h


def test_kinds_of_program():
    assert sandbox.snap_name("/snap/bin/libreoffice") == "libreoffice"
    assert sandbox.snap_name("/snap/bin/libreoffice.soffice") == "libreoffice"
    assert sandbox.snap_name("/usr/bin/soffice") is None
    launcher = "/var/lib/flatpak/exports/bin/org.libreoffice.LibreOffice"
    assert sandbox.flatpak_app(launcher) == "org.libreoffice.LibreOffice"
    assert sandbox.flatpak_app("/usr/lib/libreoffice/program/soffice") is None


def test_reachable_dirs(home):
    assert sandbox.reachable_dir("/snap/bin/libreoffice") == home / "snap/libreoffice/common"
    user = home / ".local/share/flatpak/exports/bin/org.libreoffice.LibreOffice"
    assert sandbox.reachable_dir(user) == home / ".var/app/org.libreoffice.LibreOffice/cache"
    assert sandbox.reachable_dir("/usr/bin/soffice") is None


def _flatpak_world(monkeypatch, home, app_id):
    launcher = home / ".local/share/flatpak/exports/bin" / app_id
    launcher.parent.mkdir(parents=True)
    launcher.write_text("#!/bin/sh\n")
    real_which = sandbox.shutil.which
    monkeypatch.setattr(
        sandbox.shutil, "which", lambda n: "/usr/bin/flatpak" if n == "flatpak" else real_which(n)
    )
    return launcher


def test_flatpak_libreoffice_is_found(home, monkeypatch):
    monkeypatch.setattr(libreoffice, "find_in_tools", lambda *a: None)
    monkeypatch.setattr(libreoffice.process, "find_executable", lambda *a, **k: None)
    assert libreoffice.soffice_path() is None
    launcher = _flatpak_world(monkeypatch, home, libreoffice.FLATPAK_ID)
    assert libreoffice.soffice_path() == str(launcher)
    assert libreoffice.is_available()


def test_flatpak_calibre_is_found_and_run_through_flatpak(home, monkeypatch, tmp_path):
    monkeypatch.setattr(calibre, "find_in_tools", lambda *a: None)
    monkeypatch.setattr(calibre.process, "find_executable", lambda *a, **k: None)
    launcher = _flatpak_world(monkeypatch, home, calibre.FLATPAK_ID)
    monkeypatch.setattr(calibre.shutil, "which", lambda n: "/usr/bin/flatpak")
    assert calibre.ebook_convert_path() == str(launcher)

    src = tmp_path / "book.epub"
    src.write_bytes(b"epub")
    dest = tmp_path / "out" / "book.mobi"
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        Path(cmd[-1]).write_bytes(b"mobi")  # ebook-convert writes its output

    monkeypatch.setattr(calibre.process, "run", fake_run)
    calibre.convert(src, dest, cancel_event=threading.Event())
    [cmd] = seen
    assert cmd[:4] == ["/usr/bin/flatpak", "run", "--command=ebook-convert", calibre.FLATPAK_ID]
    work = home / ".var/app" / calibre.FLATPAK_ID / "cache"
    assert Path(cmd[4]).is_relative_to(work) and Path(cmd[5]).is_relative_to(work)
    assert dest.read_bytes() == b"mobi"
    assert list(work.iterdir()) == []  # the work folder is gone


def test_snap_libreoffice_works_in_its_own_folder(home, monkeypatch, tmp_path):
    src = tmp_path / "letter.docx"
    src.write_bytes(b"docx")
    dest = tmp_path / "letter.pdf"
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        outdir = Path(cmd[cmd.index("--outdir") + 1])
        (outdir / "letter.pdf").write_bytes(b"%PDF")

    monkeypatch.setattr(libreoffice.process, "run", fake_run)
    libreoffice.convert(
        src, "pdf", dest, cancel_event=threading.Event(), soffice="/snap/bin/libreoffice"
    )
    [cmd] = seen
    common = home / "snap/libreoffice/common"
    profile = next(a for a in cmd if a.startswith("-env:UserInstallation="))
    assert (
        profile
        == f"-env:UserInstallation={(common / 'UniversalEdit/libreoffice-profile').as_uri()}"
    )
    assert Path(cmd[-1]).is_relative_to(common) and Path(cmd[-1]).name == "letter.docx"
    assert Path(cmd[cmd.index("--outdir") + 1]).is_relative_to(common)
    assert dest.read_bytes() == b"%PDF"
    assert [p.name for p in common.iterdir()] == ["UniversalEdit"]  # work folder removed


def test_plain_libreoffice_is_given_the_file_itself(monkeypatch, tmp_path):
    src = tmp_path / "a.odt"
    src.write_bytes(b"odt")
    seen = []

    def fake_run(cmd, **kw):
        seen.append(cmd)
        (Path(cmd[cmd.index("--outdir") + 1]) / "a.pdf").write_bytes(b"%PDF")

    monkeypatch.setattr(libreoffice.process, "run", fake_run)
    monkeypatch.setattr(libreoffice, "kept_profile_dir", lambda *a: tmp_path / "profile")
    libreoffice.convert(
        src, "pdf", tmp_path / "a.pdf", cancel_event=threading.Event(), soffice="/usr/bin/soffice"
    )
    assert seen[0][-1] == str(src)
