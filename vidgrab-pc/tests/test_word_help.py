from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1700, 700)
    p.show()
    app.processEvents()
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def test_help_buttons_open_the_pane(app):
    p, got = make(app)
    H = p.help_tab
    assert not H.w["contact_support"].isEnabled() and not H.w["feedback"].isEnabled()
    H.w["help"].click()
    assert p.help_pane.isVisible() and p.help_pane.section == "Help"
    assert p.help_pane.list.count() >= 5
    H.w["show_training"].click()
    assert p.help_pane.section == "Training" and p.help_pane.tab_btns["Training"].isChecked()
    assert "Lesson 1" in p.help_pane.list.item(0).text()
    H.w["whats_new"].click()
    assert p.help_pane.section == "What's New" and p.help_pane.list.count() >= 3
    assert ("help", None) in got and ("show_training", None) in got and ("whats_new", None) in got


def test_search_and_shared_column(app):
    p, got = make(app)
    p.show_help("Help")
    pane = p.help_pane
    pane.box.setText("thesaurus")
    assert pane.list.count() >= 1 and "Thesaurus" in pane.list.item(0).text()
    pane.box.setText("zzzqxj")
    assert pane.list.count() == 0 and "No help topics" in pane.text.toPlainText()
    pane.box.clear()
    p.show_thesaurus("big")
    assert p.thesaurus_pane.isVisible() and not pane.isVisible()          # only one right-hand pane at a time
    p.show_help("Help")
    assert pane.isVisible() and not p.thesaurus_pane.isVisible()
    p.show_help(on=False)
    assert not pane.isVisible()
