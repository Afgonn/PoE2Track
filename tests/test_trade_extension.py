import json
import unittest
from pathlib import Path


class TradeExtensionTest(unittest.TestCase):
    def test_scoped_styles_only(self):
        root = Path(__file__).resolve().parents[1] / "extension"
        manifest = json.loads((root / "manifest.json").read_text("utf8"))
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(set(manifest), {"manifest_version", "name", "version", "description", "content_scripts"})
        style, = manifest["content_scripts"]
        self.assertEqual(set(style), {"css", "matches"})
        self.assertEqual(style["css"], ["select.css"])
        self.assertEqual(set(style["matches"]), {
            "https://pathofexile2.com/trade/search/poe2/*",
            "https://www.pathofexile2.com/trade/search/poe2/*",
            "https://www.pathofexile.com/trade2/search/poe2/*",
            "https://ru.pathofexile.com/trade2/search/poe2/*",
        })
        css = (root / "select.css").read_text("utf8")
        self.assertIn("user-select: all", css)
        self.assertNotRegex(css.lower(), r"@import|url\s*\(")
