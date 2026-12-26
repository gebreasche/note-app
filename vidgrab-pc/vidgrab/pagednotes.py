"""Draws a flowing HTML story as pages and keeps every footnote at the bottom of the page its mark is on.

The HTML marks each footnote reference as <sup id="fnN">N</sup>; `notes` maps N -> the note's plain text. Used by the
ODT, DOCX and RTF page views."""
import html as _html

NOTE_P = '<p style="margin:0 0 2pt;font-size:9pt;line-height:1.15"><sup>{n}</sup> {t}</p>'
NOTE_RULE = '<p style="width:30%;border-top:0.5pt solid #000;margin:0 0 3pt;font-size:2pt;line-height:2pt">&#160;</p>'


def notes_html(notes, nums):
    return NOTE_RULE + "".join(NOTE_P.format(n=n, t=_html.escape(notes.get(n, ""))) for n in sorted(nums))


def draw_paged(pymupdf, html, css, arch, content, mediabox, wr, notes, heads=None):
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
    import re
    tops = heads or {}                                     # header rows to repeat when a page starts inside a table

    def top_of(n):
        key = ("t", n)
        if key not in heights:
            hs = pymupdf.Story(html=geez.prep(tops[n], css, arch)[0], user_css=css, archive=arch)
            _, filled = hs.place(pymupdf.Rect(0, 0, content.width, 5000))
            heights[key] = filled[3] - filled[1]
        return heights[key]

    guess = None                                           # the table the previous page ended inside
    while more:
        have, refs, heads = set(), set(), []
        rep, drop = guess, (top_of(guess) if guess else 0.0)
        for _ in range(8):
            res = min(height(have), cap) if notes else 0.0
            rect = pymupdf.Rect(content.x0, content.y0 + drop, content.x1, content.y1 - res)
            more, _f = story.place(rect)
            if tops:
                seen = []                                  # (a table that carries over to this page)
                story.element_positions(lambda p: seen.append((p.id, p.open_close, p.rect[1])) if p.id and p.id[:2] in ("hr", "rw") else None)
                first = next((x for x in seen if x[0].startswith("rw") and x[1] & 1), None)
                n = int(first[0][2:]) if first else 0
                want = n if (first and n in tops and first[2] <= rect.y0 + 14 and not any(x[0] == f"hr{n}" for x in seen)) else None
                if want != rep:
                    rep, drop = want, (top_of(want) if want else 0.0)
                    continue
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
        guess = None
        if tops and more:
            last = []
            story.element_positions(lambda p: last.append(p.id) if p.id and p.id[:2] in ("hr", "rw") else None)
            if last and last[-1].startswith("rw") and int(last[-1][2:]) in tops:
                guess = int(last[-1][2:])
        dev = wr.begin_page(mediabox)
        story.draw(dev)
        if rep:
            hs = pymupdf.Story(html=geez.prep(tops[rep], css, arch)[0], user_css=css, archive=arch)
            hs.place(pymupdf.Rect(content.x0, content.y0, content.x1, content.y0 + drop + 1))
            hs.draw(dev)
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
