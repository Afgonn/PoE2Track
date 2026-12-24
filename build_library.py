"""Local build history, validated planner updates and sourced guide additions."""
from dataclasses import replace
from pathlib import Path
import re
from model import GEAR, Entry, Source
from sources import link_key, load

HANDS=("Weapon3","Offhand3")
_HAND=re.compile(r"^(?:\d+[.)]?\s+)?(?:next\s+)?(main|off)[ -]*hand\s*[-–—:·∙•⋅]?\s*set\s*(?:3|III)\b\s*[-–—:·]?\s*(.*)$",re.I)
_OTHER=re.compile(r"(?:next\s+)?(?:(?:main|off)[ -]*hand|set\s*\d|trade|match|helmet|body armour|gloves|boots|belt|amulet|(?:left|right) ring|equipment priority|expand priority|auto-sync|skill gems|item\b|empty\b|none\b)",re.I)


def priority_hands(raw):
    """Only parse explicitly labelled rows from a user-supplied selection."""
    if len(raw)>256_000:
        raise ValueError("Скопируйте только список Equipment Priority.")
    # Browser selections can wrap a slot label at the separator.
    raw=re.sub(r"(?i)\b(hand)\s*([-–—:·∙•⋅])\s*(?=set\s*(?:3|III)\b)",r"\1 \2 ",raw)
    lines=[" ".join(line.split()) for line in raw.splitlines() if line.strip()]
    found={}
    for i,line in enumerate(lines):
        match=_HAND.fullmatch(line)
        if not match:continue
        key="Offhand3" if match[1].casefold()=="off" else "Weapon3"
        name=match[2] or (lines[i+1] if i+1<len(lines) else "")
        name=re.split(r"\s+(?:Trade\b|\d+\s*%\s*Match\b)",name,1,flags=re.I)[0].strip()
        if (_OTHER.match(name) or not re.fullmatch(r"[^\W\d_][\w ’'.,\-–]{0,99}",name)
                or len(name.split())>10):
            raise ValueError("После названия руки не видно предмета. Скопируйте строки вместе с названиями.")
        if key in found and found[key].casefold()!=name.casefold():
            raise ValueError("Разные предметы для одной руки. Скопируйте только один этап.")
        found[key]=name
    if not found:
        raise ValueError("Не нашёл Main Hand или Off Hand с пометкой Set 3. Раскройте Equipment Priority и скопируйте строки вместе с названиями.")
    return tuple(found.get(key,"") for key in HANDS)


def file_hands(stage):
    return any(e.kind==GEAR and e.key in HANDS and not e.source for e in stage.entries)


def canonical(stages):
    try:
        urls={link_key(s.link) for s in stages}
        return urls.pop() if len(urls)==1 else ""
    except (ValueError,TypeError):
        return ""


def stage_key(name):
    name=name.split(" - ",1)[0].strip().casefold()
    return "endgame eviscerate swap" if name=="eviscerate swap" else name


def with_hands(stage,manual):
    # Rebuild a display snapshot only. Planner bytes are kept verbatim for in-game export.
    base=[e for e in stage.entries if not (e.kind==GEAR and e.source and e.key in HANDS)]
    if len(base)!=len(stage.entries):stage=replace(stage,entries=base)
    if not manual or file_hands(stage):return stage
    copied=manual.get("copied")
    source=Source("Equipment Priority · буфер" if copied else "Вручную · цель III",manual["time"])
    entries=[Entry(GEAR,k,item=manual[k] if copied else "",unique="" if copied else manual[k],
                   source=source,name_only=bool(copied),note="Локальное дополнение к цели этапа.")
             for k in HANDS if manual.get(k)]
    return replace(stage,entries=stage.entries+entries)


def matching_update(path,url):
    path=Path(path)
    if path.suffix.casefold() not in (".build",".zip") or not url:
        raise ValueError("Для обновления нужен экспорт ZIP или .build со ссылкой на гайд.")
    data=load(path)
    if canonical(data)!=link_key(url):
        raise ValueError("Ссылка внутри экспорта не совпадает с выбранным билдом.")
    return data


def downloaded(folder,start,url,seen):
    """Only inspect newly saved planner downloads during an explicit refresh."""
    try:
        for path in folder.iterdir():
            if path.suffix.casefold() not in (".zip",".build"):continue
            try:
                if path.is_symlink() or not path.is_file():continue
                st=path.stat()
                key=(path,st.st_mtime_ns,st.st_size)
                if max(st.st_mtime_ns,st.st_ctime_ns)<start or key in seen:continue
                seen.add(key)
                data=matching_update(path,url)
                return path,len(data)
            except Exception:
                continue
    except OSError:
        pass
    return None
