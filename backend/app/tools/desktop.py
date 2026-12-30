"""Explicitly invoked, allowlisted Windows desktop actions."""

import os
import shutil
import subprocess


class DesktopUnavailableError(RuntimeError):
    pass


class UnknownDesktopAppError(LookupError):
    pass


IS_WINDOWS = os.name == "nt"
_APPS = {
    "notepad": {
        "name": "Notepad",
        "description": "Open a plain-text editor.",
        "executable": "notepad.exe",
    },
    "calculator": {
        "name": "Calculator",
        "description": "Open the Windows calculator.",
        "executable": "calc.exe",
    },
    "file-explorer": {
        "name": "File Explorer",
        "description": "Open Windows File Explorer.",
        "executable": "explorer.exe",
    },
}


def list_apps() -> list[dict[str, str | bool]]:
    if not IS_WINDOWS:
        return []
    return [
        {
            "id": app_id,
            "name": details["name"],
            "description": details["description"],
            "available": shutil.which(details["executable"]) is not None,
        }
        for app_id, details in _APPS.items()
    ]


def launch_app(app_id: str) -> dict[str, str]:
    if not IS_WINDOWS:
        raise DesktopUnavailableError("Windows app launching is only available on Windows.")
    app = _APPS.get(app_id)
    if app is None:
        raise UnknownDesktopAppError(f"'{app_id}' is not an allowed desktop application.")
    executable = app["executable"]
    if shutil.which(executable) is None:
        raise DesktopUnavailableError(f"{app['name']} is not available on this Windows installation.")

    subprocess.Popen([executable], shell=False, close_fds=True)
    return {"id": app_id, "name": app["name"]}
