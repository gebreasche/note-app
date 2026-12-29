import os
import tempfile

# Tests must never write into the real Documents folder.
os.environ.setdefault("VIDGRAB_NOTES_DIR", tempfile.mkdtemp(prefix="vg-notes-"))
os.environ.setdefault("VIDGRAB_STATE_DIR", tempfile.mkdtemp(prefix="vg-state-"))


import pytest


@pytest.fixture(autouse=True)
def _no_modal_dialogs_in_editor_tests(request, monkeypatch):
    """The new Editor's buttons open real windows (links, tables, file choosers); in tests they must answer 'cancel' at once."""
    if not request.module.__name__.split(".")[-1].startswith("test_word_"):
        return
    from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox
    monkeypatch.setattr(QDialog, "exec", lambda self, *a: 0)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: ("", "")))
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("", False)))
    monkeypatch.setattr(QInputDialog, "getMultiLineText", staticmethod(lambda *a, **k: ("", False)))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No))
