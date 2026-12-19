"""Versioned MOVA settings, independent of legacy GameFace profiles."""
import copy
import json
import math
import re
from pathlib import Path

FACE = {
    'jawOpen': 'left_click', 'browInnerUp': 'right_click',
    'mouthPucker': 'drag', 'mouthSmileLeft': 'scroll_up',
    'mouthSmileRight': 'scroll_down', 'eyeBlinkLeft': 'disabled',
    'eyeBlinkRight': 'disabled', 'mouthRollLower': 'pause',
}
HAND = {
    'index_pinch': 'left_click', 'middle_pinch': 'right_click',
    'ring_pinch': 'double_click', 'pinky_pinch': 'disabled',
    'open_palm': 'pause', 'closed_fist': 'drag',
}
ACTIONS = ['disabled', 'left_click', 'right_click', 'double_click', 'middle_click',
           'scroll_up', 'scroll_down', 'drag', 'pause', 'recenter',
           'keyboard', 'switch_apps']
DEFAULT = {
    'schema_version': 1, 'active_mode': 'face', 'camera_id': 0,
    'dwell_enabled': False, 'dwell_seconds': 1.6,
    'sensitivity': 1.2, 'threshold': 0.65, 'hold_ms': 250,
    'cooldown_ms': 550, 'mirror': True,
    'face': {'bindings': FACE}, 'hand': {'bindings': HAND},
    # gesture_key -> {rest, max, threshold, floor, status}; status is strong, weak or unavailable
    'calibration': {'face': {}, 'hand': {}},
    # name -> {templates: [[...], ...], rest: [...], threshold}
    'custom_gestures': {'face': {}, 'hand': {}},
    'calibrated_at': {'face': '', 'hand': ''},
    'adaptive_enabled': True,
    'beyond_cursor_completed': False,
    'spotlight_enabled': True,
    'spotlight_size': 44,
    'spotlight_color': 'Teal',
    'dwell_feedback_enabled': True,
    'dwell_indicator_size': 54,
    'dwell_indicator_color': 'Amber',
    'break_reminders_enabled': False,
    'break_interval_minutes': 20,
}

MODES = ('face', 'hand')
MAX_CUSTOM = 5
CUSTOM_PREFIX = 'custom:'
CAL_STATUSES = ('strong', 'weak', 'unavailable')
THRESHOLD_MIN, THRESHOLD_MAX = .05, .95
_NAME_RE = re.compile(r'^[A-Za-z0-9 _-]{1,20}$')


def valid_custom_name(name):
    return (isinstance(name, str) and name == name.strip() and bool(_NAME_RE.match(name))
            and any(c not in ' ' for c in name))


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('not a finite number')
    return float(value)


def _number_list(value):
    if not isinstance(value, list) or not value:
        raise ValueError('not a list')
    return [_number(v) for v in value]


def _clamp_threshold(value):
    return min(THRESHOLD_MAX, max(THRESHOLD_MIN, float(value)))


def _clean_calibration_entry(entry):
    rest, top = _number(entry['rest']), _number(entry['max'])
    status = entry['status']
    if status not in CAL_STATUSES:
        raise ValueError('bad status')
    threshold = _clamp_threshold(_number(entry['threshold']))
    floor = entry.get('floor')
    floor = _clamp_threshold(_number(floor)) if floor is not None else _clamp_threshold(rest + .35 * (top - rest))
    clean = {'rest': rest, 'max': top, 'threshold': threshold, 'floor': min(floor, threshold), 'status': status}
    if entry.get('adapted') is True:
        clean['adapted'] = True
    others = entry.get('crosstalk')
    if isinstance(others, list):
        clean['crosstalk'] = [t for t in others if isinstance(t, str)]
    return clean


def _clean_custom_entry(name, entry):
    if not valid_custom_name(name) or not isinstance(entry, dict):
        raise ValueError('bad custom gesture')
    rest = _number_list(entry['rest'])
    templates = entry['templates']
    if not isinstance(templates, list) or not templates:
        raise ValueError('no templates')
    templates = [_number_list(t) for t in templates]
    if any(len(t) != len(rest) for t in templates):
        raise ValueError('size mismatch')
    return {'templates': templates, 'rest': rest,
            'threshold': _clamp_threshold(_number(entry['threshold']))}


class Config:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(__file__).resolve().parent.parent / 'configs' / 'mova.json'
        self.data = copy.deepcopy(DEFAULT)
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding='utf8'))
                for key in DEFAULT:
                    if key in loaded:
                        if key in ('face', 'hand') and isinstance(loaded[key], dict):
                            bindings = loaded[key].get('bindings', {})
                            if isinstance(bindings, dict):
                                self.data[key]['bindings'].update(bindings)
                        elif key in ('calibration', 'custom_gestures', 'calibrated_at'):
                            if isinstance(loaded[key], dict):
                                for mode in MODES:
                                    if mode in loaded[key]:
                                        self.data[key][mode] = loaded[key][mode]
                        else:
                            self.data[key] = loaded[key]
            except (ValueError, OSError, TypeError, AttributeError):
                pass
        self.validate()

    def _validate_adaptive(self):
        if not isinstance(self.data.get('adaptive_enabled'), bool):
            self.data['adaptive_enabled'] = DEFAULT['adaptive_enabled']

        for key in ('calibration', 'custom_gestures', 'calibrated_at'):
            if not isinstance(self.data.get(key), dict):
                self.data[key] = copy.deepcopy(DEFAULT[key])

        for mode in MODES:
            if not isinstance(self.data.get(mode), dict):
                self.data[mode] = copy.deepcopy(DEFAULT[mode])
            if not isinstance(self.data[mode].get('bindings'), dict):
                self.data[mode]['bindings'] = copy.deepcopy(DEFAULT[mode]['bindings'])

            if not isinstance(self.data['calibration'].get(mode), dict):
                self.data['calibration'][mode] = {}

            if not isinstance(self.data['custom_gestures'].get(mode), dict):
                self.data['custom_gestures'][mode] = {}

            if not isinstance(self.data['calibrated_at'].get(mode), str):
                self.data['calibrated_at'][mode] = ''

            clean_calibration = {}
            for name, entry in self.data['calibration'][mode].items():
                if not isinstance(name, str) or not isinstance(entry, dict):
                    continue
                try:
                    clean_calibration[name] = _clean_calibration_entry(entry)
                except (KeyError, TypeError, ValueError):
                    continue
            self.data['calibration'][mode] = clean_calibration

            clean_custom = {}
            for name, entry in self.data['custom_gestures'][mode].items():
                if len(clean_custom) >= MAX_CUSTOM:
                    break
                try:
                    clean_custom[name] = _clean_custom_entry(name, entry)
                except (KeyError, TypeError, ValueError):
                    continue
            self.data['custom_gestures'][mode] = clean_custom

            bindings = self.data[mode]['bindings']
            for name in list(bindings):
                if name.startswith(CUSTOM_PREFIX) and name[len(CUSTOM_PREFIX):] not in clean_custom:
                    bindings[name] = 'disabled'

    def validate(self):
        self._validate_adaptive()

        if self.data.get('active_mode') not in MODES:
            self.data['active_mode'] = DEFAULT['active_mode']

        if not isinstance(self.data.get('beyond_cursor_completed'), bool):
            self.data['beyond_cursor_completed'] = DEFAULT['beyond_cursor_completed']

        for key in ('spotlight_enabled', 'dwell_feedback_enabled', 'break_reminders_enabled'):
            if not isinstance(self.data.get(key), bool):
                self.data[key] = DEFAULT[key]

        if isinstance(self.data.get('spotlight_size'), bool):
            self.data['spotlight_size'] = DEFAULT['spotlight_size']
        try:
            self.data['spotlight_size'] = min(120, max(18, int(self.data['spotlight_size'])))
        except (TypeError, ValueError):
            self.data['spotlight_size'] = DEFAULT['spotlight_size']

        if isinstance(self.data.get('dwell_indicator_size'), bool):
            self.data['dwell_indicator_size'] = DEFAULT['dwell_indicator_size']
        try:
            self.data['dwell_indicator_size'] = min(140, max(24, int(self.data['dwell_indicator_size'])))
        except (TypeError, ValueError):
            self.data['dwell_indicator_size'] = DEFAULT['dwell_indicator_size']

        if self.data.get('spotlight_color') not in ('Rust', 'Amber', 'Teal', 'Ivory'):
            self.data['spotlight_color'] = DEFAULT['spotlight_color']
        if self.data.get('dwell_indicator_color') not in ('Rust', 'Amber', 'Teal', 'Ivory'):
            self.data['dwell_indicator_color'] = DEFAULT['dwell_indicator_color']

        if isinstance(self.data.get('break_interval_minutes'), bool):
            self.data['break_interval_minutes'] = DEFAULT['break_interval_minutes']
        if self.data.get('break_interval_minutes') not in (15, 20, 30, 45, 60):
            self.data['break_interval_minutes'] = DEFAULT['break_interval_minutes']

        camera_id = self.data.get('camera_id')
        if isinstance(camera_id, bool) or not isinstance(camera_id, int) or camera_id < 0:
            self.data['camera_id'] = DEFAULT['camera_id']

        for key in ('dwell_enabled', 'mirror'):
            if not isinstance(self.data.get(key), bool):
                self.data[key] = DEFAULT[key]

        for mode in MODES:
            if not isinstance(self.data.get(mode), dict):
                self.data[mode] = copy.deepcopy(DEFAULT[mode])
            if not isinstance(self.data[mode].get('bindings'), dict):
                self.data[mode]['bindings'] = copy.deepcopy(DEFAULT[mode]['bindings'])

            bindings = self.data[mode]['bindings']
            for name, action in list(bindings.items()):
                if action not in ACTIONS:
                    bindings[name] = 'disabled'

            if 'pause' not in bindings.values():
                calibration = self.data['calibration'][mode]
                usable = [name for name, entry in calibration.items()
                          if entry.get('status') in ('strong', 'weak') and name in bindings]
                
                fallback = next((name for name in usable if bindings[name] == 'disabled'), None)
                if fallback:
                    bindings[fallback] = 'pause'
                    
                elif not calibration:
                    fallback = 'mouthRollLower' if mode == 'face' else 'open_palm'
                    bindings[fallback] = 'pause'

        for key, minimum, maximum in (
            ('threshold', .15, .95),
            ('sensitivity', .1, 4),
            ('dwell_seconds', .6, 5)
        ):
            try:
                value = _number(self.data.get(key))
                self.data[key] = min(maximum, max(minimum, value))
            except (ValueError, TypeError):
                self.data[key] = DEFAULT[key]

        for key in ('hold_ms', 'cooldown_ms'):
            value = self.data.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                self.data[key] = DEFAULT[key]

    def calibrated_thresholds(self, mode):
        """Per-gesture thresholds and floors; unavailable gestures keep the global threshold."""
        thresholds, floors = {}, {}
        for gesture, entry in self.data['calibration'][mode].items():
            if entry['status'] != 'unavailable':
                thresholds[gesture] = entry['threshold']
                floors[gesture] = entry['floor']
        return thresholds, floors

    def delete_custom_gesture(self, mode, name):
        """Remove a custom gesture and its binding; returns True if it was bound to an action."""
        self.data['custom_gestures'][mode].pop(name, None)
        key = CUSTOM_PREFIX + name
        was_bound = self.data[mode]['bindings'].pop(key, 'disabled') != 'disabled'
        self.save()
        return was_bound

    def save(self):
        self.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        target = self.path.with_suffix('.tmp')
        target.write_text(json.dumps(self.data, indent=2), encoding='utf8')
        target.replace(self.path)
