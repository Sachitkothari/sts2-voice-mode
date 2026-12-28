"""Settings, stored in config.json next to the project. Created with defaults on first run."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

# The downloadable app keeps its files in %LOCALAPPDATA%\JarvisSTS2, so updating or reinstalling doesn't lose them.
FROZEN = getattr(sys, "frozen", False)
DATA_DIR = Path(os.environ["LOCALAPPDATA"]) / "JarvisSTS2" if FROZEN else Path(__file__).resolve().parent.parent
CONFIG_PATH = DATA_DIR / "config.json"


@dataclass
class Config:
    # "openwakeword": say "Jarvis" (light on CPU). "whisper": say "Jarvis ..." in one breath
    # (transcribes everything you say, heavier on CPU, but requires a phrase).
    wake_engine: str = "openwakeword"
    wake_threshold: float = 0.5
    # tiny.en / base.en / small.en  (bigger = more accurate, slower). "cuda" if you have an NVIDIA GPU.
    whisper_model: str = "base.en"
    whisper_device: str = "cpu"
    mic_device: str | int | None = None  # None = Windows default microphone
    # Digital mic boost. 0 = not calibrated yet (Jarvis calibrates on start). Re-run with calibrate.bat.
    mic_gain: float = 0.0
    # Speech detection (after mic_gain): raise if background noise triggers it, lower if you're not heard.
    min_speech_rms: float = 400.0
    end_silence_sec: float = 0.7
    listen_window_sec: float = 6.0
    # Feedback
    speak_actions: bool = False     # say "Bash on Jaw Worm" after each action (otherwise just a beep)
    speak_errors: bool = True
    voice_rate: int = 2             # Windows voice speed, -10..10
    beeps: bool = True
    # Gameplay
    combat_mode_default: bool = False   # combat mode = no wake word needed during combat
    always_listen_default: bool = False  # always listen = no wake word needed on any screen
    auto_end_turn: bool = True           # end the turn when energy hits 0 and no 0-cost card is playable
    handsfree_max_words: int = 12        # without the wake word, longer sentences are treated as chatter
    handsfree_min_confidence: float = 0.8
    ally_nicknames: dict[str, str] = field(default_factory=dict)  # {"alex": "AlexSteamName"}
    api_url: str = "http://localhost:57541"
    game_dir: str = ""                   # only needed if the app can't find the game through Steam


def load() -> Config:
    if not CONFIG_PATH.exists():
        cfg = Config()
        save(cfg)
        return cfg
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    known = {k: v for k, v in data.items() if k in Config.__dataclass_fields__}
    cfg = Config(**known)
    if set(known) != set(Config.__dataclass_fields__):
        save(cfg)  # add any new settings with their defaults
    return cfg


def save(cfg: Config) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")
