"""Document access for the reader: open a book and hand out page sizes and rendered pages (PyMuPDF)."""
from dataclasses import dataclass
from pathlib import Path

from .media import MediaError
from .reader_convert import CONVERT_EXTS, PREFER_CONVERT, convert_for_reading, soffice_exe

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
        self.css = css or ""
        # ODT, RTF, DOC… are read from a PDF/e-book copy (made once); the book is still known by its own path
        source = self.path
        if ext in CONVERT_EXTS:
            if not Path(path).is_file():
                raise MediaError("This file was not found.")
            source = convert_for_reading(self.path)
        elif allow_convert and ext in PREFER_CONVERT and soffice_exe():      # real tables and slides; without LibreOffice: text only
            try:
                source = convert_for_reading(self.path)
            except MediaError:
                source = self.path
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
            ws = self.doc.load_page(index).get_text("words")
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

    def close(self):
        try:
            self.doc.close()
        except Exception:  # noqa: BLE001
            pass
