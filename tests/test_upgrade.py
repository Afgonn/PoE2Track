import unittest
from dataclasses import replace

from build_profile import profile
from equipment import evaluate
from model import GEAR, Entry, Snapshot, Source, Row, NEED
from upgrade import advice


class UpgradeTest(unittest.TestCase):
    def test_signed_resistance_and_life_penalty(self):
        plan=Entry(GEAR,"Belt1",mods=("+40 to maximum Life",))
        for template in ("-{}% to Fire Resistance","{}% reduced maximum Life"):
            for start,end in ((0,15),(10,15),(15,10),(15,0),(15,15)):
                with self.subTest(template=template,start=start,end=end):
                    def item(life,penalty):
                        extra=(template.format(penalty),) if penalty else ()
                        return replace(plan,mods=(f"+{life} to maximum Life",*extra))
                    result=self.compare(item(20,start),item(40,end),plan=plan)
                    self.assertEqual(result.tone,"caution" if end>start else "better")
                    changes=[x for x in result.changes if "20 → 40" not in x]
                    if start==end:
                        self.assertFalse(changes)
                    else:
                        self.assertTrue(changes[0].startswith("↓" if end>start else "↑"))
                    if not start and "Fire" in template:
                        self.assertIn("↓  нет → -15%  сопротивление огню",result.changes)

    def test_flask_penalty_does_not_change_score(self):
        charge="23% increased maximum Charges"
        reduced="50% reduced Amount Recovered"
        plan=Entry(GEAR,"Flask2",mods=(charge,reduced))
        old=replace(plan,mods=("20% increased maximum Charges",))
        self.assertEqual((evaluate(plan,old).score,evaluate(plan,plan).score),(87,100))
        for start,end in ((0,50),(20,50),(50,20),(50,0)):
            def with_loss(item,n):
                return replace(item,mods=item.mods[:1]+((f"{n}% reduced Amount Recovered",) if n else ()))
            result=self.compare(with_loss(old,start),with_loss(plan,end),plan=plan)
            self.assertEqual(result.tone,"caution" if end>start else "better")
            self.assertTrue(any(x.startswith("↓" if end>start else "↑") and "восстановления" in x
                                for x in result.changes))

    def test_reduced_requirements_and_charges_are_benefits(self):
        for key in ("Attribute Requirements","Charges per use","Flask Charges used","Charm Charges used"):
            directions=("reduced",) if key=="Charm Charges used" else ("reduced","increased")
            for direction in directions:
                for start,end in ((0,10),(10,20),(20,10),(10,0)):
                    def with_stat(item,n):
                        mod=(f"{n}% {direction} {key}",) if n else ()
                        return replace(item,mods=item.mods+mod)
                    result=self.compare(with_stat(self.old,start),with_stat(self.new,end))
                    beneficial=(end>start)==(direction=="reduced")
                    line, = [x for x in result.changes if "требований" in x or "расхода" in x]
                    self.assertTrue(line.startswith("↑" if beneficial else "↓"),line)
                    if direction=="increased" and end>start:
                        self.assertEqual(result.tone,"caution")

    def test_cross_zero_and_mixed_rolls(self):
        old=replace(self.old,mods=self.old.mods+("+5% to Fire Resistance","Adds 2 to 10 Fire Damage"))
        new=replace(self.new,mods=self.new.mods+("-5% to Fire Resistance","Adds 4 to 8 Fire Damage"))
        result=self.compare(old,new)
        self.assertIn("↓  5% → -5%  сопротивление огню",result.changes)
        self.assertTrue(any(x.startswith("↕") for x in result.changes))
        self.assertIn("↑  -5% → 5%  сопротивление огню",self.compare(new,old).changes)

    def test_minion_life_loss_names_owner(self):
        old=replace(self.old,mods=self.old.mods+("Minions have 20% increased maximum Life",))
        result=self.compare(old,self.new)
        self.assertEqual(result.tone,"caution")
        self.assertIn("приспешник",result.reason)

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
