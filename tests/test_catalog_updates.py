import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from catalog_updates import DATA, active, read, encode, check_updates, sha, metadata, MOD_FILES, parse_mods, check_mods
from model import Source, GEAR, Entry, compare, UNKNOWN, OK
from catalog import HASH, TREE, CURRENT
from build_profile import effect_kind, stat, target_stat
from equipment import evaluate
from session import Session
from sources import pob


def xml(version, ids):
    text=f'<PathOfBuilding2><Build/><Tree activeSpec="1"><Spec treeVersion="{version}" nodes="{ids}"/></Tree></PathOfBuilding2>'
    return pob(text.encode(),Source("test","-"),"test")


class HistoricalTests(unittest.TestCase):
    def test_external_nodes(self):
        for version,ids in (
              ("0_3","43155"),
              ("0_4","39369,38493,2936,47443,55621,59542,23040,38537,13407"),
              ("0_4","61333,45702,39369,38493,2936,38537,23040,55621,46197,59542,13407")):
            snapshot=xml(version,ids)
            self.assertEqual(len(snapshot.entries),len(ids.split(",")))
            for entry in snapshot.entries:
                node=TREE[HASH[entry.key]]
                self.assertTrue(node["name"] and "x" in node and "y" in node)
                self.assertTrue(all(k.startswith(version+":") for k in node["out"]))
            self.assertTrue(all(row.state==OK for row in compare(snapshot,snapshot)))
        self.assertEqual(TREE["0_3:43155"]["name"],"Crossbow Critical Chance")
        self.assertEqual(TREE["0_4:39369"]["name"],"Struck Through")

    def test_mismatch_and_unavailable(self):
        goal=xml("0.4.0","39369")
        rows=compare(xml("0_3","43155"),goal)
        self.assertEqual([x.state for x in rows],[UNKNOWN])
        h=next(h for h,n in TREE.items() if h.isdecimal() and n.get("id") and not n.get("isAscendancyStart") and n.get("classStartIndex") is None)
        unavailable=xml("9_9",h)
        self.assertTrue(unavailable.warnings)
        self.assertEqual(compare(xml(CURRENT,h),unavailable)[0].state,UNKNOWN)

    def test_mod_range_only_on_goal(self):
        line="+(20-30)% to Lightning Resistance"
        self.assertEqual(target_stat(line),stat("+20% to Lightning Resistance"))
        self.assertNotEqual(target_stat(line),stat(line))
        def item(mod):return Entry(GEAR,"Boots1",mods=(mod,))
        self.assertEqual(evaluate(item(line),item("+10% to Lightning Resistance")).score,50)
        self.assertIsNone(evaluate(item(line),item(line)).score)
        self.assertEqual(target_stat("+(30-20)% to Lightning Resistance"),stat("+(30-20)% to Lightning Resistance"))

    def test_conditional_effect_not_graded(self):
        line="54% more Recovery if used while on Low Mana"
        self.assertIn("PoB2",effect_kind(line))
        item=Entry(GEAR,"Flask1",mods=(line,"+15 to maximum Life"))
        result=evaluate(item,item)
        self.assertTrue(result.incomplete_plan)
        self.assertIsNone(result.score)
        self.assertFalse(next(a for a in result.affixes if a.target==line).met)


class CatalogUpdates(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache=Path(directory.name)
        self.builtin=metadata(DATA/"catalog.json")
        self.mods=self.builtin["mods"]["commit"]
        self.payload=read(DATA/"tree.json")+b" "
        self.version="1.1.0"
        self.rev="1"
        self.requests=[]

    def fake(self,url,*args):
        self.requests.append(url)
        if "commits?" in url:return encode([{"sha":self.rev*40,"commit":{"message":self.version+" test"}}])
        if "git/ref" in url:return encode({"object":{"sha":self.mods}})
        if url.endswith("/data.json"):return self.payload
        return self.mods_data(url.rsplit("/",1)[1])

    @staticmethod
    def mods_data(filename):
        rows=["return {"]
        for i in range(40):
            phrase='"(1-2)% increased '+filename+' Property '+('x'*i)+'"'
            rows.append(phrase+',' if filename=="ModRunes.lua" else '["a"] = { affix = "", '+phrase+', statOrder = 1 },')
        return ("\n".join(rows)+"\n}").encode()

    def test_local_default_and_setting(self):
        path=self.cache/"local.json"
        s=Session(path)
        self.assertFalse(s.catalog_auto)
        s.catalog_auto=True
        s.save()
        self.assertTrue(Session(path).catalog_auto)

    def test_bad_tree_does_not_block_mods_or_overwrite_last_good(self):
        result=check_updates(self.cache,self.fake)
        self.assertEqual((result["tree"],result["mods"]),("updated","current"))
        expected=sha(self.payload)
        self.rev="2"
        self.version="1.2.0"
        self.payload=b'{}'
        self.mods="3"*40
        result=check_updates(self.cache,self.fake,force=True)
        self.assertEqual((result["tree"],result["mods"]),("failed","updated"))
        self.assertEqual(active("tree",self.cache)[0]["digest"],expected)
        self.assertEqual(len(active("mods",self.cache)[1]),240)
        self.assertTrue(all("https://" in url for url in self.requests))
        self.assertTrue(any(self.mods+"/src/Data" in url for url in self.requests))

    def test_cadence_and_offline(self):
        first=check_updates(self.cache,self.fake)
        calls=len(self.requests)
        self.assertEqual(check_updates(self.cache,self.fake),first)
        self.assertEqual(len(self.requests),calls)
        def offline(*args):raise TimeoutError()
        result=check_updates(self.cache,offline,True)
        self.assertEqual((result["tree"],result["mods"]),("failed","failed"))
        self.assertEqual(active("tree",self.cache)[0]["digest"],sha(self.payload))

    def test_fallbacks(self):
        check_updates(self.cache,self.fake)
        old=sha(self.payload)
        self.payload+=b"\n"
        self.rev="2"
        self.version="1.2.0"
        self.assertEqual(check_updates(self.cache,self.fake,True)["tree"],"updated")
        (self.cache/(sha(self.payload)+".json")).write_bytes(b"broken")
        self.assertEqual(active("tree",self.cache)[0]["digest"],old)
        (self.cache/"tree-previous.json").write_bytes(b"broken")
        self.assertEqual(active("tree",self.cache)[0],self.builtin["tree"])

    def test_invalid_mod_source(self):
        with self.assertRaises(ValueError):
            parse_mods({k:b'return { os.execute("invalid") }' for k in MOD_FILES})
        with self.assertRaises(ValueError):check_mods(b"{}")
