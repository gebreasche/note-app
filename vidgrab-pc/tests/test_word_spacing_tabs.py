from PySide6.QtGui import QTextBlockFormat
from test_editor import app  # noqa: F401
from vidgrab import docread, docwrite
from vidgrab.word_dialogs import ParagraphDialog, TabsDialog
from vidgrab.word_frame import WordEditorPage


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    return p


def now(**kw):
    d = {"align": "left", "left": 0.0, "right": 0.0, "first": 0.0, "before": 0.0, "after": 6.0, "line": 1.0}
    d.update(kw)
    return d


def test_dialog_values_for_exact_and_at_least(app):
    d = ParagraphDialog(None, now(line_kind="exact", line_pt=18.0))
    v = d.values()
    assert v["line_kind"] == "exact" and v["line_pt"] == 18.0
    d.line.setCurrentIndex(4)
    d.at.setValue(20)
    v = d.values()
    assert v["line_kind"] == "atleast" and v["line_pt"] == 20
    d.line.setCurrentIndex(2)
    assert d.values()["line_kind"] == "multiple" and d.values()["line"] == 2.0


def test_tabs_dialog_set_and_clear(app):
    d = TabsDialog(None, [])
    d.pos.setValue(5.0)
    d.align.setCurrentIndex(2)
    d.leader.setCurrentIndex(1)
    d._set()
    d.pos.setValue(2.0)
    d.align.setCurrentIndex(0)
    d.leader.setCurrentIndex(0)
    d._set()
    s = d.stops()
    assert len(s) == 2 and s[0][1:] == ("left", "") and s[1][1:] == ("right", "dot")
    d.list.setCurrentRow(0)
    d._clear()
    assert len(d.stops()) == 1
    d._clear_all()
    assert d.stops() == []


def test_applied_and_saved(app, tmp_path):
    p = page(app)
    c = p.canvas
    c.clear()
    c.cur.insertText("a\tb")

    class D:
        def __init__(self, *a):
            pass

        def exec(self):
            return 1

        def values(self):
            return {"align": "left", "left": 0.0, "right": 0.0, "first": 0.0, "before": 0.0, "after": 6.0, "line": 1.0,
                    "line_kind": "atleast", "line_pt": 24.0, "tabs": [(113.4, "right", "dot")]}
    import vidgrab.word_dialogs as wd
    old = wd.ParagraphDialog
    wd.ParagraphDialog = D
    try:
        c._paragraph_dialog()
    finally:
        wd.ParagraphDialog = old
    bf = c.cur.blockFormat()
    assert bf.lineHeightType() == QTextBlockFormat.LineHeightTypes.MinimumHeight.value
    assert len(bf.tabPositions()) == 1
    f = tmp_path / "t.docx"
    docwrite.write_docx(c.to_model("t"), str(f))
    back = docread.read_document(str(f))
    para = next(b for b in back.blocks if getattr(b, "text", "").startswith("a"))
    assert para.fmt.get("atleast") == 24.0 and para.fmt["tabs"][0] == (113.4, "right", "dot")


def test_leader_is_painted(app):
    import json
    from PySide6.QtGui import QImage, QPainter, QColor
    from PySide6.QtGui import QTextCharFormat  # noqa: F401
    from vidgrab.editor_bridge import REFFMT, tab_stop
    p = page(app)
    c = p.canvas
    c.clear()
    c.cur.insertText("Chapter\t7")

    def cnt():
        img = QImage(800, 1200, QImage.Format_RGB32)
        img.fill(QColor("white"))
        q = QPainter(img)
        c.draw_text(q, 0, 0, 0, 1.0, True)
        q.end()
        dark = 0
        for yy in range(0, 200):
            for xx in range(60, 500):
                if img.pixelColor(xx, yy).red() < 100:
                    dark += 1
        return dark
    before = cnt()
    bf = c.cur.blockFormat()
    bf.setProperty(REFFMT, json.dumps({"tabs": [[300.0, "right", "dot"]]}))
    bf.setTabPositions([tab_stop((300.0, "right", "dot"))])
    c.cur.setBlockFormat(bf)
    c._fit()
    assert cnt() > before + 20
