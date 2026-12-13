"""Offline speech-to-text with whisper.cpp: English, Amharic, mixed English/Amharic, and ~95 other languages.

Long audio is cut at natural pauses into pieces of at most ~28 s, handled in blocks of ~20 minutes, so a file of any
length (tested design target: 70 h audiobooks) needs only a little disk space and memory. In "mixed" mode every piece
is language-checked (Amharic or English) and transcribed in its own language.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

from . import chapters, filedl, speech
from .media import Cancelled, Job, MediaError, ffmpeg_exe, fmt_hms, probe, run_ffmpeg, safe_name, unique_path
from .paths import CREATE_NO_WINDOW, IS_WINDOWS, app_dir, data_dir

HF = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"
# label -> (file, size text)
MODELS = {
    "Large v3 — best accuracy (1.1 GB)": ("ggml-large-v3-q5_0.bin", "1.1 GB"),
    "Large v3 full precision — maximum accuracy, slowest (3.1 GB)": ("ggml-large-v3.bin", "3.1 GB"),
    "Large v3 Turbo — nearly as good, much faster (0.6 GB)": ("ggml-large-v3-turbo-q5_0.bin", "0.6 GB"),
    "Medium — balanced (0.5 GB)": ("ggml-medium-q5_0.bin", "0.5 GB"),
}
DEFAULT_MODEL = next(iter(MODELS))

MODE_MIXED = "Auto — Amharic and English mixed"
MODE_EN = "English only"
MODE_AM = "Amharic only"
MODE_OTHER = "Other language…"
MODES = [MODE_MIXED, MODE_EN, MODE_AM, MODE_OTHER]
MIXED_LANGS = ("am", "en")

LANGS = {  # name -> whisper code (the commonly used ones; Whisper knows more)
    "Afrikaans": "af", "Arabic": "ar", "Chinese": "zh", "Dutch": "nl", "French": "fr", "German": "de",
    "Hebrew": "he", "Hindi": "hi", "Italian": "it", "Japanese": "ja", "Korean": "ko", "Oromo": "om",
    "Persian": "fa", "Polish": "pl", "Portuguese": "pt", "Russian": "ru", "Somali": "so", "Spanish": "es",
    "Swahili": "sw", "Tigrinya": "ti", "Turkish": "tr", "Ukrainian": "uk", "Urdu": "ur", "Vietnamese": "vi",
}
OUTPUTS = ["TXT", "SRT", "VTT", "DOCX"]

SEG_MIN, SEG_MAX = 8.0, 28.0
BLOCK_SECONDS = 20 * 60
BATCH = 40          # files per whisper-cli call (keeps the Windows command line short)


@dataclass
class Seg:
    start: float
    end: float
    lang: str
    text: str
    translation: str = ""


# ------------------------------------------------------------------ engine / model files
def whisper_exe():
    name = "whisper-cli.exe" if IS_WINDOWS else "whisper-cli"
    for d in (app_dir() / "bin" / "whisper", app_dir() / "whisper", app_dir() / "bin", app_dir()):
        if (d / name).is_file():
            return str(d / name)
    return shutil.which("whisper-cli")


def models_dir():
    d = data_dir() / "models"
    d.mkdir(parents=True, exist_ok=True)
    return d


def model_path(label):
    f = MODELS[label][0]
    for d in (data_dir() / "models", app_dir() / "bin" / "models", app_dir() / "models"):
        if (d / f).is_file():
            return str(d / f)
    return None


def download_model(label, job: Job):
    """Download once (resumable) into the app's data folder. Returns the model path."""
    fname = MODELS[label][0]
    dest = models_dir() / fname
    if dest.exists():
        return str(dest)
    stage = models_dir() / f".part-{fname}"

    def prog(done, total, speed, eta):
        job.report(done / total if total else 0.0,
                   f"Downloading speech model… {done / 1e6:.0f} of {total / 1e6:.0f} MB"
                   + (f" · {fmt_hms(eta)} left" if eta else ""))

    try:
        got = filedl.download(HF + fname, stage, fname, 0.0, lambda: job.cancelled, prog)
    except filedl.Stopped:
        raise Cancelled()
    except filedl.DownloadError as e:
        raise MediaError(str(e))
    shutil.move(str(got), str(dest))
    shutil.rmtree(stage, ignore_errors=True)
    return str(dest)


def detector_model(main_model):
    """A small, fast model for the Amharic/English check (falls back to the main model)."""
    found = speech.find_whisper()
    return found[1] if found else main_model


# ------------------------------------------------------------------ cutting plan
def plan_segments(gaps, duration, seg_min=SEG_MIN, seg_max=SEG_MAX):
    """Cut a recording into pieces of at most seg_max seconds, preferring to cut in the middle of a pause."""
    mids = sorted((a + b) / 2 for a, b in gaps)
    out, start, i = [], 0.0, 0
    while duration - start > 0.3:
        if duration - start <= seg_max:
            out.append((start, duration))
            break
        while i < len(mids) and mids[i] <= start + seg_min:
            i += 1
        j, best = i, None
        while j < len(mids) and mids[j] <= start + seg_max:
            best = mids[j]
            j += 1
        end = best if best is not None else start + seg_max
        out.append((start, end))
        start = end
    return out


def group_blocks(segs, block_seconds=BLOCK_SECONDS):
    blocks, cur = [], []
    for s in segs:
        if cur and s[1] - cur[0][0] > block_seconds:
            blocks.append(cur)
            cur = []
        cur.append(s)
    if cur:
        blocks.append(cur)
    return blocks


# ------------------------------------------------------------------ whisper-cli calls
def _threads():
    return max(2, min(16, (os.cpu_count() or 4)))


def _run(cmd, job: Job, cwd):
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW)
    job.attach(p)
    try:
        out, _ = p.communicate()
    finally:
        job.detach(p)
        if p.poll() is None:
            from .engine import kill_tree
            kill_tree(p)
    job.check()
    return p.returncode, out or ""


_DET = re.compile(r"auto-detected language:\s*([a-z]{2,3})\s*\(p\s*=\s*([\d.]+)\)", re.I)


def detect_languages(exe, model, files, cwd, job: Job):
    """-> [(code, probability)] in file order (None where nothing could be detected)."""
    res = []
    for k in range(0, len(files), BATCH):
        chunk = files[k:k + BATCH]
        rc, out = _run([exe, "-m", model, "-dl", "-t", str(_threads())] + sum([["-f", f] for f in chunk], []),
                       job, cwd)
        found = [(m.group(1).lower(), float(m.group(2))) for m in _DET.finditer(out)]
        if len(found) != len(chunk):      # old/odd builds: ask one file at a time
            found = []
            for f in chunk:
                rc, out = _run([exe, "-m", model, "-dl", "-t", str(_threads()), "-f", f], job, cwd)
                m = _DET.search(out)
                found.append((m.group(1).lower(), float(m.group(2))) if m else (None, 0.0))
        res += found
    return res


def pick_languages(detected, allowed=MIXED_LANGS):
    """Keep only allowed languages; unsure / other pieces take the language of the previous piece.
    Before any piece is recognised they are left to the main model's own detection ('auto')."""
    langs, last = [], "auto"
    for code, _p in detected:
        if code in allowed:
            last = code
        langs.append(last)
    return langs


def transcribe_batch(exe, model, files, lang, task, cwd, job: Job):
    """-> {file: [(start_ms, end_ms, text)]}"""
    out = {}
    for k in range(0, len(files), BATCH):
        chunk = files[k:k + BATCH]
        cmd = [exe, "-m", model, "-l", lang, "-oj", "-np", "-mc", "0", "-t", str(_threads())]
        if task == "translate":
            cmd.append("-tr")
        rc, log = _run(cmd + sum([["-f", f] for f in chunk], []), job, cwd)
        for f in chunk:
            jf = Path(cwd) / (f + ".json")
            if not jf.exists():
                if rc != 0:
                    tail = [l for l in log.splitlines() if l.strip()]
                    raise MediaError("Speech recognition failed: " + (tail[-1][:160] if tail else "unknown error"))
                out[f] = []
                continue
            data = json.loads(jf.read_text(encoding="utf-8", errors="replace") or "{}")
            out[f] = [(t["offsets"]["from"], t["offsets"]["to"], (t.get("text") or "").strip())
                      for t in data.get("transcription", [])]
    return out


def clean(segs):
    """Drop empty pieces and runaway repeats (a known Whisper failure on noise)."""
    out, run = [], 0
    for s in segs:
        if not s.text or not re.search(r"\w", s.text):
            continue
        if out and s.text == out[-1].text:
            run += 1
            if run >= 2:
                continue
        else:
            run = 0
        out.append(s)
    return out


# ------------------------------------------------------------------ main entry
def transcribe(src, mode, lang_code, model_label, task, job: Job):
    """-> list[Seg] for the whole file.  mode in MODES; lang_code used for MODE_OTHER; task 'transcribe'|'translate'."""
    exe = whisper_exe()
    if not exe:
        raise MediaError("The speech engine (whisper.cpp) is missing from this install.")
    model = model_path(model_label)
    if not model:
        raise MediaError("The speech model is not downloaded yet.")
    info = probe(src)
    if not info.has_audio:
        raise MediaError("This file has no audio.")
    dur = info.duration
    fixed = {MODE_EN: "en", MODE_AM: "am", MODE_OTHER: lang_code}.get(mode)
    det_model = detector_model(model) if fixed is None else None

    job.report(0.0, "Looking for pauses…")
    gaps = chapters.detect_silences(src, job.sub(0.0, 0.04), noise_db=-35, min_dur=0.3, duration=dur)
    segs = plan_segments(gaps, dur)
    blocks = group_blocks(segs)
    results, total = [], max(dur, 1.0)
    tmp_root = Path(tempfile.mkdtemp(prefix="vg-tr-"))
    try:
        for bi, block in enumerate(blocks):
            job.check()
            b0, b1 = block[0][0], block[-1][1]
            work = tmp_root / f"b{bi}"
            work.mkdir()
            cuts = [s[0] - b0 for s in block[1:]]
            args = ["-ss", f"{b0:.3f}", "-t", f"{b1 - b0:.3f}", "-i", str(src), "-map", "0:a:0", "-vn", "-ac", "1",
                    "-ar", "16000", "-c:a", "pcm_s16le"]
            if cuts:
                args += ["-f", "segment", "-segment_times", ",".join(f"{c:.3f}" for c in cuts), "-reset_timestamps",
                         "1", str(work / "s%05d.wav")]
            else:
                args += [str(work / "s00000.wav")]
            run_ffmpeg(args, job.sub(0, 0), b1 - b0)
            files = sorted(p.name for p in work.glob("s*.wav"))
            if len(files) != len(block):
                files, block = files[:len(block)], block[:len(files)]
            base = 0.04 + 0.96 * (b0 / total)
            span = 0.96 * ((b1 - b0) / total)
            job.report(base, f"Block {bi + 1} of {len(blocks)} · {fmt_hms(b0)}")
            if fixed is None:
                det = detect_languages(exe, det_model, files, str(work), job)
                langs = pick_languages(det)
            else:
                langs = [fixed] * len(files)
            by_lang = {}
            for f, lg in zip(files, langs):
                by_lang.setdefault(lg, []).append(f)
            for li, (lg, fs) in enumerate(by_lang.items()):
                job.report(base + span * 0.2, f"Block {bi + 1} of {len(blocks)} · {fmt_hms(b0)} · "
                                              f"{'Amharic' if lg == 'am' else 'English' if lg == 'en' else lg}")
                got = transcribe_batch(exe, model, fs, lg, task, str(work), job)
                for f in fs:
                    s0 = block[files.index(f)][0]
                    for a, b, text in got.get(f, []):
                        results.append(Seg(s0 + a / 1000.0, s0 + b / 1000.0, lg, text))
            shutil.rmtree(work, ignore_errors=True)
            job.report(base + span, f"Block {bi + 1} of {len(blocks)} done")
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)
    results.sort(key=lambda s: s.start)
    return clean(results)


# ------------------------------------------------------------------ writers
def _ts(t, comma=True):
    t = max(0.0, t)
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    ms = int(round((t - int(t)) * 1000))
    if ms == 1000:
        ms, s = 0, s + 1
    return f"{h:02d}:{m:02d}:{s:02d}{',' if comma else '.'}{ms:03d}"


def _both(s):
    return f"{s.text}\n{s.translation}" if s.translation else s.text


def write_txt(segs, path):
    paras, last_end = [], None
    for s in segs:
        line = _both(s)
        if last_end is None or s.start - last_end > 2.0 or not paras:
            paras.append([line])
        else:
            paras[-1].append(line)
        last_end = s.end
    Path(path).write_text("\n\n".join(" ".join(p) for p in paras) + "\n", encoding="utf-8")


def write_srt(segs, path):
    with open(path, "w", encoding="utf-8") as f:
        for i, s in enumerate(segs, 1):
            f.write(f"{i}\n{_ts(s.start)} --> {_ts(s.end)}\n{_both(s)}\n\n")


def write_vtt(segs, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        for s in segs:
            f.write(f"{_ts(s.start, False)} --> {_ts(s.end, False)}\n{_both(s)}\n\n")


def write_docx(segs, path, title=""):
    paras = []
    if title:
        paras.append(f'<w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr><w:r><w:t xml:space="preserve">{escape(title)}'
                     "</w:t></w:r></w:p>")
    cur, last_end = [], None
    groups = []
    for s in segs:
        if cur and s.start - last_end > 2.0:
            groups.append(cur)
            cur = []
        cur.append(s)
        last_end = s.end
    if cur:
        groups.append(cur)
    for g in groups:
        stamp = f'<w:r><w:rPr><w:color w:val="808080"/></w:rPr><w:t xml:space="preserve">[{_ts(g[0].start, False)[:8]}] </w:t></w:r>'
        body = []
        for s in g:
            body.append(f'<w:r><w:t xml:space="preserve">{escape(s.text)} </w:t></w:r>')
            if s.translation:
                body.append(f'<w:r><w:rPr><w:i/></w:rPr><w:t xml:space="preserve">({escape(s.translation)}) </w:t></w:r>')
        paras.append("<w:p>" + stamp + "".join(body) + "</w:p>")
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w='
           '"http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + "".join(paras) +
           "</w:body></w:document>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
                   'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
                   'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName='
                   '"/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.'
                   'document.main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
                   'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)


WRITERS = {"TXT": ("txt", write_txt), "SRT": ("srt", write_srt), "VTT": ("vtt", write_vtt)}


def save_outputs(segs, src, out_dir, formats):
    """-> list of written paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_name(Path(src).stem, "transcript")
    paths = []
    for fmt in formats:
        if fmt == "DOCX":
            p = unique_path(out_dir / f"{stem}.docx")
            write_docx(segs, p, Path(src).stem)
        else:
            ext, fn = WRITERS[fmt]
            p = unique_path(out_dir / f"{stem}.{ext}")
            fn(segs, p)
        paths.append(str(p))
    return paths


def transcribe_file(src, out_dir, mode, lang_code, model_label, task, formats, job: Job):
    segs = transcribe(src, mode, lang_code, model_label, task, job)
    if not segs:
        raise MediaError("No speech was found in this file.")
    return save_outputs(segs, src, out_dir, formats), segs
