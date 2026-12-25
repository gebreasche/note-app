"""Tracked changes in ODT files: written as ODF changed regions, read back by the Editor, hidden from every other reader."""
from vidgrab import docread_ooxml
from vidgrab.docmodel import Doc, Para, Run
from vidgrab.docread import read_document
from vidgrab.docwrite import write_odt


def _doc():
    return Doc(blocks=[Para([Run("Keep "), Run("added", rev="ins|Sam|2026-12-24T10:00:00Z"), Run(" and "),
                             Run("removed", rev="del|Sam|2026-12-24T10:01:00Z"), Run(" end.")]),
                       Para([Run("Second paragraph.")])])


def _revs(doc):
    return [(r.text, r.rev.split("|")[0], r.rev.split("|")[1]) for b in doc.blocks if hasattr(b, "runs") for r in b.runs if r.rev]


def test_round_trip_keeps_changes(tmp_path):
    out = tmp_path / "t.odt"
    write_odt(_doc(), str(out))
    docread_ooxml.KEEP_REVISIONS = True
    try:
        d = read_document(str(out))
    finally:
        docread_ooxml.KEEP_REVISIONS = False
    assert _revs(d) == [("added", "ins", "Sam"), ("removed", "del", "Sam")]
    assert "".join(r.text for r in d.blocks[0].runs) == "Keep added and removed end."
    assert [r.rev for r in d.blocks[1].runs] == [""]


def test_other_readers_see_the_final_text(tmp_path):
    out = tmp_path / "t.odt"
    write_odt(_doc(), str(out))
    d = read_document(str(out))
    assert "".join(r.text for r in d.blocks[0].runs) == "Keep added and  end."
    assert not _revs(d)


def test_libreoffice_style_file(tmp_path):
    import zipfile
    out = tmp_path / "t.odt"
    write_odt(Doc(blocks=[Para([Run("x")])]), str(out))
    src = zipfile.ZipFile(out).read("content.xml").decode()
    src = src.replace("<office:text>", '<office:text><text:tracked-changes text:track-changes="true">'
        '<text:changed-region text:id="a"><text:insertion><office:change-info><dc:creator>Ann</dc:creator><dc:date>2026-01-01T00:00:00</dc:date></office:change-info></text:insertion></text:changed-region>'
        '<text:changed-region text:id="b"><text:deletion><office:change-info><dc:creator>Bob</dc:creator><dc:date>2026-01-02T00:00:00</dc:date></office:change-info><text:p>gone</text:p></text:deletion></text:changed-region>'
        '</text:tracked-changes><text:p><text:change-start text:change-id="a"/>new<text:change-end text:change-id="a"/><text:change text:change-id="b"/>tail</text:p>')
    out2 = tmp_path / "u.odt"
    with zipfile.ZipFile(out) as zi, zipfile.ZipFile(out2, "w") as zo:
        for n in zi.namelist():
            zo.writestr(n, src if n == "content.xml" else zi.read(n))
    docread_ooxml.KEEP_REVISIONS = True
    try:
        d = read_document(str(out2))
    finally:
        docread_ooxml.KEEP_REVISIONS = False
    got = [(r.text, r.rev.split("|")[0], r.rev.split("|")[1]) for b in d.blocks if hasattr(b, "runs") for r in b.runs if r.rev]
    assert ("new", "ins", "Ann") in got and ("gone", "del", "Bob") in got


def test_editor_accepts_a_change_in_an_odt(tmp_path):
    from test_editor import app          # noqa: F401
    from vidgrab import editor_review as ev
    from vidgrab import editor_bridge as eb
    out = tmp_path / "t.odt"
    write_odt(_doc(), str(out))
    docread_ooxml.KEEP_REVISIONS = True
    try:
        d = read_document(str(out))
    finally:
        docread_ooxml.KEEP_REVISIONS = False
    q, _ = eb.doc_to_qt(d)
    assert "removed" in q.toPlainText()
    back = eb.qt_to_doc(q, {})
    write_odt(back, str(tmp_path / "b.odt"))
    docread_ooxml.KEEP_REVISIONS = True
    try:
        assert _revs(read_document(str(tmp_path / "b.odt"))) == [("added", "ins", "Sam"), ("removed", "del", "Sam")]
    finally:
        docread_ooxml.KEEP_REVISIONS = False
