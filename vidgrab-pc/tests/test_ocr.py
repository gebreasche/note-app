import os
import shutil
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from vidgrab import helpers, ocr
from vidgrab.media import Job, MediaError

DATA = Path("/home/claude/tesseract-ocr/tessdata_best")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
ETH = "/usr/share/fonts/truetype/freefont/FreeSerif.ttf"
have = shutil.which("tesseract") is not None and (DATA / "eng.traineddata").exists() and (DATA / "amh.traineddata").exists()
needs_ocr = pytest.mark.skipif(not have, reason="no Tesseract + language data here")


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("VIDGRAB_HELPERS_DIR", str(tmp_path / "helpers"))
    monkeypatch.setenv("VIDGRAB_BUNDLED_DIR", str(tmp_path / "nobundle"))
    monkeypatch.setenv("VIDGRAB_STATE_DIR", str(tmp_path / "state"))
    if DATA.exists():
        monkeypatch.setenv("VIDGRAB_TESSDATA", str(DATA))


def load_font(path, size):
    for cand in (path, "DejaVuSans.ttf", "arial.ttf", r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\nyala.ttf"):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def scan_page(lines, w=1700, h=2200, size=44, font=FONT):
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    f = load_font(font, size)
    for i, t in enumerate(lines):
        d.text((150, 200 + i * 90), t, font=f, fill=(20, 20, 20))
    return im


def scanned_pdf(path, pages):
    d = pymupdf.open()
    for im in pages:
        png = path.with_suffix(".tmp.png")
        im.save(png)
        pg = d.new_page(width=612, height=792)
        pg.insert_image(pg.rect, filename=str(png))
        png.unlink()
    d.save(path)
    d.close()


def test_tsv_parsing():
    tsv = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
           "4\t1\t1\t1\t1\t0\t10\t10\t100\t20\t-1\t\n"
           "5\t1\t1\t1\t1\t1\t10\t10\t40\t20\t96.5\tHello\n"
           "5\t1\t1\t1\t1\t2\t60\t10\t50\t20\t31\tworld\n"
           "5\t1\t1\t1\t1\t3\t120\t10\t5\t20\t88\t \n")
    ws = ocr.parse_tsv(tsv)
    assert [(w.text, w.conf, w.x0, w.x1) for w in ws] == [("Hello", 96.5, 10, 50), ("world", 31, 60, 110)]


def test_missing_helper_asks_for_it(tmp_path, monkeypatch):
    monkeypatch.setattr(helpers, "find_tesseract", lambda: None)
    with pytest.raises(helpers.HelperNeeded) as e:
        ocr.tesseract_exe()
    assert e.value.key == "tesseract"


@needs_ocr
def test_english_scan_becomes_searchable(tmp_path):
    src, dest = tmp_path / "scan.pdf", tmp_path / "out.pdf"
    scanned_pdf(src, [scan_page(["The quick brown fox jumps", "over the lazy dog near the river"]),
                      scan_page(["Second page has different words", "about harvest and the market"])])
    assert not ocr.has_text(pymupdf.open(src)[0])
    st = ocr.ocr_document(src, dest, ["eng"])
    assert st["ocred"] == 2 and st["mean_conf"] > 80
    d = pymupdf.open(dest)
    assert "quick brown fox" in d[0].get_text()
    hit = d[1].search_for("harvest")
    assert hit and hit[0].y0 > 100                      # found where the word really is
    # the picture is untouched: same image still on the page
    assert d[0].get_images()
    words = ocr.read_layer(d)
    assert [w.text for w in words[0][:3]] == ["The", "quick", "brown"]


@needs_ocr
def test_the_text_layer_sits_over_the_printed_words(tmp_path):
    src, dest = tmp_path / "scan.pdf", tmp_path / "out.pdf"
    scanned_pdf(src, [scan_page(["alpha beta gamma delta"])])
    ocr.ocr_document(src, dest, ["eng"])
    pg = pymupdf.open(dest)[0]
    r = pg.search_for("gamma")[0]
    # render and check dark ink is under the box
    pix = pg.get_pixmap(clip=r + (-2, -2, 2, 2), dpi=150, colorspace=pymupdf.csGRAY)
    assert min(pix.samples) < 100


@needs_ocr
def test_amharic_and_english_together_keep_their_spaces(tmp_path):
    src, dest = tmp_path / "scan.pdf", tmp_path / "out.pdf"
    scanned_pdf(src, [scan_page(["ኢትዮጵያ ታላቅ ሀገር ናት", "Chapter one: እንኳን ደህና መጡ"], font=ETH, size=50)])
    ocr.ocr_document(src, dest, ["eng", "amh"])
    pg = pymupdf.open(dest)[0]
    text = pg.get_text()
    assert "ኢትዮጵያ ታላቅ ሀገር ናት" in text.replace("\n", " ") or "ታላቅ" in text
    assert pg.search_for("ታላቅ") and pg.search_for("Chapter")
    assert [w[4] for w in pg.get_text("words")][:2] == ["ኢትዮጵያ", "ታላቅ"]


@needs_ocr
def test_only_scanned_pages_are_read_and_text_pages_kept(tmp_path):
    d = pymupdf.open()
    pg = d.new_page()
    pg.insert_text((72, 100), "This page already has plenty of real text in it.", fontsize=14)
    d.save(tmp_path / "mixed0.pdf")
    scan = tmp_path / "s.pdf"
    scanned_pdf(scan, [scan_page(["a scanned line of words here"])])
    both = pymupdf.open(tmp_path / "mixed0.pdf")
    both.insert_pdf(pymupdf.open(scan))
    both.save(tmp_path / "mixed.pdf")
    st = ocr.ocr_document(tmp_path / "mixed.pdf", tmp_path / "o.pdf", ["eng"])
    assert st["ocred"] == 1 and st["skipped"] == 1
    out = pymupdf.open(tmp_path / "o.pdf")
    assert "already has plenty" in out[0].get_text() and "scanned line" in out[1].get_text()


@needs_ocr
def test_all_text_pdf_is_refused(tmp_path):
    d = pymupdf.open()
    d.new_page().insert_text((72, 100), "Plenty of text lives on this very page.", fontsize=14)
    d.save(tmp_path / "t.pdf")
    with pytest.raises(MediaError, match="already has text"):
        ocr.ocr_document(tmp_path / "t.pdf", tmp_path / "o.pdf", ["eng"])


@needs_ocr
def test_photo_with_shadow_and_tilt(tmp_path):
    import numpy as np
    base = scan_page(["Receipt number 4471", "Total amount due 250 birr", "Thank you for shopping"], 1600, 1200)
    arr = np.asarray(base, dtype=np.float32) * np.linspace(0.45, 1.0, base.width)[None, :, None]
    photo = Image.fromarray(arr.astype("uint8")).rotate(3.5, resample=Image.BICUBIC, fillcolor=(120, 120, 120))
    f = tmp_path / "photo.jpg"
    photo.save(f, quality=85)
    st = ocr.ocr_document(f, tmp_path / "photo-ocr.pdf", ["eng"])
    text = pymupdf.open(tmp_path / "photo-ocr.pdf")[0].get_text()
    assert "4471" in text and "birr" in text
    assert st["ocred"] == 1


@needs_ocr
@pytest.mark.parametrize("turn", [90, 180, 270])
def test_a_sideways_page_is_turned_upright(tmp_path, turn):
    page = scan_page(["The quick brown fox jumps", "over the lazy dog near the river", "and then rests under a tree"])
    side = page.rotate(turn, expand=True, fillcolor=(255, 255, 255))
    src = tmp_path / "side.pdf"
    d = pymupdf.open()
    png = tmp_path / "s.png"
    side.save(png)
    pg = d.new_page(width=792, height=612) if turn != 180 else d.new_page(width=612, height=792)
    pg.insert_image(pg.rect, filename=str(png))
    d.save(src)
    st = ocr.ocr_document(src, tmp_path / "o.pdf", ["eng"])
    out = pymupdf.open(tmp_path / "o.pdf")[0]
    assert "quick brown fox" in out.get_text()
    assert out.rect.height > out.rect.width              # shown upright (portrait)
    r = out.search_for("fox")[0]
    pix = out.get_pixmap(clip=r + (-2, -2, 2, 2), dpi=150, colorspace=pymupdf.csGRAY)
    assert min(pix.samples) < 100


@needs_ocr
def test_cancel(tmp_path):
    from vidgrab.media import Cancelled
    src = tmp_path / "scan.pdf"
    scanned_pdf(src, [scan_page(["some words on a page"])] * 3)
    job = Job()
    job.cancelled = True
    with pytest.raises(Cancelled):
        ocr.ocr_document(src, tmp_path / "o.pdf", ["eng"], job=job)
    assert not (tmp_path / "o.pdf").exists()


@needs_ocr
def test_a_page_with_its_own_rotation_flag(tmp_path):
    src = tmp_path / "rot.pdf"
    scanned_pdf(src, [scan_page(["The quick brown fox jumps", "over the lazy dog near the river"])])
    d = pymupdf.open(src)
    d[0].set_rotation(90)
    d.save(tmp_path / "rot2.pdf")
    ocr.ocr_document(tmp_path / "rot2.pdf", tmp_path / "o.pdf", ["eng"])
    out = pymupdf.open(tmp_path / "o.pdf")[0]
    assert "quick brown fox" in out.get_text()
    r = out.search_for("fox")[0]
    pix = out.get_pixmap(clip=r + (-2, -2, 2, 2), dpi=150, colorspace=pymupdf.csGRAY)
    assert min(pix.samples) < 100


@needs_ocr
def test_corrections_rewrite_only_the_text_layer(tmp_path):
    src, o, fixed = tmp_path / "s.pdf", tmp_path / "o.pdf", tmp_path / "fixed.pdf"
    scanned_pdf(src, [scan_page(["The quick brown fox jumps", "over the lazy dog"]), scan_page(["Second page stays the same"])])
    ocr.ocr_document(src, o, ["eng"])
    doc = pymupdf.open(o)
    layers = ocr.read_layer_full(doc)
    assert set(layers) == {0, 1}
    w, h, words = layers[0]
    words[1].text = "slow"                                   # a correction
    words[1].conf = 100.0
    doc.close()
    ocr.rewrite_layers(o, fixed, layers, {0})
    d = pymupdf.open(fixed)
    assert "The slow brown fox" in d[0].get_text() and "quick" not in d[0].get_text()
    assert "Second page stays" in d[1].get_text()
    assert d[0].get_images() and d[1].get_images()
    hit = d[0].search_for("slow")
    assert hit and abs(hit[0].x0 - pymupdf.open(o)[0].search_for("quick")[0].x0) < 1.5      # same place as the old word
    again = ocr.read_layer_full(d)
    assert again[0][2][1].text == "slow" and again[0][2][1].conf == 100.0


def test_flagged_words():
    ws = [ocr.Word("a", 95, 0, 0, 1, 1), ocr.Word("b", 40, 0, 0, 1, 1), ocr.Word("c", -1, 0, 0, 1, 1), ocr.Word("d", 79.9, 0, 0, 1, 1)]
    assert ocr.flagged(ws, 80) == [1, 3]


@needs_ocr
def test_page_photographed_at_an_angle(tmp_path):
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    # a phone-sized photo (about 12 megapixels): the page fills most of it, seen from an angle on a dark table
    src = np.asarray(scan_page(["Meeting on Tuesday at nine", "Bring the signed forms"], 1700, 2200, 52).resize((1700, 2200)))
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [1700, 0], [1700, 2200], [0, 2200]]),
                                    np.float32([[520, 330], [2900, 230], [3050, 2650], [380, 2560]]))
    Image.fromarray(cv2.warpPerspective(src, m, (3400, 2900), flags=cv2.INTER_CUBIC, borderValue=(70, 60, 55))).save(
        tmp_path / "p.jpg", quality=90)
    st = ocr.ocr_document(tmp_path / "p.jpg", tmp_path / "o.pdf", ["eng"])
    out = pymupdf.open(tmp_path / "o.pdf")[0]
    assert "Tuesday" in out.get_text() and "signed forms" in out.get_text()
    # the text layer sits over the words of the page as shown
    r = out.search_for("Tuesday")[0]
    pix = out.get_pixmap(clip=r + (-3, -3, 3, 3), dpi=150, colorspace=pymupdf.csGRAY)
    assert min(pix.samples) < 110


@needs_ocr
@pytest.mark.parametrize("mode", ["auto", "strong"])
def test_noisy_faded_scan_still_reads(tmp_path, mode):
    import numpy as np
    from PIL import ImageFilter
    base = scan_page(["Faded old photocopy of a letter", "sent to the district office in May"], size=48)
    a = np.asarray(base.convert("L"), dtype=np.float32)
    a = 150 + a * 0.35                                              # low contrast, greyish
    rng = np.random.default_rng(1)
    a = a + rng.normal(0, 14, a.shape)                              # speckle
    noisy = Image.fromarray(np.clip(a, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.1)).convert("RGB")
    f = tmp_path / "n.pdf"
    scanned_pdf(f, [noisy])
    st = ocr.ocr_document(f, tmp_path / "o.pdf", ["eng"], mode=mode)
    text = pymupdf.open(tmp_path / "o.pdf")[0].get_text()
    assert "photocopy" in text and "district office" in text, (mode, text)


@needs_ocr
def test_plain_picture_wins_when_cleanup_reads_worse(tmp_path, monkeypatch):
    from vidgrab import ocr_clean
    img = scan_page(["Plain and clear words on this page"], size=48)
    real = ocr_clean.prepare

    def wrecking(im, mode="auto", *a, **k):
        if mode == "none":
            return real(im, mode, *a, **k)
        g, did, tf = real(im, mode, *a, **k)
        return g.point(lambda v: 0 if v < 254 else 255).filter(__import__("PIL.ImageFilter", fromlist=["x"]).GaussianBlur(9)), did, tf

    monkeypatch.setattr(ocr, "prepare", wrecking)
    res = ocr.ocr_image(img, ["eng"], "auto")
    assert "plain picture read better" in " ".join(res.did)
    assert "Plain" in [w.text for w in res.words]
