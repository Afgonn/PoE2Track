"""Data-only Russian PoE2 dictionary. Remote strings are never patterns or code."""
import json
import re
from functools import lru_cache

from catalog_updates import DATA, CACHE, RAW, sha, read, encode, metadata, atom

MANIFEST=RAW+"pobredux/pob-redux/main/locales/poe2.json"
PACK="https://art.pobredux.com/locales/"
VERSION=re.compile(r"\d{1,4}(?:\.\d{1,4}){2,6}")
FIELD=re.compile(r"\{([0-9])\}")
UNITS=re.compile(r"[+-]?\{[0-9]\}%?")
# One value can have a roll hint from Ctrl+Alt+C, or be a target range.
VALUE=re.compile(r"(?:\d+(?:[.,]\d+)?(?:\(\d+(?:\.\d+)?[-–]\d+(?:\.\d+)?\))?|\(\d+(?:\.\d+)?[-–]\d+(?:\.\d+)?\))")
CYR=re.compile("[А-Яа-яёЁ]")
SECTIONS={"passives":1000,"statExact":1000,"statTemplates":5000,"gems":500,"clientLabels":1000}


def unpack(raw, info):
    import zstandard as zstd
    if len(raw)!=info["size"] or sha(raw)!=info["hash"]:raise ValueError("locale digest")
    if not 0<zstd.frame_content_size(raw)<=24*1024**2:raise ValueError("locale size")
    pack=json.loads(zstd.ZstdDecompressor(max_window_size=24576).decompress(raw,allow_extra_data=False))
    if (pack["game"],pack["locale"],pack["version"])!=("poe2","ru",info["version"]):
        raise ValueError("locale identity")
    return validate({k:pack[k] for k in SECTIONS})


def validate(data):
    for k,n in SECTIONS.items():
        group=data[k]
        if not isinstance(group,dict) or not n<=len(group)<=75000:raise ValueError("locale section")
        if not all(isinstance(v,str) and len(v)<=8000 and len(key)<=8000 for key,v in group.items()):
            raise ValueError("locale strings")
    return data


def manifest(raw):
    obj=json.loads(raw)
    entry=obj["files"]["ru"]
    if (obj["game"]!="poe2" or entry.get("hasDat") is not True or
        not VERSION.fullmatch(obj["version"]) or not re.fullmatch("[a-f0-9]{64}",entry["hash"]) or
        not isinstance(entry["size"],int) or not 0<entry["size"]<=4*1024**2):
        raise ValueError("locale manifest")
    return dict(version=obj["version"],hash=entry["hash"],size=entry["size"])


def load(cache=CACHE):
    for p in (cache/"ru.json",cache/"ru-previous.json",DATA/"ru-meta.json"):
        try:
            meta=metadata(p)
            if not VERSION.fullmatch(meta["version"]) or not re.fullmatch("[a-f0-9]{64}",meta["hash"]):continue
            if not re.fullmatch("[a-f0-9]{64}",meta["digest"]):continue
            path=DATA/"ru-pack.json" if p.parent==DATA else cache/(meta["digest"]+".json")
            raw=read(path)
            if sha(raw)==meta["digest"]:return meta,validate(json.loads(raw))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError):continue
    return {"version":"0.0.0","hash":"","digest":""},{k:{} for k in SECTIONS}


def update(cache,download):
    info=manifest(download(MANIFEST,65536))
    old,_=load(cache)
    if old["hash"]==info["hash"]:return False
    if tuple(map(int,info["version"].split(".")))<tuple(map(int,old["version"].split("."))):
        raise ValueError("older locale")
    raw=download(PACK+info["hash"]+".json.zst",4*1024**2)
    payload=encode(unpack(raw,info))
    if len(payload)>16*1024**2:raise ValueError("locale too large")
    info["digest"]=sha(payload)
    atom(cache/(info["digest"]+".json"),payload)
    if old["digest"] and old["digest"]!=info["digest"] and old["digest"]!=metadata(DATA/"ru-meta.json").get("digest"):
        atom(cache/"ru-previous.json",encode(old))
    atom(cache/"ru.json",encode(info))
    return old["hash"]!=info["hash"]


def normalized(s):
    return " ".join(s.casefold().split())


def safe(s):
    return CYR.search(s) and not any(c in s for c in "<>\x00")


def index(pairs,reverse=False):
    result={}
    for en,ru in pairs:
        if not reverse and not safe(ru):continue
        fields=FIELD.findall(en)
        if not fields or sorted(UNITS.findall(en))!=sorted(UNITS.findall(ru)):continue
        if any(c in FIELD.sub("",en+ru) for c in "{}"):continue
        if VALUE.search(FIELD.sub("",en)):continue
        key=normalized(FIELD.sub("#",en))
        pair=(fields,ru)
        if result.setdefault(key,pair)!=pair:result[key]=None
    return result


def translate(s,table):
    match=table.get(normalized(VALUE.sub("#",s)))
    if not match:return None
    ids,template=match
    values=VALUE.findall(s)
    if len(values)!=len(ids):return None
    slots=dict(zip(ids,values))
    if any(v!=slots[k] for k,v in zip(ids,values)):return None
    return FIELD.sub(lambda m:slots[m[1]],template)


INFO,DATA_RU=load()
PASSIVES={k:v for k,v in DATA_RU["passives"].items() if safe(v)}
FORWARD=index(DATA_RU["statTemplates"].items())

def label_text(key):
    value=DATA_RU["clientLabels"].get(key)
    if value and safe(value):return value


def item_text(line):
    """Translate only complete item sections with typed values."""
    if line=="Corrupted":return label_text(line)
    match=re.fullmatch(r"(Armour|Evasion|Energy Shield|Charm Slots): (\d+)",line)
    if match:
        title=label_text(match[1])
        if title:return title+": "+match[2]
    if line.startswith("Bonded: "):
        title=label_text("Bonded:")
        effect=from_en(line[8:])
        if title and effect:return title+" "+effect
    if line.startswith("Allocates "):
        name=PASSIVES.get(line[10:])
        wording=DATA_RU["statTemplates"].get("Allocates {0}","")
        if name and safe(wording) and FIELD.findall(wording)==["0"]:return wording.replace("{0}",name)
    match=re.fullmatch(r"Grants Skill: (?:Level (\d+|\(\d+[-–]\d+\)) )?(.+)",line)
    if match:
        name=DATA_RU["gems"].get(match[2])
        title=label_text("Grants Skill")
        level=label_text("Level")
        if title and name and safe(name) and (not match[1] or level):
            return title+": "+name+(" · "+level+" "+match[1] if match[1] else "")


@lru_cache(maxsize=16384)
def from_en(s):
    if not s or CYR.search(s) or "#" in s:return None
    exact=DATA_RU["statExact"].get(s)
    if exact and safe(exact) and re.findall(r"[+-]?\d+(?:\.\d+)?%?",s)==re.findall(r"[+-]?\d+(?:\.\d+)?%?",exact):return exact
    return translate(s,FORWARD)


@lru_cache(maxsize=1)
def reverse_index():
    pairs=((ru,en) for en,ru in DATA_RU["statTemplates"].items() if safe(ru))
    return index(pairs,reverse=True)


def from_ru(s):
    if not CYR.search(s) or "#" in s:return None
    result=translate(s,reverse_index())
    return result if result and from_en(result)==s else None
