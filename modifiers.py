"""Translate known affixes and canonicalize clipboard rolls without changing the source."""
from functools import lru_cache
from ru_catalog import from_en, from_ru, item_text
import re

TERMS={
    "#% increased dexterity":"#% увеличение ловкости",
    "#% increased strength":"#% увеличение силы",
    "#% increased intelligence":"#% увеличение интеллекта",
    "#% increased projectile speed with this weapon":"#% увеличение скорости снарядов этим оружием",
    "#% increased magnitude of non-damaging ailments you inflict":"#% увеличение силы накладываемых состояний, не наносящих урон",
    "#% increased flask charges gained":"#% увеличение числа получаемых зарядов флаконов",
    "gain #% of damage as extra cold damage":"#% урона в виде дополнительного урона от холода",
    "gain #% of damage as extra fire damage":"#% урона в виде дополнительного урона от огня",
    "gain #% of damage as extra lightning damage":"#% урона в виде дополнительного урона от молнии",
    "gain #% of damage as extra chaos damage":"#% урона в виде дополнительного урона хаосом",
    "hits have #% chance to refresh bleeding duration":"Удары с #% шансом могут обновить длительность кровотечения",
    "#% increased mana recovery from flasks":"#% увеличение восстановления маны от флаконов",
    "has # charm slot":"Имеет # ячейку для оберегов",
    "has # charm slots":"Имеет # ячейки для оберегов",
    "# to any attribute":"# к любой характеристике",
    "# to strength and dexterity":"# к силе и ловкости",
    "empowered attacks deal #% increased damage":"Урон усиленных атак увеличен на #%",
    "gain # rage on melee hit":"# свирепости при попадании в ближнем бою",
    "projectiles have #% chance to chain an additional time from terrain":"#% шанс дополнительного рикошета снарядов от поверхности",
    "#% increased stun buildup against enemies within # metres":"Накопление оглушения увеличено на #% против врагов в радиусе # м",
    "# life regeneration per second":"Регенерация # здоровья в секунду",
    "# to # physical thorns damage":"От # до # физического урона от шипов",
    "#% chance to gain a charge when you kill an enemy":"#% шанс получить заряд при убийстве врага",
    "#% of armour also applies to elemental damage":"#% брони также действует на стихийный урон",
    "also grants # guard":"Также даёт # обороны",
    "causes #% increased stun buildup":"Накопление оглушения увеличено на #%",
    "gain # life per enemy killed":"# здоровья за каждого убитого врага",
    "gain # mana per enemy killed":"# маны за каждого убитого врага",
    "gain deflection rating equal to #% of evasion rating":"Отклонение в размере #% от уклонения",
    "gains # charges per second":"Получает # заряда в секунду",
    "leech #% of physical attack damage as mana":"Похищение #% физического урона от атак в виде маны",
    "leeches #% of physical damage as life":"Похищение #% физического урона в виде здоровья",
    "gain # life per enemy hit with attacks":"# здоровья за каждого задетого атакой врага",
    "#% increased armour, evasion and energy shield":"#% увеличение брони, уклонения и энергетического щита",
    "#% increased critical hit chance for attacks":"#% увеличение шанса критического удара атаками",
    "#% increased effect of socketed items":"#% увеличение эффекта размещённых предметов",
    "#% increased global defences":"#% увеличение общей защиты",
    "#% increased charges":"#% увеличение числа зарядов",
    "#% increased damage":"#% увеличение урона",
    "#% increased damage with bow skills":"#% увеличение урона умениями лука",
    "#% increased curse magnitudes":"#% увеличение силы проклятий",
    "#% increased charm effect duration":"#% увеличение длительности эффекта оберегов",
    "#% increased charm charges gained":"#% увеличение числа получаемых зарядов оберегов",
    "#% reduced charm charges used":"#% уменьшение расхода зарядов оберегов",
    "#% of recovery applied instantly":"#% восстановления применяется мгновенно",
    "#% to lightning and chaos resistances":"#% к сопротивлениям молнии и хаосу",
    "#% to fire and chaos resistances":"#% к сопротивлениям огню и хаосу",
    "#% to cold and chaos resistances":"#% к сопротивлениям холоду и хаосу",
    "leeches #% of physical damage as mana":"Похищение #% физического урона в виде маны",
    "recover # life when used":"При использовании восстанавливает # здоровья",
    "recover # mana when used":"При использовании восстанавливает # маны",
}
_ITEM_INFO=re.compile(
    r"^(?:(?:item level|уровень предмета|quality|качество|implicits|unique id|variant|selected variant)\s*:"
    r"|(?:требуется|требования|requires|requirements)\b"
    r"|(?:уровень|level|сила|ловкость|интеллект|str|dex|int|strength|dexterity|intelligence)\s*:?\s*\d+)",re.I)

def item_info(line):
    """Non-affix metadata retained in copied descriptions, including multiline requirements."""
    return bool(_ITEM_INFO.match(line.strip()))
for en,ru in {
    "accuracy rating":"меткости","all attributes":"ко всем характеристикам","armour":"броне",
    "dexterity":"ловкости","evasion rating":"уклонению","intelligence":"интеллекту",
    "level of all attack skills":"уровню всех умений атак","level of all melee skills":"уровню всех умений ближнего боя",
    "level of all trap skills":"уровню всех умений ловушек","maximum energy shield":"максимуму энергетического щита",
    "maximum life":"максимуму здоровья","maximum mana":"максимуму маны","maximum rage":"максимуму свирепости",
    "spirit":"духу","strength":"силе","strength and intelligence":"силе и интеллекту","stun threshold":"порогу оглушения",
}.items():
    TERMS["# to "+en]="# "+(ru if ru.startswith("ко ") else "к "+ru)
for en,ru in {
    "all elemental resistances":"ко всем сопротивлениям стихиям","chaos resistance":"к сопротивлению хаосу",
    "cold resistance":"к сопротивлению холоду","fire resistance":"к сопротивлению огню",
    "lightning resistance":"к сопротивлению молнии","critical damage bonus":"к бонусу критического урона",
}.items():
    TERMS["#% to "+en]="#% "+ru
for en,ru in {
    "projectile damage":"урона снарядами","damage with two handed weapons":"урона двуручным оружием",
    "armour and evasion rating":"брони и уклонения","magnitude of bleeding you inflict":"силы накладываемого кровотечения",
    "area of effect for attacks":"области действия атак","attack area damage":"урона атаками по области",
    "stun buildup":"накопления оглушения",
    "amount recovered":"объёма восстановления","armour":"брони","armour and energy shield":"брони и энергетического щита",
    "armour and evasion":"брони и уклонения","attack speed":"скорости атаки","charges gained":"числа получаемых зарядов",
    "critical damage bonus":"бонуса критического урона","critical hit chance":"шанса критического удара",
    "duration":"длительности","evasion rating":"уклонения","fire damage":"урона от огня",
    "flask life recovery rate":"скорости восстановления здоровья флаконом","light radius":"радиуса обзора",
    "flask mana recovery rate":"скорости восстановления маны от флакона",
    "lightning damage":"урона от молнии","magnitude of damaging ailments you inflict":"силы накладываемых вами состояний, наносящих урон",
    "mana regeneration rate":"скорости регенерации маны","maximum charges":"максимума зарядов",
    "maximum life":"максимума здоровья","movement speed":"скорости передвижения","physical damage":"физического урона",
    "rarity of items found":"редкости найденных предметов","recovery rate":"скорости восстановления",
    "attribute requirements":"требований к характеристикам","charges per use":"расхода зарядов за применение",
    "flask charges used":"расхода зарядов флакона","cast speed":"скорости сотворения чар",
    "spell damage":"урона от чар","cold damage":"урона от холода","energy shield":"энергетического щита",
}.items():
    TERMS["#% increased "+en]="#% увеличение "+ru
    TERMS["#% reduced "+en]="#% уменьшение "+ru
for en,ru in {"lightning":"урона от молнии","fire":"урона от огня","physical":"физического урона",
              "cold":"урона от холода","chaos":"урона хаосом"}.items():
    for tail,suffix in (("",""),(" to attacks"," к атакам")):
        TERMS["adds # to # "+en+" damage"+tail]="Добавляет от # до # "+ru+suffix

# These templates also identify comparable positive affixes. Keep local, global,
# skill-specific and minion modifiers distinct. Do not generate reduced variants.
for en,ru in {
    "spell":"чар","physical spell":"физических чар","fire spell":"чар огня",
    "lightning spell":"чар молнии","cold spell":"чар холода","chaos spell":"чар хаоса",
    "projectile":"снарядов","minion":"приспешников",
}.items():
    TERMS["# to level of all "+en+" skills"]="# к уровню всех камней умений "+ru

for en,ru in {
    "maximum energy shield":"максимума энергетического щита",
    "evasion and energy shield":"уклонения и энергетического щита",
    "maximum mana":"максимума маны",
    "critical hit chance for spells":"шанса критического удара чарами",
    "critical spell damage bonus":"бонуса критического урона от чар",
    "spell area damage":"урона от чар по области",
    "elemental damage":"урона от стихий",
    "elemental damage with attacks":"урона от стихий атаками",
    "chaos damage":"урона хаосом",
    "damage with bows":"урона луками",
    "accuracy rating with bows":"меткости с луками",
    "attack speed with bows":"скорости атаки луками",
    "critical damage bonus with bows":"бонуса критического урона луками",
    "crossbow reload speed":"скорости перезарядки арбалетов",
    "minion duration":"длительности существования приспешников",
}.items():
    TERMS["#% increased "+en]="#% увеличение "+ru

TERMS.update({
    "#% more spell damage":"На #% больше урона от чар",
    "#% increased projectile speed":"#% повышение скорости снарядов",
    "#% increased energy shield recharge rate":"#% повышение скорости перезарядки энергетического щита",
    "#% faster start of energy shield recharge":"#% ускорение начала перезарядки энергетического щита",
    "minions deal #% increased damage":"Приспешники имеют #% увеличение урона",
    "minions have #% increased maximum life":"Приспешники имеют #% увеличение максимума здоровья",
    "minions have #% increased attack speed":"Приспешники имеют #% повышение скорости атаки",
    "minions have #% increased attack and cast speed":"Приспешники имеют #% повышение скорости атаки и сотворения чар",
    "minions have #% increased movement speed":"Приспешники имеют #% повышение скорости передвижения",
    "minions have #% increased critical damage bonus":"Приспешники имеют #% увеличение бонуса критического урона",
    "minions have #% increased area of effect":"Приспешники имеют #% увеличение области действия",
    "minions revive #% faster":"Приспешники воскрешаются на #% быстрее",
})

# Ctrl+Alt+C appends the possible tier range directly to the value rolled.
# A standalone range (no value in front of it) is not an observed roll.
_VALUE=r"[-+]?\d+(?:[.,]\d+)?"
_LIMITS=rf"\s*\(\s*{_VALUE}\s*[-–—−]\s*{_VALUE}\s*\)"
ROLL_LIMITS=re.compile(rf"(?<=[%\d]){_LIMITS}")
NUMBER=re.compile(rf"{_VALUE}(?:{_LIMITS})?")
MOD_ORIGIN=re.compile(
    r"(?:\s*\((?:implicit|enchant|crafted|rune|runes|augmented|"
    r"собственное|зачарование|создано|руна|руны|улучшено)\))+$",re.I)
LEAD=re.compile(r"^(?P<prefix>(?:[✓–?↓·]\s+)?(?:\d+\.\s+)?)(?P<body>.*)$")

@lru_cache(maxsize=4096)
def russian(line):
    """Match complete phrases only. A partial match could change the meaning of an affix."""
    if "\n" in line:return translated(line)
    if "←" in line:return "   ←   ".join(russian(p.strip()) for p in line.split("←"))
    prefix,body=LEAD.fullmatch(line.strip()).groups()
    if "#" in body:return line
    content=MOD_ORIGIN.sub("",body)
    key=" ".join(NUMBER.sub("#",content).casefold().split())
    template=TERMS.get(key)
    if not template:
        localized=from_en(content) or item_text(content)
        return prefix+localized+body[len(content):] if localized else line
    values=iter(NUMBER.findall(content))
    return prefix+re.sub("#",lambda _:next(values),template)+body[len(content):]

def translated(text):
    return "\n".join(russian(line) for line in text.splitlines())


@lru_cache(maxsize=4096)
def normalized_mod(line):
    # Only complete numeric lines are converted. Preserve unrecognised text.
    clean=re.sub(r"\{[^}]*\}", "",line)
    clean=re.sub(r"\[(?:[^\]|]+\|)?([^\]]+)\]",r"\1",clean)
    clean=" ".join(clean.replace("\u200b","").replace("\ufeff","").replace("−","-").split())
    clean=MOD_ORIGIN.sub("",ROLL_LIMITS.sub("",clean))
    clean=re.sub(r"(?<=\d),(?=\d)",".",clean)
    clean=re.sub(r"(?<=\d) +%","%",clean)
    clean=re.sub(r"^([+-]) +(?=\d)",r"\1",clean)
    patterns=[
        # A reverse catalogue template can end in a dangling "while". Match
        # only the complete unconditional phrase, never strip a real condition.
        (r"([+-]?\d+(?:\.\d+)?)% увеличение шанса критического удара",r"\1% increased Critical Hit Chance"),
        (r"([+-]?\d+(?:\.\d+)?)% уменьшение шанса критического удара",r"\1% reduced Critical Hit Chance"),
        (r"Добавляет от (\d+) до (\d+) урона от молнии к атакам",r"Adds \1 to \2 Lightning Damage to Attacks"),
        (r"Добавляет от (\d+) до (\d+) урона от молнии",r"Adds \1 to \2 Lightning Damage"),
        (r"\+(\d+) к меткости",r"+\1 to Accuracy Rating"),
        (r"(\d+)% повышение скорости атаки",r"\1% increased Attack Speed"),
        (r"(\d+)% повышение скорости передвижения",r"\1% increased Movement Speed"),
        (r"(\d+)% повышение редкости найденных предметов",r"\1% increased Rarity of Items found"),
        (r"(\d+)% (?:повышение|увеличение) скорости восстановления здоровья (?:от флакона|флаконом)",r"\1% increased Flask Life Recovery rate"),
        (r"(\d+)% (?:повышение|увеличение) скорости восстановления маны (?:от флакона|флаконом)",r"\1% increased Flask Mana Recovery rate"),
        (r"Вызывает увеличенное на (\d+)% накопление оглушения",r"Causes \1% increased Stun Buildup"),
        (r"(\d+)% повышение скорости сотворения чар",r"\1% increased Cast Speed"),
        (r"(\d+)% повышение брони и энергетического щита",r"\1% increased Armour and Energy Shield"),
        (r"\+?(\d+) к максимуму здоровья",r"+\1 to maximum Life"),
        (r"\+?(\d+) к максимуму маны",r"+\1 to maximum Mana"),
        (r"(\d+)% увеличение скорости передвижения",r"\1% increased Movement Speed"),
        (r"(\d+)% увеличение скорости атаки",r"\1% increased Attack Speed"),
        (r"(\d+)% увеличение физического урона",r"\1% increased Physical Damage"),
        (r"\+?(\d+) к силе",r"+\1 to Strength"),
        (r"\+?(\d+) к ловкости",r"+\1 to Dexterity"),
        (r"\+?(\d+) к интеллекту",r"+\1 to Intelligence"),
        (r"\+?(\d+) ко всем характеристикам",r"+\1 to all Attributes"),
        (r"\+?(\d+)% ко всем сопротивлениям стихиям",r"+\1% to all Elemental Resistances"),
        (r"\+?(\d+) к броне",r"+\1 to Armour"),
    ]
    for ru,en in [("огню","Fire"),("холоду","Cold"),("молнии","Lightning"),("хаосу","Chaos")]:
        patterns.append((r"\+?(\d+)% к сопротивлению "+ru,r"+\1% to "+en+" Resistance"))
    for pattern,target in patterns:
        match=re.fullmatch(pattern,clean,re.I)
        if match:
            return match.expand(target)
    if item_info(clean) or ":" in clean:return clean
    return from_ru(clean) or clean


