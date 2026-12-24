"""Stable Windows releases only. All signed metadata is treated as untrusted until verified."""
import hashlib
import json
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from catalog_updates import APP_DIR, BIN_DIR, atom, encode, fetch, metadata
from release_key import PUBLIC_KEY

VERSION="0.15.0"
REPO="Afgonn/PoE2Track"
SITE="https://github.com/"+REPO+"/releases"
LATEST="https://api.github.com/repos/"+REPO+"/releases/latest"
FOLDER=APP_DIR/"updates"
MAX_SIZE=300*1024**2
DAY=24*3600


def numbers(version):
    if not isinstance(version,str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}",version):
        raise ValueError("version")
    parts=tuple(map(int,version.split(".")))
    if any(n>m for n,m in zip(parts,(255,255,65535))):raise ValueError("MSI version")
    return parts


def filename(version):
    numbers(version)
    return f"PoE2Track-Setup-{version}-x64.msi"


def payload(version,size,digest):
    return f"{REPO}\nv{version}\n{filename(version)}\n{size}\n{digest}\n".encode("ascii")


@dataclass(frozen=True)
class Release:
    version:str
    size:int
    digest:str
    signature:str

    @property
    def url(self):
        return f"{SITE}/download/v{self.version}/{filename(self.version)}"

    def verify(self,key=PUBLIC_KEY):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature
        if type(self.size)!=int or not 0<self.size<=MAX_SIZE or not re.fullmatch("[a-f0-9]{64}",self.digest):
            raise ValueError("metadata")
        try:
            Ed25519PublicKey.from_public_bytes(key).verify(bytes.fromhex(self.signature),
                    payload(self.version,self.size,self.digest))
        except InvalidSignature as exc:raise ValueError("signature") from exc
        return self


def parse_release(data,key=PUBLIC_KEY):
    if data["draft"] is not False or data["prerelease"] is not False:raise ValueError("unstable")
    tag=data["tag_name"]
    if not tag.startswith("v"):raise ValueError("tag")
    version=tag[1:]
    name=filename(version)
    [asset]=[a for a in data["assets"] if a["name"]==name and a["state"]=="uploaded"]
    [(digest,signature)]=re.findall(r"<!-- poe2track-v1 ([a-f0-9]{64}) ([a-f0-9]{128}) -->",data["body"])
    release=Release(version,asset["size"],digest,signature).verify(key)
    if release.url!=asset["browser_download_url"]:raise ValueError("URL")
    if asset.get("digest") and asset["digest"]!="sha256:"+digest:raise ValueError("digest")
    return release


def latest():
    return parse_release(json.loads(fetch(LATEST,1024*1024)))


def cached(folder=FOLDER):
    data=metadata(folder/"release.json")
    try:
        last=float(data["checked"])
        if not 0<=time.time()-last<DAY:last=0
        release=Release(**data["release"]).verify()
        return last,release
    except (ValueError,TypeError,KeyError,OverflowError):return 0,None


def remember(release,folder=FOLDER):
    atom(folder/"release.json",encode({"checked":time.time(),"release":vars(release.verify())}))


class AssetsOnly(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        dest=urlsplit(newurl)
        if dest.scheme!="https" or dest.netloc not in ("release-assets.githubusercontent.com","objects.githubusercontent.com"):
            raise ValueError("redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def asset_stream(url):
    return build_opener(AssetsOnly()).open(Request(url,headers={"User-Agent":"PoE2Track/"+VERSION}),timeout=30)


def verify_file(release,path,key=PUBLIC_KEY):
    release.verify(key)
    if path.name!=filename(release.version) or path.stat().st_size!=release.size:raise ValueError("file size")
    with path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=release.digest:raise ValueError("file digest")


def download(release,progress,folder=FOLDER,stream=asset_stream,key=PUBLIC_KEY):
    release.verify(key)
    if numbers(release.version)<=numbers(VERSION):raise ValueError("not a newer version")
    folder.mkdir(exist_ok=True,parents=True)
    target=folder/filename(release.version)
    digest=hashlib.sha256()
    total=0
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        path=Path(temp)/target.name
        with stream(release.url) as reply,path.open("xb") as f:
            while chunk:=reply.read(256*1024):
                total+=len(chunk)
                if total>release.size:raise ValueError("too large")
                digest.update(chunk)
                f.write(chunk)
                progress(total*100//release.size)
        if total!=release.size or digest.hexdigest()!=release.digest:raise ValueError("corrupt file")
        if os.name=="nt":
            with open(str(path)+":Zone.Identifier","w",encoding="ascii") as zone:
                zone.write("[ZoneTransfer]\nZoneId=3\nHostUrl="+release.url+"\n")
        path.replace(target)
    return target


def install(release,path):
    if numbers(release.version)<=numbers(VERSION) or path!=FOLDER/filename(release.version):raise ValueError("installer")
    verify_file(release,path)
    os.startfile(str(path.resolve()),"open")
