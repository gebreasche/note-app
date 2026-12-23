"""Editor references: footnotes and endnotes, captions, cross-references, contents, table of figures, sources and citations.

Everything works on the Qt document of the Editor. A reference is stored on the text itself (character properties FOOT/FEND/
FIELD/CITE, block property REFFMT) so it survives typing, undo and saving; `update_fields` refreshes all numbers and lists."""
from __future__ import annotations

import json

from PySide6.QtGui import QTextCharFormat, QTextCursor, QTextFormat

from . import editor_bridge as eb
from .docmodel import Para, Run, note_label

TOC_INSTR = 'TOC \\o "1-3" \\h \\z \\u'
TOF_INSTR = 'TOC \\h \\z \\c "{}"'
STYLES = ("APA", "MLA", "Numbered")
SRC_TYPES = ("Book", "Article", "Website", "Report", "Other")


# ------------------------------------------------------------------ small helpers
def _fragments(doc):
    """(position, length, char format) of every text fragment, in order."""
    b = doc.begin()
    while b.isValid():
        it = b.begin()
        while not it.atEnd():
            fr = it.fragment()
            if fr.isValid():
                yield fr.position(), fr.length(), fr.charFormat()
            it += 1
        b = b.next()


def _replace(doc, pos, length, text, fmt):
    c = QTextCursor(doc)
    c.setPosition(pos)
    c.setPosition(pos + length, QTextCursor.KeepAnchor)
    c.insertText(text, fmt)


def note_marks(doc, ends=False):
    """(position, length, text) of the footnote (or endnote) marks."""
    out = []
    for pos, n, f in _fragments(doc):
        if f.hasProperty(eb.FOOT) and bool(f.property(eb.FEND)) == ends:
            out.append((pos, n, f.property(eb.FOOT)))
    return out


def block_refs(block):
    return eb.ref_fmt_of(block.blockFormat())


def set_block_refs(block, **kw):
    d = block_refs(block)
    for k, v in kw.items():
        if v in (None, False, ""):
            d.pop(k, None)
        else:
            d[k] = v
    c = QTextCursor(block)
    bf = block.blockFormat()
    if d:
        bf.setProperty(eb.REFFMT, json.dumps(d))
    else:
        bf.clearProperty(eb.REFFMT)
    c.setBlockFormat(bf)


def heading_blocks(doc, top=3):
    out, b = [], doc.begin()
    while b.isValid():
        lv = b.blockFormat().headingLevel()
        if 0 < lv <= top and b.text().strip() and not block_refs(b).get("toc"):
            out.append(b)
        b = b.next()
    return out


def block_with_bookmark(doc, name):
    b = doc.begin()
    while b.isValid():
        if block_refs(b).get("bm") == name:
            return b
        b = b.next()
    return None


def ensure_bookmark(block, prefix):
    """The bookmark name of a block, made when it has none."""
    d = block_refs(block)
    if d.get("bm"):
        return d["bm"]
    doc, used, n = block.document(), set(), 1
    b = doc.begin()
    while b.isValid():
        used.add(block_refs(b).get("bm"))
        b = b.next()
    while f"{prefix}{n}" in used:
        n += 1
    set_block_refs(block, bm=f"{prefix}{n}")
    return f"{prefix}{n}"


def page_of(edit, block):
    """1-based page where a block starts in the Editor's page view."""
    lay = edit.document().documentLayout()
    return edit.geo.page_of(lay.blockBoundingRect(block).top()) + 1


def _insert_paras(edit, cur, paras):
    to = eb._To(edit.document())
    to.images = edit.window_images if hasattr(edit, "window_images") else {}
    to.text_px = edit.geo.tw
    to.blocks(cur, paras, True)


def _new_block_after(block):
    c = QTextCursor(block)
    c.movePosition(QTextCursor.EndOfBlock)
    c.insertBlock()
    return c


# ------------------------------------------------------------------ footnotes and endnotes
def insert_note(edit, text, end=False):
    cur = edit.textCursor()
    cur.clearSelection()
    f = QTextCharFormat()
    f.setProperty(eb.FOOT, text)
    f.setProperty(eb.FEND, bool(end))
    f.setVerticalAlignment(QTextCharFormat.AlignSuperScript)
    cur.beginEditBlock()
    start = cur.position()
    cur.insertText("1", f)
    cur.endEditBlock()
    renumber_notes(edit.document())
    cur = edit.textCursor()
    cur.setPosition(start + 1)
    edit.setTextCursor(cur)


def note_at(doc, pos):
    """The note mark under (or just before) a position as (position, length, text, is_end)."""
    for pos0, n, f in _fragments(doc):
        if f.hasProperty(eb.FOOT) and pos0 <= pos <= pos0 + n:
            return pos0, n, f.property(eb.FOOT), bool(f.property(eb.FEND))
    return None


def edit_note(doc, pos, text):
    for pos0, n, f in _fragments(doc):
        if f.hasProperty(eb.FOOT) and pos0 == pos:
            f2 = QTextCharFormat(f)
            f2.setProperty(eb.FOOT, text)
            c = QTextCursor(doc)
            c.setPosition(pos0)
            c.setPosition(pos0 + n, QTextCursor.KeepAnchor)
            c.mergeCharFormat(f2)
            return True
    return False


def renumber_notes(doc):
    """Footnote marks 1, 2, 3 … and endnote marks i, ii, iii … in reading order."""
    work = []
    for ends in (False, True):
        for k, (pos, n, _t) in enumerate(note_marks(doc, ends), 1):
            work.append((pos, n, note_label(k + (100000 if ends else 0))))
    c = QTextCursor(doc)
    c.joinPreviousEditBlock()
    for pos, n, label in sorted(work, reverse=True):
        c.setPosition(pos)
        c.setPosition(pos + n, QTextCursor.KeepAnchor)
        if c.selectedText() != label:
            f = c.charFormat()
            c.insertText(label, f)
    c.endEditBlock()


# ------------------------------------------------------------------ captions
def insert_caption(edit, label, text, below=True):
    """A caption paragraph `Label N: text` with a SEQ number, after (or before) the block holding the cursor."""
    doc = edit.document()
    cur = edit.textCursor()
    blk = cur.block()
    t = cur.currentTable()
    if t is not None:
        after = QTextCursor(doc)
        after.setPosition(t.lastPosition() + 1 if below else t.firstPosition() - 1)
        blk = after.block()
    cur.beginEditBlock()
    if below:
        c = _new_block_after(blk) if t is None else QTextCursor(doc)
        if t is not None:
            c.setPosition(t.lastPosition() + 1)
            c.insertBlock()
    else:
        c = QTextCursor(blk)
        c.movePosition(QTextCursor.StartOfBlock)
        c.insertBlock()
        c.movePosition(QTextCursor.PreviousBlock)
    p = Para([Run(label + " "), Run("1", field=f"SEQ {label}"), Run(f": {text}" if text else "")],
             "p", fmt={"cap": label, "bmruns": 2, "bm": ""})
    _insert_paras(edit, c, [p])
    ensure_bookmark(c.block(), "_Ref")
    cur.endEditBlock()
    update_fields(edit)
    return c.block()


def captions(doc, label=None):
    out, b = [], doc.begin()
    while b.isValid():
        d = block_refs(b)
        if d.get("cap") and (label is None or d["cap"] == label):
            out.append(b)
        b = b.next()
    return out


def caption_labels(doc):
    seen = []
    for b in captions(doc):
        lab = block_refs(b)["cap"]
        if lab not in seen:
            seen.append(lab)
    return seen or ["Figure", "Table"]


def _field_spans(doc):
    """(position, length, instruction, char format) of every field fragment."""
    return [(p, n, f.property(eb.FIELD), f) for p, n, f in _fragments(doc) if f.hasProperty(eb.FIELD) and f.property(eb.FIELD)]


def caption_text(block):
    """`Figure 3`: the caption's text up to the end of its number."""
    start = block.position()
    end = start
    it = block.begin()
    while not it.atEnd():
        fr = it.fragment()
        if fr.isValid():
            end = fr.position() + fr.length()
            if fr.charFormat().property(eb.FIELD) and str(fr.charFormat().property(eb.FIELD)).startswith("SEQ"):
                break
        it += 1
    return block.text()[: end - start]


# ------------------------------------------------------------------ cross-references
def ref_targets(doc):
    """(label shown in the dialog, kind, block) for every heading and caption."""
    out = [(f"{'  ' * (b.blockFormat().headingLevel() - 1)}{b.text().strip()}", "Heading", b) for b in heading_blocks(doc, 9)]
    out += [(caption_text(b) + ": " + b.text()[len(caption_text(b)) + 2:], "Caption", b) for b in captions(doc)]
    return out


def insert_xref(edit, block, as_page=False):
    name = ensure_bookmark(block, "_Ref")
    doc = edit.document()
    if as_page:
        shown, instr = str(page_of(edit, block)), f"PAGEREF {name} \\h"
    else:
        shown = caption_text(block) if block_refs(block).get("cap") else block.text().strip()
        instr = f"REF {name} \\h"
    f = QTextCharFormat()
    f.setProperty(eb.FIELD, instr)
    f.setAnchor(True)
    f.setAnchorHref("#" + name)
    cur = edit.textCursor()
    cur.insertText(shown, f)
    edit.setTextCursor(cur)


# ------------------------------------------------------------------ sources and citations
def style_of(sources):
    for s in sources:
        if s.get("id") == "_style":
            return s.get("style", "APA")
    return "APA"


def set_style(sources, style):
    for s in sources:
        if s.get("id") == "_style":
            s["style"] = style
            return
    sources.append({"id": "_style", "style": style})


def real_sources(sources):
    return [s for s in sources if s.get("id") and s["id"] != "_style"]


def _authors(s):
    return [a.strip() for a in str(s.get("author", "")).split(";") if a.strip()]


def _last(a):
    return a.split(",")[0].strip() if "," in a else (a.split()[-1] if a.split() else a)


def _initials(a):
    if "," in a:
        last, first = [x.strip() for x in a.split(",", 1)]
    else:
        parts = a.split()
        last, first = (parts[-1], " ".join(parts[:-1])) if parts else (a, "")
    ini = " ".join(w[0] + "." for w in first.replace("-", " ").split() if w)
    return last, ini, first


def _join(names, last_sep):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + last_sep + names[-1]


def format_citation(s, style, number=1):
    a, yr = _authors(s), s.get("year", "") or "n.d."
    if style == "Numbered":
        return f"[{number}]"
    if not a:
        who = s.get("title", "?")
    elif len(a) == 1:
        who = _last(a[0])
    elif len(a) == 2:
        who = f"{_last(a[0])} {'&' if style == 'APA' else 'and'} {_last(a[1])}"
    else:
        who = f"{_last(a[0])} et al."
    return f"({who}, {yr})" if style == "APA" else f"({who})"


def format_bib(s, style, number=1):
    a = _authors(s)
    t, pub, yr, url = s.get("title", ""), s.get("publisher", ""), s.get("year", ""), s.get("url", "")
    if style == "APA":
        names = []
        for x in a:
            last, ini, _f = _initials(x)
            names.append(f"{last}, {ini}".strip().rstrip(","))
        who = _join(names, ", & ") if names else t
        out = f"{who} ({yr or 'n.d.'}). {t + '.' if names and t else ''}"
        out += f" {pub}." if pub else ""
    elif style == "MLA":
        if a:
            last, _i, first = _initials(a[0])
            names = [f"{last}, {first}".rstrip(", ")] + ([f"and {a[1]}"] if len(a) == 2 else [])
            who = names[0] + (", " + names[1] if len(names) > 1 else "") if len(a) <= 2 else f"{last}, {first}, et al"
            out = f"{who.rstrip('.')}. {t}."
        else:
            out = f"{t}."
        out += f" {pub}," if pub else ""
        out += f" {yr}." if yr else ""
    else:
        names = []
        for x in a:
            last, ini, _f = _initials(x)
            names.append(f"{ini} {last}".strip())
        out = f"[{number}] {_join(names, ' and ') + ', ' if names else ''}\u201c{t},\u201d{' ' + pub + ',' if pub else ''} {yr}."
    out = " ".join(out.split())
    if url:
        out += " " + url
    return out.replace("..", ".")


def insert_citation(edit, sid, sources):
    s = next((x for x in real_sources(sources) if x["id"] == sid), None)
    if s is None:
        return
    f = QTextCharFormat()
    f.setProperty(eb.CITE, sid)
    edit.textCursor().insertText(format_citation(s, style_of(sources), 1), f)
    update_fields(edit, sources=sources)


def _citation_order(doc):
    seen = []
    for _p, _n, f in _fragments(doc):
        if f.hasProperty(eb.CITE) and f.property(eb.CITE) and f.property(eb.CITE) not in seen:
            seen.append(f.property(eb.CITE))
    return seen


def bib_blocks(doc):
    out, b = [], doc.begin()
    while b.isValid():
        if block_refs(b).get("bib"):
            out.append(b)
        b = b.next()
    return out


def insert_bibliography(edit, sources, title="Bibliography"):
    doc = edit.document()
    cur = edit.textCursor()
    cur.beginEditBlock()
    c = _new_block_after(cur.block())
    _insert_paras(edit, c, [Para([Run(title, b=True)], "p", fmt={"before": 12, "bibtitle": True}), Para([Run("")], "p", fmt={"bib": True})])
    cur.endEditBlock()
    update_fields(edit, sources=sources)


def _regen_bib(edit, sources):
    doc = edit.document()
    blocks = bib_blocks(doc)
    if not blocks:
        return
    style = style_of(sources)
    order = _citation_order(doc)
    srcs = real_sources(sources)
    by_id = {s["id"]: s for s in srcs}
    if style == "Numbered":
        used = [by_id[i] for i in order if i in by_id] or srcs
    else:
        used = sorted([by_id[i] for i in order if i in by_id] or srcs, key=lambda s: (_last(_authors(s)[0]) if _authors(s) else s.get("title", "")).lower())
    paras = [Para([Run(format_bib(s, style, k))], "p", fmt={"bib": True, "left": 36, "first": -36}) for k, s in enumerate(used, 1)] or [Para([Run("")], "p", fmt={"bib": True})]
    _replace_region(edit, blocks[0], blocks[-1], paras)


def _regen_citations(doc, sources):
    style = style_of(sources)
    by_id = {s["id"]: s for s in real_sources(sources)}
    order = _citation_order(doc)
    work = [(p, n, f) for p, n, f in _fragments(doc) if f.hasProperty(eb.CITE) and f.property(eb.CITE) in by_id]
    c = QTextCursor(doc)
    c.joinPreviousEditBlock()
    for p, n, f in sorted(work, key=lambda w: w[0], reverse=True):
        sid = f.property(eb.CITE)
        text = format_citation(by_id[sid], style, order.index(sid) + 1)
        c.setPosition(p)
        c.setPosition(p + n, QTextCursor.KeepAnchor)
        if c.selectedText() != text:
            c.insertText(text, f)
    c.endEditBlock()


# ------------------------------------------------------------------ contents and table of figures
def _region(doc, key, instr_has=None):
    """First and last block of a generated contents list (key 'toc' or 'tof'), or None."""
    first = last = None
    b = doc.begin()
    while b.isValid():
        d = block_refs(b)
        if d.get(key):
            if first is None:
                first = b
            last = b
            if d.get("tocend"):
                break
        elif first is not None:
            break
        b = b.next()
    return (first, last) if first is not None else None


def _replace_region(edit, first, last, paras):
    doc = edit.document()
    c = QTextCursor(doc)
    c.beginEditBlock()
    c.setPosition(first.position())
    c.setPosition(last.position() + last.length() - 1, QTextCursor.KeepAnchor)
    c.removeSelectedText()
    cf = QTextCharFormat()
    c.setCharFormat(cf)
    bf = c.blockFormat()
    bf.clearProperty(eb.REFFMT)
    c.setBlockFormat(bf)
    _insert_paras(edit, c, paras)
    c.endEditBlock()


def toc_paras(edit, entries, key, instr):
    paras = []
    tw = edit.geo.tw / eb.PX
    for k, (text, level, bm, page) in enumerate(entries):
        fmt = {key: level if key == "toc" else 1, "tocbm": bm, "tabs": [(round(tw, 1), "right", "dot")]}
        if k == 0:
            fmt["tocstart"] = instr
        if k == len(entries) - 1:
            fmt["tocend"] = True
        paras.append(Para([Run(text), Run("\t"), Run(str(page), field=f"PAGEREF {bm} \\h" if bm else "")], "p", fmt=fmt))
    if not paras:
        paras = [Para([Run("No entries.", i=True), Run("\t"), Run("")], "p", fmt={key: 1, "tocstart": instr, "tocend": True})]
    return paras


def build_toc(edit, levels=3):
    doc = edit.document()
    entries = []
    for b in heading_blocks(doc, levels):
        entries.append((b.text().strip(), b.blockFormat().headingLevel(), ensure_bookmark(b, "_Toc"), page_of(edit, b)))
    paras = toc_paras(edit, entries, "toc", f'TOC \\o "1-{levels}" \\h \\z \\u')
    reg = _region(doc, "toc")
    if reg:
        _replace_region(edit, *reg, paras)
    else:
        cur = edit.textCursor()
        cur.beginEditBlock()
        c = _new_block_after(cur.block()) if cur.block().text() else cur
        _insert_paras(edit, c, paras)
        cur.endEditBlock()
    return len(entries)


def build_tof(edit, label):
    doc = edit.document()
    entries = []
    for b in captions(doc, label):
        entries.append((b.text().strip(), 1, ensure_bookmark(b, "_Ref"), page_of(edit, b)))
    paras = toc_paras(edit, entries, "tof", TOF_INSTR.format(label))
    reg = _region(doc, "tof")
    if reg:
        _replace_region(edit, *reg, paras)
    else:
        cur = edit.textCursor()
        cur.beginEditBlock()
        c = _new_block_after(cur.block()) if cur.block().text() else cur
        _insert_paras(edit, c, paras)
        cur.endEditBlock()
    return len(entries)


def _toc_levels(doc):
    reg = _region(doc, "toc")
    if reg:
        import re
        m = re.search(r'-(\d)', str(block_refs(reg[0]).get("tocstart", "")))
        if m:
            return int(m.group(1))
    return 3


# ------------------------------------------------------------------ everything at once
def _renumber_seq(doc):
    counters, work = {}, []
    for p, n, ins, f in _field_spans(doc):
        parts = ins.split()
        if parts[0] == "SEQ" and len(parts) > 1:
            counters[parts[1]] = counters.get(parts[1], 0) + 1
            work.append((p, n, str(counters[parts[1]]), f))
    c = QTextCursor(doc)
    c.joinPreviousEditBlock()
    for p, n, text, f in sorted(work, key=lambda w: w[0], reverse=True):
        c.setPosition(p)
        c.setPosition(p + n, QTextCursor.KeepAnchor)
        if c.selectedText() != text:
            c.insertText(text, f)
    c.endEditBlock()


def _refresh_refs(edit):
    doc = edit.document()
    work = []
    for p, n, ins, f in _field_spans(doc):
        parts = ins.split()
        if parts[0] in ("REF", "PAGEREF") and len(parts) > 1:
            blk = block_with_bookmark(doc, parts[1])
            if blk is None:
                continue
            if parts[0] == "PAGEREF":
                text = str(page_of(edit, blk))
            else:
                text = caption_text(blk) if block_refs(blk).get("cap") else blk.text().strip()
            work.append((p, n, text, f))
    c = QTextCursor(doc)
    c.joinPreviousEditBlock()
    for p, n, text, f in sorted(work, key=lambda w: w[0], reverse=True):
        c.setPosition(p)
        c.setPosition(p + n, QTextCursor.KeepAnchor)
        if c.selectedText() != text:
            c.insertText(text, f)
    c.endEditBlock()


def update_fields(edit, sources=None):
    """Renumber notes and captions, refresh cross-references, contents, tables of figures, citations and the bibliography."""
    doc = edit.document()
    if sources is None:
        sources = getattr(edit, "sources", [])
    mod = doc.isModified()
    renumber_notes(doc)
    _renumber_seq(doc)
    _regen_citations(doc, sources)
    _regen_bib(edit, sources)
    for _pass in range(2):                       # page numbers can move the pages, so twice
        edit.repaginate()
        _refresh_refs(edit)
        if _region(doc, "toc"):
            build_toc(edit, _toc_levels(doc))
        reg = _region(doc, "tof")
        if reg:
            import re
            m = re.search(r'"([^"]+)"', str(block_refs(reg[0]).get("tocstart", "")))
            build_tof(edit, m.group(1) if m else "Figure")
    edit.repaginate()
    if not mod:
        pass
    return True


def goto_bookmark(edit, name):
    blk = block_with_bookmark(edit.document(), name)
    if blk is None:
        return False
    c = QTextCursor(blk)
    edit.setTextCursor(c)
    edit.ensureCursorVisible()
    return True
