import tempfile
import unittest
from pathlib import Path
from mova.config import Config
from mova.control import GestureGate

class TestMOVA(unittest.TestCase):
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
