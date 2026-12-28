"""Finds Slay the Spire 2 and installs the bridge mod into it. Used by the downloadable app (Jarvis.exe)."""
from __future__ import annotations

import re
import shutil
import subprocess
import winreg
from datetime import datetime
from pathlib import Path

APP_ID = "2868840"
MOD_FILES = ("sts2agent.dll", "sts2agent.json")


def is_game_dir(path: Path) -> bool:
    return (path / "data_sts2_windows_x86_64" / "sts2.dll").is_file()


def _steam_dirs() -> list[Path]:
    found = []
    for hive, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(hive, key) as k:
                found.append(Path(winreg.QueryValueEx(k, value)[0]))
        except OSError:
            pass
    return found


def library_paths(vdf_text: str) -> list[Path]:
    """Steam library folders listed in libraryfolders.vdf."""
    return [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', vdf_text)]


def find_game(saved: str = "", steam_dirs: list[Path] | None = None) -> Path | None:
    if saved and is_game_dir(Path(saved)):
        return Path(saved)
    for steam in _steam_dirs() if steam_dirs is None else steam_dirs:
        libs = [steam]
        try:
            libs += library_paths((steam / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8"))
        except OSError:
            pass
        for lib in libs:
            apps = lib / "steamapps"
            name = "Slay the Spire 2"
            try:
                manifest = (apps / f"appmanifest_{APP_ID}.acf").read_text(encoding="utf-8")
                name = re.search(r'"installdir"\s+"([^"]+)"', manifest).group(1)
            except (OSError, AttributeError):
                pass
            if is_game_dir(apps / "common" / name):
                return apps / "common" / name
    return None


def ask_for_game() -> Path | None:
    """Windows' folder picker, for games installed somewhere Steam doesn't know about."""
    import win32com.client
    shell = win32com.client.Dispatch("Shell.Application")
    while True:
        folder = shell.BrowseForFolder(0, "Choose the 'Slay the Spire 2' folder (the one that contains the game's "
                                          "data_sts2_windows_x86_64 folder)", 0x10 | 0x200)
        if folder is None:
            return None
        path = Path(folder.Self.Path)
        if is_game_dir(path):
            return path
        print(f"  {path} is not the Slay the Spire 2 folder. Please choose again.")


def mod_dir(game: Path) -> Path:
    return game / "mods" / "sts2agent"


def mod_is_current(source: Path, game: Path) -> bool:
    try:
        return all((source / f).read_bytes() == (mod_dir(game) / f).read_bytes() for f in MOD_FILES)
    except FileNotFoundError:
        return False


def install_mod(source: Path, game: Path) -> None:
    mod_dir(game).mkdir(parents=True, exist_ok=True)
    for f in MOD_FILES:
        shutil.copyfile(source / f, mod_dir(game) / f)


def remove_mod(game: Path) -> None:
    """Removes only the files this app installed."""
    for f in MOD_FILES:
        (mod_dir(game) / f).unlink(missing_ok=True)
    try:
        mod_dir(game).rmdir()
    except OSError:
        pass  # something else is in there (or it never existed); leave it


def game_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SlayTheSpire2.exe", "/NH"],
                         capture_output=True, text=True, errors="replace").stdout
    return "slaythespire2.exe" in out.lower()


def request_progress_copy(saves: Path, game: Path, backup_root: Path) -> Path:
    """Backs up all saves, then asks the mod to copy normal progress into the modded slot at the next game start."""
    backup = backup_root / f"steam_{datetime.now():%Y%m%d_%H%M%S}"
    shutil.copytree(saves, backup)
    (mod_dir(game) / "restore_progress.flag").touch()
    return backup
