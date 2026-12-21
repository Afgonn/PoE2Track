import json
import unittest
from dataclasses import replace
from types import SimpleNamespace

from catalog import ROOT
from equipment import WEAPONS, SWORDS, evaluate, weapon_class
from guide import CLASSES, check_find
from model import Entry, GEAR
from tools.build_weapons import CLASSES as SOURCE_CLASSES, build


class WeaponTests(unittest.TestCase):
    def setUp(self):
        self.bow = Entry(GEAR, "Weapon1", item="Crude Bow", mods=("10% increased Attack Speed",))

    def test_index_and_legacy(self):
        index = json.loads((ROOT / "data/weapon_types.json").read_text("utf8"))
        self.assertEqual(set(index.values()), set(SOURCE_CLASSES))
        if (ROOT / ".artwork/item-icons.json").exists():
            self.assertEqual(index, build())
        self.assertTrue(SWORDS.items() <= WEAPONS.items())
        self.assertEqual(weapon_class(replace(self.bow, item="Iron Greatsword")), 5)

    def test_same_family(self):
        for base, alias in [("Crude Bow","луки"), ("Makeshift Crossbow","арбалеты"),
                            ("Wrapped Quarterstaff","quarterstaves"), ("Ashen Staff","посохи"),
                            ("Wooden Club","one handed maces"), ("Hardwood Spear","копья"),
                            ("Withered Wand","жезлы"), ("Rattling Sceptre","скипетры"),
                            ("Hardwood Targe","щиты"), ("Twig Focus","foci"),
                            ("Broadhead Quiver","колчаны")]:
            with self.subTest(base=base):
                slot = "Offhand" if alias in ("щиты","foci","колчаны") else "Weapon"
                self.assertIn(alias, CLASSES[slot])
                goal = replace(self.bow, item=base, key=slot+"1")
                have = replace(goal, item="Предмет", item_class=alias)
                self.assertEqual(evaluate(goal, have).score, 100)
        self.assertEqual(evaluate(self.bow, replace(self.bow, item="Shortbow")).score, 100)

    def test_clipboard_selects_matching_weapon_set(self):
        rows = [SimpleNamespace(entry=entry, target=entry.item, state="", rating=None)
                for entry in (self.bow, replace(self.bow, key="Weapon2", item="Wooden Club"))]
        raw = "Item Class: One-Handed Maces\nRarity: Normal\nSmithing Hammer\n--------\n10% increased Attack Speed"
        row, summary = check_find(raw, rows)
        self.assertIs(row, rows[1])
        self.assertIn("100 / 100", summary)

    def test_different_or_unknown(self):
        for goal, actual in [("Crude Bow","Makeshift Crossbow"), ("Ashen Staff","Wrapped Quarterstaff"),
                             ("Wooden Club","Felled Greatclub"), ("Unknown","Crude Bow"),
                             ("Crude Bow","Unknown"), ("Iron Greatsword","Broadsword")]:
            with self.subTest(goal=goal, actual=actual):
                rating = evaluate(replace(self.bow,item=goal), replace(self.bow,item=actual))
                self.assertTrue(rating.blocked)
                self.assertIsNone(rating.score)
        for header in ("неизвестно", "wands"):
            self.assertTrue(evaluate(self.bow, replace(self.bow, item_class=header)).blocked)
        self.assertIsNone(evaluate(self.bow, replace(self.bow, partial=True)).score)
