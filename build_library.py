"""Local build history, validated planner updates and sourced guide additions."""
from dataclasses import replace
from pathlib import Path
from model import GEAR, Entry, Source
from sources import link_key, load

FLASH_LINK="https://mobalytics.gg/poe-2/builds/fgkorbyn21-eviscerate-duelist"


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
    base=[e for e in stage.entries if not (e.kind==GEAR and e.source and e.key in ("Weapon3","Offhand3"))]
    if len(base)!=len(stage.entries):stage=replace(stage,entries=base)
    if any(e.kind==GEAR and e.key in ("Weapon3","Offhand3") for e in stage.entries):return stage
    if not manual:return supplement(stage)
    source=Source("Вручную · цель III",manual["time"])
    entries=[Entry(GEAR,k,unique=manual[k],source=source,note="Локальное дополнение к цели этапа.")
             for k in ("Weapon3","Offhand3") if manual.get(k)]
    return replace(stage,entries=stage.entries+entries)


def supplement(stage):
    # This reviewed exception belongs to the guide, never to the original .build bytes.
    if (canonical([stage])!=FLASH_LINK or stage_key(stage.name)!="endgame eviscerate swap"
            or any(e.kind==GEAR and e.key in ("Weapon3","Offhand3") for e in stage.entries)):
        return stage
    source=Source("Гайд и снимок Mobalytics · набор III","24.12.2026")
    hands=[Entry(GEAR,k,unique="Greentusk",item="Sanctuary Sword",source=source,
                 note="Набор III для Engage. Дополнение по гайду и снимку, в экспорте его нет.")
           for k in ("Weapon3","Offhand3")]
    return replace(stage,entries=stage.entries+hands)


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
