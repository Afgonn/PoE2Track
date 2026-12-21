"""Progression checks across real bundled stages and isolated custom plans."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
import json

from model import SKILL, TREE, NEED, OK
from session import FLASH, Session, PRESETS, fingerprint
from companion import candidates


def skill_rows(s):
    return {r.entry.identity:r for r in s.rows if r.entry.kind==SKILL and not r.outside}


def nodes(s):
    return {r.entry.identity:r for r in s.rows if r.entry.kind==TREE and not r.outside}


class PassiveProgress(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=Path(tmp.name)/"local.json"
        self.s=Session(self.cfg)
        self.s.select_build(FLASH)

    def test_existing_marks_all_transitions(self):
        s=self.s
        for path in PRESETS:
            s.select_build(path)
            for stage in range(len(s.goal.data)-1):
                with self.subTest(path=path.stem,stage=stage):
                    s.marks={}
                    s.stage=stage
                    s.rebuild()
                    old=nodes(s)
                    expected={k:OK if i%2 else NEED for i,k in enumerate(old)}
                    s.marks[s.scope]={fingerprint(r.requirement):[expected[k],"12:35"] for k,r in old.items()}
                    s.stage+=1
                    s.change()
                    reopened=Session(self.cfg)
                    new=nodes(reopened)
                    self.assertEqual(reopened.inherited,len(old.keys() & new.keys()))
                    for k,r in new.items():
                        self.assertEqual(r.override,expected.get(k))
                        if k in old:
                            self.assertEqual(r.origin.time,"12:35")
                            self.assertIn(s.stage_label(stage),r.origin.name)
                            self.assertEqual(r in candidates(reopened,3),expected[k]==NEED)

    def test_override_undo_reset_and_skip(self):
        s=self.s
        key=next(iter(nodes(s)))
        s.set_status(nodes(s)[key],OK)
        initial=nodes(s)[key].origin.time
        s.stage=2
        s.change()
        self.assertEqual(nodes(s)[key].override,OK)
        def set_value(value):
            return s.set_many([(nodes(s)[key],value)])
        def undo(delta):
            row=nodes(s)[key]
            s.set_many([(row,delta[row.requirement])],restore=True)
        undo(set_value(None))
        self.assertIn("Акт 1",nodes(s)[key].origin.name)
        self.assertEqual(nodes(s)[key].origin.time,initial)
        set_value(NEED)
        s.stage=3
        s.change()
        self.assertEqual(nodes(Session(self.cfg))[key].override,NEED)
        s.stage=2
        s.change()
        set_value(None)
        undo(set_value(OK))
        s.stage=3
        s.change()
        self.assertIsNone(nodes(Session(self.cfg))[key].override)
        s.stage=1
        s.change()
        self.assertEqual(nodes(s)[key].override,OK)
        s.name="other"
        s.rebuild()
        self.assertFalse(s.marked)

    def test_weapon_set_gap_version_and_duplicate(self):
        s=self.s
        node="projectiles18"
        path=self.cfg.parent/"stages.zip"
        def target(n):return dict(id=node,weapon_set=n)
        with ZipFile(path,"w") as archive:
            for i,entries in enumerate([
                [target(0),target(1),target(2)],
                [dict(target(1),additional_text="New note"),target(2),target(3)],
                [target(0),target(1),target(2),target(2),target(3)],
                [target(1),target(2),target(3)]
            ]):
                archive.writestr(str(i)+".build",json.dumps(dict(name=str(i),passives=entries)))
        s.select_build(path)
        s.set_many([(r,NEED if r.entry.weapon==1 else OK) for r in nodes(s).values()])
        s.stage=2
        s.change()
        self.assertEqual({r.entry.weapon:r.override for r in nodes(s).values()},
                         {0:None,1:NEED,2:OK,3:None})
        s.set_status(next(r for r in nodes(s).values() if r.entry.weapon==2),None)
        s.stage=3
        s.change()
        self.assertEqual({r.entry.weapon:r.override for r in nodes(s).values()},
                         {1:NEED,2:None,3:None})
        s.goal.data[2].tree_version="0_4"
        s.rebuild()
        self.assertEqual(s.inherited,0)


class GemProgress(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=Path(tmp.name)/"local.json"
        self.s=Session(self.cfg)
        self.s.select_build(FLASH)

    def test_all_bundled_transitions_with_old_format(self):
        for path in PRESETS:
            for stage in range(8):
                with self.subTest(path=path.stem,stage=stage):
                    s=self.s
                    s.marks={}
                    s.select_build(path)
                    s.stage=stage
                    s.change()
                    initial=skill_rows(s)
                    wanted={key:OK if i%2 else NEED for i,key in enumerate(initial)}
                    # Simulate the mark store exactly as saved in 0.7.0.
                    s.marks[s.scope]={fingerprint(r.requirement):[wanted[k],"12:34"] for k,r in initial.items()}
                    s.stage+=1
                    s.change()
                    restored=Session(self.cfg)
                    rows=skill_rows(restored)
                    common=set(wanted)&set(rows)
                    self.assertGreater(len(common),0)
                    self.assertEqual(restored.inherited,len(common))
                    for key,r in rows.items():
                        self.assertEqual(r.override,wanted.get(key))
                        if key in common:
                            self.assertEqual(r.origin.time,"12:34")
                            self.assertIn(s.stage_label(stage),r.origin.name)
                            self.assertEqual(r in candidates(restored,1),wanted[key]==NEED)

    def test_override_reset_restart_backward_and_isolation(self):
        s=self.s
        s.stage=1
        s.change()
        key=(SKILL,"SkillGemBloodiedBlade","",0)
        s.set_status(skill_rows(s)[key],OK)
        s.stage=3
        s.change()
        self.assertEqual(skill_rows(s)[key].override,OK)
        s.stage=2
        s.change()
        s.set_status(skill_rows(s)[key],NEED)
        s.stage=3
        s.change()
        self.assertEqual(skill_rows(s)[key].override,NEED)
        s.stage=2
        s.change()
        s.set_status(skill_rows(s)[key],None)
        s=Session(self.cfg)
        self.assertIsNone(skill_rows(s)[key].override)
        s.stage=3
        s.change()
        self.assertIsNone(skill_rows(s)[key].override)
        s.stage=1
        s.change()
        self.assertEqual(skill_rows(s)[key].override,OK)
        s.name="Other"
        s.rebuild()
        self.assertFalse(s.marked)

    def test_external_archive_changed_note_rank_host_and_gap(self):
        path=self.cfg.parent/"stages.zip"
        def group(name,support):
            return {"id":name,"support_skills":[support]}
        with ZipFile(path,"w") as archive:
            for i,skills in enumerate([
                [group("SkillGemSpark","SupportGemRage")],
                [dict(group("SkillGemSpark","SupportGemRageTwo"),level_interval=[12,50],additional_text="New note"),
                 group("SkillGemIceNova","SupportGemRage")],
                ["SkillGemIceNova"],
                [group("SkillGemSpark","SupportGemRage")],
            ]):
                archive.writestr(str(i)+".build",json.dumps(dict(name=str(i),skills=skills)))
        s=self.s
        s.select_build(path)
        for key in skill_rows(s):
            s.set_status(skill_rows(s)[key],OK)
        s.stage=1
        s.change()
        self.assertEqual(s.inherited,1)
        self.assertEqual([r.entry.key for r in s.rows if r.automatic],["SkillGemSpark"])
        s.stage=3
        s.change()
        self.assertFalse(s.marked)
        s.stage=0
        s.change()
        self.assertEqual(s.marked,2)
