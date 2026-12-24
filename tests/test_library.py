from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import zipfile

from build_library import downloaded, priority_hands
from model import GEAR, Entry, OK, compare_item
from session import Session, FLASH, BLEED

FLASH_LINK="https://mobalytics.gg/poe-2/builds/fgkorbyn21-eviscerate-duelist"


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cfg=self.root/"local.json"
        s=self.s=Session(self.cfg)
        s.select_build(FLASH)
        s.stage=6
        s.change()

    def test_no_assumption_about_missing_hand_or_specific_guide(self):
        s=self.s
        raw=s.build.planner_bytes
        self.assertFalse(any(e.key in {"Weapon3","Offhand3"} for e in s.build.entries))
        pair=priority_hands("2\r\nOff Hand ∙ Set1\r\nRegalia Longsword\r\nTrade\r\n3\r\nOff Hand ∙ Set3\r\nGreentusk\r\nTrade\r\n4\r\nBody")
        self.assertEqual(pair,("","Greentusk"))
        s.set_hands(*pair,copied=True)
        s=Session(self.cfg)
        self.assertEqual(raw,s.build.planner_bytes)
        third=[e for e in s.build.entries if e.key in {"Weapon3","Offhand3"}]
        self.assertEqual([e.key for e in third],["Offhand3"])
        self.assertIn("Equipment Priority",third[0].source.name)
        self.assertEqual(compare_item(third[0],Entry(GEAR,"Offhand3",unique="Greentusk"))[0],[True])

    def test_two_different_hands_and_duplicates(self):
        self.assertEqual(priority_hands("Main Hand\n∙\nSet3\nOther Sword"),("Other Sword",""))
        pair=priority_hands("Next Main Hand - Set3\nOther Sword\nMain Hand ∙ Set3\nOther Sword\nTrade\nOffhand - Set III: Arvil's Wheel")
        self.assertEqual(pair,("Other Sword","Arvil's Wheel"))
        self.s.select_build(BLEED)
        self.s.set_hands(*pair,copied=True)
        goal=next(e for e in self.s.build.entries if e.key=="Weapon3")
        self.assertEqual(compare_item(goal,Entry(GEAR,"Weapon3",item="Other Sword"))[0],[True])
        self.s.set_hands("Replacement","",copied=True)
        self.assertFalse(any(e.key=="Offhand3" for e in self.s.build.entries))

    def test_reject_ambiguous_missing_or_unlabelled_text(self):
        for raw in ("Set 3\nGreentusk","Main Hand ∙ Set2\nOther Sword","Main Hand - Set3\nTrade",
                    "Main Hand ∙ Set3\nOff Hand ∙ Set3\nOther","Main Hand - Set3\nOne\nMain Hand - Set3\nTwo",
                    "Main Hand - Set30\nOther Sword","Main Hand ∙ Set3\n<script>","X"*256001):
            with self.subTest(raw=raw[:50]), self.assertRaises(ValueError):
                priority_hands(raw)

    def test_new_export_without_set_never_reuses_old_pair(self):
        self.s.set_hands("Old","Pair",copied=True)
        self.s.update_build(FLASH)
        s=Session(self.cfg)
        self.assertFalse(s.extra_hands())
        self.assertEqual(s.extra_hands(include_stale=True)["Weapon3"],"Old")
        self.assertFalse(any(e.key in {"Weapon3","Offhand3"} for e in s.build.entries))

    def test_file_reload_wins_over_local_snapshot(self):
        path=self.root/"new.build"
        data=json.loads(self.s.build.planner_bytes)
        path.write_text(json.dumps(data))
        s=self.s
        s.select_build(path)
        s.set_hands("Old","Pair")
        data["inventory_slots"].append(dict(inventory_id="Weapon3",unique_name="Replacement"))
        path.write_text(json.dumps(data))
        self.assertTrue(s.poll())
        self.assertEqual([e.unique for e in s.build.entries if e.key in {"Weapon3","Offhand3"}],["Replacement"])
        with self.assertRaises(ValueError):s.set_hands("Old","Pair")
        data["inventory_slots"].pop()
        path.write_text(json.dumps(data,indent=2))
        self.assertTrue(s.poll())
        self.assertFalse(any(e.key in {"Weapon3","Offhand3"} for e in s.build.entries))

    def test_manual_third_pair_scoped_to_stage(self):
        s=self.s
        s.stage=1
        s.change()
        s.set_hands("Greentusk","Greentusk")
        s=Session(self.cfg)
        self.assertEqual(len([r for r in s.rows if r.entry.unique=="Greentusk"]),2)
        s.stage=0
        s.change()
        self.assertFalse(s.extra_hands())
        s.stage=1
        s.change()
        s.set_hands("","")
        self.assertFalse(any(r.entry.key=="Weapon3" for r in s.rows))

    def test_switch_and_forget(self):
        s=self.s
        s.select_build(BLEED)
        s.stage=3
        s.change()
        s=Session(self.cfg)
        s.select_build(FLASH,resume=True)
        self.assertEqual(s.stage,6)
        self.assertEqual(len(s.books),2)
        s.forget(str(BLEED))
        self.assertTrue(BLEED.exists())
        self.assertEqual(list(Session(self.cfg).books),[str(FLASH)])

    def test_verified_refresh_preserves_matching_stage_and_progress(self):
        s=self.s
        s.set_status(next(r for r in s.rows if r.entry.key=="Weapon2"),OK)
        title=s.title
        new=self.root/"new.zip"
        with zipfile.ZipFile(new,"w") as archive:
            for i,stage in enumerate(s.goal.data):
                data=json.loads(stage.planner_bytes)
                if i==5:
                    archive.writestr("added.build",json.dumps(dict(data,name="Campaign Eviscerate Swap")))
                if i==6:data["name"]="Endgame Eviscerate Swap - new"
                archive.writestr(f"{i}.build",json.dumps(data))
            archive.writestr("ignore.txt","unrelated")
        seen=set()
        self.assertEqual(downloaded(self.root,0,FLASH_LINK,seen),(new,10))
        self.assertIsNone(downloaded(self.root,0,FLASH_LINK,seen))
        s.update_build(new)
        new.unlink()
        s=Session(self.cfg)
        self.assertEqual(s.title,title)
        self.assertEqual((len(s.books),s.stage),(1,7))
        self.assertEqual(s.marked,1)
        self.assertTrue(s.by_link(FLASH_LINK+"?weaponSet=set3"))
        self.assertEqual(s.stage,7)
        with zipfile.ZipFile(s.goal.path) as z:self.assertNotIn("ignore.txt",z.namelist())

    def test_wrong_guide_or_truncated_export_keeps_original(self):
        s=self.s
        before=self.cfg.read_bytes()
        single=self.root/"only.build"
        single.write_bytes(s.build.planner_bytes)
        for file in [BLEED,single]:
            with self.assertRaises(ValueError):s.update_build(file)
            self.assertEqual(self.cfg.read_bytes(),before)
            self.assertEqual(s.goal.path,FLASH)
            self.assertEqual(s.stage,6)
