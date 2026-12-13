"""Optional offline speech check (whisper.cpp) used to confirm spoken chapter headings.

Only short clips near candidate chapter breaks are listened to, never the whole book.
"""
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from .media import Job, ffmpeg_exe
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, app_dir, find_tool

_NUM = (r"(?:\d{1,3}|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
        r"fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
        r"hundred|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|[ivxlc]{1,6})"
        r"(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?")
HEADING_RE = re.compile(
    rf"\b(chapter|part|book|section)\s+({_NUM})\b|"
    r"\b(prologue|epilogue|prelude|preface|foreword|introduction|interlude|afterword|appendix|"
    r"acknowledg(?:e)?ments?|dedication)\b", re.I)


def find_whisper():
    """-> (exe, model) or None."""
    name = "whisper-cli.exe" if IS_WINDOWS else "whisper-cli"
    exe = None
    for d in (app_dir() / "bin" / "whisper", app_dir() / "whisper", app_dir() / "bin", app_dir()):
        if (d / name).is_file():
            exe = str(d / name)
            break
    if not exe:
        exe = shutil.which("whisper-cli")
    if not exe:
        return None
    for d in (app_dir() / "bin" / "models", app_dir() / "models", app_dir() / "bin" / "whisper"):
        for m in sorted(d.glob("ggml-*.bin")) if d.exists() else []:
            return exe, str(m)
    return None


def available() -> bool:
    return find_whisper() is not None


def _short_title(rest: str):
    """A short capitalised phrase right after the heading ('The Storm') is kept as the chapter title."""
    rest = rest.lstrip(" .,:;-\u2013\u2014")
    sentence = re.split(r"[.!?]", rest)[0].strip(" ,:;\"'")
    words = sentence.split()
    if not 1 <= len(words) <= 5:
        return ""
    if any(len(w) > 2 and not w[0].isupper() for w in words):
        return ""        # looks like a normal sentence, not a title
    return sentence


def heading_in(text: str):
    """Return a heading like 'Chapter 12 - The Storm' if the text starts with one, else None."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    m = HEADING_RE.search(t[:90])
    if not m:
        return None
    if m.group(1):
        head = f"{m.group(1).capitalize()} {m.group(2).title() if not m.group(2).isdigit() else m.group(2)}"
    else:
        head = m.group(3).capitalize()
    title = _short_title(t[m.end():])
    return f"{head} - {title}" if title else head


def listen(path, at, job: Job, seconds=14, threads=2) -> str:
    """Transcribe `seconds` of audio starting at `at` seconds."""
    w = find_whisper()
    if not w:
        return ""
    exe, model = w
    with tempfile.TemporaryDirectory(prefix="vg-snip-") as d:
        wav = Path(d) / "s.wav"
        r = subprocess.run(
            [ffmpeg_exe(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-ss", f"{max(0, at):.2f}",
             "-t", str(seconds), "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", str(wav)],
            capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=120)
        job.check()
        if r.returncode != 0 or not wav.exists():
            return ""
        p = subprocess.Popen([exe, "-m", model, "-f", str(wav), "-nt", "-np", "-l", "auto", "-t", str(threads)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                             errors="replace", creationflags=CREATE_NO_WINDOW)
        job.attach(p)
        try:
            out, _ = p.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            p.kill()
            return ""
        finally:
            job.detach(p)
        return (out or "").strip()
