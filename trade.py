"""Build a public Trade website link locally. No client, credentials or requests."""
import base64
from dataclasses import dataclass
import gzip
import json
import math
import re
from urllib.parse import quote

from build_profile import target_stat
from catalog import ROOT
from equipment import weapon_class
from modifiers import russian
from model import GEAR

_DATA = json.loads(gzip.decompress((ROOT/"data/trade.json.gz").read_bytes()))
LEAGUES = tuple(_DATA["leagues"])
BASES = _DATA["bases"]
_NAMES = {name.casefold(): name for name in _DATA["items"]}
_UNIQUES = {name.casefold(): name for name in _DATA["uniques"]}
_WEAPON = {
    5:"weapon.twosword", 6:"weapon.onesword", 10:"armour.shield",
    47:"weapon.oneaxe", 48:"weapon.twoaxe", 49:"weapon.onemace", 50:"weapon.twomace",
    51:"weapon.spear", 53:"weapon.warstaff", 55:"weapon.wand", 56:"weapon.staff",
    57:"weapon.bow", 58:"weapon.crossbow", 59:"weapon.sceptre", 60:"weapon.trap",
    61:"weapon.talisman", 64:"armour.buckler", 65:"armour.focus", 66:"armour.quiver",
}
_SLOT = {"Helm":"armour.helmet", "Gloves":"armour.gloves", "Boots":"armour.boots",
         "BodyArmour":"armour.chest", "Amulet":"accessory.amulet", "Belt":"accessory.belt",
         "Ring":"accessory.ring", "Charm":"flask.charm"}
_IDS = {}
for _id, (_text, _categories) in _DATA["stats"].items():
    _key = _text.casefold().removesuffix(" (local)").removesuffix(" (charm)").replace("+#","#")
    for _category in _categories:
        _IDS.setdefault((_category, _key), set()).add(_id)


def valid_league(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[\w][\w '’()-]{0,62}", value))


def base_name(entry):
    # A note-only charm may contain just its name. Never export arbitrary notes.
    name = entry.item or (entry.note.splitlines() or [""])[0]
    return _NAMES.get(name.strip().casefold(), "")


@dataclass(frozen=True)
class Filter:
    id: str
    label: str
    minimum: float
    reduction: bool = False


@dataclass(frozen=True)
class Search:
    category: str = ""
    base: str = ""
    unique: str = ""
    filters: tuple = ()
    skipped: tuple = ()

    @property
    def available(self):
        return bool(self.unique or self.base or self.filters)

    def query(self, exact=False, selected=None):
        result = {"status":{"option":"securable"}}
        if self.unique:
            result.update(name=self.unique, stats=[{"type":"and","filters":[]}],
                          filters={"type_filters":{"filters":{"rarity":{"option":"unique"}}}})
            return result
        terms = []
        for i, f in enumerate(self.filters):
            if selected is not None and i not in selected:
                continue
            n = f.minimum if selected is None else selected[i]
            if not math.isfinite(n) or not 0 <= n <= 1_000_000:
                raise ValueError("Проверьте минимальное значение свойства.")
            n = int(n) if int(n)==n else n
            terms.append({"id":f.id, "value":{"max":-n} if f.reduction else {"min":n}})
        if self.base and (exact or not terms):
            result["type"] = self.base
        elif terms and self.category:
            result["filters"] = {"type_filters":{"filters":{"category":{"option":self.category}}}}
        else:
            raise ValueError("Для поиска нужна известная база или хотя бы одно свойство.")
        if terms:
            result["stats"] = [{"type":"and", "filters":terms}]
        return result

    def url(self, league, exact=False, selected=None):
        if not valid_league(league):
            raise ValueError("Укажите название лиги как на сайте Trade.")
        raw = json.dumps(self.query(exact, selected), ensure_ascii=False, separators=(",",":")).encode()
        token = base64.urlsafe_b64encode(gzip.compress(raw, mtime=0)).decode().rstrip("=")
        return "https://pathofexile2.com/trade/search/poe2/"+quote(league, safe="")+"/"+token


def search(entry, flexible=True):
    if entry.kind != GEAR:
        return Search()
    name = (entry.item or (entry.note.splitlines() or [""])[0]).strip()
    unique = entry.unique.strip() or _UNIQUES.get(name.casefold(), "")
    if unique and len(unique)<=100 and unique.isprintable():
        return Search(unique=unique)
    base = base_name(entry)
    category = (_DATA["items"][base][0] if base and len(_DATA["items"][base])==1 else
                _WEAPON.get(weapon_class(entry)) or _SLOT.get(entry.key.rstrip("123"), ""))
    filters, skipped, originals = {}, [], {}
    total = "pseudo.pseudo_total_elemental_resistance"
    for line in entry.mods:
        key, values = target_stat(line)
        if not category or not values or not all(0 < n <= 1_000_000 for n in values):
            skipped.append(line)
            continue
        # Match the public planner links: use the lower endpoint for added damage.
        n = values[0]
        if flexible and key in ("#% to lightning resistance","#% to cold resistance","#% to fire resistance"):
            n += filters[total].minimum if total in filters else 0
            filters[total] = Filter(total, "Сумма сопротивлений стихиям, %", n)
            continue
        # These two Trade stats encode reductions as negative increases.
        reduction = key in ("#% reduced charges per use","#% reduced attribute requirements")
        if reduction:
            key = key.replace("reduced","increased")
        ids = _IDS.get((category,key), ())
        label = russian(line)
        if not ids and category in ("armour.gloves","accessory.ring") and re.fullmatch(
                r"adds # to # (physical|fire|cold|lightning|chaos) damage", key):
            ids = _IDS.get((category,key+" to attacks"), ())
            label += " (к атакам)"
        if len(ids)!=1 or (len(values)>1 and not key.startswith("adds # to # ")
                           and key!="# to # physical thorns damage"):
            skipped.append(line)
            continue
        stat_id = next(iter(ids))
        if stat_id in filters:
            # A planner can list both a pure and a hybrid affix. Don't add rolls.
            if filters[stat_id].minimum >= n:
                skipped.append(line)
                continue
            skipped.append(originals[stat_id])
        originals[stat_id] = line
        filters[stat_id] = Filter(stat_id, label, n, reduction)
    return Search(category, base, "", tuple(filters.values()), tuple(skipped))
