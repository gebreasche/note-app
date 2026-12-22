"""Draws a flowing HTML story as pages and keeps every footnote at the bottom of the page its mark is on.

The HTML marks each footnote reference as <sup id="fnN">N</sup>; `notes` maps N -> the note's plain text. Used by the
ODT, DOCX and RTF page views."""
import html as _html

NOTE_P = '<p style="margin:0 0 2pt;font-size:9pt;line-height:1.15"><sup>{n}</sup> {t}</p>'
NOTE_RULE = '<p style="width:30%;border-top:0.5pt solid #000;margin:0 0 3pt;font-size:2pt;line-height:2pt">&#160;</p>'


def notes_html(notes, nums):
    return NOTE_RULE + "".join(NOTE_P.format(n=n, t=_html.escape(notes.get(n, ""))) for n in sorted(nums))


def draw_paged(pymupdf, html, css, arch, content, mediabox, wr, notes):
    """One column. Returns the headings as (level, text, page index within this part)."""
    from . import geez
    html, css = geez.prep(html, css, arch)
    story = pymupdf.Story(html=html or "<p> </p>", user_css=css, archive=arch)
    heights = {}

    def height(nums):
        if not nums:
            return 0.0
        key = tuple(sorted(nums))
        if key not in heights:
            ns = pymupdf.Story(html=geez.prep(notes_html(notes, key), css, arch)[0], user_css=css, archive=arch)
            _, filled = ns.place(pymupdf.Rect(0, 0, content.width, 5000))
            heights[key] = (filled[3] - filled[1]) + 2
        return heights[key]

    marks, pno, more = [], 0, 1
    cap = content.height * 0.6
    while more:
        have, refs, heads = set(), set(), []
        for _ in range(8):
            res = min(height(have), cap) if notes else 0.0
            rect = pymupdf.Rect(content.x0, content.y0, content.x1, content.y1 - res)
            more, _f = story.place(rect)
            refs, heads = set(), []

            def cb(p):
                if p.id and p.id.startswith("fn") and p.id[2:].isdigit() and p.open_close & 1:
                    refs.add(int(p.id[2:]))
                if p.heading and p.open_close & 1 and p.text:
                    heads.append((p.heading, p.text.strip()))
            story.element_positions(cb)
            if refs <= have:
                break
            have |= refs
        dev = wr.begin_page(mediabox)
        story.draw(dev)
        if refs:
            ns = pymupdf.Story(html=geez.prep(notes_html(notes, refs), css, arch)[0], user_css=css, archive=arch)
            h = height(refs)
            ns.place(pymupdf.Rect(content.x0, content.y1 - h, content.x1, content.y1))
            ns.draw(dev)
        wr.end_page()
        marks.extend((lv, t, pno) for lv, t in heads)
        pno += 1
        if pno > 5000:
            break
    return marks
