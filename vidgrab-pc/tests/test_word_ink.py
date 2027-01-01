from test_editor import app  # noqa: F401
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPainter

from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def ev(kind, pt, buttons=Qt.LeftButton):
    b = Qt.LeftButton if kind != QEvent.MouseMove else Qt.NoButton
    return QMouseEvent(kind, QPointF(*pt), QPointF(*pt), b, buttons if kind != QEvent.MouseButtonRelease else Qt.NoButton, Qt.NoModifier)


def drag(c, pts):
    c.mousePressEvent(ev(QEvent.MouseButtonPress, pts[0]))
    for q in pts[1:]:
        c.mouseMoveEvent(ev(QEvent.MouseMove, q))
    c.mouseReleaseEvent(ev(QEvent.MouseButtonRelease, pts[-1]))


def pen(p, kind="pen", color="#ff0000"):
    p.command.emit("pen", {"id": "pen1", "kind": kind, "color": color, "size": 2.0, "effect": None})


def origin(c):
    return c.page_left() + 100, c.page_top(0) + 100


def test_pen_draws_a_stroke_on_the_page(app):
    p, c = page(app)
    pen(p)
    x, y = origin(c)
    drag(c, [(x, y), (x + 30, y + 5), (x + 60, y + 20), (x + 90, y + 20)])
    s = c.strokes()
    assert len(s) == 1 and s[0]["page"] == 0 and len(s[0]["pts"]) >= 3 and s[0]["color"] == "#ff0000"
    w, h = c.page_px_at(1.0)
    img = QImage(int(w), int(h), QImage.Format_RGB32)
    img.fill(0xffffff)
    pt = QPainter(img)
    c.draw_text(pt, 0, 0, 0, 1.0)
    pt.end()
    px = s[0]["pts"][0]
    assert img.pixelColor(int(px[0]), int(px[1])).red() > 200 and img.pixelColor(int(px[0]), int(px[1])).green() < 80
    assert c.doc.toPlainText() == ""


def test_erasers_and_select_delete(app):
    p, c = page(app)
    pen(p)
    x, y = origin(c)
    drag(c, [(x, y), (x + 40, y), (x + 80, y)])
    drag(c, [(x, y + 60), (x + 40, y + 60), (x + 80, y + 60)])
    p.command.emit("tool", "eraser_stroke")
    drag(c, [(x + 40, y - 3), (x + 40, y + 3)])
    assert len(c.strokes()) == 1
    p.command.emit("tool", "eraser_point")
    drag(c, [(x + 40, y + 57), (x + 40, y + 63)])
    assert len(c.strokes()) == 2                      # cut in two
    p.command.emit("tool", "select")
    c.mousePressEvent(ev(QEvent.MouseButtonPress, (x + 5, y + 60)))
    c.mouseReleaseEvent(ev(QEvent.MouseButtonRelease, (x + 5, y + 60)))
    assert c.ink_sel
    c.delete_selected_ink()
    assert len(c.strokes()) == 1


def test_ink_to_shape_makes_a_clean_rectangle_and_line(app):
    from vidgrab.word_ink import to_shape
    rough = [(0, 0), (30, 2), (60, -1), (100, 1), (101, 30), (99, 60), (100, 100), (60, 101), (30, 99), (0, 100), (1, 60), (-1, 30), (0, 2)]
    shp = to_shape(rough)
    assert shp == [(-1, -1), (101, -1), (101, 101), (-1, 101), (-1, -1)]
    line = to_shape([(0, 0), (10, 1), (20, 0), (30, 1), (40, 0), (50, 1), (100, 0)])
    assert line == [(0, 0), (100, 0)]
    assert to_shape([(0, 0), (1, 1)]) is None


def test_ink_saved_in_docx_and_replay_and_paper(app, tmp_path):
    from vidgrab import docread, docwrite
    p, c = page(app)
    pen(p, "highlighter", "#ffe14d")
    x, y = origin(c)
    drag(c, [(x, y), (x + 40, y), (x + 80, y)])
    out = tmp_path / "i.docx"
    docwrite.write_docx(c.to_model("t"), str(out))
    back = docread.read_document(str(out))
    assert back.page["ink"][0]["kind"] == "highlighter"
    c.set_model(back)
    assert len(c.strokes()) == 1
    p.command.emit("page_lines", "college")
    assert c.meta["page_extra"]["lines"] == "college"
    p.command.emit("ink_replay", None)
    assert c.replay_n == 0
    c._replay_step()
    assert c.replay_n is None
