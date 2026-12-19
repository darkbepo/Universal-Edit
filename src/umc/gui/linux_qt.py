"""Linux desktop pieces of Qt (no Qt import here: ``app.py`` asks before the QApplication, and
the PyInstaller spec / self-test read the plugin list).

* GNOME's own file dialogs: Qt's ``xdgdesktopportal`` platform theme asks the desktop portal
  (xdg-desktop-portal) to show Open / Save / folder pickers, so GNOME, KDE … show their own.
  Where the portal has no file chooser, Qt falls back to its own dialog by itself.
* The Wayland plugins the built app must carry, else Qt falls back to XWayland (blurry when
  scaled, no xdg-activation) or fails to start where there is no XWayland."""

from __future__ import annotations

import os
import sys
from pathlib import Path

PORTAL_THEME = "xdgdesktopportal"
THEME_VAR = "QT_QPA_PLATFORMTHEME"
PORTAL_SERVICE = "dbus-1/services/org.freedesktop.portal.Desktop.service"
NOT_ON_SCREEN = {"offscreen", "minimal", "minimalegl", "vnc", "linuxfb", "eglfs", "vkkhrdisplay"}

# (plugin folder under Qt's plugins, file pattern): checked by the spec and --self-test
LINUX_QT_PLUGINS = (
    ("platforms", "libqwayland*.so"),
    ("platforms", "libqxcb.so"),
    ("platformthemes", "libqxdgdesktopportal.so"),
    ("wayland-decoration-client", "*.so"),
    ("wayland-shell-integration", "libxdg-shell.so"),
    ("wayland-graphics-integration-client", "*.so"),
)


def missing_plugins(plugins_dir: Path) -> list[str]:
    """The entries of LINUX_QT_PLUGINS with no file in ``plugins_dir``."""
    return [
        f"{kind}/{pattern}"
        for kind, pattern in LINUX_QT_PLUGINS
        if not any((plugins_dir / kind).glob(pattern))
    ]


def portal_installed(env: dict[str, str]) -> bool:
    """xdg-desktop-portal can be started on the session bus (its D-Bus service file)."""
    home = env.get("XDG_DATA_HOME") or str(Path(env.get("HOME", "~")).expanduser() / ".local/share")
    # os.pathsep is ":" on Linux (the XDG rule); on Windows the tests' C:\ paths stay whole
    data_dirs = env.get("XDG_DATA_DIRS") or os.pathsep.join(("/usr/local/share", "/usr/share"))
    dirs = [home, *data_dirs.split(os.pathsep)]
    return any(d and (Path(d) / PORTAL_SERVICE).is_file() for d in dirs)


def wants_portal_theme(env: dict[str, str], platform: str = sys.platform) -> bool:
    """Use the portal's file dialogs: Linux, on a real screen, the portal there, and the user
    hasn't chosen a platform theme of their own."""
    if not platform.startswith("linux") or env.get(THEME_VAR):
        return False
    qpa = env.get("QT_QPA_PLATFORM", "").split(";")[0].split(":")[0].strip()
    if qpa in NOT_ON_SCREEN:
        return False
    if not (env.get("WAYLAND_DISPLAY") or env.get("DISPLAY")):
        return False
    return portal_installed(env)


def use_portal_dialogs(env: dict[str, str] | None = None, platform: str = sys.platform) -> bool:
    """Before the QApplication: pick the portal platform theme when it fits (True if set)."""
    env = os.environ if env is None else env
    if not wants_portal_theme(env, platform):
        return False
    env[THEME_VAR] = PORTAL_THEME
    return True


def forget_portal_choice(was_set: bool, env: dict[str, str] | None = None) -> None:
    """After the QApplication (the theme is loaded by then): programs we start don't inherit
    our choice."""
    env = os.environ if env is None else env
    if was_set and env.get(THEME_VAR) == PORTAL_THEME:
        del env[THEME_VAR]
