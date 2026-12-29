from test_editor import app  # noqa: F401
from PySide6.QtGui import QImage, QPainter

from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def fam(c, pos):
    cur = c.cur.__class__(c.doc)
    cur.setPosition(pos + 1)
    return cur.charFormat().font().family()


def test_fonts_apply_to_headings_and_body(app):
    p, c = page(app)
    p.command.emit("style", "h1")
    c.type_text("Head")
    c.enter()
    c.type_text("Body text")
    p.command.emit("fonts", dict(name="X", heading="Arial", body="Georgia"))
    assert fam(c, 0) == "Arial" and fam(c, 6) == "Georgia"


def test_paragraph_spacing_and_colors(app):
    p, c = page(app)
    c.type_text("one")
    p.command.emit("paragraph_spacing", "Double")
    assert abs(c.doc.begin().blockFormat().lineHeight() - 200) < 1
    p.command.emit("style", "h1")
    p.command.emit("colors", "Green")
    cur = c.cur.__class__(c.doc)
    cur.setPosition(1)
    assert cur.charFormat().foreground().color().name() == "#549e39"


def test_background_watermark_and_border_draw(app):
    p, c = page(app)
    c.type_text("x")
    p.command.emit("page_color", "#ffeeaa")
    p.command.emit("watermark", ("DRAFT", "diagonal"))
    c.meta["page_extra"]["pgbdr"] = "#112233"
    img = QImage(800, 1100, QImage.Format_RGB32)
    img.fill(0)
    pt = QPainter(img)
    c.draw_text(pt, 0, 0, 0, 1.0)
    pt.end()
    assert img.pixelColor(5, 5).name() == "#ffeeaa"
    p.command.emit("watermark", None)
    assert "wm" not in c.meta["page_extra"]


def test_page_border_saved_to_docx(app, tmp_path):
    from vidgrab import docread, docwrite
    p, c = page(app)
    c.type_text("x")
    c.meta.setdefault("page_extra", {}).update(pgbdr="#112233", pgbdr_w=1.5, bg="#ffeeaa", wm=["DRAFT", "diagonal"])
    m = c.to_model("t")
    out = tmp_path / "a.docx"
    docwrite.write_docx(m, str(out))
    back = docread.read_document(str(out))
    assert back.page.get("pgbdr") == "#112233" and back.page.get("pgbdr_w") == 1.5
    assert back.page.get("bg") == "#ffeeaa" and back.page.get("wm") == ["DRAFT", "diagonal"]
    import zipfile
    z = zipfile.ZipFile(out)
    assert b"displayBackgroundShape" in z.read("word/settings.xml") and b"PowerPlusWaterMarkObject" in z.read("word/header1.xml")
    c.set_model(back)
    assert c.meta["page_extra"]["bg"] == "#ffeeaa" and c.meta["page_extra"]["wm"][0] == "DRAFT"
    assert not c.doc.toPlainText().strip() or "DRAFT" not in c.doc.toPlainText()
