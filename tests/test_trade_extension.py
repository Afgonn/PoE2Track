import json
import unittest
from pathlib import Path


class TradeExtensionTest(unittest.TestCase):
    def test_trade_pages_and_no_privileged_permissions(self):
        root = Path(__file__).resolve().parents[1] / "extension"
        manifest = json.loads((root / "manifest.json").read_text("utf8"))
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(set(manifest), {"manifest_version", "name", "version", "description", "content_scripts"})
        style, = manifest["content_scripts"]
        self.assertEqual(set(style), {"css", "js", "matches"})
        self.assertEqual(style["js"], ["copy.js"])
        self.assertEqual(style["css"], ["select.css"])
        self.assertEqual(set(style["matches"]), {
            "https://" + route + suffix
            for route in ("pathofexile2.com/trade", "www.pathofexile2.com/trade",
                          "www.pathofexile.com/trade2", "ru.pathofexile.com/trade2")
            for suffix in ("", "/*")
        })
        css = (root / "select.css").read_text("utf8")
        self.assertIn("user-select: all", css)
        self.assertNotRegex(css.lower(), r"@import|url\s*\(")

    def test_copy_only_by_explicit_action(self):
        root = Path(__file__).resolve().parents[1]
        script = (root / "extension/copy.js").read_text("utf8")
        self.assertIn("!event.isTrusted", script)
        self.assertIn('document.execCommand("copy")', script)
        self.assertNotRegex(script, r"innerText|textContent|innerHTML|\.toString\(|navigator\.clipboard|"
                                    r"fetch\(|XMLHttpRequest|sendMessage|WebSocket|document\.cookie")
        package = (root / "package.ps1").read_text("utf8")
        for file in ("manifest.json", "select.css", "copy.js"):
            self.assertIn("extension\\" + file + ":extension", package)
