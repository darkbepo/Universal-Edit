"""The Update button: finding what's new (app, editors, tools) and updating it."""

import threading
from pathlib import Path

import pytest

from umc import __version__
from umc.tools import installer, updater


def test_versions():
    assert updater.parse_version("v1.2.10") == (1, 2, 10)
    assert updater.parse_version("gs10031") == (10031,)
    assert updater.parse_version("nothing") == ()
    assert updater.is_newer("0.2.0", "0.1.9")
    assert updater.is_newer("1.10", "1.9")
    assert not updater.is_newer("0.1.0", "0.1.0")
    assert not updater.is_newer("24.8.2", "24.8.2.1")  # LibreOffice: only the listed parts
    assert updater.is_newer("24.8.3", "24.8.2.1")
    assert updater.is_newer("3.6", "3.5.0")
    assert not updater.is_newer("3.6", None)  # unknown: no guessing
    assert not updater.is_newer("", "1.0")


RELEASE = {
    "tag_name": "v99.0.0",
    "assets": [
        {"name": "UniversalEdit-99.0.0-windows.zip", "browser_download_url": "https://x/zip"},
        {
            "name": "UniversalEdit-setup.exe",
            "browser_download_url": "https://x/setup.exe",
            "digest": "sha256:" + "a" * 64,
        },
        {
            "name": "universal-edit_99.0.0_amd64.deb",
            "browser_download_url": "https://x/ue.deb",
            "digest": "sha256:" + "b" * 64,
        },
    ],
}


def test_release_asset_per_system():
    win = updater.pick_app_asset(RELEASE, "win32")
    assert (win.version, win.url, win.sha256) == ("99.0.0", "https://x/setup.exe", "a" * 64)
    deb = updater.pick_app_asset(RELEASE, "linux")
    assert deb.name == "universal-edit_99.0.0_amd64.deb" and deb.sha256 == "b" * 64
    assert updater.pick_app_asset(RELEASE, "darwin") is None
    assert updater.pick_app_asset({"tag_name": "v1", "assets": []}, "win32") is None


def test_check_app(monkeypatch):
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(updater, "_get_json", lambda url: RELEASE)
    assert updater.check_app().version == "99.0.0"
    assert updater.check_app(current="100.0") is None  # already newer
    monkeypatch.setattr(updater, "_get_json", lambda url: {**RELEASE, "prerelease": True})
    assert updater.check_app() is None


def test_report_problems_in_plain_words(monkeypatch):
    def offline(url):
        raise installer.InstallError("Couldn't reach the download server.")

    monkeypatch.setattr(updater, "_get_json", offline)
    report = updater.check_all()
    assert report.app is None and "Couldn't reach the download server." in report.problems[0]


def test_tool_versions_are_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("UMC_TOOLS_DIR", str(tmp_path))
    assert installer.recorded_versions() == {}
    installer.record_version("Pandoc", "3.5")
    assert installer.installed_version("Pandoc") == "3.5"
    assert installer.private_tools() == []
    (tmp_path / "pandoc").mkdir()
    assert installer.private_tools() == ["Pandoc"]


def test_tools_with_a_newer_version(tmp_path, monkeypatch):
    monkeypatch.setattr(updater.sys, "platform", "win32")
    monkeypatch.setattr(installer, "private_tools", lambda: ["Pandoc", "LibreOffice", "Calibre"])
    have = {"Pandoc": "3.5", "LibreOffice": "24.8.2.1", "Calibre": None}
    monkeypatch.setattr(installer, "installed_version", have.get)
    latest = {"Pandoc": "3.6", "LibreOffice": "24.8.2", "Calibre": "8.0"}
    monkeypatch.setattr(installer, "latest_version", latest.get)
    found = updater.check_tools()
    assert [(t.tool, t.installed, t.latest) for t in found] == [("Pandoc", "3.5", "3.6")]
    done = []
    monkeypatch.setitem(installer.INSTALLERS, "Pandoc", lambda p, c: done.append("Pandoc"))
    assert updater.update_tools(found, lambda f, m: None, threading.Event()) == []
    assert done == ["Pandoc"]


def test_editors_made_for_another_version(monkeypatch):
    from umc.core import addons

    monkeypatch.setattr(addons, "from_source", lambda: False)
    versions = {"image": "0.0.1", "audio": __version__}
    monkeypatch.setattr(
        addons, "manifest", lambda i: {"id": i, "version": versions[i]} if i in versions else None
    )
    assert updater.outdated_addons() == ["image"]


def test_windows_hand_over_to_the_installer():
    cmd = updater.windows_restart_command(
        Path(r"C:\T\UniversalEdit-setup.exe"), Path(r"C:\P\UniversalEdit.exe")
    )
    assert cmd.startswith('cmd /s /c "start "" /wait "C:\\T\\UniversalEdit-setup.exe" /SILENT')
    assert '& start "" "C:\\P\\UniversalEdit.exe""' in cmd and "/CLOSEAPPLICATIONS" in cmd


def test_download_needs_a_checksum():
    bare = updater.AppUpdate("99.0.0", "https://x/setup.exe", None, "UniversalEdit-setup.exe")
    with pytest.raises(updater.UpdateError, match="no checksum"):
        updater.download_app(bare, lambda f, m: None, threading.Event())


def test_linux_update(monkeypatch, tmp_path):
    script = updater.linux_update_script(tmp_path / "ue.deb", ["pandoc"])
    apt = "apt-get -o DPkg::Lock::Timeout=300"  # waits while unattended-upgrades runs
    assert f"{apt} update -q || true" in script
    assert f"{apt} install -y -q '{tmp_path / 'ue.deb'}'" in script
    assert f"{apt} install -y -q --only-upgrade pandoc" in script
    assert "--only-upgrade" not in updater.linux_update_script(tmp_path / "x.deb", [])
    report = updater.Report(app=updater.AppUpdate("9", "u", "s", "n"), linux_packages=["ffmpeg"])
    # The app always comes from the release's checked .deb, never a (maybe missing) apt source.
    assert updater.linux_packages_for(report) == ["ffmpeg"]
    monkeypatch.setattr(updater.shutil, "which", lambda name: None)
    with pytest.raises(updater.UpdateError, match="sudo apt update && sudo apt install"):
        updater.run_linux_update(None, ["ffmpeg"], threading.Event())


def test_apt_dry_run(monkeypatch):
    class Done:
        stdout = (
            "Inst libavcodec61 [7:6.1] (7:6.1.1 Ubuntu)\nInst ffmpeg [7:6.1] (7:6.1.1 Ubuntu)\n"
            "Conf ffmpeg\nInst pandoc:amd64 [3.1] (3.1.3)\n"
        )

    monkeypatch.setattr(updater.shutil, "which", lambda name: "/usr/bin/apt-get")
    monkeypatch.setattr(updater.subprocess, "run", lambda *a, **k: Done())
    assert updater.apt_upgradable() == ["ffmpeg", "pandoc"]  # not the libraries they pull in


def _http_error(code, headers, body=b""):
    import email.message
    import io
    import urllib.error

    msg = email.message.Message()
    for k, v in headers.items():
        msg[k] = v
    return urllib.error.HTTPError(
        "https://api.github.com/x", code, "Forbidden", msg, io.BytesIO(body)
    )


def test_github_rate_limit_is_not_an_offline_message(monkeypatch):
    import time

    reset = 1_900_000_000
    limited = _http_error(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset)})

    def refuse(req, timeout):
        raise limited

    monkeypatch.setattr(installer.urllib.request, "urlopen", refuse)
    with pytest.raises(installer.RateLimited) as caught:
        installer._get("https://api.github.com/x")
    err = caught.value
    assert err.reset_at == reset and "internet" not in str(err)
    assert "GitHub is busy" in str(err)
    assert time.strftime("%H:%M", time.localtime(reset)) in str(err)
    # 429 with Retry-After, and a 403 that only says so in its text
    err = installer.http_error("u", _http_error(429, {"Retry-After": "120"}), now=1000.0)
    assert isinstance(err, installer.RateLimited) and err.reset_at == 1120.0
    body = b'{"message": "API rate limit exceeded for 1.2.3.4."}'
    err = installer.http_error("u", _http_error(403, {}, body), now=1000.0)
    assert isinstance(err, installer.RateLimited) and err.reset_at is None
    assert "Try again in a little while" in str(err)
    # Any other error code: the server answered, so the connection is fine
    err = installer.http_error("u", _http_error(404, {}), now=1000.0)
    assert not isinstance(err, installer.RateLimited)
    assert "answered with an error (404)" in str(err) and "internet" not in str(err)


def test_rate_limit_tells_when_to_check_again(monkeypatch):
    def limited(url):
        raise installer.RateLimited("GitHub is busy right now.", reset_at=1234.0)

    monkeypatch.setattr(updater, "_get_json", limited)
    report = updater.check_all()
    assert report.retry_after == 1234.0 and report.problems == ["GitHub is busy right now."]
    monkeypatch.setattr(updater, "_get_json", lambda url: RELEASE)
    assert updater.check_all().retry_after is None


def _fake_linux_update(monkeypatch, tmp_path, *, fails=False, version_after="99.0.0"):
    folder = tmp_path / "umc-update-x"
    calls = []

    def download(update, progress, cancel):
        folder.mkdir()
        (folder / update.name).write_bytes(b"deb")
        return folder / update.name

    def run(deb, packages, cancel):
        assert deb.exists()
        calls.append((deb.name, packages))
        if fails:
            raise updater.UpdateError("apt couldn't finish the update.")

    monkeypatch.setattr(updater, "download_app", download)
    monkeypatch.setattr(updater, "run_linux_update", run)
    monkeypatch.setattr(updater, "installed_package_version", lambda package="x": version_after)
    return folder, calls


def test_linux_update_deletes_the_download_and_checks_the_version(monkeypatch, tmp_path):
    update = updater.AppUpdate("99.0.0", "u", "s", "universal-edit_99.0.0_amd64.deb")
    folder, calls = _fake_linux_update(monkeypatch, tmp_path)
    updater.install_linux_update(update, ["ffmpeg"], lambda f, m: None, threading.Event())
    assert calls == [("universal-edit_99.0.0_amd64.deb", ["ffmpeg"])]
    assert not folder.exists()

    folder, calls = _fake_linux_update(monkeypatch, tmp_path, fails=True)
    with pytest.raises(updater.UpdateError):
        updater.install_linux_update(update, [], lambda f, m: None, threading.Event())
    assert calls and not folder.exists()  # deleted after a failure too

    folder, calls = _fake_linux_update(monkeypatch, tmp_path, version_after="1.0.0")
    with pytest.raises(updater.UpdateError, match="didn't get installed .still 1.0.0"):
        updater.install_linux_update(update, [], lambda f, m: None, threading.Event())
    assert not folder.exists()

    folder, calls = _fake_linux_update(monkeypatch, tmp_path, version_after=None)
    with pytest.raises(updater.UpdateError, match="didn't get installed"):
        updater.install_linux_update(update, [], lambda f, m: None, threading.Event())


def test_installed_package_version(monkeypatch):
    class Done:
        returncode = 0
        stdout = "1.2.0-1"

    seen = []
    monkeypatch.setattr(updater.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(updater.subprocess, "run", lambda args, **k: seen.append(args) or Done())
    assert updater.installed_package_version() == "1.2.0-1"
    assert seen[0][1:] == ["-W", "-f=${Version}", "universal-edit"]
    assert not updater.is_newer("1.2.0", "1.2.0-1")
    Done.returncode = 1
    assert updater.installed_package_version() is None


def test_a_failed_download_leaves_nothing(monkeypatch, tmp_path):
    made = []
    real_mkdtemp = updater.tempfile.mkdtemp

    def mkdtemp(prefix):
        made.append(Path(real_mkdtemp(prefix=prefix, dir=tmp_path)))
        return str(made[-1])

    def broken(url, dest, **kw):
        dest.write_bytes(b"half")
        raise installer.InstallError("Couldn't reach the download server.")

    monkeypatch.setattr(updater.tempfile, "mkdtemp", mkdtemp)
    monkeypatch.setattr(installer, "download", broken)
    update = updater.AppUpdate("99.0.0", "u", "s", "x.deb")
    with pytest.raises(installer.InstallError):
        updater.download_app(update, lambda f, m: None, threading.Event())
    assert made and not made[0].exists()


pytest.importorskip("pytestqt")


def test_dialog_updates_everything_on_windows(qtbot, monkeypatch, tmp_path):
    from umc.gui import update_dialog

    monkeypatch.setattr(update_dialog.sys, "platform", "win32")
    report = updater.Report(
        app=updater.AppUpdate("99.0.0", "u", "s", "UniversalEdit-setup.exe"),
        tools=[updater.ToolUpdate("Pandoc", "3.5", "3.6")],
    )
    calls = []
    monkeypatch.setattr(updater, "update_tools", lambda u, p, c: calls.append("tools") or [])
    setup = tmp_path / "UniversalEdit-setup.exe"
    monkeypatch.setattr(updater, "download_app", lambda u, p, c: calls.append("app") or setup)
    monkeypatch.setattr(updater, "start_windows_update", lambda s: calls.append(("run", s)))
    monkeypatch.setattr(update_dialog.QApplication, "quit", lambda: calls.append("quit"))
    d = update_dialog.UpdateDialog(report=report)
    qtbot.addWidget(d)
    assert d.title.text() == "Updates are ready"
    assert "Pandoc 3.5 → 3.6" in d.lines.text() and "→ 99.0.0" in d.lines.text()
    assert not d.update_button.isHidden()
    d.update_button.click()
    qtbot.waitUntil(lambda: "quit" in calls, timeout=5000)
    assert calls == ["tools", "app", ("run", setup), "quit"]


def test_dialog_when_nothing_is_new(qtbot, monkeypatch):
    from umc.gui import update_dialog

    monkeypatch.setattr(updater, "check_all", lambda: updater.Report())
    d = update_dialog.UpdateDialog()
    qtbot.addWidget(d)
    qtbot.waitUntil(lambda: d.title.text() == "Everything is up to date", timeout=5000)
    assert d.update_button.isHidden() and not d.check_button.isHidden()


def test_dialog_when_the_check_failed(qtbot, monkeypatch):
    from umc.gui import update_dialog

    problem = "Couldn't check for a new version of Universal Edit: no network."
    monkeypatch.setattr(updater, "check_all", lambda: updater.Report(problems=[problem]))
    d = update_dialog.UpdateDialog()
    qtbot.addWidget(d)
    qtbot.waitUntil(lambda: d.job is None, timeout=5000)
    assert d.title.text() == "Couldn't check for updates"
    assert problem in d.status.text() and not d.check_button.isHidden()


def test_daily_check_shows_the_button(qtbot, monkeypatch):
    from PySide6.QtCore import QCoreApplication

    QCoreApplication.setOrganizationName("UMC-tests")
    from umc.gui import update_dialog
    from umc.gui.launcher import AppController

    report = updater.Report(app=updater.AppUpdate("99.0.0", "u", "s", "n"))
    monkeypatch.setattr(updater, "check_all", lambda: report)
    monkeypatch.setattr(update_dialog, "due", lambda now=None: True)
    c = AppController(listen=False)
    w = c.show_main()
    qtbot.addWidget(w)
    assert w.update_available.isHidden()
    c.start_update_check()
    qtbot.waitUntil(lambda: not w.update_available.isHidden(), timeout=5000)
    later = c.free_main()  # a window opened afterwards shows it too
    if later is not w:
        qtbot.addWidget(later)
        assert not later.update_available.isHidden()


def test_linux_update_restarts_by_itself(qtbot, monkeypatch):
    from umc.gui import update_dialog

    monkeypatch.setattr(update_dialog.sys, "platform", "linux")
    monkeypatch.setattr(update_dialog, "RESTART_DELAY_MS", 10)
    report = updater.Report(app=updater.AppUpdate("99.0.0", "u", "s", "x.deb"))
    calls = []
    monkeypatch.setattr(
        updater, "install_linux_update", lambda u, pk, p, c: calls.append(("install", u, pk))
    )
    monkeypatch.setattr(updater, "restart_app", lambda: calls.append("restart"))
    monkeypatch.setattr(update_dialog.QApplication, "quit", lambda: calls.append("quit"))
    d = update_dialog.UpdateDialog(report=report)
    qtbot.addWidget(d)
    d.update_button.click()
    qtbot.waitUntil(lambda: "restarts now" in d.title.text(), timeout=5000)
    assert not d.restart_button.isHidden() and not d.close_button.isEnabled()
    assert d.update_button.isHidden() and d.check_button.isHidden()
    monkeypatch.setattr(update_dialog, "QUIT_REFUSED_MS", 60_000)
    qtbot.waitUntil(lambda: "quit" in calls, timeout=5000)
    assert "restart" not in calls  # the new copy starts only when this one really quits
    d.restart_button.click()  # pressed too: still only one quit
    d._start_new_copy()  # what aboutToQuit runs
    assert calls == [("install", report.app, []), "quit", "restart"]
    d._restarting = False  # never start a real copy when the test app ends


def test_restart_waits_when_a_window_refuses_to_close(qtbot, monkeypatch):
    from umc.gui import update_dialog

    calls = []
    monkeypatch.setattr(updater, "restart_app", lambda: calls.append("restart"))
    monkeypatch.setattr(update_dialog.QApplication, "quit", lambda: calls.append("quit"))
    monkeypatch.setattr(update_dialog, "QUIT_REFUSED_MS", 10)
    d = update_dialog.UpdateDialog(report=updater.Report())
    qtbot.addWidget(d)
    d.restart()
    qtbot.waitUntil(lambda: "other windows" in d.status.text(), timeout=5000)
    assert not d.restart_button.isHidden()
    d._start_new_copy()  # a later, ordinary quit: no new copy
    assert calls == ["quit"]


def _clear_update_settings():
    from PySide6.QtCore import QSettings

    from umc.gui import update_dialog

    QSettings().remove(update_dialog.LAST_CHECK)
    QSettings().remove(update_dialog.RETRY_AFTER)


def test_daily_check_remembers_its_start_and_the_rate_limit(qtbot, monkeypatch):
    import time

    from PySide6.QtCore import QSettings

    from umc.gui import update_dialog

    monkeypatch.setattr(update_dialog.sys, "frozen", True, raising=False)
    _clear_update_settings()
    try:
        assert update_dialog.due()
        started = threading.Event()
        release = threading.Event()
        reset = time.time() + 1800
        limited = updater.Report(problems=["GitHub is busy right now."], retry_after=reset)

        def slow_check():
            started.set()
            release.wait(5)
            return limited

        monkeypatch.setattr(updater, "check_all", slow_check)
        check = update_dialog.BackgroundCheck()
        found = []
        check.found.connect(found.append)
        check.start()
        assert started.wait(5)
        # saved as soon as it starts: a quick restart doesn't ask GitHub again
        assert QSettings().value(update_dialog.LAST_CHECK, 0.0, float) > 0
        assert not update_dialog.due()
        release.set()
        qtbot.waitUntil(lambda: check._job is None, timeout=5000)
        assert found == []  # quiet
        assert QSettings().value(update_dialog.RETRY_AFTER, 0.0, float) == pytest.approx(reset)
        assert update_dialog.due(now=time.time() + update_dialog.DAY + 60)
        QSettings().setValue(update_dialog.LAST_CHECK, 0.0)  # a day passed, but GitHub said:
        assert not update_dialog.due(now=reset - 1)
        assert update_dialog.due(now=reset + 1)
    finally:
        _clear_update_settings()


def test_manual_check_shows_the_rate_limit(qtbot, monkeypatch):
    from PySide6.QtCore import QSettings

    from umc.gui import update_dialog

    _clear_update_settings()
    try:
        report = updater.Report(problems=["GitHub is busy right now. Try again after 13:45."])
        report.retry_after = 1234.0
        monkeypatch.setattr(updater, "check_all", lambda: report)
        d = update_dialog.UpdateDialog()
        qtbot.addWidget(d)
        qtbot.waitUntil(lambda: d.job is None, timeout=5000)
        assert d.title.text() == "Couldn't check for updates"
        assert "Try again after 13:45" in d.status.text()
        assert QSettings().value(update_dialog.RETRY_AFTER, 0.0, float) == 1234.0
    finally:
        _clear_update_settings()


def test_closing_the_window_while_updating_never_hands_over(qtbot, monkeypatch, tmp_path):
    from umc.gui import update_dialog

    monkeypatch.setattr(update_dialog.sys, "platform", "win32")
    report = updater.Report(app=updater.AppUpdate("99.0.0", "u", "s", "x.exe"))
    release = threading.Event()
    calls = []

    def slow_download(u, p, c):
        release.wait(5)
        return tmp_path / "x.exe"

    monkeypatch.setattr(updater, "download_app", slow_download)
    monkeypatch.setattr(updater, "start_windows_update", lambda s: calls.append("run"))
    monkeypatch.setattr(update_dialog.QApplication, "quit", lambda: calls.append("quit"))
    d = update_dialog.UpdateDialog(report=report)
    qtbot.addWidget(d)
    d.show()
    d.update_button.click()
    d.reject()  # Esc while it downloads
    assert d.job.cancel.is_set()
    job = d.job
    release.set()
    qtbot.waitUntil(lambda: d.job is None or job is not d.job, timeout=5000)
    qtbot.wait(100)
    assert calls == []
