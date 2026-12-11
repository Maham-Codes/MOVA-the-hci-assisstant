"""Single camera thread, one active detector, thread safe status for Tk."""
import threading
import time
from dataclasses import dataclass

@dataclass
class Status:
    state: str = 'Standby'
    tracking: bool = False
    mode: str = 'face'
    gesture: str = 'Waiting for gesture'
    strength: float = 0.
    action: str = 'None'
    error: str = ''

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
            self.cfg.data['active_mode'] = name
            self.status.mode = name
            self.status.tracking = False
            self.cfg.save()

    def close(self):
        self.stop()
        self.shutdown.set()
        if self.worker: self.worker.join(timeout=3)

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
        try:
            camera_id = int(self.cfg.data['camera_id'])
            camera = cv2.VideoCapture(camera_id, cv2.CAP_DSHOW)
            if not camera.isOpened():
                raise RuntimeError(f'Cannot open camera {camera_id}. Check Windows camera permissions.')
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
                if mode != detector_mode:
                    if detector: detector.close()
                    detector = FaceDetector() if mode == 'face' else HandDetector()
                    detector_mode = mode
                    self.gate.reset(); self.actions.release()
                ok, bgr = camera.read()
                if not ok:
                    with self.lock:
                        self.status.tracking = False
                        self.status.state = 'Camera unavailable'
                        self.actions.release(); self.gate.reset()
                    time.sleep(.1)
                    continue
                last_frame = time.monotonic()
                if cfg['mirror']: bgr = cv2.flip(bgr, 1)
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                result = detector.process(np.ascontiguousarray(rgb))
                now = time.monotonic()
                with self.lock:
                    self.frame = cv2.resize(rgb, (320,240))
                    self.status.mode = mode
                    self.status.tracking = result.found and now-result.at < .5
                    if not self.status.tracking:
                        self.status.gesture = 'No tracking'
                        self.status.strength = 0.
                        self.actions.release(); self.gate.reset()
                        self.status.state = 'Tracking lost' if active else 'Standby'
                        continue
                    gesture = max(result.scores, key=result.scores.get, default='')
                    strength = result.scores.get(gesture, 0.)
                    self.status.gesture = gesture or 'Waiting for gesture'
                    self.status.strength = strength
                    if not active:
                        self.status.state = 'Standby'; self.actions.release()
                        self.gate.reset()
                        continue
                    self.status.state = 'Paused' if paused else 'Active'
                    fired = self.gate.update(result.scores, bindings, cfg['threshold'], cfg['hold_ms'], cfg['cooldown_ms'], now)
                    for gesture_name, action, value in fired:
                        if action == 'pause':
                            self.toggle_pause()
                            self.status.action = 'Resume' if not self.paused else 'Pause'
                        elif not self.paused:
                            self.actions.execute(action)
                            self.status.action = action.replace('_',' ').title()
                    if not self.paused:
                        self.actions.move(result.point, cfg['sensitivity'])
                        if cfg['dwell_enabled'] and self.actions.dwell(cfg['dwell_seconds'], now):
                            self.status.action = 'Dwell click'
                    else:
                        self.actions.previous = None
        except Exception as e:
            with self.lock:
                self.enabled = False; self.status.state = 'Error'; self.status.error = str(e)
        finally:
            if self.actions: self.actions.release()
            if detector: detector.close()
            if camera: camera.release()
