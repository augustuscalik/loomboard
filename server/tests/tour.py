"""English UI check and README screenshots: opens with the sample data (examples/w124.json), walks the screens.
Fails if a Turkish letter is left on screen (untranslated text). To run: tools/tour.sh DIR [lang]"""
import re
import sys

from playwright.sync_api import expect, sync_playwright

URL, OUT, A = "https://pano.test", "/out", sys.argv[1]
LANG = sys.argv[2] if len(sys.argv) > 2 else "en"
bad = []


def check(p, where):
    """Outside the language picker, visible text must contain no Turkish-specific letter (the sample data is English)."""
    text = p.evaluate("""() => { const c = document.body.cloneNode(true); c.querySelectorAll('.dilsec, script').forEach(e => e.remove());
      const a = [...document.querySelectorAll('[title],[placeholder],[aria-label]')].filter(e => !e.closest('.dilsec')).map(e => [e.title, e.placeholder, e.getAttribute('aria-label')].join(' '));
      return document.body.innerText.replace(/Türkçe/g, '') + ' ' + a.join(' '); }""")
    found = sorted(set(re.findall(r"\S*[ğşıİĞŞ]\S*", text)))
    if LANG == "en" and found:
        bad.append((where, found[:12]))


with sync_playwright() as pw:
    br = pw.chromium.launch(args=["--no-sandbox", "--ignore-certificate-errors"])
    errors = []

    def page(**kw):
        cx = br.new_context(ignore_https_errors=True, locale={"en": "en-GB"}.get(LANG, LANG), **kw)
        cx.add_cookies([{"name": "__Host-oturum", "value": A, "url": URL, "secure": True, "httpOnly": True}])
        p = cx.new_page()
        p.set_default_timeout(8000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(URL)
        return p

    def tab(p, name):
        p.locator(f"#tabs [data-t={name}]").click()
        p.wait_for_timeout(500)

    a = page(viewport={"width": 1400, "height": 850})
    expect(a.locator("#plist button")).to_have_count(2)
    check(a, "list")
    a.locator("#plist button").first.click()
    expect(a.locator("#msgs .m").first).to_be_visible()
    check(a, "chat")
    a.screenshot(path=f"{OUT}/chat.png")
    tab(a, "tasks"); check(a, "tasks"); a.screenshot(path=f"{OUT}/tasks.png")
    a.locator("#kan button").first.click(); a.wait_for_timeout(300); check(a, "task form"); a.keyboard.press("Escape")
    tab(a, "parts"); check(a, "parts")
    assert a.locator("#parts .row").first.evaluate("e => e.childNodes.length") == 3  # with no sub-projects the row must not get an extra element
    a.screenshot(path=f"{OUT}/parts.png")
    a.locator("[data-add=parts]").click(); a.wait_for_timeout(300); check(a, "part form"); a.keyboard.press("Escape")
    tab(a, "log"); check(a, "decisions")
    tab(a, "gecmis"); check(a, "history")
    tab(a, "draw")
    expect(a.locator("#bsel option")).to_have_count(2)
    a.locator("#bsel").select_option(index=1)
    a.wait_for_timeout(1200); check(a, "drawing")
    a.screenshot(path=f"{OUT}/hero.png")
    a.locator("#blist").click(); a.wait_for_timeout(500); check(a, "wire list")
    a.screenshot(path=f"{OUT}/wire-list.png")
    a.keyboard.press("Escape")
    a.locator("#keys").click(); a.wait_for_timeout(300); check(a, "shortcuts"); a.keyboard.press("Escape")
    a.locator("#pset").click(); a.wait_for_timeout(300); check(a, "settings"); a.keyboard.press("Escape")
    a.locator("#find").click(); a.keyboard.type("relay"); a.wait_for_timeout(900); check(a, "search")
    a.screenshot(path=f"{OUT}/search.png")
    a.keyboard.press("Escape")

    b = page(viewport={"width": 390, "height": 800})
    b.locator("#plist button").first.click()
    expect(b.locator("#msgs .m").first).to_be_visible()
    check(b, "phone chat")
    b.screenshot(path=f"{OUT}/phone-chat.png")
    tab(b, "draw"); b.wait_for_timeout(1200); check(b, "phone drawing")
    b.screenshot(path=f"{OUT}/phone-drawing.png")

    print("page errors:", errors)
    for where, words in bad:
        print("UNTRANSLATED", where, words)
    assert not errors and not bad
    print(f"screenshot tour done ({LANG})")
