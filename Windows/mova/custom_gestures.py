"""Teach MOVA your gesture: record, check and match movements the user chooses."""
import faulthandler
import math
from dataclasses import dataclass, field

import numpy as np

from .config import CUSTOM_PREFIX

# Temporary diagnostics for the recording flow. Set to False to silence the console output.
DEBUG_RECORDING = False

REST_LEAD, REST_SECONDS = 2.0, 2.0
TAKE_LEAD, TAKE_SECONDS = 3.0, 2.0
TAKES = 3
# A phase counts if it has this many valid frames, whatever the camera frame rate is.
MIN_FRAMES = 8
FAR_FRACTION = .3
# Smallest template-to-rest distance that counts as a deliberate movement. Face vectors are 51
# blendshape scores in [0, 1]; hand vectors are 63 palm-width-normalised landmark coordinates,
# which are noisier, so they need a larger margin. Tune against real webcam data if needed.
MIN_MOVEMENT = {'face': .30, 'hand': .60}
INCONSISTENT_RATIO = .6
CONFLICT_RATIO = .5
THRESHOLD_RANGE = (.4, .85)

MESSAGES = {
    'no_tracking': 'I could not see you clearly during that recording \u2014 let\u2019s try again.',
    'subtle': 'That movement was very small \u2014 try making it a little bigger, or pick another one.',
    'inconsistent': 'The three tries looked different \u2014 let\u2019s try once more.',
    'error': 'Something went wrong with that recording \u2014 nothing was changed. Please try again.',
}


def debug(message):
    if DEBUG_RECORDING:
        try:
            print(f'[MOVA record] {message}', flush=True)
        except Exception:
            # A console that cannot show some characters must never break recording.
            print(f'[MOVA record] {ascii(message)}', flush=True)


def enable_crash_traces():
    """Print a Python traceback to the console if the process ever dies from a native fault."""
    try:
        faulthandler.enable(all_threads=True)
    except Exception:
        pass


def plain(value):
    """NumPy arrays and scalars as plain Python lists, numbers and dicts, safe for json."""
    if isinstance(value, np.ndarray):
        return [plain(v) for v in value.tolist()]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


@dataclass
class RecordingResult:
    ok: bool
    reason: str = ''
    message: str = ''
    gesture: dict = field(default_factory=dict)
    # Index of the first phase to redo (0 = rest sample, 1..3 = takes) when frames were missing.
    bad_phase: object = None
    bad_phases: list = field(default_factory=list)
    redo: bool = False


@dataclass
class Phase:
    kind: str
    take: int
    lead: float
    duration: float


class PhaseStats:
    """Frame accounting for one phase, used for the diagnostics and the redo decision."""

    def __init__(self):
        self.total = self.found = self.with_features = self.valid = 0
        self.bad_length = self.non_finite = self.lead = self.kept = 0
        self.first_t = self.last_t = None
        self.lengths = set()


def _dist(a, b):
    return float(np.linalg.norm(np.asarray(a) - np.asarray(b)))


def make_template(frames, rest):
    """Mean of the 30% of frames furthest from rest: the peak of the movement."""
    frames = np.asarray(frames)
    far = np.linalg.norm(frames - rest, axis=1)
    count = max(1, int(math.ceil(len(frames) * FAR_FRACTION)))
    return frames[np.argsort(far)[-count:]].mean(axis=0)


def score_vector(features, rest, templates):
    """0 at rest, about 1 on a taught template."""
    templates = np.asarray(templates)
    reference = _dist(rest, templates.mean(axis=0))
    if reference < 1e-9:
        return 0.
    nearest = min(_dist(features, t) for t in templates)
    return float(np.clip(1. - nearest / reference, 0., 1.))


def default_threshold(rest, templates):
    """80% of the weakest leave-one-out self-score of the takes."""
    templates = np.asarray(templates)
    lowest = 1.
    for i in range(len(templates)):
        others = np.delete(templates, i, axis=0)
        lowest = min(lowest, score_vector(templates[i], rest, others))
    return float(np.clip(.8 * lowest, *THRESHOLD_RANGE))


def _not_visible(mode, bad):
    """Result naming the first phase that lacked frames, so only that phase is redone."""
    subject = 'hand' if mode == 'hand' else 'face'
    first = bad[0]
    if first == 0:
        message = (f'I couldn\u2019t see your {subject} clearly while you were relaxing. '
                   f'Make sure your {subject} is inside the preview \u2014 let\u2019s redo that step.')
    elif len(bad) == 1:
        message = (f'I lost sight of you during try {first} \u2014 let\u2019s redo just that one. '
                   f'Make sure your {subject} is inside the preview.')
    else:
        message = (f'I couldn\u2019t see your {subject} clearly during try {first}. '
                   f'Make sure your {subject} is inside the preview.')
    return RecordingResult(False, 'no_tracking', message, bad_phase=first, bad_phases=list(bad))


def analyse_takes(mode, rest_frames, take_frames, existing=None):
    """Quality-check a recording. Pure function so it can be tested without a camera."""
    sizes = [len(rest_frames)] + [len(t) for t in take_frames]
    debug(f'analyse: valid frames per phase (rest, takes) = {sizes}, need at least {MIN_FRAMES} each')
    if len(take_frames) < TAKES:
        debug('analyse: FAILED not_visible (fewer than three takes were recorded)')
        return RecordingResult(False, 'no_tracking', MESSAGES['no_tracking'])
    bad = [i for i, size in enumerate(sizes) if size < MIN_FRAMES]
    if bad:
        debug(f'analyse: FAILED not_visible, phases with too few valid frames: {bad}')
        return _not_visible(mode, bad)
    rest = np.mean(np.asarray(rest_frames), axis=0)
    templates = np.array([make_template(t, rest) for t in take_frames])
    movement = float(np.mean([_dist(t, rest) for t in templates]))
    pairs = [_dist(templates[i], templates[j]) for i in range(len(templates)) for j in range(i + 1, len(templates))]
    pairwise = float(np.mean(pairs))
    debug(f'analyse: template-to-rest = {movement:.3f} (minimum {MIN_MOVEMENT[mode]}), '
          f'average pairwise = {pairwise:.3f} (limit {INCONSISTENT_RATIO * movement:.3f})')
    if movement < MIN_MOVEMENT[mode]:
        debug('analyse: FAILED subtle')
        return RecordingResult(False, 'subtle', MESSAGES['subtle'])
    if pairwise > INCONSISTENT_RATIO * movement:
        debug('analyse: FAILED inconsistent')
        return RecordingResult(False, 'inconsistent', MESSAGES['inconsistent'])
    mean_template = templates.mean(axis=0)
    for name, other in (existing or {}).items():
        other_templates = np.asarray(other['templates'])
        other_rest = np.asarray(other['rest'])
        if other_rest.shape != rest.shape:
            continue
        reference = min(movement, _dist(other_rest, other_templates.mean(axis=0)))
        if _dist(mean_template, other_templates.mean(axis=0)) < CONFLICT_RATIO * reference:
            return RecordingResult(False, 'conflict', f'That looks too much like your \u201c{name}\u201d gesture \u2014 try a different movement.')
    gesture = {'templates': [t.tolist() for t in templates], 'rest': rest.tolist(),
               'threshold': default_threshold(rest, templates)}
    return RecordingResult(True, gesture=gesture)


class GestureRecorder:
    """A 2 s rest sample, then three 2 s takes, each preceded by an unrecorded 3-2-1 lead-in.

    All timing uses the single clock the caller passes to feed() (the engine's time.monotonic()).
    A frame is valid when a face/hand was found, it has a feature vector, the values are finite
    and the length matches the first valid vector of this recording.
    """

    def __init__(self, mode, existing=None):
        self.mode = mode
        self.existing = dict(existing or {})
        self.phases = [Phase('rest', 0, REST_LEAD, REST_SECONDS)]
        self.phases += [Phase('take', i, TAKE_LEAD, TAKE_SECONDS) for i in range(1, TAKES + 1)]
        self.index = 0
        self.phase_start = None
        self.last_t = None
        self.origin = None
        self.frames = [[] for _ in self.phases]
        self.stats = [PhaseStats() for _ in self.phases]
        self.vector_len = None
        self.single = None
        self.rest = None
        self.live = 0.
        self.visible = None
        self.done = False
        self.cancelled = False

    def _name(self, index):
        return 'rest sample' if index == 0 else f'take {index}'

    def _valid_vector(self, detection, stats):
        """The frame's feature vector, or None when the frame must be ignored."""
        if not detection.found:
            return None
        stats.found += 1
        if detection.features is None:
            return None
        stats.with_features += 1
        try:
            vector = np.asarray(detection.features, dtype=float).ravel()
        except (TypeError, ValueError):
            stats.non_finite += 1
            return None
        stats.lengths.add(int(vector.size))
        if vector.size == 0 or not np.all(np.isfinite(vector)):
            stats.non_finite += 1
            return None
        if self.vector_len is None:
            self.vector_len = int(vector.size)
        elif vector.size != self.vector_len:
            stats.bad_length += 1
            return None
        stats.valid += 1
        return vector

    def _log_phase(self, index, end):
        s = self.stats[index]
        phase = self.phases[index]
        base = self.origin or 0.
        window = (end - phase.duration - base, end - base)
        span = (s.last_t - s.first_t) if s.first_t is not None and s.last_t is not None else 0.
        fps = s.kept / span if span > 0 else 0.
        debug(f'{self._name(index)}: recording window t={window[0]:.2f}..{window[1]:.2f}s '
              f'(lead-in {phase.lead:.0f}s before it is ignored, {s.lead} frames ignored) | '
              f'frames={s.total} found={s.found} features={s.with_features} valid={s.valid} '
              f'wrong_length={s.bad_length} not_finite={s.non_finite} kept={s.kept} '
              f'vector_lengths={sorted(s.lengths)} approx_fps={fps:.1f}')

    def feed(self, detection, t):
        self.last_t = t
        if self.done or self.cancelled:
            return
        if self.phase_start is None:
            self.phase_start = t
            if self.origin is None:
                self.origin = t
        while not self.done:
            phase = self.phases[self.index]
            end = self.phase_start + phase.lead + phase.duration
            if t < end:
                break
            self._log_phase(self.index, end)
            self.phase_start = end
            if self.single is not None:
                # Redoing one phase only: stop as soon as it is complete.
                if self.index == 0:
                    rested = self.frames[0]
                    self.rest = np.mean(np.asarray(rested), axis=0) if rested else None
                self.done = True
                break
            self.index += 1
            if self.index >= len(self.phases):
                self.done = True
                self.index = len(self.phases) - 1
            elif self.phases[self.index].kind == 'take' and self.rest is None:
                rested = self.frames[0]
                self.rest = np.mean(np.asarray(rested), axis=0) if rested else None
        if self.done:
            self.live = 0.
            return
        phase = self.phases[self.index]
        stats = self.stats[self.index]
        stats.total += 1
        if stats.first_t is None:
            stats.first_t = t
        stats.last_t = t
        in_lead = t - self.phase_start < phase.lead
        if in_lead:
            stats.lead += 1
        vector = self._valid_vector(detection, stats)
        self.visible = vector is not None
        if vector is None:
            self.live = 0.
            return
        if self.rest is not None and phase.kind == 'take' and self.rest.shape == vector.shape:
            self.live = float(np.clip(_dist(vector, self.rest) / (2 * MIN_MOVEMENT[self.mode]), 0., 1.))
        else:
            self.live = 0.
        if not in_lead:
            self.frames[self.index].append(vector)
            stats.kept += 1

    def redo(self, phase_index):
        """Throw away one phase (0 = rest sample, 1..3 = takes) and record just that one again."""
        self.frames[phase_index] = []
        self.stats[phase_index] = PhaseStats()
        self.index = phase_index
        self.phase_start = None
        self.single = phase_index
        self.live = 0.
        self.visible = None
        self.done = False
        debug(f'redo {self._name(phase_index)} only')

    def cancel(self):
        self.cancelled = True

    def progress(self):
        phase = self.phases[self.index]
        info = {'done': self.done, 'cancelled': self.cancelled, 'kind': phase.kind, 'take': phase.take,
                'takes': TAKES, 'live': self.live, 'visible': self.visible,
                'prompt': 'Relax and stay still' if phase.kind == 'rest' else f'Make your movement ({phase.take} of {TAKES})'}
        if self.done:
            info.update(phase='done', seconds_left=0., count=0)
            return info
        elapsed = 0. if self.phase_start is None or self.last_t is None else max(0., self.last_t - self.phase_start)
        if elapsed < phase.lead:
            left = phase.lead - elapsed
            info.update(phase='lead', seconds_left=left, count=int(math.ceil(left)))
        else:
            left = max(0., phase.lead + phase.duration - elapsed)
            info.update(phase='record', seconds_left=left, count=0)
        return info

    def finish(self):
        """RecordingResult once all takes are recorded, otherwise None."""
        if not self.done:
            return None
        return analyse_takes(self.mode, self.frames[0], self.frames[1:], self.existing)


class CustomGestureMatcher:
    """Scores the live feature vector against every taught gesture of the active mode."""

    def __init__(self, gestures):
        self.items = {}
        for name, gesture in gestures.items():
            rest = np.asarray(gesture['rest'], dtype=float)
            templates = np.asarray(gesture['templates'], dtype=float)
            self.items[name] = (rest, templates, float(gesture['threshold']))

    def __bool__(self):
        return bool(self.items)

    def scores(self, features):
        if features is None:
            return {}
        features = np.asarray(features, dtype=float)
        return {CUSTOM_PREFIX + name: score_vector(features, rest, templates)
                for name, (rest, templates, _) in self.items.items() if features.shape == rest.shape}

    def thresholds(self):
        return {CUSTOM_PREFIX + name: threshold for name, (_, _, threshold) in self.items.items()}
