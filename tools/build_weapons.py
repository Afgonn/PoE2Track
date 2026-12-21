"""Rebuild the weapon index from the local artwork catalogue. No network access."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLASSES = (5, 6, 10, *range(47, 67))


def build():
    catalog = json.loads((ROOT / ".artwork/item-icons.json").read_text("utf8"))
    types = {}
    for base in catalog["bases"]:
        cls = base.get("class")
        name = base.get("name", "").strip().casefold()
        if cls in CLASSES and name and "[dnt]" not in name:
            types.setdefault(name, set()).add(cls)
    return {name: next(iter(ids)) for name, ids in types.items() if len(ids) == 1}


if __name__ == "__main__":
    data = json.dumps(build(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    (ROOT / "data/weapon_types.json").write_bytes(data.encode("utf8") + b"\n")
