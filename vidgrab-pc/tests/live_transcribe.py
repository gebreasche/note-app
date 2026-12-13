"""CI-only: real model download + real whisper.cpp on a Windows-voice English clip (+ a best-effort Amharic sample)."""
import json
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vidgrab import transcribe as tr  # noqa: E402
from vidgrab.media import Job  # noqa: E402


def amharic_samples(tmp):
    """Best effort: a few Amharic recordings from Wikimedia Commons, just to look at what comes out."""
    api = ("https://commons.wikimedia.org/w/api.php?action=query&format=json&generator=search&gsrnamespace=6"
           "&gsrlimit=4&prop=imageinfo&iiprop=url|size&gsrsearch=" + urllib.parse.quote("Amharic filetype:audio"))
    req = urllib.request.Request(api, headers={"User-Agent": "VidGrab-ci/1.0"})
    pages = json.load(urllib.request.urlopen(req, timeout=60)).get("query", {}).get("pages", {})
    out = []
    for p in pages.values():
        info = (p.get("imageinfo") or [{}])[0]
        if info.get("url") and info.get("size", 1e9) < 20e6:
            dest = tmp / Path(urllib.parse.urlparse(info["url"]).path).name
            r = urllib.request.Request(info["url"], headers={"User-Agent": "VidGrab-ci/1.0"})
            dest.write_bytes(urllib.request.urlopen(r, timeout=120).read())
            out.append(dest)
    return out


def main():
    tmp = Path(tempfile.mkdtemp())
    bad = []
    label = tr.DEFAULT_MODEL
    path = tr.download_model(label, Job(lambda f, t: None))
    print("model:", path, Path(path).stat().st_size, "bytes")
    say = Path("say_long.wav")
    if not say.exists():
        print("FAIL no test clip")
        sys.exit(1)
    # show the raw language-detection output of the small model
    import shutil
    work = Path(tempfile.mkdtemp())
    shutil.copy(say, work / "s0.wav")
    exe, det = tr.whisper_exe(), tr.detector_model(path)
    rc, out = tr._run([exe, "-m", det, "-dl", "-np", "-f", "s0.wav"], Job(), str(work))
    print("DETECT RAW (rc=%s, model=%s):" % (rc, Path(det).name), out[-900:])
    print("DETECT PARSED:", tr.detect_languages(exe, det, ["s0.wav"], str(work), Job()))
    for mode in (tr.MODE_EN, tr.MODE_MIXED):
        segs = tr.transcribe(say, mode, "", label, "transcribe", Job())
        text = " ".join(s.text for s in segs)
        print(f"{mode}: {[(round(s.start, 1), s.lang, s.text) for s in segs]}")
        if "storm" not in text.lower():
            bad.append(mode)
        if mode == tr.MODE_MIXED and not all(s.lang == "en" for s in segs):
            bad.append("mixed mode mislabelled English as " + str({s.lang for s in segs}))
    paths, _ = tr.transcribe_file(say, tmp, tr.MODE_EN, "", label, "transcribe", ["TXT", "SRT", "VTT", "DOCX"], Job())
    print("written:", [Path(p).name for p in paths])
    try:
        for f in amharic_samples(tmp):
            segs = tr.transcribe(f, tr.MODE_AM, "", label, "transcribe", Job())
            print("AMHARIC SAMPLE", f.name, "->", " ".join(s.text for s in segs)[:300])
    except Exception as e:  # noqa: BLE001
        print("amharic sample skipped:", e)
    print("PASSED" if not bad else f"PROBLEMS: {bad}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
