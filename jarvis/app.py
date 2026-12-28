"""Entry point of the downloadable Windows app (Jarvis.exe).

Installs the game mod by itself, then runs the normal voice program. From source, use jarvis.main instead.
"""
from __future__ import annotations

import os
import sys
import types
from pathlib import Path


def _skip_unused_libraries():
    """faster-whisper and openWakeWord import large libraries for features Jarvis never uses (decoding audio files,
    training wake words). The app is built without them, so put empty stand-ins in their place."""
    sys.modules["av"] = types.ModuleType("av")
    verifier = types.ModuleType("openwakeword.custom_verifier_model")
    verifier.train_custom_verifier = None
    sys.modules["openwakeword.custom_verifier_model"] = verifier


_skip_unused_libraries()

from . import config as config_mod  # noqa: E402
from . import gamefiles, main as jarvis_main  # noqa: E402

MOD_SOURCE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent / "dist")) / "mod"


class Problem(Exception):
    """Something the player has to fix; shown without a technical traceback."""


def locate_game(cfg) -> Path:
    game = gamefiles.find_game(cfg.game_dir)
    if game is None:
        print("I couldn't find Slay the Spire 2 through Steam. Please choose its folder in the window that opened.")
        game = gamefiles.ask_for_game()
        if game is None:
            raise Problem("Jarvis needs to know where Slay the Spire 2 is installed. Start Jarvis again to retry.")
        cfg.game_dir = str(game)
        config_mod.save(cfg)
    return game


def ensure_mod(cfg) -> Path:
    game = locate_game(cfg)
    if gamefiles.mod_is_current(MOD_SOURCE, game):
        return game
    if gamefiles.game_running():
        raise Problem("The game mod needs to be installed or updated, but Slay the Spire 2 is running.\n"
                      "Close the game, then start Jarvis again.")
    try:
        gamefiles.install_mod(MOD_SOURCE, game)
    except PermissionError as e:
        raise Problem(f"Windows didn't allow copying the mod into the game folder:\n  {e}\n"
                      "Close the game. If that doesn't help, right-click Jarvis and choose 'Run as administrator' once.")
    print(f"Installed the game mod in {gamefiles.mod_dir(game)}")
    print("Now start Slay the Spire 2. If it asks whether to load mods, say yes.")
    return game


def copy_progress(cfg):
    print("This copies the unlocks and run history from your normal game into the separate save slot the game uses\n"
          "when mods are on. It REPLACES the progress in the modded slot. A backup of all saves is made first.\n")
    if input("Type yes and press Enter to continue: ").strip().lower() != "yes":
        print("Nothing was changed.")
        return
    if gamefiles.game_running():
        raise Problem("Slay the Spire 2 is still running. Close it, then try again.")
    saves = Path(os.environ["APPDATA"]) / "SlayTheSpire2" / "steam"
    if not saves.is_dir():
        raise Problem(f"No saves found in {saves}.")
    backup = gamefiles.request_progress_copy(saves, ensure_mod(cfg), config_mod.DATA_DIR / "save_backups")
    print(f"Backed up your saves to {backup}")
    print("Done. Your progress will be copied the next time you start Slay the Spire 2.")


def selftest():
    """Checks the packaged speech parts without a microphone or the game: Windows speaks, Jarvis must understand."""
    import tempfile
    import wave

    import numpy as np
    import sounddevice
    import win32com.client

    from .audio import FRAME
    from .speech import Transcriber, WakeWord

    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "say.wav")
        stream = win32com.client.Dispatch("SAPI.SpFileStream")
        stream.Format.Type = 18  # 16 kHz, 16 bit, mono
        stream.Open(path, 3)
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        voice.AudioOutputStream = stream
        voice.Speak("Hey Jarvis, play strike on the second enemy.")
        stream.Close()
        with wave.open(path) as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    audio = np.concatenate([np.zeros(FRAME * 12, np.int16), audio, np.zeros(FRAME * 12, np.int16)])
    print("sound library:", sounddevice.get_portaudio_version()[1])
    wake = WakeWord(0.5)
    score = max(max(wake.model.predict(audio[k:k + FRAME]).values()) for k in range(0, len(audio) - FRAME, FRAME))
    heard = Transcriber("base.en", "cpu").transcribe(audio)
    mod_ok = all((MOD_SOURCE / f).is_file() for f in gamefiles.MOD_FILES)
    print(f"wake word score {score:.2f}, heard {heard!r}, mod included: {mod_ok}")
    if score < 0.2 or "strike" not in heard.lower() or not mod_ok:
        raise SystemExit("SELFTEST FAILED")
    print("SELFTEST OK")


def already_running() -> bool:
    """True if another Jarvis is open. Two at once would carry out every command twice."""
    import win32api
    import win32event
    import winerror
    global _mutex  # held until the program ends
    _mutex = win32event.CreateMutex(None, False, "JarvisSTS2")
    return win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS


def run():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace", line_buffering=True)
    args = sys.argv[1:]
    if args == ["--selftest"]:
        return selftest()
    cfg = config_mod.load()
    if args == ["--remove-mod"]:  # called by the uninstaller
        game = gamefiles.find_game(cfg.game_dir)
        if game:
            gamefiles.remove_mod(game)
        return
    try:
        if args == ["--copy-progress"]:
            copy_progress(cfg)
        else:
            if already_running():
                raise Problem("Jarvis is already running in another window.")
            print("Jarvis: voice control for Slay the Spire 2. Keep this window open while you play.\n")
            if "--mics" not in args:
                ensure_mod(cfg)
            jarvis_main.main()
            if "--mics" not in args:
                return
    except Problem as e:
        print(f"\n{e}")
    except Exception as e:
        jarvis_main.log.exception("crashed")
        if type(e).__name__ == "PortAudioError":
            print("\nJarvis couldn't open your microphone. Check that one is plugged in and chosen in Windows Settings >"
                  "\nSystem > Sound > Input, and that Settings > Privacy & security > Microphone allows desktop apps.")
        print(f"\nJarvis stopped because of an error: {e}\nDetails are in {jarvis_main.LOG_PATH}")
    if sys.stdin and sys.stdin.isatty():
        try:
            input("\nPress Enter to close this window.")
        except EOFError:
            pass


if __name__ == "__main__":
    run()
