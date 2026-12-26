from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from upgrade import advice

from guide import check_find
from model import GEAR, Entry, Source
from session import DEMO, FLASH, QuickChange, Session

FIRST="Item Class: Boots\nRarity: Magic\nMail Sabatons\n--------\n10% increased Movement Speed"
SECOND=FIRST.replace("10%","15%")
RING="Класс предмета: Кольца\nРедкость: Редкий\nПечать грозы\nКольцо с топазом\n--------\n+20 к максимуму здоровья"
SWORD=(Path(__file__).parent/"fixtures/items_ru.txt").read_text("utf8").split("\n\n")[0]


class QuickChangeTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=Path(tmp.name)/"local.json"
        self.s=Session(self.cfg)
        self.s.select_build(FLASH)
        self.s.stage=1
        self.s.change()

    def compare(self,raw):
        options={}
        row,_,item,_=check_find(raw,self.s.rows,details=True,weapon_set=self.s.weapon_set,options=options)
        return QuickChange(self.s,item,options,row.entry.key,Source("Буфер","12:00"))

    def test_compare_does_not_save_commit_persists_undo_restores_exact_item(self):
        self.s.paste_item("Boots1",FIRST)
        old=self.s.copies.copy()
        q=self.compare(SECOND)
        self.assertEqual(Session(self.cfg).copies,old)
        q.apply(self.s)
        self.assertEqual(Session(self.cfg).copies["Boots1"].mods,q.item.mods)
        q.apply(self.s)
        self.assertEqual(Session(self.cfg).copies,old)

    def test_empty_and_paired_slots(self):
        self.s.paste_item("Ring1",RING)
        original=self.s.copies.copy()
        q=self.compare(RING.replace("20","36"))
        self.assertEqual(set(q.options),{"Ring1","Ring2"})
        q.slot="Ring2"
        q.apply(self.s)
        restored=Session(self.cfg)
        self.assertEqual(restored.copies["Ring1"],original["Ring1"])
        self.assertEqual(restored.copies["Ring2"].mods,("+36 к максимуму здоровья",))
        q.apply(self.s)
        self.assertEqual(Session(self.cfg).copies,original)

    def test_outside_build_and_weapon_set(self):
        self.s.weapon_set=3
        q=self.compare(SWORD)
        self.assertEqual(q.slot,"Weapon3")
        self.assertTrue(q.options[q.slot][0].outside)
        q.apply(self.s)
        self.assertEqual(list(Session(self.cfg).copies),["Weapon3"])
        self.s.weapon_set=1
        with self.assertRaises(ValueError):q.apply(self.s)

    def test_select_different_set_and_hand_then_undo(self):
        s=self.s
        for key in ("Weapon1","Weapon2","Offhand2","Offhand3"):
            s.paste_item(key,SWORD.replace("Тестовый клинок",key))
        old=s.copies.copy()
        q=self.compare(SWORD)
        self.assertEqual(set(q.options),{h+str(i) for i in (1,2,3) for h in ("Weapon","Offhand")})
        for slot,(row,grade) in q.options.items():
            self.assertEqual(slot,row.entry.key)
            self.assertEqual(q.before.get(row.entry.identity),old.get(slot))
            if row.outside:self.assertIsNone(grade.score)
        q.slot="Offhand2"
        self.assertEqual(s.copies,old)
        q.apply(s)
        restored=Session(self.cfg)
        self.assertEqual(restored.weapon_set,1)
        self.assertEqual(restored.copies["Offhand2"].display_name,"Тестовый клинок")
        self.assertEqual({k for k in old if restored.copies[k]!=old[k]},{"Offhand2"})
        q.slot="Weapon2"
        with self.assertRaises(ValueError):q.apply(s)
        q.slot="Offhand2"
        q.apply(s)
        self.assertEqual(Session(self.cfg).copies,old)

    def test_weapon_preview_uses_each_sets_profile(self):
        s=self.s
        s.build.entries=[Entry(GEAR,k,item="Iron Greatsword",mods=("10% increased Attack Speed",))
                         for k in ("Weapon1","Weapon2","Offhand2")]
        s.rebuild()
        q=self.compare(SWORD)
        self.assertFalse(q.options["Weapon1"][1].guide.repeated)
        row,grade=q.options["Offhand2"]
        self.assertTrue(grade.guide.repeated)
        self.assertEqual(grade.guide,row.rating.guide)
        self.assertFalse(s.analysis.repeated)

    def test_shields_only_offer_offhand(self):
        q=self.compare("Класс предмета: Щиты\nРедкость: Волшебный\nЩит\n--------\n+20 к максимуму здоровья")
        self.assertEqual(set(q.options),{"Offhand1","Offhand2","Offhand3"})
        q.slot="Offhand3"
        q.apply(self.s)
        self.assertEqual(list(Session(self.cfg).copies),["Offhand3"])

    def test_recognized_base_without_header(self):
        q=self.compare("Rarity: Normal\nIron Greatsword\n--------\n10% increased Attack Speed")
        self.assertIn("Weapon2",q.options)
        q=self.compare("Rarity: Normal\nHardwood Targe\n--------\n+20 to maximum Life")
        self.assertEqual(set(q.options),{"Offhand1","Offhand2","Offhand3"})

    def test_gold_ring_never_compares_to_selected_boots(self):
        s=self.s
        s.log=SimpleNamespace(level=(18,Source("Test","")),path="")
        s.paste_item("Boots1",FIRST.replace("10% increased Movement Speed","+10 to maximum Life"))
        boots=next(r for r in s.rows if r.entry.key=="Boots1")
        ring=next(r for r in s.rows if r.entry.key=="Ring2")
        gold="Rarity: Rare\nSample\nGold Ring\n--------\n+40 to maximum Life\n+9 to Dexterity\n+6% to Lightning Resistance"
        for raw in (gold,"Item Class: Rings\n"+gold):
            for selected in (boots,ring):
                options={}
                row,_,item,grade=check_find(raw,s.rows,selected,details=True,weapon_set=1,options=options)
                self.assertEqual(set(options),{"Ring1","Ring2"})
                self.assertTrue(row.entry.key.startswith("Ring"))
                if selected is ring:self.assertIs(row,ring)
                self.assertEqual(advice(row,None,item,grade,18).tone,"neutral")
        with self.assertRaisesRegex(ValueError,"класс|Класс"):
            check_find("Item Class: Boots\n"+gold,s.rows,boots,details=True,weapon_set=1,options={})
        q=self.compare(gold)
        q.slot="Ring2"
        q.apply(s)
        self.assertEqual(s.copies["Ring2"].item,"Gold Ring")
        self.assertEqual(s.copies["Boots1"].mods,("+10 to maximum Life",))
        q.apply(s)
        self.assertEqual(set(s.copies),{"Boots1"})

    def test_quick_write_rechecks_category(self):
        self.s.paste_item("Boots1",FIRST)
        before=self.cfg.read_bytes()
        q=self.compare(SECOND)
        for base in ("Gold Ring","Unlisted base"):
            q.item=Entry(GEAR,"",item=base,mods=q.item.mods)
            with self.assertRaises(ValueError):q.apply(self.s)
            self.assertEqual(self.cfg.read_bytes(),before)
            self.assertFalse(q.saved)

    def test_stale_record_cannot_apply_or_undo(self):
        q=self.compare(FIRST)
        self.s.snapshot(DEMO)
        with self.assertRaises(ValueError):q.apply(self.s)
        q=self.compare(SECOND)
        q.apply(self.s)
        self.s.paste_item("Boots1",FIRST)
        with self.assertRaises(ValueError):q.apply(self.s)
        self.assertEqual(self.s.copies["Boots1"].mods,("10% increased Movement Speed",))

    def test_failed_write_is_retryable_in_both_directions(self):
        q=self.compare(SECOND)
        for saved in (False,True):
            before=self.s.copies.copy()
            with patch.object(self.s,"save",side_effect=OSError):
                with self.assertRaises(OSError):q.apply(self.s)
            self.assertEqual(self.s.copies,before)
            self.assertEqual(q.saved,saved)
            self.assertEqual(Session(self.cfg).copies,before)
            q.apply(self.s)

    def test_restore_snapshot_and_legacy_observation(self):
        self.s.snapshot(DEMO)
        key=(GEAR,"Boots1","",0)
        original=self.s.actual[key]
        q=self.compare(SECOND)
        q.apply(self.s)
        q.apply(self.s)
        self.assertEqual(self.s.actual[key],original)
        self.assertNotIn("Boots1",Session(self.cfg).copies)
        self.s.snapshot()
        self.s.observe([Entry(GEAR,"Boots1",partial=True,item="Boots")],[],Source("Кадр","12:10"))
        q=self.compare(SECOND)
        q.apply(self.s)
        q.apply(self.s)
        self.assertTrue(Session(self.cfg).observed[key].partial)
