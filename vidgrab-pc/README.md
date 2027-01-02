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
- **Convert several files at once:** choose how many run in parallel.
- **Reader (stage 1, in progress):** read PDF, EPUB, MOBI, FB2, CBZ, TXT and HTML files with smooth scrolling, zoom, page
  jump and adjustable text size, a contents list, and whole-book search with every match highlighted (Ctrl+F).
  Select text with the mouse (double-click for a word, Ctrl+C to copy), highlight it in five colours, add notes, see all
  highlights in a list and export them as Markdown or text. Highlights are saved as readable files in
  Documents\VidGrab Notes (nothing is saved while Incognito is on) and stay on their words when you change the text size
  of an e-book. The reader remembers where you stopped in every book (and the text size), keeps a recent-books list,
  and has bookmarks (Ctrl+D). None of that is saved while the Reader's own **🕶 Private** switch (in its toolbar, off at every start, separate from the app-wide Incognito) is on.
  Each book opens in its own **tab** (Ctrl+W closes, Ctrl+Tab switches, middle-click closes, drag to reorder); opening a book that is already open jumps to its tab. Besides PDF, EPUB, MOBI, FB2, CBZ, TXT and HTML, the Reader opens **Word (DOCX), Excel (XLSX) and PowerPoint (PPTX)** files; all the Word, Excel and PowerPoint formats — **DOCX, DOC, ODT, RTF, XLSX, XLS, ODS, PPTX, PPT, ODP** (and WordPerfect, roughly) — are read by VidGrab's own readers and shown as clean reflowable text with headings (they fill the contents list), lists, tables and pictures; old .doc/.ppt/.xls files show text and tables (not exact page layout, pictures or fancy formatting). Spreadsheets show each sheet as a table; slides are listed one by one. A converted copy is cached; your file is never changed. Comic archives **CBR, CB7, CBT** are unpacked once (with the tar that comes with Windows 10/11) and read as comics. Kindle-style formats (**AZW3, PDB, LIT, LRF, CHM…**) are not supported. **DjVu** scans (.djvu) open through DjVuLibre, which is already inside both builds (about 24 MB; in a source checkout it is downloaded once; pages show as pictures until OCR is added). When a book has no contents list, **Make a contents list from the page layout** guesses one from chapter titles (large or bold lines, "Chapter 3", "Part II"); it is only a guess and is not saved. **Selecting text** works across page breaks: drag from one page into the next (the view scrolls when you drag past the edge); copy gives the whole text, and a highlight over several pages becomes one highlight per page. **Code and data files** (.py .js .json .xml .csv .log and about 50 more) open in a monospace code view with line numbers, syntax colours and wrapped long lines; the e-book font setting does not change them. **Recognise text (OCR):** scanned books and photos open with a banner offering "Recognise text…" (also a button in the Reader bar). Pick English, Amharic or both together (plus French, Arabic, etc.), a cleanup strength (Automatic evens out shadows, straightens tilted pages and turns sideways pages upright; Strong is for poor scans), and whether to read only pages without text. It makes `Name (searchable).pdf` next to the original: the page pictures stay exactly as they are and the recognised words are added as invisible text, so search, selection, highlights and library search work. Works on PDFs and on photos (JPG/PNG/TIFF…). Uses Tesseract (the accurate 'best' language models), included in both builds. Amharic recognition is limited by the quality of the scan and the font; check important text with **✏ Review text**: it marks the words the reader was unsure of in orange on the page picture next to a zoom of the printed word; type the right word and press Enter to jump to the next doubt (Delete word and Join with next word are there for stray marks), then Save corrections (the PDF is updated; highlights you made on corrected words may need redoing) or Export text… to a Word (.docx) or text file. In the Library window, **Recognise text in scans…** reads every scanned book in your folders in one go (originals untouched; books that already have a searchable copy are skipped). **One build:** `VidGrab-windows` has DjVuLibre and Tesseract inside; nothing else is ever downloaded for reading or converting (other OCR languages are fetched on request). **Helpers** can be removed in **Settings ▸ Helpers**.
  Each tab has its own search, notes and bookmarks. Select text, then pick the **highlighter / U / S** button for highlight, underline or strike-through and a colour; click a mark to change its kind, colour or note. **Right-click** the page to pin a **sticky note** (it sits beside the nearest word, so it follows the text in e-books). **Export…** in the Notes tab saves your highlights, notes and bookmarks as a Word file (coloured quotes, in reading order), Markdown or text. **🔎 Library** (Ctrl+Shift+F) searches for a word or phrase across all the books in your chosen folders (your download folder by default): it reads each book once into a small text index kept on this PC (a cache, safe to delete; nothing about your reading), updates only new or changed books, and clicking a result opens the book at that place. Scanned books without a text layer are listed as needing OCR. Words match by their beginnings ("run" finds "running"); use "quotes" for an exact phrase. The **Pages** tab in the side panel shows page thumbnails (drawn only for the pages on screen); click one to jump, bookmarked pages are marked 🔖. The **Aa** button changes the page colours (Paper, Sepia, Night, True black, Forest, or your own) and, for e-books, the
  font, line spacing, side margins and justification. Amharic text shows in e-books without extra fonts. Your look is
  remembered even in Incognito (it is a setting, not reading history). Highlights, notes and bookmarks are re-found by
  their words after a change, so they stay in place. OCR and editing come in the next steps.
- **Books tool:** convert any readable file (PDF, EPUB, MOBI, FB2, DOCX, ODT, RTF, DOC, XLSX, PPTX, TXT, Markdown, HTML…) to
  EPUB, PDF, Word (DOCX), TXT, Markdown, HTML, FB2, RTF or CBZ, or **make books smaller** (PDF, EPUB and comics get lighter
  pictures; text stays sharp). Everything is done by VidGrab itself: nothing to download, works offline. Headings, lists,
  tables and pictures are kept; PDF to Word/EPUB is a best effort because a PDF stores where letters sit, not paragraphs
  (columns and complicated tables come out simpler; headers, footers and page numbers are dropped). MOBI/AZW3 *output*
  is not offered. DRM-protected books are not supported.
- **Cut pages** (Tools): keep or remove page ranges like `1-5, 8, 12-20`, make one file per range, split every N pages, or
  split at each chapter bookmark. Bookmarks that point at kept pages are kept. Works on PDFs, and on other books after
  converting them to PDF. A page preview (like Word's print preview) shows thumbnails and a large view of the page: click
  pages (Ctrl/Shift for several, or Odd/Even) and the page list fills in; type a list and the pages get selected. Preview
  works for PDF and formats MuPDF opens (EPUB, FB2, MOBI, XPS, CBZ, text); other formats can still be cut by typing pages.
- **Merge files** (Tools): join PDFs, pictures and any readable file into one PDF (each file's own bookmarks are kept, plus
  the file name as a bookmark), EPUB, Word or TXT, in the order you set with ▲ ▼.
- **Organise pages** (Tools): see every page as a thumbnail; rotate, delete, copy, reverse, add blank pages or pages from
  another file, drag pages into a new order, undo/redo, then save a new PDF (the original is never changed). Bookmarks of
  the surviving pages are kept.
- **Mark up PDF** (Tools): highlight, underline, strike through, sticky notes, typed text (Amharic too), freehand pen,
  boxes, ovals, lines, arrows, stamps (APPROVED, DRAFT… or your own words), and a signature you draw or take from a
  picture. Select a mark to move, recolour, edit or delete it; undo/redo. **Fill form** fills PDF form fields. Marks are
  saved as real PDF annotations (other programs show them), or burned in with “Make marks permanent”. The Reader's
  Highlights tab can also export a PDF with your highlights inside. The signature is a picture of your signature, not a
  certificate-based digital signature.
- **Protect & redact** (Tools): black out text or pictures so they are really removed from the file (not just covered),
  by dragging, or by finding words, e-mail addresses or long numbers everywhere. Optionally strip bookmarks, comments,
  attachments and file details. Set a password (AES-256) to open the file, lock printing, copying or editing (needs an
  owner password), edit title/author/subject/keywords, or open a password-protected PDF with its password and save a copy
  without it. Locks are honoured only by programs that respect them. No e-book DRM is built or removed.
- **Write & edit** (Tools): a word processor for the everyday things. Open DOCX, DOC, ODT, RTF, EPUB, Markdown, text, HTML,
  FB2, PDF (as editable text), slides or sheets (as text), or start a new document. Fonts, sizes, colours, highlight,
  bold/italic/underline/strike, super/subscript, headings, quote, code, alignment, bullet and numbered lists (with levels),
  tables (add or remove rows and columns, merge cells), pictures, links, page breaks, lines, find and replace, undo/redo,
  word count. Saves DOCX, ODT, RTF, EPUB, PDF, Markdown, HTML, FB2 or text. "Save" rewrites the file with the formatting
  VidGrab supports (and asks before replacing the original); headers/footers, equations, charts and tracked
  changes are not kept. The book converter also writes ODT now.
- **Review tools** (Tools + editor): **Compare files** shows what was added, removed or changed between two documents of any
  format (saveable report). **Versions** keeps earlier copies of each file you save in the editor (restore, compare with the
  current text, delete); in Incognito they live only in memory. **Comments**: select text, press 💬 Comment; they are kept in
  DOCX and ODT files and shown with a dashed underline. **Check accessibility** lists problems (missing picture
  descriptions, table headers, heading order, link wording, low contrast, scanned PDF pages, missing title/language) with fixes;
  for PDFs it can set the title and language. It is a helper, not a certification; PDF tagging is not added.
- **Read aloud** (Reader, 🔊): reads from the selected text or the page in view, sentence by sentence, with the voices
  installed on your Windows (nothing goes online). The sentence being read is highlighted and pages turn by themselves.
  Pause/resume, previous/next sentence, speed and voice choice (remembered). Languages without an installed voice are
  skipped with a note (Windows has no Amharic voice by default). Scanned books need text recognition first.
  **Narrator pauses:** a short rest at commas, semicolons and colons, a longer one at each full stop, longer still between
  paragraphs, and the longest before and after a title (a short line standing alone). The **Pauses** box (Short / Normal /
  Long) scales all of them and is remembered. Paragraphs and titles are found from the page layout (text blocks, spacing,
  indent), so they work best on real text pages; a book laid out one line per block may sound a little less natural.
- **Sync reading data** (Tools): keeps where you stopped in each book, bookmarks, highlights, notes and reader/voice settings
  the same on all your computers, through a folder your cloud app syncs (Dropbox, OneDrive, Google Drive, USB, network drive)
  or a WebDAV server (Nextcloud, ownCloud…). Books are not copied; the same book is recognised on each computer. Highlights
  and bookmarks are merged item by item (deletions carry over; a conflicting edit keeps the version of the computer that
  syncs last). Sync on start is optional. Off while Incognito is on.
- **Word and RTF open as real pages** (Reader): DOCX/DOCM, RTF and old **DOC** files are drawn with the file's own page size and
  margins, fonts (the ones installed on your PC), colours, sizes, spacing, indents, numbered/bulleted lists, tables with
  borders and shading, picture sizes and crops, tab columns with dotted leaders (tables of contents), headers/footers with page
  numbers, landscape/column sections, footnotes (at the bottom of their own page). Search, highlights and read aloud work as in a PDF.
  Not drawn: text wrapping around floating pictures, charts/equations/SmartArt, tracked changes, text-box positions.
  **Old .doc (Word 97-2003)** is read from the binary file itself: fonts, sizes, bold/italic/underline, colours, highlights, alignment,
  indents, spacing, headings, bullet and numbered lists, tables (column widths), pictures (PNG/JPEG), footnotes at the bottom of
  their page, links, page size and margins. Approximate: headers and footers, several sections with different page setups, table
  borders and shading, tab stops, list number styles (shown 1. 2. 3.), floating pictures/drawings and text boxes. Word 6/95 files
  and files this reader cannot follow show as reflowable text.
- **Spreadsheets open as printed pages** (Reader): XLSX/XLSM, old XLS and ODS show the sheets with the file's own column widths,
  row heights, fonts, sizes, colours, fills, borders, alignment, merged cells and number formats (thousands separators, currency,
  percent, dates and times, `[Red]` negatives, fractions, scientific). Each sheet starts on a new page and is listed in the contents.
  Wide sheets are shrunk a little to fit or continue on further pages across; long ones continue down with the header rows
  repeated (when the file sets print titles); hidden rows and columns stay hidden; the file's paper size, orientation, margins and
  scale are used. Text that runs over empty neighbours does so as in Excel; text blocked by a neighbour makes its column wider
  (up to a limit) so nothing is cut off. Not drawn: charts, pictures, conditional formatting, formulas (the saved results show),
  rich text inside a cell. Very long sheets show the first 6,000 rows. Page setup is not stored in old XLS files (A4 is used).
  If drawing fails, the older reflowable view is used. ODT/DOC/other formats still use the reflowable view.
- **Slides open as slides** (Reader): PPTX/PPTM/PPSX/POTX and ODP show one page per slide in the slide's own size, with the
  theme's colours and fonts, backgrounds (colour, gradient, picture), the master and layout decorations, shapes (rectangles,
  rounded boxes, ovals, arrows, stars, lines with arrowheads, free-form drawings), pictures with their cropping, tables with their
  styles, and text with its bullets, numbering, sizes, colours, spacing and alignment. Each slide is listed in the contents as
  "Slide 3: Title". Old **PPT** files are shown as plain 4:3 slides (title and bullets), because their design is not read.
  Not drawn: animations and transitions, charts, SmartArt and embedded objects (a labelled box shows where they are), shadows and
  other effects, WordArt, speaker notes pages, EMF/WMF pictures.
- **Conversions keep the original look and Amharic** (Tools ▸ Books): converting Word, OpenDocument, RTF, DOC, Excel/ODS or
  PowerPoint/ODP files **to PDF** draws the same pages the Reader shows (page size, fonts, colours, tables, footnotes, slides as
  landscape pages), instead of re-flowing the text into a book page. Amharic is kept in every direction between EPUB, PDF, DOCX,
  ODT, TXT, MD, HTML, FB2 and RTF (letters, ። ፤ and the Ge'ez numerals ፩ ፪ ፫ … ፼; the PDF engine's own Ethiopic font lacks the
  numerals, so they are drawn with an installed font that has them: Nirmala UI or Ebrima on Windows). Permanent tests cover every pair.
- **PDF to editable text, better:** tables in a PDF come out as real tables (ruled tables, and tables of aligned columns without
  lines; a table that runs over several pages stays one table), and the page size, margins, body font, sizes, colours, centred
  or right-aligned lines, bold/italic inside lists and nested list levels are carried into DOCX/RTF. A PDF still has no real
  paragraphs, so the page *layout* (columns, text boxes, exact line breaks) is rebuilt as reading-order text, not copied.
- **RTF writes and reads real structure:** heading styles (Word's navigation pane lists them), bullet and numbered lists that
  restart where they should, nested levels, pictures, links, footnotes, colours, fonts, sizes, table header shading and the page
  size. Not read back yet: the web address of a link inside RTF (its text is kept).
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

## Amharic in old (non-Unicode) fonts

Some files (for example the Federal Negarit Gazette) were typed in old fonts such as Power Geez. The file stores Latin
letters and punctuation (`68! *9: ;!!<`) and the font draws them as Amharic, so copying, searching and reading aloud give
marks. VidGrab now:

- notices this in the Reader and offers **Recognise text** (the notice also names a font the file does not carry);
- treats such pages as "without usable text", so Recognise text reads them with the Amharic recogniser, keeps the page
  look and removes the old marks (the recognised words replace them);
- shows a line printed several times on top of itself (fake bold) only once, in selection, search and read aloud;
- skips old-font sentences in Read aloud with a message instead of speaking marks.

Limits: the result is only as good as the recogniser (good scans work well). If the file does not include the old font, the
page picture itself may already show wrong letters, and nothing can recover the Amharic from that; the notice says so.
Converting such files between formats uses the same detection in a later step.

## Tools page: two-line menu and ✕ buttons

- The Tools menu is two labelled lines (Audio, video & books / Documents). A line wraps when the window is narrow, and the
  toolbars of Mark up, Protect, Write, Cut and Audiobook chapters wrap too, so no tool forces a wide window.
- Every tool has a way to take a file out when you are done: lists (Convert, Books, Merge) have ✕ per file and Clear; the
  single-file tools (Cut, Audiobook chapters, Cut pages, Organise, Mark up, Protect, Accessibility) have **✕ Close file**, and
  Compare has a ✕ for each of its two files. Closing also empties previews, page lists and typed passwords. It asks first if
  you have unsaved changes. The original file is never touched or deleted.

## ODT opens in original form

OpenDocument text files (ODT, OTT) open in the Reader as real pages, like Word files do: the file's own page size,
margins and columns, paragraph and character styles (with inheritance), fonts (including the separate fonts and sizes the
file names for Amharic and other complex scripts), colours, spacing, indents, tab stops with dotted leaders (tables of
contents), numbered and bulleted lists (nested numbers like 1.1), tables with their widths, borders and shading, pictures,
headers and footers with page numbers, page-style switches (for example a landscape section) and footnotes. If the page
view can't read a file, the Reader shows it as reflowable text instead, so it always opens.

Limits: no text wrapping around floating pictures, footnotes in multi-column sections follow that section (single-column ones sit at the bottom of their page), end notes are listed at the end,
charts, formulas and drawn shapes are left out, tracked changes are not shown, and a font that is not installed is replaced by a
look-alike, so line breaks can move a little. Word and ODT tables now keep the exact column widths the file gives.

## PDF to Word that keeps the page

Converting a PDF to **DOCX** (and, with fewer page features, ODT and RTF) now rebuilds the page instead of dumping text in reading order:
page size and margins, fonts, sizes, colours, bold/italic/underline/highlight, left/centre/right/justified alignment, indents and exact line
spacing, tab stops with dot leaders (tables of contents), two-or-more column pages (continuing across pages), real tables with column
widths, merged cells, shading and borders, pictures (inline or floating beside the text), links, repeated headers and footers
(with a live page-number field), and headings from the PDF outline. A scanned PDF is text-recognised first (English and Amharic), then
converted the same way. Tested by re-drawing the result and comparing word positions with the original PDF: ordinary pages land within
3 pt for about 97% of the words. Not checked in Microsoft Word itself, only in LibreOffice; very unusual PDFs (heavy graphics, rotated
text) fall back to plain reading-order text.

## Editor: paragraph and page basics

- **¶ Paragraph…** sets line spacing (single, 1.15, 1.5, double or an exact height), space before and after, left and right indents
  and a first-line or hanging indent for the selected paragraphs.
- **Aa▾** switches the selection to small capitals or all capitals.
- **📄 Page setup…** sets the paper (A4, A5, A3, Letter, Legal or custom), orientation and the four margins.
- **Header & footer…** sets header text, footer text, and page numbers (top or bottom, left/centre/right; "1", "Page 1" or "Page 1 of N"),
  with an option to leave the first page bare.
- All of it is saved in DOCX (live page-number fields), and reopened from DOCX; ODT, RTF and PDF keep it too (the first-page option is
  not available in ODT). The editing window shows spacing and indents but not the header and footer themselves.

## Editor: real pages

The Editor now shows the document as separate **A4 sheets** (A4 is the default paper everywhere) on a dark desk: page edges, the margins
from Page setup, the header and footer on every sheet with live page numbers ("Page 2 of 5"), and "no header on the first page" honoured.
Text flows from one sheet to the next as you type; clicking, dragging a selection across the page edge, the arrow keys, Page Up/Down,
Ctrl+End and the wheel all work on the sheets, and the status line shows "Page X of Y". In a narrow window the sheet shrinks to fit.
Page breaks are worked out by VidGrab (not by Qt) with Word's habits: a paragraph is never split so that a single line is left alone
at the bottom or top of a page, a heading stays with the text after it, a hard page break ends the page, and a table row taller than
the room left splits between its lines. They can still differ from Word's by a line, because Word's own line measuring is not public;
a table's header row is not repeated on the next sheet yet.

## Editor: references
The Editor toolbar has a **References ▾** menu:
- **Tracked changes in ODT**: insertions and deletions are read from and written to OpenDocument files (author and date kept) as well as DOCX. Deleted text is stored without its character formatting in ODT.
- **Table and paragraph look is kept in every conversion**: cell shading, column widths, row heights, per-cell lines and padding, vertical alignment, merged cells, tables without lines, paragraph lines and shading, and page-number fields in headers/footers are read from DOCX and ODT and written to DOCX, ODT, RTF and EPUB/HTML (and kept by the Editor). Found by comparing a real lecture-notes file with its converted copies.
- **Repeat header rows**: a table's first rows can repeat at the top of every page it runs onto (*Table tools ▾ → Repeat header row…*). The page view shows the repeated rows above the continuing ones and keeps room for them; DOCX (`w:tblHeader`) and ODT (`table:table-header-rows`) read and write the setting.
- **Footnote / endnote**: a superscript number in the text; footnotes are shown at the foot of the page they belong to (the page view reserves room for them, like Word), endnotes are numbered i, ii, iii, listed under an *Endnotes* heading after the last paragraph in the page view (on extra pages when needed), and saved as real endnotes in DOCX and ODT. *Edit note here…* changes the text.
- **Table of contents** (heading levels 1–9) and **Table of figures** with dot leaders and page numbers; **Caption** (Figure 1, Table 2 … numbered automatically); **Cross-reference** to a heading or caption, as its text or its page number (Ctrl+click jumps to it).
- **Sources**, **citation** and **bibliography** in APA, MLA or numbered style.
- **Update fields** renumbers everything and refreshes page numbers, cross-references, contents, citations and the bibliography.

Saved in DOCX as real footnotes/endnotes, bookmarks, SEQ/REF/PAGEREF fields and a TOC field; checked by opening the files in LibreOffice, not in Microsoft Word itself. Endnotes are not drawn on the editing pages, only in the saved file.

## Editor: review tools
- **Review ▾:** *Track changes* (what you type, paste or delete is marked with your name and date; deleted text stays visible, struck through; next/previous/accept/reject one or all; also on the right-click menu), *Spelling…*, *Bookmarks…* (mark a paragraph, jump to it), *Symbols…* (including Ge'ez punctuation), *Format painter* (copy the look of the text under the cursor, then select the target), *Document inspector…* (counts, comments, tracked changes, author; buttons to remove comments, accept all changes or clear author and title before sharing).
- **View ▾:** *Show marks* (¶, spaces, tabs), *Navigation pane* (the headings; click to jump; search box), *Check spelling as I type* (red wavy line, right-click for suggestions, Ignore all, Add to dictionary).
- **Find bar:** *Plain text*, *Wildcards* like Word's (`?` one letter, `*` any text, `< >` word edges, `[!a-z]`, `@`, `(group)` with `\1` in Replace with) or *Regular expression*.
- **Autosave:** every 90 seconds a recovery copy is written for a document with unsaved changes; after a crash the Editor offers to open it. Nothing is written while Incognito is on; the copy is deleted when you save or discard.
- Tracked changes are saved only in DOCX (as real Word changes). Saving as another format gives a copy with the changes accepted. Deleting across a paragraph break is not tracked (it is removed at once), and paragraph breaks you insert are not marked. Spelling uses English and a few European word lists (not Amharic); it is checked in the app's own tests, not against Word.

## Editor: equations, shapes, charts, split view
- **Equation / Shape / Chart ▾** on the Editor toolbar. *Equation…*: TeX-style formula with buttons for fractions, roots, sums, integrals, Greek letters and symbols, and a live preview. *Shape…*: rectangle, rounded rectangle, ellipse, triangle, diamond, pentagon, hexagon, star, four arrows, lines, speech bubble, cross, with fill, outline and text. *Chart…*: column, bar, line or pie from a small data table.
- Each one is put into the document as a picture that keeps its description, so **double-click it** (or right-click → Edit…) to change it again, also after saving as DOCX and reopening. Because they are pictures, Word shows them as pictures (not as Word's own equation, shape or chart objects); the description is in the picture's alt text.
- Chart text uses a font with Ethiopic letters when the computer has one (Nyala on Windows).
- **View ▾ → Split view** shows the same document in two panes under each other, each with its own scroll position, for reading one part while writing another.

## Old Ethiopic fonts (Power Ge'ez and the others)
- **Opening files:** text typed in old, pre-Unicode Ethiopic fonts (Power Ge'ez Ge'ez-1/-2/-3, Visual Ge'ez VG2/VG2000, Feedel Geez/GeezII/GeezNewA…, Brana I/II, GeezType, GeezFont, Geezigna, Agafari, Samawerfa) is turned into real Amharic when a DOCX/DOC/ODT/RTF is opened anywhere in VidGrab (Editor, Reader, converters). It is written in the first installed font of: Power Geez Unicode1, Nyala, Abyssinica SIL, Noto Sans Ethiopic, Kefa.
- **Editor → Amharic ▾:** quick font list (Power Geez Unicode 1–4, Nyala, Abyssinica SIL, Kefa, Times New Roman, Arial … whichever are installed); *Convert old Ethiopic font text…* (by font names, or "treat this text as <system>" for pasted text that lost its font; selection or whole document); *Type with an old keyboard layout* (the keys of Power Ge'ez, Visual Ge'ez, Feedel … make Unicode letters; a mark key after a base key, e.g. `G` then `<`, makes ሁ).
- The conversion tables are generated by `tools/build_geez_tables.py` from the rule files of the geezorg/geez-lib project (originally from the LibEth library); see the header of `vidgrab/legacy_geez_tables.py`. A few rare letters whose rule could not be read are left unconverted.
- Table fixes: the rule files had a few wrong or missing letters; these were corrected by comparing rows and sibling tables (ፃ/ፂ/ፒ/ፓ in Power Ge'ez, ጺ in Agafari, ኬ ፔ ዤ ኵ in Feedel Geez, ዒ ዔ in Geezigna, ኹ ኺ ኼ and the labials in GeezFont); see `patch()` in `tools/build_geez_tables.py`. Letters the old font tables do not contain at all (e.g. ሎሾ…ጃ in GeezFont, ው in Agafari, ኆ in Visual Ge'ez) stay unconverted.

## New Editor (in progress): the frame
A new **Editor** section sits in the side menu next to Tools and Reader. It fills the whole window like a word processor, in dark green:
a title bar (menu button, Save/Undo/Redo, document name, Search), the tabs **File, Home, Insert, Draw, Design, Layout, References,
Mailings, Review, View, Help**, the ribbon of groups under them (collapse with the arrow or **Ctrl+F1**; click a tab to open it
for a moment), centimetre **rulers** with draggable margins, white A4 pages, a scroll bar, and a status bar (page, words, language;
Focus / Read / Print Layout / Web Layout buttons; zoom slider, Ctrl+wheel). **File** opens a full-screen menu. The ribbon groups are
empty for now and are filled one tab at a time; the old Editor in Tools stays until the new one is ready.

- **New Editor, Home tab:** Clipboard (Paste with options, Cut, Copy, Format Painter), Font, Paragraph, Styles gallery, Editing (Find/Replace/Select), and Dictate/Sensitivity/Editor. Buttons announce their commands; the text engine comes next. Dictate and Sensitivity are disabled on purpose (no speech engine, no labels).

- **New Editor, Insert tab:** Pages, Tables (size grid, Draw Table, Quick Tables), Illustrations, Media, Links, Comments, Header & Footer, Text and Symbols, as buttons and menus that announce their commands. Online-only parts (stock and online pictures, cloud icons, add-ins, Copilot) are left out because the app is offline.

- **New Editor, Draw tab:** Select, Lasso, Eraser (stroke / point), pens with colour, thickness and effect panels (click a chosen pen again), Action Pen, Add Pen, Ruler, Format Background, Ink to Shape / Math, Drawing Canvas, Ink Replay. Buttons announce their commands; the drawing surface comes later.

- **New Editor, Design tab:** Themes gallery, Style Sets, Colors (22 palettes), Fonts (11 pairings), Paragraph Spacing, Effects, Set as Default, Watermark gallery, Page Color and Page Borders. Online theme and watermark downloads are left out (offline app).

- **New Editor, Layout tab:** Margins, Orientation, Size, Columns, Breaks, Line Numbers, Hyphenation, Indent and Spacing boxes, and Arrange (Position, Wrap Text, Bring Forward, Send Backward, Selection Pane, Align, Group, Rotate). Arrange buttons stay grey until an object is selected.

- **New Editor, References tab:** Table of Contents (gallery), Footnotes and Endnotes, Citations (sources, 12 styles, Bibliography), Captions, Index and Table of Authorities. Search and Researcher are shown greyed out (online services).

- **New Editor, Mailings tab:** Envelopes, Labels, Start Mail Merge, Select Recipients, Edit Recipient List, merge fields and rules, Preview Results with record navigation, Find Recipient, Check for Errors, Finish & Merge. Field and preview commands stay grey until a recipient list is connected, as in Word.

- **New Editor, Review tab:** Spelling & Grammar, Word Count, Read Aloud, Check Accessibility, Language, Comments, Track Changes with Display for Review / Show Markup / Reviewing Pane, Accept / Reject, Compare, Restrict Editing, Hide Ink. Translate, Thesaurus and Block Authors are greyed out (online or cloud features).

- **Thesaurus (Review tab):** an offline English thesaurus from Princeton WordNet 3.0 (assets/thesaurus.json.gz, built by tools/build_thesaurus.py; licence in assets/WORDNET-LICENSE.txt). It opens a pane on the right (button or Shift+F7) with meanings, synonyms and antonyms; clicking a word offers Insert, Copy and Look Up.

- **Ribbon fits any window width (like Word):** when a tab is wider than the window, its right-most groups shrink into one button each (icon and name) that opens the group in a popup; they open out again when the window grows.

- **New Editor, View tab (this one really works):** Read Mode, Print Layout, Web Layout, Focus, Ruler, Navigation Pane and all the Zoom buttons (Zoom box, 100%, One Page, Multiple Pages, Page Width) act on the page now. Outline, Draft, Side to Side, Gridlines and the Window group announce commands for the engine; Macros and SharePoint Properties are greyed out.

- **New Editor, Developer tab:** Code, Add-ins, Controls (nine content controls, Legacy Tools with 18 fields, Design Mode, Properties, Group), Mapping, Protect and Templates. Visual Basic, macros, the add-in buttons, XML Mapping and Block Authors are greyed out (no VBA, add-in or cloud engine in this app).

- **New Editor, Help tab:** Help (F1), Show Training and What's New open an offline Help pane with searchable topics, four short lessons and a list of new features. Contact Support and Feedback are greyed out (no service behind them).
- New Editor, PDF tab: Create PDF, Preferences (Settings, Security, Word, Bookmarks; passwords kept in memory for the session only), Mail Merge to PDF (after a recipient list is connected), and Comments ▾ Import Comments from a PDF. Email, Send for Review and Send for Signature stay greyed out.
- New Editor, typing engine: real pages with a cursor, typing (also Amharic and other input methods), mouse and keyboard selection, copy/cut/paste, undo/redo, page breaks that never cut a line or table row, live word count and page count. Home tab now works on the text: font, size, bold/italic/underline/strike/sub/superscript, colours, case, clear formatting, alignment, lists, indent, spacing, shading, styles, sort, show ¶, format painter, Find and Replace.
- New Editor, File screen: New, Open (any format, recent files), Save, Save As, Export (PDF, DOCX, ODT, RTF, EPUB, HTML, Markdown, TXT), Print, Info with title/author and version history, Close, autosave with recovery; Ctrl+N/O/S/P and F12. Nothing is remembered while Incognito is on.
- New Editor, paragraph borders (Borders menu and Borders and Shading window), shading, text effects outline and shadow, and Word-style ruler: first-line, hanging, left and right indent markers plus tab stops (click to add, double-click to remove). All are saved in DOCX.
- New Editor, Insert tab now acts on the document: tables (grid, dialog, convert text to table), pictures from the device, links (Ctrl+K window), bookmarks, page break/blank page/cover page, header and footer with Left/Centre/Right text and page numbers ({page}, {pages}) shown on every page, symbols, date and time, text from file, signature line. Commands not built yet (shapes, charts, SmartArt, text boxes, equations, WordArt, drop caps…) say so at the foot of the page instead of doing nothing.
- New Editor, Layout tab acts on the pages: margins (presets and custom), paper size, orientation (Word-style, margins turn with the page), Page Setup window, left/right indent and spacing before/after boxes that follow the paragraph, page break. Columns, column and section breaks, line numbers, hyphenation and the Arrange group say they are not available yet.
- **New Editor, Review tab**: spelling underline and right-click suggestions, spell-check window, word count, comments (with a Comments list pane), tracked changes (typing, deleting, cutting, pasting) with accept / reject and a Reviewing list, and Restrict Editing (read only, optional password kept in memory only). Compare, Hide Ink and Translate are not built.
- **New Editor, old Ethiopic typing**: Review → Language → Typing layout lets you type with Power Ge'ez, Visual Ge'ez, Feedel, Brana and other old keyboard layouts and get real Unicode Amharic letters (a mark key after a letter changes it, as on the old keyboard).
- **New Editor, Design tab**: Fonts, Colors, Themes and Style Sets change the headings and body text; Paragraph Spacing presets; Page Color, Watermark and Page Borders (all saved in DOCX). Effects, Set as Default and Custom Paragraph Spacing are not built.
- **New Editor, References tab**: Table of Contents (build, custom levels, update, remove), footnotes and endnotes (insert, next/previous, edit), captions, table of figures, cross-references, sources, citations in 12 styles and the bibliography, all saved in DOCX. Index and Table of Authorities, Smart Lookup and Researcher are not built; footnote text is shown through Show Notes, not yet at the foot of the page.
- **New Editor, Mailings tab**: mail merge works. Connect a typed list or a CSV / Excel list, edit and tick recipients, insert merge fields, Address Block and Greeting Line (matched by column names), Preview Results with record buttons and Find Recipient, Check for Errors, Finish & Merge into one document (one page per person, or a sheet of labels), plus Envelopes and Labels sheets. Merge fields are saved in DOCX as real Word fields. Rules, choosing Outlook contacts and sending e-mail are not available.
- **New Editor, References leftovers**: footnote text now sits at the foot of its page (the page leaves room for it); Mark Entry, Insert / Update Index (page numbers merged into ranges, subentries) and Mark Citation, Insert / Update Table of Authorities by category. The marks are saved in DOCX; a built index or table is saved as plain text, so after reopening a file use Insert again to rebuild it.
- **New Editor, View tab**: the Navigation Pane lists headings (click to jump), pages and search results; Gridlines draw a half-inch grid on the page. Print / Read / Web / Focus, zoom and the ruler already worked. Outline and Draft views, Side to Side paging, Immersive Reader and the multi-window buttons are not built.
- **New Editor, PDF tab**: Create PDF uses the Preferences (bookmarks from headings, open password and permission locks, smallest file size), Mail Merge makes one PDF per person in a folder, and Comments brings the notes of a reviewed PDF into the document as comments. PDF/A, e-mail and the Adobe online services are not available.
- **New Editor, columns**: Layout → Columns (One, Two, Three) and More Columns (1–4 columns, spacing, line between). Text flows down the first column, then the next, then the next page; clicking, the caret, selection, footnotes and printing follow the columns; saved in DOCX and read back. Left / Right (unequal) columns, column breaks and different columns per section are not built.
- **New Editor, Font and Paragraph dialogs**: the corner launchers of the Home (and Layout) groups open the full Font window (font, style, size, colour, underline, strikethrough, super/subscript, small and all caps, outline, shadow, with a preview) and the Paragraph window (alignment, indents with first line / hanging, spacing before and after, single / 1.5 / double / multiple line spacing). Line spacing "At least" and "Exactly" are not built.
- **New Editor, Developer tab**: content controls work as form fields: check box (click to tick), drop-down list and combo box (click to choose), date picker (click to open a calendar), plain and rich text (click selects the placeholder so typing replaces it); Properties edits the title and choices; saved in DOCX. Picture, building-block and repeating-section controls, legacy fields, Group, Design Mode boundaries, macros, add-ins, XML mapping and templates are not built. Also fixed: marks with a quote character in them could make a saved DOCX unreadable.
- **New Editor, Draw tab**: draw on the pages with pens, pencils and highlighters (colours, thickness and the gradient effects), stroke and point erasers, Select (click, Shift-click, drag to move, Delete) and Lasso, Ink to Shape (lines, rectangles, ellipses), Ink Replay, and lined or grid paper. Ink is saved with the DOCX (other programs ignore it) and printed, but is not in the PDF made by Create PDF. Action Pen gestures, Ink to Math, the drawing ruler, Drawing Canvas and Fill Effects are not built; paper lines are not saved in the file.
- **New Editor, section breaks**: Layout → Breaks now inserts Next Page, Continuous, Even Page and Odd Page section breaks. Even/Odd add a blank page when needed. The kind is saved in the DOCX (Word sees an ordinary page break). Page size, orientation and margins are still the same for the whole document,. Column Break now works too: text after it starts in the next column (a page break in a single column), and it is saved in the DOCX.
- **New Editor, line spacing and tabs**: the Paragraph window now has line spacing At least and Exactly (in points) and a Tabs… window (tab stops with left/center/right/decimal alignment and a leader choice). Both are saved in and read from DOCX. Leaders (dots, hyphens, underscore) are drawn on the page too.
- **New Editor, WordArt and Equation**: Insert → WordArt gives six big styled-text looks (on the selected text, or as a new centred line); Insert → Equation inserts the ready-made formulas or lets you type one in a line (x^2, y_1, sqrt(x), \alpha, <=) and turns it into proper maths characters. Both are ordinary text, so they are saved in every format. Ink Equation, Drop Cap, Shapes, Text Box, SmartArt and Charts are not built yet (they need objects that float on the page).
- **New Editor, tabs and drag and drop**: the Editor now keeps several documents open, each in its own tab with its own separate editor (tab bar shows when there are two or more; ＋ or Ctrl+N opens a new one, × closes it and asks to save). Drop one or many files on the Editor (or on the window while the Editor is showing) and every file opens in its own tab; Open (Ctrl+O) can pick several files too. A file that is already open is just switched to. Closing VidGrab asks if any tab has unsaved changes.
