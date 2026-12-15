"""CI-only: download the real DjVuLibre installer, unpack it both ways, and open a DjVu book through the reader."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
tmp = Path(tempfile.mkdtemp())
os.environ["VIDGRAB_STATE_DIR"] = str(tmp / "state")
os.environ["VIDGRAB_HELPERS_DIR"] = str(tmp / "helpers")
os.environ["VIDGRAB_BUNDLED_DIR"] = str(tmp / "nobundle")

from vidgrab import helpers  # noqa: E402
from vidgrab.media import Job  # noqa: E402
from vidgrab.reader_doc import BookDoc  # noqa: E402

import urllib.request  # noqa: E402

P = "DjVuLibre_Windows/3.5.29%2B4.12/DjVuLibre-3.5.29_DjView-4.12_Setup.exe"
for url in ("https://downloads.sourceforge.net/project/djvu/" + P,
            "https://sourceforge.net/projects/djvu/files/" + P + "/download",
            "https://master.dl.sourceforge.net/project/djvu/" + P,
            "https://netcologne.dl.sourceforge.net/project/djvu/" + P,
            "https://cytranet-dal.dl.sourceforge.net/project/djvu/" + P,
            "https://community.chocolatey.org/api/v2/package/djvulibre"):
    for ua in ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36", "curl/8.4.0"):
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": ua}, method="GET"), timeout=40)
            print("PROBE", r.status, r.geturl()[:90], r.headers.get("Content-Type"), r.headers.get("Content-Length"), ua[:8])
            r.close()
        except Exception as e:  # noqa: BLE001
            print("PROBE", url[:70], ua[:8], "->", e)

ok = False
for method in ("unzip", "setup"):
    try:
        job = Job()
        exe = helpers.install_djvulibre(job, method)
        print(method, "->", exe)
        ok = True
        break
    except Exception as e:  # noqa: BLE001
        print(method, "FAILED:", e)
if not ok:
    sys.exit("DjVuLibre could not be installed either way")
print("status:", helpers.status("djvulibre")[0])
dj = Path(helpers.find_djvulibre()).parent
print("files:", sorted(p.name for p in dj.iterdir())[:20])
# make a tiny djvu with the helper's own encoder
cjb2 = dj / "cjb2.exe"
pbm = tmp / "p.pbm"
rows = b"".join(bytes((0xFF if (x // 16 + y // 16) % 2 else 0) for x in range(25)) for y in range(120))
pbm.write_bytes(b"P4\n200 120\n" + rows)
import subprocess  # noqa: E402
subprocess.run([str(cjb2), str(pbm), str(tmp / "t.djvu")], check=True)
d = BookDoc(str(tmp / "t.djvu"))
print("pages:", d.page_count)
assert d.page_count == 1
d.close()
print("DJVU OK")
