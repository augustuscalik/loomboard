"""End to end: two users, a real browser, HTTPS and WebSocket. Runs inside compose.test.yaml."""
import base64
import os
import sys
import zipfile
from xml.sax.saxutils import escape

from playwright.sync_api import expect, sync_playwright

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

URL, OUT = "https://pano.test", os.environ.get("OUT", "/out")
A, B = sys.argv[1:3]
BAD_HTML = '<img src=x onerror="document.title=\'kirildi\'"> **kalın** `kod`'


def wire_checks(a, b, drop, items, wires):
    """Colour letter, junction point, click-to-edit text. At the start: fuse, lamp, one wire between them."""
    a.keyboard.press("Escape")
    a.click("#fit")
    a.wait_for_timeout(200)
    c = a.locator("#cv").bounding_box()
    drop(a, "btn", 120, c["height"] - 60)
    btn = a.eval_on_selector_all(items, "e => e.at(-1).dataset.i")
    color = lambda p, n: p.locator(wires).nth(n).locator("path").last.get_attribute("stroke")
    a.locator("#svg").click(position={"x": 60, "y": 200})
    # M: blue, M again: purple
    a.keyboard.press("m")
    expect(a.locator("#renk [data-c=blue]")).to_have_attribute("aria-pressed", "true")
    a.keyboard.press("m")
    expect(a.locator("#renk [data-c=purple]")).to_have_attribute("aria-pressed", "true")
    # drag from the button and drop on the middle of the existing wire
    q = a.locator(f"[data-pin='{btn}'][data-n='2']").bounding_box()
    mid = a.evaluate("""() => { const p = document.querySelector('#svg [data-w] path:last-child'), m = p.getPointAtLength(p.getTotalLength() / 2).matrixTransform(p.getScreenCTM()); return [m.x, m.y] }""")
    a.mouse.move(q["x"] + q["width"] / 2, q["y"] + q["height"] / 2)
    a.mouse.down()
    a.mouse.move(mid[0] + 2, mid[1] + 2, steps=6)
    a.screenshot(path=f"{OUT}/cekerken.png")
    a.mouse.up()
    for p in (a, b):
        expect(p.locator(wires)).to_have_count(3)
        expect(p.locator(items)).to_have_count(4)
    assert color(b, 2) == "#8a58cc"
    # the new wire does not run on top of the old one, or the connection would be misread; stays fast on a big drawing too
    worst = """async () => { const { overlap, segments } = await import('/js/routing.js');
      const P = [...document.querySelectorAll('#svg > g > [data-w]')].map(g => g.querySelector('path:last-child').getAttribute('d').slice(1).split('L').map(p => p.split(' ').map(Number)));
      return Math.max(0, ...P.flatMap((p, i) => P.slice(0, i).map(q => overlap(p, segments(q))))) }"""
    assert a.evaluate(worst) == 0, a.evaluate(worst)
    ms = a.evaluate("""async () => { const { route, segments } = await import('/js/routing.js'); const obs = [], segs = [];
      for (let i = 0; i < 60; i++) obs.push([i % 10 * 230, (i / 10 | 0) * 200, i % 10 * 230 + 150, (i / 10 | 0) * 200 + 130]);
      const t = performance.now(); for (let n = 0; n < 120; n++) { const p = obs[n * 7 % 60], q = obs[n * 13 % 60];
        segs.push(...segments(route({ x: p[2] + 2, y: p[1] + 40 + n % 4 * 20, d: 'r' }, { x: q[0] - 2, y: q[1] + 40 + n % 3 * 20, d: 'l' }, n, obs, segs))); } return performance.now() - t }""")
    print(f"60 boxes, 120 wire routes: {ms:.0f} ms")
    # select the wire: it lists the joined ends; a letter colours the selected wire
    m = a.evaluate("""() => { const p = [...document.querySelectorAll('#svg > g > [data-w]')].at(-1).querySelector('path:last-child'), m = p.getPointAtLength(30).matrixTransform(p.getScreenCTM()); return [m.x, m.y] }""")
    a.mouse.click(*m)
    for t in ("Buton", "Sigorta", "Sol far", "Ekleyen: Ali Deneme"):
        expect(a.locator("#insp")).to_contain_text(t)
    a.keyboard.press("t")
    a.wait_for_timeout(800)
    assert color(b, 2) == "#e07b00", color(b, 2)
    a.screenshot(path=f"{OUT}/birlesim.png")
    # on delete the junction goes away and the old wire becomes one piece; undo brings it back
    a.keyboard.press("Delete")
    expect(b.locator(wires)).to_have_count(1)
    expect(b.locator(items)).to_have_count(3)
    a.keyboard.press("Control+z")
    expect(b.locator(wires)).to_have_count(3)
    expect(b.locator(items)).to_have_count(4)
    # click the text, change it; Esc cancels
    a.locator(f"[data-i='{btn}'] [data-t=label]").click()
    a.locator("#yaz").fill("Korna butonu")
    a.keyboard.press("Enter")
    expect(b.locator(f"[data-i='{btn}']")).to_contain_text("Korna butonu")
    a.locator(f"[data-i='{btn}'] [data-t=label]").click()
    a.locator("#yaz").fill("olmasın")
    a.keyboard.press("Escape")
    expect(a.locator("#yaz")).to_have_count(0)
    expect(a.locator(f"[data-i='{btn}']")).to_contain_text("Korna butonu")
    a.keyboard.press("Escape")
    a.keyboard.press("o")


def xlsx(path, sheets):
    """A file structured the way Excel writes it: shared strings, compression, empty cells, number tails."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    texts, files, tabs, rels = [], {}, "", ""
    for n, (name, rows, state) in enumerate(sheets, 1):
        body = ""
        for y, row in enumerate(rows, 1):
            body += f'<row r="{y}">'
            for x, v in enumerate(row):
                if isinstance(v, str):
                    texts.append(v)
                    body += f'<c r="{chr(65 + x)}{y}" t="s"><v>{len(texts) - 1}</v></c>'
                elif v is not None:
                    body += f'<c r="{chr(65 + x)}{y}" s="1"><v>{v}</v></c>'
            body += "</row>"
        files[f"xl/worksheets/sheet{n}.xml"] = f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>"
        tabs += f'<sheet name="{name}" sheetId="{n}" state="{state}" r:id="rId{n}"/>'
        rels += f'<Relationship Id="rId{n}" Type="x" Target="worksheets/sheet{n}.xml"/>'
    files["xl/workbook.xml"] = f"<workbook {ns}><sheets>{tabs}</sheets></workbook>"
    files["xl/_rels/workbook.xml.rels"] = f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>'
    files["xl/sharedStrings.xml"] = f"<sst {ns}>" + "".join(f"<si><r><t>{escape(t)}</t></r></si>" for t in texts) + "</sst>"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)


def excel(a, b):
    """An .xlsx like an LCSC order file: the code goes to the note, the supplier is LCSC, the quantity arrives as a number."""
    xlsx("/tmp/bom.xlsx", [
        ("Gizli", [["x"]], "hidden"),
        ("Sipariş", [["Uğur sipariş listesi"], [], ["LCSC Kodu", "İsim", "Adet"], ["C3001172", "CH32V203C8T6\xa0", 20], ["C2994640", "2 mΩ <b>şönt</b>", 0.30000000000000004],
                     ["C1", None, 5]], "visible"),
        ("Diğer", [["Parça", "Adet"], ["Klemens", 10]], "visible")])
    a.click("#bom")
    ok = a.locator("#dlg .hot")
    a.locator("#dlg input[type=file]").set_input_files("/tmp/bom.xlsx")
    expect(ok).to_have_text("2 parçayı ekle")
    a.get_by_label("Sayfa").select_option(label="Diğer")
    expect(ok).to_have_text("1 parçayı ekle")
    a.get_by_label("Sayfa").select_option(label="Sipariş")
    expect(ok).to_have_text("2 parçayı ekle")
    expect(a.get_by_label("Firma (hepsi için)")).to_have_value("LCSC")
    a.get_by_label("Durum (hepsi için)").select_option("ordered")
    a.screenshot(path=f"{OUT}/excel.png")
    ok.click()
    row = b.locator("#parts .row", has_text="CH32V203C8T6")
    expect(row).to_contain_text("LCSC · LCSC Kodu: C3001172")
    expect(row.locator("span")).to_have_text("20")
    expect(row.locator("select[data-d=sari]")).to_have_value("ordered")
    row = b.locator("#parts .row", has_text="2 mΩ <b>şönt</b>")
    expect(row.locator("span")).to_have_text("0.3")
    # broken file: a clear warning, the dialog stays open
    with open("/tmp/bozuk.xlsx", "wb") as f:
        f.write(b"PK\x03\x04bozuk")
    a.click("#bom")
    a.locator("#dlg input[type=file]").set_input_files("/tmp/bozuk.xlsx")
    expect(a.locator("#toast")).to_contain_text("okunamadı")
    a.get_by_role("button", name="Vazgeç").click()


def stage_status(a, b):
    """Supplier suggestion, colours, sub-project filter, click the name to change it."""
    # supplier: suggestion carried over from v1, new supplier, delete with ×, save again
    opener = a.locator("#parts .row", has_text="10k").locator("button").first
    firm = a.locator("#dlg .firma input")
    opener.click()
    firm.fill("Direnç.net")
    expect(a.locator(".oneri")).to_contain_text("yeni firma")
    a.screenshot(path=f"{OUT}/firma.png")
    a.locator("#dlg form .hot").click()
    opener.click()
    firm.fill("dir")
    expect(a.locator(".oneri [role=option]")).to_have_count(1)
    a.keyboard.press("ArrowDown")
    a.keyboard.press("Enter")
    expect(firm).to_have_value("Direnç.net")
    firm.fill("dir")
    a.locator(".oneri .x").click()
    expect(a.locator(".oneri [role=option]")).to_have_count(0)
    firm.fill("Direnç.net")
    a.get_by_role("button", name="Vazgeç").click()
    # sub-projects and their statuses in the left panel; on the other screen too
    a.locator("#plist .alt", has_text="Ön ECU").click()
    expect(a.locator("#parts .row")).to_have_count(1)
    a.locator("#subs [aria-pressed=true]").click()
    a.locator("#dlg select").select_option("waiting")
    a.locator("#dlg textarea").fill("Far ve sinyal sürücüleri")
    a.locator("#dlg form .hot").click()
    expect(b.locator("#plist .alt", has_text="Ön ECU").locator("[data-d=sari]")).to_have_count(1)
    expect(a.locator("#subs p")).to_contain_text("Far ve sinyal")
    # a task for this sub-project: progress is counted, a new record lands in the selected sub-project
    a.click("[data-t=tasks]")
    expect(a.locator(".card")).to_have_count(0)
    a.click("[data-add=tasks]")
    a.locator("#dlg input").first.fill("Sürücü testi")
    a.locator("#dlg form .hot").click()
    expect(b.locator("#plist .alt", has_text="Ön ECU")).to_contain_text("0/1")
    a.locator(".card .nx").click()
    expect(a.locator("[data-s=doing] .card[data-d=mavi]")).to_have_count(1)
    a.locator(".card .nx").click()
    expect(b.locator("#plist .alt", has_text="Ön ECU")).to_contain_text("1/1")
    a.locator("#subs button", has_text="Hepsi").click()
    a.screenshot(path=f"{OUT}/renkler.png")
    # project name, description and status
    a.click("#pdesc")
    a.locator("#pdesc input").fill("Yeni açıklama")
    a.keyboard.press("Enter")
    a.locator("#pstat").select_option("done")
    expect(b.locator("#plist .drm .rozet")).to_have_text("Bitti")
    expect(b.locator("#pdesc")).to_have_text("Yeni açıklama")
    a.locator("#pstat").select_option("active")


def decision_notes(a, b):
    """Two people write notes on a decision, the decision is linked to a part, history shows people separately."""
    a.click("[data-t=log]")
    card = lambda p: p.locator("#decs .kart", has_text="telefondan selam")
    card(b).locator(".notyaz").click()
    b.keyboard.type("Bence <b>uygun</b>")
    b.keyboard.press("Enter")
    expect(card(a).locator(".yorum")).to_contain_text("Bence <b>uygun</b>")
    expect(card(a).locator(".yorum b").first).to_have_text("Veli Deneme")
    b.get_by_role("button", name="Vazgeç").click()
    card(a).locator(".it").click()
    a.locator("#dlg .ek select").select_option(label="BTS432E2 (SMD)")
    expect(a.locator("#dlg .bag")).to_contain_text("BTS432E2")
    a.screenshot(path=f"{OUT}/karar.png")
    a.locator("#dlg .bag button").first.click()
    expect(a.locator("#dlg h3")).to_have_text("Parça")
    expect(a.locator("#dlg .bag")).to_contain_text("telefondan selam")
    a.get_by_role("button", name="Vazgeç").click()
    a.screenshot(path=f"{OUT}/kararlar.png")
    a.click("[data-t=gecmis]")
    a.locator(".secim button", has_text="Veli").click()
    expect(a.locator(".gs b").first).to_have_text("Veli Deneme")
    assert set(a.locator(".gs > div > div > b").all_inner_texts()) == {"Veli Deneme"}
    expect(a.locator("#gliste")).to_contain_text("altına not yazdı")
    a.locator(".secim button", has_text="Herkes").click()
    expect(a.locator("#gliste")).to_contain_text("Durum: Sipariş → Elde")
    a.screenshot(path=f"{OUT}/gecmis.png")


def gaps(a, b):
    """Unread marker, task assignee, deleting a sub-project, deleting a drawing. a: desktop, b: phone."""
    # Ali writes while Veli is on the project list: marker and a count in the title; opening the chat clears it
    b.click("#back")
    expect(b).to_have_title("Loomboard")
    a.fill("#msg", "okudun mu")
    a.keyboard.press("Enter")
    expect(b.locator("#plist .yeni")).to_have_count(1)
    expect(b).to_have_title("(1) Loomboard")
    b.screenshot(path=f"{OUT}/okunmamis.png")
    b.locator("#plist button").first.click()
    b.click("[data-t=chat]")
    expect(b.locator("#plist .yeni")).to_have_count(0)
    expect(b).to_have_title("Loomboard")
    expect(a.locator("#plist .yeni")).to_have_count(0)  # already read for the writer
    # who has the task: shown on the card, filtered by person
    a.click("[data-t=tasks]")
    a.click("[data-add=tasks]")
    a.locator("#dlg input").first.fill("Soket sök")
    a.get_by_label("Kimde").select_option(label="Veli Deneme")
    a.get_by_role("button", name="Kaydet").click()
    b.click("[data-t=tasks]")
    expect(b.locator(".card", has_text="Soket sök").locator(".kimde")).to_have_text("Veli Deneme")
    a.locator("#tf").select_option(label="Veli Deneme")
    expect(a.locator(".card")).to_have_count(1)
    a.screenshot(path=f"{OUT}/kimde.png")
    a.locator("#tf").select_option("")
    # while on the drawing, clicking a sub-project on the left goes to the records
    a.click("[data-t=draw]")
    a.locator("#plist .alt", has_text="Ön ECU").click()
    expect(a.locator("[data-t=tasks]")).to_have_attribute("aria-selected", "true")
    expect(a.locator(".card", has_text="Sürücü testi")).to_have_count(1)
    # the sub-project is deleted: its content moves to General, on both screens
    a.locator("#subs [aria-pressed=true]").click()
    a.locator("#dlg .kir").click()
    expect(a.locator("#dlg .kir")).to_contain_text("Genel")
    a.locator("#dlg .kir").click()
    for p in (a, b):
        expect(p.locator("#plist .alt", has_text="Ön ECU")).to_have_count(0)
    a.locator("#subs button", has_text="Genel").click()
    expect(a.locator(".card", has_text="Sürücü testi")).to_have_count(1)
    a.locator("#subs button", has_text="Hepsi").click()
    # deleting a drawing: it goes from the other screen too
    a.click("[data-t=draw]")
    b.click("[data-t=draw]")
    a.click("#bnew")
    a.locator("#dlg input").fill("Silinecek")
    a.get_by_role("button", name="Tamam").click()
    expect(b.locator("#bsel option", has_text="Silinecek")).to_have_count(1)
    a.click("#bren")
    a.locator("#dlg .kir").click()
    a.locator("#dlg .kir").click()
    expect(a.locator("#toast")).to_have_text("Çizim silindi.")
    for p in (a, b):
        expect(p.locator("#bsel option", has_text="Silinecek")).to_have_count(0)
    expect(a.locator("#bsel option")).not_to_have_count(0)


def claude(a, b):
    """Claude: answer through the fake API, saving to the board, drawing, photo. a: desktop, b: phone."""
    expect(a.locator("#ask")).to_be_enabled()
    expect(a.locator("#cuse")).to_contain_text("Bu ay 0.00 / 10 $")
    # Claude stays out of a message without the checkbox
    a.fill("#msg", "kendi aramızda")
    a.keyboard.press("Enter")
    expect(a.locator(".m", has_text="kendi aramızda")).to_have_count(1)
    a.check("#ask")
    a.fill("#msg", "selam, orada mısın")
    a.keyboard.press("Enter")
    for p in (a, b):
        expect(p.locator(".m:not(.canli)", has_text="Merhaba, ben sahte Claude.")).to_have_count(1)
        expect(p.locator(".m.canli")).to_have_count(0)
    expect(a.locator(".m", has_text="Merhaba, ben sahte Claude.").locator(".who")).to_have_text("Claude")
    expect(a.locator("#cuse")).not_to_contain_text("0.00 /")
    # saving to the board: the part appears on both screens, history carries the Claude mark
    a.fill("#msg", "bir parça ekle")
    a.keyboard.press("Enter")
    expect(a.locator(".m .act", has_text="Parça eklendi: Sahte röle")).to_have_count(1)
    b.click("[data-t=parts]")
    expect(b.locator("#parts", has_text="Sahte röle")).to_have_count(1)
    a.click("[data-t=gecmis]")
    expect(a.locator("#gliste .gs", has_text="Sahte röle").first).to_contain_text("Claude ile")
    # have it draw: items and a wire arrive on the open drawing
    a.click("[data-t=draw]")
    a.click("#bnew")
    a.locator("#dlg input").fill("Claude çizimi")
    a.get_by_role("button", name="Tamam", exact=True).click()
    expect(a.locator("#bsel option:checked")).to_have_text("Claude çizimi")
    b.click("[data-t=draw]")
    expect(b.locator("#bsel option", has_text="Claude çizimi")).to_have_count(1)  # the drawing was saved on the server
    a.fill("#dq", "akü ve lamba")
    a.click("#dgo")
    expect(a.locator("#svg [data-i=aku]")).to_have_count(1)
    expect(a.locator("#svg [data-i=lamba]")).to_have_count(1)
    expect(a.locator(".m .act", has_text="Çizim güncellendi (Claude çizimi): 2 parça, 1 kablo")).to_have_count(1)
    a.screenshot(path=f"{OUT}/claude-cizim.png")
    a.uncheck("#ask")
    # photo: downscaled, uploaded, visible on both screens
    b.click("[data-t=chat]")
    b.set_input_files("#file", {"name": "foto.png", "mimeType": "image/png", "buffer": PNG})
    expect(b.locator("#pics figure:not(.wait)")).to_have_count(1)
    b.check("#ask")
    b.fill("#msg", "bu ne")
    b.click("#send")
    for p in (a, b):
        img = p.locator(".m .fotolar img")
        expect(img).to_have_count(1)
        expect(img).to_have_js_property("complete", True)
        assert img.evaluate("i => i.naturalWidth") > 0
        expect(p.locator(".m", has_text="1 fotoğraf gördüm")).to_have_count(1)
    expect(b.locator("#pics")).to_be_hidden()
    b.uncheck("#ask")
    # web search: the checkbox is for one message and also turns on asking Claude; the source link shows in the message
    a.click("[data-t=chat]") if a.locator("[data-t=chat]").is_visible() else None
    a.check("#web")
    expect(a.locator("#ask")).to_be_checked()
    a.fill("#msg", "bu parçanın fiyatı ne")
    a.click("#send")
    expect(a.locator("#web")).not_to_be_checked()
    expect(a.locator("#ask")).not_to_be_checked()
    for p in (a, b):
        link = p.locator(".m:not(.canli)", has_text="parça 3 dolar").locator("a[href='https://ornek.test/parca']")
        expect(link).to_have_text("Örnek parça sayfası")
        assert link.get_attribute("rel") == "noopener noreferrer"
    b.screenshot(path=f"{OUT}/claude-telefon.png")
    a.screenshot(path=f"{OUT}/claude.png")
    seen = a.request.get("http://fake:9000/seen").json()
    assert all("sahte-anahtar" in (s["key"] or "") and s["model"] == "claude-opus-5-6" and s["tools"] in (["save_records", "edit_drawing"], ["save_records", "edit_drawing", "web_search"]) for s in seen), seen
    assert [s["tools"][-1] for s in seen].count("web_search") == 1  # only in the one message that asked for it
    assert "server-side-fallback-2026-07-01" in seen[0]["beta"] and "PROJECT:" in seen[0]["system"]


def task_part_extras(a, b):
    """Priority, checklist, drag and drop, undoing a delete; part price, total, link."""
    for p in (a, b):
        p.click("[data-t=tasks]")
    a.click("[data-add=tasks]")
    a.locator("#dlg input").first.fill("Sıradan iş")
    a.get_by_role("button", name="Kaydet").click()
    a.click("[data-add=tasks]")
    a.locator("#dlg input").first.fill("Acil iş")
    a.get_by_label("Öncelik").select_option("high")
    for step in ("kabloyu soy", "lehimle"):
        a.get_by_placeholder("Adım ekle, Enter").fill(step)
        a.keyboard.press("Enter")
    a.get_by_placeholder("Adım ekle, Enter").fill("makaronla")  # also added when saved without pressing Enter
    a.get_by_role("button", name="Kaydet").click()
    card = b.locator("[data-s=todo] .card", has_text="Acil iş")
    expect(card).to_contain_text("☑ 0/3")
    expect(card.locator(".onc")).to_have_count(1)
    assert b.locator("[data-s=todo] .card").first.inner_text().startswith("!")  # high priority at the top
    card.locator("button").first.click()
    b.get_by_label("lehimle").check()
    b.get_by_role("button", name="Kaydet").click()
    mine = a.locator(".card", has_text="Acil iş")
    expect(mine).to_contain_text("☑ 1/3")
    a.screenshot(path=f"{OUT}/is-ekleri.png")
    mine.drag_to(a.locator("#kan [data-s=doing]"))
    expect(b.locator("[data-s=doing] .card", has_text="Acil iş")).to_have_count(1)
    # delete, then undo: it comes back with its checklist
    a.locator(".card", has_text="Acil iş").locator("button").first.click()
    a.locator("#dlg .kir").click()
    a.locator("#dlg .kir").click()
    expect(b.locator(".card", has_text="Acil iş")).to_have_count(0)
    a.locator("#toast").get_by_role("button", name="Geri al").click()
    expect(b.locator("[data-s=doing] .card", has_text="Acil iş")).to_contain_text("☑ 1/3")
    with a.expect_download() as d:
        a.click("#tcsv")
    csv = open(d.value.path(), encoding="utf-8-sig", newline="").read()
    assert '"Acil iş";"Yapılıyor";"Yüksek"' in csv and "[x] lehimle" in csv
    # part: price, amount, total, link
    for p in (a, b):
        p.click("[data-t=parts]")
    a.click("[data-add=parts]")
    a.locator("#dlg input").first.fill("Fiyatlı röle")
    a.get_by_label("Adet / miktar").fill("4 adet")
    a.get_by_label("Parça / üretici kodu").fill("V23134-B52")
    a.get_by_label("Birim fiyat").fill("1.012,50")
    a.get_by_label("Bağlantı").fill("https://ornek.test/role.pdf")
    a.get_by_role("button", name="Kaydet").click()
    row = b.locator("#parts .row", has_text="Fiyatlı röle")
    expect(row).to_contain_text("1.012,50 ₺ × 4 = 4.050,00 ₺")
    expect(row).to_contain_text("V23134-B52")
    link = row.locator("a")
    assert link.get_attribute("href") == "https://ornek.test/role.pdf" and link.get_attribute("rel") == "noopener noreferrer"
    expect(b.locator("#ptop")).to_contain_text("Toplam 4.050,00 ₺ · alınacaklar 4.050,00 ₺")
    a.screenshot(path=f"{OUT}/parca-fiyat.png")
    assert a.evaluate("import('/js/records.js').then(m => ['12,5', '1.250', '3 $', '$1,250.50', 'yok', '7.5 eur'].map(t => { const p = m.parseMoney(t); return p ? p.v + p.c : null }))") == ["12.5₺", "1250₺", "3$", "1250.5$", None, "7.5€"]
    with a.expect_download() as d:
        a.click("#csv")
    assert '"V23134-B52";"1012,50";"4050,00";"₺";"https://ornek.test/role.pdf"' in open(d.value.path(), encoding="utf-8-sig", newline="").read()


def drawing_extras(a, b):
    """Gauge and length, wire list, checks, area selection, copy paste, align, find in drawing, shortcuts."""
    items, wires = "#svg [data-i]", "#svg g[data-w][cursor=pointer]"
    a.click("[data-t=draw]")
    a.click("#bnew")
    a.locator("#dlg input").fill("Liste denemesi")
    a.get_by_role("button", name="Tamam", exact=True).click()
    expect(a.locator("#bsel option:checked")).to_have_text("Liste denemesi")
    c = a.locator("#cv").bounding_box()
    for x in (250, 600):
        a.locator("#pal button[data-a='Boş kutu']").scroll_into_view_if_needed()
        q = a.locator("#pal button[data-a='Boş kutu']").bounding_box()
        a.mouse.move(q["x"] + 20, q["y"] + 20)
        a.mouse.down()
        a.mouse.move(c["x"] + x, c["y"] + 220, steps=4)
        a.mouse.up()
    expect(a.locator(items)).to_have_count(2)
    k1, k2 = a.eval_on_selector_all(items, "e => e.map(x => x.dataset.i)")
    q1, q2 = (a.locator(f"[data-pin='{i}'][data-n='{n}']").bounding_box() for i, n in ((k1, "3"), (k2, "1")))
    a.mouse.move(q1["x"] + 9, q1["y"] + 9)
    a.mouse.down()
    a.mouse.move(q2["x"] + 9, q2["y"] + 9, steps=5)
    a.mouse.up()
    expect(a.locator(wires)).to_have_count(1)
    m = a.evaluate("""() => { const p = document.querySelector('#svg [data-w] path:last-child'), m = p.getPointAtLength(p.getTotalLength() / 2).matrixTransform(p.getScreenCTM()); return [m.x, m.y] }""")
    a.mouse.click(*m)
    a.fill("#i-gauge", "0.75")
    a.fill("#i-len", "1,2 m")
    expect(a.locator("#svg")).to_contain_text("0.75 mm²")
    a.keyboard.press("Escape")
    a.locator("#svg").click(position={"x": 40, "y": 420})
    # wire list and checks
    a.click("#blist")
    d = a.locator("#dlg")
    for t in ("1 kablo · toplam 1,2 m · 2 parça", "6 pin boşta", "Aynı adı taşıyanlar var: Kutu (2)", "Kesim özeti"):
        expect(d).to_contain_text(t)
    expect(d.locator("tr.git")).to_contain_text("Kutu · 3Kutu · 1Siyah0.75 mm²1,2 m")
    a.screenshot(path=f"{OUT}/kablo-listesi.png")
    with a.expect_download() as f:
        a.get_by_role("button", name="Kablo listesi CSV").click()
    csv = open(f.value.path(), encoding="utf-8-sig", newline="").read()
    assert '"1";"Kutu · 3";"Kutu · 1";"Siyah";"0.75 mm²";"1,2 m";"";"1"' in csv and '"Siyah";"0.75 mm²";"1";"120";""' in csv, csv
    with a.expect_download() as f:
        a.get_by_role("button", name="Pin tablosu CSV").click()
    assert '"Kutu";"3";"Siyah";"0.75 mm²";"";"Kutu · 1"' in open(f.value.path(), encoding="utf-8-sig", newline="").read()
    a.get_by_role("button", name="Parçaları listeye ekle").click()
    expect(a.locator("#toast")).to_contain_text("1 parça")
    a.get_by_role("button", name="Parçaları listeye ekle").click()
    expect(a.locator("#toast")).to_contain_text("zaten var")
    d.locator("tr.git").click()  # clicking a row selects both its ends
    expect(a.locator("#insp")).to_contain_text("2 öğe seçili")
    a.keyboard.press("Escape")
    # area selection, alignment, copy paste
    a.keyboard.down("Shift")
    a.mouse.move(c["x"] + 60, c["y"] + 130)
    a.mouse.down()
    a.mouse.move(c["x"] + 900, c["y"] + 420, steps=6)
    a.mouse.up()
    a.keyboard.up("Shift")
    expect(a.locator("#insp")).to_contain_text("3 öğe seçili")
    a.get_by_role("button", name="Üste hizala").click()
    a.keyboard.press("Control+c")
    expect(a.locator("#toast")).to_contain_text("2 öğe kopyalandı")
    a.mouse.move(c["x"] + 420, c["y"] + 520)
    a.keyboard.press("Control+v")
    expect(a.locator(items)).to_have_count(4)
    expect(a.locator(wires)).to_have_count(2)
    a.keyboard.press("Control+z")
    expect(a.locator(items)).to_have_count(2)
    a.keyboard.press("Control+y")
    a.keyboard.press("Control+a")
    expect(a.locator("#insp")).to_contain_text("6 öğe seçili")
    a.screenshot(path=f"{OUT}/alan-secimi.png")
    a.keyboard.press("Escape")
    # find in drawing
    a.keyboard.press("Control+f")
    a.locator("#bul input").fill("KUTU")
    expect(a.locator("#bul small")).to_have_text("4 bulundu, Enter: sıradaki")
    a.keyboard.press("Enter")
    expect(a.locator("#bul small")).to_have_text("1 / 4")
    expect(a.locator("#insp")).to_contain_text("Kutu")
    a.keyboard.press("Escape")
    expect(a.locator("#bul")).to_be_hidden()
    a.locator("#svg").click(position={"x": 40, "y": 420})
    a.keyboard.press("?")
    expect(a.locator("#dlg h3")).to_have_text("Klavye kısayolları")
    a.get_by_role("button", name="Kapat").click()
    for p in (a, b):
        p.click("[data-t=parts]")
    expect(b.locator("#parts .row", has_text="Çizimden: Liste denemesi")).to_contain_text("Kutu")


def chat_extras(a, b):
    """Link, reply, reaction, pinned message, search. a: desktop, b: phone; both in the chat."""
    SCHEMA_MSG = ".m:not(:has(.alinti)):has-text('şema burada')"
    b.fill("#msg", "şema burada: https://ornek.test/sema.pdf. <i>bak</i>")
    b.click("#send")
    for p in (a, b):
        link = p.locator(".m", has_text="şema burada").locator("a")
        expect(link).to_have_text("https://ornek.test/sema.pdf")
        assert link.get_attribute("href") == "https://ornek.test/sema.pdf" and link.get_attribute("rel") == "noopener noreferrer"
    expect(a.locator("#msgs .gun").last).to_have_text("Bugün")
    # reply: the quote shows on both screens, clicking it goes to the original message
    a.locator(SCHEMA_MSG).get_by_role("button", name="Cevapla").click()
    expect(a.locator("#re")).to_contain_text("Veli Deneme: şema burada")
    a.fill("#msg", "gördüm, teşekkürler")
    a.keyboard.press("Enter")
    expect(a.locator("#re")).to_be_hidden()
    for p in (a, b):
        expect(p.locator(".m", has_text="gördüm, teşekkürler").locator(".alinti")).to_contain_text("Veli Deneme şema burada")
    b.locator(".m", has_text="gördüm, teşekkürler").locator(".alinti").click()
    expect(b.locator(".m.vurgu")).to_contain_text("şema burada")
    # reaction: add it, it shows on the other screen, pressing again removes it
    mine = a.locator(SCHEMA_MSG)
    mine.get_by_role("button", name="Tepki ver").click()
    mine.get_by_role("button", name="Tepki 👍").click()
    chip = b.locator(SCHEMA_MSG).locator(".tepkiler button")
    expect(chip).to_have_text("👍")
    assert chip.get_attribute("title") == "Ali Deneme"
    chip.click()
    expect(a.locator(SCHEMA_MSG).locator(".tepkiler button")).to_have_text("👍 2")
    chip.click()
    mine.locator(".tepkiler button").click()
    expect(b.locator(SCHEMA_MSG).locator(".tepkiler")).to_have_count(0)
    # pin: a strip appears at the top
    mine.locator("select").select_option("pin")
    for p in (a, b):
        expect(p.locator("#pins")).to_contain_text("Veli Deneme: şema burada")
    a.screenshot(path=f"{OUT}/sohbet-ekleri.png")
    b.screenshot(path=f"{OUT}/sohbet-ekleri-telefon.png")
    mine.locator("select").select_option("pin")
    expect(b.locator("#pins")).to_be_hidden()
    # search: Ctrl+K, finds the message and goes to it; finds the part and opens its dialog
    a.keyboard.press("Control+k")
    a.locator("#dlg input").fill("SEMA BURADA")
    hit = a.locator("#dlg .bulunan button", has_text="şema burada")
    expect(hit).to_contain_text("Mesaj")
    a.screenshot(path=f"{OUT}/arama.png")
    hit.click()
    expect(a.locator(".m.vurgu")).to_contain_text("şema burada")
    a.click("#find")
    a.locator("#dlg input").fill("sahte röle")
    a.locator("#dlg .bulunan button", has_text="Sahte röle").first.click()
    expect(a.locator("#dlg h3")).to_have_text("Parça")
    expect(a.locator("#dlg input").first).to_have_value("Sahte röle")
    a.get_by_role("button", name="Vazgeç").click()
    a.click("[data-t=draw]")


def stage4(a, b):
    """Editing a message, installable app, opening without a connection."""
    b.click("[data-t=chat]")
    b.fill("#msg", "yanlis yazdim")
    b.click("#send")
    mine = b.locator(".m.user", has_text="yanlis yazdim")
    mine.get_by_role("button", name="Düzelt").click()
    b.locator("#dlg textarea").fill("doğrusunu yazdım")
    b.get_by_role("button", name="Kaydet", exact=True).click()
    for p in (a, b):
        expect(p.locator(".m", has_text="doğrusunu yazdım").locator("footer")).to_contain_text("düzenlendi")
        expect(p.locator(".m", has_text="yanlis yazdim")).to_have_count(0)
    expect(a.locator(".m", has_text="doğrusunu yazdım").get_by_role("button", name="Düzelt")).to_have_count(0)  # someone else's message
    chat_extras(a, b)
    # installable: manifest, icons, service worker
    assert a.evaluate("Promise.race([navigator.serviceWorker.ready.then(r => r.active.scriptURL), new Promise(r => setTimeout(r, 8000, 'kurulmadı'))])").endswith("/sw.js")
    man = a.request.get("https://pano.test/manifest.webmanifest").json()
    assert man["display"] == "standalone" and all(a.request.get("https://pano.test" + i["src"]).ok for i in man["icons"])
    listed = a.evaluate("fetch('/sw.js').then(r => r.text())")
    for f in a.evaluate("performance.getEntriesByType('resource').map(e => new URL(e.name).pathname).filter(p => /^\\/(js|css|fonts)\\//.test(p))"):
        assert f"'{f}'" in listed, f  # every file the page loads is in the cache list
    expect(a.locator("#bell")).to_have_text("Bildirim kapalı")
    # with no server: the app opens, does not fall to the sign-in screen, comes back when the connection returns
    b.context.set_offline(True)
    b.reload()
    expect(b.locator("#yok")).to_be_visible()
    expect(b.locator("#giris")).to_be_hidden()
    b.screenshot(path=f"{OUT}/baglanti-yok.png")
    b.context.set_offline(False)  # the page opens by itself once the connection returns
    expect(b.locator("#app")).to_be_visible()
    expect(b.locator("#yok")).to_be_hidden()


def stage2(a, b):
    """a: Ali (desktop), b: Veli (phone). For the drawing Veli gets a wide screen too."""
    # add a task, it appears on the other screen; status button
    a.click("[data-t=tasks]")
    b.click("[data-t=tasks]")
    a.click("[data-add=tasks]")
    a.locator("#dlg input").first.fill("<b>Kablo çek</b>")
    a.get_by_role("button", name="Kaydet").click()
    card = b.locator(".card", has_text="Kablo çek")
    expect(card).to_contain_text("<b>Kablo çek</b>")
    # if two people open the same record the later one is warned
    a.locator(".card", has_text="Kablo çek").locator("button").first.click()
    card.locator(".nx").click()
    expect(b.locator("[data-s=doing] .card", has_text="Kablo çek")).to_have_count(1)
    a.locator("#dlg textarea").fill("geç kalan not")
    a.get_by_role("button", name="Kaydet").click()
    expect(a.locator("#toast")).to_contain_text("başkası değiştirdi")
    a.get_by_role("button", name="Vazgeç").click()
    a.screenshot(path=f"{OUT}/isler.png")
    a.locator(".card", has_text="Kablo çek").locator("button").first.click()
    a.locator("#dlg .kir").click()
    a.locator("#dlg .kir").click()
    expect(card).to_have_count(0)

    # parts: search, changing status, CSV
    a.click("[data-t=parts]")
    b.click("[data-t=parts]")
    a.fill("#pq", "bts432")
    expect(a.locator("#parts .row")).to_have_count(1)
    a.locator("#parts select").select_option("have")
    expect(b.locator("#parts .row", has_text="BTS432E2").locator("select")).to_have_value("have")
    a.fill("#pq", "")
    a.screenshot(path=f"{OUT}/parcalar.png")
    with a.expect_download() as d:
        a.click("#csv")
    csv = open(d.value.path(), encoding="utf-8-sig", newline="").read()
    assert len(csv.split("\r\n")) == 16 and "BTS432E2" in csv

    # sub-projects: create, move a part, click the name to change it
    for name in ("Ön ECU", "Arka ECU"):
        a.get_by_role("button", name="+ Alt proje").click()
        a.locator("#dlg input").fill(name)
        a.get_by_role("button", name="Kaydet").click()
        expect(a.locator("#subs")).to_contain_text(name)
    expect(b.locator("#subs")).to_contain_text("Arka ECU")  # no selection must happen while the list is redrawn
    a.locator("#parts .row", has_text="BTS432E2").locator(".sb").select_option(label="Ön ECU")
    expect(b.locator("#subs button", has_text="Ön ECU")).to_contain_text("1")
    chip = a.locator("#subs button", has_text="Arka")
    chip.click()
    chip.click()
    a.locator("#dlg input").fill("Arka <b>Master</b>")
    a.get_by_role("button", name="Kaydet").click()
    expect(b.locator("#subs")).to_contain_text("Arka <b>Master</b>")
    # BOM: KiCad format, by pasting; goes to the selected sub-project
    a.click("#bom")
    a.locator("#dlg textarea").fill('"Reference","Value","Footprint","Qty"\n"R1, R2","10k ""1%""","R_0805","2"\n"U1","SN65HVD230","SOIC-8","1"')
    expect(a.locator("#dlg .hot")).to_have_text("2 parçayı ekle")
    a.screenshot(path=f"{OUT}/bom.png")
    a.locator("#dlg .hot").click()
    row = b.locator("#parts .row", has_text='10k "1%"')
    expect(row).to_contain_text("Reference: R1, R2")
    expect(row.locator(".by")).to_have_text("Ali Deneme")
    expect(a.locator("#parts .row")).to_have_count(2)
    a.click("#bom")
    a.locator("#dlg textarea").fill("Parça\tAdet\nSN65HVD230\t4\nKlemens\t10")
    expect(a.locator("#dlg .hot")).to_have_text("1 parçayı ekle")
    a.get_by_role("button", name="Vazgeç").click()
    a.locator("#subs button", has_text="Hepsi").click()
    a.screenshot(path=f"{OUT}/altproje.png")

    stage_status(a, b)
    a.click("[data-t=parts]")
    excel(a, b)
    # decision from the chat
    a.locator(".m", has_text="telefondan selam").locator("select").select_option("decisions")
    a.get_by_role("button", name="Kaydet").click()
    b.click("[data-t=log]")
    expect(b.locator("#decs")).to_contain_text("telefondan selam")
    expect(b.locator("#decs .it", has_text="telefondan selam")).to_contain_text("Kararı ekleyen: Ali Deneme")

    decision_notes(a, b)
    # drawing
    a.click("[data-t=draw]")
    b.set_viewport_size({"width": 1400, "height": 850})
    b.click("[data-t=draw]")
    for p in (a, b):
        expect(p.locator("#bsel")).to_contain_text("Genel yapı")
        expect(p.locator("#svg [data-i=nf]")).to_have_count(1)
    a.screenshot(path=f"{OUT}/cizim.png")
    a.click("#bnew")
    a.locator("#dlg input").fill("Ortak çizim")
    a.get_by_role("button", name="Tamam").click()
    expect(b.locator("#bsel option", has_text="Ortak çizim")).to_have_count(1)
    b.locator("#bsel").select_option(label="Ortak çizim")

    items, wires = "#svg [data-i]", "#svg [data-w]"
    ids = lambda p: p.eval_on_selector_all(items, "e => e.map(x => x.dataset.i)")

    def drop(p, name, x, y):
        p.locator(f"#pal button[data-a='{name}']").scroll_into_view_if_needed()
        q = p.locator(f"#pal button[data-a='{name}']").bounding_box()
        c = p.locator("#cv").bounding_box()
        p.mouse.move(q["x"] + 20, q["y"] + 20)
        p.mouse.down()
        p.mouse.move(c["x"] + x, c["y"] + y, steps=4)
        p.mouse.up()

    def drag(p, loc, dx, dy, up=True):
        q = loc.bounding_box()
        x, y = q["x"] + q["width"] / 2, q["y"] + q["height"] / 2
        p.mouse.move(x, y)
        p.mouse.down()
        p.mouse.move(x + dx, y + dy, steps=5)
        if up:
            p.mouse.up()

    drop(a, "fuse", 200, 150)
    expect(b.locator(items)).to_have_count(1)
    drop(b, "lamp", 450, 300)
    expect(a.locator(items)).to_have_count(2)
    fuse, lamp = ids(a)
    # wire from pin to pin
    q1, q2 = (a.locator(f"[data-pin='{i}'][data-n='{n}']").bounding_box() for i, n in ((fuse, "2"), (lamp, "1")))
    a.mouse.move(q1["x"] + 9, q1["y"] + 9)
    a.mouse.down()
    a.mouse.move(q2["x"] + 9, q2["y"] + 9, steps=5)
    a.mouse.up()
    expect(b.locator(wires)).to_have_count(1)

    pos = lambda p, i: p.eval_on_selector(f"[data-i='{i}'] > rect", "e => [+e.getAttribute('x'), +e.getAttribute('y')]")

    def same(i, want, why):
        for _ in range(50):
            if pos(a, i) == pos(b, i) == want:
                return
            a.wait_for_timeout(100)
        raise AssertionError((why, pos(a, i), pos(b, i), want))

    # two different items at the same time: both stay
    f0, l0 = pos(a, fuse), pos(a, lamp)
    drag(a, a.locator(f"[data-i='{fuse}']"), 0, -60, up=False)
    drag(b, b.locator(f"[data-i='{lamp}']"), 100, 40)
    same_l = [l0[0] + 100, l0[1] + 40]
    a.wait_for_timeout(700)
    a.mouse.up()
    same(lamp, same_l, "lamp")
    same(fuse, [f0[0], f0[1] - 60], "fuse")
    # undo only undoes your own work
    a.keyboard.press("Control+z")
    same(fuse, f0, "undo")
    same(lamp, same_l, "undo touched someone else's")
    a.keyboard.press("Control+y")
    same(fuse, [f0[0], f0[1] - 60], "redo")

    # same item, one offline: first writer wins, the other is warned, the screens stay the same
    b.keyboard.press("Escape")
    b.context.set_offline(True)
    drag(b, b.locator(f"[data-i='{fuse}']"), 0, 200)
    drag(a, a.locator(f"[data-i='{fuse}']"), 40, 0)
    won = [f0[0] + 40, f0[1] - 60]
    a.wait_for_timeout(900)
    b.context.set_offline(False)
    expect(b.locator("#toast")).to_contain_text("başkası da değiştirdi")
    same(fuse, won, "conflict")

    # text edit, then a single undo
    b.keyboard.press("Escape")
    b.locator(f"[data-i='{lamp}']").click()
    b.locator("#i-label").fill("<i>Sol far</i>")
    expect(a.locator("#svg")).to_contain_text("<i>Sol far</i>")
    a.screenshot(path=f"{OUT}/ortak.png")
    # deleting the box drops its wire too, undo brings both back
    b.locator("#insp .kir").click()
    expect(a.locator(wires)).to_have_count(0)
    expect(a.locator(items)).to_have_count(1)
    b.click("#undo")
    expect(a.locator(items)).to_have_count(2)
    expect(a.locator(wires)).to_have_count(1)
    wire_checks(a, b, drop, items, wires)
    # pen
    a.click("#tpen")
    c = a.locator("#cv").bounding_box()
    a.mouse.move(c["x"] + 100, c["y"] + 400)
    a.mouse.down()
    a.mouse.move(c["x"] + 180, c["y"] + 450, steps=8)
    a.mouse.up()
    a.click("#tsel")
    expect(b.locator(items)).to_have_count(5)
    for btn, head in (("#png", b"\x89PNG"), ("#svgx", b"<svg")):
        with a.expect_download() as d:
            a.click(btn)
        data = open(d.value.path(), "rb").read()
        assert data.startswith(head) and b"var(" not in data[:0 if head != b"<svg" else None]
    # everything is in place after a reload
    a.wait_for_timeout(700)
    a.reload()
    expect(a.locator("#bsel option:checked")).to_have_text("Ortak çizim")
    expect(a.locator(items)).to_have_count(5)
    assert sorted(ids(a)) == sorted(ids(b))
    a.click("#pset")
    with a.expect_download() as d:
        a.get_by_role("button", name="Yedek indir").click()
    a.get_by_role("button", name="Kapat").click()
    assert b"Ortak" in open(d.value.path(), "rb").read()
    # library: the box is stored with its pins, reaches the other user's palette too, is added and deleted from there
    a.locator("#pal [data-a='Nucleo']").click()
    a.get_by_role("button", name="Kütüphaneye ekle").click()
    a.locator("#dlg input").fill("Benim kartım")
    a.get_by_role("button", name="Ekle", exact=True).click()
    expect(a.locator("#pal .ls")).to_have_count(1)
    a.keyboard.press("Delete")
    k0 = a.locator("#svg [data-i]").count()
    a.locator("#pal .ls [data-a]").click()
    expect(a.locator("#svg [data-i]")).to_have_count(k0 + 1)
    expect(a.locator("#insp #i-pinsL")).to_have_value("5V, GND, CAN TX, CAN RX")
    a.screenshot(path=f"{OUT}/kutuphane.png")
    a.keyboard.press("Escape")
    a.locator("#svg [data-i]").last.click()
    a.keyboard.press("Delete")
    expect(a.locator("#svg [data-i]")).to_have_count(k0)
    a.locator("#pal .ls .x").click()
    a.locator("#pal .ls .x").click()
    expect(a.locator("#pal .ls")).to_have_count(0)
    # palette: search (name, group, pin name), new symbols and ready-made ICs
    a.fill("#palq", "zener")
    expect(a.locator("#pall [data-a]")).to_have_count(1)
    a.fill("#palq", "canh")
    expect(a.locator("#pall [data-a]")).to_have_count(3)
    assert set(a.locator("#pall [data-a]").evaluate_all("e => e.map(x => x.dataset.a)")) == {"CAN modülü", "TJA1050 (CAN)", "MCP2551 (CAN)"}
    a.fill("#palq", "yokböyleparça")
    expect(a.locator("#pall")).to_contain_text("Bulunamadı")
    a.fill("#palq", "")
    a.set_viewport_size({"width": 1400, "height": 1900})  # the whole palette in one image: symbols are checked by eye
    a.evaluate("document.getElementById('pal').style.columnCount = 3; document.getElementById('p-draw').style.gridTemplateColumns = '640px 1fr'")
    a.locator("#pal").screenshot(path=f"{OUT}/palet.png")
    a.evaluate("document.getElementById('pal').style.columnCount = ''; document.getElementById('p-draw').style.gridTemplateColumns = ''")
    a.set_viewport_size({"width": 1400, "height": 850})
    assert a.locator("#pall [data-a]").count() > 55
    k1 = a.locator("#svg [data-i]").count()
    for key in ("opamp", "pnp", "bridge", "opto", "vreg", "led"):
        a.locator(f"#pal [data-a={key}]").click()
    a.locator("#pal [data-a='ULN2003']").click()
    expect(a.locator("#insp #i-pinsL")).to_have_value("1 IN1, 2 IN2, 3 IN3, 4 IN4, 5 IN5, 6 IN6, 7 IN7, 8 GND")
    expect(a.locator("#insp #i-pinsR")).to_have_value("16 OUT1, 15 OUT2, 14 OUT3, 13 OUT4, 12 OUT5, 11 OUT6, 10 OUT7, 9 COM")
    expect(b.locator("#svg [data-i]")).to_have_count(k1 + 7)  # the server accepted the new types
    a.screenshot(path=f"{OUT}/yeni-parcalar.png")
    for _ in range(7):
        a.click("#undo")
    expect(b.locator("#svg [data-i]")).to_have_count(k1)
    # orientation: the box rotates and mirrors too, four rotations bring it back; the other screen sees the same
    a.locator("#pal [data-a='Boş kutu']").click()
    box_id = a.eval_on_selector_all("#svg [data-i]", "e => e.at(-1).dataset.i")
    pin = lambda p, n: p.locator(f"[data-pin='{box_id}'][data-n='{n}']").bounding_box()
    first_pins = [pin(a, n) for n in "123"]
    assert first_pins[0]["x"] < first_pins[2]["x"] and abs(first_pins[0]["y"] - first_pins[2]["y"]) < 1
    a.keyboard.press("r")
    p1, p2, p3 = (pin(a, n) for n in "123")
    assert p1["y"] < p3["y"] and abs(p1["x"] - p3["x"]) < 1 and p1["x"] > p2["x"], (p1, p2, p3)
    a.keyboard.press("f")
    p1, p2, p3 = (pin(a, n) for n in "123")
    assert p1["y"] < p3["y"] and p1["x"] < p2["x"], (p1, p2, p3)
    a.wait_for_timeout(800)
    q1, q2, q3 = (pin(b, n) for n in "123")
    assert q1["y"] < q3["y"] and q1["x"] < q2["x"], (q1, q2, q3)
    a.screenshot(path=f"{OUT}/yon.png")
    a.get_by_role("button", name="Ayna", exact=True).click()
    for _ in range(3):
        a.get_by_role("button", name="Döndür", exact=True).click()
    assert [pin(a, n) for n in "123"] == first_pins
    a.locator("#pal [data-a=led]").click()
    led = a.eval_on_selector_all("#svg [data-i]", "e => e.at(-1).dataset.i")
    ak = lambda: [a.locator(f"[data-pin='{led}'][data-n='{n}']").bounding_box()["x"] for n in "AK"]
    assert ak()[0] < ak()[1]
    a.keyboard.press("f")
    assert ak()[0] > ak()[1]
    a.keyboard.press("Delete")
    # right-click menu: a pin is added (its name typed right away), moved to the opposite side, deleted
    a.locator(f"#svg [data-i='{box_id}'] rect").first.click(button="right")
    expect(a.locator("#cmenu")).to_be_visible()
    a.screenshot(path=f"{OUT}/sag-tik.png")
    a.get_by_role("menuitem", name="Sağ kenara pin ekle").click()
    expect(a.locator("#cmenu")).to_be_hidden()
    expect(a.locator("#yaz")).to_have_value("5")
    a.locator("#yaz").fill("CANH")
    a.keyboard.press("Enter")
    expect(b.locator(f"[data-pin='{box_id}'][data-n='CANH']")).to_have_count(1)
    expect(a.locator("#insp #i-pinsR")).to_have_value("3, 4, CANH")
    a.locator(f"[data-pin='{box_id}'][data-n='CANH']").click(button="right")
    a.get_by_role("menuitem", name="Pini karşı kenara taşı").click()
    expect(a.locator("#insp #i-pinsL")).to_have_value("1, 2, CANH")
    a.get_by_role("button", name="+ Sol pin").click()
    expect(a.locator("#yaz")).to_have_value("6")
    a.keyboard.press("Escape")
    expect(a.locator("#insp #i-pinsL")).to_have_value("1, 2, CANH, 6")
    a.locator(f"[data-pin='{box_id}'][data-n='CANH']").click(button="right")
    a.get_by_role("menuitem", name="Pini sil").click()
    expect(b.locator(f"[data-pin='{box_id}'][data-n='CANH']")).to_have_count(0)
    expect(b.locator(f"[data-pin='{box_id}']")).to_have_count(5)
    a.locator("#svg").click(button="right", position={"x": a.locator("#svg").bounding_box()["width"] - 40, "y": 40})
    expect(a.get_by_role("menuitem", name="Buraya boş kutu ekle")).to_be_visible()
    a.keyboard.press("Escape")
    expect(a.locator("#cmenu")).to_be_hidden()
    a.locator(f"#svg [data-i='{box_id}'] rect").first.click(button="right")
    a.get_by_role("menuitem", name="Sil").click()
    expect(b.locator("#svg [data-i]")).to_have_count(k1)
    # versions: the current state is saved, restored after a change; the other screen goes back too
    n0 = a.locator("#svg [data-i]").count()
    a.click("#bsur")
    expect(a.locator("#dlg .surumler")).to_contain_text("Henüz kaydedilmiş sürüm yok")
    a.locator("#dlg .surumkaydet input").fill("test öncesi")
    a.get_by_role("button", name="Şimdiki hâli kaydet").click()
    expect(a.locator("#dlg .surumler > div")).to_have_count(1)
    expect(a.locator("#dlg .surumler")).to_contain_text("test öncesi")
    a.get_by_role("button", name="Kapat").click()
    a.locator("#pal [data-a=lamp]").click()
    expect(b.locator("#svg [data-i]")).to_have_count(n0 + 1)
    a.click("#bsur")
    a.screenshot(path=f"{OUT}/surumler.png")
    a.get_by_role("button", name="Geri yükle").click()
    a.get_by_role("button", name="Emin misin?").click()
    for p in (a, b):
        expect(p.locator("#svg [data-i]")).to_have_count(n0)
    a.click("#bsur")
    expect(a.locator("#dlg .surumler > div")).to_have_count(2)
    expect(a.locator("#dlg .surumler")).to_contain_text("Geri yüklemeden önceki hâl")
    a.get_by_role("button", name="Kapat").click()
    # PDF: in print view only the drawing and its title remain
    a.evaluate("window.print = () => { window.__p = document.querySelector('#yazdir svg') ? document.getElementById('yazdir').className + '|' + document.querySelector('#yazdir header').textContent : 'boş' }")
    a.click("#pdf")
    assert a.evaluate("window.__p").split("|")[0] in ("yatay", "dikey") and "Ortak çizim" in a.evaluate("window.__p"), a.evaluate("window.__p")
    a.emulate_media(media="print")
    expect(a.locator("#app")).to_be_hidden()
    expect(a.locator("#yazdir svg")).to_be_visible()
    a.pdf(path=f"{OUT}/cizim.pdf", prefer_css_page_size=True)
    assert open(f"{OUT}/cizim.pdf", "rb").read().count(b"/Type /Page\n") + open(f"{OUT}/cizim.pdf", "rb").read().count(b"/Type /Page>") + open(f"{OUT}/cizim.pdf", "rb").read().count(b"/Type /Page ") <= 1  # fits on one page
    a.emulate_media(media="screen")
    a.evaluate("dispatchEvent(new Event('afterprint'))")
    expect(a.locator("#yazdir svg")).to_have_count(0)
    b.set_viewport_size({"width": 390, "height": 800})
    b.wait_for_timeout(300)
    b.screenshot(path=f"{OUT}/cizim-telefon.png")
    # editing on the phone: with the mode off you can only pan; once on, a part is added, selected, moved and reaches the other screen
    it = "#svg [data-i]"
    n = b.locator(it).count()
    expect(b.locator("#pal")).to_be_hidden()
    expect(b.locator("#svg [data-pin]")).to_have_count(0)
    b.click("#tedit")
    expect(b.locator("#pal")).to_be_visible()
    assert b.locator("#svg [data-pin]").count() > 0
    b.locator("#pal [data-a=lamp]").click()
    expect(b.locator(it)).to_have_count(n + 1)
    expect(a.locator(it)).to_have_count(n + 1)
    expect(b.locator("#insp")).to_be_visible()
    box = b.locator("#insp").bounding_box()
    assert box["x"] <= 1 and box["width"] >= 388 and box["y"] + box["height"] <= 801, box  # the bottom sheet fits on the screen
    b.screenshot(path=f"{OUT}/cizim-telefon-duzenle.png")
    b.locator("#insp button", has_text="Sil").first.click() if b.locator("#insp button", has_text="Sil").count() else b.keyboard.press("Delete")
    expect(a.locator(it)).to_have_count(n)
    b.click("#tedit")
    expect(b.locator("#pal")).to_be_hidden()
    expect(b.locator("#insp")).to_be_hidden()


with sync_playwright() as pw:
    br = pw.chromium.launch(args=["--no-sandbox", "--ignore-certificate-errors"])
    problems = []

    def page(token, **kw):
        cx = br.new_context(ignore_https_errors=True, locale="tr-TR", **kw)
        if token:
            cx.add_cookies([{"name": "__Host-oturum", "value": token, "url": URL, "secure": True, "httpOnly": True}])
        p = cx.new_page()
        p.set_default_timeout(8000)
        p.on("pageerror", lambda e: problems.append(str(e)))
        p.on("console", lambda m: problems.append(m.text) if "Content Security" in m.text else None)
        p.goto(URL)
        return p

    g = page(None)
    expect(g.locator("#girismsg")).to_contain_text("henüz ayarlanmadı")
    g.screenshot(path=f"{OUT}/giris.png")
    # without a Claude API key the app does not open: lock screen
    k = page(A)
    k.route("**/api/ayar", lambda r: r.fulfill(json={"google": True, "claude": "yok", "kilit": "Bu uygulama Claude API anahtarıyla çalışır."}))
    k.reload()
    expect(k.locator("#kilit")).to_contain_text("Claude API anahtarıyla çalışır")
    expect(k.locator("#app")).to_be_hidden()
    expect(k.locator("#giris")).to_be_hidden()
    k.screenshot(path=f"{OUT}/kilit.png")
    k.close()

    a, b = page(A, viewport={"width": 1400, "height": 850}), page(B, viewport={"width": 390, "height": 800})
    expect(a.locator("#stat")).to_have_text("Canlı bağlantı açık")
    expect(a.locator("#plist button")).to_have_count(2)
    expect(b.locator("#plist button")).to_have_count(0)
    expect(a.locator("#ask")).to_be_enabled()
    a.locator("#plist button", has_text="W124 Konfor").click()
    expect(a.locator("#msgs")).to_contain_text("Bildiklerimi panoya işledim")

    # grant membership: it appears by itself on the other screen
    a.click("#pset")
    a.locator(".per", has_text="Veli").get_by_role("button", name="Ekle").click()
    expect(b.locator("#plist button")).to_have_count(1)
    a.screenshot(path=f"{OUT}/uyeler.png")
    a.get_by_role("button", name="Kapat").click()
    b.locator("#plist button").click()

    # live chat, the author is shown, HTML is not rendered
    a.fill("#msg", BAD_HTML)
    a.keyboard.press("Enter")
    got = b.locator(".m", has_text="onerror")
    expect(got.locator(".who")).to_have_text("Ali Deneme")
    expect(got.locator("b")).to_have_text("kalın")
    assert b.locator("#msgs img").count() == 0 and "kirildi" not in b.title() + a.title()
    b.fill("#msg", "telefondan selam")
    b.click("#send")
    expect(a.locator(".m", has_text="telefondan selam")).to_have_count(1)
    expect(a.locator("#plist")).to_contain_text("Veli: telefondan selam")

    # a message is not lost on disconnect, it syncs on reconnect
    b.context.set_offline(True)
    b.fill("#msg", "çevrimdışı mesaj")
    b.click("#send")
    expect(b.locator(".m.err")).to_have_count(1)
    b.context.set_offline(False)
    b.get_by_role("button", name="Tekrar dene").click()
    expect(a.locator(".m", has_text="çevrimdışı mesaj")).to_have_count(1)
    expect(b.locator(".m", has_text="çevrimdışı mesaj")).to_have_count(1)
    a.screenshot(path=f"{OUT}/masaustu.png")
    b.screenshot(path=f"{OUT}/telefon.png")

    try:
        stage2(a, b)
        gaps(a, b)
        task_part_extras(a, b)
        drawing_extras(a, b)
        claude(a, b)
        stage4(a, b)
    except Exception:
        a.screenshot(path=f"{OUT}/hata-a.png")
        b.screenshot(path=f"{OUT}/hata-b.png")
        print("page errors:", problems)
        raise

    # new project and removing a member
    a.click("#newp")
    a.locator("#dlg input").first.fill("Deneme projesi")
    a.get_by_role("button", name="Kaydet").click()
    expect(a.locator("#pname")).to_have_text("Deneme projesi")
    # to delete it must be archived first
    a.click("#pset")
    expect(a.locator("#dlg .kir")).to_have_count(0)
    a.get_by_label("Arşive kaldır").check()
    a.get_by_role("button", name="Kaydet").click()
    a.click("#pset")
    a.locator("#dlg .kir").click()
    a.locator("#dlg .kir").click()
    expect(a.locator("#toast")).to_have_text("Proje silindi.")
    expect(a.locator("#plist button", has_text="Deneme projesi")).to_have_count(0)
    a.locator("#plist button", has_text="W124 Konfor").click()
    a.click("#pset")
    a.locator(".per", has_text="Veli").get_by_role("button", name="Çıkar").click()
    expect(b.locator("#plist button")).to_have_count(0)
    a.get_by_role("button", name="Kapat").click()

    # someone removed from the allowlist is dropped at once
    a.click("#people")
    a.get_by_role("button", name="Giriş kayıtları").click()
    expect(a.locator("#dlg .secim")).to_contain_text("Herkes")
    a.get_by_role("button", name="Kapat").click()
    a.click("#people")
    row = a.locator(".per", has_text="veli@x.com")
    row.get_by_role("button").click()
    row.get_by_role("button", name="Emin misin?").click()
    expect(b.locator("#giris")).to_be_visible()
    a.get_by_role("button", name="Kapat").click()
    a.click("#out")
    expect(a.locator("#giris")).to_be_visible()
    assert not problems, problems
    br.close()
print("browser test done")
