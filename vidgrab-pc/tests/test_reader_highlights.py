import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from test_reader import make_epub
from vidgrab import reader_notes as rn
from vidgrab import reader_notes_gui as rng
from vidgrab.reader_gui import ReaderPage


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def notes_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    return tmp_path / "Notes"


def spin(app, ms=150):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture()
def pdf(tmp_path):
    p = tmp_path / "study.pdf"
    d = pymupdf.open()
    for i in range(3):
        pg = d.new_page()
        pg.insert_text((72, 100), f"Page {i + 1}: Knowledge is power and study is the path.", fontsize=14)
        pg.insert_text((72, 130), "Second line of the book goes here today.", fontsize=14)
    d.save(p)
    return p


def reader(app, win=None):
    rp = ReaderPage(win)
    rp.resize(1200, 800)
    rp.show()
    spin(app, 50)
    return rp


def word_center(rp, page, k):
    w = rp.doc.page_words(page)[k]
    r = rp.view.page_rect(page)
    z = rp.view.zoom
    return QPoint(int(r.x() + (w[0] + w[2]) / 2 * z), int(r.y() + (w[1] + w[3]) / 2 * z))


def drag(app, rp, page, a, b):
    vp = rp.view.viewport()
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, word_center(rp, page, a))
    pb = word_center(rp, page, b)
    QTest.mouseMove(vp, QPoint(pb.x() - 20, pb.y()))
    QTest.mouseMove(vp, pb)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, pb)
    spin(app, 50)


def test_drag_selects_words_and_shows_bar(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 2, 5)                      # "Knowledge is power and"
    assert rp.view.selected_text() == "Knowledge is power and"
    assert rp.notes.bar.isVisible() and not rp.notes.bar.del_btn.isVisible()
    # the bar stays inside the window
    assert rp.view.viewport().rect().contains(rp.notes.bar.geometry())


def test_drag_backwards_and_across_lines(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    words = rp.doc.page_words(0)
    second = next(i for i, w in enumerate(words) if w[4] == "Second")
    drag(app, rp, 0, second + 1, 8)             # from the second line back up to the first
    text = rp.view.selected_text()
    assert text.startswith("study") or "path." in text
    assert text.endswith("Second line")
    assert len(rp.view.selection_rects()) == 2


def test_plain_click_clears_selection_and_escape_too(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 3, 5)
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(5, 400))
    assert rp.view.sel is None and not rp.notes.bar.isVisible()
    drag(app, rp, 0, 3, 5)
    QTest.keyClick(rp.view, Qt.Key_Escape)
    assert rp.view.sel is None and not rp.notes.bar.isVisible()


def test_double_click_selects_one_word_and_copy_works(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    QTest.mouseDClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 2))
    spin(app, 50)
    assert rp.view.selected_text() == "Knowledge"
    QGuiApplication.clipboard().clear()
    QTest.keyClick(rp.view, Qt.Key_C, Qt.ControlModifier)
    assert QGuiApplication.clipboard().text() == "Knowledge"


def test_highlight_is_created_saved_painted_and_comes_back(app, pdf, notes_folder):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 2, 5)
    rp.notes.bar.swatches["Green"].click()
    spin(app, 100)
    items = rp.notes.store.items
    assert len(items) == 1 and items[0].color == "Green" and items[0].text == "Knowledge is power and"
    assert rp.view.sel is None and not rp.notes.bar.isVisible()
    assert rp.notes.list.count() == 1 and "Notes (1)" in rp.tab_notes.text()
    files = list(notes_folder.glob("*.json"))
    assert len(files) == 1
    # painted: a green-ish pixel over the highlighted word
    spin(app, 200)
    img = rp.view.viewport().grab().toImage()
    c = img.pixelColor(word_center(rp, 0, 3) + QPoint(0, 6))
    assert c.green() > c.blue() + 30 and c.green() > 150, c.getRgb()
    # a new reader on the same file shows it again
    rp2 = reader(app)
    rp2.open_path(str(pdf))
    assert len(rp2.notes.store.items) == 1 and rp2.view.ann_marks[0]


def test_click_highlight_edit_colour_note_delete(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 2, 5)
    rp.notes.bar.swatches["Yellow"].click()
    spin(app, 200)
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 4))
    spin(app, 50)
    assert rp.notes.bar.isVisible() and rp.notes.bar.del_btn.isVisible()
    rp.notes.bar.swatches["Pink"].click()
    assert rp.notes.store.items[0].color == "Pink"
    # note
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "Remember this ✓ ሰላም")
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 4))
    rp.notes.bar.note_btn.click()
    assert rp.notes.store.items[0].note == "Remember this ✓ ሰላም"
    assert "📝 Remember this" in rp.notes.list.item(0).text()
    # delete
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 4))
    rp.notes.bar.del_btn.click()
    assert rp.notes.store.items == [] and rp.view.ann_marks == {} and rp.notes.list.count() == 0


def test_note_button_on_new_selection_creates_highlight_with_note(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "my note")
    drag(app, rp, 1, 3, 5)
    rp.notes.bar.note_btn.click()
    a = rp.notes.store.items[0]
    assert a.page == 1 and a.note == "my note" and a.color == rn.DEFAULT_COLOR


def test_cancelled_note_keeps_highlight_without_note(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Rejected)
    drag(app, rp, 0, 3, 5)
    rp.notes.bar.note_btn.click()
    assert len(rp.notes.store.items) == 1 and rp.notes.store.items[0].note == ""


def test_list_click_jumps_to_highlight(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.view.goto_page(2)
    spin(app, 200)
    drag(app, rp, 2, 3, 5)
    rp.notes.bar.swatches["Blue"].click()
    rp.view.goto_page(0)
    spin(app, 100)
    rp.notes._list_clicked(rp.notes.list.item(0))
    spin(app, 100)
    assert rp.view.current_page() == 2


def test_incognito_does_not_save(app, pdf, notes_folder):
    win = SimpleNamespace(settings=SimpleNamespace(incognito=False))
    rp = reader(app, win)
    rp.set_incognito(True)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 3, 5)
    rp.notes.bar.swatches["Yellow"].click()
    assert len(rp.notes.store.items) == 1 and not notes_folder.exists()
    assert "Incognito" in rp.notes.status.text()
    # turning it off does not save what was made in secret
    rp.set_incognito(False)
    drag(app, rp, 0, 8, 10)
    rp.notes.bar.swatches["Pink"].click()
    saved = rn.NoteStore(pdf, rp.doc.title)
    assert [a.color for a in saved.items] == ["Pink"]


def test_highlight_stays_on_its_words_when_text_size_changes(app, tmp_path):
    rp = reader(app)
    assert rp.open_path(str(make_epub(tmp_path / "b.epub", 300)))
    spin(app, 200)
    rp.view.goto_page(6)
    spin(app, 300)
    page = rp.view.current_page()
    drag(app, rp, page, 10, 13)
    expect = rp.view.selected_text()
    rp.notes.bar.swatches["Orange"].click()
    for _ in range(3):
        rp.bigger_text.click()
        spin(app, 200)
    ann = rp.notes.store.items[0]
    res = rp.notes._resolved[ann.id]
    assert res, "highlight lost after changing the text size"
    p = min(res)
    ws = rp.doc.page_words(p)
    r0 = res[p][0]
    got = " ".join(w[4] for w in ws if abs(w[1] - r0[1]) < 2 and w[0] >= r0[0] - 1 and w[2] <= r0[2] + 1)
    assert got and got.split()[0] == expect.split()[0]
    assert rp.view.ann_marks.get(p)


def test_reader_incognito_is_separate_from_the_app_one(app, pdf, notes_folder):
    win = SimpleNamespace(settings=SimpleNamespace(incognito=True))      # app-wide Incognito ON ...
    rp = reader(app, win)
    assert not rp.private and not rp.private_btn.isChecked()             # ... Reader still OFF by default
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 3, 5)
    rp.notes.bar.swatches["Yellow"].click()
    assert notes_folder.exists()                                         # saved: the app-wide switch is ignored
    rp.private_btn.click()                                               # the Reader's own button
    assert rp.private and rp.private_btn.text().endswith("ON")
    drag(app, rp, 0, 8, 10)
    rp.notes.bar.swatches["Pink"].click()
    saved = rn.NoteStore(pdf, rp.doc.title)
    assert [a.color for a in saved.items] == ["Yellow"]                  # the Pink one stayed private
    win.settings.incognito = False                                       # app switch off does not end Reader privacy
    assert rp.private


# ------------------------------------------------------------------ underline, strike through, sticky notes
def ink_rows(rp, page, k):
    """Pixel colours down the middle of word k (from just above its box to just below it)."""
    w = rp.doc.page_words(page)[k]
    r = rp.view.page_rect(page)
    z = rp.view.zoom
    img = rp.view.viewport().grab().toImage()
    x = int(r.x() + (w[0] + w[2]) / 2 * z)
    return [img.pixelColor(x, int(r.y() + y * z)) for y in range(int(w[1]) - 2, int(w[3]) + 3)], w, z


def test_underline_and_strike_are_drawn_as_lines_not_fills(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    rp.notes.bar.kind_picked.emit("underline")
    drag(app, rp, 0, 2, 3)
    rp.notes.bar.swatches["Blue"].click()
    a = rp.notes.store.items[0]
    assert a.kind == "underline" and a.text == "Knowledge is"
    spin(app, 300)
    assert rp.view.ann_marks[0][0][6] == "underline"
    px, w, z = ink_rows(rp, 0, 2)
    assert px[0].lightness() > 235                               # not filled: still white above the text
    bottom = [c for c in px[-6:]]
    assert any(c.blue() > c.red() + 40 for c in bottom)          # a blue line near the bottom of the word

    rp.notes.bar.kind_picked.emit("strike")
    drag(app, rp, 0, 4, 5)
    rp.notes.bar.swatches["Pink"].click()
    assert rp.notes.store.items[1].kind == "strike"
    spin(app, 300)
    px, w, z = ink_rows(rp, 0, 4)
    assert any(c.red() > c.green() + 40 for c in px[3:-3])       # a pink line through the middle


def test_changing_kind_of_an_existing_mark(app, pdf):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    drag(app, rp, 0, 2, 5)
    rp.notes.bar.swatches["Yellow"].click()
    spin(app, 200)
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier, word_center(rp, 0, 4))
    assert rp.notes.bar.kind_btns["highlight"].isChecked()
    rp.notes.bar.kind_btns["strike"].click()
    assert rp.notes.store.items[0].kind == "strike"
    assert "S̶" in rp.notes.list.item(0).text()


def test_kind_survives_saving_and_old_files_still_load(app, pdf, notes_folder):
    s = rn.NoteStore(pdf, "t")
    s.add(0, "x", [[0, 0, 1, 1]], [], [], "Green", rn.BookDoc(pdf) if hasattr(rn, "BookDoc") else __import__("vidgrab.reader_doc", fromlist=["BookDoc"]).BookDoc(pdf), kind="underline")
    s2 = rn.NoteStore(pdf, "t")
    assert [a.kind for a in s2.items] == ["underline"]
    f = next(notes_folder.glob("*.json"))
    import json
    data = json.loads(f.read_text(encoding="utf-8"))
    for a in data["annotations"] if "annotations" in data else data.get("items", []):
        a.pop("kind", None)
    f.write_text(json.dumps(data), encoding="utf-8")
    assert [a.kind for a in rn.NoteStore(pdf, "t").items] == ["highlight"]
    assert rn.NoteStore(pdf, "t").add(0, "y", [[0, 0, 1, 1]], [], [], "Green",
                                      __import__("vidgrab.reader_doc", fromlist=["BookDoc"]).BookDoc(pdf), kind="bogus").kind == "highlight"


def test_sticky_note_next_to_a_word(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "check this later")
    w = rp.doc.page_words(0)[3]
    a = rp.notes.add_sticky(0, (w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
    assert a.kind == "sticky" and a.text == w[4] and a.note == "check this later"
    spin(app, 300)
    m = rp.view.ann_marks[0][0]
    assert m[6] == "sticky" and m[0] >= w[2] and (m[2] - m[0]) < 20       # a small pin beside the word, not its box
    assert "📌" in rp.notes.list.item(0).text() and "check this later" in rp.notes.list.item(0).text()
    # clicking the pin (not the word) opens the reduced bar
    r = rp.view.page_rect(0)
    z = rp.view.zoom
    QTest.mouseClick(rp.view.viewport(), Qt.LeftButton, Qt.NoModifier,
                     QPoint(int(r.x() + (m[0] + m[2]) / 2 * z), int(r.y() + (m[1] + m[3]) / 2 * z)))
    spin(app, 50)
    assert rp.notes.bar.isVisible() and not rp.notes.bar.kind_box.isVisible() and rp.notes.bar.del_btn.isVisible()
    rp.notes.bar.del_btn.click()
    assert rp.notes.store.items == []


def test_empty_sticky_is_not_kept_and_cancel_too(app, pdf, monkeypatch):
    rp = reader(app)
    rp.open_path(str(pdf))
    spin(app, 200)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "")
    rp.notes.add_sticky(0, 100, 100)
    assert rp.notes.store.items == []
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Rejected)
    rp.notes.add_sticky(0, 100, 100)
    assert rp.notes.store.items == []


def test_sticky_on_a_page_without_text_sits_on_the_spot(app, tmp_path, monkeypatch):
    p = tmp_path / "scan.pdf"
    d = pymupdf.open()
    d.new_page()
    d.save(p)
    rp = reader(app)
    rp.open_path(str(p))
    spin(app, 200)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "blank page note")
    a = rp.notes.add_sticky(0, 200, 300)
    assert a.text == "" and a.rects[0][:2] == [200, 300]
    spin(app, 200)
    assert rp.view.ann_marks[0][0][:2] == (200, 300)


def test_sticky_follows_its_word_when_an_ebook_is_relaid_out(app, tmp_path, monkeypatch):
    rp = reader(app)
    rp.open_path(str(make_epub(tmp_path / "b.epub", 400)))
    spin(app, 200)
    rp.view.goto_page(5)
    spin(app, 100)
    monkeypatch.setattr(rng.NoteDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(rng.NoteDialog, "text", lambda self: "pin")
    words = rp.doc.page_words(5)
    w = words[20]
    rp.notes.add_sticky(5, (w[0] + w[2]) / 2, (w[1] + w[3]) / 2)
    rp.style.spacing = "Very loose (2.0)"
    rp._style_changed(True)
    spin(app, 300)
    res = rp.notes._resolved[rp.notes.store.items[0].id]
    assert res
    page = min(res)
    assert w[4] in [x[4] for x in rp.doc.page_words(page)]
    assert any(m[6] == "sticky" for m in rp.view.ann_marks[page])


def test_exports_mention_kind(pdf, tmp_path):
    from vidgrab.reader_doc import BookDoc
    s = rn.NoteStore(pdf, "T", folder=tmp_path / "N", persist=False)
    doc = BookDoc(pdf)
    s.add(0, "under me", [[0, 0, 1, 1]], [], [], "Blue", doc, kind="underline")
    s.add(0, "cross me", [[0, 5, 1, 6]], [], [], "Pink", doc, kind="strike")
    st = s.add(0, "", [[0, 9, 13, 22]], [], [], "Yellow", doc, kind="sticky")
    s.update(st.id, note="remember")
    md, txt = s.export_markdown(), s.export_text()
    assert "underlined" in md and "struck through" in md and "(sticky note)" in md
    assert "(underlined) under me" in txt and "(struck through) cross me" in txt
    out = tmp_path / "k.docx"
    s.export_docx(out)
    import zipfile
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert "<w:strike/>" in xml and '<w:u w:val="single"' in xml and "Sticky note" in xml
