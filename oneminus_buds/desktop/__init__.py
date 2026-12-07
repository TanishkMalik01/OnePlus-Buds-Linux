"""Linux desktop window, system tray, and single-instance runtime helpers."""

from .tray_app import run_desktop_app, try_activate_existing_instance

__all__ = ["run_desktop_app", "try_activate_existing_instance"]
