import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from vidgrab import helpers


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_HELPERS_DIR", str(tmp_path / "helpers"))
    monkeypatch.setenv("VIDGRAB_BUNDLED_DIR", str(tmp_path / "nothing-bundled"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "State"))
    monkeypatch.setattr(helpers.shutil, "which", lambda name: None)


def fake_djvu(base):
    d = base / "djvulibre"
    d.mkdir(parents=True)
    exe = d / helpers._djvu_name()
    exe.write_bytes(b"x" * 2048)
    return exe


def test_only_the_small_helpers_are_left():
    assert list(helpers.HELPERS) == ["djvulibre", "tesseract"]
    assert not hasattr(helpers, "find_libreoffice") and not hasattr(helpers, "install_calibre")


def test_status_own_system_missing_and_remove(tmp_path, monkeypatch):
    assert helpers.status("djvulibre")[0] == "missing"
    exe = fake_djvu(tmp_path / "helpers")
    state, path, size = helpers.status("djvulibre")
    assert state == "own" and Path(path) == exe and size >= 2048
    assert helpers.remove("djvulibre") and helpers.status("djvulibre")[0] == "missing"
    sysexe = tmp_path / "Program Files" / "ddjvu"
    sysexe.parent.mkdir()
    sysexe.write_bytes(b"x")
    monkeypatch.setattr(helpers.shutil, "which", lambda name: str(sysexe) if name == "ddjvu" else None)
    assert helpers.status("djvulibre")[0] == "system"
    assert helpers.remove("djvulibre") is False and sysexe.exists()        # never touches a copy that was already there


def test_a_helper_shipped_inside_the_app_is_used_and_not_removable(app, tmp_path, monkeypatch):
    exe = fake_djvu(tmp_path / "app" / "helpers")
    monkeypatch.setenv("VIDGRAB_BUNDLED_DIR", str(tmp_path / "app" / "helpers"))
    assert helpers.find_djvulibre() == str(exe)
    assert helpers.status("djvulibre")[0] == "bundled"
    assert helpers.remove("djvulibre") is False and exe.exists()
    from vidgrab.helpers_gui import HelpersCard
    info, btn = HelpersCard().rows["djvulibre"]
    assert "Included with this app" in info.text() and not btn.isEnabled()


def test_helpers_card_shows_state_and_removes(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from vidgrab.helpers_gui import HelpersCard
    card = HelpersCard()
    assert set(card.rows) == {"djvulibre", "tesseract"}
    info, btn = card.rows["djvulibre"]
    assert "Not downloaded" in info.text() and btn.text() == "Download"
    fake_djvu(tmp_path / "helpers")
    card.refresh()
    assert "Installed" in info.text() and btn.text() == "Remove"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    btn.click()
    assert helpers.status("djvulibre")[0] == "missing" and btn.text() == "Download"


def test_sourceforge_gets_a_plain_user_agent():
    from vidgrab import filedl
    assert filedl._ua_for("https://downloads.sourceforge.net/x").startswith("curl")
    assert filedl._ua_for("https://example.com/x").startswith("Mozilla")
