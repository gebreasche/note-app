"""An offline English thesaurus (Princeton WordNet 3.0, packed by tools/build_thesaurus.py into assets/thesaurus.json.gz)."""
import gzip
import json
from pathlib import Path

from .paths import app_dir

POS_NAMES = {"n": "noun", "v": "verb", "a": "adjective", "r": "adverb"}
# word endings to try when the word itself is not in the list: (ending, replacement)
ENDINGS = [("s", ""), ("ses", "s"), ("xes", "x"), ("zes", "z"), ("ches", "ch"), ("shes", "sh"), ("men", "man"), ("ies", "y"),
           ("es", ""), ("es", "e"), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"), ("er", ""), ("er", "e"), ("est", ""),
           ("est", "e"), ("ier", "y"), ("iest", "y"), ("ied", "y")]

_DATA = None


def data_path():
    for base in (app_dir() / "assets", Path(__file__).resolve().parent.parent / "assets"):
        p = base / "thesaurus.json.gz"
        if p.exists():
            return p
    return None


def _load():
    global _DATA
    if _DATA is None:
        p = data_path()
        if p is None:
            _DATA = {"s": [], "i": {}}
        else:
            with gzip.open(p, "rt", encoding="utf-8") as f:
                _DATA = json.load(f)
    return _DATA


def available():
    return data_path() is not None


def base_forms(word):
    """The word itself, then simpler forms of it (plural, past tense, -ing …), most likely first."""
    w = word.strip().lower()
    out = [w]
    for end, rep in ENDINGS:
        if w.endswith(end) and len(w) - len(end) >= 2:
            stem = w[: len(w) - len(end)] + rep
            out.append(stem)
            if len(stem) > 2 and stem[-1] == stem[-2] and stem[-1] not in "aeiou":   # running -> runn -> run
                out.append(stem[:-1])
    return list(dict.fromkeys(out))


def lookup(word):
    """The meanings of a word: [{pos, label, words, gloss, antonyms}], common meanings first. Empty if the word is unknown."""
    d = _load()
    for form in base_forms(word):
        ids = d["i"].get(form)
        if not ids:
            continue
        meanings = []
        for i in dict.fromkeys(ids):
            pos, words, gloss, anto = d["s"][i]
            others = [w for w in words if w.lower() != form]
            if others or anto:
                meanings.append(dict(pos=pos, label=POS_NAMES.get(pos, pos), words=others, gloss=gloss, antonyms=anto, word=form))
        if meanings:
            return meanings
    return []
