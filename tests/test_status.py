"""User corrections must survive scans without modifying source facts."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from model import Entry, Source, SKILL, TREE, GEAR, OK, NEED, ABSENT, EXTRA
from session import Session, FLASH, BLEED, DEMO


class StatusTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"local.json"
        self.s=Session(self.path)
        self.s.select_build(FLASH)

    def test_scanner_keeps_manual_status_and_auto_uses_latest(self):
        s=self.s
        gem=s.rows[0].entry
        self.assertEqual(gem.kind,SKILL)
        s.set_status(s.rows[0],NEED)
        before=s.rows[0].origin
        frame=Source("Кадр","12:01")
        s.observe([Entry(SKILL,gem.key,partial=True)],[],frame)
        self.assertEqual(s.rows[0].state,NEED)
        self.assertEqual(s.rows[0].origin,before)
        self.assertEqual(s.rows[0].automatic.state,OK)
        self.assertEqual(s.counts[SKILL][NEED],1)
        s.set_status(s.rows[0],None)
        self.assertEqual(s.rows[0].state,OK)
        self.assertEqual(s.rows[0].origin,frame)
        self.assertFalse(Session(self.path).marked)

    def test_storage_and_scope(self):
        s=self.s
        for kind in (SKILL,GEAR,TREE):
            s.set_status(next(r for r in s.rows if r.entry.kind==kind),OK)
        self.assertFalse(s.current.entries)
        s=Session(self.path)
        self.assertEqual(s.marked,3)
        self.assertTrue(all(r.state==OK for r in s.rows if r.automatic))
        s.stage=1
        s.change()
        self.assertEqual((s.marked,s.inherited),(2,2))
        self.assertCountEqual([r.entry.kind for r in s.rows if r.automatic],[SKILL,TREE])
        s.select_build(BLEED)
        self.assertFalse(s.marked)
        s.select_build(FLASH)
        self.assertEqual(s.marked,3)
        s.snapshot(DEMO)
        self.assertFalse(s.marked)
        s.snapshot()
        self.assertEqual(s.marked,3)
        s.name="second"
        s.rebuild()
        self.assertFalse(s.marked)

    def test_sockets_and_weapon_sets(self):
        s=self.s
        gem=next(r.entry for r in s.rows if r.entry.parent)
        node=next(r.entry for r in s.rows if r.entry.kind==TREE)
        s.build.entries.extend([replace(gem,parent="another"),replace(node,weapon=1),replace(node,weapon=2)])
        s.rebuild()
        s.set_status(next(r for r in s.rows if r.entry is gem),OK)
        s.set_status(next(r for r in s.rows if r.entry.weapon==1),NEED)
        self.assertEqual(s.marked,2)
        self.assertFalse(any(r.automatic for r in s.rows if r.entry.parent=="another" or r.entry.weapon==2))

    def test_extra_does_not_count_as_a_requirement(self):
        s=self.s
        s.observe([Entry(GEAR,"Weapon2",partial=True)],[],Source("Кадр","12:02"))
        row=next(r for r in s.rows if r.outside)
        s.set_status(row,NEED)
        self.assertEqual(s.rows[-1].state,ABSENT)
        self.assertFalse(s.counts[GEAR][NEED])
        s.set_status(s.rows[-1],OK)
        self.assertEqual(s.rows[-1].state,EXTRA)
        self.assertFalse(s.counts[GEAR][OK])
