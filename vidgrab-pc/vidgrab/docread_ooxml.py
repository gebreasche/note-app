"""Readers for the modern Office files: DOCX (Word), PPTX (PowerPoint), XLSX (Excel) — no outside program needed."""
import datetime as _dt
import json
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET

from .docmodel import Cell, Doc, Image, Para, Rule, Run, Table, clean, make_image, merge_runs, para, roman
from .media import MediaError

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
MAX_SHEET_ROWS = 20000
MAX_IMAGE_BYTES = 12_000_000


def _xml(z, name):
    try:
        return ET.fromstring(z.read(name))
    except KeyError:
        return None
    except ET.ParseError:
        raise MediaError("This file is damaged (its inner XML can't be read).")


def _open_zip(path):
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise MediaError("This file is damaged, or it is protected with a password (which can't be opened here).")
    if "EncryptedPackage" in z.namelist():
        raise MediaError("This file is password-protected.")
    return z


def _rels(z, part):
    """relationship id -> (target path inside the zip, is_external, type)"""
    d, base = posixpath.split(part)
    root = _xml(z, posixpath.join(d, "_rels", base + ".rels"))
    out = {}
    if root is None:
        return out
    for r in root.findall(PKG + "Relationship"):
        ext = r.get("TargetMode") == "External"
        t = r.get("Target", "")
        if not ext:
            t = posixpath.normpath(t.lstrip("/")) if t.startswith("/") else posixpath.normpath(posixpath.join(d, t))
        out[r.get("Id")] = (t, ext, r.get("Type", ""))
    return out


def _image_from(z, path):
    try:
        info = z.getinfo(path)
    except KeyError:
        return None
    if info.file_size > MAX_IMAGE_BYTES:
        return None
    return make_image(z.read(path))


HIGHLIGHTS = {"yellow": "#ffff00", "green": "#00ff00", "cyan": "#00ffff", "magenta": "#ff00ff", "blue": "#0000ff",
              "red": "#ff0000", "darkBlue": "#000080", "darkCyan": "#008080", "darkGreen": "#008000", "darkMagenta": "#800080",
              "darkRed": "#800000", "darkYellow": "#808000", "darkGray": "#808080", "lightGray": "#c0c0c0"}


def _flag(el, tag):
    e = el.find(W + tag) if el is not None else None
    if e is None:
        return False
    return (e.get(W + "val") or "true").lower() not in ("0", "false", "off", "none")


# ------------------------------------------------------------------ DOCX
class _Docx:
    def __init__(self, z):
        self.z = z
        self.doc = Doc()
        self.rels = _rels(z, "word/document.xml")
        self.styles = {}                       # id -> (name, basedOn, outline)
        self.num = {}                          # numId -> {ilvl: ordered?}
        self.skipped_images = 0
        self.comments = self._load_comments()
        self.open_comments = []                # ids of comment ranges currently open while reading
        self._load_styles()
        self._load_numbering()
        self.fn, self.en = self._load_notes("word/footnotes.xml"), self._load_notes("word/endnotes.xml")
        self.fn_n = self.en_n = 0
        self.fstack = []                       # complex fields being read: {"instr", "stage"}
        self.simple = ""                       # the instruction of the fldSimple being read
        self.cite = ""
        self.sect = ""
        self.xe = ""
        self.cc = ""
        self.rev = ""
        self.bms = []                          # bookmark events of the paragraph being read: [name, start chars, end chars]
        self.toc_end = False
        self.toc_start = ""
        self.chars = 0

    def _load_notes(self, part):
        root = _xml(self.z, part)
        out = {}
        if root is not None:
            for n in list(root):
                if n.get(W + "type") in ("separator", "continuationSeparator", "continuationNotice"):
                    continue
                text = " ".join("".join(t.text or "" for t in p.iter(W + "t")) for p in n.findall(W + "p")).strip()
                if n.get(W + "id") is not None:
                    out[n.get(W + "id")] = text
        return out

    @staticmethod
    def field_of(instr):
        """The instruction worth keeping from a field's code ("" for any other kind of field)."""
        toks = instr.strip().split()
        if not toks:
            return ""
        k = toks[0].upper()
        if k in ("PAGE", "NUMPAGES"):
            return k
        if k == "MERGEFIELD" and len(toks) > 1:
            return f"MERGEFIELD {toks[1].strip(chr(34))}"
        if k == "SEQ" and len(toks) > 1:
            return f"SEQ {toks[1]}"
        if k in ("REF", "PAGEREF") and len(toks) > 1:
            return f"{k} {toks[1]} \\h"
        return ""

    def cur_field(self):
        if self.simple:
            return self.simple
        for f in reversed(self.fstack):
            if f["stage"] == "result" and f["field"]:
                return f["field"]
        return ""

    def _load_comments(self):
        root = _xml(self.z, "word/comments.xml")
        out = {}
        if root is not None:
            for c in root.findall(W + "comment"):
                text = " ".join("".join(t.text or "" for t in p.iter(W + "t")) for p in c.findall(W + "p")).strip()
                if text and c.get(W + "id") is not None:
                    out[c.get(W + "id")] = text
        return out

    def _note(self):
        return " | ".join(self.comments[i] for i in self.open_comments if i in self.comments)

    def _load_styles(self):
        root = _xml(self.z, "word/styles.xml")
        if root is None:
            return
        for s in root.findall(W + "style"):
            sid = s.get(W + "styleId")
            n = s.find(W + "name")
            b = s.find(W + "basedOn")
            ol = s.find(f"{W}pPr/{W}outlineLvl")
            num = s.find(f"{W}pPr/{W}numPr/{W}numId")
            self.styles[sid] = ((n.get(W + "val") if n is not None else "") or "", b.get(W + "val") if b is not None else None,
                                int(ol.get(W + "val")) if ol is not None and (ol.get(W + "val") or "").isdigit() else None,
                                num.get(W + "val") if num is not None else None)

    def _load_numbering(self):
        root = _xml(self.z, "word/numbering.xml")
        if root is None:
            return
        absn = {}
        for a in root.findall(W + "abstractNum"):
            lv = {}
            for l in a.findall(W + "lvl"):
                f = l.find(W + "numFmt")
                fmt = f.get(W + "val") if f is not None else "bullet"
                lv[int(l.get(W + "ilvl", "0"))] = fmt not in ("bullet", "none")
            absn[a.get(W + "abstractNumId")] = lv
        for n in root.findall(W + "num"):
            a = n.find(W + "abstractNumId")
            if a is not None:
                self.num[n.get(W + "numId")] = absn.get(a.get(W + "val"), {})

    def style_chain(self, sid):
        seen = 0
        while sid and seen < 12:
            info = self.styles.get(sid)
            if not info:
                return
            yield info
            sid = info[1]
            seen += 1

    # --- paragraphs
    def heading_level(self, ppr):
        sid = None
        if ppr is not None:
            e = ppr.find(W + "pStyle")
            sid = e.get(W + "val") if e is not None else None
            ol = ppr.find(W + "outlineLvl")
            if ol is not None and (ol.get(W + "val") or "").isdigit() and int(ol.get(W + "val")) < 9:
                return int(ol.get(W + "val")) + 1
        for name, _b, outline, _n in self.style_chain(sid):
            m = re.match(r"(?i)heading\s*(\d)", name or "")
            if m:
                return int(m.group(1))
            if (name or "").lower() == "title":
                return 1
            if (name or "").lower() == "subtitle":
                return 2
            if outline is not None and outline < 9:
                return outline + 1
        return 0

    def list_info(self, ppr):
        """-> (is list item, ordered, level)"""
        num_id, ilvl = None, 0
        if ppr is not None:
            n = ppr.find(f"{W}numPr/{W}numId")
            if n is not None:
                num_id = n.get(W + "val")
            l = ppr.find(f"{W}numPr/{W}ilvl")
            if l is not None and (l.get(W + "val") or "").isdigit():
                ilvl = int(l.get(W + "val"))
            e = ppr.find(W + "pStyle")
            if num_id is None and e is not None:
                for info in self.style_chain(e.get(W + "val")):
                    if info[3]:
                        num_id = info[3]
                        break
        if num_id in (None, "0"):
            return False, False, 0
        return True, bool(self.num.get(num_id, {}).get(ilvl, False)), ilvl

    def run_style(self, rpr, base=None):
        d = self._run_basic(rpr)
        if rpr is not None:
            c = rpr.find(W + "color")
            v = (c.get(W + "val") or "") if c is not None else ""
            if re.fullmatch(r"[0-9A-Fa-f]{6}", v) and v.upper() not in ("000000",):
                d["color"] = "#" + v.lower()
            z = rpr.find(W + "sz")
            if z is not None and (z.get(W + "val") or "").isdigit():
                d["size"] = int(z.get(W + "val")) / 2
            f = rpr.find(W + "rFonts")
            if f is not None:
                name = f.get(W + "ascii") or f.get(W + "hAnsi") or ""
                if name:
                    d["font"] = name
            sh = rpr.find(W + "shd")
            hv = (sh.get(W + "fill") or "") if sh is not None else ""
            if re.fullmatch(r"[0-9A-Fa-f]{6}", hv):
                d["hl"] = "#" + hv.lower()
            else:
                h = rpr.find(W + "highlight")
                if h is not None and h.get(W + "val") in HIGHLIGHTS:
                    d["hl"] = HIGHLIGHTS[h.get(W + "val")]
        return d

    def _run_basic(self, rpr):
        return dict(caps="small" if _flag(rpr, "smallCaps") else ("all" if _flag(rpr, "caps") else ""),
                    fx=",".join(k for k in ("outline", "shadow") if _flag(rpr, k)),
                    b=_flag(rpr, "b"), i=_flag(rpr, "i"), u=(rpr is not None and rpr.find(W + "u") is not None
                    and rpr.find(W + "u").get(W + "val") not in (None, "none")), s=_flag(rpr, "strike"),
                    sup=(rpr is not None and (rpr.find(W + "vertAlign") is not None) and
                         rpr.find(W + "vertAlign").get(W + "val") == "superscript"),
                    sub=(rpr is not None and (rpr.find(W + "vertAlign") is not None) and
                         rpr.find(W + "vertAlign").get(W + "val") == "subscript"))

    def inline(self, el, runs, blocks, link=""):
        for ch in el:
            t = ch.tag
            if t == W + "r":
                st = self.run_style(ch.find(W + "rPr"))
                text = []

                def flush():
                    if text:
                        t = clean("".join(text))
                        self.chars += len(t)
                        runs.append(Run(t, link=link, note=self._note(), field=self.cur_field(), cite=self.cite, xe=self.xe, cc=self.cc, rev=self.rev, **st))
                        text.clear()

                for x in ch:
                    if x.tag == W + "fldChar":
                        flush()
                        kind = x.get(W + "fldCharType")
                        if kind == "begin":
                            self.fstack.append({"instr": "", "stage": "instr", "field": ""})
                        elif kind == "separate" and self.fstack:
                            f = self.fstack[-1]
                            f["stage"] = "result"
                            f["field"] = self.field_of(f["instr"])
                            if f["instr"].strip().upper().startswith("TOC"):
                                self.toc_start = f["instr"].strip()
                        elif kind == "end" and self.fstack:
                            f = self.fstack.pop()
                            if f["instr"].strip().upper().startswith("TOC"):
                                self.toc_end = True
                    elif x.tag == W + "instrText":
                        if self.fstack and self.fstack[-1]["stage"] == "instr":
                            self.fstack[-1]["instr"] += x.text or ""
                    elif x.tag in (W + "footnoteReference", W + "endnoteReference"):
                        flush()
                        end = x.tag == W + "endnoteReference"
                        nid = x.get(W + "id")
                        if end:
                            self.en_n += 1
                            mark, body = roman(self.en_n), self.en.get(nid, "")
                        else:
                            self.fn_n += 1
                            mark, body = str(self.fn_n), self.fn.get(nid, "")
                        self.chars += len(mark)
                        runs.append(Run(mark, sup=True, foot=body or "(note)", fend=end, size=st.get("size", 0.0)))
                    elif x.tag == W + "t" or (x.tag == W + "delText" and self.rev.startswith("del")):
                        text.append(x.text or "")
                    elif x.tag in (W + "tab", W + "ptab"):
                        text.append("\t")
                    elif x.tag in (W + "br", W + "cr"):
                        if x.get(W + "type") == "page" or (x.get(W + "type") == "column" and self.sect):
                            flush()
                            blocks.append("PAGEBREAK:" + self.sect if self.sect else "PAGEBREAK")
                        else:
                            text.append("\n")
                    elif x.tag == W + "noBreakHyphen":
                        text.append("\u2011")
                    elif x.tag == W + "sym":
                        pass
                    elif x.tag in (W + "drawing", W + "pict", "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"):
                        flush()
                        self.picture(x, blocks)
                flush()
            elif t == W + "bookmarkStart":
                name = ch.get(W + "name") or ""
                if name and not name.startswith("_GoBack"):
                    self.bms.append([name, self.chars, None, ch.get(W + "id")])
            elif t == W + "bookmarkEnd":
                for b in self.bms:
                    if b[2] is None and b[3] == ch.get(W + "id"):
                        b[2] = self.chars
            elif t == W + "commentRangeStart":
                self.open_comments.append(ch.get(W + "id"))
            elif t == W + "commentRangeEnd":
                if ch.get(W + "id") in self.open_comments:
                    self.open_comments.remove(ch.get(W + "id"))
            elif t == W + "hyperlink":
                rid = ch.get(R + "id")
                target = self.rels.get(rid, ("", True, ""))[0] if rid else ("#" + (ch.get(W + "anchor") or ""))
                self.inline(ch, runs, blocks, target if isinstance(target, str) else "")
            elif t == W + "fldSimple":
                prev, self.simple = self.simple, self.field_of(ch.get(W + "instr") or "")
                self.inline(ch, runs, blocks, link)
                self.simple = prev
            elif t == W + "sdt":
                tag = ch.find(f"{W}sdtPr/{W}tag")
                val = (tag.get(W + "val") or "") if tag is not None else ""
                prev, prev_xe, prev_cc = self.cite, self.xe, self.cc
                if val.startswith("vgcite:"):
                    self.cite = val[7:]
                elif val.startswith("vgxe:"):
                    self.xe = val[5:]
                elif val.startswith("vgcc:"):
                    self.cc = val[5:]
                elif val.startswith("vgsect:"):
                    self.sect = val[7:]
                    if self.sect == "continuous":
                        blocks.append("PAGEBREAK:continuous")
                self.inline(ch, runs, blocks, link)
                self.sect = "" if val.startswith("vgsect:") else self.sect
                self.cite, self.xe, self.cc = prev, prev_xe, prev_cc
            elif t in (W + "ins", W + "del") and KEEP_REVISIONS:
                prev, self.rev = self.rev, f"{'ins' if t == W + 'ins' else 'del'}|{ch.get(W + 'author') or ''}|{ch.get(W + 'date') or ''}"
                self.inline(ch, runs, blocks, link)
                self.rev = prev
            elif t in (W + "ins", W + "smartTag", W + "sdtContent", W + "customXml"):
                self.inline(ch, runs, blocks, link)
            elif t == "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent":
                self.picture(ch, blocks)

    def picture(self, el, blocks):
        mc = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
        if el.tag == mc + "AlternateContent":
            choice = el.find(mc + "Choice")
            el = choice if choice is not None else el
        for tb in el.iter(W + "txbxContent"):                  # text boxes and shapes with words in them
            self.body(tb, blocks)
        for blip in el.iter(A + "blip"):
            rid = blip.get(R + "embed") or blip.get(R + "link")
            tgt = self.rels.get(rid)
            if tgt and not tgt[1]:
                im = _image_from(self.z, tgt[0])
                if im:
                    _picture_details(el, im)
                    blocks.append(im)
                else:
                    self.skipped_images += 1
            return
        for im in el.iter("{urn:schemas-microsoft-com:vml}imagedata"):
            tgt = self.rels.get(im.get(R + "id"))
            if tgt and not tgt[1]:
                img = _image_from(self.z, tgt[0])
                if img:
                    blocks.append(img)
                else:
                    self.skipped_images += 1
            return

    def paragraph(self, p, out):
        ppr = p.find(W + "pPr")
        runs, extra = [], []
        self.bms, self.chars, self.toc_start, self.toc_end = [], 0, "", False
        self.inline(p, runs, extra)
        total_chars = sum(len(r.text) for r in runs)
        runs = merge_runs(runs)
        extra_fmt = self._ref_fmt(ppr, runs, total_chars, out)
        lvl = self.heading_level(ppr)
        is_li, ordered, ilvl = self.list_info(ppr)
        jc = ppr.find(W + "jc") if ppr is not None else None
        align = {"center": "center", "right": "right", "both": "justify", "end": "right"}.get(jc.get(W + "val") if jc is not None else "", "")
        text = "".join(r.text for r in runs)
        if lvl and text.strip():
            for r in runs:
                r.b = r.i = False
            out.append(Para(runs, "h", min(lvl, 6), fmt={**{k: v for k, v in self.para_fmt(ppr).items() if k in ("bdr", "shade")},
                                                          **{k: v for k, v in extra_fmt.items() if k in ("bm", "bmruns")}}))
        elif is_li and text.strip():
            out.append(Para(runs, "li", min(ilvl, 5), ordered))
        elif text or not extra:
            out.append(Para(runs, "p", 1, False, align, fmt={**self.para_fmt(ppr), **extra_fmt}))
        for e in extra:
            out.append(Rule(True, e[10:]) if isinstance(e, str) and e.startswith("PAGEBREAK:") else Rule(True) if e == "PAGEBREAK" else e)

    def _style_name(self, ppr):
        e = ppr.find(W + "pStyle") if ppr is not None else None
        sid = e.get(W + "val") if e is not None else ""
        info = self.styles.get(sid)
        return ((info[0] if info else "") or sid or "").lower().replace("_", " ")

    def _ref_fmt(self, ppr, runs, total_chars, out):
        """Bookmarks, captions, contents entries, bibliography entries: the reference features of one paragraph."""
        f = {}
        if self.bms:
            name, start, end, _i = self.bms[0]
            f["bm"] = name
            if start == 0 and end is not None and 0 < end < total_chars:
                k, acc = 0, 0
                for r in runs:
                    acc += len(r.text)
                    k += 1
                    if acc >= end:
                        break
                if acc == end:
                    f["bmruns"] = k
        sn = self._style_name(ppr)
        text = "".join(r.text for r in runs).strip()
        if sn == "caption":
            m = re.match(r"([^\d:.\-\u2013]+?)\s*\d", text)
            f["cap"] = (m.group(1).strip() if m else "Figure") or "Figure"
        elif re.fullmatch(r"toc \d", sn):
            f["toc"] = int(sn[-1])
        elif sn == "table of figures":
            f["tof"] = True
        elif sn == "bibliography":
            f["bib"] = True
        if f.get("toc") or f.get("tof"):
            link = next((r.link for r in runs if r.link.startswith("#")), "")
            if link:
                f["tocbm"] = link[1:]
            for r in runs:
                r.link = ""
            if self.toc_start:
                f["tocstart"] = self.toc_start
        if self.toc_end:
            tgt = f if (f.get("toc") or f.get("tof")) else (out[-1].fmt if out and isinstance(out[-1], Para) else None)
            if tgt is not None:
                tgt["tocend"] = True
        return f

    @staticmethod
    def para_fmt(ppr):
        """Spacing and indents written in the paragraph itself (points; `line` as a multiple of a single line)."""
        f = {}
        if ppr is None:
            return f
        pb = ppr.find(W + "pBdr")
        if pb is not None:                                   # lines above/below/beside the paragraph: (width pt, colour, gap pt)
            bd = {}
            for key, name in (("t", "top"), ("l", "left"), ("b", "bottom"), ("r", "right")):
                e = pb.find(W + name)
                if e is not None and (e.get(W + "val") or "nil") not in ("nil", "none"):
                    col = (e.get(W + "color") or "000000").strip("#")
                    try:
                        bd[key] = (max(0.25, int(e.get(W + "sz") or 4) / 8.0), "#" + (col if re.fullmatch(r"[0-9a-fA-F]{6}", col) else "000000").lower(),
                                   float(e.get(W + "space") or 0))
                    except ValueError:
                        pass
            if bd:
                f["bdr"] = bd
        sd = ppr.find(W + "shd")
        if sd is not None and re.fullmatch(r"[0-9a-fA-F]{6}", (sd.get(W + "fill") or "")) and (sd.get(W + "val") or "clear") != "nil":
            f["shade"] = "#" + sd.get(W + "fill").lower()
        tb = ppr.find(W + "tabs")
        if tb is not None:
            stops = []
            for t in tb.findall(W + "tab"):
                al = {"left": "left", "start": "left", "num": "left", "center": "center", "right": "right", "end": "right", "decimal": "decimal"}.get(t.get(W + "val") or "left")
                pos = t.get(W + "pos")
                if al and pos and re.fullmatch(r"-?\d+", pos) and int(pos) > 0:
                    ld = {"dot": "dot", "hyphen": "hyphen", "underscore": "underscore", "heavy": "underscore", "middleDot": "dot"}.get(t.get(W + "leader") or "", "")
                    stops.append((int(pos) / 20, al, ld))
            if stops:
                f["tabs"] = sorted(stops)
        sp = ppr.find(W + "spacing")
        num = lambda v: int(v) if v is not None and re.fullmatch(r"-?\d+", v) else None      # noqa: E731
        if sp is not None:
            b, a, ln = num(sp.get(W + "before")), num(sp.get(W + "after")), num(sp.get(W + "line"))
            if b is not None:
                f["before"] = b / 20
            if a is not None:
                f["after"] = a / 20
            if ln:
                if sp.get(W + "lineRule") == "atLeast":
                    f["atleast"] = ln / 20
                elif sp.get(W + "lineRule") == "exact":
                    f["exact"] = ln / 20
                else:
                    f["line"] = round(ln / 240, 2)
        ind = ppr.find(W + "ind")
        if ind is not None:
            for key, names in (("left", ("left", "start")), ("right", ("right", "end"))):
                for n in names:
                    v = num(ind.get(W + n))
                    if v is not None:
                        f[key] = v / 20
                        break
            fl, hg = num(ind.get(W + "firstLine")), num(ind.get(W + "hanging"))
            if hg:
                f["first"] = -hg / 20
            elif fl:
                f["first"] = fl / 20
        return f

    @staticmethod
    def _side_borders(el):
        """<w:tcBorders>/<w:tblBorders> -> {"t"|"l"|"b"|"r": (pt, "#rrggbb") | None}; None when the element gives nothing."""
        if el is None:
            return None
        out = {}
        for key, names in (("t", ("top",)), ("l", ("left", "start")), ("b", ("bottom",)), ("r", ("right", "end"))):
            for n in names:
                b = el.find(W + n)
                if b is None:
                    continue
                v = b.get(W + "val") or ""
                if v in ("nil", "none", ""):
                    out[key] = None
                else:
                    try:
                        sz = int(b.get(W + "sz") or 4) / 8.0
                    except ValueError:
                        sz = 0.5
                    col = (b.get(W + "color") or "auto").strip("#")
                    out[key] = (max(0.25, sz), "#" + col.lower() if re.fullmatch(r"[0-9a-fA-F]{6}", col) else "#000000")
                break
        return out or None

    @staticmethod
    def _margins(el):
        if el is None:
            return None
        v = []
        for n in ("top", "left", "bottom", "right"):
            m = el.find(W + n)
            try:
                v.append(int(m.get(W + "w")) / 20.0 if m is not None else None)
            except (TypeError, ValueError):
                v.append(None)
        return tuple(v) if any(x is not None for x in v) else None

    def table(self, tbl):
        rows, heights = [], []
        head, still = 0, True
        tpr = tbl.find(W + "tblPr")
        tb_borders = self._side_borders(tpr.find(W + "tblBorders") if tpr is not None else None)
        tb_pad = self._margins(tpr.find(W + "tblCellMar") if tpr is not None else None)
        ind = tpr.find(W + "tblInd") if tpr is not None else None
        left = 0.0
        if ind is not None and (ind.get(W + "type") or "dxa") == "dxa":
            try:
                left = int(ind.get(W + "w")) / 20.0
            except (TypeError, ValueError):
                left = 0.0
        grid = []
        for gc in (tbl.find(W + "tblGrid") if tbl.find(W + "tblGrid") is not None else []):
            try:
                grid.append(int(gc.get(W + "w")) / 20.0)
            except (TypeError, ValueError):
                grid.append(0.0)
        for tr in tbl.findall(W + "tr"):
            trp = tr.find(W + "trPr")
            if still and trp is not None and trp.find(W + "tblHeader") is not None:
                head += 1
            else:
                still = False
            hv = 0.0
            if trp is not None and trp.find(W + "trHeight") is not None:
                try:
                    hv = int(trp.find(W + "trHeight").get(W + "val")) / 20.0
                except (TypeError, ValueError):
                    hv = 0.0
            cells = []
            for tc in tr.findall(W + "tc"):
                pr = tc.find(W + "tcPr")
                span, fill, valign, vm, cb, cp = 1, "", "", "", None, None
                if pr is not None:
                    gs = pr.find(W + "gridSpan")
                    if gs is not None and (gs.get(W + "val") or "").isdigit():
                        span = max(1, int(gs.get(W + "val")))
                    sh = pr.find(W + "shd")
                    if sh is not None:
                        f = (sh.get(W + "fill") or "").strip("#")
                        if re.fullmatch(r"[0-9a-fA-F]{6}", f) and (sh.get(W + "val") or "clear") != "nil":
                            fill = "#" + f.lower()
                    va = pr.find(W + "vAlign")
                    if va is not None and va.get(W + "val") in ("center", "bottom"):
                        valign = va.get(W + "val")
                    vme = pr.find(W + "vMerge")
                    if vme is not None:
                        vm = "restart" if vme.get(W + "val") == "restart" else "cont"
                    cb = self._side_borders(pr.find(W + "tcBorders"))
                    cp = self._margins(pr.find(W + "tcMar"))
                blocks = []
                self.depth = getattr(self, "depth", 0) + 1
                try:
                    self.body(tc, blocks, self.depth) if self.depth < 30 else None
                finally:
                    self.depth -= 1
                blocks = [b for b in blocks if not isinstance(b, Rule)]
                while len(blocks) > 1 and isinstance(blocks[-1], Para) and not blocks[-1].text.strip():
                    blocks.pop()
                cell = Cell(blocks, span, fill=fill, valign=valign, borders=cb, pad=cp)
                cell.vmerge = vm == "cont"
                cell._vm = vm                                     # (resolved into rowspan below)
                cells.append(cell)
            if cells:
                rows.append(cells)
                heights.append(hv)
        if rows:
            # a merged column: the first cell spans the rows that continue it
            starts = {}
            for ri, r in enumerate(rows):
                col = 0
                for c in r:
                    if c._vm == "restart":
                        starts[col] = c
                    elif c._vm == "cont" and col in starts:
                        starts[col].rowspan += 1
                    else:
                        starts.pop(col, None)
                    col += c.colspan
            for r in rows:
                for c in r:
                    del c._vm
            ncols = max(sum(c.colspan for c in r) for r in rows)
            if all(c.text for c in rows[0]) and len(rows) > 1:
                for c in rows[0]:
                    c.header = True
            t = Table(rows, head=min(head, len(rows) - 1), left=left)
            if len(grid) == ncols and all(g > 0 for g in grid):
                t.widths = grid
            if any(heights):
                t.heights = heights
            if tb_borders is not None and all(tb_borders.get(k) is None for k in "tlbr") and len(tb_borders) == 4:
                t.borders = False                                 # the table itself draws no lines (cells may still)
            base = tb_pad or (0.0, 5.4, 0.0, 5.4)                       # Word's default cell margins
            for r in rows:
                for c in r:
                    if c.pad is not None or tb_pad:
                        c.pad = tuple(a if a is not None else b for a, b in zip(c.pad or (None,) * 4, base))
            return t

    def body(self, el, out, depth=0):
        if depth > 60:
            return
        for ch in el:
            t = ch.tag
            if t == W + "p":
                self.paragraph(ch, out)
            elif t == W + "tbl":
                tb = self.table(ch)
                if tb:
                    out.append(tb)
            elif t in (W + "sdt", W + "sdtContent", W + "customXml", W + "ins"):
                self.body(ch, out, depth + 1)


def _page_and_headers(rd, body, z):
    """Page size, margins and the default header/footer of the last section (points; page fields kept live)."""
    sp = body.find(W + "sectPr")
    if sp is None:
        return
    page = {}
    sz, mar = sp.find(W + "pgSz"), sp.find(W + "pgMar")
    val = lambda e, n: (int(e.get(W + n)) / 20 if e is not None and re.fullmatch(r"-?\d+", e.get(W + n) or "") else None)   # noqa: E731
    if sz is not None and val(sz, "w") and val(sz, "h"):
        page["w"], page["h"] = val(sz, "w"), val(sz, "h")
        if sz.get(W + "orient") == "landscape" and page["w"] < page["h"]:
            page["w"], page["h"] = page["h"], page["w"]
    for key, name in (("mt", "top"), ("mr", "right"), ("mb", "bottom"), ("ml", "left"), ("hdr", "header"), ("ftr", "footer")):
        v = val(mar, name)
        if v is not None:
            page[key] = abs(v)
    if sp.find(W + "titlePg") is not None:
        page["first_blank"] = True
    cs = sp.find(W + "cols")
    if cs is not None:
        try:
            n = int(cs.get(W + "num") or 1)
        except ValueError:
            n = 1
        if 1 < n <= 4:
            page["cols"] = n
            try:
                page["colgap"] = int(cs.get(W + "space") or 720) / 20
            except ValueError:
                page["colgap"] = 36.0
            if cs.get(W + "sep") in ("1", "true", "on"):
                page["colline"] = True
    pb = sp.find(W + "pgBorders")
    if pb is not None and pb.find(W + "top") is not None:
        t = pb.find(W + "top")
        if t.get(W + "val") not in (None, "nil", "none"):
            col = t.get(W + "color") or "000000"
            page["pgbdr"] = "#" + (col if col != "auto" else "000000")
            try:
                page["pgbdr_w"] = int(t.get(W + "sz") or 8) / 8
            except ValueError:
                pass
    if page:
        rd.doc.page = {**rd.doc.page, **page}
    for tag, target in (("headerReference", rd.doc.header), ("footerReference", rd.doc.footer)):
        for ref in sp.findall(W + tag):
            if ref.get(W + "type") not in (None, "default"):
                continue
            tgt = rd.rels.get(ref.get(R + "id"))
            root = _xml(z, tgt[0]) if tgt else None
            if root is None:
                continue
            if tag == "headerReference":
                for tp in root.iter("{urn:schemas-microsoft-com:vml}textpath"):
                    if tp.get("string"):
                        shape = next((s for s in root.iter("{urn:schemas-microsoft-com:vml}shape") if tp in list(s)), None)
                        diag = shape is not None and "rotation" in (shape.get("style") or "")
                        rd.doc.page = {**rd.doc.page, "wm": [tp.get("string"), "diagonal" if diag else "horizontal"]}
                        break
            for p in root.findall(W + "p"):
                target.append(_hf_para(p))
            while target and not target[-1].text.strip() and not any(r.field for r in target[-1].runs):
                target.pop()
            break


_HF_KEYS = ("b", "i", "u", "caps", "color", "size", "font")


def _hf_style(rpr):
    import types
    return _Docx.run_style(types.SimpleNamespace(_run_basic=lambda r: _Docx._run_basic(None, r)), rpr)


def _hf_para(p):
    ppr = p.find(W + "pPr")
    jc = ppr.find(W + "jc") if ppr is not None else None
    align = {"center": "center", "right": "right", "end": "right", "both": "justify"}.get(jc.get(W + "val") if jc is not None else "", "")
    runs, field, made = [], "", False
    inside = {id(r) for f in p.iter(W + "fldSimple") for r in f.iter(W + "r")}
    for el in p.iter():
        if el.tag == W + "fldSimple":
            ins = (el.get(W + "instr") or "").strip().upper()
            fld = "NUMPAGES" if ins.startswith("NUMPAGES") else ("PAGE" if ins.startswith("PAGE") else "")
            first = el.find(W + "r")
            st = _hf_style(first.find(W + "rPr")) if first is not None else {}
            for r in el.findall(W + "r"):
                t = "".join(x.text or "" for x in r.findall(W + "t"))
                runs.append(Run(clean(t) or "1", field=fld, **{k: v for k, v in st.items()  if k in _HF_KEYS}))
        elif el.tag == W + "r" and id(el) not in inside:
            fc = el.find(W + "fldChar")
            it = el.find(W + "instrText")
            if fc is not None:
                kind = fc.get(W + "fldCharType")
                if kind == "end" and field and not made:           # a field with no stored result still shows its value
                    st = _hf_style(el.find(W + "rPr"))
                    runs.append(Run("1", field=field, **{k: v for k, v in st.items()  if k in _HF_KEYS}))
                if kind in ("begin", "end"):
                    field, made = "", False
                continue
            if it is not None:
                ins = (it.text or "").strip().upper()
                field = "NUMPAGES" if ins.startswith("NUMPAGES") else ("PAGE" if ins.startswith("PAGE") else "")
                continue
            t = "".join(("\t" if x.tag == W + "tab" else (x.text or "")) for x in el if x.tag in (W + "t", W + "tab"))
            if t:
                made = made or bool(field)
                st = _hf_style(el.find(W + "rPr"))
                runs.append(Run(clean(t), field=field, **{k: v for k, v in st.items()  if k in _HF_KEYS}))
    return Para(runs or [Run("")], "p", 1, False, align)


KEEP_REVISIONS = False        # the Editor sets this while it reads a file, to keep tracked changes; everyone else sees the final text


def _picture_details(el, im):
    """The description and the size on the page that the file gives for a picture."""
    wp = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
    pr = next(el.iter(wp + "docPr"), None)
    if pr is not None and pr.get("descr"):
        im.alt = pr.get("descr")
    ext = next(el.iter(wp + "extent"), None)
    try:
        if ext is not None and int(ext.get("cx")) > 0 and int(ext.get("cy")) > 0:
            im.wpt, im.hpt = int(ext.get("cx")) / 12700, int(ext.get("cy")) / 12700
            im.width, im.height = max(1, round(im.wpt / 0.75)), max(1, round(im.hpt / 0.75))
    except (TypeError, ValueError):
        pass


def read_docx(path):
    z = _open_zip(path)
    part = "word/document.xml"
    if part not in z.namelist():
        # the main part can be named differently (rare): follow the package relationship
        root = _xml(z, "_rels/.rels")
        found = None
        if root is not None:
            for r in root.findall(PKG + "Relationship"):
                if r.get("Type", "").endswith("/officeDocument"):
                    found = posixpath.normpath(r.get("Target", "").lstrip("/"))
        if not found or found not in z.namelist():
            raise MediaError("This does not look like a Word document.")
        part = found
    rd = _Docx(z)
    rd.rels = _rels(z, part)
    root = _xml(z, part)
    body = root.find(W + "body")
    if body is None:
        raise MediaError("This Word document has no content.")
    rd.body(body, rd.doc.blocks)
    _page_and_headers(rd, body, z)
    bg = root.find(W + "background")
    if bg is not None and re.fullmatch(r"[0-9a-fA-F]{6}", bg.get(W + "color") or ""):
        rd.doc.page = {**rd.doc.page, "bg": "#" + bg.get(W + "color").lower()}
    if "customXml/vidgrab-ink.json" in z.namelist():
        try:
            ink = json.loads(z.read("customXml/vidgrab-ink.json").decode("utf8"))
            if isinstance(ink, list):
                rd.doc.page = {**rd.doc.page, "ink": [s for s in ink if isinstance(s, dict) and isinstance(s.get("pts"), list) and s["pts"]]}
        except (ValueError, UnicodeDecodeError):
            pass
    if "customXml/vidgrab-sources.json" in z.namelist():
        try:
            data = json.loads(z.read("customXml/vidgrab-sources.json").decode("utf8"))
            rd.doc.sources = [s for s in data if isinstance(s, dict) and s.get("id")] if isinstance(data, list) else []
        except (ValueError, UnicodeDecodeError):
            rd.doc.sources = []
    props = _xml(z, "docProps/core.xml")
    if props is not None:
        for e in props:
            if e.tag.endswith("}title") and (e.text or "").strip():
                rd.doc.title = e.text.strip()
            elif e.tag.endswith("}creator") and (e.text or "").strip():
                rd.doc.author = e.text.strip()
    if rd.skipped_images:
        rd.doc.notes.append(f"{rd.skipped_images} picture(s) in a format that can't be shown were left out.")
    return rd.doc


# ------------------------------------------------------------------ PPTX
def _shape_paragraphs(txb, out, title_slot):
    for p in txb.findall(A + "p"):
        ppr = p.find(A + "pPr")
        lvl = int(ppr.get("lvl", "0")) if ppr is not None and (ppr.get("lvl") or "0").isdigit() else 0
        bullet = ppr is not None and (ppr.find(A + "buChar") is not None or ppr.find(A + "buAutoNum") is not None)
        ordered = ppr is not None and ppr.find(A + "buAutoNum") is not None
        no_bullet = ppr is not None and ppr.find(A + "buNone") is not None
        runs = []
        for x in p:
            if x.tag in (A + "r", A + "fld"):
                t = x.find(A + "t")
                if t is None or not t.text:
                    continue
                rp = x.find(A + "rPr")
                runs.append(Run(clean(t.text), b=rp is not None and rp.get("b") == "1", i=rp is not None and rp.get("i") == "1",
                                u=rp is not None and rp.get("u") not in (None, "none"), s=rp is not None and rp.get("strike") not in (None, "noStrike")))
            elif x.tag == A + "br":
                runs.append(Run("\n"))
        runs = merge_runs(runs)
        if not "".join(r.text for r in runs).strip():
            continue
        out.append((runs, lvl, bullet and not no_bullet, ordered))


def _walk_shapes(z, el, rels, slide, state):
    for ch in el:
        t = ch.tag
        if t == P + "sp":
            ph = ch.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
            kind = ph.get("type") if ph is not None else None
            tx = ch.find(P + "txBody")
            if tx is None:
                continue
            paras = []
            _shape_paragraphs(tx, paras, None)
            if not paras:
                continue
            if kind in ("title", "ctrTitle") and not state["title"]:
                state["title"] = " ".join("".join(r.text for r in p[0]).strip() for p in paras).strip()
                continue
            if kind in ("sldNum", "dt", "ftr", "hdr"):
                continue
            if kind == "subTitle":
                for runs, *_ in paras:
                    state["blocks"].append(Para(runs, "p", 1, False, "center"))
                continue
            # several short bullet lines are a list; otherwise plain paragraphs
            for runs, lvl, bullet, ordered in paras:
                if bullet or (kind in ("body", "obj") and len(paras) > 1 and lvl >= 0):
                    state["blocks"].append(Para(runs, "li", min(lvl, 5), ordered))
                else:
                    state["blocks"].append(Para(runs, "p"))
        elif t == P + "pic":
            blip = ch.find(f".//{A}blip")
            rid = blip.get(R + "embed") if blip is not None else None
            tgt = rels.get(rid)
            if tgt and not tgt[1]:
                im = _image_from(z, tgt[0])
                if im:
                    state["blocks"].append(im)
        elif t == P + "graphicFrame":
            tbl = ch.find(f".//{A}tbl")
            if tbl is not None:
                rows = []
                for tr in tbl.findall(A + "tr"):
                    cells = []
                    for tc in tr.findall(A + "tc"):
                        if tc.get("hMerge") == "1" or tc.get("vMerge") == "1":
                            continue
                        tx = tc.find(A + "txBody")
                        ps = []
                        if tx is not None:
                            _shape_paragraphs(tx, ps, None)
                        cells.append(Cell([Para(r, "p") for r, *_ in ps] or [Para([Run("")])],
                                          int(tc.get("gridSpan", "1")) if (tc.get("gridSpan") or "1").isdigit() else 1))
                    if cells:
                        rows.append(cells)
                if rows:
                    for c in rows[0]:
                        c.header = True
                    state["blocks"].append(Table(rows))
        elif t in (P + "grpSp", P + "spTree"):
            _walk_shapes(z, ch, rels, slide, state)


def read_pptx(path):
    z = _open_zip(path)
    names = z.namelist()
    pres = "ppt/presentation.xml"
    root = _xml(z, pres)
    if root is None:
        raise MediaError("This does not look like a PowerPoint file.")
    prels = _rels(z, pres)
    order = []
    for sid in root.findall(f".//{P}sldId"):
        tgt = prels.get(sid.get(R + "id"))
        if tgt and tgt[0] in names:
            order.append(tgt[0])
    if not order:
        order = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                       key=lambda n: int(re.search(r"(\d+)\.xml", n).group(1)))
    doc = Doc()
    props = _xml(z, "docProps/core.xml")
    if props is not None:
        for e in props:
            if e.tag.endswith("}title") and (e.text or "").strip():
                doc.title = e.text.strip()
    for n, part in enumerate(order, 1):
        sl = _xml(z, part)
        rels = _rels(z, part)
        state = {"title": "", "blocks": []}
        tree = sl.find(f"{P}cSld/{P}spTree")
        if tree is not None:
            _walk_shapes(z, tree, rels, sl, state)
        doc.add(Rule(True))
        title = state["title"]
        doc.add(Para([Run(f"Slide {n}" + (f": {title}" if title else ""))], "h", 2))
        for b in state["blocks"]:
            doc.add(b)
        for rid, (tgt, ext, typ) in rels.items():
            if typ.endswith("/notesSlide") and tgt in names:
                nroot = _xml(z, tgt)
                texts = []
                for sp in nroot.iter(P + "sp"):
                    ph = sp.find(f"{P}nvSpPr/{P}nvPr/{P}ph")
                    if ph is not None and ph.get("type") == "body" and sp.find(P + "txBody") is not None:
                        ps = []
                        _shape_paragraphs(sp.find(P + "txBody"), ps, None)
                        texts += ["".join(r.text for r in p[0]).strip() for p in ps]
                texts = [t for t in texts if t]
                if texts:
                    doc.add(Para([Run("Notes: " + " ".join(texts), i=True)], "quote"))
    if not doc.blocks:
        raise MediaError("This presentation has no slides.")
    if doc.blocks and isinstance(doc.blocks[0], Rule):
        doc.blocks.pop(0)
    return doc


# ------------------------------------------------------------------ spreadsheets
def format_cell(v, fmt="General"):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, _dt.datetime):
        if v.hour == v.minute == v.second == 0 and not v.microsecond:
            return v.strftime("%Y-%m-%d")
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, _dt.date):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, _dt.time):
        return v.strftime("%H:%M:%S")
    if isinstance(v, float):
        f = str(fmt)
        if "%" in f:
            m = re.search(r"\.(0+)%", f)
            return f"{v * 100:.{len(m.group(1)) if m else 0}f}%"
        m = re.search(r"\.(0+)", f)
        if m and f != "General" and not re.search(r"[ymdhs]", f.replace("\\", ""), re.I):
            return f"{v:,.{len(m.group(1))}f}" if "," in f else f"{v:.{len(m.group(1))}f}"
        if v != v or v in (float("inf"), float("-inf")):
            return str(v)
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.10g}"
    return clean(str(v))


def _sheet_table(rows, doc, title, truncated):
    # drop empty trailing rows/columns
    while rows and not any(c != "" for c in rows[-1]):
        rows.pop()
    width = max((max((i for i, c in enumerate(r) if c != ""), default=-1) + 1 for r in rows), default=0)
    if not rows or not width:
        return
    doc.add(Para([Run(title)], "h", 2))
    cells = []
    for k, r in enumerate(rows):
        r = (r + [""] * width)[:width]
        cells.append([Cell([Para([Run(c, b=(k == 0 and bool(c)))])], 1, k == 0 and len(rows) > 1) for c in r])
    doc.add(Table(cells))
    if truncated:
        doc.add(Para([Run(f"(Only the first {MAX_SHEET_ROWS:,} rows are shown.)", i=True)]))


def read_xlsx(path):
    z = _open_zip(path)
    z.close()
    try:
        import openpyxl
    except ImportError:
        raise MediaError("The spreadsheet reader is missing from this install.")
    try:
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001
        raise MediaError(f"This spreadsheet can't be read ({type(e).__name__}). It may be damaged.")
    doc = Doc(title="")
    try:
        for ws in wb.worksheets:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue
            rows, trunc = [], False
            for k, row in enumerate(ws.iter_rows()):
                if k >= MAX_SHEET_ROWS:
                    trunc = True
                    break
                rows.append([format_cell(getattr(c, "value", None), getattr(c, "number_format", "General")) for c in row])
            _sheet_table(rows, doc, ws.title, trunc)
    finally:
        wb.close()
    if not doc.blocks:
        raise MediaError("This spreadsheet has no data in it.")
    return doc
