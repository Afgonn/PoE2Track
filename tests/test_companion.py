from pathlib import Path
import re
import unittest
from tempfile import TemporaryDirectory
from companion import candidates,settings,DEFAULTS
from model import GEAR,TREE,SKILL,OK,NEED,EARLY,Entry,Source
from session import FLASH, Session,PRESETS
from modifiers import russian,translated
from sources import load


class TranslationTest(unittest.TestCase):
    def test_all_bundled_affixes(self):
        count=0
        for path in PRESETS:
            for stage in load(path):
                for e in stage.entries:
                    if e.kind!=GEAR:continue
                    for mod in e.mods:
                        ru=russian(mod)
                        self.assertNotEqual(ru,mod)
                        self.assertEqual(re.findall(r"[-+]?\d+(?:\.\d+)?%?",ru),
                                         re.findall(r"[-+]?\d+(?:\.\d+)?%?",mod))
                        count+=1
        self.assertEqual(count,875)

    def test_formatting(self):
        self.assertEqual(russian("+6 to Strength\n+20 to maximum Life"),"+6 к силе\n+20 к максимуму здоровья")
        self.assertEqual(russian("1. Adds 1 to 20 Lightning Damage"),"1. Добавляет от 1 до 20 урона от молнии")
        self.assertEqual(russian("✓ +20 to maximum Life   ←   +26 to maximum Life"),
                         "✓ +20 к максимуму здоровья   ←   +26 к максимуму здоровья")
        self.assertEqual(russian("8% increased Attack Speed if Chilled"),"8% increased Attack Speed if Chilled")
        self.assertEqual(translated("Меч\n+6 к силе"),"Меч\n+6 к силе")
        self.assertIn("8% увеличение скорости атаки",russian("3. 8% increased Attack Speed"))

class CompanionTest(unittest.TestCase):
    def test_order_and_sections(self):
        s=Session(None)
        s.select_build(FLASH)
        tree=next(r for r in s.rows if r.entry.kind==TREE)
        s.set_status(tree,NEED)
        self.assertEqual(candidates(s,0)[0].entry,tree.entry)
        s.set_status(candidates(s,0)[0],OK)
        self.assertNotIn(tree.entry,[r.entry for r in candidates(s,0)])
        s.observe([Entry(GEAR,"Weapon2",partial=True)],[],Source("Скриншот","00:00"))
        self.assertFalse(any(r.outside for r in candidates(s,0)))
        self.assertTrue(all(r.entry.kind==SKILL for r in candidates(s,1)))
        future=candidates(s,2)[0]
        future.state=EARLY
        self.assertIs(candidates(s,2)[-1],future)

    def test_effect_keeps_qualifier_before_layout(self):
        from companion import passive_effects
        for effect in ("10% увеличение урона снарядов","12% увеличение брони и уклонения",
                       "20% увеличение порога оглушения"):
            self.assertEqual(passive_effects(Entry(TREE,"example",note=effect)),[effect])

    def test_preferences(self):
        with TemporaryDirectory() as d:
            config=Path(d)/"config.json"
            s=Session(config)
            s.hud_options=settings(dict(section=2,compact=1,opacity=20,scale=120,x=103,y=8,extra=13))
            s.save()
            restored=Session(config)
            self.assertEqual(restored.hud_options,dict(DEFAULTS,section=2,compact=1,opacity=45,scale=120,x=100,y=8))
