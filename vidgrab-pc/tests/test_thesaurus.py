from test_editor import app  # noqa: F401
from vidgrab import thesaurus
from vidgrab.word_frame import WordEditorPage


def test_data_and_lookup():
    assert thesaurus.available()
    m = thesaurus.lookup("big")
    assert any("large" in x["words"] for x in m)
    assert any("small" in x["antonyms"] for x in m)
    assert thesaurus.lookup("Happy")[0]["label"] == "adjective"


def test_other_forms_and_unknown():
    assert thesaurus.base_forms("running")[:3] == ["running", "runn", "run"]
    assert thesaurus.lookup("running")                    # found through "run"
    assert thesaurus.lookup("babies")[0]["word"] == "baby"
    assert thesaurus.lookup("zzzqxj") == []


def test_pane_and_button(app):
    p = WordEditorPage()
    p.resize(1700, 600)
    p.show()
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    p.selected_word = "quick"
    p.review.w["thesaurus"].click()
    assert ("thesaurus", None) in got
    pane = p.thesaurus_pane
    assert pane.isVisible() and pane.box.text() == "quick"
    texts = []

    def walk(it):
        texts.append(it.text(0))
        for i in range(it.childCount()):
            walk(it.child(i))
    for i in range(pane.tree.topLevelItemCount()):
        walk(pane.tree.topLevelItem(i))
    assert "quick (adjective)" in texts and "fast" in texts
    pane.insert.emit("fast")
    assert ("replace_word", "fast") in got
    assert pane.look_up("zzzqxj") == [] and "No results" in pane.note.text()
    p.show_thesaurus(on=False)
    assert not pane.isVisible()
