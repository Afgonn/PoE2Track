from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from tools import publish_release as release


class PackagingTest(unittest.TestCase):
    def test_rebuild_keeps_private_config_out_of_zip(self):
        with TemporaryDirectory() as tmp, patch.object(release,"ROOT",Path(tmp).resolve()), patch("builtins.print"):
            root=release.ROOT
            (root/"README.md").write_text("Notes")
            directory=root/"dist/0.4.0"
            app=directory/"PoE2Track"
            for revision in ("first","second"):
                for file in ("PoE2Track.exe","_internal/builds/flash.zip","_internal/builds/bleed.zip",
                             "_internal/data/crest.ico","_internal/demo.xml"):
                    target=root/"build/0.4.0/stage/PoE2Track"/file
                    target.parent.mkdir(exist_ok=True,parents=True)
                    target.write_text(revision)
                release.publish("0.4.0")
                archive=directory/release.ARCHIVE
                self.assertEqual((directory/"SHA256.txt").read_text().split()[0],sha256(archive.read_bytes()).hexdigest())
                with ZipFile(archive) as z:
                    self.assertNotIn("PoE2Track/local.json",z.namelist())
                    self.assertEqual(z.read("PoE2Track/PoE2Track.exe").decode(),revision)
                if revision=="first":
                    (app/"local.json").write_text("sample")
                self.assertEqual((app/"local.json").read_text(),"sample")
