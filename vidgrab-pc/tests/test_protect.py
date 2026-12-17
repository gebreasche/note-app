import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest

from vidgrab import pdfprotect as pp
from vidgrab.media import MediaError


def make(rotation=0, image=False):
    d = pymupdf.open()
    p = d.new_page()
    p.insert_text((72, 100), "Public line. SECRET-CODE-1234 inside.", fontsize=14)
    p.insert_text((72, 140), "Contact abebe@example.com or 0911223344 please", fontsize=14)
    if image:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 100), False)
        pix.set_rect(pix.irect, (255, 0, 0))
        p.insert_image(pymupdf.Rect(72, 200, 172, 300), pixmap=pix)
    d.set_toc([[1, "Secret chapter", 1]])
    d.set_metadata({"title": "Confidential plan", "author": "Abebe"})
    if rotation:
        d[0].set_rotation(rotation)
    return d.tobytes()


def texts(data):
    d = pymupdf.open("pdf", data)
    return "\n".join(p.get_text() for p in d)


@pytest.mark.parametrize("rotation", [0, 90, 270])
def test_true_redaction(rotation):
    data = make(rotation)
    hits = pp.find_text(data, "SECRET-CODE-1234")
    assert len(hits) == 1
    out = pp.process(data, hits)
    assert "SECRET" not in texts(out) and "1234" not in texts(out)
    assert "Public line." in texts(out) and "abebe@example.com" in texts(out)      # everything else survives
    assert b"SECRET" not in pymupdf.open("pdf", out)[0].read_contents()


def test_redacts_picture_pixels():
    data = make(image=True)
    out = pp.process(data, [(0, [72, 200, 172, 300])])
    pix = pymupdf.open("pdf", out)[0].get_pixmap(clip=pymupdf.Rect(80, 210, 160, 290))
    assert max(pix.samples[:3]) < 60 and pix.samples[0] < 60          # black where the picture was, no red left
    red = sum(1 for i in range(0, len(pix.samples), 3) if pix.samples[i] > 200 and pix.samples[i + 1] < 60)
    assert red == 0


def test_find_pattern_and_case():
    data = make()
    assert len(pp.find_pattern(data, "email")) == 1
    assert len(pp.find_pattern(data, "number")) == 1
    assert len(pp.find_text(data, "public")) == 1
    assert len(pp.find_text(data, "public", case=True)) == 0
    assert pp.find_text(data, "   ") == []


def test_strip_and_metadata():
    data = make()
    assert pp.describe(data)["title"] == "Confidential plan"
    out = pp.process(data, options={"metadata": {"title": "New", "author": "", "subject": "S", "keywords": "k"}})
    info = pp.describe(out)
    assert info["title"] == "New" and info["author"] == "" and info["subject"] == "S"
    assert pymupdf.open("pdf", out).get_toc()                          # bookmarks stay unless stripped
    out = pp.process(data, options={"strip": True})
    d = pymupdf.open("pdf", out)
    assert not d.get_toc() and not (d.metadata.get("title") or "")


def test_password_and_permissions_roundtrip(tmp_path):
    data = make()
    out = pp.process(data, options={"user_pw": "open-me", "owner_pw": "boss", "allow": {"print": True, "copy": False, "edit": False, "annotate": True}})
    d = pymupdf.open("pdf", out)
    assert d.needs_pass and d.is_encrypted
    with pytest.raises(pp.NeedsPassword):
        pp.open_data(out)
    with pytest.raises(pp.NeedsPassword):
        pp.open_data(out, "wrong")
    ok = pp.open_data(out, "open-me")
    assert ok.page_count == 1
    perms = ok.permissions
    assert perms & pymupdf.PDF_PERM_PRINT and not perms & pymupdf.PDF_PERM_COPY and not perms & pymupdf.PDF_PERM_MODIFY
    ok.close()
    # AES-256
    assert b"/AESV3" in out
    # the unlock path: enter the password, get an unprotected copy
    f = tmp_path / "locked.pdf"
    f.write_bytes(out)
    with pytest.raises(pp.NeedsPassword):
        pp.read_file(f)
    plain, was = pp.read_file(f, "open-me")
    assert was and not pymupdf.open("pdf", plain).needs_pass and "Public line." in texts(plain)
    freed = pp.process(plain)
    assert not pymupdf.open("pdf", freed).is_encrypted


def test_owner_only_opens_freely_but_is_restricted():
    out = pp.process(make(), options={"owner_pw": "boss", "allow": {"copy": False}})
    d = pymupdf.open("pdf", out)
    assert not d.needs_pass and not d.permissions & pymupdf.PDF_PERM_COPY and d.permissions & pymupdf.PDF_PERM_PRINT


def test_rules_and_errors():
    with pytest.raises(MediaError, match="owner password"):
        pp.process(make(), options={"allow": {"copy": False}})
    with pytest.raises(MediaError, match="different"):
        pp.process(make(), options={"user_pw": "a", "owner_pw": "a"})
    with pytest.raises(MediaError):
        pp.process(make(), [(5, [0, 0, 10, 10])])
    with pytest.raises(MediaError):
        pp.open_data(b"nope")
    with pytest.raises(MediaError):
        pp.read_file("/no/such.pdf")


# ---------------------------------------------------------------- the window
@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def wait(pg, app, secs=20):
    import time
    t = time.time()
    while pg.worker and time.time() - t < secs:
        app.processEvents()
        time.sleep(0.02)


def test_window_mark_and_save(app, tmp_path):
    from PySide6.QtCore import QPoint
    from vidgrab.pdfprotect_gui import ProtectPage
    from test_markup import drag
    f = tmp_path / "in.pdf"
    f.write_bytes(make())
    pg = ProtectPage(None)
    pg.resize(1200, 760)
    pg.show()
    app.processEvents()
    pg._opened(str(f), f.read_bytes(), False)
    pg.view.set_zoom(1.0)
    app.processEvents()
    assert pg.md["title"].text() == "Confidential plan"
    v = pg.view
    p0 = v.page_rect(0)
    S = lambda x, y: QPoint(int(p0.x() + x * v.zoom), int(p0.y() + y * v.zoom))  # noqa: E731
    pg.set_tool("redactbox")
    drag(v, S(60, 85), S(380, 108))
    assert [m["t"] for m in v.marks] == ["redact"]
    pg.do_undo()
    assert not v.marks
    pg.do_redo()
    pg.find_pattern("email")
    assert len(v.marks) == 2
    pg.md["title"].setText("Cleaned")
    pg.user_pw.setText("pw1")
    dest = tmp_path / "out.pdf"
    pg.save_to(str(dest))
    wait(pg, app)
    out = dest.read_bytes()
    assert pymupdf.open("pdf", out).needs_pass
    d = pp.open_data(out, "pw1")
    text = "\n".join(p.get_text() for p in d)
    assert "SECRET" not in text and "abebe@" not in text and "Contact" in text
    assert d.metadata["title"] == "Cleaned"
    v.grab().save(str(tmp_path / "shot.png"))


def test_window_lock_needs_owner_password(app, tmp_path):
    from vidgrab.pdfprotect_gui import ProtectPage
    f = tmp_path / "in.pdf"
    f.write_bytes(make())
    pg = ProtectPage(None)
    pg._opened(str(f), f.read_bytes(), False)
    pg.allow["copy"].setChecked(False)
    pg.save()                                         # refuses before asking for a file
    assert "owner password" in pg.info.text()
    pg.strip.setChecked(True)
    assert not pg.md["title"].isEnabled()
