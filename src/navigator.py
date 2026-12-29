"""3D ground-plane distance estimation, live minimap (X,Y) reader, and persistent NavGrid obstacle navigator."""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

from .config import AppConfig, MAPS_DIR


def wrap_angle(rad: float) -> float:
    return (rad + math.pi) % (2.0 * math.pi) - math.pi


def bresenham_cells(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    """Integer grid ray traversal from (x0, y0) to (x1, y1) inclusive."""
    cells: list[tuple[int, int]] = []
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    cx, cy = x0, y0
    while True:
        cells.append((cx, cy))
        if cx == x1 and cy == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            cx += sx
        if e2 < dx:
            err += dx
            cy += sy
    return cells


@dataclass
class Stone3DEstimate:
    dist_3d: float
    forward_z: float
    lateral_x: float
    bearing_offset_rad: float


def estimate_stone_3d(det: Any, frame_w: int, frame_h: int) -> Stone3DEstimate:
    """Estimate player-to-stone 3D ground-plane distance and bearing from a 2D bounding box."""
    w = max(1, int(frame_w))
    h = max(1, int(frame_h))
    scale_h = max(0.5, h / 1032.0)

    eff_h = max(float(det.height), float(det.width) * 1.15)
    d_size = (1150.0 * scale_h) / max(10.0, eff_h)

    y_horizon = 0.11 * h
    d_ground = (4370.0 * scale_h) / max(18.0, float(det.y2) - y_horizon)

    d_cam = 0.70 * d_size + 0.30 * d_ground
    fx = 0.675 * w
    alpha = math.atan2(det.center[0] - w * 0.5, fx)

    d_cam_player = 9.0
    lateral_x = d_cam * math.sin(alpha)
    forward_z = d_cam * math.cos(alpha) - d_cam_player
    dist_3d = max(1.0, math.hypot(lateral_x, forward_z))

    # Slight penalty for tiny horizon-tile stones so clear close/mid stones always take priority
    if det.height < 28.0 * scale_h:
        dist_3d += 6.0

    return Stone3DEstimate(
        dist_3d=dist_3d,
        forward_z=forward_z,
        lateral_x=lateral_x,
        bearing_offset_rad=alpha,
    )


_RAW_DIGITS: dict[str, list[str]] = {
    "0": ["###.", "#..#", "#..#", "#..#", "#..#", "#..#", "#..#", "###."],
    "1": ["..#.", "###.", "..#.", "..#.", "..#.", "..#.", "..#.", "####"],
    "2a": ["###.", "...#", "...#", "...#", "..#.", ".#..", "#...", "####"],
    "2b": [".###.", "....#", "....#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3a": ["####", "...#", "...#", ".##.", "...#", "...#", "...#", "###."],
    "3b": [".###.", "....#", "...#.", "..#..", "...##", "....#", "...##", "####."],
    "3c": ["####.", "...#.", "...#.", "..#..", "...#.", "....#", "...#.", "####."],
    "4": ["...##.", "..###.", ".#..#.", "#...#.", "######", "....#.", "....#.", "....#."],
    "5": ["#####", "#....", "#....", "####.", "...##", "....#", "...#.", "####."],
    "6": [".###", "#...", "#...", "####", "#..#", "#..#", "#..#", ".##."],
    "7": ["#####", "...#.", "...#.", "..#..", "..#..", ".#...", ".#...", "#...."],
    "8": [".###.", ".#..#", ".#..#", ".###.", ".#.##", "#...#", "##..#", ".###."],
    "9a": [".##.", "#..#", "#..#", "#..#", "####", "...#", "...#", "###."],
    "9b": [".###.", ".#..#", "##..#", ".#..#", ".####", "....#", "...##", ".###."],
    "9c": [".###.", "#..#.", "#...#", "#...#", ".####", "...#.", "...#.", ".##.."],
}


class MinimapCoordReader:
    """Fast (~1 ms) auto-anchoring bitmap reader for Alfa2 top-right world coordinates (X, Y)."""

    def __init__(self) -> None:
        self._templates: list[tuple[str, np.ndarray]] = []
        for key, rows in _RAW_DIGITS.items():
            arr = np.array([[1.0 if ch == "#" else 0.0 for ch in r] for r in rows], dtype=np.float32)
            norm = cv2.resize(arr, (6, 8), interpolation=cv2.INTER_LINEAR)
            self._templates.append((key[0], norm))

    def _match_digit(self, mask_u8: np.ndarray) -> tuple[str, float]:
        resized = cv2.resize(mask_u8.astype(np.float32), (6, 8), interpolation=cv2.INTER_LINEAR)
        best_d = "?"
        best_err = 999.0
        for digit, tmpl in self._templates:
            err = float(np.mean(np.abs(resized - tmpl)))
            if err < best_err:
                best_err = err
                best_d = digit
        return best_d, best_err

    def read(
        self, frame_bgr: np.ndarray
    ) -> tuple[Optional[tuple[int, int]], Optional[tuple[int, int]]]:
        """Return ((world_x, world_y), (minimap_cx, minimap_cy)) or (None, None) if unreadable."""
        if frame_bgr is None or frame_bgr.size == 0:
            return None, None
        h, w = frame_bgr.shape[:2]
        if w < 400 or h < 300:
            return None, None

        x1 = max(0, w - max(185, int(215 * (w / 1920.0))))
        x2 = max(x1 + 1, w - 6)
        y1 = max(60, int(h * 0.08))
        y2 = min(h, max(275, int(h * 0.30)))
        if (x2 - x1) < 40 or (y2 - y1) < 20:
            return None, None

        roi = frame_bgr[y1:y2, x1:x2]
        b, g, r = cv2.split(roi)
        min_c = np.minimum(np.minimum(r, g), b)
        max_c = np.maximum(np.maximum(r, g), b)
        white = ((min_c >= 200) & ((max_c - min_c) <= 38)).astype(np.uint8)

        num_l, labels, stats, _ = cv2.connectedComponentsWithStats(white)
        if num_l <= 3:
            return None, None

        comps: list[tuple[int, int, int, int, int]] = []
        for idx in range(1, num_l):
            cx, cy, cw, ch, area = stats[idx]
            if area >= 2:
                comps.append((int(cx), int(cy), int(cw), int(ch), idx))

        commas = [c for c in comps if 1 <= c[2] <= 3 and 2 <= c[3] <= 5]
        commas.sort(key=lambda c: c[1], reverse=True)

        min_dh = max(5, int(round(7 * (h / 1032.0))))
        max_dh = max(10, int(round(11 * (h / 1032.0))))
        for cx, cy, _cw, _ch, _idx in commas:
            line_digits = [
                c
                for c in comps
                if min_dh <= c[3] <= max_dh and 3 <= c[2] <= 7 and abs((c[1] + c[3]) - (cy + 2)) <= 2
            ]
            left_d = sorted([c for c in line_digits if (cx - 34) <= c[0] < cx], key=lambda c: c[0])
            right_d = sorted([c for c in line_digits if cx < c[0] <= (cx + 38)], key=lambda c: c[0])
            if not (1 <= len(left_d) <= 4 and 1 <= len(right_d) <= 4):
                continue

            lx_chars: list[str] = []
            rx_chars: list[str] = []
            errs: list[float] = []
            for d in left_d:
                glyph = (labels[d[1] : d[1] + d[3], d[0] : d[0] + d[2]] == d[4]).astype(np.uint8)
                ch_d, err = self._match_digit(glyph)
                lx_chars.append(ch_d)
                errs.append(err)
            for d in right_d:
                glyph = (labels[d[1] : d[1] + d[3], d[0] : d[0] + d[2]] == d[4]).astype(np.uint8)
                ch_d, err = self._match_digit(glyph)
                rx_chars.append(ch_d)
                errs.append(err)

            if not errs or (sum(errs) / len(errs)) > 0.34:
                continue
            sx, sy = "".join(lx_chars), "".join(rx_chars)
            if not (sx.isdigit() and sy.isdigit()):
                continue
            wx, wy = int(sx), int(sy)
            if 0 <= wx <= 1536 and 0 <= wy <= 1536:
                mm_cx = x1 + cx
                mm_cy = max(45, y1 + cy - 110)
                return (wx, wy), (mm_cx, mm_cy)

        return None, None


class MapNavigator:
    """Persistent self-learning obstacle/walkable grid, camera yaw tracker, and world-space blacklist."""

    CELL_SIZE = 3
    MAX_CELLS = 25000

    def __init__(self, config: AppConfig, save_path: Optional[Path] = None) -> None:
        self.config = config
        self.save_path = Path(save_path) if save_path is not None else (MAPS_DIR / "nav_default.json")
        self.coord_reader = MinimapCoordReader()

        self.player_xy: Optional[tuple[int, int]] = None
        self.minimap_center: Optional[tuple[int, int]] = None
        self.heading_rad: Optional[float] = None
        self._last_valid_xy_ts: float = 0.0
        self._pending_jump_samples: list[tuple[int, int]] = []

        self._prev_horizon_strip: Optional[np.ndarray] = None
        self._move_anchor: Optional[tuple[int, int, float, float]] = None  # (wx, wy, ts, alpha)
        self._last_turn_key: Optional[str] = None
        self._e_yaw_sign: float = 1.0

        self.walkable: dict[tuple[int, int], int] = {}
        self.blocked: dict[tuple[int, int], int] = {}
        self._world_blacklist: list[tuple[float, float, float, float]] = []  # (wx, wy, radius, expire_ts)
        self._bearing_blacklist: list[tuple[float, float, float]] = []  # (world_bearing, dist_3d, expire_ts)

        self._dirty: bool = False
        self._last_save_ts: float = time.time()
        self._load()

    @property
    def walkable_count(self) -> int:
        return len(self.walkable)

    @property
    def blocked_count(self) -> int:
        return len(self.blocked)

    def _to_cell(self, wx: int, wy: int) -> tuple[int, int]:
        return wx // self.CELL_SIZE, wy // self.CELL_SIZE

    def _load(self) -> None:
        if not self.save_path.exists():
            return
        max_cell = 1536 // self.CELL_SIZE
        try:
            data = json.loads(self.save_path.read_text(encoding="utf-8"))
            for key, val in data.get("walkable", {}).items():
                parts = key.split(",")
                if len(parts) == 2:
                    cx, cy = int(parts[0]), int(parts[1])
                    if 0 <= cx <= max_cell and 0 <= cy <= max_cell:
                        self.walkable[(cx, cy)] = int(val)
            for key, val in data.get("blocked", {}).items():
                parts = key.split(",")
                if len(parts) == 2:
                    cx, cy = int(parts[0]), int(parts[1])
                    if 0 <= cx <= max_cell and 0 <= cy <= max_cell:
                        self.blocked[(cx, cy)] = int(val)
        except Exception:
            pass

    def save(self, force: bool = False) -> None:
        if not force and (not self._dirty or (time.time() - self._last_save_ts) < 60.0):
            return
        try:
            self.save_path.parent.mkdir(parents=True, exist_ok=True)
            # Prune oldest/lowest-weight entries if exceeding MAX_CELLS
            if len(self.walkable) > self.MAX_CELLS:
                keep = sorted(self.walkable.items(), key=lambda kv: kv[1], reverse=True)[: self.MAX_CELLS]
                self.walkable = dict(keep)
            if len(self.blocked) > self.MAX_CELLS:
                keep = sorted(self.blocked.items(), key=lambda kv: kv[1], reverse=True)[: self.MAX_CELLS]
                self.blocked = dict(keep)
            payload = {
                "walkable": {f"{k[0]},{k[1]}": int(v) for k, v in self.walkable.items()},
                "blocked": {f"{k[0]},{k[1]}": int(v) for k, v in self.blocked.items()},
            }
            self.save_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            self._dirty = False
            self._last_save_ts = time.time()
        except Exception:
            pass

    def clear_blacklists(self) -> None:
        self._world_blacklist.clear()
        self._bearing_blacklist.clear()

    def reset_tracking(self) -> None:
        self._prev_horizon_strip = None
        self._move_anchor = None
        self._pending_jump_samples.clear()
        self._last_turn_key = None

    def notify_camera_turn(self, key: str) -> None:
        if key in ("q", "e"):
            self._last_turn_key = key

    def _update_optical_yaw(self, frame_bgr: np.ndarray) -> bool:
        """Update camera heading via horizon phase correlation; returns True if a large rotation occurred."""
        h, w = frame_bgr.shape[:2]
        if w < 400 or h < 300:
            return False
        y1, y2 = int(h * 0.14), int(h * 0.26)
        x1, x2 = int(w * 0.18), int(w * 0.82)
        if (y2 - y1) < 20 or (x2 - x1) < 100:
            return False

        strip = cv2.cvtColor(frame_bgr[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
        small = cv2.resize(strip, (320, 48), interpolation=cv2.INTER_AREA).astype(np.float32)

        rotated_big = False
        if self._prev_horizon_strip is not None and self._prev_horizon_strip.shape == small.shape:
            try:
                (shift_x, shift_y), response = cv2.phaseCorrelate(self._prev_horizon_strip, small)
                if response >= 0.25 and abs(shift_y) < 8.0 and abs(shift_x) >= 0.6:
                    scale_back_x = (x2 - x1) / 320.0
                    fx = 0.675 * w
                    delta_yaw = -(shift_x * scale_back_x) / fx
                    if abs(shift_x) >= 2.5 and self._last_turn_key in ("q", "e") and abs(delta_yaw) >= 0.02:
                        self._e_yaw_sign = (
                            (1.0 if delta_yaw > 0 else -1.0)
                            if self._last_turn_key == "e"
                            else (-1.0 if delta_yaw > 0 else 1.0)
                        )
                        self._last_turn_key = None
                    if self.heading_rad is not None:
                        self.heading_rad = wrap_angle(self.heading_rad + delta_yaw)
                    if abs(shift_x) >= 4.0:
                        rotated_big = True
            except Exception:
                pass

        self._prev_horizon_strip = small
        return rotated_big

    def update_pose(
        self, frame_bgr: np.ndarray, commanded_screen_alpha: float = 0.0
    ) -> Optional[tuple[int, int]]:
        """Update live world (X,Y), walkable NavGrid cell, and calibrated camera heading."""
        if frame_bgr is None or frame_bgr.size == 0:
            return self.player_xy

        rotated_big = self._update_optical_yaw(frame_bgr)
        if rotated_big:
            self._move_anchor = None

        coords, mm_center = self.coord_reader.read(frame_bgr)
        if mm_center is not None:
            self.minimap_center = mm_center

        now = time.time()
        if coords is None:
            return self.player_xy

        wx, wy = coords
        # Outlier / warp filter: large sudden jumps require 3 consistent frames
        if self.player_xy is not None and (now - self._last_valid_xy_ts) < 1.5:
            jump = math.hypot(wx - self.player_xy[0], wy - self.player_xy[1])
            if jump > 90.0:
                self._pending_jump_samples.append((wx, wy))
                if len(self._pending_jump_samples) < 3:
                    return self.player_xy
                recent = self._pending_jump_samples[-3:]
                spread = max(
                    math.hypot(recent[i][0] - recent[j][0], recent[i][1] - recent[j][1])
                    for i in range(3)
                    for j in range(i + 1, 3)
                )
                if spread > 25.0:
                    self._pending_jump_samples = self._pending_jump_samples[-2:]
                    return self.player_xy
                # Confirmed map teleport / warp
                self._pending_jump_samples.clear()
                self._move_anchor = None
                self.clear_blacklists()
            else:
                self._pending_jump_samples.clear()

        self.player_xy = (wx, wy)
        self._last_valid_xy_ts = now

        # Record traversed walkable cell
        if self.config.use_map_navigation:
            cell = self._to_cell(wx, wy)
            self.walkable[cell] = self.walkable.get(cell, 0) + 1
            if self.blocked.get(cell, 0) <= 1 and cell in self.blocked:
                del self.blocked[cell]
            self._dirty = True
            self.save(force=False)

        # Ground-truth camera heading calibration from actual world movement
        if self._move_anchor is None:
            self._move_anchor = (wx, wy, now, commanded_screen_alpha)
        else:
            ax, ay, _ats, a_alpha = self._move_anchor
            if abs(commanded_screen_alpha - a_alpha) > 0.12:
                self._move_anchor = (wx, wy, now, commanded_screen_alpha)
            else:
                dist = math.hypot(wx - ax, wy - ay)
                if dist >= 3.0:
                    move_angle = math.atan2(wy - ay, wx - ax)
                    cal_heading = wrap_angle(move_angle - commanded_screen_alpha)
                    if self.heading_rad is None:
                        self.heading_rad = cal_heading
                    else:
                        sx = 0.75 * math.cos(cal_heading) + 0.25 * math.cos(self.heading_rad)
                        sy = 0.75 * math.sin(cal_heading) + 0.25 * math.sin(self.heading_rad)
                        self.heading_rad = math.atan2(sy, sx)
                    self._move_anchor = (wx, wy, now, commanded_screen_alpha)

        return self.player_xy

    def project_stone_world(
        self, det: Any, frame_w: int, frame_h: int
    ) -> tuple[Stone3DEstimate, Optional[tuple[int, int]]]:
        """Compute 3D estimate and projected world (X, Y) coordinates for a detected stone."""
        est = estimate_stone_3d(det, frame_w, frame_h)
        if self.player_xy is None or self.heading_rad is None:
            return est, None
        px, py = self.player_xy
        rel_bearing = math.atan2(est.lateral_x, max(1.0, est.forward_z))
        stone_angle = wrap_angle(self.heading_rad + rel_bearing)
        sx = int(round(px + est.dist_3d * math.cos(stone_angle)))
        sy = int(round(py + est.dist_3d * math.sin(stone_angle)))
        return est, (sx, sy)

    def _prune_blacklists(self) -> None:
        now = time.time()
        self._world_blacklist = [b for b in self._world_blacklist if b[3] > now]
        self._bearing_blacklist = [b for b in self._bearing_blacklist if b[2] > now]

    def add_world_blacklist(
        self,
        world_xy: Optional[tuple[int, int]],
        det_est: Optional[Stone3DEstimate] = None,
        duration_sec: float = 75.0,
        radius_world: float = 13.0,
    ) -> None:
        exp = time.time() + max(1.0, duration_sec)
        if world_xy is not None:
            self._world_blacklist.append((float(world_xy[0]), float(world_xy[1]), float(radius_world), exp))
        if self.heading_rad is not None and det_est is not None:
            rel_bearing = math.atan2(det_est.lateral_x, max(1.0, det_est.forward_z))
            wb = wrap_angle(self.heading_rad + rel_bearing)
            self._bearing_blacklist.append((wb, float(det_est.dist_3d), exp))

    def is_stone_blacklisted(
        self,
        world_xy: Optional[tuple[int, int]],
        det_est: Optional[Stone3DEstimate] = None,
    ) -> bool:
        self._prune_blacklists()
        if world_xy is not None:
            wx, wy = float(world_xy[0]), float(world_xy[1])
            for bx, by, rad, _ in self._world_blacklist:
                if math.hypot(wx - bx, wy - by) <= rad:
                    return True
        elif self.heading_rad is not None and det_est is not None:
            rel_bearing = math.atan2(det_est.lateral_x, max(1.0, det_est.forward_z))
            wb = wrap_angle(self.heading_rad + rel_bearing)
            for b_ang, b_dist, _ in self._bearing_blacklist:
                ang_diff = abs(wrap_angle(wb - b_ang))
                if ang_diff < 0.22 and abs(det_est.dist_3d - b_dist) < max(8.0, 0.30 * b_dist):
                    return True
        return False

    def record_collision(
        self, target_world_xy: Optional[tuple[int, int]], screen_alpha: float = 0.0
    ) -> None:
        """Mark mountain/wall cells ahead of the player in NavGrid so future rays avoid them."""
        if not self.config.use_map_navigation or self.player_xy is None:
            return
        px, py = self.player_xy
        dir_angle: Optional[float] = None
        if target_world_xy is not None:
            dx = target_world_xy[0] - px
            dy = target_world_xy[1] - py
            if math.hypot(dx, dy) >= 2.0:
                dir_angle = math.atan2(dy, dx)
        if dir_angle is None and self.heading_rad is not None:
            dir_angle = wrap_angle(self.heading_rad + screen_alpha)
        if dir_angle is None:
            return

        cos_a, sin_a = math.cos(dir_angle), math.sin(dir_angle)
        perp_x, perp_y = -sin_a, cos_a

        marked_cells: set[tuple[int, int]] = set()
        for dist_ahead in (3.5, 6.0):
            bx = px + cos_a * dist_ahead
            by = py + sin_a * dist_ahead
            for lateral in (-float(self.CELL_SIZE), 0.0, float(self.CELL_SIZE)):
                cx = int(round(bx + perp_x * lateral))
                cy = int(round(by + perp_y * lateral))
                marked_cells.add(self._to_cell(cx, cy))

        player_cell = self._to_cell(px, py)
        for cell in marked_cells:
            if cell == player_cell:
                continue
            if self.walkable.get(cell, 0) >= 3:
                continue
            self.blocked[cell] = min(20, self.blocked.get(cell, 0) + 2)
        self._dirty = True
        self.save(force=False)

    def is_ray_blocked(self, target_world_xy: Optional[tuple[int, int]]) -> bool:
        """Return True if straight-line path from player to target crosses confirmed blocked cells."""
        if not self.config.use_map_navigation or self.player_xy is None or target_world_xy is None:
            return False
        start_c = self._to_cell(*self.player_xy)
        end_c = self._to_cell(*target_world_xy)
        if start_c == end_c:
            return False
        cells = bresenham_cells(start_c[0], start_c[1], end_c[0], end_c[1])
        if len(cells) <= 2:
            return False
        for cell in cells[1:-1]:
            if self.blocked.get(cell, 0) >= 2 and self.walkable.get(cell, 0) < 3:
                return True
        return False

    @staticmethod
    def _is_minimap_water_pixel(b_v: int, g_v: int, r_v: int) -> bool:
        return (b_v > r_v + 14) and (b_v >= g_v + 4) and (b_v >= 45)

    def _minimap_wedge_openness(self, frame_bgr: np.ndarray, angle_rad: float) -> float:
        """Sample circular minimap along angle_rad to score open walkable terrain vs dark cliffs/water."""
        if frame_bgr is None or self.minimap_center is None:
            return 0.0
        h, w = frame_bgr.shape[:2]
        mcx, mcy = self.minimap_center
        if not (55 <= mcx < w - 10 and 55 <= mcy < h - 10):
            return 0.0

        open_px = 0
        cliff_or_water_px = 0
        red_dot_px = 0
        total = 0
        for da in (-0.28, -0.14, 0.0, 0.14, 0.28):
            a = angle_rad + da
            ca, sa = math.cos(a), math.sin(a)
            for r in range(10, 44, 3):
                px = int(round(mcx + ca * r))
                py = int(round(mcy + sa * r))
                if 0 <= px < w and 0 <= py < h:
                    b_v, g_v, r_v = int(frame_bgr[py, px, 0]), int(frame_bgr[py, px, 1]), int(frame_bgr[py, px, 2])
                    total += 1
                    if r_v > 140 and g_v < 58 and b_v < 58:
                        red_dot_px += 1
                        open_px += 1
                    else:
                        v = max(r_v, g_v, b_v)
                        is_water = self._is_minimap_water_pixel(b_v, g_v, r_v)
                        if v < 40 or is_water:
                            cliff_or_water_px += 1
                        elif v >= 48:
                            open_px += 1
        if total == 0:
            return 0.0
        return (open_px / total) + 0.35 * (red_dot_px / total) - 1.5 * (cliff_or_water_px / total)

    def _navgrid_direction_score(self, angle_rad: float, max_dist: float = 18.0) -> float:
        if self.player_xy is None:
            return 0.0
        px, py = self.player_xy
        tx = int(round(px + math.cos(angle_rad) * max_dist))
        ty = int(round(py + math.sin(angle_rad) * max_dist))
        cells = bresenham_cells(px // self.CELL_SIZE, py // self.CELL_SIZE, tx // self.CELL_SIZE, ty // self.CELL_SIZE)
        score = 0.0
        for c in cells[1:]:
            b_sc = self.blocked.get(c, 0)
            w_sc = self.walkable.get(c, 0)
            if b_sc >= 2 and w_sc < 3:
                score -= 3.0
            elif w_sc > 0:
                score += 0.45
        return score

    def choose_detour_side(self, frame_bgr: np.ndarray, screen_alpha: float = 0.0) -> str:
        """Choose 'a' (left) or 'd' (right) lateral detour based on NavGrid + minimap + 3D openness."""
        left_score = 0.0
        right_score = 0.0

        if self.heading_rad is not None:
            base_ang = wrap_angle(self.heading_rad + screen_alpha)
            left_ang = wrap_angle(base_ang - math.pi * 0.5)
            right_ang = wrap_angle(base_ang + math.pi * 0.5)
            left_score += self._navgrid_direction_score(left_ang, max_dist=16.0)
            right_score += self._navgrid_direction_score(right_ang, max_dist=16.0)
            left_score += 2.0 * self._minimap_wedge_openness(frame_bgr, left_ang)
            right_score += 2.0 * self._minimap_wedge_openness(frame_bgr, right_ang)

        # Also check 3D screen left vs right lower terrain brightness (steep shadow slopes are darker)
        if frame_bgr is not None and frame_bgr.size > 0:
            h, w = frame_bgr.shape[:2]
            y1, y2 = int(h * 0.40), int(h * 0.72)
            left_roi = frame_bgr[y1:y2, int(w * 0.06) : int(w * 0.34)]
            right_roi = frame_bgr[y1:y2, int(w * 0.66) : int(w * 0.94)]
            if left_roi.size > 0 and right_roi.size > 0:
                left_score += float(np.mean(left_roi)) / 120.0
                right_score += float(np.mean(right_roi)) / 120.0

        return "a" if left_score >= right_score else "d"
