"""Text recognition (OCR) for scanned books and photos, using Tesseract.

The page picture is cleaned up for the recogniser (the picture you see is never changed), Tesseract reads it with
English and/or Amharic and any other installed language, and the words - with their places on the page and how sure the
reader was - are written back into a copy of the PDF as an invisible text layer. That copy is searchable and
copyable, and the words are also kept inside it (as an attached file) so they can be corrected later."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import helpers
from .media import Cancelled, Job, MediaError
from .ocr_clean import Transform, find_page_quad as oc_find, prepare
from .paths import CREATE_NO_WINDOW, IS_WINDOWS

LAYER_NAME = "vidgrab-ocr.json"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".gif"}
RENDER_DPI = 300
MIN_TEXT_CHARS = 25                  # a page with at least this much real text is not scanned
TIMEOUT = 600


@dataclass
class Word:
    text: str
    conf: float
    x0: float
    y0: float
    x1: float
    y1: float
    block: int = 0
    par: int = 0
    line: int = 0


@dataclass
class OcrPage:
    words: list = field(default_factory=list)       # Word, in the units of the picture that was given (pixels)
    mean_conf: float = 0.0
    did: list = field(default_factory=list)         # what the cleanup did
    rotation: int = 0                               # degrees the page was turned to stand upright (0/90/180/270)
    rectified: object = None                        # the straightened page picture (PIL) when a photographed page was
                                                    # cropped; the words are then in ITS pixels


# ------------------------------------------------------------------ running Tesseract
def tesseract_exe():
    exe = helpers.find_tesseract()
    if not exe:
        raise helpers.HelperNeeded("tesseract", "To read text from scans and photos the app needs the free Tesseract "
                                                "text-recognition helper (a one-time download).")
    return exe


def _tessdata_dir(langs):
    """One folder holding every language asked for (copies them together when they live in different places)."""
    dirs = []
    for l in langs:
        d = helpers.tessdata_for(l)
        if not d:
            raise helpers.HelperNeeded("tesseract", f"The {helpers.OCR_LANGS.get(l, l)} language data is not downloaded yet "
                                                    "(a one-time download).")
        dirs.append(d)
    if len({str(d) for d in dirs}) == 1:
        return dirs[0]
    merged = Path(tempfile.gettempdir()) / "vidgrab-tessdata" / "-".join(sorted(langs))
    merged.mkdir(parents=True, exist_ok=True)
    for l, d in zip(langs, dirs):
        dst = merged / f"{l}.traineddata"
        src = d / f"{l}.traineddata"
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            shutil.copyfile(src, dst)
    return merged


def _run(cmd, job, input_dir):
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    try:
        proc = subprocess.Popen(cmd, cwd=input_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                creationflags=CREATE_NO_WINDOW)
    except OSError as e:
        raise MediaError(f"The text-recognition program could not be started ({e}).")
    if job:
        job.attach(proc)
    try:
        out, err = proc.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise MediaError("Reading this page took too long.")
    finally:
        if job:
            job.detach(proc)
    if job:
        job.check()
    return proc.returncode, out, err


def parse_tsv(text):
    words = []
    for ln in text.splitlines()[1:]:
        c = ln.split("\t", 11)
        if len(c) < 12 or c[0] != "5":
            continue
        t = c[11].strip()
        if not t:
            continue
        try:
            conf = float(c[10])
            x, y, w, h = float(c[6]), float(c[7]), float(c[8]), float(c[9])
            words.append(Word(t, conf, x, y, x + w, y + h, int(c[2]), int(c[3]), int(c[4])))
        except ValueError:
            continue
    return words


def recognise(img, langs, psm=3, job=None):
    """-> [Word] in the pixels of `img` (a PIL image)."""
    exe = tesseract_exe()
    tdir = _tessdata_dir(langs)
    work = Path(tempfile.mkdtemp(prefix="vg-ocr-"))
    try:
        img.save(work / "p.png")
        cmd = [exe, "p.png", "out", "-l", "+".join(langs), "--tessdata-dir", str(tdir), "--psm", str(psm), "--oem", "1",
               "-c", "preserve_interword_spaces=1", "-c", "tessedit_create_tsv=1"]
        code, _o, err = _run(cmd, job, str(work))
        f = work / "out.tsv"
        if not f.is_file():
            raise MediaError("Text recognition failed: " + err.decode("utf-8", "replace").strip()[-200:])
        return parse_tsv(f.read_text(encoding="utf-8", errors="replace"))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _score(words):
    """How believable a reading is: confidence of the letters read (so splitting a word in two gains nothing)."""
    return sum(w.conf * len(re.findall(r"\w", w.text)) for w in words if len(w.text) > 1 and w.conf > 0)


def mean_conf(words):
    ok = [w.conf for w in words if w.conf >= 0]
    return sum(ok) / len(ok) if ok else 0.0


def page_turn(img, job=None):
    """Degrees (0/90/180/270) the page is turned, from Tesseract's orientation detection; 0 when unsure or unavailable."""
    if not helpers.tessdata_for("osd"):
        return 0
    exe = tesseract_exe()
    work = Path(tempfile.mkdtemp(prefix="vg-osd-"))
    try:
        small = img if max(img.size) <= 2000 else img.resize((int(img.width * 2000 / max(img.size)), int(img.height * 2000 / max(img.size))))
        small.save(work / "p.png")
        code, out, _e = _run([exe, "p.png", "stdout", "--psm", "0", "-l", "osd", "--tessdata-dir",
                              str(helpers.tessdata_for("osd"))], job, str(work))
        text = out.decode("utf-8", "replace")
        m = re.search(r"Rotate:\s*(\d+)", text)
        c = re.search(r"Orientation confidence:\s*([\d.]+)", text)
        if m and c and float(c.group(1)) >= 2.0:
            return int(m.group(1)) % 360
    except MediaError:
        pass
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


def looks_sideways(words):
    """True when most longer words are drawn taller than wide: the text runs up or down the page."""
    r = sorted(((w.y1 - w.y0) / max(1.0, w.x1 - w.x0)) for w in words if len(w.text) >= 3 and w.conf > 30)
    return len(r) >= 3 and r[len(r) // 2] > 1.2


def ocr_image(img, langs, mode="auto", job=None, find_turn=True):
    """Read one page picture. Word boxes are in the pixels of the picture as it stands upright: `img` itself, or `img` turned
    by `.rotation` degrees counter-clockwise (the page was lying on its side)."""
    prepared, did, tf = prepare(img, mode)
    words = recognise(prepared, langs, 3, job)
    s0 = _score(words)
    if "cropped to the page" in did:                    # a guess about the page outline: keep it only if it reads better
        p2, d2, t2 = prepare(img, mode, crop=False)
        w2 = recognise(p2, langs, 3, job)
        if _score(w2) > s0 * 1.05:
            prepared, did, tf, words, s0 = p2, d2, t2, w2, _score(w2)
    best = (s0, words, tf, 0, prepared)
    if find_turn and mode != "none":
        turn = page_turn(prepared, job) or (90 if looks_sideways(words) else 0)      # Tesseract can read some sideways text as it is, but only upright text is useful
        if turn:
            top = 0.0
            for r in ([90, 270] if turn in (90, 270) else [180]):
                spun = img.rotate(r, expand=True, fillcolor=(255, 255, 255) if img.mode == "RGB" else 255)
                p2, did2, tf2 = prepare(spun, mode)
                w2 = recognise(p2, langs, 3, job)
                s2 = _score(w2)
                if s2 >= s0 * 0.95 and s2 > top:
                    top = s2
                    best = (s2, w2, tf2, r, spun)
                    did = did2
    if mode != "none" and mean_conf(best[1]) < 70:
        # cleanup is a help, not a promise: if the page reads badly, see whether the untouched picture reads better
        p0, d0, t0 = prepare(img, "none")
        w0 = recognise(p0, langs, 3, job)
        if _score(w0) > best[0] * 1.1:
            best = (_score(w0), w0, t0, 0, p0)
            did = ["cleanup skipped (the plain picture read better)"]
    _s, words, tf, rot, _img = best
    out = []
    flat = tf.warped is not None
    for w in words:
        x0, y0, x1, y1 = tf.box_back(w.x0, w.y0, w.x1, w.y1, to_photo=not flat)
        out.append(Word(w.text, w.conf, x0, y0, x1, y1, w.block, w.par, w.line))
    page = OcrPage(out, mean_conf(out), did, rot, tf.warped if flat else None)
    if rot:
        page.did = ["turned %d°" % rot] + list(page.did)
    return page


# ------------------------------------------------------------------ the invisible text layer
def add_text_layer(page, words, scale):
    """Write `words` (pixel boxes; points = pixels * scale) as invisible text exactly over where they are printed, so the
    page can be searched, selected and copied. Each word is followed by a space so words stay separate."""
    import pymupdf
    font = pymupdf.Font()
    for w in words:
        h = (w.y1 - w.y0) * scale
        wd = (w.x1 - w.x0) * scale
        if h <= 0.5 or wd <= 0.5 or not w.text:
            continue
        fs = max(2.0, h * 0.78)
        base = pymupdf.Point(w.x0 * scale, w.y1 * scale - h * 0.2)
        text = w.text + " "
        nat = font.text_length(w.text, fs)
        if nat <= 0:
            continue
        sx = max(0.2, min(5.0, wd / nat))
        tw = pymupdf.TextWriter(page.rect)
        tw.append(base, text, font=font, fontsize=fs)
        tw.write_text(page, render_mode=3, morph=(base, pymupdf.Matrix(sx, 1)))


def words_to_json(pages):
    """pages: {page index: (width_pt, height_pt, [Word in points])} -> JSON text kept inside the PDF."""
    data = {"version": 1, "pages": {str(i): {"w": w, "h": h, "words": [[x.text, round(x.conf, 1), round(x.x0, 2), round(x.y0, 2),
                                                                         round(x.x1, 2), round(x.y1, 2), x.block, x.par, x.line] for x in ws]}
                                   for i, (w, h, ws) in pages.items()}}
    return json.dumps(data, ensure_ascii=False)


def read_layer(doc):
    """The words stored in a PDF made by this app -> {page: [Word]}, or {} when it has none."""
    try:
        names = doc.embfile_names()
        if LAYER_NAME not in names:
            return {}
        data = json.loads(doc.embfile_get(LAYER_NAME).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return {int(i): [Word(*x) for x in p["words"]] for i, p in data.get("pages", {}).items()}


# ------------------------------------------------------------------ whole documents
def _page_image(page, dpi):
    import pymupdf
    from PIL import Image
    pix = page.get_pixmap(matrix=pymupdf.Matrix(dpi / 72.0, dpi / 72.0), alpha=False, colorspace=pymupdf.csRGB)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def page_dpi(doc, i, default):
    """A picture is read at its own resolution (no needless enlarging, which only blurs it); a PDF page at `default`."""
    nat = getattr(doc, "native_px", None)
    if nat and i < len(nat) and nat[i][0] and nat[i][1]:
        return max(72.0, min(400.0, nat[i][1] / nat[i][0] * 72.0))
    return default


def has_text(page):
    """Real, usable text. Text in an old non-Unicode Amharic font is not (it reads as marks), so such a page counts as
    needing recognition."""
    from .legacytext import page_garbled
    return len(page.get_text("text").strip()) >= MIN_TEXT_CHARS and not page_garbled(page)


def _flatten(out, pg, dpi):
    """Turn the last page of `out` into one picture of itself (so text hidden under it, such as old-font marks, is gone and
    only the recognised words remain). Returns the new page."""
    pix = pg.get_pixmap(matrix=pymupdf_matrix(dpi), alpha=False)
    w, h = pg.rect.width, pg.rect.height
    out.delete_page(len(out) - 1)
    new = out.new_page(width=w, height=h)
    new.insert_image(new.rect, stream=pix.tobytes("jpeg", jpg_quality=92))
    return new


def pymupdf_matrix(dpi):
    import pymupdf
    return pymupdf.Matrix(dpi / 72.0, dpi / 72.0)


def source_as_pdf(path):
    """The input as an open PDF: a PDF itself, or a picture (one page; a multi-page TIFF gives several)."""
    import pymupdf
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        return pymupdf.open(str(path))
    img = pymupdf.open(str(path))
    try:
        from PIL import Image, ImageSequence
        with Image.open(str(path)) as im:
            native = [f.width for f in ImageSequence.Iterator(im)]
    except Exception:  # noqa: BLE001
        native = []
    pdf = pymupdf.open("pdf", img.convert_to_pdf())
    # photos have no real size: show them on A4-sized pages
    out = pymupdf.open()
    for pg in pdf:
        w, h = pg.rect.width, pg.rect.height
        f = 842.0 / max(w, h)
        np_ = out.new_page(width=w * f, height=h * f)
        np_.show_pdf_page(np_.rect, pdf, pg.number)
    out.native_px = [(p.rect.width, n) for p, n in zip(out, native)]            # (page width in points, picture width in pixels)
    return out


def ocr_document(src, dest, langs, mode="auto", only_missing=True, job=None, workers=None, dpi=RENDER_DPI):
    """Make a searchable copy of `src` (PDF or picture) at `dest`. -> a dict of what was done."""
    import pymupdf
    job = job or Job()
    langs = [l for l in langs if l] or ["eng"]
    tesseract_exe()
    _tessdata_dir(langs)                                    # fail early if language data is missing
    t0 = time.time()
    doc = source_as_pdf(src)
    n = len(doc)
    todo = [i for i in range(n) if not (only_missing and has_text(doc[i]))]
    from .legacytext import page_garbled, unembedded_fonts
    old_font = {i for i in todo if page_garbled(doc[i])}               # pages whose text is old-font marks
    had_text = {i for i in todo if len(doc[i].get_text("text").strip()) > 0}
    stats = {"pages": n, "ocred": 0, "words": 0, "mean_conf": 0.0, "skipped": n - len(todo), "seconds": 0.0,
             "dest": str(dest), "old_font_pages": len(old_font),
             "unembedded_fonts": unembedded_fonts(doc, sorted(old_font)) if old_font else []}
    if not todo:
        doc.close()
        raise MediaError("Every page of this file already has text, so there is nothing to recognise.")
    workers = workers or max(1, min(4, (os.cpu_count() or 2) // 2))
    results = {}

    # render on the calling thread (MuPDF documents are not thread-safe); recognise in parallel
    done = 0
    layers = {}
    out = pymupdf.open()

    def recognise_page(item):
        i, img = item
        return i, ocr_image(img, langs, mode, job)

    def feed():
        for i in todo:
            job.check()
            yield i, _page_image(doc[i], page_dpi(doc, i, dpi))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        # keep at most `workers` pictures in memory at once
        pending = []
        it = feed()
        exhausted = False
        while pending or not exhausted:
            while not exhausted and len(pending) < workers * 2:
                try:
                    pending.append(pool.submit(recognise_page, next(it)))
                except StopIteration:
                    exhausted = True
            if not pending:
                break
            i, page = pending.pop(0).result()
            results[i] = page
            done += 1
            job.report(0.02 + 0.9 * done / len(todo), f"Reading page {done} of {len(todo)}…")
    job.check()
    job.report(0.94, "Writing the searchable PDF…")
    for i in range(n):
        src_page = doc[i]
        res = results.get(i)
        if res is None:
            out.insert_pdf(doc, from_page=i, to_page=i)
            continue
        rot = res.rotation
        scale = 72.0 / page_dpi(doc, i, dpi)
        if res.rectified is not None:
            # a photographed page: show the straightened page instead of the tilted photo
            import io
            rw, rh = res.rectified.size
            long_pt = max(src_page.rect.width, src_page.rect.height)
            f = long_pt / max(rw, rh)
            pg = out.new_page(width=rw * f, height=rh * f)
            buf = io.BytesIO()
            res.rectified.convert("RGB").save(buf, "JPEG", quality=88)
            pg.insert_image(pg.rect, stream=buf.getvalue())
            scale = f
        elif rot or src_page.rotation:
            # rebuild the page upright so the text layer lines up with what is seen
            raw = src_page.rect * src_page.derotation_matrix          # the page as stored, before its own /Rotate
            eff = (rot - src_page.rotation) % 360                       # how far the stored content must be turned
            W, H = (abs(raw.height), abs(raw.width)) if eff in (90, 270) else (abs(raw.width), abs(raw.height))
            pg = out.new_page(width=W, height=H)
            flat = pymupdf.open()
            flat.insert_pdf(doc, from_page=i, to_page=i)
            flat[0].set_rotation(0)                                    # show the stored content, not its flagged turn
            pg.show_pdf_page(pg.rect, flat, 0, rotate=eff)
            flat.close()
            # (the page picture was turned by `rot` counter-clockwise to read it; undo that to show it upright)
        else:
            out.insert_pdf(doc, from_page=i, to_page=i)
            pg = out[-1]
        if i in had_text and src_page.get_text("text").strip():
            # the page carried text of its own (old-font marks, or text being replaced): keep the look, drop that text
            pg = _flatten(out, pg, page_dpi(doc, i, dpi))
        words = [w for w in res.words if w.text.strip()]
        add_text_layer(pg, words, scale)
        pw = pg.rect
        layers[i] = (pw.width, pw.height,
                     [Word(w.text, w.conf, w.x0 * scale, w.y0 * scale, w.x1 * scale, w.y1 * scale, w.block, w.par, w.line)
                      for w in words])
        stats["words"] += len(words)
    stats["ocred"] = len(todo)
    stats["steps"] = sorted({d for r in results.values() for d in r.did})
    confs = [w.conf for ws in (r.words for r in results.values()) for w in ws if w.conf >= 0]
    stats["mean_conf"] = round(sum(confs) / len(confs), 1) if confs else 0.0
    out.embfile_add(LAYER_NAME, words_to_json(layers).encode("utf-8"), filename=LAYER_NAME, desc="Recognised words (VidGrab)")
    try:
        out.set_metadata({**(doc.metadata or {}), "producer": "VidGrab OCR"})
    except Exception:  # noqa: BLE001
        pass
    tmp = Path(str(dest) + ".part")
    out.save(str(tmp), garbage=3, deflate=True)
    out.close()
    doc.close()
    tmp.replace(dest)
    stats["seconds"] = round(time.time() - t0, 1)
    job.report(1.0, "Done")
    return stats


# ------------------------------------------------------------------ correcting recognised text
def has_layer(doc):
    try:
        return LAYER_NAME in doc.embfile_names()
    except Exception:  # noqa: BLE001
        return False


def read_layer_full(doc):
    """{page: (width, height, [Word])} from a PDF made by this app; {} when it has no stored words."""
    try:
        if LAYER_NAME not in doc.embfile_names():
            return {}
        data = json.loads(doc.embfile_get(LAYER_NAME).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return {int(i): (p["w"], p["h"], [Word(*x) for x in p["words"]]) for i, p in data.get("pages", {}).items()}


def rewrite_layers(src, dest, layers, changed):
    """Save `src` as `dest` with the text layer of the `changed` pages rebuilt from `layers` ({page: (w, h, [Word])}).
    The page pictures are untouched; the stored word list is updated too."""
    import pymupdf
    doc = pymupdf.open(str(src))
    for i in sorted(changed):
        pg = doc[i]
        pg.add_redact_annot(pg.rect)                      # clears the old invisible text only
        pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
        add_text_layer(pg, [w for w in layers[i][2] if w.text.strip()], 1.0)
    payload = words_to_json(layers).encode("utf-8")
    if LAYER_NAME in doc.embfile_names():
        doc.embfile_del(LAYER_NAME)
    doc.embfile_add(LAYER_NAME, payload, filename=LAYER_NAME, desc="Recognised words (VidGrab)")
    tmp = Path(str(dest) + ".part")
    doc.save(str(tmp), garbage=3, deflate=True)
    doc.close()
    tmp.replace(dest)


def flagged(words, threshold):
    """Indexes of the words the reader was unsure about (confidence below `threshold`), in reading order."""
    return [i for i, w in enumerate(words) if 0 <= w.conf < threshold]


# ------------------------------------------------------------------ the recognised text as a file
def paragraphs_of(doc):
    """[(page number starting at 1, [paragraph text])] for the whole PDF: from the stored words when there are some
    (paragraphs and line order as Tesseract found them), otherwise from the page text."""
    layers = read_layer_full(doc)
    out = []
    for i in range(len(doc)):
        paras = []
        if i in layers:
            cur, key = [], None
            for w in layers[i][2]:
                k = (w.block, w.par)
                if key is not None and k != key and cur:
                    paras.append(" ".join(cur))
                    cur = []
                key = k
                cur.append(w.text)
            if cur:
                paras.append(" ".join(cur))
        else:
            paras = [" ".join(b.split()) for b in doc[i].get_text("text").split("\n\n") if b.strip()]
        out.append((i + 1, paras))
    return out


def export_text(pdf_path, dest, title=""):
    """Write the text of a PDF as .txt or .docx (by the extension of `dest`)."""
    import pymupdf
    doc = pymupdf.open(str(pdf_path))
    try:
        pages = paragraphs_of(doc)
        title = title or Path(pdf_path).stem
    finally:
        doc.close()
    dest = Path(dest)
    if dest.suffix.lower() == ".docx":
        import zipfile
        from xml.sax.saxutils import escape

        def run(t, extra=""):
            eth = any("ሀ" <= c <= "᎟" for c in t)
            fonts = '<w:rFonts w:ascii="Nyala" w:hAnsi="Nyala" w:cs="Nyala" w:eastAsia="Nyala"/>' if eth else ""
            return f'<w:r><w:rPr>{fonts}{extra}</w:rPr><w:t xml:space="preserve">{escape(t)}</w:t></w:r>'

        body = [f'<w:p><w:pPr><w:spacing w:after="240"/></w:pPr>{run(title, "<w:b/><w:sz w:val=\"36\"/>")}</w:p>']
        for n, paras in pages:
            if not paras:
                continue
            body.append(f'<w:p><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="80"/></w:pPr>'
                        f'{run(f"Page {n}", "<w:color w:val=\"808080\"/><w:sz w:val=\"18\"/>")}</w:p>')
            for t in paras:
                body.append(f'<w:p><w:pPr><w:spacing w:after="120"/></w:pPr>{run(t)}</w:p>')
        doc_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/'
                   'wordprocessingml/2006/main"><w:body>' + "".join(body) +
                   '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
                   'w:left="1134"/></w:sectPr></w:body></w:document>')
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml",
                       '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
                       'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                       'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName='
                       '"/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.'
                       'document.main+xml"/></Types>')
            z.writestr("_rels/.rels",
                       '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                       'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                       'officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
            z.writestr("word/document.xml", doc_xml)
    else:
        lines = [title, "=" * len(title), ""]
        for n, paras in pages:
            if paras:
                lines.append(f"--- Page {n} ---")
                for t in paras:
                    lines += [t, ""]
        dest.write_text("\n".join(lines), encoding="utf-8")
