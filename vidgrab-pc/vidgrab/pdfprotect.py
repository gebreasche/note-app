"""PDF protection engine: true redaction, metadata editing, AES-256 password encryption and permission locks.

Redaction really removes the text and picture pixels under a box (a black box drawn on top would leave them in the file).
Encryption is the standard PDF password scheme (AES-256); permission locks are only honoured by programs that respect
them, which is why they need an owner password. No e-book DRM is built or removed.
"""
import os
import re
from pathlib import Path

from .media import MediaError

PERMISSIONS = {                      # label -> PDF permission flags it controls
    "print": ("Allow printing", ("PDF_PERM_PRINT", "PDF_PERM_PRINT_HQ")),
    "copy": ("Allow copying text and pictures", ("PDF_PERM_COPY",)),
    "edit": ("Allow editing and rearranging pages", ("PDF_PERM_MODIFY", "PDF_PERM_ASSEMBLE")),
    "annotate": ("Allow comments and filling forms", ("PDF_PERM_ANNOTATE", "PDF_PERM_FORM")),
}
PATTERNS = {
    "email": (r"[\w.+-]+@[\w-]+(\.[\w-]+)+", "email addresses"),
    "number": (r"(?:\D*\d){7,}", "numbers with 7 or more digits (phone, account, ID)"),
}


def _pm():
    import pymupdf
    return pymupdf


def open_data(data, password=""):
    """Open PDF bytes; returns the document, or raises MediaError('password needed' / 'wrong password')."""
    pymupdf = _pm()
    try:
        d = pymupdf.open("pdf", data)
    except Exception:  # noqa: BLE001
        raise MediaError("This file can't be opened. It may be damaged or not a PDF.")
    if d.needs_pass:
        if not password:
            d.close()
            raise NeedsPassword("This file is password-protected. Enter its password to open it.")
        if not d.authenticate(password):
            d.close()
            raise NeedsPassword("That password is not correct.")
    if d.page_count == 0:
        d.close()
        raise MediaError("This file has no pages.")
    return d


class NeedsPassword(MediaError):
    pass


def read_file(path, password=""):
    """The file as PDF bytes with any protection removed (kept in memory only) -> (bytes, was_protected)."""
    p = Path(path)
    if not p.is_file():
        raise MediaError("That file can't be found.")
    raw = p.read_bytes()
    try:
        probe = _pm().open("pdf", raw)
        was = bool(probe.needs_pass or probe.is_encrypted)
        probe.close()
    except Exception:  # noqa: BLE001
        was = False
    d = open_data(raw, password)
    try:
        out = d.tobytes(garbage=0, deflate=True, encryption=_pm().PDF_ENCRYPT_NONE) if was else raw
    finally:
        d.close()
    return out, was


def describe(data):
    d = open_data(data)
    try:
        md = d.metadata or {}
        return {"pages": d.page_count, "title": md.get("title") or "", "author": md.get("author") or "",
                "subject": md.get("subject") or "", "keywords": md.get("keywords") or ""}
    finally:
        d.close()


def _shown(page, rect):
    return list(_pm().Rect(*rect) * page.rotation_matrix)


def find_text(data, needle, case=False):
    """Every place `needle` appears -> [(page, [x0, y0, x1, y1])] in the orientation the pages are shown."""
    if not needle.strip():
        return []
    d = open_data(data)
    out = []
    try:
        for i, pg in enumerate(d):
            for r in pg.search_for(needle, quads=False):
                out.append((i, _shown(pg, r)))
    finally:
        d.close()
    if not case:
        return out
    # PyMuPDF's search ignores case; keep only matches that read exactly like the search
    d = open_data(data)
    keep = []
    try:
        for i, r in out:
            pg = d[i]
            back = _pm().Rect(*r) * pg.derotation_matrix
            if needle in (pg.get_textbox(back + (-1, -1, 1, 1)) or ""):
                keep.append((i, r))
    finally:
        d.close()
    return keep


def find_pattern(data, kind):
    """Words matching a built-in pattern ('email', 'number') -> [(page, rect)] (shown orientation)."""
    rx = re.compile(PATTERNS[kind][0])
    d = open_data(data)
    out = []
    try:
        for i, pg in enumerate(d):
            for w in pg.get_text("words"):
                if rx.fullmatch(w[4].strip(".,;:()[]<>\"'")) or (kind == "email" and rx.search(w[4])):
                    out.append((i, _shown(pg, w[:4])))
    finally:
        d.close()
    return out


def redact(d, areas, fill=(0, 0, 0)):
    """Permanently remove everything under each area (page, rect in shown orientation). `d` is an open document."""
    pymupdf = _pm()
    pages = {}
    for pno, rect in areas:
        if not 0 <= pno < d.page_count:
            raise MediaError("A redaction points at a page that no longer exists.")
        pages.setdefault(pno, []).append(rect)
    for pno, rects in pages.items():
        pg = d[pno]
        for r in rects:
            rr = pymupdf.Rect(*r) * pg.derotation_matrix
            if rr.is_empty:
                continue
            pg.add_redact_annot(rr, fill=fill)
        pg.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    return sum(len(v) for v in pages.values())


def strip_extras(d, metadata=True):
    """Remove bookmarks, comments, attachments and (optionally) the document information and XMP."""
    d.set_toc([])
    for pg in d:
        for a in list(pg.annots() or []):
            pg.delete_annot(a)
    try:
        for name in list(d.embfile_names()):
            d.embfile_del(name)
    except Exception:  # noqa: BLE001
        pass
    if metadata:
        d.set_metadata({})
        try:
            d.del_xml_metadata()
        except Exception:  # noqa: BLE001
            pass


def permission_flags(allow):
    """`allow` = {'print': bool, 'copy': bool, 'edit': bool, 'annotate': bool} -> PDF permission bit mask."""
    pymupdf = _pm()
    flags = pymupdf.PDF_PERM_ACCESSIBILITY            # screen readers may always read it
    for key, (_label, names) in PERMISSIONS.items():
        if allow.get(key, True):
            for n in names:
                flags |= getattr(pymupdf, n)
    return flags


def process(data, areas=(), options=None, dest=None, progress=None):
    """Redact, clean, set metadata, then encrypt — in that order. -> PDF bytes (also written to `dest`).

    options: {"user_pw": "", "owner_pw": "", "allow": {print, copy, edit, annotate}, "metadata": {title, author, subject,
              keywords} or None, "strip": bool (bookmarks, comments, attachments, all metadata), "password": "" (to open data)}
    """
    pymupdf = _pm()
    o = dict(options or {})
    allow = o.get("allow") or {}
    locked = any(not allow.get(k, True) for k in PERMISSIONS)
    user_pw, owner_pw = o.get("user_pw", ""), o.get("owner_pw", "")
    if locked and not owner_pw:
        raise MediaError("To lock printing, copying or editing, set an owner password too. "
                         "Without it anyone could simply switch the lock off again.")
    if user_pw and owner_pw and user_pw == owner_pw:
        raise MediaError("Use a different owner password from the open password, or leave the owner password empty.")
    d = open_data(data, o.get("password", ""))
    try:
        if progress:
            progress(0.1, "Removing the marked content…" if areas else "Working…")
        if areas:
            redact(d, areas)
        if o.get("strip"):
            strip_extras(d, True)
        md = o.get("metadata")
        if md is not None and not o.get("strip"):
            d.set_metadata({k: (md.get(k) or "") for k in ("title", "author", "subject", "keywords")})
        if progress:
            progress(0.6, "Saving…")
        kw = {"garbage": 4, "deflate": True}
        if user_pw or owner_pw or locked:
            kw.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=user_pw, owner_pw=owner_pw or user_pw,
                      permissions=permission_flags(allow))
        else:
            kw["encryption"] = pymupdf.PDF_ENCRYPT_NONE
        out = d.tobytes(**kw)
    finally:
        d.close()
    if dest:
        dest = Path(dest)
        tmp = dest.with_name(dest.name + ".part")
        tmp.write_bytes(out)
        os.replace(tmp, dest)
    return out
