"""Bot-Control / Anti-Bot Verification Guard (STRICTLY STOP-AND-ALARM ONLY).

This module NEVER clicks, types into, solves, or bypasses any verification or CAPTCHA dialog.
When a verification popup is detected (via user-saved header template or native Windows 11 Turkish OCR),
it immediately raises the alarm flag so the engine releases all inputs, pauses, plays an audible alert,
and saves a screenshot for the human user to handle manually.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import math
import re
import struct
import subprocess
import threading
import time
import wave
import winsound
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from .config import ALERTS_DIR, AppConfig, BASE_DIR, BOT_CHECK_TEMPLATES_DIR

logger = logging.getLogger("alfa2_vision")

_TR_FOLD = str.maketrans({
    "ç": "c",
    "Ç": "c",
    "ğ": "g",
    "Ğ": "g",
    "ı": "i",
    "İ": "i",
    "I": "i",
    "ö": "o",
    "Ö": "o",
    "ş": "s",
    "Ş": "s",
    "ü": "u",
    "Ü": "u",
})


def normalize_tr(text: str) -> str:
    return " ".join(text.translate(_TR_FOLD).lower().split())


_MONSTER_NAME_TOKENS: tuple[str, ...] = (
    "domuz",
    "yaban",
    "yabani",
    "ayi",
    "kaplan",
    "kurt",
    "okcu",
    "asker",
    "general",
    "kopek",
    "ordek",
    "maymun",
    "orumcek",
    "akrep",
    "yilan",
    "haydut",
    "buyucu",
    "muhafiz",
    "sovalye",
    "savasci",
    "dev ",
    "gulyabani",
    "iskelet",
    "kahverengi",
    "beyaz ",
    "kirmizi",
    "lanetli",
    "lanehi",
    "vahsi",
    "guclu",
    "cilgin",
    "boz ",
    "tigris",
    "lykos",
    "bera",
    "scrofa",
    "chuong",
    "mahon",
    "jinhee",
    "eunjung",
    "serang",
    "mijung",
    "goopae",
    "siyah ruzgar",
    "yeminli",
    "piyade",
    "usak",
    "deli",
    "deh",
    "oku",
    "olcu",
    "setaou",
    "golem",
    "yeti",
    "mistik",
    "avci",
    "komutan",
    "lider",
    "zombi",
    "kurbaga",
    "ac ",
    "hastal",
    "hastalik",
    "hastalikli",
    "kizgin",
    "kagin",
    "kngin",
    "mizrak",
    "buz ",
    "buzul",
    "buyulu buz",
    "arslan",
    "bocek",
    "bocegi",
    "buz adam",
    "iskence",
    "cellat",
    "kibirli",
    "albay",
    "nisanci",
    "dokuz kuyruk",
    "katil balina",
    "balina",
    "acimasiz",
    "hayalet",
    "agac",
    "sogut",
    "koku",
    "orman perisi",
    "peri",
    "kotu agac",
    "dev hayalet",
)

_METIN_NAME_STEMS: tuple[str, ...] = (
    "metin",
    "metni",
    "metini",
    "metir",
    "metih",
    "mebni",
    "melin",
    "mctin",
    "mebn",
    "meon",
    "metn",
    "mdini",
    "mdin",
    "mani",
    "moni",
    "tasi",
    "savas",
    "dovus",
    "hirs",
    "siyah",
    "siydi",
    "karanlik",
    "karaahk",
    "karaa",
    "kiskanclik",
    "kiskanchk",
    "kiskan",
    "golge",
    "dayaniklilik",
    "dayanik",
    "seytan",
    "seyon",
    "seybn",
    "olum",
    "katil",
    "pung",
    "maan",
    "tuyoung",
    "tu young",
    "young",
    "jeon",
    "jeon un",
    "jeonun",
)


def classify_target_panel_name(raw_text: str) -> str:
    """Classify top-center target panel OCR text as METIN, NON_METIN, or UNKNOWN (blacklist-first)."""
    if not raw_text:
        return "UNKNOWN"
    # Strip any trailing '%XX.X' percentage text picked up on wider crops
    cleaned = re.sub(r"\s*%\s*\d+[\d.,]*\s*$", "", raw_text)
    cleaned = re.sub(r"[•·]+", "", cleaned)
    cleaned = cleaned.replace(".", " ")
    norm = normalize_tr(cleaned)
    if not norm:
        return "UNKNOWN"

    # Explicit monster blacklist first (prevents 'Siyah Ayı', 'Lanetli Ayı', 'Kızgın Hastal. Mızrakçı', etc.)
    padded = f" {norm} "
    has_strong_metin = any(
        tok in norm for tok in ("metin", "metni", "metini", "metir", "metih", "mdini", "mebni", "mebn", "meon")
    )
    if not has_strong_metin:
        for mtok in _MONSTER_NAME_TOKENS:
            if mtok in padded:
                return "NON_METIN"

    # Fuzzy Metin stems (handles real Alfa2 WinRT OCR glitches)
    for tok in _METIN_NAME_STEMS:
        if tok in norm:
            return "METIN"
    words = set(re.split(r"[^a-z]+", norm))
    if words & {"sav", "say", "ruh", "siy"}:
        return "METIN"

    # Default safely to UNKNOWN (never false-reject garbled Metin stones!)
    return "UNKNOWN"


def parse_target_panel_hp_pct(raw_text: str) -> Optional[float]:
    """Parse target HP percentage from Alfa2 OCR text (prefers trailing match, handles '96100.0' glitch)."""
    if not raw_text:
        return None
    # Match trailing '%XX.X' or WinRT's '% -> 96' glitch (e.g. '96100.0', '9690.0'); ignore leading 'Lv.35 -> %35'
    cleaned = raw_text.strip()
    trailing_matches: list[float] = []
    for pat in (
        r"(?:^|\s)%\s*(\d{1,3}[.,]\d+)",
        r"(?:^|\s)(\d{1,3}[.,]\d+)\s*%",
        r"(?:^|\s)96(100[.,]0|[1-9]?\d[.,]\d)\b",
    ):
        for m in re.finditer(pat, cleaned):
            # Ignore 'Lv.35' misread as '%35' when followed by text and no decimal
            try:
                val = float(m.group(1).replace(",", "."))
                if 0.0 <= val <= 100.0:
                    trailing_matches.append(val)
            except ValueError:
                continue
    if trailing_matches:
        return trailing_matches[-1]
    # Strict integer fallback ONLY if positioned near end of string
    m_end = re.search(r"%\s*(\d{1,3})\s*$", cleaned)
    if m_end:
        try:
            val = float(m_end.group(1))
            if 0.0 <= val <= 100.0:
                return val
        except ValueError:
            pass
    return None


def build_alarm_wav_bytes() -> bytes:
    """Synthesize a loud in-memory 44.1 kHz 16-bit mono dual-tone siren (1050 / 1620 / 1050 Hz)."""
    sample_rate = 44100
    segments = [
        (1050.0, 0.24),
        (0.0, 0.04),
        (1620.0, 0.26),
        (0.0, 0.04),
        (1050.0, 0.24),
    ]
    frames = bytearray()
    for freq, dur in segments:
        n_samples = int(round(sample_rate * dur))
        if freq <= 0.0:
            frames.extend(b"\x00\x00" * n_samples)
            continue
        fade = min(n_samples // 6, int(sample_rate * 0.012))
        for i in range(n_samples):
            env = 1.0
            if fade > 0:
                if i < fade:
                    env = i / fade
                elif i >= n_samples - fade:
                    env = (n_samples - 1 - i) / fade
            val = int(round(29000.0 * env * math.sin(2.0 * math.pi * freq * (i / sample_rate))))
            frames.extend(struct.pack("<h", max(-32767, min(32767, val))))

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class WindowsOcrClient:
    """Persistent subprocess wrapper around tools/win_ocr_worker.ps1 (Windows 11 native tr OCR)."""

    def __init__(self) -> None:
        self._proc: Optional[subprocess.Popen[str]] = None
        self._lock = threading.RLock()
        self._ready = False
        self.lang = ""
        self._worker_script = BASE_DIR / "tools" / "win_ocr_worker.ps1"
        self._next_start_retry_ts: float = 0.0
        self._warned_unavailable: bool = False

    def start(self) -> bool:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return self._ready
            now = time.time()
            if now < self._next_start_retry_ts:
                return False
            if not self._worker_script.exists():
                self._next_start_retry_ts = now + 120.0
                if not self._warned_unavailable:
                    self._warned_unavailable = True
                    logger.warning("Windows OCR worker script missing: %s", self._worker_script)
                return False
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            try:
                self._proc = subprocess.Popen(
                    [
                        "powershell.exe",
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(self._worker_script),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    creationflags=creation_flags,
                )
                ready_line = self._proc.stdout.readline() if self._proc.stdout else ""
                if ready_line:
                    info = json.loads(ready_line.strip())
                    self._ready = bool(info.get("ready", False))
                    self.lang = str(info.get("lang", ""))
                else:
                    self._ready = False
            except Exception as exc:
                self._ready = False
                if not self._warned_unavailable:
                    self._warned_unavailable = True
                    logger.warning("Windows OCR startup failed: %s", exc)
            if not self._ready:
                self._next_start_retry_ts = time.time() + 120.0
                if self._proc is not None:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
                    self._proc = None
                if not self._warned_unavailable:
                    self._warned_unavailable = True
                    logger.warning("Windows OCR engine unavailable; backing off retries for 120s.")
            return self._ready

    def _send_line(self, payload: str) -> str:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                if not self.start():
                    return ""
            if not self._ready or not self._proc or not self._proc.stdin or not self._proc.stdout:
                return ""
            try:
                self._proc.stdin.write(payload + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
                if not line:
                    self._ready = False
                    return ""
                data = json.loads(line.strip())
                return str(data.get("text", "")) if data.get("ok") else ""
            except Exception:
                self._ready = False
                return ""

    def read_image_bgr(self, img_bgr: np.ndarray) -> str:
        """Zero-disk lossless PNG-in-memory OCR via persistent WinRT worker."""
        if img_bgr is None or img_bgr.size == 0:
            return ""
        ok, buf = cv2.imencode(".png", img_bgr, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not ok or buf is None:
            return ""
        b64 = base64.b64encode(buf.tobytes()).decode("ascii")
        return self._send_line("B64:" + b64)

    def close(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                try:
                    if self._proc.stdin:
                        self._proc.stdin.write("EXIT\n")
                        self._proc.stdin.flush()
                    self._proc.wait(timeout=2.0)
                except Exception:
                    try:
                        self._proc.kill()
                    except Exception:
                        pass
            self._proc = None
            self._ready = False


class BotCheckGuard:
    """Two-layer passive watcher: fast OpenCV templates + background Windows 11 Turkish OCR."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._ocr = WindowsOcrClient()
        # Separate lazy OCR worker for small target-name crops so background captcha OCR never blocks main loop
        self._target_ocr = WindowsOcrClient()
        self._templates: list[tuple[str, np.ndarray]] = []
        self._target_ocr_lock = threading.Lock()
        self._on_alarm: Optional[Callable[[], None]] = None

        self._lock = threading.RLock()
        self.triggered: bool = False
        self.trigger_reason: str = ""
        self.last_alert_image: Optional[Path] = None
        self.last_ocr_text: str = ""

        self._alarm_active = threading.Event()
        self._alarm_thread: Optional[threading.Thread] = None
        self._snooze_until_ts: float = 0.0
        self._chat_snooze_until_ts: float = 0.0
        self._check_gen: int = 0
        self._alarm_wav: bytes = build_alarm_wav_bytes()

        self._ocr_busy = False
        self._last_ocr_ts = 0.0

        self.reload_templates()

    @property
    def is_alarm_ringing(self) -> bool:
        return self._alarm_active.is_set()

    def set_on_alarm(self, callback: Optional[Callable[[], None]]) -> None:
        with self._lock:
            self._on_alarm = callback

    def reload_templates(self) -> int:
        BOT_CHECK_TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
        loaded: list[tuple[str, np.ndarray]] = []
        for p in sorted(BOT_CHECK_TEMPLATES_DIR.glob("*.png")):
            img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if img is not None and img.size > 0 and img.shape[0] >= 8 and img.shape[1] >= 8:
                loaded.append((p.name, img))
        with self._lock:
            self._templates = loaded
        return len(loaded)

    def _normalized_keywords(self) -> list[str]:
        return [normalize_tr(k) for k in self.config.bot_check_keywords if k.strip()]

    def _match_text(self, raw_text: str) -> Optional[str]:
        norm = normalize_tr((raw_text or "").replace(".", " "))
        if not norm:
            return None
        for kw in self._normalized_keywords():
            if kw and kw in norm:
                return f"OCR anahtar kelime: '{kw}'"
        # Context-paired shape/color verification prompt check (prevents false alarms on bare words like 'kare')
        tokens = [t for t in re.split(r"[^a-z0-9]+", norm) if t]
        words = set(tokens)
        action_or_prompt = bool(
            words
            & {
                "tikla", "tiklayin", "tiklayiniz", "sec", "secin", "seciniz",
                "kac", "tane", "adet", "sirayla", "kontrol", "dogrulama", "soruyu", "cevapla",
            }
        )
        color_words = {"yesil", "kirmizi", "mavi", "sari", "mor", "turuncu", "pembe", "beyaz", "siyah"}
        shape_words = {
            "ucgen", "ucgene", "kare", "kareye", "daire", "daireye",
            "cember", "cembere", "yildiz", "yildiza", "besgen", "besgene",
            "altigen", "altigene", "dikdortgen", "dikdortgene", "sekil", "sekle",
        }
        # Trigger if a shape word appears right near a color (<=2 tokens apart) OR paired with an action/prompt word
        for idx, tok in enumerate(tokens):
            if tok in shape_words:
                window = set(tokens[max(0, idx - 2) : min(len(tokens), idx + 3)])
                if (window & color_words) or action_or_prompt:
                    return f"OCR şekil/renk doğrulama: '{tok}'"
        color_hit = next((w for w in color_words if w in words), None)
        if color_hit and any(w in words for w in ("tikla", "tiklayin", "tiklayiniz", "sec", "secin", "butona")):
            return f"OCR renk doğrulama: '{color_hit}'"
        secondary_hits = [w for w in ("tikla", "resim", "rakam", "sekil", "sayiyi", "yaziniz") if w in words]
        if len(secondary_hits) >= 2:
            return f"OCR doğrulama ifadesi: {', '.join(secondary_hits)}"
        return None

    def _check_alfa2_modal_box(self, frame_bgr: np.ndarray) -> Optional[str]:
        """Fast (<1 ms) visual detector for Alfa2's centered dark verification modal box."""
        if frame_bgr is None or frame_bgr.size == 0:
            return None
        h, w = frame_bgr.shape[:2]
        if w < 640 or h < 400:
            return None
        u = max(0.5, min(w / 1920.0, h / 1032.0))
        cx, cy = w // 2, h // 2

        vy1, vy2 = max(0, int(cy - 180 * u)), min(h, int(cy + 140 * u))
        hx1, hx2 = max(0, int(cx - 140 * u)), min(w, int(cx + 140 * u))
        lx1, lx2 = max(0, int(cx - 210 * u)), max(1, int(cx - 110 * u))
        rx1, rx2 = min(w - 1, int(cx + 110 * u)), min(w, int(cx + 210 * u))
        ty1, ty2 = max(0, int(cy - 260 * u)), max(1, int(cy - 140 * u))
        by1, by2 = min(h - 1, int(cy + 90 * u)), min(h, int(cy + 200 * u))
        vh = vy2 - vy1
        hw = hx2 - hx1
        if vh < 80 or hw < 80 or lx2 <= lx1 or rx2 <= rx1 or ty2 <= ty1 or by2 <= by1:
            return None

        # Only convert the compact central bounding box to gray/HSV (<0.5 ms)
        ry1, ry2 = max(0, ty1 - 2), min(h, by2 + 2)
        cx1, cx2 = max(0, lx1 - 2), min(w, rx2 + 2)
        sub_bgr = frame_bgr[ry1:ry2, cx1:cx2]
        sub_gray = cv2.cvtColor(sub_bgr, cv2.COLOR_BGR2GRAY)
        gx = np.abs(cv2.Sobel(sub_gray, cv2.CV_16S, 1, 0, ksize=3))
        gy = np.abs(cv2.Sobel(sub_gray, cv2.CV_16S, 0, 1, ksize=3))

        l_edge = (gx[vy1 - ry1 : vy2 - ry1, lx1 - cx1 : lx2 - cx1] > 60).sum(axis=0)
        r_edge = (gx[vy1 - ry1 : vy2 - ry1, rx1 - cx1 : rx2 - cx1] > 60).sum(axis=0)
        t_edge = (gy[ty1 - ry1 : ty2 - ry1, hx1 - cx1 : hx2 - cx1] > 60).sum(axis=1)
        b_edge = (gy[by1 - ry1 : by2 - ry1, hx1 - cx1 : hx2 - cx1] > 60).sum(axis=1)

        l_max = int(l_edge.max())
        r_max = int(r_edge.max())
        t_max = int(t_edge.max())
        b_max = int(b_edge.max())

        strong_match = (
            l_max >= int(0.50 * vh)
            and r_max >= int(0.50 * vh)
            and t_max >= int(0.85 * hw)
            and b_max >= int(0.30 * hw)
        )
        # Dark-background (e.g. Kızıl Orman) fallback: top border stays sharp while bottom/side borders drop contrast
        if not strong_match:
            l_edge_soft = (gx[vy1 - ry1 : vy2 - ry1, lx1 - cx1 : lx2 - cx1] > 38).sum(axis=0)
            r_edge_soft = (gx[vy1 - ry1 : vy2 - ry1, rx1 - cx1 : rx2 - cx1] > 38).sum(axis=0)
            t_edge_soft = (gy[ty1 - ry1 : ty2 - ry1, hx1 - cx1 : hx2 - cx1] > 38).sum(axis=1)
            b_edge_soft = (gy[by1 - ry1 : by2 - ry1, hx1 - cx1 : hx2 - cx1] > 38).sum(axis=1)
            soft_match = (
                int(l_edge_soft.max()) >= int(0.45 * vh)
                and int(r_edge_soft.max()) >= int(0.45 * vh)
                and int(t_edge_soft.max()) >= int(0.85 * hw)
                and int(b_edge_soft.max()) >= int(0.22 * hw)
            )
            if not soft_match:
                return None
            l_edge, r_edge, t_edge, b_edge = l_edge_soft, r_edge_soft, t_edge_soft, b_edge_soft

        bx_l = lx1 + int(np.argmax(l_edge))
        bx_r = rx1 + int(np.argmax(r_edge))
        box_w = bx_r - bx_l
        if not (240.0 * u <= box_w <= 370.0 * u):
            return None

        # Reject standard closable in-game UI dialogs (e.g. 'Çevrimdışı Mağaza' / pazar deposu) that carry a bright top-right [X] button.
        # Measured across 25 real Alfa2 frames: all 4 Çevrimdışı Mağaza have xb_mean=86..94, xb_hi=0.23..0.28;
        # all 21 real bot-check modals have NO [X] button (xb_hi=0.00).
        by_t = ty1 + int(np.argmax(t_edge))
        xy1, xy2 = max(0, by_t + int(4 * u)) - ry1, min(h, by_t + int(24 * u)) - ry1
        xx1, xx2 = max(0, bx_r - int(24 * u)) - cx1, min(w, bx_r - int(4 * u)) - cx1
        if xy2 > xy1 and xx2 > xx1:
            x_btn_bgr = sub_bgr[xy1:xy2, xx1:xx2]
            x_btn_gray = sub_gray[xy1:xy2, xx1:xx2]
            xb_mean = float(np.mean(x_btn_bgr))
            xb_hi = float(np.mean(x_btn_gray > 130))
            if xb_mean >= 55.0 and xb_hi >= 0.12:
                return None

        px1, px2 = max(0, int(cx - 135 * u)) - cx1, min(w, int(cx + 135 * u)) - cx1
        py1, py2 = max(0, int(cy - 80 * u)) - ry1, min(h, int(cy + 115 * u)) - ry1
        if px2 <= px1 or py2 <= py1:
            return None
        hsv = cv2.cvtColor(sub_bgr[py1:py2, px1:px2], cv2.COLOR_BGR2HSV)
        dark_lowsat = float(np.mean((hsv[:, :, 2] < 55) & (hsv[:, :, 1] < 90)))
        min_dark = 0.06 if strong_match else 0.12
        if dark_lowsat < min_dark:
            return None

        return f"Görsel doğrulama penceresi algılandı (w={box_w}, koyu={dark_lowsat:.2f})"

    def _check_templates(self, frame_bgr: np.ndarray) -> Optional[str]:
        with self._lock:
            templates = list(self._templates)
        if not templates:
            return None
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        fh, fw = gray.shape[:2]
        for name, tmpl in templates:
            th, tw = tmpl.shape[:2]
            if th >= fh or tw >= fw:
                continue
            res = cv2.matchTemplate(gray, tmpl, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, _ = cv2.minMaxLoc(res)
            if max_val >= 0.83:
                return f"Şablon eşleşmesi: '{name}' ({max_val:.2f})"
        return None

    def _extract_ocr_crop(self, frame_bgr: np.ndarray) -> np.ndarray:
        h, w = frame_bgr.shape[:2]
        # Focused center modal region (strictly above bottom global chat at y=84%..96%)
        x1, x2 = int(w * 0.18), int(w * 0.82)
        y1, y2 = int(h * 0.12), int(h * 0.74)
        crop = frame_bgr[y1:y2, x1:x2] if (x2 - x1 > 100 and y2 - y1 > 100) else frame_bgr
        if crop.shape[1] > 1000:
            scale = 1000.0 / crop.shape[1]
            crop = cv2.resize(crop, (1000, max(1, int(crop.shape[0] * scale))), interpolation=cv2.INTER_AREA)
        return crop

    def ocr_small_crop(self, crop_bgr: np.ndarray) -> str:
        """Thread-safe zero-disk OCR on a small UI crop using a dedicated lazy WinRT worker."""
        if crop_bgr is None or crop_bgr.size == 0:
            return ""
        with self._target_ocr_lock:
            return self._target_ocr.read_image_bgr(crop_bgr)

    def _run_ocr_on_frame(self, frame_bgr: np.ndarray, skip_chat: bool = False) -> Optional[str]:
        h, w = frame_bgr.shape[:2]

        # 1. Crisp 2x upscaled centered modal title-strip OCR (catches 'Oku yukarı çevir', 'Parçayı boşluğa kaydır', 'Farklı olan eşyaya tıkla' even over dark Kızıl Orman backgrounds!)
        title_text = ""
        if w >= 640 and h >= 400:
            u = max(0.5, min(w / 1920.0, h / 1032.0))
            cx, cy = w // 2, h // 2
            ty1 = max(0, int(cy - 275 * u))
            ty2 = min(h, int(cy - 195 * u))
            tx1 = max(0, int(cx - 165 * u))
            tx2 = min(w, int(cx + 165 * u))
            if (tx2 - tx1) >= 60 and (ty2 - ty1) >= 20:
                t_crop = frame_bgr[ty1:ty2, tx1:tx2]
                t_up = cv2.resize(t_crop, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
                title_text = self._ocr.read_image_bgr(t_up)
                t_match = self._match_text(title_text)
                if t_match:
                    self.last_ocr_text = title_text
                    return t_match

        # 2. Full centered modal region OCR
        crop = self._extract_ocr_crop(frame_bgr)
        text = self._ocr.read_image_bgr(crop)
        self.last_ocr_text = f"{title_text} | {text}".strip(" |") if title_text else text
        match = self._match_text(text)
        if match:
            return match

        # 3. Bottom system-chat notification line for bot-check warnings (widened to 0.84..0.97)
        if not skip_chat and h >= 300 and w >= 500:
            sy1, sy2 = int(h * 0.84), int(h * 0.97)
            sx1, sx2 = int(w * 0.30), int(w * 0.72)
            chat_crop = frame_bgr[sy1:sy2, sx1:sx2]
            if chat_crop.size > 0:
                chat_text = self._ocr.read_image_bgr(chat_crop)
                chat_norm = normalize_tr(chat_text)
                for phrase in (
                    "soruyu cevaplayana kadar",
                    "canavarlara vuramazsin",
                    "bir suredir canavar kesiyorsun",
                    "soruyu 5 dakika",
                    "oyundan atilirsin",
                ):
                    if phrase in chat_norm:
                        self.last_ocr_text = f"{self.last_ocr_text} | {chat_text}".strip(" |")
                        return f"Sistem mesajı (bot kontrol): '{phrase}'"
        return None

    def is_modal_still_present(self, frame_bgr: np.ndarray) -> bool:
        """Passive read-only check used during PAUSED_ALARM to detect when the user has manually solved/closed the dialog."""
        if frame_bgr is None or frame_bgr.size == 0:
            return False
        if self._check_alfa2_modal_box(frame_bgr) is not None:
            return True
        if self._check_templates(frame_bgr) is not None:
            return True
        return False

    _MAX_ALERT_CAPTURES = 20
    _PROTECTED_ALERT_FILES = frozenset({
        "alarm_20261217_200523.png",
        "alarm_20261217_204946.png",
        "alarm_20261219_033358.png",
        "alarm_20261219_034629.png",
        "alarm_20261219_140724.png",
        "alarm_20261219_171050.png",
        "alarm_20261219_182416.png",
        "alarm_20261219_184736.png",
        "alarm_20261219_213921.png",
        "alarm_20261219_213939.png",
        "alarm_20261219_221952.png",
        "alarm_20261225_013407.png",
        "alarm_20261225_015410.png",
        "alarm_20261226_010412.png",
        "alarm_20261226_163741.png",
        "alarm_20261226_170733.png",
        "alarm_20261226_203748.png",
        "alarm_20261227_205931.png",
    })

    @classmethod
    def prune_alert_captures(cls, max_keep: int = _MAX_ALERT_CAPTURES) -> int:
        """Keep at most max_keep newest non-reference alarm PNGs in captures/alerts/ (FIFO)."""
        if not ALERTS_DIR.exists():
            return 0
        non_ref = [
            p for p in ALERTS_DIR.glob("alarm_*.png")
            if p.name not in cls._PROTECTED_ALERT_FILES
        ]
        if len(non_ref) <= max_keep:
            return 0
        non_ref.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        removed = 0
        for old_p in non_ref[max_keep:]:
            try:
                old_p.unlink(missing_ok=True)
                removed += 1
            except Exception:
                pass
        return removed

    def _raise_alarm(self, reason: str, frame_bgr: np.ndarray, silent: bool = False) -> None:
        ALERTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        alert_path = ALERTS_DIR / f"alarm_{stamp}.png"
        try:
            cv2.imwrite(str(alert_path), frame_bgr)
            self.prune_alert_captures(self._MAX_ALERT_CAPTURES)
        except Exception:
            alert_path = None
        with self._lock:
            self.triggered = True
            self.trigger_reason = reason
            self.last_alert_image = alert_path
            cb = self._on_alarm
        if cb is not None:
            try:
                cb()
            except Exception:
                pass
        if not silent and self.config.alarm_sound_enabled:
            self.start_sound_alarm()

    def check_frame_async(self, frame_bgr: np.ndarray) -> bool:
        """Non-blocking check called every frame; returns True if alarm is active."""
        if self.triggered:
            return True
        if time.time() < self._snooze_until_ts:
            return False
        if frame_bgr is None or frame_bgr.size == 0:
            return False

        # Layer 1a: Instant Alfa2 centered verification modal box check (<1 ms)
        modal_reason = self._check_alfa2_modal_box(frame_bgr)
        if modal_reason:
            self._raise_alarm(modal_reason, frame_bgr)
            return True

        # Layer 1b: Instant template check (<3ms)
        tmpl_reason = self._check_templates(frame_bgr)
        if tmpl_reason:
            self._raise_alarm(tmpl_reason, frame_bgr)
            return True

        # Layer 2: Background OCR check every ocr_check_interval_sec
        now = time.time()
        if not self._ocr_busy and (now - self._last_ocr_ts) >= max(0.5, float(self.config.ocr_check_interval_sec)):
            self._ocr_busy = True
            self._last_ocr_ts = now
            # Capture generation epoch so stale OCR results finishing after Stop/Resume NEVER re-trigger alarm!
            with self._lock:
                gen = self._check_gen
            frame_ref = frame_bgr

            def _worker() -> None:
                try:
                    skip_chat = time.time() < self._chat_snooze_until_ts
                    reason = self._run_ocr_on_frame(frame_ref, skip_chat=skip_chat)
                    if not reason:
                        return
                    with self._lock:
                        stale = (gen != self._check_gen) or self.triggered or (time.time() < self._snooze_until_ts)
                    if not stale:
                        self._raise_alarm(reason, frame_ref)
                finally:
                    self._ocr_busy = False

            threading.Thread(target=_worker, daemon=True).start()

        return self.triggered

    def check_frame_sync(self, frame_bgr: np.ndarray, silent: bool = True) -> bool:
        """Synchronous check for --self-test and manual verification."""
        if frame_bgr is None or frame_bgr.size == 0:
            return False
        modal_reason = self._check_alfa2_modal_box(frame_bgr)
        if modal_reason:
            self._raise_alarm(modal_reason, frame_bgr, silent=silent)
            return True
        tmpl_reason = self._check_templates(frame_bgr)
        if tmpl_reason:
            self._raise_alarm(tmpl_reason, frame_bgr, silent=silent)
            return True
        ocr_reason = self._run_ocr_on_frame(frame_bgr)
        if ocr_reason:
            self._raise_alarm(ocr_reason, frame_bgr, silent=silent)
            return True
        return False

    def _play_siren_once(self) -> None:
        try:
            winsound.PlaySound(self._alarm_wav, winsound.SND_MEMORY)
        except Exception:
            try:
                winsound.Beep(1050, 260)
                winsound.Beep(1620, 280)
                winsound.Beep(1050, 260)
            except Exception:
                pass

    def start_sound_alarm(self) -> None:
        if self._alarm_active.is_set():
            return
        self._alarm_active.set()

        def _beep_loop() -> None:
            while self._alarm_active.is_set():
                self._play_siren_once()
                for _ in range(10):
                    if not self._alarm_active.is_set():
                        break
                    time.sleep(0.1)

        self._alarm_thread = threading.Thread(target=_beep_loop, daemon=True)
        self._alarm_thread.start()

    def play_test_beep(self) -> None:
        threading.Thread(target=self._play_siren_once, daemon=True).start()

    def mute_sound_only(self) -> None:
        """Stop the audible siren immediately without clearing the triggered alarm state."""
        self._alarm_active.clear()
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass

    def acknowledge_and_reset(self, snooze_sec: float = 25.0, chat_snooze_sec: float = 0.0) -> None:
        self.mute_sound_only()
        now = time.time()
        with self._lock:
            self._check_gen += 1
            self.triggered = False
            self.trigger_reason = ""
            self._last_ocr_ts = now
            self._snooze_until_ts = (now + snooze_sec) if snooze_sec > 0 else 0.0
            if chat_snooze_sec > 0:
                self._chat_snooze_until_ts = now + chat_snooze_sec
            elif snooze_sec > 0:
                self._chat_snooze_until_ts = now + snooze_sec
            else:
                self._chat_snooze_until_ts = 0.0

    def shutdown(self) -> None:
        self._alarm_active.clear()
        try:
            winsound.PlaySound(None, 0)
        except Exception:
            pass
        self._ocr.close()
        self._target_ocr.close()
