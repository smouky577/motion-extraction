"""The sound of an opened clip while it plays in the window.

PyAV turns the sound into a WAV in the temp folder and Windows plays it (winmm / MCI).
"""

from __future__ import annotations

import ctypes
import os
import tempfile
import threading
import wave

RATE = 44100


def remove_quietly(path: str | None) -> None:
    if path:
        try:
            os.remove(path)
        except OSError:
            pass


def extract_wav(media: str, cancel: threading.Event | None = None) -> str | None:
    """The clip's sound as a WAV that starts together with the first frame. None if there is no sound."""
    handle, wav = tempfile.mkstemp(prefix="motion-extraction-", suffix=".wav")
    os.close(handle)
    written = 0
    try:
        import av

        with av.open(media) as source:
            if source.streams.audio:
                stream = source.streams.audio[0]
                origin = 0.0
                if source.streams.video:
                    video = source.streams.video[0]
                    if video.start_time is not None:
                        origin = float(video.start_time * video.time_base)
                resampler = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
                with wave.open(wav, "wb") as out:
                    out.setnchannels(2)
                    out.setsampwidth(2)
                    out.setframerate(RATE)
                    skip = None
                    for frame in source.decode(stream):
                        if cancel is not None and cancel.is_set():
                            written = 0
                            break
                        if skip is None:
                            start = float(frame.pts * frame.time_base) if frame.pts is not None else origin
                            lead = round((start - origin) * RATE)
                            skip = max(0, -lead)
                            if lead > 0:
                                out.writeframes(bytes(lead * 4))
                        for part in resampler.resample(frame):
                            data = part.to_ndarray().tobytes()
                            drop = min(skip, len(data) // 4)
                            skip -= drop
                            out.writeframes(data[drop * 4:])
                            written += len(data) // 4 - drop
    except Exception:
        written = 0
    if written:
        return wav
    remove_quietly(wav)
    return None


def _mci(command: str) -> tuple[int, str]:
    buffer = ctypes.create_unicode_buffer(256)
    error = ctypes.windll.winmm.mciSendStringW(command, buffer, 256, 0)
    return int(error), buffer.value


class ClipSound:
    """All methods belong to one thread (the worker), because MCI does. Only the WAV is made in the background."""

    ALIAS = "motionextraction"

    def __init__(self) -> None:
        self.ready = False
        self.length = 0.0
        self.wav: str | None = None
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._result: list[str | None] = []

    def load(self, media: str) -> None:
        self.close()
        cancel = threading.Event()
        result: list[str | None] = []

        def work() -> None:
            wav = extract_wav(media, cancel)
            if cancel.is_set():
                remove_quietly(wav)
            else:
                result.append(wav)

        self._cancel, self._result = cancel, result
        self._thread = threading.Thread(target=work, name="clip-sound", daemon=True)
        self._thread.start()

    def became_ready(self) -> bool:
        """True once, when the sound of the clip can be played."""
        if self.ready or not self._result:
            return False
        wav = self._result.pop()
        if wav is None:
            return False
        error, _ = _mci(f'open "{wav}" type waveaudio alias {self.ALIAS}')
        if error:
            remove_quietly(wav)
            return False
        _mci(f"set {self.ALIAS} time format milliseconds")
        error, value = _mci(f"status {self.ALIAS} length")
        self.length = int(value) / 1000.0 if not error and value.isdigit() else 0.0
        self.wav = wav
        self.ready = True
        return True

    def play(self, seconds: float) -> None:
        if not self.ready:
            return
        if self.length and seconds >= self.length:
            self.stop()
            return
        _mci(f"play {self.ALIAS} from {max(0, int(seconds * 1000))}")

    def stop(self) -> None:
        if self.ready:
            _mci(f"stop {self.ALIAS}")

    def position(self) -> float | None:
        """Where the sound is in seconds, or None when it is not playing."""
        if not self.ready:
            return None
        error, mode = _mci(f"status {self.ALIAS} mode")
        if error or mode != "playing":
            return None
        error, value = _mci(f"status {self.ALIAS} position")
        return int(value) / 1000.0 if not error and value.isdigit() else None

    def close(self) -> None:
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        while self._result:
            remove_quietly(self._result.pop())
        if self.ready:
            _mci(f"close {self.ALIAS}")
        self.ready = False
        remove_quietly(self.wav)
        self.wav = None


class PlayClock:
    """Which moment of the clip must be on screen. Runs alone, or follows the sound when there is one."""

    def __init__(self) -> None:
        self.base = 0.0
        self.since = 0.0
        self.heard: float | None = None
        self.heard_at = 0.0

    def start(self, clip: float, now: float) -> None:
        self.base, self.since = clip, now
        self.heard, self.heard_at = None, now

    def time(self, now: float) -> float:
        return self.base + now - self.since

    def follow(self, sound: float, now: float) -> None:
        if sound != self.heard:
            self.heard, self.heard_at = sound, now
        elif now - self.heard_at > 1.0:
            return  # The sound is stuck: do not freeze the picture with it.
        error = sound - self.time(now)
        # The position comes in small jumps, so a small difference is corrected slowly.
        self.base += error if abs(error) > 0.08 else error / 20
