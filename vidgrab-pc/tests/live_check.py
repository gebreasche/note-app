"""Run by CI (needs internet): talks to the real catalogs and prints what happened. Not part of pytest."""
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vidgrab import filedl, store  # noqa: E402

failed = []


def step(name, fn):
    try:
        out = fn()
        print(f"OK    {name}: {out}")
        return out
    except Exception as e:  # noqa: BLE001
        failed.append(name)
        print(f"FAIL  {name}: {type(e).__name__}: {e}")


def describe(results):
    return f"{len(results)} results, first: " + (results[0].title[:50] + " | " + results[0].subtitle[:60] if results else "-")


g = step("gutenberg search", lambda: store.search_gutenberg("pride and prejudice", "en"))
if g:
    print("      ", describe(g), [o.label for o in g[0].options])
    tmp = Path(tempfile.mkdtemp())
    opt = g[0].options[0]
    p = step("download first Gutenberg book", lambda: filedl.download(opt.url, tmp, opt.filename))
    if p:
        print("       saved", Path(p).name, Path(p).stat().st_size, "bytes")

step("gutenberg official catalog (fallback)", lambda: describe(store._gutenberg_opds("pride and prejudice")))
og = store._gutenberg_opds("pride and prejudice")
if og:
    tmp2 = Path(tempfile.mkdtemp())
    step("download via Gutenberg address pattern", lambda: (lambda p: f"{Path(p).name} {Path(p).stat().st_size} bytes")(
        filedl.download(og[0].options[0].url, tmp2, og[0].options[0].filename)))

a = step("archive search", lambda: store.search_archive("pride and prejudice", "eng"))
if a:
    print("      ", describe(a))
    step("archive file list", lambda: [(o.label, o.url[:70]) for o in a[0].fetch()])

f = step("f-droid search", lambda: store.search_fdroid("vlc"))
if f:
    print("      ", describe(f))
    o = step("f-droid versions", lambda: [(x.label, x.url) for x in f[0].fetch()])
    if o:
        step("f-droid apk reachable", lambda: filedl.probe(o[0][1]))

h = step("github android search", lambda: store.search_apps("newpipe", "Android (APK)", "GitHub releases"))
if h:
    print("      ", describe(h))
    step("github apk assets", lambda: [(x.label) for x in h[0].fetch()])
w = step("github windows search", lambda: store.search_apps("notepad-plus-plus", "Windows (EXE / MSI / ZIP)", "GitHub releases"))
if w:
    print("      ", describe(w))
    step("github windows assets", lambda: [(x.label) for x in w[0].fetch()][:4])

print("LIVE CHECK FAILED:" if failed else "LIVE CHECK PASSED", failed)
sys.exit(1 if failed else 0)
