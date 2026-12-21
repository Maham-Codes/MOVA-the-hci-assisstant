"""Safety gated gesture activation and Windows actions."""
import math
import os
import shutil
import subprocess
import threading
import time


HOLD_ACTIONS = ('scroll_up', 'scroll_down', 'drag')


def relaunch_elevated():
    """Restart MOVA as administrator; returns True when the elevated copy was started.

    The Windows on-screen keyboard runs at High integrity, and Windows (UIPI)
    discards simulated mouse clicks sent from a Medium-integrity process, so
    MOVA cannot press its keys unless it is elevated too.
    """
    import ctypes
    import sys
    if os.name != 'nt' or os.environ.get('MOVA_NO_ELEVATE'):
        return False
    try:
        if ctypes.windll.shell32.IsUserAnAdmin():
            return False
        args = sys.argv if getattr(sys, 'frozen', False) else [os.path.abspath(sys.argv[0])] + sys.argv[1:]
        params = subprocess.list2cmdline(args if not getattr(sys, 'frozen', False) else args[1:])
        result = ctypes.windll.shell32.ShellExecuteW(
            None, 'runas', sys.executable, params, os.getcwd(), 1)
        return result > 32
    except (AttributeError, OSError):
        return False
FACE_DEFAULT_RATIO = {
    'browInnerUp': .8, 'mouthPucker': .75, 'mouthSmileLeft': .7,
    'mouthSmileRight': .7, 'mouthRollLower': .75,
}


class GestureGate:
    def __init__(self):
        self.states = {}
        self.thresholds = {}
        self.floors = {}
        self.session = {}

    def reset(self):
        self.states.clear()

    def set_thresholds(self, thresholds, floors=None):
        """Calibrated per-gesture thresholds and the floors session multipliers may not cross."""
        self.thresholds = dict(thresholds or {})
        self.floors = dict(floors or {})

    def set_session_multiplier(self, multipliers):
        """Session-only multipliers (never persisted), keyed by gesture."""
        self.session = dict(multipliers or {})

    def effective_threshold(self, name, threshold):
        base = self.thresholds.get(name)
        if base is None:
            # Uncalibrated face blendshapes such as brows or lip rolls rarely
            # reach the global threshold, so give them a relaxed default.
            base = threshold * FACE_DEFAULT_RATIO.get(name, 1.)
        factor = self.session.get(name)
        if factor is None:
            return base
        floor = min(base, self.floors.get(name, .6 * threshold))
        return max(base * factor, floor)

    def update(self, scores, bindings, threshold, hold_ms, cooldown_ms, now=None):
        now = time.monotonic() if now is None else now
        fired = []
        for name, action in bindings.items():
            if action in HOLD_ACTIONS:
                continue
            score = scores.get(name, 0.)
            limit = self.effective_threshold(name, threshold)
            st = self.states.setdefault(name, {'since': None, 'armed': True, 'last': -1e9})
            # Re-arm below the calibrated floor when known; a fixed 65% of the
            # threshold can sit under a gesture's resting level and never re-arm.
            floor = self.floors.get(name)
            lower = limit * .65 if floor is None else min(max(limit * .65, floor), limit * .9)
            if score < lower:
                st['since'] = None
                st['armed'] = True
            elif score >= limit:
                if st['since'] is None:
                    st['since'] = now
                if st['armed'] and now-st['since'] >= hold_ms/1000 and now-st['last'] >= cooldown_ms/1000:
                    st['armed'] = False
                    st['last'] = now
                    if action != 'disabled':
                        fired.append((name, action, score))
        # Avoid multiple simultaneous clicks from overlapping gestures.
        fired.sort(key=lambda entry: entry[2], reverse=True)
        return fired[:1]


class Actions:
    def __init__(self):
        import pyautogui as pag
        self.pag = pag
        # The cursor is controlled for accessibility; reaching a screen corner
        # must not raise FailSafeException and kill the tracking worker.
        self.pag.FAILSAFE = False
        self.pag.PAUSE = .02
        self.dragging = False
        self.hold_action = None
        self.last_scroll = 0.
        self.previous = None
        self.smoothed_point = None
        self.last_error = ''
        self.keyboard_hwnd = None
        self.keyboard_target_hwnd = 0
        self.keyboard_open = False
        self.dwell_anchor = None
        self.dwell_since = None
        self.dwell_fired = False

    def release(self):
        self.stop_hold_action()
        self.previous = None
        self.smoothed_point = None
        self.dwell_anchor = None
        self.dwell_since = None
        self.dwell_fired = False

    def stop_hold_action(self):
        if self.dragging:
            try:
                self.pag.mouseUp(button='left')
            except Exception as exc:
                self.last_error = f'Mouse release failed: {exc}'
            finally:
                self.dragging = False
        self.hold_action = None

    def update_hold_action(self, scores, bindings, gate, threshold, now=None):
        """Keep scrolling or dragging active only while its assigned gesture is held."""
        now = time.monotonic() if now is None else now
        active = []

        for name, action in bindings.items():
            if action not in HOLD_ACTIONS:
                continue
            score = scores.get(name, 0.)
            limit = gate.effective_threshold(name, threshold)
            if score >= limit:
                active.append((score, action))

        if not active:
            self.stop_hold_action()
            return None

        active.sort(key=lambda item: item[0], reverse=True)
        action = active[0][1]

        if action != self.hold_action:
            self.stop_hold_action()
            self.hold_action = action

        if action == 'scroll_up' and now - self.last_scroll >= .06:
            self.pag.scroll(2)
            self.last_scroll = now
            
        elif action == 'scroll_down' and now - self.last_scroll >= .06:
            self.pag.scroll(-2)
            self.last_scroll = now
            
        elif action == 'drag' and not self.dragging:
            self.pag.mouseDown(button='left')
            self.dragging = True

        return action

    def move(self, point, sensitivity):
        if point is None:
            return

        # Smooth the landmark before differentiating it.  This keeps the cursor
        # calm when MediaPipe jitters, while the larger cap makes a deliberate
        # move across the screen practical.
        if self.smoothed_point is None:
            self.smoothed_point = point
            self.previous = point
            return
        alpha = .42
        smoothed = (
            self.smoothed_point[0] + alpha * (point[0] - self.smoothed_point[0]),
            self.smoothed_point[1] + alpha * (point[1] - self.smoothed_point[1]),
        )
        dx = (self.previous[0] - smoothed[0]) * 1450 * sensitivity
        dy = (smoothed[1] - self.previous[1]) * 1250 * sensitivity
        self.smoothed_point = smoothed
        self.previous = smoothed
        dx, dy = max(-120, min(120, dx)), max(-120, min(120, dy))
        if abs(dx)+abs(dy) > 1.5:
            try:
                self.pag.moveRel(dx, dy, duration=0)
            except Exception as exc:
                # A focus/window transition must not stop the camera loop.
                self.last_error = f'Cursor move failed: {exc}'

    def dwell(self, seconds, now=None):
        now = time.monotonic() if now is None else now
        pos = self.pag.position()
        if self.dwell_anchor is None or math.dist(pos, self.dwell_anchor) > 17:
            self.dwell_anchor = pos
            self.dwell_since = now
            self.dwell_fired = False
        if not self.dwell_fired and now-self.dwell_since >= seconds:
            self._left_click()
            self.dwell_fired = True
            return True
        return False

    def dwell_state(self, seconds=None, now=None):
        """Read-only snapshot for visual feedback. It never decides or executes a click."""
        now = time.monotonic() if now is None else now
        if self.dwell_anchor is None or self.dwell_since is None:
            return {'active': False, 'progress': 0.0, 'fired': bool(self.dwell_fired)}
        elapsed = max(0.0, now - self.dwell_since)
        if seconds is None:
            return {'active': not self.dwell_fired, 'progress': 0.0, 'fired': bool(self.dwell_fired)}
        progress = min(1.0, elapsed / max(.001, float(seconds)))
        return {'active': not self.dwell_fired, 'progress': progress,
                'fired': bool(self.dwell_fired)}

    def execute(self, action):
        p = self.pag
        self.last_error = ''
        try:
            if action == 'left_click':
                self._left_click()
            elif action == 'right_click': p.click(button='right')
            elif action == 'double_click': p.doubleClick(interval=.12)
            elif action == 'middle_click': p.click(button='middle')
            elif action == 'recenter':
                w, h = p.size()
                p.moveTo(w//2, h//2)
            elif action == 'keyboard':
                self._open_keyboard()
            elif action == 'switch_apps': p.hotkey('alt', 'tab')
            return True
        except Exception as exc:
            self.last_error = f'{action.replace("_", " ").title()} failed: {exc}'
            return False

    def _left_click(self):
        if not self.keyboard_open:
            self.pag.click()
            return
        # OSK keys ignore the zero-length press pyautogui sends and only type
        # on a press/release it can observe, so hold the button briefly.
        self.pag.mouseDown(button='left')
        time.sleep(.08)
        self.pag.mouseUp(button='left')
        # OSK is a click surface, not the application that should receive
        # text. Restore the app that was active when OSK was opened.
        threading.Timer(.25, self._restore_keyboard_target).start()

    def _open_keyboard(self):
        """Toggle OSK without making it the active text-input application."""
        import ctypes

        hwnd = Actions._find_keyboard_window()
        if hwnd:
            user32 = ctypes.windll.user32
            if user32.IsWindowVisible(hwnd):
                user32.ShowWindow(hwnd, 0)  # SW_HIDE
                self.keyboard_open = False
                self.keyboard_target_hwnd = 0
                return
            # Re-capture the text target; otherwise a re-shown keyboard types
            # into a stale (or no) window.
            foreground = user32.GetForegroundWindow()
            if foreground != hwnd:
                self.keyboard_target_hwnd = foreground
            user32.ShowWindow(hwnd, 9)      # SW_RESTORE
            self.keyboard_open = True
            return

        # Save Chrome/another website before the shell launches OSK.  OSK must
        # remain a tool window while that application remains the text target.
        self.keyboard_target_hwnd = ctypes.windll.user32.GetForegroundWindow()
        self.keyboard_open = True

        system_root = os.environ.get('SystemRoot', r'C:\Windows')
        program_files = os.environ.get('ProgramFiles', r'C:\Program Files')
        candidates = (
            shutil.which('osk.exe'),
            os.path.join(system_root, 'System32', 'osk.exe'),
            os.path.join(program_files, 'Common Files', 'microsoft shared', 'ink', 'TabTip.exe'),
        )
        keyboard = next((path for path in candidates if path and os.path.exists(path)), None)
        if not keyboard:
            raise FileNotFoundError('Windows on-screen keyboard was not found')

        # ShellExecute is more reliable than starting osk.exe directly from a
        # background worker and also handles Windows shell activation correctly.
        try:
            result = ctypes.windll.shell32.ShellExecuteW(
                None, 'open', keyboard, None, None, 1
            )
            if result > 32:
                self.keyboard_open = True
                return
        except (AttributeError, OSError):
            pass

        subprocess.Popen([keyboard], close_fds=True)
        self.keyboard_open = True

    @staticmethod
    def _find_keyboard_window():
        """Return the native window handle for OSK or the Windows touch keyboard."""
        import ctypes
        user32 = ctypes.windll.user32
        for class_name in ('OSKMainClass', 'IPTip_Main_Window'):
            hwnd = user32.FindWindowW(class_name, None)
            if hwnd:
                return hwnd
        for title in ('On-Screen Keyboard', 'Touch keyboard'):
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                return hwnd
        return 0

    def _restore_keyboard_target(self):
        """Return focus to the website after clicking a native OSK key."""
        try:
            import ctypes
            user32 = ctypes.windll.user32
            target = self.keyboard_target_hwnd
            keyboard = Actions._find_keyboard_window()
            if not target or target == keyboard or not user32.IsWindow(target):
                return
            user32.SetForegroundWindow(target)
        except (AttributeError, OSError):
            pass
