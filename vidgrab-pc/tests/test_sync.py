import json
import threading
import time

import pytest

from vidgrab import secret, sync
from vidgrab.media import MediaError
from vidgrab.reader_state import ReaderState

FP = "a" * 64


def note_file(folder, annots=(), marks=(), title="Book"):
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{title} [{FP[:8]}].json"
    p.write_text(json.dumps({"book": "b.pdf", "title": title, "fingerprint": FP,
                             "annotations": list(annots), "bookmarks": list(marks)}), encoding="utf-8")
    return p


def A(i, note="", page=0):
    return {"id": i, "page": page, "text": "t" + i, "rects": [[0, 10, 1, 11]], "note": note}


def ids(p, key="annotations"):
    return sorted(x["id"] for x in json.loads(p.read_text(encoding="utf-8"))[key])


class Machine:
    def __init__(self, tmp, name):
        self.notes = tmp / name / "notes"
        self.state = ReaderState(tmp / name / "state.json")
        self.base = tmp / name / "base.json"

    def sync(self, backend):
        return sync.sync(backend, self.state, self.notes, self.base)

    def file(self):
        return next(self.notes.glob("*.json"))


def backends(tmp, kind):
    if kind == "folder":
        return sync.FolderBackend(tmp / "cloud"), sync.FolderBackend(tmp / "cloud")
    return kind, kind


@pytest.fixture(params=["folder", "webdav"])
def cloud(request, tmp_path):
    if request.param == "folder":
        (tmp_path / "cloud").mkdir()
        yield lambda: sync.FolderBackend(tmp_path / "cloud")
        return
    from cheroot import wsgi
    from wsgidav.wsgidav_app import WsgiDAVApp
    root = tmp_path / "dav"
    root.mkdir()
    app = WsgiDAVApp({"provider_mapping": {"/": str(root)}, "simple_dc": {"user_mapping": {"*": {"me": {"password": "pw"}}}},
                      "http_authenticator": {"domain_controller": None, "accept_basic": True, "accept_digest": False,
                                             "default_to_digest": False},
                      "verbose": 0, "logging": {"enable": False}})
    srv = wsgi.Server(("127.0.0.1", 0), app)
    srv.prepare()
    port = srv.bind_addr[1]
    th = threading.Thread(target=srv.serve, daemon=True)
    th.start()
    yield lambda: sync.WebDavBackend(f"http://127.0.0.1:{port}/", "me", "pw")
    srv.stop()


def test_two_computers_merge_and_deletions(tmp_path, cloud):
    a, b = Machine(tmp_path, "a"), Machine(tmp_path, "b")
    note_file(a.notes, [A("1"), A("2")], [{"id": "m1", "page": 3, "label": "x"}])
    a.state.books[FP] = {"path": "C:/a.pdf", "title": "Book", "page": 5, "frac": 0.1, "opened": 100}
    a.state.set_pref("speech", {"speed": 3})
    la = a.sync(cloud())
    assert la["pushed"] == 1
    lb = b.sync(cloud())                                  # b gets the book's notes, position and settings
    assert ids(b.file()) == ["1", "2"] and ids(b.file(), "bookmarks") == ["m1"]
    assert b.state.books[FP]["page"] == 5 and b.state.books[FP]["path"] == "" and b.state.prefs["speech"]["speed"] == 3
    # both computers work, then sync
    note_file(a.notes, [A("1"), A("2"), A("3")], [{"id": "m1", "page": 3, "label": "x"}])
    note_file(b.notes, [A("2", "edited"), A("4")], [{"id": "m1", "page": 3, "label": "x"}])   # b deleted 1, edited 2, added 4
    b.state.books[FP]["opened"] = 500
    b.state.books[FP]["page"] = 9
    a.sync(cloud())
    b.sync(cloud())
    a.sync(cloud())
    for m in (a, b):
        assert ids(m.file()) == ["2", "3", "4"], m.notes
    assert [x for x in json.loads(a.file().read_text())["annotations"] if x["id"] == "2"][0]["note"] == "edited"
    assert a.state.books[FP]["page"] == 9 and a.state.books[FP]["path"] == "C:/a.pdf"
    again = a.sync(cloud())
    assert again["pushed"] == 0 and again["pulled"] == 0   # nothing left to do


def test_changed_on_both_sides_keeps_this_computer(tmp_path, cloud):
    a, b = Machine(tmp_path, "a"), Machine(tmp_path, "b")
    note_file(a.notes, [A("1")])
    a.sync(cloud())
    b.sync(cloud())
    note_file(a.notes, [A("1", "from a")])
    note_file(b.notes, [A("1", "from b")])
    a.sync(cloud())
    b.sync(cloud())
    a.sync(cloud())
    got = json.loads(b.file().read_text())["annotations"][0]["note"]
    assert got == "from b" and json.loads(a.file().read_text())["annotations"][0]["note"] == "from b"


def test_newest_prefs_win(tmp_path, cloud):
    a, b = Machine(tmp_path, "a"), Machine(tmp_path, "b")
    a.state.set_pref("theme", "dark")
    a.sync(cloud())
    time.sleep(0.02)
    b.state.set_pref("theme", "sepia")
    b.sync(cloud())
    a.sync(cloud())
    assert a.state.prefs["theme"] == "sepia"


def test_bad_places(tmp_path):
    m = Machine(tmp_path, "a")
    with pytest.raises(MediaError):
        m.sync(sync.FolderBackend(tmp_path / "missing" / "x"))
    with pytest.raises(MediaError):
        m.sync(sync.WebDavBackend("http://127.0.0.1:9/", "u", "p", timeout=2))


def test_wrong_password(tmp_path, cloud):
    be = cloud()
    if isinstance(be, sync.WebDavBackend):
        bad = sync.WebDavBackend(be.base.rsplit("/", 2)[0] + "/", "me", "wrong")
        with pytest.raises(MediaError) as e:
            Machine(tmp_path, "a").sync(bad)
        assert "user name or password" in str(e.value)


def test_merge_items_rules():
    mi = sync.merge_items
    assert mi({"a": 1}, {}, {"a": 1}) == {}                   # deleted here
    assert mi({"a": 1}, {"a": 1}, {}) == {}                   # deleted there
    assert mi({"a": 1}, {}, {"a": 2}) == {"a": 2}             # deleted here but changed there: keep
    assert mi({}, {"x": 1}, {"y": 2}) == {"x": 1, "y": 2}


def test_secret_round_trip():
    s = secret.seal("pässword ✓")
    assert "pässword" not in s and secret.unseal(s) == "pässword ✓" and secret.unseal("junk") == ""


def test_sync_page_end_to_end(tmp_path, monkeypatch):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication
    from test_reader import make_pdf
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "st"))
    monkeypatch.setenv("VIDGRAB_NOTES_DIR", str(tmp_path / "notes"))
    app = QApplication.instance() or QApplication([])
    from vidgrab.reader_gui import ReaderPage
    from vidgrab.sync_gui import SyncPage, load_config
    win = SimpleNamespace(settings=SimpleNamespace(incognito=False))
    rp = ReaderPage(win)
    win.reader = rp
    pdf = make_pdf(tmp_path / "a.pdf", 3)
    assert rp.open_path(str(pdf))
    t = rp.current()
    spin_until = lambda cond, s=8: [app.processEvents() or time.sleep(0.01) for _ in range(int(s * 100)) if not cond()]
    pg = SyncPage(win)
    pg.sync_now()
    assert "Choose a folder" in pg.info.text()
    pg.path.setText(str(tmp_path / "cloud"))
    (tmp_path / "cloud").mkdir()
    win.settings.incognito = True
    pg.sync_now()
    assert "Incognito" in pg.info.text()
    win.settings.incognito = False
    pg.auto.setChecked(True)
    pg.sync_now()
    spin_until(lambda: not pg.busy)
    assert "Synced" in pg.info.text(), pg.info.text()
    assert load_config()["auto"] and (tmp_path / "cloud" / "VidGrab Sync" / "reader-state.json").exists()
    # another computer's highlight arrives and shows up in the open book
    fp = t.notes.store.fp
    cloud = tmp_path / "cloud" / "VidGrab Sync" / "notes" / f"{fp}.json"
    d = {"book": "a.pdf", "title": t.notes.store.title, "fingerprint": fp, "bookmarks": [],
         "annotations": [{"id": "zz", "page": 0, "text": "Page", "rects": [[72, 80, 120, 100]], "note": "hi"}]}
    cloud.write_text(json.dumps(d), encoding="utf-8")
    pg.sync_now()
    spin_until(lambda: not pg.busy)
    assert [a.id for a in t.notes.store.items] == ["zz"], pg.info.text()
    assert [a.id for a in t.marks.store.items] == ["zz"] if t.marks.store else True
