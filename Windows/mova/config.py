"""Versioned MOVA settings, independent of legacy GameFace profiles."""
import copy
import json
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
}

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
                            self.data[key]['bindings'].update(loaded[key].get('bindings', {}))
                        else:
                            self.data[key] = loaded[key]
            except (ValueError, OSError, TypeError):
                pass
        self.validate()

    def validate(self):
        self.data['active_mode'] = self.data['active_mode'] if self.data['active_mode'] in ('face', 'hand') else 'face'
        for mode in ('face', 'hand'):
            bindings = self.data[mode]['bindings']
            for name, action in list(bindings.items()):
                if action not in ACTIONS:
                    bindings[name] = 'disabled'
            # Always leave an in-camera way to resume.
            if 'pause' not in bindings.values():
                fallback = 'mouthRollLower' if mode == 'face' else 'open_palm'
                bindings[fallback] = 'pause'
        self.data['threshold'] = min(.95, max(.15, float(self.data['threshold'])))
        self.data['sensitivity'] = min(4, max(.1, float(self.data['sensitivity'])))
        self.data['dwell_seconds'] = min(5, max(.6, float(self.data['dwell_seconds'])))

    def save(self):
        self.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        target = self.path.with_suffix('.tmp')
        target.write_text(json.dumps(self.data, indent=2), encoding='utf8')
        target.replace(self.path)
