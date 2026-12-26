"""Local evidence from ONE planner stage. Never use a URL or build title as a scoring rule."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
import re
from catalog import ROOT, TREE, HASH, label, MOD_INDEX, in_set
from catalog_updates import template
from modifiers import normalized_mod, TERMS

NUMBER=re.compile(r"[-+]?\d+(?:\.\d+)?")
RU_KEYS={v.casefold():k for k,v in TERMS.items()}
# Both planner spellings share one Russian label. Trade uses the shorter key.
STAT_ALIASES={
    f"#% {direction} armour and evasion rating":f"#% {direction} armour and evasion"
    for direction in ("increased","reduced")
}

@lru_cache(maxsize=8192)
def stat(text):
    text=normalized_mod(re.sub(r"\{[^}]*\}", "", text).strip()).casefold()
    key=" ".join(NUMBER.sub("#",text).split())
    key=RU_KEYS.get(key,key)
    return STAT_ALIASES.get(key,key),tuple(float(n) for n in NUMBER.findall(text))

@lru_cache(maxsize=8192)
def target_stat(text):
    """Only numeric targets can use the minimum of a positive PoB range."""
    key,values=stat(text)
    if key in TERMS or "(" not in text:return key,values
    def minimum(m):
        return m[1] if 0<float(m[1])<=float(m[2]) else m[0]
    plain=re.sub(r"\((\d+(?:\.\d+)?)[-–](\d+(?:\.\d+)?)\)",minimum,text)
    k,v=stat(plain)
    if k in TERMS and k in MOD_INDEX and k==template(text) and "#" in k and not plain.startswith("-"):
        return k,v
    return key,values


def effect_kind(line):
    """Identify unscored uses of a stat without attributing them to the equipped item."""
    clean=normalized_mod(line).casefold()
    if re.fullmatch(r"\+?\d+% surpassing chance to fire an additional arrow",clean):
        return "Дополнительная стрела · проверьте механику шанса"
    if re.fullmatch(r"\d+% increased evasion rating from equipped body armour",clean):
        return "Зависит от уклонения надетого доспеха"
    if clean.startswith("bonded:"):return "Связанный эффект · проверьте условие активации"
    if clean.startswith("grants skill:"):return "Предмет даёт умение · проверьте связку"
    if clean.startswith("allocates "):return "Выделяет пассивное умение · сверьте дерево"
    if clean.startswith("used when "):return "Условие срабатывания оберега"
    if re.fullmatch(r"charm slots: \d+",clean):return "Число ячеек для оберегов"
    if re.fullmatch(r"(?:armour|energy shield|evasion|evasion rating):\s*[0-9]+|corrupted",clean):return "Параметр предмета"
    if template(clean) in MOD_INDEX:return "Есть в базе PoB2 · без автоматической оценки"
    return ""


def gem_tags():
    result={}
    for part in re.split(r'\n\t(?=\[")',(ROOT/"data/Gems.lua").read_text("utf8")):
        game=re.search(r'\bgameId = "([^"]+)"',part)
        block=re.search(r'\btags = \{([^}]*)\}',part)
        if game and block:
            result[game[1].split("/")[-1]]=frozenset(re.findall(r"(\w+) = true",block[1]))
    return result

TAGS=gem_tags()
NAMES={"attack":"атаки","spell":"чары","minion":"приспешники","melee":"ближний бой",
       "projectile":"снаряды","fire":"огонь","cold":"холод","lightning":"молния","chaos":"хаос",
       "physical":"физический урон","bleed":"кровотечение","poison":"яд","crit":"критические удары",
       "armour":"броня","evasion":"уклонение","energy shield":"энергетический щит","life":"здоровье"}
DAMAGE={"fire","cold","lightning","chaos","physical"}
DEFENCES={"armour","evasion","energy shield","life"}
MODES={"minion","attack","spell"}
EVIDENCE={
    "minion":r"minion","spell":r"spell damage|cast speed|spell skills","attack":r"attack speed|attack damage|damage with attacks",
    "projectile":r"projectile (?:damage|speed)","melee":r"melee damage","bleed":r"bleeding","poison":r"poison damage|magnitude of poison",
    "crit":r"critical (?:hit chance|damage bonus)","life":r"maximum life","energy shield":r"(?:maximum |increased |and )energy shield",
    "armour":r"(?:increased |to )armour","evasion":r"(?:increased |to |and )evasion",
    **{k:rf"{k} damage" for k in DAMAGE}
}

@lru_cache(maxsize=8192)
def traits(line):
    line=re.sub(r"\[(?:[^\]|]+\|)?([^\]]+)\]",r"\1",line).casefold()
    # Do not mistake mitigation or damage taken for an offensive investment.
    if any(v in line for v in ("damage taken","damage from","damage you take","damage with hits against you")):
        return frozenset()
    if "minion" in line:return frozenset({"minion"})
    return frozenset(k for k,pattern in EVIDENCE.items() if re.search(pattern,line))

@dataclass(frozen=True)
class Profile:
    main:str
    basis:str
    choices:tuple
    tags:frozenset
    passives:dict
    repeated:dict
    defence:frozenset
    confidence:str
    unique_counts:dict
    stage_count:int
    shared:tuple=()

    @property
    def title(self):
        return label(self.main).split(" / ")[0] if self.main else "Основной навык не определён"

    @property
    def summary(self):
        detail=[NAMES[k] for k in NAMES if k in self.tags]
        return self.title+("  ·  "+", ".join(detail) if detail else "")

def names_for(tags):
    return ", ".join(NAMES[k] for k in NAMES if k in tags) or "мало данных"

def profile(stage,level=None,stages=(),choice="",weapon_set=None):
    from model import SKILL,GEAR,TREE as PASSIVE
    active=[e for e in stage.entries if level is None or e.start<=level<=e.end]
    if weapon_set:
        active=[e for e in active if (e.kind!=GEAR or in_set(e.key,weapon_set))
                and (e.kind!=PASSIVE or e.weapon in (0,weapon_set))]
    choices=tuple(dict.fromkeys(e.key for e in active if e.kind==SKILL and not e.parent))
    supports=defaultdict(set)
    sources=defaultdict(set)
    defensive=Counter()
    nodes=Counter()
    seen=set()
    for e in active:
        if e.kind==SKILL and e.parent:
            supports[e.parent].add(e.key)
        if e.kind==GEAR and not e.unique:
            local=set()
            for mod in e.mods:
                key,_=target_stat(mod)
                if key not in TERMS or "reduced " in key:continue
                sources[key].add(e.key)
                local.update(traits(key)&DEFENCES)
            defensive.update(local)
        if e.kind==PASSIVE and e.key not in seen:
            seen.add(e.key)
            node=TREE.get(HASH.get(e.key,e.key),{})
            node_traits=set()
            for line in node.get("stats",[]):
                if "reduced " not in line.casefold():
                    node_traits.update(traits(line))
            nodes.update(node_traits)
    repeats={k:len(v) for k,v in sources.items() if len(v)>1}
    defensive.update({k:v for k,v in nodes.items() if k in DEFENCES})
    defence=frozenset(k for k,v in defensive.items() if v>=2 and v*2>=max(defensive.values()))
    relevant=[]
    for key in choices:
        tags=TAGS.get(key,frozenset())
        if not (tags&MODES) or tags&{"travel","active_blocking","aura","herald","curse","mark","warcry"}:continue
        if "buff" in tags and "minion" not in tags:continue
        relevant.append(key)
    main=""
    basis="В этом диапазоне уровней нет распознанной атакующей связки."
    explicit=False
    if choice in choices:
        main,basis,explicit=choice,"Вы выбрали навык для этого этапа.",True
    elif stage.main_skill and stage.main_skill in choices:
        main,basis,explicit=stage.main_skill,"Основная связка указана в файле PoB2.",True
    elif relevant:
        largest=max(len(supports[k]) for k in relevant)
        leaders=[k for k in relevant if len(supports[k])==largest]
        if len(leaders)==1:
            main=leaders[0]
            basis="Единственный распознанный боевой навык." if len(relevant)==1 else f"Самая длинная боевая связка. Поддержек — {largest}."
        else:
            basis="Несколько равных связок. Учтены только общие теги. Можно выбрать навык вручную."
    if main:tags=set(TAGS.get(main,()))
    elif relevant:tags=set.intersection(*(set(TAGS[k]) for k in leaders))
    else:tags=set()
    tags.intersection_update(NAMES)
    if "minion" in tags:tags.difference_update({"attack","spell"})
    if main and not tags:
        basis+=" В каталоге нет подходящих тегов."
    if "attack" in tags:
        if nodes["bleed"]>=2:tags.add("bleed")
        if nodes["poison"]>=2:tags.add("poison")
    if nodes["crit"]>=2 and tags&{"attack","spell"}:tags.add("crit")
    if "bleed" in tags:tags.add("physical")
    if tags&MODES and not tags&DAMAGE:
        tags.update(k for k in DAMAGE if nodes[k]>=2)
    if not main or not TAGS.get(main,set())&MODES:confidence="низкая"
    elif explicit or (len(supports[main])>=2 and any(nodes[t]>=2 for t in tags)):confidence="высокая"
    else:confidence="средняя"
    counts=Counter()
    for other in stages or (stage,):
        counts.update({e.unique.casefold() for e in other.entries if e.kind==GEAR and e.unique})
    return Profile(main,basis,choices,frozenset(tags),dict(nodes),repeats,defence,confidence,dict(counts),len(stages) or 1)

BENEFICIAL_REDUCTIONS=frozenset({
    "#% reduced attribute requirements","#% reduced flask charges used",
    "#% reduced charges per use","#% reduced charm charges used",
})


def priority(slot,key,p):
    """Return a traceable priority for a positive target modifier."""
    if key not in TERMS or ("reduced " in key and key not in BENEFICIAL_REDUCTIONS):
        return 0,"Нет надёжного правила сравнения"
    if not p:return 2,"Без данных об этапе"
    if any(x in key for x in ("rarity of items","light radius","thorns damage")):
        return 1,"Дополнительное свойство"
    if slot.startswith(("Flask","Charm")):
        return (4,"Восстановление при использовании") if "recovered" in key or "recover " in key else (2,"Свойство расходника")
    if slot=="Boots1" and key=="#% increased movement speed":return 4,"Скорость на сапогах"
    evidence=traits(key)
    tags=p.tags
    for shared_key,needed,other,target in p.shared:
        if shared_key==key:
            info=f"Другие слоты дают {other:g} из {target:g} по плану комплекта"
            if needed<=0:return 1,info+" · цель уже покрыта"
            return 4,info+f" · осталось {needed:g}"
    if "resistance" in key:
        return 2,"Проверьте сопротивления на всём комплекте"
    if "level of all" in key and "skills" in key:
        kinds={k for k in NAMES if k in key}
        if kinds and kinds<=tags:return 4,"Уровень профильных умений"
        if kinds and tags&MODES:return 1,"Связь с основным навыком не подтверждена"
    if evidence & DEFENCES:
        matches=evidence&p.defence
        if "maximum life" in key and slot=="Boots1":return 2,"Запас здоровья"
        if matches:return 4,"В экипировке и дереве • "+names_for(matches)
        if "maximum life" in key and "energy shield" not in p.defence:return 4,"Запас здоровья"
    if "minion" in key:
        if "minion" in tags:return 4,"Основной навык призывает приспешников"
        if tags&MODES:return 1,"Не подтверждена связка приспешников"
    weapon=slot.startswith(("Weapon","Offhand"))
    attack_only=("to attacks" in key or "with attacks" in key or "with bows" in key or "attack speed" in key or "accuracy rating" in key or
                 (weapon and (key.startswith("adds ") or "increased physical damage" in key))) and "to spells" not in key
    spell_only="spell" in key or "cast speed" in key
    if tags&MODES:
        if (attack_only and "attack" not in tags) or (spell_only and "spell" not in tags):
            return 1,"Не основной тип урона"
        if "minion" in tags and (evidence&DAMAGE or evidence&{"attack","spell","crit","projectile"}):
            return 1,"В строке нет указания на приспешников"
        if "elemental damage" in key and tags&{"cold","lightning","fire"} and "minion" not in tags:
            return 4,"Стихийный урон основного навыка"
        if spell_only and "spell" in tags:return 4,"Основной навык • чары"
        if "attack speed" in key and "bleed" in tags:return 2,"Скорость помогает наносить удары, сила кровотечения зависит от физического урона удара"
        if "attack speed" in key and "attack" in tags:return 4,"Основной навык • атака"
        if attack_only and "attack" in tags and "physical" in evidence and weapon and not tags&DAMAGE:
            return 4,"Физический урон оружия для атак"
        if "ailments" in key and tags&{"bleed","poison"}:return 4,"В дереве есть вложения в состояния"
        matching=evidence&tags
        if matching:return 4,"Совпадает с направлением билда • "+names_for(matching)
        if key.startswith("adds ") and "attack" in tags and not tags&DAMAGE:return 2,"Добавленный урон для атак"
    if any(p.passives.get(k,0)>=2 for k in evidence):
        return 4,"Поддержано несколькими пассивками"
    if p.repeated.get(key,0)>=2:
        return 4,f"Встречается на {p.repeated[key]} слотах этого этапа"
    return 2,"Указано в плане этапа"
