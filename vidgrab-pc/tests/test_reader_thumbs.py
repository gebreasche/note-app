import os
import time
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from test_reader import make_epub, make_pdf
from vidgrab.reader_gui import ReaderPage


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))


def spin(app, ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def reader(app):
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.resize(1200, 800)
    rp.show()
    spin(app, 50)
    return rp


def done(th):
    from vidgrab.reader_thumbs import ROLE_DONE
    return [i for i in range(th.list.count()) if th.list.item(i).data(ROLE_DONE)]


def test_one_item_per_page_and_only_visible_ones_are_drawn(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 300)))
    t = rp.thumbs
    assert t.list.count() == 300
    rp.panel_btn.setChecked(True)
    rp.tab_pages.click()
    spin(app, 600)
    d = done(t)
    assert 0 in d and 0 < len(d) < 80                       # the top is drawn, not all 300
    assert not t.list.item(0).icon().isNull()
    t.list.verticalScrollBar().setValue(t.list.verticalScrollBar().maximum())
    spin(app, 600)
    assert 299 in done(t)


def test_click_goes_to_the_page_and_scrolling_follows_the_page(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 40)))
    rp.panel_btn.setChecked(True)
    rp.tab_pages.click()
    spin(app, 200)
    rp.thumbs.list.setCurrentRow(12)                        # a click
    spin(app, 200)
    assert rp.view.current_page() == 12
    rp.view.goto_page(30)
    spin(app, 200)
    assert rp.thumbs.list.currentRow() == 30


def test_bookmarked_pages_are_marked(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 10)))
    rp.view.goto_page(4)
    rp.toggle_bookmark()
    assert "🔖" in rp.thumbs.list.item(4).text() and "🔖" not in rp.thumbs.list.item(3).text()
    rp.toggle_bookmark()
    assert "🔖" not in rp.thumbs.list.item(4).text()


def test_theme_redraws_pictures_dark(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 5)))
    rp.panel_btn.setChecked(True)
    rp.tab_pages.click()
    spin(app, 300)
    light = rp.thumbs.list.item(0).icon().pixmap(128, 168).toImage()
    c = light.pixelColor(light.width() // 2, light.height() - 3)
    assert c.lightness() > 230
    rp.style.theme = "Night"
    rp._style_changed(False)
    spin(app, 400)
    dark = rp.thumbs.list.item(0).icon().pixmap(128, 168).toImage()
    assert dark.pixelColor(dark.width() // 2, dark.height() - 3).lightness() < 60


def test_ebook_thumbs_follow_text_size(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_epub(tmp_path / "b.epub", 300)))
    n = rp.thumbs.list.count()
    assert n == rp.doc.page_count > 3
    rp._text_size(+2)
    assert rp.thumbs.list.count() == rp.doc.page_count != n
    rp.style.spacing = "Very loose (2.0)"
    rp._style_changed(True)
    assert rp.thumbs.list.count() == rp.doc.page_count


def test_closing_and_second_book(app, tmp_path):
    rp = reader(app)
    rp.open_path(str(make_pdf(tmp_path / "a.pdf", 7)))
    rp.open_path(str(make_pdf(tmp_path / "b.pdf", 3)))
    assert rp.thumbs.list.count() == 3
    rp.tabs.setCurrentIndex(0)
    assert rp.thumbs.list.count() == 7
