"""Small synthetic .build fixtures for repeatable comparison across archetypes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from equipment import evaluate
from guide import check_find
from model import GEAR, Entry, OK
from session import Session
from sources import pob_item
from upgrade import advice

CASES=[
    ("Spark","spell","Attuned Wand","Wands","increased Cast Speed"),
    ("IceNova","cold","Ashen Staff","Staves","increased Cold Damage"),
    ("SkeletalArsonist","minion","Aromatic Sceptre","Sceptres","increased Damage"),
    ("LightningArrow","lightning","Artillery Bow","Bows","increased Attack Speed"),
    ("ExplosiveShot","fire","Alloy Crossbow","Crossbows","increased Fire Damage"),
    ("FallingThunder","melee","Aegis Quarterstaff","Quarterstaves","increased Attack Speed"),
    ("Earthquake","attack","Anvil Maul","Two Hand Maces","increased Physical Damage"),
    ("Twister","projectile","Barbed Spear","Spears","increased Projectile Damage"),
    ("DarkEffigy","chaos","Bone Wand","Wands","increased Chaos Damage"),
    ("PoisonBurstArrow","chaos","Cavalry Bow","Bows","increased Chaos Damage"),
]


def fixture(case):
    gem,tag,base,cls,prop=case
    def mod(value):
        return ("Minions deal " if tag=="minion" else "")+str(value)+"% "+prop
    def item(value):
        return f"Item Class: {cls}\nRarity: Magic\n{base}\n--------\n"+mod(value)
    stage=dict(name=gem,skills=["SkillGem"+gem],
               inventory_slots=[dict(inventory_id="Weapon1",additional_text=base+"\n1. "+mod(20))],
               passives=[dict(id="projectiles18",weapon_set=1)])
    return stage,item(10),item(20)


class Archetypes(unittest.TestCase):
    def test_finding_against_saved_weapon_both_directions(self):
        with TemporaryDirectory() as tmp:
            s=Session(None)
            for case in CASES:
                gem,tag,*_=case
                with self.subTest(skill=gem):
                    stage,weak,strong=fixture(case)
                    path=Path(tmp)/(gem+".build")
                    path.write_text(json.dumps(stage),"utf8")
                    s.select_build(path)
                    self.assertEqual(s.analysis.main,"SkillGem"+gem)
                    self.assertIn(tag,s.analysis.tags)
                    self.assertTrue(any(r.entry.weapon==1 for r in s.rows))
                    for old,new,tone,score in [(weak,strong,"better",100),(strong,weak,"worse",50)]:
                        s.paste_item("Weapon1",old)
                        row,_,item,report=check_find(new,s.rows,details=True,weapon_set=1)
                        self.assertEqual(row.entry.key,"Weapon1")
                        self.assertEqual(report.score,score)
                        self.assertEqual(advice(row,s.copies["Weapon1"],item,report,40).tone,tone)
                        self.assertEqual(s.copies["Weapon1"].mods,pob_item("Weapon1",old).mods)
                    self.assertEqual(row.state,OK)

    def test_pob_editor_fields_and_unresolved_effect(self):
        item=pob_item("Helm1","Rarity: RARE\nTest\nCap\nPrefix: None\nSuffix: FireResist2\nEnergy Shield: 43\n+20 to maximum Life")
        self.assertEqual(item.mods,("Energy Shield: 43","+20 to maximum Life"))
        self.assertEqual(evaluate(item,item).score,100)
        partial=Entry(GEAR,"Helm1",mods=("+20 to maximum Life","Unmapped 10%"))
        r=evaluate(partial,item)
        self.assertTrue(r.incomplete_plan)
        self.assertEqual(r.counts,(1,1,1))
        self.assertIsNone(r.score)

    def test_pair_resistance_does_not_cover_third_element(self):
        goal=Entry(GEAR,"Ring1",mods=("+10% to Lightning Resistance","+10% to Chaos Resistance","+10% to Fire Resistance"))
        ring=Entry(GEAR,"Ring1",mods=("+11% to Lightning and Chaos Resistances",))
        self.assertEqual(evaluate(goal,ring).counts,(2,2,3))
