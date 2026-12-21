import base64
import tempfile
import unittest
import zlib
from collections import Counter
from pathlib import Path
from catalog import ROOT, HASH, label
from model import (EARLY,OK,NEED,SKILL,TREE,GEAR,UNKNOWN,Snapshot,Source,compare)
from sources import Watch,Log,link_key,load,planner,pob

S=Source("test","now")
DEMO=(ROOT/"demo.xml").read_text("utf8")
UPDATED=(DEMO.replace('nameSpec="Intimidate"/>','nameSpec="Intimidate"/><Gem gemId="Metadata/Items/Gem/SupportGemTireless"/>')
         .replace("5% increased Movement Speed","10% increased Movement Speed\n6% increased Rarity of Items found\n+10 to maximum Life\n+5 to Strength\n+9 to Armour\n+6 to Evasion Rating")
         .replace("59915,2455,48588","59915,2455,48588,13081"))
FILES=[ROOT/"builds/flash.zip",ROOT/"builds/bleed.zip"]


class Tests(unittest.TestCase):
    def test_links(self):
        for path,slug in zip(FILES,["fgkorbyn21-eviscerate-duelist","p4wnyhofs-explosive-bleed-master-at-arms-duelist?weaponSet=set1"]):
            goal=load(path)
            self.assertEqual(len(goal),9)
            for x in goal:
                self.assertEqual(x.link,link_key("https://mobalytics.gg/poe-2/builds/"+slug))
                self.assertTrue(all(e.key in HASH for e in x.entries if e.kind==TREE))
                self.assertEqual(x.known,{SKILL,GEAR,TREE})
                self.assertTrue(compare(load(ROOT/"demo.xml")[0],x))
            self.assertEqual({e.weapon for e in goal[-1].entries if e.kind==TREE},{0,1,2})
        for url in ["http://mobalytics.gg/poe-2/builds/a","https://mobalytics.gg.evil.com/poe-2/builds/a","file:///c:/evil"]:
            self.assertRaises(ValueError,link_key,url)

    def test_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"snap.xml"
            path.write_text(DEMO,"utf8")
            watch=Watch(path,character=True)
            before=watch.data[0]
            self.assertFalse(watch.poll())
            path.write_text("<PathOfBuilding2>","utf8")
            self.assertRaises(Exception,watch.poll)
            self.assertIs(watch.data[0],before)
            path.write_text(UPDATED,"utf8")
            self.assertTrue(watch.poll())
            for f in FILES:
                target=load(f)[0]
                for hero,want in [(before,NEED),(watch.data[0],OK)]:
                    rows=compare(hero,target)
                    for key in ["SupportGemTireless","Boots1","projectiles21_"]:
                        row=next(r for r in rows if r.entry.key==key)
                        self.assertEqual(row.state,want,(key,row))
                    print(f.stem,want,dict(Counter(r.state for r in rows)))
                    if f.stem=="bleed":
                        self.assertEqual(next(r for r in rows if r.entry.key=="SkillGemPerforate").state,EARLY)

    def test_interval_and_missing(self):
        goal=planner(b'{"name":"g","skills":[{"id":"a","level_interval":[2,9],"support_skills":[{"id":"b","level_interval":6}]},"c"],"inventory_slots":[{"inventory_id":"Boots1","additional_text":"Any boots"}]}',S)
        hero=Snapshot("x",S,4,known={SKILL})
        self.assertEqual([x.state for x in compare(hero,goal)],[NEED,EARLY,NEED,UNKNOWN])
        hero.level=10
        self.assertEqual(len(compare(hero,goal)),2)
        self.assertRaises(ValueError,load,FILES[0],character=True)

    def test_sets(self):
        spec=b'<PathOfBuilding2><Build level="15"/><Tree activeSpec="2"><Spec nodes=""/><Spec nodes="59915,2455"><WeaponSet1 nodes="59915"/><WeaponSet2 nodes="2455"/></Spec></Tree></PathOfBuilding2>'
        hero=pob(spec,S,"test")
        goal=planner(b'{"name":"a","passives":[{"id":"projectiles18","weapon_set":1},{"id":"projectiles19","weapon_set":1}]}',S)
        self.assertEqual([r.state for r in compare(hero,goal)][:2],[OK,NEED])
        self.assertEqual(hero.entries[1].weapon,2)

    def test_code(self):
        hero=pob(base64.urlsafe_b64encode(zlib.compress(DEMO.encode())),S,"test")
        self.assertEqual(hero.level,12)
        self.assertIn("Окровавленный",label(hero.entries[0].key))
        self.assertIn("Bloodied Blade",label(hero.entries[0].key))
        self.assertEqual(label("Unknown"),"Unknown")
        self.assertRaises(ValueError,pob,b'<!DOCTYPE a><PathOfBuilding/>',S,"test")

    def test_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"Client.txt"
            line="2026/12/19 14:29:00 100 0 [INFO Client 123] "
            path.write_text(line+": Test (Duelist) is now level 11\n"+line+": Other (Duelist) is now level 85\n","utf8")
            log=Log(path,"test")
            self.assertEqual(log.level[0],11)
            with path.open("a",encoding="utf8") as f:
                f.write(line+"[SCENE] Set Source [Акт 1]\n"+line+": Test (Дуэлянт) достигает 12 уровня")
            self.assertTrue(log.poll())
            self.assertEqual(log.scene[0],"Акт 1")
            self.assertEqual(log.level[0],11)
            with path.open("a",encoding="utf8") as f:
                f.write("\n")
            self.assertTrue(log.poll())
            self.assertEqual(log.level[0],12)
            self.assertFalse(log.poll())
            path.write_text(line+": Test (Duelist) is now level 13\n","utf8")
            self.assertTrue(log.poll())
            self.assertEqual(log.level[0],13)
            with path.open("a",encoding="utf8") as f:
                f.write(line.replace("INFO","DEBUG")+'Generating level 45 area "Map" with seed 1\n')
                f.write(line+": Вы получили 2 очка пассивных умений для набора оружия.\n")
            self.assertTrue(log.poll())
            self.assertIn("45",log.area[0])
            self.assertIn("набора",log.reward[0])
            self.assertEqual(log.level[0],13)

    def test_change_active_sets(self):
        hero=pob(b'<PathOfBuilding2><Build level="11"/><Skills activeSkillSet="2"><SkillSet id="1"/><SkillSet id="2"><Skill><Gem gemId="a"/><Gem gemId="support"/></Skill></SkillSet></Skills></PathOfBuilding2>',S,"test")
        goal=planner(b'{"name":"g","skills":[{"id":"b","support_skills":["support"]}]}',S)
        self.assertEqual(hero.entries[1].parent,"a")
        self.assertEqual([x.state for x in compare(hero,goal)][:2],[NEED,NEED])


if __name__=="__main__":
    unittest.main()
