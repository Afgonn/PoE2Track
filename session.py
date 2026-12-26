"""State shared by the Qt dashboard, details, and overlay."""
from collections import Counter
from dataclasses import replace
from datetime import datetime
import json
from hashlib import sha256
from pathlib import Path
import hotkeys
from catalog_updates import state_dir, APP_DIR, BIN_DIR
from catalog import ROOT, SLOTS, HAND_SETS, label
from model import GEAR, SKILL, TREE, KINDS, OK, NEED, EXTRA, ABSENT, FIT, EARLY, UNKNOWN, Source, Snapshot, Entry, Row, compare
from equipment import evaluate
from item_slots import fits_slot, item_slot
from sources import Watch, Log, load, pob, pob_item, link_key, clipboard_item_text
from guide import decorate
from build_profile import profile
from build_library import canonical, file_hands, matching_update, stage_key, with_hands
from trade import LEAGUES, valid_league
from trade_clipboard import looks_like_listing

FLASH, BLEED, DEMO = ROOT/"builds/flash.zip", ROOT/"builds/bleed.zip", ROOT/"demo.xml"
PRESETS = {FLASH:"Flash Step Eviscerate",BLEED:"Explosive Bleed"}

def bundled_path(value):
    """Recognize embedded presets after moving the portable build or installing it."""
    path=Path(value)
    for asset in (*PRESETS,DEMO):
        suffix=("_internal",*asset.relative_to(ROOT).parts)
        if path.parts[-len(suffix):]==suffix:return asset
    return path


CONFIG = APP_DIR/"local.json"


def now(name):
    return Source(name,datetime.now().strftime("%d.%m.%Y %H:%M:%S"))


def fingerprint(value):
    return sha256(json.dumps(value,ensure_ascii=False).encode("utf8")).hexdigest()


def valid_mark(mark):
    return isinstance(mark,list) and len(mark)==2 and mark[0] in (OK,NEED) and isinstance(mark[1],str)


def pack_item(item):
    """Keep only the parsed slot, never a clipboard dump or a captured frame."""
    return dict(item=item.item, display_name=item.display_name, unique=item.unique,
                rarity=item.rarity, item_class=item.item_class, note=item.note,
                mods=list(item.mods), variants=list(item.variants), partial=item.partial,
                source=item.source.name, time=item.source.time)


def unpack_item(slot, data):
    if slot not in SLOTS or not isinstance(data,dict):
        return None
    fields=("item","display_name","unique","rarity","item_class","note","source","time")
    if not all(isinstance(data.get(key),str) for key in fields):
        return None
    if not isinstance(data.get("partial"),bool) or not all(
            isinstance(data.get(key),list) and all(isinstance(line,str) for line in data[key])
            for key in ("mods","variants")):
        return None
    return Entry(GEAR,slot,item=data["item"],display_name=data["display_name"],unique=data["unique"],
                 rarity=data["rarity"],item_class=data["item_class"],note=data["note"],
                 mods=tuple(data["mods"]),variants=tuple(data["variants"]),partial=data["partial"],
                 source=Source(data["source"],data["time"]))


class QuickChange:
    """One reversible local edit. A rebuild, including switching heroes, invalidates the card."""
    def __init__(self,session,item,options,slot,source,listing=None):
        self.listing=listing
        self.before=session.actual
        self.source=source
        self.rows=session.rows
        self.weapon_set=session.weapon_set
        self.options=options
        self.slot=slot
        self.item=item
        self.saved=False
        self.saved_slot=None
        self.previous=None
        if slot in HAND_SETS:
            self.options=self._hands(session)

    def _hands(self,session):
        """One comparison per hand. Avoid changing the dashboard's active set."""
        profiles={}
        options={}
        off_only=item_slot(self.item)=="Offhand"
        for key,index in HAND_SETS.items():
            if off_only and key.startswith("Weapon"):continue
            if index not in profiles:
                profiles[index]=profile(session.build,session.current.level,session.goal.data,
                                        session.main_choices.get(session.scope,""),index)
            guide=profiles[index]
            rows=[r for r in self.rows if r.entry.kind==GEAR and r.entry.key==key]
            if key==self.slot:
                row=self.options[key][0]
            elif rows:
                row=next((r for r in rows if (r.automatic or r).state!=EARLY),rows[0])
            else:
                row=Row(Entry(GEAR,key),UNKNOWN,"","",None,outside=True)
            goal=Entry(GEAR,key) if row.outside else row.entry
            equipped=self.before.get(goal.identity)
            # Dashboard ratings use its active set. Re-evaluate both items with
            # this set's passives, gear and skill choice, even when switching back.
            if not row.outside:
                row=replace(row,rating=evaluate(goal,equipped,guide))
            options[key]=row,evaluate(goal,self.item,guide)
        return options

    def current(self,session):
        return self.rows is session.rows and self.weapon_set==session.weapon_set

    def apply(self,session):
        if self.listing:
            raise ValueError("Лот можно только сравнить. После покупки скопируйте вещь из игры.")
        if (not self.current(session) or self.slot not in self.options
                or self.options[self.slot][0].entry.key!=self.slot
                or (self.saved and self.slot!=self.saved_slot)):
            raise ValueError("Данные изменились. Проверьте находку ещё раз.")
        if self.saved:
            session._set_item(self.slot,self.previous)
        else:
            if not item_slot(self.item):
                raise ValueError("Тип вещи не распознан. Укажите надетую вещь вручную в нужном слоте.")
            self.previous=session.copies.get(self.slot) or session.observed.get((GEAR,self.slot,"",0))
            session.equip_item(self.slot,self.item)
            self.saved_slot=self.slot
        self.rows=session.rows
        self.saved=not self.saved


class EmptyPlan:
    path=Path()

    def __init__(self):
        self.data=[Snapshot("Билд не выбран",Source("Нет билда","—"))]

    def poll(self):
        return False


class Session:
    def __init__(self,config=CONFIG):
        self.config=config
        self.goal=EmptyPlan()
        self.stage=0
        self.library={}
        self.books={}
        self.name=""
        self.quick=False
        self.hotkeys=hotkeys.DEFAULTS.copy()
        self.catalog_auto=False
        self.release_auto=True
        self.animations=True
        self.find_opacity=94
        self.find_seconds=6
        self.find_x=100
        self.find_y=5
        self.find_screen=-1
        self.weapon_set=1
        self.gear_list=False
        self.trade_league=LEAGUES[0]
        self.trade_exact=False
        self.trade_flexible=True
        self.lot_shortcut=True
        self.hud_options={}
        self.observed={}
        self.marks={}
        self.main_choices={}
        self.code_key=""
        self.history=[]
        self.generation=0
        self.first_run=bool(config and not config.exists())
        self.manual=self.log=self.hero=None
        self.copies={}
        self._equipment={}
        self._active_equipment=None
        self.problem=self.initial_error=""
        try:
            if config and config.is_file():
                cfg=json.loads(config.read_text("utf8"))
                self.hotkeys=hotkeys.preferences(cfg.get("hotkeys"))
                if cfg.get("build"):
                    try:
                        self.goal=Watch(bundled_path(cfg["build"]))
                    except Exception as exc:
                        self.initial_error="Не удалось загрузить билд · "+str(exc)
                self.stage=int(cfg["stage"])
                self.library={k:str(bundled_path(v)) for k,v in cfg.get("library",{}).items()}
                for path,record in cfg.get("books",{}).items():
                    if isinstance(record,dict):self.books[str(bundled_path(path))]=record
                for url,path in self.library.items():
                    self.books.setdefault(path,dict(title=PRESETS.get(Path(path),Path(path).stem),url=url))
                self.catalog_auto=cfg.get("catalog_auto") is True
                self.release_auto=cfg.get("release_auto",True) is True
                self.animations=cfg.get("animations") is not False
                self.gear_list=cfg.get("gear_list") is True
                if valid_league(cfg.get("trade_league")):
                    self.trade_league=cfg["trade_league"]
                self.trade_exact=cfg.get("trade_exact") is True
                self.trade_flexible=cfg.get("trade_flexible") is not False
                self.lot_shortcut=cfg.get("lot_shortcut") is not False
                self.quick=bool(cfg.get("quick",False))
                for key,low,high in (("find_opacity",35,100),("find_seconds",2,20),
                                     ("find_x",0,100),("find_y",0,100),("find_screen",-1,99),("weapon_set",1,3)):
                    if type(cfg.get(key)) is int:setattr(self,key,max(low,min(high,cfg[key])))
                if isinstance(cfg.get("hud"),dict):
                    self.hud_options=cfg["hud"]
                if isinstance(cfg.get("marks"),dict):
                    self.marks=cfg["marks"]
                if isinstance(cfg.get("main_choices"),dict):
                    self.main_choices=cfg["main_choices"]
                if isinstance(cfg.get("equipment"),dict):
                    self._equipment=cfg["equipment"]
                if cfg.get("hero"):
                    path=bundled_path(cfg["hero"])
                    if path!=DEMO or cfg.get("demo_selected"):
                        self.hero=Watch(path,character=True,demo=path==DEMO)
                if cfg.get("log"):
                    self.name=cfg["name"]
                    self.log=Log(cfg["log"],self.name)
        except Exception as exc:
            self.initial_error="Проверьте источники · "+str(exc)
        self.rebuild()
        self.remember()

    @property
    def empty(self):
        return isinstance(self.goal,EmptyPlan)

    @property
    def demo(self):
        return bool(self.hero and self.hero.path==DEMO)

    @property
    def guide(self):
        return not self.hero and not self.manual

    @property
    def build(self):
        return self.goal.data[self.stage]

    @property
    def title(self):
        book=self.books.get(str(self.goal.path),{})
        if book.get("scope") and book.get("title"):return book["title"]
        return PRESETS.get(self.goal.path, self.goal.path.stem if len(self.goal.data)>1 else self.build.name)

    @property
    def hero_title(self):
        return "Тестовый дуэлянт" if self.demo else self.name or ("План прокачки" if self.guide else self.current.name)

    def stage_label(self,i):
        name=self.goal.data[i].name.split(" - ")[0] if len(self.goal.data)>1 else self.build.name
        return name.replace("Act ","Акт ").replace("Lvl ","Уровень ")

    def save(self):
        self.initial_error=""
        self.remember()
        if not self.config:
            return
        cfg=dict(books=self.books,build="" if self.empty else str(self.goal.path),stage=self.stage,library=self.library,catalog_auto=self.catalog_auto,release_auto=self.release_auto,animations=self.animations,quick=self.quick,demo_selected=self.demo,
                 find_opacity=self.find_opacity,find_seconds=self.find_seconds,find_x=self.find_x,find_y=self.find_y,
                 find_screen=self.find_screen,weapon_set=self.weapon_set,gear_list=self.gear_list,equipment=self._equipment,
                 trade_league=self.trade_league,trade_exact=self.trade_exact,trade_flexible=self.trade_flexible,lot_shortcut=self.lot_shortcut,
                 name=self.name,log=str(self.log.path) if self.log else "",marks=self.marks,main_choices=self.main_choices,hud=self.hud_options,
                 hero=str(self.hero.path) if self.hero else "")
        if self.hotkeys!=hotkeys.DEFAULTS:cfg["hotkeys"]=self.hotkeys
        self.config.parent.mkdir(parents=True,exist_ok=True)
        temp=self.config.with_suffix(".tmp")
        temp.write_text(json.dumps(cfg,ensure_ascii=False),"utf8")
        temp.replace(self.config)

    def _restore_equipment(self):
        # A change in stage or target must never change which items are equipped.
        identity="demo" if self.demo else str(self.hero.path.resolve()).casefold() if self.hero else self.code_key
        key=fingerprint((self.name.strip().casefold(),identity))
        revision=list(self.hero.signature) if self.hero and not self.demo else None
        if self._active_equipment==(key,revision):
            return
        self._active_equipment=(key,revision)
        self.generation+=1
        self.copies={}
        self.observed={}
        self.history=[]
        group=self._equipment.get(key,{})
        # A newer file snapshot takes precedence, including after an offline update.
        if not isinstance(group,dict) or group.get("revision")!=revision:
            self._equipment.pop(key,None)
            return
        items=group.get("items")
        if not isinstance(items,dict):
            return
        for slot,data in items.items():
            item=unpack_item(slot,data)
            if item is None:continue
            if item.partial:self.observed[item.identity]=item
            else:self.copies[slot]=item

    def _save_equipment(self):
        key,revision=self._active_equipment
        items={slot:pack_item(item) for slot,item in self.copies.items()}
        items.update({item.key:pack_item(item) for item in self.observed.values() if item.kind==GEAR})
        previous=self._equipment
        self._equipment=previous.copy()
        if items:self._equipment[key]=dict(revision=revision,items=items)
        else:self._equipment.pop(key,None)
        try:
            self.save()
        except OSError:
            self._equipment=previous
            raise

    def poll(self):
        changed=False
        issues=[]
        for src in (self.goal,self.hero,self.log):
            if src:
                try:
                    if src.poll():
                        changed=True
                except Exception as exc:
                    issues.append(f"{src.path.name} · показаны старые данные · {exc}")
        issue="  ".join(issues)
        if changed or issue!=self.problem:
            self.problem=issue
            self.rebuild()
            return True
        return False

    def _progress_history(self,character):
        """Only continuous targets inherit. Identity includes the parent gem or weapon set."""
        carried={}
        for i,stage in enumerate(self.goal.data[:self.stage]):
            scope=fingerprint((character,*self.stage_scope(i)))
            legacy=fingerprint((character,str(self.goal.path),i,stage.name))
            marks=self.marks.get(scope,self.marks.get(legacy,{}))
            if not isinstance(marks,dict):marks={}
            following={}
            for e in stage.entries:
                if e.kind!=SKILL and not (e.kind==TREE and stage.tree_version==self.build.tree_version):continue
                key=e.identity
                # Exports can repeat a node. A duplicate with no decision must
                # not reinstate a mark explicitly cleared on this stage.
                if key not in following and key in carried:following[key]=carried[key]
                if not marks:continue
                current=marks.get(fingerprint(e.requirement))
                if current=="auto":following[key]=None
                elif valid_mark(current):following[key]=(current,i)
            carried={k:v for k,v in following.items() if v}
        return carried

    def rebuild(self):
        self._restore_equipment()
        self.stage=max(0,min(self.stage,len(self.goal.data)-1))
        if not self.empty:self.goal.data[self.stage]=with_hands(self.build,self.extra_hands())
        base=self.hero.data[0] if self.hero else self.manual
        hero=replace(base,entries=list(base.entries),known=set(base.known)) if base else Snapshot(
            self.name or "Нет снимка",Source("Нет снимка","—"),slots=set())
        if self.log and self.log.level:
            n,origin=self.log.level
            if hero.level is None or n>=hero.level:
                hero.level,hero.level_source=n,origin
        for key,item in self.copies.items():
            hero.entries=[x for x in hero.entries if x.kind!=GEAR or x.key!=key]
            hero.add(item)
            if hero.slots is not None:
                hero.slots.add(key)
        hero.entries.extend(self.observed.values())
        if TREE in hero.known and TREE in self.build.known and hero.tree_version!=self.build.tree_version:
            hero=replace(hero,warnings=[*hero.warnings,"Разные версии деревьев героя и билда. Совпадения узлов не подтверждены."])
        self.current=hero
        self.actual={x.identity:x for x in hero.entries}
        # Built-in file paths change with each release. Keep decisions across upgrades.
        character=(self.name.casefold(),str(self.hero.path) if self.hero else self.code_key)
        legacy=fingerprint((character,str(self.goal.path),self.stage,self.build.name))
        if self.demo:character=(self.name.casefold(),"builtin:demo")
        self.scope=fingerprint((character,*self.stage_scope(self.stage)))
        if self.scope!=legacy and legacy in self.marks and self.scope not in self.marks:
            self.marks[self.scope]=self.marks.pop(legacy)
        self.analysis=profile(self.build,hero.level,self.goal.data,self.main_choices.get(self.scope,""),self.weapon_set)
        self.rows=[] if self.empty else compare(hero,self.build,self.analysis)
        if self.guide:
            decorate(self.rows,self.goal.data[self.stage-1] if self.stage else None)
        # Keep the latest automatic result underneath manual decisions.
        scope_marks=self.marks.get(self.scope,{})
        if not isinstance(scope_marks,dict):scope_marks={}
        self.inherited=0
        self._prior_progress=self._progress_history(character) if self.marks else {}
        for i,row in enumerate(self.rows):
            mark=scope_marks.get(fingerprint(row.requirement)) if scope_marks else None
            source="Вручную"
            if mark is None and not row.outside and row.entry.kind in (SKILL,TREE):
                prior=self._prior_progress.get(row.entry.identity)
                if prior:
                    mark,stage=prior
                    source+=" · "+self.stage_label(stage)
                    self.inherited+=1
            if not valid_mark(mark):continue
            state=(EXTRA if mark[0]==OK else ABSENT) if row.outside else mark[0]
            self.rows[i]=replace(row,state=state,origin=Source(source,mark[1]),automatic=row)
        self.marked=sum(row.automatic is not None for row in self.rows)
        self.counts={k:Counter(r.state for r in self.rows if r.entry.kind==k) for k in KINDS}

    def choose_main(self,key):
        if key and key not in self.analysis.choices:
            raise ValueError("Этот навык недоступен на текущем этапе.")
        previous=self.main_choices
        self.main_choices=previous.copy()
        if key:self.main_choices[self.scope]=key
        else:self.main_choices.pop(self.scope,None)
        try:
            self.save()
        except OSError:
            self.main_choices=previous
            raise
        self.rebuild()

    def set_status(self,row,status):
        self.set_many([(row,status)])

    def set_many(self,items,*,restore=False):
        """Save once per stroke. Undo restores the exact local record, including absence."""
        active={id(r) for r in self.rows}
        changes={}
        for row,status in items:
            if id(row) not in active:
                raise ValueError("Данные обновились. Выберите позицию ещё раз.")
            if restore:
                if row.entry.kind!=TREE or not (status in (None,"auto") or valid_mark(status)):
                    raise ValueError("Не удалось восстановить отметку узла.")
            elif status not in (OK,NEED,None):
                raise ValueError("Неизвестный статус.")
            elif row.override==status:continue
            changes[row.requirement]=(row,status)
        if not changes:return {}
        previous=self.marks
        old=previous.get(self.scope,{})
        group=old.copy() if isinstance(old,dict) else {}
        undo={}
        stamp=now("Вручную").time
        for req,(row,status) in changes.items():
            key=fingerprint(req)
            undo[req]=group.get(key)
            if restore:
                if status is None:group.pop(key,None)
                else:group[key]=status
            elif status is None:
                if not row.outside and row.entry.identity in self._prior_progress:
                    group[key]="auto"
                else:group.pop(key,None)
            else:group[key]=[status,stamp]
        self.marks=previous.copy()
        if group:
            self.marks[self.scope]=group
        else:
            self.marks.pop(self.scope,None)
        try:
            self.save()
        except OSError:
            self.marks=previous
            raise
        self.rebuild()
        return undo

    def change(self):
        self.rebuild()
        self.save()

    def hand_revision(self):
        # A re-download may have identical .build bytes even if the website changed.
        return fingerprint((str(self.goal.path),self.goal.signature,self.stage_scope(self.stage)))

    def extra_hands(self,*,include_stale=False):
        record=self.books.get(str(self.goal.path),{})
        saved=record.get("hands",{}).get(fingerprint(self.stage_scope(self.stage)))
        if saved and (include_stale or saved.get("revision")==self.hand_revision()):
            return saved

    def set_hands(self,main,off,*,copied=False):
        if file_hands(self.build):
            raise ValueError("Набор III уже есть в файле.")
        self.remember()
        old=self.books.copy()
        path=str(self.goal.path)
        book=self.books[path]
        hands=book.get("hands",{}).copy()
        key=fingerprint(self.stage_scope(self.stage))
        if main or off:
            hands[key]=dict(Weapon3=main,Offhand3=off,time=now("Вручную").time,
                            copied=copied,revision=self.hand_revision())
        else:hands.pop(key,None)
        self.books[path]=dict(book,hands=hands)
        try:self.change()
        except OSError:
            self.books=old
            self.rebuild()
            raise

    def remember(self):
        if self.empty:return
        path=str(self.goal.path)
        title=self.title
        record=self.books.pop(path,{}).copy()
        record.update(title=title,stage=self.stage,label=self.stage_label(self.stage),
                      date=self.build.source.time,url=canonical(self.goal.data))
        self.books[path]=record
        if record["url"]:self.library[record["url"]]=path

    def forget(self,path):
        if str(path)==str(self.goal.path):raise ValueError("Сначала выберите другой билд.")
        prior=self.books.copy(),self.library
        self.books.pop(str(path),None)
        self.library={k:v for k,v in self.library.items() if v!=str(path)}
        try:self.save()
        except OSError:
            self.books,self.library=prior
            raise

    def stage_scope(self,i):
        record=self.books.get(str(self.goal.path),{})
        path=record.get("scope","builtin:"+self.goal.path.name if self.goal.path in PRESETS else str(self.goal.path))
        stage=self.goal.data[i]
        index,name=record.get("stages",{}).get(stage.name,[i,stage.name])
        return path,index,name

    def update_build(self,path):
        """Keep previous files intact. Match stages by name, never by ordinal alone."""
        url=canonical(self.goal.data)
        new=matching_update(path,url)
        old=self.goal.data
        if len(old)>1 and len(new)==1:
            raise ValueError("Это один этап. Скачайте ZIP со всеми этапами или откройте файл отдельно.")
        self.remember()
        oldpath=str(self.goal.path)
        meta=self.books[oldpath].copy()
        stages={}
        index=0
        for i,stage in enumerate(new):
            match=[j for j,x in enumerate(old) if stage_key(x.name)==stage_key(stage.name)]
            if len(match)==1 and sum(stage_key(x.name)==stage_key(stage.name) for x in new)==1:
                stages[stage.name]=self.stage_scope(match[0])[1:]
                if match[0]==self.stage:index=i
        meta.update(scope=self.stage_scope(0)[0],stages=stages,stage=index)
        import time
        folder=(self.config.parent if self.config else APP_DIR)/"plans"
        folder.mkdir(parents=True,exist_ok=True)
        folder=folder/str(time.time_ns())
        folder.mkdir()
        dest=folder/("Mobalytics"+Path(path).suffix.lower())
        # Store only validated planner payloads. Do not retain other files from a ZIP.
        if dest.suffix==".zip":
            import zipfile
            with zipfile.ZipFile(dest,"x",compression=zipfile.ZIP_DEFLATED) as z:
                for i,x in enumerate(new):z.writestr(f"{i+1:02}.build",x.planner_bytes)
        else:
            with dest.open("xb") as f:f.write(new[0].planner_bytes)
        self.select_build(dest,url,resume=True,replacing=meta)

    def select_build(self,path,link="",*,resume=False,replacing=None):
        path=Path(path)
        if self.hero and path.resolve()==self.hero.path.resolve():
            raise ValueError("Этот файл уже выбран для персонажа.")
        target=Watch(path)
        if link and canonical(target.data)!=link_key(link):
            raise ValueError("Ссылка внутри экспорта отличается. Откройте файл отдельно.")
        self.remember()
        previous=self.goal,self.stage,self.books,self.library
        self.books=dict(self.books)
        self.library=dict(self.library)
        if replacing:
            self.books.pop(str(self.goal.path),None)
            self.books[str(path)]=replacing
        record=self.books.get(str(path),{})
        self.goal,self.stage=target,record.get("stage",0) if resume else 0
        try:self.change()
        except Exception:
            self.goal,self.stage,self.books,self.library=previous
            self.rebuild()
            raise

    def by_link(self,link):
        key=link_key(link)
        if key in self.library and Path(self.library[key]).is_file():
            self.select_build(self.library[key],key,resume=True)
            return True
        for p in PRESETS:
            if load(p)[0].link==key:
                self.select_build(p)
                return True
        return False

    def snapshot(self,path=None,code=None):
        if path and Path(path).resolve()==self.goal.path.resolve():
            raise ValueError("Этот файл используется как цель.")
        watch=Watch(path,character=True,demo=Path(path)==DEMO) if path else None
        manual=pob(code.encode(),now("Код PoB2"),"Код PoB2") if code else None
        self.hero,self.manual=watch,manual
        self.code_key=fingerprint(code) if code else ""
        if self.demo:
            self.log,self.name=None,""
        self.change()

    def connect(self,path,name):
        log=Log(path,name) if path else None
        if log and (self.demo or (self.log and name.strip().casefold()!=self.name.strip().casefold())):
            self.hero=self.manual=None
            self.code_key=""
        self.log,self.name=log,name if log else ""
        self.change()

    def paste_item(self,slot,text):
        if slot not in SLOTS:raise ValueError("Выберите слот экипировки.")
        if len(text)>32000:raise ValueError("Скопируйте одну вещь через Ctrl+C.")
        text=clipboard_item_text(text)
        if looks_like_listing(text):
            raise ValueError("Лот можно только сравнить. После покупки скопируйте вещь из игры.")
        if not any(s.lstrip("\ufeff ").casefold().startswith(("rarity:","редкость:")) for s in text.splitlines()):
            raise ValueError("Скопируйте вещь из игры через Ctrl+C. Нет поля Rarity / Редкость.")
        item=pob_item(slot,text)
        self.equip_item(slot,item)

    def equip_item(self,slot,item):
        """Use the exact parsed item that was compared, even if the clipboard changed."""
        if slot not in SLOTS or item.kind!=GEAR or not item.item or item.partial:
            raise ValueError("Скопируйте вещь целиком и проверьте слот.")
        if "gem" in item.item_class or "камн" in item.item_class or "gem" in item.rarity or "камень" in item.rarity:
            raise ValueError("Скопирован камень. Для этого слота скопируйте надетую вещь через Ctrl+C.")
        match=item_slot(item)
        if match and not fits_slot(match,slot):
            raise ValueError("Тип вещи не соответствует слоту. Выберите подходящий слот.")
        self._set_item(slot,replace(item,key=slot,source=now("Буфер · вручную")))

    def clear_item(self,slot):
        """Discard the local override only. A file-backed item may reappear."""
        self._set_item(slot,None)

    def _set_item(self,slot,item):
        prior=self.copies.copy(),self.observed.copy()
        self.copies.pop(slot,None)
        self.observed.pop((GEAR,slot,"",0),None)
        if item:
            if item.partial:self.observed[item.identity]=item
            else:self.copies[slot]=item
        try:
            self._save_equipment()
        except OSError:
            self.copies,self.observed=prior
            raise
        self.rebuild()

    def reset_scan(self):
        previous=self.observed
        self.observed={}
        try:
            self._save_equipment()
        except OSError:
            self.observed=previous
            raise
        self.generation+=1
        self.history.clear()
        self.rebuild()

    def observe(self,entries,hints,src):
        if not self.guide:
            raise ValueError("Отключите демо или файл персонажа в «Мой персонаж».")
        kind=entries[0].kind
        prior=self.observed.copy()
        full={x.key for x in entries if x.kind==SKILL and not x.parent and x.note.startswith("Занято")}
        self.observed={k:v for k,v in prior.items() if not (v.kind==SKILL and v.parent in full)}
        changes=[]
        kept=[]
        for entry in entries:
            e=replace(entry,source=src)
            old=prior.get(e.identity)
            if e.kind==GEAR and e.key in self.copies:
                kept.append(label(e.key).split(" / ")[0])
                continue
            self.observed[e.identity]=e
            if not old or (old.item,old.mods,old.variants,old.note)!=(e.item,e.mods,e.variants,e.note):
                title=label(e.key).split(" / ")[0].split("  ·")[0]
                if e.kind==SKILL and e.variants:
                    title=label(e.key).split(" / ")[-1].removesuffix(" I")+" (?)"
                if e.kind==GEAR and e.item and len(entries)>1:
                    title+=" • "+e.item
                changes.append(title)
        if kind==GEAR:
            if kept:
                hints=["Сохранены вещи из буфера • "+", ".join(kept)+". Для замены скопируйте новую вещь.",*hints]
            try:
                self._save_equipment()
            except OSError:
                self.observed=prior
                raise
        self.rebuild()
        exact=sum(r.state in (OK,FIT) and r.origin is src and r.entry.kind==kind for r in self.rows)
        locked=sum(r.automatic is not None and r.automatic.origin is src for r in self.rows)
        title=f"{kind}   ·   в кадре {len(entries)}   ·   совпало {exact}"
        if locked:
            hints=[f"Сохранено ручных отметок • {locked}",*hints]
        line=("Новые и уточнённые • "+", ".join(changes[:4])+(" …" if len(changes)>4 else "")) if changes else "Без новых подтверждений"
        detail="\n".join([line,*hints])
        self.history.insert(0,f"{src}   /   {self.title} • {self.stage_label(self.stage)}\n{title}\n{detail}")
        del self.history[20:]
        return title,detail
