"""Word 97-2003 (.doc) read with its formatting: fonts, sizes, bold/italic/underline, colours, alignment, indents, spacing,
styles and headings, bullet and numbered lists, tables, footnotes, pictures (PNG/JPEG), links and the page size and margins.

The file is an OLE container; text sits in pieces, and formatting in "FKP" pages that say which sprm (property change
instructions) apply to which stretch of text.  Anything this reader cannot follow raises, and the plain-text reader
(docread_legacy.read_doc) takes over."""
import bisect
import re
import struct

from .docmodel import Cell, Doc, Image, Para, Rule, Run, Table, make_image
from .media import MediaError

ICO = {1: "#000000", 2: "#0000ff", 3: "#00ffff", 4: "#00ff00", 5: "#ff00ff", 6: "#ff0000", 7: "#ffff00", 8: "#ffffff",
       9: "#000080", 10: "#008080", 11: "#008000", 12: "#800080", 13: "#800000", 14: "#808000", 15: "#808080", 16: "#c0c0c0"}
SPRA = {0: 1, 1: 1, 2: 2, 3: 4, 4: 2, 5: 2, 7: 3}


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def i16(b, o):
    return struct.unpack_from("<h", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def sprms(buf):
    """-> [(opcode, operand bytes)] of a grpprl."""
    out, i, n = [], 0, len(buf)
    while i + 2 <= n:
        op = u16(buf, i)
        spra = op >> 13
        if spra == 6:
            if op == 0xD608:
                if i + 4 > n:
                    break
                size = u16(buf, i + 2) + 1
                data = buf[i + 2:i + 2 + size]
                i += 2 + size
            else:
                if i + 3 > n:
                    break
                size = buf[i + 2]
                if size == 255:
                    break
                data = buf[i + 3:i + 3 + size]
                i += 3 + size
        else:
            size = SPRA[spra]
            data = buf[i + 2:i + 2 + size]
            i += 2 + size
        out.append((op, data))
    return out


def toggle(val, base):
    if val == 0x80:
        return base
    if val == 0x81:
        return not base
    return bool(val & 1)


def colour(data):
    if len(data) >= 4 and data[3] != 0xFF:
        return "#%02x%02x%02x" % (data[0], data[1], data[2])
    return ""


class Style:
    def __init__(self):
        self.name, self.base, self.kind, self.sti = "", None, 0, 0
        self.p, self.c = b"", b""
        self.ilfo, self.ilvl = 0, 0


class DocFile:
    def __init__(self, path):
        import olefile
        if not olefile.isOleFile(str(path)):
            raise MediaError("This is not a Word 97-2003 file.")
        ole = olefile.OleFileIO(str(path))
        try:
            self.wd = ole.openstream("WordDocument").read()
            if u16(self.wd, 0) != 0xA5EC:
                raise ValueError("not Word 97+")
            flags = u16(self.wd, 0x0A)
            if flags & 0x0100:
                raise MediaError("This Word file is password-protected.")
            name = "1Table" if flags & 0x0200 else "0Table"
            self.tb = ole.openstream(name).read()
            self.data = ole.openstream("Data").read() if ole.exists("Data") else b""
        finally:
            ole.close()
        wd = self.wd
        self.lid = u16(wd, 6)
        self.ccp = {k: u32(wd, 0x4C + 4 * j) for j, k in enumerate(("text", "ftn", "hdd", "mcr", "atn", "edn", "txbx", "hdrtxbx"), 0)}
        self.ccp["ftn"] = u32(wd, 0x50)
        self.ccp["hdd"] = u32(wd, 0x54)

        def fc(off):
            return u32(wd, off), u32(wd, off + 4)
        self.f_clx = fc(0x1A2)
        self.f_stsh = fc(0xA2)
        self.f_fndref, self.f_fndtxt = fc(0xAA), fc(0xB2)
        self.f_sed = fc(0xCA)
        self.f_chpx, self.f_papx = fc(0xFA), fc(0x102)
        self.f_ffn = fc(0x112)
        self.f_lst, self.f_lfo = fc(0x2E2), fc(0x2EA)
        self._pieces()
        self._text()
        self._fonts()
        self._styles()
        self._lists()
        self.chp = self._fkp(self.f_chpx, "c")
        self.pap = self._fkp(self.f_papx, "p")

    # ------------------------------------------------------------ text
    def _pieces(self):
        off, ln = self.f_clx
        clx = self.tb[off:off + ln]
        i = 0
        while i < len(clx) and clx[i] == 0x01:
            i += 3 + u16(clx, i + 1)
        if i >= len(clx) or clx[i] != 0x02:
            raise ValueError("no piece table")
        lcb = u32(clx, i + 1)
        plc = clx[i + 5:i + 5 + lcb]
        n = (lcb - 4) // 12
        cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
        self.pieces = []                                    # (cp0, cp1, byte offset, width)
        for k in range(n):
            f = u32(plc, (n + 1) * 4 + k * 8 + 2)
            if f & 0x40000000:
                self.pieces.append((cps[k], cps[k + 1], (f & 0x3FFFFFFF) // 2, 1))
            else:
                self.pieces.append((cps[k], cps[k + 1], f, 2))

    def _text(self):
        raw8 = b"".join(self.wd[o:o + (b - a)] for a, b, o, w in self.pieces if w == 1)
        from .docread_legacy import _guess_codepage
        cp = _guess_codepage(raw8, self.lid)
        parts, total = [], 0
        for a, b, o, w in self.pieces:
            if a != total:
                raise ValueError("pieces are not in order")
            n = b - a
            if w == 1:
                parts.append(self.wd[o:o + n].decode(cp, "replace"))
            else:
                units = struct.unpack_from(f"<{n}H", self.wd, o)
                parts.append("".join(map(chr, units)))
            total = b
        self.text = "".join(parts)
        self.by_fc = sorted((o, o + (b - a) * w, a, w) for a, b, o, w in self.pieces)
        self._fcs = [p[0] for p in self.by_fc]

    def cp_runs(self, f0, f1):
        """File offsets [f0, f1) -> [(cp0, cp1)]."""
        out = []
        k = max(0, bisect.bisect_right(self._fcs, f0) - 1)
        while k < len(self.by_fc):
            s, e, cp0, w = self.by_fc[k]
            if s >= f1:
                break
            lo, hi = max(s, f0), min(e, f1)
            if hi > lo:
                out.append((cp0 + (lo - s) // w, cp0 + (hi - s) // w))
            k += 1
        return out

    # ------------------------------------------------------------ fonts, styles
    def _fonts(self):
        self.fonts = []
        off, ln = self.f_ffn
        if not ln:
            return
        t = self.tb[off:off + ln]
        n = u16(t, 0)
        i = 4
        for _ in range(n):
            if i >= len(t):
                break
            size = t[i] + 1
            name = t[i + 40:i + size].decode("utf-16-le", "replace").split("\x00")[0]
            self.fonts.append(name)
            i += size

    def font(self, idx):
        return self.fonts[idx] if 0 <= idx < len(self.fonts) else ""

    def _styles(self):
        off, ln = self.f_stsh
        t = self.tb[off:off + ln]
        cb_stshi = u16(t, 0)
        stshi = t[2:2 + cb_stshi]
        cstd, base_sz = u16(stshi, 0), u16(stshi, 2)
        self.default_font = self.font(u16(stshi, 12)) if len(stshi) >= 14 else ""
        pos = 2 + cb_stshi
        self.styles = []
        for _ in range(cstd):
            if pos + 2 > len(t):
                break
            cb = u16(t, pos)
            pos += 2
            data = t[pos:pos + cb]
            pos += cb
            st = Style()
            self.styles.append(st if cb >= base_sz + 2 else None)
            if cb < base_sz + 2:
                continue
            st.sti = u16(data, 0) & 0xFFF
            w1 = u16(data, 2)
            st.kind, st.base = w1 & 0xF, w1 >> 4
            if st.base == 0xFFF:
                st.base = None
            cupx = u16(data, 4) & 0xF
            cch = u16(data, base_sz)
            st.name = data[base_sz + 2:base_sz + 2 + cch * 2].decode("utf-16-le", "replace")
            p = base_sz + 2 + cch * 2 + 2
            p += p & 1
            upx = []
            for _k in range(cupx):
                if p + 2 > len(data):
                    break
                n = u16(data, p)
                upx.append(data[p + 2:p + 2 + n])
                p += 2 + n
                p += n & 1
            if st.kind == 1:
                if upx:
                    st.p = upx[0][2:]
                if len(upx) > 1:
                    st.c = upx[1]
            elif st.kind == 2 and upx:
                st.c = upx[0]
        self._sp, self._sc = {}, {}

    def heading_level(self, istd):
        st = self.styles[istd] if 0 <= istd < len(self.styles) else None
        seen = 0
        while st is not None and seen < 20:
            n = st.name.lower()
            if 1 <= st.sti <= 9 and st.kind == 1:
                return st.sti
            m = re.match(r"heading (\d)", n)
            if m:
                return int(m.group(1))
            if st.sti == 62 or n == "title":
                return 1
            st = self.styles[st.base] if st.base is not None and st.base < len(self.styles) else None
            seen += 1
        return 0

    def style_p(self, istd, depth=0):
        if istd in self._sp:
            return self._sp[istd]
        st = self.styles[istd] if 0 <= istd < len(self.styles) else None
        if st is None or depth > 20:
            props = self.default_p()
        else:
            props = dict(self.style_p(st.base, depth + 1)) if st.base is not None else self.default_p()
            self.apply_p(props, sprms(st.p))
        self._sp[istd] = props
        return props

    def style_c(self, istd, depth=0):
        key = (istd, "c")
        if key in self._sc:
            return self._sc[key]
        st = self.styles[istd] if 0 <= istd < len(self.styles) else None
        if st is None or depth > 20:
            props = self.default_c()
        else:
            props = dict(self.style_c(st.base, depth + 1)) if st.base is not None else self.default_c()
            self.apply_c(props, sprms(st.c))
        self._sc[key] = props
        return props

    # ------------------------------------------------------------ properties
    def default_p(self):
        return {"jc": 0, "left": 0.0, "right": 0.0, "first": 0.0, "before": 0.0, "after": 0.0, "line": 1.0, "pbb": False,
                "ilfo": 0, "ilvl": 0, "intable": False, "ttp": False}

    def default_c(self):
        return {"b": False, "i": False, "u": False, "s": False, "sup": False, "sub": False, "caps": False, "small": False,
                "size": 10.0, "color": "", "hl": "", "font": self.default_font, "hidden": False, "spec": False, "pic": None}

    def apply_c(self, props, items):
        base = dict(props)
        for op, d in items:
            v = d[0] if d else 0
            if op == 0x0835:
                props["b"] = toggle(v, base["b"])
            elif op == 0x0836:
                props["i"] = toggle(v, base["i"])
            elif op == 0x0837:
                props["s"] = toggle(v, base["s"])
            elif op == 0x083A:
                props["small"] = toggle(v, base["small"])
            elif op == 0x083B:
                props["caps"] = toggle(v, base["caps"])
            elif op == 0x0802:
                props["hidden"] = toggle(v, base["hidden"])
            elif op == 0x0855:
                props["spec"] = bool(v & 1)
            elif op == 0x2A3E:
                props["u"] = v != 0
            elif op == 0x4A43 and len(d) >= 2:
                props["size"] = u16(d, 0) / 2
            elif op == 0x2A42:
                props["color"] = ICO.get(v, "")
            elif op == 0x6870:
                props["color"] = colour(d)
            elif op == 0x2A0C:
                props["hl"] = ICO.get(v, "")
            elif op == 0x2A48:
                props["sup"], props["sub"] = v == 1, v == 2
            elif op == 0x4A4F and len(d) >= 2:
                props["font"] = self.font(u16(d, 0))
            elif op == 0x6A03 and len(d) >= 4:
                props["pic"] = u32(d, 0)
            elif op == 0x4A30 and len(d) >= 2:
                props.update({k: v2 for k, v2 in self.style_c(u16(d, 0)).items() if k not in ("spec", "pic")})
            elif op == 0x0000:
                pass

    def apply_p(self, props, items):
        for op, d in items:
            v = d[0] if d else 0
            if op in (0x2461, 0x2403):
                props["jc"] = v
            elif op in (0x845E, 0x840F) and len(d) >= 2:
                props["left"] = i16(d, 0) / 20
            elif op in (0x845D, 0x840E) and len(d) >= 2:
                props["right"] = i16(d, 0) / 20
            elif op in (0x8460, 0x8411) and len(d) >= 2:
                props["first"] = i16(d, 0) / 20
            elif op == 0xA413 and len(d) >= 2:
                props["before"] = u16(d, 0) / 20
            elif op == 0xA414 and len(d) >= 2:
                props["after"] = u16(d, 0) / 20
            elif op == 0x6412 and len(d) >= 4:
                line, mult = i16(d, 0), u16(d, 2)
                props["line"] = (line / 240) if mult == 1 and line > 0 else 1.0
            elif op == 0x2407:
                props["pbb"] = bool(v)
            elif op == 0x2416:
                props["intable"] = bool(v)
            elif op == 0x2417:
                props["ttp"] = bool(v)
            elif op == 0x460B and len(d) >= 2:
                props["ilfo"] = u16(d, 0)
            elif op == 0x260A:
                props["ilvl"] = v
            elif op == 0x4600 and len(d) >= 2:
                props["istd"] = u16(d, 0)
            elif op == 0xD608 and len(d) >= 5:
                n = d[2]                                    # columns; then n+1 edges in twips
                if len(d) >= 3 + (n + 1) * 2:
                    edges = [i16(d, 3 + 2 * k) for k in range(n + 1)]
                    props["cols"] = [max(0.0, (edges[k + 1] - edges[k]) / 20) for k in range(n)]

    # ------------------------------------------------------------ FKP pages
    def _fkp(self, plc, kind):
        """-> sorted [(cp0, cp1, payload)], payload = grpprl (c) or (istd, grpprl) (p)."""
        off, ln = plc
        if not ln:
            return []
        t = self.tb[off:off + ln]
        n = (ln - 4) // 8
        pns = struct.unpack_from(f"<{n}I", t, (n + 1) * 4)
        out = []
        for pn in pns:
            page = self.wd[pn * 512:(pn + 1) * 512]
            if len(page) < 512:
                continue
            crun = page[511]
            fcs = struct.unpack_from(f"<{crun + 1}I", page, 0)
            for k in range(crun):
                if kind == "c":
                    o = page[(crun + 1) * 4 + k] * 2
                    payload = page[o + 1:o + 1 + page[o]] if o else b""
                else:
                    o = page[(crun + 1) * 4 + k * 13] * 2
                    if not o:
                        payload = (0, b"")
                    else:
                        cb = page[o]
                        if cb == 0:
                            body = page[o + 2:o + 2 + page[o + 1] * 2]
                        else:
                            body = page[o + 1:o + cb * 2]
                        payload = (u16(body, 0) if len(body) >= 2 else 0, body[2:])
                for a, b in self.cp_runs(fcs[k], fcs[k + 1]):
                    out.append((a, b, payload))
        out.sort(key=lambda x: x[0])
        return out

    def chp_for(self, a, b):
        """Character property runs covering [a, b): [(cp0, cp1, grpprl)]."""
        starts = [x[0] for x in self.chp]
        k = max(0, bisect.bisect_right(starts, a) - 1)
        res, cp = [], a
        while cp < b:
            while k < len(self.chp) and self.chp[k][1] <= cp:
                k += 1
            if k < len(self.chp) and self.chp[k][0] <= cp:
                e = min(b, self.chp[k][1])
                res.append((cp, e, self.chp[k][2]))
            else:
                e = min(b, self.chp[k][0]) if k < len(self.chp) else b
                res.append((cp, e, b""))
            cp = e
        return res

    def pap_for(self, cp):
        starts = [x[0] for x in self.pap]
        k = bisect.bisect_right(starts, cp) - 1
        if k >= 0 and self.pap[k][0] <= cp < self.pap[k][1]:
            return self.pap[k][2]
        return (0, b"")

    # ------------------------------------------------------------ lists
    def _lists(self):
        self.lists, self.lfo = {}, []
        off, ln = self.f_lst
        if ln >= 2:
            t = self.tb[off:]                               # the level descriptions follow the list array, outside its size
            n = u16(t, 0)
            lst, i = [], 2
            for _ in range(n):
                lsid, simple = u32(t, i), t[i + 26] & 1
                lst.append((lsid, 1 if simple else 9))
                i += 28
            for lsid, nlv in lst:
                levels = []
                for _ in range(nlv):
                    if i + 28 > len(t):
                        break
                    nfc = t[i + 4]
                    ccb, pcb = t[i + 24], t[i + 25]
                    j = i + 28
                    papx = t[j:j + pcb]
                    chpx = t[j + pcb:j + pcb + ccb]
                    j += pcb + ccb
                    cch = u16(t, j) if j + 2 <= len(t) else 0
                    xst = t[j + 2:j + 2 + cch * 2].decode("utf-16-le", "replace")
                    i = j + 2 + cch * 2
                    levels.append({"nfc": nfc, "papx": sprms(papx), "xst": xst})
                self.lists[lsid] = levels
        off, ln = self.f_lfo
        if ln >= 4:
            t = self.tb[off:off + ln]
            n = u32(t, 0)
            self.lfo = [struct.unpack_from("<i", t, 4 + 16 * k)[0] for k in range(min(n, (ln - 4) // 16))]

    def list_level(self, ilfo, ilvl):
        if ilfo <= 0 or ilfo > len(self.lfo):
            return None
        levels = self.lists.get(self.lfo[ilfo - 1])
        if not levels:
            return None
        return levels[min(ilvl, len(levels) - 1)]

    # ------------------------------------------------------------ page
    def page(self):
        page = {"w": 612.0, "h": 792.0, "ml": 90.0, "mr": 90.0, "mt": 72.0, "mb": 72.0}
        off, ln = self.f_sed
        if ln >= 16:
            t = self.tb[off:off + ln]
            n = (ln - 4) // 16
            fc = struct.unpack_from("<i", t, (n + 1) * 4 + 2)[0]
            if fc >= 0 and fc + 2 <= len(self.wd):
                cb = u16(self.wd, fc)
                for op, d in sprms(self.wd[fc + 2:fc + 2 + cb]):
                    if len(d) < 2:
                        continue
                    key = {0xB01F: "w", 0xB020: "h", 0xB021: "ml", 0xB022: "mr", 0x9023: "mt", 0x9024: "mb"}.get(op)
                    if key:
                        page[key] = abs(i16(d, 0)) / 20
        return page

    # ------------------------------------------------------------ pictures
    def picture(self, off):
        d = self.data
        if off + 68 > len(d):
            return None
        lcb, cbh = u32(d, off), u16(d, off + 4)
        end = min(len(d), off + lcb)
        wpt = i16(d, off + 28) * (u16(d, off + 32) or 1000) / 1000 / 20
        hpt = i16(d, off + 30) * (u16(d, off + 34) or 1000) / 1000 / 20
        blob = self._blip(d, off + cbh, end)
        if not blob:
            return None
        im = make_image(blob)
        if not im:
            return None
        if wpt > 4 and hpt > 4:
            im.width, im.height = round(wpt / 0.75), round(hpt / 0.75)
        return im

    def _blip(self, d, i, end, depth=0):
        while i + 8 <= end and depth < 6:
            ver_inst, typ, ln = u16(d, i), u16(d, i + 2), u32(d, i + 4)
            body = i + 8
            if typ == 0xF007:                               # FBSE: the picture sits after a 36 byte header
                got = self._blip(d, body + 36, min(end, body + ln), depth + 1)
                if got:
                    return got
            elif ver_inst & 0xF == 0xF:                      # a container
                got = self._blip(d, body, min(end, body + ln), depth + 1)
                if got:
                    return got
            elif typ in (0xF01D, 0xF01E, 0xF02A):
                inst = ver_inst >> 4
                uids = 2 if inst in (0x46B, 0x6E3, 0x6E1) else 1
                blob = d[body + 16 * uids + 1:body + ln]
                return blob
            i = body + ln
        return None


FIELD_LINK = re.compile(r'HYPERLINK\s+"([^"]+)"', re.I)


def read_doc_rich(path):
    f = DocFile(path)
    text = f.text[:f.ccp["text"]]
    if not text.strip():
        raise ValueError("empty")
    doc = Doc()
    doc.page = f.page()
    doc.page["font"] = f.default_font
    base_size = f.style_c(0).get("size", 10.0)
    doc.page["size"] = base_size

    # footnotes: reference marks in the text and the text of each note
    refs, notes = {}, []
    off, ln = f.f_fndref
    if ln >= 8:
        t = f.tb[off:off + ln]
        n = (ln - 4) // 6
        refs = {u32(t, 4 * k): k for k in range(n)}
        off2, ln2 = f.f_fndtxt
        tt = f.tb[off2:off2 + ln2]
        cps = struct.unpack_from(f"<{ln2 // 4}I", tt, 0) if ln2 >= 8 else ()
        base = f.ccp["text"]
        for k in range(min(n, len(cps) - 1)):
            seg = f.text[base + cps[k]:base + cps[k + 1]]
            seg = re.sub(r"[\x00-\x08\x0b-\x1f]", "", seg).replace("\x0d", " ").replace("\x07", " ")
            notes.append(re.sub(r"\s+", " ", seg).strip())

    def make_runs(a, b, pprops):
        out, link, stack, instr = [], "", [], None
        for r0, r1, grp in f.chp_for(a, b):
            cprops = dict(f.style_c(pprops.get("istd", 0)))
            cprops["pic"] = None
            f.apply_c(cprops, sprms(grp))
            seg = text[r0:r1]
            buf = []

            def flush(txt, cp0):
                if not txt:
                    return
                t = txt
                if cprops["caps"] or cprops["small"]:
                    t = t.upper()
                size = cprops["size"] if abs(cprops["size"] - base_size) > 0.05 else 0.0
                out.append(Run(t, b=cprops["b"], i=cprops["i"], u=cprops["u"], s=cprops["s"], sup=cprops["sup"],
                               sub=cprops["sub"], link=link, color=cprops["color"], size=size,
                               font=cprops["font"] if cprops["font"] != f.default_font else "", hl=cprops["hl"]))
            for j, ch in enumerate(seg):
                cp = r0 + j
                if instr is not None:                       # inside a field code
                    if ch == "\x14":
                        m = FIELD_LINK.search("".join(instr))
                        stack.append(link)
                        link = m.group(1) if m else link
                        instr = None
                    elif ch == "\x15":
                        instr = None
                    else:
                        instr.append(ch)
                    continue
                if ch == "\x13":
                    flush("".join(buf), 0)
                    buf = []
                    instr = []
                    continue
                if ch == "\x15":
                    flush("".join(buf), 0)
                    buf = []
                    link = stack.pop() if stack else ""
                    continue
                if cprops["hidden"]:
                    continue
                if ch == "\x01" and cprops["spec"] and cprops["pic"] is not None:
                    flush("".join(buf), 0)
                    buf = []
                    im = f.picture(cprops["pic"])
                    if im:
                        out.append(im)
                    continue
                if ch == "\x02" and cp in refs and refs[cp] < len(notes):
                    flush("".join(buf), 0)
                    buf = []
                    out.append(Run(str(refs[cp] + 1), sup=True, foot=notes[refs[cp]]))
                    continue
                if ch == "\x0b":
                    buf.append("\n")
                elif ch == "\x09":
                    buf.append("\t")
                elif ch == "\x1e":
                    buf.append("\u2011")
                elif ch == "\xa0":
                    buf.append(" ")
                elif ord(ch) >= 0x20 and ch not in "\x1f":
                    buf.append(ch)
            flush("".join(buf), 0)
        return out

    def fix(runs):
        for r in runs:
            if isinstance(r, Run) and any("\ud800" <= c <= "\udfff" for c in r.text):
                r.text = r.text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        return runs

    def paragraph(a, b):
        istd, grp = f.pap_for(a)
        pprops = dict(f.style_p(istd))
        pprops["istd"] = istd
        li = f.list_level(f.style_p(istd).get("ilfo", 0), f.style_p(istd).get("ilvl", 0))
        direct = sprms(grp)
        # list level indents come before the paragraph's own settings
        ilfo = pprops["ilfo"]
        for op, d in direct:
            if op == 0x460B and len(d) >= 2:
                ilfo = u16(d, 0)
        ilvl = pprops["ilvl"]
        for op, d in direct:
            if op == 0x260A:
                ilvl = d[0] if d else 0
        li = f.list_level(ilfo, ilvl) if ilfo else None
        if li:
            f.apply_p(pprops, li["papx"])
        f.apply_p(pprops, direct)
        runs = fix(make_runs(a, b, pprops))
        pics = [r for r in runs if isinstance(r, Image)]
        runs = [r for r in runs if isinstance(r, Run)]
        return istd, pprops, li, runs, pics

    def build(a, b, pprops, istd, li, runs):
        lv = f.heading_level(istd)
        fmt = {"left": pprops["left"], "right": pprops["right"], "first": pprops["first"], "before": pprops["before"],
               "after": pprops["after"], "line": pprops["line"]}
        al = {1: "center", 2: "right", 3: "justify"}.get(pprops["jc"], "")
        if li and li["nfc"] != 255 and not lv:
            ordered = li["nfc"] != 23
            return Para(runs, "li", min(5, pprops["ilvl"]), ordered, al, fmt)
        if lv:
            return Para(runs, "h", min(6, lv), False, al, fmt)
        return Para(runs, "p", 1, False, al, fmt)

    # walk the paragraphs of the main text; table cells end with \x07
    rows, cells, cell_blocks, widths = [], [], [], []
    pos, n = 0, len(text)

    def flush_table():
        nonlocal rows
        if rows:
            width = max(len(r) for r in rows)
            for r in rows:
                while len(r) < width:
                    r.append(Cell([Para([Run("")])]))
            doc.add(Table(rows, list(widths)))
        rows = []
        widths.clear()

    while pos < n:
        m = re.compile(r"[\r\x07]").search(text, pos)
        end = m.start() if m else n
        mark = text[end] if m else "\r"
        a, b = pos, end
        pos = end + 1
        istd, pprops, li, runs, pics = paragraph(a, max(a, b))
        pb = "\x0c" in text[a:b]
        if pb:
            for r in runs:
                r.text = r.text.replace("\x0c", "")
        if pprops["pbb"] and not pprops["intable"]:
            doc.add(Rule(True))
        if mark == "\x07":
            if pprops["ttp"]:                               # end of a row
                if pprops.get("cols") and not widths:
                    widths.extend(pprops["cols"])
                if cells:
                    rows.append(cells)
                cells = []
                continue
            if runs or pics or not cell_blocks:
                cell_blocks.append(build(a, b, pprops, istd, li, runs))
                cell_blocks.extend(pics)
            cells.append(Cell(cell_blocks or [Para([Run("")])]))
            cell_blocks = []
            continue
        if pprops["intable"]:
            cell_blocks.append(build(a, b, pprops, istd, li, runs))
            cell_blocks.extend(pics)
            continue
        flush_table()
        if (runs or not pics) and not (pb and not runs):
            doc.add(build(a, b, pprops, istd, li, runs))
        for im in pics:
            doc.add(im)
        if pb:
            doc.add(Rule(True))
    flush_table()
    while doc.blocks and isinstance(doc.blocks[-1], Para) and not doc.blocks[-1].text.strip():
        doc.blocks.pop()
    # many empty paragraphs in a row (Word's spacing) -> at most one
    out, blank = [], 0
    for b in doc.blocks:
        if isinstance(b, Para) and not b.text.strip() and b.kind == "p":
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(b)
    doc.blocks = out
    if not doc.has_text():
        raise ValueError("no text")
    return doc
