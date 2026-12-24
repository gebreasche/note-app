"""Editor review tools: tracked changes, spell check, wildcard search, bookmarks, document inspector, format painter, symbols."""
from __future__ import annotations

import json
import re
import time

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor

from . import editor_bridge as eb
from .docmodel import Doc, Para, Run, Table


# ------------------------------------------------------------------ tracked changes
def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_rev(kind, author):
    return f"{kind}|{(author or 'Author').replace('|', ' ')}|{stamp()}"


def _frags(doc, a=None, b=None):
    """(start, end, char format) of text fragments overlapping [a, b)."""
    out = []
    blk = doc.begin()
    while blk.isValid():
        it = blk.begin()
        while not it.atEnd():
            fr = it.fragment()
            if fr.isValid():
                s, e = fr.position(), fr.position() + fr.length()
                if a is None or (e > a and s < b):
                    out.append((max(s, a) if a is not None else s, min(e, b) if a is not None else e, fr.charFormat()))
            it += 1
        blk = blk.next()
    return out


def revisions(doc):
    """Tracked changes as (start, end, kind, author, date), neighbouring pieces with the same mark merged."""
    out = []
    for s, e, f in _frags(doc):
        rev = f.property(eb.REV) if f.hasProperty(eb.REV) else ""
        if not rev:
            continue
        kind, _x, rest = rev.partition("|")
        author, _x, date = rest.partition("|")
        if out and out[-1][1] == s and out[-1][2:] == (kind, author, date):
            out[-1] = (out[-1][0], e, kind, author, date)
        else:
            out.append((s, e, kind, author, date))
    return out


def _set(doc, s, e, fmt):
    c = QTextCursor(doc)
    c.setPosition(s)
    c.setPosition(e, QTextCursor.KeepAnchor)
    c.setCharFormat(fmt)


def mark_range(doc, a, b, kind, author):
    """Mark [a, b) as inserted or deleted text. Text the same author inserted is simply removed when deleted.
    Returns the position after the range."""
    if kind == "del" and "\u2029" in _text(doc, a, b):
        c = QTextCursor(doc)                              # a paragraph break cannot carry a mark: delete for real
        c.setPosition(a)
        c.setPosition(b, QTextCursor.KeepAnchor)
        c.removeSelectedText()
        return a
    removed = 0
    work = _frags(doc, a, b)
    for s, e, f in sorted(work, key=lambda w: w[0], reverse=True):
        cur = f.property(eb.REV) if f.hasProperty(eb.REV) else ""
        if kind == "del" and cur.startswith("ins|" + (author or "Author")):
            c = QTextCursor(doc)
            c.setPosition(s)
            c.setPosition(e, QTextCursor.KeepAnchor)
            c.removeSelectedText()
            removed += e - s
            continue
        if cur.startswith("del"):
            continue
        f2 = QTextCharFormat(f)
        eb.mark_revision(f2, new_rev(kind, author))
        _set(doc, s, e, f2)
    return b - removed


def _text(doc, a, b):
    c = QTextCursor(doc)
    c.setPosition(a)
    c.setPosition(b, QTextCursor.KeepAnchor)
    return c.selectedText()


def resolve(doc, a, b, accept):
    """Accept or reject every tracked change in [a, b)."""
    n = 0
    for s, e, f in sorted(_frags(doc, a, b), key=lambda w: w[0], reverse=True):
        rev = f.property(eb.REV) if f.hasProperty(eb.REV) else ""
        if not rev:
            continue
        n += 1
        keep = (rev.startswith("ins") and accept) or (rev.startswith("del") and not accept)
        if keep:
            f2 = QTextCharFormat(f)
            eb.unmark_revision(f2)
            _set(doc, s, e, f2)
        else:
            c = QTextCursor(doc)
            c.setPosition(s)
            c.setPosition(e, QTextCursor.KeepAnchor)
            c.removeSelectedText()
    return n


def resolve_model(doc: Doc):
    """A copy-free pass over a model: deleted text goes, inserted text becomes ordinary text (for formats without tracked changes)."""
    def para(p):
        p.runs = [r for r in p.runs if not r.rev.startswith("del")]
        for r in p.runs:
            r.rev = ""

    def walk(blocks):
        for b in blocks:
            if isinstance(b, Para):
                para(b)
            elif isinstance(b, Table):
                for row in b.rows:
                    for cell in row:
                        walk(cell.blocks)
    walk(doc.blocks)
    return doc


def model_has_revisions(doc: Doc):
    def walk(blocks):
        for b in blocks:
            if isinstance(b, Para) and any(r.rev for r in b.runs):
                return True
            if isinstance(b, Table) and any(walk(c.blocks) for row in b.rows for c in row):
                return True
        return False
    return walk(doc.blocks)


def goto_change(edit, forward=True):
    """Select the next/previous tracked change; False when there are none."""
    doc = edit.document()
    revs = revisions(doc)
    if not revs:
        return None
    pos = edit.textCursor().selectionEnd() if forward else edit.textCursor().selectionStart()
    pick = None
    if forward:
        pick = next((r for r in revs if r[0] >= pos), revs[0])
    else:
        pick = next((r for r in reversed(revs) if r[1] <= pos - (0 if edit.textCursor().hasSelection() else 0) and r[0] < pos), revs[-1])
    c = QTextCursor(doc)
    c.setPosition(pick[0])
    c.setPosition(pick[1], QTextCursor.KeepAnchor)
    edit.setTextCursor(c)
    edit.ensureCursorVisible()
    return pick


# ------------------------------------------------------------------ spell check
WORD = re.compile(r"[A-Za-z\u00C0-\u024F]+(?:['\u2019][A-Za-z]+)*")
_LANGS = {"en", "es", "fr", "de", "it", "pt", "ru", "nl", "ar", "fa", "eu", "lv"}
_checkers = {}
personal = set()
ignored = set()


def lang_code(lang):
    c = (lang or "en").lower().replace("_", "-").split("-")[0]
    return c if c in _LANGS else ("en" if c in ("", "en") else None)


def checker(code="en"):
    if code not in _checkers:
        from spellchecker import SpellChecker
        _checkers[code] = SpellChecker(language=code)
    return _checkers[code]


def is_misspelled(word, code="en"):
    w = word.replace("\u2019", "'")
    if len(w) < 2 or w.isupper():
        return False
    lw = w.lower()
    if lw in personal or lw in ignored:
        return False
    sp = checker(code)
    if sp.known([lw]):
        return False
    if lw.endswith("'s") and sp.known([lw[:-2]]):
        return False
    return True


def suggestions(word, code="en", n=6):
    sp = checker(code)
    cands = sp.candidates(word.lower().replace("\u2019", "'")) or set()
    out = sorted(cands, key=lambda w: -sp.word_frequency[w])[:n]
    if word[:1].isupper():
        out = [w.capitalize() for w in out]
    return [w for w in out if w != word]


def next_misspelling(doc, start, code="en"):
    """(position, length, word) of the next misspelled word at or after `start`, or None."""
    blk = doc.findBlock(start)
    while blk.isValid():
        text = blk.text()
        off = max(0, start - blk.position())
        for m in WORD.finditer(text, off):
            if is_misspelled(m.group(), code):
                return blk.position() + m.start(), len(m.group()), m.group()
        blk = blk.next()
    return None


class SpellHighlighter(QSyntaxHighlighter):
    """Red wavy line under misspelled words (only drawn, never saved)."""
    def __init__(self, doc, get_code):
        super().__init__(doc)
        self.get_code = get_code
        self.fmt = QTextCharFormat()
        self.fmt.setUnderlineStyle(QTextCharFormat.SpellCheckUnderline)
        self.fmt.setUnderlineColor(QColor("#e53935"))

    def highlightBlock(self, text):                      # noqa: N802
        code = self.get_code()
        if not code:
            return
        for m in WORD.finditer(text):
            if is_misspelled(m.group(), code):
                self.setFormat(m.start(), len(m.group()), self.fmt)


def load_personal(path):
    try:
        personal.update(w.strip().lower() for w in open(path, encoding="utf-8") if w.strip())
    except OSError:
        pass


def add_personal(word, path=None):
    personal.add(word.lower())
    if path:
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write(word.lower() + "\n")
        except OSError:
            pass


# ------------------------------------------------------------------ search with wildcards or regular expressions
def to_pattern(text, mode):
    """The regular expression (as text) for a search; mode "plain", "wildcard" (Word's ? * < > [!a-z] @ (…) \\1) or "regex"."""
    if mode == "regex":
        return text
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if mode == "plain":
            out.append(re.escape(ch))
        elif ch == "\\" and i + 1 < len(text):
            out.append(re.escape(text[i + 1]))
            i += 1
        elif ch == "?":
            out.append(".")
        elif ch == "*":
            out.append(".*?")
        elif ch in "<>":
            out.append(r"\b")
        elif ch == "@":
            out.append("+")
        elif ch == "[" and "]" in text[i + 1:]:
            j = text.index("]", i + 1)
            body = text[i + 1:j]
            out.append("[" + ("^" + body[1:] if body.startswith("!") else body) + "]")
            i = j
        elif ch in "(){}":
            out.append(ch)
        else:
            out.append(re.escape(ch))
        i += 1
    return "".join(out)


def compile_search(text, mode, case):
    """-> (QRegularExpression, python re) or None when the pattern is not valid."""
    pat = to_pattern(text, mode)
    try:
        py = re.compile(pat, 0 if case else re.IGNORECASE)
    except re.error:
        return None
    q = QRegularExpression(pat)
    if not case:
        q.setPatternOptions(QRegularExpression.CaseInsensitiveOption)
    return (q, py) if q.isValid() else None


def expand(py, selected, repl, mode):
    """The replacement for the selected text (\\1 … \\9 are the groups in wildcard/regex mode)."""
    if mode == "plain":
        return repl
    m = py.fullmatch(selected)
    if m is None:
        return repl
    try:
        return m.expand(repl.replace("^p", "\n").replace("^t", "\t"))
    except (re.error, IndexError):
        return repl


# ------------------------------------------------------------------ bookmarks
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,39}")


def user_bookmarks(doc):
    from . import editor_refs as er
    out, b = [], doc.begin()
    while b.isValid():
        n = er.block_refs(b).get("bm", "")
        if n and not n.startswith("_"):
            out.append((n, b))
        b = b.next()
    return out


def add_bookmark(doc, block, name):
    """Returns an error text, or "" when the bookmark was added to the paragraph."""
    from . import editor_refs as er
    if not NAME.fullmatch(name or ""):
        return "A bookmark name starts with a letter and has only letters, digits and _ (up to 40)."
    other = er.block_with_bookmark(doc, name)
    if other is not None and other.position() != block.position():
        return "Another paragraph already has this bookmark."
    old = er.block_refs(block).get("bm", "")
    if old.startswith("_"):
        return "This paragraph already carries an automatic mark used by a contents list or cross-reference."
    er.set_block_refs(block, bm=name, bmruns=0)
    return ""


def delete_bookmark(block):
    from . import editor_refs as er
    er.set_block_refs(block, bm="", bmruns=0)


# ------------------------------------------------------------------ format painter
def capture_format(edit):
    cur = edit.textCursor()
    cf = QTextCharFormat(cur.charFormat() if not cur.hasSelection() else cur.charFormat())
    for p in (eb.FOOT, eb.FEND, eb.FIELD, eb.CITE, eb.COMMENT, eb.REV, eb.REVORIG):
        cf.clearProperty(p)
    bf = cur.blockFormat()
    return cf, bf


def apply_format(edit, saved):
    cf, bf = saved
    cur = edit.textCursor()
    cur.beginEditBlock()
    if cur.hasSelection():
        keep_link = None
        cur.mergeCharFormat(cf)
    cur.mergeBlockFormat(_plain_block(bf))
    cur.endEditBlock()


def _plain_block(bf):
    from PySide6.QtGui import QTextBlockFormat
    n = QTextBlockFormat(bf)
    for p in (eb.REFFMT, eb.TOCRAW):
        n.clearProperty(p)
    return n


# ------------------------------------------------------------------ old Ethiopic fonts
def convert_old_fonts(doc, start, end, system, out_font):
    """Convert text in old Ethiopic fonts inside [start, end) of a Qt document to Unicode, written in `out_font`.
    `system` None finds old fonts by name; a system name treats all text in the range as that system. Returns the characters changed."""
    from . import legacy_geez as lg
    forced = lg.keyboard_table(system) if system else None
    changed = 0
    blk = doc.findBlock(start)
    jobs = []
    while blk.isValid() and blk.position() < end:
        frs = []
        it = blk.begin()
        while not it.atEnd():
            fr = it.fragment()
            if fr.isValid():
                s, e = max(fr.position(), start), min(fr.position() + fr.length(), end)
                f = fr.charFormat()
                fam = (f.fontFamilies()[0] if f.fontFamilies() else "")
                if e > s:
                    frs.append([s, e, f, fr.text()[s - fr.position():e - fr.position()], forced or lg.table_for_font(fam)])
            it += 1
        for k in range(1, len(frs)):                       # a mark glyph that starts a fragment belongs to the letter before it
            if frs[k][4] and frs[k][4] == frs[k - 1][4]:
                j = lg.join_len(frs[k - 1][3], frs[k][3], frs[k][4])
                if j:
                    frs[k - 1][3] += frs[k][3][:j]
                    frs[k][3] = frs[k][3][j:]
        jobs += [fr for fr in frs if fr[4]]
        blk = blk.next()
    c = QTextCursor(doc)
    c.beginEditBlock()
    for s, e, f, text, table in sorted(jobs, key=lambda j: j[0], reverse=True):
        new = lg.convert(text, table)
        f2 = QTextCharFormat(f)
        f2.setFontFamilies([out_font])
        c.setPosition(s)
        c.setPosition(e, QTextCursor.KeepAnchor)
        c.insertText(new, f2) if new else c.removeSelectedText()
        changed += len(text)
    c.endEditBlock()
    return changed


# ------------------------------------------------------------------ symbols
SYMBOLS = {
    "Common": "©®™§¶†‡•…‰′″°±×÷≠≈≤≥∞µ¼½¾¹²³€£¥¢¤¿¡«»‹›",
    "Punctuation": "–—‘’“”„‚‹›«»…·•‣⁃※‼⁇⁈⁉¦|\u00a0",
    "Arrows": "←↑→↓↔↕⇐⇑⇒⇓⇔↖↗↘↙↩↪⟵⟶⟷➔➜➡",
    "Math": "±×÷≠≈≡≤≥<>∞∑∏√∫∂∆∇∈∉∩∪⊂⊃⊆⊇∧∨¬∀∃∅∴∵∝∠⊥∥",
    "Greek": "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρστυφχψω",
    "Currency": "$€£¥¢₹₽₩₪₫₴₦₱฿₡₲₵₺₼",
    "Ge'ez punctuation": "።፣፤፥፦፧፨፠፡፟",
    "Boxes and shapes": "■□▪▫▲△▶▷▼▽◀◁◆◇○●◎★☆✓✔✗✘☐☑☒♠♣♥♦♪♫☎✉",
}


# ------------------------------------------------------------------ document inspector
def inspect_model(doc: Doc, author="", title=""):
    """Counts and personal details found in a document model, as (label, value) rows."""
    stats = dict(paragraphs=0, headings=0, tables=0, images=0, comments=0, footnotes=0, links=0, fields=0, ins=0, dele=0, words=0)
    comments = []

    def walk(blocks):
        for b in blocks:
            if isinstance(b, Para):
                stats["paragraphs"] += 1
                stats["headings"] += b.kind == "h"
                for r in b.runs:
                    stats["words"] += len(r.text.split()) if not r.rev.startswith("del") else 0
                    if r.note:
                        stats["comments"] += 1
                        comments.append(r.note)
                    stats["footnotes"] += bool(r.foot)
                    stats["links"] += bool(r.link)
                    stats["fields"] += bool(r.field)
                    stats["ins"] += r.rev.startswith("ins")
                    stats["dele"] += r.rev.startswith("del")
            elif isinstance(b, Table):
                stats["tables"] += 1
                for row in b.rows:
                    for c in row:
                        walk(c.blocks)
            elif b.__class__.__name__ == "Image":
                stats["images"] += 1
    walk(doc.blocks)
    return stats, comments


def strip_comments(doc):
    n = 0
    for s, e, f in sorted(_frags(doc), key=lambda w: w[0], reverse=True):
        if f.hasProperty(eb.COMMENT) and f.property(eb.COMMENT):
            f2 = QTextCharFormat(f)
            f2.clearProperty(eb.COMMENT)
            f2.setToolTip("")
            f2.setUnderlineStyle(QTextCharFormat.NoUnderline)
            _set(doc, s, e, f2)
            n += 1
    return n
