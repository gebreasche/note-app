"""Download queue: items, settings, persistence and worker threads."""
import json
import os
import shutil
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import engine, filedl
from .paths import data_dir


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def default_folder() -> str:
    return str(Path.home() / "Downloads" / "VidGrab")


@dataclass
class Settings:
    folder: str = field(default_factory=default_folder)
    max_concurrent: int = 3
    limit_rate: str = ""          # e.g. "2M" (yt-dlp syntax); empty = unlimited
    default_kind: str = engine.KINDS[0]
    default_quality: str = "1080p"
    subtitles: bool = False
    cookies_browser: str = "none"
    theme: str = "dark"
    watch_clipboard: bool = True
    incognito: bool = True        # keep no history: nothing about downloads is saved to disk

    @classmethod
    def load(cls, path: Path):
        s = cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            for f in fields(cls):
                if f.name in raw:
                    setattr(s, f.name, raw[f.name])
        except Exception:
            pass
        return s

    def save(self, path: Path):
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")


# queued, scheduled, downloading, processing, paused, done, error, cancelled
ACTIVE = ("downloading", "processing")


@dataclass
class Item:
    url: str
    title: str = ""
    thumb: str = ""
    kind: str = engine.KINDS[0]
    quality: str = "Best"
    subfolder: str = ""
    start_at: float = 0.0         # unix time; 0 = start as soon as possible
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = "queued"
    progress: float = 0.0         # 0..1 of the current stream
    phase: str = ""               # "Video", "Audio", "Converting"...
    downloaded: float = 0.0
    total: float = 0.0
    speed: float = 0.0
    eta: float = 0.0
    filepath: str = ""
    error: str = ""
    added: float = field(default_factory=time.time)
    stage: str = ""               # temp folder holding partial files
    filename: str = ""            # preferred file name (plain file downloads)
    category: str = ""            # Book | App | File (plain file downloads)
    source: str = ""              # where it came from, e.g. Project Gutenberg

    def to_dict(self):
        return asdict(self)


class Manager:
    def __init__(self, settings: Settings, state_path: Path = None):
        self.settings = settings
        self.state_path = state_path or (data_dir() / "state.json")
        self.items = []
        self.lock = threading.RLock()
        self._procs = {}
        self._stop = {}               # item id -> "pause" | "cancel"
        self._events = {}             # item id -> threading.Event (plain file downloads)
        self._dirty = False
        self._closing = False
        self._load()
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- persistence -------------------------------------------------
    def _load(self):
        if self.settings.incognito:
            self._forget_state()
            return
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return
        names = {f.name for f in fields(Item)}
        for d in raw:
            it = Item(**{k: v for k, v in d.items() if k in names})
            if it.status in ACTIVE or it.status == "queued":
                it.status = "paused"   # never auto-start after a restart
                it.speed = it.eta = 0
            self.items.append(it)

    def _forget_state(self):
        try:
            self.state_path.unlink()
        except OSError:
            pass

    def _save(self):
        if self.settings.incognito:
            self._forget_state()      # incognito: never write the download list to disk
            return
        with self.lock:
            data = [i.to_dict() for i in self.items]
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _touch(self):
        self._dirty = True

    # ---- public API --------------------------------------------------
    def get(self, item_id):
        with self.lock:
            return next((i for i in self.items if i.id == item_id), None)

    def add(self, url, title="", thumb="", kind=None, quality=None, subfolder="", start_at=0.0):
        it = Item(
            url=url, title=title or url, thumb=thumb or "",
            kind=kind or self.settings.default_kind,
            quality=quality or self.settings.default_quality,
            subfolder=subfolder, start_at=start_at,
        )
        if start_at and start_at > time.time():
            it.status = "scheduled"
        with self.lock:
            self.items.append(it)
        self._touch()
        return it

    def add_file(self, url, title="", filename="", category="", source="", thumb="", subfolder=None, start_at=0.0):
        """Queue a plain file download (book, program, APK, archive…)."""
        name = filename or Path(filedl.urllib.parse.unquote(filedl.urllib.parse.urlparse(url).path)).name
        cat = category or filedl.category_for(name or url)
        it = Item(url=url, title=title or name or url, thumb=thumb or "", kind="File", quality="",
                  subfolder={"Book": "Books", "App": "Apps"}.get(cat, "Files") if subfolder is None else subfolder,
                  filename=filename, category=cat, source=source, start_at=start_at)
        if start_at and start_at > time.time():
            it.status = "scheduled"
        with self.lock:
            self.items.append(it)
        self._touch()
        return it

    def pause(self, item_id):
        it = self.get(item_id)
        if not it:
            return
        if it.status in ACTIVE:
            self._stop[item_id] = "pause"
            self._kill(item_id)
        elif it.status in ("queued", "scheduled"):
            it.status = "paused"
        self._touch()

    def resume(self, item_id):
        it = self.get(item_id)
        if it and it.status in ("paused", "error", "cancelled", "scheduled"):
            it.status, it.error, it.start_at = "queued", "", 0.0
            self._touch()

    retry = resume

    def cancel(self, item_id):
        it = self.get(item_id)
        if not it:
            return
        if it.status in ACTIVE:
            self._stop[item_id] = "cancel"
            self._kill(item_id)
        elif it.status not in ("done", "cancelled"):
            it.status = "cancelled"
        self._touch()

    def remove(self, item_id, delete_file=False):
        it = self.get(item_id)
        if not it:
            return
        if it.status in ACTIVE:
            self._stop[item_id] = "cancel"
            self._kill(item_id)
        if delete_file and it.filepath:
            try:
                os.remove(it.filepath)
            except OSError:
                pass
        with self.lock:
            self.items = [i for i in self.items if i.id != item_id]
        if it.status != "done" and (it.status in ACTIVE or self.settings.incognito):
            threading.Timer(1.5, self._wipe_stage, args=(it,)).start()
        self._touch()

    def pause_all(self):
        for it in list(self.items):
            self.pause(it.id)

    def resume_all(self):
        for it in list(self.items):
            if it.status == "paused":
                self.resume(it.id)

    def clear_finished(self):
        with self.lock:
            self.items = [i for i in self.items if i.status not in ("cancelled",)]
        self._touch()

    def clear_done(self):
        """Remove finished downloads from the list (the files stay on disk)."""
        with self.lock:
            self.items = [i for i in self.items if i.status != "done"]
        self._touch()

    def clear_all(self):
        """Forget everything: stop all downloads, delete partial files, empty the lists."""
        for it in list(self.items):
            self.remove(it.id)
            self._wipe_stage(it)
        self._touch()

    def set_incognito(self, on: bool):
        self.settings.incognito = on
        if on:
            self._forget_state()
        else:
            self._touch()

    @staticmethod
    def _wipe_stage(it):
        if it.stage and it.status != "done":
            shutil.rmtree(it.stage, ignore_errors=True)

    def shutdown(self):
        self._closing = True
        procs = list(self._procs.items())
        for item_id in [i for i, _ in procs] + list(self._events):
            self._stop[item_id] = "pause"
            self._kill(item_id)
        for _, proc in procs:
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        for _ in range(50):               # let plain-file downloads close their files
            if not self._events:
                break
            time.sleep(0.1)
        if self.settings.incognito:
            for it in list(self.items):
                self._wipe_stage(it)      # no leftovers of unfinished downloads
            self._forget_state()
            return
        try:
            self._save()
        except Exception:
            pass

    # ---- internals ---------------------------------------------------
    def _kill(self, item_id):
        p = self._procs.get(item_id)
        if p:
            engine.kill_tree(p)
        ev = self._events.get(item_id)
        if ev:
            ev.set()

    def _loop(self):
        while not self._closing:
            try:
                self._schedule()
                if self._dirty:
                    self._dirty = False
                    self._save()
            except Exception:
                pass
            time.sleep(0.5)

    def _schedule(self):
        now = time.time()
        with self.lock:
            for it in self.items:
                if it.status == "scheduled" and it.start_at <= now:
                    it.status = "queued"
            active = sum(1 for i in self.items if i.status in ACTIVE)
            for it in self.items:
                if active >= self.settings.max_concurrent:
                    break
                if it.status == "queued":
                    it.status = "downloading"
                    it.phase = "Starting"
                    active += 1
                    threading.Thread(target=self._run, args=(it,), daemon=True).start()

    def _run(self, it: Item):
        folder = Path(self.settings.folder)
        if it.subfolder:
            folder = folder / "".join(c for c in it.subfolder if c not in '<>:"/\\|?*').strip()
        if it.kind == "File":
            return self._run_file(it, folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            stage = folder / (".part-" + it.id)
            it.stage = str(stage)
            args = engine.build_download_args(it, self.settings, stage)
            proc = engine.start_process(args, it.url)
        except Exception as e:
            it.status, it.error = "error", str(e)
            self._touch()
            return
        self._procs[it.id] = proc
        tail = []
        got_file = False
        try:
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("VGP|"):
                    self._on_progress(it, line.split("|")[1:])
                elif line.startswith("VGPP|"):
                    it.status, it.phase, it.speed, it.eta = "processing", "Converting", 0, 0
                elif line.startswith("VGT|"):
                    if it.title == it.url or not it.title:
                        it.title = line[4:]
                elif line.startswith("VGF|"):
                    it.filepath, got_file = line[4:], True
                elif line:
                    tail.append(line)
                    tail = tail[-30:]
            proc.wait()
        finally:
            self._procs.pop(it.id, None)

        reason = self._stop.pop(it.id, None)
        it.speed = it.eta = 0
        if reason == "pause":
            it.status = "paused"
        elif reason == "cancel":
            it.status = "cancelled"
        elif proc.returncode == 0:
            try:
                it.filepath = self._publish(stage, folder, it.filepath)
                it.status, it.progress, it.phase = "done", 1.0, "Done"
            except Exception as e:  # noqa: BLE001
                it.status, it.error = "error", f"Could not save the file: {e}"
        else:
            it.status = "error"
            it.error = engine.last_error("\n".join(tail)) or "Download failed."
        self._touch()
        if it.status in ("done", "cancelled"):
            shutil.rmtree(stage, ignore_errors=True)   # partial files are only kept for resume

    def _run_file(self, it: Item, folder: Path):
        stage = folder / (".part-" + it.id)
        it.stage = str(stage)
        stop = threading.Event()
        self._events[it.id] = stop
        it.phase = "Downloading"

        def progress(done, total, speed, eta):
            it.downloaded, it.total, it.speed, it.eta = done, total or 0, speed, eta
            it.progress = min(1.0, done / total) if total else 0.0
            it.status = "downloading"

        error, path = "", ""
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = filedl.download(it.url, stage, it.filename, filedl.parse_rate(self.settings.limit_rate),
                                   stop.is_set, progress)
        except filedl.Stopped:
            pass
        except Exception as e:  # noqa: BLE001
            error = str(e) or e.__class__.__name__
        finally:
            self._events.pop(it.id, None)
        reason = self._stop.pop(it.id, None)
        it.speed = it.eta = 0
        if reason == "pause":
            it.status = "paused"
        elif reason == "cancel":
            it.status = "cancelled"
        elif error:
            it.status, it.error = "error", error
        elif path:
            try:
                it.filepath = self._publish(stage, folder, path)
                it.status, it.progress, it.phase = "done", 1.0, "Done"
            except Exception as e:  # noqa: BLE001
                it.status, it.error = "error", f"Could not save the file: {e}"
        else:
            it.status = "paused"
        self._touch()
        if it.status in ("done", "cancelled"):
            shutil.rmtree(stage, ignore_errors=True)

    @staticmethod
    def _publish(stage: Path, folder: Path, main_file: str) -> str:
        """Move finished files from the staging folder to the download folder (never overwriting)."""
        done = stage / "done"
        main_name = Path(main_file).name if main_file else ""
        result = ""
        for f in sorted(done.iterdir()) if done.exists() else []:
            dest = folder / f.name
            n = 1
            while dest.exists():
                dest = folder / f"{f.stem} ({n}){f.suffix}"
                n += 1
            shutil.move(str(f), str(dest))
            if f.name == main_name or not result:
                result = str(dest)
        if not result:
            raise RuntimeError("no output file was produced")
        return result

    def _on_progress(self, it, p):
        p = p + [""] * (6 - len(p))
        done, total, est, speed, eta, vcodec = _num(p[0]), _num(p[1]), _num(p[2]), _num(p[3]), _num(p[4]), p[5]
        total = total or est
        if done is not None:
            it.downloaded = done
        if total:
            it.total = total
            it.progress = min(1.0, (done or 0) / total)
        it.speed = speed or 0
        it.eta = eta or 0
        it.status = "downloading"
        if vcodec:
            it.phase = "Audio" if vcodec == "none" else "Video"
