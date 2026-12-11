"""Safety gated gesture activation and Windows actions."""
import math
import subprocess
import time

class GestureGate:
    def __init__(self):
        self.states = {}

    def reset(self):
        self.states.clear()

    def update(self, scores, bindings, threshold, hold_ms, cooldown_ms, now=None):
        now = time.monotonic() if now is None else now
        fired = []
        for name, action in bindings.items():
            score = scores.get(name, 0.)
            st = self.states.setdefault(name, {'since': None, 'armed': True, 'last': -1e9})
            if score < threshold * .65:
                st['since'] = None
                st['armed'] = True
            elif score >= threshold:
                if st['since'] is None:
                    st['since'] = now
                if st['armed'] and now-st['since'] >= hold_ms/1000 and now-st['last'] >= cooldown_ms/1000:
                    st['armed'] = False
                    st['last'] = now
                    if action != 'disabled':
                        fired.append((name, action, score))
        # Avoid multiple simultaneous clicks from overlapping finger gestures.
        fired.sort(key=lambda entry: entry[2], reverse=True)
        return fired[:1]

class Actions:
    def __init__(self):
        import pyautogui as pag
        self.pag = pag
        self.pag.FAILSAFE = True
        self.pag.PAUSE = .02
        self.dragging = False
        self.previous = None
        self.dwell_anchor = None
        self.dwell_since = None
        self.dwell_fired = False

    def release(self):
        if self.dragging:
            try:
                self.pag.mouseUp(button='left')
            finally:
                self.dragging = False
        self.previous = None
        self.dwell_anchor = None
        self.dwell_since = None
        self.dwell_fired = False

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

    def execute(self, action):
        p = self.pag
        if action == 'left_click': p.click()
        elif action == 'right_click': p.click(button='right')
        elif action == 'double_click': p.doubleClick(interval=.12)
        elif action == 'middle_click': p.click(button='middle')
        elif action == 'scroll_up': p.scroll(3)
        elif action == 'scroll_down': p.scroll(-3)
        elif action == 'drag':
            if self.dragging: p.mouseUp(button='left')
            else: p.mouseDown(button='left')
            self.dragging = not self.dragging
        elif action == 'recenter':
            w,h = p.size(); p.moveTo(w//2, h//2)
        elif action == 'keyboard': subprocess.Popen(['osk.exe'])
        elif action == 'switch_apps': p.hotkey('alt','tab')
