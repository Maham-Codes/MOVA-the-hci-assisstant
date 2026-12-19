# MOVA Project Documentation

## 1. Project overview

MOVA is a Windows desktop application that uses a webcam to let a person control a computer through facial or hand gestures. It contains two related generations of the same overall project:

1. **Legacy GameFace application**: launched by `run_app.py`, with a larger settings interface, profiles, mouse/keyboard bindings, and background camera/MediaPipe threads.
2. **MOVA overlay application**: launched by `run_mova.py`, with a focused dashboard, either face tracking or hand tracking, global mouse movement, gesture actions, dwell selection, and a compact live monitor.

The MOVA overlay is intended to be used independently and does not change `run_app.py` or the legacy source files. Both applications use the same Windows assets and generally share the face-landmarker model, but they maintain separate configuration systems.

## 2. Technology stack

- **Python 3.9** is the documented runtime.
- **Tkinter / CustomTkinter** provide the desktop UI.
- **Pillow** converts image arrays for Tkinter widgets.
- **OpenCV** captures, rotates, mirrors, resizes, and processes camera frames.
- **MediaPipe** performs face and hand detection.
- **PyAutoGUI** performs MOVA mouse actions and exposes the Windows emergency fail-safe.
- **PyDirectInput / win32api** perform mouse and keyboard actions in the legacy application.
- **psutil** helps terminate the legacy application process and child processes.
- **NumPy** stores smoothing buffers and performs numerical operations.
- **PyInstaller** packages the legacy application into a Windows executable.

## 3. Application entry points

### `run_app.py`

This is the original GameFace/MOVO entry point.

- Configures Python logging to write `log.txt` and print logs to the console.
- Creates a `customtkinter.CTk` root window.
- Defines `MainApp`, which combines `MainGui` and `Pipeline`.
- Calls `TaskKiller().start()` to initialize fonts and all singleton services.
- Runs a Tkinter animation loop through `tk_root.after(1, ...)`.
- On every loop tick, `pipeline_tick()` captures a frame, processes it, controls the mouse and keyboard, and updates overlays.
- Handles uncaught animation-loop exceptions through logging.
- The close-window handler disables the loop and uses `TaskKiller().exit()` for cleanup.

### `run_mova.py`

This is the separate MOVA overlay entry point.

- Creates `mova.config.Config`.
- Creates `mova.engine.Engine`.
- Creates the `mova.ui.Dashboard`.
- Starts the engine camera/thread worker.
- Starts the Tkinter main loop.

## 4. MOVA runtime architecture

The MOVA overlay uses a clear split of responsibilities:

```text
run_mova.py
    |
    +-- Config             loads and validates configs/mova.json
    |
    +-- Engine             owns the camera thread and active detector
    |       |
    |       +-- FaceDetector or HandDetector
    |       +-- GestureGate
    |       +-- Actions
    |
    +-- Dashboard           creates the Tk/CustomTkinter UI
            |
            +-- Overview page
            +-- Gestures page
            +-- Settings page
            +-- Floating Monitor
```

### Face mode flow

1. The engine opens the selected camera.
2. OpenCV captures a BGR frame.
3. Optional mirroring is applied.
4. The frame is converted to RGB.
5. `FaceDetector` runs the MediaPipe FaceLandmarker model.
6. Landmark 1 (the nose reference) supplies pointer coordinates.
7. Blendshape scores supply gesture confidence values.
8. `GestureGate` applies hold and cooldown rules.
9. `Actions.move()` moves the Windows pointer.
10. Bound actions are executed through PyAutoGUI.

### Hand mode flow

1. `HandDetector` uses `mp.solutions.hands`.
2. The first detected hand supplies 21 landmarks.
3. Thumb-to-finger distances are normalized by palm width.
4. Finger-extension heuristics create index, middle, ring, and pinky pinch scores.
5. Open-palm and closed-fist scores are derived from fingertip-to-PIP positions.
6. An average of five palm landmarks supplies pointer coordinates.
7. The same `GestureGate`, movement, and action logic handles the resulting values.

### State model

The engine has four important external states:

- **Standby**: the service is tracking but external control is not enabled.
- **Starting**: activation has been requested.
- **Active**: external control is enabled and pointer/gesture actions run.
- **Paused**: tracking continues, but pointer movement and actions are suppressed.

The status also tracks whether a face or hand is found, the strongest gesture, the latest action, and camera/model errors.

## 5. MOVA module file map

### `mova/config.py`

Defines the MOVA overlay configuration system.

- `FACE` and `HAND` contain default gesture-to-action bindings.
- `ACTIONS` defines all supported UI actions.
- `DEFAULT` defines schema version, active mode, camera, mirroring, sensitivity, threshold, dwell, hold, cooldown, and both binding maps.
- `Config.__init__()` loads `configs/mova.json`, merges nested face/hand bindings with defaults, and validates the result.
- `validate()` restricts modes and numeric ranges and ensures at least one pause gesture remains available.
- `save()` writes JSON to a temporary file and atomically replaces the real file.

### `mova/detectors.py`

Provides normalized detector classes.

- `Detection` is the common result object containing mode, found state, pointer point, gesture scores, and detection time.
- `FaceDetector` loads `face_landmarker_with_blendshapes.task`, uses MediaPipe in image mode, extracts the nose point and blendshape dictionary, and closes cleanly.
- `HandDetector` uses MediaPipe Hands, normalizes pinch values with palm width, estimates open/closed hand states, and uses averaged palm landmarks as the pointer point.
- Both classes expose `process(rgb)` and `close()`.

### `mova/control.py`

Contains gesture debouncing and Windows action execution.

- `GestureGate` ignores low scores, starts a hold timer at threshold crossing, blocks repeated activation with a cooldown, and prevents overlapping simultaneous gestures from firing more than once.
- `Actions` wraps PyAutoGUI.
- It can move relative to the previous tracking point, toggle left-button drag, perform left/right/middle/double clicks and scrolling, recenter the pointer, open the Windows on-screen keyboard, switch applications with Alt+Tab, and run dwell clicking.
- It enables PyAutoGUI's corner fail-safe and supports a short PyAutoGUI pause.
- `release()` safely releases drag and resets dwell/movement state.

### `mova/engine.py`

Owns runtime state and the camera worker.

- `Status` is a thread-safe snapshot for the Tkinter UI.
- `Engine` stores enabled, paused, shutdown, frame, worker, gate, and action state.
- `snapshot()` copies status and frame so the UI can read them safely.
- `enable()`, `pause()`, `toggle_pause()`, `stop()`, `mode()`, and `close()` manage application state.
- `_loop()` opens the webcam once, swaps detector implementations when the selected mode changes, mirrors and converts frames, updates preview/status values, debounces gestures, moves the pointer, and executes dwell/click actions.
- It only creates one active MediaPipe detector at a time.
- Tracking loss, camera failure, and exceptions are converted into status text and cleanup actions.

### `mova/ui.py`

Builds the MOVA dashboard and floating monitor.

- Defines a dark green visual theme.
- `Monitor` is a 310x206 always-on-top window showing state, mode, strongest gesture, strength, last action, Pause/Resume, and Dashboard buttons.
- `Dashboard` creates a 1000x680 sidebar layout with Overview, Gestures, and Settings pages.
- Overview selects face/hand mode, previews the camera, starts MOVA, and stops external control.
- Gestures creates action dropdowns for the active mode and saves them only after Apply.
- Settings provides sensitivity, threshold, dwell, dwell time, and camera selectors.
- Camera changes require restarting the MOVA process.
- Closing the dashboard while MOVA is enabled hides it and reveals the monitor; closing with no control active exits.
- Escape pauses control while the dashboard has focus.

### `mova/calibration.py`

Ability Map. `CalibrationSession` runs a rest step and one timed step per gesture of the active mode (each with a 1 s unrecorded lead-in), collects scores from the engine loop and `analyse()`s them into `rest`, `max`, `range`, `stability`, `crosstalk`, a `strong`/`weak`/`unavailable` status, a personal `threshold` (rest + 0.6 x range) and a safety `floor` (rest + 0.35 x range). `propose_bindings()` assigns the most reliable movements to the most important actions without saving anything.

### `mova/custom_gestures.py`

Teach MOVA your gesture. `GestureRecorder` records a rest sample and three takes on one clock, counts only valid frames (face or hand found, feature vector present, finite and of consistent length; at least 8 per phase, independent of frame rate) and can redo a single phase. `analyse_takes()` reports a phase that lacked frames (so only that try is repeated) and rejects movements that are too subtle, inconsistent or too close to an existing gesture, and `CustomGestureMatcher` scores live feature vectors from 0 (rest) to about 1 (taught movement). Matches join the normal scores as `custom:<name>` and use the existing hold, cooldown and binding logic. `DEBUG_RECORDING` (module constant, off by default) prints frame counts, vector lengths, FPS, step timing and the exact numbers of any failed quality check to the console; `plain()` converts NumPy values before saving.

### `mova/adaptive.py`

MOVA Notices. `AdaptiveMonitor` detects near-misses (3 in 20 s without a success) and fatigue (rolling median of activation peaks against a baseline), and produces suggestions the user must accept. Fatigue easing is a session-only multiplier that never crosses the safety floor and is never saved.

Engine, UI, config and detector hooks for these features are additive: `Detection.features`, per-gesture thresholds in `GestureGate`, the `calibration`, `custom_gestures`, `calibrated_at` and `adaptive_enabled` config keys, the Ability Map page, the notice toast window and the Settings toggle.

### `mova/__init__.py`

Minimal package marker that identifies `mova` as a Python package.

## 6. Legacy GameFace runtime architecture

The legacy application uses singleton services:

```text
run_app.py
    |
    +-- TaskKiller
            |
            +-- ConfigManager
            +-- CameraManager
            +-- MouseController
            +-- Keybinder
            +-- FaceMesh
    |
    +-- MainGui
    +-- Pipeline
```

The pipeline runs every Tkinter animation tick:

1. `CameraManager` returns the latest RGB frame.
2. `FaceMesh.detect_frame()` submits an asynchronous MediaPipe live-stream detection.
3. `FaceMesh` stores the latest landmarks, blendshapes, and track location.
4. `MouseController` converts the track location to cursor movement.
5. `Keybinder` converts blendshapes into configured mouse or keyboard actions.
6. `CameraManager` draws status overlays onto the debug frame.

## 7. Legacy source file map

### `src/pipeline.py`

Defines the per-frame application pipeline:

- Gets a raw camera frame.
- Sends it to MediaPipe.
- Skips overlay rendering if no face is found.
- Reads the head/face tracking location and sends it to `MouseController`.
- Reads smoothed blendshapes and sends them to `Keybinder`.
- Requests a camera overlay update.

### `src/camera_manager.py`

Owns frame capture and the debug preview.

- Implements a singleton `CameraManager`.
- Stores raw and debug frames in shared dictionaries.
- Loads the placeholder and overlay images.
- Starts `ThreadCameras`, which enumerates DirectShow cameras 0-4, opens only one selected camera, and continuously updates the raw frame.
- Trims the frame to a 4:3 ratio and resizes it to 640x480.
- Mirrors frames horizontally.
- `draw_overlay()` adds active, disabled, or face-not-detected overlays.

### `src/config_manager.py`

The legacy JSON configuration and profile manager.

- Uses `configs/default.json` to remember the selected profile.
- Loads one profile directory containing `cursor.json`, `mouse_bindings.json`, and `keyboard_bindings.json`.
- Keeps committed and temporary copies of settings so UI edits can be applied explicitly.
- Creates profiles by copying `configs/default`.
- Supports adding, removing, renaming, loading, and switching profiles.
- Writes sorted and indented binding JSON.
- Tracks unsaved state flags for cursor settings and both binding types.

### `src/shape_list.py`

Defines the legacy MediaPipe blendshape vocabulary and UI choices.

- Lists 52 blendshape names and creates name-to-index mappings.
- Defines available mouse actions.
- Defines gesture names and their thumbnail paths.
- Maps Tkinter key symbols to valid PyDirectInput key names.

### `src/task_killer.py`

Singleton responsible for initialization and process-wide shutdown.

- Installs all Google Sans fonts with the Windows GDI API.
- Starts configuration, camera, mouse, keybinding, and face-tracking services.
- On exit, destroys services and fonts.
- Sends SIGTERM to child processes and its own process.

### `src/singleton_meta.py`

Provides a metaclass implementing singleton behavior. Any class using `metaclass=Singleton` receives at most one instance per class.

### `src/accel_graph.py`

Defines optional sigmoid cursor acceleration.

- `AccelGraph` is an abstract callable class.
- `SigmoidAccel` returns an acceleration multiplier from absolute movement velocity.

### `src/detectors/facemesh.py`

The legacy MediaPipe FaceLandmarker implementation.

- Loads `face_landmarker_with_blendshapes.task`.
- Uses live-stream mode and a callback.
- Stores the latest 100 blendshape values.
- Applies smoothing to a rolling blendshape buffer.
- Supports tracking by:
  - the average of configured face landmark indices, or
  - a facial transformation matrix projected onto a 640x480 screen.
- Supplies asynchronous detection, landmarks, point location, and blendshapes.

### `src/controllers/mouse_controller.py`

Runs cursor movement in a separate thread.

- Stores a 100-frame track-location buffer.
- Smooths pointer motion using a Hamming kernel.
- Applies left/right and up/down directional speed scaling.
- Optionally applies sigmoid acceleration.
- Uses PyAutoGUI relative movement.
- Can be enabled or disabled through a Tkinter `BooleanVar`.
- `act()` supplies the latest tracking point to the movement loop.

### `src/controllers/keybinder.py`

Converts face blendshape values into Windows actions.

- Builds state for mouse and keyboard bindings.
- Supports single-trigger and hold trigger behavior.
- Supports left, right, and middle mouse clicks.
- Supports holding the mouse button after a held gesture.
- Supports keyboard down/up behavior.
- Interprets `pause`, `reset`, and `cycle` pseudo-actions.
- Detects monitor boundaries and can recenter or cycle to other monitors.
- Rebuilds state if bindings change while running.

### `src/controllers/__init__.py`

Re-exports `Keybinder` and `MouseController` for convenient imports.

### `src/detectors/__init__.py`

Re-exports `FaceMesh`.

### `src/utils/smoothing.py`

Creates Hamming-based smoothing kernels and applies weighted smoothing to recent NumPy data.

### `src/utils/list_cameras.py`

Discovers and opens cameras with DirectShow.

- Tests camera IDs from 0 through 4.
- Verifies the backend and whether a frame can be read.
- Provides a callback queue for initial discovery and a one-camera executor for swapping cameras.

### `src/utils/install_font.py`

Uses Windows GDI `AddFontResourceW` and `RemoveFontResourceW` to temporarily install/remove bundled Google Sans fonts.

### `src/utils/__init__.py`

Re-exports font installation, camera discovery, and smoothing helpers.

## 8. Legacy UI file map

### `src/gui/main_gui.py`

Defines the top-level `MainGui` window.

- Configures a fixed 1024x658 application.
- Creates the left menu, bottom-left camera preview, all pages, and profile popups.
- Routes page navigation and profile refresh callbacks.
- Starts/stops `MouseController` through the preview switch.
- Hides or displays pages using Tkinter grid management.

### `src/gui/frames/frame_menu.py`

Creates the left navigation menu and normal/selected image states for Home, Camera, Cursor, Gestures, and Keyboard.

### `src/gui/frames/frame_cam_preview.py`

Creates the persistent camera preview and Face Control switch.

- Reads debug frames from `CameraManager`.
- Converts NumPy frames to Tkinter images.
- Refreshes at `tick_interval_ms`.
- Sends switch changes to `MouseController`.

### `src/gui/frames/frame_profile.py`

Contains an older profile-management UI implementation.

- Builds a modal-style profile popup with a gray overlay.
- Lists profiles, supports add, rename, remove, and switch behavior.
- Follows the main window when it moves.

### `src/gui/frames/frame_profile_switcher.py`

Contains the newer compact profile dropdown used by `MainGui`.

- Lists profiles plus Add Profile and Manage Profiles actions.
- Hides itself, follows the main window, switches profiles, and opens the editor.
- Rebuilds dropdown entries when directories change.

### `src/gui/frames/frame_profile_editor.py`

Provides the full profile editor popup.

- Lists profiles in a scrollable frame.
- Prevents editing/removal of the protected `default` profile.
- Validates names to letters, digits, underscores, and hyphens.
- Supports renaming and removing profiles.
- Falls back to `default` if the active profile is removed.

### `src/gui/frames/safe_disposable_frame.py`

Provides lifecycle helpers for pages and frames.

- `SafeDisposableFrame` has `enter`, `leave`, and `destroy` states.
- `SafeDisposableScrollableFrame` additionally manages scrollbar visibility.
- Prevents inactive loops from continuing and clears image references during destruction.

### `src/gui/pages/page_home.py`

The legacy home/dashboard page.

- Displays an overview, disclaimer, and image navigation cards.
- Links to Camera, Cursor, Gestures, and Keyboard pages.

### `src/gui/pages/page_select_camera.py`

Displays discovered cameras and the live raw frame.

- Creates radio buttons for camera IDs.
- Immediately applies camera changes through `CameraManager` and `ConfigManager`.
- Refreshes the selected camera after profile changes.

### `src/gui/pages/page_cursor.py`

Provides cursor and smoothing settings.

- Controls up/down/left/right directional speed.
- Controls pointer smoothing.
- Controls blendshape smoothing.
- Controls long-gesture hold delay.
- Updates temporary committed configuration values after slider/entry changes.

### `src/gui/pages/page_select_gestures.py`

Provides mouse gesture bindings.

- Maps mouse actions to facial gestures.
- Uses dropdown and threshold controls.
- Shows live blendshape strength with green/yellow feedback.
- Prevents assigning the same gesture to multiple actions.

### `src/gui/pages/page_keyboard.py`

Provides dynamic keyboard bindings.

- Adds/removes gesture-to-key rows.
- Captures the next keyboard key press.
- Converts Tkinter key symbols to PyDirectInput names.
- Applies threshold/hold settings and shows live gesture strength.
- Removes duplicate or invalid key assignments.

### `src/gui/dropdown.py`

Creates floating gesture dropdowns for mouse and keyboard binding pages.

- Tracks mouse press, drag, and release.
- Disables already assigned gestures.
- Calls the owning page's callback with the selected gesture.

### `src/gui/balloon.py`

Creates small hover balloons for contextual help.

- Loads `assets/images/balloon.png`.
- Shows text at the hovered widget's location.
- Hides it when the mouse leaves.

### `src/gui/__init__.py`

Re-exports `MainGui`.

### `src/gui/frames/__init__.py`

Re-exports legacy UI frames.

### `src/gui/pages/__init__.py`

Re-exports all legacy settings pages.

## 9. Configuration files

### `configs/default.json`

Records the default active legacy profile. It currently points to `default`.

### `configs/default/cursor.json`

Defines legacy camera and pointer behavior:

- `fix_width`/`fix_height`: processing size.
- `camera_id`: camera index.
- `tracking_vert_idxs`: face landmark indices used for cursor control.
- `spd_*`: directional scaling.
- `pointer_smooth`: movement smoothing.
- `shape_smooth`: gesture signal smoothing.
- `tick_interval_ms`: UI/capture timing.
- `hold_trigger_ms`: hold-before-trigger delay.
- `auto_play`: start mouse control enabled.
- `mouse_acceleration`: optional sigmoid acceleration.
- `use_transformation_matrix`: switch between landmark tracking and head rotation.

### `configs/default/mouse_bindings.json`

Maps facial gestures to mouse actions. The default profile maps mouth left/right to left/right click and open mouth to middle click.

### `configs/default/keyboard_bindings.json`

Maps facial gestures to keyboard actions. The default profile maps raise-left-eyebrow to holding the `A` key.

### `configs/profile_1/` and `configs/profile_2/`

Example saved profiles. Their cursor settings differ slightly, while mouse and keyboard binding files are empty.

### `configs/mova.json`

Stores the MOVA overlay application state.

- `active_mode`: `face` or `hand`.
- `camera_id`: webcam index.
- `dwell_enabled` and `dwell_seconds`: optional stationary click.
- `sensitivity`: pointer movement multiplier.
- `threshold`: confidence required to consider a gesture.
- `hold_ms`: required hold time.
- `cooldown_ms`: minimum time before repeated activation.
- `mirror`: mirror the webcam preview.
- `face.bindings`: face blendshape action assignments.
- `hand.bindings`: hand gesture action assignments.

The file is created from defaults on first save if it does not already exist. The current repository copy contains the MOVA face and hand defaults.

## 10. Assets

### `assets/task/face_landmarker_with_blendshapes.task`

The bundled MediaPipe face-landmarker model used by both face-tracking implementations.

### `assets/fonts/`

Contains Google Sans Regular, Medium, and Bold TrueType fonts. The legacy `TaskKiller` registers these temporarily with Windows.

### `assets/themes/google_theme.json`

Defines CustomTkinter colors, radii, fonts, sliders, switches, scrollbars, and option menus for the legacy UI.

### `assets/images/`

Contains UI artwork including:

- Main/sidebar navigation and selected states.
- Page entry buttons.
- Camera placeholder and application icon.
- Profile management icons.
- Help balloons and dropdown thumbnails.
- Preview overlays for active, disabled, and face-not-detected states.
- Mouse click/scroll overlays.

### `assets/images/dropdowns/`

Gesture-specific dropdown thumbnails for none, open mouth, mouth left/right, eyebrow left/right, and lower-mouth roll.

### `assets/images/overlays/`

Overlay images for active tracking, disabled control, missing face, left/right mouse clicks, and scroll feedback.

## 11. Tests

### `tests/test_mova.py`

Contains unit tests for the MOVA configuration and gesture gate.

1. **Independent bindings**: verifies face and hand settings persist separately.
2. **Hold and release**: verifies activation only after the hold duration and re-arms after the gesture drops below a low threshold.
3. **Pause cannot be removed**: verifies validation restores a pause gesture when a mode has none.

The tests use temporary directories and do not require a webcam or execute Windows mouse actions.

### `tests/test_adaptive_features.py`

Covers the adaptive features with synthetic score streams and feature vectors: config backward compatibility, per-gesture gate thresholds (including equivalence with the original gate), calibration analysis and automatic assignment, custom gesture recording, quality checks and matching, near-miss and fatigue behaviour, and a run of the real engine loop with a stand-in camera, detector and mouse.

## 12. Build and dependency files

### `requirements.txt`

Pins the known runtime dependencies. It does not include MOVA-specific `Pillow` in the first line, although the MOVA UI imports Pillow and the existing MOVA README instructs installing it separately.

### `build.spec`

PyInstaller specification for building the legacy `run_app.py`.

- Includes MediaPipe modules.
- Includes `assets`, `configs`, and CustomTkinter module data.
- Produces a windowed `run_app.exe` inside `project_Movo`.
- Does not package the MOVA overlay entry point as currently written.

### `.gitignore`

Excludes virtual environments, build outputs, bytecode, logs, caches, coverage reports, and other temporary/generated files.

## 13. Startup and shutdown behavior

### MOVA overlay startup

1. Load `configs/mova.json`.
2. Build the dashboard.
3. Start the worker thread.
4. Open the selected camera.
5. Keep the UI standby until Start using MOVA is selected.

### MOVA overlay shutdown

1. Stop external control.
2. Release held mouse buttons.
3. Reset gesture state.
4. Set the shutdown event.
5. Join the worker thread.
6. Close the detector and release the webcam.

### Legacy startup

1. Configure logging.
2. Create the Tkinter root and `MainApp`.
3. Start `TaskKiller`.
4. Install fonts and initialize all singleton services.
5. Load the default profile.
6. Discover cameras and initialize MediaPipe.

### Legacy shutdown

1. Set the Tk loop inactive.
2. Destroy camera, controller, keybinder, and MediaPipe services.
3. Remove temporary font registrations.
4. Send termination signals to child processes and the main process.

## 14. Safety and limitations

- PyAutoGUI's MOVA mode enables the corner fail-safe.
- Tracking loss releases a held left mouse button.
- Mode changes stop external control and replace the active detector.
- A pause gesture is enforced for each MOVA mode.
- `run_app.py` configures PyAutoGUI failsafe to disabled and has its own legacy pause behavior.
- Camera/model availability depends on Windows permissions and MediaPipe package compatibility.
- Hand pinch scores are geometric heuristics rather than calibrated physiological measurements.
- The project is intended for testing and demonstrative accessibility use, not as a medical device or hardened production accessibility/emergency-stop system.
