import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from guide import check_find
from session import Session, FLASH, state_dir, bundled_path

BOOTS="\ufeffКЛАСС ПРЕДМЕТА : Сапоги\r\nРедкость ： Волшебный\r\nБотинки\r\n--------\r\n12% повышение скорости передвижения"


class SettingsTests(unittest.TestCase):
    def test_clean_profile_stays_empty_until_import(self):
        with TemporaryDirectory() as folder:
            config=Path(folder)/"local.json"
            s=Session(config)
            self.assertTrue(s.empty)
            self.assertFalse(s.rows)
            s.save()
            self.assertEqual(json.loads(config.read_text("utf8"))["build"],"")
            s=Session(config)
            self.assertTrue(s.empty)
            s.select_build(FLASH)
            self.assertEqual(Session(config).goal.path,FLASH)
            data=json.loads(config.read_text("utf8"))
            data["build"]=str(Path(folder)/"missing.build")
            config.write_text(json.dumps(data),"utf8")
            self.assertTrue(Session(config).empty)
            self.assertTrue(Session(config).initial_error)

    def test_move_installed_preserves_items(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            app=root/"Programs"/"PoE2Track"
            app.mkdir(parents=True)
            self.assertEqual(state_dir(app,root),app)
            (app/"installed.flag").touch()
            config=state_dir(app,root)/"local.json"
            self.assertEqual(config,root/"PoE2Track"/"local.json")
            s=Session(config)
            s.select_build(FLASH)
            self.assertTrue(s.animations)
            s.animations=False
            row,_=check_find(BOOTS,s.rows)
            self.assertEqual(row.entry.key,"Boots1")
            s.paste_item("Boots1",BOOTS)
            old=root/"Moved"/"_internal"/"builds"/"flash.zip"
            data=json.loads(config.read_text("utf8"))
            data.update(build=str(old),library={"test":str(old)})
            config.write_text(json.dumps(data),"utf8")
            restored=Session(config)
            self.assertFalse(restored.animations)
            self.assertEqual(restored.goal.path,FLASH)
            self.assertEqual(restored.library["test"],str(FLASH))
            self.assertEqual(restored.copies["Boots1"].item,"Ботинки")
            self.assertFalse((app/"local.json").exists())
            custom=root/"builds"/"flash.zip"
            self.assertEqual(bundled_path(custom),custom)

    def test_saved_ring_without_score_precedes_empty_slot(self):
        s=Session(None)
        s.select_build(FLASH)
        s.stage=1
        raw="Item Class: Rings\nRarity: Magic\nExample\nUnfamiliar 100"
        s.paste_item("Ring2",raw)
        found=raw.replace("Unfamiliar 100","+20 to maximum Life")
        self.assertEqual(check_find(found,s.rows)[0].entry.key,"Ring2")
        other=next(row for row in s.rows if row.entry.key=="Ring1")
        self.assertEqual(check_find(found,s.rows,other)[0].entry.key,"Ring1")

    def test_reject_merged_copies(self):
        s=Session(None)
        s.select_build(FLASH)
        combined=BOOTS+"\n"+BOOTS
        with self.assertRaisesRegex(ValueError,"несколько"):
            check_find(combined,s.rows)
        with self.assertRaisesRegex(ValueError,"несколько"):
            s.paste_item("Boots1",combined)
        with self.assertRaisesRegex(ValueError,"слоту"):
            s.paste_item("Belt1",BOOTS)
        with self.assertRaisesRegex(ValueError,"камень"):
            s.paste_item("Boots1","Item Class: Skill Gems\nRarity: Gem\nTest")
        self.assertFalse(s.copies)
