# MOVA – Application Guide (learn how it works)

MOVA is a Windows accessibility app. It reads your **camera**, recognises **face or hand gestures**
with **MediaPipe**, and turns them into **mouse and keyboard actions** for *any* Windows application,
using **pyautogui** to send real OS input. The UI is built with **customtkinter**.

All paths are relative to `C:\HCI-Project\MOVA-the-hci-assisstant\Windows\`.
Line numbers are approximate and may drift as the code changes; search for the function name.

---

## 1. Two code bases in one folder

| Code base | Entry point | Purpose |
|---|---|---|
| **MOVA (current app)** | `run_mova.py` → package `mova/` | The app you are working on. Everything below describes this one. |
| **GameFace (legacy)** | `run_app.py` → package `src/` | Original Google GameFace face-mouse. MOVA does not import it. Kept for reference. |

`PROJECT_DOCUMENTATION.md` and `PROJECT_FEATURE_AUDIT.md` are older notes.

---

## 2. Folder map

```
run_mova.py              Entry point (elevate → build Config/Engine/Dashboard → intro → mainloop)
build_mova.spec          PyInstaller build (uac_admin=True so the exe asks for admin)
configs/mova.json        Saved settings (created/updated by Config.save)
assets/task/             MediaPipe model (face_landmarker_with_blendshapes.task)
assets/audio|fonts|images|gesture_coach|themes   Media for intro, coach and UI
mova/
  config.py              Settings, defaults, validation, saving
  detectors.py           FaceDetector / HandDetector → Detection (scores + cursor point)
  control.py             GestureGate (when to fire) + Actions (what to do on Windows)
  engine.py              Camera thread tying everything together + calibration/recording API
  calibration.py         Ability Map calibration session & auto-binding
  custom_gestures.py     Teach-your-own gestures (record, template match)
  adaptive.py            "MOVA Notices": fatigue detection, suggestions to ease thresholds
  gesture_coach.py       Gesture Coach library + live practice page
  accessibility_overlays.py  Cursor spotlight / dwell ring overlay, break reminder
  ui.py                  Dashboard window, pages, Monitor, Toast, Ability Map UI
  beyond_cursor.py       "Beyond the Cursor" animated intro (4 scenes)
tests/                   pytest tests (python -m pytest tests -q)
src/                     Legacy GameFace code (not used by MOVA)
```

---

## 3. Application flow (start to click)

### 3.1 Startup – `run_mova.py`
1. `relaunch_elevated()` (`mova/control.py`) – if not admin, re-launch itself with the UAC "runas" prompt and
   exit. Reason: the Windows on-screen keyboard (`osk.exe`) runs at **High integrity**; Windows (UIPI)
   silently drops simulated mouse clicks from a lower-integrity process. Set the environment variable
   `MOVA_NO_ELEVATE=1` to skip this.
2. `Config()` loads `configs/mova.json` (`mova/config.py`).
3. `Engine(config)` is created (not started yet).
4. `Dashboard(engine, config)` is created and hidden (`app.withdraw()`).
5. `BeyondCursorExperience(app, enter_mova)` plays the intro. When it ends (or is skipped, or fails)
   `enter_mova()` runs: `engine.start_worker()` starts the camera thread, the dashboard is shown maximized,
   and the Overview page opens.
6. `app.mainloop()` runs the Tk event loop on the main thread.

### 3.2 Two threads
| Thread | Does | Talks to the other via |
|---|---|---|
| **Tk main thread** (`ui.py`) | Draws UI, sliders, pages, polls status every 120 ms in `Dashboard.refresh` | `Engine.snapshot()` (thread-safe copy under `engine.lock`) |
| **Engine worker thread** (`Engine._loop`, `engine.py` ~384) | Camera read → detect → decide → act | Reads `cfg.data` under `engine.lock`; writes `engine.status` |

### 3.3 One frame inside `Engine._loop`
```
camera.read()  (OpenCV, DirectShow, 640x480)
   │  mirror flip if cfg['mirror']
   ▼
detector.process(rgb)           → Detection(found, point, scores{}, features)      [detectors.py]
   │   FaceDetector: MediaPipe FaceLandmarker blendshapes (52 scores 0..1), EMA-smoothed
   │   HandDetector: MediaPipe Hands → pinch scores, open_palm, closed_fist
   ▼
_extras()                        custom-gesture scores added; calibration/recording capture takes over the frame
   ▼
tracking lost?  → release actions, reset gate, state "Tracking lost"
not enabled?    → state "Standby" (preview only, no actions)
   ▼
gate.update(scores, bindings, threshold, hold_ms, cooldown_ms)  → fired gestures   [control.GestureGate]
   ▼
for each fired:  'pause' → toggle_pause ;  else Actions.execute(action)             [control.Actions]
   ▼
Actions.update_hold_action()     scroll_up / scroll_down / drag while gesture is held
Actions.move(point, sensitivity) head/hand position → relative mouse move
Actions.dwell(...)               optional click after the cursor rests (dwell click)
```
The frame is also downscaled to 320×240 and stored for the Overview/Monitor preview.

### 3.4 How it works on any Windows application
MOVA never talks to Chrome, Word, etc. It acts like a **virtual mouse/keyboard**:
- `pyautogui.moveRel / click / scroll / mouseDown / mouseUp / hotkey` produce OS-level input events
  (`SendInput`/`mouse_event`). Whatever window is under the cursor or has focus receives them exactly as if
  you used a real mouse.
- Because it is global OS input, no per-app integration is needed.
- Limits: it cannot send input to higher-privilege windows unless MOVA is elevated (see UIPI above).

### 3.5 On-screen keyboard flow
1. Gesture bound to `keyboard` → `Actions._open_keyboard()` (`control.py`).
2. Remember the currently focused window in `keyboard_target_hwnd` (e.g. Chrome's search bar).
3. Start `osk.exe` via `ShellExecuteW` (fallback `TabTip.exe`/`subprocess`). If already running, toggle
   hide/show and re-capture the target.
4. `keyboard_open = True`. While open, `Actions._left_click()` does `mouseDown` → 80 ms → `mouseUp` (OSK needs
   a visible press) and then, 250 ms later, `_restore_keyboard_target()` returns focus to the saved window so
   the typed text lands in the website, not in OSK.
5. `CursorOverlay` (accessibility_overlays.py) hides its spotlight while the keyboard is visible
   (`_keyboard_visible()`), and it is click-through (`make_click_through`: `WS_EX_TRANSPARENT |
   WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED`) so it never steals clicks.

---

## 4. Gesture decision logic (`mova/control.py` – `GestureGate`)

For every bound gesture on every frame (`GestureGate.update`):
1. `limit = effective_threshold(name, global_threshold)`:
   - calibrated per-gesture threshold if you ran the Ability Map, else
   - `global threshold × FACE_DEFAULT_RATIO[name]` (relaxed for brow, pucker, smile, lip roll), else the global threshold.
   - Session multipliers (from MOVA Notices fatigue adaptation) may lower it but never below the floor.
2. `score < re-arm level` → timer cleared, gesture **re-armed**.
3. `score >= limit` → start the hold timer; fire when held ≥ `hold_ms` **and** armed **and**
   ≥ `cooldown_ms` since the last fire.
4. Only the strongest fired gesture is returned per frame (prevents double clicks).
5. Hold actions (`scroll_up`, `scroll_down`, `drag`) skip this and run while the score stays ≥ limit
   (`Actions.update_hold_action`).

Tuning parameters (defaults in `config.py DEFAULT`): `threshold .65`, `hold_ms 250`, `cooldown_ms 550`,
`sensitivity 1.2`, `dwell_seconds 1.6`.

### Default bindings (`config.py`)
Face: `jawOpen`→left click, `browInnerUp`→right click, `mouthPucker`→drag, `mouthSmileLeft/Right`→scroll up/down,
`mouthRollLower`→pause, blinks disabled.
Hand: `index_pinch`→left click, `middle_pinch`→right click, `ring_pinch`→double click,
`open_palm`→pause, `closed_fist`→drag, `pinky_pinch` disabled.
Available actions: `disabled, left_click, right_click, double_click, middle_click, scroll_up, scroll_down,
drag, pause, recenter, keyboard, switch_apps`.

---

## 5. Feature → file → function reference

### 5.1 Cursor movement
| What | Where |
|---|---|
| Nose (face) or palm centre (hand) as pointer | `FaceDetector.process`, `HandDetector.process` in `detectors.py` |
| Smoothing (EMA α .42), speed scaling, 120 px cap, `moveRel` | `Actions.move` in `control.py` |
| Re-centre cursor | `Actions.execute('recenter')` |
| Sensitivity setting | `cfg['sensitivity']`, Settings page (`Dashboard.settings`) |

### 5.2 Face gestures
| What | Where |
|---|---|
| MediaPipe FaceLandmarker with blendshapes, VIDEO mode | `FaceDetector.__init__/process` (`detectors.py`) |
| Score smoothing (EMA α .6, reset when face lost) | `FaceDetector.process` |
| Relaxed defaults | `FACE_DEFAULT_RATIO`, `GestureGate.effective_threshold` (`control.py`) |
| Re-arm logic | `GestureGate.update` |

### 5.3 Hand gestures
`HandDetector.process` (`detectors.py`): MediaPipe Hands; pinch = thumb-tip to finger-tip distance
normalised by palm width (so it works at any distance); open palm / fist from finger extension count.

### 5.4 Clicks, scroll, drag, dwell, keyboard, app switch
All in `Actions` (`control.py`): `execute` (dispatch), `_left_click`, `update_hold_action`, `dwell`,
`dwell_state` (read-only data for the dwell ring), `_open_keyboard`, `_restore_keyboard_target`.
`switch_apps` sends Alt+Tab.

### 5.5 Engine control API (used by the UI)
`engine.py` → `Engine`: `enable`, `pause`, `toggle_pause`, `stop`, `mode(name)` (face/hand),
`close`, `snapshot`, `start_worker`, `set_dwell`, `dwell_state`.

### 5.6 Ability Map (personal calibration)
- UI: `AbilityMap` class in `ui.py` (`build`, `start`, `poll`, `render_results`, `apply_controls`).
- Logic: `CalibrationSession` in `calibration.py` – for each gesture: rest phase then gesture phase, measures
  `rest`, `max`, stability; classifies **strong / weak / unavailable**; computes the personal `threshold`
  and `floor`; `propose_bindings` assigns the most reliable gestures to the highest-value actions
  (`PRIORITY`).
- Engine: `start_calibration`, `finish_calibration`, `apply_calibration` (saves into `cfg['calibration']`).
- Thresholds flow back to the gate via `Config.calibrated_thresholds` + `Engine._sync_thresholds_locked`.

### 5.7 Teach custom gestures
- UI: `AbilityMap.render_teach/start_record/poll_record/finish_record/delete_taught` (`ui.py`).
- Logic: `GestureRecorder`, `analyse_takes`, `make_template`, `score_vector`, `CustomGestureMatcher`
  (`custom_gestures.py`). A custom gesture is a template of the full feature vector; its match score is
  merged into `result.scores` as `custom:<name>` in `Engine._extras`, so it can be bound like built-ins.
- Max 5 per mode (`MAX_CUSTOM`).

### 5.8 MOVA Notices (adaptive / fatigue)
`AdaptiveMonitor` in `adaptive.py` watches attempts near the threshold and success peaks; if a gesture is
weak/tiring it offers "easier" thresholds through `Toast` (`ui.py`). `Engine._adapt_update`,
`_adapt_tick`, `respond_to_suggestion`, `_persist_threshold` apply the answer. Toggle: `adaptive_enabled`.

### 5.9 Gesture Coach
`GestureCoach` in `gesture_coach.py`: image library per category (`build_library`, `open_detail`), live
practice with the real detector scores (`start_practice`, `poll_practice`). Images in `assets/gesture_coach/`.

### 5.10 Accessibility overlays
`accessibility_overlays.py`:
- `CursorOverlay` – cursor spotlight and dwell progress ring (`refresh`, `make_click_through`).
- `BreakReminder` – periodic break popup (`take_break`, `remind_later`, `dismiss`);
  scheduled by `Dashboard.check_break_reminder` (`ui.py`).
- Settings keys: `spotlight_*`, `dwell_feedback_enabled`, `dwell_indicator_*`, `break_*`.

### 5.11 Dashboard UI (`ui.py`)
- `Dashboard` (class ~765): navigation `NAV_PAGES` = Overview, Gestures, Ability Map, Settings,
  Gesture Coach, Beyond the Cursor. `show_page` switches pages.
- Pages: `overview`, `gestures` (edit bindings: `binding_changed`, `apply_bindings`), `settings`
  (`save_settings`).
- `Monitor` – small floating status window shown when you close the main window while MOVA is running
  (`on_close` hides to the monitor instead of quitting).
- `refresh` – polls `engine.snapshot()` every 120 ms for status text and camera preview.
- Keyboard accessibility helpers: `make_accessible`, `_press`, `_step` so MOVA's own UI is operable by
  gesture-driven clicks/focus.

### 5.12 Beyond the Cursor intro (`beyond_cursor.py`)
Four scenes (`BeyondCursorExperience.SCENES`): `AccidentScene`, `StoryScene`, `HandScene`, `IntroScene`.
Drawn on a logical 980×640 canvas; `ScaledCanvas` scales it to any window size (letterboxed, relayout on
resize). `launch_intro` / `BeyondCursorExperience` handle Skip, Next, Enter MOVA, Replay and audio
(`assets/audio`). Completion flag: `beyond_cursor_completed`.

### 5.13 Configuration (`config.py`)
`Config` loads/validates (`validate`) and saves (`save`) `configs/mova.json`. Clamps thresholds to
`.05–.95`, cleans calibration/custom entries, and provides `calibrated_thresholds(mode)`.

---

## 6. Settings reference (`configs/mova.json` keys)

`active_mode`, `camera_id`, `mirror`, `sensitivity`, `threshold`, `hold_ms`, `cooldown_ms`,
`dwell_enabled`, `dwell_seconds`, `face.bindings`, `hand.bindings`, `calibration`, `custom_gestures`,
`adaptive_enabled`, `spotlight_*`, `dwell_*`, `break_*`, `beyond_cursor_completed`.

---

## 7. Learning path (suggested reading order)

1. `run_mova.py` – the startup sequence.
2. `mova/config.py` – what is stored.
3. `mova/detectors.py` – camera frame → scores.
4. `mova/control.py` – scores → decisions → Windows input.
5. `mova/engine.py` `_loop` – how everything runs together.
6. `mova/ui.py` `Dashboard` – how users change settings.
7. `mova/calibration.py`, `custom_gestures.py`, `adaptive.py` – personalisation.
8. `mova/beyond_cursor.py` – the animated intro (self-contained).

Run tests: `python -m pytest tests -q` (from this folder). Run the app: `python run_mova.py`.

---

## 8. Troubleshooting cheat sheet

| Symptom | Likely cause | Where to look |
|---|---|---|
| Cursor hovers on-screen keyboard but keys don't type | MOVA not elevated (UIPI) | `relaunch_elevated`, `Actions._left_click` |
| Gesture fires inconsistently | Threshold/hold/cooldown, no calibration | `GestureGate.update`, run Ability Map |
| "Camera unavailable" | Camera in use / permission | `Engine._loop` camera block |
| Gesture never re-fires | Score never drops below re-arm level | `GestureGate.update` |
| Intro not filling window | Canvas scaling | `ScaledCanvas`, `BeyondCursorExperience._relayout` |
