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
    assert build.for_voice("version 2.0.1", {})[0] == "version 2 point zero point 1"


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


@pytest.mark.parametrize("text", ["a* ", "*a ", "[x", "a_ ", "_a ", "~~a ", "$a ", "&a", "[a](", "x ` ", "**a* ", "| a "])
def test_long_lines_stay_fast(text):
    start = time.perf_counter()
    build.prepare(text * (60_000 // len(text)) + "\n", None)
    assert time.perf_counter() - start < 5


@pytest.mark.parametrize("text", ["Intro.\n\n|---|\n\nAfter.\n", "Text\n- \nmore\n", "| a | {1} |\n|---|---|\n| x | y |\n", "# *\nBody\n", "## ``\nBody\n",
                                  "| a |\n|---|\n| 1 | 2 | 3 |\n", "> | a | b |\n> |---|---|\n> | 1 | 2 |\n"])
def test_odd_documents_still_make_a_page(text):
    rendered(build.prepare(text, None))


@pytest.mark.parametrize("text", ["", "|\n", "<!-- only a comment -->\n", "| - |\n"])
def test_nothing_to_read_is_explained(text):
    with pytest.raises(build.ScriptError, match="nothing to read"):
        build.prepare(text, None)


@pytest.mark.parametrize("text, voice", [
    ("-12.75", "minus 12 point 7 5"), ("-0.5% now", "minus zero point 5% now"), (".75", "zero point 7 5"), ("p<.05", "p less than zero point zero 5"),
    ("1,234.5", "1,234 point 5"), ("[-0.2,0.4]", "[minus zero point 2, zero point 4]"), ("5-10", "5-10"), ("GPT-4", "GPT-4"), ("2026-12-23", "2026-12-23"),
    ("1e-5", "1 times 10 to the minus 5"), ("10^-3", "10 to the minus 3"), ("$4.2k", "4 point 2 thousand dollars"), ("$5", "$5"), ("~18%", "about 18%"),
    ("x\u00b2", "x squared"), ("(6,4)", "(6, 4)"), ("{2,4,8}", "{2, 4, 8}"), ("[-1,1]", "[minus 1, 1]"), ("k=5,10", "k equals 5, 10"), ("1,234,567", "1,234,567"),
    ("1e-4,1e-5", "1 times 10 to the minus 4, 1 times 10 to the minus 5"), ("n>=5", "n greater than or equal to 5"), ("n<=5", "n less than or equal to 5"),
    ("n!=5", "n not equal to 5"), ("\u22655", "greater than or equal to 5"), (">=", "greater than or equal to"), ("10%-20%", "10% to 20%"), ("5\u201310", "5 to 10"),
    ("16->64", "16 to 64"), ("16\u219264", "16 to 64"), ("10\u2076", "10 to the 6"), ("5\u00d710\u207b\u2075", "5\u00d710 to the minus 5"), ("km\u00b2", "km squared"),
    ("Smith\u00b9", "Smith 1"), ("S1E5", "S1E5"), ("c3975e9", "c3975e9"), ("$1.5 billion", "1 point 5 billion dollars"), ("ICML'21", "ICML 21"), ("0", "zero"), ("0-1", "0-1"), ("0:05", "0:05"), (".env", ".env"), ("n=1,000", "n equals 1,000"), ("72.0", "72")])
def test_numbers_are_spelled_out_for_the_voice(text, voice):
    assert build.for_voice(text, {}) == (voice, voice)


def test_a_number_the_voice_skips_is_reported():
    assert build.unheard_numbers("rate of 75 held", [(0, 4, "\u0279\u02c8At"), (8, 10, ""), (11, 15, "h\u02c8\u025bld")])
    assert not build.unheard_numbers("12 of 1,000", [(0, 2, "tw\u02c8\u025blv"), (6, 11, "w\u02c8\u028cn \u03b8\u02c8Wz\u1d4and")])


def test_a_dot_or_colon_that_starts_a_word_keeps_its_space():
    assert "rate of .75 held. See .env and :8080" in build.check(build.prepare("The rate of .75 held. See .env and :8080\n", None))


def test_literal_stars_next_to_punctuation():
    assert texts("A 5*3 grid (*not* 4x4). Call f(*args) and g(*args).\n") == ["A 5*3 grid (not 4x4). Call f(*args) and g(*args)."]
    assert texts("*p<.05,**p<.01,***p<.001\n") == ["*p<.05,**p<.01,***p<.001"]
    assert texts("**Note:**text\n") == ["Note:text"]


def test_formulas_and_names_keep_their_underscores():
    for text in ("$\\mathcal{D}_\\text{a} = \\{x_{t}, y_{t}\\}$ and $z^*_1 * z^*_2$", "s~_t and z~_{t:k} of x_i", "my_long_name and __init__.py", "V_{a}(s) - ||x||_2 or V_{b}"):
        assert texts(text + "\n") == [text]


def test_say_matches_whole_words_and_numbers():
    spec = {"title": "T", "say": {"5%": "five percent", "ms": "milliseconds", "3x": "three times"}}
    text = build.check(build.prepare("15% more items at 1.3x, then 5%, 20 ms and 3x.\n", spec))
    assert "15% more items at 1.3x, then five percent, 20 milliseconds and three times." in text
    with pytest.raises(build.ScriptError, match="whole words"):
        build.prepare("15% more\n", {"title": "T", "say": {"5%": "x"}})
    for key in (r"\$5", "$5"):
        assert "five dollars each" in build.check(build.prepare("Pay \\$5 each.\n", {"title": "T", "say": {key: "five dollars"}}))


def test_pause_in_a_briefing():
    blocks = build.prepare("Hi.\n", {"title": "T", "briefing": ["One. || Two."]})
    brief, *_ = rendered(blocks)
    assert "|" not in brief and "One. || Two." in build.check(blocks)


@pytest.mark.parametrize("change", [
    {"say": None}, {"say": {"a": 1}}, {"say": ["a"]}, {"say": {"": "x"}}, {"briefing": "Hello"}, {"briefing": None}, {"title": 5}, {"title": " "},
    {"tables": [{"rows": "{0}"}]}, {"tables": [{"intro": None}]}, {"tables": [{"intro": "A.", "row": "{0}"}]}, {"tables": [{"intro": "A.", "rows": 5}]}, {"code": [None]}])
def test_scripts_of_the_wrong_shape_are_explained(change):
    with pytest.raises(build.ScriptError):
        build.prepare("| a |\n|---|\n| 1 |\n", {"title": "T", "tables": [{"intro": "A."}]} | change)


@pytest.mark.parametrize("text, page", [
    ("_very_ __bold__\n", "very bold"), ('[a](http://x.y "Title")\n', "a"), ("[![build](i.svg)](u)\n", "build"), ("[w](https://e.org/A_(b)) x\n", "w x"),
    ("[two\nlines](u)\n", "two lines"), (r"\$5 a\_b" + "\n", "$5 a_b"), ("a &amp; b &lt;c&gt;\n", "a & b <c>"), ("a<br>b\n", "a b"), ("<https://x.y>\n", "https://x.y"),
    ("`\\_ &amp; [a](b) <br>`\n", "\\_ &amp; [a](b) <br>"), ("if a <b and c> d\n", "if a <b and c> d"), ("- [X] done\n", "\u2611 done"), ("Title\n=====\n", "Title"),
    ("a\n\n* * *\n", "a")])
def test_common_markdown_is_understood(text, page):
    assert texts(text) == [page]


def test_crossed_out_text_is_announced():
    assert "was crossed out: 50, 40." in build.check(build.prepare("It was ~~50~~ 40.\n", None))


def test_tables_without_outer_bars_and_rows_of_dashes():
    assert "[tr] 1. || b: 2." in build.check(build.prepare("a | b\n---|---\n1 | 2\n", None))
    assert texts("| a | b |\n|---|---|\n| - | - |\n")[-2:] == ["-", "-"]


def test_lists_and_wrapped_years():
    assert texts("He left in\n1990. Then he moved.\n") == ["He left in 1990. Then he moved."]
    assert texts("The steps:\n3. Three\n4. Four\n") == ["The steps:", "3. Three", "4. Four"]


def test_code_by_indentation():
    assert texts("Run:\n\n    # not a title\n    x = 1\n\n      y\n\nAfter.\n") == ["Run:", "# not a title\nx = 1\n\n  y\n", "After."]
    assert texts("- item\n\n    more of it\n") == ["\u2022"[:0] + "item", "more of it"]
    assert texts("- ```py\n  x\n  ```\n- b\n") == ["  x\n", "b"]


def test_files_from_windows(tmp_path):
    from listen_pages.cli import main, read_text
    for encoding in ("utf-8-sig", "utf-16"):
        (tmp_path / "d.md").write_text("# Title\n", encoding)
        assert read_text(tmp_path / "d.md") == "# Title\n"
    assert texts("\ufeff---\r\ntitle: x\r\n---\r\n# T\r\n") == ["T"]
    (tmp_path / "d.md").write_bytes(b"caf\xe9")
    assert main(["check", str(tmp_path / "d.md")]) == 1


def test_the_section_menu_names_several_titles():
    assert [s[0] for s in rendered(build.prepare("# One\n\nA.\n\n# Two\n\nB.\n", None))[4]] == ["One", "Two"]


def test_page_names_keep_their_letters():
    pytest.importorskip("mcp")
    from listen_pages.mcp_server import folder
    assert folder("R\u00e9sum\u00e9")[1] != folder("R sum")[1]
    assert folder("C++ notes")[1] != folder("C notes")[1]
    long = "Weekly notes for the planning project of the northern branch, meeting of "
    assert folder(long + "16 May")[1] != folder(long + "23 May")[1] and len(folder(long * 9)[1]) <= 60
    assert folder("../../etc/x")[1] == "etc-x" and folder("\u0986\u09ae\u09be\u09b0")[1]


def test_the_words_audio_marker_in_a_document_is_harmless(silent, tmp_path):
    pytest.importorskip("soundfile")
    build.make(build.prepare("Text [[AUDIO]] here.\n", None), "T", tmp_path, "doc")
    assert all("[[AUDIO]]" in (tmp_path / f).read_text() for f in ("index.html", "doc.html"))


def test_an_announcement_stays_with_its_words():
    for text in ("~~Book the old venue~~ Cancelled.\n", "It costs the ~~40 dollars~~ 50 now.\n", "| a | b |\n|---|---|\n| x | ~~40~~ 50 |\n"):
        _, doc, phrases, changed, _ = rendered(build.prepare(text, None))
        i = next(i for i, p in enumerate(phrases) if "crossed out:" in p[2])
        assert re.search("Book|40", doc.split(f'data-p="{i}">')[1][:60]) and re.search("crossed out: (Book|40)", phrases[i][2])
        assert {p[1] for p in phrases} == set(range(len(changed)))


def test_lexicon_words_with_signs(tmp_path):
    from listen_pages.cli import read_lexicon
    assert build.for_voice("in C++ and C", {"C++": "x"})[0] == "in [C++](/x/) and C"
    (tmp_path / "l.json").write_text('{"world model": "x"}')
    with pytest.raises(build.ScriptError, match="single words"):
        read_lexicon(tmp_path / "l.json")


def test_braces_in_a_briefing():
    blocks = build.prepare("Hi.\n", {"title": "T", "briefing": ["The set {a, b} grew by {18%=>18 percent}, {$x_{t}$=>x t}."]})
    assert shown(blocks)[0] == "The set {a, b} grew by 18%, $x_{t}$." and "{a, b} grew by 18 percent, x t." in build.check(blocks)


def test_output_folder_cannot_be_a_file(silent, tmp_path):
    pytest.importorskip("soundfile")
    (tmp_path / "f").write_text("x")
    with pytest.raises(build.ScriptError, match="is a file"):
        build.make(build.prepare("Hi.\n", None), "T", tmp_path / "f", "doc")


def test_a_number_after_a_lexicon_word_is_kept():
    assert build.for_voice("V-JEPA-2", {"JEPA": "x"}) == ("V-[JEPA](/x/) 2", "V-JEPA 2")
    assert build.unheard_numbers("H100 on", [(0, 4, "\u02c8A\u02a7")])


def test_amounts_spread_over_two_words():
    assert build.money(["cost", "$1.5", "billion."]) == ["cost", "1.5", "billion dollars."]
    assert build.money(["$5", "each"]) == ["$5", "each"]


def test_a_space_between_cells_is_heard():
    spec = {"title": "T", "tables": [{"intro": "A.", "rows": "{0} {1}"}]}
    assert "[tr] 12 34" in build.check(build.prepare("| a | b |\n|---|---|\n| 12 | 34 |\n", spec))


@pytest.mark.parametrize("shown, spoken, same", [
    ("18%", "18 percent", True), ("50k", "fifty thousand", True), ("50k", "fifteen thousand", False), ("5-10", "5 to 10", True), ("5-10", "5 to 100", False),
    ("-0.5", "minus zero point five", True), ("-0.5", "0.5", False), ("3x", "three times", True), ("3x", "thirty times", False), ("10\u2076", "ten to the 6", True),
    ("10\u2076", "ten to the 9", False), ("5 of 13", "13 of 5", False), ("2,140", "two thousand one hundred and forty", True), ("2611.14414", "Sigmo", True),
    ("a/K01.md", "the first file", True), ("21", "twenty-one", True), ("3.2, 3.4:", "Sections 3.2 and 3.4:", True), ("1. Idea", "The first idea", True)])
def test_changed_numbers_are_listed(shown, spoken, same):
    listed = "seem to change" in build.check(build.prepare(f"See {shown} here.\n", {"title": "T", "say": {shown: spoken}}))
    assert listed != same
