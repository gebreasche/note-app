# VidGrab — video downloader for Windows

A desktop app (Windows 10/11) in the spirit of VidMate: paste a link or search, pick a quality, and download.
It is a friendly window around [yt-dlp](https://github.com/yt-dlp/yt-dlp) and ffmpeg, so it works with
YouTube, Facebook, Instagram, TikTok, X/Twitter, Vimeo, Dailymotion, SoundCloud, Reddit, Twitch and
[~1,000 other sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md).

## Features
- **Paste any link** (or drag a link onto the window) — single videos and whole **playlists** (choose which videos)
- **Search** YouTube inside the app, with category shortcuts (Trending, Music, Gaming, News…)
- **Clipboard detection** — copy a link anywhere and VidGrab offers to download it
- **Video up to 4K** (MP4) with quality choice, or **audio only** as MP3 / M4A (with cover art and tags)
- **Download manager**: queue, several downloads at once, progress/speed/ETA, **pause / resume / cancel / retry**
- **Schedule** a download to start at a given time
- **Many links at once** (batch paste)
- **Subtitles** (.srt), **speed limit**, **use your browser's login** for private / age-restricted videos
- **Library** of finished downloads with a **built-in video/audio player** (speed control, fullscreen), open folder, delete
- **Books & apps:** paste a direct link to any file (PDF, EPUB, MOBI, ZIP, EXE, APK…) and it downloads with resume;
  or search free, legal catalogs inside the app — Project Gutenberg and the Internet Archive for books, F-Droid and
  GitHub releases for apps. A **Verify** button shows a program's SHA-256 and looks it up on VirusTotal
- **Tools (100% offline):** convert any audio/video to any format (one or many files, any length), cut, merge, extract
  audio from video, and **split audiobooks into chapters** (embedded chapter markers, pauses, and optional spoken-title
  recognition) — tested on 10-hour books, designed for 70-hour ones
- **Transcribe (offline):** speech to text with Whisper — English, Amharic, mixed Amharic/English in one file (each piece is
  detected and written in its own language), and ~95 other languages. Any length. Saves TXT, SRT, VTT or Word. The model
  (up to 1.1 GB) downloads once. Amharic accuracy is limited: treat it as a draft.
- **Convert several files at once:** choose how many run in parallel.
- **Reader (stage 1, in progress):** read PDF, EPUB, MOBI, FB2, CBZ, TXT and HTML files with smooth scrolling, zoom, page
  jump and adjustable text size, a contents list, and whole-book search with every match highlighted (Ctrl+F).
  Select text with the mouse (double-click for a word, Ctrl+C to copy), highlight it in five colours, add notes, see all
  highlights in a list and export them as Markdown or text. Highlights are saved as readable files in
  Documents\VidGrab Notes (nothing is saved while Incognito is on) and stay on their words when you change the text size
  of an e-book. The reader remembers where you stopped in every book (and the text size), keeps a recent-books list,
  and has bookmarks (Ctrl+D). None of that is saved while the Reader's own **🕶 Private** switch (in its toolbar, off at every start, separate from the app-wide Incognito) is on.
  Each book opens in its own **tab** (Ctrl+W closes, Ctrl+Tab switches, middle-click closes, drag to reorder); opening a book that is already open jumps to its tab. Besides PDF, EPUB, MOBI, FB2, CBZ, TXT and HTML, the Reader opens **Word (DOCX), Excel (XLSX) and PowerPoint (PPTX)** files; **ODT, RTF, DOC, ODP, ODS, PPT and XLS** are converted once with LibreOffice (or Calibre for RTF/ODT) and read from a cached copy (your file is never changed). Without LibreOffice, Excel and PowerPoint show as plain text. Comic archives **CBR, CB7, CBT** are unpacked once (with the tar that comes with Windows 10/11) and read as comics; Kindle and other e-book formats (**AZW3, AZW, PDB, LIT, LRF, CHM…**) go through the Calibre helper (copy-protected books are refused). **DjVu** scans (.djvu) open through DjVuLibre, which is already inside both builds (about 24 MB; in a source checkout it is downloaded once; pages show as pictures until OCR is added). When a book has no contents list, **Make a contents list from the page layout** guesses one from chapter titles (large or bold lines, "Chapter 3", "Part II"); it is only a guess and is not saved. **Selecting text** works across page breaks: drag from one page into the next (the view scrolls when you drag past the edge); copy gives the whole text, and a highlight over several pages becomes one highlight per page. **Code and data files** (.py .js .json .xml .csv .log and about 50 more) open in a monospace code view with line numbers, syntax colours and wrapped long lines; the e-book font setting does not change them. **Recognise text (OCR):** scanned books and photos open with a banner offering "Recognise text…" (also a button in the Reader bar). Pick English, Amharic or both together (plus French, Arabic, etc.), a cleanup strength (Automatic evens out shadows, straightens tilted pages and turns sideways pages upright; Strong is for poor scans), and whether to read only pages without text. It makes `Name (searchable).pdf` next to the original: the page pictures stay exactly as they are and the recognised words are added as invisible text, so search, selection, highlights and library search work. Works on PDFs and on photos (JPG/PNG/TIFF…). Uses Tesseract (the accurate 'best' language models), included in both builds. Amharic recognition is limited by the quality of the scan and the font; check important text with **✏ Review text**: it marks the words the reader was unsure of in orange on the page picture next to a zoom of the printed word; type the right word and press Enter to jump to the next doubt (Delete word and Join with next word are there for stray marks), then Save corrections (the PDF is updated; highlights you made on corrected words may need redoing) or Export text… to a Word (.docx) or text file. In the Library window, **Recognise text in scans…** reads every scanned book in your folders in one go (originals untouched; books that already have a searchable copy are skipped). **Two builds:** `VidGrab-windows` is the normal small one; `VidGrab-windows-full` already has LibreOffice inside (a big zip, about 1.5 GB unpacked), so nothing is ever downloaded or asked. **Helpers:** when a file needs LibreOffice, the app asks once and downloads it (360 MB download, about 1.5 GB on disk) into its own data folder; it is reused from then on and can be removed in **Settings ▸ Helpers** (a LibreOffice or Calibre already on your PC is used instead).
  Each tab has its own search, notes and bookmarks. Select text, then pick the **highlighter / U / S** button for highlight, underline or strike-through and a colour; click a mark to change its kind, colour or note. **Right-click** the page to pin a **sticky note** (it sits beside the nearest word, so it follows the text in e-books). **Export…** in the Notes tab saves your highlights, notes and bookmarks as a Word file (coloured quotes, in reading order), Markdown or text. **🔎 Library** (Ctrl+Shift+F) searches for a word or phrase across all the books in your chosen folders (your download folder by default): it reads each book once into a small text index kept on this PC (a cache, safe to delete; nothing about your reading), updates only new or changed books, and clicking a result opens the book at that place. Scanned books without a text layer are listed as needing OCR. Words match by their beginnings ("run" finds "running"); use "quotes" for an exact phrase. The **Pages** tab in the side panel shows page thumbnails (drawn only for the pages on screen); click one to jump, bookmarked pages are marked 🔖. The **Aa** button changes the page colours (Paper, Sepia, Night, True black, Forest, or your own) and, for e-books, the
  font, line spacing, side margins and justification. Amharic text shows in e-books without extra fonts. Your look is
  remembered even in Incognito (it is a setting, not reading history). Highlights, notes and bookmarks are re-found by
  their words after a change, so they stay in place. OCR and editing come in the next steps.
- **Books tool:** convert books between EPUB, MOBI, AZW3, PDF, DOCX, FB2, TXT, RTF, HTML and CBZ, or **make them smaller**
  (PDF, EPUB and comics get lighter pictures; text stays sharp). PDF/TXT/HTML/CBZ work instantly; the other formats use the
  free Calibre engine, downloaded once (~190 MB) when first needed. DRM-protected books are not supported.
- **Incognito mode (on by default): no history.** The download list and library are never saved to disk, nothing is
  remembered between sessions, and unfinished downloads are deleted when you quit. Your finished files stay in your folder.
- Dark-green (default) or light theme, one-click **engine update** when a site changes

> Use it for videos you have the right to save. Downloading from some sites may go against their terms of service.

## Get the Windows app
Every push builds it on GitHub Actions:

1. Open the repo's **Actions** tab → latest **Windows build** run.
2. Download the **VidGrab-windows** artifact and unzip it anywhere (e.g. `C:\Tools\VidGrab`).
3. Run `VidGrab.exe`. (Windows SmartScreen may warn because the app is unsigned: *More info → Run anyway*.)

Downloads go to `Downloads\VidGrab` by default (change it in **Settings**).
If a site stops working, open **Settings → Update downloader engine**.

## Run from source
```
pip install -r requirements-dev.txt
python main.py
python -m pytest tests
```
