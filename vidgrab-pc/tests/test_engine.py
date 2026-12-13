import http.server
import socketserver
import subprocess
import threading
import time
from pathlib import Path

import pytest

from vidgrab import engine
from vidgrab.manager import Manager, Settings


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("www")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=320x240:rate=15",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-shortest", "-pix_fmt", "yuv420p", str(root / "clip.mp4")],
        check=True)

    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(root), **k)

        def log_message(self, *a):
            pass

    srv = socketserver.TCPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/clip.mp4"
    srv.shutdown()


def wait(m, it, states, timeout=60):
    t = time.time()
    while time.time() - t < timeout:
        if it.status in states:
            return
        time.sleep(0.2)
    raise AssertionError(f"timeout, status={it.status} err={it.error}")


def test_extract_urls():
    assert engine.extract_urls("see https://a.com/x, and (https://b.org/y)") == ["https://a.com/x", "https://b.org/y"]


def test_download_video_and_audio(server, tmp_path):
    s = Settings(folder=str(tmp_path / "out"), incognito=False)
    m = Manager(s, tmp_path / "state.json")
    v = m.add(server, kind="Video (MP4)", quality="720p")
    a = m.add(server, kind="Audio (MP3)")
    wait(m, v, ("done", "error"))
    wait(m, a, ("done", "error"))
    assert v.status == "done", v.error
    assert a.status == "done", a.error
    assert Path(v.filepath).exists() and v.filepath.endswith(".mp4")
    assert Path(a.filepath).exists() and a.filepath.endswith(".mp3")
    m.shutdown()
    m2 = Manager(s, tmp_path / "state.json")   # persistence
    assert {i.status for i in m2.items} == {"done"}
    m2.shutdown()


def test_cancel_and_error(tmp_path):
    s = Settings(folder=str(tmp_path / "out"))
    m = Manager(s, tmp_path / "state.json")
    bad = m.add("http://127.0.0.1:9/nothing.mp4")
    wait(m, bad, ("error",))
    assert bad.error
    m.resume(bad.id)
    m.cancel(bad.id)
    wait(m, bad, ("cancelled", "error"))
    m.shutdown()


def test_incognito_keeps_no_history(server, tmp_path):
    s = Settings(folder=str(tmp_path / "out"), incognito=True)
    state = tmp_path / "state.json"
    state.write_text("[]")                      # a leftover file from before must be removed
    m = Manager(s, state)
    it = m.add(server, kind="Video (MP4)", quality="360p")
    wait(m, it, ("done", "error"))
    assert it.status == "done", it.error
    time.sleep(1.2)
    assert not state.exists()                   # nothing was written while running
    assert Path(it.filepath).exists()           # but the downloaded file is there
    m.shutdown()
    assert not state.exists()
    assert Manager(s, state).items == []        # a new session starts empty
    assert not any(p.name.startswith(".part-") for p in (tmp_path / "out").iterdir())
