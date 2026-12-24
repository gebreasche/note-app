"""One entry point: read_document(path) -> Doc, for every format VidGrab can understand by itself."""
from pathlib import Path

from .docmodel import Doc
from .media import MediaError

OOXML_WORD = {".docx", ".docm", ".dotx", ".dotm"}
OOXML_SHEET = {".xlsx", ".xlsm", ".xltx", ".xltm"}
OOXML_SLIDES = {".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm"}
ODF = {".odt", ".ott", ".ods", ".ots", ".odp", ".otp", ".sxw", ".stw", ".sxc", ".stc", ".sxi", ".sti", ".odg"}
OFFICE_EXTS = (OOXML_WORD | OOXML_SHEET | OOXML_SLIDES | ODF | {".doc", ".dot", ".xls", ".xlt", ".ppt", ".pps", ".pot",
                                                                  ".rtf", ".wpd", ".wp", ".wp5", ".wp6"})


def _kind_by_content(path):
    with open(path, "rb") as f:
        head = f.read(8)
    return head


def read_office(path):
    path = str(path)
    ext = Path(path).suffix.lower()
    try:
        head = _kind_by_content(path)
    except OSError:
        raise MediaError("This file was not found.")
    from . import docread_legacy as L
    from . import docread_odf as O
    from . import docread_ooxml as X
    if head.startswith(b"{\\rtf"):
        return L.read_rtf(path)
    if head.startswith(b"\xffWPC"):
        return L.read_wpd(path)
    if head.startswith(b"\xd0\xcf\x11\xe0"):                      # an old binary Office file, whatever its extension says
        import olefile
        ole = olefile.OleFileIO(path)
        try:
            names = {"/".join(p) for p in ole.listdir()}
        finally:
            ole.close()
        if "WordDocument" in names:
            return L.read_doc(path)
        if "Workbook" in names or "Book" in names:
            return L.read_xls(path)
        if "PowerPoint Document" in names:
            return L.read_ppt(path)
        if "EncryptedPackage" in names:
            raise MediaError("This file is password-protected.")
        raise MediaError("This is an old Office file of a kind that can't be read here.")
    if head.startswith(b"PK"):
        import zipfile
        try:
            names = zipfile.ZipFile(path).namelist()
        except zipfile.BadZipFile:
            raise MediaError("This file is damaged.")
        if "content.xml" in names and ("mimetype" in names or "META-INF/manifest.xml" in names):
            return O.read_odf(path)
        if any(n.startswith("word/") for n in names):
            return X.read_docx(path)
        if any(n.startswith("xl/") for n in names):
            return X.read_xlsx(path)
        if any(n.startswith("ppt/") for n in names):
            return X.read_pptx(path)
        if "EncryptedPackage" in names:
            raise MediaError("This file is password-protected.")
    # fall back to the extension
    if ext in OOXML_WORD:
        return X.read_docx(path)
    if ext in OOXML_SHEET:
        return X.read_xlsx(path)
    if ext in OOXML_SLIDES:
        return X.read_pptx(path)
    if ext in ODF:
        return O.read_odf(path)
    if ext == ".rtf":
        return L.read_rtf(path)
    raise MediaError(f"This {ext.upper().lstrip('.') or ''} file can't be read: it is damaged or not what its name says.")


def read_document(path) -> Doc:
    try:
        doc = read_office(path)
    except MediaError:
        raise
    except RecursionError:
        raise MediaError("This file is too deeply nested to be read.")
    except MemoryError:
        raise MediaError("This file is too large to be read.")
    except Exception as e:  # noqa: BLE001
        raise MediaError(f"This file can't be read ({type(e).__name__}). It may be damaged.")
    if not doc.title:
        doc.title = Path(path).stem
    try:                                  # text in old Ethiopic fonts (Power Ge'ez, Visual Ge'ez, Feedel …) becomes real Amharic
        from . import legacy_geez
        legacy_geez.convert_model(doc)
    except Exception:  # noqa: BLE001 - never stop a file from opening because of this
        pass
    return doc


HTML_EXTS = {".html", ".htm", ".xhtml", ".xht"}
TEXT_EXTS = {".txt", ".text", ".log", ".csv", ".tsv"}
MD_EXTS = {".md", ".markdown"}
MUPDF_EXTS = {".pdf", ".mobi", ".xps", ".oxps", ".cbz", ".svg", ".azw", ".prc"}


def read_any(path, progress=None) -> Doc:
    """Read any file VidGrab understands into a Doc (for converting it to another format)."""
    from . import docread_books as B
    p = Path(path)
    ext = p.suffix.lower()
    if not p.is_file():
        raise MediaError("This file was not found.")
    if ext in OFFICE_EXTS:
        return read_document(p)
    if ext in HTML_EXTS:
        doc = B.read_html(p)
    elif ext == ".epub":
        doc = B.read_epub(p)
    elif ext in (".fb2", ".fbz"):
        doc = B.read_fb2(p)
    elif ext in MD_EXTS:
        doc = B.read_markdown(p)
    elif ext in TEXT_EXTS:
        doc = B.read_text(p)
    elif ext in (".djvu", ".djv"):
        import subprocess, tempfile
        from .helpers import find_djvulibre
        from .paths import CREATE_NO_WINDOW
        dj = find_djvulibre()
        if not dj:
            raise MediaError("DjVu support is missing from this install.")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / "book.pdf"
            r = subprocess.run([dj, "-format=pdf", str(p), str(tmp)], capture_output=True, creationflags=CREATE_NO_WINDOW)
            if r.returncode or not tmp.exists():
                raise MediaError("This DjVu file can't be read. It may be damaged.")
            doc = B.read_pdf(tmp, progress=progress)
    else:
        doc = B.read_pdf(p, progress=progress)                       # PDF, MOBI, XPS, CBZ…
    if not doc.title:
        doc.title = p.stem
    return doc
