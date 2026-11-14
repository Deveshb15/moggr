import asyncio

from moggr import mcp_tools, notes
from moggr.events import Hub


def test_saved_notes_come_back_by_any_word_newest_first(tmp_path):
    f = tmp_path / "n" / "notes.jsonl"
    notes.save(f, "  passport   expires in March ", clock=lambda: 0)
    notes.save(f, "gift idea for mom: a kindle", clock=lambda: 60)
    assert notes.search(f, "when does my passport expire")[0]["text"] == "passport expires in March"
    assert [n["text"] for n in notes.search(f, "")] == ["gift idea for mom: a kindle", "passport expires in March"]
    assert notes.load(f)[1]["at"] == "1970-01-01 05:30"  # IST


def test_empty_notes_are_refused_and_bad_lines_skipped(tmp_path):
    f = tmp_path / "notes.jsonl"
    assert notes.search(f, "x") == []
    try:
        notes.save(f, "   ")
        raise AssertionError("empty note saved")
    except ValueError:
        pass
    f.write_text('{"at": "x", "text": "ok"}\nnot json\n')
    assert notes.load(f) == [{"at": "x", "text": "ok"}]


def test_note_tools(tmp_path):
    call = lambda tools, name, args: str(asyncio.run(tools.call_tool(name, args)))
    assert "aren't set up" in call(mcp_tools.build(None, None, Hub()), "save_note", {"text": "x"}).replace("\\'", "'")
    tools = mcp_tools.build(None, None, Hub(), notes=tmp_path / "notes.jsonl")
    assert "saved" in call(tools, "save_note", {"text": "buy milk"})
    assert "buy milk" in call(tools, "search_notes", {"query": "milk"})
