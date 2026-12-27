from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage


def make(app):
    p = WordEditorPage()
    p.resize(1700, 600)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def act(btn, text):
    [a for a in btn.menu().actions() if a.text().strip().startswith(text)][0].trigger()


def test_proofing_speech_language(app):
    p, got = make(app)
    R = p.review
    R.w["spelling"].click()
    R.w["word_count"].click()
    R.w["read_aloud"].click()
    act(R.w["accessibility"], "Alt Text")
    act(R.w["language"], "Set Proofing Language")
    assert [n for n, _ in got] == ["spelling", "word_count", "read_aloud", "accessibility", "language"]
    assert ("accessibility", "alt_text") in got and ("language", "proofing") in got
    for k in ("thesaurus", "translate"):
        assert not R.w[k].isEnabled(), k


def test_comments(app):
    p, got = make(app)
    R = p.review
    R.w["comment_new"].click()
    assert ("comment_new", None) in got
    assert not R.w["comment_prev"].isEnabled() and not R.w["comment_delete"].isEnabled()
    R.set_comments_present(True)
    R.w["comment_next"].click()
    act(R.w["comment_delete"], "Delete All Comments in Document")
    act(R.w["show_comments"], "List")
    assert ("comment_go", "next") in got and ("comment_delete", "all") in got and ("show_comments", "list") in got
    assert "comment_next" not in [n for n, _ in got]


def test_tracking_and_changes(app):
    p, got = make(app)
    R = p.review
    R.w["track_changes"].click()
    assert ("track_changes", True) in got
    act(R.w["track_changes"], "Just Mine")
    R.w["display_review"].setCurrentIndex(2)
    R.w["display_review"].activated.emit(2)
    R.markup_actions["ink"].setChecked(False)
    R.set_reviewers(["Abebe"])
    R.people_menu.actions()[1].setChecked(False)
    act(R.w["review_pane"], "Reviewing Pane Horizontal")
    assert ("track_for", "mine") in got and ("display_review", "none") in got
    assert ("show_markup", {"ink": False}) in got and ("show_markup", {"reviewer:Abebe": False}) in got
    assert ("review_pane", "horizontal") in got
    assert not R.w["accept"].isEnabled()
    R.set_changes_present(True)
    R.w["accept"].click()
    act(R.w["reject"], "Reject All Changes and Stop Tracking")
    R.w["change_next"].click()
    assert ("change", "accept:next") in got and ("change", "reject:stop") in got and ("change_go", "next") in got


def test_compare_protect_ink(app):
    p, got = make(app)
    R = p.review
    act(R.w["compare"], "Combine")
    R.w["restrict_editing"].click()
    R.w["hide_ink"].click()
    assert ("compare", "combine") in got and ("restrict_editing", None) in got and ("hide_ink", True) in got
    assert not R.w["block_authors"].isEnabled()
