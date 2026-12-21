"""Regression against three in-game extended descriptions. No user account data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from equipment import evaluate
from guide import check_find
from model import GEAR, Entry, Source, EARLY
from session import FLASH, Session


ITEMS=(Path(__file__).parent/"fixtures/items_ru.txt").read_text("utf8").strip().split("\n\n")


class RealItems(unittest.TestCase):
    def test_find_and_equip_act_two(self):
        session=Session(None)
        session.select_build(FLASH)
        session.stage=1
        session.log=SimpleNamespace(level=(19,Source("Тест","—")))
        session.rebuild()
        self.assertEqual(len(ITEMS),3)
        for raw,(slot,score,counts) in zip(ITEMS,[("Weapon1",81,(3,1,3)),("Amulet1",44,(2,1,3)),("Belt1",26,(1,0,3))]):
            with self.subTest(slot=slot):
                row,message,item,rating=check_find(raw,session.rows,details=True)
                self.assertEqual(row.entry.key,slot)
                self.assertIn(f"{score} / 100",message)
                self.assertNotIn(slot,session.copies)
                self.assertEqual(rating.counts,counts)
                self.assertEqual(item.display_name,raw.splitlines()[2])
                session.paste_item(slot,raw)
                actual=next(r for r in session.rows if r.entry.key==slot)
                self.assertEqual(actual.rating,rating)
                if slot=="Weapon1":
                    self.assertEqual(actual.state,EARLY)
                    self.assertIn("1–21 → 1–20",message)
                    self.assertIn("5% → 8%",rating.next_affix.comparison)
                elif slot=="Amulet1":
                    self.assertIn("+7 ко всем характеристикам → +9 к интеллекту",message)
                else:
                    self.assertEqual([a.ratio for a in rating.affixes if "Recovery" in a.target],[0])

    def test_no_grade_for_unreadable_or_header_only(self):
        target=Entry(GEAR,"Belt1",mods=("+40 to maximum Life",))
        for mods in [(),("Уровень предмета: 18",),("Unrecognized 130",),("Unrecognized 130","+15 to Strength")]:
            rating=evaluate(target,Entry(GEAR,"Belt1",mods=mods))
            self.assertIsNone(rating.score)
            self.assertTrue(rating.blocked)
        self.assertEqual(evaluate(target,Entry(GEAR,"Belt1",mods=("+10 to Strength",))).score,0)

    def test_combined_stats(self):
        target=Entry(GEAR,"Amulet1",mods=("+9 to Intelligence","+11% to Lightning Resistance","+4% to Chaos Resistance"))
        item=Entry(GEAR,"Amulet1",mods=("+7 to all Attributes","+2 to Intelligence","+11% to all Elemental Resistances"))
        grade=evaluate(target,item)
        self.assertEqual(grade.counts,(2,2,3))
        self.assertEqual(grade.affixes[-1].ratio,0)

    def test_separate_opacity_and_duration_persist(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"local.json"
            s=Session(path)
            s.hud_options={"opacity":99}
            s.find_opacity=55
            s.find_seconds=4
            s.save()
            restored=Session(path)
            self.assertEqual((restored.find_opacity,restored.find_seconds),(55,4))
            self.assertEqual(restored.hud_options["opacity"],99)
