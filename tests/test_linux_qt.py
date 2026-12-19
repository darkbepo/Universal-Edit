"""Linux: the portal's file dialogs and the Qt plugins the build carries."""

from pathlib import Path

from umc.gui import linux_qt


def _desktop(tmp_path: Path, portal: bool = True) -> dict[str, str]:
    share = tmp_path / "share"
    if portal:
        service = share / linux_qt.PORTAL_SERVICE
        service.parent.mkdir(parents=True)
        service.write_text("[D-BUS Service]\n")
    return {
        "WAYLAND_DISPLAY": "wayland-0",
        "XDG_DATA_DIRS": str(share),
        "HOME": str(tmp_path / "home"),
    }


def test_portal_dialogs_on_a_linux_desktop(tmp_path):
    env = _desktop(tmp_path)
    assert linux_qt.use_portal_dialogs(env, "linux")
    assert env["QT_QPA_PLATFORMTHEME"] == "xdgdesktopportal"
    linux_qt.forget_portal_choice(True, env)  # programs we start don't inherit it
    assert "QT_QPA_PLATFORMTHEME" not in env


def test_portal_left_alone_when_it_would_not_fit(tmp_path):
    assert not linux_qt.wants_portal_theme(_desktop(tmp_path), "win32")
    assert not linux_qt.wants_portal_theme(_desktop(tmp_path / "n", portal=False), "linux")
    own = {**_desktop(tmp_path / "a"), "QT_QPA_PLATFORMTHEME": "gtk3"}  # the user's choice
    assert not linux_qt.use_portal_dialogs(own, "linux") and own["QT_QPA_PLATFORMTHEME"] == "gtk3"
    linux_qt.forget_portal_choice(False, own)
    assert own["QT_QPA_PLATFORMTHEME"] == "gtk3"
    headless = {**_desktop(tmp_path / "b"), "QT_QPA_PLATFORM": "offscreen"}
    assert not linux_qt.wants_portal_theme(headless, "linux")
    no_screen = _desktop(tmp_path / "c")
    del no_screen["WAYLAND_DISPLAY"]
    assert not linux_qt.wants_portal_theme(no_screen, "linux")
    x11 = {**no_screen, "DISPLAY": ":0"}
    assert linux_qt.wants_portal_theme(x11, "linux")


def test_the_qt_plugins_the_linux_build_needs_exist(tmp_path):
    import sys

    import pytest

    if not sys.platform.startswith("linux"):
        pytest.skip("Linux plugins")
    from PySide6.QtCore import QLibraryInfo

    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
    assert linux_qt.missing_plugins(plugins) == []
    assert linux_qt.missing_plugins(tmp_path) == [f"{k}/{p}" for k, p in linux_qt.LINUX_QT_PLUGINS]
