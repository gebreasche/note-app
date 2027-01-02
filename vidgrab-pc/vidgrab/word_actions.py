"""What the ribbon's buttons do to the text (Home tab): clipboard, font, paragraph, styles, find/replace.

`Actions` is mixed into DocCanvas. `do(name, value)` is the one entry point; it takes the same (name, value) pairs the ribbon
announces and returns True when it did something.
"""
from PySide6.QtCore import QMimeData, QUrl, Qt
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
                           QTextDocumentFragment, QTextFormat, QTextListFormat)

import json

from .editor_bridge import FX, SPACED, HEADING_PT, KIND, REFFMT, apply_fx, clear_fx, insert_page_break, ref_fmt_of, tab_stop

STYLE = QTextFormat.UserProperty + 40            # block property: the id of the style applied to the paragraph
SIZES = [8, 9, 10, 10.5, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72]
LISTS = {"disc": QTextListFormat.ListDisc, "circle": QTextListFormat.ListCircle, "square": QTextListFormat.ListSquare,
         "arrow": QTextListFormat.ListDisc, "check": QTextListFormat.ListSquare, "decimal": QTextListFormat.ListDecimal,
         "decimal_paren": QTextListFormat.ListDecimal, "roman": QTextListFormat.ListUpperRoman,
         "alpha_upper": QTextListFormat.ListUpperAlpha, "alpha_lower": QTextListFormat.ListLowerAlpha,
         "mixed": QTextListFormat.ListDecimal, "legal": QTextListFormat.ListDecimal}
UNDERLINES = {"single": QTextCharFormat.SingleUnderline, "double": QTextCharFormat.SingleUnderline,
              "dotted": QTextCharFormat.DotLine, "dashed": QTextCharFormat.DashUnderline, "wave": QTextCharFormat.WaveUnderline,
              "words": QTextCharFormat.SingleUnderline}
_shared = {"painter": None}
READ_OK = {"copy", "select_all", "find", "find_advanced", "replace_word_no", "restrict_editing", "comment_go", "change_go", "word_count",
           "spelling_no", "show_comments", "review_pane", "track_changes_no", "accessibility", "thesaurus", "help", "show_training",
           "whats_new", "show_marks"}


class Actions:
    def _init_actions(self):
        self.painter_fmt = None
        self.painter_on = False
        self.find_text = ""
        self.find_flags = QTextDocument.FindFlags()

    # ---------------------------------------------------------------- reading the formatting under the caret
    def _char(self):
        return self.cur.charFormat()

    def state(self):
        """What the ribbon should show for the text at the caret."""
        cf, bf = self.cur.charFormat(), self.cur.blockFormat()
        if self.cur.hasSelection():                              # the formatting of the first character selected
            c = QTextCursor(self.cur)
            c.setPosition(self.cur.selectionStart() + 1)
            cf = c.charFormat()
        base = self.doc.defaultFont()
        fam = cf.font().family() if (cf.hasProperty(QTextFormat.FontFamily) or cf.hasProperty(QTextFormat.FontFamilies)) else base.family()
        size = cf.fontPointSize() or base.pointSizeF()
        va = cf.verticalAlignment()
        return {"font": fam, "size": size, "bold": cf.fontWeight() >= QFont.Bold, "italic": cf.fontItalic(),
                "underline": cf.underlineStyle() != QTextCharFormat.NoUnderline, "strike": cf.fontStrikeOut(),
                "subscript": va == QTextCharFormat.AlignSubScript, "superscript": va == QTextCharFormat.AlignSuperScript,
                "align": self._align_key(bf), "style": self.style_of(self.cur.block()),
                "list": self.cur.currentList() is not None}

    @staticmethod
    def _align_key(bf):
        a = bf.alignment()
        if a & Qt.AlignHCenter:
            return "center"
        if a & Qt.AlignRight:
            return "right"
        if a & Qt.AlignJustify:
            return "justify"
        return "left"

    @staticmethod
    def style_of(block):
        bf = block.blockFormat()
        s = bf.property(STYLE)
        if s:
            return s
        if bf.headingLevel():
            return "h%d" % min(3, bf.headingLevel())
        if bf.property(KIND) == "quote":
            return "quote"
        return "normal"

    # ---------------------------------------------------------------- one door for every command
    def do(self, name, value=None):
        fn = getattr(self, "cmd_" + name, None)
        if self.read_only and name not in READ_OK:
            self.page_notice("This document is read only (Review → Restrict Editing).")
            return False
        if fn is None:
            if name not in ("thesaurus", "help", "show_training", "whats_new"):
                self.unhandled.emit(name, value)
            return False
        edit = QTextCursor(self.doc)               # one undo step per command
        edit.beginEditBlock()
        try:
            fn(value)
        finally:
            edit.endEditBlock()
        self.setFocus()
        self._moved(keep_goal=True)
        return True

    # ---- helpers that apply a change to a selection (or to the word at the caret, like Word)
    def _span(self):
        c = QTextCursor(self.cur)
        if c.hasSelection():
            return c
        txt = self.doc.characterAt
        p = c.position()
        if p > 0 and txt(p - 1).isalnum() and txt(p).isalnum():       # inside a word: the whole word
            c.select(QTextCursor.WordUnderCursor)
            return c
        return None

    def _chars(self, fn):
        """Changes the character formatting: of the selection, of the word the caret is in, or of what is typed next."""
        span = self._span()
        if span is None:
            cf = self.cur.charFormat()
            new = fn(cf)
            self.cur.setCharFormat(new if new is not None else cf)
            return
        a, b = span.selectionStart(), span.selectionEnd()
        pos = a
        while pos < b:
            c = QTextCursor(self.doc)
            c.setPosition(pos + 1)
            frag_start = pos
            cf = c.charFormat()
            end = pos + 1
            while end < b:                                       # extend while the format stays the same
                c2 = QTextCursor(self.doc)
                c2.setPosition(end + 1)
                if c2.charFormat() != cf:
                    break
                end += 1
            c3 = QTextCursor(self.doc)
            c3.setPosition(frag_start)
            c3.setPosition(end, QTextCursor.KeepAnchor)
            new = fn(cf)
            c3.setCharFormat(new if new is not None else cf)
            pos = end
        if not self.cur.hasSelection():
            ncf = self.cur.charFormat()
            new = fn(ncf)
            self.cur.setCharFormat(new if new is not None else ncf)

    def _blocks(self):
        a, b = self.cur.selectionStart(), self.cur.selectionEnd()
        blk = self.doc.findBlock(a)
        out = []
        while blk.isValid() and blk.position() <= max(a, b):
            out.append(blk)
            blk = blk.next()
            if blk.isValid() and blk.position() > b:
                break
        return out

    def _paras(self, fn):
        for blk in self._blocks():
            c = QTextCursor(blk)
            bf = c.blockFormat()
            fn(bf)
            c.setBlockFormat(bf)

    # ---------------------------------------------------------------- clipboard
    def cmd_copy(self, _v=None):
        if not self.cur.hasSelection():
            return
        frag = QTextDocumentFragment(self.cur)
        md = QMimeData()
        md.setText(frag.toPlainText())
        md.setHtml(frag.toHtml())
        QGuiApplication.clipboard().setMimeData(md)
        _shared["frag"] = (frag, frag.toPlainText())

    def cmd_cut(self, _v=None):
        if self.cur.hasSelection():
            self.cmd_copy()
            if self.track:
                self._track_delete(self.cur.selectionStart(), self.cur.selectionEnd(), True)
            else:
                self.cur.removeSelectedText()

    def cmd_paste(self, mode="keep"):
        if not self.track:
            return self._paste(mode)
        from . import editor_bridge as eb, editor_review as rv
        if self.cur.hasSelection():
            self._track_delete(self.cur.selectionStart(), self.cur.selectionEnd(), True)
        start = self.cur.position()
        self._paste(mode)
        for s, en, f in rv._frags(self.doc, start, self.cur.position()):
            f2 = QTextCharFormat(f)
            if f2.hasProperty(eb.REV):
                eb.unmark_revision(f2)
            eb.mark_revision(f2, rv.new_rev("ins", self.track))
            rv._set(self.doc, s, en, f2)

    def _paste(self, mode):
        md = QGuiApplication.clipboard().mimeData()
        if md is None:
            return
        mine = _shared.get("frag")
        if mode in ("keep", "source") and mine and md.hasText() and md.text() == mine[1]:
            self.cur.insertFragment(mine[0])
        elif mode in ("keep", "source") and md.hasHtml():
            self.cur.insertFragment(QTextDocumentFragment.fromHtml(md.html()))
        elif mode in ("keep", "source") and md.hasImage():
            self._paste_image(md.imageData())
        elif md.hasText():
            text = md.text()
            if mode == "merge" and mine and md.text() == mine[1]:
                pass
            self.cur.insertText(text.replace("\r\n", "\n").replace("\n", "\u2029") if "\n" in text else text)

    def _paste_image(self, img):
        name = "pasted_%d" % self.doc.revision()
        self.doc.addResource(QTextDocument.ImageResource, QUrl(name), img)
        self.cur.insertImage(name)

    def cmd_select_all(self, _v=None):
        self.cur.select(QTextCursor.Document)

    def cmd_format_painter(self, on):
        if on:
            self.painter_fmt = (self.cur.charFormat(), self.cur.blockFormat())
            self.painter_on = True
        else:
            self.painter_fmt, self.painter_on = None, False

    def _after_select(self):
        """The format painter paints when the selection is finished."""
        if self.painter_on and self.cur.hasSelection() and self.painter_fmt:
            cf, bf = self.painter_fmt
            self.cur.beginEditBlock()
            self.cur.setCharFormat(cf)
            self.cur.mergeBlockFormat(bf)
            self.cur.endEditBlock()
            self.painter_on, self.painter_fmt = False, None
            self.format_painter_done.emit()

    # ---------------------------------------------------------------- font
    def cmd_font(self, name):
        if name:
            self._chars(lambda cf: cf.setFontFamilies([name]))

    def cmd_size(self, pt):
        if pt and pt > 0:
            self._chars(lambda cf: cf.setFontPointSize(float(pt)))

    def _step(self, up):
        cur = self.state()["size"]
        if up:
            nxt = next((s for s in SIZES if s > cur + 0.01), SIZES[-1] + 8 if cur >= SIZES[-1] else SIZES[-1])
        else:
            nxt = next((s for s in reversed(SIZES) if s < cur - 0.01), SIZES[0])
        self.cmd_size(nxt)

    def cmd_grow(self, _v=None):
        self._step(True)

    def cmd_shrink(self, _v=None):
        self._step(False)

    def cmd_bold(self, on):
        self._chars(lambda cf: cf.setFontWeight(QFont.Bold if on else QFont.Normal))

    def cmd_italic(self, on):
        self._chars(lambda cf: cf.setFontItalic(bool(on)))

    def cmd_underline(self, v):
        style = UNDERLINES.get(v) if isinstance(v, str) else (QTextCharFormat.SingleUnderline if v else QTextCharFormat.NoUnderline)
        self._chars(lambda cf: cf.setUnderlineStyle(style))

    def cmd_strike(self, on):
        self._chars(lambda cf: cf.setFontStrikeOut(bool(on)))

    def cmd_subscript(self, on):
        self._chars(lambda cf: cf.setVerticalAlignment(QTextCharFormat.AlignSubScript if on else QTextCharFormat.AlignNormal))

    def cmd_superscript(self, on):
        self._chars(lambda cf: cf.setVerticalAlignment(QTextCharFormat.AlignSuperScript if on else QTextCharFormat.AlignNormal))

    def cmd_fontcolor(self, col):
        def f(cf):
            cf.setForeground(QColor(col)) if col else cf.clearForeground()
        self._chars(f)

    def cmd_highlight(self, col):
        def f(cf):
            cf.setBackground(QColor(col)) if col else cf.clearBackground()
        self._chars(f)

    def cmd_effect(self, kind):
        caps = {"smallcaps": QFont.SmallCaps, "allcaps": QFont.AllUppercase}.get(kind)
        if caps is not None:
            on = self.state_caps() != caps
            self._chars(lambda cf: cf.setFontCapitalization(caps if on else QFont.MixedCase))
        elif kind in ("outline", "shadow"):
            have = (self.cur.charFormat().property(FX) or "") if self.cur.charFormat().hasProperty(FX) else ""
            on = kind not in have.split(",")

            def f(cf):
                cur = [k for k in ((cf.property(FX) or "").split(",") if cf.hasProperty(FX) else []) if k]
                col = cf.textOutline().color().name() if "outline" in cur else (
                    cf.foreground().color().name() if cf.foreground().style() != Qt.NoBrush else "")
                if on and kind not in cur:
                    cur.append(kind)
                if not on:
                    cur = [k for k in cur if k != kind]
                if kind == "outline" or "outline" in cur:
                    clear_fx(cf, "" if col.lower() == "#000000" else col)
                if cur:
                    apply_fx(cf, ",".join(cur), col)
                elif cf.hasProperty(FX):
                    cf.clearProperty(FX)
            self._chars(f)

    def state_caps(self):
        return self.cur.charFormat().fontCapitalization()

    def cmd_clear_char(self, _v=None):
        self._chars(lambda cf: QTextCharFormat())

    def cmd_clear_format(self, _v=None):
        span = self._span() or QTextCursor(self.cur)
        if span.hasSelection():
            span.setCharFormat(QTextCharFormat())
        else:
            self.cur.setCharFormat(QTextCharFormat())
        from .word_canvas import normal_block
        for blk in self._blocks():
            c = QTextCursor(blk)
            c.setBlockFormat(normal_block())

    def cmd_case(self, how):
        span = QTextCursor(self.cur)
        if not span.hasSelection():
            span.select(QTextCursor.WordUnderCursor)
        t = span.selectedText()
        if not t:
            return
        if how == "upper":
            n = t.upper()
        elif how == "lower":
            n = t.lower()
        elif how == "title":
            n = t.title()
        elif how == "toggle":
            n = t.swapcase()
        else:                                                    # sentence case
            n = t.lower()
            out, up = [], True
            for ch in n:
                out.append(ch.upper() if up and ch.isalpha() else ch)
                if ch.isalpha():
                    up = False
                elif ch in ".!?\u2029":
                    up = True
            n = "".join(out)
        if n != t:
            keep = QTextCursor(span)
            span.insertText(n, span.charFormat())
            if self.cur.hasSelection():
                self.cur.setPosition(keep.selectionStart())
                self.cur.setPosition(keep.selectionStart() + len(n), QTextCursor.KeepAnchor)

    # ---------------------------------------------------------------- paragraph
    def cmd_align(self, key):
        flag = {"left": Qt.AlignLeft, "center": Qt.AlignHCenter, "right": Qt.AlignRight, "justify": Qt.AlignJustify}.get(key, Qt.AlignLeft)
        self._paras(lambda bf: bf.setAlignment(flag))

    def _list(self, style):
        c = self.cur
        lst = c.currentList()
        if style is None or (lst is not None and lst.format().style() == LISTS[style]):
            for blk in self._blocks():
                if blk.textList():
                    blk.textList().remove(blk)
                    cc = QTextCursor(blk)
                    bf = cc.blockFormat()
                    bf.setIndent(0)
                    cc.setBlockFormat(bf)
            return
        fmt = QTextListFormat()
        fmt.setStyle(LISTS[style])
        fmt.setIndent(lst.format().indent() if lst is not None else 1)
        if style == "decimal_paren" or style == "alpha_lower":
            fmt.setNumberSuffix(")")
        c.createList(fmt)

    def cmd_bullets(self, style):
        self._list(style)

    def cmd_numbering(self, style):
        self._list(style)

    def cmd_multilevel(self, style):
        self._list(style or "decimal")

    def cmd_indent(self, step):
        c = self.cur
        lst = c.currentList()
        if lst is not None:
            f = lst.format()
            level = max(1, min(6, f.indent() + step))
            if level == f.indent():
                return
            nf = QTextListFormat()
            ordered = f.style() in (QTextListFormat.ListDecimal, QTextListFormat.ListLowerAlpha, QTextListFormat.ListUpperAlpha,
                                    QTextListFormat.ListUpperRoman, QTextListFormat.ListLowerRoman)
            nf.setStyle(f.style() if ordered else (QTextListFormat.ListDisc, QTextListFormat.ListCircle, QTextListFormat.ListSquare)[(level - 1) % 3])
            nf.setIndent(level)
            c.createList(nf)
        else:
            self._paras(lambda bf: (bf.setIndent(max(0, bf.indent() + int(step))), bf.setProperty(SPACED, True)))

    def cmd_line_spacing(self, v):
        self._paras(lambda bf: (bf.setLineHeight(float(v) * 100, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value), bf.setProperty(SPACED, True)))

    def cmd_space_before(self, pt):
        self._paras(lambda bf: (bf.setTopMargin(float(pt) * 96 / 72), bf.setProperty(SPACED, True)))

    def cmd_space_after(self, pt):
        self._paras(lambda bf: (bf.setBottomMargin(float(pt) * 96 / 72), bf.setProperty(SPACED, True)))

    def _refs(self, fn):
        """Changes what is kept in the paragraph's reference keys (borders, shading) so it is saved with the file."""
        def f(bf):
            d = ref_fmt_of(bf)
            fn(d)
            if d:
                bf.setProperty(REFFMT, json.dumps(d))
            elif bf.hasProperty(REFFMT):
                bf.clearProperty(REFFMT)
        self._paras(f)

    def cmd_shading(self, col):
        def f(d):
            if col:
                d["shade"] = QColor(col).name()
            else:
                d.pop("shade", None)
        self._refs(f)

    def cmd_border(self, kind, spec=None):
        """Paragraph borders: bottom/top/left/right toggle that side, all/outside box the paragraph, none removes them."""
        line = tuple(spec) if spec else (0.5, "#000000", 1.0)

        def f(d):
            bd = dict(d.get("bdr") or {})
            sides = {"bottom": "b", "top": "t", "left": "l", "right": "r"}
            if kind in sides:
                k = sides[kind]
                if k in bd:
                    del bd[k]
                else:
                    bd[k] = line
            elif kind in ("all", "outside"):
                bd = {k: line for k in "tblr"}
            elif kind == "none":
                bd = {}
            if bd:
                d["bdr"] = bd
            else:
                d.pop("bdr", None)
        self._refs(f)

    def font_now(self):
        s = self.state()
        cf = QTextCursor(self.cur)
        if cf.hasSelection():
            cf.setPosition(cf.selectionStart() + 1)
        f = cf.charFormat()
        fx = (f.property(FX) or "") if f.hasProperty(FX) else ""
        s["color"] = f.foreground().color().name() if f.foreground().style() != Qt.NoBrush else ""
        s["smallcaps"] = f.fontCapitalization() == QFont.SmallCaps
        s["allcaps"] = f.fontCapitalization() == QFont.AllUppercase
        s["outline"], s["shadow"] = "outline" in fx.split(","), "shadow" in fx.split(",")
        return s

    def para_now(self):
        first, left, right = self.indent_state()
        _l, _r, before, after = self.para_spacing_state()
        bf = self.cur.blockFormat()
        t = bf.lineHeightType()
        line = bf.lineHeight() / 100 if t == QTextBlockFormat.LineHeightTypes.ProportionalHeight.value and bf.lineHeight() else 1.0
        kind = {QTextBlockFormat.LineHeightTypes.MinimumHeight.value: "atleast", QTextBlockFormat.LineHeightTypes.FixedHeight.value: "exact"}.get(t, "multiple")
        pt = round(bf.lineHeight() * 72 / 96, 1) if kind != "multiple" else 12.0
        return {"align": self.state()["align"], "first": first, "left": left, "right": right, "before": before, "after": after, "line": line,
                "line_kind": kind, "line_pt": pt, "tabs": [tuple(t) for t in ref_fmt_of(bf).get("tabs", [])]}

    def _font_dialog(self):
        from .word_dialogs import FontDialog
        d = FontDialog(self.window(), self.font_now())
        if not d.exec():
            return
        v, now = d.values(), self.font_now()
        self.cmd_font(v["font"])
        self.cmd_size(v["size"])
        self.cmd_bold(v["bold"])
        self.cmd_italic(v["italic"])
        self.cmd_underline(v["underline"])
        self.cmd_strike(v["strike"])
        self.cmd_superscript(v["superscript"])
        self.cmd_subscript(v["subscript"] and not v["superscript"])
        self.cmd_fontcolor(v["color"])
        for k in ("smallcaps", "allcaps", "outline", "shadow"):
            have = self.font_now()[k]
            if v[k] != have:
                if k in ("smallcaps", "allcaps") and v[k] and self.font_now()["smallcaps" if k == "allcaps" else "allcaps"]:
                    self.cmd_effect("smallcaps" if k == "allcaps" else "allcaps")      # only one capitals style at a time
                self.cmd_effect(k)

    def _paragraph_dialog(self):
        from .word_dialogs import ParagraphDialog
        d = ParagraphDialog(self.window(), self.para_now())
        if not d.exec():
            return
        v = d.values()
        from .word_frame import CM_PX

        def f(bf):
            bf.setAlignment({"left": Qt.AlignLeft, "center": Qt.AlignHCenter, "right": Qt.AlignRight, "justify": Qt.AlignJustify}[v["align"]])
            bf.setLeftMargin(max(v["left"], -v["first"]) * CM_PX)
            bf.setRightMargin(v["right"] * CM_PX)
            bf.setTextIndent(v["first"] * CM_PX)
            bf.setTopMargin(v["before"] * 96 / 72)
            bf.setBottomMargin(v["after"] * 96 / 72)
            if v["line_kind"] == "multiple":
                bf.setLineHeight(v["line"] * 100, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            else:
                kind = QTextBlockFormat.LineHeightTypes.MinimumHeight if v["line_kind"] == "atleast" else QTextBlockFormat.LineHeightTypes.FixedHeight
                bf.setLineHeight(v["line_pt"] * 96 / 72, kind.value)
            bf.setProperty(SPACED, True)
            d = ref_fmt_of(bf)
            if v["tabs"]:
                d["tabs"] = [list(t) for t in v["tabs"]]
                bf.setTabPositions([tab_stop(t) for t in v["tabs"]])
            else:
                d.pop("tabs", None)
                bf.setTabPositions([])
            if d:
                bf.setProperty(REFFMT, json.dumps(d))
            elif bf.hasProperty(REFFMT):
                bf.clearProperty(REFFMT)
        self._paras(f)

    def cmd_dialog(self, name):
        if name == "Font":
            self._font_dialog()
        elif name == "Paragraph":
            self._paragraph_dialog()
        elif name == "Borders and Shading":
            from .word_borders import BordersDialog
            d = BordersDialog(self.window(), ref_fmt_of(self.cur.blockFormat()))
            if d.exec():
                bd, shade = d.result_values()
                def f(refs):
                    refs.pop("bdr", None)
                    refs.pop("shade", None)
                    if bd:
                        refs["bdr"] = bd
                    if shade:
                        refs["shade"] = shade
                self._refs(f)
        elif name == "Page Setup":
            self._page_setup_dialog(0)
        else:
            self.unhandled.emit("dialog", name)

    def cmd_show_marks(self, on):
        from PySide6.QtGui import QTextOption
        self.show_marks = bool(on)
        opt = self.doc.defaultTextOption()
        opt.setFlags(QTextOption.ShowTabsAndSpaces | QTextOption.ShowLineAndParagraphSeparators if on else QTextOption.Flags())
        self.doc.setDefaultTextOption(opt)
        self.update()

    def cmd_sort(self, _v=None):
        blocks = self._blocks()
        if len(blocks) < 2:
            return
        a, b = blocks[0].position(), blocks[-1].position() + blocks[-1].length() - 1
        texts = [x.text() for x in blocks]
        asc = sorted(texts, key=lambda s: s.lower())
        new = asc if asc != texts else sorted(texts, key=lambda s: s.lower(), reverse=True)
        c = QTextCursor(self.doc)
        c.setPosition(a)
        c.setPosition(b, QTextCursor.KeepAnchor)
        c.insertText("\u2029".join(new))

    def _leave_table(self):
        t = self.cur.currentTable()
        if t is not None:                                   # a page break can't sit inside a table cell
            self.cur.setPosition(t.lastPosition() + 1) if t.lastPosition() + 1 < self.doc.characterCount() else self.cur.movePosition(QTextCursor.End)

    def cmd_page_break(self, _v=None):
        self._leave_table()
        insert_page_break(self.doc, self.cur)

    # ---------------------------------------------------------------- styles
    def cmd_style(self, sid):
        from .word_canvas import normal_block
        for blk in self._blocks():
            c = QTextCursor(blk)
            was = self.style_of(blk)
            if sid in ("emphasis", "strong"):
                self._chars((lambda cf: cf.setFontItalic(True)) if sid == "emphasis" else (lambda cf: cf.setFontWeight(QFont.Bold)))
                return
            bf = normal_block()
            keep_align = c.blockFormat().alignment()
            bf.setAlignment(keep_align)
            cf_fn = None
            if sid in ("h1", "h2", "h3"):
                lv = int(sid[1])
                bf.setHeadingLevel(lv)
                bf.setTopMargin(12)
                bf.setProperty(KIND, "")
                cf_fn = lambda cf, lv=lv: (cf.setFontWeight(QFont.Bold), cf.setFontPointSize(HEADING_PT[lv]))
            elif sid == "title":
                bf.setBottomMargin(10)
                cf_fn = lambda cf: (cf.setFontPointSize(28), cf.setFontWeight(QFont.Normal))
            elif sid == "subtitle":
                cf_fn = lambda cf: (cf.setFontPointSize(14), cf.setFontItalic(True), cf.setForeground(QColor("#5a6b62")))
            elif sid in ("quote", "intense"):
                bf.setLeftMargin(32)
                bf.setRightMargin(32)
                bf.setAlignment(Qt.AlignHCenter)
                bf.setProperty(KIND, "quote")
                cf_fn = (lambda cf: cf.setFontItalic(True)) if sid == "quote" else (lambda cf: (cf.setFontItalic(True), cf.setFontWeight(QFont.Bold)))
            elif sid == "nospace":
                bf.setBottomMargin(0)
                bf.setLineHeight(100, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            elif sid == "list":
                bf.setLeftMargin(48)
            bf.setProperty(STYLE, sid if sid != "normal" else "")
            c.setBlockFormat(bf)
            body = QTextCursor(blk)
            body.movePosition(QTextCursor.StartOfBlock)
            body.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
            if was != "normal" and was != sid:                       # leaving a heading/title/quote look
                body.setCharFormat(QTextCharFormat())
            if cf_fn and body.hasSelection():
                for i in range(1):
                    pos = body.selectionStart()
                    while pos < body.selectionEnd():
                        c3 = QTextCursor(self.doc)
                        c3.setPosition(pos)
                        c3.setPosition(pos + 1, QTextCursor.KeepAnchor)
                        cf = c3.charFormat()
                        cf_fn(cf)
                        c3.setCharFormat(cf)
                        pos += 1
            elif cf_fn:
                cf = c.charFormat()
                cf_fn(cf)
                c.setBlockCharFormat(cf)

    # ---------------------------------------------------------------- find and replace
    def find_next(self, text, case=False, whole=False, backward=False):
        flags = QTextDocument.FindFlags()
        if case:
            flags |= QTextDocument.FindCaseSensitively
        if whole:
            flags |= QTextDocument.FindWholeWords
        if backward:
            flags |= QTextDocument.FindBackward
        start = QTextCursor(self.cur)
        found = self.doc.find(text, start, flags)
        if found.isNull():
            wrap = QTextCursor(self.doc)
            wrap.movePosition(QTextCursor.End if backward else QTextCursor.Start)
            found = self.doc.find(text, wrap, flags)
        if found.isNull():
            return False
        self.cur.setPosition(found.selectionStart())
        self.cur.setPosition(found.selectionEnd(), QTextCursor.KeepAnchor)
        self._moved()
        return True

    def replace_current(self, text, repl, case=False, whole=False):
        sel = self.cur.selectedText()
        if sel and (sel == text if case else sel.lower() == text.lower()):
            self.cur.insertText(repl)
            self._moved()
        return self.find_next(text, case, whole)

    def replace_all(self, text, repl, case=False, whole=False):
        flags = QTextDocument.FindFlags()
        if case:
            flags |= QTextDocument.FindCaseSensitively
        if whole:
            flags |= QTextDocument.FindWholeWords
        n = 0
        edit = QTextCursor(self.doc)
        edit.beginEditBlock()
        c = QTextCursor(self.doc)
        while True:
            c = self.doc.find(text, c, flags)
            if c.isNull():
                break
            c.insertText(repl)
            n += 1
        edit.endEditBlock()
        self._moved()
        return n

    def cmd_replace_word(self, word):
        c = QTextCursor(self.cur)
        if not c.hasSelection():
            c.select(QTextCursor.WordUnderCursor)
        c.insertText(word)

    # ---- the Find / Replace window
    def _find_dialog(self, replace):
        from .word_find import FindDialog
        d = getattr(self, "_fd", None)
        if d is None:
            d = self._fd = FindDialog(self, replace)
        else:
            d.set_replace(replace)
            sel = self.cur.selectedText()
            if sel and "\u2029" not in sel:
                d.find.setText(sel)
        d.show()
        d.raise_()
        d.find.setFocus()
        d.find.selectAll()

    def cmd_find(self, _v=None):
        self._find_dialog(False)

    def cmd_find_advanced(self, _v=None):
        self._find_dialog(True)

    def cmd_replace(self, _v=None):
        self._find_dialog(True)

    # ---------------------------------------------------------------- ruler: indents and tab stops
    def indent_state(self):
        """(first line, left, right) of the paragraph at the caret, in cm from the text edges."""
        from .word_frame import CM_PX
        bf = self.cur.blockFormat()
        left = bf.leftMargin() / CM_PX
        return (left + bf.textIndent() / CM_PX, left, bf.rightMargin() / CM_PX)

    def set_indent(self, which, cm):
        from .word_frame import CM_PX
        px = cm * CM_PX
        join = getattr(self, "_indent_join", False)
        (self.cur.joinPreviousEditBlock if join else self.cur.beginEditBlock)()
        self._indent_join = True

        def f(bf):
            first_abs = bf.leftMargin() + bf.textIndent()
            if which == "first":
                bf.setTextIndent(px - bf.leftMargin())
            elif which == "hanging":
                bf.setLeftMargin(px)
                bf.setTextIndent(first_abs - px)
            elif which == "left":
                bf.setLeftMargin(px)
            elif which == "right":
                bf.setRightMargin(px)
            bf.setProperty(SPACED, True)
        self._paras(f)
        self.cur.endEditBlock()
        self.format_changed.emit()
        self.update()

    def indent_done(self):
        self._indent_join = False
        self.setFocus()

    def tab_state(self):
        from .word_frame import CM_PX
        return [t.position / CM_PX for t in self.cur.blockFormat().tabPositions()]

    def set_tabs(self, cms):
        from .word_frame import CM_PX
        stops = [(round(c / 2.54 * 72, 1), "left", "") for c in cms]

        def f(d):
            if stops:
                d["tabs"] = stops
            else:
                d.pop("tabs", None)
        self.cur.beginEditBlock()
        self._refs(f)
        self._paras(lambda bf: bf.setTabPositions([tab_stop(s) for s in stops]))
        self.cur.endEditBlock()
        self.setFocus()
        self.update()
