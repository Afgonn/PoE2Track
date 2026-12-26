from dataclasses import replace
from types import SimpleNamespace
import unittest
from equipment import evaluate
from build_profile import profile
from session import FLASH, Session,PRESETS
from model import GEAR,Entry,OK,NEED,FIT,UNKNOWN,EARLY,Source,Snapshot,compare
from sources import load,pob_item
from guide import check_find
from catalog import HAND_SETS
from modifiers import russian
from upgrade import advice

BOOTS="""Класс предмета: Сапоги
Редкость: Редкий
Лёгкая поступь
Другие сапоги
--------
12% увеличение скорости передвижения
+36 к максимуму здоровья
+6% к сопротивлению молнии"""

class StageTranslations(unittest.TestCase):
    def test_same_item_across_languages(self):
        checked=0
        failures=[]
        for path in PRESETS:
            stages=load(path)
            self.assertEqual(len(stages),9)
            for stage in stages:
                for goal in stage.entries:
                    if goal.kind!=GEAR or goal.unique or not goal.mods:
                        continue
                    checked+=1
                    level=max(1,goal.start)
                    guide=profile(stage,level,stages,weapon_set=HAND_SETS.get(goal.key,1))
                    ru=replace(goal,mods=tuple(russian(m) for m in goal.mods))
                    for old,new in ((goal,ru),(ru,goal)):
                        hero=Snapshot("Hero",Source("Test",""),level=level)
                        hero.add(old)
                        row=next(r for r in compare(hero,stage,guide) if r.entry is goal)
                        grade=evaluate(goal,new,row.rating.guide)
                        result=advice(row,old,new,grade,level)
                        if (row.rating.score!=100 or grade.score!=100 or result.changes
                                or result.tone in ("better","worse")):
                            failures.append((stage.name,goal.key,row.rating.score,grade.score,result))
        self.assertEqual(checked,208)
        self.assertEqual(len(failures),0,failures[:1])


class EquipmentTest(unittest.TestCase):
    def setUp(self):
        self.s=Session(None)
        self.s.select_build(FLASH)
        self.s.stage=1
        self.s.log=SimpleNamespace(level=(18,Source("Тест","12:00")))
        self.s.rebuild()
        self.profile=self.s.analysis
        self.goal=next(r.entry for r in self.s.rows if r.entry.key=="Boots1")
        self.boots=pob_item("Boots1",BOOTS)

    def test_partial_values_and_priority(self):
        a=evaluate(self.goal,self.boots,self.profile)
        self.assertEqual(a.score,70)
        self.assertTrue(a.good)
        self.assertIn("12% → 15%",a.next_affix.comparison)
        self.assertEqual(a.next_affix.weight,4)
        self.s.paste_item("Boots1",BOOTS)
        row=next(r for r in self.s.rows if r.entry.key=="Boots1")
        self.assertEqual(row.state,FIT)
        self.s.set_status(row,NEED)
        self.assertEqual(next(r for r in self.s.rows if r.entry.key=="Boots1").automatic.state,FIT)

    def test_class_and_rarity(self):
        for rarity in ("rare","magic","normal"):
            self.assertEqual(evaluate(self.goal,replace(self.boots,rarity=rarity),self.profile).score,70)
        weapon=next(r.entry for r in self.s.rows if r.entry.key=="Weapon1")
        self.assertTrue(evaluate(weapon,replace(weapon,item_class="bows"),self.profile).blocked)
        self.assertEqual(evaluate(weapon,replace(weapon,item="Iron Greatsword"),self.profile).score,100)
        self.assertIsNone(evaluate(weapon,replace(weapon,mods=("Unidentified",)),self.profile).score)
        self.assertIsNone(evaluate(replace(weapon,unique="Example"),weapon,self.profile).score)

    def test_partial_frame_and_unknown(self):
        self.s.observe([replace(self.boots,partial=True)],[],Source("Frame","12:00"))
        row=next(r for r in self.s.rows if r.entry.key=="Boots1")
        self.assertIsNone(row.rating.score)
        self.assertEqual(row.state,UNKNOWN)
        missing=replace(self.goal,mods=("Unknown stat +32",))
        self.assertIsNone(evaluate(missing,self.boots,self.profile).score)
        self.assertTrue(all(a.weight==2 for a in evaluate(self.goal,self.boots).affixes))

    def test_level_keeps_priority(self):
        for level,state in ((None,UNKNOWN),(12,EARLY)):
            self.s.log=SimpleNamespace(level=(level,Source("Тест","12:00"))) if level else None
            self.s.paste_item("Boots1",BOOTS)
            row=next(r for r in self.s.rows if r.entry.key=="Boots1")
            self.assertEqual(row.state,state)
            self.assertEqual(row.rating.score,70)

    def test_finding_delta_and_exact(self):
        self.s.paste_item("Boots1",BOOTS)
        row,msg=check_find(BOOTS.replace("12%","15%"),self.s.rows)
        self.assertIn("разница +8",msg)
        self.assertEqual(row.rating.score,70)
        self.s.paste_item("Boots1",BOOTS.replace("12%","15%").replace("+36","+40")+"\n+10 к ловкости")
        row=next(r for r in self.s.rows if r.entry.key=="Boots1")
        self.assertEqual(row.state,OK)
        self.assertEqual(row.rating.score,100)

    def test_caps_and_required_floor(self):
        goal=Entry(GEAR,"Boots1",mods=("10% increased Movement Speed","+10 to maximum Life",
            "+6% to Fire Resistance","+6% to Lightning Resistance","+8 to Strength"))
        a=evaluate(goal,replace(goal,mods=("6% increased Movement Speed","+900 to maximum Life",*goal.mods[2:])),self.profile)
        self.assertGreater(a.score,70)
        self.assertFalse(a.good)
        self.assertLess(a.score,100)

    def test_all_stages(self):
        counts=[0,0]
        for path in PRESETS:
            for stage in load(path):
                self.assertTrue(profile(stage))
                for e in stage.entries:
                    if e.kind!=GEAR:continue
                    a=evaluate(e,e,profile(stage))
                    if e.mods:
                        counts[0]+=1
                        self.assertEqual(a.score,100,e.item)
                    else:
                        counts[1]+=1
                        self.assertIsNone(a.score)
        self.assertEqual(counts,[208,38])
