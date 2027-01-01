# MOVA

MOVA is a camera-based human-computer interaction assistant for controlling a Windows computer with facial expressions, hand gestures, and user-defined gestures. It is designed to make everyday computer actions more accessible when a conventional mouse or keyboard is difficult to use.

MOVA turns movement into intentional input: a gesture is detected, interpreted, and mapped to an action such as moving the pointer, clicking, dragging, scrolling, pausing, or typing.

## HCI approach

MOVA is built around the following HCI principles:

- **Alternative input:** face and hand interaction provide alternatives to physical mouse and keyboard input.
- **User-centered calibration:** MOVA learns the user's available range of movement instead of relying only on fixed thresholds.
- **Direct manipulation:** pointer control, clicking, dragging, scrolling, and recentering preserve familiar desktop interaction patterns.
- **Feedback and visibility:** the dashboard reports tracking state, the detected gesture, gesture strength, active mode, dwell progress, and current actions.
- **Error tolerance:** pause controls, cooldowns, smoothing, thresholds, and calibration help reduce accidental actions.
- **Adaptation over time:** MOVA can make selected gestures easier when it detects reduced movement and can suggest dwell clicking or a short break.
- **Agency and personalization:** users choose gesture-to-action bindings, teach custom gestures, adjust sensitivity, and control accessibility overlays.

## Features

### Face and hand interaction

- **Face mode** detects supported facial expressions such as jaw movement, smiles, eyebrow movement, mouth movement, and eye blinks.
- **Hand mode** detects gestures including index pinch, middle pinch, ring pinch, pinky pinch, open palm, and closed fist.
- Switch between face and hand modes from the MOVA dashboard.
- Mirror the camera view for a more natural interaction experience.

### Cursor and computer control

Gestures can be assigned to actions including:

- Cursor movement
- Left click, double click, and right or middle click where configured
- Dragging
- Scrolling up and down
- Keyboard input
- Pause and resume control
- Recenter the pointer
- Dwell clicking, which selects an item after the pointer remains over it for a configured time

### Calibration and custom gestures

- Run a guided **Ability Map** calibration for face or hand mode.
- Measure each user's natural rest position and movement range.
- Save calibrated thresholds for more reliable recognition.
- Teach MOVA custom gestures using the recording workflow.
- Bind custom gestures to the same computer actions as built-in gestures.

### Adaptive assistance

- Monitor gesture strength and successful actions during a session.
- Offer easier thresholds when movements become smaller or more difficult.
- Suggest dwell clicking when it may reduce the effort needed to select items.
- Show configurable break reminders to help manage physical and cognitive load during extended interaction.

### Accessibility feedback

- Visual cursor spotlight to make the pointer easier to locate.
- Dwell indicator with configurable size and color.
- On-screen status information for tracking, gesture detection, strength, and action state.
- Pause behavior that releases active actions and prevents unintended input while paused.

## Windows setup

### Requirements

- Windows 10 or later
- Python 3.9 or newer
- A working webcam
- Permission for Python/MOVA to access the camera

### 1. Open PowerShell in the MOVA Windows directory

```powershell
cd D:\MOVA-the-hci-assisstant\Windows
```

If the repository is stored somewhere else, use that location instead.

### 2. Create and activate a virtual environment

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation for the current user, run PowerShell as your normal user and use:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Then activate the environment again.

### 3. Install MOVA's dependencies

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 4. Start MOVA

```powershell
python run_mova.py
```

MOVA opens its introduction and dashboard. Continue to the dashboard, select face or hand mode, and start tracking when the camera preview is ready.

## First-use workflow

1. Place the webcam so your face or hand is clearly visible and well lit.
2. Select **Face** or **Hand** mode.
3. Run the guided calibration for the selected mode.
4. Review the gesture-to-action bindings.
5. Start tracking and test one gesture at a time.
6. Adjust sensitivity, dwell timing, or bindings if an action is too difficult or triggers too easily.
7. Use **Pause** whenever you want to stop computer control temporarily.

## Configuration

MOVA stores its configuration in:

```text
Windows/configs/mova.json
```

The dashboard is the recommended way to change settings. Configuration includes the following user-facing options:

- Camera index
- Active face or hand mode
- Gesture bindings
- Detection sensitivity and thresholds
- Dwell enablement and dwell duration
- Camera mirroring
- Adaptive assistance
- Cursor spotlight settings
- Dwell indicator settings
- Break reminder settings
- Saved calibration results and custom gestures

If more than one camera is connected, change the camera index in the MOVA settings and restart tracking so the new camera can be opened.

## Troubleshooting

### The camera is not detected

- Close applications that may already be using the webcam.
- Check Windows **Settings -> Privacy & security -> Camera** and allow camera access.
- Try another camera index in MOVA's configuration.
- Restart MOVA after changing the camera.

### Gestures trigger accidentally

- Run calibration again in the current lighting and seating position.
- Increase the detection threshold or sensitivity setting as appropriate.
- Use smoothing and cooldown behavior to reduce repeated triggers.
- Review bindings and disable gestures that are not comfortable or reliable.

### Gestures are not detected reliably

- Improve lighting and keep the face or hand inside the camera view.
- Move closer to the camera if the landmarks are too small.
- Run calibration again and perform each gesture consistently.
- Try the other interaction mode if it requires less effort for your use case.

### MOVA does not start

- Confirm that the virtual environment is active.
- Run the commands from the `Windows` directory.
- Reinstall dependencies with `python -m pip install -r requirements.txt`.
- Check that the installed Python version is supported by the dependencies.

## Accessibility note

MOVA is an assistive interaction tool, so the best configuration is personal. Prefer gestures that are comfortable, repeatable, and easy to stop. Begin with a small set of bindings, test them in a safe application, and keep MOVA paused when you do not want camera-based input to control Windows.
