"""Wake word, speech-to-text, and spoken/beep feedback."""
from __future__ import annotations

import queue
import sys
import threading
import winsound
from pathlib import Path

import numpy as np


class WakeWord:
    """Wake word detector (openWakeWord "hey_jarvis" model; plain "Jarvis" also triggers it). Runs locally.

    Note: "hey_jarvis" is the only Jarvis model openWakeWord ships; any other name is treated as a file path.
    """

    def __init__(self, threshold: float):
        import openwakeword
        from openwakeword.model import Model
        if not getattr(sys, "frozen", False):  # the downloadable app ships with the models
            try:
                openwakeword.utils.download_models(["hey_jarvis"])
            except Exception:
                pass  # already downloaded / offline
        self.model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")
        self.threshold = threshold
        self._cooldown = 0  # frames (80 ms each) to ignore after a detection

    def detect(self, frame: np.ndarray) -> bool:
        scores = self.model.predict(frame)
        if self._cooldown > 0:
            self._cooldown -= 1
            return False
        if max(scores.values(), default=0.0) >= self.threshold:
            self._cooldown = 18
            self.model.reset()
            return True
        return False


class Transcriber:
    def __init__(self, model_name: str, device: str):
        from faster_whisper import WhisperModel
        compute = "float16" if device == "cuda" else "int8"
        bundled = Path(getattr(sys, "_MEIPASS", "")) / "whisper" / model_name
        if getattr(sys, "frozen", False) and bundled.is_dir():
            model_name = str(bundled)
        self.model = WhisperModel(model_name, device=device, compute_type=compute)

    def transcribe(self, audio: np.ndarray, hints: str = "") -> str:
        samples = audio.astype(np.float32) / 32768.0
        peak = float(np.abs(samples).max()) if samples.size else 0.0
        if peak > 1e-4:
            samples = samples * (0.9 / peak)
        segments, _ = self.model.transcribe(samples, language="en", beam_size=5, initial_prompt=hints or None,
                                            condition_on_previous_text=False, vad_filter=False,
                                            without_timestamps=True)
        return " ".join(s.text.strip() for s in segments).strip()


class Feedback:
    """Beeps and Windows text-to-speech on a background thread. Mutes the mic while talking."""

    def __init__(self, mic, rate: int = 2, beeps: bool = True):
        self.mic = mic
        self.rate = rate
        self.beeps = beeps
        self.last_spoken = ""
        self._q: queue.Queue = queue.Queue()
        self._pending = 0  # sounds queued or playing; the mic stays muted while > 0
        self._lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def say(self, text: str):
        if text:
            self.last_spoken = text
            self._enqueue("say", text)

    def beep(self, kind: str):
        if self.beeps:
            self._enqueue("beep", kind)

    def _enqueue(self, kind, arg):
        with self._lock:
            self._pending += 1
        self.mic.mute_for(30)  # mute right away, so nothing is heard between now and playback
        self._q.put((kind, arg))

    def wait(self):
        """Block until everything queued has been played."""
        done = threading.Event()
        self._q.put(("sync", done))
        done.wait(30)

    def _run(self):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        voice = win32com.client.Dispatch("SAPI.SpVoice")
        voice.Rate = self.rate
        tones = {"wake": [(880, 90)], "ok": [(1320, 60)], "error": [(300, 220)],
                 "ask": [(880, 70), (1100, 70)], "sleep": [(660, 80), (440, 120)]}
        while True:
            kind, arg = self._q.get()
            if kind == "sync":
                arg.set()
                continue
            try:
                if kind == "say":
                    voice.Speak(arg)
                else:
                    for f, ms in tones.get(arg, [(1000, 60)]):
                        winsound.Beep(f, ms)
            except Exception:
                pass
            finally:
                with self._lock:
                    self._pending -= 1
                    if self._pending == 0:
                        self.mic.unmute_after(0.3)
