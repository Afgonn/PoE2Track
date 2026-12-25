"""Compact, read-only inspector. Base stats never participate in scoring."""
from html import escape
import re

from build_profile import stat, target_stat
from modifiers import item_info, normalized_mod, russian
from trade import BASES, base_name
from upgrade import read_item_stats, physical_dps, ITEM_HEADERS
from visuals import GOLD, GRAY, MINT, WHITE

_SHORT = {
    "увеличение физического урона":"Физический урон",
    "увеличение скорости атаки":"Скорость атаки",
    "увеличение скорости передвижения":"Скорость передвижения",
    "к уровню всех умений ближнего боя":"Уровень умений ближнего боя",
    "к максимуму свирепости":"Максимум свирепости",
    "к максимуму здоровья":"Максимум здоровья",
    "к броне":"Бонус к броне", "к уклонению":"Бонус к уклонению",
    "к максимуму маны":"Максимум маны",
    "к максимуму энергетического щита":"Макс. энерг. щит",
    "к сопротивлению молнии":"Сопротивление молнии",
    "к сопротивлению холоду":"Сопротивление холоду",
    "к сопротивлению огню":"Сопротивление огню",
    "к сопротивлению хаосу":"Сопротивление хаосу",
    "к силе":"Сила", "к ловкости":"Ловкость", "к интеллекту":"Интеллект",
    "ко всем характеристикам":"Все характеристики",
}
_STATS = (
    ("Физический урон","Physical","физический урон оружия",""),
    ("Урон от молнии","","урон от молнии",""),
    ("Урон от огня","","урон от огня",""),
    ("Урон от холода","","урон от холода",""),
    ("Шанс крита","CritChanceBase","шанс крит. попадания","%"),
    ("Атак в секунду","AttackRateBase","атак в секунду",""),
    ("Броня","Armour","броня",""),
    ("Уклонение","Evasion","уклонение",""),
    ("Энерг. щит","EnergyShield","энергетический щит",""),
    ("Шанс блока","BlockChance","шанс блока","%"),
    ("Здоровье","life","",""),("Мана","mana","",""),
    ("Длительность","duration",""," с"),("Расход зарядов","chargesUsed","",""),
    ("Макс. зарядов","chargesMax","",""),
)
_REQ = (("level","Уровень"),("str","Сила"),("dex","Ловкость"),("int","Интеллект"))


def _p(label, color=GRAY, size=13):
    return f'<p style="margin:7px 0 3px;color:{color};font-size:{size}px">{escape(label)}</p>'


def _table(title, left, right, rows):
    if not rows:return ""
    def cells(a,b,c,color,head=False):
        result = []
        for i,(value,width,tone) in enumerate(((a,54,WHITE),(b,23,GOLD),(c,23,color))):
            align = "right" if i else "left"
            font = "font-size:12px;font-weight:600;" if head else ""
            result.append(f'<td width="{width}%" align="{align}" style="{font}color:{tone}">'
                          +escape(value or "—")+"</td>")
        return "".join(result)
    lines = ['<table width="100%" cellspacing="0" cellpadding="4">',
             '<tr bgcolor="#373129">'+cells(title,left,right,WHITE,True)+'</tr>']
    for i, row in enumerate(rows):
        bg = "#202529" if i%2 else "#191d20"
        lines.append(f'<tr bgcolor="{bg}">'+cells(*row)+'</tr>')
    return "".join(lines)+"</table>"


def _split(line):
    localized = russian(normalized_mod(line))
    deflection = re.fullmatch(r"Отклонение в размере (\d+(?:\.\d+)?%) от уклонения",localized)
    if deflection:return "Отклонение от уклонения",deflection[1]
    span = re.fullmatch(r"Добавляет от (\d+) до (\d+) (.+)", localized)
    if span:
        name = span[3].replace("урона от ","урон от ").replace("физического урона","физический урон")
        return name[:1].upper()+name[1:], span[1]+"–"+span[2]
    single = re.fullmatch(r"([+-]?\d+(?:\.\d+)?%?) (.+)",localized)
    if single:
        name = _SHORT.get(single[2],single[2])
        return name[:1].upper()+name[1:],single[1]
    return localized,""


def _metadata(line):
    clean = normalized_mod(line)
    return item_info(clean) or clean.partition(":")[0].casefold() in ITEM_HEADERS


def _values(numbers):
    return "–".join(f"{n:g}" for n in numbers)


def _properties(grade, have):
    rows, notes, used = [], [], set()
    for a in grade.affixes:
        if _metadata(a.target):continue
        name, goal = _split(a.target)
        value, color = "", GRAY
        if a.found:
            found_name, value = _split(a.found)
            if goal and (found_name!=name or not value):
                # One broader mod can cover several goals (e.g. all attributes).
                nums = [stat(s)[1] for s in re.split(r" \+ ", a.found)]
                value = ""
                if all(len(n)==1 for n in nums) and len(target_stat(a.target)[1])==1:
                    value = f"{sum(n[0] for n in nums):g}"+("%" if "%" in goal else "")
            elif goal and value:
                used.add(a.found)
            if not goal or not value:
                notes.append("Надето · "+russian(normalized_mod(a.found)))
                used.add(a.found)
            color = MINT if a.met else GOLD
        if not goal:
            notes.append("Цель · "+name)
            continue
        icon = ""
        if have and not have.partial and a.weight and not grade.blocked:
            icon = "✓ " if a.met else "↑ " if a.found else ""
        rows.append((name,goal,icon+value if value else "",color))
    first = grade.next_affix
    lead = ""
    if have and not have.partial and not grade.blocked and first:
        name, goal = _split(first.target)
        current, value = _split(first.found) if first.found else ("","")
        line = first.comparison
        if goal and value and name==current:
            line = f"{name}   {value} → {goal}"
        lead = _p(("Улучшить · " if first.found else "Найти · ")+line,GOLD)
    elif not have and grade.affixes:
        lead = _p("Сначала показаны приоритетные свойства.")
    return (lead+_table("СВОЙСТВА","ЦЕЛЬ","НАДЕТО",rows)
            +"".join(_p(n,WHITE) for n in notes)), used


def gear_summary(entry, grade, have):
    props, used = _properties(grade, have)
    parts = [props]
    base = BASES.get(base_name(entry),{})
    if "PhysicalMin" in base and "PhysicalMax" in base:
        base = dict(base, Physical=(base["PhysicalMin"],base["PhysicalMax"]))
    actual, _, req = read_item_stats(have) if have else ({}, [], {})
    target, _, planned = read_item_stats(entry)
    rows = []
    direct = False
    # Never present the unmodified numbers as a finished item from the build.
    for title, field, key, unit in _STATS:
        default = base.get(field)
        direct |= bool(target.get(key))
        raw = target.get(key) or ((default if isinstance(default,tuple) else (default,)) if default else ())
        found = actual.get(key,())
        if raw or found:
            mark = "*" if target.get(key) and base else ""
            rows.append((title,_values(raw)+unit+mark if raw else "",_values(found)+unit if found else "",WHITE))
    dps = physical_dps(have)
    if dps is not None:
        rows.append(("Физ. DPS","",f"{dps:.1f}",WHITE))
    for k,title in _REQ:
        n = planned.get(k) or base.get(k)
        if n or req.get(k):
            direct |= bool(planned.get(k))
            mark = "*" if planned.get(k) and base else ""
            rows.append(("Треб. "+title.lower(), str(n or "")+mark,str(req.get(k,"")),WHITE))
    if rows or base.get("implicit"):
        parts.append(_p("Характеристики предмета",GOLD,14))
        parts.append(_table("ПАРАМЕТР","БАЗА" if base else "ЦЕЛЬ","НАДЕТО",rows))
        if base.get("implicit"):
            parts.append(_p("Свойство базы · "+russian(base["implicit"]),GOLD))
        if base:
            parts.append(_p("База PoB2 без модификаторов."+(" * Значения из файла билда." if direct else "")))
        elif rows and not direct:
            parts.append(_p("База не найдена. Прочерк означает, что данных нет."))
    if have:
        extra = [russian(normalized_mod(s)) for s in have.mods
                 if s not in used and not _metadata(s) and normalized_mod(s)]
        if extra:
            parts.append(_p("Ещё на надетой вещи",GOLD,14))
            parts.extend(_p("•  "+s,WHITE,14) for s in extra)
    return "".join(parts)
