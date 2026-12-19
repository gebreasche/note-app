"""Finds the fonts installed on this computer so documents can be drawn with the fonts they ask for (Calibri, Cambria,
Times New Roman…). Used by the faithful DOCX view. Nothing is copied except the few fonts a document actually uses."""
import io
import json
import os
from pathlib import Path

from .paths import IS_WINDOWS, data_dir

# when a font is not installed, a look-alike with the same letter widths (so lines break the same way)
SUBST = {"calibri": "carlito", "cambria": "caladea", "arial": "liberation sans", "helvetica": "liberation sans",
         "times new roman": "liberation serif", "times": "liberation serif", "courier new": "liberation mono",
         "cambria math": "caladea", "arial narrow": "liberation sans narrow", "segoe ui": "open sans", "tahoma": "dejavu sans",
         "verdana": "dejavu sans", "georgia": "gelasio", "garamond": "eb garamond", "book antiqua": "p052", "palatino linotype": "p052",
         "century gothic": "urw gothic", "trebuchet ms": "dejavu sans", "consolas": "dejavu sans mono", "lucida console": "dejavu sans mono"}
GENERIC_SERIF = ("times new roman", "cambria", "georgia", "garamond", "book antiqua", "palatino linotype", "century", "constantia",
                 "baskerville", "minion pro", "liberation serif", "tinos")
GENERIC_MONO = ("courier new", "consolas", "lucida console", "courier", "monaco", "liberation mono", "cascadia")


def font_dirs():
    if IS_WINDOWS:
        out = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
        la = os.environ.get("LOCALAPPDATA")
        if la:
            out.append(Path(la) / "Microsoft" / "Windows" / "Fonts")
        return out
    return [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home() / ".fonts", Path("/Library/Fonts")]


def _signature(dirs):
    n, m = 0, 0
    for d in dirs:
        if d.is_dir():
            for p in d.rglob("*"):
                if p.suffix.lower() in (".ttf", ".otf", ".ttc"):
                    n += 1
                    try:
                        m = max(m, int(p.stat().st_mtime))
                    except OSError:
                        pass
    return f"{n}:{m}"


def _scan(dirs):
    from PIL import ImageFont
    out = {}
    for d in dirs:
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.suffix.lower() not in (".ttf", ".otf", ".ttc"):
                continue
            try:
                fam, style = ImageFont.truetype(str(p), 10).getname()
            except Exception:  # noqa: BLE001
                continue
            s = (style or "").lower().replace("-", " ")
            if s in ("regular", "book", "roman", "normal", ""):
                key = "r"
            elif s == "bold":
                key = "b"
            elif s in ("italic", "oblique"):
                key = "i"
            elif s in ("bold italic", "bold oblique"):
                key = "bi"
            else:
                continue
            out.setdefault(fam.lower(), {}).setdefault(key, str(p))
    return out


_CACHE = {}


def installed():
    """{family (lower case): {"r"|"b"|"i"|"bi": file}}; scanned once, kept in a small cache file."""
    if _CACHE:
        return _CACHE
    dirs = font_dirs()
    sig = _signature(dirs)
    cf = None
    try:
        cf = (Path(os.environ["VIDGRAB_STATE_DIR"]) if os.environ.get("VIDGRAB_STATE_DIR") else data_dir()) / "fonts-cache.json"
        data = json.loads(cf.read_text(encoding="utf-8"))
        if data.get("sig") == sig and isinstance(data.get("fonts"), dict):
            _CACHE.update(data["fonts"])
            return _CACHE
    except (OSError, ValueError, KeyError):
        pass
    _CACHE.update(_scan(dirs))
    try:
        if cf:
            cf.write_text(json.dumps({"sig": sig, "fonts": _CACHE}), encoding="utf-8")
    except OSError:
        pass
    return _CACHE


def resolve(name):
    """-> the installed family to use for `name` (or its look-alike), or None."""
    inst = installed()
    n = (name or "").strip().strip("'\"").lower()
    if n in inst:
        return n
    sub = SUBST.get(n)
    if sub and sub in inst:
        return sub
    return None


def generic_for(name):
    n = (name or "").lower()
    if any(g in n for g in GENERIC_MONO):
        return "monospace"
    if any(g in n for g in GENERIC_SERIF):
        return "serif"
    return "sans-serif"


def sanitize(data):
    """A copy of the font in which every glyph has ONE Unicode value. Fonts such as Times New Roman map both a normal space
    and a no-break space (and private-use symbol codes) to the same glyph; the PDF would then record every space as a no-break
    space and search/selection/read-aloud would see words glued together. Drawing is not affected."""
    try:
        from fontTools.ttLib import TTFont
        f = TTFont(io.BytesIO(data), fontNumber=0, lazy=True)
        changed = False
        for t in f["cmap"].tables:
            if not t.isUnicode():
                continue
            cm = t.cmap
            by_glyph = {}
            for cp, g in cm.items():
                by_glyph.setdefault(g, []).append(cp)
            for g, cps in by_glyph.items():
                if len(cps) < 2:
                    continue
                keep = 0x20 if 0x20 in cps else min((c for c in cps if not (0xE000 <= c <= 0xF8FF or c == 0xA0)), default=None)
                if keep is None:
                    continue
                for c in cps:
                    if c != keep and (c == 0xA0 or 0xE000 <= c <= 0xF8FF):
                        del cm[c]
                        changed = True
        if not changed:
            return data
        out = io.BytesIO()
        f.save(out)
        return out.getvalue()
    except Exception:  # noqa: BLE001
        return data


class FontBook:
    """Collects the @font-face rules (and font files) for the families a document uses."""

    def __init__(self):
        self.families = {}              # css family name -> installed family
        self.files = {}                 # archive name -> bytes
        self.css = []
        self._n = 0

    def family_css(self, name):
        """The font-family value for `name`: the real font, a look-alike, or a generic fallback."""
        name = (name or "").strip()
        if not name:
            return ""
        key = name.lower()
        if key not in self.families:
            real = resolve(name)
            self.families[key] = real
            if real:
                for style, path in installed()[real].items():
                    try:
                        data = sanitize(Path(path).read_bytes())
                    except OSError:
                        continue
                    fname = f"font{self._n}{Path(path).suffix.lower()}"
                    self._n += 1
                    self.files[fname] = data
                    self.css.append("@font-face{font-family:'%s';%s%ssrc:url(%s);}" % (
                        "vg-" + key, "font-weight:bold;" if "b" in style else "", "font-style:italic;" if "i" in style else "", fname))
        if self.families[key]:
            return "'vg-%s',%s" % (key, generic_for(name))
        return generic_for(name)

    def stylesheet(self):
        return "\n".join(self.css)

    def archive(self, extra=None):
        import pymupdf
        a = pymupdf.Archive()
        for n, d in {**self.files, **(extra or {})}.items():
            a.add(d, n)
        return a
