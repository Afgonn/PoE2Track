"""Public website payload tests. No browser, login or game client required."""
import base64
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit

from model import GEAR, Entry, SKILL
from session import Session, PRESETS, FLASH
from sources import load
from trade import BASES, LEAGUES, search


def unpack(link):
    url = urlsplit(link)
    assert url.scheme == "https" and url.netloc == "pathofexile2.com"
    assert not url.fragment and not url.query
    return json.loads(gzip.decompress(base64.urlsafe_b64decode(url.path.split("/")[-1]+"===")))


class TradeTest(unittest.TestCase):
    def test_armour_and_critical_chance_ids(self):
        for key,stat_id,lines in (
            ("Helm1","explicit.stat_2451402625",("27% increased Armour and Evasion",
                "27% increased Armour and Evasion Rating","27% увеличение брони и уклонения")),
            ("Helm1","explicit.stat_587431675",("10% increased Critical Hit Chance",
                "10% увеличение шанса критического удара")),
            ("Weapon1","explicit.stat_2375316951",("10% increased Critical Hit Chance",
                "10% увеличение шанса критического удара")),
        ):
            for line in lines:
                goal=Entry(GEAR,key,item="Arced Blade" if key=="Weapon1" else "",mods=(line,))
                self.assertEqual([f.id for f in search(goal).filters],[stat_id],line)
        conditional=Entry(GEAR,"Helm1",mods=("10% increased Critical Hit Chance while on Full Life",))
        self.assertFalse(search(conditional).filters)

    @classmethod
    def setUpClass(cls):
        cls.goals = {e.key:e for e in load(FLASH)[1].entries if e.kind==GEAR}

    def test_sword_website_payload(self):
        # Decoded public Trade link from the planner. Compare the JSON, not gzip bytes.
        link = search(self.goals["Weapon1"]).url(LEAGUES[0])
        self.assertIn("/trade/search/poe2/Conquerors%20of%20Wraeclast/",link)
        self.assertEqual(unpack(link),{
            "status":{"option":"securable"},
            "stats":[{"type":"and","filters":[
                {"id":"explicit.stat_3336890334","value":{"min":1}},
                {"id":"explicit.stat_1509134228","value":{"min":65}},
                {"id":"explicit.stat_210067635","value":{"min":8}}]}],
            "filters":{"type_filters":{"filters":{"category":{"option":"weapon.twosword"}}}}})

    def test_boots_modes(self):
        plan = search(self.goals["Boots1"])
        self.assertEqual([(f.id,f.minimum) for f in plan.filters],[
            ("explicit.stat_3299347043",40),("pseudo.pseudo_total_elemental_resistance",6),
            ("explicit.stat_3261801346",9),("explicit.stat_2250533757",15)])
        self.assertEqual(plan.category,"armour.boots")
        self.assertEqual(BASES[plan.base]["Evasion"],35)
        self.assertNotIn("type",plan.query())
        self.assertEqual(plan.query(True)["type"],"Braced Sabatons")
        self.assertEqual(plan.query(selected={}),{"type":"Braced Sabatons","status":{"option":"securable"}})
        self.assertEqual(plan.query(selected={3:10})["stats"][0]["filters"],
                         [{"id":"explicit.stat_2250533757","value":{"min":10}}])
        strict = search(self.goals["Boots1"],False)
        self.assertTrue(strict.filters[1].id.startswith("explicit."))
        self.assertEqual(strict.filters[1].minimum,6)

    def test_local_and_global_mods(self):
        self.assertIn("explicit.stat_681332047",[x.id for x in search(self.goals["Gloves1"]).filters])
        self.assertIn("explicit.stat_3032590688",[x.id for x in search(self.goals["Ring1"]).filters])
        mods=("8% повышение скорости атаки","15% reduced Attribute Requirements")
        entry = Entry(GEAR,"Offhand3",item="Arced Blade",mods=mods)
        filters = unpack(search(entry).url("Standard"))["stats"][0]["filters"]
        self.assertEqual(filters,[{"id":"explicit.stat_210067635","value":{"min":8}},
                                  {"id":"explicit.stat_3639275092","value":{"max":-15}}])

    def test_unique_and_charm(self):
        self.assertEqual(search(self.goals["Charm1"]).query()["type"],"Sapphire Charm")
        for entry in (Entry(GEAR,"Weapon3",unique="Greentusk"),Entry(GEAR,"Offhand3",item="Greentusk",name_only=True)):
            self.assertEqual(search(entry).query(),{
                "status":{"option":"securable"},"name":"Greentusk",
                "stats":[{"type":"and","filters":[]}],
                "filters":{"type_filters":{"filters":{"rarity":{"option":"unique"}}}}})

    def test_no_data_leaks_or_arbitrary_navigation(self):
        entry = Entry(GEAR,"Boots1",item="Braced Sabatons",mods=("unknown 11",),
                      note="private",display_name="private")
        plan = search(entry)
        self.assertEqual(plan.skipped,entry.mods)
        self.assertNotIn("private",str(unpack(plan.url("Hardcore"))))
        for bad in ("..","Standard#123","a/b","abc?d","file:///foo",""):
            with self.assertRaises(ValueError):
                plan.url(bad)
        for empty in (Entry(GEAR,"Weapon3",note="https://example.com"),Entry(SKILL,"Boots1",item="Braced Sabatons")):
            self.assertFalse(search(empty).available)
            with self.assertRaises(ValueError):
                search(empty).url("Standard")
        with self.assertRaises(ValueError):
            search(self.goals["Boots1"]).query(selected={0:float("nan")})

    def test_save_reload(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"local.json"
            s=Session(path)
            s.trade_league="Standard"
            s.trade_flexible=False
            s.trade_exact=True
            s.save()
            restored=Session(path)
            self.assertEqual((restored.trade_league,restored.trade_exact,restored.trade_flexible),
                             ("Standard",True,False))

    def test_all_example_stages(self):
        for path in PRESETS:
            for stage in load(path):
                for entry in stage.entries:
                    if entry.kind!=GEAR:continue
                    with self.subTest(path=path.name,stage=stage.name,slot=entry.key):
                        for flexible in (True,False):
                            plan=search(entry,flexible)
                            self.assertTrue(plan.available)
                            query=unpack(plan.url("Standard"))
                            self.assertTrue(query.keys() & {"name","type","stats"})
                            if not plan.unique:
                                self.assertLessEqual(len(plan.filters)+len(plan.skipped),len(entry.mods))
