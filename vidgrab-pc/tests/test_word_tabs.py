import time

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication

from test_editor import app  # noqa: F401
from vidgrab.word_tabs import WordEditorHost


def wait(cond, t=8.0):
    end = time.time() + t
    while time.time() < end and not cond():
        QApplication.processEvents()
        time.sleep(0.02)
    assert cond()


def files(tmp_path):
    out = []
    for n, text in (("one", "First file"), ("two", "Second file"), ("three", "Third file")):
        f = tmp_path / f"{n}.txt"
        f.write_text(text)
        out.append(str(f))
    return out


def test_open_several_files_makes_tabs(app, tmp_path):
    h = WordEditorHost()
    h.resize(1300, 800)
    h.show()
    assert len(h.pages) == 1 and not h.bar_box.isVisible()
    a, b, c = files(tmp_path)
    h.open_paths([a, b, c])
    wait(lambda: all("file" in p.canvas.doc.toPlainText() for p in h.pages))
    assert len(h.pages) == 3                       # the empty first document was used for the first file
    assert [p.canvas.doc.toPlainText().strip() for p in h.pages] == ["First file", "Second file", "Third file"]
    assert h.bar_box.isVisible() and [h.bar.tabText(i) for i in range(3)] == ["one.txt", "two.txt", "three.txt"]
    assert len({id(p.canvas) for p in h.pages}) == 3 and h.pages[0].files is not h.pages[1].files
    h.open_paths([b])                              # already open: switches to it
    assert len(h.pages) == 3 and h.bar.currentIndex() == 1


def test_drop_event_opens_files(app, tmp_path):
    h = WordEditorHost()
    h.resize(1300, 800)
    h.show()
    a, b, _c = files(tmp_path)
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(a), QUrl.fromLocalFile(b)])
    ev = QDropEvent(QPointF(50, 50), Qt.CopyAction, md, Qt.LeftButton, Qt.NoModifier)
    h.dropEvent(ev)
    wait(lambda: len(h.pages) == 2 and all(p.canvas.doc.toPlainText().strip() for p in h.pages))
    assert h.acceptDrops()


def test_new_and_close_tabs(app, tmp_path):
    h = WordEditorHost()
    h.resize(1300, 800)
    h.show()
    h.pages[0].files.new()                         # Ctrl+N opens a tab instead of replacing the document
    assert len(h.pages) == 2
    h.close_tab(1)
    assert len(h.pages) == 1
    h.close_tab(0)                                 # the last tab stays as an empty document
    assert len(h.pages) == 1
