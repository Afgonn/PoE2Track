"""Guide-only features: no assumptions about equipped items or learned skills."""
from pathlib import Path
import re
import string
from catalog import label, in_set, SLOTS
from model import GEAR, SKILL, EARLY, UNKNOWN, Entry, Row
from sources import pob_item, clipboard_item_text
from equipment import evaluate, WEAPON_ALIASES, OFFHAND_TYPES, weapon_class
from trade_clipboard import listing, looks_like_listing

PLAN="В плане"
NEW="Новое"
REVISED="Изменено"
GUIDE=(NEW,REVISED,PLAN)


def find_client_log():
    locations=[Path("Program Files (x86)/Steam/steamapps/common"),Path("Steam/steamapps/common"),
               Path("SteamLibrary/steamapps/common"),Path("Program Files (x86)/Grinding Gear Games"),
               Path("Games"),Path("Epic Games")]
    for drive in string.ascii_uppercase[2:]:
        root=Path(drive+":/")
        for location in locations:
            path=root/location/"Path of Exile 2/logs/Client.txt"
            try:
                if path.is_file():
                    return path
            except OSError:
                continue
    return None


def decorate(rows,previous):
    old={}
    if previous:
        for e in previous.entries:
            old.setdefault(e.identity,[]).append(e)
    for row in rows:
        if row.origin is not None or row.state!=UNKNOWN:
            continue
        entry=row.entry
        prior=old.get(entry.identity,[])
        if previous is not None and not prior:
            row.state=NEW
        elif prior and entry.kind==GEAR and all(
                (p.item,p.unique,p.mods,p.note)!=(entry.item,entry.unique,entry.mods,entry.note) for p in prior):
            row.state=REVISED
        else:
            row.state=PLAN


def save_stage(build,directory):
    if not build.planner_bytes:
        raise ValueError("Для этого этапа нет исходного файла .build.")
    title=re.sub(r'[^\w .()-]+','-',build.name).strip(". ")[:80] or "Этап"
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    for i in range(1,1000):
        name="PoE2Track - "+title+("" if i==1 else f" ({i})")+".build"
        dest=directory/name
        try:
            with dest.open("xb") as f:
                f.write(build.planner_bytes)
            return dest,True
        except FileExistsError:
            if not dest.is_symlink() and dest.is_file() and dest.stat().st_size==len(build.planner_bytes) and dest.read_bytes()==build.planner_bytes:
                return dest,False
    raise ValueError("Выберите другую папку.")


CLASSES={
    "Boots1":("boots","сапоги","ботинки","обувь"),
    "Helm1":("helmets","шлемы"),
    "Gloves1":("gloves","перчатки"),
    "BodyArmour1":("body armours","нательные доспехи","доспехи"),
    "Ring":("rings","кольца"),
    "Amulet1":("amulets","амулеты"),
    "Belt1":("belts","пояса"),
    "Charm":("charms","обереги"),
    "Flask1":("life flasks","флаконы жизни"),
    "Flask2":("mana flasks","флаконы маны"),
    "Offhand":tuple(name for name,cls in WEAPON_ALIASES.items() if cls in OFFHAND_TYPES),
    "Weapon":tuple(name for name,cls in WEAPON_ALIASES.items() if cls not in OFFHAND_TYPES)
}


def check_find(raw,rows,selected=None,*,details=False,weapon_set=None,options=None):
    """Return a short verdict without recording anything on the character."""
    if not raw or len(raw)>32000:
        raise ValueError("Скопируйте вещь или камень в игре через Ctrl+C.")
    if looks_like_listing(raw):
        lot=listing(raw,CLASSES)
        return compare_gear(lot.item,rows,selected,lot.slot,details=details,weapon_set=weapon_set,options=options)
    raw=clipboard_item_text(raw)
    lines=raw.splitlines()
    if not lines:
        raise ValueError("Буфер пуст. Скопируйте предмет через Ctrl+C.")
    header=next((i for i,x in enumerate(lines) if x.startswith(("rarity:","редкость:"))),None)
    top=lines[header+1:header+3] if header is not None else lines[:2]
    choices={x.casefold() for x in top if not x.startswith("---")}
    gems=[r for r in rows if r.entry.kind==SKILL and r.target!="В этапе не задано" and any(
          part.casefold() in choices for part in label(r.entry.key).split(" / "))]
    if gems:
        row=gems[0]
        possible=[]
        for gem in gems:
            if gem.entry.parent:
                possible.append("Поддержка → "+label(gem.entry.parent))
            else:
                supports=[label(r.entry.key).split(" / ")[0] for r in rows if r.entry.parent==gem.entry.key and r.state!=EARLY]
                possible.append("Поддержки · "+", ".join(supports) if supports else "Основной навык этапа")
            if gem.entry.start:
                possible[-1]+=f"   ·   с ур. {gem.entry.start}"
        result=row,"\n".join(dict.fromkeys(possible))
        return (*result,None,None) if details else result
    if header is None or len(lines)<=header+1:
        raise ValueError("Нет совпадения. Скопируйте предмет через Ctrl+C или найдите камень по названию.")
    item_class=next((l.split(":",1)[1].strip().casefold() for l in lines[:header]
                     if l.casefold().startswith(("item class:","класс предмета:","класс предметов:"))),"")
    rarity=lines[header].split(":",1)[1].strip().casefold()
    if "gem" in item_class or "камн" in item_class or "gem" in rarity or "камень" in rarity:
        raise ValueError("Камень не найден на этапе. Проверьте название через поиск RU / EN.")
    if rarity not in ("normal","magic","rare","unique","relic","обычный","магический","волшебный","редкий","уникальный","нормальный"):
        raise ValueError("Формат предмета не распознан.")
    if rarity in ("rare","unique","relic","редкий","уникальный") and (len(top)<2 or top[1].startswith("---")):
        raise ValueError("В скопированном предмете нет названия базы.")
    item=pob_item("",raw)
    key=next((k for k,variants in CLASSES.items() if item_class.replace("-"," ") in variants),None)
    if options is not None and not key and (family:=weapon_class(item)):
        key="Offhand" if family in OFFHAND_TYPES else "Weapon"
    return compare_gear(item,rows,selected,key,details=details,weapon_set=weapon_set,options=options)


def compare_gear(item,rows,selected,key,*,details=True,weapon_set=None,options=None):
    item_class=item.item_class
    choices={name.casefold() for name in (item.item,item.display_name) if name}
    targets=[r for r in rows if r.entry.kind==GEAR and (weapon_set is None or in_set(r.entry.key,weapon_set))]
    by_name=[r for r in targets if (r.entry.unique or r.entry.item or (r.entry.note.splitlines() or [""])[0]).casefold() in choices]
    candidates=[r for r in targets if r.entry.key.startswith(key) or
                (key=="Weapon" and r.entry.key.startswith("Offhand") and (r.entry.item or r in by_name))] if key else by_name
    if not candidates and not key and not item_class and selected and selected in targets:
        candidates=[selected]
    # The interactive comparison can record a known slot even without a goal.
    # Preserve the default scorer and preferred slot for existing callers.
    extras=[]
    if options is not None and key and weapon_set:
        for slot in SLOTS:
            if not in_set(slot,weapon_set) or not slot.startswith(key):continue
            if slot=="Ring3" and not any(r.entry.key==slot for r in targets):continue
            if not any(r.entry.key==slot for r in candidates):
                extras.append(Row(Entry(GEAR,slot),UNKNOWN,"","",None,outside=True))
        if not candidates:candidates,extras=extras,[]
    if not candidates and weapon_set and key in ("Weapon","Offhand"):
        roman=("I","II","III")[weapon_set-1]
        raise ValueError(f"В наборе {roman} нет цели и надетой вещи для этого слота. Выберите набор в «Экипировке» или укажите надетую вещь.")
    if not candidates:
        raise ValueError("Для этого типа нет подходящего слота. Выберите слот на вкладке «Экипировка» и повторите проверку.")
    def rate(row):
        # A saved slot outside the guide is a baseline, never a build requirement.
        goal=Entry(GEAR,row.entry.key) if getattr(row,"outside",False) else row.entry
        return evaluate(goal,item,row.rating.guide if row.rating else None)
    grades={id(r):rate(r) for r in candidates+extras}
    if options is not None and (key or by_name):
        for r in candidates+extras:
            if r.entry.key in SLOTS:
                options.setdefault(r.entry.key,(r,grades[id(r)]))
    def score(row):
        report=grades[id(row)]
        before=row.rating.score if row.rating else None
        delta=report.score-before if before is not None and report.score is not None else -101
        return (not report.blocked, bool(row.entry.unique and row in by_name),
                row is selected and key in ("Ring","Weapon","Offhand","Charm"),
                getattr(row,"has_item",False), row.state!=EARLY, before is not None, not getattr(row,"outside",False),
                delta, report.score if report.score is not None else -1, row in by_name)
    row=max(candidates,key=score)
    target=row.entry
    report=grades[id(row)]
    if options is not None and row.entry.key in options:
        options[row.entry.key]=(row,report)
    hint="Вне плана" if getattr(row,"outside",False) else target.unique or target.item or "цель этапа"
    summary=[label(target.key).split(" / ")[0]+"   ·   "+hint]
    if row.state==EARLY:
        summary.append(f"По плану с уровня {target.start}")
    if report.score is not None:
        summary.append(f"{report.score} / 100   ·   {report.verdict}")
        if row.rating and row.rating.score is not None:
            summary.append(f"На герое {row.rating.score} / 100   ·   разница {report.score-row.rating.score:+d}")
        goals=[a for a in report.affixes if a.weight]
        summary.append(report.coverage)
        summary.append("На вещи → цель этапа")
        for a in goals[:5]:
            summary.append(("✓ " if a.met else "◆ " if a is report.next_affix else "• " if a.found else "? ")+a.comparison)
        if report.next_affix:summary.append("◆ В первую очередь")
        summary.append((report.rarity+"  ·  " if report.rarity else "")+"Редкость баллов не даёт.")
    else:
        summary.extend([report.verdict,report.tip])
    result=row,"\n".join(summary)
    return (*result,item,report) if details else result
