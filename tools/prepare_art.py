"""Build the local lookup index without changing any source pixels."""
import json, struct
from pathlib import Path

root=Path(__file__).resolve().parents[1]
src=root/".artwork"
dst=root/"data/art"
dst.mkdir(exist_ok=True)
index={"items":{}, "gems":{}, "names":{}}
with (dst/"items.bin").open("wb") as stream:
    for source in ("item-icons","old"):
        contents=json.loads((src/(source+".json")).read_text("utf8"))
        pack=(src/(source+".pack")).read_bytes()
        assert pack[:4]==b"FFIP" and int(contents['build_id'],16)==struct.unpack_from("<Q",pack,8)[0]
        used={}
        for obj in contents["bases"]+contents.get("uniques",[]):
            name=obj["name"]
            key=obj.get("id","").split("/")[-1]
            is_gem="/Gem" in obj.get("id","")
            if source=="old" and name not in ("Iron Greatsword","Keen Greatsword","Obsidian Greatsword","Stone Greatsword","Rippled Greatsword"):
                continue
            num=obj.get("icon")
            if num is None:
                continue
            if num not in used:
                offset,length=struct.unpack_from("<II",pack,24+num*12)
                data=pack[offset:offset+length]
                assert data[:4]==b"RIFF"
                used[num]=(stream.tell(),length)
                stream.write(data)
            if is_gem:
                index["gems"][key]=used[num]
                index["names"][key]=name
            else:
                index["items"][name.casefold()]=used[num]
(dst/"index.json").write_text(json.dumps(index,ensure_ascii=False),"utf8")
print(len(index["items"]),len(index["gems"]))
