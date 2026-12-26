from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from guide import CLASSES, check_find, compare_gear
from session import Session, FLASH, QuickChange, now
from trade_clipboard import listing, looks_like_listing
from upgrade import read_item_stats

# Synthetic browser selection: two adjoining names, standalone class and pseudo-total.
ARMOUR="""Test CurtainDeath Mail
Body Armour
Armour: 415
Evasion Rating: 365
Item Level: 80
Requires: Level 75, 67 Str, 67 Dex
+102 to Armour
+80 to Evasion Rating
+170 to maximum Life
+31% to Cold Resistance
Gain Deflection Rating equal to 15% of Evasion Rating
+31% total Elemental Resistance
~b/o 3 transmute"""


class ListingTests(unittest.TestCase):
    def test_class_and_base_must_agree(self):
        ring="Rarity: Rare\nSample\nGold Ring\n+40 to maximum Life\n~price 1 ex"
        self.assertEqual(listing(ring,CLASSES).slot,"Ring")
        for raw in ("Item Class: Boots\n"+ring,
                    "Item Class: Rings\nRarity: Normal\nHardwood Targe\n+20 to maximum Life",
                    "Item Class: Bows\nRarity: Normal\nIron Greatsword\n10% increased Attack Speed"):
            with self.subTest(raw=raw),self.assertRaisesRegex(ValueError,"класс|Класс"):
                listing(raw,CLASSES)

    def test_browser_selection(self):
        for raw in (ARMOUR,ARMOUR.replace("\n","\r\n"),ARMOUR.replace("CurtainDeath","Curtain\nDeath")):
            lot=listing(raw,CLASSES)
            self.assertTrue(looks_like_listing(raw))
            self.assertEqual((lot.item.display_name,lot.item.item,lot.price,lot.slot),
                             ("Test Curtain","Death Mail","3 transmute","BodyArmour1"))
            stats,unknown,req=read_item_stats(lot.item)
            self.assertEqual(unknown,[])
            self.assertEqual(stats["броня"],(415,))
            self.assertEqual(stats["# to armour"],(102,))
            self.assertEqual(stats["#% to cold resistance"],(31,))
            self.assertEqual(req,dict(level=75,str=67,dex=67))
            self.assertFalse(any("total" in m or "transmute" in m for m in lot.item.mods))

    def test_without_price_and_localized(self):
        raw="Железная печать\nКольцо с рубином\nКольцо\nУровень предмета: 48\n+22% к сопротивлению огню"
        lot=listing(raw,CLASSES)
        self.assertEqual(lot.slot,"Ring")
        self.assertEqual(lot.price,"")
        self.assertTrue(looks_like_listing(raw))
        self.assertEqual(listing(raw+"\nЦена: 4 exalted\nSeller: Person",CLASSES).price,"4 exalted")

    def test_formatted_or_exported(self):
        boots="Item Class: Boots\nRarity: Rare\nSample\nBraced Sabatons\n--------\n20% increased Movement Speed"
        self.assertFalse(looks_like_listing(boots))
        lot=listing(boots+"\n--------\nNote: ~price 1.5 divine",CLASSES)
        self.assertEqual(lot.item.mods,("20% increased Movement Speed",))
        self.assertEqual(lot.price,"1.5 divine")
        self.assertFalse(lot.inferred)
        self.assertEqual(lot.slot,"Boots1")
        self.assertEqual(listing(boots.split("\n",1)[1],CLASSES).slot,"Boots1")

    def test_bad_input(self):
        for raw in ("", "https://pathofexile2.com/trade","@User Hi, I want to buy",
                    ARMOUR+"\n"+ARMOUR,"Death Mail\nBody Armour\nItem Level: 86\n~b/o 1 ex",
                    "Rarity: Rare\nNo Base\n--------\n+17 to Armour"):
            with self.subTest(raw=raw[:12]),self.assertRaises(ValueError):
                listing(raw,CLASSES)

    def test_listing_never_records_a_slot(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"local.json"
            s=Session(path)
            s.select_build(FLASH)
            s.stage=1
            s.change()
            s.paste_item("BodyArmour1","Item Class: Body Armours\nRarity: Magic\nVagabond Armour\n--------\n+15 to maximum Life")
            initial=path.read_bytes()
            options={}
            row,_,item,report=check_find(ARMOUR,s.rows,details=True,weapon_set=1,options=options)
            self.assertEqual(row.entry.key,"BodyArmour1")
            self.assertGreater(report.score,row.rating.score)
            change=QuickChange(s,item,options,row.entry.key,now("Example"),listing(ARMOUR,CLASSES))
            with self.assertRaises(ValueError):
                change.apply(s)
            self.assertEqual(path.read_bytes(),initial)
            self.assertEqual(s.copies["BodyArmour1"].item,"Vagabond Armour")

    def test_sets_and_rings(self):
        s=Session(None)
        s.select_build(FLASH)
        s.stage=1
        s.change()
        for raw,slot,expected in [
            ("SampleArced Blade\nTwo Hand Sword\nPhysical Damage: 30-60\n9% increased Attack Speed\n~price 2 ex","Weapon2","Offhand3"),
            ("SampleRuby Ring\nRing\n+20 to maximum Life\n~price 2 ex","Ring2","Ring1")]:
            options={}
            lot=listing(raw,CLASSES)
            selected=next(r for r in s.rows if r.entry.key==slot)
            row,_,item,_=compare_gear(lot.item,s.rows,selected,lot.slot,weapon_set=2,options=options)
            change=QuickChange(s,item,options,row.entry.key,now("Example"),lot)
            self.assertEqual(change.slot,slot)
            self.assertIn(expected,change.options)
