import unittest
from dataclasses import replace
from model import GEAR, Entry, Snapshot, Source, compare, Row, NEED
from equipment import evaluate
from upgrade import physical_dps, advice
from build_profile import profile


class GearContextTests(unittest.TestCase):
    def test_damage_interval_is_mean_not_minimum(self):
        goal=Entry(GEAR,"Ring1",mods=("Adds 4 to 16 Fire Damage",))
        self.assertEqual(evaluate(goal,replace(goal,mods=("Adds 1 to 9 Fire Damage",))).score,50)
        self.assertEqual(evaluate(goal,replace(goal,mods=("Adds 2 to 18 Fire Damage",))).score,100)

    def test_resistance_uses_only_confirmed_other_slots(self):
        plan=Snapshot("Plan",Source("Plan",""))
        goal=Entry(GEAR,"Belt1",mods=("+15% to Fire Resistance","+15 to maximum Mana"))
        peer=Entry(GEAR,"Ring1",mods=("+10% to Fire Resistance",))
        plan.add(goal)
        plan.add(peer)
        def rating(other):
            hero=Snapshot("Test",Source("Test",""))
            hero.add(replace(goal,mods=("+15 to maximum Mana",)))
            if other:hero.add(other)
            return compare(hero,plan)[0].rating
        base=rating(None)
        surplus=replace(peer,mods=("+25% to all Elemental Resistances",))
        self.assertGreater(rating(surplus).score,base.score)
        self.assertEqual(rating(replace(surplus,partial=True)).score,base.score)
        self.assertLess(rating(replace(peer,mods=("+5% to Fire Resistance",))).score,base.score)
        self.assertEqual(rating(replace(peer,mods=("+50% to Chaos Resistance",))).score,base.score)

    def test_inactive_weapons_do_not_vote(self):
        plan=Snapshot("Plan",Source("Plan",""))
        for key in ["Weapon1","Weapon2"]:plan.add(Entry(GEAR,key,mods=("+10 to maximum Mana",)))
        self.assertFalse(profile(plan,weapon_set=1).repeated)

    def test_dps_direction_opposite_affixes_warns(self):
        goal=Entry(GEAR,"Weapon1",item="Iron Greatsword",mods=("20% increased Attack Speed",))
        old=replace(goal,mods=("Physical Damage: 40-80","Attacks per Second: 1.5","10% increased Attack Speed"))
        new=replace(goal,mods=("Физический урон: 20-40","Атак в секунду: 1.6","20% increased Attack Speed"))
        row=Row(goal,NEED,"","",None,rating=evaluate(goal,old))
        self.assertEqual(physical_dps(old),90)
        self.assertEqual(physical_dps(new),48)
        self.assertIsNone(physical_dps(goal))
        result=advice(row,old,new,evaluate(goal,new),50)
        self.assertEqual(result.tone,"caution")
        self.assertIn("DPS",result.reason)
