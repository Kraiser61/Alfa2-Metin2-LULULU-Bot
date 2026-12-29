"""Self-contained zero-CMD in-app updater (GitHub Releases + SHA-256 + themed handoff UI)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .config import BASE_DIR

DEFAULT_REPO = "Kraiser61/Alfa2-Metin2-LULULU-Bot"

# Strictly allowed code/asset paths replaced during an update.
# User data (.venv, .python311, .config, config.json, maps, models, captures, logs, YEDEK_*) is NEVER touched.
ALLOWED_UPDATE_ITEMS: tuple[str, ...] = (
    "main.py",
    "src",
    "tools",
    "templates",
    "BASLAT.bat",
    "LULULU_Kaldir.exe",
    "version.json",
    "requirements-cpu.txt",
    "requirements-cuda.txt",
)


@dataclass
class UpdateCheckResult:
    ok: bool
    update_available: bool = False
    local_version: str = "4.0.0"
    remote_version: str = ""
    notes: str = ""
    zip_url: str = ""
    sha256: str = ""
    deps_changed: bool = False
    error: str = ""
    raw_manifest: Optional[dict] = None


def parse_semver(ver_str: str) -> tuple[int, ...]:
    clean = (ver_str or "").strip().lstrip("vV")
    parts: list[int] = []
    for seg in clean.split("."):
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def load_local_manifest(base_dir: Path = BASE_DIR) -> dict:
    p = base_dir / "version.json"
    if not p.exists():
        return {
            "version": "4.0.0",
            "repo": DEFAULT_REPO,
            "version_url": f"https://github.com/{DEFAULT_REPO}/releases/latest/download/version.json",
            "zip_url": "",
            "sha256": "",
            "deps_changed": False,
            "notes": "",
        }
    try:
        return json.loads(p.read_text(encoding="utf-8-sig"))
    except Exception:
        return {
            "version": "4.0.0",
            "repo": DEFAULT_REPO,
            "version_url": f"https://github.com/{DEFAULT_REPO}/releases/latest/download/version.json",
        }


def get_local_version(base_dir: Path = BASE_DIR) -> str:
    return str(load_local_manifest(base_dir).get("version", "4.0.0")).strip() or "4.0.0"


def _read_url_bytes(url: str, timeout_sec: float = 15.0) -> bytes:
    if url.startswith("file:///"):
        from urllib.parse import unquote, urlparse

        parsed = urlparse(url)
        local_p = Path(unquote(parsed.path.lstrip("/")))
        return local_p.read_bytes()
    p = Path(url)
    if p.exists() and p.is_file():
        return p.read_bytes()
    sep = "&" if "?" in url else "?"
    cb_url = f"{url}{sep}_cb={int(time.time())}"
    req = urllib.request.Request(
        cb_url,
        headers={
            "User-Agent": "LULULU-Updater/4",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        return resp.read()


def check_remote_update(
    base_dir: Path = BASE_DIR,
    timeout_sec: float = 12.0,
    remote_url: str = "",
) -> UpdateCheckResult:
    local = load_local_manifest(base_dir)
    local_ver = str(local.get("version", "4.0.0")).strip() or "4.0.0"
    repo = str(local.get("repo", DEFAULT_REPO)).strip() or DEFAULT_REPO
    url = remote_url.strip() or str(local.get("version_url", "")).strip()
    if not url:
        url = f"https://github.com/{repo}/releases/latest/download/version.json"

    try:
        raw_bytes = _read_url_bytes(url, timeout_sec=timeout_sec)
        remote = json.loads(raw_bytes.decode("utf-8-sig"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return UpdateCheckResult(
                ok=False,
                local_version=local_ver,
                error="Yayınlanmış sürüm bulunamadı (HTTP 404). Depo veya sürüm bağlantısını kontrol edin.",
            )
        return UpdateCheckResult(
            ok=False,
            local_version=local_ver,
            error=f"Sunucuya ulaşılamadı (HTTP {exc.code}).",
        )
    except Exception as exc:
        return UpdateCheckResult(
            ok=False,
            local_version=local_ver,
            error=f"Bağlantı hatası: {exc}",
        )

    remote_ver = str(remote.get("version", "")).strip()
    if not remote_ver:
        return UpdateCheckResult(
            ok=False,
            local_version=local_ver,
            error="Uzak sürüm bilgisi geçersiz (version alanı boş).",
        )

    zip_url = str(remote.get("zip_url", "")).strip()
    if not zip_url:
        zip_url = f"https://github.com/{repo}/releases/download/v{remote_ver}/lululu_patch_v{remote_ver}.zip"

    available = parse_semver(remote_ver) > parse_semver(local_ver)
    return UpdateCheckResult(
        ok=True,
        update_available=available,
        local_version=local_ver,
        remote_version=remote_ver,
        notes=str(remote.get("notes", "")).strip(),
        zip_url=zip_url,
        sha256=str(remote.get("sha256", "")).strip().upper(),
        deps_changed=bool(remote.get("deps_changed", False)),
        raw_manifest=remote,
    )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().upper()


def _safe_extract_zip(zip_path: Path, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    root_abs = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target = (dest_dir / member.filename).resolve()
            if not str(target).startswith(str(root_abs)):
                raise ValueError(f"Arşivde geçersiz yol tespit edildi: {member.filename}")
        zf.extractall(dest_dir)

    payload = dest_dir
    if not (payload / "main.py").exists():
        subs = [p for p in dest_dir.iterdir() if p.is_dir()]
        if len(subs) == 1 and (subs[0] / "main.py").exists():
            payload = subs[0]
    if not (payload / "main.py").exists() or not (payload / "src").is_dir():
        raise ValueError("Geçersiz güncelleme paketi: main.py veya src klasörü eksik.")
    return payload


_APPLY_HELPER_CODE = r'''"""Standalone themed dark-graphite handoff window that applies a staged LULULU update with zero CMD."""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path

_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32
_GA_ROOT = 2

BG_APP = "#121316"
BG_CARD = "#191B20"
BG_INSET = "#13151A"
BORDER_SUBTLE = "#262932"
BORDER_FOCUS = "#383D4A"
TEXT_PRIMARY = "#F3F4F6"
TEXT_SECONDARY = "#A4AAB8"
TEXT_MUTED = "#767C8B"
ACCENT_OK = "#1F8A5B"
ACCENT_ERR = "#BD3B3B"
TRACK_BG = "#0E1014"


def _dark_titlebar(win: tk.Misc) -> None:
    try:
        win.update_idletasks()
        hwnd = int(_user32.GetAncestor(int(win.winfo_id()), _GA_ROOT)) or int(win.winfo_id())
        val = ctypes.c_int(1)
        dwm = ctypes.windll.dwmapi
        if dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val)) != 0:
            dwm.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def _wait_pid_exit(pid: int, timeout_sec: float = 10.0) -> None:
    if pid <= 0:
        return
    SYNCHRONIZE = 0x00100000
    handle = _kernel32.OpenProcess(SYNCHRONIZE, False, int(pid))
    if not handle:
        return
    try:
        _kernel32.WaitForSingleObject(handle, int(timeout_sec * 1000))
    finally:
        _kernel32.CloseHandle(handle)


def _copy_item(src: Path, dst: Path) -> None:
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def main() -> int:
    if len(sys.argv) < 2:
        return 1
    plan_path = Path(sys.argv[1])
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    base_dir = Path(plan["base_dir"])
    payload_dir = Path(plan["payload_dir"])
    stage_root = Path(plan["stage_root"])
    allowed = list(plan["allowed_items"])
    parent_pid = int(plan.get("parent_pid", 0))
    remote_ver = str(plan.get("remote_version", ""))
    deps_changed = bool(plan.get("deps_changed", False))
    remote_manifest = plan.get("raw_manifest")
    relaunch = bool(plan.get("relaunch", True))

    root = tk.Tk()
    root.title("Alfa2 Asistan — Güncelleniyor")
    root.configure(bg=BG_APP)
    root.resizable(False, False)
    w, h = 430, 178
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
    ico = base_dir / "templates" / "app_icon.ico"
    if ico.exists():
        try:
            root.iconbitmap(default=str(ico))
        except Exception:
            pass
    _dark_titlebar(root)

    card = tk.Frame(root, bg=BG_CARD, padx=18, pady=16, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
    card.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

    hdr = tk.Frame(card, bg=BG_CARD)
    hdr.pack(fill=tk.X, pady=(0, 6))
    title_lbl = tk.Label(
        hdr, text=f"v{remote_ver} Yükleniyor...", bg=BG_CARD, fg=TEXT_PRIMARY,
        font=("Segoe UI", 11, "bold"), anchor="w",
    )
    title_lbl.pack(side=tk.LEFT)
    pct_lbl = tk.Label(
        hdr, text="%88", bg=BG_INSET, fg="#6EE7B7", font=("Consolas", 9, "bold"),
        padx=8, pady=2, highlightthickness=1, highlightbackground=BORDER_SUBTLE,
    )
    pct_lbl.pack(side=tk.RIGHT)

    sub_lbl = tk.Label(
        card, text="Uygulamanın kapanması bekleniyor...", bg=BG_CARD, fg=TEXT_SECONDARY,
        font=("Segoe UI", 9), anchor="w", wraplength=370, justify=tk.LEFT,
    )
    sub_lbl.pack(fill=tk.X, pady=(0, 12))

    bar_canvas = tk.Canvas(card, height=10, bg=TRACK_BG, highlightthickness=1, highlightbackground=BORDER_FOCUS)
    bar_canvas.pack(fill=tk.X, pady=(0, 10))
    bar_rect = bar_canvas.create_rectangle(0, 0, 1, 12, fill=ACCENT_OK, outline="")

    btn_close = tk.Button(
        card, text="Kapat", command=root.destroy, bg="#23262E", fg=TEXT_PRIMARY,
        relief=tk.FLAT, bd=0, padx=16, pady=5, font=("Segoe UI", 9, "bold"), cursor="hand2",
    )

    state = {"pct": 88.0, "msg": "Uygulamanın kapanması bekleniyor...", "err": "", "done": False}

    def _ui_refresh() -> None:
        bw = max(1, bar_canvas.winfo_width() or 370)
        p = max(0.0, min(100.0, float(state["pct"])))
        bar_canvas.coords(bar_rect, 0, 0, int(round(bw * (p / 100.0))), 12)
        pct_lbl.configure(text=f"%{int(round(p))}")
        sub_lbl.configure(text=state["msg"])
        if state["err"]:
            title_lbl.configure(text="Güncelleme Hatası", fg="#FCA5A5")
            bar_canvas.itemconfigure(bar_rect, fill=ACCENT_ERR)
            pct_lbl.configure(fg="#FCA5A5")
            btn_close.pack(side=tk.RIGHT)
            return
        if state["done"]:
            title_lbl.configure(text="Güncelleme Tamamlandı!", fg="#6EE7B7")
            root.after(750, root.destroy)
            return
        root.after(45, _ui_refresh)

    def _worker() -> None:
        backup_dir = base_dir / "logs" / "prev_version_backup"
        applied: list[str] = []
        try:
            _wait_pid_exit(parent_pid, timeout_sec=10.0)
            time.sleep(0.25)

            state["pct"] = 90.0
            state["msg"] = "Mevcut kod dosyaları yedekleniyor..."
            if backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)
            backup_dir.mkdir(parents=True, exist_ok=True)
            for item in allowed:
                cur = base_dir / item
                if cur.exists():
                    _copy_item(cur, backup_dir / item)

            items_to_apply = [item for item in allowed if (payload_dir / item).exists()]
            total = max(1, len(items_to_apply))
            for idx, item in enumerate(items_to_apply):
                state["pct"] = 91.0 + (idx / total) * 6.0
                state["msg"] = f"Dosyalar güncelleniyor ({item})..."
                _copy_item(payload_dir / item, base_dir / item)
                applied.append(item)

            if remote_manifest and not (payload_dir / "version.json").exists():
                (base_dir / "version.json").write_text(
                    json.dumps(remote_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
                )

            if deps_changed:
                venv_py = base_dir / ".venv" / "Scripts" / "python.exe"
                req_cuda = base_dir / "requirements-cuda.txt"
                req_cpu = base_dir / "requirements-cpu.txt"
                req_use = req_cpu
                if req_cuda.exists():
                    try:
                        r = subprocess.run(
                            ["nvidia-smi"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=4,
                        )
                        if r.returncode == 0:
                            req_use = req_cuda
                    except Exception:
                        pass
                if venv_py.exists() and req_use.exists():
                    state["pct"] = 98.0
                    state["msg"] = "Kütüphaneler güncelleniyor..."
                    subprocess.run(
                        [str(venv_py), "-m", "pip", "install", "--no-cache-dir", "-r", str(req_use)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )

            state["pct"] = 100.0
            state["msg"] = "Ayarlarınız ve haritalarınız korundu. LULULU yeniden başlatılıyor..."
            if relaunch:
                pyw = base_dir / ".venv" / "Scripts" / "pythonw.exe"
                main_py = base_dir / "main.py"
                if pyw.exists() and main_py.exists():
                    subprocess.Popen(
                        [str(pyw), str(main_py)],
                        cwd=str(base_dir),
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
            state["done"] = True
        except Exception as exc:
            # Automatic rollback
            for item in applied:
                bkp = backup_dir / item
                if bkp.exists():
                    try:
                        _copy_item(bkp, base_dir / item)
                    except Exception:
                        pass
            state["err"] = str(exc)
            state["msg"] = f"Hata (eski sürüme geri dönüldü): {exc}"
        finally:
            try:
                shutil.rmtree(stage_root, ignore_errors=True)
            except Exception:
                pass

    threading.Thread(target=_worker, daemon=True).start()
    root.after(45, _ui_refresh)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def download_and_stage_patch(
    info: UpdateCheckResult,
    on_progress: Callable[[float, str], None],
    cancel_event: Optional[threading.Event] = None,
    base_dir: Path = BASE_DIR,
    relaunch: bool = True,
) -> tuple[Path, Path]:
    """Download patch zip with live progress, verify SHA-256, extract, and prepare windowless apply helper."""
    stage_root = Path(tempfile.gettempdir()) / f"lululu_upd_{uuid.uuid4().hex[:12]}"
    stage_root.mkdir(parents=True, exist_ok=True)
    zip_path = stage_root / "lululu_patch.zip"
    extract_dir = stage_root / "extracted"

    try:
        on_progress(2.0, "Güncelleme paketi indiriliyor...")
        zip_url = info.zip_url
        if zip_url.startswith("file:///"):
            from urllib.parse import unquote, urlparse

            src = Path(unquote(urlparse(zip_url).path.lstrip("/")))
            shutil.copy2(src, zip_path)
            on_progress(76.0, "Paket alındı.")
        elif Path(zip_url).exists() and Path(zip_url).is_file():
            shutil.copy2(Path(zip_url), zip_path)
            on_progress(76.0, "Paket alındı.")
        else:
            req = urllib.request.Request(
                zip_url,
                headers={"User-Agent": "LULULU-Updater/4", "Cache-Control": "no-cache"},
            )
            with urllib.request.urlopen(req, timeout=60.0) as resp:
                total_len = int(resp.headers.get("Content-Length") or 0)
                downloaded = 0
                with zip_path.open("wb") as out_f:
                    while True:
                        if cancel_event is not None and cancel_event.is_set():
                            raise InterruptedError("Güncelleme kullanıcı tarafından iptal edildi.")
                        chunk = resp.read(16384)
                        if not chunk:
                            break
                        out_f.write(chunk)
                        downloaded += len(chunk)
                        if total_len > 0:
                            frac = min(1.0, downloaded / float(total_len))
                            pct = 4.0 + frac * 72.0
                            on_progress(
                                pct,
                                f"İndiriliyor... {downloaded / 1024.0:.0f} / {total_len / 1024.0:.0f} KB",
                            )
                        else:
                            on_progress(40.0, f"İndiriliyor... {downloaded / 1024.0:.0f} KB")

        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("Güncelleme kullanıcı tarafından iptal edildi.")

        on_progress(80.0, "SHA-256 güvenlik doğrulaması yapılıyor...")
        if info.sha256:
            actual = _sha256_file(zip_path)
            if actual != info.sha256.upper():
                raise ValueError(f"SHA-256 doğrulama hatası! (Beklenen: {info.sha256[:12]}..., Gelen: {actual[:12]}...)")

        on_progress(84.0, "Paket açılıyor ve doğrulanıyor...")
        payload_dir = _safe_extract_zip(zip_path, extract_dir)

        helper_script = stage_root / "apply_update_ui.py"
        plan_path = stage_root / "update_plan.json"
        helper_script.write_text(_APPLY_HELPER_CODE, encoding="utf-8")
        plan = {
            "base_dir": str(base_dir.resolve()),
            "payload_dir": str(payload_dir.resolve()),
            "stage_root": str(stage_root.resolve()),
            "allowed_items": list(ALLOWED_UPDATE_ITEMS),
            "parent_pid": os.getpid(),
            "remote_version": info.remote_version,
            "deps_changed": bool(info.deps_changed),
            "raw_manifest": info.raw_manifest,
            "relaunch": bool(relaunch),
        }
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        on_progress(88.0, "Uygulama kapatılıp güncelleme uygulanıyor...")
        return helper_script, plan_path
    except Exception:
        shutil.rmtree(stage_root, ignore_errors=True)
        raise


def launch_staged_apply_ui(helper_script: Path, plan_path: Path, base_dir: Path = BASE_DIR) -> None:
    """Launch the standalone themed dark-graphite apply window using windowless pythonw.exe (zero CMD)."""
    pyw = base_dir / ".venv" / "Scripts" / "pythonw.exe"
    exe = str(pyw) if pyw.exists() else sys.executable
    subprocess.Popen(
        [exe, str(helper_script), str(plan_path)],
        cwd=str(helper_script.parent),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
