"""Compare two items in the same slot. A higher target score alone is insufficient."""
from dataclasses import dataclass
import re

from equipment import INCLUDES, observations, weapon_class
from build_profile import BENEFICIAL_REDUCTIONS, stat, target_stat, effect_kind
from modifiers import TERMS, normalized_mod, item_info
from model import EARLY
from item_slots import item_slot, fits_slot


@dataclass(frozen=True)
class Advice:
    title: str
    reason: str
    tone: str
    changes: tuple[str, ...] = ()


_LEVEL = re.compile(r"\b(?:уровень|level)\s*:?\s*(\d+)", re.I)
_ATTR_LINE = re.compile(r"^(сила|ловкость|интеллект|str|dex|int|strength|dexterity|intelligence)\s*:\s*(\d+)")
_ATTR = re.compile(r"\b(\d+)\s*(сил(?:а|ы)?|ловк(?:ость|ости)?|инт(?:еллект|еллекта)?|str(?:ength)?|dex(?:terity)?|int(?:elligence)?)\b")
_ATTR_KEY = {"сил":"str", "лов":"dex", "инт":"int"}
ITEM_HEADERS = {
    "физический урон": "физический урон оружия", "physical damage": "физический урон оружия",
    "атак в секунду": "атак в секунду", "attacks per second": "атак в секунду",
    "шанс крит. попадания": "шанс крит. попадания", "critical hit chance": "шанс крит. попадания",
    "броня": "броня", "armour": "броня",
    "уклонение": "уклонение", "evasion rating": "уклонение",
    "энергетический щит": "энергетический щит", "energy shield": "энергетический щит",
    "урон от молнии": "урон от молнии", "lightning damage": "урон от молнии",
    "урон от холода": "урон от холода", "cold damage": "урон от холода",
    "урон от огня": "урон от огня", "fire damage": "урон от огня",
    "шанс блока": "шанс блока", "block chance": "шанс блока",
}
_DEFENCE = {"# to maximum life", "#% increased maximum life", "# to maximum energy shield",
            "# to spirit", "# to strength", "# to dexterity", "# to intelligence",
            "#% increased movement speed"}
_LABELS = {
    "#% to lightning resistance": "сопротивление молнии",
    "#% to fire resistance": "сопротивление огню",
    "#% to chaos resistance": "сопротивление хаосу",
    "#% to cold resistance": "сопротивление холоду",
    "# to maximum life": "максимум здоровья",
    "# to maximum mana": "максимум маны",
    "# to maximum energy shield": "максимум энергощита",
    "# to spirit": "дух",
    "# to strength": "сила",
    "# to dexterity": "ловкость",
    "# to intelligence": "интеллект",
    "# to accuracy rating": "меткость",
    "#% increased evasion rating": "уклонение",
    "#% increased rarity of items found": "редкость предметов",
    "hits have #% chance to refresh bleeding duration": "обновление кровотечения",
    "#% increased mana recovery from flasks": "мана от флаконов",
    "has # charm slots": "ячейки оберегов",
    "#% increased attack speed": "скорость атаки",
    "#% increased movement speed": "скорость передвижения",
    "#% increased physical damage": "физический урон",
    "#% increased cast speed": "скорость сотворения чар",
    "#% increased spell damage": "урон от чар",
}


def read_item_stats(item):
    # Keep header totals separate from affixes. A damage total is not an added damage roll.
    numeric = {}
    unknown = []
    req = {}
    for key, entries in observations(item.mods).items():
        if key in TERMS and key not in INCLUDES:
            if key=="has # charm slot":
                key="has # charm slots"
            numeric[key] = max(values for _, values in entries)
            if len(entries)>1:
                unknown.extend(line for line,_ in entries)
    for line in item.mods:
        clean = normalized_mod(line).casefold()
        if not clean or stat(clean)[0] in TERMS:
            continue
        if item_info(clean):
            level = _LEVEL.search(clean)
            if level and not clean.startswith("item level"):
                req["level"] = int(level[1])
            if attr:=_ATTR_LINE.match(clean):
                req[_ATTR_KEY.get(attr[1][:3],attr[1][:3])] = int(attr[2])
            for value, name in _ATTR.findall(clean):
                req[_ATTR_KEY.get(name[:3],name[:3])] = int(value)
            continue
        head, _, tail = clean.partition(":")
        if head in ITEM_HEADERS:
            values = re.findall(r"\d+(?:[.,]\d+)?",tail)
            if len(values) in (1,2):
                numeric[ITEM_HEADERS[head]] = tuple(float(v.replace(",",".")) for v in values)
                continue
        unknown.append(clean)
    return numeric, sorted(unknown), req


def physical_dps(item):
    if not item or item.partial:return None
    values=read_item_stats(item)[0]
    damage=values.get("физический урон оружия",())
    aps=values.get("атак в секунду",())
    if len(damage)==2 and len(aps)==1 and 0<=damage[0]<=damage[1] and aps[0]>0:
        return sum(damage)*.5*aps[0]


def _description(key, before, after):
    template = TERMS.get(key, key)
    name = _LABELS.get(key)
    if not name:
        name = re.sub(r"^(?:Добавляет )?[Оо]т # до # ", "", template)
        name = " ".join(name.replace("#%", "").replace("#", "").split())
    suffix = "%" if "#%" in template or key=="шанс крит. попадания" else ""
    def show(values):
        return "–".join(f"{n:g}" for n in values)+suffix if values else "нет"
    return f"{show(before)} → {show(after)}  {name}"


_COST_INCREASES={key.replace("reduced","increased") for key in BENEFICIAL_REDUCTIONS}


def _polarity(key):
    """Utility of a larger roll. Generic duration depends on the underlying effect."""
    if key in ("#% reduced duration","#% increased duration"):
        return 0
    if key in _COST_INCREASES or ("reduced " in key and key not in BENEFICIAL_REDUCTIONS):
        return -1
    return 1 if key in TERMS or key in ITEM_HEADERS.values() else 0


def _directions(key,a,b):
    if a is None:
        a=(0,)*len(b)
    if b is None:
        b=(0,)*len(a)
    if len(a)!=len(b) or not (sign:=_polarity(key)):
        return {0}
    return {sign * (1 if y>x else -1) for x,y in zip(a,b) if x!=y}


def _compare(before, after, weights, partial):
    ranked = []
    for key in sorted(before.keys() | after.keys()):
        a,b = before.get(key),after.get(key)
        if a==b or (partial and (not a or not b)):
            continue
        special = key in _DEFENCE or "resistance" in key
        # Only a complete description can establish that a modifier is absent.
        directions=_directions(key,a,b)
        lower = -1 in directions
        risk = ""
        if 0 in directions:
            risk = "Проверьте, как изменение свойства влияет на ваш билд."
        elif lower:
            if "resistance" in key:
                risk = "Проверьте сопротивления всего комплекта."
            elif key in ("# to strength","# to dexterity","# to intelligence","# to spirit"):
                risk = "Проверьте требования камней и экипировки."
            elif key=="#% increased movement speed":
                risk = "Снизится бонус к скорости передвижения."
            elif key=="minions have #% increased maximum life":
                risk = "Снизится бонус к максимуму здоровья приспешников."
            elif key=="#% reduced maximum life":
                risk = "Усилится штраф к максимуму здоровья."
            elif key=="#% reduced amount recovered":
                risk = "Усилится штраф к объёму восстановления."
            elif key in ("# to maximum life","#% increased maximum life"):
                risk = "Снизится бонус к максимуму здоровья."
            elif key=="# to maximum energy shield":
                risk = "Снизится бонус к энергетическому щиту."
            elif b and any(x*_polarity(key)<0 for x in b):
                risk = "Усилится штраф. Проверьте его влияние перед заменой."
            elif weights.get(key,0)>=4:
                risk = "Одно из главных свойств станет слабее."
            elif key in ITEM_HEADERS.values():
                risk = "Снизится один из базовых параметров вещи."
        priority = (bool(risk),weights.get(key,0),special,lower)
        symbol="↕" if len(directions)>1 else "↓" if lower else "↑" if 1 in directions else "·"
        ranked.append((priority, symbol+"  "+_description(key,a,b),risk))
    ranked.sort(key=lambda t:t[0], reverse=True)
    warning = ranked[0][2] if ranked else ""
    return tuple(line for _,line,_ in ranked[:4]),warning


def _direction(before,after,weights):
    """Only compare shared, positively weighted rolls. A missing line need not imply zero."""
    signs = {sign for key,w in weights.items() if w and key in before and key in after
             for sign in _directions(key,before[key],after[key])}
    if signs=={1}:
        return "Сильнее по свойствам"
    if signs=={-1}:
        return "Слабее по свойствам"
    return ""


def advice(row, equipped, candidate, report, level=None):
    """Values in changes are always equipped → candidate. Never mutate the slot."""
    plan = row.entry
    old = row.rating
    try:
        prefix=item_slot(candidate)
        previous=item_slot(equipped) if equipped else None
    except ValueError as exc:
        return Advice("Проверьте слот",str(exc),"caution")
    if (prefix and not fits_slot(prefix,plan.key)) or (not prefix and not candidate.key):
        return Advice("Проверьте слот","Тип вещи не подтверждён для этого слота. Сверьте его вручную.","caution")
    if previous and not fits_slot(previous,plan.key):
        return Advice("Проверьте слот","Сохранённая вещь не соответствует слоту. Уточните надетый предмет.","caution")
    if equipped is None:
        return Advice("Нет надетой вещи","Скопируйте надетую вещь через Ctrl+C и сохраните её в этом слоте.","neutral")

    before,unread_old,previous_req = read_item_stats(equipped)
    after,unread_new,req = read_item_stats(candidate)
    partial = candidate.partial or equipped.partial
    weights = {target_stat(a.target)[0]:a.weight for a in report.affixes} if report else {}
    changes,risk = _compare(before,after,weights,partial or not before or not after)
    direction = _direction(before,after,weights)
    dps_warning=""
    if plan.key.startswith(("Weapon","Offhand")):
        a,b=physical_dps(equipped),physical_dps(candidate)
        if a and b and round(a,1)!=round(b,1):
            changes=(f"{'↑' if b>a else '↓'}  {a:.1f} → {b:.1f}  Физ. DPS оружия",*changes[:3])
            if report and old and report.score is not None and old.score is not None and (b-a)*(report.score-old.score)<0:
                dps_warning=f"Физ. DPS {a:.1f} → {b:.1f}. Сверьте тип урона основного навыка."

    def caution(title,reason):
        return Advice(title,reason,"caution",changes)

    def limited(title,reason):
        if risk and direction=="Сильнее по свойствам":
            return caution("Есть потери",risk+" "+reason)
        if direction:
            return caution(direction,"Только по общим целям. "+reason)
        return caution(title,reason)

    for item,label in ((candidate,"находку"),(equipped,"надетую вещь")):
        if any(m.casefold() in ("unidentified","неопознано","не опознано","неопознанный") for m in item.mods):
            return caution("Свойства скрыты",f"Опознайте {label} и скопируйте через Ctrl+C.")
    if getattr(row,"outside",False):
        return Advice("Нет цели для слота","Выберите этап или набор оружия, где указан этот слот.","neutral",changes)
    if level is not None and level<req.get("level",0):
        return caution("Пока рано",f"Находка требует уровня {req['level']}.")
    if any(item.unique or item.rarity in ("unique","relic","уникальный","реликвия") for item in (plan,equipped,candidate)):
        return caution("Проверьте особый эффект","Замена уникальной вещи может изменить работу билда.")
    if partial:
        label = "надетую вещь" if equipped.partial else "находку"
        return limited("Нужен полный текст",f"На кадре видна часть строк. Скопируйте {label} через Ctrl+C.")
    if plan.key.startswith(("Weapon","Offhand")):
        if not weapon_class(candidate) or not weapon_class(equipped):
            label = "находку" if not weapon_class(candidate) else "надетую вещь"
            return caution("Неясен тип оружия",f"Скопируйте {label} целиком. Сверьте класс с требованиями умения.")
        if weapon_class(candidate)!=weapon_class(equipped) or (plan.mods and weapon_class(candidate)!=weapon_class(plan)):
            return caution("Проверьте тип оружия","Сверьте класс оружия с билдом и требованиями умений.")
    if not plan.mods or not any(weights.values()):
        return caution("Нет числовых целей","Для этого слота нет понятных числовых целей. Сверьте эффект с описанием этапа.")
    if not before or not after:
        if not after:
            return caution("Неясны свойства находки","Скопируйте находку целиком через Ctrl+C. Сверьте незнакомые строки вручную.")
        return caution("Неясна надетая вещь","Скопируйте надетую вещь через Ctrl+C и обновите слот.")
    if level is not None and (row.state==EARLY or level<plan.start):
        return caution("Отложите до этапа",f"Цель с уровня {plan.start}. "+(direction+" на этом этапе." if direction else "Сверьте свойства позже."))
    if level is not None and level>plan.end:
        return caution("Проверьте этап","Герой уже выше диапазона уровней этой цели.")
    names={"str":"сила","int":"интеллект","dex":"ловкость"}
    raised=[f"{names[k]} {v}" for k,v in req.items() if k in names and v>previous_req.get(k,0)]
    if raised:
        return caution("Проверьте характеристики","Сверьте с героем — "+", ".join(raised)+".")
    if level is None and (plan.start or req.get("level")):
        target = f"Для находки нужен ур. {req['level']}. " if req.get("level") else ""
        if plan.start:
            target+=f"Цель с ур. {plan.start}. "
        return caution("Проверьте уровень",target+("По общим целям — "+direction.lower()+"." if direction else "Сверьте с уровнем героя."))
    if unread_old!=unread_new:
        changed=next((x for x in unread_new+unread_old if unread_old.count(x)!=unread_new.count(x)), "")
        return limited("Проверьте свойство",f"Сверьте неизвестную строку «{changed[:46]}{'…' if len(changed)>46 else ''}».")
    if not old or old.blocked or report.blocked or old.score is None or report.score is None:
        if report and report.incomplete_plan and all(a.weight or effect_kind(a.target) for a in report.affixes):
            return limited("Сверьте особые эффекты","Условия и дополнительные умения в баллы не входят.")
        if report and any(target_stat(a.target)[0] not in TERMS for a in report.affixes):
            return limited("Неясна часть целей","Сверьте нераспознанные цели с описанием билда.")
        label="надетой вещи" if not old or old.score is None else "находки"
        return limited("Сверьте свойства",f"Не удалось оценить все свойства {label}. Проверьте их в игре.")
    if report.guide and "bleed" in report.guide.tags and plan.key.startswith(("Weapon","Offhand")):
        hit="физический урон оружия"
        if hit in before and hit in after and sum(after[hit])<sum(before[hit]) and report.score>=old.score:
            return caution("Слабее физический удар","Для кровотечения важен физический урон удара. Сверьте его до замены.")
    if dps_warning:return caution("Баллы и урон расходятся",dps_warning)
    if report.score<old.score:
        return Advice("Оставьте надетую","Надетая вещь ближе к целям этапа.","worse",changes)
    if risk:
        return caution("Есть потери",risk)
    if report.score==old.score:
        return Advice("Можно оставить надетую","По целям этапа баллы одинаковы.","neutral",changes)
    return Advice("Стоит заменить","Находка ближе к целям этапа по проверенным свойствам.","better",changes)
