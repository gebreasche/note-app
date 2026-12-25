"""Table header rows that repeat at the top of every page: model, DOCX/ODT round trip, page view."""
from PySide6.QtCore import QSizeF

from test_editor import app          # noqa: F401
from vidgrab import editor_bridge as eb
from vidgrab.docmodel import Cell, Doc, Para, Run, Table
from vidgrab.docread import read_document
from vidgrab.editor_pages import PageGeometry, collect_heads, paginate


def _table(n=90, head=1):
    rows = [[Cell([Para([Run("Name")])], 1, True), Cell([Para([Run("Value")])], 1, True)]]
    rows += [[Cell([Para([Run(f"row {i}")])]), Cell([Para([Run(f"v{i}")])])] for i in range(n)]
    return Table(rows, head=head)


def _doc(head=1, n=90):
    return Doc(blocks=[Para([Run("Intro")]), _table(n, head), Para([Run("End")])])


def _first_table(doc):
    return next(b for b in doc.blocks if isinstance(b, Table))


def test_docx_round_trip(tmp_path):
    from vidgrab.docwrite import write_docx
    out = tmp_path / "t.docx"
    write_docx(_doc(2), str(out))
    assert _first_table(read_document(str(out))).head == 2
    write_docx(_doc(0), str(out))
    assert _first_table(read_document(str(out))).head == 0


def test_odt_round_trip(tmp_path):
    from vidgrab.docwrite import write_odt
    out = tmp_path / "t.odt"
    write_odt(_doc(1), str(out))
    assert _first_table(read_document(str(out))).head == 1


def test_qt_round_trip(app):
    q, _ = eb.doc_to_qt(_doc(1))
    assert eb.qt_to_doc(q, {}).blocks and _first_table(eb.qt_to_doc(q, {})).head == 1


def _laid(doc):
    q, _ = eb.doc_to_qt(doc)
    g = PageGeometry({})
    q.setDocumentMargin(0)
    q.setPageSize(QSizeF(g.tw, -1))
    q.documentLayout().documentSize()
    return q, g


def test_pages_after_the_first_reserve_room_for_the_header(app):
    q, g = _laid(_doc(1))
    heads = []
    starts, _ = paginate(q, g.th, (), heads)
    assert len(starts) >= 3 and len(heads) == len(starts)
    assert heads[0] is None
    assert all(h and 10 < h[0] < 80 for h in heads[1:-0 or None] if h)
    assert heads[1] is not None
    # a page with a repeated header holds less body than a plain one
    plain, _g = _laid(_doc(0))
    s2, _ = paginate(plain, g.th, ())
    assert len(starts) >= len(s2)
    assert (starts[2] - starts[1]) < (s2[2] - s2[1])


def test_header_never_left_alone_at_the_foot(app):
    q, g = _laid(_doc(1, 60))
    (top, end, bottom, inset), = collect_heads(q)
    starts, _ = paginate(q, g.th, ())
    assert all(abs(s - (end + inset)) > 1.0 for s in starts)


def test_geometry_with_heads_round_trips():
    g = PageGeometry({})
    g.starts = [0.0, 500.0, 1000.0]
    g.heads = [None, (30.0, 10.0, 40.0), None]
    for y in (0.0, 499.0, 500.0, 620.0, 999.0, 1000.0, 1100.0):
        vx, vy = g.doc_to_vis(20.0, y)
        dx, dy = g.vis_to_doc(vx, vy, 3)
        assert abs(dy - y) < 1e-6, y
    # a click in the repeated rows lands at the start of that page's own rows
    _, dy = g.vis_to_doc(50, g.sheet_top(1) + g.mt + 10, 3)
    assert dy == 500.0


def test_painting_shows_the_header_on_the_next_page(app):
    from vidgrab.editor_gui import EditorPage
    p = EditorPage(None)
    p.resize(1100, 900)
    p.show()
    q, imgs = eb.doc_to_qt(_doc(1))
    p.edit.setDocument(q)
    p.edit.repaginate()
    app.processEvents()
    assert p.edit.geo.heads[1] is not None
    p.edit._bar.setValue(int(p.edit.geo.sheet_top(1) * p.edit._scale()))
    img = p.edit.viewport().grab().toImage()
    assert not img.isNull()


def test_menu_toggle(app):
    from vidgrab.editor_gui import EditorPage
    p = EditorPage(None)
    p.resize(1100, 900)
    p.show()
    q, _ = eb.doc_to_qt(_doc(0, 5))
    p.edit.setDocument(q)
    cur = p.edit.textCursor()
    from PySide6.QtGui import QTextTable
    t = next(f for f in q.rootFrame().childFrames() if isinstance(f, QTextTable))
    cur.setPosition(t.cellAt(1, 0).firstCursorPosition().position())
    p.edit.setTextCursor(cur)
    p.table_op("header")
    assert t.format().headerRowCount() == 1
    p.table_op("header")
    assert t.format().headerRowCount() == 0
    p.table_op("header_to")
    assert t.format().headerRowCount() == 2


def test_a_page_inside_a_table_starts_at_the_row_edge(app):
    q, g = _laid(_doc(0))
    starts, _ = paginate(q, g.th, ())
    from vidgrab.editor_pages import collect_lines
    lines, _f = collect_lines(q)
    tops = {round(l.top, 2) for l in lines}
    # every later page starts a few pixels above a line (the row's padding), never exactly on one, and always moves forward
    assert all(b > a + 20 for a, b in zip(starts, starts[1:]))
    assert any(round(s, 2) not in tops for s in starts[1:])
