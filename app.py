"""Motion Extraction — recorded clips and a live camera.

Uses the OpenCV, NumPy and Pillow already installed for the other apps.
"""

from __future__ import annotations

import ctypes
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
from collections import deque
from tkinter import filedialog, messagebox

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageTk
except Exception as exc:
    ctypes.windll.user32.MessageBoxW(
        0,
        f"Липсва библиотека:\n{exc}",
        "Motion Extraction",
        0x10,
    )
    raise SystemExit(1) from exc

from clip_sound import ClipSound, PlayClock, extract_wav
from engine import (
    IIR_MODES,
    IirMotion,
    IirSettings,
    Settings,
    apply_preset,
    export_video,
    normalize,
    render,
    render_frame,
)

BG = "#10120f"
PANEL = "#191c18"
RAISED = "#242824"
LINE = "#31362f"
ABOUT_EN = "Donate to Dr. Baysinger. He promises to spend it on hookers and beer."
ABOUT_BG = "Дарете на Dr. Baysinger. Той обещава да ги изхарчи за курви и бело."
REVOLUT = "revolut.me/georgi09qc"
BTC = (
    "bc1qr84akpfry7sjs6759wwq722fyert9apcarpst6",
    "bc1p6hp5q20u9t9upsjt7425wgqdrs0cr8wnnlf9atu24z92pzsnq85q62uc8e",
)
TEXT = "#f3f1e8"
MUTED = "#9aa194"
ACCENT = "#d6f25c"
DARK = "#16180f"
WARM = "#ffb03a"
RED = "#ff4d3a"
TROUGH = "#2c312b"
RED_TROUGH = "#3a2422"
GREEN_TROUGH = "#243328"
BLUE_TROUGH = "#222a36"

SWAP_EN = {
    "none": "Original",
    "rb": "Red ↔ blue",
    "rg": "Red ↔ green",
    "gb": "Green ↔ blue",
    "cycle_fwd": "Cycle forward",
    "cycle_back": "Cycle back",
}
SWAP_CHOICES = (
    ("Оригинал", "none"),
    ("Червено ↔ синьо", "rb"),
    ("Червено ↔ зелено", "rg"),
    ("Зелено ↔ синьо", "gb"),
    ("Цикъл напред", "cycle_fwd"),
    ("Цикъл назад", "cycle_back"),
)
OPEN_TYPES = (
    ("Видео", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
    ("Всички файлове", "*.*"),
)
SAVE_TYPES = (("MP4", "*.mp4"), ("AVI", "*.avi"))
BLUR_MAX = 24
SIDE = "#141712"
SIDE_W = 380
FX_SLIDERS = (
    ("memory", "Памет", "Memory", 0.1, 10.0, 0.1),
    ("a_fast", "Изглаждане", "Smoothing", 0.1, 0.6, 0.01),
    ("gain", "Усилване", "Gain", 1.0, 12.0, 0.1),
    ("thr", "Праг", "Threshold", 0.0, 10.0, 0.1),
    ("gamma", "Гама", "Gamma", 0.4, 1.0, 0.01),
    ("blur", "Блур", "Blur", 0.0, 8.0, 0.1),
    ("dim", "Оригинал", "Original", 0.0, 1.0, 0.01),
    ("glow_sigma", "Ореол", "Halo", 4.0, 30.0, 1.0),
    ("glow_strength", "Сила на ореола", "Halo strength", 0.0, 2.0, 0.01),
    ("refresh_sec", "Обновяване", "Refresh", 0.0, 60.0, 1.0),
    ("scale", "Мащаб", "Scale", 0.25, 1.0, 0.05),
)
FX_PRESETS = (
    ("insects", "Капки", "Drops"),
    ("grass", "Трева", "Grass"),
    ("vapor", "Пара", "Vapor"),
    ("moon", "Луна", "Moon"),
)


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def media_dir() -> str:
    videos = os.path.join(os.path.expanduser("~"), "Videos")
    if os.path.isdir(videos):
        return videos
    return os.path.expanduser("~")


def downscale(frame: np.ndarray, max_w: int, max_h: int) -> np.ndarray:
    height, width = frame.shape[:2]
    scale = min(max_w / width, max_h / height, 1.0)
    if scale >= 0.999:
        return frame
    new_w = max(2, int(width * scale) // 2 * 2)
    new_h = max(2, int(height * scale) // 2 * 2)
    return cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)


def fit_display(image: np.ndarray, box_w: int, box_h: int) -> np.ndarray:
    height, width = image.shape[:2]
    if box_w < 2 or box_h < 2 or width < 1 or height < 1:
        return image
    scale = min(box_w / width, box_h / height)
    new_w = max(1, int(width * scale))
    new_h = max(1, int(height * scale))
    if new_w == width and new_h == height:
        return image
    interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
    return cv2.resize(image, (new_w, new_h), interpolation=interp)


def format_clock(seconds: float) -> str:
    whole = max(0, int(seconds))
    return f"{whole // 60:02d}:{whole % 60:02d}"


def describe(snap: dict) -> str:
    mode = snap["mode"]
    fps = float(snap["fps"] or 0)
    width, height = int(snap["src_w"]), int(snap["src_h"])
    size = f"{width}×{height}" if width and height else ""
    if mode == "file":
        bits = [snap["name"], size]
        if fps > 1:
            bits.append(f"{fps:.2f} кадъра/сек")
        count = int(snap["count"])
        if count > 0:
            bits.append(f"{int(snap['frame']) + 1}/{count}")
        return "    ".join(bit for bit in bits if bit)
    if mode == "live":
        bits = ["Камера", size]
        if fps > 1:
            bits.append(f"{fps:.0f} кадъра/сек")
        return "    ".join(bit for bit in bits if bit)
    if mode == "demo":
        return "Демо    неподвижното изчезва, движението остава"
    return "Отвори клип, пусни камерата или демото"


def remove_quietly(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _packets(container, stream, limit: float | None):
    """Packets of one stream with their time in seconds; stops after [limit] seconds."""
    for packet in container.demux(stream):
        if packet.dts is None:
            continue
        when = float((packet.pts if packet.pts is not None else packet.dts) * stream.time_base)
        if limit is not None and when > limit:
            break
        yield when, packet


def _encoded_audio(container, stream, encoder, limit: float):
    """Decodes the source sound and encodes it again (when it cannot be copied)."""
    import av

    resampler = av.AudioResampler(
        format=encoder.codec_context.codec.audio_formats[0].name,
        layout=encoder.codec_context.layout.name,
        rate=encoder.codec_context.sample_rate,
    )
    for frame in container.decode(stream):
        if frame.time is not None and frame.time > limit:
            break
        for part in resampler.resample(frame):
            part.pts = None
            for packet in encoder.encode(part):
                yield float(packet.pts * packet.time_base) if packet.pts is not None else 0.0, packet
    for part in resampler.resample(None):
        part.pts = None
        for packet in encoder.encode(part):
            yield 0.0, packet
    for packet in encoder.encode(None):
        yield float(packet.pts * packet.time_base) if packet.pts is not None else limit, packet


def _mux(video: str, source: str, dst: str, copy_audio: bool) -> None:
    import heapq

    import av

    with av.open(video) as vin, av.open(source) as ain:
        v_in = vin.streams.video[0]
        a_in = ain.streams.audio[0]
        limit = float(vin.duration / av.time_base) if vin.duration else None
        if limit is None and v_in.duration:
            limit = float(v_in.duration * v_in.time_base)
        with av.open(dst, "w") as out:
            v_out = out.add_stream_from_template(v_in)
            if copy_audio:
                a_out = out.add_stream_from_template(a_in)
                audio = _packets(ain, a_in, limit)
            else:
                avi = os.path.splitext(dst)[1].lower() == ".avi"
                a_out = out.add_stream("libmp3lame" if avi else "aac", rate=a_in.rate or 44100)
                a_out.layout = "stereo" if (a_in.channels or 2) > 1 else "mono"
                a_out.bit_rate = 192000
                audio = _encoded_audio(ain, a_in, a_out, limit if limit is not None else 1e9)
            streams = (
                ((when, 0, packet) for when, packet in _packets(vin, v_in, None)),
                ((when, 1, packet) for when, packet in audio),
            )
            for _when, kind, packet in heapq.merge(*streams, key=lambda item: (item[0], item[1])):
                packet.stream = v_out if kind == 0 else a_out
                out.mux(packet)


def add_audio(video: str, source: str, dst: str) -> bool:
    """Writes dst = picture from video + sound from source. False if there is no sound or it fails."""
    try:
        import av

        with av.open(source) as probe:
            if not probe.streams.audio:
                return False
            codec = probe.streams.audio[0].codec_context.name
    except Exception:
        return False
    attempts = (True, False)
    if os.path.splitext(dst)[1].lower() == ".avi" and codec not in ("mp3", "pcm_s16le"):
        attempts = (False,)  # AVI players expect MP3 sound
    for copy_audio in attempts:
        try:
            _mux(video, source, dst, copy_audio)
        except Exception:
            remove_quietly(dst)
            continue
        if os.path.isfile(dst) and os.path.getsize(dst) > 0:
            return True
    return False


def show_about(root: tk.Tk) -> None:
    window = tk.Toplevel(root)
    window.title("About")
    window.configure(bg=BG)
    window.resizable(False, False)
    window.transient(root)
    frame = tk.Frame(window, bg=BG, padx=18, pady=16)
    frame.pack(fill="both", expand=True)
    tk.Label(frame, text="About", bg=BG, fg=TEXT, font=("Segoe UI", 16, "bold"), anchor="w").pack(fill="x")
    tk.Label(
        frame, text=ABOUT_EN, bg=BG, fg=TEXT, font=("Segoe UI", 11), wraplength=640, justify="left", anchor="w"
    ).pack(fill="x", pady=(16, 8))
    tk.Label(
        frame, text=ABOUT_BG, bg=BG, fg=TEXT, font=("Segoe UI", 11), wraplength=640, justify="left", anchor="w"
    ).pack(fill="x")
    tk.Frame(frame, bg=LINE, height=1).pack(fill="x", pady=14)
    tk.Label(frame, text="Revolut", bg=BG, fg=TEXT, font=("Segoe UI", 12, "bold"), anchor="w").pack(fill="x")
    note = tk.Label(frame, text="", bg=BG, fg=ACCENT, font=("Segoe UI", 9), anchor="w")

    def copy(value: str) -> None:
        root.clipboard_clear()
        root.clipboard_append(value)
        note.configure(text="Copied")

    def link(value: str) -> None:
        label = tk.Label(
            frame, text=value, bg=BG, fg=ACCENT, font=("Segoe UI", 10), cursor="hand2", anchor="w", justify="left"
        )
        label.pack(fill="x", pady=(6, 0))
        label.bind("<Button-1>", lambda _event: copy(value))

    link(REVOLUT)
    tk.Label(frame, text="BTC address", bg=BG, fg=TEXT, font=("Segoe UI", 12, "bold"), anchor="w").pack(
        fill="x", pady=(16, 0)
    )
    for address in BTC:
        link(address)
    note.pack(fill="x", pady=(14, 0))
    window.update_idletasks()
    width, height = 700, window.winfo_reqheight()
    parent_x = root.winfo_rootx() + max(0, (root.winfo_width() - width) // 2)
    parent_y = root.winfo_rooty() + max(0, (root.winfo_height() - height) // 2)
    window.geometry(f"{width}x{height}+{parent_x}+{parent_y}")
    window.grab_set()
    window.focus_set()


class MotionApp:
    def __init__(self, visible: bool = True) -> None:
        enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Motion Extraction")
        try:
            from make_icon import draw_icon

            self.window_icon = ImageTk.PhotoImage(draw_icon(64))
            self.root.iconphoto(True, self.window_icon)
        except Exception:
            pass
        self.root.configure(bg=BG)
        self.root.minsize(1000, 640)
        try:
            ppi = float(self.root.winfo_fpixels("1i"))
            if ppi > 1:
                self.root.tk.call("tk", "scaling", ppi / 72.0)
        except tk.TclError:
            pass

        self.commands: queue.Queue = queue.Queue()
        self.wake = threading.Event()
        self.cancel_event = threading.Event()
        self.frame_lock = threading.Lock()
        self.state_lock = threading.Lock()
        self.settings_lock = threading.Lock()
        self.settings = Settings()
        self.generation = 0
        self.last_bgr: np.ndarray | None = None
        self.state = {
            "mode": "idle",
            "playing": False,
            "fps": 30.0,
            "frame": 0,
            "count": 0,
            "src_w": 0,
            "src_h": 0,
            "name": "",
            "recording": False,
            "record_s": 0.0,
            "export": None,
            "message": "",
        }

        self.delay_max = 30
        self.display_fps = 30.0
        self.seeking = False
        self.hidden_open = False
        self.chrome_key = None
        self.play_mode_ui = "idle"
        self.seek_count = -1
        self.photo = None
        self.image_id = None
        self.placeholder_id = None
        self.drawn_key = None
        self.ui_alive = True
        self.closed = False
        self._ready = False
        self.read_fails = 0

        self.cap = None
        self.buffer: deque[np.ndarray] = deque()
        self.play_mode = "idle"
        self.playing = False
        self.file_path = ""
        self.file_fps = 30.0
        self.file_count = 0
        self.frame_index = -1
        self.src_w = 0
        self.src_h = 0
        self.next_due: float | None = None
        self.sound = ClipSound()
        self.clock = PlayClock()
        self.held: tuple[np.ndarray, float] | None = None
        self.shown_at = 0.0
        # After open, play or seek the sound and the clock start together with the next frame.
        self.syncing = True
        self.rendered_gen = -1
        self.record_writer = None
        self.record_path = ""
        self.record_started = 0.0
        self.fps_ema: float | None = None
        self.last_frame_t: float | None = None
        self.demo_static: np.ndarray | None = None
        self.demo_i = 0
        self.english = False
        self.iir = IirMotion()
        self.fx_on = False
        self.fx_preset: str | None = None
        self.fx_mode = "abs"
        self.fx_reset = 0
        self.fx_reset_seen = 0
        self.ae_locked = False
        self.qr_big = False
        self.qr_small_id = None
        self.qr_big_id = None
        self.qr_hint_id = None
        self.qr_small_photo = None
        self.qr_big_photo = None
        self.qr_key = None

        self._build()
        self._place_window()
        self.push_settings()
        self.worker = threading.Thread(target=self.worker_loop, name="motion", daemon=True)
        self.worker.start()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.report_callback_exception = self._report_error
        self.root.after(33, self.tick)
        if visible:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()

    def _report_error(self, _exc, val, _tb) -> None:
        messagebox.showerror("Motion Extraction", str(val))

    def _place_window(self) -> None:
        width, height = 1180, 780
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _build(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        header = tk.Frame(self.root, bg=BG)
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 0))
        title_box = tk.Frame(header, bg=BG)
        title_box.pack(side="left", anchor="w")
        self.logo = tk.Label(
            title_box,
            text="MOTION",
            bg=BG,
            fg=ACCENT,
            font=("Segoe UI", 18, "bold"),
        )
        self.logo.pack(side="left")
        self.logo_sub = tk.Label(
            title_box,
            text="  EXTRACTION",
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", 18),
        )
        self.logo_sub.pack(side="left")
        self.rgb_flag = tk.Label(title_box, text="", bg=BG, fg=WARM, font=("Segoe UI", 9, "bold"))
        self.rgb_flag.pack(side="left", padx=(10, 0), pady=(6, 0))
        for widget in (self.logo, self.logo_sub, title_box):
            widget.bind("<Triple-Button-1>", self.toggle_hidden)
            widget.bind("<Button-3>", self.toggle_hidden)

        self.subtitle = tk.Label(
            header,
            text="инверсия    ·    50%    ·    изместване във времето",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 9),
        )
        self.subtitle.pack(side="left", padx=(16, 0), pady=(8, 0))
        mark = tk.Frame(header, bg=BG)
        mark.pack(side="right", anchor="e")
        credit = tk.Label(
            mark,
            text="by Dr. Baysinger",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        credit.pack(side="right")
        credit.bind("<Button-1>", lambda _event: show_about(self.root))
        self.flag = tk.Canvas(
            mark, width=28, height=18, highlightthickness=0, bd=0, cursor="hand2", bg=BG,
        )
        self.flag.pack(side="left", padx=(0, 8))
        self.flag.bind("<Button-1>", self.toggle_language)
        self.draw_flag()

        body = tk.Frame(self.root, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(8, 0))
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        self.side = tk.Frame(
            body, bg=SIDE, width=SIDE_W, height=520, highlightbackground=LINE, highlightthickness=1
        )
        self.side.grid(row=0, column=1, sticky="ns", padx=(12, 0))
        self.side.pack_propagate(False)

        self.preview = tk.Frame(left, bg="#070807")
        self.preview.grid(row=0, column=0, sticky="nsew")
        self.canvas = tk.Canvas(
            self.preview,
            bg="#070807",
            highlightthickness=0,
            bd=0,
            width=560,
            height=300,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<MouseWheel>", self.on_blur_wheel)
        self.canvas.bind("<Button-1>", self.on_canvas_click)
        self.placeholder_id = self.canvas.create_text(
            280,
            150,
            text=self.tr(
                "Отвори клип, камера или демо\nНеподвижното става сиво, движението остава",
                "Open a clip, the camera, or the demo\nStill areas turn gray, motion stays",
            ),
            fill=MUTED,
            font=("Segoe UI", 13),
            justify="center",
        )
        rule = tk.Frame(left, bg=ACCENT, height=2)
        rule.grid(row=1, column=0, sticky="ew", pady=(8, 0))

        self.seek_row = tk.Frame(left, bg=BG)
        self.seek_row.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.seek_var = tk.IntVar(value=0)
        self.seek_scale = self._scale(self.seek_row, self.seek_var, 0, 1, None, TROUGH)
        self.seek_scale.pack(fill="x")
        self.seek_scale.bind("<ButtonPress-1>", self.on_seek_press)
        self.seek_scale.bind("<ButtonRelease-1>", self.on_seek_release)
        self.seek_row.grid_remove()

        transport = tk.Frame(left, bg=BG)
        transport.grid(row=3, column=0, sticky="ew", pady=(10, 0))
        self.open_btn = self._button(transport, "Отвори клип", self.on_open, primary=True)
        self.camera_btn = self._button(transport, "Камера", self.on_camera)
        self.demo_btn = self._button(transport, "Демо", self.on_demo)
        self.play_btn = self._button(transport, "Пусни", self.on_toggle)
        self.export_btn = self._button(transport, "Експорт", self.on_export)
        self.record_btn = self._button(transport, "Запис", self.on_record)
        self.cancel_btn = self._button(transport, "Отказ", self.on_cancel)
        for button in (
            self.open_btn,
            self.camera_btn,
            self.demo_btn,
            self.play_btn,
            self.export_btn,
            self.record_btn,
        ):
            button.pack(side="left", padx=(0, 8))

        self._build_side()

        status = tk.Frame(self.root, bg=BG)
        status.grid(row=2, column=0, sticky="ew", padx=18, pady=(8, 14))
        self.detail = tk.Label(status, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9), anchor="w")
        self.detail.pack(side="left", fill="x", expand=True)
        self.message = tk.Label(status, text="", bg=BG, fg=MUTED, font=("Segoe UI", 9), anchor="e")
        self.message.pack(side="right")

        self.root.bind("<space>", self.on_space)
        self.root.bind("<Escape>", self.on_escape)
        self.root.bind("<Left>", lambda e: self.nudge_delay(-1))
        self.root.bind("<Right>", lambda e: self.nudge_delay(1))
        self.refresh_glow_button()
        self._ready = True
        self.update_labels()

    def _side_head(self, parent: tk.Misc, text: str) -> tuple[tk.Label, tk.Label]:
        row = tk.Frame(parent, bg=SIDE)
        row.pack(fill="x")
        caption = tk.Label(row, text=text, bg=SIDE, fg=MUTED, font=("Segoe UI", 10), anchor="w")
        caption.pack(side="left")
        value = tk.Label(row, text="", bg=SIDE, fg=TEXT, font=("Segoe UI", 9), anchor="e")
        value.pack(side="right")
        return caption, value

    def _menu_button(self, parent: tk.Misc) -> tuple[tk.Menubutton, tk.Menu]:
        button = tk.Menubutton(
            parent,
            text="",
            bg=ACCENT,
            fg=DARK,
            activebackground=ACCENT,
            activeforeground=DARK,
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            font=("Segoe UI", 10),
            cursor="hand2",
            takefocus=0,
        )
        menu = tk.Menu(
            button,
            tearoff=0,
            bg=PANEL,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=DARK,
            font=("Segoe UI", 10),
            borderwidth=0,
        )
        button["menu"] = menu
        return button, menu

    def _build_side(self) -> None:
        side = self.side
        switch = tk.Frame(side, bg=SIDE)
        switch.pack(fill="x", padx=12, pady=(12, 10))
        switch.columnconfigure(0, weight=1, uniform="switch")
        switch.columnconfigure(1, weight=1, uniform="switch")
        self.delay_mode_btn = self._button(switch, "Изместване", lambda: self.set_effects(False))
        self.delay_mode_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.fx_mode_btn = self._button(switch, "Ефекти", lambda: self.set_effects(not self.fx_on))
        self.fx_mode_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self.delay_panel = tk.Frame(side, bg=SIDE)
        self.delay_panel.pack(fill="both", expand=True, padx=12)
        panel = self.delay_panel
        self.delay_caption, self.delay_value = self._side_head(panel, "Изместване")
        self.delay_var = tk.IntVar(value=1)
        self.delay_scale = self._scale(panel, self.delay_var, 1, 30, self.on_setting, TROUGH)
        self.delay_scale.pack(fill="x", pady=(4, 12))
        self.blur_caption, self.blur_value = self._side_head(panel, "Блур за детайл")
        self.blur_var = tk.IntVar(value=0)
        self.blur_scale = self._scale(panel, self.blur_var, 0, BLUR_MAX, self.on_setting, TROUGH)
        self.blur_scale.pack(fill="x", pady=(4, 12))
        self.blur_scale.bind("<MouseWheel>", self.on_blur_wheel)

        actions = tk.Frame(panel, bg=SIDE)
        actions.pack(fill="x", pady=(0, 12))
        self.glow_var = tk.BooleanVar(value=False)
        self.glow_btn = self._button(actions, "Сияние", self.on_glow)
        self.glow_btn.pack(side="left")
        self.colors_caption = tk.Label(
            actions, text=self.tr("Цветове", "Colors"), bg=SIDE, fg=MUTED, font=("Segoe UI", 10)
        )
        self.colors_caption.pack(side="left", padx=(12, 6))
        self.swap_var = tk.StringVar(value="Оригинал")
        self.swap_menu = tk.OptionMenu(actions, self.swap_var, *(label for label, _key in SWAP_CHOICES))
        self.swap_menu.configure(
            bg=RAISED,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=DARK,
            relief="flat",
            highlightthickness=0,
            font=("Segoe UI", 10),
            padx=8,
            pady=4,
        )
        self.swap_menu["menu"].configure(
            bg=PANEL,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=DARK,
            font=("Segoe UI", 10),
            borderwidth=0,
        )
        self.swap_menu.pack(side="left", fill="x", expand=True)
        self.swap_var.trace_add("write", lambda *_: self.on_setting())

        tk.Frame(panel, bg=LINE, height=1).pack(fill="x", pady=(0, 10))
        self.hidden_title = tk.Label(
            panel, text="Канално време", bg=SIDE, fg=TEXT, font=("Segoe UI", 10, "bold"), anchor="w"
        )
        self.hidden_title.pack(fill="x", pady=(0, 4))
        self.off_r = tk.IntVar(value=0)
        self.off_g = tk.IntVar(value=0)
        self.off_b = tk.IntVar(value=0)
        self.scale_r, self.red_value, self.red_name = self._channel_row("Червено", self.off_r, RED, RED_TROUGH)
        self.scale_g, self.green_value, self.green_name = self._channel_row(
            "Зелено", self.off_g, "#8dce78", GREEN_TROUGH
        )
        self.scale_b, self.blue_value, self.blue_name = self._channel_row(
            "Синьо", self.off_b, "#7eb0e8", BLUE_TROUGH
        )
        self.reset_btn = self._button(panel, "Нулирай", self.on_reset_offsets)
        self.reset_btn.pack(anchor="w", pady=(8, 0))

        self.fx_panel = tk.Frame(side, bg=SIDE)
        fx = self.fx_panel
        presets = tk.Frame(fx, bg=SIDE)
        presets.pack(fill="x", pady=(0, 6))
        self.preset_btns = []
        for index, (key, _bg, _en) in enumerate(FX_PRESETS):
            presets.columnconfigure(index, weight=1, uniform="preset")
            button = self._button(presets, "", lambda name=key: self.on_preset(name))
            button.configure(padx=4)
            button.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 3, 0))
            self.preset_btns.append(button)
        mode_row = tk.Frame(fx, bg=SIDE)
        mode_row.pack(fill="x", pady=(0, 6))
        mode_row.columnconfigure(0, weight=1, uniform="mode")
        mode_row.columnconfigure(1, weight=1, uniform="mode")
        self.fx_menu_btn, self.fx_menu = self._menu_button(mode_row)
        self.fx_menu_btn.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.fx_white = tk.BooleanVar(value=True)
        self.fx_white_btn = self._button(mode_row, "", self.on_fx_white)
        self.fx_white_btn.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        lock_row = tk.Frame(fx, bg=SIDE)
        lock_row.pack(fill="x", pady=(0, 10))
        lock_row.columnconfigure(0, weight=1, uniform="lock")
        lock_row.columnconfigure(1, weight=1, uniform="lock")
        self.fx_lock = tk.BooleanVar(value=False)
        self.fx_lock_btn = self._button(lock_row, "", self.on_fx_lock)
        self.fx_lock_btn.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.fx_freeze_btn = self._button(lock_row, "", self.on_freeze)
        self.fx_freeze_btn.grid(row=0, column=1, sticky="ew", padx=(3, 0))

        grid = tk.Frame(fx, bg=SIDE)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        defaults = IirSettings()
        self.fx_vars: dict[str, tk.DoubleVar] = {}
        self.fx_values: dict[str, tk.Label] = {}
        self.fx_names: dict[str, tk.Label] = {}
        for row, (key, bg_name, _en, low, high, step) in enumerate(FX_SLIDERS):
            name = tk.Label(grid, text=bg_name, bg=SIDE, fg=MUTED, font=("Segoe UI", 9), width=15, anchor="w")
            name.grid(row=row, column=0, sticky="w", pady=2)
            var = tk.DoubleVar(value=float(getattr(defaults, key)))
            scale = self._scale(grid, var, low, high, self.on_setting, TROUGH, resolution=step)
            scale.grid(row=row, column=1, sticky="ew", padx=6, pady=2)
            value = tk.Label(grid, text="", bg=SIDE, fg=TEXT, font=("Segoe UI", 9), width=7, anchor="e")
            value.grid(row=row, column=2, sticky="e", pady=2)
            self.fx_vars[key] = var
            self.fx_values[key] = value
            self.fx_names[key] = name
        self.fx_reset_btn = self._button(fx, "Нулирай", self.on_fx_defaults)
        self.fx_reset_btn.pack(anchor="w", pady=(10, 0))
        self.refresh_fx_controls()

    def fx_value_text(self, key: str, value: float) -> str:
        if key == "memory":
            return f"{value:.1f} {self.tr('сек', 'sec')}"
        if key == "a_fast":
            return f"a {value:.2f}"
        if key == "gain":
            return f"×{value:.1f}"
        if key == "thr":
            return f"{value:.1f}"
        if key == "blur":
            return self.tr("без", "none") if value < 0.2 else f"{value:.1f}"
        if key == "glow_sigma":
            return f"{value:.0f}"
        if key == "refresh_sec":
            return self.tr("никога", "never") if value < 0.5 else f"{value:.0f} {self.tr('сек', 'sec')}"
        return f"{value:.2f}"

    def fx_from_vars(self) -> IirSettings:
        values = {key: float(var.get()) for key, var in self.fx_vars.items()}
        return IirSettings(
            enabled=self.fx_on,
            mode=self.fx_mode,
            white=bool(self.fx_white.get()),
            lock_exposure=bool(self.fx_lock.get()),
            **values,
        )

    def load_fx(self, fx: IirSettings) -> None:
        self.fx_mode = fx.mode
        self.fx_white.set(fx.white)
        self.fx_lock.set(fx.lock_exposure)
        for key, var in self.fx_vars.items():
            var.set(float(getattr(fx, key)))

    def set_effects(self, on: bool) -> None:
        if on == self.fx_on:
            return
        self.fx_on = on
        if on:
            self.delay_panel.pack_forget()
            self.fx_panel.pack(fill="both", expand=True, padx=12)
            self.fx_reset += 1
        else:
            self.fx_panel.pack_forget()
            self.delay_panel.pack(fill="both", expand=True, padx=12)
        self.refresh_fx_controls()
        self.push_settings()

    def on_preset(self, name: str) -> None:
        self.load_fx(apply_preset(self.fx_from_vars(), name))
        self.fx_preset = name
        self.fx_reset += 1
        if not self.fx_on:
            self.set_effects(True)
            return
        self.refresh_fx_controls()
        self.push_settings()

    def on_fx_mode(self, key: str) -> None:
        self.fx_mode = key
        self.refresh_fx_controls()
        self.push_settings()

    def on_fx_white(self) -> None:
        self.fx_white.set(not self.fx_white.get())
        self.refresh_fx_controls()
        self.push_settings()

    def on_fx_lock(self) -> None:
        self.fx_lock.set(not self.fx_lock.get())
        self.refresh_fx_controls()
        self.push_settings()

    def on_fx_defaults(self) -> None:
        self.load_fx(IirSettings(enabled=True))
        self.fx_preset = None
        self.fx_reset += 1
        self.refresh_fx_controls()
        self.push_settings()

    def on_freeze(self) -> None:
        self.iir.freeze_now = True
        self.wake.set()

    def refresh_fx_controls(self) -> None:
        if self.fx_on:
            self._paint(self.delay_mode_btn, RAISED, TEXT, self.tr("Изместване", "Delay"), True)
            self._paint(self.fx_mode_btn, ACCENT, DARK, self.tr("Ефекти", "Effects"), True)
        else:
            self._paint(self.delay_mode_btn, ACCENT, DARK, self.tr("Изместване", "Delay"), True)
            self._paint(self.fx_mode_btn, RAISED, TEXT, self.tr("Ефекти", "Effects"), True)
        for button, (key, bg_name, en_name) in zip(self.preset_btns, FX_PRESETS):
            fg = ACCENT if key == self.fx_preset else TEXT
            self._paint(button, RAISED, fg, self.tr(bg_name, en_name), True)
        self.fx_menu.delete(0, "end")
        for key, bg_name, en_name in IIR_MODES:
            self.fx_menu.add_command(
                label=self.tr(bg_name, en_name), command=lambda value=key: self.on_fx_mode(value)
            )
        label = next((self.tr(b, e) for k, b, e in IIR_MODES if k == self.fx_mode), self.fx_mode)
        self.fx_menu_btn.configure(text=f"{label}  ▾")
        if self.fx_white.get():
            self._paint(self.fx_white_btn, WARM, DARK, self.tr("Бяло", "White"), True)
        else:
            self._paint(self.fx_white_btn, RAISED, TEXT, self.tr("По канали", "Per channel"), True)
        if self.fx_lock.get():
            self._paint(self.fx_lock_btn, WARM, DARK, self.tr("AE заключен", "AE locked"), True)
        else:
            self._paint(self.fx_lock_btn, RAISED, TEXT, self.tr("Заключи AE", "Lock AE"), True)
        self._paint(
            self.fx_freeze_btn, RAISED, TEXT, self.tr("Замрази сега", "Freeze now"), self.fx_mode == "frozen"
        )
        self._paint(self.fx_reset_btn, RAISED, TEXT, self.tr("Нулирай", "Reset"), True)
        for key, bg_name, en_name, *_rest in FX_SLIDERS:
            self.fx_names[key].configure(text=self.tr(bg_name, en_name))
        self.refresh_fx_values()

    def refresh_fx_values(self) -> None:
        for key, var in self.fx_vars.items():
            self.fx_values[key].configure(text=self.fx_value_text(key, float(var.get())))

    def render_current(self, settings: Settings) -> np.ndarray:
        if settings.fx.enabled and self.fx_reset_seen != self.fx_reset:
            self.fx_reset_seen = self.fx_reset
            self.iir.reset()
        return render(self.buffer, settings, self.iir, self.current_fps())

    def _caption(self, parent: tk.Misc, text: str) -> tk.Label:
        return tk.Label(
            parent,
            text=text,
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 10),
            width=16,
            anchor="w",
        )

    def _button(self, parent: tk.Misc, text: str, command, primary: bool = False) -> tk.Button:
        bg = ACCENT if primary else RAISED
        fg = DARK if primary else TEXT
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=fg,
            disabledforeground="#6e726c",
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            font=("Segoe UI", 10),
            cursor="hand2",
            takefocus=0,
        )
        return button

    def _scale(self, parent, variable, start, end, command, trough, resolution=1) -> tk.Scale:
        return tk.Scale(
            parent,
            from_=start,
            to=end,
            orient="horizontal",
            showvalue=False,
            variable=variable,
            resolution=resolution,
            command=command if command is not None else None,
            bg=parent["bg"],
            fg=TEXT,
            troughcolor=trough,
            activebackground=ACCENT,
            highlightthickness=0,
            bd=0,
            sliderrelief="flat",
            sliderlength=16,
            width=12,
            cursor="hand2",
            takefocus=0,
        )

    def _channel_row(self, name: str, variable: tk.IntVar, color: str, trough: str):
        row = tk.Frame(self.delay_panel, bg=SIDE)
        row.pack(fill="x", pady=2)
        name_label = tk.Label(row, text=name, bg=SIDE, fg=color, font=("Segoe UI", 10), width=8, anchor="w")
        name_label.pack(side="left")
        value = tk.Label(row, text="", bg=SIDE, fg=TEXT, font=("Segoe UI", 9), width=10, anchor="e")
        value.pack(side="right")
        scale = self._scale(row, variable, -30, 30, self.on_setting, trough)
        scale.pack(side="left", fill="x", expand=True, padx=6)
        return scale, value, name_label

    def snapshot(self) -> dict:
        with self.state_lock:
            return dict(self.state)

    def publish_state(self, **kwargs) -> None:
        with self.state_lock:
            self.state.update(kwargs)

    def read_settings(self) -> tuple[Settings, int]:
        with self.settings_lock:
            return self.settings, self.generation

    def push_settings(self) -> None:
        swap = "none"
        label = self.swap_var.get()
        for name, key in SWAP_CHOICES:
            if name == label or SWAP_EN.get(key) == label:
                swap = key
                break
        settings = Settings(
            delay=int(self.delay_var.get()),
            off_r=int(self.off_r.get()),
            off_g=int(self.off_g.get()),
            off_b=int(self.off_b.get()),
            blur=int(self.blur_var.get()),
            glow=bool(self.glow_var.get()),
            swap=swap,
            span=int(self.delay_max),
            fx=self.fx_from_vars(),
        )
        with self.settings_lock:
            self.settings = settings
            self.generation += 1
        self.wake.set()
        self.update_labels()

    def on_setting(self, _value=None) -> None:
        if self.closed or not self._ready:
            return
        self.push_settings()

    def update_labels(self) -> None:
        fps = self.display_fps if self.display_fps > 1 else 30.0
        delay = int(self.delay_var.get())
        seconds = delay / fps
        word = self.tr("кадър", "frame") if delay == 1 else self.tr("кадъра", "frames")
        self.delay_value.configure(text=f"{delay} {word}   ·   {seconds:.2f} {self.tr('сек', 'sec')}")
        blur = int(self.blur_var.get())
        if blur <= 0:
            self.blur_value.configure(text=self.tr("дребен детайл", "fine detail"))
        else:
            self.blur_value.configure(text=self.tr(f"блур {blur}   ·   по-едър", f"blur {blur}   ·   coarser"))
        span = self.delay_max
        for offset, label in (
            (self.off_r, self.red_value),
            (self.off_g, self.green_value),
            (self.off_b, self.blue_value),
        ):
            extra = int(offset.get())
            total = max(0, min(span * 2, delay + extra))
            label.configure(text=f"{extra:+d}  →  {total} {self.tr('к', 'f')}")
        active = any(int(var.get()) != 0 for var in (self.off_r, self.off_g, self.off_b))
        self.rgb_flag.configure(text="RGB" if active else "")
        if hasattr(self, "fx_values"):
            self.refresh_fx_values()

    def refresh_glow_button(self) -> None:
        if self.glow_var.get():
            self.glow_btn.configure(
                text=self.tr("Сияние  ВКЛ", "Glow ON"),
                bg=WARM,
                fg=DARK,
                activebackground=WARM,
                activeforeground=DARK,
            )
        else:
            self.glow_btn.configure(
                text=self.tr("Сияние", "Glow"),
                bg=RAISED,
                fg=TEXT,
                activebackground=RAISED,
                activeforeground=TEXT,
            )

    def send(self, command: tuple) -> None:
        self.commands.put(command)
        self.wake.set()

    def on_open(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Отвори клип",
            initialdir=media_dir(),
            filetypes=OPEN_TYPES,
        )
        if path:
            self.send(("file", path))

    def on_camera(self) -> None:
        if self.play_mode_ui == "live":
            self.send(("stop",))
        else:
            self.send(("camera",))

    def on_demo(self) -> None:
        if self.play_mode_ui == "demo":
            self.send(("stop",))
        else:
            self.send(("demo",))

    def on_toggle(self) -> None:
        self.send(("toggle",))

    def on_export(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Запази движението",
            initialdir=media_dir(),
            defaultextension=".mp4",
            filetypes=SAVE_TYPES,
        )
        if path:
            self.send(("export", path))

    def on_record(self) -> None:
        snap = self.snapshot()
        if snap["recording"]:
            self.send(("record", ""))
            return
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Запис на движението",
            initialdir=media_dir(),
            defaultextension=".mp4",
            filetypes=SAVE_TYPES,
        )
        if path:
            self.send(("record", path))

    def on_cancel(self) -> None:
        self.cancel_event.set()

    def on_glow(self) -> None:
        self.glow_var.set(not self.glow_var.get())
        self.refresh_glow_button()
        self.push_settings()

    def on_reset_offsets(self) -> None:
        self.off_r.set(0)
        self.off_g.set(0)
        self.off_b.set(0)
        self.push_settings()

    def on_blur_wheel(self, event) -> str:
        step = 1 if event.delta > 0 else -1
        value = max(0, min(BLUR_MAX, int(self.blur_var.get()) + step))
        self.blur_var.set(value)
        return "break"

    def nudge_delay(self, step: int):
        focus = self.root.focus_get()
        if focus is self.seek_scale:
            return
        span = max(2, self.delay_max)
        value = max(1, min(span, int(self.delay_var.get()) + step))
        self.delay_var.set(value)
        return "break"

    def on_seek_press(self, _event=None) -> None:
        self.seeking = True

    def on_seek_release(self, _event=None) -> None:
        self.seeking = False
        if self.play_mode_ui == "file":
            self.send(("seek", int(self.seek_var.get())))

    def toggle_hidden(self, _event=None):
        return "break"

    def tr(self, bg: str, en: str) -> str:
        return en if self.english else bg

    def draw_flag(self) -> None:
        canvas = self.flag
        canvas.delete("all")
        width, height = 28, 18
        if not self.english:
            canvas.create_rectangle(0, 0, width, height / 3, fill="#ffffff", width=0)
            canvas.create_rectangle(0, height / 3, width, height * 2 / 3, fill="#00966E", width=0)
            canvas.create_rectangle(0, height * 2 / 3, width, height, fill="#D62612", width=0)
            return
        canvas.create_rectangle(0, 0, width, height, fill="#012169", width=0)
        canvas.create_line(0, 0, width, height, fill="#ffffff", width=5)
        canvas.create_line(width, 0, 0, height, fill="#ffffff", width=5)
        canvas.create_line(0, 2, width, height + 2, fill="#C8102E", width=2)
        canvas.create_line(width, 2, 0, height + 2, fill="#C8102E", width=2)
        canvas.create_rectangle(width / 2 - 3, 0, width / 2 + 3, height, fill="#ffffff", width=0)
        canvas.create_rectangle(0, height / 2 - 2.5, width, height / 2 + 2.5, fill="#ffffff", width=0)
        canvas.create_rectangle(width / 2 - 1.6, 0, width / 2 + 1.6, height, fill="#C8102E", width=0)
        canvas.create_rectangle(0, height / 2 - 1.2, width, height / 2 + 1.2, fill="#C8102E", width=0)

    def refresh_swap_menu(self) -> None:
        current = "none"
        label = self.swap_var.get()
        for name, key in SWAP_CHOICES:
            if label == name or label == SWAP_EN[key]:
                current = key
                break
        menu = self.swap_menu["menu"]
        menu.delete(0, "end")
        for name, key in SWAP_CHOICES:
            shown = self.tr(name, SWAP_EN[key])
            menu.add_command(label=shown, command=lambda value=shown: self.swap_var.set(value))
        shown = next(name for name, key in SWAP_CHOICES if key == current)
        self.swap_var.set(self.tr(shown, SWAP_EN[current]))

    def toggle_language(self, _event=None) -> str:
        self.english = not self.english
        self.draw_flag()
        self.subtitle.configure(
            text=self.tr(
                "инверсия    ·    50%    ·    изместване във времето",
                "invert    ·    50%    ·    shift in time",
            )
        )
        self.canvas.itemconfigure(
            self.placeholder_id,
            text=self.tr(
                "Отвори клип, камера или демо\nНеподвижното става сиво, движението остава",
                "Open a clip, the camera, or the demo\nStill areas turn gray, motion stays",
            ),
        )
        self.delay_caption.configure(text=self.tr("Изместване", "Delay"))
        self.blur_caption.configure(text=self.tr("Блур за детайл", "Detail blur"))
        self.colors_caption.configure(text=self.tr("Цветове", "Colors"))
        self.hidden_title.configure(text=self.tr("Канално време", "Channel time"))
        self.reset_btn.configure(text=self.tr("Нулирай", "Reset"))
        self.cancel_btn.configure(text=self.tr("Отказ", "Cancel"))
        self.red_name.configure(text=self.tr("Червено", "Red"))
        self.green_name.configure(text=self.tr("Зелено", "Green"))
        self.blue_name.configure(text=self.tr("Синьо", "Blue"))
        self.refresh_swap_menu()
        self.chrome_key = None
        self.apply_chrome(self.snapshot())
        self.update_labels()
        self.refresh_glow_button()
        self.refresh_fx_controls()
        return "break"

    def on_escape(self, _event=None):
        if self.qr_big:
            self.qr_big = False
            self.qr_key = None
            self.draw()
        return "break"

    def on_space(self, _event=None):
        self.on_toggle()
        return "break"

    def apply_span(self, fps: float) -> None:
        if fps > 1:
            self.display_fps = fps
        span = max(2, int(round(self.display_fps)))
        if span == self.delay_max or abs(span - self.delay_max) < 2:
            return
        self.delay_max = span
        self.delay_scale.configure(to=span)
        for scale in (self.scale_r, self.scale_g, self.scale_b):
            scale.configure(from_=-span, to=span)
        if int(self.delay_var.get()) > span:
            self.delay_var.set(span)
        for var in (self.off_r, self.off_g, self.off_b):
            value = int(var.get())
            if value > span:
                var.set(span)
            elif value < -span:
                var.set(-span)
        self.push_settings()

    def apply_chrome(self, snap: dict) -> None:
        mode = snap["mode"]
        recording = bool(snap["recording"])
        exporting = snap["export"] is not None
        playing = bool(snap["playing"])
        key = (mode, recording, exporting, playing)
        if key == self.chrome_key:
            return
        self.chrome_key = key
        self.play_mode_ui = mode

        def lit(on: bool) -> tuple[str, str]:
            return (ACCENT, DARK) if on else (RAISED, TEXT)

        self._paint(self.camera_btn, *lit(mode == "live"), self.tr("Камера", "Camera"), not exporting)
        self._paint(self.demo_btn, *lit(mode == "demo"), self.tr("Демо", "Demo"), not exporting)
        self._paint(self.open_btn, *lit(mode == "idle"), self.tr("Отвори клип", "Open clip"), not exporting)
        play_text = self.tr("Пауза", "Pause") if mode == "file" and playing else self.tr("Пусни", "Play")
        self._paint(self.play_btn, *lit(mode == "file"), play_text, mode == "file" and not exporting)
        self._paint(self.export_btn, RAISED, TEXT, self.tr("Експорт", "Export"), mode == "file" and not exporting and not recording)
        if recording:
            self._paint(self.record_btn, RED, TEXT, self.tr("Спри записа", "Stop rec"), True)
        else:
            self._paint(
                self.record_btn,
                RAISED,
                TEXT,
                self.tr("Запис", "Record"),
                mode in ("live", "demo") and not exporting,
            )
        if exporting:
            if not self.cancel_btn.winfo_ismapped():
                self.cancel_btn.pack(side="left", padx=(0, 8))
        elif self.cancel_btn.winfo_ismapped():
            self.cancel_btn.pack_forget()

        if mode == "file" and int(snap["count"]) > 1:
            self.seek_row.grid()
        else:
            self.seek_row.grid_remove()

    def _paint(self, button: tk.Button, bg: str, fg: str, text: str, enabled: bool) -> None:
        button.configure(
            text=text,
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=fg,
            state="normal" if enabled else "disabled",
        )

    def apply_status(self, snap: dict) -> None:
        self.detail.configure(text=describe(snap))
        if snap["recording"]:
            self.message.configure(text=f"● ЗАПИС  {format_clock(snap['record_s'])}", fg=RED)
            return
        if snap["export"] is not None:
            self.message.configure(text=f"Експорт  {int(float(snap['export']) * 100)}%", fg=ACCENT)
            return
        msg = snap["message"]
        color = MUTED
        if msg.startswith(("Грешка", "Не", "Could not")):
            color = RED
        elif msg.startswith(("Готово", "Запис", "Запазено", "Saved")):
            color = ACCENT
        self.message.configure(text=msg, fg=color)

    def follow_playback(self, snap: dict) -> None:
        count = int(snap["count"])
        if count != self.seek_count and count > 0:
            self.seek_count = count
            self.seek_scale.configure(to=max(0, count - 1))
        if snap["mode"] == "file" and not self.seeking:
            frame = max(0, int(snap["frame"]))
            if int(self.seek_var.get()) != frame:
                self.seek_var.set(frame)

    def draw(self) -> None:
        with self.frame_lock:
            frame = self.last_bgr
        width = max(1, self.canvas.winfo_width())
        height = max(1, self.canvas.winfo_height())
        if frame is None:
            self.canvas.coords(self.placeholder_id, width // 2, height // 2)
            self.canvas.itemconfigure(self.placeholder_id, state="hidden" if self.qr_big else "normal")
            if self.image_id is not None:
                self.canvas.itemconfigure(self.image_id, state="hidden")
            self.drawn_key = None
            self.draw_qr(width, height)
            return
        self.hide_qr()
        key = (id(frame), width, height)
        if key == self.drawn_key:
            return
        fitted = fit_display(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), width - 12, height - 12)
        image = Image.fromarray(fitted)
        self.photo = ImageTk.PhotoImage(image=image)
        cx, cy = width // 2, height // 2
        if self.image_id is None:
            self.image_id = self.canvas.create_image(cx, cy, image=self.photo)
        else:
            self.canvas.itemconfigure(self.image_id, image=self.photo, state="normal")
            self.canvas.coords(self.image_id, cx, cy)
        self.canvas.itemconfigure(self.placeholder_id, state="hidden")
        self.drawn_key = key

    def draw_qr(self, width: int, height: int) -> None:
        key = (self.english, self.qr_big, width, height)
        if key == self.qr_key:
            return
        self.qr_key = key
        from help_qr import help_qr_image

        if self.qr_small_id is None:
            self.qr_small_id = self.canvas.create_image(0, 0, anchor="se")
            self.qr_big_id = self.canvas.create_image(0, 0, anchor="center")
            self.qr_hint_id = self.canvas.create_text(0, 0, fill=TEXT, font=("Segoe UI", 11), anchor="n")
            for item in (self.qr_small_id, self.qr_big_id):
                self.canvas.tag_bind(item, "<Enter>", lambda _e: self.canvas.configure(cursor="hand2"))
                self.canvas.tag_bind(item, "<Leave>", lambda _e: self.canvas.configure(cursor=""))
        if self.qr_big:
            side = max(120, min(width - 24, height - 60))
            image = help_qr_image(self.english, 1, quiet=4)
            self.qr_big_photo = ImageTk.PhotoImage(image.resize((side, side), Image.NEAREST))
            cy = (height - 30) // 2
            self.canvas.itemconfigure(self.qr_big_id, image=self.qr_big_photo, state="normal")
            self.canvas.coords(self.qr_big_id, width // 2, cy)
            self.canvas.itemconfigure(
                self.qr_hint_id,
                text=self.tr("Цъкни още веднъж за снимка", "Click again to save a picture"),
                state="normal",
            )
            self.canvas.coords(self.qr_hint_id, width // 2, cy + side // 2 + 8)
            self.canvas.itemconfigure(self.qr_small_id, state="hidden")
        else:
            image = help_qr_image(self.english, 1, quiet=2)
            self.qr_small_photo = ImageTk.PhotoImage(image.resize((84, 84), Image.NEAREST))
            self.canvas.itemconfigure(self.qr_small_id, image=self.qr_small_photo, state="normal")
            self.canvas.coords(self.qr_small_id, width - 12, height - 12)
            self.canvas.itemconfigure(self.qr_big_id, state="hidden")
            self.canvas.itemconfigure(self.qr_hint_id, state="hidden")

    def hide_qr(self) -> None:
        self.qr_big = False
        self.qr_key = None
        for item in (self.qr_small_id, self.qr_big_id, self.qr_hint_id):
            if item is not None:
                self.canvas.itemconfigure(item, state="hidden")

    def on_canvas_click(self, event) -> None:
        with self.frame_lock:
            if self.last_bgr is not None:
                return
        hit = set(self.canvas.find_overlapping(event.x, event.y, event.x, event.y))
        if self.qr_big:
            if self.qr_big_id in hit:
                self.save_qr()
            self.qr_big = False
        elif self.qr_small_id is not None and self.qr_small_id in hit:
            self.qr_big = True
        self.qr_key = None
        self.draw()

    def save_qr(self) -> None:
        from help_qr import save_help_qr

        try:
            path = save_help_qr(self.english)
        except Exception as exc:
            self.publish_state(message=self.tr(f"Не можах да запазя снимката: {exc}", f"Could not save the picture: {exc}"))
            return
        self.publish_state(message=self.tr(f"Запазено: {path}", f"Saved: {path}"))

    def tick(self) -> None:
        if not self.ui_alive:
            return
        try:
            snap = self.snapshot()
            self.apply_span(float(snap["fps"] or self.display_fps))
            self.follow_playback(snap)
            self.update_labels()
            self.apply_chrome(snap)
            self.apply_status(snap)
            self.draw()
            self.root.after(33, self.tick)
        except tk.TclError:
            return

    def publish_frame(self, frame: np.ndarray) -> None:
        with self.frame_lock:
            self.last_bgr = frame

    def clear_frame(self) -> None:
        with self.frame_lock:
            self.last_bgr = None

    def drain(self) -> list:
        items = []
        while True:
            try:
                items.append(self.commands.get_nowait())
            except queue.Empty:
                return items

    def wait_until(self, when: float) -> str:
        while True:
            remaining = when - time.perf_counter()
            if remaining <= 0:
                return "time"
            self.wake.wait(remaining)
            if self.wake.is_set():
                self.wake.clear()
                return "wake"

    def worker_loop(self) -> None:
        while True:
            commands = self.drain()
            if self.dispatch(commands):
                return
            if commands:
                continue
            if self.play_mode == "idle":
                self.wake.wait(0.08)
                self.wake.clear()
                continue

            settings, generation = self.read_settings()
            self.ensure_buffer(settings)
            if self.play_mode == "file" and not self.playing:
                if self.buffer and generation != self.rendered_gen:
                    self.rendered_gen = generation
                    self.publish_frame(self.render_current(settings))
                self.wake.wait(0.05)
                self.wake.clear()
                continue
            if self.play_mode == "file":
                self.step_file(settings, generation)
                continue
            if not self.wait_frame_slot():
                continue
            self.advance_clock()
            if self.play_mode == "demo":
                self.step_demo(settings, generation)
                continue
            self.step_capture(settings, generation)

    def dispatch(self, commands: list) -> bool:
        for command in commands:
            if command[0] == "quit":
                self.close_record(announce=False)
                self.release_hardware()
                return True
            try:
                self.handle_command(command)
            except Exception as exc:
                self.publish_state(message=f"Грешка: {exc}")
        return False

    def handle_command(self, command: tuple) -> None:
        kind = command[0]
        if kind == "stop":
            recorded = self.record_path
            self.close_record(announce=False)
            self.release_hardware()
            self.clear_frame()
            message = f"Запис: {os.path.basename(recorded)}" if recorded else ""
            self.publish_state(
                mode="idle",
                playing=False,
                recording=False,
                record_s=0.0,
                message=message,
                name="",
                frame=0,
                count=0,
                export=None,
                src_w=0,
                src_h=0,
            )
        elif kind == "file":
            self.open_file(command[1])
        elif kind == "camera":
            self.open_camera()
        elif kind == "demo":
            self.open_demo()
        elif kind == "toggle":
            if self.play_mode == "file" and self.cap is not None:
                self.playing = not self.playing
                self.resync()
                self.publish_state(playing=self.playing, mode="file")
        elif kind == "seek":
            self.seek_to(int(command[1]))
        elif kind == "export":
            self.run_export(command[1])
        elif kind == "record":
            if command[1]:
                self.start_record(command[1])
            else:
                self.close_record(announce=True)

    def release_hardware(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.sound.close()
        self.held = None
        self.syncing = True
        self.buffer.clear()
        self.playing = False
        self.play_mode = "idle"
        self.file_path = ""
        self.frame_index = -1
        self.next_due = None
        self.read_fails = 0
        self.demo_static = None
        self.fps_ema = None
        self.last_frame_t = None
        self.iir.reset()
        self.ae_locked = False

    def open_file(self, path: str) -> None:
        self.close_record(announce=False)
        self.release_hardware()
        capture = cv2.VideoCapture(path)
        if not capture.isOpened():
            self.clear_frame()
            self.publish_state(mode="idle", playing=False, message="Не мога да отворя този клип.")
            return
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0)
        if fps < 1 or fps > 240:
            fps = 30.0
        self.cap = capture
        self.sound.load(path)
        self.file_path = path
        self.file_fps = fps
        self.file_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        self.src_w = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        self.src_h = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        self.play_mode = "file"
        self.playing = True
        self.frame_index = -1
        self.buffer.clear()
        self.next_due = None
        self.publish_state(
            mode="file",
            playing=True,
            fps=fps,
            count=self.file_count,
            frame=0,
            src_w=self.src_w,
            src_h=self.src_h,
            name=os.path.basename(path),
            message="",
            export=None,
            recording=False,
        )

    def open_camera(self) -> None:
        self.close_record(announce=False)
        self.release_hardware()
        capture = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not capture.isOpened():
            capture.release()
            capture = cv2.VideoCapture(0)
        if not capture.isOpened():
            self.publish_state(mode="idle", playing=False, message="Камерата не се отваря.")
            return
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.cap = capture
        self.play_mode = "live"
        self.playing = True
        self.file_fps = 30.0
        self.buffer.clear()
        self.frame_index = -1
        self.publish_state(
            mode="live",
            playing=True,
            fps=30.0,
            count=0,
            frame=0,
            name="Камера",
            message="",
            export=None,
            recording=False,
            src_w=0,
            src_h=0,
        )

    def open_demo(self) -> None:
        self.close_record(announce=False)
        self.release_hardware()
        height, width = 540, 960
        generator = np.random.default_rng(1)
        base = generator.integers(28, 46, size=(height, width), dtype=np.uint8)
        static = np.dstack((base + 14, base, base + 6)).clip(0, 255).astype(np.uint8)
        cv2.rectangle(static, (70, 48), (310, 150), (72, 64, 58), -1)
        cv2.rectangle(static, (680, 360), (900, 490), (48, 58, 74), -1)
        cv2.line(static, (0, 270), (width, 270), (60, 62, 58), 2)
        self.demo_static = static
        self.demo_i = 0
        self.play_mode = "demo"
        self.playing = True
        self.file_fps = 30.0
        self.src_w, self.src_h = width, height
        self.buffer.clear()
        self.frame_index = -1
        self.next_due = None
        self.publish_state(
            mode="demo",
            playing=True,
            fps=30.0,
            count=0,
            frame=0,
            src_w=width,
            src_h=height,
            name="Демо",
            message="",
            export=None,
            recording=False,
        )

    def seek_to(self, target: int) -> None:
        if self.cap is None or self.play_mode != "file":
            return
        settings, generation = self.read_settings()
        span = max(2, int(settings.span))
        target = max(0, int(target))
        if self.file_count > 0:
            target = min(self.file_count - 1, target)
        start = max(0, target - span * 2)
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, start)
        self.buffer = deque(maxlen=span * 2 + 3)
        index = start
        while index <= target:
            ok, frame = self.cap.read()
            if not ok:
                break
            raw = normalize(frame)
            self.src_h, self.src_w = raw.shape[:2]
            self.buffer.append(downscale(raw, 1280, 720))
            index += 1
        self.frame_index = index - 1
        self.held = None
        self.resync()
        if not self.buffer:
            return
        self.rendered_gen = generation
        if settings.fx.enabled:
            self.iir.reset()
            self.fx_reset_seen = self.fx_reset
            fps = self.current_fps()
            for past in list(self.buffer)[:-1]:
                self.iir.render(past, settings.fx, fps)
        self.finish_frame(self.render_current(settings))

    def run_export(self, path: str) -> None:
        if self.play_mode != "file" or not self.file_path:
            self.publish_state(message="Експортът е за отворен клип.")
            return
        settings, _generation = self.read_settings()
        position = max(0, self.frame_index)
        source = self.file_path
        self.playing = False
        self.resync()
        self.publish_state(playing=False, export=0.0, message="")
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.cancel_event.clear()

        def progress(done: int, total: int) -> None:
            fraction = (done / total) if total else 0.0
            self.publish_state(export=fraction)

        root, ext = os.path.splitext(path)
        temp = f"{root}.video-only{ext}"
        try:
            export_video(
                source,
                temp,
                settings,
                progress=progress,
                cancel=self.cancel_event.is_set,
            )
        except Exception as exc:
            self.publish_state(export=None, message=f"Грешка: {exc}")
            remove_quietly(temp)
        else:
            if self.cancel_event.is_set():
                remove_quietly(temp)
                self.publish_state(export=None, message="Експортът е спрян.")
            else:
                remove_quietly(path)
                sound = add_audio(temp, source, path)
                if sound:
                    remove_quietly(temp)
                    note = "със звук"
                else:
                    note = "без звук"
                    try:
                        os.replace(temp, path)
                    except OSError as exc:
                        self.publish_state(export=None, message=f"Грешка: {exc}")
                        note = ""
                if note:
                    self.publish_state(
                        export=None,
                        message=f"Готово: {os.path.basename(path)}  ·  {note}",
                    )
        capture = cv2.VideoCapture(source)
        if capture.isOpened():
            self.cap = capture
            self.play_mode = "file"
            self.file_path = source
            self.playing = False
            self.seek_to(position)
            self.publish_state(mode="file", playing=False, export=None)
        else:
            self.publish_state(mode="idle", playing=False, export=None)

    def start_record(self, path: str) -> None:
        if self.play_mode not in ("live", "demo"):
            self.publish_state(message="Записът е за камера или демо.")
            return
        self.close_record(announce=False)
        self.record_path = path
        self.record_writer = None
        self.record_started = time.perf_counter()
        self.publish_state(recording=True, record_s=0.0, message="")

    def close_record(self, announce: bool) -> None:
        path = self.record_path
        if self.record_writer is not None:
            self.record_writer.release()
            self.record_writer = None
        self.record_path = ""
        if announce and path:
            self.publish_state(recording=False, record_s=0.0, message=f"Запис: {os.path.basename(path)}")
        elif path:
            self.publish_state(recording=False, record_s=0.0)

    def write_record(self, frame: np.ndarray) -> None:
        if not self.record_path:
            return
        if self.record_writer is None:
            height, width = frame.shape[:2]
            fps = self.current_fps()
            if fps < 1 or fps > 120:
                fps = 30.0
            fps = round(fps, 2)
            ext = os.path.splitext(self.record_path)[1].lower()
            code = "XVID" if ext == ".avi" else "mp4v"
            writer = cv2.VideoWriter(
                self.record_path,
                cv2.VideoWriter_fourcc(*code),
                float(fps),
                (width, height),
            )
            if not writer.isOpened():
                self.record_path = ""
                self.publish_state(recording=False, message="Не мога да запиша видеото.")
                return
            self.record_writer = writer
        self.record_writer.write(frame)

    def ensure_buffer(self, settings: Settings) -> None:
        need = max(2, int(settings.span)) * 2 + 3
        if self.buffer.maxlen != need:
            self.buffer = deque(self.buffer, maxlen=need)

    def current_fps(self) -> float:
        if self.play_mode == "live" and self.fps_ema:
            return float(self.fps_ema)
        if self.file_fps > 1:
            return float(self.file_fps)
        return 30.0

    def note_time(self) -> None:
        now = time.perf_counter()
        if self.last_frame_t is not None:
            delta = now - self.last_frame_t
            if 0.005 < delta < 0.5:
                instant = 1.0 / delta
                self.fps_ema = instant if self.fps_ema is None else self.fps_ema * 0.85 + instant * 0.15
        self.last_frame_t = now

    def wait_frame_slot(self) -> bool:
        if self.play_mode == "live":
            return True
        fps = self.file_fps if self.file_fps > 1 else 30.0
        if self.next_due is None:
            self.next_due = time.perf_counter()
        if time.perf_counter() >= self.next_due:
            return True
        return self.wait_until(self.next_due) == "time"

    def advance_clock(self) -> None:
        if self.play_mode == "live":
            return
        fps = self.file_fps if self.file_fps > 1 else 30.0
        if self.next_due is None:
            self.next_due = time.perf_counter()
        self.next_due += 1.0 / fps
        if time.perf_counter() - self.next_due > 0.5:
            self.next_due = time.perf_counter()

    def step_demo(self, settings: Settings, generation: int) -> None:
        frame = self.make_demo_frame()
        self.buffer.append(frame)
        self.frame_index += 1
        self.src_w, self.src_h = frame.shape[1], frame.shape[0]
        self.rendered_gen = generation
        self.finish_frame(self.render_current(settings))

    def make_demo_frame(self) -> np.ndarray:
        assert self.demo_static is not None
        frame = self.demo_static.copy()
        index = self.demo_i
        self.demo_i += 1
        height, width = frame.shape[:2]
        x = 80 + (index * 9) % (width - 170)
        y = int(height * 0.46 + math.sin(index / 8.0) * 100)
        cv2.circle(frame, (x, y), 32, (235, 235, 242), -1)
        x2 = 30 + (index * 4) % (width - 240)
        cv2.rectangle(frame, (x2, height - 130), (x2 + 130, height - 78), (40, 170, 230), -1)
        return frame

    def resync(self) -> None:
        self.sound.stop()
        self.syncing = True

    def step_file(self, settings: Settings, generation: int) -> None:
        """One step of an opened clip. Every frame is drawn while the PC keeps up, late ones are skipped."""
        if self.cap is None:
            return
        if self.sound.became_ready():
            self.syncing = True
        if self.held is None:
            if not self.cap.grab():
                self.restart_file()
                return
            when = self.cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            if when <= 0.0:
                when = (self.frame_index + 1) / self.file_fps
            now = time.perf_counter()
            late = self.clock.time(now) - when > 0.06
            if late and not self.syncing and now - self.shown_at < 0.25:
                self.frame_index += 1
                return
            ok, frame = self.cap.retrieve()
            if not ok:
                self.restart_file()
                return
            self.read_fails = 0
            self.held = (frame, when)
        frame, when = self.held
        if self.syncing:
            self.syncing = False
            self.clock.start(when, time.perf_counter())
            self.sound.play(when)
        heard = self.sound.position()
        if heard is not None:
            self.clock.follow(heard, time.perf_counter())
        wait = when - self.clock.time(time.perf_counter())
        if wait > 0.001:
            self.wait_until(time.perf_counter() + min(wait, 0.03))
            return
        self.held = None
        self.shown_at = time.perf_counter()
        self.take_frame(frame, settings, generation)

    def restart_file(self) -> None:
        self.read_fails += 1
        if self.read_fails > 1:
            self.publish_state(message="Източникът спря.")
            self.handle_command(("stop",))
            return
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        self.buffer.clear()
        self.frame_index = -1
        self.rendered_gen = -1
        self.resync()

    def step_capture(self, settings: Settings, generation: int) -> None:
        if self.cap is None:
            return
        ok, frame = self.cap.read()
        if not ok:
            self.read_fails += 1
            if self.play_mode == "live" and self.read_fails < 20:
                return
            self.publish_state(message="Източникът спря.")
            self.handle_command(("stop",))
            return
        self.read_fails = 0
        if self.play_mode == "live":
            self.note_time()
            self.apply_exposure(settings)
        self.take_frame(frame, settings, generation)

    def take_frame(self, frame: np.ndarray, settings: Settings, generation: int) -> None:
        raw = normalize(frame)
        self.src_h, self.src_w = raw.shape[:2]
        self.buffer.append(downscale(raw, 1280, 720))
        self.frame_index += 1
        self.rendered_gen = generation
        self.finish_frame(self.render_current(settings))

    def apply_exposure(self, settings: Settings) -> None:
        want = bool(settings.fx.enabled and settings.fx.lock_exposure)
        if want == self.ae_locked or self.cap is None:
            return
        self.ae_locked = want
        try:
            self.cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25 if want else 0.75)
        except cv2.error:
            pass

    def finish_frame(self, frame: np.ndarray) -> None:
        self.publish_frame(frame)
        self.write_record(frame)
        recording = bool(self.record_path)
        elapsed = time.perf_counter() - self.record_started if recording else 0.0
        self.publish_state(
            mode=self.play_mode,
            playing=self.playing,
            frame=max(0, self.frame_index),
            src_w=self.src_w,
            src_h=self.src_h,
            fps=self.current_fps(),
            recording=recording,
            record_s=elapsed,
        )

    def on_close(self) -> None:
        self.shutdown()

    def shutdown(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.ui_alive = False
        exporting = self.snapshot()["export"] is not None
        self.cancel_event.set()
        try:
            self.commands.put(("quit",))
            self.wake.set()
        except Exception:
            pass
        if self.worker.is_alive():
            self.worker.join(timeout=4.0 if exporting else 2.0)
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def write_tone(path: str, codec: str, seconds: float = 1.0) -> None:
    """Test helper: a 440 Hz tone in [path]."""
    import av

    rate = 44100
    with av.open(path, "w") as out:
        stream = out.add_stream(codec, rate=rate)
        stream.layout = "mono"
        fmt = stream.codec_context.codec.audio_formats[0].name
        size = stream.codec_context.frame_size or 1024
        total = int(rate * seconds)
        for start in range(0, total, size):
            count = min(size, total - start)
            t = (np.arange(start, start + count) / rate).astype(np.float32)
            wave = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
            if fmt.startswith("s16"):
                data = (wave * 32767).astype(np.int16).reshape(1, -1)
            else:
                data = wave.reshape(1, -1)
            frame = av.AudioFrame.from_ndarray(data, format=fmt, layout="mono")
            frame.sample_rate = rate
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)


def check_sound_export(video: str, folder: str) -> str:
    """Self-test: sound is copied (AAC) or re-encoded (PCM). Returns an error text or ''."""
    import av

    cases = (("m4a", "aac", ".mp4"), ("wav", "pcm_s16le", ".mp4"), ("m4a", "aac", ".avi"))
    for ext, codec, out_ext in cases:
        tone = os.path.join(folder, f"motion_extract_tone.{ext}")
        out = os.path.join(folder, f"motion_extract_voiced{out_ext}")
        try:
            if out_ext == ".avi":
                avi_video = os.path.join(folder, "motion_extract_video.avi")
                capture = cv2.VideoCapture(video)
                writer = None
                while True:
                    ok, frame = capture.read()
                    if not ok:
                        break
                    if writer is None:
                        h, w = frame.shape[:2]
                        writer = cv2.VideoWriter(avi_video, cv2.VideoWriter_fourcc(*"XVID"), 25, (w, h))
                    writer.write(frame)
                capture.release()
                writer.release()
                picture = avi_video
            else:
                picture = video
            write_tone(tone, codec)
            if not add_audio(picture, tone, out):
                return f"add_audio failed ({codec} -> {out_ext})"
            with av.open(out) as check:
                if not check.streams.video or not check.streams.audio:
                    return f"muxed file lacks audio or video ({codec} -> {out_ext})"
                frames = sum(1 for _ in check.decode(check.streams.video[0]))
                if frames < 10:
                    return f"muxed video too short ({frames})"
            wav = extract_wav(out)
            if wav is None or os.path.getsize(wav) < 100_000:
                return f"no sound for the player ({codec} -> {out_ext})"
            remove_quietly(wav)
        finally:
            for path in (tone, out, os.path.join(folder, "motion_extract_video.avi")):
                remove_quietly(path)
    return ""


def run_self_test() -> int:
    import tempfile

    sample = os.path.join(tempfile.gettempdir(), "motion_extract_sample.mp4")
    exported = os.path.join(tempfile.gettempdir(), "motion_extract_out.mp4")
    writer = cv2.VideoWriter(sample, cv2.VideoWriter_fourcc(*"mp4v"), 25, (160, 90))
    if not writer.isOpened():
        print("self-test: cannot write sample")
        return 1
    for index in range(16):
        frame = np.full((90, 160, 3), 30, np.uint8)
        x = 8 + index * 8
        cv2.rectangle(frame, (x, 28), (x + 24, 62), (240, 240, 240), -1)
        writer.write(frame)
    writer.release()

    app = MotionApp(visible=False)
    try:
        app.root.update()
        app.toggle_hidden()
        app.root.update()
        app.toggle_hidden()
        app.glow_var.set(True)
        app.refresh_glow_button()
        app.blur_var.set(3)
        app.off_r.set(2)
        app.push_settings()
        app.root.update()
        app.send(("file", sample))
        deadline = time.perf_counter() + 4.0
        seen = None
        while time.perf_counter() < deadline:
            app.root.update()
            with app.frame_lock:
                if app.last_bgr is not None:
                    seen = app.last_bgr.copy()
                    break
            time.sleep(0.02)
        if seen is None:
            print("self-test: no frame")
            return 1
        if seen.ndim != 3 or seen.shape[2] != 3:
            print("self-test: bad frame", seen.shape)
            return 1
        app.send(("export", exported))
        deadline = time.perf_counter() + 20.0
        while time.perf_counter() < deadline:
            app.root.update()
            message = app.snapshot()["message"]
            if message.startswith("Готово"):
                break
            if message.startswith("Грешка"):
                print("self-test:", message)
                return 1
            time.sleep(0.02)
        else:
            print("self-test: export timeout", app.snapshot()["message"])
            return 1
        check = cv2.VideoCapture(exported)
        count = int(check.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        ok, frame = check.read()
        check.release()
        if not ok or count < 10:
            print("self-test: export unreadable", count, ok)
            return 1
        if abs(int(frame[5, 5, 0]) - 127) > 12:
            print("self-test: the first frame is not processed", frame[5, 5])
            return 1
        if extract_wav(exported) is not None:
            print("self-test: a clip without sound gave a WAV")
            return 1
        sound_error = check_sound_export(exported, tempfile.gettempdir())
        if sound_error:
            print("self-test:", sound_error)
            return 1
        for name in ("insects", "grass", "vapor", "moon"):
            app.on_preset(name)
            app.root.update()
        if not app.fx_on or not app.fx_panel.winfo_manager() or app.delay_panel.winfo_manager():
            print("self-test: effects panel did not switch")
            return 1
        app.on_fx_defaults()
        if app.fx_from_vars() != IirSettings(enabled=True):
            print("self-test: effects reset failed", app.fx_from_vars())
            return 1
        app.on_fx_mode("glow")
        app.toggle_language()
        app.root.update()
        app.toggle_language()
        settings, _gen = app.read_settings()
        if not settings.fx.enabled or settings.fx.mode != "glow":
            print("self-test: effects settings not pushed", settings.fx)
            return 1
        app.publish_state(message="")
        app.send(("export", exported))
        deadline = time.perf_counter() + 20.0
        while time.perf_counter() < deadline:
            app.root.update()
            message = app.snapshot()["message"]
            if message.startswith("Готово"):
                break
            if message.startswith("Грешка"):
                print("self-test: effects", message)
                return 1
            time.sleep(0.02)
        else:
            print("self-test: effects export timeout")
            return 1
        app.set_effects(False)
        app.root.update()
        if app.fx_panel.winfo_manager() or not app.delay_panel.winfo_manager():
            print("self-test: delay mode did not come back")
            return 1
        still = np.full((12, 12, 3), 80, np.uint8)
        gray = render_frame(deque([still, still.copy()]), Settings())
        if not np.all(gray == 127):
            print("self-test: mix failed")
            return 1
        from help_qr import help_qr_image

        for english in (False, True):
            if help_qr_image(english, 1).size[0] < 100:
                print("self-test: help QR too small")
                return 1
        app.draw_qr(800, 600)
        app.qr_big = True
        app.draw_qr(800, 600)
        if app.qr_small_id is None or app.qr_big_photo is None:
            print("self-test: help QR not drawn")
            return 1
        print("app self-test: ok", seen.shape, "frames", count)
        return 0
    finally:
        app.shutdown()
        for path in (sample, exported):
            try:
                os.remove(path)
            except OSError:
                pass


def main() -> None:
    if "--self-test" in sys.argv:
        raise SystemExit(run_self_test())
    MotionApp().root.mainloop()


if __name__ == "__main__":
    main()
