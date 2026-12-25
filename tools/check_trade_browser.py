"""Optional offline check. Run with Playwright and a Chromium-compatible executable."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]


def check(executable):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, headless=True)
        page = browser.new_page(viewport={"width": 760, "height": 520}, offline=True)
        page.set_content("""<!doctype html><meta charset="utf-8">
            <style>body{background:#121417;color:white;font:18px system-ui}
            .row{display:flex;gap:12px;padding:12px;align-items:center}
            .item-popup,.itemBoxContent{background:#212226;text-align:center;padding:12px;width:460px}
            h3{margin:0;color:#ffdc91}</style>
            <main class="resultset"></main>
            <script>
            window.copies = [];
            // Only observe the selection in this test page. Leave the system clipboard untouched.
            document.addEventListener("copy", e => {
                e.preventDefault();
                copies.push(String(getSelection()).trim());
            });
            window.addRow = (type, body) => document.querySelector("main").insertAdjacentHTML(
                "beforeend", '<div class="row" data-id="fixture"><button>Filter</button><div class="' +
                type + '">' + body + '</div><button>Contact</button></div>');
            addRow('item-popup','<h3>SampleDeath Mail</h3><div>Body Armour</div><div>Armour: 320</div><div>+170 to maximum Life</div>');
            </script>""")
        page.add_style_tag(path=ROOT / "extension/select.css")
        page.add_script_tag(path=ROOT / "extension/copy.js")
        page.evaluate("""addRow('itemBoxContent','<h3>Braced Sabatons</h3><div>Boots</div><div>10% increased Movement Speed</div>')""")
        buttons = page.locator(".poe2track-copy")
        assert buttons.count() == 2
        buttons.first.evaluate("el => el.click()")
        page.get_by_text("Contact").first.click()
        assert page.evaluate("copies") == []
        buttons.first.click()
        assert buttons.first.get_attribute("data-ok") is not None
        assert page.evaluate("copies") == ["SampleDeath Mail\nBody Armour\nArmour: 320\n+170 to maximum Life"]
        (ROOT / "preview").mkdir(exist_ok=True)
        page.screenshot(path=ROOT / "preview/trade-browser.png")
        buttons.last.press("Enter")
        assert page.evaluate("copies[1]") == "Braced Sabatons\nBoots\n10% increased Movement Speed"
        page.evaluate("""document.querySelector('.item-popup').innerHTML =
            '<div class="itemBoxContent"><h3>Кольцо</h3><div>+30 к максимуму маны</div></div>'""")
        assert buttons.count() == 2
        buttons.first.click()
        assert page.evaluate("copies[2]") == "Кольцо\n+30 к максимуму маны"
        page.evaluate("document.execCommand = () => false")
        buttons.last.click()
        assert "Ctrl+C" in buttons.last.get_attribute("aria-label")
        assert page.evaluate("String(getSelection()).trim() === copies[1]")
        page.evaluate("""document.querySelector("main").innerHTML =
            '<div class="row"><div class="item-popup">Late</div></div>'""")
        assert buttons.count() == 0
        page.locator(".row").evaluate("row => row.dataset.id = 'late'")
        assert buttons.count() == 1
        print("Browser OK: initial, appended, replaced, keyboard, copy, fallback, untrusted clicks")
        browser.close()


if __name__ == "__main__":
    check(sys.argv[1])
