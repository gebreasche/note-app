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


def test_create_and_start(app):
    p, got = make(app)
    M = p.mailings
    M.w["envelopes"].click()
    M.w["labels"].click()
    act(M.w["start_merge"], "E-mail Messages")
    act(M.w["start_merge"], "Step-by-Step")
    act(M.w["select_recipients"], "Use an Existing List")
    assert ("envelopes", None) in got and ("labels", None) in got and ("merge_type", "email") in got
    assert ("merge_wizard", None) in got and ("recipients", "existing") in got
    assert M.type_actions["email"].isChecked() and M.merge_type == "email"
    outlook = [a for a in M.w["select_recipients"].menu().actions() if a.text().startswith("Choose from Outlook")][0]
    assert not outlook.isEnabled()
    labels = [a.text() for a in M.w["start_merge"].menu().actions() if a.text()]
    assert labels[:6] == ["Letters", "E-mail Messages", "Envelopes…", "Labels…", "Directory", "Normal Word Document"]


def test_grey_until_connected(app):
    p, got = make(app)
    M = p.mailings
    for k in ("edit_recipients", "address_block", "greeting_line", "insert_field", "rules", "match_fields", "preview",
              "finish_merge", "update_labels"):
        assert not M.w[k].isEnabled(), k
    assert M.w["envelopes"].isEnabled() and M.w["start_merge"].isEnabled()
    M.set_recipients_connected(True)
    assert M.w["address_block"].isEnabled() and M.w["finish_merge"].isEnabled() and not M.w["update_labels"].isEnabled()
    assert not M.w["rec_next"].isEnabled()
    M.set_recipients_connected(True, labels=True)
    assert M.w["update_labels"].isEnabled()


def test_fields_preview_and_finish(app):
    p, got = make(app)
    M = p.mailings
    M.set_fields(["First_Name", "Company"])
    M.set_recipients_connected(True)
    M.field_menu.aboutToShow.emit()
    act(M.w["insert_field"], "Company")
    act(M.w["rules"], "Skip Record If")
    M.w["address_block"].click()
    M.w["greeting_line"].click()
    M.w["highlight_fields"].click()
    assert ("merge_field", "Company") in got and ("rule", "skip_if") in got and ("highlight_fields", True) in got
    M.w["preview"].click()
    assert ("preview", True) in got
    M.set_preview(True)
    M.set_record(2, 5)
    M.w["rec_next"].click()
    M.w["rec_last"].click()
    M.record.setValue(4)
    M.record.editingFinished.emit()
    assert ("record", "next") in got and ("record", "last") in got and ("record", 4) in got
    M.w["find_recipient"].click()
    M.w["check_errors"].click()
    act(M.w["finish_merge"], "Print Documents")
    assert ("find_recipient", None) in got and ("check_errors", None) in got and ("finish", "print") in got
