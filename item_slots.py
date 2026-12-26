"""Slot classification shared by local comparisons, Trade and equipment writes."""
from equipment import WEAPONS, WEAPON_ALIASES, OFFHAND_TYPES
from trade import _DATA, _NAMES, _SLOT, _WEAPON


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
    "Weapon":("daggers","dagger")+tuple(name for name,cls in WEAPON_ALIASES.items() if cls not in OFFHAND_TYPES)
}

TRADE_TYPES = {
    "body armour":"BodyArmour1","body armours":"BodyArmour1","нательный доспех":"BodyArmour1",
    "доспехи":"BodyArmour1","boots":"Boots1","сапоги":"Boots1","helmet":"Helm1","шлем":"Helm1",
    "gloves":"Gloves1","перчатки":"Gloves1","ring":"Ring","кольцо":"Ring","amulet":"Amulet1",
    "амулет":"Amulet1","belt":"Belt1","пояс":"Belt1","charm":"Charm","оберег":"Charm",
    "life flask":"Flask1","mana flask":"Flask2","флакон жизни":"Flask1","флакон маны":"Flask2",
    "quiver":"Offhand","focus":"Offhand","buckler":"Offhand","shield":"Offhand",
}
_BASE_RU = {"сапоги":"Boots1","ботинки":"Boots1","перчатки":"Gloves1","рукавицы":"Gloves1",
            "доспех":"BodyArmour1","шлем":"Helm1","кольцо":"Ring","амулет":"Amulet1","пояс":"Belt1",
            "оберег":"Charm"}
_SLOTS = {category: slot+"1" if slot not in ("Ring","Charm") else slot
          for slot,category in _SLOT.items()}
_SLOTS.update({"flask.life":"Flask1","flask.mana":"Flask2"})


def _weapon_category(family):
    if family in (62,63):
        family=10
    return _WEAPON.get(family,"")


def base_category(name):
    base=name.strip().casefold()
    if base in WEAPON_ALIASES:
        return _weapon_category(WEAPON_ALIASES[base])
    names=[base]
    if base not in _NAMES and base not in WEAPONS:
        # A magic item's base can be surrounded by affixes. A lone "ring"
        # within a longer name is too ambiguous to establish the category.
        words=base.split()[:14]
        names=[" ".join(words[a:b]) for a in range(len(words)) for b in range(a+1,len(words)+1)]
        names=[part for part in names if part!="ring"]
    categories=set()
    for part in names:
        if part in _NAMES:
            categories.update(_DATA["items"][_NAMES[part]])
        elif part in WEAPONS:
            categories.add(_weapon_category(WEAPONS[part]))
    return next(iter(categories)) if len(categories)==1 else ""


def class_slot(header,classes=CLASSES):
    header=header.strip().casefold().replace("-"," ")
    return next((k for k,variants in classes.items() if header in variants),TRADE_TYPES.get(header))


def item_slot(item,classes=CLASSES):
    """Return a slot prefix, None for manual inspection, or reject conflicting evidence."""
    header=item.item_class.strip().casefold().replace("-"," ")
    explicit=class_slot(header,classes)
    category=base_category(item.item)
    inferred=_SLOTS.get(category)
    if category.startswith("weapon."):
        inferred="Weapon"
    elif category in _WEAPON.values():
        inferred="Offhand"
    if not inferred:
        base=item.item.strip().casefold()
        family=WEAPONS.get(base) or WEAPON_ALIASES.get(base)
        if family:
            inferred="Offhand" if family in OFFHAND_TYPES else "Weapon"
        else:
            hints={_BASE_RU[w] for w in item.item.casefold().split() if w in _BASE_RU}
            if len(hints)==1:
                inferred=hints.pop()
    family=WEAPON_ALIASES.get(header)
    expected=_weapon_category(family)
    if header in ("dagger","daggers"):
        expected="weapon.dagger"
    if (explicit and inferred and explicit!=inferred) or (category and expected and category!=expected):
        raise ValueError("Класс предмета противоречит названию базы. Проверьте скопированную вещь.")
    return explicit or inferred


def fits_slot(prefix,slot):
    return slot.startswith(prefix) or (prefix=="Weapon" and slot.startswith("Offhand"))
