"""CI-only: install Tesseract + language data the real way, then read an English page, an Amharic page, a shadowed tilted photo."""
import os
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp())
os.environ["VIDGRAB_STATE_DIR"] = str(tmp / "state")
os.environ["VIDGRAB_HELPERS_DIR"] = str(tmp / "helpers")
os.environ["VIDGRAB_BUNDLED_DIR"] = str(tmp / "nobundle")

import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from vidgrab import helpers, ocr  # noqa: E402
from vidgrab.media import Job  # noqa: E402

installed = False
for method in ("unzip", "setup"):
    try:
        exe = helpers.install_tesseract(Job(), method)
        print(method, "->", exe)
        installed = True
        if method == "unzip":
            helpers.remove("tesseract")
            continue
        break
    except Exception as e:  # noqa: BLE001
        print(method, "FAILED:", e)
if not helpers.find_tesseract():
    helpers.install_tesseract(Job(), "unzip")
print("status:", helpers.status("tesseract")[0], "| exe:", helpers.find_tesseract())
print("languages:", [l for l in ("eng", "amh", "osd") if helpers.tessdata_for(l)])
assert helpers.have_langs(("eng", "amh", "osd"))

fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
latin = ImageFont.truetype(str(fonts / "arial.ttf"), 46)


def page(lines, font):
    im = Image.new("RGB", (1700, 2200), "white")
    d = ImageDraw.Draw(im)
    for i, t in enumerate(lines):
        d.text((150, 200 + i * 90), t, font=font, fill=(20, 20, 20))
    return im


def pdf_of(im, path):
    png = path.with_suffix(".png")
    im.save(png)
    d = pymupdf.open()
    pg = d.new_page(width=612, height=792)
    pg.insert_image(pg.rect, filename=str(png))
    d.save(path)


# English
pdf_of(page(["The quick brown fox jumps", "over the lazy dog near the river"], latin), tmp / "en.pdf")
st = ocr.ocr_document(tmp / "en.pdf", tmp / "en-o.pdf", ["eng"])
t = pymupdf.open(tmp / "en-o.pdf")[0].get_text()
print("EN:", repr(t[:60]), st["mean_conf"])
assert "quick brown fox" in t

# shadow + tilt photo
arr = np.asarray(page(["Receipt number 4471", "Total amount due 250 birr"], latin).resize((1600, 1200)), dtype=np.float32)
arr = arr * np.linspace(0.45, 1.0, arr.shape[1])[None, :, None]
Image.fromarray(arr.astype("uint8")).rotate(3.5, resample=Image.BICUBIC, fillcolor=(120, 120, 120)).save(tmp / "photo.jpg")
ocr.ocr_document(tmp / "photo.jpg", tmp / "photo-o.pdf", ["eng"])
t = pymupdf.open(tmp / "photo-o.pdf")[0].get_text()
print("PHOTO:", repr(t[:60]))
assert "4471" in t

# a page photographed at an angle on a dark table
import cv2  # noqa: E402
src = np.asarray(page(["Meeting on Tuesday at nine", "Bring the signed forms"], ImageFont.truetype(str(fonts / "arial.ttf"), 52)).convert("RGB"))
m = cv2.getPerspectiveTransform(np.float32([[0, 0], [1700, 0], [1700, 2200], [0, 2200]]),
                                np.float32([[520, 330], [2900, 230], [3050, 2650], [380, 2560]]))
Image.fromarray(cv2.warpPerspective(src, m, (3400, 2900), flags=cv2.INTER_CUBIC, borderValue=(70, 60, 55))).save(tmp / "persp.jpg", quality=90)
st = ocr.ocr_document(tmp / "persp.jpg", tmp / "persp-o.pdf", ["eng"])
t = pymupdf.open(tmp / "persp-o.pdf")[0].get_text()
print("PERSPECTIVE:", repr(t[:70]), st["mean_conf"], st["steps"])
import cv2 as _cv
print("opencv", _cv.__version__, "quad:", ocr.oc_find(Image.open(tmp / "persp.jpg")) if hasattr(ocr, "oc_find") else "n/a")
assert "Tuesday" in t

# Amharic + English (needs an Ethiopic font on the runner)
for name in ("nyala.ttf", "ebrima.ttf"):
    if (fonts / name).is_file():
        eth = ImageFont.truetype(str(fonts / name), 54)
        pdf_of(page(["ኢትዮጵያ ታላቅ ሀገር ናት", "Chapter one: እንኳን ደህና መጡ"], eth), tmp / "am.pdf")
        ocr.ocr_document(tmp / "am.pdf", tmp / "am-o.pdf", ["eng", "amh"])
        pg = pymupdf.open(tmp / "am-o.pdf")[0]
        print("AM:", repr(pg.get_text()[:80]), "| font:", name)
        assert pg.search_for("ታላቅ"), "Amharic word not found"
        break
else:
    print("AM: no Ethiopic font on this runner, skipped")
print("OCR OK")
