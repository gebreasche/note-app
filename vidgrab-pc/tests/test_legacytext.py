import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf
import pytest

from test_ocr import DATA, have, load_font, needs_ocr, scan_page, scanned_pdf       # noqa: F401  (needs_ocr is a marker)
from test_speech_read import FakeTTS, view_for                                       # noqa: F401
from vidgrab import legacytext as lt, ocr
from vidgrab.reader_doc import BookDoc

# lines copied from the Federal Negarit Gazette sample: Amharic typed in an old font reads as these marks
OLD = ['68! *9: ;!!<  =++> \'?& @-@"6 *+, -." /012/405',
       '1/ "=9" \'8 y"\' z C{ $>99 %8| CH 68! *9: ;!! q N}M XHOH N~',
       "=HI; *H9D b/(c) 68! *9: ;!!< H =++> 'd U =HI; @H> I%\" XHO =HCT]",
       "wr *+, *H9D 4Q 6(2) X> 8(1) CC( @-@\"6 CH> ¬M \" M;\" MNR ^\"Q"]
ENGLISH = ('WHEREAS, the Government of the Federal Democratic Republic of Ethiopia concludes International Agreements '
           'with other governments; 1/ "accession" means an act (see Article 86(3)) at www.chilot.me in 2017, e.g. $5,000. ')


def old_page_text(n=6):
    return "\n".join(OLD * n) + "\n" + ENGLISH


def test_old_font_text_is_recognised_and_normal_text_is_not():
    assert lt.text_garbled(old_page_text())
    assert not lt.text_garbled(ENGLISH * 8)
    assert not lt.text_garbled("ፌዴራል ነጋሪት ጋዜጣ የኢትዮጵያ ፌዴራላዊ ዲሞክራሲያዊ ሪፐብሊክ። ፩ ፪ ፫ " * 6)     # real Amharic
    assert not lt.text_garbled("Привет мир, это обычный текст на русском языке для проверки. " * 6)        # other scripts
    assert not lt.text_garbled("Table of contents ........ 12\n" + "-" * 40 + "\n" + ENGLISH)
    assert lt.sentence_garbled(OLD[1]) and not lt.sentence_garbled("The Ministry shall notify the other party.")


def test_repeated_overprinted_words_are_dropped():
    ws = [(10, 10, 50, 22, "Gazette", 0, 0, 0), (10.2, 10.1, 50.1, 22, "Gazette", 0, 0, 0),
          (60, 10, 90, 22, "Gazette", 0, 0, 1), (10, 30, 50, 42, "Gazette", 1, 0, 0)]
    kept = lt.dedupe_words(ws)
    assert [(w[0], w[1]) for w in kept] == [(10, 10), (60, 10), (10, 30)]            # same word elsewhere stays


def make_old_pdf(path, pages=3, over=4):
    d = pymupdf.open()
    for _ in range(pages):
        pg = d.new_page()
        y = 80
        for line in old_page_text(1).split("\n"):
            for _k in range(over):                      # each line printed several times: the fake bold
                pg.insert_text((50, y), line[:90], fontsize=9)
            y += 22
    d.save(str(path))
    d.close()


def test_document_diagnosis_and_words(tmp_path):
    p = tmp_path / "old.pdf"
    make_old_pdf(p)
    doc = BookDoc(p)
    info = doc.old_font_info()
    assert info["garbled"] == 1.0 and info["pages"] == [0, 1, 2]
    assert doc.has_old_font_text() and doc.page_is_old_font(1)
    words = doc.page_words(0)
    texts = [w[4] for w in words]
    assert texts.count("68!") == len([1 for l in old_page_text(1).split("\n") for t in l[:90].split() if t == "68!"])
    plain = tmp_path / "plain.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((50, 80), ENGLISH[:90], fontsize=11)
    d.save(str(plain))
    assert not BookDoc(plain).has_old_font_text()


def test_reader_notice_text_for_old_font(tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from vidgrab.reader_gui import BookTab
    p = tmp_path / "old.pdf"
    make_old_pdf(p)
    page = BookTab.__new__(BookTab)
    from PySide6.QtWidgets import QLabel
    page.scan_text = QLabel()
    assert page._offer_ocr(BookDoc(p)) is True
    assert "old (non-Unicode) Amharic font" in page.scan_text.text()


def test_read_aloud_skips_old_font_sentences(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from vidgrab import speech_read as sr
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_text((50, 80), '1/ "=9" \'8 y"\' z C{ $>99 %8| CH =HI; *H9D b/(c) 68! *9: ;!!<.', fontsize=9)
    pg.insert_text((50, 110), "The Ministry shall notify the other party.", fontsize=11)
    p = tmp_path / "m.pdf"
    d.save(str(p))
    d.close()
    from vidgrab.reader_view import PageView
    v = PageView()
    v.set_doc(BookDoc(p)) if hasattr(v, "set_doc") else None
    tts = FakeTTS()
    ra = sr.ReadAloud(v, tts=tts)
    msgs = []
    ra.message.connect(msgs.append)
    ra.start(0, 0)
    assert tts.said and tts.said[0].startswith("The Ministry")
    assert any("old Amharic font" in m for m in msgs)
    ra.stop()


@needs_ocr
def test_recognising_replaces_old_font_text(tmp_path):
    """A page that looks right but whose hidden text is old-font marks: recognising it gives real words, drops the marks."""
    os.environ["VIDGRAB_TESSDATA"] = str(DATA)
    im = scan_page(["The quick brown fox jumps", "over the lazy dog near the river"])
    png = tmp_path / "p.png"
    im.save(png)
    d = pymupdf.open()
    pg = d.new_page(width=612, height=792)
    pg.insert_image(pg.rect, filename=str(png))
    y = 40
    for line in OLD * 3:
        pg.insert_text((20, y), line[:80], fontsize=6, render_mode=3)           # invisible marks under the picture
        y += 8
    src = tmp_path / "old.pdf"
    d.save(str(src))
    d.close()
    s = pymupdf.open(src)
    assert not ocr.has_text(s[0])                                                # old-font text is not usable text
    s.close()
    dest = tmp_path / "out.pdf"
    st = ocr.ocr_document(src, dest, ["eng"])
    assert st["ocred"] == 1 and st["old_font_pages"] == 1
    out = pymupdf.open(dest)
    txt = out[0].get_text("text")
    assert "quick brown fox" in txt and "68!" not in txt and "*9:" not in txt
    assert ocr.has_text(out[0])
