import re
import socketserver
import http.server
import threading
import time
from pathlib import Path

import pytest

from vidgrab import filedl
from vidgrab.manager import Manager, Settings

DATA = bytes(range(256)) * 4096          # 1 MiB
PAGE = b"<html><body>Please log in</body></html>"


class H(http.server.BaseHTTPRequestHandler):
    slow = False

    def log_message(self, *a):
        pass

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        if self.path.startswith("/page"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            if not head:
                self.wfile.write(PAGE)
            return
        if self.path.startswith("/missing"):
            self.send_error(404)
            return
        if self.path.startswith("/redir"):
            self.send_response(302)
            self.send_header("Location", "/dl?x=1")
            self.end_headers()
            return
        start = 0
        m = re.match(r"bytes=(\d+)-", self.headers.get("Range", ""))
        if m and not self.path.startswith("/norange"):
            start = int(m.group(1))
        body = DATA[start:]
        self.send_response(206 if start else 200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(DATA) - 1}/{len(DATA)}")
        if self.path.startswith("/dl"):
            self.send_header("Content-Disposition", 'attachment; filename="My Book (2nd ed).epub"')
        self.end_headers()
        if head:
            return
        try:
            for i in range(0, len(body), 16384):
                self.wfile.write(body[i:i + 16384])
                if H.slow:
                    time.sleep(0.03)
        except (BrokenPipeError, ConnectionResetError):
            pass


@pytest.fixture(scope="module")
def base():
    class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    srv = S(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_helpers():
    assert filedl.looks_like_file("https://x.org/a/b/Book.PDF?dl=1")
    assert filedl.looks_like_file("https://x.org/app.apk")
    assert not filedl.looks_like_file("https://youtube.com/watch?v=1")
    assert filedl.category_for("a.epub") == "Book" and filedl.category_for("a.apk") == "App"
    assert filedl.parse_rate("2M") == 2 * 1024 ** 2 and filedl.parse_rate("500k") == 500 * 1024
    assert filedl.parse_rate("") == 0


def test_download_uses_content_disposition_name(base, tmp_path):
    out = filedl.download(base + "/dl?id=7", tmp_path / "s")
    assert Path(out).name == "My Book (2nd ed).epub" and Path(out).read_bytes() == DATA


def test_follows_redirect_and_name_hint(base, tmp_path):
    out = filedl.download(base + "/redir", tmp_path / "s", hint="Nice Name.epub")
    assert Path(out).name == "Nice Name.epub" and Path(out).read_bytes() == DATA


def test_html_page_and_404_are_friendly_errors(base, tmp_path):
    with pytest.raises(filedl.DownloadError, match="web page"):
        filedl.download(base + "/page", tmp_path / "a")
    with pytest.raises(filedl.DownloadError, match="404"):
        filedl.download(base + "/missing.pdf", tmp_path / "b")


def test_probe(base):
    assert filedl.probe(base + "/dl")["is_file"]
    assert not filedl.probe(base + "/page")["is_file"]
    assert not filedl.probe("http://127.0.0.1:9/x")["ok"]


def test_resume_after_stop(base, tmp_path):
    H.slow = True
    try:
        stage, seen = tmp_path / "s", []
        stop = {"v": False}

        def prog(done, total, speed, eta):
            seen.append(done)
            if done > 300_000:
                stop["v"] = True

        with pytest.raises(filedl.Stopped):
            filedl.download(base + "/dl", stage, should_stop=lambda: stop["v"], on_progress=prog)
        part = (stage / "tmp" / "data.part").stat().st_size
        assert 0 < part < len(DATA)
        H.slow = False
        out = filedl.download(base + "/dl", stage)
        assert Path(out).read_bytes() == DATA                 # resumed, byte-perfect
    finally:
        H.slow = False


def test_server_without_range_restarts_cleanly(base, tmp_path):
    stage = tmp_path / "s"
    (stage / "tmp").mkdir(parents=True)
    (stage / "tmp" / "data.part").write_bytes(b"garbage" * 100)
    (stage / "tmp" / "name.txt").write_text("x.bin")
    out = filedl.download(base + "/norange", stage)
    assert Path(out).read_bytes() == DATA


def test_speed_limit(base, tmp_path):
    t = time.time()
    filedl.download(base + "/dl", tmp_path / "s", limit=512 * 1024)     # 1 MiB at 512 KiB/s ≈ 2 s
    assert time.time() - t > 1.2


def wait(it, states, to=30):
    t = time.time()
    while time.time() - t < to and it.status not in states:
        time.sleep(0.1)
    assert it.status in states, (it.status, it.error)


def test_manager_file_item_pause_resume(base, tmp_path):
    s = Settings(folder=str(tmp_path / "out"), incognito=True, limit_rate="400K")
    m = Manager(s, tmp_path / "st.json")
    it = m.add_file(base + "/dl", title="Great Book", category="Book", source="test")
    wait(it, ("downloading",))
    time.sleep(0.8)
    m.pause(it.id)
    wait(it, ("paused",))
    assert 0 < it.downloaded < len(DATA)
    s.limit_rate = ""
    m.resume(it.id)
    wait(it, ("done",))
    p = Path(it.filepath)
    assert p.parent.name == "Books" and p.name == "My Book (2nd ed).epub" and p.read_bytes() == DATA
    assert not [x for x in p.parent.iterdir() if x.name.startswith(".part")]
    m.shutdown()


def test_manager_file_error_and_cancel(base, tmp_path):
    s = Settings(folder=str(tmp_path / "out"), incognito=True)
    m = Manager(s, tmp_path / "st.json")
    bad = m.add_file(base + "/missing.apk")
    wait(bad, ("error",))
    assert "404" in bad.error
    m.shutdown()


def test_incognito_wipes_unfinished_file(base, tmp_path):
    s = Settings(folder=str(tmp_path / "out"), incognito=True, limit_rate="200K")
    m = Manager(s, tmp_path / "st.json")
    it = m.add_file(base + "/dl")
    wait(it, ("downloading",))
    time.sleep(0.6)
    m.shutdown()
    assert not any(p.name.startswith(".part") for p in (tmp_path / "out").rglob("*"))
