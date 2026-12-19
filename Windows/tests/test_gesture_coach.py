import unittest
from pathlib import Path

from PIL import Image

from mova.gesture_coach import GESTURES, GestureCoach


class TestGestureCoachAssets(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parent.parent

    def test_all_fourteen_assets_exist_and_open(self):
        found = 0
        for category, gestures in GESTURES.items():
            for name, _label, _short, _instructions in gestures:
                path = self.root / 'assets' / 'gesture_coach' / category / f'{name}.png'
                self.assertTrue(path.is_file(), path)
                with Image.open(path) as image:
                    image.verify()
                found += 1
        self.assertEqual(found, 14)

    def test_mouth_pucker_maps_to_exact_asset(self):
        coach = GestureCoach.__new__(GestureCoach)
        coach.project_root = lambda: self.root
        path = coach.image_path('face', 'mouthPucker')
        self.assertEqual(path.name, 'mouthPucker.png')
        self.assertEqual(path.parent.name, 'face')
        self.assertTrue(path.is_file())

    def test_all_names_match_expected_files(self):
        expected = {
            'hand': {'index_pinch', 'middle_pinch', 'ring_pinch', 'pinky_pinch', 'open_palm', 'closed_fist'},
            'face': {'jawOpen', 'browInnerUp', 'mouthPucker', 'mouthSmileLeft', 'mouthSmileRight',
                     'eyeBlinkLeft', 'eyeBlinkRight', 'mouthRollLower'},
        }
        for category, gestures in GESTURES.items():
            names = {item[0] for item in gestures}
            self.assertEqual(names, expected[category])

    def test_only_calibration_gestures_with_assets_get_images(self):
        coach = GestureCoach.__new__(GestureCoach)
        coach.project_root = lambda: self.root
        self.assertTrue(coach.image_path('face', 'mouthPucker').is_file())
        self.assertTrue(coach.image_path('hand', 'open_palm').is_file())
        self.assertFalse(coach.image_path('face', 'customOnly').is_file())


if __name__ == '__main__':
    unittest.main()
