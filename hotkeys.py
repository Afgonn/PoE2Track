"""Global shortcut preferences and registration lifetimes. No Qt or Windows imports."""
from collections import Counter
from contextlib import contextmanager

DEFAULTS = {
    "compact":"Ctrl+Alt+F5", "section":"Ctrl+Alt+F6", "next":"Ctrl+Alt+F7",
    "overlay":"Ctrl+Alt+F8", "editor":"Ctrl+Alt+F10",
    "quick":"Ctrl+Alt+F9", "trade":"Ctrl+Alt+Shift+F9",
    "save":"Ctrl+Alt+F11", "undo":"Ctrl+Alt+Shift+F11",
}
HUD = {5:"compact", 6:"section", 7:"next", 8:"overlay", 10:"editor"}
MODIFIERS = ("Ctrl+Alt", "Ctrl+Shift", "Alt+Shift", "Ctrl+Alt+Shift", "Ctrl", "Alt", "Shift")
KEYS = {f"F{i}":0x6f+i for i in range(1,25) if i!=12}
KEYS.update({c:ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"})
BITS = {"Ctrl":2, "Alt":1, "Shift":4}


def hud_hints(keys,available):
    labels={5:"вид",6:"раздел",7:"далее",8:"скрыть",10:"отметки"}
    return [keys[name]+" "+labels[n] for n,name in HUD.items() if n in available]


def canonical(value):
    if not isinstance(value,str):return None
    *mods,key=(part.strip().upper() for part in value.split("+"))
    names=[name for name in BITS if name.upper() in mods]
    prefix="+".join(names)
    if len(names)!=len(mods) or prefix not in MODIFIERS or key not in KEYS:return None
    return prefix+"+"+key


def native_keys(value):
    *mods,key=value.split("+")
    return KEYS[key],sum(BITS[m] for m in mods)


def validate(keys):
    counts=Counter(keys.values())
    errors={}
    for action,value in keys.items():
        if not value:errors[action]="Недопустимое сочетание"
        elif counts[value]>1:errors[action]="Повтор назначения"
        elif value in {"Ctrl+F","Ctrl+Z","Ctrl+C","Ctrl+V","Ctrl+X","Ctrl+A","Alt+F4"}:
            errors[action]="Команда окна"
        elif value.startswith("Shift+") and len(value.split("+")[-1])==1:
            errors[action]="Помешает набору текста"
    return errors


def preferences(raw):
    """Repair only invalid entries, including collisions introduced by fallback."""
    if not isinstance(raw,dict):return DEFAULTS.copy()
    result={name:canonical(raw.get(name,default)) for name,default in DEFAULTS.items()}
    while errors:=validate(result):
        for name in errors:result[name]=DEFAULTS[name]
    return result


class Bindings:
    """One native registration per chord. Staged handles remain inert until persistence."""
    def __init__(self,register):
        self.register=register
        self.active={}
        self.failed={}

    @contextmanager
    def reserve(self,keys,names,*,activation=False):
        pool={handle.chord:handle for handle in self.active.values()}
        temporary=[]
        try:
            errors={}
            for name in names:
                if activation and name in ("save","undo") and "quick" in errors:continue
                chord=keys[name]
                if chord not in pool:
                    handle=self.register(chord)
                    temporary.append(handle)
                    if handle.bound:pool[chord]=handle
                    else:errors[name]=handle.error
            yield pool,errors
        finally:
            for handle in temporary:
                if handle not in self.active.values():handle.close()

    def probe(self,keys):
        errors=validate(keys)
        with self.reserve(keys,[name for name in keys if name not in errors]) as (_,busy):
            return {**errors,**busy}

    def sync(self,keys,callbacks,*,persist=None,required=()):
        """Validate all assignments on save. An existing conflict can be fixed independently."""
        errors=validate(keys)
        if errors:return errors
        with self.reserve(keys,keys if persist else callbacks,activation=persist is None) as (pool,busy):
            failed={name:busy[name] for name in required if name in busy}
            if failed:return failed
            selected={}
            for name in callbacks:
                if name in ("save","undo") and ("quick" not in callbacks or "quick" in busy):continue
                if name not in busy:selected[name]=pool[keys[name]]
            if persist:persist()
            for name,handle in self.active.items():
                if handle not in selected.values():handle.close()
            for name,handle in selected.items():
                handle.call=callbacks[name]
            self.active=selected
            self.failed={name:busy[name] for name in callbacks if name in busy}
            return {}

    def close(self):
        for handle in self.active.values():handle.close()
        self.active.clear()
        self.failed.clear()
