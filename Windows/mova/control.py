"""Safety gated gesture activation and Windows actions."""
import math
import subprocess
import time


HOLD_ACTIONS = ('scroll_up', 'scroll_down', 'drag')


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
        base = self.thresholds.get(name, threshold)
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
            if score < limit * .65:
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
        self.pag.FAILSAFE = True
        self.pag.PAUSE = .02
        self.dragging = False
        self.hold_action = None
        self.last_scroll = 0.
        self.previous = None
        self.dwell_anchor = None
        self.dwell_since = None
        self.dwell_fired = False

    def release(self):
        self.stop_hold_action()
        self.previous = None
        self.dwell_anchor = None
        self.dwell_since = None
        self.dwell_fired = False

    def stop_hold_action(self):
        if self.dragging:
            try:
                self.pag.mouseUp(button='left')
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
        if self.previous is None:
            self.previous = point
            return
        dx = (self.previous[0]-point[0])*950*sensitivity
        dy = (point[1]-self.previous[1])*750*sensitivity
        self.previous = point
        dx, dy = max(-65,min(65,dx)), max(-65,min(65,dy))
        if abs(dx)+abs(dy) > 1.5:
            self.pag.moveRel(dx, dy, duration=0)

    def dwell(self, seconds, now=None):
        now = time.monotonic() if now is None else now
        pos = self.pag.position()
        if self.dwell_anchor is None or math.dist(pos, self.dwell_anchor) > 17:
            self.dwell_anchor = pos
            self.dwell_since = now
            self.dwell_fired = False
        if not self.dwell_fired and now-self.dwell_since >= seconds:
            self.pag.click()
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
        if action == 'left_click': p.click()
        elif action == 'right_click': p.click(button='right')
        elif action == 'double_click': p.doubleClick(interval=.12)
        elif action == 'middle_click': p.click(button='middle')
        elif action == 'recenter':
            w, h = p.size()
            p.moveTo(w//2, h//2)
        elif action == 'keyboard': subprocess.Popen(['osk.exe'])
        elif action == 'switch_apps': p.hotkey('alt', 'tab')
