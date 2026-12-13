import pytest

from vidgrab import store

GUT = {"count": 2, "results": [
    {"id": 1342, "title": "Pride and Prejudice", "authors": [{"name": "Austen, Jane"}], "languages": ["en"],
     "download_count": 123456,
     "formats": {"application/epub+zip": "https://www.gutenberg.org/ebooks/1342.epub3.images",
                 "application/x-mobipocket-ebook": "https://www.gutenberg.org/ebooks/1342.kf8.images",
                 "text/html": "https://www.gutenberg.org/ebooks/1342.html.images",
                 "text/plain; charset=us-ascii": "https://www.gutenberg.org/ebooks/1342.txt.utf-8",
                 "image/jpeg": "https://www.gutenberg.org/cache/epub/1342/pg1342.cover.medium.jpg",
                 "application/octet-stream": "https://www.gutenberg.org/cache/epub/1342/pg1342-h.zip"}},
    {"id": 2, "title": "No files", "authors": [], "languages": ["en"], "formats": {}}]}

ARCH_SEARCH = {"response": {"numFound": 2, "docs": [
    {"identifier": "prideandprejudice00aust", "title": "Pride and prejudice", "creator": ["Austen, Jane"], "downloads": 5000},
    {"identifier": "x2", "title": ["List title"], "creator": "Someone", "downloads": "12"}]}}
ARCH_META = {"metadata": {"title": "Pride"}, "files": [
    {"name": "book.pdf", "source": "original", "size": "3000000"},
    {"name": "book_text.pdf", "source": "derivative", "size": "9000000"},
    {"name": "book.epub", "source": "derivative", "size": "800000"},
    {"name": "book_meta.xml", "source": "original", "size": "10"},
    {"name": "book.torrent", "size": "5"}, {"name": "sub/dir.pdf", "size": "1"}]}

FD_SEARCH = {"apps": [{"name": "VLC", "summary": "Media player", "icon": "https://x/i.png",
                       "url": "https://f-droid.org/en/packages/org.videolan.vlc/"}, {"name": "broken"}]}
FD_PKG = {"packageName": "org.videolan.vlc", "suggestedVersionCode": 13050, "packages": [
    {"versionName": "3.5.4", "versionCode": 13050}, {"versionName": "3.5.3", "versionCode": 13040}]}

GH_SEARCH = {"items": [{"full_name": "a/tool", "stargazers_count": 1500, "description": "Handy tool",
                        "owner": {"avatar_url": "https://av/1"}, "html_url": "https://github.com/a/tool"},
                       {"full_name": "old/one", "archived": True}]}
GH_REL = [{"draft": False, "assets": [{"name": "tool-src.zip", "size": 5, "browser_download_url": "u0"}]},
          {"draft": False, "assets": [
              {"name": "tool-1.2-setup.exe", "size": 7340032, "browser_download_url": "https://gh/tool.exe"},
              {"name": "tool-1.2.apk", "size": 100, "browser_download_url": "https://gh/tool.apk"},
              {"name": "tool-1.2-debug.apk", "size": 100, "browser_download_url": "x"},
              {"name": "tool.zip", "size": 1000, "browser_download_url": "https://gh/tool.zip"}]}]


@pytest.fixture
def api(monkeypatch):
    def fake(url, timeout=25):
        if "gutendex" in url:
            return GUT
        if "advancedsearch" in url:
            return ARCH_SEARCH
        if "archive.org/metadata" in url:
            return ARCH_META
        if "search.f-droid" in url:
            return FD_SEARCH
        if "f-droid.org/api" in url:
            return FD_PKG
        if "search/repositories" in url:
            return GH_SEARCH
        if "/releases" in url:
            return GH_REL
        raise AssertionError(url)

    monkeypatch.setattr(store, "http_json", fake)


def test_gutenberg(api):
    r = store.search_gutenberg("pride", "en")
    assert len(r) == 1
    b = r[0]
    assert b.title == "Pride and Prejudice" and "Jane Austen" in b.subtitle and b.thumb.endswith(".jpg")
    labels = [o.label for o in b.options]
    assert labels == ["EPUB", "Kindle (MOBI)", "Plain text", "Web page (HTML)"]
    assert b.options[0].filename == "Pride and Prejudice.epub"


def test_archive_prefers_original_and_skips_junk(api):
    r = store.search_archive("pride", "eng")
    assert [x.title for x in r] == ["Pride and prejudice", "List title"]
    opts = r[0].fetch()
    assert [o.label.split(" ·")[0] for o in opts] == ["EPUB", "PDF"]
    pdf = opts[1]
    assert pdf.size == 3000000 and pdf.url.endswith("/book.pdf") and pdf.filename == "Pride and prejudice.pdf"


def test_archive_restricted(monkeypatch):
    monkeypatch.setattr(store, "http_json", lambda u, timeout=25: {"metadata": {"access-restricted-item": "true"}})
    with pytest.raises(store.StoreError, match="borrowed"):
        store.archive_options("x")


def test_search_books_combines_and_survives_one_failure(api, monkeypatch):
    assert len(store.search_books("pride")) == 3
    orig = store.search_archive
    monkeypatch.setattr(store, "search_archive", lambda *a: (_ for _ in ()).throw(store.StoreError("down")))
    assert len(store.search_books("pride")) == 1
    monkeypatch.setattr(store, "search_gutenberg", lambda *a: (_ for _ in ()).throw(store.StoreError("down2")))
    with pytest.raises(store.StoreError, match="down"):
        store.search_books("pride")


def test_fdroid(api):
    r = store.search_apps("vlc", "Android (APK)", "F-Droid (open source)")
    assert [x.title for x in r] == ["VLC"]
    opts = r[0].fetch()
    assert opts[0].url == "https://f-droid.org/repo/org.videolan.vlc_13050.apk" and "recommended" in opts[0].label
    assert len(opts) == 2


def test_github_android_and_windows(api):
    r = store.search_apps("tool", "Android (APK)", "GitHub releases")
    assert [x.title for x in r] == ["a/tool"]                      # archived repo hidden
    assert [o.filename for o in r[0].fetch()] == ["tool-1.2.apk"]   # skips source zip release and debug apk
    w = store.search_apps("tool", "Windows (EXE / MSI / ZIP)", "GitHub releases")[0].fetch()
    assert [o.filename for o in w] == ["tool-1.2-setup.exe", "tool.zip"]
    assert "7.0 MB" in w[0].label


def test_errors_are_friendly(monkeypatch):
    import urllib.error

    def boom(*a, **k):
        raise urllib.error.URLError("no net")

    monkeypatch.setattr(store.urllib.request, "urlopen", boom)
    with pytest.raises(store.StoreError, match="internet"):
        store.http_json("https://example.org/x")


OPDS = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Search</title>
<entry><title>Pride and Prejudice</title><content type="text">Austen, Jane</content>
 <link type="application/atom+xml;type=entry;profile=opds-catalog" href="/ebooks/1342.opds"/></entry>
<entry><title>Austen, Jane</title><content>12 books</content><link href="/ebooks/author/68.opds"/></entry>
</feed>"""


def test_gutenberg_falls_back_to_official_catalog(monkeypatch):
    import io

    def down(url, timeout=25):
        raise store.StoreError("down")

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(store, "http_json", down)
    monkeypatch.setattr(store.urllib.request, "urlopen", lambda req, timeout=25: R(OPDS))
    r = store.search_gutenberg("pride")
    assert [x.title for x in r] == ["Pride and Prejudice"]
    assert r[0].options[0].url == "https://www.gutenberg.org/ebooks/1342.epub3.images"
    assert r[0].thumb.endswith("pg1342.cover.medium.jpg") and r[0].options[0].filename == "Pride and Prejudice.epub"
