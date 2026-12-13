import json
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from vidgrab import transcribe as tr
from vidgrab.media import Cancelled, Job, MediaError

FAKE = '''#!/usr/bin/env python3
import json, sys, wave
a = sys.argv[1:]
files = [a[i + 1] for i, x in enumerate(a) if x == "-f"]
lang = a[a.index("-l") + 1] if "-l" in a else "auto"
def dur(f):
    w = wave.open(f); return w.getnframes() / w.getframerate()
if "-dl" in a:
    for f in files:
        # pieces longer than 12 s pretend to be Amharic, the rest English, to exercise mixed mode
        code = "am" if dur(f) > 12 else "en"
        print(f"whisper_full_with_state: auto-detected language: {code} (p = 0.95)")
    sys.exit(0)
for f in files:
    d = int(dur(f) * 1000)
    txt = ("አማርኛ " if lang == "am" else "english ") + f
    if "-tr" in a: txt = "translated " + f
    json.dump({"transcription": [{"offsets": {"from": 0, "to": d}, "text": " " + txt}]}, open(f + ".json", "w", encoding="utf-8"), ensure_ascii=False)
'''

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="uses a fake whisper-cli script")


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    exe = tmp_path / "whisper-cli"
    exe.write_text(FAKE)
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    model = tmp_path / "ggml-fake.bin"
    model.write_bytes(b"x")
    monkeypatch.setattr(tr, "whisper_exe", lambda: str(exe))
    monkeypatch.setattr(tr, "model_path", lambda label: str(model))
    monkeypatch.setattr(tr, "detector_model", lambda m: m)
    return exe


@pytest.fixture(scope="module")
def speechy(tmp_path_factory):
    """100 s of tone in 10 s phrases separated by 1 s pauses."""
    d = tmp_path_factory.mktemp("sp")
    parts = []
    for i in range(10):
        t = d / f"t{i}.wav"
        ff("-f", "lavfi", "-i", "sine=frequency=300:duration=9", "-ar", 16000, "-ac", 1, t)
        g = d / f"g{i}.wav"
        ff("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", 1, g)
        parts += [t, g]
    (d / "l.txt").write_text("".join(f"file '{p}'\n" for p in parts[:-1]))
    out = d / "talk.mp3"
    ff("-f", "concat", "-safe", 0, "-i", d / "l.txt", "-c:a", "libmp3lame", out)
    return out


def test_plan_segments_cuts_at_pauses_and_covers_everything():
    gaps = [(9.0, 10.0), (19.0, 20.0), (29.0, 30.0), (39.0, 40.0)]
    segs = tr.plan_segments(gaps, 50.0)
    assert segs[0][0] == 0 and segs[-1][1] == 50.0
    assert all(b[0] == a[1] for a, b in zip(segs, segs[1:]))
    assert all(e - s <= tr.SEG_MAX + 1e-6 for s, e in segs)
    assert any(abs(e - 9.5) < 1e-6 or abs(e - 19.5) < 1e-6 or abs(e - 29.5) < 1e-6 for _, e in segs)


def test_plan_segments_no_pauses_and_long():
    segs = tr.plan_segments([], 100.0)
    assert segs[-1][1] == 100.0 and all(e - s <= tr.SEG_MAX + 1e-6 for s, e in segs)
    segs = tr.plan_segments([], 70 * 3600)           # 70-hour book
    assert segs[-1][1] == 70 * 3600 and len(segs) < 10000
    blocks = tr.group_blocks(segs)
    assert sum(len(b) for b in blocks) == len(segs)
    assert all(b[-1][1] - b[0][0] <= tr.BLOCK_SECONDS + tr.SEG_MAX for b in blocks)


def test_pick_languages_restricts_and_carries_over():
    det = [("en", .9), ("fr", .4), ("am", .8), ("so", .5)]
    assert tr.pick_languages(det) == ["en", "en", "am", "am"]
    assert tr.pick_languages([(None, 0), ("fr", .4), ("am", .8)]) == ["auto", "auto", "am"]


def test_clean_drops_empty_and_loops():
    s = [tr.Seg(0, 1, "en", "hi"), tr.Seg(1, 2, "en", ""), tr.Seg(2, 3, "en", "x"), tr.Seg(3, 4, "en", "x"),
         tr.Seg(4, 5, "en", "x"), tr.Seg(5, 6, "en", "x")]
    assert [x.text for x in tr.clean(s)] == ["hi", "x", "x"]


def test_english_only(fake, speechy, tmp_path):
    segs = tr.transcribe(speechy, tr.MODE_EN, "", tr.DEFAULT_MODEL, "transcribe", Job())
    assert segs and all(s.lang == "en" and s.text.startswith("english") for s in segs)
    assert segs[0].start == 0 and segs[-1].end == pytest.approx(99, abs=1.5)
    assert all(a.start <= b.start for a, b in zip(segs, segs[1:]))


def test_amharic_only_keeps_unicode(fake, speechy, tmp_path):
    paths, segs = tr.transcribe_file(speechy, tmp_path, tr.MODE_AM, "", tr.DEFAULT_MODEL, "transcribe",
                                     ["TXT", "SRT", "VTT", "DOCX"], Job())
    assert len(paths) == 4
    assert "አማርኛ" in Path(paths[0]).read_text(encoding="utf-8")
    assert "-->" in Path(paths[1]).read_text(encoding="utf-8") and Path(paths[2]).read_text().startswith("WEBVTT")
    with zipfile.ZipFile(paths[3]) as z:
        assert "አማርኛ" in z.read("word/document.xml").decode("utf-8")


def test_mixed_mode_uses_each_pieces_language(fake, speechy):
    segs = tr.transcribe(speechy, tr.MODE_MIXED, "", tr.DEFAULT_MODEL, "transcribe", Job())
    langs = {s.lang for s in segs}
    assert langs <= {"am", "en"} and len(langs) >= 1
    assert all(("አማርኛ" in s.text) == (s.lang == "am") for s in segs)


def test_translate_flag_passed(fake, speechy):
    segs = tr.transcribe(speechy, tr.MODE_AM, "", tr.DEFAULT_MODEL, "translate", Job())
    assert all(s.text.startswith("translated") for s in segs)


def test_cancel(fake, speechy):
    job = Job()
    job.cancel()
    with pytest.raises(Cancelled):
        tr.transcribe(speechy, tr.MODE_EN, "", tr.DEFAULT_MODEL, "transcribe", job)


def test_missing_model_and_engine(speechy, monkeypatch):
    monkeypatch.setattr(tr, "model_path", lambda l: None)
    monkeypatch.setattr(tr, "whisper_exe", lambda: "/bin/true")
    with pytest.raises(MediaError, match="model"):
        tr.transcribe(speechy, tr.MODE_EN, "", tr.DEFAULT_MODEL, "transcribe", Job())
    monkeypatch.setattr(tr, "whisper_exe", lambda: None)
    with pytest.raises(MediaError, match="engine"):
        tr.transcribe(speechy, tr.MODE_EN, "", tr.DEFAULT_MODEL, "transcribe", Job())


def test_timestamps():
    assert tr._ts(3661.5) == "01:01:01,500" and tr._ts(0.9996) == "00:00:01,000"
