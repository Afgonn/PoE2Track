import json
import tempfile
import unittest
from pathlib import Path
from guide import check_find,save_stage,PLAN,NEW,REVISED
from model import GEAR,SKILL,TREE,EARLY
from session import FLASH, Session,PRESETS,DEMO
from sources import load
from upgrade import advice

class Beginner(unittest.TestCase):
    def test_legacy_ring_in_boots_slot_cannot_authorize_replacement(self):
        s=Session(None)
        s.select_build(FLASH)
        s.paste_item("Boots1","Rarity: Normal\nMail Sabatons\n+10 to maximum Life")
        # Simulate the old manual-write bug without touching a user profile.
        s.copies["Boots1"].item="Gold Ring"
        s.rebuild()
        raw="Rarity: Normal\nMail Sabatons\n+40 to maximum Life\n15% increased Movement Speed"
        row,_,item,grade=check_find(raw,s.rows,details=True)
        self.assertEqual(advice(row,s.copies["Boots1"],item,grade,12).tone,"caution")

    def test_unclassified_item_is_preview_only(self):
        s=Session(None)
        s.select_build(FLASH)
        s.paste_item("Boots1","Item Class: Boots\nRarity: Normal\nMail Sabatons\n+10 to maximum Life")
        boots=next(r for r in s.rows if r.entry.key=="Boots1")
        raw="Rarity: Normal\nUnlisted base\n+40 to maximum Life\n15% increased Movement Speed"
        options={}
        row,message,item,grade=check_find(raw,s.rows,boots,details=True,weapon_set=1,options=options)
        self.assertFalse(options)
        self.assertIn("слот",message.lower())
        self.assertEqual(advice(row,s.copies["Boots1"],item,grade,12).tone,"caution")

    def test_planner_files(self):
        with tempfile.TemporaryDirectory() as folder:
            for path in PRESETS:
                for build in load(path):
                    dest,created=save_stage(build,folder)
                    self.assertTrue(created)
                    self.assertEqual(dest.read_bytes(),build.planner_bytes)
                    self.assertEqual(load(dest)[0].name,build.name)
                    self.assertEqual(save_stage(build,folder),(dest,False))
            dest.write_text("test",encoding="utf8")
            other,created=save_stage(build,folder)
            self.assertTrue(created)
            self.assertNotEqual(dest,other)
            self.assertEqual(dest.read_text("utf8"),"test")

    def test_browse_and_quick_check(self):
        s=Session(None)
        s.select_build(FLASH)
        self.assertTrue(s.guide)
        self.assertTrue(all(r.state==PLAN for r in s.rows))
        for text in [
            "Item Class: Boots\nRarity: Rare\nDusk Trail\nMail Sabatons\n--------\n10% increased Movement Speed\n+6% to Lightning Resistance",
            "Класс предмета: Сапоги\nРедкость: Редкий\nПример\nСапоги\n--------\n10% увеличение скорости передвижения\n+6% к сопротивлению молнии"
        ]:
            row,msg=check_find(text,s.rows)
            self.assertEqual(row.entry.key,"Boots1")
            self.assertIn("2 из 2",msg)
        row,msg=check_find("Класс предмета: Камни поддержки\nРедкость: Камень\nБыстрые атаки I\n--------",s.rows)
        self.assertEqual(row.entry.parent,"SkillGemBloodiedBlade")
        self.assertIn("Окровавленный клинок",msg)
        self.assertFalse(s.current.known)
        self.assertFalse(s.copies)
        for raw in ["","привет","Rarity: Rare\nOnly a name"]:
            self.assertRaises(ValueError,check_find,raw,s.rows)

    def test_log_and_stage(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg=Path(folder)/"state.json"
            log=Path(folder)/"Client.txt"
            s=Session(cfg)
            self.assertTrue(s.first_run)
            log.write_text("2026/12/19 14:31:27 101 0 [INFO Client 1] : Sample (Дуэлянт) достигает 12 уровня\n","utf8")
            s.select_build(list(PRESETS)[1])
            s.connect(log,"Sample")
            self.assertEqual(s.current.level,12)
            self.assertTrue(any(r.state==EARLY for r in s.rows))
            self.assertTrue(s.guide)
            s.stage=1
            s.change()
            s=Session(cfg)
            self.assertEqual(s.stage,1)
            self.assertFalse(s.first_run)
            self.assertTrue(s.guide)
            self.assertTrue(any(r.state==NEW for r in s.rows))
            self.assertTrue(any(r.state==REVISED for r in s.rows))
            self.assertEqual(s.current.level,12)
            self.assertFalse(s.hero)
