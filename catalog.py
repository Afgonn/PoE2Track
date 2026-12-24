"""Offline identifiers. Never execute Lua from the data catalog."""
import json
import gzip
from catalog_updates import active, series, DATA, BUNDLED, CACHE, read, sha, metadata, check_tree
import re
from collections import defaultdict
from pathlib import Path
from ru_catalog import PASSIVES

ROOT = Path(__file__).resolve().parent
TREE_INFO,TREE=active("tree")
MOD_INFO,MOD_INDEX=active("mods")
CURRENT=series(TREE_INFO["version"])
HASH={v["id"]:k for k,v in TREE.items() if v.get("id")}
ARCHIVES={"0_3","0_4","0_5"}
_LOADED=set()


def tree_for(version):
    """Historical hashes live in their own namespace, including the graph edges."""
    if version==CURRENT:return TREE
    if version in _LOADED:return TREE
    if version in ARCHIVES:
        nodes=json.loads(gzip.decompress((DATA/(version+".json.gz")).read_bytes()))
    elif version==series(BUNDLED):
        nodes=json.loads((DATA/"tree.json").read_bytes())["nodes"]
    elif re.fullmatch(r"\d{1,3}_\d{1,3}",version):
        digest=metadata(CACHE/("series-"+version+".json")).get("digest")
        if not isinstance(digest,str) or not re.fullmatch("[a-f0-9]{64}",digest):return {}
        try:
            raw=read(CACHE/(digest+".json"))
            if sha(raw)!=digest:return {}
            nodes=check_tree(raw)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):return {}
    else:return {}
    prefix=version+":"
    for h,v in nodes.items():
        if not h.isdecimal():continue
        key=prefix+h
        v["id"]=key
        for direction in ("in","out"):
            v[direction]=[prefix+str(k) for k in v.get(direction,[]) if str(k).isdecimal()]
        for edge in v.get("connections",[]):edge["to"]=prefix+str(edge["to"])
        TREE[key]=v
        HASH[key]=key
    _LOADED.add(version)
    return TREE


def tree_key(version,h):
    return h if version==CURRENT else version+":"+h


RU = {
    "Parry": "Парирование",
    "Bloodied Blade": "Окровавленный клинок", "Charged Slash": "Заряженный разрез",
    "Perforate": "Перфорация", "Intimidate": "Устрашение", "Engage": "Наступление",
    "Herald of Blood": "Вестник крови", "Herald of Thunder": "Вестник грома",
    "Eviscerate": "Потрошение", "Rending Dash": "Разрывающий рывок",
    "Rapid Attacks I": "Быстрые атаки I", "Rapid Attacks II": "Быстрые атаки II",
    "Rage I": "Свирепость I", "Rage III": "Свирепость III", "Tireless": "Неутомимость",
    "Brutality I": "Жестокость I", "Brutality II": "Жестокость II",
    "Magnified Area I": "Увеличенная область I", "Magnified Area II": "Увеличенная область II",
    "Elemental Armament I": "Стихийное оружие I", "Lightning Attunement": "Власть молний",
    "Open Wound": "Открытая рана", "Remorseless": "Беспощадный",
    "Projectile Damage": "Урон снарядами", "Concentrated Area": "Средоточие",
    "Crescendo I": "Крещендо I", "Strength": "Сила", "Dexterity": "Ловкость",
    "Intelligence": "Интеллект", "Deep Cuts I": "Глубокие порезы I",
    "Defensive Stance": "Защитная стойка", "Vampirism": "Вампиризм",
    "Heavy Swing": "Тяжёлый замах", "Close Combat II": "Бой вплотную II",
}
SLOTS = {
    "Weapon1": ("Оружие I","Weapon 1"), "Offhand1": ("Вторая рука I","Weapon 2"),
    "Weapon2": ("Оружие II","Weapon 1 Swap"), "Offhand2": ("Вторая рука II","Weapon 2 Swap"),
    "Helm1": ("Шлем","Helmet"), "BodyArmour1": ("Доспех","Body Armour"),
    "Gloves1": ("Перчатки","Gloves"), "Boots1": ("Сапоги","Boots"),
    "Amulet1": ("Амулет","Amulet"), "Belt1": ("Пояс","Belt"),
    **{f"{key}{i}": (f"{ru} {i}",f"{key} {i}") for key,ru in
       [("Ring","Кольцо"),("Flask","Флакон"),("Charm","Оберег")] for i in range(1,4)}
}
POB_SLOT = {v[1]:k for k,v in SLOTS.items()}
# A local third pair is useful even when the planner has not exported it.
SLOTS.update(Weapon3=("Оружие III","Main hand III"),Offhand3=("Вторая рука III","Off hand III"))
POB_SLOT.update({"Main hand III":"Weapon3","Off hand III":"Offhand3"})
HAND_SETS={prefix+str(i):i for prefix in ("Weapon","Offhand") for i in (1,2,3)}


def in_set(slot,index):
    return HAND_SETS.get(slot.partition(" ")[0],index)==index

NAMES, IDS = {}, {}
BY_NAME = defaultdict(set)
for alias, name, game in re.findall(
    r'\n\t\["([^"]+)"\] = \{\n\t\tname = "([^"]+)",(?:\n\t\tbaseTypeName = .*?)?\n\t\tgameId = "([^"]+)"',
    (ROOT/"data/Gems.lua").read_text("utf8")
):
    key = game.split("/")[-1]
    IDS[alias.split("/")[-1]] = IDS[key] = key
    NAMES[key] = name
    BY_NAME[name.casefold()].add(key)
    if name in RU:
        BY_NAME[RU[name].casefold()].add(key)


def gem_id(raw, name=""):
    if raw:
        short = raw.split("/")[-1]
        return IDS.get(short, short)
    candidates = BY_NAME.get(name.casefold(), set())
    return next(iter(candidates)) if len(candidates) == 1 else name


def bilingual(name):
    return f"{RU[name]} / {name}" if name in RU else name


def label(key):
    if key in SLOTS:
        return " / ".join(SLOTS[key])
    if key in HASH:
        en=TREE[HASH[key]]["name"]
        return (PASSIVES[en]+" / "+en if en in PASSIVES else bilingual(en)) + "  ·  " + key
    return bilingual(NAMES.get(key, key))
