"""Offline media tools built on ffmpeg: convert, cut, merge, split by chapters.

Everything streams through ffmpeg, so file length does not matter (a 70 hour audiobook is fine).
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .engine import kill_tree
from .paths import CREATE_NO_WINDOW, find_tool

AUDIO_EXTS = {".mp3", ".m4a", ".m4b", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma", ".aiff", ".amr", ".mka"}
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".avi", ".mov", ".flv", ".wmv", ".m4v", ".ts", ".3gp", ".mpg", ".mpeg"}
MEDIA_FILTER = "Media files (" + " ".join("*" + e for e in sorted(AUDIO_EXTS | VIDEO_EXTS)) + ");;All files (*)"

AUDIO_FORMATS = ["MP3", "M4A (AAC)", "M4B (audiobook)", "FLAC", "WAV", "OGG (Vorbis)", "OPUS", "AAC"]
VIDEO_FORMATS = ["MP4", "MKV", "WebM", "AVI", "MOV", "GIF"]
AUDIO_QUALITY = ["High", "Medium", "Small", "Voice (small, mono)"]
VIDEO_QUALITY = ["High", "Medium", "Small"]
RESOLUTIONS = ["Original", "1080p", "720p", "480p", "360p"]


class MediaError(Exception):
    pass


class Cancelled(Exception):
    pass


# ------------------------------------------------------------------ helpers
def ffmpeg_exe():
    p = find_tool("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise MediaError("ffmpeg was not found. Re-download the app, it should include bin/ffmpeg.exe.")


def ffprobe_exe():
    p = find_tool("ffprobe")
    if not p:
        raise MediaError("ffprobe was not found. Re-download the app, it should include bin/ffprobe.exe.")
    return p


def fmt_hms(sec, ms=False):
    sec = max(0.0, float(sec or 0))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if ms:
        return f"{int(h)}:{int(m):02d}:{s:06.3f}"
    return f"{int(h)}:{int(m):02d}:{int(s):02d}"


def parse_time(text):
    """'1:02:03.5', '75', '1h2m3s' -> seconds. Raises ValueError."""
    t = text.strip().lower().replace(",", ".")
    if not t:
        raise ValueError("empty")
    m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s?)?", t)
    if m and any(m.groups()) and ("h" in t or "m" in t or t.endswith("s")):
        h, mi, s = m.groups()
        return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0)
    parts = t.split(":")
    if len(parts) > 3:
        raise ValueError(text)
    total = 0.0
    for p in parts:
        total = total * 60 + float(p)
    return total


def safe_name(text, fallback="untitled"):
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text or "").strip(" .")
    t = re.sub(r"\s+", " ", t)
    return t[:120] or fallback


def unique_path(path: Path) -> Path:
    path = Path(path)
    n, p = 1, path
    while p.exists():
        p = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return p


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


# -------------------------------------------------------------------- probe
@dataclass
class Chapter:
    start: float
    end: float
    title: str = ""


@dataclass
class MediaInfo:
    path: str
    duration: float = 0.0
    has_video: bool = False
    has_audio: bool = False
    audio_codec: str = ""
    video_codec: str = ""
    sample_rate: int = 0
    channels: int = 0
    bitrate: int = 0
    size: int = 0
    tags: dict = field(default_factory=dict)
    chapters: list = field(default_factory=list)

    @property
    def ext(self):
        return Path(self.path).suffix.lower()


def probe(path) -> MediaInfo:
    try:
        p = subprocess.run(
            [ffprobe_exe(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
             "-show_chapters", str(path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
            creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise MediaError(f"Reading {Path(path).name} took too long.")
    if p.returncode != 0:
        raise MediaError(f"Cannot read {Path(path).name}: " + (p.stderr.strip().splitlines() or ["unknown error"])[-1])
    d = json.loads(p.stdout or "{}")
    streams, fmt = d.get("streams", []), d.get("format", {})
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    video = [s for s in streams if s.get("codec_type") == "video"
             and not (s.get("disposition") or {}).get("attached_pic")]
    dur = float(fmt.get("duration") or 0)
    if not dur:
        dur = max([float(s.get("duration") or 0) for s in streams] or [0])
    chapters = []
    for i, c in enumerate(d.get("chapters", [])):
        chapters.append(Chapter(float(c.get("start_time", 0)), float(c.get("end_time", 0)),
                                (c.get("tags") or {}).get("title") or f"Chapter {i + 1}"))
    a = audio[0] if audio else {}
    return MediaInfo(
        path=str(path), duration=dur, has_video=bool(video), has_audio=bool(audio),
        audio_codec=a.get("codec_name", ""), video_codec=(video[0].get("codec_name", "") if video else ""),
        sample_rate=int(a.get("sample_rate") or 0), channels=int(a.get("channels") or 0),
        bitrate=int(fmt.get("bit_rate") or 0), size=int(fmt.get("size") or 0),
        tags={k.lower(): v for k, v in (fmt.get("tags") or {}).items()}, chapters=chapters)


# --------------------------------------------------------------------- jobs
class Job:
    """Progress reporting + cancel handle shared between the GUI and a worker thread."""

    def __init__(self, on_progress=None):
        self.on_progress = on_progress
        self.cancelled = False
        self._procs = set()
        self.children = []

    def report(self, frac, text=""):
        if self.on_progress:
            self.on_progress(max(0.0, min(1.0, frac)), text)

    def cancel(self):
        self.cancelled = True
        for p in list(self._procs):
            kill_tree(p)
        for c in list(self.children):
            c.cancel()

    def sub(self, base, span):
        """A child job reporting into base..base+span of this one; cancelling either cancels both."""
        child = Job(lambda f, t: self.report(base + span * f, t) if span else None)
        child.cancelled = self.cancelled
        self.children.append(child)
        return child

    def check(self):
        if self.cancelled or any(c.cancelled for c in self.children):
            self.cancelled = True
            raise Cancelled()

    def attach(self, proc):
        self._procs.add(proc)

    def detach(self, proc):
        self._procs.discard(proc)


def _fmt_eta(sec):
    return fmt_hms(sec) if sec < 360000 else "—"


def run_ffmpeg(args, job: Job, total: float, label="", base=0.0, span=1.0):
    """Run ffmpeg, reporting progress as base + span * fraction. Raises MediaError / Cancelled."""
    job.check()
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1",
           "-nostats"] + [str(a) for a in args]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", creationflags=CREATE_NO_WINDOW)
    err = []
    t = threading.Thread(target=lambda: err.extend(proc.stderr.read().splitlines()), daemon=True)
    t.start()
    job.attach(proc)
    started = time.time()
    try:
        for line in proc.stdout:
            if job.cancelled:
                break
            if line.startswith("out_time_us="):
                try:
                    done = int(line.split("=")[1]) / 1e6
                except ValueError:
                    continue
                frac = min(1.0, done / total) if total else 0
                el = time.time() - started
                eta = el * (1 - frac) / frac if frac > 0.01 else 0
                txt = f"{label}{frac * 100:.0f}%" + (f" · {_fmt_eta(eta)} left" if eta else "")
                job.report(base + span * frac, txt)
        proc.wait()
        t.join(3)
    finally:
        job.detach(proc)
        if proc.poll() is None:
            kill_tree(proc)
    if job.cancelled:
        raise Cancelled()
    if proc.returncode != 0:
        msg = [l for l in err if l.strip()]
        raise MediaError(msg[-1] if msg else "ffmpeg failed")


def _remove(p):
    try:
        Path(p).unlink()
    except OSError:
        pass


# ----------------------------------------------------------------- encoders
EXT_TO_FORMAT = {
    ".mp3": "MP3", ".m4a": "M4A (AAC)", ".m4b": "M4B (audiobook)", ".flac": "FLAC", ".wav": "WAV",
    ".ogg": "OGG (Vorbis)", ".opus": "OPUS", ".aac": "AAC", ".mp4": "MP4", ".mkv": "MKV", ".webm": "WebM",
    ".avi": "AVI", ".mov": "MOV", ".gif": "GIF",
}
MUXER = {"mp3": "mp3", "m4a": "ipod", "m4b": "ipod", "mp4": "ipod", "aac": "adts", "ogg": "ogg",
         "flac": "flac", "wav": "wav", "opus": "opus"}


def is_video_format(fmt):
    return fmt in VIDEO_FORMATS


def encoder(fmt, quality="High", resolution="Original"):
    """-> (extension, ffmpeg output arguments) for a target format."""
    voice = quality.startswith("Voice")
    qi = {"High": 0, "Medium": 1, "Small": 2}.get(quality, 3)
    if fmt == "MP3":
        a = [["-q:a", "2"], ["-b:a", "128k"], ["-b:a", "64k"], ["-b:a", "64k", "-ac", "1", "-ar", "22050"]][qi]
        return "mp3", ["-vn", "-c:a", "libmp3lame"] + a
    if fmt in ("M4A (AAC)", "M4B (audiobook)"):
        a = [["-b:a", "192k"], ["-b:a", "128k"], ["-b:a", "96k"], ["-b:a", "64k", "-ac", "1", "-ar", "22050"]][qi]
        ext = "m4b" if fmt.startswith("M4B") else "m4a"
        return ext, ["-vn", "-c:a", "aac"] + a + ["-f", "ipod"]
    if fmt == "AAC":
        return "aac", ["-vn", "-c:a", "aac", "-b:a", ["192k", "128k", "96k", "64k"][qi], "-f", "adts"] + \
            (["-ac", "1"] if voice else [])
    if fmt == "FLAC":
        return "flac", ["-vn", "-c:a", "flac"]
    if fmt == "WAV":
        return "wav", ["-vn", "-c:a", "pcm_s16le"]
    if fmt == "OGG (Vorbis)":
        return "ogg", ["-vn", "-c:a", "libvorbis", "-q:a", ["6", "4", "2", "1"][qi]] + (["-ac", "1"] if voice else [])
    if fmt == "OPUS":
        return "opus", ["-vn", "-c:a", "libopus", "-b:a", ["128k", "96k", "48k", "32k"][qi]] + \
            (["-ac", "1"] if voice else [])

    # ---- video
    qi = min(qi, 2)
    vf = []
    if resolution != "Original" and fmt != "GIF":
        vf.append(f"scale=-2:'min({resolution[:-1]},ih)'")
    elif fmt in ("MP4", "MKV", "MOV"):
        vf.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    vfa = ["-vf", ",".join(vf)] if vf else []
    crf = str([20, 24, 28][qi])
    x264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-b:a", ["192k", "160k", "128k"][qi]]
    if fmt == "MP4":
        return "mp4", vfa + x264 + ["-movflags", "+faststart"]
    if fmt == "MKV":
        return "mkv", vfa + x264
    if fmt == "MOV":
        return "mov", vfa + x264
    if fmt == "WebM":
        return "webm", vfa + ["-c:v", "libvpx-vp9", "-crf", str([30, 34, 38][qi]), "-b:v", "0", "-row-mt", "1",
                              "-cpu-used", "4", "-c:a", "libopus", "-b:a", "128k"]
    if fmt == "AVI":
        return "avi", vfa + ["-c:v", "mpeg4", "-q:v", str([3, 5, 8][qi]), "-c:a", "libmp3lame", "-b:a", "160k"]
    if fmt == "GIF":
        return "gif", ["-an", "-vf", "fps=12,scale=480:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];"
                       "[s1][p]paletteuse"]
    raise MediaError(f"Unknown format: {fmt}")


# ------------------------------------------------------------------ convert
def convert(src, out_dir, fmt, quality, resolution, job: Job, base=0.0, span=1.0, label=""):
    info = probe(src)
    video_fmt = is_video_format(fmt)
    if video_fmt and not info.has_video:
        raise MediaError(f"{Path(src).name} has no video, so it can't become {fmt}.")
    if not info.has_audio and not video_fmt:
        raise MediaError(f"{Path(src).name} has no audio.")
    ext, enc = encoder(fmt, quality, resolution)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = unique_path(out_dir / f"{Path(src).stem}.{ext}")
    maps = ["-map", "0:v:0"] + (["-map", "0:a:0?"] if fmt != "GIF" else []) if video_fmt else ["-map", "0:a:0"]
    try:
        run_ffmpeg(["-i", src] + maps + enc + [out], job, info.duration, label, base, span)
    except BaseException:
        _remove(out)
        raise
    return out


# ---------------------------------------------------------------------- cut
def cut(src, start, end, out_dir, mode, fmt, quality, job: Job):
    """mode: 'fast' (copy, no re-encode, same format) or 'precise' (re-encode)."""
    info = probe(src)
    end = min(end or info.duration, info.duration) if info.duration else end
    if end <= start:
        raise MediaError("The end must be after the start.")
    dur = end - start
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    same = fmt in (None, "", "Same as source")
    if same and mode == "fast":
        ext = info.ext.lstrip(".") or "mp4"
        out = unique_path(out_dir / f"{Path(src).stem} (cut).{ext}")
        args = ["-ss", f"{start:.3f}", "-i", src, "-t", f"{dur:.3f}", "-map", "0:v?", "-map", "0:a?",
                "-c", "copy", "-avoid_negative_ts", "make_zero", "-map_chapters", "-1", out]
    else:
        target = EXT_TO_FORMAT.get(info.ext, "MP4" if info.has_video else "MP3") if same else fmt
        if is_video_format(target) and not info.has_video:
            raise MediaError("This file has no video.")
        ext, enc = encoder(target, quality, "Original")
        out = unique_path(out_dir / f"{Path(src).stem} (cut).{ext}")
        maps = ["-map", "0:v:0", "-map", "0:a:0?"] if is_video_format(target) else ["-map", "0:a:0"]
        args = ["-ss", f"{start:.3f}", "-i", src, "-t", f"{dur:.3f}"] + maps + enc + [out]
    try:
        run_ffmpeg(args, job, dur)
    except BaseException:
        _remove(out)
        raise
    return out


# -------------------------------------------------------------------- merge
def _ffmeta(chapters):
    lines = [";FFMETADATA1"]
    for c in chapters:
        title = c.title.replace("\\", "\\\\").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#") \
            .replace("\n", " ")
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(c.start * 1000)}", f"END={int(c.end * 1000)}",
                  f"title={title}"]
    return "\n".join(lines) + "\n"


def _concat_list(paths):
    return "".join("file '" + Path(p).resolve().as_posix().replace("'", "'\\''") + "'\n" for p in paths)


def merge(files, out_dir, name, fmt, quality, chapter_marks, job: Job):
    """Join files in the given order. fmt 'Same as inputs' copies without re-encoding when possible."""
    files = [str(f) for f in files]
    if len(files) < 2:
        raise MediaError("Add at least two files to merge.")
    infos = [probe(f) for f in files]
    total = sum(i.duration for i in infos) or 1
    all_audio = all(not i.has_video for i in infos)
    same = fmt in (None, "", "Same as inputs")
    sig = lambda i: (i.ext, i.audio_codec, i.video_codec, i.sample_rate, i.channels)  # noqa: E731
    uniform = len({sig(i) for i in infos}) == 1
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f".merge-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        if same and uniform:
            ext, parts, copy_note = infos[0].ext.lstrip("."), files, True
        else:
            target = fmt if not same else ("MP3" if all_audio else "MP4")
            if is_video_format(target) and all_audio:
                raise MediaError("These files have no video.")
            ext, enc = encoder(target, quality, "Original")
            parts, done = [], 0.0
            for n, (f, i) in enumerate(zip(files, infos)):
                p = tmp / f"{n:05d}.{ext}"
                maps = ["-map", "0:v:0", "-map", "0:a:0?"] if is_video_format(target) else ["-map", "0:a:0"]
                run_ffmpeg(["-i", f] + maps + enc + [p], job, i.duration, f"Converting {n + 1}/{len(files)} · ",
                           0.9 * done / total, 0.9 * i.duration / total)
                done += i.duration
                parts.append(str(p))
            copy_note = False
        job.report(0.92 if not copy_note else 0.05, "Joining…")
        lst = tmp / "list.txt"
        lst.write_text(_concat_list(parts), encoding="utf-8")
        out = unique_path(out_dir / f"{safe_name(name, 'merged')}.{ext}")
        args = ["-f", "concat", "-safe", "0", "-i", lst]
        if chapter_marks:
            marks, t = [], 0.0
            for f, i in zip(files, infos):
                marks.append(Chapter(t, t + i.duration, i.tags.get("title") or Path(f).stem))
                t += i.duration
            meta = tmp / "meta.txt"
            meta.write_text(_ffmeta(marks), encoding="utf-8")
            args += ["-i", meta, "-map_metadata", "1", "-map_chapters", "1"]
        args += ["-map", "0:a" if all_audio else "0", "-c", "copy"]
        if ext in ("m4b", "m4a"):
            args += ["-f", "ipod"]
        try:
            run_ffmpeg(args + [out], job, total, "Joining · ", 0.92 if not copy_note else 0.05,
                       0.08 if not copy_note else 0.95)
        except BaseException:
            _remove(out)
            raise
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------- chapters
def embed_chapters(src, chapters, out_dir, job: Job):
    """Write chapter markers into a copy of the file (no splitting, no re-encoding)."""
    info = probe(src)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out = unique_path(out_dir / f"{Path(src).stem} (chapters){info.ext}")
    tmp = Path(tempfile.mkdtemp(prefix="vg-meta-"))
    try:
        meta = tmp / "meta.txt"
        marks = [Chapter(c.start, c.end, c.title) for c in chapters]
        meta.write_text(_ffmeta(marks), encoding="utf-8")
        args = ["-i", src, "-i", meta, "-map", "0:a", "-map", "0:v?", "-map_metadata", "1", "-map_chapters", "1",
                "-c", "copy"]
        if info.ext in (".m4b", ".m4a"):
            args += ["-f", "ipod"]
        try:
            run_ffmpeg(args + [out], job, info.duration)
        except BaseException:
            _remove(out)
            raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def split_by_chapters(src, chapters, out_dir, fmt, quality, job: Job, name_numbers=True):
    """Cut a long file into one file per chapter in a single sequential pass.

    chapters: list of Chapter (only .start and .title are used; the first chapter always starts at 0).
    fmt: 'Same as source' (copy, instant, lossless) or any audio format name.
    """
    info = probe(src)
    if not info.has_audio:
        raise MediaError("This file has no audio.")
    chapters = sorted(chapters, key=lambda c: c.start)
    cuts = [c.start for c in chapters[1:] if 0.5 < c.start < info.duration - 0.5]
    chapters = chapters[:1] + [c for c in chapters[1:] if 0.5 < c.start < info.duration - 0.5]
    if not chapters:
        raise MediaError("There are no chapters to split.")
    same = fmt in (None, "", "Same as source")
    src_ext = info.ext.lstrip(".")
    if same and src_ext in MUXER:
        ext, enc = src_ext, ["-c:a", "copy"]
        seg_fmt = MUXER[src_ext]
    else:
        target = "MP3" if same else fmt
        ext, enc = encoder(target, quality, "Original")
        enc = [a for a in enc if a not in ("-f", "ipod", "adts")]
        seg_fmt = MUXER[ext]
        if ext == "m4b":
            ext = "m4b"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f".split-{uuid.uuid4().hex[:8]}"
    tmp.mkdir()
    try:
        args = ["-i", src, "-map", "0:a:0", "-vn", "-map_chapters", "-1", "-map_metadata", "0"] + enc
        if cuts:
            args += ["-f", "segment", "-segment_times", ",".join(f"{t:.3f}" for t in cuts), "-segment_format",
                     seg_fmt, "-reset_timestamps", "1", tmp / f"seg%05d.{ext}"]
        else:
            args += [tmp / f"seg00000.{ext}"]
        run_ffmpeg(args, job, info.duration, "Splitting · ")
        segs = sorted(tmp.glob(f"seg*.{ext}"))
        if len(segs) != len(chapters):
            raise MediaError(f"Expected {len(chapters)} parts but ffmpeg made {len(segs)}.")
        width = max(2, len(str(len(chapters))))
        results = []
        for n, (seg, ch) in enumerate(zip(segs, chapters), 1):
            title = safe_name(ch.title, f"Chapter {n}")
            fname = f"{n:0{width}d} - {title}.{ext}" if name_numbers else f"{title}.{ext}"
            dest = unique_path(out_dir / fname)
            shutil.move(str(seg), str(dest))
            results.append(dest)
        return results
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
