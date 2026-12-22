"""Application bootstrap for the ScrapePilot desktop app."""

from __future__ import annotations

import sys

from ..config import configure_logging, make_console_streams_safe
from .main_window import MainWindow
from .theme import apply_theme
from .widgets import app_icon


def _set_windows_app_id() -> None:
    """Give the app its own taskbar group and icon on Windows."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ScrapePilot.Desktop.App")
    except Exception:  # pragma: no cover - best effort only
        pass


def main() -> int:
    make_console_streams_safe()
    configure_logging()
    _set_windows_app_id()
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    created = app is None
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName("ScrapePilot")
    app.setApplicationDisplayName("ScrapePilot")
    app.setOrganizationName("ScrapePilot")
    app.setWindowIcon(app_icon())
    apply_theme(app)
    window = MainWindow()
    window.show()
    if created:
        return int(app.exec())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
