"""Compare two documents (any format VidGrab can read): which paragraphs and words were added, removed or changed."""
import html as _html
import re
from difflib import SequenceMatcher

from .docmodel import Image, Para, Rule, Table, text_of

TOKEN = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)
PAIR_MIN = 0.45          # two paragraphs this similar count as "changed", not "removed + added"


def items_of(doc):
    """-> [(text, label)] one entry per paragraph / table row, in reading order."""
    out = []
    for b in doc.blocks:
        if isinstance(b, Para):
            t = b.text if hasattr(b, "text") else text_of(b)
            if t.strip():
                lab = {"h": f"Heading {b.level}", "li": "List item", "quote": "Quote", "code": "Code"}.get(b.kind, "")
                out.append((t.strip(), lab))
        elif isinstance(b, Table):
            for row in b.rows:
                t = " | ".join(c.text.strip() for c in row)
                if t.strip(" |"):
                    out.append((t, "Table row"))
        elif isinstance(b, (Image, Rule)):
            continue
    return out


def _key(text, ignore_case, ignore_space):
    if ignore_space:
        text = re.sub(r"\s+", " ", text).strip()
    return text.lower() if ignore_case else text


def word_diff(a, b, ignore_case=False):
    """-> [(op, text)] with op in equal | delete | insert, at word level."""
    ta, tb = TOKEN.findall(a), TOKEN.findall(b)
    ka = [t.lower() for t in ta] if ignore_case else ta
    kb = [t.lower() for t in tb] if ignore_case else tb
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(("equal", "".join(tb[j1:j2])))
        else:
            if i2 > i1:
                out.append(("delete", "".join(ta[i1:i2])))
            if j2 > j1:
                out.append(("insert", "".join(tb[j1:j2])))
    return out


def compare(doc_a, doc_b, ignore_case=False, ignore_space=True, progress=None):
    """-> {"changes": [...], "stats": {...}}.  Each change: {op, a, b, label_a, label_b, words}."""
    A, B = items_of(doc_a), items_of(doc_b)
    ka = [_key(t, ignore_case, ignore_space) for t, _ in A]
    kb = [_key(t, ignore_case, ignore_space) for t, _ in B]
    sm = SequenceMatcher(None, ka, kb, autojunk=len(ka) + len(kb) > 6000)
    changes = []
    ops = sm.get_opcodes()
    for n, (op, i1, i2, j1, j2) in enumerate(ops):
        if progress and n % 20 == 0:
            progress(n / max(1, len(ops)), "Comparing…")
        if op == "equal":
            for k in range(i2 - i1):
                (ta, la), (tb, lb) = A[i1 + k], B[j1 + k]
                ch = {"op": "equal", "a": ta, "b": tb, "label_a": la, "label_b": lb, "words": []}
                if la != lb:
                    ch["op"], ch["note"] = "format", f"{la or 'Paragraph'} → {lb or 'Paragraph'}"
                changes.append(ch)
            continue
        left, right = list(range(i1, i2)), list(range(j1, j2))
        # pair up similar paragraphs inside the changed stretch, in order
        pi = 0
        for j in right:
            best, bi = 0.0, None
            for x in range(pi, len(left)):
                r = SequenceMatcher(None, ka[left[x]], kb[j], autojunk=False).quick_ratio()
                if r > best:
                    best, bi = r, x
                if r > 0.98:
                    break
            if bi is not None and best >= PAIR_MIN and SequenceMatcher(None, ka[left[bi]], kb[j], autojunk=False).ratio() >= PAIR_MIN:
                for x in range(pi, bi):
                    changes.append(_one("delete", A[left[x]], None))
                (ta, la), (tb, lb) = A[left[bi]], B[j]
                changes.append({"op": "replace", "a": ta, "b": tb, "label_a": la, "label_b": lb,
                                "words": word_diff(ta, tb, ignore_case)})
                pi = bi + 1
            else:
                changes.append(_one("insert", None, B[j]))
        for x in range(pi, len(left)):
            changes.append(_one("delete", A[left[x]], None))
    st = {k: sum(1 for c in changes if c["op"] == k) for k in ("equal", "insert", "delete", "replace", "format")}
    total = max(1, len(A), len(B))
    st["same_pct"] = round(100.0 * (st["equal"] + st["format"]) / total, 1)
    st["a_paras"], st["b_paras"] = len(A), len(B)
    st["identical"] = st["insert"] == st["delete"] == st["replace"] == st["format"] == 0
    return {"changes": changes, "stats": st}


def _one(op, a, b):
    return {"op": op, "a": a[0] if a else "", "b": b[0] if b else "", "label_a": a[1] if a else "", "label_b": b[1] if b else "",
            "words": []}


def summary(stats):
    if stats["identical"]:
        return "The two files have the same text."
    parts = []
    for k, word in (("replace", "changed"), ("insert", "added"), ("delete", "removed"), ("format", "restyled")):
        if stats[k]:
            parts.append(f"{stats[k]} {word}")
    return f"{', '.join(parts)} paragraph{'s' if sum(stats[k] for k in ('replace', 'insert', 'delete', 'format')) != 1 else ''} · " \
           f"{stats['same_pct']}% the same"


CSS = ("body{font-family:Segoe UI,Arial,sans-serif;font-size:13px;color:#1b1f1d;background:#fff;margin:0}"
       "table{border-collapse:collapse;width:100%}td{vertical-align:top;padding:6px 10px;border-bottom:1px solid #e3e7e5;width:50%}"
       ".del{background:#ffd7d5;text-decoration:line-through;color:#8a1c14}.ins{background:#c9f0d0;color:#0f5a22}"
       ".gone{background:#fff0ef}.new{background:#eefaf0}.chg{background:#fffbe6}.lab{color:#6b7570;font-size:11px}"
       ".skip{color:#6b7570;text-align:center;font-style:italic;padding:4px}h2{font-size:15px;margin:10px}")


def to_html(result, name_a="A", name_b="B", only_changes=True, context=1, full=True):
    ch = result["changes"]
    show = [True] * len(ch)
    if only_changes:
        show = [False] * len(ch)
        for i, c in enumerate(ch):
            if c["op"] not in ("equal",):
                for k in range(max(0, i - context), min(len(ch), i + context + 1)):
                    show[k] = True
    rows, hidden = [], 0
    e = _html.escape
    for c, vis in zip(ch, show):
        if not vis:
            hidden += 1
            continue
        if hidden:
            rows.append(f'<tr><td colspan="2" class="skip">… {hidden} unchanged paragraph{"s" if hidden != 1 else ""} …</td></tr>')
            hidden = 0
        op = c["op"]
        la = f'<div class="lab">{e(c["label_a"])}</div>' if c["label_a"] else ""
        lb = f'<div class="lab">{e(c["label_b"])}</div>' if c["label_b"] else ""
        if op in ("equal", "format"):
            note = f'<div class="lab">{e(c.get("note", ""))}</div>' if op == "format" else ""
            cls = ' class="chg"' if op == "format" else ""
            rows.append(f"<tr><td{cls}>{la}{e(c['a'])}</td><td{cls}>{lb}{e(c['b'])}{note}</td></tr>")
        elif op == "delete":
            rows.append(f'<tr><td class="gone">{la}<span class="del">{e(c["a"])}</span></td><td></td></tr>')
        elif op == "insert":
            rows.append(f'<tr><td></td><td class="new">{lb}<span class="ins">{e(c["b"])}</span></td></tr>')
        else:
            left = "".join(f'<span class="del">{e(t)}</span>' if o == "delete" else (e(t) if o == "equal" else "")
                           for o, t in c["words"])
            right = "".join(f'<span class="ins">{e(t)}</span>' if o == "insert" else (e(t) if o == "equal" else "")
                            for o, t in c["words"])
            rows.append(f'<tr><td class="chg">{la}{left}</td><td class="chg">{lb}{right}</td></tr>')
    if hidden:
        rows.append(f'<tr><td colspan="2" class="skip">… {hidden} unchanged paragraph{"s" if hidden != 1 else ""} …</td></tr>')
    head = f"<tr><td><b>{e(name_a)}</b></td><td><b>{e(name_b)}</b></td></tr>"
    body = f"<h2>{e(summary(result['stats']))}</h2><table>{head}{''.join(rows)}</table>"
    if not full:
        return f"<style>{CSS}</style>{body}"
    return f'<!doctype html><html><head><meta charset="utf-8"><title>Comparison</title><style>{CSS}</style></head><body>{body}</body></html>'
