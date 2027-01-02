from PySide6.QtGui import QTextFormat
from test_editor import app  # noqa: F401
from PySide6.QtTest import QTest

from vidgrab.docmodel import Doc, para
from vidgrab.word_frame import WordEditorPage
from vidgrab.word_layout_actions import PageSetupDialog, size_name


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    app.processEvents()
    p.canvas.setFocus()
    return p, p.canvas


def test_margins_size_and_orientation(app):
    p, c = page(app)
    p.command.emit("margins", dict(top=1.27, bottom=1.27, left=1.27, right=1.27, mirrored=False))
    assert c.margins_cm == (1.27, 1.27, 1.27, 1.27) and p.hruler.margin == (1.27, 1.27)
    p.command.emit("paper_size", dict(name="Letter", w=21.59, h=27.94))
    assert abs(c.size_cm[0] - 21.59) < 0.01 and p.layout_tab.size_actions["Letter"].isChecked()
    p.command.emit("orientation", "landscape")
    assert c.size_cm[0] > c.size_cm[1]
    assert c.size_cm[0] > c.size_cm[1]
    p.command.emit("paper_size", dict(name="A4", w=21.0, h=29.7))
    assert c.size_cm[0] > c.size_cm[1] and abs(c.size_cm[0] - 29.7) < 0.01          # landscape stays landscape
    p.command.emit("orientation", "portrait")
    assert c.size_cm[0] < c.size_cm[1]
    m = c.to_model()
    assert abs(m.page["w"] - 21.0 / 2.54 * 72) < 1 and abs(m.page["ml"] - 1.27 / 2.54 * 72) < 1


def test_fewer_margins_mean_fewer_pages(app):
    p, c = page(app)
    d = Doc(blocks=[para("P%d " % i + "lorem ipsum " * 40) for i in range(40)])
    d.page = {}
    c.set_model(d)
    n1 = len(c.starts())
    p.command.emit("margins", dict(top=1.0, bottom=1.0, left=1.0, right=1.0, mirrored=False))
    assert len(c.starts()) < n1


def test_indent_and_spacing_boxes_change_the_paragraph(app):
    p, c = page(app)
    QTest.keyClicks(c, "hello")
    p.command.emit("indent_left", 1.0)
    p.command.emit("space_after", 12.0)
    left, right, before, after = c.para_spacing_state()
    assert abs(left - 1.0) < 0.01 and abs(after - 12.0) < 0.01
    assert abs(p.layout_tab.spins["indent_left"].value() - 1.0) < 0.01
    m = c.to_model()
    assert abs(m.blocks[0].fmt["after"] - 12.0) < 0.2 and abs(m.blocks[0].fmt["left"] - 28.35) < 0.5


def test_breaks_and_unbuilt_ones(app):
    p, c = page(app)
    QTest.keyClicks(c, "a")
    p.command.emit("break", "page")
    assert len(c.starts()) == 2
    p.command.emit("columns", "two")
    assert c.ncols() == 2
    p.command.emit("columns", "left")                 # unequal columns are not built
    assert c.ncols() == 2
    p.command.emit("break", "column")                 # now a real column break
    assert any(c.doc.findBlockByNumber(i).blockFormat().hasProperty(QTextFormat.UserProperty + 44) for i in range(c.doc.blockCount()))


def test_page_setup_dialog_values_and_names(app):
    d = PageSetupDialog(None, (21.0, 29.7), (2.0, 2.5, 3.0, 3.5))
    assert d.paper.currentText() == "A4"
    d.landscape.setChecked(True)
    d.m["left"].setValue(1.5)
    size, margins = d.values()
    assert size == (29.7, 21.0) and margins == (1.5, 2.5, 3.0, 3.5)
    assert size_name(29.7, 21.0) == "A4" and size_name(10.0, 10.0) == ""
