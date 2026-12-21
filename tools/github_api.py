"""Publisher only. Use Git's configured credential helper, never the application."""
import json
import os
import subprocess
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler, Request

OWNER="Afgonn"
NAME="PoE2Track"
REPO=f"/repos/{OWNER}/{NAME}"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        raise RuntimeError("Unexpected redirect on authenticated request")


class GitHub:
    def __init__(self):
        # Do not log helper output, include credentials in a URL or pass them on a command line.
        result=subprocess.run(["git","credential","fill"],
            input=f"protocol=https\nhost=github.com\nusername={OWNER}\n\n",
            text=True,capture_output=True,env={**os.environ,"GIT_TERMINAL_PROMPT":"0","GCM_INTERACTIVE":"never"})
        token=dict(line.split("=",1) for line in result.stdout.splitlines() if "=" in line).get("password")
        if result.returncode or not token:raise RuntimeError("Sign in to GitHub using Git Credential Manager")
        self.headers={"User-Agent":"PoE2Track-Publisher","Authorization":"Bearer "+token,
                      "Accept":"application/vnd.github+json"}
        if self.call("/user")["login"]!=OWNER:raise RuntimeError("Unexpected GitHub account")

    def call(self,path,method="GET",data=None,*,asset=False):
        if not path.startswith("/"):raise ValueError("Invalid path")
        host="https://uploads.github.com" if asset else "https://api.github.com"
        if data is not None and not asset:data=json.dumps(data).encode()
        headers={**self.headers,"Content-Type":"application/octet-stream" if asset else "application/json"}
        request=Request(host+path,data=data,method=method,headers=headers)
        with build_opener(NoRedirect()).open(request,timeout=180) as response:
            return json.load(response)

    def repository(self,create=False):
        try:repo=self.call(REPO)
        except HTTPError as exc:
            if not (create and exc.code==404):raise
            repo=self.call("/user/repos","POST",dict(name=NAME,private=False,auto_init=False,
                description="Локальный трекер билдов Path of Exile 2 для Windows · RU / EN"))
        if repo["private"] or repo["full_name"]!=OWNER+"/"+NAME or not repo["permissions"]["push"]:
            raise RuntimeError("Expected public repository with push access")
        return repo


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--create",action="store_true")
    args=parser.parse_args()
    client=GitHub()
    print("Authenticated account:",OWNER,flush=True)
    repo=client.repository(args.create)
    print(repo["html_url"],repo["default_branch"],repo["size"])
