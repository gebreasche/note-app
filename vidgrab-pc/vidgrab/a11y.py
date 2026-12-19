"""Accessibility check: finds what makes a document hard for screen-reader users, in plain words."""
import re
from dataclasses import dataclass

from .docmodel import Cell, Image, Para, Rule, Table

BAD_LINKS = {"click here", "here", "link", "this link", "read more", "more", "click", "this page", "this"}
ERROR, WARN, INFO = "error", "warning", "tip"


@dataclass
class Issue:
    level: str
    title: str
    hint: str
    where: str = ""


def luminance(hexcolor):
    h = hexcolor.lstrip("#")
    if len(h) != 6:
        return 0.0
    ch = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        ch.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def contrast(fg, bg="#ffffff"):
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _snippet(text, n=40):
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n] + "…"


def _walk(blocks):
    for b in blocks:
        yield b
        if isinstance(b, Table):
            for row in b.rows:
                for c in row:
                    yield from _walk(c.blocks)


def check_doc(doc):
    issues = []
    if not (doc.title or "").strip():
        issues.append(Issue(WARN, "The document has no title", "Give it a title: screen readers announce it when the file opens."))
    if not (doc.lang or "").strip():
        issues.append(Issue(INFO, "The document language is not set", "Set the language so screen readers pronounce the words correctly."))
    last = 0
    first_heading = True
    blanks = 0
    imgs = 0
    for b in _walk(doc.blocks):
        if isinstance(b, Para):
            text = b.text
            if b.kind == "h":
                if b.level > last + 1 and not (first_heading and b.level == 1):
                    issues.append(Issue(WARN, f"Heading level jumps from {last or 'none'} to {b.level}",
                                        "Use headings in order (1, then 2, then 3) without skipping.", _snippet(text)))
                if not text.strip():
                    issues.append(Issue(WARN, "An empty heading", "Delete it or add text.", ""))
                last = b.level
                first_heading = False
            if not text.strip() and b.kind == "p":
                blanks += 1
            else:
                if blanks >= 3:
                    issues.append(Issue(INFO, f"{blanks} empty paragraphs in a row",
                                        "Empty lines used for spacing are read out as 'blank'. Use a page break or paragraph spacing instead.", ""))
                blanks = 0
            for r in b.runs:
                t = r.text.strip()
                if r.link and t.lower().strip(".:!") in BAD_LINKS:
                    issues.append(Issue(WARN, f"Link text “{t}” does not say where it goes",
                                        "Use words that describe the target, like “the 2025 price list”.", t))
                elif r.link and re.match(r"^(https?://|www\.)", t) and len(t) > 60:
                    issues.append(Issue(INFO, "A very long web address is used as link text", "Use a short description as the link text.", _snippet(t)))
                if t and r.color and contrast(r.color, r.hl or "#ffffff") < 4.5:
                    issues.append(Issue(WARN, "Low contrast between text and background",
                                        f"Ratio {contrast(r.color, r.hl or '#ffffff'):.1f}:1, at least 4.5:1 is needed. Pick a darker colour.", _snippet(t)))
                if t and r.hl and not r.color and contrast("#000000", r.hl) < 4.5:
                    issues.append(Issue(WARN, "Low contrast between text and highlight", "Pick a lighter highlight.", _snippet(t)))
        elif isinstance(b, Image):
            imgs += 1
            if not (b.alt or "").strip():
                issues.append(Issue(ERROR, f"Picture {imgs} has no description (alt text)",
                                    "Add a short description, or it is skipped or read as 'image' by screen readers.", ""))
        elif isinstance(b, Table):
            if not b.rows:
                continue
            if not any(c.header for c in b.rows[0]):
                issues.append(Issue(ERROR, "A table has no header row", "Mark the first row as a header so each cell is announced with its column name.",
                                    _snippet(b.rows[0][0].text if b.rows[0] else "")))
            if any(c.colspan > 1 for row in b.rows for c in row):
                issues.append(Issue(INFO, "A table has merged cells", "Merged cells are hard to follow with a screen reader. Avoid them if you can.",
                                    _snippet(b.rows[0][0].text if b.rows[0] else "")))
    if blanks >= 3:
        issues.append(Issue(INFO, f"{blanks} empty paragraphs in a row", "Use a page break or paragraph spacing instead.", ""))
    heads = [b for b in doc.blocks if isinstance(b, Para) and b.kind == "h"]
    words = sum(len(b.text.split()) for b in doc.blocks if isinstance(b, Para))
    if words > 600 and not heads:
        issues.append(Issue(WARN, "A long document without headings", "Headings let people jump around; add them for the main parts."))
    if heads and heads[0].level != 1:
        issues.append(Issue(INFO, "The first heading is not level 1", "Start with a Heading 1 for the title or main section."))
    return issues


def check_pdf(data):
    import pymupdf
    issues = []
    d = pymupdf.open(stream=data, filetype="pdf")
    try:
        n = d.page_count
        if not (d.metadata or {}).get("title", "").strip():
            issues.append(Issue(WARN, "The PDF has no title", "Set a title: viewers show it instead of the file name.", ""))
        try:
            cat = d.pdf_catalog()
            lang = d.xref_get_key(cat, "Lang")[1] if cat else "null"
            marked = d.xref_get_key(cat, "MarkInfo")[0] != "null" if cat else False
            tagged = d.xref_get_key(cat, "StructTreeRoot")[0] != "null" if cat else False
        except Exception:
            lang, marked, tagged = "null", False, False
        if lang in ("null", "", None):
            issues.append(Issue(WARN, "The PDF language is not set", "Set the language so screen readers use the right voice.", ""))
        if not (tagged and marked):
            issues.append(Issue(INFO, "The PDF is not tagged", "Tags tell screen readers the reading order and structure. Making them needs a tagging tool "
                                "(for example Word's 'Save as PDF' with accessibility on); VidGrab cannot add tags to an existing PDF.", ""))
        empty = []
        for i in range(n):
            pg = d[i]
            if len(pg.get_text("text").strip()) < 5 and (pg.get_images() or pg.get_drawings()):
                empty.append(i + 1)
        if empty:
            shown = ", ".join(map(str, empty[:8])) + ("…" if len(empty) > 8 else "")
            issues.append(Issue(ERROR, f"{len(empty)} page(s) have no real text (scanned pictures)",
                                "A screen reader cannot read them. Run OCR (Reader → OCR) to add a text layer.", "pages " + shown))
        if n >= 10 and not d.get_toc():
            issues.append(Issue(WARN, "A long PDF without bookmarks", "Add bookmarks so people can jump between sections.", ""))
        untagged_links = 0
        for i in range(min(n, 200)):
            for ln in d[i].get_links():
                if ln.get("kind") == pymupdf.LINK_URI:
                    untagged_links += 1
        if untagged_links and not tagged:
            issues.append(Issue(INFO, f"{untagged_links} web link(s) found", "Check that the visible text of each link describes where it goes.", ""))
    finally:
        d.close()
    return issues


def fix_pdf(data, dest, title="", lang=""):
    """Write a copy with title and/or language set. (Nothing else in the file changes.)"""
    import os
    import pymupdf
    d = pymupdf.open(stream=data, filetype="pdf")
    try:
        if title.strip():
            md = dict(d.metadata or {})
            md["title"] = title.strip()
            d.set_metadata(md)
        if lang.strip():
            d.xref_set_key(d.pdf_catalog(), "Lang", f"({lang.strip()})")
        part = dest + ".part"
        d.save(part, garbage=1, deflate=True)
    finally:
        d.close()
    os.replace(part, dest)


def summary(issues):
    if not issues:
        return "No problems found. (This check catches the common ones; it is not a full certification.)"
    e = sum(i.level == ERROR for i in issues)
    w = sum(i.level == WARN for i in issues)
    t = len(issues) - e - w
    return f"{e} to fix, {w} warning(s), {t} tip(s)."


def to_html(issues, name=""):
    from html import escape
    colour = {ERROR: "#b3261e", WARN: "#a15c00", INFO: "#44627a"}
    rows = "".join(f"<p><b style='color:{colour[i.level]}'>{escape(i.level.upper())}</b> {escape(i.title)}"
                   f"<br><span style='color:#555'>{escape(i.hint)}</span>"
                   + (f"<br><i>{escape(i.where)}</i>" if i.where else "") + "</p>" for i in issues)
    return (f"<h3>{escape(name or 'Accessibility check')}</h3><p>{escape(summary(issues))}</p>" + rows) if issues else \
        f"<h3>{escape(name or 'Accessibility check')}</h3><p>{escape(summary(issues))}</p>"
