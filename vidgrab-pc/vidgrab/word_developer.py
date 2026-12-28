"""The Developer tab of the new Editor: Code, Add-ins, Controls, Mapping, Protect, Templates.

Commands: content_control kind (rich|plain|picture|blocks|check|combo|dropdown|date|repeat), legacy_field kind, design_mode (bool),
control_properties, control_group (group|ungroup), restrict_editing, document_template.
Greyed out because this app has no such engine: Visual Basic and macros (VBA), the Office add-in store, COM add-ins, XML mapping,
Block Authors (cloud co-authoring) and the ActiveX controls. Properties and Group wait for a selected control (`set_control_selected`).
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QGridLayout, QMenu

from .word_home import Builder

CONTROLS = [("rich", "Rich Text Content Control", "ctl_rich"), ("plain", "Plain Text Content Control", "ctl_plain"),
            ("picture", "Picture Content Control", "ctl_picture"), ("blocks", "Building Block Gallery Content Control", "ctl_blocks"),
            ("check", "Check Box Content Control", "ctl_check"), ("combo", "Combo Box Content Control", "ctl_combo"),
            ("dropdown", "Drop-Down List Content Control", "ctl_dropdown"), ("date", "Date Picker Content Control", "ctl_date"),
            ("repeat", "Repeating Section Content Control", "ctl_repeat")]
LEGACY_FORMS = [("Text Form Field", "text"), ("Check Box Form Field", "check"), ("Drop-Down Form Field", "dropdown"),
                ("Insert Frame", "frame"), ("Form Field Shading", "shading"), ("Reset Form Fields", "reset")]
ACTIVEX = ["Check Box", "Text Box", "Command Button", "Option Button", "List Box", "Combo Box", "Toggle Button", "Spin Button",
           "Scroll Bar", "Label", "Image", "More Controls"]
NO_VBA = "this app does not run macros (VBA)"


class Developer(Builder):
    def __init__(self, page):
        super().__init__(page)
        r = page.ribbon
        self._code(r.group("Developer", "Code"))
        self._addins(r.group("Developer", "Add-ins"))
        self._controls(r.group("Developer", "Controls"))
        self._mapping(r.group("Developer", "Mapping"))
        self._protect(r.group("Developer", "Protect"))
        self._templates(r.group("Developer", "Templates"))
        self.set_control_selected(False)

    # ---- makers
    def tall(self, key, tip, icon_name, text, width, menu=None, enabled=True):
        label = text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label.split("\n")[0]) + 24)
        b = self.btn(key, tip, icon_name, big=True, label=label, size=(width, 66), menu=menu)
        b.setEnabled(enabled)
        if menu is None:
            b.clicked.connect(lambda: self.cmd(key))
        return b

    def small(self, key, tip, icon_name, text, width, menu=None, enabled=True, checkable=False):
        label = " " + text + (" \u25be" if menu is not None else "")
        width = max(width, QFontMetrics(self.page.font()).horizontalAdvance(label) + 44)
        b = self.btn(key, tip, icon_name, text=label, size=(width, 22), menu=menu, checkable=checkable)
        b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b.setEnabled(enabled)
        if menu is None and not checkable:
            b.clicked.connect(lambda: self.cmd(key))
        return b

    # ---- Code
    def _code(self, g):
        g.body.addWidget(self.tall("visual_basic", f"Visual Basic (Alt+F11) — {NO_VBA}", "visualbasic", "Visual\nBasic", 62, enabled=False))
        g.body.addWidget(self.tall("macros", f"Macros (Alt+F8) — {NO_VBA}", "macros", "Macros", 56, enabled=False))
        self.stack(g, [self.small("record_macro", f"Record Macro — {NO_VBA}", "recordmacro", "Record Macro", 140, enabled=False)],
                   [self.small("pause_recording", "Pause Recording — nothing is being recorded", "pausemacro", "Pause Recording", 140,
                               enabled=False)],
                   [self.small("macro_security", f"Macro Security — {NO_VBA}", "macrosecurity", "Macro Security", 140, enabled=False)])

    # ---- Add-ins
    def _addins(self, g):
        for key, ic, text, tip in (("add_ins", "addins", "Add-ins", "Add-ins — the Office add-in store is not part of this app"),
                                   ("word_addins", "wordaddins", "Word\nAdd-ins", "Word Add-ins — this app has no add-in system"),
                                   ("com_addins", "comaddins", "COM\nAdd-ins", "COM Add-ins — Windows COM plug-ins are not supported")):
            g.body.addWidget(self.tall(key, tip, ic, text, 60, enabled=False))

    # ---- Controls
    def _controls(self, g):
        grid = QGridLayout()
        grid.setSpacing(2)
        grid.setContentsMargins(0, 4, 0, 0)
        self.control_btns = {}
        for i, (kind, tip, ic) in enumerate(CONTROLS):
            b = self.btn("ctl_" + kind, tip, ic, size=(26, 24))
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(lambda _=False, k=kind: self.cmd("content_control", k))
            self.control_btns[kind] = b
            grid.addWidget(b, i // 5, i % 5)
        lm = QMenu(self.page)
        lm.addSection("Legacy Forms")
        for label, v in LEGACY_FORMS:
            lm.addAction(label, lambda v=v: self.cmd("legacy_field", v))
        lm.addSection("ActiveX Controls")
        for label in ACTIVEX:
            a = lm.addAction(label)
            a.setEnabled(False)                         # ActiveX controls are Windows COM components
        legacy = self.btn("legacy_tools", "Legacy Tools — older form fields and ActiveX controls", "legacy", size=(40, 24), menu=lm,
                          split=True)
        grid.addWidget(legacy, 1, 4)
        g.body.addLayout(grid)
        gm = self.menu([("Group", "control_group", "group"), ("Ungroup", "control_group", "ungroup")])
        design = self.small("design_mode", "Design Mode — edit the layout and placeholder text of controls", "designmode", "Design Mode", 120,
                            checkable=True)
        design.clicked.connect(lambda on: self.cmd("design_mode", on))
        self.stack(g, [design],
                   [self.small("control_properties", "Properties — title, behaviour and choices of the selected control", "properties",
                               "Properties", 120)],
                   [self.small("control_group", "Group — lock the selected text and controls together", "group", "Group", 120, gm)])

    def set_control_selected(self, on):
        """Properties and Group need a selected content control."""
        for k in ("control_properties", "control_group"):
            self.w[k].setEnabled(bool(on))

    # ---- Mapping / Protect / Templates
    def _mapping(self, g):
        g.body.addWidget(self.tall("xml_mapping", "XML Mapping Pane — XML data binding is not supported in this app", "xmlmap",
                                   "XML Mapping\nPane", 84, enabled=False))

    def _protect(self, g):
        g.body.addWidget(self.tall("block_authors", "Block Authors — needs cloud co-authoring, which this app does not use", "blockauthors",
                                   "Block\nAuthors", 62, enabled=False))
        g.body.addWidget(self.tall("restrict_editing", "Restrict Editing — limit formatting and editing, with a password", "restrict",
                                   "Restrict\nEditing", 62))

    def _templates(self, g):
        g.body.addWidget(self.tall("document_template", "Document Template — attach a template and copy styles between files", "template",
                                   "Document\nTemplate", 78))
