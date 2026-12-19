"""Linux: big temporary work goes to ~/.cache when /tmp is in RAM (tmpfs)."""

import sys
import tempfile
import time
from pathlib import Path

import pytest

from umc.core import cleanup, paths

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")


@pytest.fixture(autouse=True)
def not_root(monkeypatch):
    monkeypatch.setattr(paths, "_is_root", lambda: False)  # CI containers may run as root


@pytest.fixture
def restore_tempdir():
    before = tempfile.tempdir
    yield
    tempfile.tempdir = before
    paths.SYSTEM_TEMP.clear()


def _mounts(tmp_path: Path, temp_type: str, cache_type: str = "ext4") -> Path:
    # A stand-in system temp folder (tmp_path itself is in the real /tmp).
    system_temp = (tmp_path / "systemp").resolve()
    system_temp.mkdir(exist_ok=True)
    tempfile.tempdir = str(system_temp)
    f = tmp_path / "mounts"
    f.write_text(
        f"/dev/sda1 / ext4 rw 0 0\n"
        f"tmpfs {system_temp} {temp_type} rw,nosuid 0 0\n"
        f"tmpfs {tmp_path / 'ramcache'} {cache_type} rw 0 0\n"
    )
    return f


def test_moves_temp_off_tmpfs(tmp_path, restore_tempdir):
    system_temp = (tmp_path / "systemp").resolve()
    env = {"HOME": str(tmp_path / "home"), "XDG_CACHE_HOME": str(tmp_path / "cache")}
    target = paths.use_disk_temp(_mounts(tmp_path, "tmpfs"), env)
    assert target == tmp_path / "cache" / "UniversalEdit" / "tmp"
    assert target.stat().st_mode & 0o777 == 0o700
    assert tempfile.gettempdir() == str(target)
    with tempfile.TemporaryDirectory(prefix="umc-x-") as d:
        assert Path(d).parent == target
    assert [system_temp] == paths.SYSTEM_TEMP


def test_default_cache_is_under_home(tmp_path, restore_tempdir):
    target = paths.use_disk_temp(_mounts(tmp_path, "tmpfs"), {"HOME": str(tmp_path)})
    assert target == tmp_path / ".cache" / "UniversalEdit" / "tmp"


@pytest.mark.parametrize("var", ["TMPDIR", "TEMP", "TMP"])
def test_users_choice_wins(tmp_path, restore_tempdir, var):
    mounts = _mounts(tmp_path, "tmpfs")
    before = tempfile.gettempdir()
    env = {var: "/somewhere", "HOME": str(tmp_path)}
    assert paths.use_disk_temp(mounts, env) is None
    assert tempfile.gettempdir() == before


def test_disk_temp_is_left_alone(tmp_path, restore_tempdir):
    mounts = _mounts(tmp_path, "ext4")
    before = tempfile.gettempdir()
    assert paths.use_disk_temp(mounts, {"HOME": str(tmp_path)}) is None
    assert tempfile.gettempdir() == before


def test_cache_in_ram_too_changes_nothing(tmp_path, restore_tempdir):
    mounts = _mounts(tmp_path, "tmpfs", "tmpfs")
    before = tempfile.gettempdir()
    env = {"XDG_CACHE_HOME": str(tmp_path / "ramcache"), "HOME": str(tmp_path)}
    assert paths.use_disk_temp(mounts, env) is None
    assert tempfile.gettempdir() == before


def test_mount_lookup_takes_the_deepest_mount(tmp_path):
    f = tmp_path / "mounts"
    f.write_text("/dev/a / ext4 rw 0 0\ntmpfs /tmp tmpfs rw 0 0\n/dev/b /tmp/disk ext4 rw 0 0\n")
    assert paths._mount_type(Path("/tmp/x"), f) == "tmpfs"
    assert paths._mount_type(Path("/tmp/disk/x"), f) == "ext4"
    assert paths._mount_type(Path("/tmpfoo"), f) == "ext4"
    assert paths._mount_type(Path("/x"), tmp_path / "missing") is None


def test_cleanup_sweeps_old_and_new_temp(tmp_path, restore_tempdir, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    old, new = tmp_path / "old", tmp_path / "new"
    paths.SYSTEM_TEMP[:] = [old]
    tempfile.tempdir = str(new)
    snap = tmp_path / "home" / "snap" / "libreoffice" / "common"
    leftovers = [old / "umc-video-1", new / "umc-video-2", snap / "umc-lo-3"]
    stale = time.time() - cleanup.TEMP_MAX_AGE - 3600
    import os

    for d in leftovers:
        d.mkdir(parents=True)
        (d / "f").write_bytes(b"x" * 10)
        os.utime(d / "f", (stale, stale))
        os.utime(d, (stale, stale))
    assert {old, new, snap} <= set(cleanup.temp_dirs())
    cleanup.sweep_leftovers()
    assert not any(d.exists() for d in leftovers)


def test_root_keeps_the_system_temp(tmp_path, restore_tempdir, monkeypatch):
    # the .deb's prerm runs --unregister as root: nothing may be left in /root/.cache
    monkeypatch.setattr(paths, "_is_root", lambda: True)
    assert paths.use_disk_temp(_mounts(tmp_path, "tmpfs"), {"HOME": str(tmp_path)}) is None
    assert not (tmp_path / ".cache").exists()
