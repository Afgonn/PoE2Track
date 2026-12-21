import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import zstandard
import ru_catalog as ru
from catalog import HASH, TREE as NODES, label
from catalog_updates import encode, sha, check_updates
from model import OK, NEED, TREE
from modifiers import russian, normalized_mod
from session import FLASH, Session


class LocaleTest(TestCase):
    def test_passive_and_effect(self):
        self.assertIn("Рикошет",label("projectiles28_"))
        self.assertIn("Ricochet",label("projectiles28_"))
        self.assertIn("самострелами",ru.from_en("10% increased Critical Hit Chance with Crossbows"))
        self.assertEqual(ru.from_en("+(20-30)% to Lightning Resistance"),"+(20-30)% к сопротивлению молнии")
        self.assertEqual(ru.from_en("Adds 1(1-2) to 21(17-25) Lightning Damage"),"Добавляет от 1(1-2) до 21(17-25) урона от молнии")
        self.assertIsNone(ru.from_en("8% increased Unknown Test Damage"))
        self.assertNotIn("First Blood",ru.PASSIVES)

    def test_aliases_and_headers(self):
        self.assertEqual(normalized_mod("Уровень предмета: 18"),"Уровень предмета: 18")
        self.assertEqual(normalized_mod("+6% к сопротивлению всем стихиям"),"+6% to all Elemental Resistances")
        self.assertEqual(russian("20% reduced Damage with Bows"),"20% уменьшение урона луками")

    def test_complete_composite_lines(self):
        self.assertEqual(russian("Evasion: 95"),"Уклонение: 95")
        self.assertEqual(russian("Corrupted"),"Осквернено")
        self.assertEqual(russian("Grants Skill: Spear Throw"),"Дарует умение: Бросок копья")
        self.assertEqual(russian("Bonded: +15 to maximum Life"),"Связаны: +15 к максимуму здоровья")
        self.assertEqual(russian("Allocates Ricochet"),"Активирует Рикошет")
        self.assertEqual(russian("Bonded: unknown effect"),"Bonded: unknown effect")

    def test_ambiguity_order_and_units(self):
        table=ru.index([("{1} of {0}","{0} из {1}"),("bad +{0}","Плохо {0}"),
                   ("a {0}","А {0}"),("A {0}","Б {0}"),("loss {0}%","Потери {0}")])
        self.assertEqual(ru.translate("2 of 8",table),"8 из 2")
        for text in ("bad +9","a 5","loss 10%","loss -3%"):
            self.assertIsNone(ru.translate(text,table))

    def test_update_then_broken_locale(self):
        pack=dict(ru.DATA_RU,locale="ru",game="poe2",version="2.0.0.0")
        pack["passives"]=dict(pack["passives"],Example="Пример")
        raw=zstandard.ZstdCompressor().compress(encode(pack))
        record=dict(hash=sha(raw),size=len(raw),hasDat=True)
        requested=[]
        def download(url,limit):
            requested.append(url)
            if url==ru.MANIFEST:return encode(dict(game="poe2",version=pack["version"],files=dict(ru=record)))
            if url.startswith(ru.PACK):return raw
            raise TimeoutError()
        with TemporaryDirectory() as d:
            cache=Path(d)
            result=check_updates(cache,download,True)
            self.assertEqual(result["ru"],"updated")
            self.assertEqual(result["mods"],"failed")
            self.assertEqual(ru.load(cache)[1]["passives"]["Example"],"Пример")
            self.assertFalse(ru.update(cache,download))
            self.assertEqual(requested[-1],ru.MANIFEST)
            record["hash"]="0"*64
            self.assertRaises(ValueError,ru.update,cache,download)
            self.assertEqual(ru.load(cache)[1]["passives"]["Example"],"Пример")
            (cache/(ru.load(cache)[0]["digest"]+".json")).write_bytes(b"broken")
            self.assertNotIn("Example",ru.load(cache)[1]["passives"])

    def test_invalid_identity(self):
        info=dict(hash="../untrusted",size=500,hasDat=True)
        self.assertRaises(ValueError,ru.manifest,encode(dict(files=dict(ru=info),game="poe2",version="3.1.0")))


class TreeEditTest(TestCase):
    def goals(self,s):
        return [r for r in s.rows if r.entry.kind==TREE and not r.outside]

    def test_single_save_and_reload(self):
        with TemporaryDirectory() as d:
            path=Path(d)/"local.json"
            s=Session(path)
            s.select_build(FLASH)
            s.stage=1
            s.rebuild()
            items=self.goals(s)[:7]
            with patch.object(s,"save",wraps=s.save) as save:
                undo=s.set_many([(r,OK) for r in items])
                save.assert_called_once()
            self.assertEqual(len(undo),7)
            reopened=Session(path)
            self.assertEqual(sum(r.state==OK for r in self.goals(reopened)),7)
            reopened.stage=2
            reopened.rebuild()
            self.assertEqual(sum(r.override==OK for r in self.goals(reopened)),7)
            self.assertEqual(reopened.inherited,7)
            s.set_many([(r,undo[r.requirement]) for r in self.goals(s) if r.requirement in undo],restore=True)
            self.assertFalse(Session(path).marked)

    def test_reject_stale_rows_and_failed_write(self):
        s=Session(None)
        s.select_build(FLASH)
        stale=self.goals(s)[0]
        s.rebuild()
        current=self.goals(s)[0]
        self.assertRaises(ValueError,s.set_many,[(current,OK),(stale,OK)])
        self.assertFalse(s.marks)
        with patch.object(s,"save",side_effect=OSError()):
            self.assertRaises(OSError,s.set_many,[(current,NEED)])
        self.assertFalse(s.marks)
        self.assertFalse(s.marked)
