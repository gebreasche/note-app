"""Text typed in old (pre-Unicode) Ethiopic fonts, and typing with their keyboard layouts.

Before Unicode, Amharic was typed with fonts such as Power Ge'ez (Ge'ez-1, -2, -3), Visual Ge'ez, Feedel (Geez, GeezII, GeezNewA …),
Brana, GeezType, Agafari and Samawerfa. In those fonts each key made a glyph, and a letter such as ሁ was a base glyph followed by a
mark glyph, so the file holds Latin-looking text that only shows Amharic while the old font is installed. The rules in
`legacy_geez_tables` turn that text into real Ethiopic letters (and, run the other way, are the keyboard layouts)."""
from __future__ import annotations

import re

from .legacy_geez_tables import TABLES


def _norm(name):
    n = (name or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'").strip().lower()
    return re.sub(r"\s+", " ", n)


# system name -> {table: [font names]}; a system with two tables has a letters font and a second font (numbers, or the "B" font)
SYSTEMS = {
    "Power Ge'ez (Ge'ez-1, -2, -3)": {"mono/PowerGeez": ["Ge'ez-1", "Ge'ez-2", "Ge'ez-3", "Ge'ez-1 Normal", "Ge'ez-2 Normal", "Ge'ez-3 Normal"],
                                    "bidi/PowerGeezNumbers": ["Ge'ez-1 Numbers", "Ge'ez-1 Numbers, etc"]},
    "Visual Ge'ez (VG2)": {"mono/VisualGeez": ["VG2 Main", "VG2 Agazian", "VG2 Title", "VG2 Main regular", "VG2 Agazian regular", "VG2 Title regular"],
                           "bidi/VisualGeezNumbers": ["VG Geez Numbers"]},
    "Visual Ge'ez 2000": {"mono/VisualGeez2000": ["VG2000 Main", "VG2000 Agazian", "VG2000 Title", "VG2 Agazian Black", "VG2 Title Normal"],
                          "bidi/VisualGeezNumbers": ["VG Geez Numbers"]},
    "Feedel Geez / GeezII": {"mono/FeedelGeez": ["Geez"], "bidi/FeedelGeezII": ["GeezII"]},
    "Feedel GeezNew (A, B)": {"mono/FeedelGeezNewA": ["GeezA", "GeezNewA", "GeezSindeA", "GeezNet", "ZewdituA"],
                              "bidi/FeedelGeezNewB": ["GeezB", "GeezNewB", "GeezSindeB", "ZewdituB"]},
    "Feedel Geezigna": {"mono/FeedelGeezigna": ["Geezigna"]},
    "Brana": {"bidi/BranaI": ["Brana I"], "bidi/BranaII": ["Brana II"]},
    "GeezFont (geezBasic, GeezAddis …)": {"mono/GeezFont": ["geezBasic", "GeezAddis", "geezDirib", "geezLong", "GeezThin", "GeezThin  Black"]},
    "GeezType": {"mono/GeezType": ["GeezType"]},
    "GeezTypeNet": {"mono/GeezTypeNet": ["GeezTypeNet"]},
    "Agafari (AGF)": {"mono/NCICAgafari": ["AGF - Zemen", "AGF - Zemen  Zemen", "AGF - Dawit", "AGF - Dawit  Zemen", "AGF - Ejji Tsihuf",
                                          "AGF - Ejji Tsihuf  Ejji", "AGF - Rejim", "AGF - Yigezu Bisrat", "AGF - Yigezu Bisrat Normal"]},
    "Samawerfa": {"mono/Samawerfa": ["Addis98", "Addis98w", "Blknwt98"]},
}
FONT_TABLE = {}
for _sys, _tabs in SYSTEMS.items():
    for _t, _fonts in _tabs.items():
        for _f in _fonts:
            FONT_TABLE.setdefault(_norm(_f), _t)
UNICODE_FONTS = ["Power Geez Unicode1", "Power Geez Unicode2", "Power Geez Unicode3", "Power Geez Unicode4", "Nyala", "Abyssinica SIL",
                 "Noto Sans Ethiopic", "Kefa", "GS Mahtem Unicode", "Brana"]

_index = {}


def table_for_font(font):
    """The table key for an old-font name, or None for an ordinary font."""
    return FONT_TABLE.get(_norm(font)) if font else None


def system_of_font(font):
    t = table_for_font(font)
    return next((s for s, tabs in SYSTEMS.items() if t in tabs), None) if t else None


def keyboard_table(system):
    """The letters table of a system (the one used for typing)."""
    return next(iter(SYSTEMS[system]))


def _rules(table):
    if table not in _index:
        rules = [(out, [frozenset(t) for t in toks]) for out, toks in TABLES[table]]
        first, tails, firsts = {}, set(), set()
        for k, (_o, toks) in enumerate(rules):
            for ch in toks[0]:
                first.setdefault(ch, []).append(k)
                firsts.add(ch)
            for t in toks[1:]:
                tails |= t
        _index[table] = (rules, first, tails - firsts)
    return _index[table]


def convert(text, table):
    """Old-font text -> Unicode Ethiopic, using one table. Characters no rule covers (spaces, line ends …) stay as they are."""
    rules, first, _tr = _rules(table)
    out, i, n = [], 0, len(text)
    while i < n:
        for k in first.get(text[i], ()):
            o, toks = rules[k]
            if i + len(toks) <= n and all(text[i + j] in toks[j] for j in range(len(toks))):
                out.append(o)
                i += len(toks)
                break
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def join_len(prev_text, text, table):
    """How many characters at the start of `text` are mark glyphs that belong to the last letter of `prev_text` (a letter and its mark
    can sit in two runs, e.g. when only the mark is bold): the longest rule that starts with the last character before and goes on into `text`."""
    if not prev_text or not text:
        return 0
    rules, first, _tr = _rules(table)
    best = 0
    for k in first.get(prev_text[-1], ()):
        _o, toks = rules[k]
        extra = len(toks) - 1
        if extra > best and extra <= len(text) and all(text[j] in toks[j + 1] for j in range(extra)):
            best = extra
    return best


# ------------------------------------------------------------------ keyboard layouts: type with an old layout, get Unicode
def type_key(prev_src, key, table):
    """One typed key under an old layout. `prev_src` is the old-font text of the letter just typed (or "").
    -> (replace_previous, unicode text): a mark key typed after a base key turns the previous letter into the marked letter."""
    rules, first, _tr = _rules(table)
    if prev_src:
        both = prev_src + key
        for k in first.get(both[0], ()):
            o, toks = rules[k]
            if len(toks) == len(both) and all(both[j] in toks[j] for j in range(len(both))):
                return True, o
    return False, convert(key, table)


# ------------------------------------------------------------------ whole documents
def preferred_font():
    """The Unicode Ethiopic font used for converted text: the first of the usual ones that is installed (Nyala is on every Windows)."""
    try:
        from PySide6.QtGui import QFontDatabase, QGuiApplication
        if QGuiApplication.instance() is not None:
            have = set(QFontDatabase.families())
            for f in UNICODE_FONTS:
                if f in have:
                    return f
    except ImportError:
        pass
    return "Nyala"


def convert_runs(runs, out_font):
    """Convert the old-font runs of one paragraph in place. Returns the set of old font names that were converted."""
    done = set()
    for r in runs:
        t = table_for_font(r.font)
        if t is not None and r.text:
            done.add(r.font)
            r.text = convert(r.text, t)
            r.font = out_font
    return done


def convert_model(doc, out_font=None):
    """Convert every run in an old Ethiopic font. Sets `doc.legacy_fonts` to the old font names found."""
    from .docmodel import Para, Table
    out_font = out_font or preferred_font()
    found = set()

    def walk(blocks):
        for b in blocks:
            if isinstance(b, Para):
                _paragraph(b)
            elif isinstance(b, Table):
                for row in b.rows:
                    for cell in row:
                        walk(cell.blocks)

    def _paragraph(p):
        runs = p.runs
        emptied = []
        for k, r in enumerate(runs):                          # move leading mark glyphs back to the run before
            t = table_for_font(r.font)
            if t is None or k == 0 or table_for_font(runs[k - 1].font) != t or not r.text:
                continue
            j = join_len(runs[k - 1].text, r.text, t)
            if j:
                runs[k - 1].text += r.text[:j]
                r.text = r.text[j:]
                if not r.text:
                    emptied.append(r)
        found.update(convert_runs(runs, out_font))
        p.runs = [r for r in p.runs if not any(r is e for e in emptied)] or runs

    walk(doc.blocks)
    for part in (doc.header, doc.footer):
        for p in part or []:
            if isinstance(p, Para):
                _paragraph(p)
    doc.legacy_fonts = sorted(found)
    return doc
