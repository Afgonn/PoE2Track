"""Parse a user-copied Trade listing locally. No browser or clipboard access here."""
from dataclasses import dataclass
import re

from equipment import WEAPON_NAMES, OFFHAND_TYPES, weapon_class
from model import GEAR, Entry
from sources import clipboard_item_text, pob_item
from trade import _DATA, _NAMES, _UNIQUES, _WEAPON, _SLOT


@dataclass(frozen=True)
class Listing:
    item: Entry
    slot: str
    price: str = ""
    inferred: bool = False
    manual: bool = False


_CLASSES = {category: WEAPON_NAMES[n][1] for n, category in _WEAPON.items()}
_CLASSES["weapon.dagger"] = "daggers"
_SLOTS = {category: slot+"1" if slot not in ("Ring","Charm") else slot
          for slot,category in _SLOT.items()}
_SLOTS.update({"flask.life":"Flask1","flask.mana":"Flask2"})
_TYPES = {
    "body armour":"BodyArmour1","body armours":"BodyArmour1","нательный доспех":"BodyArmour1",
    "доспехи":"BodyArmour1","boots":"Boots1","сапоги":"Boots1","helmet":"Helm1","шлем":"Helm1",
    "gloves":"Gloves1","перчатки":"Gloves1","ring":"Ring","кольцо":"Ring","amulet":"Amulet1",
    "амулет":"Amulet1","belt":"Belt1","пояс":"Belt1","charm":"Charm","оберег":"Charm",
    "life flask":"Flask1","mana flask":"Flask2","флакон жизни":"Flask1","флакон маны":"Flask2",
    "quiver":"Offhand","focus":"Offhand","buckler":"Offhand","shield":"Offhand",
}
_BASE_SUFFIXES = sorted(_NAMES.values(),key=len,reverse=True)
_TOTAL = re.compile(r"^(?:[+-]?[\d.,]+%?\s+(?:total\b|суммарн\w*\b)|(?:pseudo|итого)\s*[:：]|(?:pDPS|eDPS|DPS)\s*:)",re.I)
_CLASS = re.compile(r"^(?:item class|класс предмета|класс предметов):",re.I)
_RARITY = re.compile(r"^(?:rarity|редкость):",re.I)
_PRICE = re.compile(r"^(?:(?:note|примечание|заметка):\s*)?(?:~(?:price|b/o)\b|"
                    r"(?:exact price|asking price|buyout price|price|buyout|цена выкупа|точная цена|цена|выкуп)\s*[:：])\s*(.*)",re.I)
_MONEY = re.compile(r"(\d+(?:[.,/]\d+)?)\s*(?:[x×]\s*)?([a-zа-яё][a-zа-яё '-]{0,40})",re.I)
_META = re.compile(r"^(?:item level|уровень предмета|quality|качество|requires|requirements|"
                   r"требуется|требования|sockets|гнёзда|гнезда|armour|броня|energy shield|"
                   r"энергетический щит|evasion rating|уклонение|physical damage|физический урон|"
                   r"attacks per second|атак в секунду|critical hit chance|шанс крит\. попадания|dps|pDPS|eDPS)\b",re.I)
_FOOTER = re.compile(r"^(?:direct whisper|copy whisper|visit hideout|travel to hideout|listed by|seller|"
                     r"продавец|отправить сообщение|перейти в убежище|написать продавцу)\b",re.I)
_TIER = re.compile(r"^(?:[PSПС]\d{1,2}|T\d{1,2})\s+|\s+(?:[PSПС]\d{1,2}|T\d{1,2})$",re.I)
_LABEL = re.compile(r"^(?:prefix|suffix|implicit|explicit|rune|префикс|суффикс|руна|собственное свойство)\s*[:：]?\s*$",re.I)
_BASE_RU = {"сапоги":"Boots1","ботинки":"Boots1","перчатки":"Gloves1","рукавицы":"Gloves1",
            "доспех":"BodyArmour1","шлем":"Helm1","кольцо":"Ring","амулет":"Amulet1","пояс":"Belt1",
            "оберег":"Charm"}
_HELP = "Скопируйте один лот целиком, от названия и базы до последнего свойства. Ссылка и сообщение продавцу не подходят."


def looks_like_listing(raw):
    """For F9, only auto-route text with a listing marker or a headerless card."""
    if not raw or len(raw)>32000:return False
    lines=[line.strip().lstrip("\ufeff") for line in raw.splitlines() if line.strip()]
    if any(re.match(r"^(?:item class|rarity|класс предмета|редкость)\s*[:：].*(?:gem|камн|камень)",s,re.I) for s in lines):return False
    return any(_PRICE.match(s) for s in lines) or (len(lines)>2 and not any(
        _RARITY.match(s) for s in lines) and any(_META.match(s) or s.casefold() in _TYPES for s in lines))


def _category(item):
    base=item.casefold()
    name=_NAMES.get(base)
    if not name:
        # Magic items may have a prefix and/or suffix around the base name.
        words=base.split()[:14]
        found={_NAMES[part] for a in range(len(words)) for b in range(a+1,len(words)+1)
               if (part:=" ".join(words[a:b])) in _NAMES}
        if found:name=max(found,key=len)
    categories=_DATA["items"].get(name,())
    return categories[0] if len(categories)==1 else ""


def _split_header(lines):
    """A raw browser selection lacks Rarity and may put item class on its own line."""
    names=[]
    for line in lines:
        if _META.match(line) or line.startswith(("---","{","+","-")) or re.search(r"\d",line):
            break
        if _CLASS.match(line):continue
        if len(names)==2:break
        names.append(line)
    if not names or len(lines)<=len(names):raise ValueError(_HELP)
    unique=names[0].casefold() in _UNIQUES
    # In a raw selection the actual rarity cannot generally be recovered.
    rarity="Unique" if unique and len(names)==2 else "Rare" if len(names)==2 else "Normal"
    return pob_item("", "Rarity: "+rarity+"\n"+"\n".join(lines))


def listing(raw, classes, selected=None):
    if not raw or len(raw)>32000:raise ValueError(_HELP)
    raw=clipboard_item_text(raw.replace("\u200b","").replace("\xa0"," "))
    if not raw or raw.startswith(("@","http://","https://")):raise ValueError(_HELP)
    lines=raw.splitlines()
    for pattern in (_CLASS, _RARITY, _PRICE, re.compile("^(item level|уровень предмета)\\s*:",re.I)):
        if sum(bool(pattern.match(s)) for s in lines)>1:
            raise ValueError("Скопируйте только один лот.")
    keep=[]
    price=""
    for i,line in enumerate(lines):
        if match:=_PRICE.match(line):
            value=match[1] or " ".join(lines[i+1:i+3])
            if re.fullmatch(r"[\d.,/]+",value) and i+1<len(lines):value+=" "+lines[i+1]
            if money:=_MONEY.fullmatch(value.strip()):
                price=money[1]+" "+money[2].strip()
            break
        if _FOOTER.match(line) or line.startswith("@"):break
        if _TOTAL.match(line) or _LABEL.match(line) or re.fullmatch(r"[PSTПС]\d{1,2}",line,re.I):
            continue
        line=_TIER.sub("",line)
        line=re.sub(r"^((?:requires|требуется))\s+((?:level|уровень)\b)",r"\1: \2",line,flags=re.I)
        keep.append(line)
    idx=next((i for i,line in enumerate(keep) if _RARITY.match(line)),None)
    header=next((s.split(":",1)[1].strip().casefold() for s in keep if _CLASS.match(s)),"")
    # Browser selection often joins the two visual name lines without a space,
    # then puts the class (e.g. Body Armour) on a separate line below them.
    start=idx+1 if idx is not None else int(bool(keep and _CLASS.match(keep[0])))
    for i in range(start+1,min(start+3,len(keep))):
        possible=keep[i].casefold()
        if possible in _TYPES or any(possible in variants for variants in classes.values()):
            header=header or possible
            keep.pop(i)
            break
    if start<len(keep) and keep[start].casefold() not in _NAMES:
        title=keep[start]
        base=next((name for name in _BASE_SUFFIXES if title.endswith(name)),None)
        if base and (not title[-len(base)-1].isspace() or idx is not None and
                     keep[idx].split(":",1)[1].strip().casefold() in ("rare","unique","редкий","уникальный")
                     and start+1<len(keep) and _META.match(keep[start+1])):
            keep[start:start+1]=[title[:-len(base)].strip(),base]
    if idx is not None:
        clean=[s for s in keep[idx:] if not _CLASS.match(s)]
        item=pob_item("","\n".join(clean))
        if item.rarity not in ("rare","unique","relic","magic","normal","редкий","уникальный","реликвия",
                               "волшебный","магический","обычный","нормальный"):
            raise ValueError(_HELP)
    else:
        item=_split_header([s for s in keep if not _CLASS.match(s)])
        if not item.unique:item.rarity=""
    if _META.match(item.item) or len(item.item)>150 or re.match(r"[+\d]",item.item):
        raise ValueError(_HELP)
    if not item.mods or not any(re.search(r"\d",m) and not re.match(
            r"^(?:item level|уровень предмета|requires|requirements|требуется|требования|quality|качество|sockets|гнёзда)\b",m,re.I)
            for m in item.mods):
        raise ValueError("Нет свойств для сравнения. "+_HELP)
    cat=_category(item.item)
    item.item_class=header or _CLASSES.get(cat,"")
    if cat in _CLASSES and not weapon_class(item):item.item_class=_CLASSES[cat]
    key=next((k for k,variants in classes.items() if item.item_class.replace("-"," ") in variants),None)
    if not key:key=_TYPES.get(header)
    if not key:key=_SLOTS.get(cat)
    if not key and (family:=weapon_class(item)):
        key="Offhand" if family in OFFHAND_TYPES else "Weapon"
    if not key and cat.startswith("weapon."):key="Weapon"
    if not key and not header:
        key=next((slot for word,slot in _BASE_RU.items() if word in item.item.casefold().split()),None)
    manual=False
    if not key and not header and selected and selected.entry.kind==GEAR and any(_META.match(m) for m in item.mods):
        key=next((k for k in classes if selected.entry.key.startswith(k)),None)
        manual=True
    if not key:
        raise ValueError("Не удалось определить слот лота. Выберите его в «Экипировке» и повторите проверку с полным текстом.")
    return Listing(item,key,price,idx is None,manual)
