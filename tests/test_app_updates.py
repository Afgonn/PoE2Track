import hashlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import app_updates as updates
from session import Session


class Releases(unittest.TestCase):
    def setUp(self):
        self.private=Ed25519PrivateKey.generate()
        self.key=self.private.public_key().public_bytes_raw()
        self.data=b"test installer payload"
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder=Path(folder.name)
        digest=hashlib.sha256(self.data).hexdigest()
        version="1.10.0"
        size=len(self.data)
        sig=self.private.sign(updates.payload(version,size,digest)).hex()
        self.release=updates.Release(version,size,digest,sig)
        self.response=dict(draft=False,prerelease=False,tag_name="v"+version,
            body=f"Notes\n<!-- poe2track-v1 {digest} {sig} -->",assets=[dict(size=size,
            digest="sha256:"+digest,name=updates.filename(version),state="uploaded",browser_download_url=self.release.url)])

    def test_numeric_version(self):
        self.assertGreater(updates.numbers("1.10.0"),updates.numbers("1.9.9"))
        for bad in ("1.0.0-beta","01.0.0","1.1","1.2.3/../abc","256.0.0"):
            self.assertRaises(ValueError,updates.numbers,bad)

    def test_verify_release(self):
        self.assertEqual(updates.parse_release(self.response,self.key),self.release)
        for change in (dict(prerelease=True),dict(draft=True),dict(tag_name="v2.0.0"),dict(body="No signature")):
            self.assertRaises(ValueError,updates.parse_release,{**self.response,**change},self.key)
        for change in (dict(size=1),dict(digest="sha256:"+"a"*64),dict(browser_download_url="https://example.com/a.msi")):
            asset={**self.response["assets"][0],**change}
            self.assertRaises(ValueError,updates.parse_release,dict(self.response,assets=[asset]),self.key)
        self.assertRaises(ValueError,updates.parse_release,self.response)

    def test_checked_download_and_mutation(self):
        increments=[]
        path=updates.download(self.release,increments.append,self.folder,lambda _:io.BytesIO(self.data),self.key)
        self.assertEqual(increments[-1],100)
        updates.verify_file(self.release,path,self.key)
        path.write_bytes(b"x"*len(self.data))
        self.assertRaises(ValueError,updates.verify_file,self.release,path,self.key)

    def test_fail_closed(self):
        for raw in (self.data+b"!",self.data[:-1],b"!"*len(self.data)):
            with self.assertRaises(ValueError):
                updates.download(self.release,lambda _:None,self.folder,lambda _:io.BytesIO(raw),self.key)
            self.assertFalse(list(self.folder.iterdir()))
        with patch.object(updates,"VERSION","1.10.0"):
            with self.assertRaises(ValueError):
                updates.download(self.release,None,self.folder,lambda _:self.fail("unwanted download"),self.key)

    def test_auto_setting(self):
        cfg=self.folder/"local.json"
        s=Session(cfg)
        self.assertTrue(s.release_auto)
        s.release_auto=False
        s.save()
        self.assertFalse(Session(cfg).release_auto)
        self.assertFalse(Session(cfg).catalog_auto)

    def test_bad_cache(self):
        (self.folder/"release.json").write_text('{"checked": 99,"release":{}}')
        self.assertEqual(updates.cached(self.folder),(0,None))
