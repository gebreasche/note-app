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


def test_navigation_headings_pages_results(app):
    p, c = page(app)
    p.command.emit("style", "h1")
    c.type_text("Chapter One")
    c.enter()
    c.type_text("some body text about apples")
    c.enter()
    p.command.emit("style", "h2")
    c.type_text("Section")
    p.show_navigation(True)
    nav = p.nav_pane
    nav.refresh()
    assert [nav.list.item(i).text().strip() for i in range(nav.list.count())] == ["Chapter One", "Section"]
    assert nav.list.item(1).text().startswith("    ")
    nav.list.itemClicked.emit(nav.list.item(1))
    assert c.cur.position() == c.doc.findBlock(c.cur.position()).position()
    assert c.doc.findBlock(c.cur.position()).text() == "Section"
    nav.search.setText("apples")
    assert nav.list.count() == 1 and "apples" in nav.list.item(0).text()
    nav.list.itemClicked.emit(nav.list.item(0))
    assert c.cur.selectedText() == "apples"
    nav.show_mode("pages")
    assert nav.list.item(0).text().startswith("Page 1")


def test_gridlines_are_drawn(app):
    p, c = page(app)
    c.type_text("x")
    w, h = c.page_px_at(1.0)

    def grab():
        img = QImage(int(w), int(h), QImage.Format_RGB32)
        img.fill(0xffffff)
        pt = QPainter(img)
        c.draw_text(pt, 0, 0, 0, 1.0)
        pt.end()
        return img
    p.command.emit("gridlines", True)
    img = grab()
    assert img.pixelColor(48, 300) != img.pixelColor(47, 300) or img.pixelColor(300, 48) != img.pixelColor(300, 47)
    p.command.emit("gridlines", False)
    assert grab().pixelColor(48, 600).name() == "#ffffff"
