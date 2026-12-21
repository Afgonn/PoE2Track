import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from build_profile import profile, priority, stat
from model import GEAR, Entry, Source, compare, Snapshot
from equipment import evaluate
from session import FLASH, Session
from sources import planner, pob
from guide import check_find

ORIGIN=Source("Тест","—")
SPARK="SkillGemSpark"
BOW="SkillGemLightningArrow"
MINION="SkillGemSkeletalArsonist"

def stage(skills=(),slots=(),passives=()):
    return planner(json.dumps(dict(name="External test",skills=skills,inventory_slots=slots,passives=passives)),ORIGIN)

def weight(p,line,slot="Weapon1"):
    return priority(slot,stat(line)[0],p)[0]

class ProfileTest(unittest.TestCase):
    def test_external_build_skill_changes_both_grade_and_find(self):
        target={"inventory_id":"Gloves1","additional_text":"10% increased Attack Speed\n10% increased Cast Speed"}
        item="Item Class: Gloves\nRarity: Magic\nSample\n--------\n10% increased Cast Speed"
        for skill,expected in [(SPARK,80),(BOW,20)]:
            plan=stage([skill],[target])
            hero=Snapshot("Hero",ORIGIN)
            hero.add(Entry(GEAR,"Gloves1",mods=("10% increased Cast Speed",)))
            rows=compare(hero,plan)
            r=next(r for r in rows if r.entry.kind==GEAR)
            self.assertEqual(r.rating.score,expected)
            self.assertTrue(all(a.reason for a in r.rating.affixes))
            self.assertIn(f"{expected} / 100",check_find(item,rows)[1])
            plan.link="https://mobalytics.gg/poe-2/builds/fgkorbyn21-eviscerate-duelist"
            self.assertEqual(compare(hero,plan)[-1].rating,r.rating)

    def test_level_ranges_ties_and_player_decision(self):
        plan=stage([SPARK,{"id":BOW,"level_interval":[20,80],
                    "support_skills":[{"id":"SupportExample","level_interval":[30,60]}]}])
        self.assertEqual(profile(plan,15).main,SPARK)
        tie=profile(plan,25)
        self.assertFalse(tie.main)
        self.assertEqual(tie.confidence,"низкая")
        self.assertIn("lightning",tie.tags)
        self.assertNotIn("spell",tie.tags)
        self.assertEqual(profile(plan,35).main,BOW)
        self.assertEqual(profile(plan,35,choice=SPARK).main,SPARK)
        self.assertEqual(profile(plan,99,choice=BOW).main,SPARK)

    def test_pob_selected_group_and_override(self):
        xml=b"""<PathOfBuilding2><Build mainSocketGroup="2"/><Skills>
             <Skill enabled="false"><Gem gemId="SkillGemIceNova"/></Skill>
             <Skill><Gem gemId="SkillGemSpark"/></Skill>
             <Skill><Gem gemId="SkillGemLightningArrow"/><Gem gemId="SupportExample"/></Skill>
             </Skills></PathOfBuilding2>"""
        plan=pob(xml,ORIGIN,"External XML")
        self.assertEqual(profile(plan).main,SPARK)
        self.assertEqual(profile(plan,choice=BOW).main,BOW)

    def test_defence_passives_deduplicate_and_limit_by_level(self):
        plan=stage(passives=["energy_shield_and_armour5","energy_shield_and_armour5",
                   {"id":"energy_shield_and_armour6_","level_interval":[30,80]}])
        self.assertNotIn("energy shield",profile(plan,20).defence)
        self.assertIn("energy shield",profile(plan,35).defence)
        self.assertEqual(weight(profile(plan,35),"+20 to maximum Energy Shield","Helm1"),4)

    def test_repeated_goals_and_unique(self):
        slots=[{"inventory_id":slot,"additional_text":"+15 to maximum Mana"} for slot in ("Ring1","Ring1","Belt1")]
        slots.append({"inventory_id":"Helm1","unique_name":"Example"})
        plan=stage([],slots)
        p=profile(plan,stages=[plan,plan,stage()])
        self.assertEqual(p.repeated["# to maximum mana"],2)
        self.assertEqual(weight(p,"+15 to maximum Mana","Ring1"),4)
        rating=evaluate(plan.entries[-1],guide=p)
        self.assertIsNone(rating.score)
        self.assertIn("2 из 3",rating.tip)

    def test_unknowns_and_minion(self):
        self.assertEqual(profile(stage(["UnknownGem"])).confidence,"низкая")
        self.assertEqual(weight(profile(stage()),"unknown 99"),0)
        self.assertFalse(stage([], [dict(inventory_id="Ring1",additional_text="Aim for 30 or more mana")]).entries[0].mods)
        p=profile(stage([MINION]))
        self.assertIn("minion",p.tags)
        self.assertEqual(weight(p,"Minions deal 30% increased Damage"),4)
        self.assertEqual(weight(profile(stage([SPARK])),"Minions have 30% increased maximum Life"),1)
        self.assertEqual(weight(profile(stage([SPARK])),"+2 to Level of all Cold Spell Skills"),1)
        self.assertEqual(weight(profile(stage([SPARK])),"+2 to Level of all Lightning Spell Skills"),4)
        self.assertEqual(weight(p,"10% increased Cast Speed"),1)
        self.assertEqual(weight(p,"10% increased Fire Damage"),1)

    def test_persistence(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"local.json"
            s=Session(path)
            s.select_build(FLASH)
            skill=s.analysis.choices[0]
            s.choose_main(skill)
            restored=Session(path)
            self.assertEqual(restored.analysis.main,skill)
            restored.stage=1
            restored.rebuild()
            self.assertNotIn(restored.scope,restored.main_choices)
            restored.stage=0
            restored.rebuild()
            restored.choose_main("")
            self.assertFalse(Session(path).main_choices)
