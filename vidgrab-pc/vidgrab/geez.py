"""The Ethiopic font built into the PDF engine has every Amharic letter but not the Ge'ez numerals (፩ ፪ ፫ … ፲ ፻ ፼, U+1369–U+137C):
they would come out as unrelated symbols.  Wherever a PDF page is drawn from HTML, `prep` finds an installed font that has them
(Nirmala UI or Ebrima on Windows, FreeSerif and others elsewhere) and draws just those characters with it."""
import re

NUMERALS = re.compile("[\u1369-\u137c]+")
FAMILY = "vgGeezNum"
_FONT = {}


def _only_numerals(raw):
    """A tiny copy of the font holding just the numerals, with no layout rules (some system fonts add extra marks between
    letters through those rules, which would show up as stray characters when the text is copied or searched)."""
    try:
        import io
        from fontTools import subset
        from fontTools.ttLib import TTFont
        opts = subset.Options()
        opts.layout_features = []
        opts.hinting = False
        opts.name_IDs = [1, 2]
        opts.notdef_outline = True
        opts.glyph_names = False
        font = TTFont(io.BytesIO(raw), fontNumber=0)
        sub = subset.Subsetter(opts)
        sub.populate(unicodes=range(0x1369, 0x137d))
        sub.subset(font)
        for tag in ("GSUB", "GPOS", "GDEF"):
            if tag in font:
                del font[tag]
        out = io.BytesIO()
        font.save(out)
        return out.getvalue()
    except Exception:  # noqa: BLE001
        return raw


def numeral_font():
    """-> (file bytes) of an installed font that has all the Ge'ez numerals, or None."""
    if "d" in _FONT:
        return _FONT["d"]
    data = None
    try:
        import pymupdf
        from . import fonts
        inst = fonts.installed()
        prefer = ["nirmala ui", "ebrima", "abyssinica sil", "noto serif ethiopic", "noto sans ethiopic", "freeserif", "nyala"]
        order = [f for f in prefer if f in inst] + [f for f in inst if f not in prefer]
        for fam in order:
            p = inst[fam].get("r") or next(iter(inst[fam].values()), None)
            if not p:
                continue
            try:
                f = pymupdf.Font(fontfile=p)
                if all(f.has_glyph(c) for c in range(0x1369, 0x137d)):
                    with open(p, "rb") as fh:
                        data = _only_numerals(fh.read())
                    _FONT["name"] = fam
                    break
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        data = None
    _FONT["d"] = data
    return data


def prep(html, css, arch):
    """-> (html, css) with the Ge'ez numerals set in a font that has them; `arch` (a pymupdf.Archive) gets the font file.
    Unchanged when the text has no such numerals or no font is found."""
    if not NUMERALS.search(html or ""):
        return html, css
    data = numeral_font()
    if not data:
        return html, css
    if FAMILY not in (css or ""):
        css = (css or "") + f"@font-face{{font-family:{FAMILY};src:url(vggeez.ttf);}}"
        try:
            arch.add(data, "vggeez.ttf")
        except Exception:  # noqa: BLE001
            return html, css
    return NUMERALS.sub(lambda m: f'<span style="font-family:{FAMILY}">{m.group(0)}</span>', html), css
