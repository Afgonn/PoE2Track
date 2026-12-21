"""Build offline tables from pinned public data. Run python -m tools.prepare_catalogs."""
import gzip
import json
from pathlib import Path
import math
from catalog_updates import DATA,MOD_FILES,POB,GGG,RAW,ROOT,read,sha,encode,fetch,check_tree,check_mods,parse_mods

TREE_COMMIT="73854d1d3484e99dac5a4f82f3b6e0ab9ee45c18"
POB_COMMIT="fe64d19f40608af7595d4a737441c7651aa33e2f"
ARCHIVE={
    "0_3":f"{POB}/{POB_COMMIT}/src/TreeData/0_3/tree.json",
    "0_4":f"{GGG}/0.4.0/data.json",
    "0_5":f"{GGG}/3817b72f523d9618e57aa47b29da86443210e95e/data.json",
}


def compact(raw,version):
    data=json.loads(raw)
    nodes=data["nodes"]
    result={}
    for key,v in nodes.items():
        if not key.isdecimal():continue
        n={k:v[k] for k in ("name","stats","icon","x","y","isMastery","isNotable","isKeystone","isAscendancyStart","classStartIndex") if k in v}
        if version=="0_3":
            g=data["groups"][v["group"]-1]
            assert int(key) in g["nodes"]
            c=data["constants"]
            angle=c["orbitAnglesByOrbit"][v["orbit"]][v["orbitIndex"]]
            r=c["orbitRadii"][v["orbit"]]
            n.update(x=round(g["x"]+r*math.sin(angle),2),y=round(g["y"]-r*math.cos(angle),2))
            n["icon"]=n["icon"].replace(".dds",".png")
            if v.get("classesStart"):n["classStartIndex"]=0
            edges=[str(x["id"]) for x in v["connections"]]
        else:
            edges=v["out"]
        n["out"]=[str(h) for h in edges if str(h) in nodes and str(h).isdecimal()]
        n["in"]=[]
        result[key]=n
    for key,n in result.items():
        for h in n["out"]:result[h]["in"].append(key)
    return gzip.compress(encode(result),mtime=0)


def generate(folder):
    folder.mkdir(exist_ok=True,parents=True)
    def get(file,ref):
        src=folder/file
        if not src.is_file():src.write_bytes(fetch(RAW+ref))
        return read(src)
    raw=get("1.0.0.json",f"{GGG}/{TREE_COMMIT}/data.json")
    check_tree(raw)
    assert sha(raw)==sha(read(DATA/"tree.json"))
    index=parse_mods({k:get(k,f"{POB}/{POB_COMMIT}/src/Data/{k}") for k in MOD_FILES})
    check_mods(index)
    (DATA/"affixes.json").write_bytes(index)
    meta=dict(tree=dict(commit=TREE_COMMIT,version="1.0.0",preview=True,digest=sha(raw)),
              mods=dict(commit=POB_COMMIT,version="0.0.0",digest=sha(index)),archives=ARCHIVE)
    for version,filename in zip(ARCHIVE,("0.3.0.json","0.4.0.json","0.5.5.json")):
        (DATA/(version+".json.gz")).write_bytes(compact(get(filename,ARCHIVE[version]),version))
    (DATA/"catalog.json").write_bytes(encode(meta))


if __name__=="__main__":
    generate(ROOT/"build/0.9.0/sources")
    from ru_catalog import manifest,unpack,PACK
    revision="15f7ad317582bcd90d2ef14149b1b09b646e8629"
    info=manifest(fetch(RAW+"pobredux/pob-redux/"+revision+"/locales/poe2.json",65536))
    payload=encode(unpack(fetch(PACK+info["hash"]+".json.zst",4*1024**2),info))
    info["digest"]=sha(payload)
    (DATA/"ru-pack.json").write_bytes(payload)
    (DATA/"ru-meta.json").write_bytes(encode(info))
