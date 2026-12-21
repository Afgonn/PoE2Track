"""Create a signed GitHub Release from the verified MSI of the current commit."""
import hashlib
import subprocess
from pathlib import Path
from app_updates import REPO, VERSION, filename, numbers, payload, parse_release, Release
from tools.github_api import GitHub, REPO as API_PATH, HTTPError
from tools.signing import private_key, ROOT


def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()


def publish():
    if git("status","--porcelain"):raise RuntimeError("Commit or exclude pending changes first")
    commit=git("rev-parse","HEAD")
    if git("rev-parse","origin/main")!=commit:raise RuntimeError("Push main before publishing")
    package=ROOT/"dist"/VERSION/filename(VERSION)
    with package.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    if package.with_suffix(".msi.sha256").read_text().split()[0]!=digest:raise ValueError("Wrong installer checksum")
    size=package.stat().st_size
    sig=private_key().sign(payload(VERSION,size,digest)).hex()
    Release(VERSION,size,digest,sig).verify()
    notes=(ROOT/"RELEASE.md").read_text("utf8").strip()
    if not notes.startswith("# "+VERSION+"\n"):raise ValueError("Update RELEASE.md")
    body=(notes.split("\n",1)[1].strip()+f"\n\n**SHA-256** \n\n`{digest}`\n\n"
          +f"<!-- poe2track-v1 {digest} {sig} -->")
    client=GitHub()
    repo=client.repository()
    if repo["full_name"]!=REPO or client.call(API_PATH+"/commits/main")["sha"]!=commit:
        raise ValueError("Unexpected remote or commit")
    tag="v"+VERSION
    releases=client.call(API_PATH+"/releases?per_page=100")
    for previous in releases:
        if not previous["draft"] and not previous["prerelease"]:
            if numbers(previous["tag_name"].removeprefix("v"))>=numbers(VERSION):
                raise ValueError("A matching or newer version already exists")
    draft=next((x for x in releases if x["tag_name"]==tag),None)
    if draft is None:
        try:client.call(API_PATH+"/git/ref/tags/"+tag)
        except HTTPError as err:
            if err.code!=404:raise
        else:raise ValueError("Tag already exists")
        draft=client.call(API_PATH+"/releases","POST",dict(name="PoE2Track "+VERSION,tag_name=tag,
            target_commitish=commit,body=body,draft=True,prerelease=False))
    if not draft["draft"] or draft["target_commitish"]!=commit or draft["body"].replace("\r\n","\n")!=body:
        raise RuntimeError("Review existing draft before continuing")
    base=API_PATH+"/releases/"+str(draft["id"])
    if not draft["assets"]:
        with package.open("rb") as f:
            client.call(base+"/assets?name="+package.name,"POST",f.read(),asset=True)
    ready=client.call(base)
    if len(ready["assets"])!=1 or ready["assets"][0].get("digest")!="sha256:"+digest:
        raise ValueError("GitHub asset verification failed")
    # GitHub uses temporary download paths for some unpublished tags.
    asset=dict(ready["assets"][0],browser_download_url=Release(VERSION,size,digest,sig).url)
    parse_release(dict(ready,draft=False,assets=[asset]))
    result=client.call(base,"PATCH",dict(draft=False,make_latest="true"))
    print(result["html_url"])
    parse_release(result)


if __name__=="__main__":publish()
