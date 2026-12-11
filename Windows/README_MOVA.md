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
| `configs/mova.json` | Created at first settings save |

## Run tests

```powershell
python -m unittest discover -s tests -p test_mova.py -v
```

## Demonstration and safety

Before activating control, ensure your ordinary mouse and keyboard remain accessible. PyAutoGUI corner fail safe remains enabled. Pause from the floating monitor; physical Escape pauses if the dashboard is focused. The demo is intentionally **not** a hardened global emergency stop or polished production accessibility product. Test with ordinary input available, particularly when using drag. Loss of tracking releases held mouse buttons. Selecting the other mode stops external control first.

Supported gestures in this demo are the FaceLandmarker blendshapes listed in the Face defaults, plus index, middle, ring, pinky pinch, open palm and closed fist in Hand Mode. Palm and nose movement drive the pointer. Hand scores are approximate geometry heuristics, not individually calibrated measurements. The preview is a video thumbnail inside the dashboard; the floating monitor displays tracking text and strength, without a camera thumbnail. This overlay does not include a custom shortcut editor, multi-profile management, or a global Windows emergency hotkey. These are follow-up work, not implemented features.

### Known limitations

This code has passed static checks and unit tests in the build environment, but **has not been webcam-tested on Windows**. The source ZIP contains Windows-only packages and an existing environment which cannot run on this host. On some MediaPipe builds, the model loading or `mp.solutions` APIs may differ. The camera index is set on startup; change it in Settings and restart. Pinch postures may overlap and require careful threshold tuning. The preview and controls should be tested with a real user before any accessibility claims.
