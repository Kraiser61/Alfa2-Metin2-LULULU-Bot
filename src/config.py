"""Configuration and self-contained path isolation for Alfa2 / Metin2 Vision Assistant."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# Keep all library configs strictly inside the application folder
os.environ.setdefault("YOLO_CONFIG_DIR", str(BASE_DIR / ".config" / "ultralytics"))
os.environ.setdefault("TORCH_HOME", str(BASE_DIR / ".config" / "torch"))

MODELS_DIR = BASE_DIR / "models"
MAPS_DIR = BASE_DIR / "maps"
TEMPLATES_DIR = BASE_DIR / "templates"
BOT_CHECK_TEMPLATES_DIR = TEMPLATES_DIR / "bot_check"
ALERTS_DIR = BASE_DIR / "captures" / "alerts"
TEST_SAMPLES_DIR = BASE_DIR / "captures" / "test_samples"
LOGS_DIR = BASE_DIR / "logs"
CONFIG_PATH = BASE_DIR / "config.json"

DEFAULT_BOT_CHECK_KEYWORDS: list[str] = [
    "bot kontrol",
    "dogrulama",
    "guvenlik kontrol",
    "guvenlik kodu",
    "soruyu cevapla",
    "canavarlara vuramazsin",
    "soruyu 5 dakika",
    "oyundan atilirsin",
    "oku yukari cevir",
    "yukari cevir",
    "parcayi bosluga",
    "bosluga kaydir",
    "farkli olan esyaya",
    "esyaya tikla",
    "islemin sonucunu",
    "esyadan kac tane",
    "kucukten buyuge",
    "buyukten kucuge",
    "sirayla tikla",
    "kac tane",
    "kac adet",
    "rakamlari yaz",
    "sayiyi yaz",
    "robot degilim",
    "captcha",
    "dogrulama kodu",
]

# Legacy bare shape words that previously caused false alarms on unrelated text (now matched with context in BotCheckGuard)
_LEGACY_BARE_SHAPE_KEYWORDS: set[str] = {
    "kare", "kareye", "daire", "daireye", "ucgen", "cember",
    "yildiz", "besgen", "altigen", "dikdortgen", "sekil", "sekle",
    "geri al", "tek sayi", "cift sayi", "en buyuk", "en kucuk",
}


MAP_PROFILE_LABELS: dict[str, str] = {
    "genel": "Genel",
    "sohan": "Sohan",
    "kizil_orman": "Kızıl Orman",
}


def models_for_map_profile(profile: str) -> list[str]:
    """Return optimal ONNX model list for the selected map profile."""
    prof = (profile or "sohan").strip().lower()
    if prof not in MAP_PROFILE_LABELS:
        prof = "sohan"
    if (MODELS_DIR / "alfa2_ozel.onnx").exists():
        return ["alfa2_ozel.onnx"]
    if prof == "kizil_orman":
        out: list[str] = []
        if (MODELS_DIR / "genel.onnx").exists():
            out.append("genel.onnx")
        if (MODELS_DIR / "kizil_orman.onnx").exists():
            out.append("kizil_orman.onnx")
        return out or ["genel.onnx"]
    if (MODELS_DIR / "genel.onnx").exists():
        return ["genel.onnx"]
    if (MODELS_DIR / "kizil_orman.onnx").exists():
        return ["kizil_orman.onnx"]
    return ["genel.onnx"]


def default_active_models() -> list[str]:
    return models_for_map_profile("sohan")


@dataclass
class AppConfig:
    window_title_hint: str = "Alfa2"
    map_profile: str = "sohan"  # "genel" | "sohan" | "kizil_orman"
    active_models: list[str] = field(default_factory=default_active_models)
    confidence_threshold: float = 0.32
    nms_threshold: float = 0.45
    top_exclude_px: int = 45
    bottom_exclude_px: int = 115
    center_deadzone_px: int = 38
    attack_duration_sec: float = 16.0
    roam_walk_duration_sec: float = 4.0
    cam_turn_step_sec: float = 0.32  # 12 steps x 0.32s (~3.84s) for slow, clear 360° camera sweep
    max_metin_distance_m: float = 20.0
    hp_stall_timeout_sec: float = 12.0
    hp_stall_min_drop_pct: float = 3.0
    use_hp_bar_detection: bool = True
    skip_contested_stones: bool = True
    camera_rotate_mode: str = "q_e"  # "q_e" or "right_drag"
    roam_move_mode: str = "w_key"  # "w_key", "click_ground", or "none"
    ocr_check_interval_sec: float = 1.5
    bot_check_keywords: list[str] = field(default_factory=lambda: list(DEFAULT_BOT_CHECK_KEYWORDS))
    hotkey_start_resume: str = "numpad7"
    hotkey_pause_stop: str = "numpad8"
    hotkey_silence_alarm: str = "numpad4"
    hotkey_watch_only: str = "numpad9"
    alarm_sound_enabled: bool = True
    verify_target_name_ocr: bool = True
    use_map_navigation: bool = True
    use_atlas_map_scan: bool = False
    use_zone_lock: bool = False
    zone_center_x: int = 0
    zone_center_y: int = 0
    zone_radius: int = 130
    use_patrol_route: bool = False
    patrol_waypoints: list[list[int]] = field(default_factory=list)
    patrol_arrival_radius: int = 10

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "AppConfig":
        if not path.exists():
            cfg = cls()
            cfg.save(path)
            return cfg
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            cfg = cls(**filtered)
            # Auto-migrate legacy H/J hotkeys to NumLock 7 / NumLock 8
            if cfg.hotkey_start_resume.strip().lower() == "h":
                cfg.hotkey_start_resume = "numpad7"
            if cfg.hotkey_pause_stop.strip().lower() == "j":
                cfg.hotkey_pause_stop = "numpad8"
            if cfg.hotkey_watch_only.strip().lower() == "f10":
                cfg.hotkey_watch_only = "numpad9"
            if (
                cfg.hotkey_silence_alarm.strip().lower() == "numpad9"
                and cfg.hotkey_watch_only.strip().lower() == "numpad9"
            ):
                cfg.hotkey_silence_alarm = "numpad4"
            # Prune legacy bare shape words that caused false alarms, and merge current defaults
            cfg.bot_check_keywords = [
                k for k in cfg.bot_check_keywords
                if isinstance(k, str) and k.strip().lower() not in _LEGACY_BARE_SHAPE_KEYWORDS
            ]
            existing_kw = {k.strip().lower() for k in cfg.bot_check_keywords}
            for kw in DEFAULT_BOT_CHECK_KEYWORDS:
                if kw.strip().lower() not in existing_kw:
                    cfg.bot_check_keywords.append(kw)
                    existing_kw.add(kw.strip().lower())
            # Prune non-existent model entries only if at least one available model exists
            existing = [m for m in cfg.active_models if (MODELS_DIR / m).exists()]
            if existing:
                cfg.active_models = existing
            else:
                cfg.active_models = default_active_models()
            return cfg
        except Exception:
            return cls()

    def save(self, path: Path = CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
