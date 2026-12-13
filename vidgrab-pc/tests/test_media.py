import subprocess
from pathlib import Path

import pytest

from vidgrab import chapters as chp
from vidgrab import media, speech
from vidgrab.media import Chapter, Job

FF = "ffmpeg"


def ff(*args):
    subprocess.run([FF, "-y", "-loglevel", "error", *map(str, args)], check=True)


@pytest.fixture(scope="module")
def book(tmp_path_factory):
    """5 chapters of 20 s (with a 1.2 s breath in the middle), separated by 3 s of silence."""
    d = tmp_path_factory.mktemp("book")
    parts = []
    for i in range(5):
        for half in range(2):
            p = d / f"t{i}{half}.wav"
            ff("-f", "lavfi", "-i", f"sine=frequency={300 + 80 * i}:duration=9.4", "-ar", 22050, "-ac", 1, p)
            parts.append(p)
            gap = d / f"g{i}{half}.wav"
            ff("-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono", "-t", 1.2 if half == 0 else 3.0, gap)
            parts.append(gap)
    parts = parts[:-1]  # no trailing gap
    lst = d / "l.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    mp3 = d / "book.mp3"
    ff("-f", "concat", "-safe", 0, "-i", lst, "-c:a", "libmp3lame", "-b:a", "64k", mp3)
    return mp3


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    d = tmp_path_factory.mktemp("vid")
    v = d / "clip.mp4"
    ff("-f", "lavfi", "-i", "testsrc=duration=6:size=160x120:rate=15", "-f", "lavfi", "-i", "sine=frequency=500:duration=6",
       "-shortest", "-pix_fmt", "yuv420p", v)
    return v


def dur(p):
    return media.probe(p).duration


@pytest.mark.parametrize("fmt", ["MP3", "M4A (AAC)", "M4B (audiobook)", "FLAC", "WAV", "OGG (Vorbis)", "OPUS", "AAC"])
def test_convert_audio(book, tmp_path, fmt):
    out = media.convert(book, tmp_path, fmt, "Medium", "Original", Job())
    assert out.exists() and out.stat().st_size > 1000
    if fmt != "AAC":   # raw ADTS has no stored duration, ffprobe only estimates it
        assert abs(dur(out) - dur(book)) < 1.0


@pytest.mark.parametrize("fmt", ["MP4", "MKV", "WebM", "AVI", "MOV", "GIF"])
def test_convert_video(video, tmp_path, fmt):
    out = media.convert(video, tmp_path, fmt, "Small", "Original" if fmt == "GIF" else "480p", Job())
    assert out.exists() and abs(dur(out) - 6) < 1.0


def test_video_to_audio_and_errors(video, book, tmp_path):
    out = media.convert(video, tmp_path, "MP3", "High", "Original", Job())
    assert out.suffix == ".mp3" and not media.probe(out).has_video
    with pytest.raises(media.MediaError):
        media.convert(book, tmp_path, "MP4", "High", "Original", Job())


def test_voice_preset_is_small(book, tmp_path):
    out = media.convert(book, tmp_path, "MP3", "Voice (small, mono)", "Original", Job())
    assert media.probe(out).channels == 1


def test_cut_fast_and_precise(book, tmp_path):
    a = media.cut(book, 10, 25, tmp_path, "fast", "Same as source", "High", Job())
    b = media.cut(book, 10, 25, tmp_path, "precise", "FLAC", "High", Job())
    assert abs(dur(a) - 15) < 0.3 and a.suffix == ".mp3"
    assert abs(dur(b) - 15) < 0.1 and b.suffix == ".flac"
    with pytest.raises(media.MediaError):
        media.cut(book, 30, 20, tmp_path, "fast", "Same as source", "High", Job())


def test_merge_copy_with_chapter_marks(book, tmp_path):
    parts = media.cut(book, 0, 20, tmp_path / "p", "fast", "Same as source", "High", Job()), \
        media.cut(book, 30, 50, tmp_path / "p", "fast", "Same as source", "High", Job())
    out = media.merge(parts, tmp_path, "joined", "Same as inputs", "High", True, Job())
    info = media.probe(out)
    assert abs(info.duration - 40) < 0.6
    assert len(info.chapters) == 2


def test_merge_mixed_formats(book, tmp_path):
    a = media.convert(book, tmp_path / "x", "MP3", "Small", "Original", Job())
    b = media.convert(book, tmp_path / "x", "FLAC", "High", "Original", Job())
    out = media.merge([a, b], tmp_path, "mix", "M4B (audiobook)", "Medium", True, Job())
    info = media.probe(out)
    assert out.suffix == ".m4b" and abs(info.duration - 2 * dur(book)) < 1.5 and len(info.chapters) == 2


def test_find_chapters_by_silence(book):
    info, cands, ms, note = chp.find_chapters(book, Job(), "silence", use_speech=False, min_chapter_len=10)
    inc = [c for c in cands if c.include]
    assert ms >= 1.5, ms
    assert len(inc) == 4
    expected = [20 + 3 / 2 + 23 * k for k in range(4)]
    for c, e in zip(inc, expected):
        assert abs(c.start - e) < 1.0, (c.start, e)


def test_min_chapter_length_removes_tiny(book):
    info, cands, ms, _ = chp.find_chapters(book, Job(), "silence", use_speech=False, min_chapter_len=10)
    chp.select(cands, 1.0, min_chapter_len=60)   # breaths (1.2 s gaps) count now, but chapters must be >= 60 s
    assert sum(c.include for c in cands) < 4


def test_split_copy_and_convert(book, tmp_path):
    info, cands, ms, _ = chp.find_chapters(book, Job(), "silence", use_speech=False, min_chapter_len=10)
    chs = [Chapter(0, 0, "Opening")] + [Chapter(c.start, 0, f"Chapter {i + 2}: Why?") for i, c in
                                         enumerate(x for x in cands if x.include)]
    files = media.split_by_chapters(book, chs, tmp_path / "copy", "Same as source", "High", Job())
    assert len(files) == 5 and files[0].name.startswith("01 - Opening")
    assert abs(sum(dur(f) for f in files) - dur(book)) < 1.0
    assert abs(dur(files[1]) - 23) < 1.0
    files2 = media.split_by_chapters(book, chs, tmp_path / "m4a", "M4A (AAC)", "Voice (small, mono)", Job())
    assert len(files2) == 5 and all(f.suffix == ".m4a" for f in files2)
    assert not [p for p in (tmp_path / "copy").iterdir() if p.name.startswith(".")]


@pytest.mark.parametrize("fmt", ["MP3", "M4B (audiobook)"])
def test_embed_and_read_back_chapters(book, tmp_path, fmt):
    src = media.convert(book, tmp_path / "s", fmt, "Medium", "Original", Job())
    out = media.embed_chapters(src, [Chapter(0, 40, "One"), Chapter(40, 80, "Two"), Chapter(80, 112, "Three")],
                               tmp_path, Job())
    got = media.probe(out).chapters
    assert [c.title for c in got] == ["One", "Two", "Three"]
    # and detection finds them as embedded chapters, instantly
    info, cands, ms, note = chp.find_chapters(out, Job(), "auto")
    assert [c.source for c in cands] == ["embedded"] * 3


def test_speech_titles_used_when_available(book, monkeypatch):
    calls = []

    def fake_listen(path, at, job, seconds=14, threads=2):
        calls.append(at)
        n = round((at - 21.5) / 23) + 2
        return f"Chapter {n}. Some Title" if abs((at + 0.3) - (21.5 + 23 * (n - 2))) < 2 else "and then he said"

    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "listen", fake_listen)
    info, cands, ms, note = chp.find_chapters(book, Job(), "auto", use_speech=True, min_chapter_len=10)
    inc = [c for c in cands if c.include]
    assert [c.title for c in inc] == ["Chapter 2 - Some Title", "Chapter 3 - Some Title", "Chapter 4 - Some Title", "Chapter 5 - Some Title"]
    assert all(c.source == "speech" for c in inc)
    assert "Confirmed" in note


def test_cancel(book, tmp_path):
    j = Job()
    j.cancelled = True
    with pytest.raises(media.Cancelled):
        media.convert(book, tmp_path, "FLAC", "High", "Original", j)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("text,want", [
    ("chapter 5. The Storm.", "Chapter 5 - The Storm"),
    ("Chapter twelve. He ran across the field and did not look back.", "Chapter Twelve"),
    ("Chapter 3. He ran.", "Chapter 3"),
    ("Prologue. It was a dark night", "Prologue"),
    ("Part two: The Road Home. Then", "Part Two - The Road Home"),
    ("in this chapter we will see", None),
    ("", None),
])
def test_heading_titles(text, want):
    assert speech.heading_in(text) == want
