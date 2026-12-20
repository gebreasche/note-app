"""Text written in an old, non-Unicode font.

Before Unicode, Amharic (and other scripts) were typed with fonts such as Power Geez or Visual Geez. The file then stores
ordinary Latin letters and punctuation (``68! *9: ;!!<``) and the font draws them as Amharic. Anything that reads the text
(copy, search, read aloud, converting) gets those marks instead of Amharic. Old print-ready files also often hold the same
line several times on top of each other (a fake bold).

This module recognises such text and removes the repeats. Turning it into real Amharic is done by reading the page picture
with the Amharic recogniser (see ocr.py): the picture is right even when the text underneath is not."""
import re

ETHIOPIC = re.compile(r"[\u1200-\u139f\u2d80-\u2ddf\uab00-\uab2f]")
L = r"[^\W\d_]"                                      # any letter, any script
CLEAN_WORD = re.compile(rf"^[(\[“‘\"']?{L}+(?:[.'’\-]{L}+)*[.'’]?[)\]”’\"'.,;:!?]*$")
NUMBER = re.compile(r"^[(\[]?[$€£¥]?\d+(?:[.,/:\-–]\d+)*(?:st|nd|rd|th|s|%)?[)\].,;:/]*$")
ADDRESS = re.compile(r"^(?:https?://\S+|\S+@\S+\.\S+)$", re.I)
NEUTRAL_CHARS = set(".…_-–—=*·•○●▪■□~|/\\")
NEUTRAL_SINGLE = set("•·●○◦▪■□–—-|/\\*+=<>~§¶©®™°%&#@:;,.!?()[]{}\"'“”‘’…")

MIN_ODD = 8                  # a page needs at least this many odd words, and
PAGE_RATIO = 0.20            # this share of all its words, to count as old-font text
SENTENCE_RATIO = 0.40


def odd_counts(text):
    """(odd words, all counted words) of a text. Ordinary words, numbers, web addresses and rules ('.....', '-----') are
    fine; words made of letters mixed with symbols (``*9:``, ``;!!<``, ``=HI;``) are the mark of an old font."""
    odd = total = 0
    for tok in text.split():
        if ADDRESS.match(tok) or NUMBER.match(tok) or ETHIOPIC.search(tok):     # real Amharic is fine
            total += 1
            continue
        if len(tok) == 1 and tok in NEUTRAL_SINGLE:
            continue
        if set(tok) <= NEUTRAL_CHARS:
            continue
        total += 1
        if not CLEAN_WORD.match(tok):
            odd += 1
    return odd, total


def text_garbled(text, min_odd=MIN_ODD, ratio=PAGE_RATIO):
    odd, total = odd_counts(text)
    return odd >= min_odd and total > 0 and odd / total >= ratio


def sentence_garbled(text):
    """For one spoken sentence: mostly old-font marks, not worth sending to a voice."""
    odd, total = odd_counts(text)
    return total >= 2 and odd >= 2 and odd / total >= SENTENCE_RATIO


def page_garbled(page):
    try:
        return text_garbled(page.get_text("text"))
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ the same line printed several times
def dedupe_words(words, overlap=0.5):
    """Drop words that repeat another word of the same text at (nearly) the same place - a fake bold made by printing a
    line again and again. `words` are (x0, y0, x1, y1, text, ...) in reading order; the first copy is kept."""
    seen = {}
    out = []
    for w in words:
        x0, y0, x1, y1, t = w[0], w[1], w[2], w[3], w[4]
        area = max(1e-6, (x1 - x0) * (y1 - y0))
        dup = False
        for (a0, b0, a1, b1) in seen.get(t, ()):
            iw = min(x1, a1) - max(x0, a0)
            ih = min(y1, b1) - max(y0, b0)
            if iw > 0 and ih > 0:
                inter = iw * ih
                union = area + (a1 - a0) * (b1 - b0) - inter
                if inter / max(1e-6, union) >= overlap:
                    dup = True
                    break
        if dup:
            continue
        seen.setdefault(t, []).append((x0, y0, x1, y1))
        out.append(w)
    return out


# ------------------------------------------------------------------ a whole document
def _base(name):
    return re.sub(r"^[A-Z]{6}\+", "", name or "")


def unembedded_fonts(doc, pages):
    """Names of fonts the given pages use that the file does not carry (a viewer then draws them with another font)."""
    out = set()
    for i in pages:
        try:
            for f in doc.load_page(i).get_fonts(full=False):
                if len(f) > 3 and f[1] == "n/a" and f[3]:
                    out.add(_base(f[3]))
        except Exception:  # noqa: BLE001
            continue
    return sorted(out)


def garbled_pages(doc, sample=None):
    """Indexes of the pages whose text layer is old-font text. `sample` = look at that many evenly spread pages only."""
    n = doc.page_count
    idx = range(n)
    if sample and n > sample:
        idx = sorted({round(i * (n - 1) / max(1, sample - 1)) for i in range(sample)})
    out = []
    for i in idx:
        try:
            if page_garbled(doc.load_page(i)):
                out.append(i)
        except Exception:  # noqa: BLE001
            continue
    return out


def diagnose(doc, sample=12):
    """{'garbled': share of the looked-at pages (0-1), 'pages': [..], 'fonts': [...]}: what the Reader needs for its notice."""
    n = doc.page_count
    if n == 0:
        return {"garbled": 0.0, "pages": [], "fonts": []}
    idx = list(range(n)) if n <= sample else sorted({round(i * (n - 1) / max(1, sample - 1)) for i in range(sample)})
    bad = []
    for i in idx:
        try:
            if page_garbled(doc.load_page(i)):
                bad.append(i)
        except Exception:  # noqa: BLE001
            continue
    return {"garbled": len(bad) / len(idx), "pages": bad, "fonts": unembedded_fonts(doc, bad) if bad else []}
