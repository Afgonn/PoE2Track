"""Source-neutral snapshot and comparison engine."""
from dataclasses import dataclass, field
import re
from catalog import label, HASH, CURRENT
from equipment import Rating,evaluate,observations,shared_profiles
from build_profile import profile,target_stat

SKILL, GEAR, TREE = "Камни", "Экипировка", "Пассивки"
KINDS = (SKILL, GEAR, TREE)
OK, NEED, EARLY, EXTRA, UNKNOWN = "Есть", "Нужно", "Рано", "Вне цели", "Нет данных"
ABSENT = "Нет"
FIT = "Подходит"


@dataclass(frozen=True)
class Source:
    name: str
    time: str

    def __str__(self):
        return f"{self.name}  ·  {self.time}"


@dataclass
class Entry:
    kind: str
    key: str
    parent: str = ""
    weapon: int = 0
    start: int = 0
    end: int = 100
    note: str = ""
    mods: tuple = ()
    item: str = ""
    unique: str = ""
    source: Source | None = None
    partial: bool = False
    variants: tuple = ()
    rarity: str = ""
    item_class: str = ""
    display_name: str = ""
    name_only: bool = False

    @property
    def identity(self):
        return self.kind, self.key, self.parent, self.weapon

    @property
    def requirement(self):
        return (False,*self.identity,self.start,self.end,self.item,self.unique,self.mods,self.note)

    @property
    def title(self):
        return ("↳ " if self.parent else "") + label(self.key)

    @property
    def context(self):
        if self.kind == TREE:
            return ("Общие", "Набор I", "Набор II", "Набор III")[self.weapon] if self.weapon in range(4) else f"Набор {self.weapon}"
        return label(self.parent) if self.parent else self.kind


@dataclass
class Snapshot:
    name: str
    source: Source
    level: int | None = None
    entries: list[Entry] = field(default_factory=list)
    known: set = field(default_factory=set)
    link: str = ""
    level_source: Source | None = None
    warnings: list = field(default_factory=list)
    slots: set | None = None
    planner_bytes: bytes = b""
    main_skill: str = ""
    tree_version: str = CURRENT

    def add(self, e):
        self.entries.append(e)
        self.known.add(e.kind)


@dataclass
class Row:
    entry: Entry
    state: str
    actual: str
    target: str
    origin: Source | None
    detail: str = ""
    outside: bool = False
    automatic: "Row | None" = None
    rating: Rating | None = None
    has_item: bool = False

    @property
    def override(self):
        if self.automatic is not None:
            return OK if self.state in (EXTRA, OK) else NEED
        return None

    @property
    def requirement(self):
        e=self.entry
        return (True,*e.identity) if self.outside else e.requirement


def compare_item(goal, have):
    checks = []
    summary = []
    if goal.unique or goal.item:
        name = goal.unique or goal.item
        if goal.name_only:
            checks.append(bool(have and name.casefold() in (have.unique.casefold(),have.item.casefold())))
        else:
            checks.append(bool(have and name.casefold() == (have.unique if goal.unique else have.item).casefold()))
        summary.append(("✓ " if checks[-1] else "– ") + name)
    observed=observations(have.mods) if have else {}
    for mod in goal.mods:
        key, nums = target_stat(mod)
        candidates=observed.get(key,[])
        good=next((m for m,values in candidates if len(values)==len(nums) and all(a>=b for a,b in zip(values,nums))),None)
        checks.append(bool(good))
        summary.append(("✓ " if good else "– ") + mod + ("   ←   " + (good or candidates[0][0]) if candidates else ""))
    return checks, "\n".join(summary)


def compare(hero, goal, analysis=None):
    analysis=analysis or profile(goal,hero.level)
    contextual=shared_profiles(analysis,(e for e in goal.entries if e.kind==GEAR),
                              {e.key:e for e in hero.entries if e.kind==GEAR},hero.level)
    pool = {e.identity:e for e in hero.entries}
    for x in hero.entries:
        for variant in x.variants:
            pool.setdefault((x.kind,variant,x.parent,x.weapon),x)
    rows, seen = [], set()
    level = hero.level
    for e in goal.entries:
        if level is not None and level > e.end:
            continue
        signature = (e.identity,e.start,e.end,e.item,e.unique,e.mods)
        if signature in seen:
            continue
        seen.add(signature)
        have = pool.get(e.identity)
        known = have is not None or (e.kind in hero.known and (e.kind != GEAR or hero.slots is None or e.key in hero.slots))
        mismatch = e.kind==TREE and (goal.tree_version!=hero.tree_version or e.key not in HASH)
        if mismatch:have=None
        mismatch = mismatch or (e.kind == TREE and not have and (
            (e.key not in HASH and any(x.kind == TREE and x.key.isdigit() for x in hero.entries))
            or any(x.kind == TREE and x.key.isdigit() for x in hero.entries if x.key not in HASH)
        ))
        origin = (have.source if have else None) or (hero.source if known else None)
        state = OK if have else NEED
        actual = "Есть" if have else "Нет"
        target = "Поддержка" if e.parent else ("Узел" if e.kind == TREE else "Навык")
        detail = e.note
        rating=None
        if e.kind == GEAR:
            rating=evaluate(e,have,contextual.get(e.key,analysis))
            checks, notes = compare_item(e, have)
            state = (OK if all(checks) else NEED) if checks else UNKNOWN
            actual = ((have.unique or have.item or ("База не определена" if have.partial else "Предмет")) if have else "Нет")
            if checks and known and rating.score is None and not rating.blocked and not (have and have.partial):
                actual += f"  ·  {sum(checks)}/{len(checks)}"
            target = e.unique or e.item or "Подсказка"
            detail = notes or e.note or "В билде нет проверяемых свойств"
            if have:
                detail += "\n\nНа персонаже\n" + "\n".join(have.mods)
                if rating.score is not None:
                    state=OK if rating.score==100 else FIT if rating.good else NEED
                elif rating.blocked or (e.unique and state!=OK and re.search("[А-Яа-яЁё]",have.unique) and not re.search("[А-Яа-яЁё]",target)):
                    state = UNKNOWN
                    detail = rating.verdict+"\n" + "\n".join(have.mods)
            if not known:
                detail = e.note or e.unique or e.item
        if have and have.partial:
            if e.kind==GEAR:
                if state!=OK:
                    state=UNKNOWN
                detail=have.note+"\n"+detail.replace("– ","? ")
            elif have.variants:
                state,actual=UNKNOWN,"Иконка совпала • ранг неизвестен"
            elif e.kind==SKILL:
                actual=have.note or actual
        if not known or mismatch:
            state, actual = UNKNOWN, "Неизвестно"
            if mismatch:
                detail += "\nНе удалось связать ID узлов разных версий."
        if level is None and (e.start or e.end < 100):
            state = UNKNOWN
        if e.start or e.end < 100:
            target += f"  ·  ур. {e.start}–{e.end}"
        if level is not None and level < e.start:
            state = EARLY
        rows.append(Row(e,state,actual,target,origin,detail,rating=rating,has_item=e.kind==GEAR and have is not None))
    targets = {r.entry.identity for r in rows}
    for e in hero.entries:
        if e.kind==TREE and hero.tree_version!=goal.tree_version:continue
        if e.identity not in targets and not any((e.kind,v,e.parent,e.weapon) in targets for v in e.variants):
            rows.append(Row(e,EXTRA if e.kind in goal.known and not (e.variants and e.kind==SKILL) else UNKNOWN,
                            e.item or ("Ранг неизвестен" if e.variants and e.kind==SKILL else "Есть"),"В этапе не задано",e.source or hero.source,
                            "\n".join(e.mods) or e.note,outside=True,has_item=e.kind==GEAR))
    return rows
