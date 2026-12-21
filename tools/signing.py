"""Local publisher key, protected by Windows DPAPI for the current Windows user."""
import ctypes as c
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT=Path(__file__).resolve().parents[1]
SECRET=ROOT/".private"/"release.dpapi"


class Blob(c.Structure):
    _fields_=[("length",c.c_uint32),("data",c.c_void_p)]


def protect(data,encrypt):
    buf=c.create_string_buffer(data)
    source=Blob(len(data),c.cast(buf,c.c_void_p))
    dest=Blob()
    fn=c.windll.crypt32.CryptProtectData if encrypt else c.windll.crypt32.CryptUnprotectData
    if not fn(c.byref(source),None,None,None,None,1,c.byref(dest)):raise c.WinError()
    try:return c.string_at(dest.data,dest.length)
    finally:c.windll.kernel32.LocalFree(c.c_void_p(dest.data))


def private_key():
    return Ed25519PrivateKey.from_private_bytes(protect(SECRET.read_bytes(),False))


if __name__=="__main__":
    public=ROOT/"release_key.py"
    if public.exists() or SECRET.exists():raise SystemExit("Key already exists. Refusing to replace it.")
    SECRET.parent.mkdir(exist_ok=True)
    key=Ed25519PrivateKey.generate()
    with SECRET.open("xb") as f:f.write(protect(key.private_bytes_raw(),True))
    assert private_key().public_key().public_bytes_raw()==key.public_key().public_bytes_raw()
    with public.open("x",encoding="ascii") as f:
        f.write('PUBLIC_KEY=bytes.fromhex("'+key.public_key().public_bytes_raw().hex()+'")\n')
    print("Release verification key created")
