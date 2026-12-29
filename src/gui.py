"""Modern Native-Style Dark Graphite Tkinter UI for Alfa2 Vision Assistant."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Optional

import cv2
from PIL import Image, ImageTk

from .config import AppConfig, MAP_PROFILE_LABELS, TEMPLATES_DIR, models_for_map_profile
from .input_controller import has_modifier_pressed, is_key_pressed
from .state_machine import BotEngine, EngineSnapshot
from .updater import (
    UpdateCheckResult,
    check_remote_update,
    download_and_stage_patch,
    get_local_version,
    launch_staged_apply_ui,
)
from .window_capture import WindowInfo, choose_best_window_index, is_window_foreground, list_open_windows

_user32 = ctypes.windll.user32
_GA_ROOT = 2

# Refined Neutral Graphite / Obsidian Palette (modern Windows 11 desktop aesthetic)
BG_APP = "#121316"          # Main window canvas
BG_CARD = "#191B20"         # Elevated panel card
BG_INSET = "#13151A"        # Inset / preview / table background
BG_PREVIEW = "#0B0C0F"      # Video canvas background
BG_CONTROL = "#23262E"      # Secondary button / combobox idle
BG_CONTROL_HOV = "#2C303B"  # Secondary button hover
BG_CONTROL_ACT = "#1D2027"  # Secondary button pressed
BORDER_SUBTLE = "#262932"   # 1px hairline border
BORDER_FOCUS = "#383D4A"    # Emphasized hairline border

TEXT_PRIMARY = "#F3F4F6"    # Primary legible off-white
TEXT_SECONDARY = "#A4AAB8"  # Readable secondary copy
TEXT_MUTED = "#767C8B"      # Micro labels & hints

# Restrained semantic accents (no harsh neon saturation)
ACCENT_START = "#1F8A5B"
ACCENT_START_HOV = "#259D68"
ACCENT_START_ACT = "#19724B"

ACCENT_STOP = "#BD3B3B"
ACCENT_STOP_HOV = "#D14646"
ACCENT_STOP_ACT = "#A03030"

ACCENT_WATCH = "#2E67B2"
ACCENT_WATCH_HOV = "#3777CC"
ACCENT_WATCH_ACT = "#245494"

ACCENT_WATCH_STOP = "#C26B1F"
ACCENT_WATCH_STOP_HOV = "#D97926"
ACCENT_WATCH_STOP_ACT = "#A35818"

ACCENT_ALARM_BG = "#B91C1C"
ACCENT_ALARM_DIM = "#7F1D1D"
ACCENT_ALARM_ON = "#1A4D36"
ACCENT_ALARM_ON_HOV = "#215F43"
ACCENT_ALARM_OFF = "#2B2F38"
ACCENT_ALARM_OFF_HOV = "#353A45"

DOT_IDLE = "#6B7280"
DOT_RUN = "#22C55E"
DOT_WATCH = "#3B82F6"
DOT_ALARM = "#F87171"

ALLOWED_MAX_DISTANCES: tuple[int, ...] = (20, 25, 30)
ALLOWED_MAP_PROFILES: tuple[str, ...] = ("genel", "sohan", "kizil_orman")
SEG_TRACK_BG = "#0E1014"
SEG_IDLE_BG = "#171920"
SEG_IDLE_HOV = "#232733"

PILL_IDLE_BG = "#23262E"
PILL_RUN_BG = "#163B2B"
PILL_RUN_FG = "#6EE7B7"
PILL_WATCH_BG = "#1B3252"
PILL_WATCH_FG = "#93C5FD"
PILL_ALARM_BG = "#5C1919"
PILL_ALARM_FG = "#FCA5A5"


def _apply_win11_dark_titlebar(win: tk.Misc) -> None:
    """Enable native Windows 11 dark title bar via DWM so window chrome blends seamlessly."""
    try:
        win.update_idletasks()
        hwnd = int(_user32.GetAncestor(int(win.winfo_id()), _GA_ROOT)) or int(win.winfo_id())
        val = ctypes.c_int(1)
        dwmapi = ctypes.windll.dwmapi
        # Attribute 20 works on Win11 & Win10 20H1+; fallback to 19 for older Win10 builds
        if dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)) != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def _pick_fonts(root: tk.Tk) -> tuple[str, str]:
    """Select the cleanest available modern Windows 11 UI and monospace font families."""
    try:
        fams = set(tkfont.families(root))
    except Exception:
        fams = set()
    ui_font = "Segoe UI Variable Text" if "Segoe UI Variable Text" in fams else "Segoe UI"
    mono_font = "Cascadia Mono" if "Cascadia Mono" in fams else "Consolas"
    return ui_font, mono_font


def _apply_app_icon(root: tk.Tk) -> Optional[ImageTk.PhotoImage]:
    """Load the Avengers-inspired A emblem (.ico) onto the window titlebar and taskbar."""
    ico_path = TEMPLATES_DIR / "app_icon.ico"
    if ico_path.exists():
        try:
            root.iconbitmap(default=str(ico_path))
        except Exception:
            pass
        try:
            with Image.open(ico_path) as im:
                im_rgba = im.convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
                photo = ImageTk.PhotoImage(im_rgba)
                root.iconphoto(True, photo)
                return photo
        except Exception:
            return None
    return None


class AppGUI:
    """Clean, native-style dark control panel for Alfa2 Metin Vision Assistant."""

    def __init__(self, config: AppConfig, auto_watch: bool = False, save_on_init: bool = True) -> None:
        self.config = config
        self._persist_config = bool(save_on_init)
        self._enforce_optimal_defaults(save=save_on_init)

        self._snap_queue: "queue.Queue[EngineSnapshot]" = queue.Queue(maxsize=2)
        self._windows: list[WindowInfo] = []
        self._photo: Optional[ImageTk.PhotoImage] = None
        self._last_preview_pil: Optional[Image.Image] = None
        self._canvas_img_id: Optional[int] = None
        self._last_banner_key: tuple[str, str, bool] = ("", "", False)
        self._hotkey_prev: dict[str, bool] = {"start": False, "stop": False, "watch": False, "silence": False}
        self._closed = False
        self._alarm_blink = False
        self._last_rendered_dbg_events: list[str] = []
        self._dbg_win: Optional[tk.Toplevel] = None
        self._dbg_vars: dict[str, tk.StringVar] = {}
        self.dbg_text: Optional[tk.Text] = None
        self._dist_buttons: dict[int, tk.Button] = {}
        self._map_buttons: dict[str, tk.Button] = {}

        self.root = tk.Tk()
        self.root.title("Alfa2 Asistan")
        self.root.geometry("1100x692")
        self.root.minsize(980, 668)
        self.root.configure(bg=BG_APP)
        self._app_icon = _apply_app_icon(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._ui_font, self._mono_font = _pick_fonts(self.root)
        self._configure_ttk_styles()
        self._build_ui()
        _apply_win11_dark_titlebar(self.root)

        self.engine = BotEngine(self.config, on_snapshot=self._enqueue_snapshot)
        self.root.update_idletasks()
        self.engine.set_gui_hwnd(self._gui_root_hwnd())

        self._refresh_windows(initial=True)
        self._update_alarm_sound_button()

        if auto_watch:
            self.engine.start_watch_only()

        self._poll_ui()
        self._poll_hotkeys()

    def _enforce_optimal_defaults(self, save: bool = True) -> None:
        """Apply optimal hidden Metin-only settings automatically."""
        cfg = self.config
        cfg.use_hp_bar_detection = True
        cfg.use_map_navigation = True
        cfg.use_atlas_map_scan = False
        cfg.verify_target_name_ocr = True
        cfg.skip_contested_stones = True
        cfg.camera_rotate_mode = "q_e"
        cfg.roam_move_mode = "w_key"
        cfg.ocr_check_interval_sec = 1.5
        cfg.roam_walk_duration_sec = 4.0
        cfg.cam_turn_step_sec = max(0.15, min(0.60, float(cfg.cam_turn_step_sec)))
        cur_dist = int(round(float(getattr(cfg, "max_metin_distance_m", 20.0))))
        cfg.max_metin_distance_m = float(cur_dist if cur_dist in ALLOWED_MAX_DISTANCES else 20)
        cur_prof = str(getattr(cfg, "map_profile", "sohan") or "sohan").strip().lower()
        cfg.map_profile = cur_prof if cur_prof in ALLOWED_MAP_PROFILES else "sohan"
        cfg.hp_stall_timeout_sec = 12.0
        cfg.hp_stall_min_drop_pct = 3.0
        cfg.attack_duration_sec = max(16.0, float(cfg.attack_duration_sec))
        cfg.confidence_threshold = max(0.32, min(0.36, float(cfg.confidence_threshold)))
        cfg.active_models = models_for_map_profile(cfg.map_profile)
        if save:
            cfg.save()

    def _gui_root_hwnd(self) -> Optional[int]:
        try:
            wid = int(self.root.winfo_id())
            root_hwnd = int(_user32.GetAncestor(wid, _GA_ROOT))
            return root_hwnd if root_hwnd else wid
        except Exception:
            return None

    @staticmethod
    def _bind_hover(widget: tk.Button, normal_bg: str, hover_bg: str) -> None:
        widget._normal_bg = normal_bg  # type: ignore[attr-defined]
        widget._hover_bg = hover_bg    # type: ignore[attr-defined]
        widget.bind("<Enter>", lambda _e, w=widget: w.configure(bg=w._hover_bg))  # type: ignore[attr-defined]
        widget.bind("<Leave>", lambda _e, w=widget: w.configure(bg=w._normal_bg))  # type: ignore[attr-defined]

    def _configure_ttk_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "App.TCombobox",
            fieldbackground=BG_INSET,
            background=BG_CONTROL,
            foreground=TEXT_PRIMARY,
            arrowcolor=TEXT_SECONDARY,
            bordercolor=BORDER_SUBTLE,
            lightcolor=BORDER_SUBTLE,
            darkcolor=BORDER_SUBTLE,
            padding=(10, 7),
        )
        style.map(
            "App.TCombobox",
            fieldbackground=[("readonly", BG_INSET)],
            selectbackground=[("readonly", BG_INSET)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
            foreground=[("readonly", TEXT_PRIMARY)],
            background=[("active", BG_CONTROL_HOV), ("readonly", BG_CONTROL)],
            bordercolor=[("focus", BORDER_FOCUS), ("hover", BORDER_FOCUS)],
            arrowcolor=[("hover", TEXT_PRIMARY)],
        )
        style.configure(
            "App.Vertical.TScrollbar",
            background=BG_CONTROL,
            troughcolor=BG_INSET,
            bordercolor=BG_INSET,
            lightcolor=BG_INSET,
            darkcolor=BG_INSET,
            arrowcolor=TEXT_MUTED,
            borderwidth=0,
            relief="flat",
        )
        style.map(
            "App.Vertical.TScrollbar",
            background=[("active", BG_CONTROL_HOV), ("pressed", BORDER_FOCUS)],
            arrowcolor=[("active", TEXT_PRIMARY)],
        )
        self.root.option_add("*TCombobox*Listbox.background", BG_CARD)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT_PRIMARY)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_WATCH)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
        self.root.option_add("*TCombobox*Listbox.font", (self._ui_font, 9))

    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg=BG_APP, padx=16, pady=12)
        outer.pack(fill=tk.BOTH, expand=True)

        # ---- TOP HEADER BAR (status dot, mode pill, detail text — zero OCR trigger keywords when idle) ----
        self.banner_frame = tk.Frame(
            outer,
            bg=BG_CARD,
            padx=14,
            pady=9,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
            cursor="hand2",
        )
        self.banner_frame.pack(fill=tk.X, pady=(0, 12))
        self.banner_frame.bind("<Button-1>", lambda _e: self._on_silence_alarm())

        self.status_dot = tk.Canvas(
            self.banner_frame, width=10, height=10, bg=BG_CARD, highlightthickness=0
        )
        self.status_dot.pack(side=tk.LEFT, padx=(0, 10))
        self._status_dot_oval = self.status_dot.create_oval(1, 1, 9, 9, fill=DOT_IDLE, outline="")

        self.mode_pill = tk.Label(
            self.banner_frame,
            text="HAZIR",
            bg=PILL_IDLE_BG,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 8, "bold"),
            padx=9,
            pady=3,
        )
        self.mode_pill.pack(side=tk.LEFT, padx=(0, 12))
        self.mode_pill.bind("<Button-1>", lambda _e: self._on_silence_alarm())

        self.banner_label = tk.Label(
            self.banner_frame,
            text="Sistem hazır — pencere seçip Başlat (Num7) veya İzle (Num9) ile devam edin",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=(self._ui_font, 10),
            anchor="w",
            cursor="hand2",
        )
        self.banner_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.banner_label.bind("<Button-1>", lambda _e: self._on_silence_alarm())

        # ---- MAIN TWO-COLUMN BODY (grid guarantees zero bottom clipping at any size) ----
        body = tk.Frame(outer, bg=BG_APP)
        body.pack(fill=tk.BOTH, expand=True)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0, minsize=330)
        body.rowconfigure(0, weight=1)

        # ---- LEFT COLUMN: Preview + 4-Cell Telemetry + Transport + Alarm ----
        left = tk.Frame(body, bg=BG_APP)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        # Preview Card (flexes cleanly; never pushes bottom controls off-screen)
        preview_card = tk.Frame(
            left,
            bg=BG_PREVIEW,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        preview_card.grid(row=0, column=0, sticky="nsew")

        self.preview_canvas = tk.Canvas(
            preview_card,
            width=600,
            height=240,
            bg=BG_PREVIEW,
            highlightthickness=0,
        )
        self.preview_canvas.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)
        self._placeholder_title_id = self.preview_canvas.create_text(
            300,
            110,
            text="Canlı Önizleme",
            fill=TEXT_SECONDARY,
            font=(self._ui_font, 13, "bold"),
            justify=tk.CENTER,
        )
        self._placeholder_id = self.preview_canvas.create_text(
            300,
            140,
            text="Oyun penceresini seçip İzle (Num9) veya Başlat (Num7) tuşuna basın",
            fill=TEXT_MUTED,
            font=(self._ui_font, 9),
            justify=tk.CENTER,
        )
        self.preview_canvas.bind("<Configure>", self._recenter_placeholder)

        # Structured 5-Metric Telemetry Strip
        telem_card = tk.Frame(
            left,
            bg=BG_CARD,
            padx=12,
            pady=8,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        telem_card.grid(row=1, column=0, sticky="ew", pady=(10, 10))
        telem_card.columnconfigure(0, weight=4)
        telem_card.columnconfigure(1, weight=1)
        telem_card.columnconfigure(2, weight=3)
        telem_card.columnconfigure(3, weight=2)
        telem_card.columnconfigure(4, weight=1)

        self._t_state_var = tk.StringVar(value="Hazır")
        self._t_elapsed_var = tk.StringVar(value="00:00")
        self._t_stones_var = tk.StringVar(value="0 (dk'da 0.0 tane)")
        self._t_coord_var = tk.StringVar(value="—")
        self._t_fps_var = tk.StringVar(value="—")
        self.telemetry_var = tk.StringVar(value="Durum: Hazır  •  Süre: 00:00  •  Kırılan: 0 (dk'da 0.0 tane)  •  Konum: —  •  FPS: —")

        metrics = [
            ("DURUM", self._t_state_var, TEXT_PRIMARY),
            ("SÜRE", self._t_elapsed_var, TEXT_SECONDARY),
            ("KIRILAN TAŞ", self._t_stones_var, "#6EE7B7"),
            ("KONUM", self._t_coord_var, TEXT_SECONDARY),
            ("FPS", self._t_fps_var, TEXT_SECONDARY),
        ]
        for col_i, (label_txt, var, val_fg) in enumerate(metrics):
            cell = tk.Frame(telem_card, bg=BG_CARD)
            cell.grid(row=0, column=col_i, sticky="ew", padx=(0 if col_i == 0 else 10, 0))
            tk.Label(
                cell,
                text=label_txt,
                bg=BG_CARD,
                fg=TEXT_MUTED,
                font=(self._ui_font, 7, "bold"),
                anchor="w",
            ).pack(fill=tk.X)
            tk.Label(
                cell,
                textvariable=var,
                bg=BG_CARD,
                fg=val_fg,
                font=(self._mono_font, 9, "bold" if col_i in (0, 2) else "normal"),
                anchor="w",
            ).pack(fill=tk.X, pady=(1, 0))

        # Transport Row (3 balanced action buttons with hover transitions)
        transport = tk.Frame(left, bg=BG_APP)
        transport.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        transport.columnconfigure((0, 1), weight=1, uniform="tr")

        self.btn_farm_toggle = tk.Button(
            transport,
            text="Başlat   (Num7)",
            command=self._on_toggle_farm,
            bg=ACCENT_START,
            fg="#FFFFFF",
            activebackground=ACCENT_START_ACT,
            activeforeground="#FFFFFF",
            font=(self._ui_font, 10, "bold"),
            relief=tk.FLAT,
            bd=0,
            pady=10,
            cursor="hand2",
        )
        self.btn_farm_toggle.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self._bind_hover(self.btn_farm_toggle, ACCENT_START, ACCENT_START_HOV)

        self.btn_watch = tk.Button(
            transport,
            text="İzle   (Num9)",
            command=self._on_toggle_watch,
            bg=ACCENT_WATCH,
            fg="#FFFFFF",
            activebackground=ACCENT_WATCH_ACT,
            activeforeground="#FFFFFF",
            font=(self._ui_font, 10, "bold"),
            relief=tk.FLAT,
            bd=0,
            pady=10,
            cursor="hand2",
        )
        self.btn_watch.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        self._bind_hover(self.btn_watch, ACCENT_WATCH, ACCENT_WATCH_HOV)

        # Single Smart Alarm Bar + Sound Test
        alarm_bar = tk.Frame(
            left,
            bg=BG_CARD,
            padx=10,
            pady=9,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        alarm_bar.grid(row=3, column=0, sticky="ew")
        alarm_bar.columnconfigure(0, weight=3)
        alarm_bar.columnconfigure(1, weight=1)

        self.btn_alarm_main = tk.Button(
            alarm_bar,
            text="Alarm Sesi: Açık   (Num4 Sustur)",
            command=self._on_alarm_main_click,
            bg=ACCENT_ALARM_ON,
            fg="#ECFDF5",
            activebackground=ACCENT_ALARM_BG,
            activeforeground="#FFFFFF",
            font=(self._ui_font, 9, "bold"),
            relief=tk.FLAT,
            bd=0,
            pady=8,
            cursor="hand2",
        )
        self.btn_alarm_main.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self._bind_hover(self.btn_alarm_main, ACCENT_ALARM_ON, ACCENT_ALARM_ON_HOV)

        self.btn_alarm_test = tk.Button(
            alarm_bar,
            text="Ses Testi",
            command=self._on_test_alarm,
            bg=BG_CONTROL,
            fg=TEXT_PRIMARY,
            activebackground=BG_CONTROL_ACT,
            activeforeground=TEXT_PRIMARY,
            font=(self._ui_font, 9, "bold"),
            relief=tk.FLAT,
            bd=0,
            pady=8,
            cursor="hand2",
        )
        self.btn_alarm_test.grid(row=0, column=1, sticky="ew")
        self._bind_hover(self.btn_alarm_test, BG_CONTROL, BG_CONTROL_HOV)

        # ---- RIGHT SIDEBAR (fixed 330px, grid layout aligns flush with left bottom edge) ----
        right = tk.Frame(body, bg=BG_APP, width=330)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)

        # Card 1: Window Selector
        win_card = tk.Frame(
            right,
            bg=BG_CARD,
            padx=14,
            pady=10,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        win_card.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        tk.Label(
            win_card,
            text="OYUN PENCERESİ",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=(self._ui_font, 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 7))

        win_row = tk.Frame(win_card, bg=BG_CARD)
        win_row.pack(fill=tk.X)

        self.window_var = tk.StringVar(value="")
        self.win_combo = ttk.Combobox(
            win_row,
            textvariable=self.window_var,
            state="readonly",
            style="App.TCombobox",
            font=(self._ui_font, 9),
        )
        self.win_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self.win_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_window_selected())

        btn_refresh = tk.Button(
            win_row,
            text="Yenile",
            command=lambda: self._refresh_windows(initial=False),
            bg=BG_CONTROL,
            fg=TEXT_PRIMARY,
            activebackground=BG_CONTROL_ACT,
            activeforeground=TEXT_PRIMARY,
            font=(self._ui_font, 9, "bold"),
            relief=tk.FLAT,
            bd=0,
            padx=12,
            pady=7,
            cursor="hand2",
        )
        btn_refresh.pack(side=tk.RIGHT)
        self._bind_hover(btn_refresh, BG_CONTROL, BG_CONTROL_HOV)

        # Card 2: Metin Mode & Structured Rules Table
        mode_card = tk.Frame(
            right,
            bg=BG_CARD,
            padx=14,
            pady=11,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        mode_card.grid(row=1, column=0, sticky="nsew", pady=(0, 10))

        mode_hdr = tk.Frame(mode_card, bg=BG_CARD)
        mode_hdr.pack(fill=tk.X, pady=(0, 3))
        tk.Label(
            mode_hdr,
            text="Metin Taşı Modu",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=(self._ui_font, 11, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            mode_hdr,
            text="AKTİF",
            bg=PILL_RUN_BG,
            fg=PILL_RUN_FG,
            font=(self._ui_font, 7, "bold"),
            padx=7,
            pady=2,
        ).pack(side=tk.RIGHT)

        tk.Label(
            mode_card,
            text="Yakındaki metini seçer, kırılana kadar keser ve sıradakine geçer.",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 9),
            justify=tk.LEFT,
            anchor="w",
            wraplength=296,
        ).pack(fill=tk.X, pady=(1, 7))

        rules_box = tk.Frame(
            mode_card,
            bg=BG_INSET,
            padx=11,
            pady=6,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        rules_box.pack(fill=tk.X)
        rules_box.columnconfigure(1, weight=1)

        # Row 0: Interactive segmented Map Profile selector (Genel | Sohan | Kızıl Orman — instant live switch)
        tk.Label(
            rules_box,
            text="Harita",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 8, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=2)

        map_seg = tk.Frame(
            rules_box,
            bg=SEG_TRACK_BG,
            padx=2,
            pady=2,
            highlightthickness=1,
            highlightbackground=BORDER_FOCUS,
        )
        map_seg.grid(row=0, column=1, sticky="e", pady=1)

        self._map_buttons = {}
        for i_m, prof_key in enumerate(ALLOWED_MAP_PROFILES):
            b_map = tk.Button(
                map_seg,
                text=MAP_PROFILE_LABELS[prof_key],
                command=lambda p=prof_key: self._on_select_map_profile(p),
                bg=SEG_IDLE_BG,
                fg=TEXT_SECONDARY,
                activebackground=ACCENT_START_ACT,
                activeforeground="#FFFFFF",
                font=(self._ui_font, 8, "bold"),
                relief=tk.FLAT,
                bd=0,
                padx=7,
                pady=2,
                cursor="hand2",
            )
            b_map.pack(side=tk.LEFT, padx=(0 if i_m == 0 else 2, 0))
            b_map.bind("<Enter>", lambda _e, p=prof_key: self._on_map_btn_hover(p, True))
            b_map.bind("<Leave>", lambda _e, p=prof_key: self._on_map_btn_hover(p, False))
            self._map_buttons[prof_key] = b_map
        self._refresh_map_buttons()

        tk.Frame(rules_box, bg=BORDER_SUBTLE, height=1).grid(
            row=1, column=0, columnspan=2, sticky="ew", pady=3
        )

        # Row 2: Interactive segmented Range Limit selector (20m / 25m / 30m — instant live apply)
        tk.Label(
            rules_box,
            text="Menzil Sınırı",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 8, "bold"),
            anchor="w",
        ).grid(row=2, column=0, sticky="w", pady=2)

        seg_track = tk.Frame(
            rules_box,
            bg=SEG_TRACK_BG,
            padx=2,
            pady=2,
            highlightthickness=1,
            highlightbackground=BORDER_FOCUS,
        )
        seg_track.grid(row=2, column=1, sticky="e", pady=1)

        self._dist_buttons = {}
        for i_d, d_val in enumerate(ALLOWED_MAX_DISTANCES):
            b_dist = tk.Button(
                seg_track,
                text=f"{d_val}m",
                command=lambda v=d_val: self._on_select_max_distance(v),
                bg=SEG_IDLE_BG,
                fg=TEXT_SECONDARY,
                activebackground=ACCENT_START_ACT,
                activeforeground="#FFFFFF",
                font=(self._mono_font, 8, "bold"),
                relief=tk.FLAT,
                bd=0,
                padx=8,
                pady=2,
                cursor="hand2",
            )
            b_dist.pack(side=tk.LEFT, padx=(0 if i_d == 0 else 2, 0))
            b_dist.bind("<Enter>", lambda _e, v=d_val: self._on_dist_btn_hover(v, True))
            b_dist.bind("<Leave>", lambda _e, v=d_val: self._on_dist_btn_hover(v, False))
            self._dist_buttons[d_val] = b_dist
        self._refresh_distance_buttons()

        rules = [
            ("Takılma Kuralı", "12 sn / %97 HP"),
            ("Terk Manevrası", "120° dön + 4 sn yürü"),
            ("Tarama Turu", "12 × 30° + 4 sn"),
            ("Dolu Metin", "< %95 HP atla"),
            ("Koruma", "Sadece sesli uyarı"),
        ]
        for idx, (rk, rv) in enumerate(rules, start=2):
            tk.Frame(rules_box, bg=BORDER_SUBTLE, height=1).grid(
                row=idx * 2 - 1, column=0, columnspan=2, sticky="ew", pady=3
            )
            tk.Label(
                rules_box,
                text=rk,
                bg=BG_INSET,
                fg=TEXT_MUTED,
                font=(self._ui_font, 8),
                anchor="w",
            ).grid(row=idx * 2, column=0, sticky="w", pady=1)
            tk.Label(
                rules_box,
                text=rv,
                bg=BG_INSET,
                fg=TEXT_PRIMARY,
                font=(self._mono_font, 8),
                anchor="e",
            ).grid(row=idx * 2, column=1, sticky="e", pady=1)

        # Card 3: Hotkeys + Separate Debugger Button (always visible & flush with left bottom edge)
        foot_card = tk.Frame(
            right,
            bg=BG_CARD,
            padx=14,
            pady=10,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        foot_card.grid(row=2, column=0, sticky="ew")

        hk_grid = tk.Frame(foot_card, bg=BG_CARD)
        hk_grid.pack(fill=tk.X, pady=(0, 10))
        hk_grid.columnconfigure((0, 1), weight=1)

        hotkeys = [
            ("Num7", "Başlat"),
            ("Num8", "Durdur"),
            ("Num9", "İzle / Kapat"),
            ("Num4", "Alarm Sustur"),
        ]
        for i, (key_txt, desc_txt) in enumerate(hotkeys):
            r_i, c_i = divmod(i, 2)
            item = tk.Frame(hk_grid, bg=BG_CARD)
            item.grid(row=r_i, column=c_i, sticky="w", pady=2, padx=(0 if c_i == 0 else 8, 0))
            tk.Label(
                item,
                text=key_txt,
                bg=BG_INSET,
                fg=TEXT_PRIMARY,
                font=(self._mono_font, 8, "bold"),
                padx=6,
                pady=1,
                highlightthickness=1,
                highlightbackground=BORDER_SUBTLE,
            ).pack(side=tk.LEFT, padx=(0, 6))
            tk.Label(
                item,
                text=desc_txt,
                bg=BG_CARD,
                fg=TEXT_SECONDARY,
                font=(self._ui_font, 8),
            ).pack(side=tk.LEFT)

        foot_btns = tk.Frame(foot_card, bg=BG_CARD)
        foot_btns.pack(fill=tk.X)
        foot_btns.columnconfigure(0, weight=3)
        foot_btns.columnconfigure(1, weight=1)

        self.btn_debugger = tk.Button(
            foot_btns,
            text="Canlı Debugger Penceresi",
            command=self._open_debugger,
            bg=BG_CONTROL,
            fg=TEXT_PRIMARY,
            activebackground=BG_CONTROL_ACT,
            activeforeground="#FFFFFF",
            font=(self._ui_font, 9, "bold"),
            relief=tk.FLAT,
            bd=0,
            pady=8,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=BORDER_FOCUS,
        )
        self.btn_debugger.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self._bind_hover(self.btn_debugger, BG_CONTROL, BG_CONTROL_HOV)

        self.btn_update = tk.Button(
            foot_btns,
            text="Güncelle",
            command=self._on_check_update,
            bg=BG_CONTROL,
            fg=TEXT_SECONDARY,
            activebackground=BG_CONTROL_ACT,
            activeforeground="#FFFFFF",
            font=(self._ui_font, 9, "bold"),
            relief=tk.FLAT,
            bd=0,
            pady=8,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=BORDER_FOCUS,
        )
        self.btn_update.grid(row=0, column=1, sticky="ew")
        self._bind_hover(self.btn_update, BG_CONTROL, BG_CONTROL_HOV)

    def _open_debugger(self) -> None:
        """Open (or focus) the separate Live Debugger popup window."""
        if self._dbg_win is not None and self._dbg_win.winfo_exists():
            try:
                self._dbg_win.deiconify()
                self._dbg_win.lift()
                self._dbg_win.focus_force()
            except Exception:
                pass
            return

        win = tk.Toplevel(self.root)
        # Title contains 'Alfa2 Asistan' so list_open_windows excludes it automatically
        win.title("Alfa2 Asistan — Debugger")
        win.geometry("460x600")
        win.minsize(390, 480)
        win.configure(bg=BG_APP)
        win.protocol("WM_DELETE_WINDOW", self._close_debugger)
        _apply_win11_dark_titlebar(win)
        self._dbg_win = win
        self.engine.debugger_open = True
        self._last_rendered_dbg_events = []

        dbg_col = tk.Frame(
            win,
            bg=BG_CARD,
            padx=14,
            pady=14,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        dbg_col.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        dbg_hdr = tk.Frame(dbg_col, bg=BG_CARD)
        dbg_hdr.pack(fill=tk.X, pady=(0, 10))
        tk.Label(
            dbg_hdr,
            text="Canlı Debugger",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=(self._ui_font, 11, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)

        btn_clear = tk.Button(
            dbg_hdr,
            text="Temizle",
            command=self._on_clear_debug,
            bg=BG_CONTROL,
            fg=TEXT_SECONDARY,
            activebackground=BG_CONTROL_ACT,
            activeforeground=TEXT_PRIMARY,
            font=(self._ui_font, 8, "bold"),
            relief=tk.FLAT,
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
        )
        btn_clear.pack(side=tk.RIGHT, padx=(6, 0))
        self._bind_hover(btn_clear, BG_CONTROL, BG_CONTROL_HOV)

        btn_copy = tk.Button(
            dbg_hdr,
            text="Kopyala",
            command=self._on_copy_debug,
            bg=BG_CONTROL,
            fg=TEXT_PRIMARY,
            activebackground=BG_CONTROL_ACT,
            activeforeground="#FFFFFF",
            font=(self._ui_font, 8, "bold"),
            relief=tk.FLAT,
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
        )
        btn_copy.pack(side=tk.RIGHT)
        self._bind_hover(btn_copy, BG_CONTROL, BG_CONTROL_HOV)

        kv_card = tk.Frame(
            dbg_col,
            bg=BG_INSET,
            padx=10,
            pady=9,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        kv_card.pack(fill=tk.X, pady=(0, 12))
        kv_card.columnconfigure(1, weight=1)

        self._dbg_vars = {}
        dbg_rows = [
            ("phase", "Durum"),
            ("fps_gpu", "Hız"),
            ("coords", "Konum"),
            ("hp_bar", "Hedef Canı"),
            ("ocr_target", "Hedef Adı"),
            ("motion", "Hareket"),
            ("stones", "Metin"),
            ("vitals", "Kırılan"),
            ("bot_count", "Bot Sayacı"),
        ]
        self._dbg_titles: dict[str, str] = dict(dbg_rows)
        for r_i, (key, title) in enumerate(dbg_rows):
            tk.Label(
                kv_card,
                text=f"{title}:",
                bg=BG_INSET,
                fg=TEXT_MUTED,
                font=(self._mono_font, 8, "bold"),
                anchor="w",
            ).grid(row=r_i, column=0, sticky="w", padx=(0, 8), pady=2)
            v = tk.StringVar(value="—")
            self._dbg_vars[key] = v
            val_color = "#6EE7B7" if key == "hp_bar" else ("#FCA5A5" if key == "bot_count" else TEXT_PRIMARY)
            tk.Label(
                kv_card,
                textvariable=v,
                bg=BG_INSET,
                fg=val_color,
                font=(self._mono_font, 8),
                anchor="w",
                justify=tk.LEFT,
            ).grid(row=r_i, column=1, sticky="ew", pady=2)

        tk.Label(
            dbg_col,
            text="OLAY GÜNLÜĞÜ",
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=(self._ui_font, 8, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        log_wrap = tk.Frame(
            dbg_col,
            bg=BG_INSET,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        log_wrap.pack(fill=tk.BOTH, expand=True)

        dbg_scroll = ttk.Scrollbar(log_wrap, orient=tk.VERTICAL, style="App.Vertical.TScrollbar")
        dbg_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.dbg_text = tk.Text(
            log_wrap,
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8),
            wrap=tk.WORD,
            relief=tk.FLAT,
            bd=0,
            padx=8,
            pady=8,
            spacing1=1,
            spacing3=2,
            state=tk.DISABLED,
            yscrollcommand=dbg_scroll.set,
        )
        self.dbg_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        dbg_scroll.config(command=self.dbg_text.yview)

        self.dbg_text.tag_configure("ok", foreground="#6EE7B7")
        self.dbg_text.tag_configure("warn", foreground="#FCD34D")
        self.dbg_text.tag_configure("err", foreground="#FCA5A5")
        self.dbg_text.tag_configure("info", foreground="#93C5FD")
        self.dbg_text.tag_configure("dim", foreground=TEXT_SECONDARY)

        with self.engine._dbg_lock:
            existing = list(self.engine._dbg_events[-80:])
        if existing:
            self._write_debug_events(existing)

    def _close_debugger(self) -> None:
        self.engine.debugger_open = False
        if self._dbg_win is not None:
            try:
                self._dbg_win.destroy()
            except Exception:
                pass
        self._dbg_win = None
        self._dbg_vars = {}
        self.dbg_text = None
        self._last_rendered_dbg_events = []

    def _write_debug_events(self, events: list[str]) -> None:
        if self.dbg_text is None:
            return
        self._last_rendered_dbg_events = list(events)
        self.dbg_text.configure(state=tk.NORMAL)
        self.dbg_text.delete("1.0", tk.END)
        for line in self._last_rendered_dbg_events:
            low = line.lower()
            if any(k in low for k in ("bırakıldı", "başkası", "durduruldu", "alarm")):
                tag = "err"
            elif any(k in low for k in ("kırıldı", "hasar başladı")):
                tag = "ok"
            elif any(k in low for k in ("seçildi", "görüldü", "hedef")):
                tag = "warn"
            elif any(k in low for k in ("başlatıldı", "başladı", "yürünüyor", "yürüme")):
                tag = "info"
            else:
                tag = "dim"
            self.dbg_text.insert(tk.END, line + "\n", tag)
        self.dbg_text.see(tk.END)
        self.dbg_text.configure(state=tk.DISABLED)

    def _on_clear_debug(self) -> None:
        self.engine.clear_debug_events()
        self._last_rendered_dbg_events = []
        if self.dbg_text is not None:
            self.dbg_text.configure(state=tk.NORMAL)
            self.dbg_text.delete("1.0", tk.END)
            self.dbg_text.configure(state=tk.DISABLED)

    def _on_copy_debug(self) -> None:
        titles = getattr(self, "_dbg_titles", {})
        lines = [f"{titles.get(k, k)}: {v.get()}" for k, v in self._dbg_vars.items()]
        if self._last_rendered_dbg_events:
            lines.append("--- OLAYLAR ---")
            lines.extend(self._last_rendered_dbg_events)
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(lines))
        except Exception:
            pass

    def _recenter_placeholder(self, event=None) -> None:
        w = max(1, self.preview_canvas.winfo_width())
        h = max(1, self.preview_canvas.winfo_height())
        if self._photo is None and self._placeholder_id is not None:
            if self._placeholder_title_id is not None:
                self.preview_canvas.coords(self._placeholder_title_id, w // 2, h // 2 - 14)
            self.preview_canvas.coords(self._placeholder_id, w // 2, h // 2 + 16)
        elif self._last_preview_pil is not None and self._canvas_img_id is not None and w > 40 and h > 40:
            self._draw_preview_pil(self._last_preview_pil, w, h)

    def _draw_preview_pil(self, img: Image.Image, cw: int, ch: int) -> None:
        scale = min(cw / max(1, img.width), ch / max(1, img.height))
        nw, nh = max(1, int(img.width * scale)), max(1, int(img.height * scale))
        if abs(img.width - nw) <= 2 and abs(img.height - nh) <= 2:
            fitted = img
        else:
            fitted = img.resize((nw, nh), Image.Resampling.BILINEAR)
        self._photo = ImageTk.PhotoImage(fitted)
        if self._canvas_img_id is None:
            self.preview_canvas.delete("all")
            self._placeholder_id = None
            self._placeholder_title_id = None
            self._canvas_img_id = self.preview_canvas.create_image(
                cw // 2, ch // 2, anchor=tk.CENTER, image=self._photo
            )
        else:
            self.preview_canvas.coords(self._canvas_img_id, cw // 2, ch // 2)
            self.preview_canvas.itemconfigure(self._canvas_img_id, image=self._photo)

    def _current_map_profile(self) -> str:
        cur = str(getattr(self.config, "map_profile", "sohan") or "sohan").strip().lower()
        return cur if cur in ALLOWED_MAP_PROFILES else "sohan"

    def _refresh_map_buttons(self) -> None:
        selected = self._current_map_profile()
        for prof_key, btn in self._map_buttons.items():
            if prof_key == selected:
                btn.configure(bg=ACCENT_START, fg="#FFFFFF")
            else:
                btn.configure(bg=SEG_IDLE_BG, fg=TEXT_MUTED)

    def _on_map_btn_hover(self, prof_key: str, entering: bool) -> None:
        btn = self._map_buttons.get(prof_key)
        if btn is None:
            return
        selected = self._current_map_profile()
        if prof_key == selected:
            btn.configure(bg=ACCENT_START_HOV if entering else ACCENT_START, fg="#FFFFFF")
        else:
            btn.configure(
                bg=SEG_IDLE_HOV if entering else SEG_IDLE_BG,
                fg=TEXT_PRIMARY if entering else TEXT_MUTED,
            )

    def _on_select_map_profile(self, prof_key: str) -> None:
        if prof_key not in ALLOWED_MAP_PROFILES:
            return
        if hasattr(self, "engine") and self.engine is not None:
            self.engine.set_map_profile(prof_key, save=self._persist_config)
        else:
            self.config.map_profile = prof_key
            self.config.active_models = models_for_map_profile(prof_key)
            if self._persist_config:
                try:
                    self.config.save()
                except Exception:
                    pass
        self._refresh_map_buttons()

    def _current_max_distance_int(self) -> int:
        cur = int(round(float(getattr(self.config, "max_metin_distance_m", 20.0))))
        return cur if cur in ALLOWED_MAX_DISTANCES else 20

    def _refresh_distance_buttons(self) -> None:
        selected = self._current_max_distance_int()
        for d_val, btn in self._dist_buttons.items():
            if d_val == selected:
                btn.configure(bg=ACCENT_START, fg="#FFFFFF")
            else:
                btn.configure(bg=SEG_IDLE_BG, fg=TEXT_MUTED)

    def _on_dist_btn_hover(self, d_val: int, entering: bool) -> None:
        btn = self._dist_buttons.get(d_val)
        if btn is None:
            return
        selected = self._current_max_distance_int()
        if d_val == selected:
            btn.configure(bg=ACCENT_START_HOV if entering else ACCENT_START, fg="#FFFFFF")
        else:
            btn.configure(
                bg=SEG_IDLE_HOV if entering else SEG_IDLE_BG,
                fg=TEXT_PRIMARY if entering else TEXT_MUTED,
            )

    def _on_select_max_distance(self, dist_m: int) -> None:
        if dist_m not in ALLOWED_MAX_DISTANCES:
            return
        new_val = float(dist_m)
        prev_val = float(getattr(self.config, "max_metin_distance_m", 20.0))
        self.config.max_metin_distance_m = new_val
        if hasattr(self, "engine") and self.engine is not None:
            self.engine.config.max_metin_distance_m = new_val
            if abs(new_val - prev_val) > 0.1:
                self.engine._dbg(f"Menzil sınırı: {dist_m}m")
        self._refresh_distance_buttons()
        if self._persist_config:
            try:
                self.config.save()
            except Exception:
                pass

    def _update_alarm_sound_button(self) -> None:
        if self.engine.guard.is_alarm_ringing:
            self.btn_alarm_main._normal_bg = ACCENT_ALARM_BG  # type: ignore[attr-defined]
            self.btn_alarm_main._hover_bg = "#DC2626"         # type: ignore[attr-defined]
            self.btn_alarm_main.configure(
                text="Alarmı Sustur   (Num4)", bg=ACCENT_ALARM_BG, fg="#FFFFFF"
            )
        elif self.engine.mode == "PAUSED_ALARM":
            self.btn_alarm_main._normal_bg = ACCENT_ALARM_OFF      # type: ignore[attr-defined]
            self.btn_alarm_main._hover_bg = ACCENT_ALARM_OFF_HOV   # type: ignore[attr-defined]
            self.btn_alarm_main.configure(
                text="Ses Susturuldu (Çözünce Devam)", bg=ACCENT_ALARM_OFF, fg=TEXT_PRIMARY
            )
        elif self.engine.guard.triggered:
            self.btn_alarm_main._normal_bg = ACCENT_ALARM_BG  # type: ignore[attr-defined]
            self.btn_alarm_main._hover_bg = "#DC2626"         # type: ignore[attr-defined]
            self.btn_alarm_main.configure(
                text="Alarmı Sustur   (Num4)", bg=ACCENT_ALARM_BG, fg="#FFFFFF"
            )
        elif self.config.alarm_sound_enabled:
            self.btn_alarm_main._normal_bg = ACCENT_ALARM_ON      # type: ignore[attr-defined]
            self.btn_alarm_main._hover_bg = ACCENT_ALARM_ON_HOV   # type: ignore[attr-defined]
            self.btn_alarm_main.configure(
                text="Alarm Sesi: Açık   (Num4 Sustur)", bg=ACCENT_ALARM_ON, fg="#ECFDF5"
            )
        else:
            self.btn_alarm_main._normal_bg = ACCENT_ALARM_OFF      # type: ignore[attr-defined]
            self.btn_alarm_main._hover_bg = ACCENT_ALARM_OFF_HOV   # type: ignore[attr-defined]
            self.btn_alarm_main.configure(
                text="Alarm Sesi: Kapalı", bg=ACCENT_ALARM_OFF, fg=TEXT_SECONDARY
            )

    def _on_alarm_main_click(self) -> None:
        if self.engine.guard.triggered or self.engine.guard.is_alarm_ringing or self.engine.mode == "PAUSED_ALARM":
            self._on_silence_alarm()
        else:
            self._on_toggle_alarm_sound()

    def _refresh_windows(self, initial: bool = False) -> None:
        all_wins = list_open_windows(exclude_hwnd=self._gui_root_hwnd())
        # Strictly list ONLY windows whose title contains 'alfa' (case-insensitive)
        self._windows = [w for w in all_wins if "alfa" in w.title.lower()]
        labels = [f"{w.title[:44]} ({w.width}x{w.height})" for w in self._windows]
        self.win_combo["values"] = labels
        if not labels:
            self.window_var.set("")
            self.engine.set_target_hwnd(None)
            return

        chosen_idx = choose_best_window_index(self._windows, self.config.window_title_hint or "Alfa2")
        if initial or self.window_var.get() not in labels:
            self.win_combo.current(chosen_idx)
            self._on_window_selected()

    def _on_window_selected(self) -> None:
        idx = self.win_combo.current()
        if 0 <= idx < len(self._windows):
            win = self._windows[idx]
            self.engine.set_target_hwnd(win.hwnd)

    def _update_transport_buttons(self, mode: str) -> None:
        if hasattr(self, "btn_farm_toggle"):
            if mode == "FARMING":
                self.btn_farm_toggle._normal_bg = ACCENT_STOP      # type: ignore[attr-defined]
                self.btn_farm_toggle._hover_bg = ACCENT_STOP_HOV   # type: ignore[attr-defined]
                self.btn_farm_toggle.configure(
                    text="Durdur   (Num8)",
                    bg=ACCENT_STOP,
                    activebackground=ACCENT_STOP_ACT,
                )
            else:
                self.btn_farm_toggle._normal_bg = ACCENT_START     # type: ignore[attr-defined]
                self.btn_farm_toggle._hover_bg = ACCENT_START_HOV  # type: ignore[attr-defined]
                self.btn_farm_toggle.configure(
                    text="Başlat   (Num7)",
                    bg=ACCENT_START,
                    activebackground=ACCENT_START_ACT,
                )
        if hasattr(self, "btn_watch"):
            if mode == "WATCH_ONLY":
                self.btn_watch._normal_bg = ACCENT_WATCH_STOP      # type: ignore[attr-defined]
                self.btn_watch._hover_bg = ACCENT_WATCH_STOP_HOV   # type: ignore[attr-defined]
                self.btn_watch.configure(
                    text="İzlemeyi Durdur   (Num9)",
                    bg=ACCENT_WATCH_STOP,
                    activebackground=ACCENT_WATCH_STOP_ACT,
                )
            else:
                self.btn_watch._normal_bg = ACCENT_WATCH           # type: ignore[attr-defined]
                self.btn_watch._hover_bg = ACCENT_WATCH_HOV        # type: ignore[attr-defined]
                self.btn_watch.configure(
                    text="İzle   (Num9)",
                    bg=ACCENT_WATCH,
                    activebackground=ACCENT_WATCH_ACT,
                )

    def _on_start(self) -> None:
        if (
            self.win_combo.current() < 0
            or self.engine.target_hwnd is None
            or self.engine.target_hwnd == self._gui_root_hwnd()
        ):
            self._refresh_windows(initial=True)
        self._on_window_selected()
        self.engine.start_farming(bring_front=True)
        self._update_transport_buttons(self.engine.mode)

    def _on_stop(self, reason: Optional[str] = None) -> None:
        if reason:
            self.engine.stop(reason=reason)
        else:
            self.engine.stop()
        self._update_transport_buttons(self.engine.mode)

    def _on_toggle_farm(self) -> None:
        if self.engine.mode == "FARMING":
            self._on_stop()
        else:
            self._on_start()

    def _on_watch(self) -> None:
        if (
            self.win_combo.current() < 0
            or self.engine.target_hwnd is None
            or self.engine.target_hwnd == self._gui_root_hwnd()
        ):
            self._refresh_windows(initial=True)
        self._on_window_selected()
        self.engine.start_watch_only()
        self._update_transport_buttons(self.engine.mode)

    def _on_toggle_watch(self) -> None:
        if self.engine.mode == "WATCH_ONLY":
            self._on_stop(reason="İzleme durduruldu (Num9 ile tekrar başlatabilirsiniz).")
        else:
            self._on_watch()

    def _on_silence_alarm(self) -> None:
        self.engine.silence_alarm()
        self._last_banner_key = ("", "", False)
        self._update_banner(self.engine.mode, self.engine.sub_state)
        self._update_alarm_sound_button()

    def _on_toggle_alarm_sound(self) -> None:
        self.config.alarm_sound_enabled = not self.config.alarm_sound_enabled
        self.config.save()
        if not self.config.alarm_sound_enabled:
            self.engine.guard.acknowledge_and_reset(snooze_sec=0.0)
        self._update_alarm_sound_button()

    def _on_test_alarm(self) -> None:
        self.engine.guard.play_test_beep()

    def _on_check_update(self) -> None:
        """Open a modern dark-graphite modal dialog for zero-CMD update check & install."""
        existing = getattr(self, "_upd_win", None)
        if existing is not None and existing.winfo_exists():
            try:
                existing.deiconify()
                existing.lift()
                existing.focus_force()
            except Exception:
                pass
            return

        local_ver = get_local_version()
        win = tk.Toplevel(self.root)
        win.title("Alfa2 Asistan — Güncelleme")
        win.configure(bg=BG_APP)
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        w_dlg, h_dlg = 440, 236
        self.root.update_idletasks()
        px = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w_dlg) // 2)
        py = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - h_dlg) // 2)
        win.geometry(f"{w_dlg}x{h_dlg}+{px}+{py}")
        _apply_win11_dark_titlebar(win)
        self._upd_win = win

        cancel_ev = threading.Event()
        st: dict[str, object] = {
            "phase": "ask_check",  # ask_check | checking | up_to_date | available | downloading | error
            "pct": 0.0,
            "indet_pos": 0.0,
            "info": None,
            "detail": "",
            "closed": False,
        }

        def _close_dlg() -> None:
            st["closed"] = True
            cancel_ev.set()
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
            self._upd_win = None

        win.protocol("WM_DELETE_WINDOW", _close_dlg)

        card = tk.Frame(
            win,
            bg=BG_CARD,
            padx=18,
            pady=16,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        card.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        # Header: Badge + Version pill
        hdr = tk.Frame(card, bg=BG_CARD)
        hdr.pack(fill=tk.X, pady=(0, 8))

        pill = tk.Label(
            hdr,
            text="GÜNCELLEME",
            bg=PILL_WATCH_BG,
            fg=PILL_WATCH_FG,
            font=(self._ui_font, 8, "bold"),
            padx=8,
            pady=2,
        )
        pill.pack(side=tk.LEFT)

        ver_pill = tk.Label(
            hdr,
            text=f"v{local_ver}",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._mono_font, 8, "bold"),
            padx=8,
            pady=2,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        ver_pill.pack(side=tk.RIGHT)

        title_lbl = tk.Label(
            card,
            text="Güncelleme kontrol edilsin mi?",
            bg=BG_CARD,
            fg=TEXT_PRIMARY,
            font=(self._ui_font, 11, "bold"),
            anchor="w",
        )
        title_lbl.pack(fill=tk.X, pady=(2, 4))

        body_box = tk.Frame(
            card,
            bg=BG_INSET,
            padx=11,
            pady=9,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        body_box.pack(fill=tk.BOTH, expand=True, pady=(2, 10))

        body_lbl = tk.Label(
            body_box,
            text="Sunucuda yeni sürüm olup olmadığı kontrol edilecek.\nAyarlarınız (config.json), haritalarınız ve modelleriniz korunur.",
            bg=BG_INSET,
            fg=TEXT_SECONDARY,
            font=(self._ui_font, 9),
            justify=tk.LEFT,
            anchor="nw",
            wraplength=365,
        )
        body_lbl.pack(fill=tk.BOTH, expand=True)

        # Progress row (hidden until checking / downloading)
        prog_row = tk.Frame(card, bg=BG_CARD)
        bar_canvas = tk.Canvas(
            prog_row,
            height=10,
            bg=SEG_TRACK_BG,
            highlightthickness=1,
            highlightbackground=BORDER_FOCUS,
        )
        bar_canvas.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        bar_rect = bar_canvas.create_rectangle(0, 0, 0, 12, fill=ACCENT_START, outline="")

        pct_lbl = tk.Label(
            prog_row,
            text="%0",
            bg=BG_INSET,
            fg=PILL_RUN_FG,
            font=(self._mono_font, 8, "bold"),
            width=5,
            pady=1,
            highlightthickness=1,
            highlightbackground=BORDER_SUBTLE,
        )
        pct_lbl.pack(side=tk.RIGHT)

        # Footer action buttons
        btn_row = tk.Frame(card, bg=BG_CARD)
        btn_row.pack(fill=tk.X)

        btn_secondary = tk.Button(
            btn_row,
            text="Vazgeç",
            command=_close_dlg,
            bg=BG_CONTROL,
            fg=TEXT_SECONDARY,
            activebackground=BG_CONTROL_ACT,
            activeforeground=TEXT_PRIMARY,
            font=(self._ui_font, 9, "bold"),
            relief=tk.FLAT,
            bd=0,
            padx=14,
            pady=6,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=BORDER_FOCUS,
        )
        self._bind_hover(btn_secondary, BG_CONTROL, BG_CONTROL_HOV)

        btn_primary = tk.Button(
            btn_row,
            text="Evet, Kontrol Et",
            bg=ACCENT_START,
            fg="#FFFFFF",
            activebackground=ACCENT_START_ACT,
            activeforeground="#FFFFFF",
            font=(self._ui_font, 9, "bold"),
            relief=tk.FLAT,
            bd=0,
            padx=16,
            pady=6,
            cursor="hand2",
        )
        self._bind_hover(btn_primary, ACCENT_START, ACCENT_START_HOV)

        def _set_buttons(sec_txt: Optional[str], sec_cmd, pri_txt: Optional[str], pri_cmd) -> None:
            btn_secondary.pack_forget()
            btn_primary.pack_forget()
            if pri_txt:
                btn_primary.configure(text=pri_txt, command=pri_cmd)
                btn_primary.pack(side=tk.RIGHT)
            if sec_txt:
                btn_secondary.configure(text=sec_txt, command=sec_cmd)
                btn_secondary.pack(side=tk.RIGHT, padx=(0, 8) if pri_txt else (0, 0))

        def _animate_bar() -> None:
            if st["closed"] or not win.winfo_exists():
                return
            phase = st["phase"]
            bw = max(1, bar_canvas.winfo_width() or 320)
            if phase == "checking":
                pos = (float(st["indet_pos"]) + 0.045) % 1.35
                st["indet_pos"] = pos
                x1 = int(round((pos - 0.35) * bw))
                x2 = int(round(pos * bw))
                bar_canvas.coords(bar_rect, max(0, x1), 0, min(bw, x2), 12)
                pct_lbl.configure(text="···", fg=PILL_WATCH_FG)
                bar_canvas.itemconfigure(bar_rect, fill=ACCENT_WATCH)
                win.after(40, _animate_bar)
            elif phase == "downloading":
                p = max(0.0, min(100.0, float(st["pct"])))
                bar_canvas.coords(bar_rect, 0, 0, int(round(bw * (p / 100.0))), 12)
                bar_canvas.itemconfigure(bar_rect, fill=ACCENT_START)
                pct_lbl.configure(text=f"%{int(round(p))}", fg=PILL_RUN_FG)
                if st["detail"]:
                    body_lbl.configure(text=str(st["detail"]))
                win.after(40, _animate_bar)

        def _show_check_result(res: UpdateCheckResult) -> None:
            if st["closed"] or not win.winfo_exists():
                return
            prog_row.pack_forget()
            if not res.ok:
                st["phase"] = "error"
                pill.configure(text="HATA", bg=PILL_ALARM_BG, fg=PILL_ALARM_FG)
                title_lbl.configure(text="Güncelleme kontrol edilemedi", fg="#FCA5A5")
                body_lbl.configure(text=res.error or "Bilinmeyen bağlantı hatası.")
                _set_buttons("Kapat", _close_dlg, "Tekrar Dene", _start_check)
                return

            if not res.update_available:
                st["phase"] = "up_to_date"
                pill.configure(text="GÜNCEL", bg=PILL_RUN_BG, fg=PILL_RUN_FG)
                title_lbl.configure(text="Uygulama zaten güncel", fg=TEXT_PRIMARY)
                body_lbl.configure(
                    text=f"Mevcut sürüm: v{res.local_version}\nYeni bir güncelleme bulunamadı."
                )
                _set_buttons(None, None, "Tamam", _close_dlg)
                return

            st["phase"] = "available"
            st["info"] = res
            pill.configure(text="YENİ SÜRÜM", bg=PILL_RUN_BG, fg=PILL_RUN_FG)
            ver_pill.configure(text=f"v{res.local_version} → v{res.remote_version}", fg=PILL_RUN_FG)
            title_lbl.configure(text=f"Yeni güncelleme bulundu (v{res.remote_version})", fg=TEXT_PRIMARY)
            notes_txt = f"Değişiklikler: {res.notes}\n\n" if res.notes else ""
            body_lbl.configure(
                text=f"{notes_txt}Yeni sürüm indirilsin ve yüklensin mi? Uygulama kısa süreliğine kapanıp otomatik olarak yeniden açılacak."
            )
            _set_buttons("Sonra", _close_dlg, "Evet, Yükle", _start_install)

        def _start_check() -> None:
            if st["closed"]:
                return
            cancel_ev.clear()
            st["phase"] = "checking"
            st["indet_pos"] = 0.0
            pill.configure(text="KONTROL", bg=PILL_WATCH_BG, fg=PILL_WATCH_FG)
            title_lbl.configure(text="Güncellemeler kontrol ediliyor...", fg=TEXT_PRIMARY)
            body_lbl.configure(text="En son sürüm bilgisi sunucudan alınıyor, lütfen bekleyin.")
            prog_row.pack(fill=tk.X, pady=(0, 10), before=btn_row)
            _set_buttons("İptal", _close_dlg, None, None)
            _animate_bar()

            def _worker() -> None:
                res = check_remote_update()
                if not st["closed"] and win.winfo_exists():
                    win.after(0, lambda r=res: _show_check_result(r))

            threading.Thread(target=_worker, daemon=True).start()

        def _start_install() -> None:
            info = st.get("info")
            if not isinstance(info, UpdateCheckResult) or st["closed"]:
                return
            cancel_ev.clear()
            st["phase"] = "downloading"
            st["pct"] = 2.0
            st["detail"] = "İndirme başlatılıyor..."
            pill.configure(text="YÜKLENİYOR", bg=PILL_RUN_BG, fg=PILL_RUN_FG)
            title_lbl.configure(text=f"v{info.remote_version} indiriliyor ve hazırlanıyor...", fg=TEXT_PRIMARY)
            body_lbl.configure(text="Güncelleme paketi indiriliyor...")
            prog_row.pack(fill=tk.X, pady=(0, 10), before=btn_row)
            _set_buttons("İptal", _close_dlg, None, None)
            _animate_bar()

            def _on_prog(pct: float, msg: str) -> None:
                st["pct"] = pct
                st["detail"] = msg

            def _worker() -> None:
                try:
                    helper_script, plan_path = download_and_stage_patch(
                        info, on_progress=_on_prog, cancel_event=cancel_ev
                    )
                    if cancel_ev.is_set() or st["closed"]:
                        return

                    def _handoff() -> None:
                        st["closed"] = True
                        try:
                            launch_staged_apply_ui(helper_script, plan_path)
                        except Exception as exc:
                            st["closed"] = False
                            st["phase"] = "error"
                            prog_row.pack_forget()
                            pill.configure(text="HATA", bg=PILL_ALARM_BG, fg=PILL_ALARM_FG)
                            title_lbl.configure(text="Güncelleme başlatılamadı", fg="#FCA5A5")
                            body_lbl.configure(text=str(exc))
                            _set_buttons("Kapat", _close_dlg, "Tekrar Dene", _start_install)
                            return
                        try:
                            win.destroy()
                        except Exception:
                            pass
                        self._upd_win = None
                        self._on_close()

                    if win.winfo_exists():
                        win.after(0, _handoff)
                except InterruptedError:
                    return
                except Exception as exc:
                    if not st["closed"] and win.winfo_exists():
                        err_msg = str(exc)

                        def _show_err() -> None:
                            st["phase"] = "error"
                            prog_row.pack_forget()
                            pill.configure(text="HATA", bg=PILL_ALARM_BG, fg=PILL_ALARM_FG)
                            title_lbl.configure(text="Güncelleme indirilemedi", fg="#FCA5A5")
                            body_lbl.configure(text=err_msg)
                            _set_buttons("Kapat", _close_dlg, "Tekrar Dene", _start_install)

                        win.after(0, _show_err)

            threading.Thread(target=_worker, daemon=True).start()

        _set_buttons("Vazgeç", _close_dlg, "Evet, Kontrol Et", _start_check)

    def _enqueue_snapshot(self, snap: EngineSnapshot) -> None:
        try:
            self._snap_queue.put_nowait(snap)
        except queue.Full:
            try:
                self._snap_queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._snap_queue.put_nowait(snap)
            except queue.Full:
                pass

    def _is_occluded_by_game(self) -> bool:
        """Return True if our GUI window is completely covered behind the active foreground game window."""
        if self.engine.mode != "FARMING":
            return False
        target_hwnd = self.engine.target_hwnd
        gui_hwnd = self._gui_root_hwnd()
        if not target_hwnd or not gui_hwnd or not is_window_foreground(target_hwnd):
            return False
        try:
            gr = wintypes.RECT()
            tr = wintypes.RECT()
            if not _user32.GetWindowRect(gui_hwnd, ctypes.byref(gr)):
                return False
            if not _user32.GetWindowRect(target_hwnd, ctypes.byref(tr)):
                return False
            return gr.left >= tr.left and gr.top >= tr.top and gr.right <= tr.right and gr.bottom <= tr.bottom
        except Exception:
            return False

    def _poll_ui(self) -> None:
        if self._closed:
            return
        try:
            is_visible = (self.root.state() != "iconic") and not self._is_occluded_by_game()
            self.engine.preview_needed = is_visible
            if is_visible:
                cw = self.preview_canvas.winfo_width()
                ch = self.preview_canvas.winfo_height()
                if cw >= 160 and ch >= 90:
                    self.engine.preview_fit_aspect = True
                    self.engine.preview_size = (min(640, cw), min(360, ch))
        except Exception:
            pass

        latest: Optional[EngineSnapshot] = None
        while True:
            try:
                latest = self._snap_queue.get_nowait()
            except queue.Empty:
                break

        if latest is not None:
            self._render_snapshot(latest)
        elif self.engine.guard.triggered or self.engine.mode == "PAUSED_ALARM":
            self._update_banner("PAUSED_ALARM", self.engine.guard.trigger_reason or "Uyarı algılandı!")

        self.root.after(60, self._poll_ui)

    def _update_banner(self, mode: str, detail: str) -> None:
        if mode == "PAUSED_ALARM":
            ringing = self.engine.guard.is_alarm_ringing
            if ringing:
                self._alarm_blink = not self._alarm_blink
                bg = ACCENT_ALARM_BG if self._alarm_blink else ACCENT_ALARM_DIM
                msg = f"{detail[:55]}  —  Sustur: Num4"
                pill_txt = "ALARM"
            else:
                self._alarm_blink = False
                bg = ACCENT_ALARM_DIM
                msg = "Ses susturuldu — çözünce otomatik devam eder (İptal: Num8)"
                pill_txt = "BEKLİYOR"
            key = (mode, msg, ringing, self._alarm_blink)
            if key == self._last_banner_key:
                return
            self._last_banner_key = key
            self.banner_frame.configure(bg=bg, highlightbackground="#FCA5A5")
            self.status_dot.configure(bg=bg)
            self.status_dot.itemconfigure(self._status_dot_oval, fill="#FFFFFF")
            self.mode_pill.configure(text=pill_txt, bg=PILL_ALARM_BG, fg=PILL_ALARM_FG)
            self.banner_label.configure(bg=bg, fg="#FFFFFF", text=msg)
            self._update_transport_buttons(mode)
            self._update_alarm_sound_button()
            return

        key = (mode, detail, self.config.alarm_sound_enabled)
        if key == self._last_banner_key:
            return
        self._last_banner_key = key

        self.banner_frame.configure(bg=BG_CARD, highlightbackground=BORDER_SUBTLE)
        self.status_dot.configure(bg=BG_CARD)
        if mode == "FARMING":
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_RUN)
            self.mode_pill.configure(text="ÇALIŞIYOR", bg=PILL_RUN_BG, fg=PILL_RUN_FG)
            self.banner_label.configure(bg=BG_CARD, fg=TEXT_PRIMARY, text=detail)
        elif mode == "WATCH_ONLY":
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_WATCH)
            self.mode_pill.configure(text="İZLEME", bg=PILL_WATCH_BG, fg=PILL_WATCH_FG)
            self.banner_label.configure(bg=BG_CARD, fg=TEXT_PRIMARY, text=detail)
        else:
            self.status_dot.itemconfigure(self._status_dot_oval, fill=DOT_IDLE)
            self.mode_pill.configure(text="HAZIR", bg=PILL_IDLE_BG, fg=TEXT_SECONDARY)
            self.banner_label.configure(
                bg=BG_CARD,
                fg=TEXT_SECONDARY,
                text="Sistem hazır — pencere seçip Başlat (Num7) veya İzle (Num9) ile devam edin",
            )
        self._update_transport_buttons(mode)
        self._update_alarm_sound_button()

    def _render_snapshot(self, snap: EngineSnapshot) -> None:
        mode = "PAUSED_ALARM" if snap.alarm_triggered else snap.mode
        detail = snap.alarm_reason if snap.alarm_triggered else snap.sub_state
        self._update_banner(mode, detail)

        coord_str = f"{snap.player_coords[0]}, {snap.player_coords[1]}" if snap.player_coords else "—"
        fps_str = f"{snap.fps:.1f}" if snap.fps > 0 else "—"
        elapsed_str = self.engine.stats.elapsed_hhmm()
        stones_str = self.engine.stats.stones_text_per_min()
        self._t_state_var.set(snap.sub_state[:24])
        self._t_elapsed_var.set(elapsed_str)
        self._t_stones_var.set(stones_str)
        self._t_coord_var.set(coord_str)
        self._t_fps_var.set(fps_str)
        self.telemetry_var.set(
            f"Durum: {snap.sub_state}  •  Süre: {elapsed_str}  •  Kırılan: {stones_str}  •  Konum: {coord_str}  •  FPS: {fps_str}"
        )

        # Update separate Live Debugger popup ONLY while it is open
        if self._dbg_win is not None and self._dbg_win.winfo_exists():
            if snap.debug_info:
                for k, var in self._dbg_vars.items():
                    if k in snap.debug_info:
                        var.set(snap.debug_info[k])
            if snap.debug_events != self._last_rendered_dbg_events:
                self._write_debug_events(snap.debug_events)

        if snap.annotated_bgr is not None and snap.annotated_bgr.size > 0:
            cw = max(160, self.preview_canvas.winfo_width() or 640)
            ch = max(90, self.preview_canvas.winfo_height() or 360)
            rgb = cv2.cvtColor(snap.annotated_bgr, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb)
            self._last_preview_pil = img
            self._draw_preview_pil(img, cw, ch)

    def _poll_hotkeys(self) -> None:
        if self._closed:
            return
        if not has_modifier_pressed():
            start_now = is_key_pressed(self.config.hotkey_start_resume)
            stop_now = is_key_pressed(self.config.hotkey_pause_stop)
            silence_key = getattr(self.config, "hotkey_silence_alarm", "numpad4")
            watch_key = self.config.hotkey_watch_only
            silence_now = is_key_pressed(silence_key)
            watch_now = is_key_pressed(watch_key)
            same_key = silence_key.strip().lower() == watch_key.strip().lower()
            alarm_active = (
                self.engine.guard.triggered
                or self.engine.guard.is_alarm_ringing
                or self.engine.mode == "PAUSED_ALARM"
            )

            if start_now and not self._hotkey_prev["start"]:
                if self.engine.mode != "FARMING":
                    self._on_start()
            if stop_now and not self._hotkey_prev["stop"]:
                self._on_stop()
            if same_key:
                if watch_now and not self._hotkey_prev["watch"]:
                    if alarm_active:
                        self._on_silence_alarm()
                    else:
                        self._on_toggle_watch()
            else:
                if silence_now and not self._hotkey_prev["silence"]:
                    self._on_silence_alarm()
                if watch_now and not self._hotkey_prev["watch"]:
                    self._on_toggle_watch()

            self._hotkey_prev["start"] = start_now
            self._hotkey_prev["stop"] = stop_now
            self._hotkey_prev["silence"] = silence_now
            self._hotkey_prev["watch"] = watch_now
        self.root.after(70, self._poll_hotkeys)

    def _on_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._close_debugger()
        try:
            self.config.save()
        except Exception:
            pass
        try:
            self.engine.shutdown()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
