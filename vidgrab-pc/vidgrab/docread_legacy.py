"""Readers for the old binary formats: DOC (Word 97-2003 and earlier), XLS (Excel), PPT (PowerPoint), RTF and WordPerfect.

These give the text, simple tables and (for spreadsheets) the sheets — not the exact page look.  A file this reader cannot
make sense of is reported plainly instead of showing garbage."""
import re
import struct
from dataclasses import replace

from .docmodel import Cell, Doc, Para, Rule, Run, Table, clean, make_image, merge_runs
from .docread_ooxml import MAX_SHEET_ROWS, _sheet_table, format_cell
from .media import MediaError


def _ole(path):
    try:
        import olefile
    except ImportError:
        raise MediaError("The reader for old Office files is missing from this install.")
    try:
        if not olefile.isOleFile(str(path)):
            return None
        return olefile.OleFileIO(str(path))
    except Exception:  # noqa: BLE001
        raise MediaError("This file is damaged and can't be read.")


# ------------------------------------------------------------------ DOC
def _pieces(table, clx_off, clx_len):
    """-> [(cp_start, cp_end, byte offset in WordDocument, bytes per char)]"""
    clx = table[clx_off:clx_off + clx_len]
    i = 0
    while i < len(clx) and clx[i] == 0x01:                       # skip the formatting (Prc) entries
        i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
    if i >= len(clx) or clx[i] != 0x02:
        raise MediaError("This Word file uses a layout the reader does not understand.")
    lcb = struct.unpack_from("<I", clx, i + 1)[0]
    plc = clx[i + 5:i + 5 + lcb]
    n = (lcb - 4) // 12
    cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
    out = []
    for k in range(n):
        fc = struct.unpack_from("<I", plc, (n + 1) * 4 + k * 8 + 2)[0]
        if fc & 0x40000000:
            out.append((cps[k], cps[k + 1], (fc & 0x3FFFFFFF) // 2, 1))
        else:
            out.append((cps[k], cps[k + 1], fc, 2))
    return out


_LID_PAGES = {0x19: "cp1251", 0x22: "cp1251", 0x02: "cp1251", 0x23: "cp1251", 0x08: "cp1253", 0x1F: "cp1254", 0x0D: "cp1255",
              0x01: "cp1256", 0x27: "cp1257", 0x26: "cp1257", 0x25: "cp1257", 0x05: "cp1250", 0x15: "cp1250", 0x0E: "cp1250",
              0x18: "cp1250", 0x1B: "cp1250", 0x24: "cp1250", 0x1E: "cp874", 0x2A: "cp1258", 0x11: "cp932", 0x12: "cp949",
              0x04: "cp936"}


def _guess_codepage(raw, lid):
    """8-bit text in a Word file uses the code page of the document's language; take it from the language, and when the file
    says English but the bytes are clearly not (nearly all letters above 0x7F) assume Cyrillic, the commonest case."""
    page = _LID_PAGES.get(lid & 0x3FF)
    if page:
        return page
    sample = raw[:200000]
    letters = sum(1 for c in sample if c >= 0x41)
    high = sum(1 for c in sample if c >= 0xC0)
    if letters > 40 and high / letters > 0.45:
        return "cp1251"
    return "cp1252"


def doc_text(path):
    ole = _ole(path)
    if ole is None:
        raise MediaError("This is not a Word 97-2003 file.")
    try:
        if not ole.exists("WordDocument"):
            raise MediaError("This is not a Word document.")
        wd = ole.openstream("WordDocument").read()
        if len(wd) < 0x40 or struct.unpack_from("<H", wd, 0)[0] != 0xA5EC:
            # Word 6/95 files have a different start; their text is plain 8-bit between two offsets
            if len(wd) > 0x40 and struct.unpack_from("<H", wd, 0)[0] in (0xA5DC, 0xA5DB):
                fcMin, fcMac = struct.unpack_from("<II", wd, 0x18)
                raw = wd[fcMin:fcMac]
                return raw.decode(_guess_codepage(raw, struct.unpack_from("<H", wd, 6)[0]), "replace")
            raise MediaError("This Word file is in a version the reader does not know.")
        flags = struct.unpack_from("<H", wd, 0x0A)[0]
        if flags & 0x0100:
            raise MediaError("This Word file is password-protected.")
        tname = "1Table" if flags & 0x0200 else "0Table"
        if not ole.exists(tname):
            tname = "0Table" if tname == "1Table" else "1Table"
        table = ole.openstream(tname).read()
        ccp_text = struct.unpack_from("<I", wd, 0x4C)[0]
        fc_clx, lcb_clx = struct.unpack_from("<II", wd, 0x1A2)
        pieces = _pieces(table, fc_clx, lcb_clx)
        chunks = []
        for a, b, off, w in pieces:
            if a >= ccp_text:
                break
            n = min(b, ccp_text) - a
            chunks.append((wd[off:off + n * w], w))
        cp = _guess_codepage(b"".join(r for r, w in chunks if w == 1), struct.unpack_from("<H", wd, 6)[0])
        return "".join(r.decode(cp, "replace") if w == 1 else r.decode("utf-16-le", "replace") for r, w in chunks)
    except struct.error:
        raise MediaError("This Word file is damaged.")
    finally:
        ole.close()


_FIELD = re.compile("\x13[^\x14\x15]*\x14|\x13[^\x15]*\x15|\x15")


def read_doc(path):
    try:
        from .doc_binary import read_doc_rich
        return read_doc_rich(path)                          # with fonts, sizes, lists, tables, pictures, footnotes, page size
    except MediaError:
        raise
    except Exception:  # noqa: BLE001 - a layout the rich reader can't follow: plain text and simple tables instead
        pass
    raw = doc_text(path)
    raw = _strip_fields(raw)
    raw = raw.replace("\x0b", "\n").replace("\x1e", "\u2011").replace("\x1f", "").replace("\xa0", " ")
    doc = Doc()
    rows, cells = [], []
    pending = []

    def flush_table():
        nonlocal rows, cells
        if rows:
            if len(rows) > 1 and all(c.text for c in rows[0]):
                for c in rows[0]:
                    c.header = True
            doc.add(Table(rows))
        rows, cells = [], []

    def split_rows(tokens):
        """Cells are ended by \x07 and so are rows (by one extra mark).  The first empty mark gives the column count; later
        rows are cut at that many cells when the next mark is empty, otherwise at the first empty mark."""
        out, cur, n_cols, i = [], [], None, 0
        while i < len(tokens):
            t = tokens[i]
            if t == "" and cur:
                out.append(cur)
                n_cols = n_cols or len(cur)
                cur = []
            elif t == "" and not cur:
                pass
            else:
                cur.append(t)
                if n_cols and len(cur) == n_cols and i + 1 < len(tokens) and tokens[i + 1] == "":
                    out.append(cur)
                    cur = []
                    i += 1
            i += 1
        if cur:
            out.append(cur)
        return out

    for chunk in raw.split("\r"):
        if "\x07" in chunk:
            toks = chunk.split("\x07")
            trailing = toks.pop()
            for r in split_rows(toks):
                rows.append([Cell([Para([Run(clean(c))])]) for c in r])
            if trailing.strip():
                flush_table()
                doc.add(Para([Run(clean(trailing))]))
            continue
        flush_table()
        text = clean(chunk.replace("\x0c", ""))
        if "\x0c" in chunk:
            doc.add(Rule(True))
        doc.add(Para([Run(text)]))
    flush_table()
    # a row that is only the end-of-row mark of a table also appears as "\x07\x07" — tidy up empty paragraphs at the end
    while doc.blocks and isinstance(doc.blocks[-1], Para) and not doc.blocks[-1].text.strip():
        doc.blocks.pop()
    # many empty lines in a row (Word's spacing) -> one
    out, blank = [], 0
    for b in doc.blocks:
        if isinstance(b, Para) and not b.text.strip():
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(b)
    doc.blocks = out
    if not doc.has_text():
        raise MediaError("No text could be found in this Word file.")
    doc.notes.append("Old .doc files are shown as text and tables; pictures and exact formatting are not carried over.")
    return doc


def _strip_fields(s):
    """Word fields look like <begin>instructions<separator>result<end>: keep only the result."""
    if "\x13" not in s:
        return s
    out, i, depth = [], 0, []
    for ch in s:
        if ch == "\x13":
            depth.append(False)                      # False: still reading instructions
        elif ch == "\x14" and depth:
            depth[-1] = True
        elif ch == "\x15":
            if depth:
                depth.pop()
        elif not depth or all(depth):
            out.append(ch)
    return "".join(out)


# ------------------------------------------------------------------ XLS
def read_xls(path):
    try:
        import xlrd
    except ImportError:
        raise MediaError("The reader for old spreadsheets is missing from this install.")
    try:
        try:
            wb = xlrd.open_workbook(str(path), formatting_info=True, on_demand=True)
            fmt = True
        except NotImplementedError:
            wb = xlrd.open_workbook(str(path), on_demand=True)
            fmt = False
    except xlrd.XLRDError as e:
        msg = str(e)
        if "encrypt" in msg.lower():
            raise MediaError("This spreadsheet is password-protected.")
        raise MediaError("This spreadsheet can't be read. It may be damaged or not really an Excel file.")
    except Exception:  # noqa: BLE001
        raise MediaError("This spreadsheet can't be read. It may be damaged.")
    doc = Doc()
    try:
        for sh in wb.sheets():
            if sh.visibility != 0:
                continue
            rows, trunc = [], False
            for r in range(sh.nrows):
                if r >= MAX_SHEET_ROWS:
                    trunc = True
                    break
                row = []
                for c in range(sh.ncols):
                    cell = sh.cell(r, c)
                    ty, v = cell.ctype, cell.value
                    if ty == xlrd.XL_CELL_EMPTY or ty == xlrd.XL_CELL_BLANK:
                        row.append("")
                    elif ty == xlrd.XL_CELL_DATE:
                        try:
                            row.append(format_cell(xlrd.xldate.xldate_as_datetime(v, wb.datemode)))
                        except Exception:  # noqa: BLE001
                            row.append(str(v))
                    elif ty == xlrd.XL_CELL_BOOLEAN:
                        row.append("TRUE" if v else "FALSE")
                    elif ty == xlrd.XL_CELL_ERROR:
                        row.append(xlrd.error_text_from_code.get(v, "#ERR"))
                    elif ty == xlrd.XL_CELL_NUMBER:
                        f = "General"
                        if fmt:
                            try:
                                f = wb.format_map[wb.xf_list[cell.xf_index].format_key].format_str
                            except Exception:  # noqa: BLE001
                                pass
                        row.append(format_cell(float(v), f))
                    else:
                        row.append(clean(str(v)))
                rows.append(row)
            _sheet_table(rows, doc, sh.name, trunc)
            wb.unload_sheet(sh.name)
    finally:
        wb.release_resources()
    if not doc.blocks:
        raise MediaError("This spreadsheet has no data in it.")
    return doc


# ------------------------------------------------------------------ PPT
def _records(data, start, end):
    i = start
    while i + 8 <= end:
        ver_inst, typ, ln = struct.unpack_from("<HHI", data, i)
        body = i + 8
        yield ver_inst & 0xF, ver_inst >> 4, typ, body, min(body + ln, end), ln
        i = body + ln


def read_ppt(path):
    ole = _ole(path)
    if ole is None or not ole.exists("PowerPoint Document"):
        raise MediaError("This is not a PowerPoint 97-2003 file.")
    try:
        data = ole.openstream("PowerPoint Document").read()
    finally:
        ole.close()
    slides, notes = [], []                         # each: list of (textType, [paragraphs])
    SLIDE, NOTES, MAIN = 0x03EE, 0x03F0, 0x03F8

    def texts_in(a, b):
        out, ttype = [], 3
        for ver, inst, typ, s, e, ln in _records(data, a, b):
            if ver == 0xF:
                out += texts_in(s, e)
                continue
            if typ == 0x0F9F and e - s >= 4:                                   # TextHeaderAtom
                ttype = struct.unpack_from("<I", data, s)[0]
            elif typ == 0x0FA0:                                                # TextCharsAtom (UTF-16)
                out.append((ttype, data[s:e].decode("utf-16-le", "replace")))
            elif typ == 0x0FA8:                                                # TextBytesAtom (8-bit)
                out.append((ttype, data[s:e].decode("cp1252", "replace")))
        return out

    lists = {0: [], 2: []}                         # SlideListWithText: instance 0 = slides, 2 = notes

    def slide_list(a, b, inst):
        group, ttype = None, 3
        for ver, i2, typ, s, e, ln in _records(data, a, b):
            if typ == 0x03F3:                                                  # SlidePersistAtom: a new slide starts
                group, ttype = [], 3
                lists[inst].append(group)
            elif group is None:
                continue
            elif typ == 0x0F9F and e - s >= 4:
                ttype = struct.unpack_from("<I", data, s)[0]
            elif typ == 0x0FA0:
                group.append((ttype, data[s:e].decode("utf-16-le", "replace")))
            elif typ == 0x0FA8:
                group.append((ttype, data[s:e].decode("cp1252", "replace")))

    def top(a, b):
        for ver, inst, typ, s, e, ln in _records(data, a, b):
            if typ == SLIDE:
                slides.append(texts_in(s, e))
            elif typ == NOTES:
                notes.append(texts_in(s, e))
            elif typ == 0x0FF0 and inst in lists:
                slide_list(s, e, inst)
            elif typ == MAIN:
                continue
            elif ver == 0xF:
                top(s, e)

    def live_slides():
        """The slides as they are *now*: files saved over and over keep old copies of slides inside, so follow the
        file's own directory (last edit -> persist directory -> slide positions) instead of reading everything."""
        last = None
        for ver, inst, typ, s, e, ln in _records(data, 0, len(data)):
            if typ == 0x0FF5:
                last = s - 8
        if last is None:
            return None
        pmap, doc_ref, off, seen = {}, None, last, set()
        while off and off not in seen and off + 8 + 28 <= len(data):
            seen.add(off)
            body = off + 8
            _lastslide, _v, _mi, _ma, prev, pdir, dref, _seed = struct.unpack_from("<IHBBIIII", data, body)
            if doc_ref is None:
                doc_ref = dref
            if pdir + 8 > len(data):
                return None
            _v2, ptype, plen = struct.unpack_from("<HHI", data, pdir)
            if ptype != 0x1772:
                return None
            p, end = pdir + 8, pdir + 8 + plen
            while p + 4 <= end:
                hdr = struct.unpack_from("<I", data, p)[0]
                p += 4
                start, cnt = hdr & 0xFFFFF, hdr >> 20
                for k in range(cnt):
                    if p + 4 > end:
                        break
                    pmap.setdefault(start + k, struct.unpack_from("<I", data, p)[0])
                    p += 4
            off = prev
        dpos = pmap.get(doc_ref)
        if dpos is None:
            return None
        _v3, _t3, dlen = struct.unpack_from("<HHI", data, dpos)
        ids, groups = [], []

        def find_list(a2, b2):
            for ver, inst, typ, s, e, ln in _records(data, a2, b2):
                if typ == 0x0FF0 and inst == 0:
                    group, tt = None, 3
                    for v4, i4, t4, s4, e4, l4 in _records(data, s, e):
                        if t4 == 0x03F3:
                            ids.append(struct.unpack_from("<I", data, s4)[0])
                            group, tt = [], 3
                            groups.append(group)
                        elif group is None:
                            continue
                        elif t4 == 0x0F9F and e4 - s4 >= 4:
                            tt = struct.unpack_from("<I", data, s4)[0]
                        elif t4 == 0x0FA0:
                            group.append((tt, data[s4:e4].decode("utf-16-le", "replace")))
                        elif t4 == 0x0FA8:
                            group.append((tt, data[s4:e4].decode("cp1252", "replace")))
                elif ver == 0xF:
                    find_list(s, e)

        find_list(dpos + 8, min(dpos + 8 + dlen, len(data)))
        if not ids:
            return None
        out = []
        for pid, g in zip(ids, groups):
            pos = pmap.get(pid)
            extra = []
            if pos is not None and pos + 8 <= len(data):
                v5, t5, l5 = struct.unpack_from("<HHI", data, pos)
                if t5 == SLIDE:
                    extra = texts_in(pos + 8, min(pos + 8 + l5, len(data)))
            out.append(g + extra)
        return out

    try:
        top(0, len(data))
        try:
            live = live_slides()
        except (struct.error, IndexError):
            live = None
    except struct.error:
        raise MediaError("This presentation is damaged.")
    if live:
        slides = live
    else:
        listed = lists[0]
        merged = []
        for k in range(max(len(slides), len(listed))):
            merged.append((listed[k] if k < len(listed) else []) + (slides[k] if k < len(slides) else []))
        slides = merged
    doc = Doc()
    for n, items in enumerate(slides, 1):
        title = ""
        body = []
        for ttype, txt in items:
            paras = [p.strip() for p in re.split(r"[\r\x0b]", txt) if p.strip()]
            if ttype in (0, 5) and not title:
                title = " ".join(paras)
            elif ttype in (2,):
                continue
            else:
                body += [(p, ttype) for p in paras]
        doc.add(Rule(True))
        doc.add(Para([Run(f"Slide {n}" + (f": {clean(title)}" if title else ""))], "h", 2))
        for p, tt in body:
            doc.add(Para([Run(clean(p))], "li" if tt in (1, 4, 6, 7) and len(body) > 1 else "p", 0))
    if doc.blocks and isinstance(doc.blocks[0], Rule):
        doc.blocks.pop(0)
    if not doc.blocks:
        raise MediaError("No slides with text were found in this presentation.")
    doc.notes.append("Old .ppt presentations are shown as slide text only; pictures and layout are not carried over.")
    return doc


# ------------------------------------------------------------------ RTF
_SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "header", "footer", "headerl", "headerr", "headerf", "footerl",
         "footerr", "footerf", "footnote", "pict", "object", "listtable", "listoverridetable", "rsidtbl", "generator",
         "latentstyles", "themedata", "colorschememapping", "datastore", "xmlnstbl", "fldinst", "listtext", "pntext",
         "pntxta", "pntxtb", "bkmkstart", "bkmkend", "revtbl", "mmathPr", "wgrffmtfilter", "private", "filetbl",
         "userprops", "falt", "panose", "fname", "template", "formfield", "shpinst", "nonshppict", "txbxcontent",
         "fchars", "lchars", "stylerestrictions", "protusertbl", "pgptbl", "docvar", "ftnsep", "ftnsepc", "aftnsep",
         "aftnsepc", "ftncn", "aftncn", "annotation", "atnid", "atnauthor", "atntime", "atnref", "comment"}
_CODEPAGES = {0: "cp1252", 77: "mac_roman", 128: "cp932", 129: "cp949", 134: "cp936", 136: "cp950", 161: "cp1253", 162: "cp1254",
              177: "cp1255", 178: "cp1256", 186: "cp1257", 204: "cp1251", 238: "cp1250", 222: "cp874"}


def _rtf_fonts(text):
    """{font number: family name} from the \\fonttbl group."""
    out = {}
    m = re.search(r"\{\\fonttbl", text)
    if not m:
        return out
    depth, i = 0, m.start()
    j = i
    while j < len(text):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                break
        j += 1
    block = text[i:j]
    for mm in re.finditer(r"\\f(\d+)((?:\\[a-z]+-?\d*\s?|\{[^{}]*\}|\s)*)([^;{}\\]+);", block):
        name = mm.group(3).strip()
        if name:
            out[int(mm.group(1))] = name
    return out


def _rtf_colors(text):
    """[colour] from the \\colortbl group; index 0 is 'automatic' (the table starts with an empty entry)."""
    m = re.search(r"\{\\colortbl([^}]*)\}", text)
    if not m:
        return [""]
    ents = m.group(1).split(";")
    if ents and not ents[-1].strip():
        ents.pop()
    out = []
    for ent in ents:
        r = re.search(r"\\red(\d+)", ent)
        g = re.search(r"\\green(\d+)", ent)
        bl = re.search(r"\\blue(\d+)", ent)
        out.append("#%02x%02x%02x" % (int(r.group(1)) & 255, int(g.group(1)) & 255, int(bl.group(1)) & 255) if (r and g and bl) else "")
    return out or [""]


def _rtf_page(text):
    head = text[:6000]
    def g(name, default):
        mm = re.search(r"\\" + name + r"(-?\d+)", head)
        return int(mm.group(1)) if mm else default
    w, h = g("paperw", 12240), g("paperh", 15840)
    if "\\landscape" in head and w < h:
        w, h = h, w
    if not (1000 < w < 100000 and 1000 < h < 100000):
        w, h = 12240, 15840
    return {"w": w / 20, "h": h / 20, "ml": g("margl", 1800) / 20, "mr": g("margr", 1800) / 20,
            "mt": g("margt", 1440) / 20, "mb": g("margb", 1440) / 20}


def _rtf_group_end(text, i):
    """Index just past the group that opens at text[i] == '{' (escaped braces do not count)."""
    depth, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


def _rtf_extract_footnotes(text, codepage):
    """Replace every {\\footnote ...} group by a {\\*\\vgfn N} marker; -> (text, {N: footnote text}). Footnotes (and
    endnotes, marked \\ftnalt in the group) are read as small RTF documents of their own."""
    out, feet, pos = [], {}, 0
    for m in re.finditer(r"\{(?:\\\*)?\\footnote\b", text):
        if m.start() < pos:
            continue
        end = _rtf_group_end(text, m.start())
        group = text[m.start():end]
        inner = re.sub(r"^\{(?:\\\*)?\\footnote\s?", "", group)[:-1]
        inner = re.sub(r"\\(?:ftnalt|chftn)\b ?", "", inner)
        try:
            sub = read_rtf(None, ("{\\rtf1\\ansi\\ansicpg%s " % codepage[2:] + inner + "}").encode("latin-1", "replace"))
            body = " ".join(t for t in (b.text.strip() if isinstance(b, Para) else "" for b in sub.blocks) if t)
        except Exception:  # noqa: BLE001
            body = ""
        n = len(feet) + 1
        feet[n] = body
        out.append(text[pos:m.start()])
        out.append("{\\*\\vgfn%d}" % n)
        pos = end
    if not feet:
        return text, feet
    out.append(text[pos:])
    return "".join(out), feet


def _rtf_lists(text):
    """-> {ls number: [True if that level is numbered, ...]} from the list table and the list overrides."""
    by_id = {}
    i = text.find("\\listtable")
    if i >= 0:
        start = text.rfind("{", 0, i)
        end = _rtf_group_end(text, start)
        body = text[start:end]
        for m in re.finditer(r"\{\\list(?![a-z])", body):
            ge = _rtf_group_end(body, m.start())
            g = body[m.start():ge]
            lid = re.search(r"\\listid(-?\d+)", g)
            levels = [int(x) not in (23, 255) for x in re.findall(r"\\levelnfc(\d+)", g)]
            if lid:
                by_id[int(lid.group(1))] = levels or [False]
    out = {}
    for m in re.finditer(r"\{\\listoverride\\listid(-?\d+)[^{}]*?\\ls(\d+)", text):
        out[int(m.group(2))] = by_id.get(int(m.group(1)), [False])
    return out


def _group_at(text, start):
    """The balanced {...} group that opens at text[start] (escaped braces are skipped)."""
    depth, i, n = 0, start, len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return text[start:]


_PAGE_MARK, _PAGES_MARK = "\ue000", "\ue001"


def _rtf_header_footer(text, which):
    """Paragraphs of the first \\header / \\footer group; page-number fields come back as field runs."""
    m = re.search(r"\{\\" + which + r"[lr]?(?![a-z])", text)
    if not m:
        return []
    group = _group_at(text, m.start())
    body = group[1 + len(m.group(0)) - 1:-1] if False else group[len(m.group(0)):-1]
    out, i = [], 0
    while True:                                                    # fields -> private marks
        f = re.search(r"\{\\field", body[i:])
        if not f:
            out.append(body[i:])
            break
        a = i + f.start()
        g = _group_at(body, a)
        out.append(body[i:a])
        ins = re.search(r"fldinst[^}]*", g)
        kind = (ins.group(0).upper() if ins else "")
        out.append("\\u57345 ?" if "NUMPAGES" in kind else "\\u57344 ?" if "PAGE" in kind else "")
        i = a + len(g)
    body = "".join(out)
    heads = "".join(_group_at(text, mm.start()) for mm in re.finditer(r"\{\\(fonttbl|colortbl)", text[:20000]))
    try:
        sub = read_rtf(None, ("{\\rtf1\\ansi" + heads + " " + body + "}").encode("latin-1", "replace"), _hf=True)
    except MediaError:
        return []
    paras = [b for b in sub.blocks if isinstance(b, Para)]
    for p in paras:
        runs = []
        for r in p.runs:
            parts = re.split("([\ue000\ue001])", r.text)
            for part in parts:
                if part in (_PAGE_MARK, _PAGES_MARK):
                    runs.append(replace(r, text="1", field="PAGE" if part == _PAGE_MARK else "NUMPAGES"))
                elif part:
                    runs.append(replace(r, text=part))
        p.runs = runs
    return paras


def _rtf_table(rows, meta):
    """Rows of cells plus what each row's definition said: shading, lines, widths, merges, heights."""
    for r, m in zip(rows, meta):
        defs = m[0]
        if len(defs) != len(r):
            continue
        for c, d in zip(r, defs):
            c.fill = d.get("fill", "")
            c.valign = d.get("valign", "")
            b = d.get("borders")
            if b is not None:
                if all(b.get(k) is not None and abs(b[k][0] - 0.25) < 0.01 and b[k][1] == "#808080" for k in "tlbr"):
                    b = None                                    # just the plain default lines
                else:
                    b = {k: (tuple(b[k][:2]) if b.get(k) else None) for k in "tlbr"}
            c.borders = b
            c.vmerge = d.get("vm") == "cont"
            c._vm = d.get("vm", "")
            pad = m[4]
            if any(v is not None for v in pad):
                c.pad = tuple(0.0 if v is None else v for v in pad)
    starts = {}
    for r in rows:
        for ci, c in enumerate(r):
            vm = getattr(c, "_vm", "")
            if vm == "first":
                starts[ci] = c
            elif vm == "cont" and ci in starts:
                starts[ci].rowspan += 1
            else:
                starts.pop(ci, None)
    for r in rows:
        for c in r:
            if hasattr(c, "_vm"):
                del c._vm
    if len(rows) > 1 and all(c.text for c in rows[0]) and not any(c.fill for c in rows[0]):
        for c in rows[0]:
            c.header = True
    head = 0
    for m in meta:
        if m[3]:
            head += 1
        else:
            break
    t = Table(rows, head=min(head, len(rows) - 1))
    full = [m for m in meta if m[0] and all("x" in d for d in m[0])]
    if full:
        edges = sorted({round(d["x"]) for m in full for d in m[0]})
        left = full[0][1]
        grid = [round(left)] + edges
        if all(b > a for a, b in zip(grid, grid[1:])) and len(grid) <= 60:
            for r, m in zip(rows, meta):
                if m in full and len(m[0]) == len(r):
                    pos = round(left)
                    for c, d in zip(r, m[0]):
                        end = round(d["x"])
                        n = sum(1 for e in edges if pos < e <= end)
                        c.colspan = max(1, n)
                        pos = end
            t.widths = [float(b - a) for a, b in zip(grid, grid[1:])]
            t.left = left
    if any(m[2] for m in meta) and len(meta) == len(rows):
        t.heights = [m[2] for m in meta]
    if rows and all(c.borders is not None and all(v is None for v in c.borders.values()) for r in rows for c in r):
        t.borders = False
    return t


def read_rtf(path, data=None, _hf=False):
    if data is None:
        with open(path, "rb") as f:
            data = f.read()
    if not data.lstrip()[:5].startswith(b"{\\rtf"):
        raise MediaError("This does not look like an RTF file.")
    text = data.decode("latin-1")
    doc = Doc()
    codepage = "cp1252"
    m = re.search(r"\\ansicpg(\d+)", text[:2000])
    if m:
        codepage = "cp" + m.group(1)
    fonts, colors = _rtf_fonts(text), _rtf_colors(text)
    text, feet = _rtf_extract_footnotes(text, codepage)
    deff = re.search(r"\\deff(\d+)", text[:4000])
    default_font = fonts.get(int(deff.group(1)), "") if deff else ""
    doc.page = _rtf_page(text)
    if default_font:
        doc.page["font"] = default_font
    lists = _rtf_lists(text)
    stylenames = {}                                              # \sN -> name
    # pass 1: paragraph style names (\s1 ... heading 1;)
    for mm in re.finditer(r"\{\\s(\d+)[^{}]*?\s([A-Za-z][A-Za-z0-9 ]*);\}", text):
        stylenames[int(mm.group(1))] = mm.group(2).strip().lower()
    stack = []
    state = {"b": False, "i": False, "u": False, "s": False, "sup": False, "sub": False, "skip": False, "uc": 1, "pict": None,
             "font": default_font, "size": 0.0, "color": "", "hl": ""}
    runs, cur_blocks = [], []
    row_cells, rows = [], []
    cell_blocks = []
    in_table = False
    rowdef = {"cells": [], "cur": {}, "left": 0.0, "h": 0.0, "hdr": False, "pad": [None] * 4}
    row_meta = []                                      # per finished row: (cell definitions, left, height, header?, padding)
    btarget = [None]                                   # the line being described: ("cl" | "p", side)
    para = {"style": None, "li": False, "outline": None, "align": "", "intbl": False, "fmt": {}, "ls": None, "ilvl": 0, "num": None}
    pend_bytes = bytearray()
    ucskip = 0
    pos, n = 0, len(text)
    pict_hex = []
    pict_kind = None

    def emit_text(t):
        nonlocal pend_bytes
        if state["skip"] or not t:
            return
        if state["pict"] is not None:
            return
        runs.append(Run(clean(t), state["b"], state["i"], state["u"], state["s"], state["sup"], state["sub"],
                        color=state["color"], size=state["size"], font=state["font"], hl=state["hl"]))

    def flush_bytes():
        nonlocal pend_bytes
        if pend_bytes:
            try:
                s = bytes(pend_bytes).decode(codepage)
            except (UnicodeError, LookupError):
                s = bytes(pend_bytes).decode("cp1252", "replace")
            pend_bytes = bytearray()
            emit_text(s)

    def finish_paragraph(cell=False):
        nonlocal runs
        flush_bytes()
        rs = merge_runs(runs)
        runs = []
        t = "".join(r.text for r in rs)
        lv = 0
        nm = stylenames.get(para["style"], "") if para["style"] is not None else ""
        mh = re.match(r"heading (\d)", nm)
        if mh:
            lv = int(mh.group(1))
        elif nm == "title":
            lv = 1
        elif para["outline"] is not None and para["outline"] < 9:
            lv = para["outline"] + 1
        if t.strip():
            if lv:
                for r in rs:
                    r.b = r.i = False
                p = Para(rs, "h", min(lv, 6), fmt=dict(para["fmt"]))
            elif para["li"]:
                lvls = lists.get(para["ls"]) if para["ls"] is not None else None
                ordered = bool(para["num"]) if para["num"] is not None else bool(lvls and lvls[min(para["ilvl"], len(lvls) - 1)])
                p = Para(rs, "li", min(para["ilvl"], 5), ordered, fmt={k: v for k, v in para["fmt"].items() if k not in ("left", "first")})
            else:
                p = Para(rs, "p", 1, False, para["align"], fmt=dict(para["fmt"]))
        elif cell:
            p = Para([Run("")])
        else:
            p = Para([Run("")]) if not (cur_blocks and isinstance(cur_blocks[-1], Para) and not cur_blocks[-1].text.strip()) else None
        if p is not None:
            (cell_blocks if para["intbl"] and in_table_now() else cur_blocks).append(p)

    def in_table_now():
        return in_table

    def end_cell():
        nonlocal cell_blocks
        if runs or True:
            if runs:
                finish_paragraph(cell=True)
        row_cells.append(Cell(cell_blocks or [Para([Run("")])]))
        cell_blocks = []

    def end_row():
        nonlocal row_cells, rows
        if cell_blocks:
            end_cell()
        if row_cells:
            rows.append(row_cells)
            row_meta.append((list(rowdef["cells"]), rowdef["left"], rowdef["h"], rowdef["hdr"], tuple(rowdef["pad"])))
        row_cells = []

    def flush_table():
        nonlocal rows, in_table
        if rows:
            if len(rows) > 1 and all(c.text for c in rows[0]):
                for c in rows[0]:
                    c.header = True
            cur_blocks.append(_rtf_table(rows, row_meta))
        rows = []
        row_meta.clear()
        in_table = False

    ctrl = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}]+)")
    for mt in ctrl.finditer(text):
        word, arg, hx, sym, brace, lit = mt.groups()
        if lit is not None:
            lit = lit.replace("\r", "").replace("\n", "")
            if ucskip:
                k = min(ucskip, len(lit))
                lit, ucskip = lit[k:], ucskip - k
            if state["pict"] is not None:
                pict_hex.append(re.sub(r"\s+", "", lit))
            else:
                flush_bytes()
                emit_text(lit)
            continue
        if brace == "{":
            stack.append(dict(state))
            continue
        if brace == "}":
            if state["pict"] is not None and (stack and stack[-1]["pict"] is None):
                hexs = "".join(pict_hex)
                pict_hex = []
                if pict_kind in ("png", "jpg") and len(hexs) > 20 and len(hexs) % 2 == 0 and re.fullmatch(r"[0-9a-fA-F]+", hexs):
                    im = make_image(bytes.fromhex(hexs))
                    if im:
                        flush_bytes()
                        if runs:
                            finish_paragraph()
                        cur_blocks.append(im)
                pict_kind = None
            if stack:
                state = stack.pop()
            continue
        if hx is not None:
            if ucskip:
                ucskip -= 1
                continue
            if not state["skip"] and state["pict"] is None:
                pend_bytes.append(int(hx, 16))
            continue
        if sym is not None:
            flush_bytes()
            if sym == "~":
                emit_text("\u00a0")
            elif sym == "_":
                emit_text("\u2011")
            elif sym == "-":
                pass
            elif sym == "*":
                # ignorable destination: skip it unless we know it
                nxt = re.match(r"\\([a-zA-Z]+)", text[mt.end():mt.end() + 30])
                if nxt and nxt.group(1) == "vgfn":
                    pass
                elif nxt and nxt.group(1) in _SKIP | {"pn", "shppict", "ls"}:
                    state["skip"] = state["skip"] or nxt.group(1) != "shppict"
                else:
                    state["skip"] = True
            elif sym in "\\{}":
                emit_text(sym)
            elif sym in "\n\r":
                finish_paragraph()
            continue
        # control word
        k = int(arg) if arg not in (None, "") else None
        if word == "vgfn" and k in feet:
            flush_bytes()
            if not state["skip"]:
                runs.append(Run(str(k), sup=True, size=state["size"], font=state["font"], foot=feet[k]))
        elif word in _SKIP:
            state["skip"] = True
            if word == "pict":
                state["skip"] = False
                state["pict"] = True
        elif word in ("pngblip", "jpegblip"):
            pict_kind = "png" if word == "pngblip" else "jpg"
        elif word == "par":
            if in_table and para["intbl"]:
                finish_paragraph(cell=True)
            else:
                if in_table:
                    flush_table()
                finish_paragraph()
        elif word == "pard":
            para = {"style": None, "li": False, "outline": None, "align": "", "intbl": False, "fmt": {}, "ls": None, "ilvl": 0, "num": None}
        elif word == "plain":
            for kk in ("b", "i", "u", "s", "sup", "sub"):
                state[kk] = False
            state["color"], state["hl"], state["size"], state["font"] = "", "", 0.0, default_font
        elif word == "f" and k is not None:
            state["font"] = fonts.get(k, state["font"])
        elif word == "fs" and k:
            state["size"] = k / 2
        elif word == "cf" and k is not None:
            state["color"] = colors[k] if 0 < k < len(colors) else ""
        elif word in ("highlight", "chcbpat") and k is not None:
            state["hl"] = colors[k] if 0 < k < len(colors) else ""
        elif word in ("li", "fi", "ri", "sb", "sa") and k is not None:
            para["fmt"][{"li": "left", "fi": "first", "ri": "right", "sb": "before", "sa": "after"}[word]] = k / 20
        elif word == "sl" and k:
            para["fmt"]["line"] = abs(k) / 240 if k > 0 else 1.0
        elif word == "slmult" and k == 0 and "line" in para["fmt"]:
            para["fmt"].pop("line")
        elif word == "sect" or word == "page":
            flush_bytes()
            if runs:
                finish_paragraph()
            cur_blocks.append(Rule(True))
        elif word == "line":
            emit_text("\n")
        elif word == "tab":
            emit_text("\t")
        elif word == "emdash":
            emit_text("\u2014")
        elif word == "endash":
            emit_text("\u2013")
        elif word == "bullet":
            emit_text("\u2022")
        elif word in ("lquote", "rquote", "ldblquote", "rdblquote"):
            emit_text({"lquote": "\u2018", "rquote": "\u2019", "ldblquote": "\u201c", "rdblquote": "\u201d"}[word])
        elif word == "emspace" or word == "enspace":
            emit_text(" ")
        elif word == "b":
            state["b"] = k != 0
        elif word == "i":
            state["i"] = k != 0
        elif word == "ul" or word == "uldb":
            state["u"] = k != 0
        elif word == "ulnone":
            state["u"] = False
        elif word == "strike":
            state["s"] = k != 0
        elif word == "super":
            state["sup"], state["sub"] = True, False
        elif word == "sub":
            state["sub"], state["sup"] = True, False
        elif word == "nosupersub":
            state["sup"] = state["sub"] = False
        elif word == "uc":
            state["uc"] = k if k is not None else 1
        elif word == "u" and k is not None:
            flush_bytes()
            emit_text(chr(k if k >= 0 else k + 65536))
            ucskip = state["uc"]
        elif word == "s" and k is not None:
            para["style"] = k
        elif word == "outlinelevel" and k is not None:
            para["outline"] = k
        elif word == "ls" and k is not None:
            if k > 0 and not state["skip"]:
                para["li"] = True
                para["ls"] = k
        elif word == "ilvl" and k is not None:
            para["ilvl"] = k
        elif word in ("pnlvl", "pn", "pnlvlbody", "pnlvlblt"):
            para["li"] = True
            if word == "pnlvlblt":
                para["num"] = False
            elif word == "pnlvlbody":
                para["num"] = True
        elif word in ("pndec", "pnlcrm", "pnucrm", "pnlcltr", "pnucltr", "pnord"):
            para["num"] = True
        elif word in ("qc", "qr", "qj"):
            para["align"] = {"qc": "center", "qr": "right", "qj": "justify"}[word]
        elif word == "intbl":
            para["intbl"] = True
        elif word == "trleft" and k is not None:
            rowdef["left"] = k / 20
        elif word == "trrh" and k:
            rowdef["h"] = abs(k) / 20
        elif word == "trhdr":
            rowdef["hdr"] = True
        elif word in ("trpaddl", "trpaddt", "trpaddb", "trpaddr") and k is not None:
            rowdef["pad"]["tlbr".index(word[-1])] = k / 20
        elif word in ("clbrdrt", "clbrdrl", "clbrdrb", "clbrdrr"):
            side = word[-1]
            rowdef["cur"].setdefault("borders", {})[side] = (0.5, "#000000")
            btarget[0] = ("cl", side)
        elif word in ("brdrt", "brdrl", "brdrb", "brdrr") and not state["skip"]:
            side = word[-1]
            para["fmt"].setdefault("bdr", {})[side] = (0.5, "#000000", 0.0)
            btarget[0] = ("p", side)
        elif word == "brdrnil" and btarget[0]:
            kind, side = btarget[0]
            if kind == "cl":
                rowdef["cur"]["borders"][side] = None
            else:
                para["fmt"].get("bdr", {}).pop(side, None)
        elif word in ("brdrw", "brdrcf", "brsp") and btarget[0] and k is not None:
            kind, side = btarget[0]
            tgt = rowdef["cur"].get("borders", {}) if kind == "cl" else para["fmt"].get("bdr", {})
            cur = tgt.get(side)
            if cur is not None:
                cur = list(cur) + [0.0] * (3 - len(cur)) if kind == "p" else list(cur)
                if word == "brdrw":
                    cur[0] = max(0.25, k / 20)
                elif word == "brdrcf":
                    cur[1] = colors[k] if 0 < k < len(colors) else "#000000"
                elif kind == "p":
                    cur[2] = k / 20
                tgt[side] = tuple(cur)
        elif word == "clcbpat" and k is not None and 0 < k < len(colors):
            rowdef["cur"]["fill"] = colors[k]
        elif word in ("clvertalc", "clvertalb"):
            rowdef["cur"]["valign"] = "center" if word == "clvertalc" else "bottom"
        elif word in ("clvmgf", "clvmrg"):
            rowdef["cur"]["vm"] = "first" if word == "clvmgf" else "cont"
        elif word == "cellx" and k is not None:
            rowdef["cur"]["x"] = k / 20
            rowdef["cells"].append(rowdef["cur"])
            rowdef["cur"] = {}
            btarget[0] = None
        elif word == "cbpat" and k is not None and 0 < k < len(colors):
            para["fmt"]["shade"] = colors[k]
        elif word == "slmult" and k is not None and para["fmt"].get("_sl"):
            sl = para["fmt"].pop("_sl")
            if k == 1 and sl > 0:
                para["fmt"]["line"] = round(sl / 240, 2)
            elif sl < 0 or k == 0:
                para["fmt"]["exact"] = abs(sl) / 20
        elif word == "sl" and k is not None:
            para["fmt"]["_sl"] = k
        elif word == "trowd":
            rowdef.update(cells=[], cur={}, left=0.0, h=0.0, hdr=False, pad=[None] * 4)
            btarget[0] = None
            if not in_table:
                if runs:
                    finish_paragraph()
                in_table = True
                rows = []
                row_cells = []
                cell_blocks = []
        elif word == "cell":
            if runs:
                finish_paragraph(cell=True)
            end_cell()
        elif word == "row":
            end_row()
        elif word == "ansicpg" and k:
            codepage = f"cp{k}"
        elif word == "fcharset":
            pass
    flush_bytes()
    if runs:
        finish_paragraph()
    flush_table()
    doc.blocks = [b for b in cur_blocks]
    # drop runs of blank paragraphs
    out, blank = [], 0
    for b in doc.blocks:
        if isinstance(b, Para) and not b.text.strip():
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(b)
    while out and isinstance(out[-1], Para) and not out[-1].text.strip():
        out.pop()
    while out and isinstance(out[0], Para) and not out[0].text.strip() and not out[0].fmt and not _hf:
        out.pop(0)                                      # (a stray break left by a header/footer group)
    doc.blocks = out
    if _hf:
        return doc
    if not doc.has_text():
        raise MediaError("No text could be found in this RTF file.")
    try:
        doc.header, doc.footer = _rtf_header_footer(text, "header"), _rtf_header_footer(text, "footer")
    except Exception:                                   # a header we can't make sense of must not stop the body from opening
        pass
    return doc


# ------------------------------------------------------------------ WordPerfect (rough)
def read_wpd(path):
    """WordPerfect documents: the text is pulled out as plain paragraphs.  Formatting is not understood, so this is approximate."""
    with open(path, "rb") as f:
        data = f.read()
    if not data.startswith(b"\xffWPC"):
        raise MediaError("This does not look like a WordPerfect document.")
    start = struct.unpack_from("<I", data, 4)[0]
    major = data[10] if len(data) > 10 else 0
    body = data[start:] if 0 < start < len(data) else data[16:]
    out = bytearray()
    i, n = 0, len(body)
    if major == 2 or major == 1 and False:           # WordPerfect 6+ (packets): find readable text runs instead
        pass
    if data[9:10] == b"\x0a" and major == 2:         # 6/7/8/9/X: function codes are 0xC0-0xFF with the length in the code
        pass
    while i < n:
        c = body[i]
        if c == 0x0A or c == 0x0D or c == 0x8D or c == 0x8A:
            out.append(0x0A)
            i += 1
        elif c in (0x20, 0x09) or 0x21 <= c <= 0x7E:
            out.append(c)
            i += 1
        elif c == 0xA9 or c == 0x80 or c == 0x81:
            out.append(0x20)
            i += 1
        elif 0x80 <= c <= 0xBF:
            i += 1
        elif 0xC0 <= c <= 0xFF:                       # function code: skip up to the matching close byte (best effort)
            j = body.find(bytes([c]), i + 1, i + 260)
            i = j + 1 if j != -1 else i + 1
        else:
            i += 1
    txt = out.decode("latin-1")
    paras = [re.sub(r"[ \t]+", " ", p).strip() for p in re.split(r"\n+", txt)]
    paras = [p for p in paras if len(re.findall(r"[A-Za-z]", p)) >= 2 or len(p) > 12]
    doc = Doc()
    for p in paras:
        doc.add(Para([Run(clean(p))]))
    if not doc.has_text():
        raise MediaError("No text could be found in this WordPerfect file.")
    doc.notes.append("WordPerfect files are read approximately: the text is shown, formatting is not.")
    return doc
