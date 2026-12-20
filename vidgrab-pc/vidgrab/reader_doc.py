"""Document access for the reader: open a book and hand out page sizes and rendered pages (PyMuPDF)."""
from dataclasses import dataclass
from pathlib import Path

from .media import MediaError
from .reader_convert import CODE_EXTS, CONVERT_EXTS, convert_for_reading

# formats PyMuPDF opens by itself
NATIVE_EXTS = {".pdf", ".epub", ".mobi", ".fb2", ".fbz", ".cbz", ".xps", ".oxps", ".txt", ".htm", ".html", ".xhtml",
               ".docx", ".xlsx", ".pptx", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"}
READER_FILTER = ("Books and documents (" + " ".join("*" + e for e in sorted((NATIVE_EXTS | CONVERT_EXTS) - {".svg"})) +
                 ");;All files (*)")

# reflowable books are laid out on pages of this size (points); larger text size = more pages
REFLOW_PAGE = (430.0, 660.0)       # about a paperback
REFLOW_FONT = 11.5


@dataclass
class Outline:
    level: int
    title: str
    page: int          # 0-based


class BookDoc:
    """One open book. All access happens on the GUI thread (PyMuPDF is not thread-safe)."""

    def __init__(self, path, font_size=REFLOW_FONT, css="", allow_convert=True):
        import pymupdf
        self._pm = pymupdf
        self.path = str(path)
        ext = Path(path).suffix.lower()
        if ext not in NATIVE_EXTS and ext not in CONVERT_EXTS:
            raise MediaError(f"{ext.upper().lstrip('.') or 'This'} files can't be opened here yet.")
        self.css = "" if ext in CODE_EXTS else (css or "")      # code keeps its monospace look whatever the e-book font
        # ODT, RTF, DOC… are read from a PDF/e-book copy (made once); the book is still known by its own path
        source = self.path
        if ext in CONVERT_EXTS:
            if not Path(path).is_file():
                raise MediaError("This file was not found.")
            source = convert_for_reading(self.path)
        self.source = str(source)            # the file really being read (a converted copy for DjVu, DOC…)
        try:
            pymupdf.mupdf.fz_set_user_css(self.css)      # e-book font, spacing and margins (applied while opening)
            self.doc = pymupdf.open(source)
        except Exception:
            raise MediaError("This file can't be opened. It may be damaged, or protected by DRM (copy protection), "
                             "which this app does not remove.")
        if self.doc.needs_pass:
            raise MediaError("This file is password-protected.")
        self.reflowable = bool(self.doc.is_reflowable)
        self.is_pdf = bool(self.doc.is_pdf)
        self.font_size = font_size
        if self.reflowable:
            self._layout()
        else:
            self._sizes = None
        self.title = (self.doc.metadata or {}).get("title") or Path(path).stem

    # --- layout
    def _layout(self):
        pm = self._pm
        self.doc.layout(rect=pm.Rect(0, 0, *REFLOW_PAGE), fontsize=self.font_size)
        self._sizes = None

    def set_font_size(self, size):
        """Reflowable books only. Page count changes, so callers should keep the position by progress."""
        if self.reflowable:
            self.font_size = size
            self._layout()
            self.__dict__.pop("_words", None)

    @property
    def page_count(self):
        return self.doc.page_count

    def page_sizes(self):
        """[(width, height)] in points for every page (cached)."""
        if self._sizes is None:
            if self.reflowable:
                self._sizes = [REFLOW_PAGE] * self.doc.page_count
            else:
                out = []
                for i in range(self.doc.page_count):
                    r = self.doc.load_page(i).rect
                    out.append((r.width or 595.0, r.height or 842.0))
                self._sizes = out
        return self._sizes

    # --- rendering
    def render(self, index, scale):
        """-> (RGB bytes, width px, height px) of the page at `scale` pixels per point."""
        pm = self._pm
        page = self.doc.load_page(index)
        pix = page.get_pixmap(matrix=pm.Matrix(scale, scale), alpha=False, colorspace=pm.csRGB)
        return bytes(pix.samples), pix.width, pix.height, pix.stride

    # --- text
    def page_text(self, index):
        return self.doc.load_page(index).get_text("text")

    def page_words(self, index):
        """[(x0, y0, x1, y1, text, line_id)] in reading order (cached). line_id groups words of one text line."""
        cache = self.__dict__.setdefault("_words", {})
        if index not in cache:
            from .legacytext import dedupe_words
            ws = dedupe_words(self.doc.load_page(index).get_text("words"))          # a line printed twice (fake bold) is one
            cache[index] = [(w[0], w[1], w[2], w[3], w[4], (w[5], w[6])) for w in ws]
        return cache[index]

    def layout_signature(self):
        if not self.reflowable:
            return ""
        import hashlib
        return f"{self.font_size:g}|{hashlib.md5(self.css.encode()).hexdigest()[:6] if self.css else '-'}"

    def bookmark_of_page(self, index):
        """Position marker that survives a change of text size (reflowable books only; else None)."""
        if not self.reflowable:
            return None
        try:
            return int(self.doc.make_bookmark(self.doc.location_from_page_number(index)))
        except Exception:  # noqa: BLE001
            return None

    def page_of_bookmark(self, bm):
        try:
            return int(self.doc.page_number_from_location(self.doc.find_bookmark(bm)))
        except Exception:  # noqa: BLE001
            return None

    def search_page(self, index, needle):
        """-> [(x0, y0, x1, y1)] of every match of `needle` on the page, in points, reading order."""
        return [(r.x0, r.y0, r.x1, r.y1) for r in self.doc.load_page(index).search_for(needle)]

    # --- structure
    def outline(self):
        try:
            toc = self.doc.get_toc(simple=True)
        except Exception:  # noqa: BLE001
            return []
        n = self.page_count
        return [Outline(int(lv), (t or "").strip() or "(untitled)", max(0, min(n - 1, int(p) - 1)))
                for lv, t, p in toc if p and int(p) > 0]

    def looks_scanned(self, sample=12):
        """True when most sampled pages are only a picture with no text, so searching and selecting would find nothing."""
        if self.reflowable or self.page_count == 0 or not self.is_pdf and self.doc.page_count == 0:
            return False
        n = self.page_count
        k = min(n, sample)
        idx = sorted({round(i * (n - 1) / max(1, k - 1)) for i in range(k)})
        blank = 0
        for i in idx:
            try:
                pg = self.doc.load_page(i)
                if len(pg.get_text("text").strip()) < 25 and pg.get_images(full=False):
                    blank += 1
            except Exception:  # noqa: BLE001
                continue
        return blank / len(idx) >= 0.6

    def old_font_info(self):
        """Is the text of this PDF in an old non-Unicode Amharic font (it reads as marks such as 68! *9: ;!!<)?
        -> {'garbled': share of looked-at pages, 'pages': [...], 'fonts': [names the file does not carry]} (cached)."""
        if "_oldfont" not in self.__dict__:
            if self.reflowable or not self.is_pdf or self.page_count == 0:
                self._oldfont = {"garbled": 0.0, "pages": [], "fonts": []}
            else:
                from .legacytext import diagnose
                self._oldfont = diagnose(self.doc)
        return self._oldfont

    def has_old_font_text(self):
        return self.old_font_info()["garbled"] >= 0.25

    def page_is_old_font(self, index):
        from .legacytext import page_garbled
        try:
            return page_garbled(self.doc.load_page(index))
        except Exception:  # noqa: BLE001
            return False

    def guess_outline(self, max_pages=1500, should_stop=lambda: False):
        """A contents list made from the look of the pages, for books that have none: lines set noticeably larger than
        the body text (or 'Chapter 3', 'Part II'…), short, and not a running header. Returns [Outline]; may be empty."""
        import re
        from collections import Counter
        n = min(self.page_count, max_pages)
        lines = []                                    # (page, size, bold, text)
        sizes = Counter()
        for i in range(n):
            if should_stop():
                return []
            try:
                blocks = self.doc.load_page(i).get_text("dict")["blocks"]
            except Exception:  # noqa: BLE001
                continue
            for b in blocks:
                for ln in b.get("lines", []):
                    spans = [sp for sp in ln.get("spans", []) if sp.get("text", "").strip()]
                    if not spans:
                        continue
                    text = " ".join(sp["text"].strip() for sp in spans).strip()
                    size = round(max(sp["size"] for sp in spans), 1)
                    bold = all(bool(sp.get("flags", 0) & 16) or "bold" in sp.get("font", "").lower() for sp in spans)
                    sizes[size] += len(text)
                    lines.append((i, size, bold, text))
        if not lines:
            return []
        body = sizes.most_common(1)[0][0]
        word = re.compile(r"^(chapter|part|book|section|appendix|prologue|epilogue|preface|introduction|contents)\b|"
                          r"^(chapter|part|book)\s+[ivxlcdm\d]+\b|^\d+(\.\d+)*\.?\s+\S", re.I)
        cands = []
        for pg, size, bold, text in lines:
            if not (2 < len(text) <= 80) or re.fullmatch(r"[\d\W]+", text):
                continue
            big = size >= body * 1.25
            named = bool(word.match(text)) and (size >= body * 1.05 or bold)
            if big or named:
                cands.append((pg, size, text))
        repeat = Counter(t for _p, _s, t in cands)
        cands = [c for c in cands if repeat[c[2]] <= max(3, n // 40)]          # running headers repeat on many pages
        per_page = Counter()
        kept = []
        for pg, size, text in cands:
            if per_page[pg] >= 2:
                continue
            per_page[pg] += 1
            kept.append((pg, size, text))
        if len(kept) > max(60, n // 2) or len(kept) < 2:
            return []                                                          # not really headings
        rank = sorted({s for _p, s, _t in kept}, reverse=True)[:3]
        out = []
        for pg, size, text in kept:
            lvl = 1 + min(range(len(rank)), key=lambda k: abs(rank[k] - size))
            out.append(Outline(lvl, text, pg))
        if out:
            out[0].level = min(out[0].level, 1)
        return out

    def close(self):
        try:
            self.doc.close()
        except Exception:  # noqa: BLE001
            pass
