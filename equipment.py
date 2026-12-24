"""Stage-local estimate of affix coverage, independent of price, rarity and total DPS."""
from dataclasses import dataclass, replace
from build_profile import Profile, priority, stat, target_stat, effect_kind
import json
import re
from catalog import ROOT
from modifiers import russian, TERMS, normalized_mod, item_info

SWORDS=json.loads((ROOT/"data/swords.json").read_text("utf8"))
WEAPONS=json.loads((ROOT/"data/weapon_types.json").read_text("utf8"))
WEAPONS.update(SWORDS)
# First entry is the display name. Other forms come from clipboard class headers.
WEAPON_NAMES={
    5:("Двуручный меч","двуручные мечи","two hand swords","two handed swords","two hand sword"),
    6:("Одноручный меч","одноручные мечи","one hand swords","one handed swords","one hand sword"),
    10:("Щит","щиты","башенные щиты","shield","shields","tower shields","tower shield"),
    47:("Одноручный топор","одноручные топоры","one hand axes","one handed axes","one hand axe"),
    48:("Двуручный топор","двуручные топоры","two hand axes","two handed axes","two hand axe"),
    49:("Одноручная булава","одноручные булавы","one hand maces","one handed maces","one hand mace"),
    50:("Двуручная булава","двуручные булавы","two hand maces","two handed maces","two hand mace"),
    51:("Копьё","копья","копье","spears","spear"),
    52:("Когти","claws","claw"),
    53:("Боевой посох","боевые посохи","quarterstaves","quarterstaff"),
    54:("Цеп","цепы","flails","flail"),
    55:("Жезл","жезлы","wands","wand"),
    56:("Посох","посохи","staves","staff"),
    57:("Лук","луки","bows","bow"),
    58:("Арбалет","арбалеты","crossbows","crossbow"),
    59:("Скипетр","скипетры","sceptres","sceptre","scepters","scepter"),
    60:("Ловушка","ловушки","traps","trap"),
    61:("Талисман","талисманы","talismans","talisman"),
    62:("Щит","targes","targe"),
    63:("Щит","crest shields","crest shield"),
    64:("Баклер","баклеры","bucklers","buckler"),
    65:("Фокус","фокусы","foci","focus"),
    66:("Колчан","колчаны","quivers","quiver"),
}
WEAPON_ALIASES={name.casefold():cls for cls,names in WEAPON_NAMES.items() for name in names}
OFFHAND_TYPES={10,62,63,64,65,66}
PRIORITY={4:"Сначала",2:"Затем",1:"Бонус",0:"Без оценки"}
RARITY={"rare":"Редкий","magic":"Волшебный","normal":"Обычный","unique":"Уникальный","relic":"Реликвия",
        "редкий":"Редкий","волшебный":"Волшебный","магический":"Волшебный","обычный":"Обычный",
        "нормальный":"Обычный","уникальный":"Уникальный"}
def weapon_class(item):
    header=item.item_class.strip().casefold().replace("-"," ")
    name=item.item.strip().casefold()
    cls=WEAPON_ALIASES.get(header) if header else WEAPONS.get(name,WEAPON_ALIASES.get(name))
    # Targes and crest shields share the shield family. Bucklers are distinct.
    return 10 if cls in (62,63) else cls

# Single-stat requirements can also be met by broader properties on the same item.
# Never infer the reverse, or treat elemental resistance as chaos resistance.
INCLUDES={
    "# to all attributes":("# to strength","# to dexterity","# to intelligence"),
    "# to strength and dexterity":("# to strength","# to dexterity"),
    "# to strength and intelligence":("# to strength","# to intelligence"),
    "# to dexterity and intelligence":("# to dexterity","# to intelligence"),
    "#% to lightning and chaos resistances":("#% to lightning resistance","#% to chaos resistance"),
    "#% to fire and chaos resistances":("#% to fire resistance","#% to chaos resistance"),
    "#% to cold and chaos resistances":("#% to cold resistance","#% to chaos resistance"),
    "#% to all elemental resistances":("#% to cold resistance","#% to fire resistance","#% to lightning resistance"),
}

def observations(lines):
    direct={}
    for line in lines:
        key,values=stat(line)
        if values:direct.setdefault(key,[]).append((line,values))
    # Do not double-count the same line, or add alternative rolls together.
    result={k:list(v) for k,v in direct.items()}
    for group,parts in INCLUDES.items():
        if group not in direct:continue
        line,values=max(direct[group],key=lambda pair:pair[1][0])
        if len(values)!=1:continue
        for key in parts:
            candidates=result.setdefault(key,[])
            if candidates:
                prior,nums=max(candidates,key=lambda pair:pair[1][0])
                candidates[:]=[(prior+" + "+line,(nums[0]+values[0],))]
            else:candidates.append((line,values))
    return result

@dataclass(frozen=True)
class Affix:
    target:str
    weight:int
    found:str=""
    ratio:float=0
    reason:str=""

    @property
    def met(self):
        return bool(self.weight and self.found) and self.ratio>=1

    @property
    def comparison(self):
        """Current value first, then the goal. Do not mix score percentages with stat units."""
        target=russian(self.target)
        if not self.found:return target
        actual=russian(normalized_mod(self.found))
        if actual.casefold()==target.casefold():return target
        span=r"^Добавляет от (\d+) до (\d+) (.+)$"
        a,b=re.match(span,actual),re.match(span,target)
        if a and b and a[3]==b[3]:
            return f"{a[1]}–{a[2]} → {b[1]}–{b[2]} {b[3]}"
        pattern=r"^([-+]?\d+(?:\.\d+)?%?) (.+)$"
        a,b=re.match(pattern,actual),re.match(pattern,target)
        if a and b and a[2]==b[2]:return f"{a[1]} → {b[1]} {b[2]}"
        return actual+" → "+target

@dataclass(frozen=True)
class Rating:
    affixes:tuple
    score:int|None
    verdict:str
    tip:str
    guide:Profile|None
    rarity:str=""
    blocked:bool=False
    incomplete_plan:bool=False

    @property
    def progress(self):
        _,met,total=self.counts
        return f"Из известных целей {met} из {total}"

    @property
    def good(self):
        return self.score is not None and self.score>=70 and all(a.ratio>=.75 for a in self.affixes if a.weight==4)

    @property
    def next_affix(self):
        return max((a for a in self.affixes if a.weight and not a.met),key=lambda a:(a.weight,-a.ratio),default=None)

    @property
    def counts(self):
        goals=[a for a in self.affixes if a.weight]
        return sum(bool(a.found) for a in goals),sum(a.met for a in goals),len(goals)

    @property
    def coverage(self):
        found,met,n=self.counts
        return f"Свойства {found} из {n}   ·   Цели {met} из {n}"

    @property
    def purpose(self):
        if not self.guide or not self.affixes:return ""
        key=stat(self.affixes[0].target)[0]
        if "movement speed" in key:return "Скорость помогает уходить из опасных зон. Даже меньший бонус уже полезен."
        if "maximum life" in key:return "Здоровье увеличивает запас на случай сильного удара. Сверьте сопротивления после замены."
        if "resistance" in key:return "Сверьте сопротивления всего комплекта. Недостающее можно добрать на другом слоте."
        if "physical damage" in key or "lightning damage" in key:
            if "меч" in self.tip:return "Сравните итоговый урон и скорость оружия. Сильная база может выиграть при меньших процентах."
            return "Проверьте, действует ли бонус к урону на основной навык."
        return ""

SHARED={f"#% to {element} resistance" for element in ("fire","cold","lightning","chaos")}
SHARED.update(("# to strength","# to dexterity","# to intelligence"))


def shared_profiles(guide,goals,items,level):
    """Compare explicit additive targets across permanent slots, never multiple weapon sets."""
    groups={}
    for e in goals:
        if e.key.startswith(("Weapon","Offhand","Flask","Charm")) or e.unique:continue
        if level is not None and not e.start<=level<=e.end:continue
        if level is None and (e.start or e.end<100):continue
        for line in e.mods:
            key,values=target_stat(line)
            if key in SHARED and len(values)==1 and values[0]>0:
                groups.setdefault(key,[]).append((e.key,values[0]))
    result={}
    for key,slots in groups.items():
        if len(set(k for k,_ in slots))!=len(slots) or len(slots)<2:continue
        total=sum(v for _,v in slots)
        for slot,target in slots:
            other=0
            for peer,_ in slots:
                if peer==slot:continue
                item=items.get(peer)
                if not item or item.partial or any(m.casefold() in ("unidentified","неопознано","не опознано") for m in item.mods):break
                lines=observations(item.mods).get(key,[])
                if len(lines)!=1 or len(lines[0][1])!=1 or "(" in lines[0][0] and target_stat(lines[0][0])!=stat(lines[0][0]):break
                other+=lines[0][1][0]
            else:
                if other>=total or other<total-target:
                    result.setdefault(slot,[]).append((key,total-other,other,total))
    return {slot:replace(guide,shared=tuple(values)) for slot,values in result.items()}


def roll_fraction(key,values,targets):
    # Added damage is sampled from an interval. Compare average hits, not the worst endpoint.
    if len(targets)==2 and key.startswith("adds # to # ") and "damage" in key:
        return max(0,min(1,sum(values)/sum(targets)))
    return min((max(0,min(1,a/b)) for a,b in zip(values,targets) if b>0),default=0)


def evaluate(goal,have=None,guide=None):
    """Zero for unverified lines on complete items only. Partial OCR never yields a grade."""
    rarity=RARITY.get(have.rarity,"") if have else ""
    if have and any(m.casefold() in ("unidentified","неопознано","не опознано","неопознанный") for m in have.mods):
        return Rating((),None,"Свойства скрыты","Нужны данные опознанной вещи.",guide,rarity,True)
    if goal.unique:
        same=bool(have and have.unique and goal.unique.casefold()==have.unique.casefold())
        if same:
            title="Уникальный предмет найден"
        elif not have or have.partial or (have.unique and re.search("[а-яё]",have.unique,re.I)):
            title="Проверьте название"
        else:title="В плане другой предмет"
        count=guide.unique_counts.get(goal.unique.casefold(),0) if guide else 0
        repeat=f" Указан на {count} из {guide.stage_count} этапов." if count>1 else ""
        return Rating((),None,title,goal.unique+"."+repeat+" Проверьте особый эффект. По одному названию нельзя решить, обязателен ли он.",guide,rarity)
    if not goal.mods:
        return Rating((),None,"Нет числовых целей","В плане есть только подсказка. Сравните эффект предмета с описанием этапа.",guide,rarity)
    observed=observations(have.mods) if have else {}
    affixes=[]
    for mod in dict.fromkeys(goal.mods):
        key,targets=target_stat(mod)
        w,reason=priority(goal.key,key,guide)
        if not targets or min(targets)<=0:w,reason=0,"Нет положительной числовой цели"
        if key.startswith("adds # to # ") and "damage" in key:reason+=" · средний урон"
        if not w:reason=effect_kind(mod) or reason
        if w and stat(mod)[0]!=key:reason+=" · цель по нижней границе диапазона"
        best,found=0,""
        for line,values in observed.get(key,[]):
            if len(values)!=len(targets):continue
            ratio=roll_fraction(key,values,targets)
            if not found or ratio>best:best,found=ratio,line
        affixes.append(Affix(mod,w,found,best,reason))
    affixes=tuple(sorted(affixes,key=lambda a:-a.weight))
    total=sum(a.weight for a in affixes)
    if goal.key.startswith(("Weapon","Offhand")):
        expected=weapon_class(goal)
        if not expected:
            return Rating(affixes,None,"Уточните тип оружия","Тип предмета в плане неизвестен. Проверьте требования навыка.",guide,rarity,True)
        tip=WEAPON_NAMES[expected][0]+". Другая база того же типа допустима. Редкость баллов не даёт."
        if have and not have.partial:
            actual=weapon_class(have)
            if actual!=expected:
                return Rating(affixes,None,"Другой тип оружия" if actual else "Уточните тип оружия",tip,guide,rarity,True)
    elif goal.key.startswith(("Flask","Charm")):
        tip="Сравните также основной эффект и расход зарядов. Редкость сама по себе баллов не даёт."
    elif guide:
        tip="Проверьте тип предмета и требования навыка. Сравнение учитывает свойства. Редкость баллов не даёт."
    else:
        tip="Для этого билда порядок важности неизвестен. Распознанные свойства имеют одинаковый вес."
    # PoB lists item header totals alongside actual affixes. A defence total
    # isn't another bonus. Keep it visible without counting it as a new target.
    unknown=[a for a in affixes if not a.weight and target_stat(a.target)[0] not in TERMS
             and not re.fullmatch(r"(?:armour|energy shield|evasion|evasion rating):\s*[0-9]+|corrupted",a.target,re.I)]
    if not total:
        if unknown:
            return Rating(affixes,None,"Нет сопоставимых свойств","Проверьте эффекты вручную. Для них нет числовой оценки.",guide,rarity,True,True)
        return Rating(affixes,None,"Нет сопоставимых свойств",tip,guide,rarity)
    if not have:
        return Rating(affixes,None,"Ориентир для поиска",tip,guide)
    if have.partial:
        return Rating(affixes,None,"Видна часть свойств",tip,guide,rarity)
    if unknown:
        missing=sum(not effect_kind(a.target) for a in unknown)
        hint=f"Вне оценки — {len(unknown)}. Из них неизвестных — {missing}. Проверьте эти строки вручную."
        title="Часть целей не распознана" if missing else "Есть особые эффекты"
        return Rating(affixes,None,title,hint,guide,rarity,True,True)
    if any(target_stat(line)!=stat(line) for line in have.mods):
        return Rating(affixes,None,"Нет точного значения","В описании предмета указан диапазон. Скопируйте вещь из игры через Ctrl+C.",guide,rarity,True)
    if not any(a.found and a.weight for a in affixes):
        # A missing translation, metadata or an empty export is not proof of zero utility.
        unknown=any(stat(m)[0] not in TERMS and stat(m)[1] and ":" not in m and not item_info(m) for m in have.mods)
        if unknown or not any(key in TERMS for key in observed):
            if unknown:
                return Rating(affixes,None,"Есть неизвестные свойства","Сверьте их с целями этапа вручную. Совпадения не подтверждены.",guide,rarity,True)
            return Rating(affixes,None,"Нет знакомых свойств","Скопируйте опознанный предмет целиком через Ctrl+C и сверьте свойства с билдом.",guide,rarity,True)
    completed=all(a.met for a in affixes if a.weight)
    score=100 if completed else min(99,round(100*sum(a.weight*a.ratio for a in affixes)/total))
    strong=all(a.ratio>=.75 for a in affixes if a.weight==4)
    verdict=("Цели по свойствам достигнуты" if completed else "Хороший вариант" if score>=70 and strong
             else "Близко к цели" if score>=70 else "Промежуточный вариант" if score>=40 else "Мало совпадений")
    return Rating(affixes,score,verdict,tip,guide,rarity)
