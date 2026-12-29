"""Core Metin-only engine & state machine: IDLE, WATCH_ONLY, FARMING, and PAUSED_ALARM."""
from __future__ import annotations

import ctypes
import logging
import math
import random
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

import cv2
import numpy as np

from .bot_check_guard import BotCheckGuard, classify_target_panel_name, parse_target_panel_hp_pct
from .config import AppConfig, MAP_PROFILE_LABELS, models_for_map_profile
from .detectors import (
    Detection,
    MotionTracker,
    MultiModelDetector,
    TargetPanelTracker,
    TargetStatus,
    detect_right_inventory_left_x,
    is_in_blocked_hud,
)
from .input_controller import FailsafeTriggered, InputController
from .navigator import MapNavigator, Stone3DEstimate, estimate_stone_3d
from .window_capture import AsyncFrameGrabber, CapturedFrame, WindowCapture, bring_window_to_front, is_window_foreground

logger = logging.getLogger("alfa2_vision")


@dataclass
class SessionStats:
    active_farm_sec: float = 0.0
    stones_broken: int = 0
    total_stone_kill_sec: float = 0.0
    bot_check_count: int = 0

    def reset(self) -> None:
        self.active_farm_sec = 0.0
        self.stones_broken = 0
        self.total_stone_kill_sec = 0.0
        self.bot_check_count = 0

    def elapsed_hhmm(self) -> str:
        total_min = int(max(0.0, self.active_farm_sec)) // 60
        return f"{total_min // 60:02d}:{total_min % 60:02d}"

    def stones_per_min(self) -> float:
        if self.active_farm_sec >= 10.0 and self.stones_broken > 0:
            return self.stones_broken / (self.active_farm_sec / 60.0)
        return 0.0

    def stones_text_per_min(self) -> str:
        return f"{self.stones_broken} (dk'da {self.stones_per_min():.1f} tane)"

    def summary_text(self) -> str:
        hours = max(self.active_farm_sec / 3600.0, 1e-6)
        rate = int(round(self.stones_broken / hours)) if self.active_farm_sec >= 10.0 and self.stones_broken > 0 else 0
        avg_s = (self.total_stone_kill_sec / self.stones_broken) if self.stones_broken > 0 else 0.0
        return f"Taş: {self.stones_broken} ({rate}/sa | Ort {avg_s:.1f}sn)"


@dataclass
class EngineSnapshot:
    mode: str  # IDLE | WATCH_ONLY | FARMING | PAUSED_ALARM
    sub_state: str
    fps: float
    infer_ms: float
    detections_count: int
    hp_bar_visible: bool
    alarm_triggered: bool
    alarm_reason: str
    status_text: str
    annotated_bgr: Optional[np.ndarray]
    raw_bgr: Optional[np.ndarray]
    player_coords: Optional[tuple[int, int]] = None
    nav_walkable_cells: int = 0
    nav_blocked_cells: int = 0
    stats_text: str = ""
    debug_info: dict[str, str] = field(default_factory=dict)
    debug_events: list[str] = field(default_factory=list)


class BotEngine:
    """Runs background Metin-only vision & state machine loop cleanly decoupled from Tkinter GUI."""

    def __init__(
        self,
        config: AppConfig,
        on_snapshot: Optional[Callable[[EngineSnapshot], None]] = None,
    ) -> None:
        self.config = config
        self.on_snapshot = on_snapshot

        self.capture = WindowCapture()
        self.grabber = AsyncFrameGrabber(self.capture)
        self.detector = MultiModelDetector(config)
        self.hp_detector = TargetPanelTracker()
        self.motion_tracker = MotionTracker()
        self.navigator = MapNavigator(config)
        self.stats = SessionStats()
        self.guard = BotCheckGuard(config)
        self.input = InputController()
        self.guard.set_on_alarm(self.input.abort_event.set)

        self._lock = threading.Lock()
        self.mode: str = "IDLE"
        self.sub_state: str = "Hazır"
        self.status_text: str = "Beklemede (Num7: Başlat | Num8: Durdur | Num9: İzle / Kapat | Num4: Alarm Sustur)"
        self.target_hwnd: Optional[int] = None
        self.gui_hwnd: Optional[int] = None
        self.last_raw_frame: Optional[np.ndarray] = None

        self._stop_flag = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # Metin farming state variables
        self._farm_state = "SEARCHING"
        self._attack_start_ts = 0.0
        self._hit_start_ts = 0.0
        self._arrived = False
        self._still_since_ts = 0.0
        self._reclicked_close = False
        self._reclick_count = 0
        self._combat_quiet_since_ts = 0.0
        self._click_dist_px = 0.0
        self._target_pos: Optional[tuple[int, int]] = None
        self._target_est: Optional[Stone3DEstimate] = None
        self._target_world_xy: Optional[tuple[int, int]] = None
        self._active_screen_alpha: float = 0.0
        self._target_name_checked: bool = False
        self._target_name_verified_metin: bool = False
        self._target_name_retries: int = 0
        self._search_wait_frames: int = 0
        self._brake_retries: int = 0
        self._ever_seen_hp_panel: bool = False
        self._abandoned_panel_ignore_until: float = 0.0
        self._hp_stall_start_ts: float = 0.0
        self._hp_stall_initial_pct: Optional[float] = None
        self._hp_stall_min_pct: Optional[float] = None
        self._hp_lost_ts = 0.0
        self._roam_rotations = 0
        self._roam_dir = "e"
        self._walk_tick_sec: float = 0.20
        self._walk_stuck_timeout_sec: float = 1.2
        # Auto-resume after manual bot-check solve (never interacts with verification dialogs)
        self._alarm_prev_mode: str = "IDLE"
        self._alarm_clear_since_ts: float = 0.0
        self._alarm_last_watch_ts: float = 0.0
        self._alarm_auto_resume_sec: float = 3.0
        self._alarm_watch_interval_sec: float = 0.8

        # Live Debugger state & event timeline
        self._dbg_lock = threading.Lock()
        self._dbg_events: list[str] = []
        self._dbg_last_msg: str = ""
        self._dbg_last_msg_ts: float = 0.0
        self._dbg_last_ocr: str = "—"
        self._dbg_last_status: TargetStatus = TargetStatus()
        self._dbg_world_scroll: bool = False
        self._dbg_center_combat: bool = False
        self._dbg_first_dmg_logged: bool = False
        self._dbg_watch_panel_open: bool = False
        self._dbg_watch_last_stone_ts: float = 0.0
        self._dbg_watch_last_count: int = 0
        self.debugger_open: bool = False

        self.preview_needed: bool = True
        self.preview_size: tuple[int, int] = (640, 360)
        self.preview_fit_aspect: bool = False
        self._last_preview_emit_ts: float = 0.0
        self._last_nav_pose_ts: float = 0.0

    def set_target_hwnd(self, hwnd: Optional[int]) -> None:
        with self._lock:
            self.target_hwnd = hwnd
        self.grabber.set_target_hwnd(hwnd)

    def set_gui_hwnd(self, hwnd: Optional[int]) -> None:
        with self._lock:
            self.gui_hwnd = hwnd

    def _gui_overlaps_center(self, captured: CapturedFrame) -> bool:
        """Return True if our own GUI window overlaps the center verification area of the game window."""
        hwnd = self.gui_hwnd
        if not hwnd:
            return False
        try:
            u32 = ctypes.windll.user32
            if not u32.IsWindowVisible(hwnd) or u32.IsIconic(hwnd):
                return False
            rect = wintypes.RECT()
            if not u32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return False
            cx1, cy1 = captured.frame_to_screen(int(captured.width * 0.30), int(captured.height * 0.25))
            cx2, cy2 = captured.frame_to_screen(int(captured.width * 0.70), int(captured.height * 0.75))
            return not (rect.right <= cx1 or rect.left >= cx2 or rect.bottom <= cy1 or rect.top >= cy2)
        except Exception:
            return False

    def _safe_frame_click(
        self,
        captured: CapturedFrame,
        fx: int,
        fy: int,
        jitter_px: int = 2,
        clicks: int = 2,
        fast: bool = True,
    ) -> bool:
        """Click frame-space point (fx, fy) strictly blocked from ALL non-clickable Alfa2 HUD/Envanter zones."""
        if self.guard.triggered or self.mode == "PAUSED_ALARM":
            return False
        inv_left = detect_right_inventory_left_x(captured.bgr)
        if is_in_blocked_hud(int(fx), int(fy), captured.width, captured.height, inv_left=inv_left):
            logger.warning("Blocked click inside HUD zone: (%d, %d) on %dx%d (inv=%s)", fx, fy, captured.width, captured.height, inv_left)
            return False
        sx, sy = captured.frame_to_screen(int(fx), int(fy))
        self.input.left_click(sx, sy, captured.hwnd, jitter_px=jitter_px, clicks=clicks, fast=fast)
        return True

    def _dbg(self, msg: str) -> None:
        """Append a clean timestamped Turkish event line to the live GUI debugger (deduplicated within 1.5s)."""
        now = time.time()
        with self._dbg_lock:
            if msg == self._dbg_last_msg and (now - self._dbg_last_msg_ts) < 1.5:
                return
            self._dbg_last_msg = msg
            self._dbg_last_msg_ts = now
            stamp = datetime.now().strftime("%H:%M:%S")
            self._dbg_events.append(f"[{stamp}] {msg}")
            if len(self._dbg_events) > 150:
                self._dbg_events = self._dbg_events[-150:]

    def clear_debug_events(self) -> None:
        with self._dbg_lock:
            self._dbg_events.clear()
            self._dbg_last_msg = ""

    def _is_game_center_visible(self, captured: CapturedFrame) -> bool:
        """Return True only if the game window's center is NOT physically covered by Terminal/Browser/GUI."""
        if captured.hwnd is None:
            return True
        if is_window_foreground(captured.hwnd):
            return True
        if self._gui_overlaps_center(captured):
            return False
        try:
            u32 = ctypes.windll.user32
            target_root = int(u32.GetAncestor(captured.hwnd, 2)) or int(captured.hwnd)
            for rx, ry in ((0.50, 0.45), (0.42, 0.45), (0.58, 0.45)):
                sx, sy = captured.frame_to_screen(int(captured.width * rx), int(captured.height * ry))
                pt_hwnd = int(u32.WindowFromPoint(wintypes.POINT(int(sx), int(sy))))
                if not pt_hwnd:
                    return False
                pt_root = int(u32.GetAncestor(pt_hwnd, 2)) or pt_hwnd
                if pt_root != target_root:
                    return False
            return True
        except Exception:
            return False

    def _should_check_alarm(self, captured: CapturedFrame) -> bool:
        """Run bot-check watcher only when Alfa2's center is actually visible (never reads covering windows like Terminal)."""
        return self._is_game_center_visible(captured)

    def set_map_profile(self, profile: str, save: bool = True) -> None:
        """Live thread-safe switch between Genel, Sohan, and Kizil Orman map profiles."""
        prof = (profile or "").strip().lower()
        if prof not in MAP_PROFILE_LABELS:
            prof = "sohan"
        models = models_for_map_profile(prof)
        self.config.map_profile = prof
        self.config.active_models = models
        self.detector.sync_models(models)
        self.detector.clear_blacklist()
        self.detector.reset_temporal_tracker()
        label = MAP_PROFILE_LABELS.get(prof, prof)
        self._dbg(f"Harita profili: {label}")
        if save:
            try:
                self.config.save()
            except Exception:
                pass

    def start_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_flag.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    @staticmethod
    def _verdict_label(verdict: str) -> str:
        if verdict == "METIN":
            return "Metin"
        if verdict == "NON_METIN":
            return "Canavar / başka"
        return "Bilinmiyor"

    def _format_target_name(self, verdict: str, raw_name: str) -> str:
        cleaned = raw_name.strip()[:28]
        label = self._verdict_label(verdict)
        return f"{label} — {cleaned}" if cleaned else label

    def start_watch_only(self) -> None:
        self.input.abort_event.set()
        self.input.release_all()
        self.guard.acknowledge_and_reset(snooze_sec=0.0)
        self.detector.reset_temporal_tracker()
        self.hp_detector.reset()
        self.motion_tracker.reset()
        self.navigator.reset_tracking()
        with self._lock:
            self.mode = "WATCH_ONLY"
            self.sub_state = "Canlı İzleme (Tıklama Yok)"
            self.status_text = "Sadece İzle Modu aktif — fare/klavyeye dokunulmaz."
            self._dbg_last_ocr = "—"
            self._dbg_first_dmg_logged = False
            self._dbg_watch_panel_open = False
            self._dbg_watch_last_stone_ts = 0.0
            self._dbg_watch_last_count = 0
            self._dbg("İzleme başladı")
        self.start_thread()

    def start_farming(self, bring_front: bool = True, chat_snooze_sec: float = 0.0) -> None:
        self.grabber.clear_stale()
        # Brief 2.0s post-resume grace window + generation bump guarantees no stale pre-pause captcha re-triggers alarm.
        # After manual alarm solve, chat_snooze_sec suppresses the OLD bottom-chat warning while keeping modal detection live!
        self.guard.acknowledge_and_reset(snooze_sec=2.0, chat_snooze_sec=chat_snooze_sec)
        self._alarm_prev_mode = "IDLE"
        self._alarm_clear_since_ts = 0.0
        self.detector.clear_blacklist()
        self.detector.reset_temporal_tracker()
        self.navigator.clear_blacklists()
        self.navigator.reset_tracking()
        self._active_screen_alpha = 0.0
        self.hp_detector.reset()
        self.motion_tracker.reset()
        self.input.abort_event.clear()
        if bring_front and self.target_hwnd is not None:
            bring_window_to_front(self.target_hwnd)
            time.sleep(0.25)
        # Drop anything captured before window finished repainting / coming to front
        self.grabber.clear_stale()
        with self._lock:
            self.mode = "FARMING"
            self._farm_state = "SEARCHING"
            self._arrived = False
            self._still_since_ts = 0.0
            self._reclicked_close = False
            self._reclick_count = 0
            self._combat_quiet_since_ts = 0.0
            self._target_pos = None
            self._target_est = None
            self._target_world_xy = None
            self._target_name_checked = False
            self._target_name_verified_metin = False
            self._target_name_retries = 0
            self._hp_lost_ts = 0.0
            self._roam_rotations = 0
            self._search_wait_frames = 0
            self._brake_retries = 0
            self._ever_seen_hp_panel = False
            self._abandoned_panel_ignore_until = 0.0
            self._hp_stall_start_ts = 0.0
            self._hp_stall_initial_pct = None
            self._hp_stall_min_pct = None
            self._dbg_last_ocr = "—"
            self._dbg_first_dmg_logged = False
            self._dbg_watch_panel_open = False
            self._dbg("Bot başlatıldı")
            self.sub_state = "Taş Aranıyor"
            self.status_text = "Metin modu aktif (Durdurmak/susturmak için Num8)."
        self.start_thread()

    def stop(self, reason: str = "Durduruldu ve alarm susturuldu (Num7 ile devam edebilirsiniz).") -> None:
        self.input.abort_event.set()
        self.input.release_all()
        self.grabber.pause()
        self.navigator.save(force=True)
        was_alarm = self.guard.triggered or self.guard.is_alarm_ringing or self.mode == "PAUSED_ALARM"
        self.guard.acknowledge_and_reset(snooze_sec=25.0 if was_alarm else 0.0)
        with self._lock:
            self.mode = "IDLE"
            self._alarm_prev_mode = "IDLE"
            self._alarm_clear_since_ts = 0.0
            self.sub_state = "Durduruldu"
            self.status_text = reason
            self._dbg_watch_panel_open = False
            self._dbg("Bot durduruldu")
        self._emit_snapshot(None, [], None, False, 0.0, 0.0)

    def silence_alarm(self) -> None:
        with self._lock:
            in_farm_alarm = (self.mode == "PAUSED_ALARM" and self._alarm_prev_mode == "FARMING")
        if in_farm_alarm:
            # Silence only the siren so the user can solve calmly; auto-resume stays armed!
            self.guard.mute_sound_only()
            with self._lock:
                self.sub_state = "Ses Susturuldu (Çözünce Devam)"
                self.status_text = "Alarm sesi susturuldu. Doğrulamayı elle tamamlayın; çözünce otomatik devam eder (iptal: Num8)."
            self._dbg("Alarm sesi susturuldu (çözünce otomatik devam aktif)")
            self._emit_snapshot(None, [], None, False, 0.0, 0.0)
            return
        self.guard.acknowledge_and_reset(snooze_sec=25.0)
        with self._lock:
            self._alarm_prev_mode = "IDLE"
            self._alarm_clear_since_ts = 0.0
            if self.mode == "PAUSED_ALARM":
                self.mode = "IDLE"
                self.sub_state = "Alarm Susturuldu"
            self.status_text = "Alarm susturuldu (25 sn sessiz). Elle tamamladıktan sonra Num7 ile devam edebilirsiniz."
        self._emit_snapshot(None, [], None, False, 0.0, 0.0)

    def shutdown(self) -> None:
        self._stop_flag.set()
        self.input.abort_event.set()
        self.input.release_all()
        self.grabber.stop()
        self.navigator.save(force=True)
        self.guard.shutdown()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _annotate(
        self,
        frame_bgr: np.ndarray,
        dets: list[Detection],
        chosen: Optional[Detection],
        hp_visible: bool,
        fps: float,
        infer_ms: float,
    ) -> Optional[np.ndarray]:
        if not self.preview_needed:
            return None
        # Downscale FIRST to compact preview size in C++ (single resize via fast INTER_LINEAR)
        h, w = frame_bgr.shape[:2]
        max_w, max_h = self.preview_size
        if self.preview_fit_aspect:
            scale = min(max(160, max_w) / max(1, w), max(90, max_h) / max(1, h))
            out_w = max(160, int(round(w * scale)))
            out_h = max(90, int(round(h * scale)))
        else:
            out_w, out_h = max_w, max_h
        sx, sy = out_w / max(1, w), out_h / max(1, h)
        vis = cv2.resize(frame_bgr, (out_w, out_h), interpolation=cv2.INTER_LINEAR)

        # Draw excluded HUD boundaries subtly
        cv2.line(vis, (0, int(self.config.top_exclude_px * sy)), (out_w, int(self.config.top_exclude_px * sy)), (120, 120, 40), 1)
        cv2.line(vis, (0, out_h - int(self.config.bottom_exclude_px * sy)), (out_w, out_h - int(self.config.bottom_exclude_px * sy)), (120, 120, 40), 1)
        cv2.circle(vis, (out_w // 2, out_h // 2), max(4, int(self.config.center_deadzone_px * min(sx, sy))), (120, 120, 40), 1)

        max_d = float(getattr(self.config, "max_metin_distance_m", 20.0))
        for d in dets:
            is_chosen = chosen is not None and d is chosen
            est = estimate_stone_3d(d, w, h)
            too_far = est.dist_3d > max_d
            # High-contrast colors: Green = selected, Gold = <=20m candidate, Bright Coral-Red = >20m ignored
            color = (0, 255, 0) if is_chosen else ((70, 70, 255) if too_far else (0, 210, 255))
            thickness = 2 if is_chosen else 1
            x1, y1 = int(d.x1 * sx), int(d.y1 * sy)
            x2, y2 = int(d.x2 * sx), int(d.y2 * sy)
            cx, cy = int(d.center[0] * sx), int(d.center[1] * sy)
            cv2.rectangle(vis, (x1, y1), (x2, y2), color, thickness)
            tag_far = f" (>{int(round(max_d))}m)" if too_far else ""
            label = f"{d.model_name.replace('.onnx', '').replace('.pt', '')} {d.score:.2f} ~{int(round(est.dist_3d))}m{tag_far}"
            tx_lbl, ty_lbl = x1, max(16, y1 - 4)
            cv2.putText(vis, label, (tx_lbl, ty_lbl), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(vis, label, (tx_lbl, ty_lbl), cv2.FONT_HERSHEY_SIMPLEX, 0.43, color, 1, cv2.LINE_AA)
            if is_chosen:
                cv2.line(vis, (out_w // 2, out_h // 2), (cx, cy), (0, 255, 0), 1)
                cv2.circle(vis, (cx, cy), 3, (0, 255, 0), -1)

        return vis

    def _emit_snapshot(
        self,
        frame_bgr: Optional[np.ndarray],
        dets: list[Detection],
        chosen: Optional[Detection],
        hp_visible: bool,
        fps: float,
        infer_ms: float,
    ) -> None:
        if self.on_snapshot is None:
            return
        now = time.perf_counter()
        min_preview_dt = 0.22 if self.mode == "FARMING" else 0.090
        emit_image = self.preview_needed and frame_bgr is not None and (now - self._last_preview_emit_ts) >= min_preview_dt
        annotated = (
            self._annotate(frame_bgr, dets, chosen, hp_visible, fps, infer_ms)
            if emit_image
            else None
        )
        if annotated is not None:
            self._last_preview_emit_ts = now

        # Build live debugger payload ONLY when Debugger popup is open (zero overhead when closed)
        if self.debugger_open:
            st = self._dbg_last_status
            if self.mode == "IDLE":
                phase = "Durduruldu"
            elif self.mode == "WATCH_ONLY":
                phase = "İzleme modu"
            elif self.mode == "PAUSED_ALARM":
                phase = "Alarm! Durduruldu"
            elif self._farm_state == "SEARCHING":
                phase = "Taş aranıyor"
            elif self._farm_state == "APPROACHING_AND_ATTACKING":
                phase = "Taşa gidiliyor / kesiliyor"
            else:
                phase = "Etraf taranıyor"

            fps_gpu = f"{fps:.0f} kare/sn"
            coords_s = (
                f"{self.navigator.player_xy[0]}, {self.navigator.player_xy[1]}"
                if self.navigator.player_xy is not None
                else "Okunamadı"
            )
            if st.locked and st.panel_alive:
                pct_val = st.hp_pct_ocr if st.hp_pct_ocr is not None else (st.abs_hp_ratio * 100.0)
                dmg_s = "hasar var" if st.damage_progressed else "hasar yok"
                hp_bar_s = f"%{pct_val:.1f} ({dmg_s})"
            else:
                hp_bar_s = "Yok"
            motion_s = (
                f"Yürüme: {'Var' if self._dbg_world_scroll else 'Yok'}  |  "
                f"Vuruş: {'Var' if self._dbg_center_combat else 'Yok'}"
            )
            if chosen is not None:
                est_c = estimate_stone_3d(chosen, frame_bgr.shape[1], frame_bgr.shape[0]) if frame_bgr is not None else None
                d_s = f"~{int(round(est_c.dist_3d))}m" if est_c is not None else "?"
                stones_s = f"{len(dets)} taş (en yakın {d_s})"
            elif dets:
                stones_s = f"{len(dets)} taş"
            else:
                stones_s = "Görüşte yok"

            dbg_info = {
                "phase": phase,
                "fps_gpu": fps_gpu,
                "coords": coords_s,
                "hp_bar": hp_bar_s,
                "ocr_target": self._dbg_last_ocr,
                "motion": motion_s,
                "stones": stones_s,
                "vitals": self.stats.stones_text_per_min(),
                "bot_count": str(self.stats.bot_check_count),
            }
            with self._dbg_lock:
                dbg_ev = list(self._dbg_events[-80:])
        else:
            dbg_info = {}
            dbg_ev = []

        snap = EngineSnapshot(
            mode=self.mode,
            sub_state=self.sub_state,
            fps=fps,
            infer_ms=infer_ms,
            detections_count=len(dets),
            hp_bar_visible=hp_visible,
            alarm_triggered=self.guard.triggered,
            alarm_reason=self.guard.trigger_reason,
            status_text=self.status_text,
            annotated_bgr=annotated,
            raw_bgr=None,
            player_coords=self.navigator.player_xy,
            nav_walkable_cells=self.navigator.walkable_count,
            nav_blocked_cells=self.navigator.blocked_count,
            stats_text=self.stats.summary_text(),
            debug_info=dbg_info,
            debug_events=dbg_ev,
        )
        try:
            self.on_snapshot(snap)
        except Exception:
            pass

    def _enter_alarm_state(self) -> None:
        self.input.abort_event.set()
        self.input.release_all()
        self.grabber.pause()
        with self._lock:
            if self.mode != "PAUSED_ALARM":
                self._alarm_prev_mode = self.mode
            self._alarm_clear_since_ts = 0.0
            self._alarm_last_watch_ts = time.time()
            self.mode = "PAUSED_ALARM"
            self.sub_state = "BOT KONTROL ALARMI!"
            self.status_text = f"DURDURULDU: {self.guard.trigger_reason} — Doğrulamayı elle tamamlayın (çözünce otomatik devam eder)!"
            self.stats.bot_check_count += 1
        self._dbg(f"Alarm (#{self.stats.bot_check_count}): {self.guard.trigger_reason}")
        logger.warning("Bot check alarm triggered: %s", self.guard.trigger_reason)

    def _poll_alarm_auto_resume(self, now_wall: Optional[float] = None) -> bool:
        """Passively watch PAUSED_ALARM (zero input!) and auto-resume FARMING once user manually closes the popup."""
        if self.mode != "PAUSED_ALARM" or self._alarm_prev_mode != "FARMING":
            return False
        now = time.time() if now_wall is None else now_wall
        if (now - self._alarm_last_watch_ts) < self._alarm_watch_interval_sec:
            return False
        self._alarm_last_watch_ts = now

        cap_a = self.capture.capture(self.target_hwnd)
        if cap_a is None or not self._is_game_center_visible(cap_a):
            self._alarm_clear_since_ts = 0.0
            return False

        if self.guard.is_modal_still_present(cap_a.bgr):
            self._alarm_clear_since_ts = 0.0
            return False

        if self._alarm_clear_since_ts == 0.0:
            self._alarm_clear_since_ts = now
            self.sub_state = f"Doğrulama kapandı -> {self._alarm_auto_resume_sec:.0f}sn sonra devam"
            return False

        elapsed_clear = now - self._alarm_clear_since_ts
        if elapsed_clear < self._alarm_auto_resume_sec:
            rem = max(0.0, self._alarm_auto_resume_sec - elapsed_clear)
            self.sub_state = f"Doğrulama kapandı -> {rem:.1f}sn sonra devam"
            return False

        # Final title/modal OCR verification (skipping stale bottom chat) right before auto-resuming
        if self.guard._run_ocr_on_frame(cap_a.bgr, skip_chat=True) is not None:
            self._alarm_clear_since_ts = 0.0
            self.sub_state = "BOT KONTROL ALARMI!"
            return False

        if self.mode != "PAUSED_ALARM" or self._alarm_prev_mode != "FARMING":
            return False

        self._dbg("Doğrulama çözüldü -> otomatik devam ediliyor")
        logger.info("Bot check cleared manually; auto-resuming FARMING (60s bottom-chat snooze).")
        # Mute only the old bottom-chat warning for 60s; modal/title detection resumes after 2.0s!
        self.start_farming(bring_front=False, chat_snooze_sec=60.0)
        self._emit_snapshot(cap_a.bgr, [], None, False, 0.0, 0.0)
        return True

    def _reset_after_stone_cleared(self, ignore_panel_sec: float = 0.0) -> None:
        """Atomically reset all combat/motion/temporal trackers so next-stone acquisition is decisive (fixes co-op hangs)."""
        self.hp_detector.reset()
        self.motion_tracker.reset()
        self.detector.reset_temporal_tracker()
        self._hp_stall_start_ts = 0.0
        self._hp_stall_initial_pct = None
        self._hp_stall_min_pct = None
        self._active_screen_alpha = 0.0
        self._roam_rotations = 0
        self._search_wait_frames = 0
        self._brake_retries = 0
        self._hp_lost_ts = 0.0
        self._still_since_ts = 0.0
        self._combat_quiet_since_ts = 0.0
        self._reclicked_close = False
        self._reclick_count = 0
        self._ever_seen_hp_panel = False
        self._target_name_checked = False
        self._target_name_verified_metin = False
        self._target_name_retries = 0
        self._dbg_first_dmg_logged = False
        if ignore_panel_sec > 0.0:
            self._abandoned_panel_ignore_until = time.time() + ignore_panel_sec
        self._farm_state = "SEARCHING"

    def _abandon_stalled_metin(self, captured: CapturedFrame, reason: str) -> None:
        """Abandon an unkillable/unreachable Metin: stop -> 120° camera turn -> 4s uninterrupted walk -> SEARCHING."""
        hwnd = captured.hwnd
        if self._target_pos is not None:
            self.detector.add_blacklist_spot(*self._target_pos, duration_sec=35.0)
        self.navigator.add_world_blacklist(
            self._target_world_xy, self._target_est, duration_sec=60.0, radius_world=14.0
        )
        self._abandoned_panel_ignore_until = time.time() + 6.0
        self._dbg("Metin bırakıldı (hasar almadı), yeni yere gidiliyor")
        self.sub_state = "Metin bırakıldı, yeni yere gidiliyor"

        # 1. Stop character cleanly
        self.input.hold_key("s", 0.16, hwnd)

        # 2. Rotate camera exactly 120° (4 x 30° step duration, stays calibrated with cam_turn_step_sec)
        step_dur = max(0.15, min(0.60, float(getattr(self.config, "cam_turn_step_sec", 0.32))))
        self._rotate_camera(captured, duration=step_dur * 4.0)

        # 3. Walk forward uninterrupted for the FULL roam_walk_duration_sec (4.0s), then stop & reset for fresh scan
        self._advance_across_map(captured)

        if self.mode == "PAUSED_ALARM" or self.guard.triggered:
            return
        self._reset_after_stone_cleared(ignore_panel_sec=6.0)
        self.sub_state = "Metin aranıyor"

    def _step_farming(
        self,
        captured: CapturedFrame,
        dets: list[Detection],
        chosen: Optional[Detection],
        target_status: TargetStatus,
        world_scrolling: bool,
        center_combat_active: bool,
    ) -> None:
        hwnd = captured.hwnd
        cx_screen, cy_screen = captured.width // 2, captured.height // 2
        now = time.time()

        if self._farm_state == "SEARCHING":
            # Only resume an already-open top target panel if it is genuinely confirmed as a Metin!
            # Never jump into 'Taş Kesiliyor' on a random red pixel blob, monster panel, or unreadable OCR.
            if (
                self.config.use_hp_bar_detection
                and target_status.locked
                and target_status.panel_alive
                and now >= self._abandoned_panel_ignore_until
            ):
                if self.config.verify_target_name_ocr:
                    is_ix_panel = getattr(self.hp_detector, "_locked_via_ix", False)
                    if not is_ix_panel:
                        self.hp_detector.reset()
                    else:
                        nc = self.hp_detector.extract_name_crop(captured.bgr)
                        rn = self.guard.ocr_small_crop(nc) if nc is not None else ""
                        verdict_live = classify_target_panel_name(rn)
                        if verdict_live == "METIN":
                            self._farm_state = "APPROACHING_AND_ATTACKING"
                            self._arrived = True
                            self._ever_seen_hp_panel = True
                            self._reclicked_close = False
                            self._reclick_count = 0
                            self._still_since_ts = 0.0
                            self._combat_quiet_since_ts = 0.0
                            self._target_pos = None
                            self._target_est = None
                            self._target_world_xy = None
                            self._target_name_checked = True
                            self._target_name_verified_metin = True
                            self._target_name_retries = 0
                            self._attack_start_ts = now
                            self._hit_start_ts = now
                            self._hp_lost_ts = 0.0
                            self._hp_stall_start_ts = 0.0
                            self._hp_stall_initial_pct = None
                            self._hp_stall_min_pct = None
                            self._search_wait_frames = 0
                            self._brake_retries = 0
                            self.sub_state = "Aktif Metin Kesimi Sürüyor (Üst Bar Açık)"
                            return
                        self.hp_detector.reset()
                else:
                    self._farm_state = "APPROACHING_AND_ATTACKING"
                    self._arrived = True
                    self._ever_seen_hp_panel = True
                    self._reclicked_close = False
                    self._reclick_count = 0
                    self._still_since_ts = 0.0
                    self._combat_quiet_since_ts = 0.0
                    self._target_pos = None
                    self._target_est = None
                    self._target_world_xy = None
                    self._attack_start_ts = now
                    self._hit_start_ts = now
                    self._hp_lost_ts = 0.0
                    self._hp_stall_start_ts = 0.0
                    self._hp_stall_initial_pct = None
                    self._hp_stall_min_pct = None
                    self._search_wait_frames = 0
                    self._brake_retries = 0
                    self.sub_state = "Aktif Metin Kesimi Sürüyor (Üst Bar Açık)"
                    return

            self._active_screen_alpha = 0.0
            if chosen is not None:
                # Wait briefly if horse/camera is still scrolling after roaming (cap at 2 retries so co-op sparkles never stall!)
                if world_scrolling and self._brake_retries < 2:
                    self._brake_retries += 1
                    self.sub_state = "Frenleniyor (Nişan Alınıyor)"
                    self.input.hold_key("s", 0.07, hwnd)
                    time.sleep(0.16)
                    self.motion_tracker.reset()
                    cap_brake = self.capture.capture(hwnd)
                    if cap_brake is not None:
                        self.motion_tracker.update(cap_brake.bgr)
                    return
                self._brake_retries = 0

                # Fresh stationary frame confirmation for <0.72 confidence or moving camera
                # (Already-verified stationary score>=0.72 Metins skip redundant 120ms + 3x/6x YOLO pass!)
                click_cap = captured
                if chosen.score < 0.72 or world_scrolling:
                    time.sleep(0.12)
                    cap2 = self.capture.capture(hwnd)
                    if cap2 is not None:
                        cand_conf = max(0.27, self.config.confidence_threshold - 0.05)
                        dets2 = self.detector.detect(cap2.bgr, conf_thresh=cand_conf)
                        tol = max(36, int(chosen.width * 0.85))
                        matches = [
                            d2
                            for d2 in dets2
                            if math.hypot(d2.center[0] - chosen.center[0], d2.center[1] - chosen.center[1]) <= tol
                        ]
                        if matches:
                            matches.sort(
                                key=lambda d2: math.hypot(d2.center[0] - chosen.center[0], d2.center[1] - chosen.center[1])
                            )
                            cand_d2 = matches[0]
                            # Stationarity check: if camera is truly still and candidate center drifted >=11px in 0.12s, it's a walking monster!
                            shift_px = math.hypot(cand_d2.center[0] - chosen.center[0], cand_d2.center[1] - chosen.center[1])
                            if shift_px >= max(11.0, 0.28 * max(16, chosen.width)) and chosen.score < 0.72:
                                fh, fw = captured.bgr.shape[:2]
                                by1, by2 = int(fh * 0.30), int(fh * 0.45)
                                g1_l = cv2.cvtColor(captured.bgr[by1:by2, int(fw * 0.08) : int(fw * 0.22)], cv2.COLOR_BGR2GRAY)
                                g2_l = cv2.cvtColor(cap2.bgr[by1:by2, int(fw * 0.08) : int(fw * 0.22)], cv2.COLOR_BGR2GRAY)
                                g1_r = cv2.cvtColor(captured.bgr[by1:by2, int(fw * 0.78) : int(fw * 0.92)], cv2.COLOR_BGR2GRAY)
                                g2_r = cv2.cvtColor(cap2.bgr[by1:by2, int(fw * 0.78) : int(fw * 0.92)], cv2.COLOR_BGR2GRAY)
                                bg_diff = 0.5 * (float(np.mean(cv2.absdiff(g1_l, g2_l))) + float(np.mean(cv2.absdiff(g1_r, g2_r))))
                                if bg_diff <= 3.0:
                                    self.detector.add_blacklist_spot(*cand_d2.center, duration_sec=6.0)
                                    self.detector.reset_temporal_tracker()
                                    self._dbg("Hareketli hedef (canavar) atlandı")
                                    self.sub_state = "Hareketli hedef atlandı, aranıyor"
                                    return
                            chosen = cand_d2
                            click_cap = cap2
                            dets = dets2
                        else:
                            nearest_fresh = self.detector.select_nearest(
                                dets2,
                                cap2.width,
                                cap2.height,
                                navigator=self.navigator,
                                frame_bgr=cap2.bgr,
                                max_dist_m=float(getattr(self.config, "max_metin_distance_m", 20.0)),
                            )
                            if nearest_fresh is not None:
                                chosen = nearest_fresh
                                click_cap = cap2
                                dets = dets2
                            elif chosen.score < 0.65:
                                # Blacklist flickering false-positive spot (screen + world) & advance immediately — never freeze!
                                self.detector.add_blacklist_spot(*chosen.center, duration_sec=15.0)
                                est_fl, wxy_fl = self.navigator.project_stone_world(chosen, click_cap.width, click_cap.height)
                                self.navigator.add_world_blacklist(wxy_fl, est_fl, duration_sec=20.0, radius_world=8.0)
                                self.detector.reset_temporal_tracker()
                                self._dbg("Yanlış hedef atlandı")
                                self.sub_state = "Kararsız Hedef Atlandı -> Aranıyor"
                                self._farm_state = "ROAMING"
                                return

                est, target_world_xy = self.navigator.project_stone_world(chosen, click_cap.width, click_cap.height)
                max_dist = float(getattr(self.config, "max_metin_distance_m", 20.0))
                if est.dist_3d > max_dist:
                    self.sub_state = f"Metin Çok Uzak (~{int(round(est.dist_3d))}m > {int(round(max_dist))}m)"
                    self._farm_state = "ROAMING"
                    return

                self._click_dist_px = math.hypot(chosen.center[0] - cx_screen, chosen.center[1] - cy_screen)
                self.sub_state = f"Metine tıklanıyor (~{int(round(est.dist_3d))}m)"
                self._dbg(f"Metin seçildi (~{int(round(est.dist_3d))}m)")
                if not self._safe_frame_click(click_cap, *chosen.click_point, jitter_px=2, clicks=2, fast=True):
                    if self.guard.triggered or self.mode == "PAUSED_ALARM":
                        return
                    self.detector.add_blacklist_spot(*chosen.center, duration_sec=30.0)
                    self.navigator.add_world_blacklist(target_world_xy, est, duration_sec=25.0, radius_world=8.0)
                    self._farm_state = "ROAMING"
                    return

                self.hp_detector.reset()
                self.motion_tracker.reset()
                click_ts = time.time()
                self._attack_start_ts = click_ts
                self._hit_start_ts = click_ts
                self._arrived = False
                self._still_since_ts = 0.0
                self._reclicked_close = False
                self._reclick_count = 0
                self._combat_quiet_since_ts = 0.0
                self._target_pos = chosen.center
                self._target_est = est
                self._target_world_xy = target_world_xy
                self._active_screen_alpha = est.bearing_offset_rad
                self._target_name_checked = False
                self._target_name_verified_metin = False
                self._target_name_retries = 0
                self._search_wait_frames = 0
                self._brake_retries = 0
                self._ever_seen_hp_panel = False
                self._hp_lost_ts = 0.0
                self._hp_stall_start_ts = 0.0
                self._hp_stall_initial_pct = None
                self._hp_stall_min_pct = None
                self._roam_rotations = 0
                self._dbg_last_ocr = "Bekleniyor..."
                self._dbg_first_dmg_logged = False
                self._farm_state = "APPROACHING_AND_ATTACKING"
            else:
                # Give 2-frame temporal filter 2-3 calm frames at each 30° angle to confirm Metins cleanly
                has_pending = bool(getattr(self.detector, "_pending_tracks", None))
                max_wait = 3 if has_pending else 2
                if self._search_wait_frames < max_wait:
                    self._search_wait_frames += 1
                    turn_no = min(12, self._roam_rotations + 1)
                    self.sub_state = f"Etraf taranıyor ({turn_no}/12)"
                    return
                self._search_wait_frames = 0
                self._farm_state = "ROAMING"
            return

        if self._farm_state == "APPROACHING_AND_ATTACKING":
            elapsed = now - self._attack_start_ts
            shift_ocr_ran = False

            # On major panel shift: confirm stone shattered (single OCR read, no duplicate OCR on same frame!)
            if target_status.locked and target_status.panel_alive and target_status.target_shifted and (
                self._target_name_verified_metin or target_status.damage_progressed
            ):
                was_verified_or_damaged = self._target_name_verified_metin or target_status.damage_progressed
                if self.config.verify_target_name_ocr:
                    nc_s = self.hp_detector.extract_name_crop(captured.bgr)
                    rn_s = self.guard.ocr_small_crop(nc_s) if nc_s is not None else ""
                    verdict_s = classify_target_panel_name(rn_s)
                    self._dbg_last_ocr = self._format_target_name(verdict_s, rn_s)
                    shift_ocr_ran = True
                    if verdict_s == "NON_METIN":
                        logger.info("Stone shattered / swapped to monster (%s); counting stone cleared.", rn_s)
                        if was_verified_or_damaged:
                            self.stats.stones_broken += 1
                            self.stats.total_stone_kill_sec += max(0.5, now - self._hit_start_ts)
                            self._dbg(f"Taş kırıldı ({self.stats.stones_broken}. taş, {now - self._hit_start_ts:.0f} sn)")
                        self._reset_after_stone_cleared(ignore_panel_sec=1.5)
                        self.sub_state = "Taş Kırıldı"
                        return
                    if verdict_s == "METIN":
                        self._target_name_checked = True
                        self._target_name_verified_metin = True
                        self._target_name_retries = 0
                    else:
                        # UNKNOWN after shift -> clear stale verified flag and retry on next frame (not twice on same frame)
                        self._target_name_checked = False
                        self._target_name_verified_metin = False
                        self._target_name_retries = 1
                min_seen = getattr(self.hp_detector, "_min_hp_pct", None)
                if (
                    min_seen is not None
                    and target_status.hp_pct_ocr is not None
                    and (
                        (min_seen < 50.0 and target_status.hp_pct_ocr >= 95.0)
                        or (min_seen <= 35.0 and target_status.hp_pct_ocr >= (min_seen + 25.0))
                    )
                ):
                    self.stats.stones_broken += 1
                    self.stats.total_stone_kill_sec += max(0.5, now - self._hit_start_ts)
                    self._dbg(f"Taş kırıldı ({self.stats.stones_broken}. taş, {now - self._hit_start_ts:.0f} sn)")
                    self._reset_after_stone_cleared(ignore_panel_sec=1.0)
                    return

            # Mark that a real locked target HP panel was observed (prevents empty-space clicks from faking kills!)
            if target_status.locked and target_status.panel_alive:
                self._ever_seen_hp_panel = True

            # Post-click Target Panel Name read (for Metin verification / monster rejection / logging) & initial distant <95% contested check
            if target_status.locked and target_status.panel_alive and not self._target_name_checked and not shift_ocr_ran:
                raw_name = ""
                if self.config.verify_target_name_ocr:
                    name_crop = self.hp_detector.extract_name_crop(captured.bgr)
                    raw_name = self.guard.ocr_small_crop(name_crop) if name_crop is not None else ""
                    if not raw_name.strip() and self._target_name_retries < 2:
                        self._target_name_retries += 1
                    else:
                        self._target_name_checked = True
                    verdict = classify_target_panel_name(raw_name)
                    self._dbg_last_ocr = self._format_target_name(verdict, raw_name)
                    name_short = raw_name.strip()[:28]
                    if name_short:
                        self._dbg(f"Hedef: {self._verdict_label(verdict)} ({name_short})")
                    else:
                        self._dbg(f"Hedef: {self._verdict_label(verdict)}")
                    if verdict == "NON_METIN":
                        # Immediately drop confirmed monster target (e.g. Yeti, Kızgın Hastal. Mızrakçı) instead of wasting 12s!
                        self.input.hold_key("s", 0.14, hwnd)
                        if self._target_pos is not None:
                            self.detector.add_blacklist_spot(*self._target_pos, duration_sec=22.0)
                        self.navigator.add_world_blacklist(
                            self._target_world_xy, self._target_est, duration_sec=25.0, radius_world=8.0
                        )
                        self._dbg(f"Canavar atlandı ({name_short or 'bilinmiyor'})")
                        self._reset_after_stone_cleared(ignore_panel_sec=4.0)
                        self.sub_state = "Canavar atlandı, yeni metin aranıyor"
                        return
                    if verdict == "METIN":
                        self._target_name_checked = True
                        self._target_name_verified_metin = True
                else:
                    self._target_name_checked = True

                # Skip contested stone (<95% HP) ONLY ONCE on initial lock before arrival/own damage
                if (
                    self.config.skip_contested_stones
                    and not self._arrived
                    and not center_combat_active
                    and not target_status.damage_progressed
                ):
                    pct_val = target_status.hp_pct_ocr
                    if pct_val is None and raw_name:
                        pct_val = parse_target_panel_hp_pct(raw_name)
                    contested_by_pct = pct_val is not None and pct_val < 95.0
                    contested_by_bar = pct_val is None and target_status.abs_hp_ratio < 0.945
                    if contested_by_pct or contested_by_bar:
                        shown_pct = pct_val if pct_val is not None else (target_status.abs_hp_ratio * 100.0)
                        logger.info("Contested Metin skipped (<95%% HP): %.1f%% (raw=%r)", shown_pct, raw_name)
                        self._dbg(f"Başkası kesiyor (%{shown_pct:.0f}), atlandı")
                        self.input.hold_key("s", 0.14, hwnd)
                        if self._target_pos is not None:
                            self.detector.add_blacklist_spot(*self._target_pos, duration_sec=35.0)
                        self.navigator.add_world_blacklist(
                            self._target_world_xy, self._target_est, duration_sec=45.0, radius_world=12.0
                        )
                        self._reset_after_stone_cleared(ignore_panel_sec=5.5)
                        self.sub_state = f"Başkası kesiyor (HP %{shown_pct:.0f}), atlandı"
                        return

            # Log first real damage tick once for debugger visibility
            if target_status.damage_progressed and not self._dbg_first_dmg_logged:
                self._dbg_first_dmg_logged = True
                p_txt = (
                    f"%{target_status.hp_pct_ocr:.1f}"
                    if target_status.hp_pct_ocr is not None
                    else f"%{target_status.abs_hp_ratio * 100.0:.1f}"
                )
                self._dbg(f"Hasar başladı ({p_txt})")

            # Track arrival (stop counting walk time against fallback attack duration)
            if not self._arrived:
                if (target_status.damage_progressed and not world_scrolling) or elapsed >= 8.0:
                    self._arrived = True
                    self._hit_start_ts = now
                elif elapsed >= 1.2:
                    if not world_scrolling:
                        if self._still_since_ts == 0.0:
                            self._still_since_ts = now
                        elif (now - self._still_since_ts) >= 0.4:
                            self._arrived = True
                            self._hit_start_ts = now
                    else:
                        self._still_since_ts = 0.0

            # Primary Path: Track HP bar — if cutting started and HP doesn't drop >= 3% in 3s, abandon -> 120° -> 4s walk!
            if self.config.use_hp_bar_detection and target_status.locked:
                if target_status.panel_alive:
                    self._hp_lost_ts = 0.0
                    # Track effective HP using exact '%XX.X' text and bezel-free inner bar fill
                    inner_pct = getattr(self.hp_detector, "_last_inner_bar_pct", None)
                    if inner_pct is not None:
                        bar_pct = float(inner_pct)
                    else:
                        bar_cols_now = getattr(self.hp_detector, "_prev_red_cols", 0)
                        full_cols = max(1, getattr(self.hp_detector, "_full_bar_cols", 1))
                        bar_pct = (
                            min(100.0, (bar_cols_now / float(full_cols)) * 100.0)
                            if bar_cols_now > 0
                            else (float(target_status.abs_hp_ratio) * 100.0)
                        )
                    ocr_pct = float(target_status.hp_pct_ocr) if target_status.hp_pct_ocr is not None else None
                    cur_hp_pct = min(ocr_pct, bar_pct) if ocr_pct is not None else bar_pct

                    if ocr_pct is not None:
                        self.sub_state = f"Metin kesiliyor (HP %{ocr_pct:.1f})"
                    else:
                        hp_pct = int(round(target_status.abs_hp_ratio * 100))
                        self.sub_state = f"Metin kesiliyor (HP ~%{hp_pct})"

                    # Rule: After 12.0s from arrival, if the Metin has NOT dropped below %97.0
                    # (or dropped < %3.0 from start if it started below %97.0), abandon -> 120° -> 4s walk!
                    # Once it drops below %97.0, keep cutting until the HP bar vanishes.
                    stall_sec = float(getattr(self.config, "hp_stall_timeout_sec", 12.0))
                    min_drop = float(getattr(self.config, "hp_stall_min_drop_pct", 3.0))
                    hp_keep_threshold = max(0.0, 100.0 - min_drop)  # 97.0%
                    if self._arrived:
                        if self._hp_stall_start_ts == 0.0:
                            self._hp_stall_start_ts = now
                            self._hp_stall_initial_pct = cur_hp_pct
                            self._hp_stall_min_pct = cur_hp_pct
                        elif self._hp_stall_min_pct is None or cur_hp_pct < self._hp_stall_min_pct:
                            self._hp_stall_min_pct = cur_hp_pct

                        init_p = self._hp_stall_initial_pct if self._hp_stall_initial_pct is not None else cur_hp_pct
                        min_p = self._hp_stall_min_pct if self._hp_stall_min_pct is not None else cur_hp_pct
                        stall_elapsed = now - self._hp_stall_start_ts
                        if stall_elapsed >= stall_sec:
                            stalled = (
                                (min_p >= hp_keep_threshold)
                                if init_p >= hp_keep_threshold
                                else ((init_p - min_p) < min_drop)
                            )
                            if stalled:
                                ocr_s = f"%{ocr_pct:.1f}" if ocr_pct is not None else "—"
                                self._abandon_stalled_metin(
                                    captured,
                                    f"{stall_sec:.0f}sn HP %{hp_keep_threshold:.0f} Altina Dusmedi (ilk=%{init_p:.1f} min=%{min_p:.1f} ocr={ocr_s} bar=%{bar_pct:.1f})",
                                )
                                return

                        # Post-damage anti-freeze safety cap: even after HP dropped <97%, never hang forever if combat stops!
                        post_dmg_frozen = target_status.last_damage_age_sec >= 25.0 and (
                            not center_combat_active or target_status.last_damage_age_sec >= 40.0
                        )
                        if post_dmg_frozen:
                            if self.config.verify_target_name_ocr:
                                nc_f = self.hp_detector.extract_name_crop(captured.bgr)
                                rn_f = self.guard.ocr_small_crop(nc_f) if nc_f is not None else ""
                                if classify_target_panel_name(rn_f) == "NON_METIN":
                                    if target_status.damage_progressed or self._target_name_verified_metin:
                                        self.stats.stones_broken += 1
                                        self.stats.total_stone_kill_sec += max(0.5, now - self._hit_start_ts)
                                        self._dbg(f"Taş kırıldı (hedef canavara geçti: {rn_f.strip()[:24]})")
                                    self._reset_after_stone_cleared(ignore_panel_sec=1.5)
                                    self.sub_state = "Taş Kırıldı"
                                    return
                            self._abandon_stalled_metin(
                                captured,
                                f"Hasar sonrasi {target_status.last_damage_age_sec:.0f}sn ilerleme yok",
                            )
                            return

                    # Gentle melee re-click while idle: 1st at 3.5s, 2nd rescue at 9.5s (respects blacklists!)
                    reclick_threshold = 3.5 if self._reclick_count == 0 else 9.5
                    reclick_due = (
                        not center_combat_active
                        and not world_scrolling
                        and self._reclick_count < 2
                        and self._arrived
                        and target_status.last_damage_age_sec >= reclick_threshold
                    )
                    if reclick_due:
                        self._reclick_count += 1
                        close_dets = self.detector.detect(captured.bgr, include_center=True)
                        nearby = []
                        for d in close_dets:
                            if not (
                                d.score >= 0.48
                                and d.width >= 36
                                and d.height >= 40
                                and math.hypot(d.center[0] - cx_screen, d.center[1] - cy_screen) <= 215
                            ):
                                continue
                            if self.detector.is_blacklisted(*d.center):
                                continue
                            est_d, wxy_d = self.navigator.project_stone_world(d, captured.width, captured.height)
                            if self.navigator.is_stone_blacklisted(wxy_d, est_d):
                                continue
                            nearby.append(d)
                        if nearby:
                            nearby.sort(key=lambda d: math.hypot(d.center[0] - cx_screen, d.center[1] - cy_screen))
                            self.sub_state = "Durdu -> Taşa Tekrar Kilitleniyor"
                            self._safe_frame_click(captured, *nearby[0].click_point, jitter_px=2, clicks=2, fast=False)
                    return

                # Target panel vanished -> confirm quickly (0.65s if [i][X]-anchored, 1.10s otherwise)
                confirm_wait = 0.65 if getattr(self.hp_detector, "_locked_via_ix", False) else 1.10
                if self._hp_lost_ts == 0.0:
                    self._hp_lost_ts = now
                self.sub_state = "Taş kırıldı, yeni metin aranıyor"
                if (now - self._hp_lost_ts) >= confirm_wait:
                    min_ocr_seen = getattr(self.hp_detector, "_min_hp_pct", None)
                    genuinely_damaged = (
                        target_status.damage_progressed
                        or (self._hp_stall_min_pct is not None and self._hp_stall_min_pct < 95.0)
                        or (min_ocr_seen is not None and min_ocr_seen < 95.0)
                    )
                    if genuinely_damaged:
                        self.stats.stones_broken += 1
                        self.stats.total_stone_kill_sec += max(0.5, now - self._hit_start_ts)
                        self._dbg(f"Taş kırıldı ({self.stats.stones_broken}. taş, {now - self._hit_start_ts:.0f} sn)")
                    else:
                        self._dbg("Hedef kapandı (hasar almadı), yeniden aranıyor")
                    # Brief ignore prevents leftover co-op monster panels from stalling the next-stone search!
                    self._reset_after_stone_cleared(ignore_panel_sec=1.0)
                return

            # Fallback timed attack when HP bar detection is explicitly disabled
            if not self.config.use_hp_bar_detection:
                atk_limit = max(4.0, float(getattr(self.config, "attack_duration_sec", 16.0)))
                if elapsed >= atk_limit:
                    self._reset_after_stone_cleared()
                    self.sub_state = "Süre doldu, yeni metin aranıyor"
                else:
                    self.sub_state = f"Metin kesiliyor ({elapsed:.0f}/{atk_limit:.0f}sn)"
                return

            # Empty-click guard (no top HP bar ever opened -> abort cleanly without faking a kill or sitting 16s!)
            no_panel_timeout = max(2.2, min(4.8, 1.8 + self._click_dist_px / 280.0))
            if not self._ever_seen_hp_panel:
                if elapsed >= no_panel_timeout:
                    stopped_no_panel = (not world_scrolling) and (
                        self._still_since_ts > 0.0 and (now - self._still_since_ts) >= 0.45
                    )
                    if stopped_no_panel or elapsed >= (no_panel_timeout + 1.8):
                        if self._target_pos is not None:
                            self.detector.add_blacklist_spot(*self._target_pos, duration_sec=14.0)
                        self.navigator.add_world_blacklist(
                            self._target_world_xy, self._target_est, duration_sec=20.0, radius_world=8.0
                        )
                        self._dbg("Boşa tıklandı, üst bar açılmadı -> yeniden aranıyor")
                        self._reset_after_stone_cleared()
                        self.sub_state = "Boşa tıklandı, yeniden aranıyor"
                        return
                self.sub_state = "Metine gidiliyor"
                return

            # If HP bar was previously locked but use_hp_bar_detection is toggled off at runtime
            self._reset_after_stone_cleared()
            return

        if self._farm_state == "ROAMING":
            if chosen is not None:
                self._farm_state = "SEARCHING"
                return
            self.hp_detector.reset()
            self.motion_tracker.reset()
            self._search_wait_frames = 0
            if self._roam_rotations < 12:
                step_dur = max(0.15, min(0.60, float(getattr(self.config, "cam_turn_step_sec", 0.32))))
                self.sub_state = f"Etraf taranıyor ({self._roam_rotations + 1}/12)"
                self._rotate_camera(captured, duration=step_dur)
                # Screen rotated 30°: clear screen-pixel blacklist so fresh stones aren't masked (world blacklist stays!)
                self.detector.clear_blacklist()
                self.detector.reset_temporal_tracker()
                self._roam_rotations += 1
                # Wait briefly so the WebGL camera completely stops before scanning (reduces motion blur)
                time.sleep(0.32)
            else:
                self._roam_rotations = 0
                self._advance_across_map(captured)
            self._farm_state = "SEARCHING"

    def _advance_across_map(self, captured: CapturedFrame) -> None:
        """Walk forward for roam_walk_duration_sec (4.0s), escaping automatically if blocked by a wall."""
        hwnd = captured.hwnd
        cx_screen, cy_screen = captured.width // 2, captured.height // 2
        walk_sec = max(1.0, float(self.config.roam_walk_duration_sec))

        if self.config.roam_move_mode == "w_key":
            step_dur = max(0.15, min(0.60, float(getattr(self.config, "cam_turn_step_sec", 0.32))))
            tick_sec = max(0.02, float(getattr(self, "_walk_tick_sec", 0.20)))
            stuck_timeout_sec = max(0.25, float(getattr(self, "_walk_stuck_timeout_sec", 1.2)))
            coord_move_min = 2.0
            max_attempts = 3
            was_farming = self.mode == "FARMING"
            chosen_turn_dir: Optional[str] = None
            target_walk_sec = walk_sec
            last_live_bgr = captured.bgr

            for attempt in range(max_attempts):
                if (was_farming and self.mode != "FARMING") or self._stop_flag.is_set():
                    break
                self.sub_state = f"İleri Yürünüyor (0.0/{target_walk_sec:.0f}sn)"
                if attempt == 0:
                    self._dbg(f"İleri yürünüyor ({target_walk_sec:.0f} sn)")
                self.motion_tracker.reset()
                start_perf = time.perf_counter()
                start_wall = time.time()

                coord_start_xy: Optional[tuple[int, int]] = None
                coord_anchor_xy: Optional[tuple[int, int]] = None
                coord_anchor_perf = start_perf
                no_scroll_since = start_perf
                scroll_primed = False
                live_frames = 0
                stuck_reason: Optional[str] = None
                aborted_by_alarm = False

                if (
                    self.navigator.player_xy is not None
                    and (start_wall - self.navigator._last_valid_xy_ts) <= 0.6
                ):
                    coord_start_xy = self.navigator.player_xy
                    coord_anchor_xy = self.navigator.player_xy

                self.input.key_down("w", hwnd)
                try:
                    while (time.perf_counter() - start_perf) < target_walk_sec:
                        self.input.check_safety(hwnd)
                        if (was_farming and self.mode != "FARMING") or self._stop_flag.is_set():
                            break
                        time.sleep(tick_sec)
                        live = self.capture.capture(hwnd)
                        if live is None:
                            continue
                        live_frames += 1
                        last_live_bgr = live.bgr
                        self.last_raw_frame = live.bgr
                        self.navigator.update_pose(live.bgr, commanded_screen_alpha=0.0)
                        if self._should_check_alarm(live) and self.guard.check_frame_async(live.bgr):
                            self._enter_alarm_state()
                            aborted_by_alarm = True
                            break

                        now_perf = time.perf_counter()
                        now_wall = time.time()
                        elapsed_walk = now_perf - start_perf
                        self.sub_state = f"İleri Yürünüyor ({elapsed_walk:.1f}/{target_walk_sec:.0f}sn)"
                        self._emit_snapshot(live.bgr, [], None, False, 0.0, 0.0)

                        # Update visual scroll tracker (first frame primes previous ROIs)
                        world_scrolling, _ = self.motion_tracker.update(live.bgr)
                        if not scroll_primed:
                            scroll_primed = True
                            no_scroll_since = now_perf
                        elif world_scrolling:
                            no_scroll_since = now_perf

                        # Primary stuck detection: fresh minimap (X, Y) coordinates
                        coord_fresh = (
                            self.navigator.player_xy is not None
                            and self.navigator._last_valid_xy_ts >= start_wall
                            and (now_wall - self.navigator._last_valid_xy_ts) <= 0.6
                        )
                        if coord_fresh and self.navigator.player_xy is not None:
                            cur_xy = self.navigator.player_xy
                            if coord_anchor_xy is None:
                                coord_start_xy = cur_xy
                                coord_anchor_xy = cur_xy
                                coord_anchor_perf = now_perf
                                no_scroll_since = now_perf
                            elif (
                                math.hypot(cur_xy[0] - coord_anchor_xy[0], cur_xy[1] - coord_anchor_xy[1])
                                >= coord_move_min
                            ):
                                coord_anchor_xy = cur_xy
                                coord_anchor_perf = now_perf
                                no_scroll_since = now_perf
                            elif (now_perf - coord_anchor_perf) >= stuck_timeout_sec and live_frames >= 4:
                                stuck_reason = "koordinat"
                                break
                        else:
                            # Fallback stuck detection when coordinates are unavailable: sustained zero world scroll
                            if (
                                scroll_primed
                                and live_frames >= 5
                                and elapsed_walk >= (stuck_timeout_sec + tick_sec)
                                and (now_perf - no_scroll_since) >= stuck_timeout_sec
                            ):
                                stuck_reason = "ekran"
                                break
                finally:
                    self.input.key_up("w")

                if aborted_by_alarm or (was_farming and self.mode != "FARMING") or self._stop_flag.is_set():
                    break

                if stuck_reason is None:
                    break

                # Wall/obstacle confirmed -> mark NavGrid collision & turn away systematically (+120°, -120°, 180°)
                self.navigator.record_collision(None, screen_alpha=0.0)
                if chosen_turn_dir is None:
                    detour_side = self.navigator.choose_detour_side(last_live_bgr, screen_alpha=0.0)
                    chosen_turn_dir = "q" if detour_side == "a" else "e"

                moved_before_stuck = 0.0
                if coord_start_xy is not None and self.navigator.player_xy is not None:
                    moved_before_stuck = math.hypot(
                        self.navigator.player_xy[0] - coord_start_xy[0],
                        self.navigator.player_xy[1] - coord_start_xy[1],
                    )

                if attempt < (max_attempts - 1):
                    self.sub_state = f"Duvar algılandı -> 120° dönülüyor ({attempt + 1}/{max_attempts - 1})"
                    self._dbg(f"Duvara takıldı ({stuck_reason}) -> 120° dönülüp yeni yönde deneniyor")
                    if attempt >= 1:
                        self.input.hold_key("s", 0.25, hwnd)
                    self._rotate_camera(captured, duration=step_dur * 4.0, direction=chosen_turn_dir)
                    time.sleep(min(0.18, tick_sec))
                    target_walk_sec = min(walk_sec, 2.0) if moved_before_stuck >= 8.0 else walk_sec
                else:
                    opp_dir = "e" if chosen_turn_dir == "q" else "q"
                    self.sub_state = "Köşeden çıkılıyor (geri dönüş)"
                    self._dbg(f"Duvara takıldı ({stuck_reason}) -> geri adım + ters yöne dönüldü")
                    self.input.hold_key("s", 0.30, hwnd)
                    self._rotate_camera(captured, duration=step_dur * 2.0, direction=opp_dir)
                    time.sleep(min(0.18, tick_sec))
                    break

            if self.mode == "FARMING":
                self.input.hold_key("s", 0.06, hwnd)
                time.sleep(min(0.15, tick_sec))
                self.motion_tracker.reset()
                self.detector.clear_blacklist()
                self.detector.reset_temporal_tracker()
                self._dbg("Yürüme bitti, etraf taranıyor")

        elif self.config.roam_move_mode == "click_ground":
            self.sub_state = "Haritada İlerleniyor (Tıklama)"
            angle = random.uniform(-0.7, 0.7)
            rx = int(cx_screen + math.sin(angle) * min(380, captured.width * 0.36))
            ry = int(cy_screen - math.cos(angle) * min(240, captured.height * 0.32))
            self._safe_frame_click(captured, rx, ry, jitter_px=10, clicks=1, fast=False)
            time.sleep(walk_sec)
        else:
            self.sub_state = "Sabit Tarama (Beklemede)"
            time.sleep(0.5)

    def _rotate_camera(
        self,
        captured: CapturedFrame,
        duration: Optional[float] = None,
        direction: Optional[str] = None,
    ) -> None:
        turn_dir = direction if direction in ("q", "e") else self._roam_dir
        if self.config.camera_rotate_mode == "right_drag":
            step_dur = max(0.15, min(0.60, float(getattr(self.config, "cam_turn_step_sec", 0.32))))
            steps = max(1, int(round((duration if duration is not None else step_dur) / step_dur)))
            sx, sy = captured.frame_to_screen(captured.width // 2, captured.height // 2)
            for _ in range(min(steps, 6)):
                dx = random.randint(140, 190) * (1 if turn_dir == "e" else -1)
                self.input.right_drag_camera(sx, sy, dx, captured.hwnd, duration=random.uniform(0.20, 0.28))
        else:
            self.navigator.notify_camera_turn(turn_dir)
            hold_dur = duration if duration is not None else random.uniform(0.21, 0.26)
            self.input.hold_key(turn_dir, hold_dur, captured.hwnd)

    def _step_watch_only(
        self,
        captured: CapturedFrame,
        dets: list[Detection],
        chosen: Optional[Detection],
        target_status: TargetStatus,
    ) -> None:
        """Read-only observer for WATCH_ONLY mode so the debugger logs detections and target panel events."""
        now = time.time()
        # 1. Target HP panel open / damage / close tracking
        if self.config.use_hp_bar_detection and target_status.locked and target_status.panel_alive:
            if not self._dbg_watch_panel_open:
                self._dbg_watch_panel_open = True
                self._dbg_first_dmg_logged = False
                pct_val = (
                    target_status.hp_pct_ocr
                    if target_status.hp_pct_ocr is not None
                    else (target_status.abs_hp_ratio * 100.0)
                )
                label = "Hedef"
                if getattr(self.hp_detector, "_locked_via_ix", False):
                    name_crop = self.hp_detector.extract_name_crop(captured.bgr)
                    raw_name = self.guard.ocr_small_crop(name_crop) if name_crop is not None else ""
                    verdict = classify_target_panel_name(raw_name)
                    self._dbg_last_ocr = self._format_target_name(verdict, raw_name)
                    name_short = raw_name.strip()[:28]
                    label = f"{self._verdict_label(verdict)} ({name_short})" if name_short else self._verdict_label(verdict)
                self._dbg(f"Hedef açıldı: {label} (%{pct_val:.1f})")
            elif target_status.damage_progressed and not self._dbg_first_dmg_logged:
                self._dbg_first_dmg_logged = True
                pct_val = (
                    target_status.hp_pct_ocr
                    if target_status.hp_pct_ocr is not None
                    else (target_status.abs_hp_ratio * 100.0)
                )
                self._dbg(f"Hasar başladı (%{pct_val:.1f})")
        elif self._dbg_watch_panel_open:
            self._dbg_watch_panel_open = False
            self._dbg_first_dmg_logged = False
            self._dbg_last_ocr = "—"
            self._dbg("Hedef kapandı")

        # 2. Metin detection summary (rate-limited so the log stays clean and readable)
        if chosen is not None and ((len(dets) != self._dbg_watch_last_count) or (now - self._dbg_watch_last_stone_ts) >= 4.0):
            est = estimate_stone_3d(chosen, captured.width, captured.height)
            self._dbg_watch_last_stone_ts = now
            self._dbg_watch_last_count = len(dets)
            if len(dets) > 1:
                self._dbg(f"{len(dets)} metin görüldü (en yakın ~{int(round(est.dist_3d))}m)")
            else:
                self._dbg(f"Metin görüldü (~{int(round(est.dist_3d))}m)")
        elif not dets and self._dbg_watch_last_count > 0:
            self._dbg_watch_last_count = 0

    def _run_loop(self) -> None:
        fps = 0.0
        last_ts = time.perf_counter()

        while not self._stop_flag.is_set():
            loop_start = time.perf_counter()
            mode = self.mode
            if mode == "IDLE":
                self.grabber.pause()
                time.sleep(0.10)
                continue
            if mode == "PAUSED_ALARM":
                self.grabber.pause()
                self._poll_alarm_auto_resume()
                time.sleep(0.15)
                continue

            use_async = self.detector.using_cuda
            captured: Optional[CapturedFrame] = None
            if use_async:
                self.grabber.set_target_hwnd(self.target_hwnd)
                self.grabber.start()
                pkt = self.grabber.get_latest(wait_new_sec=0.095)
                if pkt is not None:
                    captured, _raw_bgra = pkt
            else:
                self.grabber.pause()
                captured = self.capture.capture(self.target_hwnd)

            if captured is None:
                self.status_text = "Hedef pencere bulunamadı veya simge durumunda! Pencereyi açıp tekrar seçin."
                self.input.release_all()
                self._emit_snapshot(None, [], None, False, 0.0, 0.0)
                time.sleep(0.30)
                continue

            self.last_raw_frame = captured.bgr
            # Throttle navigator pose (FFT + minimap OCR) to ~3.3 Hz while standing still breaking a stone; full 11 Hz otherwise
            stationary_combat = (
                mode == "FARMING" and self._farm_state == "APPROACHING_AND_ATTACKING" and self._arrived
            )
            if (not stationary_combat) or (loop_start - self._last_nav_pose_ts) >= 0.30:
                self.navigator.update_pose(captured.bgr, commanded_screen_alpha=self._active_screen_alpha)
                self._last_nav_pose_ts = loop_start

            # Highest Priority: Bot Check Stop-and-Alarm Guard (strictly stop-and-alarm only)
            if self._should_check_alarm(captured) and self.guard.check_frame_async(captured.bgr):
                self._enter_alarm_state()
                self._emit_snapshot(captured.bgr, [], None, False, fps, 0.0)
                continue

            # Skip YOLO during entire APPROACHING_AND_ATTACKING phase (dets/chosen are never used there!)
            skip_yolo = mode == "FARMING" and self._farm_state == "APPROACHING_AND_ATTACKING"

            # Compute world scrolling BEFORE temporal filtering so walking monsters are caught on stationary frames
            world_scrolling, center_combat_active = self.motion_tracker.update(captured.bgr)

            t0 = time.perf_counter()
            if skip_yolo:
                dets = []
                chosen = None
            else:
                cand_conf = max(0.27, self.config.confidence_threshold - 0.05)
                high_conf = max(0.50, self.config.confidence_threshold + 0.16)
                raw_dets = self.detector.detect(captured.bgr, conf_thresh=cand_conf)
                dets = self.detector.filter_temporal_confirmed(
                    raw_dets,
                    high_conf=high_conf,
                    min_hits=2,
                    max_age_sec=0.55,
                    is_stationary=(not world_scrolling),
                )
                chosen = self.detector.select_nearest(
                    dets,
                    captured.width,
                    captured.height,
                    navigator=self.navigator,
                    frame_bgr=captured.bgr,
                    max_dist_m=float(getattr(self.config, "max_metin_distance_m", 20.0)),
                )

            if self.config.use_hp_bar_detection:
                # In SEARCHING with OCR enabled, only [i][X]-anchored Alfa2 panels are accepted (~0.5 ms vs 10.9 ms!)
                ix_only_scan = (
                    mode == "FARMING"
                    and self._farm_state == "SEARCHING"
                    and self.config.verify_target_name_ocr
                    and not self.hp_detector._locked
                )
                target_status = self.hp_detector.update(captured.bgr, ix_only=ix_only_scan)
            else:
                target_status = TargetStatus()

            hp_visible = target_status.panel_alive
            infer_ms = (time.perf_counter() - t0) * 1000.0
            self._dbg_last_status = target_status
            self._dbg_world_scroll = world_scrolling
            self._dbg_center_combat = center_combat_active

            if mode == "WATCH_ONLY":
                self._step_watch_only(captured, dets, chosen, target_status)
                if self.config.use_hp_bar_detection and target_status.locked and not target_status.panel_alive:
                    self.hp_detector.reset()

            now_perf = time.perf_counter()
            dt = max(1e-4, now_perf - last_ts)
            fps = 0.8 * fps + 0.2 * (1.0 / dt) if fps > 0 else (1.0 / dt)
            last_ts = now_perf
            if mode == "FARMING":
                self.stats.active_farm_sec += min(2.0, dt)

            self._emit_snapshot(captured.bgr, dets, chosen, hp_visible, fps, infer_ms)

            if mode == "FARMING":
                try:
                    self._step_farming(captured, dets, chosen, target_status, world_scrolling, center_combat_active)
                except FailsafeTriggered as exc:
                    self.input.release_all()
                    if self.guard.triggered:
                        self._enter_alarm_state()
                        self._emit_snapshot(captured.bgr, [], None, False, fps, 0.0)
                    elif self.mode == "FARMING":
                        with self._lock:
                            self.mode = "IDLE"
                            self.sub_state = "Güvenlik Durdurması"
                            self.status_text = str(exc)
                        self._dbg(f"Durduruldu: {exc}")
                        self._emit_snapshot(None, [], None, False, fps, 0.0)
                except Exception as exc:
                    logger.exception("Farming loop error")
                    self.input.release_all()
                    with self._lock:
                        self.mode = "IDLE"
                        self.sub_state = "Hata"
                        self.status_text = f"Hata nedeniyle durduruldu: {exc}"
                    self._dbg(f"Hata nedeniyle durduruldu: {exc}")
                    self._emit_snapshot(None, [], None, False, fps, 0.0)

            # Lock quiet ~11 FPS budget (10-12 FPS) on CUDA GPU; light pacing on CPU-only PCs
            if self.detector.using_cuda:
                target_interval = 0.090
                min_sleep = 0.008
            else:
                target_interval = 0.13 if (mode == "FARMING" and not skip_yolo) else 0.16
                min_sleep = 0.015
            loop_elapsed = time.perf_counter() - loop_start
            time.sleep(max(min_sleep, target_interval - loop_elapsed))
