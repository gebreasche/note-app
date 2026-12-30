from test_editor import app  # noqa: F401
from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QPainter

from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def fill(c, n=60):
    for i in range(n):
        c.type_text(f"Line number {i} of the text")
        c.enter()


def test_two_columns_fill_left_then_right(app):
    p, c = page(app)
    fill(c, 60)
    one = c.npages()
    p.command.emit("columns", "two")
    assert c.ncols() == 2
    assert c.text_width() < c.full_width() / 2
    assert c.npages() < one or one == 1
    s = c.starts()
    assert len(s) >= 2
    # the first line of the second column sits at the top of the page, right of the first column
    first_of_col2 = c.to_view(0, s[1])
    first_of_col1 = c.to_view(0, 0)
    assert abs(first_of_col2.y() - first_of_col1.y()) < 1 and first_of_col2.x() > first_of_col1.x() + c.text_width() * c.zoom


def test_click_in_second_column_hits_its_text(app):
    p, c = page(app)
    fill(c, 60)
    p.command.emit("columns", "two")
    s = c.starts()
    pt = c.to_view(5, s[1] + 5)
    pos = c.pos_at(QPointF(pt.x() + 2, pt.y() + 2))
    assert c.doc.findBlock(pos).blockNumber() >= 20 or pos >= c.doc.findBlock(0).position() + 100
    assert c.to_view(*[c.cursor_rect(c.cur).left(), 0]).x() > 0


def test_page_break_skips_to_next_page_in_columns(app):
    p, c = page(app)
    p.command.emit("columns", "two")
    c.type_text("before")
    p.command.emit("break", "page")
    c.type_text("after")
    assert c.npages() == 2


def test_columns_saved_and_read_back(app, tmp_path):
    from vidgrab import docread, docwrite
    p, c = page(app)
    fill(c, 5)
    c.set_columns(3, 20.0, True)
    out = tmp_path / "c.docx"
    docwrite.write_docx(c.to_model("t"), str(out))
    back = docread.read_document(str(out))
    assert back.page.get("cols") == 3 and back.page.get("colgap") == 20.0 and back.page.get("colline")
    c.set_columns(1)
    c.set_model(back)
    assert c.ncols() == 3


def test_columns_draw_text_in_both_halves(app):
    p, c = page(app)
    fill(c, 80)
    p.command.emit("columns", "two")
    w, h = c.page_px_at(1.0)
    img = QImage(int(w), int(h), QImage.Format_RGB32)
    img.fill(0xffffff)
    pt = QPainter(img)
    c.draw_text(pt, 0, 0, 0, 1.0, bare=True)
    pt.end()

    def dark(x0, x1):
        return any(img.pixelColor(x, y).lightness() < 120 for x in range(int(x0), int(x1), 2) for y in range(100, 400, 3))
    assert dark(w * 0.12, w * 0.45) and dark(w * 0.55, w * 0.88)
