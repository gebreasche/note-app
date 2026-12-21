"""Excel / OpenDocument style number formats: "#,##0.00", "0%", "$#,##0;[Red]-$#,##0", "dd/mm/yyyy", "h:mm AM/PM",
"[h]:mm", "0.00E+00", "# ?/?" and the text/General forms.  format_value(value, code) -> (text, colour or "")."""
import datetime as dt
import math
import re

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
COLOURS = {"black": "#000000", "blue": "#0000ff", "cyan": "#00ffff", "green": "#008000", "magenta": "#ff00ff", "red": "#ff0000",
           "white": "#ffffff", "yellow": "#ffff00"}
EPOCH = dt.datetime(1899, 12, 30)

TOKEN = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]|[eE][+-]|AM/PM|am/pm|A/P|a/p|y+|m+|d+|h+|s+|0|#|\?|\.|,|%|/|.', re.S)


def split_sections(code):
    out, cur, q, i = [], "", False, 0
    while i < len(code):
        c = code[i]
        if c == "\\" and i + 1 < len(code):
            cur += code[i:i + 2]
            i += 2
            continue
        if c == '"':
            q = not q
        if c == ";" and not q:
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    out.append(cur)
    return out


def from_serial(v, mode1904=False):
    base = dt.datetime(1904, 1, 1) if mode1904 else EPOCH
    try:
        return base + dt.timedelta(days=float(v))
    except (OverflowError, ValueError):
        return None


def is_date_code(code):
    c = re.sub(r'"[^"]*"|\\.|_.|\*.', "", code)
    c = re.sub(r"\[(?!h|m|s)[^\]]*\]", "", c, flags=re.I)
    return bool(re.search(r"[ymdhs]", c, re.I)) and not re.fullmatch(r"\s*general\s*", c, re.I)


def general(v):
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    if v != v or v in (math.inf, -math.inf):
        return str(v)
    if v == int(v) and abs(v) < 1e11:
        return str(int(v))
    s = f"{v:.10g}"
    if "e" in s:
        m, e = s.split("e")
        s = f"{m}E{'+' if int(e) >= 0 else '-'}{abs(int(e)):02d}"
    return s


def _choose(code, v):
    """The section that applies to number v, and whether the sign is already shown by the section."""
    secs = split_sections(code)
    conds = []
    for s in secs:
        m = re.search(r"\[\s*(<=|>=|<>|<|>|=)\s*(-?[\d.]+)\s*\]", s)
        conds.append((m.group(1), float(m.group(2))) if m else None)

    def ok(c):
        op, x = c
        return {"<": v < x, ">": v > x, "=": v == x, "<=": v <= x, ">=": v >= x, "<>": v != x}[op]
    if any(conds):
        for s, c in zip(secs, conds):
            if c and ok(c):
                return s, False
        if len(secs) >= 3 and not conds[2]:
            return secs[2], False
        return secs[-1], False
    if len(secs) == 1:
        return secs[0], False
    if v < 0 and len(secs) >= 2:
        return secs[1], True
    if v == 0 and len(secs) >= 3:
        return secs[2], False
    return secs[0], False


def _colour(sec):
    m = re.search(r"\[(" + "|".join(COLOURS) + r")\]", sec, re.I)
    return COLOURS[m.group(1).lower()] if m else ""


def _group(digits):
    out = ""
    while len(digits) > 3:
        out = "," + digits[-3:] + out
        digits = digits[:-3]
    return digits + out


def _number(v, sec, signed_by_section):
    toks = [t for t in TOKEN.findall(sec) if not (t.startswith("[") and not re.match(r"\[(h+|m+|s+)\]", t, re.I))]
    pct = sum(1 for t in toks if t == "%")
    x = abs(v) * (100 ** pct) if pct else abs(v)
    # fraction?
    if "/" in toks and any(t in "0#?" for t in toks):
        return _fraction(v, toks, signed_by_section)
    expo = next((t for t in toks if t in ("E+", "E-", "e+", "e-")), None)
    # integer / decimal parts
    seen_dot = False
    int_ph, dec_ph = [], []
    thousands = False
    scale = 0
    last_digit_idx = max((k for k, t in enumerate(toks) if t in ("0", "#", "?")), default=-1)
    for k, t in enumerate(toks):
        if expo and t == expo:
            break                                                # the digits after E+ are the exponent's
        if t in ("0", "#", "?"):
            (dec_ph if seen_dot else int_ph).append(t)
        elif t == ".":
            seen_dot = True
        elif t == "," and int_ph and k > last_digit_idx:
            scale += 1                                           # a comma after the last digit divides by 1000
        elif t == "," and int_ph and not seen_dot and any(u in "0#?" for u in toks[k + 1:]):
            thousands = True
    x = x / (1000 ** scale)
    if expo:
        ndec = len(dec_ph)
        e = 0 if x == 0 else int(math.floor(math.log10(x)))
        mant = x / (10 ** e) if x else 0
        mant_s = f"{mant:.{ndec}f}"
        if float(mant_s) >= 10:
            mant, e = mant / 10, e + 1
            mant_s = f"{mant:.{ndec}f}"
        ei = toks.index(expo)
        ed = sum(1 for t in toks[ei + 1:] if t == "0")
        es = ("+" if e >= 0 else "-") if expo[1] == "+" or e < 0 else ""
        body = mant_s + "E" + es + f"{abs(e):0{max(ed, 1)}d}"
        return _wrap_literals(toks, body, v, signed_by_section, skip_digits=True)
    ndec = len(dec_ph)
    s = f"{x + 1e-12 * x:.{ndec}f}" if ndec < 12 else f"{x:.{ndec}f}"
    ip, _, dp = s.partition(".")
    # the minimum digits come from the 0s, spaces from the ?s
    zeros = sum(1 for t in int_ph if t == "0")
    qs = sum(1 for t in int_ph if t == "?")
    ip = ip.lstrip("0")
    ip = ip.rjust(zeros, "0")
    if qs and len(ip) < zeros + qs:
        ip = ip.rjust(zeros + qs, " ")
    if thousands:
        ip = _group(ip) if ip.strip() else ip
    # trailing decimal placeholders: # drops zeros, ? pads with space
    d = list(dp)
    for k in range(len(dec_ph) - 1, -1, -1):
        if dec_ph[k] == "#" and k < len(d) and d[k] == "0" and all(c == "0" for c in d[k:]):
            d = d[:k]
        elif dec_ph[k] == "?" and k < len(d) and d[k] == "0" and all(c in "0 " for c in d[k:]):
            d[k] = " "
    dp = "".join(d)
    body = ip + ("." + dp if dp.strip() or (dec_ph and any(t == "0" for t in dec_ph)) else "")
    if not ip.strip() and not dec_ph:
        body = ""
    return _wrap_literals(toks, body, v, signed_by_section)


def _wrap_literals(toks, body, v, signed_by_section, skip_digits=False):
    """Put the formatted digits where the first digit placeholder is, with the literals around them."""
    out, placed, in_num = [], False, False
    for t in toks:
        if t in ("0", "#", "?", ".", ",") or (skip_digits and t in ("E+", "E-", "e+", "e-")):
            if not placed:
                out.append(body)
                placed = True
            continue
        if t == "%":
            out.append("%")
        elif t.startswith('"'):
            out.append(t[1:-1])
        elif t.startswith("\\"):
            out.append(t[1:])
        elif t.startswith("_"):
            out.append(" ")
        elif t.startswith("*"):
            pass
        elif t == "/":
            out.append("/")
        elif re.fullmatch(r"[Ee][+-]", t):
            out.append(t)
        else:
            out.append(t)
    if not placed:
        out.append(body)
    s = "".join(out)
    if v < 0 and not signed_by_section and float(body.replace(",", "").replace("E", "e").replace(" ", "") or 0) != 0:
        s = "-" + s
    return s


def _fraction(v, toks, signed_by_section):
    from fractions import Fraction
    slash = toks.index("/")
    den_ph = sum(1 for t in toks[slash + 1:] if t in "0#?")
    num_ph = [t for t in toks[:slash] if t in "0#?"]
    x = abs(v)
    whole = int(x)
    frac = x - whole
    maxd = 10 ** max(1, den_ph) - 1
    f = Fraction(frac).limit_denominator(maxd)
    with_whole = any(t == " " for t in toks[:slash]) or "?" in toks[:1]
    sign = "-" if v < 0 and not signed_by_section else ""
    if with_whole or whole:
        if f == 0:
            return sign + str(whole)
        if f == 1:
            return sign + str(whole + 1)
        return sign + (f"{whole} " if whole else "") + f"{f.numerator}/{f.denominator}"
    n = Fraction(x).limit_denominator(maxd)
    return sign + f"{n.numerator}/{n.denominator}"


def _date(v, sec, mode1904):
    d = from_serial(v, mode1904)
    if d is None:
        return "#####"
    toks = [t for t in TOKEN.findall(sec) if not (t.startswith("[") and not re.match(r"\[(h+|m+|s+)\]", t, re.I))]
    ampm = any(re.fullmatch(r"AM/PM|am/pm|A/P|a/p", t) for t in toks)
    total_days = float(v)
    out = []
    for k, t in enumerate(toks):
        tl = t.lower()
        if t.startswith('"'):
            out.append(t[1:-1])
        elif t.startswith("\\"):
            out.append(t[1:])
        elif t.startswith("_"):
            out.append(" ")
        elif t.startswith("*"):
            pass
        elif re.fullmatch(r"y+", tl):
            out.append(f"{d.year:04d}" if len(t) > 2 else f"{d.year % 100:02d}")
        elif re.fullmatch(r"d+", tl):
            n = len(t)
            out.append(str(d.day) if n == 1 else f"{d.day:02d}" if n == 2 else DAYS[d.weekday()][:3] if n == 3 else DAYS[d.weekday()])
        elif re.fullmatch(r"m+", tl):
            # m after h or before s is minutes; otherwise month
            prev = next((u for u in reversed(toks[:k]) if re.fullmatch(r"[hHsS]+|\[[hH]+\]", u)), None)
            nxt = next((u for u in toks[k + 1:] if re.fullmatch(r"[hHsdmy]+|[hHsS]+", u)), None)
            minute = (prev is not None and prev.lower().strip("[]").startswith("h") and not any(
                re.fullmatch(r"[dDyY]+", u) for u in toks[toks.index(prev):k])) or (nxt is not None and nxt.lower().startswith("s"))
            n = len(t)
            if minute:
                out.append(f"{d.minute:02d}" if n >= 2 else str(d.minute))
            else:
                out.append(str(d.month) if n == 1 else f"{d.month:02d}" if n == 2 else MONTHS[d.month - 1][:3] if n == 3 else
                           MONTHS[d.month - 1] if n == 4 else MONTHS[d.month - 1][0])
        elif re.fullmatch(r"\[h+\]", tl):
            out.append(str(int(total_days * 24)))
        elif re.fullmatch(r"\[m+\]", tl):
            out.append(str(int(total_days * 1440)))
        elif re.fullmatch(r"\[s+\]", tl):
            out.append(str(int(round(total_days * 86400))))
        elif re.fullmatch(r"h+", tl):
            h = d.hour
            if ampm:
                h = h % 12 or 12
            out.append(str(h) if len(t) == 1 else f"{h:02d}")
        elif re.fullmatch(r"s+", tl):
            out.append(f"{d.second:02d}" if len(t) >= 2 else str(d.second))
        elif re.fullmatch(r"AM/PM|am/pm", t):
            out.append(("AM" if d.hour < 12 else "PM") if t == "AM/PM" else ("am" if d.hour < 12 else "pm"))
        elif t in ("A/P", "a/p"):
            out.append(("A" if d.hour < 12 else "P") if t == "A/P" else ("a" if d.hour < 12 else "p"))
        elif t == ".0" or (t == "." and k + 1 < len(toks) and toks[k + 1] == "0"):
            out.append(".")
        elif t == "0" and k > 0 and toks[k - 1] == "." and any(re.fullmatch(r"s+", u.lower()) for u in toks[:k]):
            out.append(str(int(d.microsecond / 100000)))
        else:
            out.append(t)
    return "".join(out)


def format_value(v, code="General", mode1904=False):
    """-> (text, colour).  v: number, bool, str, datetime/date/time or None."""
    if v is None:
        return "", ""
    code = code or "General"
    if isinstance(v, bool):
        return ("TRUE" if v else "FALSE"), ""
    if isinstance(v, dt.datetime):
        v = (v - EPOCH).total_seconds() / 86400 if not mode1904 else (v - dt.datetime(1904, 1, 1)).total_seconds() / 86400
        if not is_date_code(code):
            code = "yyyy-mm-dd hh:mm:ss" if v % 1 else "yyyy-mm-dd"
    elif isinstance(v, dt.date):
        v = (dt.datetime(v.year, v.month, v.day) - EPOCH).days
        if not is_date_code(code):
            code = "yyyy-mm-dd"
    elif isinstance(v, dt.time):
        v = (v.hour * 3600 + v.minute * 60 + v.second) / 86400
        if not is_date_code(code):
            code = "hh:mm:ss"
    elif isinstance(v, dt.timedelta):
        v = v.total_seconds() / 86400
        if not is_date_code(code):
            code = "[h]:mm:ss"
    if isinstance(v, str):
        secs = split_sections(code)
        sec = secs[3] if len(secs) >= 4 else (secs[0] if "@" in secs[0] else "@")
        if "@" not in sec:
            return v, ""
        out = re.sub(r'"([^"]*)"|\\(.)|@|_.|\*.|\[[^\]]*\]', lambda m: m.group(1) if m.group(1) is not None else
                     m.group(2) if m.group(2) is not None else v if m.group(0) == "@" else " " if m.group(0).startswith("_") else "",
                     sec)
        return out, _colour(sec)
    if not isinstance(v, (int, float)):
        return str(v), ""
    if re.fullmatch(r"\s*general\s*", code, re.I):
        return general(v), ""
    sec, by_section = _choose(code, v)
    colour = _colour(sec)
    if re.fullmatch(r"\s*(\[[^\]]*\])?\s*general\s*", sec, re.I):
        return general(v), colour
    try:
        if is_date_code(sec):
            return _date(abs(v) if by_section else v, sec, mode1904), colour
        return _number(v, sec, by_section), colour
    except Exception:  # noqa: BLE001 - an odd format code: show the plain number
        return general(v), ""
