"""Build assets/thesaurus.json.gz from the Princeton WordNet 3.0 database files (data.* and index.*).

    python tools/build_thesaurus.py <folder with data.noun, index.noun, ...>

WordNet 3.0 is free to use and redistribute with its licence (assets/WORDNET-LICENSE.txt). The output holds, for every
word, its meanings in common-first order: part of speech, the words that mean the same, a short explanation and opposites.
"""
import gzip
import json
import re
import sys
from pathlib import Path

POS = {"noun": "n", "verb": "v", "adj": "a", "adv": "r"}


def clean(w):
    w = re.sub(r"\((a|p|ip)\)$", "", w)
    return w.replace("_", " ")


def read_data(folder, kind):
    syn = {}
    for line in (folder / f"data.{kind}").read_text(encoding="utf-8").splitlines():
        if line.startswith("  "):
            continue
        head, _, gloss = line.partition(" | ")
        t = head.split()
        off = t[0]
        n = int(t[3], 16)
        words = [clean(t[4 + 2 * i]) for i in range(n)]
        k = 4 + 2 * n
        pc = int(t[k])
        ptrs = []
        for i in range(pc):
            sym, o, p, st = t[k + 1 + 4 * i: k + 5 + 4 * i]
            ptrs.append((sym, o, p, st))
        syn[off] = (words, gloss.split(";")[0].strip(), [(o, p) for sym, o, p, st in ptrs if sym == "!"])
    return syn


def main(folder):
    folder = Path(folder)
    data = {k: read_data(folder, k) for k in POS}
    synsets, key = [], {}
    for k, p in POS.items():
        for off in data[k]:
            key[(p, off)] = len(synsets)
            synsets.append(None)
    for k, p in POS.items():
        for off, (words, gloss, ants) in data[k].items():
            anto = []
            for o, pp in ants:
                tgt = data[{v: kk for kk, v in POS.items()}[pp if pp != "s" else "a"]].get(o)
                if tgt:
                    anto += tgt[0][:1]
            synsets[key[(p, off)]] = [p, words, gloss, sorted(set(anto))]
    index = {}
    for k, p in POS.items():
        for line in (folder / f"index.{k}").read_text(encoding="utf-8").splitlines():
            if line.startswith("  "):
                continue
            t = line.split()
            lemma, cnt = clean(t[0]), int(t[2])
            offs = t[-int(t[2]):] if False else t[6 + int(t[3]): 6 + int(t[3]) + int(t[2])]
            ids = []
            for o in offs:
                i = key.get((p, o))
                if i is None:
                    i = key.get(("a", o))
                if i is not None:
                    ids.append(i)
            index.setdefault(lemma, []).extend(ids)
    out = Path(__file__).resolve().parent.parent / "assets" / "thesaurus.json.gz"
    with gzip.open(out, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump({"s": synsets, "i": index}, f, ensure_ascii=False, separators=(",", ":"))
    print(out, out.stat().st_size // 1024, "KB;", len(synsets), "meanings,", len(index), "words")


if __name__ == "__main__":
    main(sys.argv[1])
