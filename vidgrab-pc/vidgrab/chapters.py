"""Find chapters in long audiobooks: embedded markers, silence gaps, spoken headings."""
import re
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import speech
from .engine import kill_tree
from .media import Cancelled, Job, MediaError, ffmpeg_exe, probe
from .paths import CREATE_NO_WINDOW

MIN_SCAN_SILENCE = 1.0      # shortest gap kept while scanning; the slider filters from there
NOISE_LEVELS = {"Normal": -35, "Sensitive (quiet recordings)": -42, "Strict (noisy recordings)": -30}


@dataclass
class Cand:
    start: float                 # where the chapter begins (middle of the silent gap)
    silence: float = 0.0         # length of the gap in seconds (0 for embedded chapters)
    title: str = ""
    source: str = "silence"      # embedded | silence | speech
    heard: str = ""              # what was said right after the gap (if checked)
    include: bool = True


def detect_silences(path, job: Job, noise_db=-35, min_dur=MIN_SCAN_SILENCE, duration=0.0):
    """Scan the whole file once. Returns [(start, end)] of silent gaps."""
    cmd = [ffmpeg_exe(), "-hide_banner", "-nostdin", "-loglevel", "info", "-progress", "pipe:1", "-nostats",
           "-i", str(path), "-vn", "-sn", "-dn", "-map", "0:a:0", "-af",
           f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            errors="replace", creationflags=CREATE_NO_WINDOW)
    gaps, open_start, tail = [], [None], []

    def read_err():
        for line in proc.stderr:
            m = re.search(r"silence_start:\s*(-?[\d.]+)", line)
            if m:
                open_start[0] = max(0.0, float(m.group(1)))
                continue
            m = re.search(r"silence_end:\s*([\d.]+)", line)
            if m and open_start[0] is not None:
                gaps.append((open_start[0], float(m.group(1))))
                open_start[0] = None
                continue
            tail.append(line.strip())
            del tail[:-20]

    t = threading.Thread(target=read_err, daemon=True)
    t.start()
    job.attach(proc)
    import time
    started = time.time()
    try:
        for line in proc.stdout:
            if job.cancelled:
                break
            if line.startswith("out_time_us=") and duration:
                try:
                    done = int(line.split("=")[1]) / 1e6
                except ValueError:
                    continue
                frac = min(1.0, done / duration)
                el = time.time() - started
                eta = el * (1 - frac) / frac if frac > 0.01 else 0
                from .media import fmt_hms
                job.report(0.05 + 0.6 * frac, f"Listening for pauses… {frac * 100:.0f}%" +
                           (f" · {fmt_hms(eta)} left" if eta else ""))
        proc.wait()
        t.join(3)
    finally:
        job.detach(proc)
        if proc.poll() is None:
            kill_tree(proc)
    if job.cancelled:
        raise Cancelled()
    if proc.returncode != 0:
        raise MediaError(next((l for l in reversed(tail) if l), "Could not scan the audio."))
    if open_start[0] is not None and duration:
        gaps.append((open_start[0], duration))
    return gaps


def auto_min_silence(silences, duration):
    """Pick the gap length that best separates chapter breaks from ordinary pauses."""
    lens = sorted((s for s, _ in silences), reverse=True)
    if len(lens) < 4:
        return 2.0
    limit = max(3, int(len(lens) * 0.4))
    best, best_ratio = None, 1.0
    for i in range(min(limit, len(lens) - 1)):
        if lens[i + 1] <= 0:
            continue
        ratio = lens[i] / lens[i + 1]
        # a clear jump in gap length that still leaves a sensible number of chapters
        if ratio > best_ratio and lens[i] >= 2.0 and (i + 1) <= max(3, duration / 600):
            best, best_ratio = i, ratio
    if best is not None and best_ratio >= 1.3:
        return round((lens[best] + lens[best + 1]) / 2, 2)
    return 2.0


def candidates_from_gaps(gaps):
    out = []
    for a, b in gaps:
        out.append(Cand(start=(a + b) / 2, silence=b - a, source="silence"))
    return out


def select(cands, min_silence, min_chapter_len=60.0, duration=0.0):
    """Mark which candidates are used: long enough gap, and no tiny chapters."""
    last = 0.0
    for c in sorted(cands, key=lambda c: c.start):
        keep = (c.source == "embedded" or c.silence >= min_silence or bool(c.heard and c.source == "speech"))
        if keep and c.source != "embedded" and (
                c.start - last < min_chapter_len or (duration and duration - c.start < min_chapter_len)):
            keep = False
        c.include = keep
        if keep:
            last = c.start
    return cands


def find_chapters(path, job: Job, mode="auto", noise_db=-35, min_silence=None, use_speech=True,
                  min_chapter_len=60.0):
    """-> (info, [Cand], min_silence_used, note)

    mode: auto | embedded | silence
    """
    job.report(0.01, "Reading the file…")
    info = probe(path)
    if not info.has_audio:
        raise MediaError("This file has no audio.")
    emb = info.chapters
    if mode in ("auto", "embedded") and len(emb) >= 2:
        job.report(1.0, "Found chapters stored in the file")
        cands = [Cand(start=c.start, title=c.title, source="embedded") for c in emb]
        return info, cands, 0.0, f"Found {len(cands)} chapters stored inside the file."
    if mode == "embedded":
        raise MediaError("This file has no chapter markers stored in it.")

    gaps = detect_silences(path, job, noise_db, MIN_SCAN_SILENCE, info.duration)
    cands = candidates_from_gaps(gaps)
    ms = min_silence or auto_min_silence([(s.silence, 0) for s in cands], info.duration)
    note = ""
    if use_speech and speech.available() and cands:
        pool = [c for c in cands if c.silence >= max(1.2, ms * 0.7)]
        pool = sorted(sorted(pool, key=lambda c: -c.silence)[:700], key=lambda c: c.start)
        found = _verify(path, pool, job, info.duration)
        if found >= 3:
            for c in pool:
                if c.heard:
                    c.source = "speech"
            note = f"Confirmed {found} spoken chapter headings."
        else:
            note = "Speech check found few spoken headings, so pauses were used."
    elif use_speech and not speech.available():
        note = "Speech check is not installed; chapters were found from pauses only."
    select(cands, ms, min_chapter_len, info.duration)
    if any(c.source == "speech" for c in cands):
        # when headings were heard, trust them over plain pauses
        speech_count = sum(1 for c in cands if c.source == "speech")
        if speech_count >= 3:
            last = 0.0
            for c in sorted(cands, key=lambda c: c.start):
                c.include = (c.source == "speech" and c.start - last >= min_chapter_len / 2
                         and info.duration - c.start >= min_chapter_len / 2)
                if c.include:
                    last = c.start
    n = sum(1 for c in cands if c.include)
    job.report(1.0, "Done")
    return info, cands, ms, (note + f" {n + 1} chapters proposed.").strip()


def _verify(path, pool, job: Job, duration):
    done, found, lock = [0], [0], threading.Lock()

    def work(c):
        if job.cancelled:
            return
        text = speech.listen(path, c.start + c.silence / 2 - 0.3, job, 14)
        h = speech.heading_in(text)
        with lock:
            done[0] += 1
            if h:
                found[0] += 1
                c.heard, c.title = text[:80], h
            job.report(0.68 + 0.3 * done[0] / max(1, len(pool)),
                       f"Listening for chapter titles… {done[0]}/{len(pool)}")

    with ThreadPoolExecutor(max_workers=2) as ex:
        list(ex.map(work, pool))
    job.check()
    return found[0]
