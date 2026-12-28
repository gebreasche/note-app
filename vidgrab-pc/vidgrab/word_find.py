"""Find and Replace for the new Editor (Ctrl+F / Ctrl+H)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QLabel, QLineEdit, QPushButton


class FindDialog(QDialog):
    def __init__(self, canvas, replace=False):
        super().__init__(canvas.window())
        self.canvas = canvas
        self.setWindowTitle("Find and Replace")
        self.setWindowFlag(Qt.Tool, True)
        g = QGridLayout(self)
        self.find = QLineEdit()
        self.repl = QLineEdit()
        self.case = QCheckBox("Match case")
        self.whole = QCheckBox("Find whole words only")
        self.info = QLabel("")
        g.addWidget(QLabel("Find what:"), 0, 0)
        g.addWidget(self.find, 0, 1, 1, 3)
        self.repl_label = QLabel("Replace with:")
        g.addWidget(self.repl_label, 1, 0)
        g.addWidget(self.repl, 1, 1, 1, 3)
        g.addWidget(self.case, 2, 0, 1, 2)
        g.addWidget(self.whole, 2, 2, 1, 2)
        self.b_next = QPushButton("Find Next")
        self.b_prev = QPushButton("Find Previous")
        self.b_rep = QPushButton("Replace")
        self.b_all = QPushButton("Replace All")
        for i, b in enumerate((self.b_next, self.b_prev, self.b_rep, self.b_all)):
            g.addWidget(b, 3, i)
        g.addWidget(self.info, 4, 0, 1, 4)
        self.b_next.clicked.connect(lambda: self.go(False))
        self.b_prev.clicked.connect(lambda: self.go(True))
        self.b_rep.clicked.connect(self.replace_one)
        self.b_all.clicked.connect(self.replace_all)
        self.find.returnPressed.connect(lambda: self.go(False))
        self.set_replace(replace)
        sel = canvas.cur.selectedText()
        if sel and "\u2029" not in sel:
            self.find.setText(sel)

    def set_replace(self, on):
        for w in (self.repl_label, self.repl, self.b_rep, self.b_all):
            w.setVisible(on)

    def go(self, back):
        ok = self.canvas.find_next(self.find.text(), self.case.isChecked(), self.whole.isChecked(), back) if self.find.text() else False
        self.info.setText("" if ok else "The search text was not found.")
        return ok

    def replace_one(self):
        if self.find.text():
            ok = self.canvas.replace_current(self.find.text(), self.repl.text(), self.case.isChecked(), self.whole.isChecked())
            self.info.setText("" if ok else "No more matches.")

    def replace_all(self):
        if self.find.text():
            n = self.canvas.replace_all(self.find.text(), self.repl.text(), self.case.isChecked(), self.whole.isChecked())
            self.info.setText("%d replacement%s made." % (n, "" if n == 1 else "s"))
