"""These run without the voice model: python -m pytest"""
import json, os, re, subprocess, sys, time
from pathlib import Path

import pytest

from listen_pages import build

ROOT = Path(__file__).parent.parent
DOC = """---
author: x
---
# Title
<!-- hidden -->
> **Note.** See [the plan](plan.md).

- [x] read `a*b` first
- [ ] run it

```python
x = a * b
- not a list
```

---

| Name | Value |
|---|---|
| alpha | 1.5 |
| beta \\| gamma | 2 |

1. First point
2. Second point, which
   goes on
"""


def shown(blocks):
    return ["".join((" " if u["sp"] else "") + u["d"] for u in c) for b in blocks for c in b["cells"]]


def rendered(blocks):
    """Render with made-up times, one second per word."""
    build.phrases(blocks)
    t = 0
    for b in blocks:
        for u in b["order"]:
            if not u.get("beat"):
                u["t"] = t = t + 1
    return build.render(blocks)


def test_reads_a_document_without_a_script():
    text = build.check(build.prepare(DOC, None))
    assert "Done: read a*b first" in text
    assert "alpha. || Value: 1.5." in text
    assert "Number 2: Second point, which goes on" in text
    assert "hidden" not in text and "plan.md" not in text


def test_script_changes_speech_but_not_the_page():
    spec = build.default_script(build.clean(DOC)) | {"say": {"`a*b`": "a times b"}}
    blocks = build.prepare(DOC, spec)
    assert "Done: read a times b first" in build.check(blocks)
    assert "\u2611 read a*b first" in shown(blocks)


@pytest.mark.parametrize("change, message", [
    ({"say": {"not there": "x"}}, "not found in the document"),
    ({"tables": []}, r"1 table\(s\)"),
    ({"code": []}, r"1 code block\(s\)"),
    ({"tables": [{"intro": "A table.", "rows": "{0}."}]}, "exactly|once each"),
    ({"tables": [{"intro": "A table.", "rows": ["{0} {1}"]}]}, "2 rows but 1"),
    ({"titel": "x"}, "unknown script keys"),
])
def test_mistakes_in_a_script_are_explained(change, message):
    with pytest.raises(build.ScriptError, match=message):
        build.prepare(DOC, build.default_script(build.clean(DOC)) | change)


def test_table_can_be_left_unspoken():
    spec = build.default_script(build.clean(DOC)) | {"tables": [{"intro": "For looking up."}]}
    blocks = build.prepare(DOC, spec)
    assert "alpha" in shown(blocks) and "alpha" not in build.check(blocks)
    assert "alpha" in rendered(blocks)[1]


def test_phrases_are_short_ordered_and_on_the_page():
    spec = json.loads((ROOT / "examples/evening-hours.listen.json").read_text("utf-8"))
    blocks = build.prepare((ROOT / "examples/evening-hours.md").read_text("utf-8"), spec)
    brief, doc, phrases, changed, sections = rendered(blocks)
    times = [p[0] for p in phrases]
    assert times == sorted(times)
    assert sum(len(p[2].split()) for p in phrases) / len(phrases) < 7
    assert {int(n) for n in re.findall(r'data-p="(\d+)"', brief + doc)} <= set(range(len(phrases)))
    assert max(p[1] for p in phrases) == len(changed) - 1
    assert sections[0] == ["Briefing", 0] and sections[-1][0] == "Next steps"


def test_document_text_cannot_become_markup():
    blocks = build.prepare("# T\n\nAn <img src=x onerror=alert(1)> tag\n", None)
    assert "<img" not in rendered(blocks)[1]


def test_numbers_and_pronunciations():
    assert build.for_voice("10.21 and 72.0", {}) == ("10 point 2 1 and 72",) * 2
    assert build.for_voice("at ICLR", {"ICLR": "x"}) == ("at [ICLR](/x/)", "at ICLR")


def texts(document):
    return shown(build.prepare(document, None))


def test_asterisks_that_belong_to_the_text_stay():
    assert texts("Area is 2 * 3 = 6, and p* wins.\n") == ["Area is 2 * 3 = 6, and p* wins."]
    assert texts("| M | Acc |\n|---|---|\n| **ours** | 0.91* |\n")[-1] == "0.91*"
    blocks = build.prepare("A **bold *both* word** and *one*, ***all***, `a*b`.\n", None)
    assert shown(blocks) == ["A bold both word and one, all, a*b."]
    assert [(u["d"], u["cls"]) for u in blocks[0]["order"] if u["cls"]] == [
        ("bold", ["b"]), ("both", ["b", "i"]), ("word", ["b"]), ("one", ["i"]), ("all", ["b", "i"]), ("a*b", ["c"])]


def test_code_blocks_keep_every_line():
    code = "- name: x\n---\n<!-- kept -->\n[a](b)\n* y\n"
    assert texts(f"# T\n\n```yaml\n{code}```\n\nAfter.\n") == ["T", code, "After."]
    assert texts("> ```\n> x = 1\n> ```\n\nAfter.\n\n## Next\n") == ["x = 1\n", "After.", "Next"]
    assert texts("> ```\n> x = 1\n\nAfter.\n") == ["x = 1\n", "After."]
    assert texts("````md\n```\nx\n```\n````\nAfter.\n") == ["```\nx\n```\n", "After."]
    with pytest.raises(build.ScriptError, match="never closed"):
        build.prepare("```py\nx = 1\n\n# Rest\n", None)


def test_only_real_front_matter_is_dropped():
    assert texts("---\ntitle: x\ntags:\n  - a\n---\n# T\n") == ["T"]
    assert texts("---\n\nIntroduction.\n\n---\n\n# T\n") == ["Introduction.", "T"]


def test_rows_may_leave_out_cells():
    text = build.check(build.prepare("| a | b | c |\n|---|---|---|\n| 1 | 2 |\n| 3 | | 4 |\n", None))
    assert "1. || b: 2.\n" in text and "3. || c: 4.\n" in text


def test_versions_are_read_in_full():
    assert build.for_voice("version 2.0.1", {})[0] == "version 2 point 0 point 1"


@pytest.mark.parametrize("text", ['He said "yes." No. Then they left.', "(See below.) Yes. They left.", "He said \u201cyes.\u201d No. They left."])
def test_every_sentence_can_be_reached(text):
    _, _, phrases, changed, _ = rendered(build.prepare(text + "\n", None))
    assert {p[1] for p in phrases} == set(range(len(changed))) and len(changed) == 3


@pytest.fixture
def silent(monkeypatch):
    """make() without the voice model."""
    np = pytest.importorskip("numpy")
    def synthesize(blocks, *_):
        for t, u in enumerate(u for b in blocks for u in b["order"] if not u.get("beat")):
            u["t"] = t
        return np.zeros(len(blocks) * build.RATE, dtype="float32")
    monkeypatch.setattr(build, "synthesize", synthesize)


def test_other_files_in_the_output_folder_are_safe(silent, tmp_path):
    pytest.importorskip("soundfile")
    make = lambda text: build.make(build.prepare(text, None), "T", tmp_path, "doc")
    (tmp_path / "audio-podcast.mp3").write_text("mine")
    make("One.\n")
    make("One.\n\nTwo.\n")
    assert len(list(tmp_path.glob("audio-*.mp3"))) == 2 and (tmp_path / "audio-podcast.mp3").exists()
    (tmp_path / "index.html").write_text("my site")
    with pytest.raises(build.ScriptError, match="not made by listen-pages"):
        make("One.\n")
    assert (tmp_path / "index.html").read_text() == "my site"


def test_output_survives_a_windows_code_page(tmp_path):
    (tmp_path / "d.md").write_text("A \u2192 B\n", "utf-8")
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(ROOT / "src")}
    for args in (["guide"], ["check", str(tmp_path / "d.md")]):
        run = subprocess.run([sys.executable, "-m", "listen_pages.cli", *args], env=env, capture_output=True)
        assert run.returncode == 0, run.stderr


def test_page_status_reports_a_failure(monkeypatch, tmp_path):
    pytest.importorskip("mcp")
    from listen_pages import mcp_server as m
    monkeypatch.setattr(m, "HOME", tmp_path)
    monkeypatch.setattr(m.sys, "executable", "false" if os.name != "nt" else sys.executable)
    assert m.make_page("My page", "Hello.\n", {"title": "T"}).startswith("Started")
    m.JOBS["my-page"].wait()
    assert m.page_status("My page").startswith("Failed")
    m.JOBS.clear()
    assert "may have stopped" in m.page_status("My page")


def test_a_stray_comment_mark_is_just_text():
    assert texts("Write <!-- to open one.\n\n```\nx\n```\n\nAfter.\n") == ["Write <!-- to open one.", "x\n", "After."]
    assert texts("<!-- a\n```\nhidden\n```\n-->\nAfter.\n") == ["After."]


@pytest.mark.parametrize("text", ["a* ", "*a ", "[", "x ` ", "**a* ", "| a "])
def test_long_lines_stay_fast(text):
    start = time.perf_counter()
    build.prepare(text * (60_000 // len(text)) + "\n", None)
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize("text", ["|\n", "Intro.\n\n|---|\n\nAfter.\n", "Text\n- \nmore\n", "| a | {1} |\n|---|---|\n| x | y |\n", "# *\nBody\n", "## ``\nBody\n",
                                  "| a |\n|---|\n| 1 | 2 | 3 |\n", "> | a | b |\n> |---|---|\n> | 1 | 2 |\n"])
def test_odd_documents_still_make_a_page(text):
    rendered(build.prepare(text, None))
