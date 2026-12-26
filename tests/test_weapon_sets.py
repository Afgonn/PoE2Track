import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from catalog import HAND_SETS, in_set
from companion import candidates
from guide import check_find
from model import GEAR
from session import FLASH, Session
from upgrade import advice

SWORD=(Path(__file__).parent/"fixtures/items_ru.txt").read_text("utf8").split("\n\n")[0]


class WeaponSets(unittest.TestCase):
    def test_explicit_offhand_for_recognized_sword(self):
        s=Session(None)
        s.select_build(FLASH)
        s.paste_item("Offhand2",SWORD)
        selected=next(r for r in s.rows if r.entry.key=="Offhand2")
        raw="Rarity: Normal\nIron Greatsword\n10% increased Attack Speed"
        row,_=check_find(raw,s.rows,selected,weapon_set=2,options={})
        self.assertEqual(row.entry.key,"Offhand2")

    def test_isolated_weapon_baselines_after_reopening(self):
        with TemporaryDirectory() as tmp:
            cfg=Path(tmp)/"local.json"
            s=Session(cfg)
            s.select_build(FLASH)
            s.stage=1
            s.change()
            for n in (1,2,3):
                s.weapon_set=n
                s.paste_item(f"Weapon{n}",SWORD.replace("Тестовый клинок",f"Test {n}"))
                s.paste_item("Boots1","Item Class: Boots\nRarity: Magic\nSample\n9% increased Movement Speed")
            s=Session(cfg)
            self.assertEqual(s.weapon_set,3)
            for n in (1,2,3):
                s.weapon_set=n
                row,_,item,report=check_find(SWORD.replace("52(50-64)","59"),s.rows,details=True,weapon_set=n)
                self.assertEqual(row.entry.key,f"Weapon{n}")
                current=s.actual[row.entry.identity]
                self.assertEqual(current.display_name,f"Test {n}")
                self.assertIn((GEAR,"Boots1","",0),s.actual)
                self.assertTrue(all(in_set(r.entry.key,n) for r in candidates(s,2)))
                if n==3:
                    self.assertTrue(row.outside)
                    self.assertIsNone(report.score)
                    self.assertEqual(advice(row,current,item,report,30).tone,"neutral")
                else:self.assertFalse(row.outside)

    def test_missing_set_never_silently_uses_another(self):
        s=Session(None)
        s.select_build(FLASH)
        s.paste_item("Weapon1",SWORD)
        with self.assertRaisesRegex(ValueError,"III"):
            check_find(SWORD,s.rows,weapon_set=3)
        s.stage=6
        s.rebuild()
        for n in (1,2):
            keys={r.entry.key for r in s.rows if r.entry.key in HAND_SETS and in_set(r.entry.key,n)}
            self.assertEqual(keys,{f"Weapon{n}",f"Offhand{n}"})

    def test_selected_ring_takes_precedence(self):
        s=Session(None)
        s.select_build(FLASH)
        s.stage=1
        s.rebuild()
        raw="Item Class: Rings\nRarity: Magic\nExample\n+20 to maximum Life"
        for slot in ("Ring1","Ring2"):
            selected=next(r for r in s.rows if r.entry.key==slot)
            row,_=check_find(raw,s.rows,selected,weapon_set=2)
            self.assertEqual(row.entry.key,slot)
