import unittest
from dataclasses import replace

from build_profile import profile
from equipment import evaluate
from model import GEAR, Entry, Snapshot, Source, Row, NEED
from upgrade import advice


class UpgradeTest(unittest.TestCase):
    def setUp(self):
        self.plan = Entry(GEAR,"Boots1",mods=("15% increased Movement Speed","+40 to maximum Life"))
        self.old = Entry(GEAR,"Boots1",mods=("10% increased Movement Speed","+21 to maximum Life"))
        self.new = Entry(GEAR,"Boots1",mods=("15(14-16)% увеличение скорости передвижения","+40(40-49) к максимуму здоровья"))

    def compare(self,old,new,level=20,plan=None):
        plan = plan or self.plan
        guide = profile(Snapshot("Demo", Source("Test","—"),entries=[plan]))
        row = Row(plan,NEED,"","",None,rating=evaluate(plan,old,guide))
        return advice(row,old,new,evaluate(plan,new,guide),level)

    def test_strict_improvement_and_reverse(self):
        result = self.compare(self.old,self.new)
        self.assertEqual(result.tone,"better")
        self.assertIn("10% → 15%", result.changes[0])
        self.assertIn("21 → 40", result.changes[1])
        self.assertEqual(self.compare(self.new,self.old).tone,"worse")
        self.assertEqual(self.compare(self.old,self.old).tone,"neutral")

    def test_losses_outside_goal(self):
        prior=replace(self.old,mods=self.old.mods+("+12% to all Elemental Resistances",))
        after=replace(self.new,mods=self.new.mods+("+12% to Fire Resistance",))
        result=self.compare(prior,after)
        self.assertEqual(result.tone,"caution")
        self.assertIn("сопротивления",result.reason)
        self.assertEqual(sum("сопротивление" in change for change in result.changes),2)
        self.assertFalse(any("огню" in change for change in result.changes))
        result=self.compare(replace(self.old,mods=self.old.mods+("+20 to maximum Life",)),self.new)
        self.assertNotEqual(result.tone,"better")

    def test_important_loss_even_with_better_score(self):
        prior=replace(self.old,mods=("15% increased Movement Speed",))
        after=replace(self.new,mods=("14% increased Movement Speed","+40 to maximum Life"))
        self.assertEqual(self.compare(prior,after).tone,"caution")
        prior=replace(self.old,mods=("+100 to maximum Life",))
        self.assertEqual(self.compare(prior,self.new).tone,"caution")

    def test_missing_and_risky(self):
        self.assertEqual(self.compare(None,self.new).tone,"neutral")
        cases=[replace(self.new,partial=True),replace(self.new,unique="Example"),
               replace(self.new,mods=self.new.mods+("New modifier 10",)),
               replace(self.new,mods=self.new.mods+("Требуется: Уровень 21, 12 Сила",)),
               replace(self.new,mods=self.new.mods+("Requires Level 10, 20 Dex",))]
        for item in cases:
            with self.subTest(item=item):
                self.assertEqual(self.compare(self.old,item).tone,"caution")
        self.assertEqual(self.compare(self.old,self.new,plan=replace(self.plan,start=21)).tone,"caution")
        level=self.compare(self.old,self.new,level=None,plan=replace(self.plan,start=10))
        self.assertEqual(level.title,"Проверьте уровень")

    def test_requirements_across_languages(self):
        old=replace(self.old,mods=self.old.mods+("Требуется: Уровень 12, 21 Сила, 16 Ловк, 5 Инт",))
        for line in ("Requires Level 12, 21 Str, 16 Dex, 5 Int",
                     "Requires Level 12, 21 Strength, 16 Dexterity, 5 Intelligence",
                     "Требуется: Уровень 12, 21 Сил, 16 Ловкость, 5 Интеллект"):
            item=replace(self.new,mods=self.new.mods+(line,"Уровень предмета: 85"))
            self.assertEqual(self.compare(old,item).tone,"better")
        for line in ("Requires Level 12, 17 Dex","Требуется: Уровень 12, 6 Инт",
                     "Требуется: Уровень 12, 22 Силы"):
            item=replace(self.new,mods=self.new.mods+(line,))
            self.assertEqual(self.compare(old,item).title,"Проверьте характеристики")

    def test_unknown_slot_and_weapon_swap(self):
        old=Entry(GEAR,"Weapon3",item="Iron Greatsword",mods=("Физический урон: 27-58 (augmented)",))
        new=replace(old,item="Crude Bow",mods=("Physical Damage: 32-64",))
        row=Row(old,NEED,"","",None,outside=True)
        result=advice(row,old,new,None)
        self.assertEqual(result.tone,"neutral")
        self.assertIn("27–58 → 32–64",result.changes[0])
        self.assertEqual(self.compare(old,new,plan=old).tone,"caution")
        self.assertEqual(advice(replace(row,outside=False),old,new,None).tone,"caution")
