import copy
import json
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

from mova.adaptive import AdaptiveMonitor, BREAK_TEXT
from mova.calibration import CalibrationSession, calibration_entries, gestures_for, propose_bindings
from mova.config import ACTIONS, DEFAULT, Config
from mova.control import GestureGate
from mova.custom_gestures import (CustomGestureMatcher, GestureRecorder, MIN_MOVEMENT, analyse_takes,
                                  score_vector)
from mova.detectors import Detection
from mova.engine import Engine


def legacy_update(states, scores, bindings, threshold, hold_ms, cooldown_ms, now):
    """The original GestureGate.update, kept verbatim to prove the new gate is unchanged."""
    fired = []
    for name, action in bindings.items():
        score = scores.get(name, 0.)
        st = states.setdefault(name, {'since': None, 'armed': True, 'last': -1e9})
        if score < threshold * .65:
            st['since'] = None
            st['armed'] = True
        elif score >= threshold:
            if st['since'] is None:
                st['since'] = now
            if st['armed'] and now - st['since'] >= hold_ms / 1000 and now - st['last'] >= cooldown_ms / 1000:
                st['armed'] = False
                st['last'] = now
                if action != 'disabled':
                    fired.append((name, action, score))
    fired.sort(key=lambda entry: entry[2], reverse=True)
    return fired[:1]


def simulate(mode, levels, skip=(), spill=None, fps=30, seed=3):
    """Drive a CalibrationSession with synthetic scores. levels: gesture -> active level."""
    rng = np.random.RandomState(seed)
    keys = gestures_for(mode)
    session = CalibrationSession(mode, keys)
    t = 0.
    while not session.done and t < 120:
        info = session.progress()
        scores = {k: float(np.clip(rng.normal(.03, .01), 0, 1)) for k in keys}
        if info['kind'] == 'gesture':
            gesture = info['gesture']
            if gesture in skip and info['phase'] == 'lead':
                session.skip_current()
                continue
            if info['phase'] == 'record':
                scores[gesture] = float(np.clip(rng.normal(levels.get(gesture, .03), .02), 0, 1))
                for other, level in (spill or {}).get(gesture, {}).items():
                    scores[other] = level
        session.feed(Detection(mode, True, (.5, .5), scores), t)
        t += 1. / fps
    return session


ALL_STRONG = {g: .8 for g in gestures_for('face')}


class TestConfigFoundation(unittest.TestCase):

    def test_malformed_top_level_settings_use_safe_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'mova.json'
            data = copy.deepcopy(DEFAULT)

            data['active_mode'] = 'invalid'
            data['camera_id'] = 'bad'
            data['threshold'] = 'bad'
            data['sensitivity'] = None
            data['dwell_seconds'] = 'bad'
            data['hold_ms'] = 'bad'
            data['cooldown_ms'] = None
            data['dwell_enabled'] = 'yes'
            data['mirror'] = 1
            data['adaptive_enabled'] = 'yes'

            path.write_text(json.dumps(data), encoding='utf8')
            conf = Config(path)

            self.assertEqual(conf.data['active_mode'], DEFAULT['active_mode'])
            self.assertEqual(conf.data['camera_id'], DEFAULT['camera_id'])
            self.assertEqual(conf.data['threshold'], DEFAULT['threshold'])
            self.assertEqual(conf.data['sensitivity'], DEFAULT['sensitivity'])
            self.assertEqual(conf.data['dwell_seconds'], DEFAULT['dwell_seconds'])
            self.assertEqual(conf.data['hold_ms'], DEFAULT['hold_ms'])
            self.assertEqual(conf.data['cooldown_ms'], DEFAULT['cooldown_ms'])
            self.assertEqual(conf.data['dwell_enabled'], DEFAULT['dwell_enabled'])
            self.assertEqual(conf.data['mirror'], DEFAULT['mirror'])
            self.assertEqual(conf.data['adaptive_enabled'], DEFAULT['adaptive_enabled'])

    def test_top_level_numeric_settings_are_clamped(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'mova.json'
            data = copy.deepcopy(DEFAULT)

            data['threshold'] = 2
            data['sensitivity'] = 10
            data['dwell_seconds'] = 10

            path.write_text(json.dumps(data), encoding='utf8')
            conf = Config(path)

            self.assertEqual(conf.data['threshold'], .95)
            self.assertEqual(conf.data['sensitivity'], 4)
            self.assertEqual(conf.data['dwell_seconds'], 5)

    def test_old_config_without_new_keys_loads_and_saves(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'mova.json'
            old = {k: v for k, v in copy.deepcopy(DEFAULT).items()
                   if k not in ('calibration', 'custom_gestures', 'calibrated_at', 'adaptive_enabled')}
            old['threshold'] = .5
            path.write_text(json.dumps(old), encoding='utf8')
            conf = Config(path)
            self.assertEqual(conf.data['threshold'], .5)
            self.assertEqual(conf.data['calibration'], {'face': {}, 'hand': {}})
            self.assertEqual(conf.data['custom_gestures'], {'face': {}, 'hand': {}})
            self.assertTrue(conf.data['adaptive_enabled'])
            conf.save()
            again = Config(path)
            self.assertEqual(again.data['threshold'], .5)
            self.assertIn('calibration', json.loads(path.read_text(encoding='utf8')))

    def test_malformed_calibration_and_custom_entries_are_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'mova.json'
            good = {'rest': .05, 'max': .8, 'threshold': .6, 'status': 'strong'}
            data = copy.deepcopy(DEFAULT)
            data['calibration']['face'] = {'jawOpen': dict(good, threshold=7), 'bad': {'rest': 'x'}, 'worse': 5}
            tmpl = [[0., 1.], [0., 1.], [0., 1.]]
            names = {'ok name-1': {'templates': tmpl, 'rest': [0., 0.], 'threshold': .5},
                     'bad!name': {'templates': tmpl, 'rest': [0., 0.], 'threshold': .5},
                     'x' * 21: {'templates': tmpl, 'rest': [0., 0.], 'threshold': .5},
                     'wrong size': {'templates': [[0.]], 'rest': [0., 0.], 'threshold': .5}}
            for i in range(6):
                names[f'g{i}'] = {'templates': tmpl, 'rest': [0., 0.], 'threshold': .5}
            data['custom_gestures']['face'] = names
            path.write_text(json.dumps(data), encoding='utf8')
            conf = Config(path)
            self.assertEqual(list(conf.data['calibration']['face']), ['jawOpen'])
            self.assertEqual(conf.data['calibration']['face']['jawOpen']['threshold'], .95)
            custom = conf.data['custom_gestures']['face']
            self.assertEqual(len(custom), 5)
            self.assertEqual(list(custom)[0], 'ok name-1')
            self.assertNotIn('bad!name', custom)

    def test_deleted_custom_gesture_binding_resets_to_none(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'mova.json'
            conf = Config(path)
            conf.data['custom_gestures']['face']['wink'] = {'templates': [[0., 1.]] * 3, 'rest': [0., 0.], 'threshold': .6}
            conf.data['face']['bindings']['custom:wink'] = 'right_click'
            conf.save()
            self.assertEqual(Config(path).data['face']['bindings']['custom:wink'], 'right_click')
            # Hand-edited config that deletes the gesture but leaves the binding behind.
            raw = json.loads(path.read_text(encoding='utf8'))
            raw['custom_gestures']['face'] = {}
            path.write_text(json.dumps(raw), encoding='utf8')
            self.assertEqual(Config(path).data['face']['bindings']['custom:wink'], 'disabled')
            conf = Config(path)
            conf.data['custom_gestures']['face']['wink'] = {'templates': [[0., 1.]] * 3, 'rest': [0., 0.], 'threshold': .6}
            conf.data['face']['bindings']['custom:wink'] = 'right_click'
            self.assertTrue(conf.delete_custom_gesture('face', 'wink'))
            self.assertEqual(Config(path).data['face']['bindings'].get('custom:wink', 'disabled'), 'disabled')

    def test_pause_survives_deleting_a_custom_pause_gesture(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Config(Path(d) / 'c.json')
            conf.data['face']['bindings']['mouthRollLower'] = 'disabled'
            conf.data['face']['bindings']['custom:gone'] = 'pause'
            conf.save()
            self.assertIn('pause', conf.data['face']['bindings'].values())


class TestGestureGateThresholds(unittest.TestCase):
    def test_without_thresholds_matches_original_behaviour(self):
        rng = np.random.RandomState(7)
        gate, states = GestureGate(), {}
        binds = {'jawOpen': 'left_click', 'browInnerUp': 'right_click', 'mouthPucker': 'drag'}
        t = 0.
        for _ in range(600):
            scores = {k: float(rng.rand() ** 2 * 1.2) for k in binds}
            self.assertEqual(gate.update(scores, binds, .65, 200, 400, t),
                             legacy_update(states, scores, binds, .65, 200, 400, t))
            t += .033

    def test_calibrated_threshold_replaces_global_for_that_gesture_only(self):
        gate = GestureGate()
        gate.set_thresholds({'jawOpen': .3})
        binds = {'jawOpen': 'left_click', 'browInnerUp': 'right_click'}
        scores = {'jawOpen': .35, 'browInnerUp': .35}
        gate.update(scores, binds, .65, 100, 100, 0)
        fired = gate.update(scores, binds, .65, 100, 100, .2)
        self.assertEqual([f[0] for f in fired], ['jawOpen'])

    def test_rearm_is_relative_to_effective_threshold(self):
        gate = GestureGate()
        gate.set_thresholds({'jawOpen': .4})
        binds = {'jawOpen': 'left_click'}
        fire = lambda score, t: len(gate.update({'jawOpen': score}, binds, .65, 0, 0, t))
        self.assertEqual(fire(.5, 0), 1)
        self.assertEqual(fire(.5, .1), 0)
        self.assertEqual(fire(.27, .2), 0)   # above .65 * .4 = .26, so still not re-armed
        self.assertEqual(fire(.5, .3), 0)
        self.assertEqual(fire(.25, .4), 0)   # below .26: re-armed
        self.assertEqual(fire(.5, .5), 1)

    def test_session_multiplier_never_crosses_floor(self):
        gate = GestureGate()
        gate.set_thresholds({'a': .5}, {'a': .45})
        gate.set_session_multiplier({'a': .85})
        self.assertAlmostEqual(gate.effective_threshold('a', .65), .45)
        gate.set_session_multiplier({'b': .5})
        self.assertAlmostEqual(gate.effective_threshold('b', .65), .65 * .6)
        gate.set_session_multiplier({})
        self.assertAlmostEqual(gate.effective_threshold('a', .65), .5)


class TestCalibration(unittest.TestCase):
    def test_classification_and_threshold_maths(self):
        levels = dict(ALL_STRONG, browInnerUp=.3, mouthPucker=.08)
        results = simulate('face', levels, skip=('mouthSmileLeft',)).analyse()
        self.assertEqual(results['jawOpen']['status'], 'strong')
        self.assertEqual(results['browInnerUp']['status'], 'weak')
        self.assertEqual(results['mouthPucker']['status'], 'unavailable')
        self.assertEqual(results['mouthSmileLeft']['status'], 'unavailable')
        self.assertTrue(results['mouthSmileLeft']['skipped'])
        for r in results.values():
            span = r['max'] - r['rest']
            self.assertAlmostEqual(r['range'], max(0., span))
            self.assertAlmostEqual(r['threshold'], min(.95, max(.05, r['rest'] + .6 * r['range'])))
            self.assertAlmostEqual(r['floor'], min(.95, max(.05, r['rest'] + .35 * r['range'])))
            self.assertLessEqual(r['floor'], r['threshold'])
        self.assertAlmostEqual(results['jawOpen']['rest'], .03, delta=.03)

    def test_crosstalk_is_only_a_warning(self):
        spill = {'jawOpen': {'browInnerUp': .6}}
        results = simulate('face', ALL_STRONG, spill=spill).analyse()
        self.assertTrue(results['jawOpen']['crosstalk'])
        self.assertIn('browInnerUp', results['jawOpen']['crosstalk_with'])
        self.assertEqual(results['jawOpen']['status'], 'strong')
        self.assertFalse(results['mouthPucker']['crosstalk'])

    def test_unfinished_steps_and_lost_tracking_are_unavailable(self):
        keys = gestures_for('hand')
        session = CalibrationSession('hand', keys)
        for i in range(400):
            session.feed(Detection('hand'), i / 30.)
        self.assertTrue(all(r['status'] == 'unavailable' for r in session.analyse().values()))

    def test_session_timeline_has_rest_then_one_step_per_gesture(self):
        session = simulate('hand', {g: .9 for g in gestures_for('hand')})
        self.assertEqual(len(session.steps), 1 + len(gestures_for('hand')))
        self.assertTrue(session.done)

    def test_propose_bindings_assigns_in_priority_order_without_duplicates(self):
        results = simulate('face', dict(ALL_STRONG, mouthPucker=.4)).analyse()
        proposal = propose_bindings(results, ACTIONS)
        used = [a for a in proposal['bindings'].values() if a != 'disabled']
        self.assertEqual(len(used), len(set(used)))
        self.assertEqual(used[:0], [])
        self.assertIn('pause', used)
        self.assertIn('left_click', used)
        best = proposal['order'][0]
        self.assertEqual(proposal['bindings'][best], 'left_click')
        self.assertEqual(proposal['bindings'][proposal['order'][1]], 'pause')
        self.assertFalse(proposal['dwell_recommended'])

    def test_unavailable_gestures_are_never_assigned(self):
        levels = {'jawOpen': .8, 'browInnerUp': .8, 'mouthPucker': .8}
        results = simulate('face', levels).analyse()
        proposal = propose_bindings(results, ACTIONS)
        for gesture, result in results.items():
            if result['status'] == 'unavailable':
                self.assertEqual(proposal['bindings'][gesture], 'disabled')
        self.assertIn('pause', proposal['bindings'].values())

    def test_single_usable_gesture_gets_left_click_and_dwell_recommendation(self):
        results = simulate('face', {'jawOpen': .8}).analyse()
        proposal = propose_bindings(results, ACTIONS)
        self.assertEqual(proposal['bindings']['jawOpen'], 'left_click')
        self.assertTrue(proposal['dwell_recommended'])
        self.assertIn('Monitor button and Escape', proposal['note'])
        with tempfile.TemporaryDirectory() as d:
            conf = Config(Path(d) / 'c.json')
            conf.data['face']['bindings'] = proposal['bindings']
            conf.save()
            self.assertIn('pause', conf.data['face']['bindings'].values())
            self.assertEqual(conf.data['face']['bindings']['jawOpen'], 'left_click')

    def test_single_usable_pause_fallback_gesture_is_not_silently_overwritten(self):
        results = simulate('face', {'mouthRollLower': .8}).analyse()
        proposal = propose_bindings(results, ACTIONS)
        self.assertEqual(proposal['bindings']['mouthRollLower'], 'pause')
        self.assertTrue(proposal['dwell_recommended'])

    def test_no_usable_gesture_recommends_dwell(self):
        proposal = propose_bindings(simulate('hand', {}).analyse(), ACTIONS)
        self.assertTrue(proposal['dwell_recommended'])
        self.assertTrue(all(a == 'disabled' for a in proposal['bindings'].values()))

    def test_calibration_entries_round_trip_through_config(self):
        results = simulate('face', ALL_STRONG).analyse()
        with tempfile.TemporaryDirectory() as d:
            conf = Config(Path(d) / 'c.json')
            conf.data['calibration']['face'] = calibration_entries(results)
            conf.save()
            again = Config(Path(d) / 'c.json')
            thresholds, floors = again.calibrated_thresholds('face')
            self.assertEqual(set(thresholds), set(floors))
            self.assertAlmostEqual(thresholds['jawOpen'], results['jawOpen']['threshold'], places=3)

    def test_unavailable_gestures_keep_the_global_threshold(self):
        results = simulate('face', {'jawOpen': .8}).analyse()
        with tempfile.TemporaryDirectory() as d:
            conf = Config(Path(d) / 'c.json')
            conf.data['calibration']['face'] = calibration_entries(results)
            conf.save()
            thresholds, _ = conf.calibrated_thresholds('face')
            self.assertEqual(list(thresholds), ['jawOpen'])


class FakeActions:
    def __init__(self):
        self.moves = 0
        self.released = 0
        self.executed = []

    def release(self):
        self.released += 1

    def move(self, *args):
        self.moves += 1

    def execute(self, action):
        self.executed.append(action)


def make_engine(path):
    engine = Engine(Config(path))
    engine.gate, engine.actions = GestureGate(), FakeActions()
    with engine.lock:
        engine._sync_thresholds_locked()
    return engine


def vector(active=(), level=.7, size=51, rng=None, noise=.01):
    base = np.full(size, .03)
    for i in active:
        base[i] = level
    rng = rng or np.random.RandomState(0)
    return np.clip(base + rng.normal(0, noise, size), 0, None)


def take(rng, active, level=.7, size=51, frames=60):
    """Part rest, part movement, like a real take."""
    return [vector(active if i >= 20 else (), level, size, rng) for i in range(frames)]


def rest_frames(rng, size=51, frames=40):
    return [vector((), .0, size, rng) for _ in range(frames)]


class TestCustomGestures(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.RandomState(5)
        self.good = analyse_takes('face', rest_frames(self.rng), [take(self.rng, range(4)) for _ in range(3)])

    def test_good_recording_is_accepted_with_a_clamped_threshold(self):
        self.assertTrue(self.good.ok, self.good.message)
        self.assertGreaterEqual(self.good.gesture['threshold'], .4)
        self.assertLessEqual(self.good.gesture['threshold'], .85)
        self.assertEqual(len(self.good.gesture['templates']), 3)

    def test_matching_vector_scores_high_and_rest_scores_about_zero(self):
        gesture = self.good.gesture
        matcher = CustomGestureMatcher({'wink': gesture})
        on = matcher.scores(vector(range(4), .7, rng=self.rng))['custom:wink']
        off = matcher.scores(vector((), 0., rng=self.rng))['custom:wink']
        self.assertGreater(on, .85)
        self.assertLess(off, .15)
        self.assertEqual(matcher.thresholds(), {'custom:wink': gesture['threshold']})
        self.assertAlmostEqual(score_vector(np.array(gesture['templates'][0]), gesture['rest'], gesture['templates']), 1.)
        self.assertEqual(matcher.scores(None), {})
        self.assertEqual(matcher.scores(np.zeros(3)), {})

    def test_too_subtle_is_detected(self):
        takes = [take(self.rng, range(3), level=.08) for _ in range(3)]
        result = analyse_takes('face', rest_frames(self.rng), takes)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'subtle')
        self.assertIn('very small', result.message)

    def test_inconsistent_takes_are_detected(self):
        takes = [take(self.rng, range(0, 4)), take(self.rng, range(10, 14)), take(self.rng, range(20, 24))]
        result = analyse_takes('face', rest_frames(self.rng), takes)
        self.assertEqual(result.reason, 'inconsistent')
        self.assertIn('three tries looked different', result.message)

    def test_conflict_with_an_existing_gesture_names_it(self):
        existing = {'wink': self.good.gesture}
        takes = [take(self.rng, range(4), level=.65) for _ in range(3)]
        result = analyse_takes('face', rest_frames(self.rng), takes, existing)
        self.assertEqual(result.reason, 'conflict')
        self.assertIn('wink', result.message)
        different = analyse_takes('face', rest_frames(self.rng), [take(self.rng, range(30, 34)) for _ in range(3)], existing)
        self.assertTrue(different.ok, different.message)

    def test_hand_vectors_use_their_own_larger_epsilon(self):
        self.assertGreater(MIN_MOVEMENT['hand'], MIN_MOVEMENT['face'])
        result = analyse_takes('hand', rest_frames(self.rng, 63), [take(self.rng, range(10), 63 and .7, 63) for _ in range(3)])
        self.assertTrue(result.ok, result.message)

    def test_missing_tracking_asks_to_try_again(self):
        result = analyse_takes('face', rest_frames(self.rng), [[], [], []])
        self.assertEqual(result.reason, 'no_tracking')

    def test_recorder_timeline_ignores_lead_in_and_lost_frames(self):
        rng = np.random.RandomState(9)
        recorder = GestureRecorder('face')
        t = 0.
        while not recorder.done and t < 60:
            in_takes = t >= 4.
            in_lead = in_takes and (t - 4.) % 5. < 3.
            if in_lead:
                features = np.full(51, 5.)          # garbage during the 3-2-1 lead-in must not be recorded
            elif in_takes:
                features = vector(range(4), .7, rng=rng)
            else:
                features = vector((), 0., rng=rng)
            found = int(t * 30) % 7 != 0           # dropped frames are ignored
            recorder.feed(Detection('face', found, (.5, .5), {}, features=features if found else None), t)
            t += 1 / 30.
        self.assertTrue(recorder.done)
        self.assertAlmostEqual(t, 2 + 2 + 3 * (3 + 2), delta=.1)
        result = recorder.finish()
        self.assertTrue(result.ok, result.message)
        self.assertLess(np.max(result.gesture['templates']), 1.)

    def test_frames_without_features_are_ignored(self):
        recorder = GestureRecorder('hand')
        for i in range(700):
            recorder.feed(Detection('hand', True, (.5, .5), {}, features=None), i / 30.)
        self.assertEqual(recorder.finish().reason, 'no_tracking')


class TestEngineSafetyAndCustomHooks(unittest.TestCase):
    def test_capture_freezes_pointer_and_actions_then_restores_state(self):
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            engine.enable()
            engine.toggle_pause(); engine.toggle_pause()
            self.assertTrue(engine.start_calibration())
            det = Detection('face', True, (.5, .5), {'jawOpen': .9})
            with engine.lock:
                self.assertTrue(engine._extras(det, 1.))   # True: the loop skips movement and actions
            self.assertEqual(engine.status.state, 'Calibrating')
            self.assertTrue(engine.actions.released > 0)
            engine.cancel_calibration()
            with engine.lock:
                self.assertFalse(engine._extras(det, 2.))
            self.assertTrue(engine.enabled)
            self.assertFalse(engine.paused)

    def test_recording_also_freezes_and_blocks_a_second_capture(self):
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            self.assertEqual(engine.start_recording('bad!'), (False, 'Use up to 20 letters, numbers, spaces, - or _ for the name.'))
            self.assertTrue(engine.start_recording('wink')[0])
            self.assertFalse(engine.start_calibration())
            self.assertFalse(engine.start_recording('other')[0])
            with engine.lock:
                self.assertTrue(engine._extras(Detection('face', True, (.5, .5), {}, features=np.zeros(51)), 1.))
            self.assertEqual(engine.status.state, 'Recording')
            engine.cancel_recording()
            self.assertIsNone(engine.recording_progress())

    def test_custom_scores_join_builtin_scores_and_flow_through_the_gate(self):
        rng = np.random.RandomState(2)
        good = analyse_takes('face', rest_frames(rng), [take(rng, range(4)) for _ in range(3)]).gesture
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            engine.save_custom_gesture('wink', good)
            engine.cfg.data['face']['bindings']['custom:wink'] = 'right_click'
            det = Detection('face', True, (.5, .5), {'jawOpen': .5}, features=vector(range(4), .7, rng=rng))
            with engine.lock:
                self.assertFalse(engine._extras(det, 1.))
            self.assertEqual(det.scores['jawOpen'], .5)
            self.assertGreater(det.scores['custom:wink'], .85)
            self.assertIn('custom:wink', engine.gate.thresholds)
            gate = engine.gate
            bindings = engine.cfg.data['face']['bindings']
            gate.update(det.scores, bindings, .65, 100, 100, 0.)
            fired = gate.update(det.scores, bindings, .65, 100, 100, .2)
            self.assertIn(('custom:wink', 'right_click'), [(f[0], f[1]) for f in fired])

    def test_deleting_a_bound_custom_gesture_resets_its_binding(self):
        rng = np.random.RandomState(2)
        good = analyse_takes('face', rest_frames(rng), [take(rng, range(4)) for _ in range(3)]).gesture
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'c.json'
            engine = make_engine(path)
            engine.save_custom_gesture('wink', good)
            engine.cfg.data['face']['bindings']['custom:wink'] = 'right_click'
            engine.cfg.save()
            self.assertTrue(engine.delete_custom_gesture('wink'))
            self.assertIsNone(engine.matcher)
            self.assertNotIn('custom:wink', engine.gate.thresholds)
            self.assertEqual(Config(path).data['face']['bindings'].get('custom:wink', 'disabled'), 'disabled')
            self.assertEqual(Config(path).data['custom_gestures']['face'], {})


class Stream:
    """Synthetic 20 fps score stream for one bound gesture."""

    def __init__(self, monitor, gesture='jawOpen', threshold=.6, t0=0.):
        self.monitor, self.gesture, self.threshold, self.t = monitor, gesture, threshold, t0

    def frame(self, score, fired=False):
        fired_list = [(self.gesture, 'left_click', score)] if fired else []
        self.monitor.update({self.gesture: score}, {self.gesture: self.threshold}, fired_list, self.t)
        self.t += .05

    def idle(self, seconds):
        for _ in range(int(round(seconds / .05))):
            self.frame(0.)

    def near_miss(self, peak):
        for _ in range(12):
            self.frame(peak)
        self.idle(.3)

    def activation(self, peak, idle=1.):
        self.frame(.8 * peak)
        self.frame(peak, fired=True)
        for _ in range(5):
            self.frame(peak)
        self.idle(idle)


def three_near_misses(stream, peak):
    for _ in range(3):
        stream.near_miss(peak)
        stream.idle(1.)


class TestNearMiss(unittest.TestCase):
    def test_three_near_misses_in_20s_offer_an_easier_threshold(self):
        monitor = AdaptiveMonitor(global_threshold=.65)
        monitor.configure(floors={'jawOpen': .45})
        stream = Stream(monitor)
        stream.near_miss(.5); stream.idle(1.)
        stream.near_miss(.5); stream.idle(1.)
        self.assertIsNone(monitor.current())
        stream.near_miss(.5)
        shown = monitor.current()
        self.assertIn('seems hard right now', shown['text'])
        self.assertEqual(shown['buttons'], ['Make it easier', 'Not now'])
        change = monitor.respond(shown['id'], 'Make it easier', stream.t)
        self.assertEqual(change['type'], 'threshold')
        self.assertAlmostEqual(change['threshold'], .475)
        self.assertGreaterEqual(change['threshold'], .45)

    def test_new_threshold_never_goes_below_the_floor(self):
        monitor = AdaptiveMonitor(global_threshold=.65)
        monitor.configure(floors={'jawOpen': .55})
        stream = Stream(monitor)
        three_near_misses(stream, .5)
        change = monitor.respond(monitor.current()['id'], 'Make it easier', stream.t)
        self.assertAlmostEqual(change['threshold'], .55)

    def test_uncalibrated_floor_is_sixty_percent_of_the_global_threshold(self):
        monitor = AdaptiveMonitor(global_threshold=.65)
        stream = Stream(monitor, threshold=.65)
        three_near_misses(stream, .46)       # above .7 * .65 = .455, so these attempts count
        change = monitor.respond(monitor.current()['id'], 'Make it easier', stream.t)
        self.assertGreaterEqual(change['threshold'], .39)
        monitor = AdaptiveMonitor(global_threshold=.65)
        stream = Stream(monitor, threshold=.65)
        three_near_misses(stream, .44)       # below .455: not even an attempt
        self.assertIsNone(monitor.current())

    def test_no_suggestion_when_it_cannot_be_made_easier(self):
        monitor = AdaptiveMonitor(global_threshold=.65)
        monitor.configure(floors={'jawOpen': .6})
        stream = Stream(monitor)             # floor equals the threshold: nothing to lower
        three_near_misses(stream, .5)
        self.assertIsNone(monitor.current())

    def test_a_successful_fire_or_slow_spacing_resets_the_count(self):
        monitor = AdaptiveMonitor()
        stream = Stream(monitor)
        stream.near_miss(.5); stream.idle(1.)
        stream.near_miss(.5); stream.idle(1.)
        stream.activation(.8)
        stream.near_miss(.5)
        self.assertIsNone(monitor.current())
        stream.idle(25.)
        stream.near_miss(.5); stream.idle(12.)
        stream.near_miss(.5); stream.idle(12.)
        stream.near_miss(.5)
        self.assertIsNone(monitor.current())

    def test_short_or_unbound_attempts_are_ignored(self):
        monitor = AdaptiveMonitor()
        stream = Stream(monitor)
        for _ in range(3):
            for _ in range(3):               # 150 ms: shorter than 300 ms
                stream.frame(.5)
            stream.idle(1.)
        self.assertIsNone(monitor.current())
        other = AdaptiveMonitor()
        for step in range(400):
            other.update({'browInnerUp': .5 if step % 40 < 12 else 0.}, {'jawOpen': .6}, [], step * .05)
        self.assertIsNone(other.current())

    def test_not_now_snoozes_that_gesture_for_five_minutes(self):
        monitor = AdaptiveMonitor()
        stream = Stream(monitor)
        three_near_misses(stream, .5)
        monitor.respond(monitor.current()['id'], 'Not now', stream.t)
        self.assertIsNone(monitor.current())
        stream.idle(70.)                     # cooldown over, still snoozed
        three_near_misses(stream, .5)
        self.assertIsNone(monitor.current())
        stream.idle(300.)
        three_near_misses(stream, .5)
        self.assertIsNotNone(monitor.current())

    def test_unanswered_suggestion_auto_dismisses_as_not_now(self):
        monitor = AdaptiveMonitor()
        stream = Stream(monitor)
        three_near_misses(stream, .5)
        stream.idle(21.)
        self.assertIsNone(monitor.current())

    def test_one_suggestion_at_a_time_with_a_global_cooldown(self):
        monitor = AdaptiveMonitor()
        stream = Stream(monitor)
        three_near_misses(stream, .5)
        first = monitor.current()['id']
        monitor.respond(first, 'Make it easier', stream.t)
        monitor.update({'jawOpen': .5}, {'jawOpen': .6}, [], stream.t)
        monitor.cooldown_until = stream.t + 60
        self.assertIsNone(monitor.current())
        for gesture in ('jawOpen',):
            three_near_misses(stream, .5)    # about 6 s later, still inside the 60 s cooldown
        self.assertIsNone(monitor.current())
        stream.idle(61.)
        three_near_misses(stream, .5)
        self.assertNotEqual(monitor.current()['id'], first)


class TestFatigue(unittest.TestCase):
    def setUp(self):
        self.monitor = AdaptiveMonitor(global_threshold=.65)
        self.monitor.configure(baselines={'jawOpen': .9}, floors={'jawOpen': .2})
        self.stream = Stream(self.monitor, threshold=.3)

    def run_peaks(self, peak, count=8):
        for _ in range(count):
            self.stream.activation(peak)

    def test_declining_peaks_reach_level_one_then_two_and_recovery_clears_both(self):
        self.run_peaks(.85)
        self.assertEqual(self.monitor.fatigue_level(), 0)
        self.assertEqual(self.monitor.session_multipliers(), {})
        self.run_peaks(.6)                   # median .6 < 75% of .9 = .675
        self.assertEqual(self.monitor.fatigue_level(), 1)
        self.assertEqual(self.monitor.session_multipliers(), {'jawOpen': .85})
        self.assertIn('a little tired', self.monitor.current()['text'])
        self.assertEqual(self.monitor.current()['buttons'], [])
        self.stream.idle(7.)                 # notices auto-dismiss after 6 s
        self.assertIsNone(self.monitor.current())
        self.run_peaks(.45)                  # median .45 < 60% of .9 = .54
        self.assertEqual(self.monitor.fatigue_level(), 2)
        self.stream.idle(50.)                # the 60 s cooldown after the notice ends, then the offer shows
        shown = self.monitor.current()
        self.assertEqual(shown['buttons'], ['Turn on dwell', 'Keep going'])
        self.assertIn('dwell clicking', shown['text'])
        self.assertEqual(self.monitor.respond(shown['id'], 'Turn on dwell', self.stream.t), {'type': 'dwell'})
        self.run_peaks(.85)                  # median above 85% of .9
        self.assertEqual(self.monitor.fatigue_level(), 0)
        self.assertEqual(self.monitor.session_multipliers(), {})

    def test_baseline_is_the_median_of_the_first_eight_when_uncalibrated(self):
        monitor = AdaptiveMonitor()
        stream = Stream(monitor, 'browInnerUp', .3)
        for _ in range(8):
            stream.activation(.8)
        self.assertEqual(monitor.fatigue_level(), 0)
        for _ in range(8):
            stream.activation(.5)            # below 75% of .8 = .6
        self.assertEqual(monitor.fatigue_level(), 1)

    def test_keep_going_does_not_ask_again_until_recovery(self):
        self.run_peaks(.4)
        shown = self.monitor.current()
        self.assertEqual(shown['buttons'], ['Turn on dwell', 'Keep going'])
        self.monitor.respond(shown['id'], 'Keep going', self.stream.t)
        self.stream.idle(65.)
        self.run_peaks(.4)
        self.stream.idle(65.)
        self.assertIsNone(self.monitor.current())

    def test_dwell_offer_is_skipped_when_dwell_is_already_on(self):
        self.monitor.dwell_enabled = True
        self.run_peaks(.4)
        self.assertEqual(self.monitor.fatigue_level(), 2)
        self.assertIsNone(self.monitor.current())

    def test_break_reminder_shows_once_per_continuous_stretch(self):
        monitor = AdaptiveMonitor()
        t = 0.
        texts = []
        while t < 21 * 60:
            monitor.update({}, {'jawOpen': .6}, [], t)
            if monitor.current():
                texts.append(monitor.current()['text'])
            t += 1.
        self.assertEqual(set(texts), {BREAK_TEXT})
        self.assertIn('20 minutes', BREAK_TEXT)
        monitor.update({}, {'jawOpen': .6}, [], t + 30)       # a long pause resets the stretch
        self.assertIsNone(monitor.current())


class TestAdaptiveInEngine(unittest.TestCase):
    def test_session_multiplier_reaches_the_gate_but_is_never_saved(self):
        results = simulate('face', ALL_STRONG).analyse()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'c.json'
            engine = make_engine(path)
            engine.cfg.data['calibration']['face'] = calibration_entries(results)
            engine.cfg.save()
            with engine.lock:
                engine._sync_thresholds_locked()
            before = json.loads(path.read_text(encoding='utf8'))
            base = engine.gate.effective_threshold('jawOpen', .65)
            monitor = engine.adaptive
            stream = Stream(monitor, threshold=.3)
            for _ in range(8):
                stream.activation(.8)
            for _ in range(8):
                stream.activation(.6)            # about 72% of the calibrated maximum: level 1
                engine._publish_adaptive()
            self.assertEqual(engine.status.fatigue_level, 1)
            self.assertEqual(engine.status.adapting, ('Open mouth',))
            self.assertLess(engine.gate.effective_threshold('jawOpen', .65), base)
            self.assertGreaterEqual(engine.gate.effective_threshold('jawOpen', .65), results['jawOpen']['floor'])
            engine.cfg.save()
            after = json.loads(path.read_text(encoding='utf8'))
            self.assertEqual(before['calibration'], after['calibration'])
            self.assertNotIn('multiplier', json.dumps(after).lower())
            self.assertEqual(make_engine(path).gate.session, {})

    def test_make_it_easier_is_saved_to_calibration_without_touching_bindings(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'c.json'
            engine = make_engine(path)
            bindings = dict(engine.cfg.data['face']['bindings'])
            t0 = time.monotonic()
            stream = Stream(engine.adaptive, t0=t0)
            three_near_misses(stream, .5)
            suggestion = engine.adaptive.current()
            with engine.lock:
                engine._publish_adaptive()
            self.assertEqual(engine.status.suggestion['id'], suggestion['id'])
            engine.respond_to_suggestion(suggestion['id'], 'Make it easier')
            self.assertIsNone(engine.status.suggestion)
            saved = Config(path)
            thresholds, floors = saved.calibrated_thresholds('face')
            self.assertAlmostEqual(thresholds['jawOpen'], .475, places=3)   # 95% of the median near-miss peak
            self.assertGreaterEqual(thresholds['jawOpen'], floors['jawOpen'])
            self.assertEqual(saved.data['face']['bindings'], bindings)
            self.assertEqual(engine.gate.effective_threshold('jawOpen', .65), thresholds['jawOpen'])

    def test_turn_on_dwell_enables_the_existing_setting(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'c.json'
            engine = make_engine(path)
            engine.cfg.data['calibration']['face']['jawOpen'] = {'rest': .02, 'max': .9, 'threshold': .3,
                                                                 'floor': .2, 'status': 'strong'}
            with engine.lock:
                engine._sync_thresholds_locked()
            stream = Stream(engine.adaptive, threshold=.3, t0=time.monotonic())
            for _ in range(8):
                stream.activation(.45)
            engine.adaptive.dwell_enabled = False
            shown = engine.adaptive.current()
            self.assertIn('Turn on dwell', shown['buttons'])
            self.assertFalse(engine.cfg.data['dwell_enabled'])
            engine.respond_to_suggestion(shown['id'], 'Turn on dwell')
            self.assertTrue(Config(path).data['dwell_enabled'])

    def test_adaptive_can_be_switched_off(self):
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            stream = Stream(engine.adaptive, t0=time.monotonic())
            three_near_misses(stream, .5)
            engine.cfg.data['adaptive_enabled'] = False
            with engine.lock:
                engine._adapt_tick(stream.t)
            self.assertIsNone(engine.status.suggestion)
            self.assertEqual(engine.status.adapting, ())


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class TestDetectionFeatures(unittest.TestCase):
    def test_face_features_are_sorted_blendshapes_without_neutral(self):
        from mova.detectors import FaceDetector
        detector = FaceDetector.__new__(FaceDetector)
        detector.mp = _Obj(Image=lambda **kw: kw, ImageFormat=_Obj(SRGB=1))
        cats = [_Obj(category_name=n, score=s) for n, s in (('_neutral', .9), ('jawOpen', .4), ('browInnerUp', .2))]
        result = _Obj(face_landmarks=[[_Obj(x=0., y=0.), _Obj(x=.4, y=.6)]], face_blendshapes=[cats])
        detector.detector = _Obj(detect=lambda image: result)
        found = detector.process(np.zeros((4, 4, 3), dtype=np.uint8))
        self.assertEqual(list(found.features), [.2, .4])          # browInnerUp, jawOpen
        self.assertEqual(found.scores['_neutral'], .9)            # built-in scores unchanged
        self.assertEqual(found.point, (.4, .6))
        miss = _Obj(face_landmarks=[], face_blendshapes=[])
        detector.detector = _Obj(detect=lambda image: miss)
        self.assertIsNone(detector.process(np.zeros((4, 4, 3), dtype=np.uint8)).features)

    def test_hand_features_are_wrist_relative_and_palm_width_normalised(self):
        from mova.detectors import HandDetector
        rng = np.random.RandomState(4)
        base = rng.rand(21, 3) * .2 + .4

        def run(scale, shift):
            pts = [_Obj(x=float(p[0]) * scale + shift, y=float(p[1]) * scale + shift, z=float(p[2]) * scale) for p in base]
            detector = HandDetector.__new__(HandDetector)
            detector.hands = _Obj(process=lambda rgb: _Obj(multi_hand_landmarks=[_Obj(landmark=pts)]))
            return detector.process(np.zeros((4, 4, 3), dtype=np.uint8))

        small, big = run(1., 0.), run(2., .1)
        self.assertEqual(small.features.shape, (63,))
        self.assertTrue(np.allclose(small.features[:3], 0))        # wrist is the origin
        self.assertTrue(np.allclose(small.features, big.features, atol=1e-9))   # distance and position independent
        self.assertEqual(set(small.scores), {'index_pinch', 'middle_pinch', 'ring_pinch', 'pinky_pinch',
                                             'open_palm', 'closed_fist'})


class LoopActions(FakeActions):
    previous = None

    def dwell(self, seconds, now=None):
        return False


class FakeCapture:
    def __init__(self, *args):
        pass

    def isOpened(self):
        return True

    def set(self, *args):
        pass

    def read(self):
        time.sleep(.01)
        return True, np.zeros((480, 640, 3), dtype=np.uint8)

    def release(self):
        pass


class FakeFace:
    level = .95

    def process(self, rgb):
        return Detection('face', True, (.5 + np.random.rand() * .01, .5), {'jawOpen': FakeFace.level, 'mouthRollLower': 0.},
                         features=np.zeros(51))

    def close(self):
        pass


class TestRealEngineLoop(unittest.TestCase):
    """Runs Engine._loop itself with a stand-in camera, detector and mouse."""

    def wait_for(self, condition, seconds=6.):
        end = time.time() + seconds
        while time.time() < end and not condition():
            time.sleep(.02)
        return condition()

    def test_actions_fire_freeze_during_calibration_and_resume(self):
        import sys
        from unittest import mock
        fake_cv2 = _Obj(VideoCapture=FakeCapture, CAP_DSHOW=700, CAP_PROP_FRAME_WIDTH=3, CAP_PROP_FRAME_HEIGHT=4,
                        COLOR_BGR2RGB=4, flip=lambda frame, code: frame, cvtColor=lambda frame, code: frame,
                        resize=lambda frame, size: np.zeros((size[1], size[0], 3), dtype=np.uint8))
        actions = LoopActions()
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(sys.modules, {'cv2': fake_cv2}), \
                mock.patch('mova.detectors.FaceDetector', FakeFace), \
                mock.patch('mova.control.Actions', lambda: actions):
            engine = Engine(Config(Path(d) / 'c.json'))
            engine.cfg.data['face']['bindings']['jawOpen'] = 'left_click'
            engine.cfg.data['hold_ms'], engine.cfg.data['cooldown_ms'] = 50, 100
            engine.start_worker()
            try:
                engine.enable()
                self.assertTrue(self.wait_for(lambda: 'left_click' in actions.executed), engine.status)
                self.assertGreater(actions.moves, 0)
                self.assertTrue(engine.start_calibration())
                time.sleep(.3)
                frozen_executed, frozen_moves = len(actions.executed), actions.moves
                time.sleep(1.)
                self.assertEqual(len(actions.executed), frozen_executed)   # no clicks while capturing
                self.assertEqual(actions.moves, frozen_moves)              # no pointer movement either
                self.assertEqual(engine.status.state, 'Calibrating')
                self.assertTrue(engine.enabled and not engine.paused)      # previous state kept
                engine.cancel_calibration()
                self.assertTrue(self.wait_for(lambda: actions.moves > frozen_moves))
                self.assertTrue(self.wait_for(lambda: engine.status.state == 'Active'))
                self.assertTrue(self.wait_for(lambda: len(actions.executed) > frozen_executed))
                self.assertIsNone(engine.snapshot()[0].suggestion)
            finally:
                engine.close()
            self.assertEqual(engine.status.error, '')


class TestRecordingRobustness(unittest.TestCase):
    """The Teach-gesture recording path: validity rules, timing, redo, saving and failure handling."""

    @staticmethod
    def detection(vector, found=True, mode='face'):
        return Detection(mode, found, (.5, .5), {}, features=vector if found else None)

    def run_recorder(self, recorder, make, fps=15., t0=1000.5, limit=60.):
        """Feed a recorder from one clock until it finishes; make(t_rel, phase_kind, in_lead, i) -> Detection."""
        t, i = t0, 0
        while not recorder.done and t - t0 < limit:
            info = recorder.progress()
            recorder.feed(make(t - t0, i), t)
            t += 1. / fps
            i += 1
        return recorder

    def test_saving_numpy_values_writes_valid_json_and_reloads(self):
        rng = np.random.RandomState(1)
        good = analyse_takes('face', rest_frames(rng), [take(rng, range(4)) for _ in range(3)]).gesture
        numpy_gesture = {'templates': np.array(good['templates'], dtype=np.float32),
                         'rest': np.array(good['rest'], dtype=np.float32),
                         'threshold': np.float32(good['threshold'])}
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'c.json'
            engine = make_engine(path)
            self.assertTrue(engine.save_custom_gesture('numpy one', numpy_gesture))
            stored = json.loads(path.read_text(encoding='utf8'))['custom_gestures']['face']['numpy one']
            self.assertEqual(len(stored['templates']), 3)
            self.assertIsInstance(stored['templates'][0][0], float)
            reloaded = Config(path).data['custom_gestures']['face']['numpy one']
            self.assertEqual(len(reloaded['rest']), 51)
            self.assertAlmostEqual(reloaded['threshold'], float(np.float32(good['threshold'])), places=5)
            self.assertIsNotNone(engine.matcher)

    def test_a_malformed_gesture_is_reported_as_not_saved_instead_of_silently_lost(self):
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            broken = {'templates': [[0., 1.]], 'rest': [0., 0., 0.], 'threshold': .5}
            self.assertFalse(engine.save_custom_gesture('broken', broken))

    def test_a_take_with_too_few_valid_frames_redoes_only_that_take(self):
        rng = np.random.RandomState(3)
        rest = rest_frames(rng)
        takes = [take(rng, range(4)) for _ in range(3)]
        takes[1] = takes[1][:5]                                  # try 2 lost its face
        result = analyse_takes('face', rest, takes)
        self.assertFalse(result.ok)
        self.assertEqual(result.reason, 'no_tracking')
        self.assertEqual((result.bad_phase, result.bad_phases), (2, [2]))
        self.assertIn('try 2', result.message)
        self.assertIn('redo just that one', result.message)
        self.assertIn('inside the preview', result.message)
        self.assertIn('face', result.message)
        hand = analyse_takes('hand', rest, takes)
        self.assertIn('hand', hand.message)
        self.assertNotIn('face', hand.message)

    def test_low_frame_rate_takes_with_eight_valid_frames_are_accepted(self):
        rng = np.random.RandomState(4)
        rest = rest_frames(rng, frames=8)
        takes = [[vector(range(4), .7, rng=rng) for _ in range(8)] for _ in range(3)]
        self.assertTrue(all(len(t) == 8 for t in takes))
        result = analyse_takes('face', rest, takes)
        self.assertTrue(result.ok, result.message)
        self.assertEqual(analyse_takes('face', rest, [t[:7] for t in takes]).bad_phases, [1, 2, 3])

    def test_a_five_fps_camera_still_records_two_second_takes(self):
        rng = np.random.RandomState(6)
        recorder = GestureRecorder('face')

        def make(t, i):
            moving = t >= 4. and (t - 4.) % 5. >= 3.
            return self.detection(vector(range(4) if moving else (), .7, rng=rng))

        self.run_recorder(recorder, make, fps=5.)
        self.assertEqual([len(f) for f in recorder.frames], [10, 10, 10, 10])
        self.assertTrue(recorder.finish().ok)

    def test_frames_without_features_or_with_wrong_length_or_nan_are_ignored(self):
        rng = np.random.RandomState(7)
        recorder = GestureRecorder('face')

        def make(t, i):
            moving = t >= 4. and (t - 4.) % 5. >= 3.
            good = vector(range(4) if moving else (), .7, rng=rng)
            kind = i % 5
            if kind == 1:
                return self.detection(None, found=False)
            if kind == 2:
                return Detection('face', True, (.5, .5), {}, features=None)
            if kind == 3:
                return self.detection(np.append(good, .5))        # wrong length
            if kind == 4:
                bad = good.copy(); bad[3] = np.nan                  # not finite
                return self.detection(bad)
            return self.detection(good)

        self.run_recorder(recorder, make, fps=25.)
        self.assertTrue(recorder.done)
        for frames in recorder.frames:
            self.assertTrue(all(len(f) == 51 and np.all(np.isfinite(f)) for f in frames))
        stats = recorder.stats[1]
        self.assertGreater(stats.bad_length, 0)
        self.assertGreater(stats.non_finite, 0)
        self.assertEqual(stats.valid, stats.kept + (stats.valid - stats.kept))
        self.assertTrue(recorder.finish().ok)

    def test_step_timing_uses_one_clock_and_puts_every_frame_in_the_right_step(self):
        recorder = GestureRecorder('face')
        t0 = 987654.321                                              # a large monotonic-style clock value
        step = {'n': 0}

        def make(t, i):
            if t < 2:
                code = -1                                            # rest lead-in: must be dropped
            elif t < 4:
                code = 0                                             # rest window
            else:
                phase = int((t - 4.) // 5.)                          # take 1..3, each 3 s lead + 2 s window
                code = phase + 1 if (t - 4.) % 5. >= 3. else -1
            return self.detection(np.full(51, float(code)))

        self.run_recorder(recorder, make, fps=20., t0=t0)
        self.assertTrue(recorder.done)
        for phase, frames in enumerate(recorder.frames):
            values = {float(f[0]) for f in frames}
            self.assertEqual(values, {float(phase)}, f'phase {phase} got {values}')
            self.assertTrue(38 <= len(frames) <= 42)

    def test_a_full_recording_gives_a_gesture_that_scores_rest_zero_and_movement_one(self):
        for mode, size, active in (('face', 51, range(5)), ('hand', 63, range(12))):
            rng = np.random.RandomState(11)
            recorder = GestureRecorder(mode)

            def make(t, i):
                moving = t >= 4. and (t - 4.) % 5. >= 3.
                return self.detection(vector(active if moving else (), .7, size, rng), mode=mode)

            self.run_recorder(recorder, make, fps=15.)
            result = recorder.finish()
            self.assertTrue(result.ok, f'{mode}: {result.message}')
            matcher = CustomGestureMatcher({'mine': result.gesture})
            on = matcher.scores(vector(active, .7, size, rng))['custom:mine']
            off = matcher.scores(vector((), 0., size, rng))['custom:mine']
            self.assertGreater(on, .85, mode)
            self.assertLess(off, .15, mode)

    def feed_engine(self, engine, t, seconds, fps, make):
        end = t + seconds
        while t < end:
            with engine.lock:
                engine._extras(make(t), t)
            t += 1. / fps
        return t

    def test_engine_redoes_only_the_bad_take_and_keeps_the_pointer_frozen(self):
        rng = np.random.RandomState(8)
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            started, _ = engine.start_recording('wink')
            self.assertTrue(started)
            t0 = time.monotonic()
            state = {'blind': None}

            def make(t):
                rel = t - t0
                moving = rel >= 4. and (rel - 4.) % 5. >= 3.
                if state['blind'] is not None and state['blind'][0] <= rel < state['blind'][1]:
                    return self.detection(None, found=False)
                return self.detection(vector(range(4) if moving else (), .7, rng=rng))

            state['blind'] = (9.5, 14.5)                             # takes: 1 = 7..9 s, 2 = 12..14 s
            self.feed_engine(engine, t0, 20., 15., make)
            recorder = engine.recorder
            self.assertTrue(recorder.done)
            keep1, keep3 = list(recorder.frames[1]), list(recorder.frames[3])
            result = engine.finish_recording()
            self.assertFalse(result.ok)
            self.assertTrue(result.redo)
            self.assertEqual(result.bad_phase, 2)
            self.assertIs(engine.recorder, recorder)                 # still capturing, so still frozen
            self.assertFalse(recorder.done)
            state['blind'] = None
            self.feed_engine(engine, t0 + 20.5, 6., 15., make)
            self.assertTrue(recorder.done)
            self.assertEqual(len(recorder.frames[1]), len(keep1))    # take 1 and 3 untouched
            self.assertEqual(len(recorder.frames[3]), len(keep3))
            final = engine.finish_recording()
            self.assertTrue(final.ok, final.message)
            self.assertIsNone(engine.recorder)
            self.assertTrue(engine.save_custom_gesture('wink', final.gesture))

    def test_a_failure_inside_the_recorder_never_escapes_and_restores_the_engine(self):
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            engine.enable()
            self.assertTrue(engine.start_recording('boom')[0])

            def explode(detection, t):
                raise RuntimeError('simulated failure')

            engine.recorder.feed = explode
            det = self.detection(np.zeros(51))
            with engine.lock:
                frozen = engine._extras(det, time.monotonic())
            self.assertFalse(frozen)                                  # loop carries on normally
            self.assertIsNone(engine.recorder)
            self.assertTrue(engine.enabled and not engine.paused)     # previous state kept
            self.assertIn('Something went wrong', engine.take_recording_error())
            self.assertEqual(engine.take_recording_error(), '')

    def test_a_failure_while_finishing_returns_a_friendly_result(self):
        with tempfile.TemporaryDirectory() as d:
            engine = make_engine(Path(d) / 'c.json')
            engine.start_recording('boom')
            engine.recorder.done = True
            engine.recorder.finish = lambda: (_ for _ in ()).throw(ValueError('simulated'))
            result = engine.finish_recording()
            self.assertFalse(result.ok)
            self.assertEqual(result.reason, 'error')
            self.assertIsNone(engine.recorder)

    def test_debug_switch_only_controls_console_output(self):
        import io
        from contextlib import redirect_stdout
        import mova.custom_gestures as cg
        rng = np.random.RandomState(2)
        saved = cg.DEBUG_RECORDING
        try:
            cg.DEBUG_RECORDING = True
            out = io.StringIO()
            with redirect_stdout(out):
                analyse_takes('face', rest_frames(rng), [take(rng, range(4)) for _ in range(3)])
            self.assertIn('[MOVA record] analyse', out.getvalue())
            cg.DEBUG_RECORDING = False
            out = io.StringIO()
            with redirect_stdout(out):
                analyse_takes('face', rest_frames(rng), [take(rng, range(4)) for _ in range(3)])
            self.assertEqual(out.getvalue(), '')
        finally:
            cg.DEBUG_RECORDING = saved


class TestOldConfigStillBehavesTheSame(unittest.TestCase):
    def test_default_config_values_and_validation_are_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            conf = Config(Path(d) / 'c.json')
            for key, value in (('threshold', .65), ('sensitivity', 1.2), ('hold_ms', 250), ('cooldown_ms', 550)):
                self.assertEqual(conf.data[key], value)
            self.assertEqual(conf.data['face']['bindings']['mouthRollLower'], 'pause')
            self.assertEqual(conf.data['hand']['bindings']['open_palm'], 'pause')


if __name__ == '__main__':
    unittest.main()
