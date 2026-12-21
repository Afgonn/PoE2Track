"""Run from the project with python -m tools.verify_builds INPUT OUTPUT.
Uses only explicitly supplied .build and XML fixtures. No account or clipboard.
"""
from pathlib import Path
from dataclasses import replace
import re
from build_profile import target_stat,stat,effect_kind,TERMS
import json
import hashlib
import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon
from desktop import Window, STYLE
from session import Session
from catalog import ROOT, NAMES,HASH
from equipment import evaluate
from model import KINDS, GEAR, TREE, SKILL
from tests.test_archetypes import CASES,fixture


def run(folder,out):
    inputs=sorted(p for p in folder.iterdir() if p.suffix.lower() in (".xml",".build"))
    if not inputs:raise ValueError("No build fixtures")
    out.mkdir(exist_ok=True,parents=True)
    (out/"generated").mkdir(exist_ok=True)
    cases={}
    for case in CASES:
        plan,old,new=fixture(case)
        file=out/"generated"/(case[0]+".build")
        file.write_text(json.dumps(plan),"utf8")
        cases[file]=(old,new)
    app=QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(ROOT/"data/crest.svg")))
    report=[]
    for path in [*inputs,*cases]:
        s=Session(None)
        s.animations=False
        s.select_build(path)
        goals=[e for e in s.build.entries if e.kind==GEAR]
        def minimum(m):
            return re.sub(r"\((\d+(?:\.\d+)?)[-–](\d+(?:\.\d+)?)\)",r"\1",m) if target_stat(m)!=stat(m) else m
        grades=[evaluate(e,replace(e,mods=tuple(map(minimum,e.mods))),s.analysis) for e in goals]
        stats=dict(file=path.name,synthetic=path in cases,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                   main=s.analysis.main,tags=sorted(s.analysis.tags),
                   counts={kind:sum(e.kind==kind for e in s.build.entries) for kind in KINDS},
                   tree_version=s.build.tree_version,unknown_nodes=sum(e.kind==TREE and e.key not in HASH for e in s.build.entries),
                   unknown_mods=sum(target_stat(m)[0] not in TERMS and not effect_kind(m) for e in goals if not e.unique for m in e.mods),
                   unknown_gems=sum(e.kind==SKILL and e.key not in NAMES for e in s.build.entries),
                   gear_full=sum(g.score is not None for g in grades),
                   gear_partial=sum(g.incomplete_plan for g in grades),
                   gear_unique=sum(bool(e.unique) for e in goals))
        assert all(g.score in (None,100) for g in grades)
        w=Window(s)
        try:
            for panel in (w,w.hud,w.toast,w.tip,w.find_card):
                panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
            w.resize(1240,805)
            w.show()
            app.processEvents()
            seen=set()
            for kind in KINDS:
                w.switch(kind)
                for n in ((1,2,3) if kind==GEAR else (1,)):
                    w.select_set(n)
                    app.processEvents()
                    if kind!=TREE:assert len(w.board.hit)==len(w.rows),(path.name,kind,n)
                    if kind==TREE:
                        assert sum(map(len,w.map.keys.values()))==sum(r.entry.key in HASH for r in w.rows)
                        if path.stem in ("pradagy","crossbow-merc"):
                            w.select(next(r for r in w.rows if r.entry.key.endswith(("39369","43155"))))
                            assert w.grab().save(str(out/(path.stem+".png")))
                    assert not w.grab().isNull()
                    for row in w.rows:
                        seen.add(row.requirement)
                        w.select(row)
                        w.hud.focus(row)
                        assert w.hud.row and not w.hud.grab().isNull()
            assert seen=={r.requirement for r in s.rows}
            stats['inspected']=len(seen)
            if path in cases:
                old,new=cases[path]
                w.switch(GEAR)
                for text,found,tone in [(old,new,"better"),(new,old,"worse")]:
                    s.paste_item("Weapon1",text)
                    w.refresh()
                    w.show_result(found)
                    assert w.find_card.isVisible() and w.find_card.content.decision.tone==tone
                    assert not w.find_card.grab().isNull()
                    w.dismiss_result()
                stats["up_down"]=True
            print(path.name,len(seen),stats["gear_full"],stats["gear_partial"],flush=True)
            report.append(stats)
        finally:
            w.close()
            w.deleteLater()
            app.processEvents()
    (out/"builds.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),"utf8")


if __name__=="__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))
