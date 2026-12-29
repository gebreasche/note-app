"""The Review tab of the new Editor: Proofing, Speech, Accessibility, Language, Comments, Tracking, Changes, Compare, Protect, Ink.

Commands: spelling, thesaurus, word_count, read_aloud, accessibility {check|alt_text|navigation|focus|options}, translate {...},
language {proofing|preferences}, comment_new, comment_delete {one|shown|all}, comment_go {prev|next}, show_comments {contextual|list|bool},
track_changes (bool), track_for {everyone|mine}, track_lock, display_review {simple|all|none|original}, show_markup {name: bool},
review_pane {vertical|horizontal}, change {accept|reject: next|this|shown|all|stop}, change_go {prev|next}, compare {compare|combine},
source_documents, block_authors, restrict_editing, hide_ink (bool).
Translate is greyed out (it needs an online service); the Thesaurus is offline (WordNet) and opens its pane; Block Authors needs cloud co-authoring.
The comment and change buttons stay grey until the document has some (`set_comments_present`, `set_changes_present`).
"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup, QFontMetrics
from PySide6.QtWidgets import QComboBox, QMenu

from .word_home import Builder

DISPLAY = [("Simple Markup", "simple"), ("All Markup", "all"), ("No Markup", "none"), ("Original", "original")]
MARKUP = [("Comments", "comments"), ("Ink", "ink"), ("Insertions and Deletions", "insdel"), ("Formatting", "formatting")]


class Review(Builder):
    def __init__(self, page):
        super().__init__(page)
        self.reviewers = []
        r = page.ribbon
        self._proofing(r.group("Review", "Proofing"))
        self._speech(r.group("Review", "Speech"))
        self._access(r.group("Review", "Accessibility"))
        self._language(r.group("Review", "Language"))
        self._comments(r.group("Review", "Comments"))
        self._tracking(r.group("Review", "Tracking"))
        self._changes(r.group("Review", "Changes"))
        self._compare(r.group("Review", "Compare"))
        self._protect(r.group("Review", "Protect"))
        self._ink(r.group("Review", "Ink"))
        g = r.group("Review", "Tracking")
        g.enable_launcher(True)
        g.launched.connect(lambda n: self.cmd("dialog", "Track Changes Options"))
        self.set_comments_present(False)
        self.set_changes_present(False)

    # ---- makers
    def tall(self, key, tip, icon_name, text, width, menu=None, checkable=False, enabled=True, split=False, command=None):
        label = text + (" \u25be" if menu is not None and not split else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label.split("\n")[0]) + 24)
        b = self.btn(key, tip, icon_name, big=True, checkable=checkable, label=label, size=(width, 66), menu=menu, split=split)
        b.setEnabled(enabled)
        if menu is None or split:
            name = command or key
            b.clicked.connect((lambda on: self.cmd(name, on)) if checkable else (lambda: self.cmd(name)))
        return b

    def small(self, key, tip, icon_name, text, width, menu=None, enabled=True, command=None):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label, size=(width, 22), menu=menu)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setEnabled(enabled)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(command or key))
        return b

    def check_menu(self, items):
        """Checkable actions announcing (name, bool): items = (label, name, checked)."""
        m = QMenu(self.page)
        for label, name, on in items:
            a = m.addAction(label)
            a.setCheckable(True)
            a.setChecked(on)
            a.toggled.connect(lambda v, n=name: self.cmd(n[0], (n[1], v)))
        return m

    # ---- Proofing / Speech / Accessibility / Language
    def _proofing(self, g):
        g.body.addWidget(self.tall("spelling", "Editor (F7) — check spelling and grammar", "editor", "Spelling &&\nGrammar", 70))
        self.stack(g, [self.small("thesaurus", "Thesaurus (Shift+F7) — find words that mean the same", "thesaurus", "Thesaurus", 110)],
                   [self.small("word_count", "Word Count — pages, words, characters, paragraphs and lines", "wordcount", "Word Count", 110)])

    def _speech(self, g):
        g.body.addWidget(self.tall("read_aloud", "Read Aloud (Alt+Ctrl+Space) — read the text out loud and highlight each word", "readaloud",
                                   "Read\nAloud", 56))

    def _access(self, g):
        m = self.menu([("Check Accessibility", "accessibility", "check"), ("Alt Text", "accessibility", "alt_text"),
                       ("Navigation Pane", "accessibility", "navigation"), ("Focus", "accessibility", "focus"), None,
                       ("Accessibility Options…", "accessibility", "options")])
        g.body.addWidget(self.tall("accessibility", "Check Accessibility — find things that are hard for some readers", "accessibility",
                                   "Check\nAccessibility", 84, m, split=True, command="accessibility_check"))

    def _language(self, g):
        tr = self.menu([("Translate Selected Text", "translate", "selection", False), ("Translate Document", "translate", "document", False),
                        ("Mini Translator", "translate", "mini", False), None, ("Choose Translation Language…", "translate", "choose", False)])
        g.body.addWidget(self.tall("translate", "Translate — needs an online service, which this app does not use", "translate", "Translate", 62, tr,
                                   enabled=False))
        from . import legacy_geez as lg
        kb = [("Normal keyboard", "geez_layout", "")] + [(n, "geez_layout", n) for n in lg.SYSTEMS]
        lm = self.menu([("Set Proofing Language…", "language", "proofing"), ("Typing layout (Power Geez and other old keyboards)", kb), None,
                        ("Language Preferences…", "language", "preferences")])
        g.body.addWidget(self.tall("language", "Language — the proofing language of the selected text", "language", "Language", 62, lm))

    # ---- Comments
    def _comments(self, g):
        g.body.addWidget(self.tall("comment_new", "New Comment — comment on the selected text", "comment", "New\nComment", 62))
        dm = self.menu([("Delete", "comment_delete", "one"), ("Delete All Comments Shown", "comment_delete", "shown"),
                        ("Delete All Comments in Document", "comment_delete", "all")])
        d = self.small("comment_delete", "Delete — remove the active comment", "delcomment", "Delete", 112, dm)
        pv = self.small("comment_prev", "Previous — go to the previous comment", "prev_arrow", "Previous", 112)
        nx = self.small("comment_next", "Next — go to the next comment", "next_arrow", "Next", 112)
        for b, v in ((pv, "prev"), (nx, "next")):
            b.clicked.disconnect()                     # small() announced the plain key; announce comment_go instead
            b.clicked.connect(lambda _=False, v=v: self.cmd("comment_go", v))
        self.stack(g, [d], [pv], [nx])
        sm = QMenu(self.page)
        grp = QActionGroup(sm)
        for label, v in (("Contextual", "contextual"), ("List", "list")):
            a = sm.addAction(label, lambda v=v: self.cmd("show_comments", v))
            a.setCheckable(True)
            a.setChecked(v == "contextual")
            grp.addAction(a)
        g.body.addWidget(self.tall("show_comments", "Show Comments — in the margin or as a list", "showcomments", "Show\nComments", 92, sm,
                                   split=True, checkable=True))

    def set_comments_present(self, on):
        for k in ("comment_delete", "comment_prev", "comment_next"):
            self.w[k].setEnabled(bool(on))

    # ---- Tracking
    def _tracking(self, g):
        tm = QMenu(self.page)
        tm.addAction("Track Changes", lambda: self.w["track_changes"].click())
        tm.addSeparator()
        grp = QActionGroup(tm)
        for label, v in (("For Everyone", "everyone"), ("Just Mine", "mine")):
            a = tm.addAction(label, lambda v=v: self.cmd("track_for", v))
            a.setCheckable(True)
            a.setChecked(v == "everyone")
            grp.addAction(a)
        tm.addSeparator()
        tm.addAction("Lock Tracking…", lambda: self.cmd("track_lock"))
        g.body.addWidget(self.tall("track_changes", "Track Changes (Ctrl+Shift+E) — record every edit", "track", "Track\nChanges", 62, tm,
                                   split=True, checkable=True))
        disp = QComboBox()
        disp.setObjectName("wf_combo")
        disp.setFixedSize(130, 22)
        for label, v in DISPLAY:
            disp.addItem(label, v)
        disp.setToolTip("Display for Review — how the edits are shown")
        disp.activated.connect(lambda _i: self.cmd("display_review", disp.currentData()))
        self.w["display_review"] = disp
        mm = QMenu(self.page)
        self.markup_actions = {}
        for label, v in MARKUP:
            a = mm.addAction(label)
            a.setCheckable(True)
            a.setChecked(True)
            a.toggled.connect(lambda on, v=v: self.cmd("show_markup", {v: on}))
            self.markup_actions[v] = a
        bm = mm.addMenu("Balloons")
        bgrp = QActionGroup(bm)
        for label, v in (("Show Revisions in Balloons", "balloons"), ("Show All Revisions Inline", "inline"),
                         ("Show Only Comments and Formatting in Balloons", "comments_only")):
            a = bm.addAction(label, lambda v=v: self.cmd("show_markup", {"balloons": v}))
            a.setCheckable(True)
            a.setChecked(v == "comments_only")
            bgrp.addAction(a)
        self.people_menu = mm.addMenu("Specific People")
        self._fill_people()
        rp = self.menu([("Reviewing Pane Vertical", "review_pane", "vertical"), ("Reviewing Pane Horizontal", "review_pane", "horizontal")])
        self.stack(g, [disp], [self.small("show_markup", "Show Markup — choose which edits are visible", "markup", "Show Markup", 130, mm)],
                   [self.small("review_pane", "Reviewing Pane — a list of every tracked change", "reviewpane", "Reviewing Pane", 130, rp)])

    def _fill_people(self):
        self.people_menu.clear()
        all_ = self.people_menu.addAction("All Reviewers")
        all_.setCheckable(True)
        all_.setChecked(True)
        all_.toggled.connect(lambda on: self.cmd("show_markup", {"reviewer:*": on}))
        for name in self.reviewers:
            a = self.people_menu.addAction(name)
            a.setCheckable(True)
            a.setChecked(True)
            a.toggled.connect(lambda on, n=name: self.cmd("show_markup", {"reviewer:" + n: on}))

    def set_reviewers(self, names):
        self.reviewers = list(names)
        self._fill_people()

    def set_tracking(self, on):
        self.w["track_changes"].setChecked(bool(on))

    # ---- Changes
    def _changes(self, g):
        am = self.menu([("Accept and Move to Next", "change", "accept:next"), ("Accept This Change", "change", "accept:this"),
                        ("Accept All Changes Shown", "change", "accept:shown"), ("Accept All Changes", "change", "accept:all"),
                        ("Accept All Changes and Stop Tracking", "change", "accept:stop")])
        rm = self.menu([("Reject and Move to Next", "change", "reject:next"), ("Reject Change", "change", "reject:this"),
                        ("Reject All Changes Shown", "change", "reject:shown"), ("Reject All Changes", "change", "reject:all"),
                        ("Reject All Changes and Stop Tracking", "change", "reject:stop")])
        a = self.tall("accept", "Accept — keep this change and go to the next", "accept", "Accept", 54, am, split=True)
        r_ = self.tall("reject", "Reject — undo this change and go to the next", "reject", "Reject", 54, rm, split=True)
        a.clicked.disconnect()
        r_.clicked.disconnect()
        a.clicked.connect(lambda: self.cmd("change", "accept:next"))
        r_.clicked.connect(lambda: self.cmd("change", "reject:next"))
        g.body.addWidget(a)
        g.body.addWidget(r_)
        pv = self.small("change_prev", "Previous — go to the previous change", "prev_arrow", "Previous", 90)
        nx = self.small("change_next", "Next — go to the next change", "next_arrow", "Next", 90)
        for b, v in ((pv, "prev"), (nx, "next")):
            b.clicked.disconnect()
            b.clicked.connect(lambda _=False, v=v: self.cmd("change_go", v))
        self.stack(g, [pv], [nx])

    def set_changes_present(self, on):
        for k in ("accept", "reject", "change_prev", "change_next"):
            self.w[k].setEnabled(bool(on))

    # ---- Compare / Protect / Ink
    def _compare(self, g):
        sm = self.menu([("Hide Source Documents", "source_documents", "hide"), ("Show Original", "source_documents", "original"),
                        ("Show Revised", "source_documents", "revised"), ("Show Both", "source_documents", "both")])
        m = QMenu(self.page)
        m.addAction("Compare…", lambda: self.cmd("compare", "compare"))
        m.addAction("Combine…", lambda: self.cmd("compare", "combine"))
        m.addMenu(sm).setText("Show Source Documents")
        g.body.addWidget(self.tall("compare", "Compare — two versions, or combine the edits of several authors", "compare", "Compare", 62, m))

    def _protect(self, g):
        self.stack(g, [self.small("block_authors", "Block Authors — needs cloud co-authoring, which this app does not use", "blockauthors",
                                  "Block Authors", 130, enabled=False)],
                   [self.small("restrict_editing", "Restrict Editing — limit formatting and editing, with a password", "restrict",
                               "Restrict Editing", 130)])

    def _ink(self, g):
        g.body.addWidget(self.tall("hide_ink", "Hide Ink — hide the pen drawings and notes", "hideink", "Hide\nInk", 52, checkable=True))
