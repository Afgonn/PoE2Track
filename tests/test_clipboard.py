import unittest

from build_profile import stat
from modifiers import TERMS, russian
from sources import pob_item


class ClipboardModifiers(unittest.TestCase):
    def test_rolls_are_not_tier_limits(self):
        examples = [
            ("Добавляет от 1(1-2) до 21(17-25) урона от молнии", "Adds 1 to 21 Lightning Damage"),
            ("52(50-64)% увеличение физического урона", "52% increased Physical Damage"),
            ("5(5-7)% повышение скорости атаки", "5% increased Attack Speed"),
            ("+11(11-15)% к сопротивлению молнии", "+11% to Lightning Resistance"),
            ("+7(5-7) ко всем характеристикам", "+7 to all Attributes"),
            ("+21(20-29) к максимуму здоровья", "+21 to maximum Life"),
            ("9(5-10)% повышение скорости восстановления маны от флакона", "9% increased Flask Mana Recovery rate"),
            ("10(6-10)% повышение редкости найденных предметов", "10% increased Rarity of Items found"),
            ("+11\u00a0(11–15) % К СОПРОТИВЛЕНИЮ МОЛНИИ (собственное)", "+11% to Lightning Resistance"),
            ("+ 7(+5-+7) to [Intelligence] (implicit)", "+7 to Intelligence"),
            ("5%(5-10) increased Flask Life Recovery rate (crafted)", "5% increased Flask Life Recovery rate"),
            ("12,5(10,0-14,0)% increased [SpellDamage|Spell Damage]", "12.5% increased Spell Damage"),
            ("52(50-64)% increased Physical Damage (rune)", "52% increased Physical Damage"),
        ]
        for line, expected in examples:
            with self.subTest(line=line):
                self.assertIn(stat(line)[0], TERMS)
                self.assertEqual(stat(line),stat(expected))

    def test_keep_rolls_for_display(self):
        line="Adds 1(1-2) to 21(17-25) Lightning Damage (rune)"
        self.assertEqual(russian(line),"Добавляет от 1(1-2) до 21(17-25) урона от молнии (rune)")
        self.assertEqual(stat(russian(line)),stat(line))
        copied=pob_item("Weapon1",f"""\ufeffItem Class: Two Hand Swords
RARITY: RARE
Example Sword
Rippled Greatsword
--------
Quality: +2%
--------
{{ Prefix "Example" (Tier: 7) — Damage, Lightning, Attack }}
{line}""")
        self.assertEqual(copied.display_name,"Example Sword")
        self.assertFalse(copied.unique)
        self.assertEqual(copied.item,"Rippled Greatsword")
        self.assertEqual(copied.mods,("Quality: +2%",line))
        self.assertEqual(copied.item_class,"two hand swords")

    def test_conditions_and_unobserved_rolls_stay_unknown(self):
        for line in ["(50-64)% increased Physical Damage",
                     "5(5-7)% increased Attack Speed while on Full Life",
                     "Добавляет от 1(1-2) до 21(17-25) урона от молнии при блоке",
                     "Lightning Damage: 1-21 (augmented)"]:
            self.assertNotIn(stat(line)[0],TERMS)
        self.assertNotEqual(stat("5(5-10)% повышение скорости восстановления маны от флакона"),
                            stat("5% increased Flask Life Recovery rate"))

    def test_short_and_pob_inputs(self):
        for text in ("Rarity: Unique", "Rarity: Rare\nName\n--------\n+20 to maximum Life"):
            self.assertRaises(ValueError,pob_item,"Belt1",text)
        item=pob_item("Belt1","Rarity: RARE\nSample\nRawhide Belt\nQuality: 10\n{range:0.5}+21 to maximum Life")
        self.assertEqual(item.mods,("+21 to maximum Life",))
        self.assertEqual(item.display_name,"Sample")
