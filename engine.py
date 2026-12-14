"""Motion extraction.

Same mix as:

    split → negate → opacity 50% → delay → overlay

Static pixels cancel to mid-gray. Pixels that moved stay visible.
"""

from __future__ import annotations

import os
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

SWAPS: dict[str, tuple[int, int, int] | None] = {
    "none": None,
    "rb": (2, 1, 0),
    "rg": (0, 2, 1),
    "gb": (1, 0, 2),
    "cycle_fwd": (2, 0, 1),
    "cycle_back": (1, 2, 0),
}


@dataclass(frozen=True)
class IirSettings:
    """Effects mode. Same values and limits as the Android app."""

    enabled: bool = False
    mode: str = "abs"
    memory: float = 0.8
    a_fast: float = 0.35
    gain: float = 5.0
    thr: float = 2.0
    gamma: float = 1.0
    blur: float = 1.5
    dim: float = 0.15
    glow_sigma: float = 14.0
    glow_strength: float = 1.2
    white: bool = True
    refresh_sec: float = 0.0
    scale: float = 0.5
    lock_exposure: bool = False


IIR_MODES: tuple[tuple[str, str, str], ...] = (
    ("gray", "Сиво ±", "Signed gray"),
    ("abs", "Черно", "Black"),
    ("mask", "Маска", "Mask"),
    ("add", "Добавяне", "Add"),
    ("glow", "Сияние", "Glow"),
    ("color", "± цвят", "± color"),
    ("frozen", "Замразен", "Frozen"),
)

IIR_PRESETS: dict[str, dict] = {
    "insects": dict(
        enabled=True, mode="abs", memory=0.2, a_fast=0.5, gain=6.0, thr=3.0, blur=1.5, dim=0.0, scale=0.5
    ),
    "grass": dict(
        enabled=True, mode="add", memory=0.8, a_fast=0.3, gain=4.0, thr=2.0, blur=1.5, dim=0.85, white=False
    ),
    "vapor": dict(
        enabled=True, mode="color", memory=4.0, a_fast=0.25, gain=6.0, thr=1.5, gamma=0.6, blur=4.0, dim=0.15
    ),
    "moon": dict(
        enabled=True, mode="frozen", memory=5.0, gain=5.0, thr=1.5, blur=2.0, refresh_sec=20.0, dim=0.0
    ),
}


def apply_preset(fx: IirSettings, name: str) -> IirSettings:
    return replace(fx, **IIR_PRESETS[name])


@dataclass(frozen=True)
class Settings:
    delay: int = 1
    off_r: int = 0
    off_g: int = 0
    off_b: int = 0
    blur: int = 0
    glow: bool = False
    swap: str = "none"
    span: int = 30
    fx: IirSettings = field(default_factory=IirSettings)


def channel_delays(
    delay: int,
    offset_b: int,
    offset_g: int,
    offset_r: int,
    limit: int,
) -> tuple[int, int, int]:
    """Delays for B, G and R, in frames, clamped to 0..limit."""
    limit = max(0, int(limit))
    base = int(delay)

    def one(offset: int) -> int:
        return max(0, min(limit, base + int(offset)))

    return one(offset_b), one(offset_g), one(offset_r)


def normalize(frame: np.ndarray) -> np.ndarray:
    if frame.ndim == 2:
        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    elif frame.shape[2] == 4:
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
    height, width = frame.shape[:2]
    even_h = height - (height % 2)
    even_w = width - (width % 2)
    if even_h != height or even_w != width:
        frame = frame[:even_h, :even_w]
    if not frame.flags["C_CONTIGUOUS"]:
        frame = np.ascontiguousarray(frame)
    return frame


def mix(current: np.ndarray, delayed: np.ndarray) -> np.ndarray:
    """50% overlay of the negated delayed frame on the current frame."""
    mixed = current.astype(np.uint16)
    mixed = mixed + np.uint16(255) - delayed.astype(np.uint16)
    return (mixed >> 1).astype(np.uint8)


def _blur(image: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.05:
        return image
    return cv2.GaussianBlur(image, (0, 0), sigmaX=sigma, sigmaY=sigma)


def _frame_at(history: Sequence[np.ndarray], delay: int) -> np.ndarray:
    if delay <= 0:
        return history[-1]
    if delay >= len(history):
        return history[0]
    return history[-1 - delay]


def apply_glow(frame: np.ndarray) -> np.ndarray:
    """Bloom around pixels that are not the canceled gray.

    The halo is smooth, so it is worked out on a smaller copy and scaled
    back up. This keeps the look and is several times faster.
    """
    height, width = frame.shape[:2]
    sigma = max(3.0, width / 110.0)
    step = max(1, int(sigma / 3.0))
    small_w, small_h = max(1, width // step), max(1, height // step)
    small = cv2.resize(frame, (small_w, small_h), interpolation=cv2.INTER_AREA)
    delta = small.astype(np.float32) - 127.0
    energy = cv2.absdiff(frame, (127, 127, 127, 0))
    energy = cv2.resize(energy, (small_w, small_h), interpolation=cv2.INTER_AREA)
    energy = energy.astype(np.float32).mean(axis=2)
    s = sigma / step
    halo = cv2.GaussianBlur(energy, (0, 0), sigmaX=s, sigmaY=s)
    tint = cv2.GaussianBlur(delta, (0, 0), sigmaX=s * 0.75, sigmaY=s * 0.75)
    gain = np.clip(halo / 12.0, 0.0, 3.0)
    core = np.clip(halo / 36.0, 0.0, 0.85)
    # out = frame + (frame - 127) * core + tint * gain * 1.25
    scale = cv2.merge([core + 1.0] * 3)
    shift = tint * (gain * 1.25)[..., None] - 127.0 * core[..., None]
    scale = cv2.resize(scale, (width, height), interpolation=cv2.INTER_LINEAR)
    shift = cv2.resize(shift, (width, height), interpolation=cv2.INTER_LINEAR)
    out = cv2.multiply(frame, scale, dtype=cv2.CV_32F)
    return cv2.add(out, shift, dtype=cv2.CV_8U)


def swap_channels(frame: np.ndarray, name: str) -> np.ndarray:
    order = SWAPS.get(name)
    if order is None:
        return frame
    return frame[:, :, order]


def extract(
    history: Sequence[np.ndarray],
    delay_b: int,
    delay_g: int,
    delay_r: int,
    blur_sigma: float,
    glow: bool,
    swap: str,
) -> np.ndarray:
    """Extract motion from a history whose last frame is the current one.

    Until enough past frames exist, the oldest one is used, so the original picture never shows.
    """
    if len(history) == 0:
        raise ValueError("empty history")
    current = history[-1]
    if delay_b == delay_g == delay_r:
        delayed = _frame_at(history, delay_b)
        out = mix(_blur(current, blur_sigma), _blur(delayed, blur_sigma))
    else:
        current_ch = cv2.split(current)
        mixed = []
        for index, delay in enumerate((delay_b, delay_g, delay_r)):
            previous = np.ascontiguousarray(_frame_at(history, delay)[:, :, index])
            mixed.append(mix(_blur(current_ch[index], blur_sigma), _blur(previous, blur_sigma)))
        out = cv2.merge(mixed)

    out = swap_channels(out, swap)
    if glow:
        out = apply_glow(out)
    return out


def render_frame(history: Sequence[np.ndarray], settings: Settings) -> np.ndarray:
    span = max(2, int(settings.span))
    limit = span * 2
    base = min(max(0, int(settings.delay)), span)
    delay_b, delay_g, delay_r = channel_delays(
        base, settings.off_b, settings.off_g, settings.off_r, limit
    )
    width = history[-1].shape[1]
    sigma = 0.0 if settings.blur <= 0 else float(settings.blur) * (width / 960.0)
    return extract(history, delay_b, delay_g, delay_r, sigma, settings.glow, settings.swap)


def _soft(image: np.ndarray, sigma: float) -> np.ndarray:
    if sigma < 0.2:
        return image
    return cv2.GaussianBlur(image, (0, 0), sigmaX=sigma, sigmaY=sigma)


class IirMotion:
    """Two leaky integrators per pixel. No frame queue.

    fast += a_fast * (frame - fast)
    slow += a_slow * (frame - slow)
    d = fast - slow
    """

    def __init__(self) -> None:
        self.size: tuple[int, int] | None = None
        self.kind = ""
        self.ready = False
        self.frame_index = 0
        self.fast: np.ndarray | None = None
        self.slow: np.ndarray | None = None
        self.ref: np.ndarray | None = None
        self.freeze_now = False

    def reset(self) -> None:
        self.ready = False
        self.frame_index = 0

    def render(self, frame: np.ndarray, fx: IirSettings, fps: float) -> np.ndarray:
        height, width = frame.shape[:2]
        if width < 2 or height < 2:
            return frame
        scale = min(1.0, max(0.25, float(fx.scale)))
        dw = min(width, max(32, round(width * scale)))
        dh = min(height, max(32, round(height * scale)))
        dw -= dw % 2
        dh -= dh % 2
        kind = "frozen" if fx.mode == "frozen" else "iir"
        if (dw, dh) != self.size or kind != self.kind:
            self.size = (dw, dh)
            self.kind = kind
            self.ready = False
        if (dw, dh) == (width, height):
            small = frame
        else:
            small = cv2.resize(frame, (dw, dh), interpolation=cv2.INTER_AREA)
        f = small.astype(np.float32)
        rate = min(120.0, max(1.0, float(fps)))
        if kind == "frozen":
            diff = self._frozen(f, fx, rate)
        else:
            a_fast = min(1.0, max(0.01, float(fx.a_fast)))
            memory = min(10.0, max(0.1, float(fx.memory)))
            a_slow = min(1.0, max(0.0001, 1.0 / (rate * memory)))
            if not self.ready or self.fast is None or self.slow is None:
                self.fast = f.copy()
                self.slow = f.copy()
                self.ready = True
            self.fast += a_fast * (f - self.fast)
            self.slow += a_slow * (f - self.slow)
            diff = _soft(self.fast - self.slow, float(fx.blur))
        out = np.clip(shade(f, diff, fx), 0, 255).astype(np.uint8)
        if (dw, dh) != (width, height):
            out = cv2.resize(out, (width, height), interpolation=cv2.INTER_LINEAR)
        return out

    def _frozen(self, f: np.ndarray, fx: IirSettings, fps: float) -> np.ndarray:
        period = round(fps * float(fx.refresh_sec))
        due = fx.refresh_sec > 0.05 and period > 0 and self.frame_index % period == 0
        if not self.ready or self.ref is None or self.freeze_now or due:
            self.ref = _soft(f, 2.0)
            self.ready = True
            self.freeze_now = False
        self.frame_index += 1
        return _soft(f, 2.0) - self.ref


def shade(f: np.ndarray, diff: np.ndarray, fx: IirSettings) -> np.ndarray:
    """Turn the per-pixel difference into the picture for the chosen mode."""
    mode = fx.mode
    gain = float(fx.gain)
    thr = float(fx.thr)
    dim = min(1.0, max(0.0, float(fx.dim)))
    gamma = min(2.0, max(0.2, float(fx.gamma)))
    absolute = np.abs(diff)
    if mode == "gray":
        return diff + 128.0
    if mode == "mask":
        mag = absolute.max(axis=2, keepdims=True)
        mask = np.clip((mag - thr) / 25.0, 0.0, 1.0) ** gamma
        return f * (dim + (1.0 - dim) * mask)
    if mode == "glow":
        mag = np.clip((absolute.max(axis=2) - thr) * gain, 0.0, 255.0)
        core = _soft(mag, 2.0)
        halo = _soft(mag, min(40.0, max(1.0, float(fx.glow_sigma))))
        g = np.clip((core * 0.6 + halo * float(fx.glow_strength)) / 255.0, 0.0, 1.0)[..., None]
        base = (f / 255.0) * dim
        return (1.0 - (1.0 - base) * (1.0 - g)) * 255.0
    if mode == "color":
        lum = diff.mean(axis=2)
        amp = np.abs(lum)
        mask = np.clip((amp - thr) / 10.0, 0.0, 1.0) ** gamma
        amount = amp * gain * mask
        out = f * dim
        out[:, :, 2] += np.where(lum >= 0, amount, 0.0)
        out[:, :, 0] += np.where(lum < 0, amount, 0.0)
        return out
    moved = np.maximum(absolute - thr, 0.0)
    if fx.white:
        moved = np.repeat(moved.max(axis=2, keepdims=True), 3, axis=2)
    if mode == "add":
        return f * dim + moved * gain
    return moved * gain


def render(
    history: Sequence[np.ndarray],
    settings: Settings,
    iir: IirMotion | None,
    fps: float,
) -> np.ndarray:
    """Effects mode when it is on, otherwise the delay mix."""
    if settings.fx.enabled and iir is not None:
        return iir.render(history[-1], settings.fx, fps)
    return render_frame(history, settings)


def export_video(
    src: str,
    dst: str,
    settings: Settings,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> int:
    """Write the whole clip with the current settings. Returns frames written."""
    capture = cv2.VideoCapture(src)
    if not capture.isOpened():
        raise RuntimeError("Не мога да отворя клипа за запис.")
    writer = None
    written = 0
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0)
        if fps < 1 or fps > 240:
            fps = 30.0
        # Phone clips report odd rates (119681/500); MPEG-4 needs a small fraction.
        fps = round(fps, 2)
        total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        span = max(2, int(settings.span))
        history: deque[np.ndarray] = deque(maxlen=span * 2 + 3)
        iir = IirMotion() if settings.fx.enabled else None
        while True:
            if cancel is not None and cancel():
                break
            ok, frame = capture.read()
            if not ok:
                break
            history.append(normalize(frame))
            out = render(history, settings, iir, fps)
            if writer is None:
                height, width = out.shape[:2]
                ext = os.path.splitext(dst)[1].lower()
                code = "XVID" if ext == ".avi" else "mp4v"
                writer = cv2.VideoWriter(dst, cv2.VideoWriter_fourcc(*code), fps, (width, height))
                if not writer.isOpened():
                    raise RuntimeError("Не мога да създам изходния файл.")
            # Nothing has moved yet in the first frame, and file viewers use it as a cover.
            # It gets the picture of the second one.
            if written == 0:
                first = out
            elif written == 1:
                writer.write(out)
            if written > 0:
                writer.write(out)
            written += 1
            if progress is not None and (written == 1 or written % 8 == 0 or written == total):
                progress(written, total)
        if written == 1:
            writer.write(first)
        if progress is not None and written:
            progress(written, total or written)
    finally:
        capture.release()
        if writer is not None:
            writer.release()
    return written


def _self_test() -> None:
    still = np.full((8, 8, 3), 40, np.uint8)
    assert np.all(extract([still], 1, 1, 1, 0, False, "none") == 127)
    white = np.full((8, 8, 3), 255, np.uint8)
    assert np.all(extract([white * 0, white], 5, 5, 5, 0, False, "none") == 255)

    canceled = extract([still, still.copy()], 1, 1, 1, 0, False, "none")
    assert np.all(canceled == 127)

    noisy = np.arange(8 * 8 * 3, dtype=np.uint8).reshape(8, 8, 3)
    blurred = extract([noisy, noisy.copy()], 1, 1, 1, 3.0, True, "rb")
    assert np.all(blurred == 127)

    past = np.zeros((20, 20, 3), np.uint8)
    now = np.zeros((20, 20, 3), np.uint8)
    now[:, :] = (0, 0, 255)
    split = extract([past, now], 0, 0, 1, 0, False, "none")
    assert split[0, 0, 0] == 127
    assert split[0, 0, 1] == 127
    assert split[0, 0, 2] == 255

    swapped = swap_channels(now, "rb")
    assert swapped[0, 0, 0] == 255
    assert swapped[0, 0, 2] == 0

    sharp_past = np.zeros((31, 31, 3), np.uint8)
    sharp_now = np.zeros((31, 31, 3), np.uint8)
    sharp_now[15, 15] = 255
    sharp = extract([sharp_past, sharp_now], 1, 1, 1, 0, False, "none")
    soft = extract([sharp_past, sharp_now], 1, 1, 1, 2.5, False, "none")
    assert np.all(sharp[15, 14] == 127)
    assert int(soft[15, 14, 0]) != 127

    plate = np.full((80, 80, 3), 127, np.uint8)
    assert np.array_equal(apply_glow(plate), plate)
    plate[30:50, 30:50] = 255
    glowing = apply_glow(plate)
    assert abs(int(glowing[28, 40, 0]) - 127) > 2

    delays = channel_delays(10, -3, 4, 100, limit=20)
    assert delays == (7, 14, 20)

    history = deque(maxlen=8)
    block_past = np.full((90, 160, 3), 25, np.uint8)
    block_now = block_past.copy()
    cv2.rectangle(block_past, (20, 30), (50, 70), (240, 240, 240), -1)
    cv2.rectangle(block_now, (70, 30), (100, 70), (240, 240, 240), -1)
    history.append(block_past)
    history.append(block_now)
    effect = render_frame(history, Settings(delay=1, span=30))
    assert 120 <= int(effect[10, 10, 0]) <= 134
    assert int(effect[50, 85, 0]) > 200
    assert int(effect[50, 35, 0]) < 40

    glow_effect = render_frame(history, Settings(delay=1, span=30, glow=True, blur=2))
    assert int(glow_effect[50, 85, 0]) > int(effect[50, 85, 0]) - 5

    calm = np.full((64, 96, 3), 90, np.uint8)
    for mode, _bg, _en in IIR_MODES:
        fx = IirSettings(enabled=True, mode=mode, scale=1.0)
        iir = IirMotion()
        for _ in range(5):
            still_out = iir.render(calm, fx, 30.0)
        assert still_out.shape == calm.shape, mode
        if mode == "gray":
            assert np.all(np.abs(still_out.astype(int) - 128) <= 1), mode
        elif mode in ("abs", "frozen"):
            assert int(still_out.max()) == 0, mode
        moving = calm.copy()
        cv2.circle(moving, (48, 32), 10, (250, 250, 250), -1)
        hit = iir.render(moving, fx, 30.0)
        assert int(np.abs(hit.astype(int) - still_out.astype(int))[32, 48].max()) > 10, mode
    for name in IIR_PRESETS:
        fx = apply_preset(IirSettings(), name)
        assert fx.enabled
        IirMotion().render(calm, fx, 30.0)
    print("engine tests: ok")


if __name__ == "__main__":
    _self_test()
