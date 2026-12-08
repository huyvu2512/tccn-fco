from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

APP_VERSION = "1.0.2"
GITHUB_REPO = "huyvu2512/tccn-fco"
RELEASES_LATEST_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
EXE_ASSET_NAME = "TCCN-FCO-Auto.exe"


@dataclass
class ReleaseInfo:
    version: str
    release_url: str
    exe_url: Optional[str] = None
    notes: str = ""


def _parse_version(ver: str) -> tuple[int, ...]:
    clean = ver.strip().lstrip("vV")
    parts = []
    for p in clean.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def check_latest_release(timeout: float = 5.0) -> Optional[ReleaseInfo]:
    """
    Check GitHub Releases via /releases/latest redirect (no API rate limits).
    Returns ReleaseInfo if a newer version exists, else None.
    """
    try:
        req = urllib.request.Request(
            RELEASES_LATEST_URL,
            method="HEAD",
            headers={"User-Agent": f"TCCN-FCO/{APP_VERSION}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = resp.geturl()

        if "/releases/tag/" not in final_url:
            return None
        tag = final_url.rstrip("/").split("/releases/tag/")[-1].strip()
        if not tag or _parse_version(tag) <= _parse_version(APP_VERSION):
            return None

        exe_url = f"https://github.com/{GITHUB_REPO}/releases/download/{tag}/{EXE_ASSET_NAME}"
        return ReleaseInfo(
            version=tag,
            release_url=final_url,
            exe_url=exe_url,
        )
    except Exception:
        return None


def check_for_update_async(on_found: Callable[[ReleaseInfo], None]) -> None:
    def _worker() -> None:
        info = check_latest_release()
        if info is not None:
            on_found(info)

    threading.Thread(target=_worker, daemon=True).start()


def download_update(info: ReleaseInfo) -> Optional[Path]:
    """Download the new .exe next to the current frozen executable."""
    if not getattr(sys, "frozen", False) or not info.exe_url:
        return None

    cur_exe = Path(sys.executable).resolve()
    new_exe = cur_exe.with_name(f"{cur_exe.stem}_new.exe")
    req = urllib.request.Request(info.exe_url, headers={"User-Agent": f"TCCN-FCO/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(new_exe, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
    return new_exe


def launch_update_script(new_exe: Path) -> bool:
    """
    Spawn a hidden, detached .bat that waits for the current .exe to exit,
    replaces it with new_exe, clears PyInstaller _MEIPASS2 env vars, and
    relaunches the updated .exe.
    """
    if not getattr(sys, "frozen", False) or not new_exe.exists():
        return False

    cur_exe = Path(sys.executable).resolve()
    bat_path = cur_exe.with_name("_tccn_update.bat")

    bat_content = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        'set "_MEIPASS="\r\n'
        'set "_MEIPASS2="\r\n'
        'set "PYINSTALLER_RESET_ENVIRONMENT=1"\r\n'
        f'set "src={new_exe}"\r\n'
        f'set "dst={cur_exe}"\r\n'
        "for /l %%i in (1,1,30) do (\r\n"
        '    move /y "%src%" "%dst%" >nul 2>&1\r\n'
        "    if not errorlevel 1 goto launch\r\n"
        "    ping -n 2 127.0.0.1 >nul\r\n"
        ")\r\n"
        ":launch\r\n"
        'if exist "%dst%" start "" "%dst%"\r\n'
        'del "%~f0" >nul 2>&1\r\n'
    )
    bat_path.write_text(bat_content, encoding="utf-8")

    clean_env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("_MEIPASS") and not k.startswith("_PYI_")
    }
    clean_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"

    flags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    subprocess.Popen(
        ["cmd", "/c", str(bat_path)],
        env=clean_env,
        creationflags=flags,
        close_fds=True,
    )
    return True


def apply_update(info: ReleaseInfo) -> bool:
    """
    If running as frozen .exe and exe_url exists: download & self-replace via temp .bat,
    returning True so caller can exit immediately.
    Otherwise open the release page in browser and return False.
    """
    new_exe = download_update(info)
    if new_exe is None:
        webbrowser.open(info.release_url)
        return False
    return launch_update_script(new_exe)
