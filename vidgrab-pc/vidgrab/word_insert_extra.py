"""Insert → WordArt and Equation. Both are ordinary formatted text, so they are saved in every format."""
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QInputDialog

from .editor_bridge import apply_fx

SUP = dict(zip("0123456789+-=()niabcdefghjklmoprstuvwxyz", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵃᵇᶜᵈᵉᶠᵍʰʲᵏˡᵐᵒᵖʳˢᵗᵘᵛʷˣʸᶻ"))
SUB = dict(zip("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ"))
GREEK = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π",
         "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "omega": "ω", "Delta": "Δ", "Sigma": "Σ", "Omega": "Ω", "Pi": "Π",
         "infty": "∞", "sum": "∑", "int": "∫", "pm": "±", "times": "×", "div": "÷", "neq": "≠", "leq": "≤", "geq": "≥", "approx": "≈",
         "cdot": "·", "partial": "∂", "nabla": "∇", "degree": "°", "sqrt": "√", "in": "∈", "to": "→", "cdots": "⋯"}
WORDART = {
    "Fill: green": dict(color="#2e7d5b", bold=True),
    "Outline: white": dict(color="#2e7d5b", bold=True, fx="outline"),
    "Shadow: dark": dict(color="#1f3a2f", bold=True, fx="shadow"),
    "Gradient: mint": dict(color="#3fbf8a", bold=True, fx="shadow"),
    "Plain: bold": dict(color="#000000", bold=True),
    "Reflection": dict(color="#6a8f7e", bold=True, italic=True, fx="shadow"),
}
EQUATIONS = {
    "area_circle": "A = πr²",
    "binomial": "(x + a)ⁿ = ∑ₖ₌₀ⁿ C(n, k) xᵏ aⁿ⁻ᵏ",
    "sum": "(1 + x)ⁿ = 1 + nx/1! + n(n − 1)x²/2! + ⋯",
    "fourier": "f(x) = a₀/2 + ∑ₙ₌₁^∞ (aₙ cos(nπx/L) + bₙ sin(nπx/L))",
    "pythagoras": "a² + b² = c²",
    "quadratic": "x = (−b ± √(b² − 4ac)) / 2a",
}


def linear_to_unicode(s):
    """Types like  x^2 + y_1 = sqrt(a)/2, \\alpha  become  x² + y₁ = √(a)/2, α ."""
    s = re.sub(r"\\([A-Za-z]+)", lambda m: GREEK.get(m.group(1), m.group(0)), s)
    s = re.sub(r"\bsqrt\b", "√", s)
    s = s.replace("<=", "≤").replace(">=", "≥").replace("!=", "≠").replace("->", "→").replace("+-", "±")

    def script(table, m):
        body = m.group(1) or m.group(2)
        out = "".join(table.get(ch) or "" for ch in body)
        return out if len(out) == len(body) else m.group(0)
    s = re.sub(r"\^(?:\{([^}]*)\}|([0-9A-Za-z+\-]+))", lambda m: script(SUP, m), s)
    s = re.sub(r"_(?:\{([^}]*)\}|([0-9A-Za-z+\-]+))", lambda m: script(SUB, m), s)
    return s


class InsertExtras:
    def _own_paragraph(self, text, cf, center=True):
        self._leave_table()
        c = self.cur
        c.beginEditBlock()
        if c.block().text():
            c.insertBlock(QTextBlockFormat(), QTextCharFormat())
        bf = c.blockFormat()
        bf.setAlignment(Qt.AlignHCenter if center else Qt.AlignLeft)
        c.setBlockFormat(bf)
        c.insertText(text, cf)
        c.insertBlock(QTextBlockFormat(), QTextCharFormat())
        c.endEditBlock()

    def cmd_wordart(self, name):
        st = WORDART.get(name) or WORDART["Fill: green"]

        def fmt(cf):
            cf.setFontPointSize(32)
            cf.setFontWeight(QFont.Bold if st.get("bold") else QFont.Normal)
            cf.setFontItalic(bool(st.get("italic")))
            cf.setForeground(QColor(st["color"]))
            if st.get("fx"):
                apply_fx(cf, st["fx"], st["color"])
        if self.cur.hasSelection():
            self._chars(fmt)
        else:
            cf = QTextCharFormat()
            fmt(cf)
            self._own_paragraph("Your text here", cf)

    def cmd_equation(self, kind):
        if kind == "ink":
            self.notice.emit("Ink Equation is not available. Use Insert New Equation and type it, for example  x^2 + sqrt(a)/2  or  \\alpha_1.")
            return
        if kind == "new" or kind not in EQUATIONS:
            text, ok = QInputDialog.getText(self.window(), "Equation",
                                            "Type it in a line: x^2, y_1, sqrt(x), \\alpha, \\pi, \\sum, <=, >=, +- …")
            if not ok or not text.strip():
                return
            eq = linear_to_unicode(text.strip())
        else:
            eq = EQUATIONS[kind]
        cf = QTextCharFormat()
        cf.setFontFamilies(["Cambria Math", "STIX Two Math", "DejaVu Serif"])
        cf.setFontItalic(True)
        cf.setFontPointSize(14)
        self._own_paragraph(eq, cf)
