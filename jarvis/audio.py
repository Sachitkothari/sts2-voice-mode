"""Microphone capture and a simple speech segmenter (finds where an utterance starts and stops)."""
from __future__ import annotations

import collections
import queue
import time

import numpy as np
import sounddevice as sd

RATE = 16000
FRAME = 1280  # 80 ms, the frame size openWakeWord expects


class Mic:
    def __init__(self, device=None, gain: float = 1.0):
        self.gain = gain
        self._q: queue.Queue[np.ndarray] = queue.Queue(maxsize=500)
        self._muted_until = 0.0
        self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                      device=device, callback=self._callback)

    def _callback(self, indata, frames, t, status):
        try:
            self._q.put_nowait(indata[:, 0].copy())
        except queue.Full:
            pass

    def start(self):
        self._stream.start()

    def mute_for(self, seconds: float):
        """Ignore the mic (e.g. while Jarvis is talking, so it doesn't hear itself)."""
        self._muted_until = max(self._muted_until, time.monotonic() + seconds)

    def unmute_after(self, seconds: float = 0.25):
        self._muted_until = time.monotonic() + seconds

    def frames(self):
        silence = np.zeros(FRAME, dtype=np.int16)
        while True:
            frame = self._q.get()
            if time.monotonic() < self._muted_until:
                yield silence
            elif self.gain != 1.0:
                yield np.clip(frame.astype(np.float32) * self.gain, -32768, 32767).astype(np.int16)
            else:
                yield frame

    def drain(self):
        while not self._q.empty():
            self._q.get_nowait()


def rms(frame: np.ndarray) -> float:
    return float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))


class Segmenter:
    """Feed 80 ms frames; returns a whole utterance (int16 array) once the speaker pauses."""

    def __init__(self, min_rms: float, end_silence_sec: float, max_sec: float = 9.0, preroll_sec: float = 0.4):
        self.min_rms = min_rms
        self.end_frames = max(1, int(end_silence_sec * RATE / FRAME))
        self.max_frames = int(max_sec * RATE / FRAME)
        self.pre = collections.deque(maxlen=max(1, int(preroll_sec * RATE / FRAME)))
        self.noise = min_rms / 3
        self.reset()

    def reset(self):
        self.buf: list[np.ndarray] = []
        self.speaking = False
        self.loud_run = 0
        self.quiet_run = 0

    def threshold(self) -> float:
        return max(self.min_rms, self.noise * 3.5)

    def feed(self, frame: np.ndarray) -> np.ndarray | None:
        level = rms(frame)
        loud = level > self.threshold()
        if not self.speaking:
            if not loud:
                self.noise = 0.95 * self.noise + 0.05 * level  # track background noise
            self.loud_run = self.loud_run + 1 if loud else 0
            self.pre.append(frame)
            if self.loud_run >= 2:
                self.speaking = True
                self.buf = list(self.pre)
                self.quiet_run = 0
            return None
        self.buf.append(frame)
        self.quiet_run = 0 if loud else self.quiet_run + 1
        if self.quiet_run >= self.end_frames or len(self.buf) >= self.max_frames:
            audio = np.concatenate(self.buf)
            self.reset()
            self.pre.clear()
            return audio
        return None


def list_devices() -> str:
    return str(sd.query_devices())


def record(seconds: float, device=None) -> np.ndarray:
    audio = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1, dtype="int16", device=device)
    sd.wait()
    return audio[:, 0].copy()


def frame_levels(audio: np.ndarray) -> np.ndarray:
    n = len(audio) // FRAME * FRAME
    frames = audio[:n].astype(np.float32).reshape(-1, FRAME)
    return np.sqrt((frames ** 2).mean(axis=1))


SPEECH_TARGET_RMS = 3000.0  # after gain, normal speech should be around this level


def gain_for(audio: np.ndarray) -> tuple[float, float, float]:
    """From a recording of the player speaking, returns (gain, noise_level, speech_level) in raw units."""
    levels = frame_levels(audio)
    noise = float(np.percentile(levels, 20))
    loud = levels[levels > max(noise * 4, 20)]
    speech = float(np.percentile(loud, 80)) if loud.size >= 3 else 0.0
    if speech <= 0:
        return 0.0, noise, speech
    return float(np.clip(SPEECH_TARGET_RMS / speech, 1.0, 40.0)), noise, speech
