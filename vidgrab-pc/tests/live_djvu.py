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

ok = False
for method in ("unzip", "setup"):
    try:
        job = Job()
        exe = helpers.install_djvulibre(job, method)
        print(method, "->", exe)
        ok = True
        if method == "unzip":
            helpers.remove("djvulibre")
            continue
        break
    except Exception as e:  # noqa: BLE001
        print(method, "FAILED:", e)
if not ok:
    sys.exit("DjVuLibre could not be installed either way")
if not helpers.find_djvulibre():
    helpers.install_djvulibre(Job(), "unzip")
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
