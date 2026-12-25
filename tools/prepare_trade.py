"""Build the bundled lookups from local public data files, without running Lua.

python tools/prepare_trade.py PATH_TO_filters.json PATH_TO_PoB2_src_Data_Bases POB_COMMIT
The source for filters is slickdomi/poe2-better-trade-filter, packages/web/src/data.
The source for uniques matches prepare_art.py. Keep source notices with the build.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TABLES = ("sword","boots","body","helmet","ring","gloves","shield","focus","quiver",
          "amulet","belt","flask","axe","mace","spear","staff","bow","crossbow",
          "dagger","wand","sceptre","talisman","claw")
GENERAL = {"weapon.onemelee","weapon.twomelee","weapon.ranged","weapon.caster"}


def extract_bases(folder, items):
    bases = {}
    for table in TABLES:
        text = (folder/(table+".lua")).read_text("utf8")
        for block in text.split("\nitemBases[")[1:]:
            name = re.search(r'\n\s*name = "([^"]+)"',block)
            if not name or name[1] not in items:
                continue
            fields = {}
            for line in re.findall(r"(?:weapon|armour|req|flask|charm) = \{ [^{}]*",block):
                for key,value in re.findall(r"(\w+) = ([\d.]+)",line):
                    if key!="MovementPenalty":
                        n=float(value)
                        fields[key]=int(n) if n.is_integer() else n
            implicit=re.search(r'\n\s*implicit = "([^"]*)"',block)
            if implicit:
                fields["implicit"]=implicit[1].replace("\\n","\n")
            if fields:
                bases[name[1]]=fields
    return bases


def prepare(source, folder, revision):
    raw=source.read_bytes()
    snapshot=json.loads(raw)
    cats=[x["id"] for x in snapshot["categories"] if x["id"] not in GENERAL
          and x["id"].startswith(("weapon.","armour.","accessory.","flask."))]
    items, stats = {}, {}
    for cat in cats:
        for name in snapshot["itemNamesByCategory"][cat]:
            items.setdefault(name,[]).append(cat)
    for stat in snapshot["stats"]:
        if stat["type"]!="explicit" or "#" not in stat["text"] or not re.fullmatch(r"explicit\.stat_\d+",stat["id"]):
            continue
        allowed=[cat for cat in cats if stat["id"] in snapshot["eligibility"][cat]]
        if allowed:
            stats[stat["id"]]=[stat["text"],allowed]
    art=json.loads((ROOT/".artwork/item-icons.json").read_text("utf8"))
    digest=hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()
    data=dict(generatedAt=snapshot["generatedAt"],
              filters="slickdomi/poe2-better-trade-filter@blob:"+digest, basesRevision=revision,
              leagues=[x["id"] for x in snapshot["leagues"]], stats=stats, items=items,
              bases=extract_bases(folder, items), uniques=sorted({x["name"] for x in art["uniques"]}))
    if not data["leagues"] or len(stats)<300 or len(data["bases"])<1000:
        raise ValueError("Check upstream catalogue formats before replacing the bundled data")
    payload=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
    (ROOT/"data/trade.json.gz").write_bytes(gzip.compress(payload,mtime=0))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("filters",type=Path)
    parser.add_argument("folder",type=Path)
    parser.add_argument("revision")
    args=parser.parse_args()
    prepare(args.filters,args.folder,args.revision)
