import os
import tempfile

# Tests must never write into the real Documents folder.
os.environ.setdefault("VIDGRAB_NOTES_DIR", tempfile.mkdtemp(prefix="vg-notes-"))
