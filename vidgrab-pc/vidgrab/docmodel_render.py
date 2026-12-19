"""Page-true view of a document read into VidGrab's own model (RTF): uses the file's page size and margins, fonts,
colours, sizes, indents and spacing, and draws real pages in a PDF."""
import io
import re

from .docmodel import to_html
from .fonts import FontBook
from .media import MediaError

CSS = ("p,h1,h2,h3,h4,h5,h6,td,th,li{white-space:pre-wrap;} body{margin:0;line-height:1.18;} p{margin:0;} h1,h2,h3,h4,h5,h6{margin:0.5em 0 0.25em;line-height:1.2;} "
       "h1{font-size:1.6em;} h2{font-size:1.35em;} h3{font-size:1.15em;} h4,h5,h6{font-size:1em;} "
       "table{border-collapse:collapse;margin:3pt 0;} td,th{border:0.5pt solid #777777;padding:2pt 4pt;vertical-align:top;} "
       "th{font-weight:normal;} ul,ol{margin:0 0 0 18pt;} li{margin:0;} sup,sub{font-size:0.7em;} hr.slide{page-break-before:always;"
       "border:0;height:0;margin:0;}")


def render_model(doc, out, progress=None):
    import pymupdf
    pg = doc.page or {}
    w, h = pg.get("w", 595.3), pg.get("h", 841.9)
    ml, mr, mt, mb = pg.get("ml", 72.0), pg.get("mr", 72.0), pg.get("mt", 72.0), pg.get("mb", 72.0)
    media = pymupdf.Rect(0, 0, w, h)
    where = pymupdf.Rect(ml, mt, w - mr, h - mb)
    if where.width < 72 or where.height < 72:
        where = media + (54, 54, -54, -54)
    images = {}

    def src(k, im):
        name = f"img{k}.{im.ext}"
        images[name] = im.data
        return name
    body = to_html(doc, image_src=src, full=True, css=False, fmt=True)
    book = FontBook()
    base_font = pg.get("font", "")

    def fam(m):
        return "font-family:" + book.family_css(m.group(1).replace("&#x27;", "'")) 
    body = body.replace("&#160;", " ").replace("\u00a0", " ")
    body = re.sub(r"font-family:'([^']*)'", fam, body)
    css = f"body{{font-size:{pg.get('size', 11)}pt;" + (f"font-family:{book.family_css(base_font)};" if base_font else "font-family:serif;") + "}\n" + CSS
    css += "\n" + book.stylesheet()
    story = pymupdf.Story(html=body, user_css=css, archive=book.archive(images))
    marks = []

    def pos(p):
        if p.heading and p.open_close & 1 and p.text:
            marks.append((p.heading, p.text.strip(), p.page_num))
    buf = io.BytesIO()
    wr = pymupdf.DocumentWriter(buf)
    story.write(wr, lambda n, f: (media, where, None), pos)
    wr.close()
    del wr, story
    d = pymupdf.open("pdf", buf.getvalue())
    toc, last = [], 0
    for lvl, text, pno in marks:
        lvl = max(1, min(lvl, last + 1)) if toc else 1
        toc.append([lvl, text[:200], pno])
        last = lvl
    try:
        if toc:
            d.set_toc(toc)
        d.set_metadata({"title": doc.title or "", "author": doc.author or ""})
        d.subset_fonts()
    except Exception:  # noqa: BLE001
        pass
    if d.page_count == 0:
        raise MediaError("Nothing to show.")
    d.save(str(out), garbage=3, deflate=True)
    d.close()
    return str(out)
