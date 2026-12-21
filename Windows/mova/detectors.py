"""Normalized, interchangeable MediaPipe face and hand trackers."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import math
import time

import numpy as np

@dataclass
class Detection:
    mode: str
    found: bool = False
    point: tuple | None = None
    scores: dict = field(default_factory=dict)
    at: float = field(default_factory=time.monotonic)
    # Fixed-order feature vector used by custom gestures (None when unavailable).
    features: object = None

class FaceDetector:
    def __init__(self):
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
        path = Path(__file__).resolve().parent.parent / 'assets' / 'task' / 'face_landmarker_with_blendshapes.task'
        if not path.exists():
            raise FileNotFoundError(f'Face model missing: {path}')
        self.mp = mp
        self.vision = vision
        opts = vision.FaceLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(path)),
            running_mode=vision.RunningMode.VIDEO,
            output_face_blendshapes=True, num_faces=1)
        self.detector = vision.FaceLandmarker.create_from_options(opts)
        self.last_timestamp_ms = 0

    def process(self, rgb):
        # Face tracking runs on a continuous camera stream, so use VIDEO mode
        # and provide a strictly increasing timestamp for every frame.
        last_timestamp_ms = getattr(self, 'last_timestamp_ms', 0)
        timestamp_ms = max(time.monotonic_ns() // 1_000_000, last_timestamp_ms + 1)
        self.last_timestamp_ms = timestamp_ms
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        # Keep compatibility with lightweight test doubles and older callers
        # that provide the IMAGE-mode detect() method. Real VIDEO-mode
        # detectors use detect_for_video() with increasing timestamps.
        if hasattr(self.detector, 'detect_for_video'):
            result = self.detector.detect_for_video(image, timestamp_ms)
        else:
            result = self.detector.detect(image)
        if not result.face_landmarks:
            self._smoothed = {}
            return Detection('face')
        landmarks = result.face_landmarks[0]
        # Nose serves as a stable head movement reference.
        nose = landmarks[1]
        raw = {item.category_name: float(item.score) for item in result.face_blendshapes[0]}
        # Light EMA removes frame-to-frame blendshape jitter that makes
        # scores flicker around the threshold and reset the hold timer.
        previous = getattr(self, '_smoothed', {})
        scores = {k: previous[k] + .6 * (v - previous[k]) if k in previous else v
                  for k, v in raw.items()}
        self._smoothed = scores
        names = sorted(name for name in scores if name != '_neutral')
        features = np.nan_to_num(np.array([scores[name] for name in names], dtype=float))
        return Detection('face', True, (nose.x, nose.y), scores, features=features)

    def close(self):
        self.detector.close()

class HandDetector:
    def __init__(self):
        import mediapipe as mp
        self.mp = mp
        self.hands = mp.solutions.hands.Hands(
            static_image_mode=False, max_num_hands=1,
            model_complexity=1, min_detection_confidence=.55,
            min_tracking_confidence=.55)

    def process(self, rgb):
        result = self.hands.process(rgb)
        if not result.multi_hand_landmarks:
            return Detection('hand')
        p = result.multi_hand_landmarks[0].landmark
        def dist(a, b):
            return math.hypot(p[a].x-p[b].x, p[a].y-p[b].y)
        palm_width = max(.015, dist(5, 17))
        # Distances scale with palm width, reducing camera distance dependence.
        def pinch(tip):
            r = dist(4, tip) / palm_width
            return max(0., min(1., (1.05-r)/.8))
        extended = [p[tip].y < p[pip].y for tip, pip in ((8,6),(12,10),(16,14),(20,18))]
        count = sum(extended)
        scores = {
            'index_pinch': pinch(8), 'middle_pinch': pinch(12),
            'ring_pinch': pinch(16), 'pinky_pinch': pinch(20),
            'open_palm': 1. if count == 4 else 0.,
            'closed_fist': 1. if count == 0 else 0.,
        }
        x = sum(p[i].x for i in (0,5,9,13,17)) / 5
        y = sum(p[i].y for i in (0,5,9,13,17)) / 5
        # Wrist-relative landmarks scaled by the same palm width as the pinch scores.
        features = np.nan_to_num(np.array([[q.x-p[0].x, q.y-p[0].y, q.z-p[0].z] for q in p], dtype=float).flatten() / palm_width)
        return Detection('hand', True, (x,y), scores, features=features)

    def close(self):
        self.hands.close()
