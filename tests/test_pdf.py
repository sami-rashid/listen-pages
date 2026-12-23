"""The PDF reader without a layout model: letters in, words out."""
from collections import Counter

import pytest

from listen_pages import pdf

KNOWN = {"interaction", "aware", "traffic", "proactive", "with", "end", "to", "the", "follows", "work", "car", "following", "scoring", "functions"}


def ink(text, x=0, line=0, size=10, font="Times"):
    out = []
    for c in text:
        out.append((" ", None, 0, "", 0) if c == " " else ("\n", None, 0, "", 0) if c == "\n" else (c, (0, x, line * 12, x + 5, line * 12 + 10), size, font, -line * 12))
        x += 5
        if c == "\n":
            x, line = 0, line + 1
    return out


def reader(say=None, lexicon=()):
    r = pdf.Reader.__new__(pdf.Reader)
    r.spec, r.lexicon, r.known, r.seen = {"say": say or {}}, lexicon, KNOWN, {"interaction-aware"}
    r.body, r.computer_modern, r.read, r.asked, r.used_say, r.skipped, r.dropped = 10, False, {}, [], set(), Counter(), []
    return r


def spoken(text, **more):
    return " ".join(u["s"] for c in reader(**more).sentence([ink(text)]) for u in c if u["s"].strip())


@pytest.mark.parametrize("text, words", [
    ("proac-\ntive work", ["proactive", "work"]), ("proac\x02tive", ["proactive"]), ("interaction-\naware", ["interaction-aware"]),
    ("end-to-\nend", ["end-to-end"]), ("car-\nfollowing", ["car-following"])])
def test_words_split_over_two_lines(text, words):
    got = pdf.tokens(ink(text), KNOWN, {"interaction-aware"})
    assert [w[0] for w in got] == words
    assert all(c[1] for w in got for c in w[1])


@pytest.mark.parametrize("text, said", [
    ("the work [5]–[7] follows", "the work follows"), ("the work [3, 4], with", "the work , with"), ("the work of [15] follows", "the work of reference 15 follows"),
    ("work (Smith et al., 2020) follows", "work follows"), ("e.g., traffic", "for example, traffic"), ("Section III-B.3 follows", "Section 3 B 3 follows"),
    ("below 10 s with", "below 10 seconds with"), ("at 15Hz with", "at 15 hertz with"), ("see https://a.b/c. the", "see the link. the")])
def test_what_is_said_instead(text, said):
    assert spoken(text) == said


def test_an_interval_is_not_a_citation():
    assert "[0, 1]" in spoken("the range [0, 1] with")


def test_a_capital_heading_is_read_as_words():
    cells = reader().sentence([ink("II. SCORING FUNCTIONS")], heading=True)
    assert [u["s"] for u in cells[0]] == ["Section 2.", "Scoring", "Functions"]


def formula(*parts):
    """("r", 0) stands on the line, ("c", -1) below it, ("2", 1) above it."""
    out = []
    for text, level in parts:
        out += [(c, (0, 0, 0, 5, 10), 7 if level else 10, "CMMI10", 3 * level) for c in text]
    return pdf.math_words(out, 10, KNOWN)


@pytest.mark.parametrize("parts, said", [
    ([("r", 0), ("2", 1), ("c", -1)], "R C squared"), ([("∆p", 0)], "delta P"), ([("n≥5", 0)], "N is at least 5"), ([("t", 0), ("max", -1)], "T max"),
    ([("s", 0), ("−1", 1)], "S to the minus 1"), ([("t=1,...,T", 0)], "T equals 1 to T"), ([("x", 0), ("t=1", -1)], None), ([("x\x12", 0)], None)])
def test_formulas(parts, said):
    assert formula(*parts) == said


def test_boxes_follow_the_lines():
    boxes = pdf.Reader.boxes([c for c in ink("ab\ncd") if c[1]])
    assert len(boxes) == 2 and boxes[0][2] < boxes[1][2]


def spaced(text, x=0, y=0):
    return [(c, (0, x + 5 * i, y, x + 5 * i + 5, y + 10), 10, "Times", -y) for i, c in enumerate(text)]


def test_lines_for_selecting():
    got = pdf.lines(spaced("two words") + [("\n", None, 0, "", 0)] + spaced("next", y=12))
    assert got == [[0, 10, "two words", [0, 15, 20, 45]], [12, 10, "next", [0, 20]]]


def test_columns_are_not_one_line():
    assert [line[2] for line in pdf.lines(spaced("left") + spaced("right", x=300))] == ["left", "right"]


def test_a_raised_number_stays_on_its_line():
    got = pdf.lines(spaced("Bae") + [("\n", None, 0, "", 0)] + [("1", (0, 15.2, -3, 18, 3), 6, "Times", 3)] + [("\n", None, 0, "", 0)] + spaced(", X", x=18.5))
    assert [line[2] for line in got] == ["Bae1, X"]
    assert len(got[0][3]) == 2 * len(got[0][2].split(" "))


def test_a_word_without_letters_does_not_remove_its_line():
    strange = [("\x03", (0, 25, 0, 30, 10), 10, "Symbol", 0)]
    assert pdf.lines(spaced("some ") + strange + spaced(" words", x=30))[0][2] == "some \ufffd words"


def test_only_the_last_hyphen_of_a_line_is_soft():
    hyphen = lambda x: [("\x02", (0, x, 0, x + 5, 10), 10, "Times", 0)]
    assert pdf.lines(spaced("a ") + hyphen(10) + spaced(" envi", x=15) + hyphen(40))[0][2] == "a \ufffd envi\u00ad"


def test_sideways_text_is_left_out():
    assert pdf.lines([(c, (0, 5, 100 - 9 * i, 14, 109 - 9 * i), 10, "Times", 0) for i, c in enumerate("arXiv")]) == []
