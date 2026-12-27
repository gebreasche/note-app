from test_editor import app  # noqa: F401
from PySide6.QtWidgets import QToolButton
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1700, 600)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def act(btn, text):
    [a for a in btn.menu().actions() if a.text().strip().startswith(text)][0].trigger()


def test_toc_and_footnotes(app):
    p, got = make(app)
    R = p.references
    btns = R.w["toc"].menu().actions()[0].defaultWidget().findChildren(QToolButton)
    assert [b.toolTip() for b in btns] == ["Automatic Table 1", "Automatic Table 2", "Manual Table"]
    btns[1].click()
    assert ("toc", "auto2") in got
    act(R.w["toc"], "Remove Table of Contents")
    save = [a for a in R.w["toc"].menu().actions() if a.text().startswith("Save Selection")][0]
    assert not save.isEnabled()
    act(R.w["add_text"], "Level 2")
    R.w["toc_update"].click()
    assert ("toc_remove", None) in got and ("toc_add_text", 2) in got and ("toc_update", None) in got
    R.w["footnote"].click()
    R.w["endnote"].click()
    act(R.w["next_note"], "Previous Endnote")
    assert ("footnote", None) in got and ("endnote", None) in got and ("note_go", "prev_endnote") in got
    assert not R.w["show_notes"].isEnabled()
    R.set_has_notes(True)
    R.w["show_notes"].click()
    assert ("show_notes", None) in got
    p.ribbon.group("References", "Footnotes").launcher.click()
    assert ("dialog", "Footnote and Endnote") in got


def test_research_is_offline_and_citations(app):
    p, got = make(app)
    R = p.references
    assert not R.w["search"].isEnabled() and not R.w["researcher"].isEnabled()
    R.set_sources([("Smith, 2020", "s1")])
    labels = []
    R.cite_menu.aboutToShow.emit()
    labels = [a.text() for a in R.cite_menu.actions() if a.text()]
    assert labels == ["Smith, 2020", "Add New Source…", "Add New Placeholder…"]
    act(R.w["citation"], "Smith")
    assert ("citation", "s1") in got
    st = R.w["style"]
    assert st.currentText() == "APA" and "Turabian" in [st.itemText(i) for i in range(st.count())]
    st.setCurrentText("MLA")
    st.activated.emit(st.currentIndex())
    assert ("citation_style", "MLA") in got
    R.w["manage_sources"].click()
    act(R.w["bibliography"], "Insert Bibliography")
    assert ("manage_sources", None) in got and ("bibliography", "Bibliography") in got


def test_captions_index_authorities(app):
    p, got = make(app)
    R = p.references
    for key in ("insert_caption", "figures_table", "figures_update", "cross_reference", "mark_entry", "insert_index",
                "update_index", "mark_citation", "insert_toa", "update_toa"):
        R.w[key].click()
    assert [n for n, _ in got] == ["insert_caption", "figures_table", "figures_update", "cross_reference", "mark_entry",
                                   "insert_index", "update_index", "mark_citation", "insert_toa", "update_toa"]
