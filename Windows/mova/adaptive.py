"""MOVA Notices: near-miss and fatigue monitor. It only suggests; it never rebinds or removes pause."""
import statistics
from collections import deque

from .calibration import friendly_name

ATTEMPT_START, ATTEMPT_END = .7, .5
MIN_ATTEMPT_SECONDS = .3
NEAR_MISS_COUNT, NEAR_MISS_WINDOW = 3, 20.
SNOOZE_SECONDS = 300.
GLOBAL_COOLDOWN = 60.
ACTION_TIMEOUT, NOTICE_TIMEOUT = 20., 6.
FATIGUE_WINDOW = 8
LEVEL1, LEVEL2, RECOVERY = .75, .60, .85
FATIGUE_MULTIPLIER = .85
FLOOR_FACTOR = .6
BREAK_SECONDS = 20 * 60.
GAP_SECONDS = 1.5

MAKE_EASIER, NOT_NOW = 'Make it easier', 'Not now'
TURN_ON_DWELL, KEEP_GOING = 'Turn on dwell', 'Keep going'
TIRED_TEXT = 'You seem a little tired \u2014 I\u2019ve made gestures easier for now.'
BREAK_TEXT = 'You\u2019ve been going for 20 minutes \u2014 a short rest helps.'
DWELL_TEXT = 'Your movements are getting smaller. Want to switch on dwell clicking, or take a short break?'


class _Track:
    def __init__(self):
        self.attempt = None
        self.near = []
        self.peaks = deque(maxlen=FATIGUE_WINDOW)
        self.first = []
        self.baseline = None
        self.calibrated_baseline = False
        self.level = 0
        self.snooze_until = 0.
        self.notice_due = False
        self.dwell_due = False
        self.dwell_declined = False


class AdaptiveMonitor:
    """Call update() every frame while MOVA is Active and not Paused, tick() every frame."""

    def __init__(self, global_threshold=.65):
        self.global_threshold = global_threshold
        self.baselines = {}
        self.floors = {}
        self.dwell_enabled = False
        self.version = 0
        self.reset()

    def reset(self):
        self.tracks = {}
        self.multipliers = {}
        self.suggestion = None
        self.cooldown_until = 0.
        self.last_t = None
        self.active_since = None
        self.break_due = False
        self.break_shown = False
        self.counter = 0
        self.version += 1

    def configure(self, baselines=None, floors=None, global_threshold=None):
        """Calibration data: baselines are calibrated 'max' values, floors the lowest safe thresholds."""
        self.baselines = dict(baselines or {})
        self.floors = dict(floors or {})
        if global_threshold is not None:
            self.global_threshold = global_threshold
        for name, track in self.tracks.items():
            track.calibrated_baseline = name in self.baselines
            if track.calibrated_baseline:
                track.baseline = self.baselines[name]

    def floor_for(self, gesture):
        return self.floors.get(gesture, FLOOR_FACTOR * self.global_threshold)

    def _track(self, gesture):
        track = self.tracks.get(gesture)
        if track is None:
            track = self.tracks[gesture] = _Track()
            if gesture in self.baselines:
                track.baseline = self.baselines[gesture]
                track.calibrated_baseline = True
        return track

    # ---- read-only state for the engine and UI -----------------------------------------
    def current(self):
        if self.suggestion is None:
            return None
        return {key: self.suggestion[key] for key in ('id', 'text', 'buttons')}

    def session_multipliers(self):
        return dict(self.multipliers)

    def fatigue_level(self):
        return max((t.level for t in self.tracks.values()), default=0)

    def adapting(self):
        return [friendly_name(g) for g in self.multipliers]

    # ---- per frame -------------------------------------------------------------------
    def update(self, scores, effective_thresholds, fired_gestures, t):
        if self.last_t is not None and t - self.last_t > GAP_SECONDS:
            self._interrupted()
        self.last_t = t
        if self.active_since is None:
            self.active_since = t
        fired = {f[0] if isinstance(f, (tuple, list)) else f for f in fired_gestures}
        for name, threshold in effective_thresholds.items():
            self._follow(name, self._track(name), scores.get(name, 0.), threshold, name in fired, t)
        if not self.break_shown and t - self.active_since >= BREAK_SECONDS:
            self.break_due = True
        self.tick(t)

    def _interrupted(self):
        """A pause, stop or tracking gap ends the current attempts and the continuous-use clock."""
        for track in self.tracks.values():
            track.attempt = None
            track.near = []
        self.active_since = None
        self.break_due = False
        self.break_shown = False

    def _follow(self, name, track, score, threshold, fired, t):
        if fired:
            track.near = []
        attempt = track.attempt
        if attempt is None:
            if score > ATTEMPT_START * threshold:
                track.attempt = {'start': t, 'peak': score, 'fired': fired}
            return
        attempt['peak'] = max(attempt['peak'], score)
        attempt['fired'] = attempt['fired'] or fired
        if score >= ATTEMPT_END * threshold:
            return
        track.attempt = None
        if attempt['fired']:
            self._success(name, track, attempt['peak'])
        elif t - attempt['start'] >= MIN_ATTEMPT_SECONDS and attempt['peak'] < threshold:
            track.near = [(te, p) for te, p in track.near if t - te <= NEAR_MISS_WINDOW]
            track.near.append((t, attempt['peak']))
            self._maybe_offer_easier(name, track, threshold, t)

    # ---- near-miss ---------------------------------------------------------------------
    def _maybe_offer_easier(self, name, track, threshold, t):
        if len(track.near) < NEAR_MISS_COUNT or t < track.snooze_until:
            return
        peaks = [p for _, p in track.near]
        proposed = max(.95 * statistics.median(peaks), self.floor_for(name))
        if proposed >= threshold * .99:
            return
        self._offer('near_miss', name, f'{friendly_name(name)} seems hard right now. Want me to make it easier?',
                    [MAKE_EASIER, NOT_NOW], ACTION_TIMEOUT, t, new_threshold=proposed)

    # ---- fatigue -------------------------------------------------------------------------
    def _success(self, name, track, peak):
        track.peaks.append(peak)
        if len(track.first) < FATIGUE_WINDOW:
            track.first.append(peak)
        if not track.calibrated_baseline and track.baseline is None and len(track.first) == FATIGUE_WINDOW:
            track.baseline = statistics.median(track.first)
        if track.baseline is None or len(track.peaks) < FATIGUE_WINDOW:
            return
        median = statistics.median(track.peaks)
        previous = level = track.level
        if median > RECOVERY * track.baseline:
            level = 0
        elif median < LEVEL2 * track.baseline:
            level = 2
        elif median < LEVEL1 * track.baseline:
            level = 1
        if level == previous:
            return
        track.level = level
        if level == 0:
            track.notice_due = track.dwell_due = track.dwell_declined = False
            self.multipliers.pop(name, None)
        else:
            self.multipliers[name] = FATIGUE_MULTIPLIER
            track.notice_due = level == 1 and previous == 0
            track.dwell_due = level == 2 and not track.dwell_declined
        self.version += 1

    # ---- suggestions ---------------------------------------------------------------------
    def _offer(self, kind, gesture, text, buttons, timeout, t, **extra):
        if self.suggestion is not None or t < self.cooldown_until:
            return False
        self.counter += 1
        self.suggestion = {'id': f's{self.counter}', 'kind': kind, 'gesture': gesture, 'text': text,
                           'buttons': list(buttons), 'expires': t + timeout, **extra}
        return True

    def _close(self, t):
        self.suggestion = None
        self.cooldown_until = t + GLOBAL_COOLDOWN

    def tick(self, t):
        """Expire the visible suggestion, then show the next pending notice if allowed."""
        shown = self.suggestion
        if shown is not None and t >= shown['expires']:
            self._answer(shown, shown['buttons'][-1] if shown['buttons'] else None, t)
        if self.suggestion is not None or t < self.cooldown_until:
            return
        for name, track in self.tracks.items():
            if track.dwell_due and not self.dwell_enabled:
                track.dwell_due = False
                if self._offer('dwell', name, DWELL_TEXT, [TURN_ON_DWELL, KEEP_GOING], ACTION_TIMEOUT, t):
                    return
            elif track.dwell_due:
                track.dwell_due = False
            if track.notice_due:
                track.notice_due = False
                if self._offer('tired', name, TIRED_TEXT, [], NOTICE_TIMEOUT, t):
                    return
        if self.break_due and not self.break_shown:
            self.break_due, self.break_shown = False, True
            self._offer('break', None, BREAK_TEXT, [], NOTICE_TIMEOUT, t)

    def respond(self, suggestion_id, choice, t):
        """The user's answer. Returns the change the engine should apply, or None."""
        shown = self.suggestion
        if shown is None or shown['id'] != suggestion_id:
            return None
        return self._answer(shown, choice, t)

    def _answer(self, shown, choice, t):
        action = None
        track = self.tracks.get(shown['gesture'])
        if shown['kind'] == 'near_miss' and track is not None:
            track.near = []
            if choice == MAKE_EASIER:
                action = {'type': 'threshold', 'gesture': shown['gesture'], 'threshold': shown['new_threshold']}
            else:
                track.snooze_until = t + SNOOZE_SECONDS
        elif shown['kind'] == 'dwell':
            if choice == TURN_ON_DWELL:
                action = {'type': 'dwell'}
            elif track is not None:
                track.dwell_declined = True
        self._close(t)
        return action
