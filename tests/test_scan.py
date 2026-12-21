"""Offline regression tests without personal screenshots or screen access."""
import unittest
from model import Entry, GEAR, TREE, SKILL, OK, NEED, UNKNOWN, Source
from session import FLASH, Session, DEMO



class ScanTest(unittest.TestCase):
    def setUp(self):
        self.s=Session(None)
        self.s.select_build(FLASH)
        self.source=Source("Тестовый кадр","12:00")
        self.gem="SkillGemBloodiedBlade"

    def update(self,*entries):
        return self.s.observe(entries,[],self.source)

    def test_partial(self):
        self.update(Entry(SKILL,self.gem,partial=True))
        self.assertTrue(any(r.state==OK for r in self.s.rows))
        self.assertFalse(any(r.state==NEED for r in self.s.rows))
        self.s.snapshot(DEMO)
        self.assertFalse(self.s.observed)
        with self.assertRaises(ValueError):self.update(Entry(SKILL,self.gem))

    def test_same_icon_and_rescan(self):
        parent=Entry(SKILL,self.gem,note="Занято 1",partial=True)
        rage=Entry(SKILL,"SupportGemRage",parent=self.gem,partial=True,variants=("SupportGemRage","SupportGemRageTwo"))
        self.update(parent,rage)
        self.assertEqual(next(r for r in self.s.rows if r.entry.key==rage.key).state,UNKNOWN)
        self.update(Entry(SKILL,self.gem,note="Гнёзда за краем кадра",partial=True))
        self.assertIn(rage.identity,self.s.observed)
        self.update(parent,Entry(SKILL,"SupportGemMartialTempo",parent=self.gem,partial=True))
        self.assertNotIn(rage.identity,self.s.observed)
        self.assertTrue(any(r.state==OK and r.entry.parent==self.gem for r in self.s.rows))

    def test_new_item_and_node(self):
        self.update(Entry(GEAR,"Boots1",item="Mail Sabatons",partial=True))
        self.assertEqual(next(r for r in self.s.rows if r.entry.key=="Boots1").state,UNKNOWN)
        self.update(Entry(GEAR,"Boots1",item="Different",partial=True))
        self.update(Entry(TREE,"projectiles18",partial=True))
        self.update(Entry(TREE,"projectiles19",partial=True))
        self.assertEqual(len(self.s.observed),3)
        self.assertEqual(sum(r.state==OK and r.entry.kind==TREE for r in self.s.rows),2)
        self.assertEqual(next(x for x in self.s.current.entries if x.kind==GEAR).item,"Different")
        self.s.reset_scan()
        self.assertFalse(self.s.current.entries)

    def test_empty(self):
        try:
            from scanner import scan
            import numpy as np
        except ModuleNotFoundError as ex:
            if ex.name not in ('scanner','numpy','cv2'):raise
            self.skipTest('Historical scanner dependencies are optional')
        with self.assertRaises(ValueError):scan(np.zeros((1080,1920,3),np.uint8))
