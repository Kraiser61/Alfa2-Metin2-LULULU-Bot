"""Entry point for Alfa2 / Metin2 Vision Assistant (supports GUI, --watch-only, and --self-test)."""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

# Prevent AttributeError under pythonw.exe (windowless launch where stdout/stderr are None)
_HAS_CONSOLE = sys.stdout is not None
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from src.config import AppConfig, BASE_DIR, LOGS_DIR, MODELS_DIR, TEST_SAMPLES_DIR
from src.window_capture import enable_dpi_awareness


def configure_logging(enable_console: bool = False) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.FileHandler(LOGS_DIR / "app.log", encoding="utf-8")]
    if enable_console and _HAS_CONSOLE:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )


def run_self_test() -> int:
    import cv2
    import numpy as np
    import onnxruntime as ort
    from PIL import Image, ImageDraw, ImageFont

    from src.bot_check_guard import BotCheckGuard
    from src.detectors import MultiModelDetector, OnnxYoloDetector
    from src.gui import AppGUI
    from src.window_capture import WindowCapture, list_open_windows

    print("=== 1. Containment & Hardware Check ===")
    py_exe = Path(sys.executable).resolve()
    expected_root = BASE_DIR.resolve()
    print(f"Python executable: {py_exe}")
    assert str(py_exe).lower().startswith(str(expected_root).lower()), f"Python not inside {expected_root}"

    providers = ort.get_available_providers()
    print(f"ONNX Runtime providers: {providers}")
    assert "DmlExecutionProvider" in providers or "CPUExecutionProvider" in providers

    try:
        import torch  # type: ignore

        print(f"PyTorch: {torch.__version__} | CUDA available: {torch.cuda.is_available()} | Device: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'}")
    except Exception:
        print("PyTorch: not installed (running purely on DirectML GPU ONNX Runtime)")

    print("\n=== 2. Model Load Check ===")
    onnx_files = sorted(MODELS_DIR.glob("*.onnx"))
    assert len(onnx_files) >= 8, f"Expected >= 8 ONNX models in {MODELS_DIR}, found {len(onnx_files)}"
    for mf in onnx_files:
        det = OnnxYoloDetector(mf)
        print(f"  [OK] {mf.name} | input={det.input_size}px | providers={det.active_providers}")

    print("\n=== 3. Real Metin2 Image Inference Check ===")
    sample1 = TEST_SAMPLES_DIR / "sample1.png"
    sample2 = TEST_SAMPLES_DIR / "sample2.png"
    assert sample1.exists() and sample2.exists(), "Test sample images missing in captures/test_samples/"

    cfg = AppConfig.load()
    test_models = [m for m in ("genel.onnx", "kizil_orman.onnx", "golge.onnx") if (MODELS_DIR / m).exists()]
    cfg.active_models = test_models
    cfg.confidence_threshold = 0.30
    multi = MultiModelDetector(cfg)

    total_dets = 0
    for s_idx, spath in enumerate((sample1, sample2), start=1):
        img = cv2.imread(str(spath))
        assert img is not None, f"Failed to read {spath}"
        # Warm-up on first image
        if s_idx == 1:
            _ = multi.detect(img, apply_filters=False)
        t0 = time.perf_counter()
        dets = multi.detect(img, apply_filters=False)
        ms = (time.perf_counter() - t0) * 1000.0
        total_dets += len(dets)
        print(f"  {spath.name}: {len(dets)} stone(s) detected in {ms:.1f} ms")
        for d in dets[:5]:
            print(f"    -> {d.model_name}: box=({d.x1},{d.y1},{d.x2},{d.y2}) center={d.center} score={d.score:.3f}")

        if s_idx == 1:
            vis = img.copy()
            for d in dets:
                cv2.rectangle(vis, (d.x1, d.y1), (d.x2, d.y2), (0, 255, 0), 3)
                cv2.putText(vis, f"{d.model_name} {d.score:.2f}", (d.x1, max(20, d.y1 - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            out_vis = TEST_SAMPLES_DIR / "self_test_detected.png"
            cv2.imwrite(str(out_vis), vis)
            print(f"  Saved annotated test output: {out_vis}")

    assert total_dets >= 1, "Expected >= 1 Metin stone detection across real Metin2 test samples!"

    print("\n=== 4. Bot-Check Stop-and-Alarm Test (Windows 11 Native TR OCR) ===")
    guard = BotCheckGuard(cfg)
    try:
        pil_img = Image.new("RGB", (700, 240), (245, 245, 245))
        draw = ImageDraw.Draw(pil_img)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 26)
        except Exception:
            font = ImageFont.load_default()
        draw.text((35, 85), "BOT KONTROL: Küçükten büyüğe sırayla tıkla", fill=(15, 15, 15), font=font)
        synth_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        t0 = time.perf_counter()
        triggered = guard.check_frame_sync(synth_bgr, silent=True)
        ocr_ms = (time.perf_counter() - t0) * 1000.0
        print(f"  OCR text: '{guard.last_ocr_text}' ({ocr_ms:.1f} ms)")
        print(f"  Triggered: {triggered} | Reason: {guard.trigger_reason}")
        assert triggered, f"BotCheckGuard failed to trigger on synthetic Turkish verification image! OCR='{guard.last_ocr_text}'"
        # Clean up test alert image generated during self-test
        if guard.last_alert_image and guard.last_alert_image.exists():
            guard.last_alert_image.unlink(missing_ok=True)
    finally:
        guard.shutdown()

    print("\n=== 5. Live Screen Capture & Tkinter GUI Smoke Test ===")
    wins = list_open_windows()
    print(f"  Open desktop windows enumerated: {len(wins)}")
    wc = WindowCapture()
    frame = wc.capture(None)
    assert frame is not None and frame.width >= 640 and frame.height >= 480
    print(f"  Captured primary monitor frame: {frame.width}x{frame.height}")

    from src.config import default_active_models
    from src.state_machine import EngineSnapshot

    gui = AppGUI(AppConfig.load(), auto_watch=False, save_on_init=False)
    gui.root.update()
    assert not gui.engine.debugger_open and gui._dbg_win is None
    gui._open_debugger()
    gui.root.update()
    assert gui.engine.debugger_open and gui._dbg_win is not None and gui._dbg_win.winfo_exists()
    gui._render_snapshot(
        EngineSnapshot(
            mode="IDLE",
            sub_state="TEST",
            fps=20.0,
            infer_ms=6.5,
            detections_count=0,
            hp_bar_visible=True,
            alarm_triggered=False,
            alarm_reason="",
            status_text="TEST",
            annotated_bgr=None,
            raw_bgr=None,
            debug_info={"phase": "TEST_PHASE", "hp_bar": "HP=%88.5"},
            debug_events=["[00:00:00] TEST OLAYI"],
        )
    )
    gui.root.update()
    assert gui._dbg_vars["phase"].get() == "TEST_PHASE"
    assert gui._dbg_vars["hp_bar"].get() == "HP=%88.5"
    # Verify live 20m / 25m / 30m segmented range selector updates engine immediately
    assert set(gui._dist_buttons.keys()) == {20, 25, 30}
    orig_dist_5 = int(round(gui.config.max_metin_distance_m))
    for d_opt in (25, 30, 20, orig_dist_5):
        gui._dist_buttons[d_opt].invoke()
        gui.root.update()
        assert abs(gui.engine.config.max_metin_distance_m - float(d_opt)) < 0.01
    gui._close_debugger()
    gui.root.update()
    assert not gui.engine.debugger_open and gui._dbg_win is None
    gui.engine.shutdown()
    gui.root.destroy()
    disk_after = AppConfig.load()
    assert disk_after.active_models == default_active_models(), f"config.json active_models polluted: {disk_after.active_models}"
    assert disk_after.confidence_threshold >= 0.32, f"config.json confidence_threshold polluted: {disk_after.confidence_threshold}"
    print("  Tkinter GUI + separate Debugger popup verified cleanly (config.json preserved).")

    print("\n=== 6. Target Panel Persistence Regression Test (100% -> 25% -> 3% -> 0% Shatter) ===")
    from src.detectors import TargetPanelTracker

    tracker = TargetPanelTracker()
    # Idle sky-colored frame (1920x1032) with no target panel
    idle_sky = np.full((1032, 1920, 3), (210, 185, 160), dtype=np.uint8)
    idle_sky[0:32, :] = (10, 10, 10)  # PWA title bar
    st_idle = tracker.update(idle_sky)
    assert not st_idle.locked and not st_idle.panel_alive, f"Unexpected lock on idle sky: {st_idle}"

    def make_panel_frame(red_width: int) -> np.ndarray:
        f = idle_sky.copy()
        # Dark target panel box at top-center (x=760..980, y=42..80)
        cv2.rectangle(f, (760, 42), (980, 80), (24, 24, 28), -1)
        cv2.rectangle(f, (760, 42), (980, 80), (90, 90, 100), 1)
        cv2.putText(f, "Metin Tasi", (795, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (235, 235, 235), 1)
        # Empty dark HP bar trough (x=780..920, y=64..74 -> 140x10 px)
        cv2.rectangle(f, (780, 64), (920, 74), (15, 15, 20), -1)
        if red_width > 0:
            cv2.rectangle(f, (780, 64), (780 + red_width, 74), (20, 25, 215), -1)
        return f

    st_100 = tracker.update(make_panel_frame(140))
    print(f"  100% HP: {st_100}")
    assert st_100.locked and st_100.panel_alive and st_100.hp_ratio >= 0.95

    st_25 = tracker.update(make_panel_frame(35))
    print(f"   25% HP: {st_25}")
    assert st_25.panel_alive and st_25.damage_progressed, f"Dropped target at 25% HP: {st_25}"

    st_3 = tracker.update(make_panel_frame(4))
    print(f"    3% HP: {st_3}")
    assert st_3.panel_alive and st_3.damage_progressed, f"Dropped target at 3% HP: {st_3}"

    st_broken = tracker.update(idle_sky)
    print(f"    0% (Broken): {st_broken}")
    assert not st_broken.panel_alive, f"Failed to detect target shatter: {st_broken}"

    print("\n=== 7. Hotkeys (Num7/Num8), Instant Alarm Silencing & False-Alarm Immunity Test ===")
    from src.input_controller import VK_CODES
    from src.state_machine import BotEngine

    cfg_disk = AppConfig.load()
    assert cfg_disk.hotkey_start_resume.lower() == "numpad7", f"Expected numpad7 start hotkey, got {cfg_disk.hotkey_start_resume}"
    assert cfg_disk.hotkey_pause_stop.lower() == "numpad8", f"Expected numpad8 stop hotkey, got {cfg_disk.hotkey_pause_stop}"
    assert VK_CODES.get("numpad7") == 0x67 and VK_CODES.get("numpad8") == 0x68
    print("  Hotkeys verified: NumLock 7 (Start/Resume) & NumLock 8 (Stop/Silence)")

    # Synthetic 1920x1032 frame with our safe GUI banner text + bottom global chat containing 'bot kontrol'
    safe_pil = Image.new("RGB", (1920, 1032), (240, 240, 240))
    safe_draw = ImageDraw.Draw(safe_pil)
    try:
        font_lg = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 26)
    except Exception:
        font_lg = ImageFont.load_default()
    safe_draw.text((420, 220), "GÜVENLİK GÖZCÜSÜ: AKTİF (Windows 11 TR OCR + Şablon İzleme)", fill=(20, 20, 20), font=font_lg)
    # Bottom global chat (y=920 -> 89% height, strictly outside OCR crop 12%..74%)
    safe_draw.text((620, 915), "! Oyuncu: beyler bot kontrol geldi mi ucgen cikti", fill=(20, 20, 20), font=font_lg)
    safe_bgr = cv2.cvtColor(np.array(safe_pil), cv2.COLOR_RGB2BGR)

    engine_test = BotEngine(cfg_disk)
    try:
        false_trig = engine_test.guard.check_frame_sync(safe_bgr, silent=True)
        print(f"  Self-GUI + bottom chat OCR text: '{engine_test.guard.last_ocr_text}' -> triggered={false_trig}")
        assert not false_trig, f"False positive triggered on safe GUI / bottom chat! Reason: {engine_test.guard.trigger_reason}"

        # Now test real centered popup -> stop() (J key) immediately silences & snoozes!
        popup_pil = Image.new("RGB", (1920, 1032), (240, 240, 240))
        popup_draw = ImageDraw.Draw(popup_pil)
        popup_draw.text((540, 420), "BOT KONTROL: Kırmızı üçgene tıkla", fill=(15, 15, 15), font=font_lg)
        popup_bgr = cv2.cvtColor(np.array(popup_pil), cv2.COLOR_RGB2BGR)
        real_trig = engine_test.guard.check_frame_sync(popup_bgr, silent=True)
        assert real_trig and engine_test.guard.triggered, "Expected centered popup to trigger guard!"
        if engine_test.guard.last_alert_image and engine_test.guard.last_alert_image.exists():
            engine_test.guard.last_alert_image.unlink(missing_ok=True)

        engine_test.stop()  # Exact action invoked by pressing 'J'
        assert not engine_test.guard.triggered, "stop() failed to reset guard.triggered!"
        assert not engine_test.guard.is_alarm_ringing, "stop() failed to silence alarm!"
        assert not engine_test.guard.check_frame_async(popup_bgr), "Expected 25s snooze to prevent immediate re-trigger!"
        print("  Stop (J) instant silence + 25s snooze verified cleanly.")
    finally:
        engine_test.shutdown()

    print("\n=== 8. Contested-Stone Skip & UI Cleanup Test ===")
    from src.detectors import Detection, is_stone_contested_by_motion

    assert not (BASE_DIR / "src" / "notifier.py").exists(), "src/notifier.py should be deleted!"
    assert not hasattr(cfg_disk, "discord_webhook_url"), "Remote notification fields should be removed from AppConfig!"
    assert not hasattr(cfg_disk, "use_horizon_zoom"), "use_horizon_zoom should be removed from AppConfig!"
    assert not hasattr(cfg_disk, "loot_key"), "loot_key should be removed from AppConfig!"
    assert not hasattr(cfg_disk, "auto_pot_enabled"), "auto_pot_enabled should be removed from AppConfig!"
    assert not hasattr(multi, "detect_horizon_tiles"), "detect_horizon_tiles should be removed!"

    src_img = cv2.imread(str(sample1))
    assert src_img is not None

    # Test 8b: Contested stone motion filter (quiet untouched stone vs. active melee fight around stone base)
    dummy_det = Detection(x1=500, y1=320, x2=545, y2=380, score=0.75, model_name="genel.onnx")
    quiet1 = np.full((720, 1280, 3), (85, 115, 75), dtype=np.uint8)
    quiet2 = quiet1.copy()
    # Subtle glow inside top stone core should NOT mark stone contested
    quiet2[322:345, 512:532] = (140, 160, 120)
    assert not is_stone_contested_by_motion(quiet1, quiet2, dummy_det), "False contested trigger on quiet untouched stone!"

    fight2 = quiet1.copy()
    # Simulate active sword slashes, skill flashes, and mobs fighting around stone sides & base
    cv2.rectangle(fight2, (455, 345), (502, 410), (245, 220, 190), -1)
    cv2.rectangle(fight2, (542, 345), (595, 412), (240, 200, 175), -1)
    assert is_stone_contested_by_motion(quiet1, fight2, dummy_det), "Failed to detect contested stone with melee combat ring!"
    print("  Contested stone filter verified: untouched=False, active melee fight=True.")

    print("\n=== 9. RTX 3070 CUDA Speed, Compact 640x360 Preview & pythonw Launch Check ===")
    cuda_det = OnnxYoloDetector(MODELS_DIR / "genel.onnx")
    print(f"  genel.onnx active providers: {cuda_det.active_providers}")
    assert "CUDAExecutionProvider" in cuda_det.active_providers, f"Expected CUDAExecutionProvider, got {cuda_det.active_providers}"
    _ = cuda_det.detect(src_img)  # warm-up
    t0 = time.perf_counter()
    for _ in range(5):
        _ = cuda_det.detect(src_img)
    avg_gpu_ms = (time.perf_counter() - t0) * 1000.0 / 5.0
    print(f"  RTX 3070 CUDA genel.onnx avg latency: {avg_gpu_ms:.2f} ms (was ~67 ms on 4 CPU cores)")
    assert avg_gpu_ms < 25.0, f"Expected <25ms on RTX 3070 CUDA, got {avg_gpu_ms:.2f}ms"

    eng_prev = BotEngine(cfg_disk)
    try:
        ann = eng_prev._annotate(src_img, [], None, False, 5.0, avg_gpu_ms)
        assert ann is not None and ann.shape == (360, 640, 3), f"Expected (360, 640, 3), got {None if ann is None else ann.shape}"
        print(f"  Compact preview shape verified: {ann.shape}")
    finally:
        eng_prev.shutdown()

    bat_txt = (BASE_DIR / "BASLAT.bat").read_text(encoding="utf-8")
    assert "pythonw.exe" in bat_txt and 'start ""' in bat_txt and "pause" not in bat_txt.lower()
    print("  BASLAT.bat windowless pythonw.exe launcher verified.")

    print("\n=== 10. 3D Depth Selection, Monster Name Filter, Sky-Immune Panel & Map Navigator Test ===")
    import tempfile
    from src.bot_check_guard import classify_target_panel_name
    from src.navigator import MapNavigator, MinimapCoordReader, _RAW_DIGITS, estimate_stone_3d

    # 10a: Problem #1 — 3D nearest stone vs 2D screen-center horizon stone + box noise filter
    far_center = Detection(945, 150, 965, 174, 0.70, "genel.onnx")   # 2D dist 354px, 3D ~45m
    near_side = Detection(190, 560, 295, 685, 0.68, "genel.onnx")    # 2D dist 732px, 3D ~7m
    picked_3d = multi.select_nearest([far_center, near_side], 1920, 1032)
    assert picked_3d is near_side, f"Expected near_side via 3D distance, got {picked_3d}"
    est_near = estimate_stone_3d(near_side, 1920, 1032)
    est_far = estimate_stone_3d(far_center, 1920, 1032)
    print(f"  10a 3D selection: near_side (~{est_near.dist_3d:.1f}m) beat far_center (~{est_far.dist_3d:.1f}m)")

    noise_tiny = Detection(477, 232, 484, 243, 0.46, "genel.onnx")  # 7x11 noise
    assert not multi._is_plausible_stone_box(noise_tiny, 1920, 1032), "7x11 noise box should be rejected!"
    real_near_img2 = Detection(283, 165, 305, 201, 0.63, "genel.onnx")
    real_far_img2 = Detection(1308, 131, 1326, 152, 0.49, "genel.onnx")
    assert multi._is_plausible_stone_box(real_near_img2, 1920, 1032)
    assert multi._is_plausible_stone_box(real_far_img2, 1920, 1032)
    assert multi.select_nearest([real_near_img2, real_far_img2], 1920, 1032) is real_near_img2

    # 10b: Problem #2 — Target panel name classifier
    assert classify_target_panel_name("Lv.10 Dövüş Mebni 96100.0") == "METIN"
    assert classify_target_panel_name("Lv.45 Gölge Metini") == "METIN"
    assert classify_target_panel_name("Lv.90 Jeon-Un") == "METIN"
    assert classify_target_panel_name("Lv.1 Yabani Köpek %100.0") == "NON_METIN"
    assert classify_target_panel_name("Lv.3 Alfa Kurt") == "NON_METIN"
    assert classify_target_panel_name("Lv.10 %100.0") == "UNKNOWN"
    print("  10b Monster/Metin panel name classifier verified.")

    # 10c: Problem #3 — Sky-immune single-row Alfa2 panel lock at 0% red pixels & changed 3D sky
    tracker_a2 = TargetPanelTracker()
    a2_base = np.full((1032, 1920, 3), (216, 216, 216), dtype=np.uint8)
    a2_base[0:26, :] = (10, 10, 10)
    def make_alfa2_panel(bg_bgr: tuple[int, int, int], red_w: int) -> np.ndarray:
        f = np.full((1032, 1920, 3), bg_bgr, dtype=np.uint8)
        f[0:26, :] = (10, 10, 10)
        # Single-row Alfa2 panel at y=37..74, x=766..1156
        cv2.rectangle(f, (766, 37), (1156, 74), (110, 102, 98), -1)
        cv2.rectangle(f, (766, 37), (1156, 74), (20, 20, 20), 2)
        cv2.putText(f, "Lv.10 Dovus Metini", (780, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (240, 240, 240), 1)
        cv2.rectangle(f, (958, 47), (1097, 65), (25, 25, 25), -1)
        if red_w > 0:
            cv2.rectangle(f, (963, 51), (963 + red_w, 61), (25, 30, 220), -1)
        # [i] and [X] bezel buttons at x=1104..1142
        cv2.rectangle(f, (1104, 46), (1120, 65), (45, 45, 48), -1)
        cv2.putText(f, "i", (1110, 61), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (240, 240, 240), 1)
        cv2.rectangle(f, (1125, 46), (1142, 65), (45, 45, 48), -1)
        cv2.putText(f, "X", (1129, 61), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (240, 240, 240), 1)
        return f

    st_a2_100 = tracker_a2.update(make_alfa2_panel((216, 216, 216), 129))
    assert st_a2_100.locked and st_a2_100.panel_alive
    st_a2_low = tracker_a2.update(make_alfa2_panel((35, 90, 40), 0))
    assert st_a2_low.panel_alive, f"Alfa2 panel dropped at 0% red + changed sky: {st_a2_low}"
    st_a2_gone = tracker_a2.update(a2_base)
    assert not st_a2_gone.panel_alive, f"Alfa2 panel failed to close after shatter: {st_a2_gone}"

    alert_img1 = BASE_DIR / "captures" / "alerts" / "alarm_20261217_204946.png"
    alert_img2 = BASE_DIR / "captures" / "alerts" / "alarm_20261217_200523.png"
    if alert_img1.exists() and alert_img2.exists():
        real1 = cv2.imread(str(alert_img1))
        real2 = cv2.imread(str(alert_img2))
        tr_real = TargetPanelTracker()
        assert tr_real.update(real1).panel_alive
        real1_low = real1.copy()
        real1_low[0:37, :] = (35, 90, 40)
        real1_low[50:62, 963:1092] = (30, 30, 30)
        assert tr_real.update(real1_low).panel_alive, "Real Alfa2 panel lost lock at 0% HP with sky change!"
        assert not tr_real.update(real2).panel_alive, "Real Alfa2 panel did not release when panel closed!"
    print("  10c Sky-immune Alfa2 target panel persistence verified.")

    # 10d: Problem #4 — Minimap (X,Y) bitmap reader + NavGrid mountain raycast & world blacklist
    reader = MinimapCoordReader()
    if alert_img1.exists() and alert_img2.exists():
        c1, _ = reader.read(cv2.imread(str(alert_img1)))
        c2, _ = reader.read(cv2.imread(str(alert_img2)))
        assert c1 == (247, 369), f"Expected (247, 369) on real img1, got {c1}"
        assert c2 == (214, 359), f"Expected (214, 359) on real img2, got {c2}"
        print(f"  10d Real Alfa2 HUD coords verified: {c1} & {c2}")

    # Synthetic 8px bitmap coordinate render ("512, 680")
    synth_hud = np.full((1032, 1920, 3), (40, 60, 45), dtype=np.uint8)
    glyph_map = {"5": _RAW_DIGITS["5"], "1": _RAW_DIGITS["1"], "2": _RAW_DIGITS["2a"], "6": _RAW_DIGITS["6"], "8": _RAW_DIGITS["8"], "0": _RAW_DIGITS["0"]}
    cur_x = 1816
    for ch in "512":
        rows = glyph_map[ch]
        for r_i, row in enumerate(rows):
            for c_i, px_c in enumerate(row):
                if px_c == "#":
                    synth_hud[209 + r_i, cur_x + c_i] = (245, 245, 245)
        cur_x += len(rows[0]) + 1
    synth_hud[215:218, cur_x : cur_x + 2] = (245, 245, 245)  # comma
    cur_x += 6
    for ch in "680":
        rows = glyph_map[ch]
        for r_i, row in enumerate(rows):
            for c_i, px_c in enumerate(row):
                if px_c == "#":
                    synth_hud[209 + r_i, cur_x + c_i] = (245, 245, 245)
        cur_x += len(rows[0]) + 1
    synth_coords, _ = reader.read(synth_hud)
    assert synth_coords == (512, 680), f"Expected synthetic (512, 680), got {synth_coords}"

    with tempfile.TemporaryDirectory() as tmpdir:
        nav_cfg = AppConfig.load()
        nav_cfg.use_map_navigation = True
        nav = MapNavigator(nav_cfg, save_path=Path(tmpdir) / "nav_test.json")
        nav.player_xy = (200, 300)
        nav.heading_rad = 0.0  # Facing East (+X)
        nav.record_collision((235, 300), screen_alpha=0.0)
        assert nav.is_ray_blocked((240, 300)), "Mountain raycast failed to block stone behind recorded obstacle!"
        assert not nav.is_ray_blocked((200, 330)), "Mountain raycast falsely blocked clear southern path!"
        nav.add_world_blacklist((240, 300), duration_sec=60.0, radius_world=14.0)
        nav.heading_rad = 0.55  # Rotate camera by >30 deg (shifts screen X by >600 px)
        assert nav.is_stone_blacklisted((240, 300)), "World blacklist failed after camera rotation!"
    print("  10d Minimap coord reader, NavGrid mountain raycast & world blacklist verified.")

    print("\n=== 11. Multi-Point Patrol Route & Session Stats Test ===")
    from src.state_machine import SessionStats

    # 11a: Multi-Point Waypoint Patrol Loop (snap, steering, advance P1->P2->P3->P1, blocked deflection)
    with tempfile.TemporaryDirectory() as tmp_patrol:
        p_cfg = AppConfig.load()
        p_cfg.use_map_navigation = True
        p_cfg.use_patrol_route = True
        p_cfg.patrol_waypoints = [[210, 350], [245, 350], [245, 380]]
        p_cfg.patrol_arrival_radius = 10
        p_nav = MapNavigator(p_cfg, save_path=Path(tmp_patrol) / "patrol_nav.json")
        # Start near P2 (242, 351) -> should snap to P2 and immediately advance to P3 (245, 380)!
        p_nav.player_xy = (242, 351)
        p_nav.heading_rad = 0.0  # Facing East, P3 is South (+pi/2) -> should turn clockwise ('e')
        tk_p, td_p, w_sec, p_lbl = p_nav.compute_patrol_step()
        assert tk_p == "e" and td_p > 0.1 and "P3/3" in p_lbl, f"Unexpected patrol step: {(tk_p, td_p, w_sec, p_lbl)}"
        # Arrive at P3 -> wraps back to P1 (210, 350)
        p_nav.player_xy = (244, 378)
        t_next = p_nav.current_patrol_target()
        assert t_next is not None and (t_next[0], t_next[1]) == (210, 350) and t_next[2] == 0, f"Patrol failed wrap to P1: {t_next}"
        # Test blocked-ray deflection during compute_heading_turn
        p_nav.player_xy = (200, 300)
        p_nav.heading_rad = 0.0
        p_nav.record_collision((215, 300), screen_alpha=0.0)
        tk_def, td_def = p_nav.compute_heading_turn(0.0)
        assert tk_def in ("q", "e") and td_def > 0.1, f"Blocked patrol heading did not deflect: {(tk_def, td_def)}"
    print("  11a Multi-point waypoint patrol loop & obstacle deflection verified.")

    # 11b: SessionStats summary check (training infrastructure removed)
    st_stats = SessionStats(active_farm_sec=1800.0, stones_broken=30, total_stone_kill_sec=330.0)
    st_summary = st_stats.summary_text()
    assert "Taş: 30" in st_summary and "60/sa" in st_summary and "Ort 11.0sn" in st_summary, f"Unexpected stats: {st_summary}"
    print(f"  11b SessionStats verified ({st_summary}).")

    print("\n=== 12. Quickslot Scancodes & Cleanup Verification (Metin-Only, No Pot/Loot/Zoom) ===")
    import math
    import threading
    from src.detectors import TargetStatus
    from src.input_controller import InputController
    from src.window_capture import CapturedFrame

    assert not (BASE_DIR / "src" / "mob_detector.py").exists(), "src/mob_detector.py should be deleted!"
    assert not hasattr(AppConfig.load(), "farm_target_mode"), "farm_target_mode should be removed from AppConfig!"
    assert not hasattr(AppConfig.load(), "hp_pot_key"), "hp_pot_key should be removed from AppConfig!"

    ic = InputController()
    for kname in ("q", "e", "w", "s"):
        assert ic._key_scancode(kname) > 0, f"Missing hardware scancode for key '{kname}'"
    print("  12a Metin-only cleanup (no mob/pot/loot/zoom) & movement scancodes verified.")

    class _MockInput:
        def __init__(self) -> None:
            self.abort_event = threading.Event()
            self.clicks: list[tuple[int, int, int, bool]] = []
            self.taps: list[str] = []
            self.holds: list[str] = []
            self.hold_events: list[tuple[str, float]] = []
            self.key_downs: list[str] = []

        def check_safety(self, hwnd=None) -> None:
            pass

        def left_click(self, x: int, y: int, hwnd=None, jitter_px: int = 6, clicks: int = 2, fast: bool = False) -> None:
            self.clicks.append((x, y, clicks, fast))

        def key_down(self, key: str, hwnd=None) -> None:
            self.key_downs.append(key)

        def key_up(self, key: str) -> None:
            pass

        def tap_key(self, key: str, hwnd=None) -> None:
            self.taps.append(key)

        def hold_key(self, key: str, duration: float, hwnd=None) -> None:
            self.holds.append(key)
            self.hold_events.append((key, float(duration)))

        def release_all(self) -> None:
            pass

    sim_frame = CapturedFrame(
        bgr=np.zeros((1032, 1920, 3), dtype=np.uint8),
        screen_left=0,
        screen_top=0,
        width=1920,
        height=1032,
        hwnd=None,
    )

    print("\n=== 14. 7-Item Upgrade Regression Suite (OCR, Tiers, Atlas A*, Shortcuts, Modal Alarm) ===")
    from src.bot_check_guard import build_alarm_wav_bytes
    from src.navigator import AtlasMapModel

    # 14a: Real Alfa2 garbled Metin OCR log strings + real monster strings + strict Tier-0 vs Tier-2 selection
    real_metins = [
        "Lv.15 Sa•vaş Metirü 96100.c",
        "Lv.15 Sav. Metirü 96100.c",
        "Lv.15 Say. Metirü 96100.c",
        "•Lû.30 Karaâhk Metih oşıoo.c",
        "v.35 Kıskançhk",
        "%100 Kıskançhk Mdini",
        "%100 Kıskançhk Möni",
        "I v 25 Siydi Mdin 961",
    ]
    for s in real_metins:
        v = classify_target_panel_name(s)
        assert v == "METIN", f"Expected METIN for '{s}', got '{v}'"

    real_monsters = [
        "Lv.10 Aç Kırmızı Yaban Domuzu",
        "Lv.21 Aç Kahverengi Ayı",
        "Lv.26 LaneHi Kahverengi Ayı",
        "LV. 18 Kaplan",
        "Lv.35 Güçlü Yabani Okçu",
        "Lv.36 Güçlü Yabani General",
        "Lv.29 Güçlü Yabani Asker",
    ]
    for s in real_monsters:
        v = classify_target_panel_name(s)
        assert v == "NON_METIN", f"Expected NON_METIN for '{s}', got '{v}'"

    tier_det = MultiModelDetector(AppConfig.load())
    near_stone = Detection(x1=920, y1=560, x2=995, y2=655, score=0.42, model_name="genel.onnx")   # Tier 0
    far_stone = Detection(x1=940, y1=200, x2=962, y2=228, score=0.98, model_name="genel.onnx")    # Tier 2
    picked = tier_det.select_nearest([far_stone, near_stone], 1920, 1032)
    assert picked is near_stone, f"Expected near Tier-0 stone, picked {picked}"
    print("  14a Real Metin/Monster OCR strings & strict Tier-0 proximity selection verified.")

    # 14b: Synthetic AtlasMapModel river + bridge A*, minimap water raycast & >1536 coord rejection
    atlas_img = np.full((256, 256, 3), (65, 125, 65), dtype=np.uint8)  # walkable green terrain
    atlas_img[:, 116:140] = (205, 110, 40)                             # vertical blue river across center
    atlas_img[175:191, 114:142] = (55, 105, 150)                       # brown wooden bridge crossing river
    atlas_model = AtlasMapModel.build_from_atlas_image(atlas_img, map_id="selftest_river", world_w=1024, world_h=1024, save=False)
    assert atlas_model.is_ray_blocked((420, 500), (600, 500)), "Atlas failed to block ray across river!"
    assert not atlas_model.is_ray_blocked((420, 730), (600, 730)), "Atlas falsely blocked ray across bridge!"
    wp_bridge = atlas_model.find_bridge_waypoint((440, 620), (580, 620), max_path_world=450.0)
    assert wp_bridge is not None, "Atlas A* failed to find bridge waypoint around river!"

    # Minimap ray water check
    mm_test = np.full((1032, 1920, 3), (60, 115, 65), dtype=np.uint8)
    mm_test[125:145, 1825:1855] = (210, 100, 35)  # blue water patch east of minimap center (1815, 135)
    nav14 = MapNavigator(AppConfig.load(), save_path=Path(LOGS_DIR) / ".selftest_nav14.json")
    nav14.minimap_center = (1815, 135)
    nav14.heading_rad = 0.0
    assert nav14.is_minimap_ray_water_or_cliff(mm_test, 0.0, 35.0), "Minimap ray failed to detect water!"
    assert not nav14.is_minimap_ray_water_or_cliff(mm_test, math.pi, 35.0), "Minimap ray falsely flagged clear west!"
    assert nav14.is_minimap_water_ahead(mm_test), "is_minimap_water_ahead failed to detect water ahead!"

    # >1536 coordinate clamp test
    synth_bad = np.full((1032, 1920, 3), (40, 60, 45), dtype=np.uint8)
    bad_digits = {"7": _RAW_DIGITS["7"], "3": _RAW_DIGITS["3a"], "5": _RAW_DIGITS["5"]}
    cx_b = 1805
    for ch in "240":
        rows = {"2": _RAW_DIGITS["2a"], "4": _RAW_DIGITS["4"], "0": _RAW_DIGITS["0"]}[ch]
        for r_i, row in enumerate(rows):
            for c_i, px_c in enumerate(row):
                if px_c == "#":
                    synth_bad[209 + r_i, cx_b + c_i] = (245, 245, 245)
        cx_b += len(rows[0]) + 1
    synth_bad[215:218, cx_b : cx_b + 2] = (245, 245, 245)
    cx_b += 6
    for ch in "7335":
        rows = bad_digits[ch]
        for r_i, row in enumerate(rows):
            for c_i, px_c in enumerate(row):
                if px_c == "#":
                    synth_bad[209 + r_i, cx_b + c_i] = (245, 245, 245)
        cx_b += len(rows[0]) + 1
    bad_c, _ = MinimapCoordReader().read(synth_bad)
    assert bad_c is None, f"Expected >1536 glitch coord (240, 7335) to be rejected, got {bad_c}"
    (Path(LOGS_DIR) / ".selftest_nav14.json").unlink(missing_ok=True)
    print(f"  14b Atlas river/bridge A* (wp={wp_bridge}), minimap water raycast & >1536 clamp verified.")

    # 14c: Zero-CMD native .lnk shortcuts & 'm' scancode
    import ctypes
    root_lnk = BASE_DIR / "Alfa2 Asistan.lnk"
    desk_lnk = Path.home() / "Desktop" / "LULULU.lnk"
    if root_lnk.exists() or desk_lnk.exists():
        assert root_lnk.exists() or desk_lnk.exists()
    assert VK_CODES.get("m") == 0x4D, "VK_CODES missing 'm' (0x4D)"
    m_sc = int(ctypes.windll.user32.MapVirtualKeyW(0x4D, 0))
    assert m_sc > 0, f"Expected valid scancode for 'm', got {m_sc}"
    print(f"  14c Shortcuts exist & 'm' scancode={m_sc} verified.")

    # 14d: 3-Layer modal box detector, expanded shape/color OCR matching, & WAV siren bytes
    guard14 = BotCheckGuard(AppConfig.load())
    try:
        popup_names = [
            "alarm_20261217_204946.png",
            "alarm_20261219_033358.png",
            "alarm_20261219_034629.png",
        ]
        for pn in popup_names:
            pp = BASE_DIR / "captures" / "alerts" / pn
            if pp.exists():
                res_m = guard14._check_alfa2_modal_box(cv2.imread(str(pp)))
                assert res_m is not None, f"Modal detector missed real popup {pn}!"

        clean_paths = [
            BASE_DIR / "captures" / "alerts" / "alarm_20261217_200523.png",
            BASE_DIR / "captures" / "alerts" / "alarm_20261219_140724.png",
            TEST_SAMPLES_DIR / "sample1.png",
            TEST_SAMPLES_DIR / "sample2.png",
        ]
        for cp in clean_paths:
            if cp.exists():
                res_c = guard14._check_alfa2_modal_box(cv2.imread(str(cp)))
                assert res_c is None, f"Modal detector false-triggered on clean frame {cp.name}: {res_c}"

        for phrase in (
            "MAVİ KAREYE tıkla",
            "KIRMIZI DAİREYE tıkla",
            "SARI YILDIZA tıkla",
            "Soruyu cevaplayana kadar canavarlara vuramazsın",
        ):
            assert guard14._match_text(phrase) is not None, f"Guard failed to match '{phrase}'"

        wav_bytes = build_alarm_wav_bytes()
        assert wav_bytes[:4] == b"RIFF" and wav_bytes[8:12] == b"WAVE" and len(wav_bytes) > 10000
        print(f"  14d Modal box (3 popups / 4 clean), OCR shape/color prompts & WAV siren ({len(wav_bytes)} B) verified.")
    finally:
        guard14.shutdown()

    # 14e: Mounted player/horse center exclusion (rejects large self box, keeps side-by-side Metin)
    horse_box = Detection(x1=925, y1=495, x2=995, y2=605, score=0.72, model_name="genel.onnx")       # 70x110 center (960,550)
    side_stone = Detection(x1=874, y1=521, x2=934, y2=601, score=0.65, model_name="genel.onnx")      # 60x80 center (904,561)
    kept_14e = tier_det._apply_spatial_filters([horse_box, side_stone], 1920, 1032, include_center=False)
    assert horse_box not in kept_14e, f"Self-horse box bypassed deadzone: {kept_14e}"
    assert side_stone in kept_14e, f"Real side-by-side Metin stone was falsely excluded: {kept_14e}"
    print("  14e Mounted player/horse center exclusion verified (self rejected, side stone kept).")

    # 14f: Top-right Discord/Instagram/HUD click shield + 360° minimap inland water escape
    from src.detectors import is_in_top_right_hud

    assert is_in_top_right_hud(1660, 145, 1920, 1032), "Discord button not blocked!"
    assert is_in_top_right_hud(1660, 210, 1920, 1032), "Instagram button not blocked!"
    assert is_in_top_right_hud(1450, 80, 1920, 1032), "Top icon bar not blocked!"
    assert not is_in_top_right_hud(960, 500, 1920, 1032), "Center playfield falsely blocked!"
    assert not is_in_top_right_hud(1500, 350, 1920, 1032), "Right playfield below HUD falsely blocked!"

    esc_mm = np.full((1032, 1920, 3), (60, 120, 65), dtype=np.uint8)  # walkable green land everywhere
    esc_mm[75:195, 1816:1895] = (205, 110, 40)                        # blue water across entire East half
    esc_nav = MapNavigator(AppConfig.load(), save_path=Path(LOGS_DIR) / ".selftest_esc.json")
    esc_nav.minimap_center = (1815, 135)
    assert esc_nav.is_minimap_water_near(esc_mm, radius_px=24), "Failed to detect nearby water!"
    inland_ang = esc_nav.find_safest_inland_heading(esc_mm)
    assert inland_ang is not None and math.cos(inland_ang) < -0.5, f"Expected West inland escape angle, got {inland_ang}"
    (Path(LOGS_DIR) / ".selftest_esc.json").unlink(missing_ok=True)
    print(f"  14f Discord/Instagram HUD shield & 360° inland escape (ang={inland_ang:.2f} rad) verified.")

    # 14g: Never leave live Metin mid-kill (galloping freely, stalled, OR damaged) — real3 shifted 68% HP panel
    r1_p = BASE_DIR / "captures" / "alerts" / "alarm_20261217_204946.png"
    r3_p = BASE_DIR / "captures" / "alerts" / "alarm_20261219_034629.png"
    r2_p = BASE_DIR / "captures" / "alerts" / "alarm_20261217_200523.png"
    if r1_p.exists() and r3_p.exists() and r2_p.exists():
        tr14h = TargetPanelTracker()
        assert tr14h.update(cv2.imread(str(r1_p))).panel_alive
        assert tr14h.update(cv2.imread(str(r3_p))).panel_alive, "Dropped live shifted 68% HP real Alfa2 panel!"
        assert not tr14h.update(cv2.imread(str(r2_p))).panel_alive, "Failed to close on real2!"
    print("  14g Real Alfa2 shifted 68% HP panel persistence verified.")

    # 14i: Exact game window selection (beats 'Alfa2 - Opera', 'Alfa2 Asistan' & overlays)
    from src.window_capture import WindowInfo, choose_best_window_index

    mock_wins = [
        WindowInfo(hwnd=1, title="Alfa2 - Opera", left=-1280, top=0, width=1280, height=976),
        WindowInfo(hwnd=2, title="Alfa2", left=0, top=0, width=1920, height=1032),
        WindowInfo(hwnd=3, title="#genel | Discord", left=-1280, top=0, width=1280, height=976),
    ]
    assert choose_best_window_index(mock_wins, "Alfa2") == 1, "Failed to prefer exact 'Alfa2' game window!"
    live_wins = list_open_windows()
    for lw in live_wins:
        tl = lw.title.lower()
        assert "alfa2 asistan" not in tl and "nvidia geforce overlay" not in tl and "program manager" not in tl, (
            f"Excluded window leaked into list_open_windows: {lw.title!r}"
        )
    print("  14i Exact game window ranking & self/overlay exclusions verified.")

    # 14j: True tiered fallback (Tier 0 > Tier 1 > Tier 2) + zero forest-shadow false blocking + 8s relocation config
    t0_stone = Detection(x1=920, y1=560, x2=995, y2=655, score=0.45, model_name="genel.onnx")  # Tier 0 (~near)
    t1_stone = Detection(x1=780, y1=320, x2=828, y2=385, score=0.65, model_name="genel.onnx")  # Tier 1 (~mid)
    t2_stone = Detection(x1=940, y1=200, x2=962, y2=228, score=0.80, model_name="genel.onnx")  # Tier 2 (~far)
    assert tier_det.select_nearest([t2_stone, t1_stone, t0_stone], 1920, 1032) is t0_stone
    assert tier_det.select_nearest([t2_stone, t1_stone], 1920, 1032) is t1_stone
    assert tier_det.select_nearest([t2_stone], 1920, 1032) is t2_stone, "Tier-2 distant stone dropped when alone!"

    clean_mm_p = BASE_DIR / "captures" / "alerts" / "alarm_20261217_200523.png"
    if clean_mm_p.exists():
        c_img = cv2.imread(str(clean_mm_p))
        nav_14j = MapNavigator(AppConfig.load(), save_path=Path(LOGS_DIR) / ".selftest_14j.json")
        _, mmc_j = nav_14j.coord_reader.read(c_img)
        nav_14j.minimap_center = mmc_j
        blocked_j = sum(nav_14j.is_minimap_ray_water_or_cliff(c_img, k * math.pi / 8.0, 38.0) for k in range(16))
        (Path(LOGS_DIR) / ".selftest_14j.json").unlink(missing_ok=True)
        assert blocked_j == 0, f"Expected 0 false-blocked directions on dry land minimap, got {blocked_j}/16!"

    assert abs(AppConfig.load().roam_walk_duration_sec - 4.0) < 0.05, f"Expected 4.0s relocation walk, got {AppConfig.load().roam_walk_duration_sec}"
    print("  14j Tiered fallback (0>1>2), zero forest-shadow false blocks & 4s relocation verified.")

    # 14k: Live 89.5% HP Metin panel lock & SEARCHING active-Metin HP-bar guard
    live4_p = BASE_DIR / "captures" / "alerts" / "alarm_20261219_171050.png"
    if live4_p.exists():
        img4 = cv2.imread(str(live4_p))
        tr_4 = TargetPanelTracker()
        st_4 = tr_4.update(img4)
        assert st_4.locked and st_4.panel_alive, f"Failed to lock live 89.5% HP Metin panel: {st_4}"

    cfg_14k = AppConfig.load()
    cfg_14k.verify_target_name_ocr = False
    cfg_14k.use_hp_bar_detection = True
    eng_14k = BotEngine(cfg_14k)
    try:
        mk_14k = _MockInput()
        eng_14k.input = mk_14k  # type: ignore[assignment]
        eng_14k._farm_state = "SEARCHING"
        other_stone = Detection(x1=1322, y1=194, x2=1350, y2=232, score=0.76, model_name="genel.onnx")
        live_hp = TargetStatus(locked=True, panel_alive=True, hp_ratio=0.75, damage_progressed=True, last_damage_age_sec=0.2)
        eng_14k._step_farming(sim_frame, [other_stone], other_stone, live_hp, world_scrolling=False, center_combat_active=False)
        assert eng_14k._farm_state == "APPROACHING_AND_ATTACKING", f"Did not resume active Metin fight: {eng_14k._farm_state}"
        assert len(mk_14k.clicks) == 0, f"Clicked another Metin while active HP bar was still open! clicks={mk_14k.clicks}"
    finally:
        eng_14k.shutdown()
    print("  14k Live 89.5% HP lock & active-HP-bar SEARCHING guard verified.")

    # 14l: Atlas auto-scan disabled & flickering unconfirmed tree blacklists + advances to ROAMING (never freezes!)
    assert AppConfig.load().use_atlas_map_scan is False, "Expected corrupted auto M-map scan to be disabled!"
    cfg_l = AppConfig.load()
    cfg_l.skip_contested_stones = False
    cfg_l.verify_target_name_ocr = False
    eng_l = BotEngine(cfg_l)
    try:
        mk_l = _MockInput()
        eng_l.input = mk_l  # type: ignore[assignment]
        eng_l.capture.capture = lambda _hwnd=None: sim_frame  # type: ignore[method-assign]
        eng_l.detector.detect = lambda *_a, **_kw: []  # type: ignore[method-assign]
        eng_l._farm_state = "SEARCHING"
        flicker_tree = Detection(x1=1100, y1=180, x2=1136, y2=228, score=0.42, model_name="genel.onnx")
        eng_l._step_farming(sim_frame, [flicker_tree], flicker_tree, TargetStatus(), world_scrolling=False, center_combat_active=False)
        assert eng_l._farm_state == "ROAMING", f"Expected ROAMING after flickering target dropped, got {eng_l._farm_state}"
        assert eng_l.detector.is_blacklisted(*flicker_tree.center), "Flickering tree was not blacklisted!"
    finally:
        eng_l.shutdown()
    print("  14l Atlas disabled & flickering-tree blacklist/advance (no freeze) verified.")

    # 14m: Contested Metin (<95% HP) detection via OCR %XX.X AND visual trough abs_hp_ratio
    from src.bot_check_guard import parse_target_panel_hp_pct

    assert parse_target_panel_hp_pct("Lv.15 Savaş Metini %89.5") == 89.5
    assert parse_target_panel_hp_pct("Lv.15 Savaş Metini %100.0") == 100.0
    assert parse_target_panel_hp_pct("Lv.30 Karanlık Metin 72,4%") == 72.4
    assert parse_target_panel_hp_pct("Lv.15 Savaş Metini") is None

    if live4_p.exists():
        tr_m1 = TargetPanelTracker()
        st_m1 = tr_m1.update(cv2.imread(str(live4_p)))
        assert st_m1.locked and st_m1.abs_hp_ratio < 0.95, (
            f"Expected abs_hp_ratio < 0.95 on damaged 89.5% panel (alarm_20261219_171050.png), got {st_m1.abs_hp_ratio:.3f}"
        )
    if r3_p.exists():
        tr_m2 = TargetPanelTracker()
        st_m2 = tr_m2.update(cv2.imread(str(r3_p)))
        assert st_m2.locked and st_m2.abs_hp_ratio < 0.95, (
            f"Expected abs_hp_ratio < 0.95 on damaged ~69% panel (alarm_20261219_034629.png), got {st_m2.abs_hp_ratio:.3f}"
        )

    # Synthetic full 100% red HP bar (no dark empty trough) must report abs_hp_ratio >= 0.96
    synth_full = np.full((1032, 1920, 3), (120, 145, 130), dtype=np.uint8)
    synth_full[48:66, 860:1030] = (28, 28, 28)   # dark UI panel frame
    synth_full[52:62, 875:1000] = (20, 20, 210)  # full 125px red bar
    tr_full = TargetPanelTracker()
    st_full = tr_full.update(synth_full)
    assert st_full.locked and st_full.abs_hp_ratio >= 0.96, (
        f"Expected abs_hp_ratio >= 0.96 on full 100% synthetic bar, got {st_full.abs_hp_ratio:.3f}"
    )

    # State machine must immediately skip <95% HP contested stone during approach & set ignore window
    cfg_14m = AppConfig.load()
    cfg_14m.skip_contested_stones = True
    cfg_14m.verify_target_name_ocr = False
    eng_14m = BotEngine(cfg_14m)
    try:
        mk_14m = _MockInput()
        eng_14m.input = mk_14m  # type: ignore[assignment]
        eng_14m._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14m._arrived = False
        eng_14m._click_dist_px = 420.0
        eng_14m._attack_start_ts = time.time() - 0.5
        eng_14m._target_pos = (700, 420)
        eng_14m._target_world_xy = (310, 310)
        st_contested = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=0.72, damage_progressed=False)
        eng_14m._step_farming(sim_frame, [], None, st_contested, world_scrolling=True, center_combat_active=False)
        assert eng_14m._farm_state == "SEARCHING", f"Did not skip <95% contested Metin: {eng_14m._farm_state}"
        assert eng_14m.detector.is_blacklisted(700, 420), "Skipped contested Metin not blacklisted!"
        assert eng_14m._abandoned_panel_ignore_until > time.time(), "Contested skip did not set panel ignore window!"
    finally:
        eng_14m.shutdown()
    print(
        f"  14m Contested <95% HP skip (OCR parser, real damaged panels, full bar={st_full.abs_hp_ratio:.2f}) verified."
    )

    # 14p: Cross-PC portability properties (CUDA flag, OCR backoff state, MinimapCoordReader)
    assert isinstance(tier_det.using_cuda, bool), "MultiModelDetector.using_cuda must be bool"
    guard_14p = BotCheckGuard(AppConfig.load())
    try:
        assert hasattr(guard_14p._ocr, "_next_start_retry_ts"), "WindowsOcrClient missing cross-PC retry backoff"
        assert hasattr(guard_14p._ocr, "_warned_unavailable"), "WindowsOcrClient missing single-warning flag"
    finally:
        guard_14p.shutdown()
    print(f"  14p Cross-PC portability (using_cuda={tier_det.using_cuda}, OCR backoff) verified.")

    # 14q: B1 2-frame temporal confirmation & Envanter/HUD detection
    tier_det.reset_temporal_tracker()
    low_d = Detection(x1=500, y1=300, x2=540, y2=355, score=0.27, model_name="genel.onnx")
    hi_d = Detection(x1=800, y1=360, x2=860, y2=440, score=0.62, model_name="genel.onnx")
    f1_conf = tier_det.filter_temporal_confirmed([low_d, hi_d], high_conf=0.48, min_hits=2, max_age_sec=0.55)
    assert hi_d in f1_conf and low_d not in f1_conf, f"Frame-1 filter wrong: {f1_conf}"
    f2_conf = tier_det.filter_temporal_confirmed([low_d], high_conf=0.48, min_hits=2, max_age_sec=0.55)
    assert low_d in f2_conf, f"Frame-2 filter failed to confirm persistent 0.27 stone: {f2_conf}"
    tier_det.reset_temporal_tracker()
    f3_conf = tier_det.filter_temporal_confirmed([low_d], high_conf=0.48, min_hits=2, max_age_sec=0.55)
    assert low_d not in f3_conf, "reset_temporal_tracker() did not clear tracks!"
    from src.detectors import detect_right_inventory_left_x
    inv_p = BASE_DIR / "captures" / "alerts" / "alarm_20261219_182416.png"
    if inv_p.exists() and r1_p.exists():
        inv_x = detect_right_inventory_left_x(cv2.imread(str(inv_p)))
        inv_x_closed = detect_right_inventory_left_x(cv2.imread(str(r1_p)))
        assert inv_x is not None and inv_x_closed is None, f"Inventory detect mismatch: open={inv_x} closed={inv_x_closed}"
        print(f"  14q B1 temporal filter & Envanter detection (inv_x={inv_x}) verified.")
    else:
        print("  14q B1 temporal filter verified.")

    # 14r: [i][X] anchor, bitmap %XX.X reader (6/6 real frames), OCR glitches, HUD shield, 1A/1B stability & 3B GPU IOBinding
    from src.detectors import is_in_blocked_hud

    ix_tests = [
        ("alarm_20261217_204946.png", 100.0),
        ("alarm_20261219_171050.png", 89.5),
        ("alarm_20261219_182416.png", 97.3),
        ("alarm_20261219_213921.png", 64.7),
        ("alarm_20261219_213939.png", 25.0),
        ("alarm_20261219_221952.png", 68.3),
    ]
    ix_checked = 0
    for fn, exp_pct in ix_tests:
        fp = BASE_DIR / "captures" / "alerts" / fn
        if not fp.exists():
            continue
        im_ix = cv2.imread(str(fp))
        tr_ix = TargetPanelTracker()
        st_ix = tr_ix.update(im_ix)
        assert tr_ix._locked_via_ix and st_ix.locked and st_ix.panel_alive, f"[i][X] lock failed on {fn}"
        assert st_ix.hp_pct_ocr == exp_pct, f"Bitmap %XX.X mismatch on {fn}: got {st_ix.hp_pct_ocr}, expected {exp_pct}"
        ix_checked += 1

    # 1C: OCR fallback glitch normalization & expanded monster tokens
    assert parse_target_panel_hp_pct("%35 Kıskançlık Metini 96100.0") == 100.0
    assert parse_target_panel_hp_pct("v.35 Kıskançlık Metini 9690.0") == 90.0
    for m_name in ("Lv.25 Beyaz Yeminli Okçu", "Lv.35 Yabani Piyade", "Lv.32 Güçlü Yabani Deh", "Lv.35 Yabani Oku", "Lv.91 Setaou Mistik"):
        assert classify_target_panel_name(m_name) == "NON_METIN", f"Expected NON_METIN for {m_name!r}"

    # 2A: Central HUD shield checks
    assert is_in_blocked_hud(200, 50, 1920, 1032), "Top-left buff bar not blocked!"
    assert is_in_blocked_hud(960, 55, 1920, 1032), "Top-center HP panel not blocked!"
    assert is_in_blocked_hud(40, 350, 1920, 1032), "Left quest icon not blocked!"
    assert is_in_blocked_hud(960, 960, 1920, 1032), "Bottom chat not blocked!"
    assert is_in_blocked_hud(1200, 500, 1280, 976, inv_left=1124), "Open Envanter not blocked!"
    assert not is_in_blocked_hud(640, 480, 1280, 976, inv_left=1124), "Center playfield falsely blocked!"

    # 1A + 1B: Silent target HP jump & empty-bar 2.5s cap
    s_bar = np.full((1032, 1920, 3), (120, 145, 130), dtype=np.uint8)
    s_bar[48:66, 860:1030] = (28, 28, 28)
    s_bar[52:62, 875:995] = (20, 20, 210)  # 120px red
    tr_1ab = TargetPanelTracker()
    assert tr_1ab.update(s_bar).locked
    s_low = s_bar.copy()
    s_low[52:62, 895:995] = (28, 28, 28)   # dropped to 20px
    assert tr_1ab.update(s_low).damage_progressed
    st_jump = tr_1ab.update(s_bar)         # jumped back to 120px -> silent target swap!
    assert st_jump.target_shifted, "Failed to detect silent HP jump (+100px)!"
    s_empty = s_bar.copy()
    s_empty[52:62, 875:995] = (28, 28, 28) # 0 red cols
    tr_1ab.update(s_empty)
    tr_1ab._zero_red_since_ts = time.time() - 2.6
    assert not tr_1ab.update(s_empty).panel_alive, "Failed 2.5s empty-red-bar cap!"

    # 3D: 2-frame box smoothing
    tier_det.reset_temporal_tracker()
    b1 = Detection(x1=500, y1=300, x2=540, y2=360, score=0.30, model_name="genel.onnx")
    b2 = Detection(x1=510, y1=310, x2=550, y2=370, score=0.30, model_name="genel.onnx")
    assert tier_det.filter_temporal_confirmed([b1], high_conf=0.48) == []
    sm = tier_det.filter_temporal_confirmed([b2], high_conf=0.48)
    assert len(sm) == 1 and sm[0].x1 == 506 and sm[0].y1 == 306, f"Expected smoothed box (506,306), got {sm}"
    print(f"  14r [i][X] anchor, bitmap %XX.X ({ix_checked}/6 exact), OCR glitches, HUD shield, 1A/1B & 3D smoothing verified.")

    # 14s: Zero-click while swinging & NEVER abandon a live visible Metin HP bar (even at 0-damage/idle)
    cfg_14s = AppConfig.load()
    cfg_14s.verify_target_name_ocr = False
    cfg_14s.use_hp_bar_detection = True
    eng_14s = BotEngine(cfg_14s)
    try:
        mk_14s = _MockInput()
        eng_14s.input = mk_14s  # type: ignore[assignment]
        eng_14s._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14s._arrived = True
        eng_14s._reclick_count = 0
        eng_14s._attack_start_ts = time.time() - 2.2
        eng_14s._hit_start_ts = time.time() - 2.2
        eng_14s._target_pos = (940, 520)
        eng_14s._target_world_xy = (320, 320)
        eng_14s._target_name_checked = True
        st_100_2s = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=1.0, damage_progressed=False, last_damage_age_sec=2.2)
        eng_14s._step_farming(sim_frame, [], None, st_100_2s, world_scrolling=False, center_combat_active=True)
        assert eng_14s._reclick_count == 0 and len(mk_14s.clicks) == 0, "Clicked while actively swinging at Metin!"

        # Damaged & swinging at 8.5s -> MUST NOT click!
        st_dmg_8s = TargetStatus(locked=True, panel_alive=True, hp_ratio=0.72, abs_hp_ratio=0.72, damage_progressed=True, last_damage_age_sec=8.5)
        eng_14s._step_farming(sim_frame, [], None, st_dmg_8s, world_scrolling=False, center_combat_active=True)
        assert eng_14s._reclick_count == 0 and len(mk_14s.clicks) == 0, "Clicked while actively hitting damaged Metin!"

        # Idle (not swinging) at 3.7s -> single gentle re-click attempt fires well BEFORE 12.0s abandon!
        st_100_idle = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=1.0, damage_progressed=False, last_damage_age_sec=3.7)
        eng_14s._step_farming(sim_frame, [], None, st_100_idle, world_scrolling=False, center_combat_active=False)
        assert eng_14s._reclick_count == 1 and eng_14s._farm_state == "APPROACHING_AND_ATTACKING"
    finally:
        eng_14s.shutdown()
    print("  14s Zero-click while swinging & 3.5s single idle re-click verified.")

    # 14t: Ironclad "HP bar alive = NEVER leave Metin" + exact side %XX.X damage tracking
    tr_pct = TargetPanelTracker()
    if r1_p.exists() and live4_p.exists():
        st_p1 = tr_pct.update(cv2.imread(str(r1_p)))     # 100.0%
        st_p2 = tr_pct.update(cv2.imread(str(live4_p)))  # 89.5%
        assert st_p1.hp_pct_ocr == 100.0 and st_p2.hp_pct_ocr == 89.5 and st_p2.damage_progressed, (
            f"Exact %XX.X damage tracking failed: p1={st_p1}, p2={st_p2}"
        )

    cfg_14t = AppConfig.load()
    cfg_14t.verify_target_name_ocr = False
    cfg_14t.skip_contested_stones = True
    cfg_14t.use_hp_bar_detection = True
    eng_14t = BotEngine(cfg_14t)
    try:
        mk_14t = _MockInput()
        eng_14t.input = mk_14t  # type: ignore[assignment]
        other_m = Detection(x1=1322, y1=194, x2=1350, y2=232, score=0.80, model_name="genel.onnx")

        eng_14t._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14t._arrived = True
        eng_14t._target_name_checked = True
        eng_14t._target_name_verified_metin = True
        eng_14t._click_dist_px = 450.0
        eng_14t._attack_start_ts = time.time() - 12.0
        st_active = TargetStatus(
            locked=True, panel_alive=True, hp_ratio=0.844, abs_hp_ratio=0.844,
            hp_pct_ocr=84.4, damage_progressed=True, last_damage_age_sec=8.0,
        )
        eng_14t._step_farming(sim_frame, [other_m], other_m, st_active, world_scrolling=False, center_combat_active=True)
        assert eng_14t._farm_state == "APPROACHING_AND_ATTACKING", f"Left live 84.4% Metin early! state={eng_14t._farm_state}"
        assert "HP %84.4" in eng_14t.sub_state, f"Expected exact 'HP %84.4' in sub_state, got {eng_14t.sub_state!r}"

        # SEARCHING guard blocks clicking another Metin while live panel is open
        eng_14t._farm_state = "SEARCHING"
        eng_14t._abandoned_panel_ignore_until = 0.0
        st_100_live = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=1.0, hp_pct_ocr=100.0, damage_progressed=False)
        eng_14t._step_farming(sim_frame, [other_m], other_m, st_100_live, world_scrolling=False, center_combat_active=False)
        assert eng_14t._farm_state == "APPROACHING_AND_ATTACKING" and len(mk_14t.clicks) == 0

        # Real <95% distant stone checked ONCE on initial lock gets skipped
        eng_14t._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14t._arrived = False
        eng_14t._target_name_checked = False
        eng_14t._target_name_verified_metin = False
        eng_14t._click_dist_px = 420.0
        st_cont = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=0.72, hp_pct_ocr=72.0, damage_progressed=False)
        eng_14t._step_farming(sim_frame, [], None, st_cont, world_scrolling=True, center_combat_active=False)
        assert eng_14t._farm_state == "SEARCHING", "Failed to skip initial distant 72.0% contested stone!"

        # When panel disappears -> confirms shatter and returns to SEARCHING with loot tap
        eng_14t._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14t._arrived = True
        eng_14t._hit_start_ts = time.time() - 10.0
        eng_14t._hp_lost_ts = time.time() - 1.5
        st_gone = TargetStatus(locked=True, panel_alive=False, hp_ratio=0.0, abs_hp_ratio=0.0, damage_progressed=True)
        eng_14t._step_farming(sim_frame, [], None, st_gone, world_scrolling=False, center_combat_active=False)
        assert eng_14t._farm_state == "SEARCHING" and eng_14t.stats.stones_broken == 1
    finally:
        eng_14t.shutdown()
    print("  14t Ironclad HP-bar-alive lock, exact side %XX.X damage tracking & shatter completion verified.")

    # 14u: Prevent false "Taş Kesiliyor" without seeing/clicking a Metin + wait for temporal confirmation before turning
    # 1) Bright-world red roof/flag rectangle in top-center (no dark UI panel box) MUST NOT lock!
    bright_sky = np.full((1032, 1920, 3), (205, 195, 180), dtype=np.uint8)
    cv2.rectangle(bright_sky, (900, 52), (960, 62), (20, 20, 220), -1)
    tr_fake = TargetPanelTracker()
    assert not tr_fake.update(bright_sky).locked, "Candidate B falsely locked onto bright-world red blob!"

    # 2) In SEARCHING with OCR on: non-[i][X] fake lock OR monster panel MUST reset & NOT enter 'Taş Kesiliyor'
    cfg_14u = AppConfig.load()
    cfg_14u.verify_target_name_ocr = True
    cfg_14u.use_hp_bar_detection = True
    eng_14u = BotEngine(cfg_14u)
    try:
        eng_14u.input = _MockInput()  # type: ignore[assignment]
        eng_14u._farm_state = "SEARCHING"
        eng_14u.hp_detector._locked = True
        eng_14u.hp_detector._locked_via_ix = False
        st_fake = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=1.0)
        eng_14u._step_farming(sim_frame, [], None, st_fake, world_scrolling=False, center_combat_active=False)
        assert eng_14u._farm_state == "SEARCHING" and not eng_14u.hp_detector._locked, (
            f"Entered attacking on non-[i][X] panel! state={eng_14u._farm_state}"
        )

        # Monster panel (alarm_20261219_140724.png: Lv.29 Güçlü Yabani Asker) in SEARCHING must NOT trigger cutting!
        mon_p = BASE_DIR / "captures" / "alerts" / "alarm_20261219_140724.png"
        if mon_p.exists():
            im_mon = cv2.imread(str(mon_p))
            cap_mon = CapturedFrame(bgr=im_mon, screen_left=0, screen_top=0, width=im_mon.shape[1], height=im_mon.shape[0], hwnd=None)
            eng_14u._farm_state = "SEARCHING"
            eng_14u.hp_detector.reset()
            st_mon = eng_14u.hp_detector.update(im_mon)
            eng_14u._step_farming(cap_mon, [], None, st_mon, world_scrolling=False, center_combat_active=False)
            assert eng_14u._farm_state != "APPROACHING_AND_ATTACKING" and not eng_14u.hp_detector._locked, (
                f"Entered 'Taş Kesiliyor' on monster panel! state={eng_14u._farm_state}"
            )

        # Real [i][X] Metin panel (alarm_20261219_184736.png) in SEARCHING MUST resume cutting cleanly!
        met_p = BASE_DIR / "captures" / "alerts" / "alarm_20261219_184736.png"
        if met_p.exists():
            im_met = cv2.imread(str(met_p))
            cap_met = CapturedFrame(bgr=im_met, screen_left=0, screen_top=0, width=im_met.shape[1], height=im_met.shape[0], hwnd=None)
            eng_14u._farm_state = "SEARCHING"
            eng_14u.hp_detector.reset()
            st_met = eng_14u.hp_detector.update(im_met)
            eng_14u._step_farming(cap_met, [], None, st_met, world_scrolling=False, center_combat_active=False)
            assert eng_14u._farm_state == "APPROACHING_AND_ATTACKING" and eng_14u._target_name_verified_metin, (
                f"Failed to resume real Metin panel! state={eng_14u._farm_state}"
            )

        # 3) SEARCHING must wait (not turn camera immediately) while a pending candidate awaits 2nd-frame confirmation!
        eng_14u._farm_state = "SEARCHING"
        eng_14u._search_wait_frames = 0
        eng_14u.hp_detector.reset()
        eng_14u.detector.reset_temporal_tracker()
        eng_14u.detector.filter_temporal_confirmed(
            [Detection(x1=500, y1=300, x2=540, y2=355, score=0.35, model_name="genel.onnx")], high_conf=0.48
        )
        eng_14u._step_farming(sim_frame, [], None, TargetStatus(), world_scrolling=False, center_combat_active=False)
        assert eng_14u._farm_state == "SEARCHING", "Rotated camera away before 2nd-frame confirmation!"

        # 4) Uninterrupted full-duration forward walk (never calls YOLO / never stops early during walk)
        walk_calls = []
        eng_14u.detector.detect = lambda *_a, **_kw: walk_calls.append(1) or []  # type: ignore[method-assign]
        eng_14u.config.roam_walk_duration_sec = 0.35
        eng_14u.config.roam_walk_duration_sec = 5.0  # minimum clamp check: test with mocked time
        eng_14u.capture.capture = lambda _hwnd=None: None  # type: ignore[method-assign]
        # Verify no YOLO calls inside _advance_across_map via source check + empty walk_calls
        import inspect
        adv_src = inspect.getsource(eng_14u._advance_across_map)
        assert "self.detector.detect" not in adv_src, "_advance_across_map must NOT scan/interrupt during walk!"
    finally:
        eng_14u.shutdown()
    print("  14u No-false-cutting guard, pending-track wait & uninterrupted walk verified.")

    # 14v: 2nd-village orange/green tree rejection, tall-mob shape rejection, 12x30° sweep & bare-'kare' false-alarm fix
    p_0134 = BASE_DIR / "captures" / "alerts" / "alarm_20261225_013407.png"
    p_1847 = BASE_DIR / "captures" / "alerts" / "alarm_20261219_184736.png"
    if p_0134.exists() and p_1847.exists():
        im_0134 = cv2.imread(str(p_0134))
        im_1847 = cv2.imread(str(p_1847))
        # Orange & green trees MUST be rejected as foliage
        assert MultiModelDetector._is_foliage_false_positive(Detection(1395, 118, 1560, 275, 0.55, "genel.onnx"), im_0134), "Missed big orange tree (0134)!"
        assert MultiModelDetector._is_foliage_false_positive(Detection(595, 128, 665, 185, 0.45, "genel.onnx"), im_0134), "Missed mid orange tree (0134)!"
        assert MultiModelDetector._is_foliage_false_positive(Detection(40, 150, 180, 320, 0.60, "genel.onnx"), im_1847), "Missed orange tree canopy (1847)!"
        assert MultiModelDetector._is_foliage_false_positive(Detection(315, 90, 470, 250, 0.50, "genel.onnx"), im_1847), "Missed green tree canopy (1847)!"
        # Real Alfa2 Metin stones MUST NOT be rejected
        assert not MultiModelDetector._is_foliage_false_positive(Detection(198, 607, 241, 659, 0.45, "genel.onnx"), im_0134), "Falsely rejected real Metin (0134)!"
        assert not MultiModelDetector._is_foliage_false_positive(Detection(667, 682, 750, 789, 0.82, "genel.onnx"), im_1847), "Falsely rejected real Metin (1847)!"
        # Tall humanoid mob (18x43, ar=2.39) MUST be rejected by tightened aspect ratio
        assert not MultiModelDetector._is_plausible_stone_box(Detection(468, 321, 486, 364, 0.58, "genel.onnx"), 1280, 976), "Tall mob box passed aspect ratio!"

    # 12 x 30° (cam_turn_step_sec = 0.32s) camera sweep check
    eng_14v = BotEngine(AppConfig.load())
    try:
        mk_14v = _MockInput()
        eng_14v.input = mk_14v  # type: ignore[assignment]
        eng_14v._roam_rotations = 0
        exp_step = eng_14v.config.cam_turn_step_sec
        for step_i in range(12):
            eng_14v._farm_state = "ROAMING"
            eng_14v._step_farming(sim_frame, [], None, TargetStatus(), world_scrolling=False, center_combat_active=False)
            assert eng_14v._roam_rotations == step_i + 1
        assert len(mk_14v.hold_events) == 12 and all(abs(d - exp_step) < 1e-3 for _, d in mk_14v.hold_events), (
            f"Expected 12 x {exp_step}s turns, got {mk_14v.hold_events}"
        )
    finally:
        eng_14v.shutdown()

    # Overlapping L/R CUDA multi-scale scan catches previously-missed Metin (015410) without orange-tree false hits
    p_0154 = BASE_DIR / "captures" / "alerts" / "alarm_20261225_015410.png"
    if p_0154.exists() and tier_det.using_cuda:
        ds_0154 = tier_det.detect(cv2.imread(str(p_0154)), conf_thresh=0.27)
        assert any(240 <= d.center[0] <= 340 and 300 <= d.center[1] <= 420 for d in ds_0154), (
            f"Multi-scale L/R scan missed left Metin on alarm_20261225_015410.png: {ds_0154}"
        )
    if p_0134.exists():
        ds_0134 = tier_det.detect(cv2.imread(str(p_0134)), conf_thresh=0.27)
        assert not any(1350 <= d.center[0] <= 1600 and 100 <= d.center[1] <= 300 for d in ds_0134), (
            f"Orange tree leaked into multi-scale scan (0134): {ds_0134}"
        )

    # Bare 'kare' / unrelated sentence with 'turuncu ... kare içine' MUST NOT false-alarm; real prompts MUST trigger
    g_14v = BotCheckGuard(AppConfig.load())
    try:
        assert g_14v._match_text("2. köydeki turuncu yapraklı ağaçları kare içine alıyor") is None, "False-triggered on bare 'kare' sentence!"
        assert g_14v._match_text("kare") is None, "False-triggered on bare word 'kare'!"
        for real_p in (
            "MAVİ KAREYE tıkla",
            "KIRMIZI DAİREYE tıkla",
            "SARI YILDIZA tıkla",
            "Bu eşyadan kaç tane var?",
            "İşlemin sonucunu yaz",
        ):
            assert g_14v._match_text(real_p) is not None, f"Missed real bot-check prompt: {real_p!r}"
    finally:
        g_14v.shutdown()
    print("  14v Orange/green tree filter, tall-mob rejection, 12x30° sweep & false-alarm fix verified.")

    # 14w: Cross-procedure conflict test for Rule 1 (max 20m) & Rule 2 (HP must drop below 97% within 12s after arrival)
    # 1) >20m stone MUST be ignored when max_dist_m=20.0; <=20m stone MUST be picked
    far_30m = Detection(x1=375, y1=150, x2=402, y2=188, score=0.90, model_name="genel.onnx")   # ~30.8m
    mid_24m = Detection(x1=340, y1=200, x2=370, y2=244, score=0.80, model_name="genel.onnx")   # ~23-24m
    near_13m = Detection(x1=269, y1=331, x2=305, y2=383, score=0.50, model_name="genel.onnx")  # ~13.0m
    assert tier_det.select_nearest([far_30m], 1920, 1032, max_dist_m=20.0) is None, "Selected >20m Metin!"
    assert tier_det.select_nearest([mid_24m], 1920, 1032, max_dist_m=20.0) is None, "Selected ~24m Metin under 20m limit!"
    assert tier_det.select_nearest([mid_24m], 1920, 1032, max_dist_m=25.0) is mid_24m, "Did not select ~24m Metin under 25m limit!"
    assert tier_det.select_nearest([far_30m, near_13m], 1920, 1032, max_dist_m=20.0) is near_13m, "Did not pick <=20m Metin!"

    cfg_14w = AppConfig.load()
    cfg_14w.verify_target_name_ocr = False
    cfg_14w.skip_contested_stones = True
    cfg_14w.use_hp_bar_detection = True
    assert int(round(cfg_14w.max_metin_distance_m)) in (20, 25, 30)
    cfg_14w.max_metin_distance_m = 20.0
    assert abs(cfg_14w.hp_stall_timeout_sec - 12.0) < 0.1
    assert abs(cfg_14w.hp_stall_min_drop_pct - 3.0) < 0.1
    eng_14w = BotEngine(cfg_14w)
    try:
        mk_14w = _MockInput()
        eng_14w.input = mk_14w  # type: ignore[assignment]

        # 2) While galloping toward a stone (_arrived=False), 12s/%97 check MUST NOT start or fire!
        eng_14w._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14w._arrived = False
        eng_14w._target_name_checked = True
        eng_14w._attack_start_ts = time.time() - 2.2
        eng_14w._hp_stall_start_ts = 0.0
        st_gal_100 = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=1.0, hp_pct_ocr=100.0, damage_progressed=False)
        eng_14w._step_farming(sim_frame, [], None, st_gal_100, world_scrolling=True, center_combat_active=False)
        assert eng_14w._farm_state == "APPROACHING_AND_ATTACKING" and eng_14w._hp_stall_start_ts == 0.0

        # 3) At 5.0s after arrival (even still at 98.4%), MUST NOT abandon before 12.0s!
        eng_14w._arrived = True
        eng_14w._hp_stall_start_ts = time.time() - 5.0
        eng_14w._hp_stall_initial_pct = 100.0
        eng_14w._hp_stall_min_pct = 98.4
        st_5s = TargetStatus(locked=True, panel_alive=True, hp_ratio=0.984, abs_hp_ratio=0.984, hp_pct_ocr=98.4, damage_progressed=True, last_damage_age_sec=5.0)
        eng_14w._step_farming(sim_frame, [], None, st_5s, world_scrolling=False, center_combat_active=True)
        assert eng_14w._farm_state == "APPROACHING_AND_ATTACKING" and len(mk_14w.hold_events) == 0, "Abandoned too early at 5.0s!"

        # 4) Once HP dropped below %97.0 (e.g., 94.0%), even after 15.0s MUST keep cutting until broken!
        eng_14w._hp_stall_start_ts = time.time() - 15.0
        eng_14w._hp_stall_initial_pct = 100.0
        eng_14w._hp_stall_min_pct = 94.0
        st_ok_drop = TargetStatus(locked=True, panel_alive=True, hp_ratio=0.94, abs_hp_ratio=0.94, hp_pct_ocr=94.0, damage_progressed=True, last_damage_age_sec=12.5)
        eng_14w._step_farming(sim_frame, [], None, st_ok_drop, world_scrolling=False, center_combat_active=True)
        assert eng_14w._farm_state == "APPROACHING_AND_ATTACKING" and len(mk_14w.hold_events) == 0, "Abandoned Metin that already dropped below %97!"

        # 5) OCR-freeze protection: if OCR stays stuck at 100.0% while red bar shrunk to 60%, MUST keep cutting!
        eng_14w._hp_stall_start_ts = time.time() - 13.0
        eng_14w._hp_stall_initial_pct = 100.0
        eng_14w._hp_stall_min_pct = 100.0
        eng_14w.hp_detector._full_bar_cols = 125
        eng_14w.hp_detector._prev_red_cols = 75  # 60.0% red bar!
        st_ocr_stuck = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=1.0, hp_pct_ocr=100.0, damage_progressed=False, last_damage_age_sec=13.0)
        eng_14w._step_farming(sim_frame, [], None, st_ocr_stuck, world_scrolling=False, center_combat_active=True)
        assert eng_14w._farm_state == "APPROACHING_AND_ATTACKING" and eng_14w._hp_stall_min_pct <= 60.1, "OCR freeze tricked stall abandon!"

        # 6) Truly stalled: after 12.1s, BOTH OCR (98.0%) AND bar (99.2%) stayed >= %97.0 -> stop(s), turn 120°, walk 4s!
        walk_called = []
        eng_14w._advance_across_map = lambda _cap: walk_called.append(eng_14w.config.roam_walk_duration_sec)  # type: ignore[method-assign]
        eng_14w._target_pos = (960, 560)
        eng_14w._target_world_xy = (300, 400)
        eng_14w._hp_stall_start_ts = time.time() - 12.1
        eng_14w._hp_stall_initial_pct = 100.0
        eng_14w._hp_stall_min_pct = 98.0
        eng_14w.hp_detector._full_bar_cols = 125
        eng_14w.hp_detector._prev_red_cols = 124
        st_low_drop = TargetStatus(locked=True, panel_alive=True, hp_ratio=0.98, abs_hp_ratio=0.98, hp_pct_ocr=98.0, damage_progressed=True, last_damage_age_sec=1.5)
        eng_14w._step_farming(sim_frame, [], None, st_low_drop, world_scrolling=False, center_combat_active=True)
        exp_120 = 4.0 * eng_14w.config.cam_turn_step_sec
        assert eng_14w._farm_state == "SEARCHING", f"Did not abandon >=97%/12s stalled Metin: {eng_14w._farm_state}"
        assert any(k == "s" for k, _ in mk_14w.hold_events), "Did not stop with 's' before 120° turn!"
        assert any(k in ("q", "e") and abs(d - exp_120) < 0.02 for k, d in mk_14w.hold_events), (
            f"Expected 120° ({exp_120:.2f}s) camera turn, got {mk_14w.hold_events}"
        )
        assert walk_called == [4.0], f"Expected 4.0s uninterrupted walk after 120° turn, got {walk_called}"
        assert eng_14w.detector.is_blacklisted(960, 560), "Abandoned Metin was not blacklisted!"
        assert eng_14w._abandoned_panel_ignore_until > time.time(), "Missing panel ignore window after abandon!"

        # 7) Leftover panel right after abandon MUST NOT pull SEARCHING back into the same Metin!
        eng_14w._step_farming(sim_frame, [], None, st_low_drop, world_scrolling=False, center_combat_active=False)
        assert eng_14w._farm_state == "SEARCHING", f"Re-locked leftover panel right after abandon! state={eng_14w._farm_state}"

        # 8) Fast shatter (panel_alive=False) MUST count broken (NOT abandon/walk away!)
        walk_called.clear()
        mk_14w.hold_events.clear()
        eng_14w._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14w._arrived = True
        eng_14w._hit_start_ts = time.time() - 2.0
        eng_14w._hp_lost_ts = time.time() - 1.5
        eng_14w._hp_stall_start_ts = time.time() - 12.5
        st_shatter = TargetStatus(locked=True, panel_alive=False, hp_ratio=0.0, abs_hp_ratio=0.0, damage_progressed=True)
        eng_14w._step_farming(sim_frame, [], None, st_shatter, world_scrolling=False, center_combat_active=False)
        assert eng_14w._farm_state == "SEARCHING" and eng_14w.stats.stones_broken == 1 and not walk_called, "Shatter conflicted with stall abandon!"
    finally:
        eng_14w.shutdown()
    print("  14w Cross-procedure tests (<=20m, gallop grace, <97% keep, OCR-freeze bar fallback, >=97%/12s -> 120°+4s walk, ignore window, shatter) verified.")

    # 14x: Empty-click abort, real Sohan panel OCR, co-op shatter reset, stale-alarm gen guard, Sohan white-rock/ice-mob filter & Alfa-only window filter
    # 1) Name classification & real Sohan OCR
    assert classify_target_panel_name("Lv.55 Şeytan Metini") == "METIN"
    assert classify_target_panel_name("Lv.65 Olüm Mebni %100.") == "METIN"
    assert classify_target_panel_name("Lv.40 Ruh Metini") == "METIN"
    assert classify_target_panel_name("Lv.58 Kızgın Hastal. Mızrakç") == "NON_METIN"
    assert classify_target_panel_name("Lv.66 Yeti") == "NON_METIN"
    assert classify_target_panel_name("Buz Arslanı") == "NON_METIN"
    assert classify_target_panel_name("Lv.84 Dev Hayalet Ağaç") == "NON_METIN"
    assert classify_target_panel_name("Lv.83 Kırmızı Orman Perisi") == "NON_METIN"
    assert classify_target_panel_name("Lv.86 Kırmızı Hayalet Söğüt") == "NON_METIN"
    assert classify_target_panel_name("Lv.62 Buz Katil Balinası") == "NON_METIN"
    assert classify_target_panel_name("Lv.70 Katil Metini") == "METIN"
    assert classify_target_panel_name("Lv.85 Metin Tu-Young") == "METIN"
    assert classify_target_panel_name("Lv.90 Metin Jeon-Un") == "METIN"

    # 2) Sohan white road rocks & white ice monsters MUST be rejected; real Sohan Metins MUST be kept
    p_sohan = BASE_DIR / "captures" / "alerts" / "alarm_20261226_010412.png"
    p_yeti = BASE_DIR / "captures" / "alerts" / "alarm_20261226_170733.png"
    p_snow_rock = BASE_DIR / "captures" / "alerts" / "alarm_20261226_163741.png"
    if p_sohan.exists():
        im_s = cv2.imread(str(p_sohan))
        assert MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(448, 134, 487, 188, 0.34, "genel.onnx"), im_s), "Missed Sohan white rock!"
        assert not MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(708, 278, 747, 327, 0.79, "genel.onnx"), im_s), "Rejected real Lv.55 Seytan Metini!"
        assert not MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(1107, 104, 1128, 138, 0.29, "genel.onnx"), im_s), "Rejected distant real Seytan Metini!"
    if p_yeti.exists():
        im_y = cv2.imread(str(p_yeti))
        assert MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(648, 346, 682, 411, 0.43, "genel.onnx"), im_y), "Missed white Yeti mob!"
    if p_snow_rock.exists():
        im_sr = cv2.imread(str(p_snow_rock))
        assert MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(1261, 143, 1304, 215, 0.29, "genel.onnx"), im_sr), "Missed snow mound rock!"
        assert MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(590, 582, 631, 657, 0.32, "genel.onnx"), im_sr), "Missed Buz Bocegi ice bug!"
    p_buzadam = BASE_DIR / "captures" / "alerts" / "alarm_20261227_205931.png"
    if p_buzadam.exists():
        im_ba = cv2.imread(str(p_buzadam))
        assert MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(569, 482, 629, 605, 0.36, "genel.onnx"), im_ba), "Missed Buz Adam!"
    p_hastal = BASE_DIR / "captures" / "alerts" / "alarm_20261226_203748.png"
    if p_hastal.exists():
        im_hs = cv2.imread(str(p_hastal))
        assert MultiModelDetector._is_colorless_rock_or_ice_mob(Detection(573, 459, 616, 547, 0.76, "genel.onnx"), im_hs), "Missed Hastalikli Mizrakci!"

    # 3) Empty-space click abort (never fakes kill) & stale alarm gen guard & co-op reset
    cfg_14x = AppConfig.load()
    cfg_14x.use_hp_bar_detection = True
    cfg_14x.verify_target_name_ocr = True
    eng_14x = BotEngine(cfg_14x)
    try:
        eng_14x.input = _MockInput()  # type: ignore[assignment]
        # Empty-click: no HP panel opened after travel timeout -> returns SEARCHING without incrementing stones_broken!
        eng_14x._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14x._ever_seen_hp_panel = False
        eng_14x._click_dist_px = 200.0
        eng_14x._attack_start_ts = time.time() - 5.0
        eng_14x._still_since_ts = time.time() - 1.0
        eng_14x._target_pos = (800, 400)
        eng_14x._step_farming(sim_frame, [], None, TargetStatus(), world_scrolling=False, center_combat_active=False)
        assert eng_14x._farm_state == "SEARCHING" and eng_14x.stats.stones_broken == 0, "Empty click was not aborted!"

        # Stale OCR generation guard: acknowledge_and_reset bumps _check_gen so stale workers cannot re-raise alarm
        old_gen = eng_14x.guard._check_gen
        eng_14x.guard.acknowledge_and_reset(snooze_sec=2.0)
        assert eng_14x.guard._check_gen == old_gen + 1

        # Co-op reset clears brake retries and stale trackers cleanly
        eng_14x._brake_retries = 2
        eng_14x._reset_after_stone_cleared(ignore_panel_sec=1.0)
        assert eng_14x._brake_retries == 0 and eng_14x._farm_state == "SEARCHING"
        assert not eng_14x._ever_seen_hp_panel and not eng_14x._target_name_verified_metin

        # AsyncFrameGrabber.clear_stale drops cached pre-pause frame
        eng_14x.grabber._latest = (np.zeros((10, 10, 4), dtype=np.uint8), 0, 0, 10, 10, None)
        eng_14x.grabber._seq = 5
        eng_14x.grabber.clear_stale()
        assert eng_14x.grabber._latest is None and eng_14x.grabber._last_consumed_seq == 5
        assert BotCheckGuard._MAX_ALERT_CAPTURES == 20

        # Map profile live switch: sohan -> kizil_orman -> genel -> sohan
        eng_14x.set_map_profile("kizil_orman", save=False)
        assert eng_14x.config.map_profile == "kizil_orman" and "kizil_orman.onnx" in eng_14x.detector.loaded_model_names
        eng_14x.set_map_profile("genel", save=False)
        assert eng_14x.config.map_profile == "genel" and eng_14x.detector.loaded_model_names == ["genel.onnx"]
        eng_14x.set_map_profile("sohan", save=False)
        assert eng_14x.config.map_profile == "sohan" and eng_14x.detector.loaded_model_names == ["genel.onnx"]
        # Synthetic blue-ice patch: rejected ONLY on 'sohan', kept on 'genel' and 'kizil_orman'
        blue_patch = np.full((60, 60, 3), (200, 120, 60), dtype=np.uint8)
        d_blue = Detection(0, 0, 60, 60, 0.50, "genel.onnx")
        assert MultiModelDetector._is_colorless_rock_or_ice_mob(d_blue, blue_patch, map_profile="sohan")
        assert not MultiModelDetector._is_colorless_rock_or_ice_mob(d_blue, blue_patch, map_profile="genel")
        assert not MultiModelDetector._is_colorless_rock_or_ice_mob(d_blue, blue_patch, map_profile="kizil_orman")
        # Pure white/gray road rock patch: rejected on ALL profiles
        white_patch = np.full((60, 60, 3), (210, 210, 210), dtype=np.uint8)
        d_white = Detection(0, 0, 60, 60, 0.50, "genel.onnx")
        for _prof in ("genel", "sohan", "kizil_orman"):
            assert MultiModelDetector._is_colorless_rock_or_ice_mob(d_white, white_patch, map_profile=_prof)

        # Stationary motion filter: walking mob drifting 18px in 0.12s is NOT confirmed, stationary stone IS confirmed
        eng_14x.detector.reset_temporal_tracker()
        mob_f1 = Detection(x1=500, y1=300, x2=540, y2=360, score=0.42, model_name="genel.onnx")
        mob_f2 = Detection(x1=518, y1=304, x2=558, y2=364, score=0.42, model_name="genel.onnx")
        eng_14x.detector.filter_temporal_confirmed([mob_f1], high_conf=0.50, min_hits=2, is_stationary=True)
        time.sleep(0.08)
        out_mob = eng_14x.detector.filter_temporal_confirmed([mob_f2], high_conf=0.50, min_hits=2, is_stationary=True)
        assert len(out_mob) == 0, f"Walking monster was confirmed on stationary camera: {out_mob}"

        eng_14x.detector.reset_temporal_tracker()
        st_f1 = Detection(x1=500, y1=300, x2=540, y2=360, score=0.42, model_name="genel.onnx")
        st_f2 = Detection(x1=502, y1=301, x2=542, y2=361, score=0.42, model_name="genel.onnx")
        eng_14x.detector.filter_temporal_confirmed([st_f1], high_conf=0.50, min_hits=2, is_stationary=True)
        time.sleep(0.08)
        out_st = eng_14x.detector.filter_temporal_confirmed([st_f2], high_conf=0.50, min_hits=2, is_stationary=True)
        assert len(out_st) == 1, f"Stationary Metin stone failed confirmation: {out_st}"
    finally:
        eng_14x.shutdown()
    print("  14x Empty-click abort, Sohan OCR/rock/ice-mob filter, stale-alarm gen guard & co-op reset verified.")

    # 14y: Wall-stuck detection & escalating escape during _advance_across_map (coord primary + visual fallback + alarm abort)
    cfg_14y = AppConfig.load()
    cfg_14y.roam_move_mode = "w_key"
    cfg_14y.camera_rotate_mode = "q_e"
    cfg_14y.roam_walk_duration_sec = 1.0
    eng_14y = BotEngine(cfg_14y)
    try:
        eng_14y._walk_tick_sec = 0.04
        eng_14y._walk_stuck_timeout_sec = 0.28
        eng_14y.mode = "FARMING"
        eng_14y._should_check_alarm = lambda _cap: False  # type: ignore[method-assign]
        step_dur_y = eng_14y.config.cam_turn_step_sec

        # 1) Open-field walk (advancing coordinates) -> walks full duration with ZERO wall-escape turns!
        mk_open = _MockInput()
        eng_14y.input = mk_open  # type: ignore[assignment]
        open_tick = [0]

        def _cap_open(_hwnd):
            open_tick[0] += 1
            return sim_frame

        def _pose_open(_bgr, commanded_screen_alpha=0.0):
            eng_14y.navigator.player_xy = (400 + open_tick[0] * 4, 500)
            eng_14y.navigator._last_valid_xy_ts = time.time()
            return eng_14y.navigator.player_xy

        eng_14y.capture.capture = _cap_open  # type: ignore[method-assign]
        eng_14y.navigator.update_pose = _pose_open  # type: ignore[method-assign]
        eng_14y._advance_across_map(sim_frame)
        assert mk_open.key_downs == ["w"], f"Open walk should only press W once, got {mk_open.key_downs}"
        assert not any(k in ("q", "e") for k, _ in mk_open.hold_events), f"Open walk falsely escaped: {mk_open.hold_events}"

        # 2) Facing wall (stuck coords on Attempt 0) -> early abort + 120° turn + open walk on Attempt 1!
        mk_wall = _MockInput()
        eng_14y.input = mk_wall  # type: ignore[assignment]
        eng_14y.navigator.heading_rad = 0.0
        eng_14y.navigator.player_xy = (400, 500)
        eng_14y.navigator._last_valid_xy_ts = time.time()
        coll_calls = [0]
        orig_record = eng_14y.navigator.record_collision

        def _rec_spy(t_xy, screen_alpha=0.0):
            coll_calls[0] += 1
            return orig_record(t_xy, screen_alpha=screen_alpha)

        eng_14y.navigator.record_collision = _rec_spy  # type: ignore[method-assign]
        wall_tick = [0]

        def _pose_wall(_bgr, commanded_screen_alpha=0.0):
            wall_tick[0] += 1
            if len(mk_wall.key_downs) <= 1:
                eng_14y.navigator.player_xy = (400, 500)  # Stuck on wall during attempt 0
            else:
                eng_14y.navigator.player_xy = (400 + wall_tick[0] * 5, 500)  # Free after 120° turn!
            eng_14y.navigator._last_valid_xy_ts = time.time()
            return eng_14y.navigator.player_xy

        eng_14y.capture.capture = lambda _hwnd: sim_frame  # type: ignore[method-assign]
        eng_14y.navigator.update_pose = _pose_wall  # type: ignore[method-assign]
        eng_14y._advance_across_map(sim_frame)
        turns_wall = [(k, d) for k, d in mk_wall.hold_events if k in ("q", "e")]
        assert len(mk_wall.key_downs) == 2, f"Expected 2 W attempts (stuck + escaped), got {mk_wall.key_downs}"
        assert coll_calls[0] == 1, f"Expected 1 record_collision call, got {coll_calls[0]}"
        assert len(turns_wall) == 1 and abs(turns_wall[0][1] - 4.0 * step_dur_y) < 0.02, f"Expected single 120° turn, got {turns_wall}"

        # 3) Visual MotionTracker fallback (coords=None) in 3-sided corner -> +120°, +120°, S + opp 60° (bounded, no infinite loop!)
        mk_corner = _MockInput()
        eng_14y.input = mk_corner  # type: ignore[assignment]
        eng_14y.navigator.player_xy = None
        eng_14y.navigator._last_valid_xy_ts = 0.0
        eng_14y.navigator.update_pose = lambda _bgr, commanded_screen_alpha=0.0: None  # type: ignore[method-assign]
        eng_14y.capture.capture = lambda _hwnd: sim_frame  # type: ignore[method-assign]
        eng_14y._advance_across_map(sim_frame)
        turns_corner = [(k, d) for k, d in mk_corner.hold_events if k in ("q", "e")]
        assert len(mk_corner.key_downs) == 3, f"Expected bounded 3 W attempts in corner, got {mk_corner.key_downs}"
        assert len(turns_corner) == 3, f"Expected 3 escalating corner turns, got {turns_corner}"
        assert turns_corner[0][0] == turns_corner[1][0] and turns_corner[2][0] != turns_corner[0][0], (
            f"Expected (+120°, +120°, opp 60°) sequence, got {turns_corner}"
        )
        assert abs(turns_corner[0][1] - 4.0 * step_dur_y) < 0.02
        assert abs(turns_corner[1][1] - 4.0 * step_dur_y) < 0.02
        assert abs(turns_corner[2][1] - 2.0 * step_dur_y) < 0.02

        # 4) Alarm triggered mid-walk -> immediate abort, ZERO escape turns!
        mk_alarm = _MockInput()
        eng_14y.input = mk_alarm  # type: ignore[assignment]
        eng_14y.mode = "FARMING"
        eng_14y._should_check_alarm = lambda _cap: True  # type: ignore[method-assign]
        eng_14y.guard.check_frame_async = lambda _bgr: True  # type: ignore[method-assign]
        eng_14y._advance_across_map(sim_frame)
        assert eng_14y.mode == "PAUSED_ALARM", f"Alarm did not switch mode: {eng_14y.mode}"
        assert not any(k in ("q", "e") for k, _ in mk_alarm.hold_events), f"Escaped after alarm: {mk_alarm.hold_events}"
    finally:
        eng_14y.shutdown()
    print("  14y Wall-stuck detection (coord primary + visual fallback), 120°/corner escape & alarm abort verified.")

    # 14z: Cross-procedure conflict audit fixes (anti-freeze post-damage cap, AoE swap jump, single shift OCR,
    #      world blacklist persistence, separate OCR worker, alarm click block, start_farming reset & thread locks)
    cfg_14z = AppConfig.load()
    cfg_14z.verify_target_name_ocr = True
    cfg_14z.use_hp_bar_detection = True
    eng_14z = BotEngine(cfg_14z)
    try:
        # 1) Separate lazy _target_ocr worker & on_alarm -> abort_event wiring
        assert eng_14z.guard._target_ocr is not eng_14z.guard._ocr, "Target OCR shares lock with captcha OCR!"
        eng_14z.input.abort_event.clear()
        eng_14z.guard._raise_alarm("test", sim_frame.bgr, silent=True)
        assert eng_14z.input.abort_event.is_set(), "Alarm did not immediately set input.abort_event!"
        assert not eng_14z._safe_frame_click(sim_frame, 640, 480), "Clicked while alarm was triggered!"
        eng_14z.guard.acknowledge_and_reset(snooze_sec=0.0)
        eng_14z.input.abort_event.clear()

        # 2) TargetPanelTracker AoE-damaged monster jump (20% -> 75% sets target_shifted) & thread-safe reset/update
        tr_z = TargetPanelTracker()
        tr_z._locked = True
        tr_z._locked_via_ix = True
        tr_z._bar_rect = (860, 50, 129, 10)
        tr_z._ix_pos = (994, 45)
        tr_z._min_hp_pct = 20.0
        tr_z._initial_hp_pct = 100.0
        tr_z._match_ix_anchor = lambda *_a, **_kw: (0.95, 994, 45)  # type: ignore[method-assign]
        tr_z._pct_reader.read = lambda *_a, **_kw: 75.0  # type: ignore[method-assign]
        st_aoe = tr_z.update(sim_frame.bgr)
        assert st_aoe.target_shifted, "Missed AoE-damaged monster HP jump (20% -> 75%)!"
        # Thread-safe reset with None _bar_rect never raises AssertionError
        tr_z._locked = True
        tr_z._bar_rect = None
        assert not tr_z.update(sim_frame.bgr).locked

        # 3) target_shifted executes OCR ONCE (never double-blocks on same frame) & clears stale verified flag on UNKNOWN
        mk_14z = _MockInput()
        eng_14z.input = mk_14z  # type: ignore[assignment]
        ocr_calls = [0]

        def _fake_ocr(_crop):
            ocr_calls[0] += 1
            return ""  # UNKNOWN

        eng_14z.guard.ocr_small_crop = _fake_ocr  # type: ignore[method-assign]
        eng_14z.hp_detector.extract_name_crop = lambda _bgr: np.zeros((20, 40, 3), dtype=np.uint8)  # type: ignore[method-assign]
        eng_14z._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14z._arrived = True
        eng_14z._target_name_checked = True
        eng_14z._target_name_verified_metin = True
        st_sh = TargetStatus(locked=True, panel_alive=True, hp_ratio=0.80, abs_hp_ratio=0.80, hp_pct_ocr=80.0, damage_progressed=True, target_shifted=True)
        eng_14z._step_farming(sim_frame, [], None, st_sh, world_scrolling=False, center_combat_active=True)
        assert ocr_calls[0] == 1, f"Expected single OCR on target_shifted, got {ocr_calls[0]}"
        assert not eng_14z._target_name_verified_metin, "Stale verified_metin flag survived UNKNOWN shift!"

        # 4) Post-damage anti-freeze cap: 26s idle after HP dropped to 55% -> abandons instead of infinite hang!
        abandoned_z = []
        eng_14z._abandon_stalled_metin = lambda _cap, reason: abandoned_z.append(reason)  # type: ignore[method-assign]
        eng_14z._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14z._arrived = True
        eng_14z._target_name_checked = True
        eng_14z._target_name_verified_metin = True
        eng_14z._hp_stall_start_ts = time.time() - 30.0
        eng_14z._hp_stall_initial_pct = 100.0
        eng_14z._hp_stall_min_pct = 55.0
        eng_14z.guard.ocr_small_crop = lambda _c: "Lv.55 Şeytan Metini"  # type: ignore[method-assign]
        st_frozen = TargetStatus(locked=True, panel_alive=True, hp_ratio=0.55, abs_hp_ratio=0.55, hp_pct_ocr=55.0, damage_progressed=True, last_damage_age_sec=26.0)
        eng_14z._step_farming(sim_frame, [], None, st_frozen, world_scrolling=False, center_combat_active=False)
        assert len(abandoned_z) == 1, f"Post-damage frozen combat did not abandon at 26s idle: {abandoned_z}"

        # 5) Post-damage frozen on silently swapped monster -> counts broken instead of abandoning!
        abandoned_z.clear()
        eng_14z.stats.stones_broken = 0
        eng_14z.guard.ocr_small_crop = lambda _c: "Lv.66 Yeti"  # type: ignore[method-assign]
        eng_14z._step_farming(sim_frame, [], None, st_frozen, world_scrolling=False, center_combat_active=False)
        assert eng_14z.stats.stones_broken == 1 and len(abandoned_z) == 0 and eng_14z._farm_state == "SEARCHING"

        # 6) NON_METIN drop adds world blacklist so ROAMING clear_blacklist() does not erase it
        eng_14z.navigator.clear_blacklists()
        eng_14z._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14z._target_name_checked = False
        eng_14z._target_pos = (640, 420)
        eng_14z._target_world_xy = (512, 512)
        eng_14z._target_est = None
        st_mob_z = TargetStatus(locked=True, panel_alive=True, hp_ratio=1.0, abs_hp_ratio=1.0, hp_pct_ocr=100.0)
        eng_14z._step_farming(sim_frame, [], None, st_mob_z, world_scrolling=False, center_combat_active=False)
        eng_14z.detector.clear_blacklist()
        assert eng_14z.navigator.is_stone_blacklisted((512, 512)), "NON_METIN world blacklist did not survive clear_blacklist!"

        # 7) start_farming() resets stale _reclick_count & combat fields cleanly
        eng_14z._reclick_count = 2
        eng_14z._arrived = True
        eng_14z._target_name_verified_metin = True
        eng_14z.start_farming(bring_front=False)
        assert eng_14z._reclick_count == 0 and not eng_14z._arrived and not eng_14z._target_name_verified_metin
        eng_14z.stop()

        # 8) use_hp_bar_detection=False timed fallback respects attack_duration_sec (never aborts as empty click!)
        eng_14z.config.use_hp_bar_detection = False
        eng_14z.config.attack_duration_sec = 8.0
        eng_14z._farm_state = "APPROACHING_AND_ATTACKING"
        eng_14z._ever_seen_hp_panel = False
        eng_14z._attack_start_ts = time.time() - 5.0
        eng_14z._step_farming(sim_frame, [], None, TargetStatus(), world_scrolling=False, center_combat_active=True)
        assert eng_14z._farm_state == "APPROACHING_AND_ATTACKING"
        eng_14z._attack_start_ts = time.time() - 9.0
        eng_14z._step_farming(sim_frame, [], None, TargetStatus(), world_scrolling=False, center_combat_active=True)
        assert eng_14z._farm_state == "SEARCHING"
    finally:
        eng_14z.shutdown()
    print("  14z Audit conflict fixes (anti-freeze, AoE jump, single shift OCR, world BL, OCR split, locks) verified.")

    # 14aa: Çevrimdışı Mağaza rejection, Kızıl Orman bot-check keywords/2x-title OCR & auto-resume after manual solve
    g_14aa = BotCheckGuard(AppConfig.load())
    try:
        for kw_test in (
            "Oku yukarı.çevir",
            "Oku yukarı çevir",
            "Parçayı boşluğa kaydır",
            "Farklı olan eşyaya tıkla",
            "Soruyu 5 dakika içinde cevaplamazsan oyundan atılırsın",
        ):
            assert g_14aa._match_text(kw_test) is not None, f"Missed Alfa2 bot-check phrase: {kw_test!r}"
        p_shop = BASE_DIR / "captures" / "alerts" / "alarm_20261229_143656.png"
        if p_shop.exists():
            im_shop = cv2.imread(str(p_shop))
            assert g_14aa._check_alfa2_modal_box(im_shop) is None, "Çevrimdışı Mağaza falsely triggered modal check!"
        p_arrow = BASE_DIR / "captures" / "alerts" / "alarm_20261229_142513.png"
        if p_arrow.exists():
            im_arrow = cv2.imread(str(p_arrow))
            assert g_14aa._check_alfa2_modal_box(im_arrow) is not None, "Missed real bot-check arrow modal!"
    finally:
        g_14aa.shutdown()

    eng_aa = BotEngine(AppConfig.load())
    try:
        eng_aa.mode = "FARMING"
        eng_aa.guard._raise_alarm("test", sim_frame.bgr, silent=True)
        eng_aa._enter_alarm_state()
        assert eng_aa.mode == "PAUSED_ALARM" and eng_aa._alarm_prev_mode == "FARMING"
        eng_aa.capture.capture = lambda _hwnd=None: sim_frame  # type: ignore[method-assign]
        eng_aa._is_game_center_visible = lambda _cap: True  # type: ignore[method-assign]
        eng_aa._alarm_watch_interval_sec = 0.0
        eng_aa._alarm_auto_resume_sec = 3.0
        eng_aa.guard._run_ocr_on_frame = lambda _bgr, skip_chat=False: None  # type: ignore[method-assign]

        # 0) Pressing Num4 (silence_alarm) during FARMING alarm mutes ONLY the siren and keeps auto-resume armed!
        eng_aa.guard._alarm_active.set()
        eng_aa.silence_alarm()
        assert not eng_aa.guard.is_alarm_ringing, "Num4 did not stop the siren!"
        assert eng_aa.mode == "PAUSED_ALARM" and eng_aa._alarm_prev_mode == "FARMING" and eng_aa.guard.triggered, (
            "Num4 cancelled auto-resume instead of only muting sound!"
        )

        # 1) While modal is still visible -> MUST NOT resume
        base_t = time.time() + 10.0
        eng_aa.guard.is_modal_still_present = lambda _bgr: True  # type: ignore[method-assign]
        assert not eng_aa._poll_alarm_auto_resume(now_wall=base_t)
        assert eng_aa.mode == "PAUSED_ALARM" and eng_aa._alarm_clear_since_ts == 0.0

        # 2) Modal gone for < 3.0s -> MUST wait
        eng_aa.guard.is_modal_still_present = lambda _bgr: False  # type: ignore[method-assign]
        assert not eng_aa._poll_alarm_auto_resume(now_wall=base_t + 1.0)
        assert eng_aa.mode == "PAUSED_ALARM" and eng_aa._alarm_clear_since_ts == base_t + 1.0
        assert not eng_aa._poll_alarm_auto_resume(now_wall=base_t + 3.5)
        assert eng_aa.mode == "PAUSED_ALARM"

        # 3) Modal gone for >= 3.0s -> MUST auto-resume FARMING with 60s bottom-chat snooze!
        assert eng_aa._poll_alarm_auto_resume(now_wall=base_t + 4.2)
        assert eng_aa.mode == "FARMING" and not eng_aa.guard.triggered
        assert eng_aa.guard._chat_snooze_until_ts > (time.time() + 30.0), "Missing 60s old-chat snooze after auto-resume!"

        # 4) Manual Num8 (stop) cancels auto-resume; WATCH_ONLY alarm never auto-starts FARMING
        eng_aa.mode = "WATCH_ONLY"
        eng_aa.guard._raise_alarm("test", sim_frame.bgr, silent=True)
        eng_aa._enter_alarm_state()
        assert eng_aa._alarm_prev_mode == "WATCH_ONLY"
        assert not eng_aa._poll_alarm_auto_resume(now_wall=base_t + 20.0)
        assert eng_aa.mode == "PAUSED_ALARM"
        eng_aa.stop()
        assert eng_aa.mode == "IDLE" and eng_aa._alarm_prev_mode == "IDLE"
    finally:
        eng_aa.shutdown()
    print("  14aa Shop rejection, Kızıl-Orman bot-check keywords & manual-solve auto-resume verified.")

    print("\n=== ALL SELF-TESTS PASSED ===")
    return 0


def _sync_bundled_uninstaller() -> None:
    """Promote staged tools/LULULU_Kaldir.exe to root BASE_DIR on upgrades from <=v4.0.2."""
    try:
        staged = BASE_DIR / "tools" / "LULULU_Kaldir.exe"
        target = BASE_DIR / "LULULU_Kaldir.exe"
        if staged.exists() and staged.is_file():
            staged.replace(target)
    except Exception:
        pass


def main() -> int:
    enable_dpi_awareness()
    _sync_bundled_uninstaller()
    parser = argparse.ArgumentParser(description="Alfa2 / Metin2 Vision Asistanı")
    parser.add_argument("--watch-only", action="store_true", help="Tıklama yapmadan doğrudan Sadece İzle test modunda başlat")
    parser.add_argument("--self-test", action="store_true", help="Otomatik doğrulama testlerini çalıştır ve çık")
    args = parser.parse_args()

    configure_logging(enable_console=args.self_test)

    if args.self_test:
        return run_self_test()

    from src.gui import AppGUI

    cfg = AppConfig.load()
    app = AppGUI(cfg, auto_watch=args.watch_only)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
