# MOVA demo overlay for the existing GameFace Windows project

## Install

Unzip this overlay into the **parent folder containing the existing `Windows` directory**, merging folders. Do not remove the existing `Windows/assets/task/face_landmarker_with_blendshapes.task` model. `run_app.py` and all legacy GameFace source files remain unchanged.

On Windows using Python 3.9 (matching the original packaged virtual environment):

```powershell
cd Windows
.\.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pip install Pillow
python run_mova.py
```

If your virtual environment is broken, create a fresh one with Python 3.9 and install the same dependencies. MediaPipe 0.10.9 is required for the `mp.solutions.hands` implementation used here. Run from inside `Windows`, so the legacy assets folder is present.

## Use

1. Select Face or Hand on Overview. The dashboard is standby by default.
2. Open Gestures to change mappings. Apply saves them in `configs/mova.json`.
3. Adjust threshold, sensitivity and optional dwell in Settings.
4. Start using MOVA to hide the dashboard and reveal the bottom left monitor.
5. From the monitor, Pause / Resume or reopen Dashboard. In the dashboard, Stop external control returns to standby. Closing dashboard while active hides it instead of quitting.
6. Exit MOVA from the sidebar. Escape pauses while the dashboard has focus.

The **Pause** gesture works in either state. In Face Mode it is `mouthRollLower`; in Hand Mode it is `open_palm`. In both cases the hold time and cooldown apply. Only the selected detector runs.

## File map

| File | Role |
| --- | --- |
| `run_mova.py` | New entry point, original `run_app.py` unchanged |
| `mova/config.py` | Versioned JSON settings and separate bindings |
| `mova/detectors.py` | MediaPipe FaceLandmarker and Hands adapters |
| `mova/control.py` | Gesture debounce, dwell, system mouse and keyboard actions |
| `mova/engine.py` | Single webcam ownership, threading and runtime status |
| `mova/ui.py` | Overview, Gestures, Settings and floating monitor |
| `tests/test_mova.py` | Unit tests independent of webcam |
| `mova/calibration.py` | Ability Map: guided capture, per-person analysis, automatic gesture assignment |
| `mova/custom_gestures.py` | Recording, quality checks and matching of user-taught gestures |
| `mova/adaptive.py` | MOVA Notices: near-miss and fatigue monitor |
| `tests/test_adaptive_features.py` | Unit tests for the three adaptive features, also webcam independent |
| `configs/mova.json` | Created at first settings save |

## Adaptive features

MOVA can adapt to the person using it. Without calibration or custom gestures MOVA behaves exactly as before, using the global activation threshold for every gesture.

- **Ability Map** (sidebar page): *Discover my movements* walks through a short rest step and one step per gesture of the current mode. Each step can be skipped. MOVA measures your range for every movement, draws a body map and suggests which movement should do which action. *Apply these controls* saves the thresholds and bindings, *Keep my current controls* saves only the thresholds. Pointer movement and actions are frozen during capture.
- **Teach MOVA your own gesture** (Ability Map page): name a movement, record it three times and bind it on the Gestures page (marked with a star). Up to 5 per mode.
- **MOVA Notices**: after repeated near-misses or declining strength MOVA offers to make a gesture easier, to switch on dwell clicking or to take a break. It never changes bindings on its own, never lowers a threshold below its safety floor and never removes pause. Fatigue easing is for the current session only and is never saved. Switch it off in Settings.

## Run tests

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

## Demonstration and safety

Before activating control, ensure your ordinary mouse and keyboard remain accessible. PyAutoGUI corner fail safe remains enabled. Pause from the floating monitor; physical Escape pauses if the dashboard is focused. The demo is intentionally **not** a hardened global emergency stop or polished production accessibility product. Test with ordinary input available, particularly when using drag. Loss of tracking releases held mouse buttons. Selecting the other mode stops external control first.

Supported gestures in this demo are the FaceLandmarker blendshapes listed in the Face defaults, plus index, middle, ring, pinky pinch, open palm and closed fist in Hand Mode. Palm and nose movement drive the pointer. Hand scores are approximate geometry heuristics, not individually calibrated measurements. The preview is a video thumbnail inside the dashboard; the floating monitor displays tracking text and strength, without a camera thumbnail. This overlay does not include a custom shortcut editor, multi-profile management, or a global Windows emergency hotkey. These are follow-up work, not implemented features.

### Known limitations

This code has passed static checks and unit tests in the build environment, but **has not been webcam-tested on Windows**. The source ZIP contains Windows-only packages and an existing environment which cannot run on this host. On some MediaPipe builds, the model loading or `mp.solutions` APIs may differ. The camera index is set on startup; change it in Settings and restart. Pinch postures may overlap and require careful threshold tuning. The preview and controls should be tested with a real user before any accessibility claims.
