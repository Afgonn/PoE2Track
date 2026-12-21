"""Data-only imports from fixed public repositories. Never load code from downloaded files."""
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.request import build_opener, HTTPRedirectHandler, Request

ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"
BIN_DIR=Path(sys.executable).parent if getattr(sys,"frozen",False) else ROOT


def state_dir(binary,local):
    return local/"PoE2Track" if (binary/"installed.flag").is_file() else binary


APP_DIR=state_dir(BIN_DIR,Path(os.environ.get("LOCALAPPDATA",Path.home()/"AppData/Local")))
CACHE=APP_DIR/"databases"
GGG="grindinggear/poe2-skilltree-export"
POB="PathOfBuildingCommunity/PathOfBuilding-PoE2"
MOD_FILES=("ModItem.lua","ModFlask.lua","ModCharm.lua","ModItemExclusive.lua","ModCorrupted.lua","ModRunes.lua")
API="https://api.github.com/repos/"
RAW="https://raw.githubusercontent.com/"
INTERVAL=86400
MAX_FILE=16*1024*1024
BUNDLED="1.0.0"


def series(version):
    return "_".join(version.split(".")[:2])


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":"),sort_keys=True).encode("utf8")


def atom(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:temp.replace(path)
    finally:temp.unlink(missing_ok=True)


def read(path):
    if path.stat().st_size>MAX_FILE:raise ValueError("Слишком большой файл справочника")
    return path.read_bytes()


def check_tree(data):
    nodes=json.loads(data)["nodes"]
    if not isinstance(nodes,dict) or not 3500<=len(nodes)<=25000:raise ValueError("Неполное дерево")
    if sum(bool(v.get("id")) for v in nodes.values())<3000:raise ValueError("Нет ключей узлов")
    for h,v in nodes.items():
        if h=="root":continue
        if not (h.isdecimal() and len(h)<=10 and isinstance(v,dict) and v.get("skill")==int(h)
                and (v.get("id") is None or isinstance(v["id"],str)) and isinstance(v.get("name"),str)
                and isinstance(v.get("icon"),str)
                and all(isinstance(v.get(k),(float,int)) and abs(v[k])<1000000 for k in ("x","y"))
                and isinstance(v.get("stats"),list) and all(isinstance(line,str) for line in v["stats"])):
            raise ValueError("Изменился формат узла дерева")
        for field in ("in","out"):
            if not isinstance(v.get(field),list) or not all(str(key) in nodes for key in v[field]):
                raise ValueError("Неизвестная связь дерева")
        links=v.get("connections",[])
        if not isinstance(links,list) or not all(isinstance(l,dict) and "to" in l and
               all(isinstance(l.get(k), (int,float)) and math.isfinite(l[k]) for k in ("orbitX","orbitY") if "orbitX" in l)
               for l in links):raise ValueError("Изменился формат линий дерева")
    return nodes


_RANGE=re.compile(r"\([+-]?\d+(?:\.\d+)?[-–][+-]?\d+(?:\.\d+)?\)")
_NUMBER=re.compile(r"[+-]?(?:#|\d+(?:\.\d+)?)")


def template(line):
    line=re.sub(r"\[(?:[^\]|]+\|)?([^\]]+)\]",r"\1",line)
    return " ".join(_NUMBER.sub("#",_RANGE.sub("#",line)).casefold().split())


def parse_mods(files):
    """Only quoted stat strings. No Lua evaluation, imports or remote patterns."""
    index={}
    for filename in MOD_FILES:
        text=files[filename].decode("utf8")
        if "return {" not in text:raise ValueError("Неизвестный формат "+filename)
        found=set()
        for line in text.splitlines():
            if filename=="ModRunes.lua":
                match=re.fullmatch(r'\s*"([^"\\]{1,400})",\s*',line)
                phrases=[match[1]] if match else []
            else:
                prefix,sep,_=line.partition(", statOrder =")
                if not sep or 'affix = "' not in prefix:continue
                phrases=re.findall(r', "([^"\\]{1,400})"',prefix)
            for phrase in phrases:
                key=template(phrase)
                if any(c.isalpha() for c in key) and len(key)<=400:
                    found.add(key)
                    index.setdefault(key,filename[3:-4])
        if len(found)<5:raise ValueError("Нет свойств "+filename)
    if not 200<=len(index)<=30000:raise ValueError("Неполный справочник свойств")
    return encode(index)


def check_mods(raw):
    d=json.loads(raw)
    if not isinstance(d,dict) or not 200<=len(d)<=30000 or not all(
            0<len(k)<=400 and any(c.isalpha() for c in k) and isinstance(v,str) and "Mod"+v+".lua" in MOD_FILES for k,v in d.items()):
        raise ValueError("Неверный справочник свойств")
    return d


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):raise ValueError("Перенаправление источника отклонено")


def fetch(url,limit=MAX_FILE):
    req=Request(url,headers={"User-Agent":"PoE2Track-Catalog/0.10","Accept-Encoding":"identity"})
    with build_opener(NoRedirect()).open(req,timeout=12) as result:
        body=result.read(limit+1)
    if not body or len(body)>limit:raise ValueError("Неожиданный размер ответа")
    return body


def metadata(path):
    try:
        value=json.loads(read(path))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError,RecursionError):return {}


def active(kind,cache=CACHE):
    base=metadata(DATA/"catalog.json")[kind]
    validate=check_tree if kind=="tree" else check_mods
    for name in (kind+".json",kind+"-previous.json"):
        try:
            meta=metadata(cache/name)
            if not re.fullmatch("[0-9a-f]{40}",meta["commit"]):continue
            if not re.fullmatch("[0-9a-f]{64}",meta["digest"]):continue
            if not re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}[a-z]?",meta["version"]):continue
            data=read(cache/(meta["digest"]+".json"))
            if sha(data)==meta["digest"]:return meta,validate(data)
        except (OSError,KeyError,ValueError,TypeError,AttributeError,RecursionError):continue
    return base,validate(read(DATA/("tree.json" if kind=="tree" else "affixes.json")))


def update_one(kind,cache,download):
    if kind=="ru":
        from ru_catalog import update
        return update(cache,download)
    old,_=active(kind,cache)
    if kind=="tree":
        info=json.loads(download(API+GGG+"/commits?path=data.json&per_page=1",512000))[0]
        commit=info["sha"]
        match=re.match(r"^v?(\d{1,3}\.\d{1,3}\.\d{1,3}[a-z]?)\b",info["commit"]["message"])
        if not match:raise ValueError("Не указана версия дерева GGG")
        version=match[1]
        def revision(v):
            return (*map(int,re.findall(r"\d+",v)),v[-1] if v[-1].isalpha() else "")
        if revision(version)<revision(old["version"]):
            raise ValueError("Источник предлагает более старое дерево")
    else:
        commit=json.loads(download(API+POB+"/git/ref/heads/dev",512000))["object"]["sha"]
        version="0.0.0"
    if not re.fullmatch("[0-9a-f]{40}",commit):raise ValueError("Некорректная версия источника")
    if old["commit"]==commit:return False
    if kind=="tree":
        payload=download(f"{RAW}{GGG}/{commit}/data.json")
        check_tree(payload)
    else:
        payload=parse_mods({f:download(f"{RAW}{POB}/{commit}/src/Data/{f}",4*1024*1024) for f in MOD_FILES})
        check_mods(payload)
    digest=sha(payload)
    meta=dict(commit=commit,version=version,digest=digest,date=datetime.now().strftime("%d.%m.%Y %H:%M"))
    if kind=="tree":meta["preview"]="preview" in info["commit"]["message"].splitlines()[0].lower()
    atom(cache/(digest+".json"),payload)
    if kind=="tree":
        atom(cache/("series-"+series(version)+".json"),encode(meta))
    if digest!=old["digest"] and old["digest"]!=metadata(DATA/"catalog.json")[kind]["digest"]:
        atom(cache/(kind+"-previous.json"),encode(old))
    atom(cache/(kind+".json"),encode(meta))
    return digest!=old["digest"]


def check_updates(cache=CACHE,download=fetch,force=False):
    """Failures are independent. Switch to a complete snapshot on next startup."""
    stamp=cache/"last-check.json"
    previous=metadata(stamp)
    last=previous.get("time")
    if not force and isinstance(last,(int,float)) and 0<=time.time()-last<INTERVAL:return previous
    result=dict(time=time.time(),date=datetime.now().strftime("%d.%m.%Y %H:%M"))
    for kind in ("tree","mods","ru"):
        try:result[kind]="updated" if update_one(kind,cache,download) else "current"
        except Exception as exc:
            result[kind]="failed"
            result[kind+"_error"]=type(exc).__name__
    atom(stamp,encode(result))
    return result
