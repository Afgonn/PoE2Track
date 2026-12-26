from dataclasses import replace
from pathlib import Path
import unittest

from equipment import evaluate
from model import GEAR, Entry, Row, NEED
from sources import pob_item
from upgrade import advice, read_item_stats


ITEMS = (Path(__file__).parent / "fixtures/items_ru.txt").read_text("utf8").strip().split("\n\n")


class VerdictTest(unittest.TestCase):
    def test_uncertain_direction_and_missing_values(self):
        old=replace(self.old,mods=("+20 to maximum Life",))
        new=replace(self.new,mods=("+40 to maximum Life","15% reduced Duration"))
        result=self.compare(old,new)
        self.assertEqual(result.tone,"caution")
        self.assertTrue(any(line.startswith("·") for line in result.changes))
        conditional=replace(new,mods=("+40 to maximum Life","15% reduced maximum Life while moving"))
        self.assertEqual(self.compare(old,conditional).tone,"caution")
        for before,after in ((replace(old,partial=True),new),(new,replace(old,partial=True))):
            decision=self.compare(before,after)
            self.assertEqual(decision.tone,"caution")
            self.assertFalse(any("нет" in line for line in decision.changes))

    def setUp(self):
        self.plan = Entry(GEAR, "Belt1", mods=("+40 to maximum Life",))
        self.old = pob_item("Belt1", ITEMS[2])
        self.new = pob_item("Belt1", ITEMS[2].replace("+21(20-29)", "+40"))

    def compare(self, old, new, plan=None, level=30):
        plan = plan or self.plan
        row = Row(plan, NEED, "", "", None, rating=evaluate(plan, old))
        return advice(row, old, new, evaluate(plan, new), level)

    def test_numeric_headers_and_requirements_are_not_modifiers(self):
        for key, raw in zip(("Weapon1", "Amulet1", "Belt1"), ITEMS):
            with self.subTest(key=key):
                self.assertEqual(read_item_stats(pob_item(key, raw))[1], [])
        item = replace(self.new, mods=("+40 to maximum Life", "Requires Level 12", "Item Level: 91",
                                      "Strength: 20", "Quality: +10%"))
        self.assertEqual(read_item_stats(item)[2], {"level": 12, "str": 20})
        self.assertEqual(self.compare(self.old, item).title, "Проверьте характеристики")
        item = replace(item, mods=("Requires Level 12", "+30 to Dexterity"))
        self.assertEqual(evaluate(self.plan, item).score, 0)

    def test_partial_goal_gives_direction_only(self):
        plan = replace(self.plan, mods=self.plan.mods + ("Unmapped property +20",))
        self.assertIsNone(evaluate(plan, self.new).score)
        result = self.compare(self.old, self.new, plan)
        self.assertEqual(result.tone, "caution")
        self.assertIn("Сильнее", result.title)
        self.assertIn("Слабее", self.compare(self.new, self.old, plan).title)
        self.assertIn("21 → 40  максимум здоровья", result.changes[0])
        partial = self.compare(replace(self.old, partial=True), self.new)
        self.assertIn("Ctrl+C", partial.reason)
        unknown = self.compare(self.old, replace(self.new, mods=self.new.mods + ("15 Mystery",)))
        self.assertEqual(unknown.tone, "caution")
        self.assertIn("15 mystery", unknown.reason)

    def test_no_false_zero_or_false_loss(self):
        empty = replace(self.old, mods=("Уровень предмета: 84",))
        self.assertIsNone(evaluate(self.plan, empty).score)
        result = self.compare(self.old, empty)
        self.assertIn("находки", result.title)
        self.assertFalse(result.changes)
        self.assertIn("надетую", self.compare(empty, self.new).reason)
        self.assertIn("целей", self.compare(self.old, self.new, replace(self.plan, mods=())).title)
        self.assertIn("сильнее", self.compare(self.old, self.new, level=None).reason)
