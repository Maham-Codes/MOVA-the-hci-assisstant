"""Single camera thread, one active detector, thread safe status for Tk."""
import datetime
import threading
import time
import traceback
from dataclasses import dataclass

from .adaptive import AdaptiveMonitor
from .calibration import CalibrationSession, calibration_entries, gestures_for
from .config import CUSTOM_PREFIX, MAX_CUSTOM, valid_custom_name
from .custom_gestures import (CustomGestureMatcher, GestureRecorder, MESSAGES as RECORDING_MESSAGES,
                              RecordingResult, debug as debug_recording, enable_crash_traces, plain)

CAPTURE_TIMEOUT = 300.

@dataclass
class Status:
    state: str = 'Standby'
    tracking: bool = False
    mode: str = 'face'
    gesture: str = 'Waiting for gesture'
    strength: float = 0.
    action: str = 'None'
    error: str = ''
    # MOVA Notices: pending suggestion {id, text, buttons}, fatigue level 0-2, easier gestures this session.
    suggestion: object = None
    fatigue_level: int = 0
    adapting: tuple = ()

class Engine:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.RLock()
        self.status = Status(mode=cfg.data['active_mode'])
        self.enabled = False
        self.paused = False
        self.shutdown = threading.Event()
        self.frame = None
        self.worker = None
        self.gate = None
        self.actions = None
        self.calibration = None
        self.capture_started = 0.
        self.recorder = None
        self.matcher = None
        self.matcher_mode = None
        self.custom_live = {}
        self.recording_error = ''
        self.adaptive = AdaptiveMonitor()
        self.mult_version = -1

    def snapshot(self):
        with self.lock:
            return Status(**vars(self.status)), None if self.frame is None else self.frame.copy()

    def start_worker(self):
        if self.worker and self.worker.is_alive(): return
        self.shutdown.clear()
        self.worker = threading.Thread(target=self._loop, daemon=True)
        self.worker.start()

    def enable(self):
        with self.lock:
            self.enabled = True; self.paused = False
            self.status.state = 'Starting'

    def pause(self):
        with self.lock:
            self.paused = True; self.status.state = 'Paused'
            if self.actions: self.actions.release()
            if self.gate: self.gate.reset()

    def toggle_pause(self):
        with self.lock:
            if self.paused:
                self.paused = False; self.status.state = 'Active'
            else:
                self.pause()

    def stop(self):
        with self.lock:
            self.enabled = False; self.paused = False
            self.status.state = 'Standby'
            if self.actions: self.actions.release()
            if self.gate: self.gate.reset()

    def mode(self, name):
        if name not in ('face','hand'): return
        with self.lock:
            self.stop()
            self._cancel_captures()
            self.cfg.data['active_mode'] = name
            self.status.mode = name
            self.status.tracking = False
            self.cfg.save()

    def close(self):
        self.stop()
        self.shutdown.set()
        if self.worker: self.worker.join(timeout=3)

    # ---- Ability Map (calibration) -------------------------------------------------
    def _begin_capture(self):
        self.capture_started = time.monotonic()
        if self.actions: self.actions.release()
        if self.gate: self.gate.reset()

    def _cancel_captures(self):
        if self.calibration: self.calibration.cancel()
        self.calibration = None
        if self.recorder: self.recorder.cancel()
        self.recorder = None

    def _sync_thresholds_locked(self):
        """Rebuild the custom matcher and push per-gesture thresholds for the active mode into the gate."""
        mode = self.cfg.data['active_mode']
        taught = self.cfg.data['custom_gestures'][mode]
        # Build the new matcher completely before swapping it in, so the worker never sees a half-built one.
        try:
            matcher = CustomGestureMatcher(taught) if taught else None
        except Exception:
            traceback.print_exc()
            matcher = None
        self.matcher = matcher
        self.matcher_mode = mode
        if not self.matcher: self.custom_live = {}
        thresholds, floors = self.cfg.calibrated_thresholds(mode)
        if self.matcher: thresholds.update(self.matcher.thresholds())
        # Gestures calibrated for real (not just adapted) give the fatigue baseline.
        baselines = {g: e['max'] for g, e in self.cfg.data['calibration'][mode].items()
                     if e['status'] != 'unavailable' and not e.get('adapted')}
        self.adaptive.configure(baselines, floors, self.cfg.data['threshold'])
        if self.gate: self.gate.set_thresholds(thresholds, floors)

    def refresh_thresholds(self):
        with self.lock:
            self._sync_thresholds_locked()

    def start_calibration(self, mode=None):
        """Begin the guided Ability Map capture. Pointer and actions stay frozen until it ends."""
        with self.lock:
            if self.calibration is not None or self.recorder is not None: return False
            if mode in ('face','hand') and mode != self.cfg.data['active_mode']:
                self.mode(mode)
            active = self.cfg.data['active_mode']
            self.calibration = CalibrationSession(active, gestures_for(active))
            self._begin_capture()
            return True

    def skip_calibration_step(self):
        with self.lock:
            if self.calibration: self.calibration.skip_current()

    def cancel_calibration(self):
        with self.lock:
            self._cancel_captures()

    def calibration_progress(self):
        with self.lock:
            return self.calibration.progress() if self.calibration else None

    def finish_calibration(self):
        """Per-gesture results once every step is complete, otherwise None."""
        with self.lock:
            session = self.calibration
            if session is None or not session.done: return None
            self.calibration = None
            return session.analyse()

    def apply_calibration(self, mode, results, bindings=None):
        """Save calibration thresholds, and optionally the proposed bindings, then use them."""
        with self.lock:
            self.cfg.data['calibration'][mode] = calibration_entries(results)
            self.cfg.data['calibrated_at'][mode] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
            if bindings is not None:
                self.stop()
                kept = {k: v for k, v in self.cfg.data[mode]['bindings'].items() if k.startswith('custom:')}
                self.cfg.data[mode]['bindings'] = {**bindings, **kept}
                
            current = self.cfg.data[mode]['bindings']
            for gesture, entry in self.cfg.data['calibration'][mode].items():
                if entry.get('status') == 'unavailable':
                    current[gesture] = 'disabled'

            self.cfg.save()
            self._sync_thresholds_locked()
    # ---- Teach MOVA your gesture -----------------------------------------------------
    def start_recording(self, name):
        """Begin recording a custom gesture; returns (started, message)."""
        with self.lock:
            mode = self.cfg.data['active_mode']
            taught = self.cfg.data['custom_gestures'][mode]
            if self.calibration is not None or self.recorder is not None:
                return False, 'Finish or cancel the current capture first.'
            if not valid_custom_name(name):
                return False, 'Use up to 20 letters, numbers, spaces, - or _ for the name.'
            if name in taught:
                return False, 'You already have a gesture with that name.'
            if len(taught) >= MAX_CUSTOM:
                return False, f'You can teach up to {MAX_CUSTOM} gestures in each mode. Delete one to add another.'
            self.recorder = GestureRecorder(mode, taught)
            self.recording_error = ''
            self._begin_capture()
            enable_crash_traces()
            debug_recording(f'recording started for "{name}" in {mode} mode')
            return True, ''

    def recording_progress(self):
        with self.lock:
            return self.recorder.progress() if self.recorder else None

    def cancel_recording(self):
        with self.lock:
            if self.recorder: self.recorder.cancel()
            self.recorder = None

    def take_recording_error(self):
        """Message for a recording that was stopped by an internal error (cleared once read)."""
        with self.lock:
            message, self.recording_error = self.recording_error, ''
            return message

    def _abort_recording(self, where):
        """Log the traceback, drop the recorder and leave the engine in its previous state."""
        traceback.print_exc()
        debug_recording(f'recording stopped by an error in {where}')
        self.recorder = None
        self.recording_error = RECORDING_MESSAGES['error']
        if self.actions: self.actions.release()
        if self.gate: self.gate.reset()

    def finish_recording(self):
        """RecordingResult (with quality message) once all takes are recorded, otherwise None.

        When only some phases lacked visible frames, the recorder stays open and redoes just the first
        of them (result.redo is True); the caller keeps polling recording_progress().
        """
        with self.lock:
            recorder = self.recorder
            if recorder is None or not recorder.done: return None
            try:
                result = recorder.finish()
                if not result.ok and result.bad_phase is not None:
                    recorder.redo(result.bad_phase)
                    self._begin_capture()
                    result.redo = True
                else:
                    self.recorder = None
                return result
            except Exception:
                self._abort_recording('finish_recording')
                return RecordingResult(False, 'error', RECORDING_MESSAGES['error'])

    def save_custom_gesture(self, name, gesture):
        """Store a taught gesture; returns True once it is saved and active. Raises on a failed save."""
        with self.lock:
            mode = self.cfg.data['active_mode']
            self.cfg.data['custom_gestures'][mode][name] = plain(gesture)
            try:
                self.cfg.save()
            except Exception:
                self.cfg.data['custom_gestures'][mode].pop(name, None)
                raise
            # Validation drops malformed entries, so confirm the gesture really survived.
            saved = name in self.cfg.data['custom_gestures'][mode]
            self._sync_thresholds_locked()
            debug_recording(f'save "{name}": persisted={saved}')
            return saved

    def delete_custom_gesture(self, name):
        """Delete a taught gesture; returns True if it was bound to an action (now reset to none)."""
        with self.lock:
            was_bound = self.cfg.delete_custom_gesture(self.cfg.data['active_mode'], name)
            self._sync_thresholds_locked()
            return was_bound

    def live_custom_scores(self):
        with self.lock:
            return {k[len(CUSTOM_PREFIX):]: v for k, v in self.custom_live.items()}

    def set_dwell(self, enabled=True):
        with self.lock:
            self.cfg.data['dwell_enabled'] = bool(enabled)
            self.cfg.save()

    def dwell_state(self):
        """Return the existing dwell mechanism's visual state without changing it."""
        with self.lock:
            if not self.actions:
                return {'active': False, 'progress': 0.0, 'fired': False}
            seconds = float(self.cfg.data['dwell_seconds'])
            return self.actions.dwell_state(seconds)

    # ---- MOVA Notices ---------------------------------------------------------------
    def _publish_adaptive(self):
        monitor = self.adaptive
        self.status.suggestion = monitor.current()
        self.status.fatigue_level = monitor.fatigue_level()
        self.status.adapting = tuple(monitor.adapting())
        if monitor.version != self.mult_version and self.gate:
            self.gate.set_session_multiplier(monitor.session_multipliers())
            self.mult_version = monitor.version

    def _adapt_tick(self, now):
        monitor = self.adaptive
        if self.cfg.data.get('adaptive_enabled', True):
            monitor.global_threshold = self.cfg.data['threshold']
            monitor.dwell_enabled = bool(self.cfg.data['dwell_enabled'])
            monitor.tick(now)
        elif monitor.suggestion or monitor.multipliers or monitor.tracks:
            monitor.reset()
        self._publish_adaptive()

    def respond_to_suggestion(self, suggestion_id, choice):
        with self.lock:
            change = self.adaptive.respond(suggestion_id, choice, time.monotonic())
            if change and change['type'] == 'threshold':
                self._persist_threshold(change['gesture'], change['threshold'])
            elif change and change['type'] == 'dwell':
                self.set_dwell(True)
            self._publish_adaptive()

    def _persist_threshold(self, gesture, value):
        """Make one gesture easier for good. Bindings are never touched."""
        mode = self.cfg.data['active_mode']
        if gesture.startswith(CUSTOM_PREFIX):
            taught = self.cfg.data['custom_gestures'][mode].get(gesture[len(CUSTOM_PREFIX):])
            if taught: taught['threshold'] = value
        else:
            entries = self.cfg.data['calibration'][mode]
            entry = entries.get(gesture)
            if entry and entry['status'] != 'unavailable':
                entry['threshold'] = value
            else:
                base = entry or {'rest': 0., 'max': self.cfg.data['threshold']}
                entries[gesture] = {'rest': base['rest'], 'max': base['max'], 'threshold': value,
                                    'floor': min(value, .6 * self.cfg.data['threshold']),
                                    'status': 'weak', 'adapted': True}
        self.cfg.save()
        self._sync_thresholds_locked()

    def _adapt_update(self, result, bindings, fired, threshold, now):
        if not self.cfg.data.get('adaptive_enabled', True): return
        limits = {name: self.gate.effective_threshold(name, threshold)
                  for name, action in bindings.items() if action != 'disabled'}
        self.adaptive.update(result.scores, limits, fired, now)

    def _extras(self, result, now):
        """Hook run on every frame; returns True while a capture owns it (no pointer, no actions)."""
        self._adapt_tick(now)
        if self.matcher and result.found and result.mode == self.matcher_mode:
            # Custom scores are added beside the built-in ones, which stay untouched.
            try:
                self.custom_live = self.matcher.scores(result.features)
                result.scores.update(self.custom_live)
            except Exception:
                traceback.print_exc()
                self.custom_live = {}
        elif self.custom_live:
            self.custom_live = {}
        session, recorder = self.calibration, self.recorder
        if session is None and recorder is None: return False
        if now - self.capture_started > CAPTURE_TIMEOUT:
            self._cancel_captures()
            return False
        if session is not None and result.mode == session.mode:
            session.feed(result, now)
        if recorder is not None and result.mode == recorder.mode:
            try:
                recorder.feed(result, now)
            except Exception:
                self._abort_recording('recorder.feed')
                if session is None: return False
        self.actions.release(); self.gate.reset()
        self.status.state = 'Calibrating' if session is not None else 'Recording'
        if result.found:
            best = max(result.scores, key=result.scores.get, default='')
            self.status.gesture = best or 'Waiting for gesture'
            self.status.strength = result.scores.get(best, 0.)
        else:
            self.status.gesture, self.status.strength = 'No tracking', 0.
        return True

    def _loop(self):
        import cv2
        import numpy as np
        from .detectors import FaceDetector, HandDetector
        from .control import GestureGate, Actions
        camera = None
        detector = None
        detector_mode = None
        self.gate = GestureGate()
        self.actions = Actions()
        with self.lock:
            self._sync_thresholds_locked()
        try:
            camera_id = int(self.cfg.data['camera_id'])
            camera = cv2.VideoCapture(camera_id, cv2.CAP_DSHOW)

            if not camera.isOpened():
                camera.release()
                camera = None

            if camera:
                camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

            last_frame = time.monotonic()

            while not self.shutdown.is_set():
                with self.lock:
                    mode = self.cfg.data['active_mode']
                    active = self.enabled
                    paused = self.paused
                    cfg = dict(self.cfg.data)
                    bindings = dict(self.cfg.data[mode]['bindings'])
                    for gesture, entry in self.cfg.data['calibration'][mode].items():
                        if entry.get('status') == 'unavailable':
                            bindings[gesture] = 'disabled'

                requested_camera = int(cfg['camera_id'])

                if requested_camera != camera_id:
                    with self.lock:
                        self.enabled = False
                        self.paused = False
                        self.status.tracking = False
                        self.status.state = 'Standby'
                        self.status.error = 'Camera changed. Start MOVA again to resume computer control.'

                    self.actions.release()
                    self.gate.reset()

                    if camera:
                        camera.release()

                    camera = None
                    camera_id = requested_camera
                    if detector:
                        detector.close()
                        detector = None
                    detector_mode = None

                if camera is None:
                    camera = cv2.VideoCapture(camera_id, cv2.CAP_DSHOW)

                    if camera.isOpened():
                        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

                        with self.lock:
                            self.frame = None
                            self.status.tracking = False
                            self.status.gesture = 'Waiting for gesture'
                            self.status.strength = 0.
                            self.status.state = 'Standby'
                            self.status.error = ''
                    else:
                        camera.release()
                        camera = None

                        with self.lock:
                            self.enabled = False
                            self.paused = False
                            self.frame = None
                            self.status.tracking = False
                            self.status.gesture = 'Camera unavailable'
                            self.status.strength = 0.
                            self.status.state = 'Camera unavailable'
                            self.status.error = (f'Camera {camera_id} is unavailable. Check Windows camera permissions, '
                                                 'close other apps using the camera, or reconnect the camera.')

                        self.actions.release()
                        self.gate.reset()
                        if detector:
                            detector.close()
                            detector = None
                        detector_mode = None
                        time.sleep(1)
                        continue
                    
                # The detector must be created whenever it is missing or the mode changes.
                # Keep this OUTSIDE the `if camera is None` camera-reconnection block.
                if detector is None or mode != detector_mode:
                    if detector is not None:
                        detector.close()
                        detector = None

                    detector = FaceDetector() if mode == 'face' else HandDetector()
                    detector_mode = mode
                    self.gate.reset()
                    self.actions.release()

                    with self.lock:
                        self._sync_thresholds_locked()
                        self.adaptive.reset()

                ok, bgr = camera.read()

                if not ok:
                    with self.lock:
                        self.frame = None
                        self.status.tracking = False
                        self.status.gesture = 'Camera unavailable'
                        self.status.strength = 0.
                        self.status.state = 'Camera unavailable'
                        self.status.error = ('Camera connection lost. MOVA is trying to reconnect. Check Windows camera permissions, '
                                             'close other camera apps, or reconnect the camera.')

                    self.actions.release()
                    self.gate.reset()
                    camera.release()
                    camera = None

                    if detector:
                        detector.close()
                        detector = None
                    detector_mode = None
                    time.sleep(1)
                    continue

                last_frame = time.monotonic()

                if cfg['mirror']:
                    bgr = cv2.flip(bgr, 1)

                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                if detector is None:
                    raise RuntimeError(f'{mode} detector was not initialized before frame processing.')
                try:
                    result = detector.process(np.ascontiguousarray(rgb))
                except Exception as exc:
                    # A transient MediaPipe failure should restart only the
                    # detector.  Letting it escape here permanently kills the
                    # worker thread and makes the user restart MOVA.
                    traceback.print_exc()
                    with self.lock:
                        self.status.tracking = False
                        self.status.gesture = 'Recovering tracking'
                        self.status.strength = 0.
                        self.status.state = 'Tracking recovery'
                        self.status.error = f'Tracking temporarily unavailable: {exc}'
                    self.actions.release()
                    self.gate.reset()
                    if detector:
                        detector.close()
                    detector = None
                    detector_mode = None
                    time.sleep(.15)
                    continue
                now = time.monotonic()

                with self.lock:
                    self.frame = cv2.resize(rgb, (320, 240))
                    self.status.mode = mode
                    self.status.tracking = result.found and now - result.at < .5

                    if self._extras(result, now):
                        continue

                    if not self.status.tracking:
                        self.status.gesture = 'No tracking'
                        self.status.strength = 0.
                        self.actions.release()
                        self.gate.reset()
                        self.status.state = 'Tracking lost' if active else 'Standby'
                        continue

                    gesture = max(result.scores, key=result.scores.get, default='')
                    strength = result.scores.get(gesture, 0.)

                    self.status.gesture = gesture or 'Waiting for gesture'
                    self.status.strength = strength

                    if not active:
                        self.status.state = 'Standby'
                        self.actions.release()
                        self.gate.reset()
                        continue

                    self.status.state = 'Paused' if paused else 'Active'

                    fired = self.gate.update(
                        result.scores,
                        bindings,
                        cfg['threshold'],
                        cfg['hold_ms'],
                        cfg['cooldown_ms'],
                        now
                    )

                    for gesture_name, action, value in fired:
                        if action == 'pause':
                            self.toggle_pause()
                            self.status.action = 'Resume' if not self.paused else 'Pause'
                        elif not self.paused:
                            if self.actions.execute(action) is False:
                                self.status.error = getattr(
                                    self.actions, 'last_error',
                                    f'{action.replace("_", " ").title()} failed'
                                )
                            self.status.action = action.replace('_', ' ').title()

                    if not paused:
                        self._adapt_update(result, bindings, fired, cfg['threshold'], now)

                    if not self.paused:
                        update_hold_action = getattr(self.actions, 'update_hold_action', None)
                        if callable(update_hold_action):
                            hold_action = update_hold_action(
                                result.scores, bindings, self.gate, cfg['threshold'], now
                            )
                            if hold_action:
                                self.status.action = hold_action.replace('_', ' ').title()
                        self.actions.move(result.point, cfg['sensitivity'])

                        if cfg['dwell_enabled'] and self.actions.dwell(cfg['dwell_seconds'], now):
                            self.status.action = 'Dwell click'
                    else:
                        stop_hold_action = getattr(self.actions, 'stop_hold_action', None)
                        if callable(stop_hold_action):
                            stop_hold_action()
                        self.actions.previous = None
        except Exception as e:
            traceback.print_exc()
            with self.lock:
                self.enabled = False
                self.status.state = 'Error'
                self.status.error = str(e)
        finally:
            if self.actions: self.actions.release()
            if detector: detector.close()
            if camera: camera.release()
