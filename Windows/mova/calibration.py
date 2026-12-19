"""Ability Map: guided personal calibration and automatic gesture assignment."""
from dataclasses import dataclass

import numpy as np

from .config import ACTIONS, FACE, HAND, THRESHOLD_MAX, THRESHOLD_MIN

LEAD_SECONDS = 1.0
REST_SECONDS = 3.0
GESTURE_SECONDS = 4.0
MIN_FRAMES = 5
STRONG_RANGE, STRONG_STABILITY, WEAK_RANGE = .35, .15, .15

FRIENDLY = {
    'jawOpen': 'Open mouth', 'browInnerUp': 'Raise eyebrows', 'mouthPucker': 'Pucker lips',
    'mouthSmileLeft': 'Smile (left side)', 'mouthSmileRight': 'Smile (right side)',
    'eyeBlinkLeft': 'Blink left eye', 'eyeBlinkRight': 'Blink right eye',
    'mouthRollLower': 'Roll lower lip',
    'index_pinch': 'Index finger pinch', 'middle_pinch': 'Middle finger pinch',
    'ring_pinch': 'Ring finger pinch', 'pinky_pinch': 'Little finger pinch',
    'open_palm': 'Open palm', 'closed_fist': 'Closed fist',
}
PROMPTS = {
    'jawOpen': 'Open your mouth', 'browInnerUp': 'Raise your eyebrows',
    'mouthPucker': 'Pucker your lips', 'mouthSmileLeft': 'Smile on your left side',
    'mouthSmileRight': 'Smile on your right side', 'eyeBlinkLeft': 'Blink your left eye',
    'eyeBlinkRight': 'Blink your right eye', 'mouthRollLower': 'Roll your lower lip inward',
    'index_pinch': 'Touch your thumb to your index finger',
    'middle_pinch': 'Touch your thumb to your middle finger',
    'ring_pinch': 'Touch your thumb to your ring finger',
    'pinky_pinch': 'Touch your thumb to your little finger',
    'open_palm': 'Open your hand wide', 'closed_fist': 'Close your hand into a fist',
}
REST_PROMPTS = {'face': 'Relax your face and stay still',
                'hand': 'Rest your hand in view and stay still'}
# Highest value actions get the most reliable movements. Remaining actions follow ACTIONS order.
PRIORITY = ['left_click', 'pause', 'right_click', 'scroll_down', 'scroll_up',
            'double_click', 'drag', 'keyboard', 'switch_apps']


def friendly_name(gesture):
    if gesture.startswith('custom:'):
        return gesture[len('custom:'):]
    return FRIENDLY.get(gesture, gesture)


def gestures_for(mode):
    return list(FACE if mode == 'face' else HAND)


@dataclass
class Step:
    kind: str
    gesture: str
    lead: float
    duration: float


def _clamp(value):
    return float(min(THRESHOLD_MAX, max(THRESHOLD_MIN, value)))


class CalibrationSession:
    """Rest step followed by one step per gesture, each with an unrecorded lead-in."""

    def __init__(self, mode, gesture_keys):
        self.mode = mode
        self.gesture_keys = list(gesture_keys)
        self.steps = [Step('rest', None, LEAD_SECONDS, REST_SECONDS)]
        self.steps += [Step('gesture', g, LEAD_SECONDS, GESTURE_SECONDS) for g in self.gesture_keys]
        self.index = 0
        self.step_start = None
        self.last_t = None
        self.frames = {}
        self.skipped = set()
        self.live = 0.
        self.done = False
        self.cancelled = False

    def feed(self, detection, t):
        self.last_t = t
        if self.done or self.cancelled:
            return
        if self.step_start is None:
            self.step_start = t
        while not self.done:
            step = self.steps[self.index]
            end = self.step_start + step.lead + step.duration
            if t < end:
                break
            self.step_start = end
            self._next()
        if self.done:
            return
        step = self.steps[self.index]
        if not detection.found:
            self.live = 0.
            return
        values = {g: float(detection.scores.get(g, 0.)) for g in self.gesture_keys}
        self.live = values.get(step.gesture, 0.) if step.gesture else max(values.values(), default=0.)
        if t - self.step_start >= step.lead:
            self.frames.setdefault(self.index, []).append(values)

    def _next(self):
        self.index += 1
        if self.index >= len(self.steps):
            self.done = True
            self.index = len(self.steps) - 1

    def skip_current(self):
        """'I can't do this movement': mark the gesture unavailable and move on."""
        if self.done or self.cancelled:
            return
        step = self.steps[self.index]
        if step.kind == 'gesture':
            self.skipped.add(step.gesture)
        self.step_start = self.last_t
        self._next()

    def cancel(self):
        self.cancelled = True

    def progress(self):
        step = self.steps[self.index]
        info = {'done': self.done, 'cancelled': self.cancelled, 'index': self.index,
                'total': len(self.steps), 'kind': step.kind, 'gesture': step.gesture,
                'prompt': PROMPTS.get(step.gesture, '') if step.gesture else REST_PROMPTS.get(self.mode, ''),
                'live': self.live}
        if self.done:
            info.update(phase='done', seconds_left=0.)
            return info
        elapsed = 0. if self.step_start is None or self.last_t is None else max(0., self.last_t - self.step_start)
        if elapsed < step.lead:
            info.update(phase='lead', seconds_left=step.lead - elapsed)
        else:
            info.update(phase='record', seconds_left=max(0., step.lead + step.duration - elapsed))
        return info

    def analyse(self):
        rest_frames = self.frames.get(0, [])
        rest = {g: float(np.percentile([f[g] for f in rest_frames], 90)) if rest_frames else 0.
                for g in self.gesture_keys}
        results = {}
        for offset, gesture in enumerate(self.gesture_keys, 1):
            frames = self.frames.get(offset, [])
            values = np.array([f[gesture] for f in frames])
            base = rest[gesture]
            result = {'rest': base, 'max': base, 'range': 0., 'stability': 0., 'crosstalk': False,
                      'crosstalk_with': [], 'skipped': gesture in self.skipped}
            if not result['skipped'] and len(values) >= MIN_FRAMES:
                peak = float(np.percentile(values, 95))
                top = np.sort(values)[::-1][:max(1, len(values) // 2)]
                result.update(max=peak, range=max(0., peak - base), stability=float(np.std(top)))
            span = result['range']
            if result['skipped'] or len(values) < MIN_FRAMES or span < WEAK_RANGE:
                result['status'] = 'unavailable'
            elif span >= STRONG_RANGE and result['stability'] <= STRONG_STABILITY:
                result['status'] = 'strong'
            else:
                result['status'] = 'weak'
            result['threshold'] = _clamp(base + .6 * span)
            result['floor'] = _clamp(base + .35 * span)
            results[gesture] = result
        # Crosstalk is a warning only: another usable gesture also fired during this one.
        for offset, gesture in enumerate(self.gesture_keys, 1):
            if results[gesture]['status'] == 'unavailable':
                continue
            frames = self.frames.get(offset, [])
            for other in self.gesture_keys:
                info = results[other]
                if other == gesture or info['status'] == 'unavailable':
                    continue
                level = float(np.percentile([f[other] for f in frames], 90))
                if level > .6 * info['max'] and level > info['rest'] + .05:
                    results[gesture]['crosstalk_with'].append(other)
            results[gesture]['crosstalk'] = bool(results[gesture]['crosstalk_with'])
        return results


def calibration_entries(results):
    """Results in the shape stored under config['calibration'][mode]."""
    return {g: {'rest': round(r['rest'], 4), 'max': round(r['max'], 4),
                'threshold': round(r['threshold'], 4), 'floor': round(r['floor'], 4),
                'status': r['status'], 'crosstalk': list(r['crosstalk_with'])}
            for g, r in results.items()}


def propose_bindings(results, actions=ACTIONS):
    """Assign the most reliable movements to the most important actions. Never saves anything."""
    rank = {'strong': 0, 'weak': 1}
    usable = sorted((g for g, r in results.items() if r['status'] in rank),
                    key=lambda g: (rank[results[g]['status']],
                                   -results[g]['range'] / (results[g]['stability'] + .02)))
    queue = [a for a in PRIORITY if a in actions]
    queue += [a for a in actions if a not in PRIORITY and a != 'disabled']
    bindings = {g: 'disabled' for g in results}
    dwell, note = False, ''
    if len(usable) >= 2:
        for gesture, action in zip(usable, queue):
            bindings[gesture] = action
    else:
        dwell = True
        pause_key = 'mouthRollLower' if 'mouthRollLower' in results else 'open_palm'
        if not usable:
            note = ('No movement stood out yet, and that is fine. Dwell clicking lets you select by '
                    'holding the pointer still. Pause stays on the Monitor button and Escape.')
        elif usable[0] == pause_key:
            # Config validation always keeps pause on this gesture, so say so instead of hiding it.
            bindings[usable[0]] = 'pause'
            note = ('Your one reliable movement will pause and resume MOVA. Turn on dwell clicking to '
                    'select things by holding the pointer still.')
        else:
            bindings[usable[0]] = 'left_click'
            note = ('One movement is enough. It will left click, and dwell clicking is recommended for '
                    'the rest. Pause stays on the Monitor button and Escape.')
    return {'bindings': bindings, 'dwell_recommended': dwell, 'note': note, 'order': usable}
