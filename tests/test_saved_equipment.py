import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from model import GEAR, SKILL, Entry, Source
from session import Session, DEMO, BLEED


BOOTS="""Item Class: Boots
Rarity: Rare
Test item
Mail Sabatons
--------
{ Prefix "Example" (Tier: 4) }
10(8-12)% increased Movement Speed
+6% to Lightning Resistance"""
SWORD="Item Class: Two Hand Swords\nRarity: Magic\nIron Greatsword\n--------\n5% increased Attack Speed"
FRAME=Source("Кадр","12:45")


class SavedEquipment(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cfg=Path(directory.name)/"local.json"
        self.s=Session(self.cfg)

    def test_roundtrip_and_clear(self):
        self.s.paste_item("Boots1",BOOTS)
        self.s.paste_item("Weapon2",SWORD)
        self.s.paste_item("Weapon3",SWORD)
        self.s.paste_item("Offhand3",SWORD)
        self.s.stage=1
        self.s.change()
        self.s.select_build(BLEED)
        s=Session(self.cfg)
        self.assertEqual(s.copies,self.s.copies)
        self.assertNotIn("Prefix",self.cfg.read_text("utf8"))
        self.assertEqual(s.actual[(GEAR,"Boots1","",0)].display_name,"Test item")
        s.clear_item("Weapon3")
        self.assertEqual(set(Session(self.cfg).copies),{"Boots1","Weapon2","Offhand3"})

    def test_characters_and_demo(self):
        log=self.cfg.parent/"client.txt"
        log.write_text("Test",encoding="utf8")
        s=self.s
        s.paste_item("Boots1",BOOTS)
        s.connect(log,"Example")
        self.assertFalse(s.copies)
        s.paste_item("Weapon1",SWORD)
        s.connect(log,"Other")
        self.assertFalse(s.copies)
        s.connect(log,"example")
        self.assertEqual(set(Session(self.cfg).copies),{"Weapon1"})
        s.snapshot(DEMO)
        self.assertFalse(s.copies)
        s.paste_item("Weapon2",SWORD)
        self.assertTrue(Session(self.cfg).demo)
        s.snapshot()
        self.assertEqual(set(Session(self.cfg).copies),{"Boots1"})

    def test_scan_is_partial_full_copy_wins(self):
        s=self.s
        s.paste_item("Boots1",BOOTS)
        armor=Entry(GEAR,"BodyArmour1",item="Example",partial=True,variants=("a","b"))
        _,message=s.observe([armor,Entry(GEAR,"Boots1",partial=True)],[],FRAME)
        self.assertIn("Сапоги",message)
        s.observe([Entry(SKILL,"SkillGemSpark",partial=True)],[],FRAME)
        t=Session(self.cfg)
        self.assertEqual(len(t.observed),1)
        self.assertEqual(t.observed[armor.identity].source,FRAME)
        self.assertEqual(t.observed[armor.identity].variants,("a","b"))
        self.assertTrue(t.observed[armor.identity].partial)
        self.assertEqual(t.copies,s.copies)
        t.reset_scan()
        self.assertFalse(Session(self.cfg).observed)
        self.assertEqual(Session(self.cfg).copies,s.copies)

    def test_file_reload_invalidates_previous_overrides(self):
        path=self.cfg.parent/"example.xml"
        xml=DEMO.read_text("utf8")
        path.write_text(xml,encoding="utf8")
        self.s.snapshot(path)
        self.s.paste_item("Boots1",BOOTS)
        self.assertIn("Boots1",Session(self.cfg).copies)
        path.write_text(xml+"\n",encoding="utf8")
        self.assertTrue(self.s.poll())
        self.assertFalse(self.s.copies)
        self.assertFalse(Session(self.cfg).copies)
        self.assertEqual(self.s.actual[(GEAR,"Boots1","",0)].display_name,"Dusk Trail")

    def test_options_and_invalid_slot_data(self):
        s=self.s
        s.find_x,s.find_y,s.find_screen,s.weapon_set=37,28,2,3
        s.paste_item("Boots1",BOOTS)
        cfg=json.loads(self.cfg.read_text("utf8"))
        next(iter(cfg["equipment"].values()))["items"]["Weapon1"]={"mods":123}
        self.cfg.write_text(json.dumps(cfg),encoding="utf8")
        t=Session(self.cfg)
        self.assertEqual(t.copies,s.copies)
        self.assertEqual((t.find_x,t.find_y,t.find_screen,t.weapon_set),(37,28,2,3))

    def test_write_failure_does_not_forget_item(self):
        self.s.paste_item("Boots1",BOOTS)
        with patch.object(self.s,"save",side_effect=OSError("test")),self.assertRaises(OSError):
            self.s.clear_item("Boots1")
        self.assertEqual(self.s.copies,Session(self.cfg).copies)
