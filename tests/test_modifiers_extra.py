import unittest

from equipment import stat
from modifiers import TERMS, russian


class ExtraAffixes(unittest.TestCase):
    def test_defence_and_crit_aliases_keep_real_conditions(self):
        for en,ru in (("increased","увеличение"),("reduced","уменьшение")):
            armour=stat(f"27% {en} Armour and Evasion")
            crit=stat(f"10% {en} Critical Hit Chance")
            self.assertEqual(stat(f"27% {en} Armour and Evasion Rating"),armour)
            self.assertEqual(stat(f"27(20-30)% {ru} брони и уклонения"),armour)
            self.assertEqual(stat(f"10(8-12)% {ru} шанса критического удара"),crit)
            self.assertNotEqual(stat(f"10% {en} Critical Hit Chance while on Full Life"),crit)
            self.assertNotEqual(stat(f"10% {ru} шанса критического удара при полном здоровье"),crit)

    def test_build_and_clipboard_have_same_key_and_rolls(self):
        examples = [
            ("+3 to Level of all Spell Skills", "+3 к уровню всех камней умений чар"),
            ("+4 to Level of all Physical Spell Skills", "+4 к уровню всех камней умений физических чар"),
            ("+2 to Level of all Chaos Spell Skills", "+2 к уровню всех камней умений чар хаоса"),
            ("+1 to Level of all Projectile Skills", "+1 к уровню всех камней умений снарядов"),
            ("+2 to Level of all Minion Skills", "+2 к уровню всех камней умений приспешников"),
            ("16% increased Projectile Speed", "16% повышение скорости снарядов"),
            ("15% more Spell Damage", "На 15% больше урона от чар"),
            ("Minions revive 23% faster", "Приспешники воскрешаются на 23% быстрее"),
            ("Minions deal 15% increased Damage", "Приспешники имеют 15% увеличение урона"),
            ("Minions have 8% increased Attack and Cast Speed", "Приспешники имеют 8% повышение скорости атаки и сотворения чар"),
            ("30% increased Evasion and Energy Shield", "30% увеличение уклонения и энергетического щита"),
            ("17% increased Elemental Damage", "17% увеличение урона от стихий"),
        ]
        for en,ru in examples:
            with self.subTest(en=en):
                self.assertEqual(russian(en),ru)
                self.assertIn(stat(en)[0],TERMS)
                self.assertEqual(stat(en),stat(ru+" (собственное)"))
        self.assertEqual(stat("8% повышение скорости сотворения чар"),stat("8% increased Cast Speed"))

    def test_modifiers_stay_distinct(self):
        for lines in [
            ["20% increased Spell Damage", "20% more Spell Damage", "20% increased Spell Area Damage"],
            ["20% increased Projectile Speed", "20% increased Projectile Damage"],
            ["20% increased Energy Shield", "20% increased maximum Energy Shield",
             "20% increased Energy Shield Recharge Rate", "20% faster start of Energy Shield Recharge"],
            ["20% increased Elemental Damage", "20% increased Elemental Damage with Attacks", "20% increased Chaos Damage"],
            ["20% increased Attack Speed", "20% increased Attack Speed with Bows", "Minions have 20% increased Attack Speed"],
            ["+2 to Level of all "+tag+" Skills" for tag in
             ["Spell","Cold Spell","Fire Spell","Lightning Spell","Chaos Spell","Physical Spell","Minion","Projectile"]],
        ]:
            with self.subTest(lines=lines):
                for line in lines:
                    self.assertIn(stat(line)[0],TERMS)
                    self.assertEqual(stat(line),stat(russian(line)))
                self.assertEqual(len(set(stat(russian(line))[0] for line in lines)),len(lines))

    def test_conditional_and_reduced_lines_are_not_scored_as_positive(self):
        for line in ["20% reduced Damage with Bows", "Minions deal 15% increased Damage while on Full Life",
                     "12% increased Elemental Damage if you've Killed Recently"]:
            self.assertNotIn(stat(line)[0],TERMS)
            self.assertNotIn(stat(russian(line))[0],TERMS)
            self.assertEqual(stat(russian(line)),stat(line))
        self.assertEqual(stat("Minions deal 12.5% increased Damage"),("minions deal #% increased damage",(12.5,)))
