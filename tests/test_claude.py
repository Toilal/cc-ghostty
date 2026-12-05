from __future__ import annotations

from pathlib import Path

from cc_ghostty import claude


def test_a_transcript_title_reads_only_what_was_added(tmp_path: Path) -> None:
    path = tmp_path / "s.jsonl"
    path.write_text(
        '{"type":"user","message":"hi"}\n{"type":"ai-title","aiTitle":"First"}\n'
    )
    assert claude.transcript_title(path) == "First"

    with path.open("a") as transcript:
        transcript.write('{"type":"custom-title","customTitle":"Mine"}\n')
        transcript.write('{"type":"ai-title","aiTitle":"Later"')
    assert claude.transcript_title(path) == "Mine"
    assert claude._titles[path][2] == "First"

    with path.open("a") as transcript:
        transcript.write("}\n")
    assert claude.transcript_title(path) == "Mine"
    assert claude._titles[path][2] == "Later"
