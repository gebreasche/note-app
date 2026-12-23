"""Equations, shapes, charts and the split view."""
import zipfile

from PySide6.QtGui import QTextCursor

from vidgrab import docread, docwrite, editor_bridge as eb, editor_objects as eo
from vidgrab.docmodel import Doc, Para, Run
from vidgrab.editor_gui import EditorPage

from test_editor import app          # noqa: F401

CHART = {"type": "Column", "title": "Sales", "cats": ["A", "B"], "series": [{"name": "2026", "values": [3, 5]}]}


def test_each_object_draws_and_keeps_its_description(app):
    for kind, spec in (("equation", {"tex": r"\frac{a}{b}+\sqrt{x}"}), ("shape", {"shape": "Star", "text": "Hi"}), ("chart", CHART),
                       ("chart", {**CHART, "type": "Pie"}), ("chart", {**CHART, "type": "Line"}), ("chart", {**CHART, "type": "Bar"})):
        im = eo.make_object(kind, spec)
        assert im.data[:4] == b"\x89PNG" and im.width > 10 and im.height > 10
        got = eo.unpack(im.alt)
        assert got and got[0] == kind and got[1].get("tex", got[1].get("shape", got[1].get("type"))) is not None
    assert eo.unpack("A photo of a cat") is None


def test_bad_formula_and_empty_chart_are_reported(app):
    for fn, spec in ((eo.render_equation, {"tex": r"\frac{a"}), (eo.render_equation, {"tex": ""}), (eo.render_chart, {"cats": [], "series": []})):
        try:
            fn(spec)
        except ValueError as e:
            assert str(e)
        else:
            raise AssertionError("expected an error")


def test_every_shape_draws(app):
    for name in eo.SHAPES:
        data, w, h = eo.render_shape({"shape": name, "w": 120, "h": 80})
        assert data[:4] == b"\x89PNG" and (w, h) == (120, 80)


def test_object_survives_save_and_reopen_and_can_be_edited(app, tmp_path):
    pg = EditorPage(None)
    pg._load(Doc(blocks=[Para([Run("Before")])]), "")
    c = pg.edit.textCursor()
    c.movePosition(QTextCursor.End)
    eb.insert_image(pg.edit.document(), pg.images, c, eo.make_object("chart", CHART))
    path = str(tmp_path / "o.docx")
    docwrite.write_docx(pg.current_doc(), path)
    xml = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert "vgobj" in xml
    back = docread.read_any(path)
    im = [b for b in back.blocks if b.__class__.__name__ == "Image"][0]
    assert eo.unpack(im.alt)[0] == "chart"
    assert abs(im.width - eo.make_object("chart", CHART).width) <= 2           # same size on the page after reopening
    pg2 = EditorPage(None)
    pg2._load(back, path)
    hit = pg2.object_at(pg2.edit.document().characterCount() - 2)
    assert hit is not None and hit[1] == "chart" and hit[2]["title"] == "Sales"


def test_split_view_shares_the_document(app):
    pg = EditorPage(None)
    pg._load(Doc(blocks=[Para([Run("Hello")])]), "")
    pg.set_split(True)
    assert pg.edit2 is not None and pg.edit2.document() is pg.edit.document()
    c = pg.edit2.textCursor()
    c.movePosition(QTextCursor.End)
    c.insertText(" world")
    assert pg.edit.document().toPlainText() == "Hello world"
    pg.set_split(False)
    assert pg.edit2 is None and pg.edit.document().toPlainText() == "Hello world"
    pg.set_split(True)
    pg._load(Doc(blocks=[Para([Run("New")])]), "")              # opening another file keeps the split on the new document
    assert pg.edit2 is not None and pg.edit2.document() is pg.edit.document()
