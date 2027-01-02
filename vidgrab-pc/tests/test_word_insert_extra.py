from PySide6.QtGui import QTextCursor
from test_editor import app  # noqa: F401
from vidgrab.editor_bridge import FX
from vidgrab.word_frame import WordEditorPage
from vidgrab.word_insert_extra import linear_to_unicode


def page(app):
    p = WordEditorPage()
    p.resize(1300, 800)
    p.show()
    p.canvas.clear()
    return p


def test_linear_equation_converter():
    assert linear_to_unicode("x^2 + y_1") == "x² + y₁"
    assert linear_to_unicode("\\alpha^{n+1} <= \\pi") == "αⁿ⁺¹ ≤ π"
    assert linear_to_unicode("sqrt(a)") == "√(a)"
    assert linear_to_unicode("a^q") == "a^q" or "ᑫ" not in linear_to_unicode("a^q")


def test_wordart_and_equation_insert(app):
    p = page(app)
    c = p.canvas
    c.do("wordart", "Shadow: dark")
    assert "Your text here" in c.doc.toPlainText()
    b = c.doc.begin()
    assert b.charFormat().fontPointSize() == 32 or b.begin().fragment().charFormat().fontPointSize() == 32
    assert b.begin().fragment().charFormat().hasProperty(FX)
    c.do("equation", "quadratic")
    assert "√(b² − 4ac)" in c.doc.toPlainText()
    c.do("equation", "pythagoras")
    assert "a² + b² = c²" in c.doc.toPlainText()


def test_wordart_on_selection(app):
    p = page(app)
    c = p.canvas
    c.cur.insertText("hello")
    c.cur.select(QTextCursor.Document)
    c.do("wordart", "Plain: bold")
    assert c.doc.begin().begin().fragment().charFormat().fontPointSize() == 32
