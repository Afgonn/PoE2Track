"""Passive local sources, with explicit import boundaries. No game or web API calls."""
import base64
from datetime import datetime
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib

from catalog import POB_SLOT, gem_id, tree_for, tree_key, CURRENT, HASH
from build_profile import target_stat, TERMS, effect_kind
from model import Entry, Snapshot, Source, GEAR, TREE, SKILL

LIMIT = 12 * 1024 * 1024
MOB = re.compile(r"https://mobalytics\.gg/poe-2/builds/[\w-]+/?(?:\?[\w=&%.-]+)?(?:#[\w-]+)?", re.ASCII)


def link_key(s):
    if not MOB.fullmatch(s):
        raise ValueError("Ожидается публичная ссылка https://mobalytics.gg/poe-2/builds/…")
    return re.split("[?#]", s)[0].rstrip("/")


def stamp(t):
    return datetime.fromtimestamp(t).strftime("%d.%m.%Y %H:%M:%S")


def interval(x, parent=(0,100)):
    raw = x.get("level_interval", [0,100])
    if isinstance(raw,int):
        raw = [raw,100]
    return max(parent[0],raw[0]),min(parent[1],raw[-1])


def obj(x):
    return {"id":x} if isinstance(x,str) else x


def gear(x):
    text = re.sub(r"<[^>]*>|[{}]", "", x.get("additional_text",""))
    parts = [l.strip() for l in text.splitlines() if l.strip()]
    # Free prose is a hint. Only accept entire known lines or numbered numeric goals.
    mods = tuple(re.sub(r"^\d+(?:\.(?!\d)|\))\s*", "", s) for s in parts
                 if re.match(r"^\d+(?:\.(?!\d)|\))\s*.*\d",s) or target_stat(s)[0] in TERMS or effect_kind(s))
    slot = x["inventory_id"]
    if slot in ("Flask1","Charm1"):
        slot = slot[:-1] + str(1+x.get("slot_x",0))
    elif x.get("slot_x") or x.get("slot_y"):
        slot += f" [{x.get('slot_x',0)},{x.get('slot_y',0)}]"
    item = parts[0] if mods and parts[0] not in mods and not re.match(r"^\d+[.)]",parts[0]) and "Stat Priority" not in text else ""
    lo,hi = interval(x)
    return Entry(GEAR,slot,start=lo,end=hi,item=item,unique=x.get("unique_name",""),mods=mods,note=text)


def planner(raw, origin):
    data = json.loads(raw)
    if not isinstance(data.get("name"),str):
        raise ValueError("У файла .build нет имени")
    out = Snapshot(data["name"], origin, link=data.get("link") or "",
                   planner_bytes=raw.encode("utf8") if isinstance(raw,str) else raw)
    for raw in data.get("skills") or []:
        x = obj(raw)
        lo,hi = interval(x)
        key = gem_id(x["id"])
        out.add(Entry(SKILL,key,start=lo,end=hi,note=x.get("additional_text","")))
        for raw_s in x.get("support_skills") or []:
            s = obj(raw_s)
            a,b = interval(s,(lo,hi))
            if a <= b:
                out.add(Entry(SKILL,gem_id(s["id"]),key,start=a,end=b,note=s.get("additional_text","")))
    for x in data.get("inventory_slots") or []:
        out.add(gear(x))
    for raw in data.get("passives") or []:
        x = obj(raw)
        lo,hi = interval(x)
        out.add(Entry(TREE,x["id"],weapon=x.get("weapon_set") or 0,start=lo,end=hi,note=x.get("additional_text","")))
    missing=sum(e.kind==TREE and e.key not in HASH for e in out.entries)
    if missing:out.warnings.append(f"Неизвестных узлов в .build — {missing}. Проверьте версию дерева.")
    return out


def clipboard_item_text(raw):
    """Normalize clipboard headers only. Keep item names and numeric rolls."""
    lines=[]
    headers=0
    for line in raw.splitlines():
        line=line.strip().lstrip("\ufeff").strip()
        match=re.match(r"^(rarity|редкость|item class|класс предмета|класс предметов)\s*[:：]\s*(.*)$",line,re.I)
        if match:
            name,value=match.groups()
            name=name.casefold()
            if name in ("rarity","редкость"):
                headers+=1
                if headers>1:
                    raise ValueError("В буфере несколько предметов. Скопируйте одну вещь через Ctrl+C.")
            line=name+": "+value
        if line:lines.append(line)
    return "\n".join(lines)


def pob_item(slot, text):
    # Advanced item text has a separate {prefix/suffix, tier, tags} line.
    # Keep roll intervals in the original text for tooltips. stat() removes
    # intervals for numeric comparison, without mutating these lines.
    lines = [clean for line in text.splitlines()
             if (clean:=re.sub(r"\{[^}]*\}", "",line).lstrip("\ufeff").strip())]
    if not lines:
        raise ValueError("Пустой предмет")
    i = next((i for i,s in enumerate(lines) if s.casefold().startswith(("rarity:","редкость:"))),-1)
    rarity = lines[i].split(":",1)[1].strip().casefold() if i>=0 else ""
    special = rarity in ("unique","relic","уникальный","реликвия")
    named = special or rarity in ("rare","редкий")
    # Some exported magic items supply a display name and a separate base.
    # Require the following metadata marker so a normal modifier isn't consumed.
    if (rarity=="magic" and not any(l.startswith("--------") for l in lines)
            and len(lines)>i+3 and re.match(r"^(?:quality|item level|implicits|sockets):",lines[i+3],re.I)
            and not re.search(r"[:\d]",lines[i+2])):
        named=True
    base = i+1+int(named)
    if base>=len(lines) or lines[base].startswith("--------"):
        raise ValueError("Нет названия предмета")
    display_name = lines[i+1] if named else ""
    cls=next((x.split(":",1)[1].strip().casefold() for x in lines[:max(0,i)]
              if x.casefold().startswith(("item class:","класс предмета:","класс предметов:"))),"")
    metadata=("item level:","quality:","sockets:","levelreq:","implicits:","unique id:",
              "rune:","variant:","crafted:","selected variant:","prefix:","suffix:")
    mods=tuple(s for s in lines[base+1:]
               if not s.startswith("--------") and (cls or not s.casefold().startswith(metadata)))
    return Entry(GEAR,slot,item=lines[base],unique=display_name if special else "",
                 mods=mods,item_class=cls,rarity=rarity,display_name=display_name)


def decode(raw):
    raw = raw.strip().removeprefix(b"\xef\xbb\xbf")
    if not raw.startswith(b"<"):
        data = base64.urlsafe_b64decode(b"".join(raw.split())+b"===")
        dec = zlib.decompressobj()
        raw = dec.decompress(data,LIMIT)
        if not dec.eof:
            raise ValueError("Превышен размер или код PoB2 обрезан")
    if len(raw)>LIMIT or b"\0" in raw or b"<!DOCTYPE" in raw.upper():
        raise ValueError("Неподдерживаемый XML")
    return ET.fromstring(raw)


def active(parent, tag):
    sets = parent.findall(tag)
    if not sets:
        return parent
    selected = parent.get("active"+tag)
    return next((s for s in sets if s.get("id")==selected),sets[0])


def pob(raw, origin, name):
    root = decode(raw)
    info = root.find("Build")
    if root.tag not in ("PathOfBuilding","PathOfBuilding2") or info is None:
        raise ValueError("Ожидался экспорт PoB2")
    out = Snapshot(name, origin, int(info.get("level")) if info.get("level") else None)
    skills = root.find("Skills")
    if skills is not None:
        out.known.add(SKILL)
        selected = active(skills,"SkillSet")
        for index,group in enumerate(selected.findall("Skill"),1):
            if group.get("enabled")=="false":
                continue
            parent = ""
            for g in group.findall("Gem"):
                if g.get("enabled")=="false":
                    continue
                key = gem_id(g.get("gemId"),g.get("nameSpec",""))
                if not key:
                    continue
                out.add(Entry(SKILL,key,parent,note=g.get("nameSpec","")))
                if not parent and str(index)==info.get("mainSocketGroup"):
                    out.main_skill=key
                parent = parent or key
    items = root.find("Items")
    if items is not None:
        out.known.add(GEAR)
        index = {x.get("id"):x.text for x in items.findall("Item")}
        for slot in active(items,"ItemSet").findall("Slot"):
            k = POB_SLOT.get(slot.get("name"))
            item = index.get(slot.get("itemId"))
            if k and item:
                out.add(pob_item(k,item))
    tree = root.find("Tree")
    if tree is not None and tree.findall("Spec"):
        spec = tree.findall("Spec")[int(tree.get("activeSpec","1"))-1]
        raw_version=spec.get("treeVersion") or CURRENT
        tag=re.fullmatch(r"(\d{1,3})[._](\d{1,3})(?:[._]\d{1,3})?",raw_version)
        out.tree_version="_".join(tag.groups()) if tag else "unknown"
        nodes=tree_for(out.tree_version)
        if "nodes" in spec.attrib:
            out.known.add(TREE)
            sets = {}
            for child in spec:
                if re.fullmatch(r"WeaponSet\d+",child.tag):
                    for h in re.findall(r"\d+",child.get("nodes","")):
                        sets[h] = int(child.tag[9:])
            for h in dict.fromkeys(re.findall(r"\d+",spec.get("nodes",""))+list(sets)):
                node=nodes.get(tree_key(out.tree_version,h),{})
                if node.get("isAscendancyStart") or node.get("classStartIndex") is not None:
                    continue
                out.add(Entry(TREE,node.get("id") or h,weapon=sets.get(h,0)))
        else:
            out.warnings.append("Дерево без nodes не поддерживается")
    missing=sum(e.kind==TREE and e.key not in HASH for e in out.entries)
    if missing:out.warnings.append(f"Дерево {out.tree_version} · неизвестных узлов — {missing}")
    return out


def load(path, *, character=False, demo=False):
    path = Path(path)
    st = path.stat()
    if st.st_size>LIMIT:
        raise ValueError("Файл больше 12 МБ")
    raw = path.read_bytes()
    time = stamp(st.st_mtime)
    ext = path.suffix.lower()
    if ext in (".build",".zip") and character:
        raise ValueError("План билда нельзя использовать как персонажа")
    if ext == ".zip":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = [f for f in z.infolist() if f.filename.lower().endswith(".build")]
            if not files or len(files)>80 or sum(f.file_size for f in files)>LIMIT:
                raise ValueError("Нужен ZIP с файлами .build до 12 МБ")
            return [planner(z.read(f),Source(f"{path.name} / .build {i+1}",time)) for i,f in enumerate(files)]
    if ext == ".build":
        return [planner(raw,Source(path.name,time))]
    return [pob(raw,Source(("ТЕСТ · " if demo else "")+"PoB2 · "+path.name,time),path.stem)]


class Watch:
    """Only acknowledge a completed read. A partial write will be retried."""
    def __init__(self,path,**options):
        self.path = Path(path)
        self.options = options
        self.signature = None
        self.data = None
        self.poll()

    def poll(self):
        st = self.path.stat()
        key = st.st_mtime_ns, st.st_size, st.st_ino
        if key == self.signature:
            return False
        data = load(self.path,**self.options)
        self.data, self.signature = data,key
        return True


LEVEL = re.compile(r"^\] : ([^\s@:#$%&]+) \([^)]+\) (?:достигает (\d+) уровня|is now level (\d+))[.!]?$")
SCENE = re.compile(r"^\] \[SCENE\] Set Source \[([^\]]+)\]$")
AREA = re.compile(r'^\] Generating level (\d+) area "([^"]+)" with seed \d+')
REWARD = re.compile(r"^\] : (Вы получили (?:очков пассивных умений: \d+|\d+ очка пассивных умений для набора оружия)\.)$")


class Log:
    """Local only. Match system records, discard chat. Keep only the selected level and global scene."""
    def __init__(self,path,name):
        self.path, self.name = Path(path),name.strip().casefold()
        self.pos = self.inode = 0
        self.level = self.scene = self.area = self.reward = None
        self.poll()

    def poll(self):
        st = self.path.stat()
        reset = st.st_ino != self.inode or st.st_size < self.pos
        if not reset and st.st_size == self.pos:
            return False
        if reset:
            self.pos = max(0,st.st_size-8*1024*1024)
            self.inode = st.st_ino
            self.level = self.scene = self.area = self.reward = None
        before = self.level,self.scene,self.area,self.reward
        with self.path.open("rb") as f:
            f.seek(self.pos)
            for raw in f:
                if not raw.endswith(b"\n"):
                    break
                self.pos += len(raw)
                if b"[INFO Client " not in raw and not (b"[DEBUG Client " in raw and b"Generating level " in raw):
                    continue
                line = raw.decode("utf8","ignore").rstrip()
                body = line[line.find("]"):]
                m = LEVEL.fullmatch(body)
                scene = SCENE.fullmatch(body)
                area = AREA.match(body)
                reward = REWARD.fullmatch(body)
                if not (scene or area or reward or (m and m[1].casefold()==self.name)):
                    continue
                try:
                    time = datetime.strptime(line[:19],"%Y/%m/%d %H:%M:%S")
                except ValueError:
                    continue
                origin = Source("Client.txt",time.strftime("%d.%m.%Y %H:%M:%S"))
                if area:
                    self.area = f"{area[2]} · ур. области {area[1]}",origin
                elif reward:
                    self.reward = reward[1],origin
                elif scene:
                    if not scene[1].startswith("("):
                        self.scene = scene[1],origin
                elif 1 <= int(m[2] or m[3]) <= 100:
                    self.level = int(m[2] or m[3]),origin
        return reset or before != (self.level,self.scene,self.area,self.reward)
