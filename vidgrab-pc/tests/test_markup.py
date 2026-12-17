import io
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest

from vidgrab import pdfmarkup as pm
from vidgrab.media import MediaError


def make(tmp_path, rotation=0, form=False):
    d = pymupdf.open()
    d.new_page()
    d.new_page().insert_text((72, 100), "Second page", fontsize=20)
    p = d[0]
    p.insert_text((72, 100), "Hello world test", fontsize=20)
    if rotation:
        p.set_rotation(rotation)
    if form:
        for k, (typ, name, val) in enumerate([(pymupdf.PDF_WIDGET_TYPE_TEXT, "Name", ""),
                                              (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, "Agree", False),
                                              (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, "Colour", "Red")]):
            w = pymupdf.Widget()
            w.field_type, w.field_name, w.field_value = typ, name, val
            w.rect = pymupdf.Rect(72, 150 + 40 * k, 250, 175 + 40 * k)
            if typ == pymupdf.PDF_WIDGET_TYPE_COMBOBOX:
                w.choice_values = ["Red", "Green", "Blue"]
            p.add_widget(w)
    return d.tobytes()


class A:
    def __init__(self, a):
        self.type, self.rect, self.info, self.vertices = a.type, pymupdf.Rect(a.rect), a.info, a.vertices


def annots(data, page=0):
    d = pymupdf.open("pdf", data)
    return [A(a) for a in d[page].annots()]


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_highlight_lands_on_the_word_whatever_the_rotation(tmp_path, rotation):
    data = make(tmp_path, rotation)
    d = pymupdf.open("pdf", data)
    pg = d[0]
    word = pg.get_text("words")[0]
    shown = pymupdf.Rect(word[:4]) * pg.rotation_matrix           # where the viewer shows it
    out = pm.apply_marks(data, [{"t": "highlight", "page": 0, "rects": [list(shown)], "color": "#FFEB3B", "note": "n"}])
    a = annots(out)[0]
    assert a.type[1] == "Highlight"
    xs = [v[0] for v in a.vertices]
    ys = [v[1] for v in a.vertices]
    assert abs(min(xs) - word[0]) < 1 and abs(min(ys) - word[1]) < 1 and abs(max(xs) - word[2]) < 1 and abs(max(ys) - word[3]) < 1
    assert a.info["content"] == "n"


def test_every_kind_of_mark(tmp_path):
    data = make(tmp_path)
    png = io.BytesIO()
    from PIL import Image
    Image.new("RGBA", (60, 30), (0, 0, 0, 255)).save(png, "PNG")
    marks = [
        {"t": "underline", "page": 0, "rects": [[72, 80, 140, 105]], "color": "#2196F3"},
        {"t": "strike", "page": 0, "rects": [[72, 80, 140, 105]], "color": "#F44336"},
        {"t": "squiggly", "page": 0, "rects": [[72, 80, 140, 105]], "color": "#F44336"},
        {"t": "rect", "page": 0, "rect": [50, 200, 150, 260], "color": "#E53935", "fill": "", "width": 3},
        {"t": "ellipse", "page": 0, "rect": [50, 280, 150, 340], "color": "#E53935", "fill": "#FFEB3B"},
        {"t": "line", "page": 0, "p1": [10, 10], "p2": [100, 50], "color": "#000000"},
        {"t": "arrow", "page": 0, "p1": [10, 10], "p2": [100, 90], "color": "#000000"},
        {"t": "ink", "page": 0, "strokes": [[[200, 200], [220, 230], [260, 210]]], "color": "#43A047", "width": 3},
        {"t": "text", "page": 0, "rect": [200, 300, 400, 340], "text": "A typed note", "color": "#000000", "size": 12},
        {"t": "stamp", "page": 1, "rect": [100, 100, 300, 150], "text": "APPROVED", "color": "#2E7D32"},
        {"t": "note", "page": 1, "pos": [50, 50], "text": "remember", "color": "#FFEB3B"},
        {"t": "image", "page": 1, "rect": [100, 300, 200, 350], "png": png.getvalue()},
    ]
    out = pm.apply_marks(data, marks, tmp_path / "o.pdf")
    assert (tmp_path / "o.pdf").read_bytes() == out and not (tmp_path / "o.pdf.part").exists()
    kinds = sorted(a.type[1] for a in annots(out))
    assert kinds == ["Circle", "FreeText", "Ink", "Line", "Line", "Square", "Squiggly", "StrikeOut", "Underline"]
    assert sorted(a.type[1] for a in annots(out, 1)) == ["FreeText", "Square", "Text"]
    assert pymupdf.open("pdf", out)[1].get_images()
    assert "APPROVED" in pymupdf.open("pdf", out)[1].get_text()
    # the file still renders
    assert pymupdf.open("pdf", out)[0].get_pixmap().width > 0


def test_amharic_text_is_drawn_as_content(tmp_path):
    data = make(tmp_path)
    out = pm.apply_marks(data, [{"t": "text", "page": 0, "rect": [72, 200, 400, 260], "text": "ሰላም ኢትዮጵያ", "size": 16}])
    assert "ሰላም" in pymupdf.open("pdf", out)[0].get_text()


def test_flatten_makes_marks_permanent(tmp_path):
    data = make(tmp_path)
    out = pm.apply_marks(data, [{"t": "rect", "page": 0, "rect": [50, 200, 150, 260]}], flatten=True)
    assert not annots(out)


def test_bad_marks(tmp_path):
    data = make(tmp_path)
    with pytest.raises(MediaError):
        pm.apply_marks(data, [{"t": "rect", "page": 9, "rect": [0, 0, 5, 5]}])
    with pytest.raises(MediaError):
        pm.apply_marks(data, [{"t": "wibble", "page": 0}])
    with pytest.raises(MediaError):
        pm.apply_marks(b"not a pdf", [])


def test_form_fields_list_fill_flatten(tmp_path):
    data = make(tmp_path, form=True)
    fields = pm.list_fields(data)
    assert {f["name"]: f["kind"] for f in fields} == {"Name": "text", "Agree": "checkbox", "Colour": "choice"}
    byname = {f["name"]: f for f in fields}
    assert byname["Colour"]["choices"] == ["Red", "Green", "Blue"]
    out = pm.fill_fields(data, {byname["Name"]["id"]: "Abebe", byname["Agree"]["id"]: True, byname["Colour"]["id"]: "Blue"})
    again = {f["name"]: f["value"] for f in pm.list_fields(out)}
    assert again["Name"] == "Abebe" and again["Agree"] is True and again["Colour"] == "Blue"
    again_ids = {f["name"]: f["id"] for f in pm.list_fields(out)}      # ids belong to the bytes they were listed from
    off = pm.fill_fields(out, {again_ids["Agree"]: False})
    assert {f["name"]: f["value"] for f in pm.list_fields(off)}["Agree"] is False
    flat = pm.fill_fields(out, {}, flatten=True)
    assert not pm.list_fields(flat) and "Abebe" in pymupdf.open("pdf", flat)[0].get_text()
    assert not pm.has_fields(make(tmp_path))


def test_embed_reader_notes(tmp_path):
    from vidgrab.reader_notes import Annotation
    data = make(tmp_path)
    notes = [Annotation("1", 0, "Hello", [[72, 78, 117, 106]], "Yellow", "check this", kind="highlight"),
             Annotation("2", 1, "Second", [[72, 78, 120, 106]], "Pink", "", kind="underline"),
             Annotation("3", 0, "word", [[72, 78, 117, 106]], "Blue", "a sticky", kind="sticky")]
    out = pm.embed_notes(data, notes)
    assert pm.count_annotations(out) == 3


# ---------------------------------------------------------------- the window
@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def drag(view, a, b, steps=6):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    vp = view.viewport()
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, a)
    for k in range(1, steps + 1):
        p = QPoint(a.x() + (b.x() - a.x()) * k // steps, a.y() + (b.y() - a.y()) * k // steps)
        QTest.mouseMove(vp, p)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, b)


def test_window_draw_undo_save(app, tmp_path, monkeypatch):
    from PySide6.QtCore import QPoint
    from vidgrab.pdfmarkup_gui import MarkupPage
    from PySide6.QtWidgets import QInputDialog
    path = tmp_path / "in.pdf"
    path.write_bytes(make(tmp_path))
    pg = MarkupPage(None)
    pg.resize(1000, 700)
    pg.show()
    app.processEvents()
    pg._opened(str(path), path.read_bytes())
    pg.view.set_zoom(1.0)
    app.processEvents()
    v = pg.view
    p0 = v.page_rect(0)
    S = lambda x, y: QPoint(int(p0.x() + x * v.zoom), int(p0.y() + y * v.zoom))  # noqa: E731
    pg.set_tool("highlight")
    drag(v, S(73, 90), S(130, 90))
    assert len(v.marks) == 1 and v.marks[0]["t"] == "highlight" and v.marks[0]["rects"]
    pg.set_tool("rect")
    drag(v, S(50, 200), S(150, 260))
    pg.set_tool("pen")
    drag(v, S(200, 200), S(260, 240))
    pg.set_tool("arrow")
    drag(v, S(300, 300), S(380, 360))
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("typed text", True)))
    pg.set_tool("text")
    drag(v, S(200, 400), S(400, 450))
    pg.set_tool("note")
    drag(v, S(300, 100), S(300, 100), 1)
    pg.set_tool("stamp")
    drag(v, S(100, 500), S(100, 500), 1)
    kinds = [m["t"] for m in v.marks]
    assert kinds == ["highlight", "rect", "ink", "arrow", "text", "note", "stamp"]
    pg.do_undo()
    assert len(v.marks) == 6
    pg.do_redo()
    assert len(v.marks) == 7
    # select + move + delete
    pg.set_tool("select")
    drag(v, S(100, 230), S(120, 250))
    moved = [m for m in v.marks if m["t"] == "rect"][0]
    assert moved["rect"][0] == pytest.approx(70, abs=1.5)
    v.selected = moved
    v.delete_selected()
    assert len(v.marks) == 6
    pg.view.set_zoom(0.6)
    dest = tmp_path / "out.pdf"
    pg.save_to(str(dest))
    import time
    t = time.time()
    while pg.worker and time.time() - t < 20:
        app.processEvents()
        time.sleep(0.02)
    out = dest.read_bytes()
    assert sorted(a.type[1] for a in annots(out)) == ["FreeText", "FreeText", "Highlight", "Ink", "Line", "Square", "Text"] or \
        sorted(a.type[1] for a in annots(out)) == ["FreeText", "FreeText", "Highlight", "Ink", "Line", "Text", "Square"]
    v.grab().save(str(tmp_path / "shot.png"))


def test_window_signature_and_form(app, tmp_path):
    from PySide6.QtCore import QPointF
    from vidgrab.pdfmarkup_gui import Canvas, MarkupPage, picture_png
    c = Canvas()
    c.resize(480, 170)
    assert c.to_png() is None
    c.strokes = [[QPointF(20, 100), QPointF(80, 60), QPointF(140, 110)]]
    png = c.to_png()
    assert png[:4] == b"\x89PNG"
    from PIL import Image
    im = Image.new("RGB", (80, 40), "white")
    im.paste((0, 0, 120), (10, 10, 40, 30))
    f = tmp_path / "sig.jpg"
    im.save(f)
    out = Image.open(io.BytesIO(picture_png(f)))
    assert out.mode == "RGBA" and out.size[0] < 80                  # trimmed, background cleared
    path = tmp_path / "form.pdf"
    path.write_bytes(make(tmp_path, form=True))
    pg = MarkupPage(None)
    pg._opened(str(path), path.read_bytes())
    pg.view.image_png = png
    pg.view.tool = "image"
    fields = pm.list_fields(pg.data)
    pg.data = pm.fill_fields(pg.data, {fields[0]["id"]: "Abebe"})
    pg.view.set_pdf(pg.data, keep_position=True)
    assert {x["name"]: x["value"] for x in pm.list_fields(pg.data)}["Name"] == "Abebe"
