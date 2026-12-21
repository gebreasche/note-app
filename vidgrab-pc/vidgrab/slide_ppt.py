"""Old .ppt files: the text of every slide laid out as a plain 4:3 slide (title + bullets).  Pictures and the original design
of these old binary files are not carried over, which is stated on the first slide's notes."""
from .docmodel import Para as DPara, Rule
from .slidemodel import Deck, Para, Run, Shape, Slide, TextBody


def read_ppt_slides(path, progress=None):
    from .docread_legacy import read_ppt
    doc = read_ppt(path)
    groups, cur = [], None
    for b in doc.blocks:
        if isinstance(b, Rule):
            continue
        if isinstance(b, DPara) and b.kind == "h":
            cur = {"title": "".join(r.text for r in b.runs), "body": []}
            groups.append(cur)
        elif isinstance(b, DPara) and cur is not None:
            cur["body"].append(("".join(r.text for r in b.runs), b.kind == "li"))
    deck = Deck()
    for g in groups:
        sl = Slide(720.0, 540.0)
        t = g["title"].split(":", 1)
        title = t[1].strip() if len(t) == 2 else ""
        sl.title = g["title"]
        if title:
            sh = Shape("rect", 36, 24, 648, 90)
            tb = TextBody(anchor="ctr")
            tb.paras.append(Para([Run(title, 36.0, b=True, color="#1f3864")], algn="c"))
            sh.text, sh.is_title = tb, True
            sl.shapes.append(sh)
        n = sum(1 + len(p) // 60 for p, _ in g["body"])
        size = 24.0 if n <= 8 else 20.0 if n <= 12 else 16.0 if n <= 18 else 12.0
        body = TextBody(anchor="t")
        for text, bullet in g["body"]:
            p = Para([Run(text, size)], after=size * 0.4)
            if bullet:
                p.bullet, p.marl, p.indent = ("char", "•"), 24.0, -24.0
            body.paras.append(p)
        if g["body"]:
            sh = Shape("rect", 48, 130 if title else 40, 624, 370 if title else 460)
            sh.text = body
            sl.shapes.append(sh)
        deck.slides.append(sl)
    if not deck.slides:
        from .media import MediaError
        raise MediaError("No slides with text were found in this presentation.")
    return deck
