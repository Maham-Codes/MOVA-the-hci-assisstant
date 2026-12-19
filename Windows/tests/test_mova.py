import tempfile
import unittest
from pathlib import Path
from mova.config import Config
from mova.control import GestureGate

class TestMOVA(unittest.TestCase):
    def test_accessibility_defaults_and_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'mova.json'
            conf=Config(path)
            self.assertTrue(conf.data['spotlight_enabled'])
            self.assertEqual(conf.data['spotlight_size'],44)
            self.assertTrue(conf.data['dwell_feedback_enabled'])
            self.assertFalse(conf.data['break_reminders_enabled'])
            conf.data['spotlight_enabled']=False
            conf.data['spotlight_size']=180
            conf.data['break_interval_minutes']=45
            conf.save()
            again=Config(path)
            self.assertFalse(again.data['spotlight_enabled'])
            self.assertEqual(again.data['spotlight_size'],120)
            self.assertEqual(again.data['break_interval_minutes'],45)

    def test_dwell_state_is_read_only_progress(self):
        from mova.control import Actions
        actions=Actions.__new__(Actions)
        actions.dwell_anchor=(100,100)
        actions.dwell_since=10.0
        actions.dwell_fired=False
        state=actions.dwell_state(seconds=2.0,now=11.0)
        self.assertTrue(state['active'])
        self.assertEqual(state['progress'],.5)
        self.assertFalse(state['fired'])

    def test_beyond_cursor_flag_is_backward_compatible(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'mova.json'
            conf = Config(path)
            self.assertFalse(conf.data['beyond_cursor_completed'])
            conf.data['beyond_cursor_completed'] = True
            conf.save()
            again = Config(path)
            self.assertTrue(again.data['beyond_cursor_completed'])

    def test_beyond_cursor_flag_must_be_boolean(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'mova.json'
            conf = Config(path)
            conf.data['beyond_cursor_completed'] = 'yes'
            conf.save()
            again = Config(path)
            self.assertFalse(again.data['beyond_cursor_completed'])

    def test_independent_bindings(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'mova.json'
            conf=Config(path)
            conf.data['face']['bindings']['jawOpen']='right_click'
            conf.save()
            again=Config(path)
            self.assertEqual(again.data['face']['bindings']['jawOpen'],'right_click')
            self.assertEqual(again.data['hand']['bindings']['index_pinch'],'left_click')

    def test_hold_and_release(self):
        gate=GestureGate()
        binds={'jawOpen':'left_click'}
        self.assertEqual(gate.update({'jawOpen':.9},binds,.6,200,400,0),[])
        self.assertEqual(len(gate.update({'jawOpen':.9},binds,.6,200,400,.21)),1)
        self.assertEqual(gate.update({'jawOpen':.9},binds,.6,200,400,.8),[])
        gate.update({'jawOpen':.1},binds,.6,200,400,.9)
        gate.update({'jawOpen':.9},binds,.6,200,400,1.0)
        self.assertEqual(len(gate.update({'jawOpen':.9},binds,.6,200,400,1.25)),1)

    def test_pause_cannot_be_removed(self):
        with tempfile.TemporaryDirectory() as d:
            c=Config(Path(d)/'c.json')
            c.data['hand']['bindings']['open_palm']='disabled'
            c.save()
            self.assertEqual(Config(Path(d)/'c.json').data['hand']['bindings']['open_palm'],'pause')

if __name__=='__main__': unittest.main()
