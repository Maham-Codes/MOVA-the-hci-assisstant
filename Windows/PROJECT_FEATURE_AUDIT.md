# MOVA Project Feature and Implementation Audit

## 1. Purpose of this document

This document describes the MOVA project in detail, maps implemented features to their source files, and identifies areas that are incomplete, inconsistent, or not yet fully reliable. It is based on the source code in `Windows/`, the existing unit tests, and the shipped configuration files.

This is an implementation audit, not a claim that every feature is suitable for real-world accessibility use. Hardware, operating-system permissions, lighting, and individual motor abilities can affect reliability.

## 2. Project summary

MOVA is a Windows desktop application that lets a user control a computer with face or hand movement. The project contains two related but separate applications:

1. **Legacy GameFace application**
   - Entry point: `run_app.py`
   - Main UI: `src/gui/main_gui.py` and `src/gui/`
   - Configuration: `configs/default.json` and `configs/<profile>/`
   - Uses MediaPipe face tracking and blendshapes.
   - Supports cursor control, keyboard/mouse bindings, profiles, and camera selection.

2. **MOVA overlay application**
   - Entry point: `run_mova.py`
   - Core modules: `mova/`
   - Configuration: `configs/mova.json`
   - Uses face or hand tracking.
   - Includes a floating monitor, gesture bindings, dwell clicking, calibration, custom gestures, and adaptive notices.

The two applications have separate runtime state and configuration systems. Starting `run_mova.py` does not replace or change `run_app.py`, and legacy profile files are not imported into the MOVA overlay configuration.

## 3. Technology overview

| Technology | Use |
|---|---|
| Python | Application runtime and configuration logic |
| Tkinter / CustomTkinter | Desktop windows, panels, dropdowns, sliders, and monitor |
| OpenCV | Webcam capture and frame conversion |
| MediaPipe Tasks FaceLandmarker | Face landmarks and blendshape scores |
| MediaPipe Hands | 21-point hand landmarks and hand gesture heuristics |
| PyAutoGUI | MOVA pointer movement and Windows actions |
| PyDirectInput / win32api | Legacy mouse and keyboard automation |
| NumPy | Feature vectors, smoothing buffers, and numerical calculations |
| Pillow | Conversion of camera frames for Tkinter |
| psutil | Legacy process cleanup |
| PyInstaller | Legacy executable packaging |

The documented Python runtime is Python 3.9. `requirements.txt` is the dependency source used for installation.

## 4. High-level architecture

### 4.1 MOVA overlay

```text
run_mova.py
    |
    +-- Config
    |       loads configs/mova.json
    |       validates bindings and added feature settings
    |
    +-- Engine
    |       owns the camera thread
    |       switches face and hand detectors
    |       manages active, paused, calibration, and recording states
    |       combines built-in gestures and taught custom gestures
    |
    +-- Dashboard
            Overview
            Gesture assignments
            Ability Map
            Settings
            Floating Monitor
            MOVA Notices toast
```

### 4.2 Runtime camera loop

1. `Engine._loop()` opens the selected camera with DirectShow.
2. A frame is read, optionally mirrored, and converted to RGB.
3. The active face or hand detector processes the frame.
4. Pointer, gesture scores, and optional custom feature vectors are produced.
5. Calibration or recording capture owns the frame if active.
6. Otherwise, tracking and gesture status are updated.
7. The gesture gate applies thresholds, hold time, cooldown, and de-duplication.
8. PyAutoGUI moves or acts if MOVA is enabled and not paused.

### 4.3 Legacy application

```text
run_app.py
    |
    +-- TaskKiller / singleton services
    |       ConfigManager
    |       CameraManager
    |       MouseController
    |       Keybinder
    |       FaceMesh
    |
    +-- MainGui
    +-- Pipeline
            CameraManager -> FaceMesh -> MouseController -> Keybinder
```

The legacy pipeline runs from the Tkinter animation loop at approximately every one millisecond. It captures a frame, submits an asynchronous face-landmark detection, controls the cursor, executes key or mouse bindings, and updates the camera overlay.

## 5. Feature inventory

### 5.1 MOVA entry point and application lifecycle

**Where:** `run_mova.py`, `mova/engine.py`, `mova/ui.py`

| Feature | Status | Description |
|---|---|---|
| Launch MOVA | Implemented | `run_mova.py` creates the configuration, engine, worker thread, and dashboard |
| Independent MOVA entry point | Implemented | MOVA does not modify `run_app.py` |
| Start external control | Implemented | The Overview page calls `Engine.enable()` |
| Stop external control | Implemented | The Overview Stop button calls `Engine.stop()` |
| Pause and resume | Implemented | Monitor, Escape, and a bound gesture can pause or resume |
| Release mouse drag | Implemented | Pause, stop, capture, and close paths call `Actions.release()` |
| Floating monitor | Implemented | A compact always-on-top status window remains available |
| Restore dashboard | Implemented | The monitor Dashboard button or close behavior restores the window |
| Exit safely | Implemented | Shutdown stops worker actions, closes the detector and camera, and destroys the window |

### 5.2 Camera tracking

**Where:** `mova/engine.py`, `mova/detectors.py`

| Feature | Status | Description |
|---|---|---|
| Open selected webcam | Implemented | Uses OpenCV DirectShow and configurable camera ID |
| Mirrored preview | Implemented | The RGB frame can be horizontally flipped |
| Live preview | Implemented | Overview refreshes a 320x240 preview |
| Camera failure state | Implemented | Engine reports "Cannot open camera" or "Camera unavailable" |
| Tracking loss state | Implemented | Engine reports "Tracking lost" or "No tracking" |
| Face mode | Implemented | MediaPipe Tasks face landmarker supplies nose point and blendshapes |
| Hand mode | Implemented | MediaPipe Hands supplies palm position and finger gesture scores |
| Detector switching | Implemented | Changing mode closes the previous detector and creates a new one |

**Face detector details**
- Uses `assets/task/face_landmarker_with_blendshapes.task`.
- Landmark 1 is the nose reference.
- Blendshape names and scores are converted to a fixed-order custom-gesture feature vector.
- No face is represented by `Detection(found=False)`.

**Hand detector details**
- Uses 21 hand landmarks.
- Palm position is the average of wrist-adjacent palm landmarks.
- Index, middle, ring, and pinky pinch values are normalized with palm width.
- Open-palm and closed-fist values are inferred from fingertip/PIP vertical positions.

### 5.3 Pointer movement

**Where:** `mova/control.py`, `mova/engine.py`

| Feature | Status | Description |
|---|---|---|
| Relative pointer movement | Implemented | Nose/palm movement is converted to relative PyAutoGUI movement |
| Sensitivity | Implemented | A 0.1 to 4.0 setting changes movement scaling |
| Motion clamping | Implemented | Each axis is limited to +/-65 pixels per frame |
| Initial-position reset | Implemented | The first tracked point initializes movement state without a jump |
| Recenter action | Implemented | Repositions the pointer to screen center |
| Dwell click | Implemented | Clicking occurs after the physical pointer stays within 17 pixels |

`Actions.move()` derives direction from the change between the previous and current normalized tracking points. It is relative movement rather than direct screen-coordinate mapping.

### 5.4 Gesture activation

**Where:** `mova/control.py`

| Feature | Status | Description |
|---|---|---|
| Score threshold | Implemented | Gesture must reach a configured activation threshold |
| Hold time | Implemented | Gesture must remain above threshold for a configurable duration |
| Cooldown | Implemented | Repeated activation is blocked for a configurable cooldown |
| Automatic rearm | Implemented | Gesture re-arms below 65 percent of its effective threshold |
| Single strongest action | Implemented | Overlapping gestures are sorted by score and only the strongest fires |
| Per-gesture thresholds | Implemented | Calibration and accepted adaptive choices can replace the global threshold |

Default hold is 250 ms and default cooldown is 550 ms. Disabled bindings are not executed.

### 5.5 Supported Windows actions

**Where:** `mova/control.py`, `mova/config.py`

| Action | Status | Implementation |
|---|---|---|
| Disabled | Implemented | No action |
| Left click | Implemented | PyAutoGUI left click |
| Right click | Implemented | PyAutoGUI right click |
| Double click | Implemented | PyAutoGUI double click |
| Middle click | Implemented | PyAutoGUI middle click |
| Scroll up | Implemented | Positive scroll value |
| Scroll down | Implemented | Negative scroll value |
| Drag toggle | Implemented | Holds or releases the left mouse button |
| Pause / resume | Implemented | Updates engine pause state |
| Recenter | Implemented | Moves pointer to screen center |
| On-screen keyboard | Implemented | Starts `osk.exe` |
| Switch apps | Implemented | Sends Alt+Tab |

PyAutoGUI is configured with fail-safe enabled and a 20 ms pause.

### 5.6 Gesture binding UI

**Where:** `mova/ui.py`, `mova/config.py`

| Feature | Status | Description |
|---|---|---|
| Independent face bindings | Implemented | Face gesture map is separate from hand map |
| Independent hand bindings | Implemented | Hand gesture map is separate from face map |
| Apply-only behavior | Implemented | Dropdown changes are local until Apply is pressed |
| Pause safety rule | Implemented | UI rejects an assignment set with no Pause action |
| Pause fallback validation | Implemented | Config validation restores a pause gesture if no pause exists |
| Taught gesture rows | Implemented | Unbound custom gestures appear on the Gesture page |

Config validation replaces unknown action names with `disabled`.

### 5.7 Settings

**Where:** `mova/ui.py`, `mova/config.py`

| Setting | Range in UI or config | Status |
|---|---|---|
| Cursor sensitivity | 0.1 to 4.0 | Implemented |
| Global gesture threshold | 0.15 to 0.95 | Implemented |
| Dwell enabled | On/off | Implemented |
| Dwell duration | 0.6 to 5 seconds | Implemented |
| Camera device | 0 through 4 | Implemented |
| MOVA Notices | On/off | Implemented |
| Mirror mode | Config only | Implemented but not a dashboard control |

Changing camera or settings requires stopping, saving, and reopening/restarting MOVA according to the UI messages.

### 5.8 Ability Map calibration

**Where:** `mova/calibration.py`, `mova/engine.py`, `mova/ui.py`

| Feature | Status | Description |
|---|---|---|
| Guided rest capture | Implemented | Records a rest phase |
| One capture per face or hand gesture | Implemented | Uses gesture lists appropriate to the active mode |
| Skip step | Implemented | Marks a step unavailable and continues |
| Cancel capture | Implemented | Clears the calibration session |
| Results body map | Implemented | Displays strong, weak, and unavailable gestures |
| Crosstalk warning | Implemented | Reports other gestures that moved during a capture |
| Per-gesture threshold | Implemented | Saves threshold and safe floor |
| Binding proposal | Implemented | Recommends actions without changing current bindings automatically |
| Apply controls | Implemented | Saves proposed bindings and optional dwell setting |
| Keep controls | Implemented | Saves calibration values without replacing bindings |

Calibration classifies a movement with rest, max, range, stability, crosstalk, threshold, and floor values. One reliable gesture leads to left-click plus dwell. One reliable pause gesture remains assigned to pause. No usable gesture still recommends dwell.

### 5.9 Custom taught gestures

**Where:** `mova/custom_gestures.py`, `mova/engine.py`, `mova/ui.py`

| Feature | Status | Description |
|---|---|---|
| Custom gesture name | Implemented | 1 to 20 characters: letters, numbers, spaces, hyphen, underscore |
| Three-take recording | Implemented | Records rest plus three gesture takes |
| Redo only bad phase | Implemented | Missing tracking or missing frames repeat that phase |
| Vector consistency checks | Implemented | Rejects inconsistent feature-vector lengths and invalid values |
| Quality and overlap checks | Implemented | Rejects subtle, inconsistent, or too-similar movements |
| Live custom score | Implemented | Updates a live bar in the Ability Map |
| Custom gesture binding | Implemented | Shown as `custom:<name>` in the Gesture page |
| Delete custom gesture | Implemented | Removes templates and disables or removes its binding |
| Maximum gesture count | Implemented | Five custom gestures per face or hand mode |

Face custom features are sorted blendshape values with `_neutral` removed. Hand custom features are wrist-relative, 3D, 63-value vectors divided by palm width.

### 5.10 MOVA Notices and adaptive behavior

**Where:** `mova/adaptive.py`, `mova/engine.py`, `mova/ui.py`

| Feature | Status | Description |
|---|---|---|
| Near-miss detection | Implemented | Notices after repeated attempts below threshold |
| Tired-state detection | Implemented | Detects lower activation peaks across a rolling window |
| 20-minute break notice | Implemented | Shows a brief rest reminder after continuous active use |
| Accept or decline threshold easing | Implemented | User accepts or snoozes near-miss suggestions |
| Session-only fatigue easing | Implemented | Temporary threshold multiplier never crosses its stored floor |
| Persisted threshold acceptance | Implemented | Accepted near-miss threshold is saved |
| Dwell suggestion | Implemented | Offers dwell after severe fatigue indicators |
| Disable adaptive behavior | Implemented | Settings toggle turns adaptive notices and easing off |

Adaptive behavior never automatically changes bindings or removes the Pause action.

### 5.11 Beyond the Cursor introductory experience

**Where:** `mova/beyond_cursor.py`, `mova/ui.py`, `run_mova.py`, `mova/config.py`

| Feature | Status | Description |
|---|---|---|
| Three-stage introductory story | Implemented | Shows the question, movement visualization, and project motivation |
| Every-launch behavior | Implemented | Opens before the existing dashboard on every launch |
| Replay from dashboard | Implemented | Available from the sidebar as "Beyond the Cursor" |
| Skip controls | Implemented | Stage-level Skip advances the experience; stage 3 returns to MOVA |
| Camera-independent visualization | Implemented | Uses a simulated Tkinter/OpenCV-free hand-to-cursor animation |
| Failure fallback | Implemented | Launch and replay paths restore the dashboard when the experience fails |
| Legacy completion flag compatibility | Implemented | A saved `beyond_cursor_completed` value is accepted but is not used to suppress the intro |

The experience does not create a camera or MediaPipe detector and does not modify the engine tracking loop.

### 5.12 Gesture Coach

**Where:** `mova/gesture_coach.py`, `mova/ui.py`

| Feature | Status | Description |
|---|---|---|
| Gesture Coach page | Implemented | Added to existing dashboard navigation |
| Hand and Face categories | Implemented | Displays six hand gestures and eight face expressions |
| Local illustration cards | Implemented | Uses the 14 existing PNG assets |
| Gesture detail page | Implemented | Shows the larger illustration, explanation, instructions, and practice controls |
| Practice feedback | Implemented | Reads existing engine tracking and strongest-gesture status |
| Mode safety | Implemented | Practice is refused if the active mode differs; MOVA never switches mode automatically |
| Missing-image fallback | Implemented | Missing assets leave a neutral card instead of crashing |
| Calibration guidance | Implemented | Ability Map shows a gesture image during matching built-in steps and in body-map results when an asset exists |

Practice does not create a camera, detector, or recognition pipeline. It does not enable external cursor control.

### 5.13 Smart Cursor Spotlight

**Where:** `mova/accessibility_overlays.py`, `mova/ui.py`, `mova/config.py`

| Feature | Status | Description |
|---|---|---|
| Follow actual cursor | Implemented | A Windows top-most ring follows `pyautogui.position()` |
| Enable/disable | Implemented | Persisted by `spotlight_enabled` |
| Ring size | Implemented | Configured from 18 to 120 pixels |
| Ring colour | Implemented | Rust, Amber, Teal, or Ivory |
| Click confirmation | Implemented | Uses existing dwell-fired state for a brief ring pulse |
| Click-through overlay | Best-effort | Applies Windows transparent/tool-window flags when supported |

The overlay does not create a camera or detector and does not intercept input.

### 5.14 Visual Dwell Feedback

**Where:** `mova/control.py`, `mova/engine.py`, `mova/accessibility_overlays.py`, `mova/ui.py`

| Feature | Status | Description |
|---|---|---|
| Existing dwell progress ring | Implemented | Reads progress from `Actions.dwell_state()` |
| Dwell animation | Implemented | Animates an arc while the existing dwell timer is active |
| Completion confirmation | Implemented | Briefly enlarges or highlights the ring |
| Dwell cancellation | Implemented | Existing movement-away reset makes the ring disappear |
| Indicator size and colour | Implemented | Configurable and persisted |
| Second dwell mechanism | Not present | `dwell_state()` is read-only; `Actions.dwell()` alone executes clicks |

### 5.15 Comfort and Break Reminders

**Where:** `mova/accessibility_overlays.py`, `mova/ui.py`, `mova/config.py`

| Feature | Status | Description |
|---|---|---|
| Enable/disable reminders | Implemented | Persisted by `break_reminders_enabled` |
| Intervals | Implemented | 15, 20, 30, 45, or 60 minutes |
| Gentle reminder window | Implemented | Take a break, Remind later, and Dismiss controls |
| Snooze | Implemented | Uses a 10-minute reminder deadline |
| Callback cleanup | Implemented | Cancels the single Dashboard `after()` job and overlay on exit |

### 5.16 Legacy GameFace features

**Where:** `src/`, `run_app.py`

| Feature | Status | Description |
|---|---|---|
| Face-landmark tracking | Implemented | Uses MediaPipe live-stream face landmarks |
| Cursor-relative movement | Implemented | `MouseController` converts face movement to offsets |
| Cursor smoothing | Implemented | Rolling smoothing buffer and configurable kernel |
| Horizontal/vertical speed settings | Implemented | Separate speed multipliers in legacy config |
| Mouse acceleration | Implemented | Optional sigmoid acceleration graph |
| Transformation-matrix head direction | Implemented | Optional alternative to selected landmark points |
| Blendshape smoothing | Implemented | Rolling average for blendshape scores |
| Mouse gesture bindings | Implemented | Left, right, middle, reset, cycle, pause actions |
| Keyboard gesture bindings | Implemented | Blendshape-triggered key-down/key-up behavior |
| Profiles | Implemented | Add, remove, rename, load, and switch profile directories |
| Camera selection | Implemented | Enumerates DirectShow cameras and stores camera ID |
| Unsaved edits handling | Implemented | Separates working and saved config state in UI |
| Camera debug preview | Implemented | Displays placeholder, active, disabled, and no-face overlays |
| Profile settings UI | Implemented | Legacy cursor, mouse, keyboard, and camera pages |
| Process shutdown | Implemented | `TaskKiller` closes services and child processes |

## 6. Configuration and data storage

### 6.1 MOVA configuration

The primary MOVA file is `configs/mova.json`.

Important fields include:
- `active_mode`
- `camera_id`
- `mirror`
- `sensitivity`
- `threshold`
- `hold_ms`
- `cooldown_ms`
- `dwell_enabled`
- `dwell_seconds`
- `face.bindings`
- `hand.bindings`
- `calibration.face` and `calibration.hand`
- `custom_gestures.face` and `custom_gestures.hand`
- `calibrated_at`
- `adaptive_enabled`
- `beyond_cursor_completed`
- `spotlight_enabled`
- `spotlight_size`
- `spotlight_color`
- `dwell_feedback_enabled`
- `dwell_indicator_size`
- `dwell_indicator_color`
- `break_reminders_enabled`
- `break_interval_minutes`

The config loader merges nested binding dictionaries with defaults and validates action names. MOVA writes JSON to a temporary file and replaces the target file atomically.

### 6.2 Legacy configuration

The legacy selected profile is stored in `configs/default.json`:

```json
{"default": "default"}
```

Each profile directory contains:
- `cursor.json`
- `mouse_bindings.json`
- `keyboard_bindings.json`

The legacy config manager keeps temporary UI values separate from committed profile values and writes JSON when Apply actions occur.

## 7. Test coverage

The repository contains two MOVA test modules:
- `tests/test_mova.py`
- `tests/test_adaptive_features.py`

The test suite was run with:

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

Result: **79 tests passed** after the Gesture Coach category and calibration-guidance fixes.

The tests cover, among other things:
- Independent face and hand binding storage
- Gesture hold and cooldown behavior
- Preservation of Pause
- Config migration and malformed adaptive data
- Calibration threshold math
- Binding proposals
- Custom gesture quality checks
- Adaptive easing floors
- Detector feature vectors
- Real engine-loop error handling

No legacy `src/` test module was found. Legacy behavior is therefore less directly covered by automated tests.

## 8. Incomplete or not fully reliable features

This section distinguishes visibly implemented behavior from areas that have logical limitations or weak test coverage.

### 8.1 MOVA packaging is incomplete

**Location:** `build.spec`

`build.spec` packages `run_app.py` and creates a legacy executable named `run_app`. It does not provide a MOVA overlay entry point for `run_mova.py`.

**Status:** Implemented as source code, but no packaged MOVA executable configuration is present.

### 8.2 Legacy and MOVA executables are not unified

**Location:** `run_app.py`, `run_mova.py`

The repository supports two runtimes, but they require separate launch commands. They use separate configs and do not share profile, calibration, or gesture settings.

**Impact:** The user-facing documentation can appear to describe features that belong to only one runtime.

**Status:** Architecturally separate and mostly complete, but no unified launcher or shared state exists.

### 8.3 Legacy behavior has no direct automated test coverage

**Location:** `src/`

The found tests import MOVA modules. They do not execute the legacy `MainGui`, `CameraManager`, `FaceMesh`, `MouseController`, or `Keybinder` end to end.

**Status:** Implemented but unverified beyond source inspection and likely depends on real Windows camera/input services.

### 8.4 Camera settings depend on full restart

**Location:** `mova/ui.py`, `mova/engine.py`

The settings page says camera changes require reopening MOVA. The engine starts the camera in `_loop()` only and the save operation stops control but does not reopen the camera or restart the worker.

**Status:** Camera selection is persisted correctly, but live switching is not implemented.

### 8.5 Mirror setting is persisted but lacks a normal dashboard control

**Location:** `mova/config.py`, `mova/engine.py`

The engine reads `mirror`, and the default is `true`, but the dashboard settings page does not expose a Mirror toggle.

**Status:** Functionally present in config and runtime, but not fully configurable through the normal UI.

### 8.6 Calibration quality depends on real tracking and timing

**Location:** `mova/calibration.py`

Calibration requires each test to complete in 3.5-second recording periods and 1-second lead-ins. It stops after a 300-second overall capture timeout.

Potential logical limitation:
- A valid-looking result can still depend on environment, lighting, facial asymmetry, or a person's motor ability.
- The rest and movement scores are user-session measurements, not clinical or universal ranges.
- The status labels do not prove that an action is comfortable or safe in a new environment.

**Status:** Implemented, but human reliability and clinical suitability are not validated.

### 8.7 Calibration crosstalk is a warning, not a conflict resolver

**Location:** `mova/calibration.py`

Crosstalk marks other gestures that moved during a gesture step, but binding proposals can still assign both gestures to different actions.

**Status:** The warning is displayed; the system does not prevent or replace every ambiguous binding.

### 8.8 Custom gesture matching is sensitive to vector completeness

**Location:** `mova/custom_gestures.py`, `mova/detectors.py`

Face custom matching requires the stored vector and live vector to have the same number of elements. Hand matching requires 63 values and uses distance-normalized coordinates.

Potential logical limitations:
- Face custom gestures use blendshape values and may be sensitive to pose, lighting, or makeup.
- Hand matching does not establish hand handedness and uses only the first detected hand.
- Palm position, rotation, and image position are not represented equally to an exact stored template.

**Status:** Implemented and tested, but robustness is heuristic rather than guaranteed.

### 8.9 Custom gesture validation silently drops malformed saved entries

**Location:** `mova/config.py`

Malformed calibration entries and custom gesture entries are removed during load and validation. The UI usually updates afterward, but the config loader does not surface a warning explaining what was dropped.

**Status:** Safe and no-crash oriented, but not fully transparent.

### 8.10 Top-level MOVA numeric configuration is not strongly validated

**Location:** `mova/config.py`

Threshold, sensitivity, dwell time, and camera ID are loaded and converted. Malformed values such as strings or booleans can produce silent coercion or exceptions rather than a consistent validation result.

Examples:
- `threshold="bad"` is likely to raise during `float(...)`.
- Numeric booleans can be coerced in `validate()`.
- Invalid camera IDs are not resolved until the camera loop reports failure.

**Status:** Range clamps exist, but the validation is not schema-complete for every top-level field.

### 8.11 Adaptive behavior is heuristic

**Location:** `mova/adaptive.py`

Fatigue is inferred from rolling activation peaks rather than measured directly. Near-miss detection is based on attempt duration and peak score.

Potential logical limitations:
- Peak scores can vary due to angle or lighting.
- A low peak may mean discomfort, poor lighting, or an insufficiently distinct movement.
- The 20-minute break clock is interrupted and restarted for tracking gaps or stop/pause conditions.
- A suggestion may change a threshold without the user seeing the exact calculation.

**Status:** Implemented and user-consented, but predictive reliability is not guaranteed.

### 8.12 Adaptive accepted thresholds can conflict with calibration floors

**Location:** `mova/engine.py`

`GestureGate.effective_threshold()` limits session multipliers to the stored floor. Persisted adaptive threshold updates are validated when saving config and can be applied to custom or calibrated entries.

The code prevents session multipliers from crossing floors, but the persisted near-miss threshold update should still be reviewed after recalibration or changing the user profile.

**Status:** Mostly protected, but there is no dedicated conflict-resolution UI.

### 8.13 The legacy mouse controller has no face-present guard in its own thread

**Location:** `src/controllers/mouse_controller.py`, `src/pipeline.py`

`Pipeline` skips `MouseController().act()` when no face is present. The controller thread can remain active until a new track location is received and uses the previous buffer.

The UI is intended to stop or overlay when no face is found, but the controller thread does not independently validate that a face remains present.

**Status:** Face absence is mostly handled upstream, but the safety boundary is distributed across multiple threads.

### 8.14 Legacy monitor and key state can become stale after binding edits

**Location:** `src/controllers/keybinder.py`, `src/config_manager.py`

The keybinder detects changes between the current binding dictionaries and `last_know_keybinds` and reinitializes states. Mouse/keyboard states are generated from the combined bindings.

Potential limitation:
- Changes to a running profile depend on that rebinding comparison detecting the complete dictionary change.
- Holding state is global in `self.holding` rather than one state per gesture in every action path.

**Status:** Rebinding exists, but there is no dedicated legacy integration test.

### 8.15 Camera enumeration is heuristic

**Location:** `src/camera_manager.py`, `src/utils/list_cameras.py`

Legacy camera discovery tries camera indexes 0 through 4 and opens only one. MOVA opens a numeric DirectShow device but does not present a friendly camera name.

**Status:** Implemented as a fallback search, but index numbering can differ between devices and APIs.

### 8.16 Legacy packaging omits MOVA explicitly

**Location:** `build.spec`, `requirements.txt`

The current PyInstaller spec includes MediaPipe and CustomTkinter assets, but it is explicitly attached to `run_app.py`. It does not include MOVA hand tracking packaging instructions or a separate `run_mova.py` bundle.

**Status:** Not fully packaged or documented as a distributable MOVA executable.

### 8.17 Documentation is mixed across entry points

**Location:** `README.md`, `README_MOVA.md`, `PROJECT_DOCUMENTATION.md`

Existing documentation describes both applications and includes setup/build guidance, but feature descriptions can be associated with the wrong entry point if read without checking the launch command.

**Status:** Documentation exists, but a unified product-level feature matrix was missing until this audit.

## 9. Confirmed complete areas

The following areas are most directly represented in source and tests:

- MOVA config persistence and independent face/hand bindings
- Gesture gate hold/cooldown/rearm behavior
- Ability Map calibration math and binding proposals
- Custom gesture recording and quality validation
- Adaptive thresholds and fatigue session multipliers
- Custom gesture live scoring and deletion
- MOVA engine camera-loop, tracking, pause, and error hooks
- Face and hand detector feature extraction
- Legacy configuration/profile data structures

## 10. Recommended next implementation priorities

1. Add a `build_mova.spec` or modify `build.spec` to package `run_mova.py`.
2. Add a launcher that explicitly chooses or combines the Legacy and MOVA runtimes.
3. Add live camera switching and display actual camera names.
4. Expose the Mirror setting on the dashboard.
5. Strengthen config validation with a typed schema and visible load warnings.
6. Add legacy end-to-end tests using fake camera and input controllers.
7. Add Windows permission diagnostics for camera and automation.
8. Add an explicit "camera and input unavailable" recovery page.
9. Add integration tests for mode switching and dashboard close while calibration is active.
10. Clarify in the README which features belong to `run_app.py` versus `run_mova.py`.
