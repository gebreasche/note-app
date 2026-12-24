"""Builds vidgrab/legacy_geez_tables.py from the ICU rule files of github.com/geezorg/geez-lib (src/main/resources/tables).

Usage: python tools/build_geez_tables.py /path/to/geez-lib/src/main/resources/tables
The rule files describe old (pre-Unicode) Ethiopic font encodings: which characters of the old font make which Ethiopic letter.
Only rules that are plain "letter <- old characters" are kept; a rule with an escape that is not understood is skipped and listed."""
import pprint
import re
import sys
from pathlib import Path

ESC = re.compile(r"\\(d[0-9a-fA-F](?![0-9a-fA-F])|x[0-9a-fA-F]{4}(?![0-9a-fA-F])|x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|0[0-9a-fA-F]{3})")
# the files sometimes write the Windows-1252 characters (curly quotes, š, ƒ …) as \x2018 or \0192: four digits, meaning U+2018, U+0192
CP1252 = {ord(bytes([b]).decode("cp1252")) for b in range(0x80, 0xA0) if b not in (0x81, 0x8D, 0x8F, 0x90, 0x9D)} | {0x2219}


def unquote(tok):
    return tok[1:-1] if len(tok) >= 2 and tok[0] == "'" and tok[-1] == "'" else tok


def tokens(s, variables):
    """A pattern as a list of strings, each string the characters allowed at that position (None when not understood)."""
    out, i, s = [], 0, s.strip()
    while i < len(s):
        c = s[i]
        if c.isspace():
            i += 1
        elif c == "$":
            m = re.match(r"\$[A-Za-z_0-9]+", s[i:])
            if not m or m.group() not in variables:
                return None
            out.append(variables[m.group()])
            i += m.end()
        elif c == "[":
            j = s.index("]", i)
            inner = s[i + 1:j]
            chars = ""
            for part in inner.split():
                t = tokens(part, variables)
                if t is None or any(len(x) != 1 for x in t) and not part.startswith("$"):
                    return None
                chars += "".join(t) if not part.startswith("$") else "".join(t)
            out.append(chars)
            i = j + 1
        elif c == "\\":
            m = ESC.match(s, i)
            if not m:
                return None
            body = m.group(1)
            if body[0] == "d":                                   # \d6 is a typo for \xd6 (the sibling table FeedelGeez has \xd6 there)
                body = "xd" + body[1:]
            if body[0] == "x" and len(body) == 5 and not (int(body[1:], 16) in CP1252 or body[1:3] == "00"):
                body = body[:3]                                  # \x2b1 style: two digits, then an ordinary character
                i += 3
            else:
                i += m.end() - i
            out.append(chr(int(body[1:], 16) if body[0] != "0" else int(body, 16)))
        elif c == "'":
            j = s.index("'", i + 1)
            out.extend(s[i + 1:j])
            i = j + 1
        elif c in "(){}|*+?^&" or c == ":":
            if c == "?" or c == ":":
                out.append(c)
                i += 1
            else:
                return None
        else:
            out.append(c)
            i += 1
    return out


def parse(path):
    variables, rules, skipped = {}, [], []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip() if "'#'" not in raw else raw.strip()
        if not line or line.startswith("::"):
            continue
        m = re.match(r"(\$[A-Za-z_0-9]+)\s*=\s*(.*?)\s*;\s*$", line)
        if m:
            t = tokens(m.group(2), variables)
            if t is None:
                skipped.append(raw.strip())
            else:
                variables[m.group(1)] = "".join(t)
            continue
        m = re.match(r"(.*?)\s*(←|↔)\s*(.*?)\s*;\s*$", line)
        if not m:
            skipped.append(raw.strip())
            continue
        target, src = unquote(m.group(1).strip()), m.group(3)
        t = tokens(src, variables)
        if t is None or not t:
            skipped.append(raw.strip())
            continue
        rules.append((target, t))
    return rules, skipped


SALIS, HAMIS = "=>", "?@"


def patch(out):
    """Corrections and additions that the rule files need, each found by comparing a table with its sibling tables / the other
    rows of the same table. `out` maps table name -> list of (text, tokens)."""
    log = []
    # 1. a mono table lacks letters its bidirectional twin has
    for m in ("mono/PowerGeez", "mono/VisualGeez", "mono/FeedelGeezNewA", "mono/GeezType", "mono/GeezTypeNet"):
        b = m.replace("mono/", "bidi/")
        have = {o for o, _t in out[m]}
        add = [(o, t) for o, t in out[b] if o and o not in have]
        out[m] = out[m][:-1] + add + out[m][-1:] if out[m] and out[m][-1][0] == "" else out[m] + add
        log += [f"{m}: added {o} from {b}" for o, _t in add]
    # 2. Power Ge'ez: the second glyph of the ፀ row (\xed) is ፃ; ፂ is that glyph plus the "salis" mark. The file had the bare glyph as ፂ.
    pg = out["mono/PowerGeez"]
    for k, (o, t) in enumerate(pg):
        if o == "\u1342" and len(t) == 1 and t[0] == "\xed":          # ፂ <- bare \xed
            pg[k] = ("\u1343", t)                                      # becomes ፃ
            first_bare = min(j for j, (o2, t2) in enumerate(pg) if o2 == "\u1343" and t2 == t)
            pg.insert(first_bare, ("\u1342", [t[0], SALIS]))
            log.append("mono/PowerGeez: bare \\xed is ፃ (not ፂ); ፂ = \\xed + salis mark")
            break
    # 3. Agafari: "ጽ <- \xe8 + salis" repeats ጽ; its siblings (ሲ <- W + salis) show it is ጺ on the first glyph \xe7
    ag = out["mono/NCICAgafari"]
    for k, (o, t) in enumerate(ag):
        if o == "\u133d" and len(t) == 2 and t[0] == "\xe8" and t[1] != "\xe9":
            ag[k] = ("\u133a", ["\xe7", t[1]])
            log.append("mono/NCICAgafari: ጽ <- \\xe8+salis corrected to ጺ <- \\xe7+salis")
    # 4. Feedel Geez: three rules carry the wrong letter, two letters have no rule. Each is fixed by the pattern of the neighbouring rows
    #    (ዘ ዙ ዚ ዛ ዜ ዝ ዞ is z + marks, so ዠ-row ዤ = e + hamis; ኵ is the labial + kaib mark as in FeedelGeezNewA; ኬ and ፔ are k/p + hamis).
    fg = out["mono/FeedelGeez"]
    hamis = next(t[1] for o, t in fg if o == "\u12dc" and len(t) == 2 and t[0] == "z")
    for k, (o, t) in enumerate(fg):
        if o == "\u12b3" and len(t) == 2 and t[0] == "k":
            fg[k] = ("\u12b5", t)
            log.append("mono/FeedelGeez: ኳ <- k+diqala_kaib corrected to ኵ")
        elif o == "\u12dc" and len(t) == 2 and t[0] == "e":
            fg[k] = ("\u12e4", t)
            log.append("mono/FeedelGeez: ዜ <- e+hamis corrected to ዤ")
    for letter, base in (("\u12ac", "k"), ("\u1354", "p")):
        i = next(j for j, (o, t) in enumerate(fg) if len(t) == 2 and t[0] == base and o != "")
        fg.insert(i, (letter, [base, hamis]))
        log.append(f"mono/FeedelGeez: added {letter} <- {base}+hamis")
    # 5. Feedel Geezigna: ዓ <- \xbc + salis / hamis should be ዒ / ዔ (every other row maps these mark sets to the 3rd / 5th form)
    gz = out["mono/FeedelGeezigna"]
    for k, (o, t) in enumerate(gz):
        if o == "\u12d3" and len(t) == 2 and t[0] == "\xbc":
            letter = "\u12d2" if ">" in t[1] else "\u12d4" if "?" in t[1] else None
            if letter:
                gz[k] = (letter, t)
                log.append(f"mono/FeedelGeezigna: ዓ <- \\xbc+marks corrected to {letter}")
    # 6. GeezFont: seven rules all say ኸ although the marks differ; the marks are the same ones every other row uses for the
    #    7 forms ኹ ኺ ኼ and the labial forms ዀ ዂ ዄ ዅ
    gf = out["mono/GeezFont"]
    by_mark = {"<": "\u12b9", ">": "\u12ba", "_": "\u12bc", "\xee": "\u12c5", "\xec": "\u12c2", "\xb9": "\u12c4", "\xe1": "\u12c0"}
    for k, (o, t) in enumerate(gf):
        if o == "\u12b8" and len(t) == 2 and t[0] == "X":
            hit = next((v for m, v in by_mark.items() if m in t[1]), None)
            if hit:
                gf[k] = (hit, t)
    log.append("mono/GeezFont: the 7 rules for X + marks said ኸ; now ኹ ኺ ኼ ዀ ዂ ዄ ዅ")
    return log


def main(root):
    root = Path(root)
    out, report = {}, []
    for sub in ("monodirectional", "bidirectional"):
        for f in sorted((root / sub).glob("*.txt")):
            rules, skipped = parse(f)
            out[f"{sub[:4]}/{f.stem}"] = rules
            report.append(f"{sub}/{f.name}: {len(rules)} rules, {len(skipped)} skipped")
            report.extend("    skipped: " + s for s in skipped)
    report.extend("patch: " + ln for ln in patch(out))
    dest = Path(__file__).resolve().parent.parent / "vidgrab" / "legacy_geez_tables.py"
    head = ('"""Old Ethiopic font encodings (Power Ge\'ez, Feedel, Brana, Visual Ge\'ez, GeezType, Agafari, Samawerfa …) as letter rules.\n\n'
            "Generated by tools/build_geez_tables.py from the rule files of github.com/geezorg/geez-lib (the conversion tables of the\n"
            'DocxConverter project, which took them from the LibEth library). Each rule is (Unicode text, [allowed characters per position]); the first rule that matches wins."""\n\n')
    dest.write_text(head + "TABLES = " + pprint.pformat(out, width=140, compact=True) + "\n", encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main(sys.argv[1])
