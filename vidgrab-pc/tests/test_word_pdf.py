from test_editor import app  # noqa: F401
from vidgrab.word_frame import WordEditorPage
from vidgrab.word_pdf import DEFAULTS, PdfPreferences


def make(app):
    p = WordEditorPage()
    p.resize(1500, 600)
    got = []
    p.command.connect(lambda n, v: got.append((n, v)))
    return p, got


def test_buttons(app):
    p, got = make(app)
    P = p.pdf_tab
    for k in ("email_pdf", "send_review", "send_signature", "merge_to_pdf"):
        assert not P.w[k].isEnabled(), k
    P.w["create_pdf"].click()
    assert got[-1][0] == "create_pdf" and got[-1][1]["preset"] == "Standard"
    P.set_merge_ready(True)
    P.w["merge_to_pdf"].click()
    [a for a in P.w["pdf_comments"].menu().actions()][0].trigger()
    assert got[-1] == ("import_pdf_comments", None) and any(n == "merge_to_pdf" for n, _ in got)


def test_preferences_dialog_round_trip(app):
    p, got = make(app)
    P = p.pdf_tab
    d = PdfPreferences(p, DEFAULTS)
    assert [d.tabs.tabText(i) for i in range(4)] == ["Settings", "Security", "Word", "Bookmarks"]
    v = d.values()
    assert v["preset"] == "Standard" and v["bookmark_levels"] == [1, 2, 3] and v["view_result"] and not v["pdfa"]
    assert not d.permissions_password.isEnabled()
    d.restrict.setChecked(True)
    assert d.permissions_password.isEnabled()
    d.preset.setCurrentText("Smallest File Size")
    d.pdfa.setChecked(True)
    d.levels[4].setChecked(True)
    d.open_password.setText("secret")
    P.apply_preferences(d.values())
    assert got[-1][0] == "pdf_preferences" and got[-1][1]["preset"] == "Smallest File Size"
    assert got[-1][1]["bookmark_levels"] == [1, 2, 3, 4] and got[-1][1]["pdfa"] and got[-1][1]["restrict"]
    P.w["create_pdf"].click()
    assert got[-1][1]["open_password"] == "secret"          # kept in memory for the session only
    assert "secret" not in repr(DEFAULTS)
