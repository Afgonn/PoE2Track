from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
import zipfile

from build_library import FLASH_LINK, downloaded, supplement
from model import GEAR, Entry, OK, Source
from sources import planner
from session import Session, FLASH, BLEED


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

    def test_extra_pair_uses_source_without_changing_original(self):
        s=self.s
        self.assertNotIn(b"Greentusk",s.build.planner_bytes)
        pair=[e for e in s.build.entries if e.key in {"Weapon3","Offhand3"}]
        self.assertEqual([e.unique for e in pair],["Greentusk","Greentusk"])
        self.assertTrue(all(e.source and "Mobalytics" in e.source.name for e in pair))
        self.assertIs(supplement(s.build),s.build)
        stage=planner(s.build.planner_bytes,s.build.source)
        different=replace(stage,link=FLASH_LINK+"-other")
        self.assertIs(supplement(different),different)
        self.assertIs(supplement(replace(stage,name="Act 2")).entries,stage.entries)
        stage.add(Entry(GEAR,"Weapon3",unique="Other"))
        self.assertIs(supplement(stage),stage)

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
