"""These run without the voice model: python -m pytest"""
import json, re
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
