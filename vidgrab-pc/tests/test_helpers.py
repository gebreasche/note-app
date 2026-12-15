import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from vidgrab import helpers, reader_convert as rc
from vidgrab.media import Cancelled, Job, MediaError
from vidgrab.reader_gui import ReaderPage


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_HELPERS_DIR", str(tmp_path / "helpers"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "Notes"))
    monkeypatch.setattr(helpers, "_libreoffice_system", lambda: None)


def spin(app, ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def fake_install(tmp_path):
    d = tmp_path / "helpers" / "libreoffice" / "LibreOffice" / "program"
    d.mkdir(parents=True)
    exe = d / ("soffice.exe" if helpers.IS_WINDOWS else "soffice")
    exe.write_bytes(b"x" * 2048)
    return exe


def test_status_own_system_missing_and_remove(tmp_path, monkeypatch):
    assert helpers.status("libreoffice")[0] == "missing"
    exe = fake_install(tmp_path)
    state, path, size = helpers.status("libreoffice")
    assert state == "own" and Path(path) == exe and size >= 2048
    assert helpers.remove("libreoffice") and helpers.status("libreoffice")[0] == "missing"
    sysexe = tmp_path / "Program Files" / "soffice"
    sysexe.parent.mkdir()
    sysexe.write_bytes(b"x")
    monkeypatch.setattr(helpers, "_libreoffice_system", lambda: str(sysexe))
    assert helpers.status("libreoffice")[0] == "system"
    assert helpers.remove("libreoffice") is False and sysexe.exists()      # never touches a copy that was already there


def test_the_download_url_comes_from_the_listing_newest_first(monkeypatch):
    html = b'<a href="24.8.6/">24.8.6/</a> <a href="25.8.3/">25.8.3/</a> <a href="25.2.7/">x</a> <a href="26.2.0/">y</a>'
    seen = []

    def opener(url, method="GET"):
        seen.append((url, method))
        if url == helpers.LIBREOFFICE_LISTING:
            return SimpleNamespace(read=lambda: html)
        if "26.2.0" in url:
            raise OSError("404")                               # newest not on the mirror yet -> the next one
        return SimpleNamespace(close=lambda: None)

    url = helpers.libreoffice_url(opener)
    assert url == helpers.LIBREOFFICE_MSI.format(v="25.8.3")
    assert [m for _u, m in seen[1:]] == ["HEAD", "HEAD"]
    with pytest.raises(MediaError, match="Could not reach"):
        helpers.libreoffice_url(lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(MediaError, match="Could not find"):
        helpers.libreoffice_url(lambda u, m="GET": SimpleNamespace(read=lambda: b"nothing here"))


def _windows(monkeypatch, tmp_path, rc_code=0, make=True):
    monkeypatch.setattr(helpers, "IS_WINDOWS", True)
    monkeypatch.setattr(helpers, "libreoffice_url", lambda: "https://example/lo.msi")

    def dl(url, stage, hint, limit, stop, prog, **k):
        prog(50 * 1048576, 100 * 1048576, 1e6, 30)
        p = Path(stage) / "lo.msi"
        p.write_bytes(b"msi")
        return p

    monkeypatch.setattr(helpers.filedl, "download", dl)

    def run(cmd, **k):
        assert cmd[:2] == ["msiexec", "/a"] and cmd[3] == "/qn"
        target = Path(cmd[4].split("=", 1)[1])
        if make and rc_code == 0:
            (target / "LibreOffice" / "program").mkdir(parents=True)
            (target / "LibreOffice" / "program" / "soffice.exe").write_bytes(b"x")
        return SimpleNamespace(returncode=rc_code)

    monkeypatch.setattr(helpers.subprocess, "run", run)


def test_install_flow_unpacks_and_reports(tmp_path, monkeypatch):
    _windows(monkeypatch, tmp_path)
    seen = []
    exe = helpers.install_libreoffice(Job(lambda f, t: seen.append((round(f, 2), t))))
    assert exe.endswith("soffice.exe") and helpers.status("libreoffice")[0] == "own"
    assert any("50 MB of 100 MB" in t for _f, t in seen) and seen[-1][0] == 1.0
    assert not list(Path(os.environ["TMP"] if "TMP" in os.environ else "/tmp").glob("vg-lo-*"))     # download removed


def test_install_failures_leave_nothing_behind(tmp_path, monkeypatch):
    _windows(monkeypatch, tmp_path, rc_code=1603)
    with pytest.raises(MediaError, match="Could not unpack"):
        helpers.install_libreoffice(Job())
    assert helpers.status("libreoffice")[0] == "missing" and not (tmp_path / "helpers" / "libreoffice").exists()
    _windows(monkeypatch, tmp_path, make=False, rc_code=0)
    with pytest.raises(MediaError, match="program was not found"):
        helpers.install_libreoffice(Job())
    monkeypatch.setattr(helpers, "IS_WINDOWS", False)
    with pytest.raises(MediaError, match="libreoffice.org"):
        helpers.install_libreoffice(Job())


def test_cancel_while_downloading(tmp_path, monkeypatch):
    monkeypatch.setattr(helpers, "IS_WINDOWS", True)
    monkeypatch.setattr(helpers, "libreoffice_url", lambda: "u")

    def dl(*a, **k):
        raise helpers.filedl.Stopped()

    monkeypatch.setattr(helpers.filedl, "download", dl)
    with pytest.raises(Cancelled):
        helpers.install_libreoffice(Job())


def test_reader_converter_uses_the_helper_copy(tmp_path):
    exe = fake_install(tmp_path)
    assert rc.soffice_exe() == str(exe)


# ------------------------------------------------------------------ the reader asks, installs, then opens
def test_reader_offers_the_helper_and_then_opens_the_file(app, tmp_path, monkeypatch):
    import vidgrab.helpers_gui as hg
    monkeypatch.setattr(rc, "_calibre", lambda: None)
    f = tmp_path / "letter.rtf"
    f.write_text(r"{\rtf1 hi there}")
    asked = []
    pdf = tmp_path / "ready.pdf"
    import pymupdf
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "converted letter text")
    d.save(pdf)

    def fake_ask(parent, key, why=""):
        asked.append((key, why))
        monkeypatch.setattr(rc, "soffice_exe", lambda: "/fake/soffice")           # "installed"
        monkeypatch.setattr(rc, "_with_soffice", lambda so, path, key: str(pdf))
        return True

    monkeypatch.setattr(hg, "ask_and_install", fake_ask)
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.resize(1000, 700)
    rp.show()
    assert rp.open_path(str(f)) is False                       # not yet: it asks first
    spin(app, 300)
    assert asked and asked[0][0] == "libreoffice" and "letter.rtf" in asked[0][1]
    assert rp.tabs.count() == 1 and "converted letter" in rp.doc.page_text(0)


def test_declining_the_download_leaves_a_clear_message(app, tmp_path, monkeypatch):
    import vidgrab.helpers_gui as hg
    monkeypatch.setattr(rc, "soffice_exe", lambda: None)
    monkeypatch.setattr(rc, "_calibre", lambda: None)
    monkeypatch.setattr(hg, "ask_and_install", lambda *a, **k: False)
    f = tmp_path / "a.doc"
    f.write_bytes(b"\xd0\xcf\x11\xe0")
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.show()
    rp.open_path(str(f))
    spin(app, 300)
    assert rp.tabs.count() == 0 and "LibreOffice" in rp.msg.text()


def test_xlsx_without_the_helper_shows_a_hint(app, tmp_path, monkeypatch):
    openpyxl = pytest.importorskip("openpyxl")
    monkeypatch.setattr(rc, "soffice_exe", lambda: None)
    import vidgrab.reader_doc as rd
    monkeypatch.setattr(rd, "soffice_exe", lambda: None)
    wb = openpyxl.Workbook()
    wb.active.append(["a", 1])
    wb.save(tmp_path / "t.xlsx")
    rp = ReaderPage(SimpleNamespace(settings=SimpleNamespace(incognito=False)))
    rp.show()
    assert rp.open_path(str(tmp_path / "t.xlsx"))
    assert "Showing the text only" in rp.msg.text()


# ------------------------------------------------------------------ settings card
def test_helpers_card_shows_state_and_removes(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from vidgrab.helpers_gui import HelpersCard
    monkeypatch.setattr(helpers.HELPERS["calibre"], "find", lambda: None)
    card = HelpersCard()
    info, btn = card.rows["libreoffice"]
    assert "Not downloaded" in info.text() and btn.text() == "Download"
    fake_install(tmp_path)
    card.refresh()
    assert "Installed" in info.text() and btn.text() == "Remove"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    btn.click()
    assert helpers.status("libreoffice")[0] == "missing" and btn.text() == "Download"


def test_a_helper_shipped_inside_the_app_is_used_and_not_removable(tmp_path, monkeypatch):
    b = tmp_path / "app" / "helpers" / "libreoffice" / "LibreOffice" / "program"
    b.mkdir(parents=True)
    exe = b / ("soffice.exe" if helpers.IS_WINDOWS else "soffice")
    exe.write_bytes(b"x")
    monkeypatch.setenv("VIDGRAB_BUNDLED_DIR", str(tmp_path / "app" / "helpers"))
    assert rc.soffice_exe() == str(exe)
    assert helpers.status("libreoffice")[0] == "bundled"
    assert helpers.remove("libreoffice") is False and exe.exists()
    from vidgrab.helpers_gui import HelpersCard
    info, btn = HelpersCard().rows["libreoffice"]
    assert "Included with this app" in info.text() and not btn.isEnabled()


def test_sourceforge_gets_a_plain_user_agent():
    from vidgrab import filedl
    assert filedl._ua_for("https://downloads.sourceforge.net/x").startswith("curl")
    assert filedl._ua_for("https://example.com/x").startswith("Mozilla")
