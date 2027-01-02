"""Writers: turn a document (docmodel.Doc) into EPUB, DOCX, PDF, FB2, RTF, HTML, Markdown or plain text — all built in."""
import re
import json
import time
import base64
import datetime as _dt
import html as _html
import re
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xesc

from .docmodel import (ETHIOPIC, Cell, ColBreak, Doc, Image, Para, Rule, Run, Section, Table, headings, merge_runs, to_html, to_markdown, to_text)
from .media import MediaError

PAGE_SIZES = {"A5 (book)": (419.5, 595.3), "A4": (595.3, 841.9), "Letter": (612, 792), "A6 (small)": (297.6, 419.5)}


# ------------------------------------------------------------------ EPUB
def _chapters(doc):
    """Split the blocks into chapters at the top heading level found (h1 if there are two or more, else h2)."""
    levels = [b.level for b in doc.blocks if isinstance(b, Para) and b.kind == "h"]
    if not levels:
        return [("", doc.blocks)]
    split = 1 if levels.count(1) >= 2 else (min(levels) if levels.count(min(levels)) >= 2 else 0)
    if not split:
        return [(doc.title, doc.blocks)]
    chapters, cur, title = [], [], ""
    for b in doc.blocks:
        if isinstance(b, Para) and b.kind == "h" and b.level == split:
            if cur and any(not isinstance(x, Rule) for x in cur):
                chapters.append((title, cur))
            cur, title = [b], b.text.strip()
        else:
            cur.append(b)
    if cur:
        chapters.append((title, cur))
    return chapters


def write_epub(doc, out, lang="", progress=None):
    title = doc.title or "Untitled"
    lang = lang or doc.lang or ("am" if any(ETHIOPIC.search(b.text) for b in doc.blocks[:60] if isinstance(b, Para)) else "en")
    chapters = _chapters(doc)
    images = []                                         # (name, data, mime)

    def src(k, im):
        name = f"images/img{len(images) + 1:04d}.{im.ext}"
        images.append((name, im.data, {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif"}[im.ext]))
        return name

    pages = []
    for k, (ct, blocks) in enumerate(chapters):
        sub = Doc(title=ct)
        sub.blocks = [b for b in blocks if not isinstance(b, Rule)]
        body = to_html(sub, image_src=src, full=False, fmt=True)
        pages.append((f"ch{k + 1:04d}.xhtml", ct or title, body))
    css = ("body{font-family:serif;line-height:1.4;margin:0 1em;} h1,h2,h3{line-height:1.2;} p{margin:0.5em 0;text-align:justify;} "
           "table{border-collapse:collapse;margin:0.6em 0;} td,th{border:1px solid #999;padding:2px 5px;vertical-align:top;} "
           "th{background:#eee;} img{max-width:100%;} pre{white-space:pre-wrap;font-family:monospace;} blockquote{margin-left:1.5em;}")
    uid = "urn:uuid:" + str(uuid.uuid4())
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0" encoding="UTF-8"?><container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>', zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/style.css", css, zipfile.ZIP_DEFLATED)
        manifest = ['<item id="css" href="style.css" media-type="text/css"/>',
                    '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                    '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>']
        spine = []
        for k, (name, ct, body) in enumerate(pages):
            xhtml = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="http://www.w3.org/1999/xhtml" '
                     f'xml:lang="{lang}"><head><meta charset="utf-8"/><title>{xesc(ct)}</title>'
                     '<link rel="stylesheet" type="text/css" href="style.css"/></head><body>\n' + body + "\n</body></html>")
            z.writestr("OEBPS/" + name, xhtml, zipfile.ZIP_DEFLATED)
            manifest.append(f'<item id="c{k}" href="{name}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{k}"/>')
            if progress:
                progress(0.9 * (k + 1) / len(pages), f"Chapter {k + 1} of {len(pages)}")
        for k, (name, data, mime) in enumerate(images):
            z.writestr("OEBPS/" + name, data, zipfile.ZIP_STORED)
            manifest.append(f'<item id="i{k}" href="{name}" media-type="{mime}"/>')
        nav = "".join(f'<li><a href="{n}">{xesc(ct)}</a></li>' for n, ct, _b in pages)
        z.writestr("OEBPS/nav.xhtml", '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html '
                   'xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><meta charset="utf-8"/>'
                   f'<title>Contents</title></head><body><nav epub:type="toc" id="toc"><h1>Contents</h1><ol>{nav}</ol></nav></body></html>',
                   zipfile.ZIP_DEFLATED)
        navpoints = "".join(f'<navPoint id="n{k}" playOrder="{k + 1}"><navLabel><text>{xesc(ct)}</text></navLabel>'
                            f'<content src="{n}"/></navPoint>' for k, (n, ct, _b) in enumerate(pages))
        z.writestr("OEBPS/toc.ncx", '<?xml version="1.0" encoding="UTF-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" '
                   f'version="2005-1"><head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{xesc(title)}</text>'
                   f'</docTitle><navMap>{navpoints}</navMap></ncx>', zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", '<?xml version="1.0" encoding="UTF-8"?><package xmlns="http://www.idpf.org/2007/opf" '
                   f'version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f'<dc:identifier id="uid">{uid}</dc:identifier><dc:title>{xesc(title)}</dc:title><dc:language>{lang}</dc:language>'
                   + (f"<dc:creator>{xesc(doc.author)}</dc:creator>" if doc.author else "") +
                   f'<meta property="dcterms:modified">{_dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}</meta>'
                   f'</metadata><manifest>{"".join(manifest)}</manifest><spine toc="ncx">{"".join(spine)}</spine></package>',
                   zipfile.ZIP_DEFLATED)
    return str(out)


# ------------------------------------------------------------------ DOCX
W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')
_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _docx_run(r):
    t = _XML_BAD.sub("", r.text)
    if not t:
        return ""
    pr = ""
    if ETHIOPIC.search(t):
        pr += '<w:rFonts w:ascii="Nyala" w:hAnsi="Nyala" w:cs="Nyala" w:eastAsia="Nyala"/>'
    if r.font:
        pr = f'<w:rFonts w:ascii="{xesc(r.font)}" w:hAnsi="{xesc(r.font)}" w:cs="{xesc(r.font)}" w:eastAsia="{xesc(r.font)}"/>'
    if r.b:
        pr += "<w:b/><w:bCs/>"
    if r.i:
        pr += "<w:i/><w:iCs/>"
    if r.caps == "small":
        pr += "<w:smallCaps/>"
    elif r.caps == "all":
        pr += "<w:caps/>"
    if "outline" in (r.fx or ""):
        pr += "<w:outline/>"
    if "shadow" in (r.fx or ""):
        pr += "<w:shadow/>"
    if r.color:
        pr += f'<w:color w:val="{r.color.lstrip("#").upper()[:6]}"/>'
    if r.size:
        hp = max(2, int(round(r.size * 2)))
        pr += f'<w:sz w:val="{hp}"/><w:szCs w:val="{hp}"/>'
    if r.hl:
        pr += f'<w:shd w:val="clear" w:color="auto" w:fill="{r.hl.lstrip("#").upper()[:6]}"/>'
    if r.u:
        pr += '<w:u w:val="single"/>'
    if r.s:
        pr += "<w:strike/>"
    if r.sup:
        pr += '<w:vertAlign w:val="superscript"/>'
    if r.sub:
        pr += '<w:vertAlign w:val="subscript"/>'
    if r.link:
        pr += '<w:rStyle w:val="Hyperlink"/>'
    if r.field:
        rpr = f"<w:rPr>{pr}</w:rPr>" if pr else ""
        return f'<w:fldSimple w:instr=" {r.field} "><w:r>{rpr}<w:t>{xesc(t)}</w:t></w:r></w:fldSimple>'
    parts = re.split(r"(\n|\t)", t)
    body = ""
    for p in parts:
        if p == "\n":
            body += "<w:br/>"
        elif p == "\t":
            body += "<w:tab/>"
        elif p:
            body += f'<w:t xml:space="preserve">{xesc(p)}</w:t>'
    return f"<w:r>{'<w:rPr>' + pr + '</w:rPr>' if pr else ''}{body}</w:r>"


class _DocxBuilder:
    def __init__(self):
        self.media = []                 # (name, data)
        self.rels = []                  # (id, type, target, external)
        self.nums = []                  # extra numbering instances (ordered lists restart)
        self.rid = 10
        self.img_id = 0
        self.num_state = None
        self.comments = []              # (id, text)
        self.author = ""
        self.sections = []              # Section blocks met while writing
        self.parts = []                 # (name, xml, content type) header/footer parts
        self.foots = []                 # (id, text) footnotes
        self.ends = []                  # (id, text) endnotes
        self.bm_id = 0

    def rel(self, typ, target, ext=False):
        self.rid += 1
        rid = f"rId{self.rid}"
        self.rels.append((rid, typ, target, ext))
        return rid

    def runs(self, runs):
        out = ""
        open_note, cid = "", None
        for r in merge_runs(runs):
            if open_note and r.note != open_note:
                out += self._close_comment(cid)
                open_note = ""
            if r.note and not open_note:
                cid = len(self.comments)
                self.comments.append((cid, r.note))
                out += f'<w:commentRangeStart w:id="{cid}"/>'
                open_note = r.note
            if r.foot:
                lst, tag, sty = (self.ends, "endnote", "EndnoteReference") if r.fend else (self.foots, "footnote", "FootnoteReference")
                lst.append((len(lst) + 1, r.foot))
                out += f'<w:r><w:rPr><w:rStyle w:val="{sty}"/></w:rPr><w:{tag}Reference w:id="{len(lst)}"/></w:r>'
                continue
            x = _docx_run(r)
            if r.rev:
                x = self._revision(r.rev, x)
            if r.link and re.match(r"(https?:|mailto:)", r.link):
                rid = self.rel("http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", r.link, True)
                x = f'<w:hyperlink r:id="{rid}">{x}</w:hyperlink>'
            elif r.link.startswith("#") and len(r.link) > 1:
                x = f'<w:hyperlink w:anchor="{xesc(r.link[1:])}" w:history="1">{x}</w:hyperlink>'
            if r.cite:
                x = f'<w:sdt><w:sdtPr><w:tag w:val="vgcite:{xesc(r.cite, {chr(34): "&quot;"})}"/></w:sdtPr><w:sdtContent>{x}</w:sdtContent></w:sdt>'
            if r.cc:
                x = f'<w:sdt><w:sdtPr><w:tag w:val="vgcc:{xesc(r.cc, {chr(34): "&quot;"})}"/></w:sdtPr><w:sdtContent>{x}</w:sdtContent></w:sdt>'
            if r.xe:
                x = f'<w:sdt><w:sdtPr><w:tag w:val="vgxe:{xesc(r.xe, {chr(34): "&quot;"})}"/></w:sdtPr><w:sdtContent>{x}</w:sdtContent></w:sdt>'
            out += x
        if open_note:
            out += self._close_comment(cid)
        return out

    def para_body(self, b):
        """The runs of a paragraph with its bookmark, table-of-contents link and field wrapper, when it has them."""
        f = b.fmt or {}
        if f.get("toc") or f.get("tof"):
            x = self.runs(b.runs)
            if f.get("tocbm"):
                x = f'<w:hyperlink w:anchor="{xesc(f["tocbm"])}" w:history="1">{x}</w:hyperlink>'
            if f.get("tocstart"):
                x = ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> ' + xesc(f["tocstart"])
                     + ' </w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>') + x
            if f.get("tocend"):
                x += '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
            return x
        bm = f.get("bm")
        if not bm:
            return self.runs(b.runs)
        self.bm_id += 1
        k = f.get("bmruns") or len(b.runs)
        head, tail = self.runs(b.runs[:k]), self.runs(b.runs[k:])
        return (f'<w:bookmarkStart w:id="{self.bm_id}" w:name="{xesc(bm)}"/>{head}<w:bookmarkEnd w:id="{self.bm_id}"/>{tail}')

    def _revision(self, rev, x):
        """Wrap a run in <w:ins>/<w:del>; deleted text uses w:delText."""
        kind, _s, rest = rev.partition("|")
        author, _s, date = rest.partition("|")
        self.rev_id = getattr(self, "rev_id", 0) + 1
        if kind == "del":
            x = x.replace("<w:t ", "<w:delText ").replace("<w:t>", "<w:delText>").replace("</w:t>", "</w:delText>")
        tag = "w:del" if kind == "del" else "w:ins"
        return f'<{tag} w:id="{9000 + self.rev_id}" w:author="{xesc(author or "Author")}" w:date="{xesc(date or "2000-01-01T00:00:00Z")}">{x}</{tag}>'

    @staticmethod
    def _close_comment(cid):
        return (f'<w:commentRangeEnd w:id="{cid}"/><w:r><w:rPr><w:rStyle w:val="CommentReference"/></w:rPr>'
                f'<w:commentReference w:id="{cid}"/></w:r>')

    def image(self, im, max_w_in=6.0):
        self.img_id += 1
        name = f"image{self.img_id}.{im.ext}"
        self.media.append((name, im.data))
        rid = self.rel("http://schemas.openxmlformats.org/officeDocument/2006/relationships/image", "media/" + name)
        w, h = (im.width or 400), (im.height or 300)
        if im.wpt and im.hpt:
            cx, cy = int(im.wpt * 12700), int(im.hpt * 12700)
        else:
            wi = min(max_w_in, w / 96.0)
            cx, cy = int(wi * 914400), int(wi * h / w * 914400)
        alt = xesc(im.alt or "").replace('"', "&quot;")
        graphic = (f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr>'
                   f'<pic:cNvPr id="{self.img_id}" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{rid}"/>'
                   f'<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/>'
                   f'</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>')
        docpr = f'<wp:docPr id="{self.img_id}" name="Picture {self.img_id}" descr="{alt}"/>'
        if im.anchor:
            an = im.anchor
            wrap = {"square": '<wp:wrapSquare wrapText="bothSides"/>', "top": "<wp:wrapTopAndBottom/>"}.get(an.get("wrap", "square"), "<wp:wrapNone/>")
            behind = ' behindDoc="1"' if an.get("behind") else ' behindDoc="0"'
            return (f'<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/></w:pPr><w:r><w:drawing>'
                    f'<wp:anchor distT="0" distB="0" distL="91440" distR="91440" simplePos="0" relativeHeight="{self.img_id}"{behind} locked="0" '
                    f'layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="page"><wp:posOffset>'
                    f'{int(an.get("x", 0) * 12700)}</wp:posOffset></wp:positionH><wp:positionV relativeFrom="page"><wp:posOffset>'
                    f'{int(an.get("y", 0) * 12700)}</wp:posOffset></wp:positionV><wp:extent cx="{cx}" cy="{cy}"/><wp:effectExtent l="0" t="0" r="0" b="0"/>'
                    f'{wrap}{docpr}<wp:cNvGraphicFramePr/>{graphic}</wp:anchor></w:drawing></w:r></w:p>')
        jc = f'<w:pPr><w:jc w:val="{im.align}"/></w:pPr>' if im.align in ("center", "right") else ""
        if im.wpt and im.hpt:
            jc = (f'<w:pPr><w:spacing w:before="{int(im.before * 20)}" w:after="0"/>' + (f'<w:ind w:left="{int(im.left * 20)}"/>' if im.left else "")
                  + (f'<w:jc w:val="{im.align}"/>' if im.align in ("center", "right") else "") + "</w:pPr>")
        return (f'<w:p>{jc}<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
                f'{docpr}<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">{graphic[graphic.index("<a:graphicData"):]}'
                f'</wp:inline></w:drawing></w:r></w:p>')

    @staticmethod
    def _cell_edge(key, name, spec):
        if not spec or spec == "?":
            return f'<w:{name} w:val="nil"/>'
        w, col = spec
        return f'<w:{name} w:val="single" w:sz="{max(2, int(round(w * 8)))}" w:space="0" w:color="{col.lstrip("#").upper()[:6]}"/>'

    def table(self, b, in_cell=False, nxt=None):
        ncols = max((sum(c.colspan for c in r) for r in b.rows), default=1)
        have_w = bool(b.widths) and len(b.widths) == ncols
        wid = [int(round(w * 20)) for w in b.widths] if have_w else [9000 // max(1, ncols)] * ncols
        edge = {None: ('single', "999999"), True: ('single', "000000"), False: ("nil", "auto")}[b.borders if b.borders in (None, True, False) else None]
        bd = "".join(f'<w:{k} w:val="{edge[0]}" w:sz="4" w:space="0" w:color="{edge[1]}"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
        x = ('<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/>' + (f'<w:tblW w:w="{sum(wid)}" w:type="dxa"/>' if have_w else '<w:tblW w:w="5000" w:type="pct"/>')
             + (f'<w:tblInd w:w="{int(round(b.left * 20))}" w:type="dxa"/>' if b.left else "") + f'<w:tblBorders>{bd}</w:tblBorders>'
             + ('<w:tblLayout w:type="fixed"/>' if have_w else "") + '</w:tblPr><w:tblGrid>' + "".join(f'<w:gridCol w:w="{w}"/>' for w in wid) + "</w:tblGrid>")
        for ri, r in enumerate(b.rows):
            trpr = "<w:cantSplit/>" if have_w else ""
            if ri < getattr(b, "head", 0):
                trpr += "<w:tblHeader/>"
            if ri < len(b.heights) and b.heights[ri]:
                trpr += f'<w:trHeight w:val="{int(round(b.heights[ri] * 20))}" w:hRule="atLeast"/>'
            x += "<w:tr>" + (f"<w:trPr>{trpr}</w:trPr>" if trpr else "")
            col = 0
            for c in r:
                inner = self.blocks(c.blocks, True) or "<w:p/>"
                if not inner.rstrip().endswith("</w:p>"):
                    inner += "<w:p/>"
                width = sum(wid[col:col + c.colspan]) if have_w else 0
                col += c.colspan
                pr = f'<w:tcW w:w="{width}" w:type="dxa"/>' if width else ""
                if c.colspan > 1:
                    pr += f'<w:gridSpan w:val="{c.colspan}"/>'
                if c.vmerge:
                    pr += "<w:vMerge/>"
                elif c.rowspan > 1:
                    pr += '<w:vMerge w:val="restart"/>'
                if c.borders:
                    pr += "<w:tcBorders>" + "".join(self._cell_edge(k, nm, c.borders.get(k, "?")) for k, nm in
                                                    (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")) if k in c.borders) + "</w:tcBorders>"
                fill = (c.fill or "").lstrip("#").upper()[:6] or ("EEEEEE" if c.header and not have_w else "")
                if fill:
                    pr += f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
                if c.pad:
                    pr += "<w:tcMar>" + "".join(f'<w:{nm} w:w="{int(round(v * 20))}" w:type="dxa"/>' for nm, v in
                                                zip(("top", "left", "bottom", "right"), c.pad) if v is not None) + "</w:tcMar>"
                if c.valign in ("center", "bottom"):
                    pr += f'<w:vAlign w:val="{c.valign}"/>'
                x += f"<w:tc><w:tcPr>{pr}</w:tcPr>{inner}</w:tc>"
            x += "</w:tr>"
        if in_cell:
            return x + "</w:tbl>"
        if b.widths and isinstance(nxt, (Para, Image, Rule)):
            return x + "</w:tbl>"                       # a page-true table needs no spacer: the next paragraph follows it directly
        mini = '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/></w:pPr></w:p>'
        return x + "</w:tbl>" + (mini if b.widths else "<w:p/>")

    def _list_para(self, b, num_id):
        num = f'<w:numPr><w:ilvl w:val="{min(b.level, 5)}"/><w:numId w:val="{num_id}"/></w:numPr>'
        return f"<w:p>{self.ppr(b, '<w:pStyle w:val=\"ListParagraph\"/>', extra_before=num)}{self.runs(b.runs)}</w:p>"

    @staticmethod
    def ppr(b, style="", extra_before="", extra_after=""):
        """<w:pPr> for a paragraph, its children in the order the format requires."""
        f = b.fmt or {}
        x = style
        page_true = bool(f.get("exact"))                 # lines placed where a PDF had them: no re-flowing at the page edge
        if f.get("keep_next"):
            x += "<w:keepNext/>"
        elif page_true:
            x += '<w:keepNext w:val="0"/>'
        if page_true:
            x += '<w:keepLines w:val="0"/>'
        if f.get("pagebreak"):
            x += "<w:pageBreakBefore/>"
        if page_true:
            x += '<w:widowControl w:val="0"/>'
        x += extra_before
        if f.get("bdr"):
            x += "<w:pBdr>" + "".join(
                f'<w:{nm} w:val="single" w:sz="{max(2, int(round(f["bdr"][k][0] * 8)))}" w:space="{int(round(f["bdr"][k][2]))}" w:color="{f["bdr"][k][1].lstrip("#").upper()}"/>'
                for k, nm in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")) if k in f["bdr"]) + "</w:pBdr>"
        if f.get("shade"):
            x += f'<w:shd w:val="clear" w:color="auto" w:fill="{f["shade"].lstrip("#").upper()}"/>'
        if f.get("tabs"):
            x += "<w:tabs>" + "".join(
                f'<w:tab w:val="{al}" ' + (f'w:leader="{ld}" ' if ld else "") + f'w:pos="{int(round(pos * 20))}"/>' for pos, al, ld in f["tabs"]) + "</w:tabs>"
        if any(k in f for k in ("before", "after", "line", "exact")):
            sp = ""
            if "before" in f:
                sp += f' w:before="{int(round(f["before"] * 20))}"'
            if "after" in f:
                sp += f' w:after="{int(round(f["after"] * 20))}"'
            if f.get("exact"):
                sp += f' w:line="{int(round(f["exact"] * 20))}" w:lineRule="exact"'
            elif f.get("atleast"):
                sp += f' w:line="{int(round(f["atleast"] * 20))}" w:lineRule="atLeast"'
            elif f.get("line"):
                sp += f' w:line="{int(round(f["line"] * 240))}" w:lineRule="auto"'
            x += f"<w:spacing{sp}/>"
        if any(k in f for k in ("left", "first", "right")):
            first = f.get("first", 0.0)
            ind = f' w:left="{int(round(f.get("left", 0.0) * 20))}"'
            if "right" in f:
                ind += f' w:right="{int(round(f["right"] * 20))}"'
            if first < 0:
                ind += f' w:hanging="{int(round(-first * 20))}"'
            elif first > 0:
                ind += f' w:firstLine="{int(round(first * 20))}"'
            x += f"<w:ind{ind}/>"
        if b.align in ("center", "right", "justify"):
            x += f'<w:jc w:val="{ {"justify": "both"}.get(b.align, b.align) }"/>'
        if b.kind == "h" and f.get("plain"):
            x += f'<w:outlineLvl w:val="{max(1, min(6, b.level)) - 1}"/>'
        x += extra_after
        return f"<w:pPr>{x}</w:pPr>" if x else ""

    def blocks(self, bl, in_cell=False, raw=False):
        out = []
        prev_li = None
        for bi, b in enumerate(bl):
            if isinstance(b, Para) and b.kind == "li":
                key = (b.ordered,)
                if prev_li is None or prev_li != key:
                    if b.ordered:
                        self.nums.append(len(self.nums) + 3)            # a fresh numbered list starts at 1
                        self.num_state = self.nums[-1]
                    else:
                        self.num_state = 1
                prev_li = key
                num_id = self.num_state
                out.append(self._list_para(b, num_id))
                continue
            prev_li = None
            if isinstance(b, Section):
                self.sections.append(b)
                out.append(f"\x00SECT{len(self.sections) - 1}\x00")
            elif isinstance(b, ColBreak):
                out.append('<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/></w:pPr><w:r><w:br w:type="column"/></w:r></w:p>')
            elif isinstance(b, Para):
                style = ""
                if b.kind == "h" and (b.fmt or {}).get("plain"):
                    pass                                                   # keeps its own look; only Word's outline level is set
                elif b.kind == "h":
                    style = f'<w:pStyle w:val="Heading{max(1, min(6, b.level))}"/>'
                elif b.kind == "quote":
                    style = '<w:pStyle w:val="Quote"/>'
                elif b.kind == "code":
                    style = '<w:pStyle w:val="Code"/>'
                f = b.fmt or {}
                if f.get("cap"):
                    style = '<w:pStyle w:val="Caption"/>'
                elif f.get("toc"):
                    style = f'<w:pStyle w:val="TOC{max(1, min(3, int(f["toc"])))}"/>'
                elif f.get("tof"):
                    style = '<w:pStyle w:val="TableofFigures"/>'
                elif f.get("bib"):
                    style = '<w:pStyle w:val="Bibliography"/>'
                ppr = self.ppr(b, style)
                if b.kind == "code":
                    out.append(f'<w:p>{ppr}{_docx_run(Run(b.text))}</w:p>')
                else:
                    out.append(f'<w:p>{ppr}{self.para_body(b)}</w:p>')
            elif isinstance(b, Table):
                nxt = bl[bi + 1] if bi + 1 < len(bl) else None
                out.append(self.table(b, in_cell, nxt))
            elif isinstance(b, Image):
                out.append(self.image(b))
            elif isinstance(b, Rule) and b.sect and b.page and not in_cell:
                br = '' if b.sect == "continuous" else f'<w:r><w:br w:type="{"column" if b.sect == "column" else "page"}"/></w:r>'
                out.append(f'<w:p><w:sdt><w:sdtPr><w:tag w:val="vgsect:{b.sect}"/></w:sdtPr><w:sdtContent>{br or "<w:r><w:t></w:t></w:r>"}</w:sdtContent></w:sdt></w:p>')
            elif isinstance(b, Rule):
                out.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>' if b.page and not in_cell else
                           '<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="999999"/></w:pBdr></w:pPr></w:p>')
        return out if raw else "".join(out)


def _docx_styles(page=None):
    page = page or {}
    font = xesc(page.get('font') or 'Calibri')
    hp = max(8, min(72, int(round(float(page.get('size') or 11) * 2))))
    heads = ""
    for k, (sz, before) in enumerate([(40, 360), (34, 300), (30, 260), (27, 220), (25, 200), (24, 180)], 1):
        heads += (f'<w:style w:type="paragraph" w:styleId="Heading{k}"><w:name w:val="heading {k}"/><w:basedOn w:val="Normal"/>'
                  f'<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="{before}" w:after="120"/>'
                  f'<w:outlineLvl w:val="{k - 1}"/></w:pPr><w:rPr><w:b/><w:bCs/><w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/></w:rPr></w:style>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="' + font + '" w:hAnsi="' + font + '" w:cs="Nyala" w:eastAsia="' + font + '"/>'
            '<w:sz w:val="' + str(hp) + '"/><w:szCs w:val="' + str(hp) + '"/><w:lang w:val="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
            '<w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>' + heads +
            '<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/>'
            '<w:qFormat/><w:pPr><w:spacing w:after="40"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/><w:qFormat/>'
            '<w:pPr><w:ind w:left="720"/></w:pPr><w:rPr><w:i/></w:rPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/><w:basedOn w:val="Normal"/><w:rPr>'
            '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="20"/></w:rPr></w:style>'
            '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:rPr><w:color w:val="0563C1"/>'
            '<w:u w:val="single"/></w:rPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Caption"><w:name w:val="caption"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
            '<w:pPr><w:spacing w:before="60" w:after="200"/></w:pPr><w:rPr><w:i/><w:iCs/><w:color w:val="44546A"/><w:sz w:val="18"/></w:rPr></w:style>'
            + "".join(f'<w:style w:type="paragraph" w:styleId="TOC{k}"><w:name w:val="toc {k}"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
                      f'<w:pPr><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9020"/></w:tabs><w:spacing w:after="100"/><w:ind w:left="{(k - 1) * 220}"/></w:pPr></w:style>'
                      for k in (1, 2, 3)) +
            '<w:style w:type="paragraph" w:styleId="TableofFigures"><w:name w:val="table of figures"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>'
            '<w:pPr><w:tabs><w:tab w:val="right" w:leader="dot" w:pos="9020"/></w:tabs><w:spacing w:after="100"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Bibliography"><w:name w:val="Bibliography"/><w:basedOn w:val="Normal"/>'
            '<w:pPr><w:spacing w:after="120"/><w:ind w:left="720" w:hanging="720"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="FootnoteText"><w:name w:val="footnote text"/><w:basedOn w:val="Normal"/>'
            '<w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="20"/></w:rPr></w:style>'
            '<w:style w:type="character" w:styleId="FootnoteReference"><w:name w:val="footnote reference"/><w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="EndnoteText"><w:name w:val="endnote text"/><w:basedOn w:val="Normal"/>'
            '<w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="20"/></w:rPr></w:style>'
            '<w:style w:type="character" w:styleId="EndnoteReference"><w:name w:val="endnote reference"/><w:rPr><w:vertAlign w:val="superscript"/></w:rPr></w:style>'
            '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/>'
            '<w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/>'
            '<w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
            '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:basedOn w:val="TableNormal"/></w:style>'
            '</w:styles>')


def _numbering(extra_ordered):
    def lvls(bullet):
        out = ""
        for i in range(9):
            if bullet:
                out += (f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/>'
                        f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{720 + 360 * i}" w:hanging="360"/></w:pPr></w:lvl>')
            else:
                fmt = ["decimal", "lowerLetter", "lowerRoman"][i % 3]
                out += (f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="%{i + 1}."/>'
                        f'<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{720 + 360 * i}" w:hanging="360"/></w:pPr></w:lvl>')
        return out
    nums = '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
    for nid in extra_ordered:
        nums += f'<w:num w:numId="{nid}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>'
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f'<w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{lvls(True)}</w:abstractNum>'
            f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="hybridMultilevel"/>{lvls(False)}</w:abstractNum>{nums}</w:numbering>')


_VML_NS = 'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w10="urn:schemas-microsoft-com:office:word"'


def _watermark_xml(text, diagonal):
    """A Word watermark: a faint WordArt line in the header, behind the text of every page."""
    from xml.sax.saxutils import quoteattr
    n = max(1, len(text))
    width = min(468, max(160, n * 36))
    style = (f"position:absolute;margin-left:0;margin-top:0;width:{width}pt;height:{int(width / n * 1.3) + 20}pt;"
             + ("rotation:315;" if diagonal else "")
             + "z-index:-251658752;mso-position-horizontal:center;mso-position-horizontal-relative:margin;"
               "mso-position-vertical:center;mso-position-vertical-relative:margin")
    return ('<w:p><w:pPr><w:pStyle w:val="Header"/></w:pPr><w:r><w:rPr><w:noProof/></w:rPr><w:pict>'
            '<v:shapetype id="_x0000_t136" coordsize="21600,21600" o:spt="136" adj="10800" path="m@7,l@8,m@5,21600l@6,21600e"><v:formulas>'
            '<v:f eqn="sum #0 0 10800"/><v:f eqn="prod #0 2 1"/><v:f eqn="sum 21600 0 @1"/><v:f eqn="sum 0 0 @2"/><v:f eqn="sum 21600 0 @3"/>'
            '<v:f eqn="if @0 @3 0"/><v:f eqn="if @0 21600 @1"/><v:f eqn="if @0 0 @2"/><v:f eqn="if @0 @4 21600"/><v:f eqn="mid @5 @6"/>'
            '<v:f eqn="mid @8 @5"/><v:f eqn="mid @7 @8"/><v:f eqn="mid @6 @7"/><v:f eqn="sum @6 0 @5"/></v:formulas>'
            '<v:path textpathok="t" o:connecttype="custom" o:connectlocs="@9,0;@10,10800;@11,21600;@12,10800" o:connectangles="270,180,90,0"/>'
            '<v:textpath on="t" fitshape="t"/><v:handles><v:h position="#0,bottomRight" xrange="6629,14971"/></v:handles>'
            '<o:lock v:ext="edit" text="t" shapetype="t"/></v:shapetype>'
            f'<v:shape id="PowerPlusWaterMarkObject1" o:spid="_x0000_s2049" type="#_x0000_t136" style={quoteattr(style)} o:allowincell="f" '
            'fillcolor="silver" stroked="f"><v:fill opacity=".5"/>'
            f'<v:textpath style="font-family:&quot;Calibri&quot;;font-size:1pt" string={quoteattr(text)}/>'
            '<w10:wrap anchorx="margin" anchory="margin"/></v:shape></w:pict></w:r></w:p>')


def _sectpr(page, cols, gap, new_page, first, doc_page, hdr_refs):
    pg = {**(doc_page or {}), **(page or {})}
    tw = lambda k, d: int(round(float(pg.get(k) or d) * 20))        # noqa: E731  (points -> twips)
    x = "<w:sectPr>" + hdr_refs
    if not first and not new_page:
        x += '<w:type w:val="continuous"/>'
    x += (f'<w:pgSz w:w="{tw("w", 595.3)}" w:h="{tw("h", 841.9)}"/><w:pgMar w:top="{tw("mt", 72)}" w:right="{tw("mr", 72)}" '
          f'w:bottom="{tw("mb", 72)}" w:left="{tw("ml", 72)}" w:header="{tw("hdr", 35) if pg.get("hdr") else min(tw("mt", 72) // 2, 708)}" w:footer="{tw("ftr", 35) if pg.get("ftr") else min(tw("mb", 72) // 2, 708)}" w:gutter="0"/>')
    if pg.get("pgbdr"):
        sz = int(float(pg.get("pgbdr_w", 1.0)) * 8)
        col = str(pg["pgbdr"]).lstrip("#")
        x += '<w:pgBorders w:offsetFrom="page">' + "".join(
            f'<w:{s} w:val="single" w:sz="{sz}" w:space="24" w:color="{col}"/>' for s in ("top", "left", "bottom", "right")) + "</w:pgBorders>"
    if len(cols) > 1:
        equal = max(cols) - min(cols) < 2
        x += f'<w:cols w:num="{len(cols)}" w:space="{int(gap * 20)}"' + (' w:sep="1"' if pg.get("colline") else "") + (' w:equalWidth="1"/>' if equal else ' w:equalWidth="0">' + "".join(
            f'<w:col w:w="{int(w * 20)}"' + (f' w:space="{int(gap * 20)}"' if i < len(cols) - 1 else "") + "/>" for i, w in enumerate(cols)) + "</w:cols>")
    if first and pg.get("first_blank"):
        x += "<w:titlePg/>"
    return x + "</w:sectPr>"


def _attach_sectpr(items, idx, sect_xml):
    """Put the section properties into the last paragraph before items[idx] (a section ends with its last paragraph)."""
    j = idx - 1
    while j >= 0 and (not items[j] or items[j].startswith("\x00")):
        j -= 1
    if j >= 0 and items[j].startswith("<w:p>") and "</w:p>" == items[j][-6:]:
        t = items[j]
        if "<w:pPr>" in t[:60] or t.startswith("<w:p><w:pPr>"):
            k = t.index("</w:pPr>")
            items[j] = t[:k] + sect_xml + t[k:]
        else:
            items[j] = "<w:p><w:pPr>" + sect_xml + "</w:pPr>" + t[5:]
        return
    items.insert(idx, '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/>' + sect_xml + "</w:pPr></w:p>")


def write_docx(doc, out, progress=None):
    b = _DocxBuilder()
    items = b.blocks(doc.blocks, raw=True)
    # header and footer parts
    hdr_refs = ""
    wm = (doc.page or {}).get("wm")
    for kind, blocks in (("header", doc.header), ("footer", doc.footer)):
        if not blocks and not (wm and kind == "header"):
            continue
        inner = (b.blocks(blocks, True) if blocks else "") or ("<w:p/>" if not (wm and kind == "header") else "")
        if wm and kind == "header":
            inner += _watermark_xml(wm[0], wm[1] == "diagonal")
        rid = b.rel(f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}", f"{kind}1.xml")
        b.parts.append((f"{kind}1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:{"hdr" if kind == "header" else "ftr"} {W_NS} {_VML_NS}>{inner}'
                        f'</w:{"hdr" if kind == "header" else "ftr"}>', f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml"))
        hdr_refs += f'<w:{kind}Reference w:type="default" r:id="{rid}"/>'
    # sections: each section's properties go at its end; the last ones are the body's
    marks = [i for i, t in enumerate(items) if t.startswith("\x00SECT")]
    pg = doc.page or {}
    sec = lambda i: b.sections[int(items[i][5:-1])]                  # noqa: E731
    if marks:
        if marks[0] == 0:
            specs, ends = [sec(0)], marks[1:]
        else:
            specs, ends = [Section(page=dict(pg))], marks
        specs += [sec(i) for i in ends]
        for k in reversed(range(len(ends))):
            sp = specs[k]
            _attach_sectpr(items, ends[k], _sectpr(sp.page, sp.cols, sp.gap, sp.new_page, k == 0, pg, hdr_refs))
        last = specs[-1]
        sect = _sectpr(last.page, last.cols, last.gap, last.new_page, len(specs) == 1, pg, hdr_refs)
        items = [t for t in items if not t.startswith("\x00")]
    else:
        n = int(pg.get("cols") or 1)
        gap = float(pg.get("colgap") or 36.0)
        full = float(pg.get("w") or 595.3) - float(pg.get("ml") or 72) - float(pg.get("mr") or 72)
        sect = _sectpr({}, [max(10.0, (full - gap * (n - 1)) / n)] * n if n > 1 else [], gap, True, True, pg, hdr_refs)
    # footnotes and endnotes: their own parts, with the separators Word expects
    note_parts = []
    for kind, lst in (("footnote", b.foots), ("endnote", b.ends)):
        if not lst:
            continue
        body_notes = (f'<w:{kind} w:type="separator" w:id="-1"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:separator/></w:r></w:p></w:{kind}>'
                      f'<w:{kind} w:type="continuationSeparator" w:id="0"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:r><w:continuationSeparator/></w:r></w:p></w:{kind}>')
        cap = kind.capitalize()
        for nid, text in lst:
            body_notes += (f'<w:{kind} w:id="{nid}"><w:p><w:pPr><w:pStyle w:val="{cap}Text"/></w:pPr><w:r><w:rPr><w:rStyle w:val="{cap}Reference"/></w:rPr>'
                           f'<w:{kind}Ref/></w:r><w:r><w:t xml:space="preserve"> {xesc(_XML_BAD.sub("", text))}</w:t></w:r></w:p></w:{kind}>')
        part = f"{kind}s.xml"
        b.parts.append((part, f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:{kind}s {W_NS}>{body_notes}</w:{kind}s>',
                        f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}s+xml"))
        b.rel(f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}s", part)
        note_parts.append(kind)
    body = "".join(items)
    bgc = str((doc.page or {}).get("bg") or "").lstrip("#")
    bgxml = f'<w:background w:color="{bgc}"/>' if re.fullmatch(r"[0-9a-fA-F]{6}", bgc) else ""
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W_NS}>{bgxml}<w:body>{body}{sect}</w:body></w:document>')
    rels = "".join(f'<Relationship Id="{i}" Type="{t}" Target="{xesc(tg)}"' + (' TargetMode="External"' if ext else "") + "/>"
                   for i, t, tg, ext in b.rels)
    rels += ('<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>'
             '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
             '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>')
    if b.comments:
        rels += ('<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>')
    exts = {n.rsplit(".", 1)[1] for n, _d in b.media}
    ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/><Default Extension="json" ContentType="application/json"/>'
              + "".join(f'<Default Extension="{e}" ContentType="image/{"jpeg" if e == "jpg" else e}"/>' for e in sorted(exts)) +
              '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
              '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
              '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
              '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
              + "".join(f'<Override PartName="/word/{n}" ContentType="{ct}"/>' for n, _x, ct in b.parts)
              + ('<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
                 if b.comments else "") +
              '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{xesc(doc.title or "")}</dc:title><dc:creator>{xesc(doc.author or "")}</dc:creator>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created></cp:coreProperties>')
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ctypes)
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                   + ('<Relationship Id="rId9" Type="http://vidgrab.local/relationships/sources" Target="customXml/vidgrab-sources.json"/>' if doc.sources else "")
                   + '</Relationships>')
        z.writestr("docProps/core.xml", core)
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", _docx_styles(doc.page))
        z.writestr("word/numbering.xml", _numbering(b.nums))
        z.writestr("word/settings.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:settings xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   + ('<w:displayBackgroundShape/>' if bgxml else "") + '<w:defaultTabStop w:val="720"/>'
                   + ('<w:footnotePr><w:footnote w:id="-1"/><w:footnote w:id="0"/></w:footnotePr>' if "footnote" in note_parts else "")
                   + ('<w:endnotePr><w:endnote w:id="-1"/><w:endnote w:id="0"/></w:endnotePr>' if "endnote" in note_parts else "") + '</w:settings>')
        if (doc.page or {}).get("ink"):
            z.writestr("customXml/vidgrab-ink.json", json.dumps(doc.page["ink"], ensure_ascii=False))
        if doc.sources:
            z.writestr("customXml/vidgrab-sources.json", json.dumps(doc.sources, ensure_ascii=False))
        if b.comments:
            author = xesc(doc.author or "Author")
            now_c = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            z.writestr("word/comments.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                       f'<w:comments {W_NS}>' + "".join(
                           f'<w:comment w:id="{i}" w:author="{author}" w:date="{now_c}" w:initials="{author[:2]}"><w:p><w:r>'
                           f'<w:t xml:space="preserve">{xesc(t)}</w:t></w:r></w:p></w:comment>' for i, t in b.comments) + "</w:comments>")
        z.writestr("word/_rels/document.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships '
                   f'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
        for name, xml, _ct in b.parts:
            z.writestr("word/" + name, xml)
        for name, data in b.media:
            z.writestr("word/media/" + name, data)
    return str(out)


# ------------------------------------------------------------------ PDF
def _pdf_header_footer(d, doc, own, margins):
    """Draws the header and footer (with live page numbers worked out here) on every page of a finished PDF."""
    import pymupdf
    n = d.page_count
    ml, mr = margins
    for k, pg in enumerate(d):
        if own.get("first_blank") and k == 0:
            continue
        for zone, paras in (("h", doc.header), ("f", doc.footer)):
            if not paras:
                continue
            html = ""
            for p in paras:
                text = ""
                for r in p.runs:
                    t = {"PAGE": str(k + 1), "NUMPAGES": str(n)}.get(r.field, r.text)
                    t = xesc(t)
                    if r.b:
                        t = f"<b>{t}</b>"
                    if r.i:
                        t = f"<i>{t}</i>"
                    text += t
                al = {"center": "center", "right": "right"}.get(p.align, "left")
                html += f'<p style="margin:0;text-align:{al}">{text or "&#160;"}</p>'
            height = 12.0 * len(paras) + 4
            if zone == "h":
                top = max(8.0, own.get("hdr", 36.0))
                rect = pymupdf.Rect(ml, top, pg.rect.width - mr, top + height)
            else:
                bottom = pg.rect.height - max(8.0, own.get("ftr", 36.0))
                rect = pymupdf.Rect(ml, bottom - height, pg.rect.width - mr, bottom)
            pg.insert_htmlbox(rect, html, css="body{font-family:serif;font-size:9pt;color:#444444;}")


def write_pdf(doc, out, page="A4", fontsize=11, progress=None):
    import pymupdf
    w, h = PAGE_SIZES.get(page, PAGE_SIZES["A4"])
    margin = 46 if w < 450 else 60
    own = doc.page or {}
    if own.get("w") and own.get("h"):                    # the document's own page setup wins over the preset
        w, h = own["w"], own["h"]
        mt, mb, ml, mr = (own.get(k, margin) for k in ("mt", "mb", "ml", "mr"))
    else:
        mt = mb = ml = mr = margin
    mediabox = pymupdf.Rect(0, 0, w, h)
    where = mediabox + (ml, mt, -mr, -mb)
    images = {}

    def src(k, im):
        name = f"img{k}.{im.ext}"
        images[name] = im.data
        return name

    body = to_html(doc, image_src=src, full=True, css=False, fmt=True)
    css = (f"body{{font-family:serif;font-size:{fontsize}pt;line-height:1.35;}} h1{{font-size:{fontsize * 1.8:.1f}pt;margin:0.6em 0 0.3em;}} "
           f"h2{{font-size:{fontsize * 1.45:.1f}pt;margin:0.6em 0 0.3em;}} h3{{font-size:{fontsize * 1.2:.1f}pt;}} "
           "h4,h5,h6{font-size:1em;} p{margin:0 0 0.5em;} table{border-collapse:collapse;margin:0.5em 0;} "
           "td,th{border:1px solid #888888;padding:2px 4px;vertical-align:top;font-size:0.9em;} th{background-color:#eeeeee;} "
           "pre{font-family:monospace;font-size:0.85em;} blockquote{margin-left:1.2em;font-style:italic;} "
           "hr.slide{page-break-before:always;border:0;height:0;}")
    arch = pymupdf.Archive()
    for name, data in images.items():
        arch.add(data, name)
    from . import geez
    body, css = geez.prep(body, css, arch)
    story = pymupdf.Story(html=body, user_css=css, archive=arch)
    marks = []

    def pos(position):
        if position.heading and position.open_close & 1 and position.text:
            marks.append((position.heading, position.text.strip(), position.page_num))

    def rectfn(rect_num, filled):
        return mediabox, where, None

    import io
    buf = io.BytesIO()                                    # in memory: no temp file for Windows to lock
    wr = pymupdf.DocumentWriter(buf)
    story.write(wr, rectfn, pos)
    wr.close()
    del wr, story
    import gc
    gc.collect()
    d = pymupdf.open("pdf", buf.getvalue())
    if doc.header or doc.footer:
        _pdf_header_footer(d, doc, own, (ml, mr))
    toc, last_level = [], 0
    for lvl, text, pno in marks:
        lvl = max(1, min(lvl, last_level + 1)) if toc else 1
        toc.append([lvl, text[:200], pno])
        last_level = lvl
    try:
        if toc:
            d.set_toc(toc)
        d.set_metadata({"title": doc.title or "", "author": doc.author or ""})
    except Exception:  # noqa: BLE001
        pass
    try:
        d.subset_fonts()                                  # keeps files small (the Ethiopic font is big)
    except Exception:  # noqa: BLE001
        pass
    d.save(str(out), garbage=3, deflate=True)
    d.close()
    del d
    gc.collect()
    return str(out)


# ------------------------------------------------------------------ FB2
def write_fb2(doc, out, progress=None):
    parts, bins = [], []

    def runs(rs):
        s = ""
        for r in merge_runs(rs):
            t = xesc(_XML_BAD.sub("", r.text))
            if r.b:
                t = f"<strong>{t}</strong>"
            if r.i:
                t = f"<emphasis>{t}</emphasis>"
            if r.s:
                t = f"<strikethrough>{t}</strikethrough>"
            if r.sup:
                t = f"<sup>{t}</sup>"
            if r.sub:
                t = f"<sub>{t}</sub>"
            s += t
        return s

    depth = 0
    open_secs = 0
    started = False
    for b in doc.blocks:
        if isinstance(b, Para):
            if b.kind == "h":
                lvl = max(1, min(b.level, 5))
                while open_secs >= lvl:
                    parts.append("</section>")
                    open_secs -= 1
                while open_secs < lvl - 1:
                    parts.append("<section>")
                    open_secs += 1
                parts.append("<section>")
                open_secs += 1
                parts.append(f"<title><p>{xesc(b.text)}</p></title>")
                started = True
            elif b.kind == "li":
                parts.append(f"<p>{'• ' if not b.ordered else ''}{runs(b.runs)}</p>")
            elif b.text.strip():
                if not started:
                    parts.append("<section>")
                    open_secs += 1
                    started = True
                parts.append(f"<p>{runs(b.runs)}</p>")
            else:
                parts.append("<empty-line/>")
        elif isinstance(b, Table):
            if not started:
                parts.append("<section>")
                open_secs += 1
                started = True
            rows = "".join("<tr>" + "".join(f'<{"th" if c.header else "td"}>{xesc(c.text)}</{"th" if c.header else "td"}>' for c in r) + "</tr>"
                           for r in b.rows)
            parts.append(f"<table>{rows}</table>")
        elif isinstance(b, Image):
            bid = f"img{len(bins) + 1}.{b.ext}"
            bins.append((bid, b))
            if not started:
                parts.append("<section>")
                open_secs += 1
                started = True
            parts.append(f'<image xmlns:l="http://www.w3.org/1999/xlink" l:href="#{bid}"/>')
    while open_secs > 0:
        parts.append("</section>")
        open_secs -= 1
    author = xesc(doc.author or "Unknown").split(" ", 1)
    first, last = (author[0], author[1]) if len(author) > 1 else (author[0], "")
    xml = ('<?xml version="1.0" encoding="utf-8"?><FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0">'
           f'<description><title-info><genre>prose</genre><author><first-name>{first}</first-name><last-name>{last}</last-name></author>'
           f'<book-title>{xesc(doc.title or "Untitled")}</book-title><lang>{xesc(doc.lang or "en")}</lang></title-info></description>'
           f'<body>{"".join(parts)}</body>'
           + "".join(f'<binary id="{i}" content-type="image/{"jpeg" if im.ext == "jpg" else im.ext}">{base64.b64encode(im.data).decode()}</binary>'
                     for i, im in bins) + "</FictionBook>")
    Path(out).write_text(xml, encoding="utf-8")
    return str(out)


# ------------------------------------------------------------------ RTF
def _rtf_text(t):
    out = []
    for ch in t:
        o = ord(ch)
        if ch in "\\{}":
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\line ")
        elif ch == "\t":
            out.append("\\tab ")
        elif o < 128 and (o >= 32):
            out.append(ch)
        elif o >= 128:
            u = o if o < 32768 else o - 65536
            if o > 0xFFFF:
                hi = 0xD800 + ((o - 0x10000) >> 10)
                lo = 0xDC00 + ((o - 0x10000) & 0x3FF)
                out.append(f"\\u{hi - 65536}?\\u{lo - 65536}?")
            else:
                out.append(f"\\u{u}?")
    return "".join(out)


def write_rtf(doc, out, progress=None):
    """RTF with real structure: heading styles (Word's navigation pane sees them), real bullet and numbered lists that restart
    where they should, bold/italic/colour/size/fonts, links, footnotes, tables with their cell text, and pictures."""
    fonts, colors = ["Times New Roman", "Nyala"], [""]

    def font_no(name):
        if not name:
            return 0
        if name not in fonts:
            fonts.append(name)
        return fonts.index(name)

    def color_no(c):
        c = (c or "").lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", c):
            return 0
        if c not in colors:
            colors.append(c)
        return colors.index(c)

    foot_n = [0]

    def runs(rs, base_size=0.0):
        s = ""
        for r in merge_runs(rs):
            t = _rtf_text(r.text)
            if not t:
                continue
            st = ""
            st += "\\b " if r.b else ""
            st += "\\i " if r.i else ""
            st += "\\ul " if r.u else ""
            st += "\\strike " if r.s else ""
            st += "\\scaps " if r.caps == "small" else ("\\caps " if r.caps == "all" else "")
            st += "\\super " if r.sup else ""
            st += "\\sub " if r.sub else ""
            if r.font:
                st += f"\\f{font_no(r.font)} "
            if r.size and abs(r.size - base_size) > 0.1:
                st += f"\\fs{int(round(r.size * 2))} "
            if r.color and color_no(r.color):
                st += f"\\cf{color_no(r.color)} "
            if r.hl and color_no(r.hl):
                st += f"\\highlight{color_no(r.hl)} "
            if r.field:
                s += "{" + st + "{\\field{\\*\\fldinst " + r.field + "}{\\fldrslt " + t + "}}}"
                continue
            if r.foot:
                foot_n[0] += 1
                s += "{\\super\\chftn}{\\footnote\\pard\\plain{\\super\\chftn} " + _rtf_text(r.foot) + "}"
                continue
            if r.link:
                url = r.link.replace("\\", "\\\\").replace('"', "%22")
                s += '{\\field{\\*\\fldinst HYPERLINK "' + url + '"}{\\fldrslt{\\ul\\cf' + str(color_no("#0563c1") or 1) + " " + st + t + "}}}"
                color_no("#0563c1")
                continue
            s += "{" + st + t + "}" if st else t
        return s

    def picture(im):
        w, h = im.width or 300, im.height or 200
        wg, hg = w * 15, h * 15
        if wg > 8800:
            hg, wg = int(hg * 8800 / wg), 8800
        kind = "jpegblip" if im.ext in ("jpg", "jpeg") else "pngblip"
        if im.ext not in ("jpg", "jpeg", "png"):
            return ""
        hexs = im.data.hex()
        hexs = "\n".join(hexs[i:i + 120] for i in range(0, len(hexs), 120))
        return f"\\pard\\sa120{{\\pict\\{kind}\\picw{w}\\pich{h}\\picwgoal{wg}\\pichgoal{hg}\n{hexs}}}\\par\n"

    def pfmt(b):
        """Spacing, indents, lines and shading a paragraph carries from its file, as RTF control words."""
        f = getattr(b, "fmt", None) or {}
        x = ""
        for key, cw in (("before", "\\sb"), ("after", "\\sa"), ("left", "\\li"), ("right", "\\ri"), ("first", "\\fi")):
            if key in f:
                x += f"{cw}{int(round(f[key] * 20))}"
        if f.get("exact"):
            x += f"\\sl-{int(round(f['exact'] * 20))}\\slmult0"
        elif f.get("line"):
            x += f"\\sl{int(round(f['line'] * 240))}\\slmult1"
        for k, cw in (("t", "\\brdrt"), ("l", "\\brdrl"), ("b", "\\brdrb"), ("r", "\\brdrr")):
            if k in (f.get("bdr") or {}):
                w, col, gap = f["bdr"][k]
                x += f"{cw}\\brdrs\\brdrw{max(5, int(round(w * 20)))}\\brdrcf{color_no(col) or 1}\\brsp{int(round(gap * 20))}"
        if f.get("shade") and color_no(f["shade"]):
            x += f"\\cbpat{color_no(f['shade'])}"
        return x

    body = []
    lists = []                         # [(listid, ordered)]
    overrides = []                     # [(ls, listid)]
    cur_list = {"ordered": None, "ls": 0}
    for b in doc.blocks:
        if not (isinstance(b, Para) and b.kind == "li"):
            cur_list["ordered"] = None
        if isinstance(b, Para):
            if b.kind == "h":
                lv = max(1, min(b.level, 6))
                size = {1: 40, 2: 34, 3: 30, 4: 26, 5: 24, 6: 24}[lv]
                body.append(f"\\pard\\s{lv}\\outlinelevel{lv - 1}\\sb240\\sa120\\keepn{pfmt(b)}{{\\b\\fs{size} {runs(b.runs, size / 2)}}}\\par\n")
            elif b.kind == "li":
                if cur_list["ordered"] is None or cur_list["ordered"] != bool(b.ordered) or (b.ordered and False):
                    lid = len(lists) + 1
                    if not b.ordered and any(not o for _i, o in lists):
                        lid = next(i for i, o in lists if not o)          # bullet lists all share one definition
                    else:
                        lists.append((lid, bool(b.ordered)))
                    cur_list = {"ordered": bool(b.ordered), "ls": len(overrides) + 1}
                    overrides.append((cur_list["ls"], lid))
                lv = max(0, min(b.level, 8))
                body.append(f"\\pard\\plain\\ls{cur_list['ls']}\\ilvl{lv}\\li{720 + 360 * lv}\\fi-360\\sa60 {runs(b.runs)}\\par\n")
            elif b.kind == "code":
                body.append("\\pard\\li360{\\f0\\fs20 " + _rtf_text(b.text) + "}\\par\n")
            elif b.kind == "quote":
                body.append(f"\\pard\\li720\\ri720\\sa120{{\\i {runs(b.runs)}}}\\par\n")
            else:
                al = {"center": "\\qc", "right": "\\qr", "justify": "\\qj"}.get(b.align, "")
                body.append(f"\\pard{al}\\sa120{pfmt(b)} {runs(b.runs)}\\par\n")
        elif isinstance(b, Image):
            body.append(picture(b))
        elif isinstance(b, Table):
            ncols = max((sum(c.colspan for c in r) for r in b.rows), default=1) or 1
            have_w = bool(b.widths) and len(b.widths) == ncols
            grid = [int(round(w * 20)) for w in b.widths] if have_w else [9000 // ncols] * ncols
            line = {None: (5, "#808080"), True: (10, "#000000"), False: None}[b.borders if b.borders in (None, True, False) else None]

            def edge(cw, spec):
                if not spec or spec == "?":
                    return f"{cw}\\brdrnil"
                return f"{cw}\\brdrs\\brdrw{max(5, int(round(spec[0] * 20)))}\\brdrcf{color_no(spec[1]) or 1}"
            for ri, r in enumerate(b.rows):
                pad = next((c.pad for c in r if c.pad), None)
                row = "\\trowd" + (f"\\trleft{int(round(b.left * 20))}" if b.left else "") + "\\trgaph" + str(int(round((pad[1] if pad and pad[1] is not None else 5.4) * 20)))
                if pad:
                    for cw, v in zip(("t", "l", "b", "r"), pad):
                        if v is not None:
                            row += f"\\trpadd{cw}{int(round(v * 20))}\\trpaddf{cw}3"
                if ri < getattr(b, "head", 0):
                    row += "\\trhdr"
                if len(b.rows) == 1 or have_w:
                    row += "\\trkeep"
                if ri < len(b.heights) and b.heights[ri]:
                    row += f"\\trrh{int(round(b.heights[ri] * 20))}"
                body.append(row)
                total, col = int(round(b.left * 20)) if b.left else 0, 0
                for c in r:
                    total += sum(grid[col:col + c.colspan])
                    col += c.colspan
                    if c.borders is not None:
                        bd = "".join(edge(cw, c.borders.get(k)) for k, cw in (("t", "\\clbrdrt"), ("l", "\\clbrdrl"), ("b", "\\clbrdrb"), ("r", "\\clbrdrr")))
                    elif line:
                        bd = "".join(f"{cw}\\brdrs\\brdrw{line[0]}\\brdrcf{color_no(line[1]) or 1}" for cw in ("\\clbrdrt", "\\clbrdrl", "\\clbrdrb", "\\clbrdrr"))
                    else:
                        bd = "".join(f"{cw}\\brdrnil" for cw in ("\\clbrdrt", "\\clbrdrl", "\\clbrdrb", "\\clbrdrr"))
                    fill = c.fill or ("#eeeeee" if c.header and not have_w else "")
                    shade = f"\\clcbpat{color_no(fill)}" if fill and color_no(fill) else ""
                    va = {"center": "\\clvertalc", "bottom": "\\clvertalb"}.get(c.valign, "")
                    vm = "\\clvmrg" if c.vmerge else ("\\clvmgf" if c.rowspan > 1 else "")
                    body.append(f"{vm}{bd}{va}{shade}\\cellx{total}")
                for c in r:
                    paras = [x for x in c.blocks if isinstance(x, Para)]
                    cells = []
                    for x in paras:
                        al = {"center": "\\qc", "right": "\\qr", "justify": "\\qj"}.get(x.align, "")
                        rr = [Run(x.text, b=True)] if c.header and not c.fill and not any(q.b for q in x.runs) else x.runs
                        cells.append(f"\\pard\\intbl{al}{pfmt(x) or ''} {runs(rr)}")
                    inner = "\\par ".join(cells) if cells else f"\\pard\\intbl {_rtf_text(c.text)}"
                    body.append(f"{inner}\\cell")
                body.append("\\row\n")
            body.append("\\pard\\par\n")
        elif isinstance(b, Rule):
            body.append("\\page\n" if b.page else "\\pard\\brdrb\\brdrs\\brdrw10\\par\n")
    # header: fonts, colours, heading styles, lists
    head = ["{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl" + "".join(f"{{\\f{i}\\fnil {_rtf_text(n)};}}" for i, n in enumerate(fonts)) + "}"]
    head.append("{\\colortbl;" + "".join(f"\\red{int(c[1:3], 16)}\\green{int(c[3:5], 16)}\\blue{int(c[5:7], 16)};" for c in colors[1:]) + "}")
    sheet = "{\\stylesheet{\\s0 Normal;}"
    for lv, size in zip(range(1, 7), (40, 34, 30, 26, 24, 24)):
        sheet += f"{{\\s{lv}\\sbasedon0\\snext0\\outlinelevel{lv - 1}\\sb240\\sa120\\keepn\\b\\fs{size} heading {lv};}}"
    head.append(sheet + "}")
    if lists:
        lt = "{\\*\\listtable"
        for lid, ordered in lists:
            lt += f"{{\\list\\listtemplateid{lid}\\listhybrid" if False else f"{{\\list\\listtemplateid{lid}"
            for i in range(9):
                if ordered:
                    text, nfc = f"{{\\leveltext\\'02\\'0{i}.;}}{{\\levelnumbers\\'01;}}", 0
                else:
                    text, nfc = "{\\leveltext\\'01\\u8226 ?;}{\\levelnumbers;}", 23
                lt += f"{{\\listlevel\\levelnfc{nfc}\\leveljc0\\levelstartat1\\levelfollow0{text}\\fi-360\\li{720 + 360 * i}}}"
            lt += f"\\listid{lid}}}"
        lt += "}{\\*\\listoverridetable" + "".join(f"{{\\listoverride\\listid{lid}\\listoverridecount0\\ls{ls}}}" for ls, lid in overrides) + "}"
        head.append(lt)
    pg = doc.page or {}
    if pg.get("w") and pg.get("h"):
        head.append(f"\\paperw{int(pg['w'] * 20)}\\paperh{int(pg['h'] * 20)}\\margl{int((pg.get('ml') or 72) * 20)}"
                    f"\\margr{int((pg.get('mr') or 72) * 20)}\\margt{int((pg.get('mt') or 72) * 20)}\\margb{int((pg.get('mb') or 72) * 20)}")
    def hf(paras, kind):
        x = ""
        for p in paras:
            al = {"center": "\\qc", "right": "\\qr", "justify": "\\qj"}.get(p.align, "")
            x += f"\\pard\\plain{al} " + runs(p.runs) + "\\par"
        return "{\\" + kind + " " + x + "}" if x else ""
    if doc.header or doc.footer:
        head.append(f"\\headery{int((pg.get('hdr') or 36) * 20)}\\footery{int((pg.get('ftr') or 36) * 20)}")
        if pg.get("first_blank"):
            head.append("\\titlepg")
        head.append(hf(doc.header, "header") + hf(doc.footer, "footer"))
    out_text = "".join(head) + "\\uc1\n" + "".join(body) + "}"
    Path(out).write_bytes(out_text.encode("ascii", "replace"))
    return str(out)


# ------------------------------------------------------------------ text-like
def write_txt(doc, out, progress=None):
    Path(out).write_text(to_text(doc), encoding="utf-8")
    return str(out)


def write_md(doc, out, progress=None):
    Path(out).write_text(to_markdown(doc), encoding="utf-8")
    return str(out)


def write_html(doc, out, progress=None):
    Path(out).write_text(to_html(doc, fmt=True), encoding="utf-8")
    return str(out)


def write_odt(doc, out, progress=None):
    from .docwrite_odt import write_odt as _w
    return _w(doc, out, progress)


WRITERS = {"epub": write_epub, "docx": write_docx, "odt": write_odt, "pdf": write_pdf, "fb2": write_fb2, "rtf": write_rtf, "txt": write_txt,
           "md": write_md, "html": write_html}
