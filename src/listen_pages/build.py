"""Turn Markdown plus a listening script into a page that reads itself aloud.

The displayed text always comes from the document. The script only changes what is spoken.
Its format is described in guide.md.
"""
import base64, hashlib, html, json, math, os, re, unicodedata
from pathlib import Path

HERE = Path(__file__).parent
RATE = 24000
PAUSE = {"h1": .7, "h2": .7, "thead": .7, "tr": .7, "p": .4, "pre": .5, "li": .35}
A, B, C = "\x01", "\x02", "\x03"          # A shown B spoken C
BEAT = .3                                 # seconds of extra silence at ||
STRONG, EM, STRIKE = "\x05", "\x06", "\x07"   # stand in for **, * and ~~ once they are known to be formatting
CODE = r"`(?:[^`\n]|\n(?!\s*\n))+`"
STOP = r"[.!?][\"')\]\u201d\u2019]*$"         # ends a sentence, also before a closing quote or bracket
BREAK = STOP.replace("?]", "?:;]", 1)     # ends a phrase
LINKERS = set("and or but so because if when while with without for from to in on at of by as than that which who against between into over under per is are was were".split())


class ScriptError(Exception):
    """The listening script does not fit the document. The message says what to change."""


def need(ok, message):
    if not ok:
        raise ScriptError(message)


def literal(c):
    """A punctuation mark that is text, not formatting: moved to a private character until it is shown."""
    return chr(0xE000 + ord(c)) if c.isascii() and not c.isalnum() and not c.isspace() else c


def visible(s):
    return re.sub("[\ue000-\ue07f]", lambda m: chr(ord(m[0]) - 0xE000), s)


def literals(text):
    """Resolve backslash escapes and entities, and protect formulas. Inline code stays as it is."""
    def sub(m):
        if m["code"]:
            return m[0]
        if m["math"]:
            return re.sub(r"[^\w\s|]|_", lambda c: literal(c[0]), m[0])
        if m["entity"]:
            return "".join(literal(" " if c == "\n" else c) for c in html.unescape(m[0]))
        return literal(m["mark"]) if m["mark"] else ""      # a backslash at the end of a line is a line break
    return re.sub(rf"(?P<code>{CODE})|(?P<math>\$\$(?:[^$\n]|\n(?!\s*\n))+\$\$|(?<![\\$\w])\$(?=[^\s$])(?:[^$\n]|\n(?!\s*\n))*?[^\s$\\]\$(?![\d$]))"
                  r"|(?P<entity>&(?:#\d{1,7}|#[xX][0-9a-fA-F]{1,6}|[a-zA-Z][a-zA-Z0-9]{1,30});)|\\(?:(?P<mark>[!-/:-@\[-`{-~])|(?=\n))", sub, text)


SIGNS = {"<": "less than", ">": "greater than", "<=": "less than or equal to", ">=": "greater than or equal to", "\u2264": "less than or equal to",
         "\u2265": "greater than or equal to", "=": "equals", "==": "equals", "!=": "not equal to", "\u2260": "not equal to", "->": "to", "=>": "to",
         "\u2192": "to", "\u21d2": "to", "\u2248": "about", "~": "about"}
MONEY = {"$": "dollars", "\u20ac": "euros", "\u00a3": "pounds"}
SCALE = {"k": "thousand", "K": "thousand", "M": "million", "B": "billion"}
SCALES = "hundred|thousand|million|billion|trillion"
RAISED = str.maketrans("\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207b", "0123456789-", "\u207a")


def for_voice(s, lexicon):
    """What the voice model gets, and the same text without pronunciation marks.

    The voice skips or misreads many signs, sometimes together with the number beside them, so they become words here.
    """
    def number(m):
        whole, *rest = m[0].split(".")
        if len(rest) > 1:                                   # a version or an address: 2.0.1
            return " point ".join([whole, *rest])
        return whole if rest == ["0"] else f"{whole} point {' '.join(rest[0])}"
    def raised(m):
        power = m[2].translate(RAISED)
        if len(m[1]) > 3:                                   # after a word it is a note, not a power
            return f"{m[1]} {power}"
        return m[1] + {"2": " squared", "3": " cubed"}.get(power, f" to the {power}")
    if s in SIGNS:
        return SIGNS[s], SIGNS[s]
    minus = "[-\u2212]"
    s = re.sub(rf"([^\W\d_]*[\w)])([{re.escape(''.join(map(chr, RAISED)))}]+)", raised, s)
    s = re.sub(rf"(?<=\d)\^\{{?({minus}?\d+)\}}?", r" to the \1", s)
    s = re.sub(rf"(?<![\w.])(\d{{1,2}}(?:\.\d+)?|\d+(?:\.\d+)?(?=[eE]{minus}))[eE]({minus}|\+)?(\d+)\b",       # 1e-5, but not c3975e9
               lambda m: f"{m[1]} times 10 to the {'' if m[2] in (None, '+') else '-'}{m[3]}", s)
    s = re.sub(rf"\s*(->|=>|[<>!=]=|[<>=~\u2264\u2265\u2260\u2192\u21d2\u2248])\s*(?=[$\u20ac\u00a3]?{minus}?[$\u20ac\u00a3]?\.?\d)", lambda m: f" {SIGNS[m[1]]} ", s).lstrip()
    s = re.sub(r"(?<=[%\u00b0])[-\u2013](?=\.?\d)|(?<=\d)\u2013(?=\.?\d)|(?<=\.\d)-(?=\d*\.\d)|(?<=\.\d\d)-(?=\d*\.\d)", " to ", s)      # ranges
    s = re.sub(r"(?<![\d.,])\d+(?:,\d+)+(?!\d)", lambda m: m[0] if re.fullmatch(r"[1-9]\d{0,2}(,\d{3})+", m[0]) else m[0].replace(",", ", "), s)
    s = re.sub(rf"(\.\d+),(?=\.?\d)|(?<=\d)(),(?={minus}\.?\d)", r"\1, ", s)                  # 0.2,0.4 is two numbers
    s = re.sub(rf"(?<![\w.)\]%\u00b0\-\u2212]){minus}(?=[$\u20ac\u00a3]?\.?\d)", "minus ", s)
    s = re.sub(r"(?<![\w.])\.(?=\d+(?!\.?\d))", "0.", s)
    s = re.sub(rf"([$\u20ac\u00a3])(\d[\d,]*(?:\.\d+)?)(?:\s?({SCALES}|[kKMB])\b|(?<=\.\d)\b|(?<=\.\d\d)\b)",
               lambda m: " ".join(filter(None, [m[2], SCALE.get(m[3], m[3]), MONEY[m[1]]])), s)
    s = re.sub(r"\d+(?:\.\d+)+", number, s)
    s = re.sub(r"(?<![\w.,:\-])0(?![\w:]|[.,-]\d)", "zero", s)
    s = re.sub(r"(?<=[^\W\d_])['\u2019](?=\d\d\b)", " ", s)           # ICML'21
    if not lexicon:
        return s, s
    words = "|".join(sorted(map(re.escape, lexicon), key=len, reverse=True))
    s = re.sub(rf"(?<!\w)({words})[-'\u2019](?=\d)", r"\1 ", s)           # the number would vanish into the word
    return re.sub(rf"(?<!\w)({words})(?!\w)", lambda m: f"[{m[1]}](/{lexicon[m[1]]}/)", s), s


def money(words):
    """"$1.5", "billion" -> "1.5", "billion dollars": the words are spoken together but arrive one by one."""
    words = list(words)
    for i in range(len(words) - 1):
        amount, scale = re.search(r"([$\u20ac\u00a3])(\d[\d,]*(?:\.\d+)?)$", words[i]), re.match(rf"({SCALES})\b", words[i + 1])
        if amount and scale:
            words[i] = words[i][:amount.start()] + amount[2]
            words[i + 1] = f"{scale[1]} {MONEY[amount[1]]}{words[i + 1][scale.end():]}"
    return words


UNITS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
ORDINALS = "zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def quantities(text):
    """The numbers in a text, in order and with their signs, written as digits or as words. Not those in names, paths and ids."""
    text = re.sub(r"\S*[/_]\S*|\S+\.(?:md|py|js|ts|txt|json|ya?ml|toml|pdf|csv)\b|\b\d{4}\.\d{4,5}\b", " ", text)
    text = re.sub(r"(?<=\d)[kKMB]\b", lambda m: " " + SCALE[m[0]], text)
    text = " ".join(for_voice(w, {})[0] for w in text.split()).lower()
    small = {**{w: i for i, w in enumerate(UNITS)}, **{w: i for i, w in enumerate(ORDINALS)}, **{w: 20 + 10 * i for i, w in enumerate(TENS)}}
    big = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9, "trillion": 10**12}
    found, total, value, digits, sign, before = [], 0, None, None, 1, ""
    def end():
        nonlocal total, value, digits, sign
        if value is not None:
            found.append(sign * (total + float(f"{value}.{digits}" if digits else value)))
        total, value, digits, sign = 0, None, None, 1
    for w in re.findall(r"(?<![^\W_])\d+(?:,\d{3})*|[^\W\d_]+|[,;:()]", text):
        n = int(w.replace(",", "")) if w[0].isdigit() and w[0].isascii() else small.get(w)
        if n is not None and digits is not None and n < 10:
            digits += str(n)
        elif n is not None:
            if value is not None and (before in TENS and 0 < n < 10 or before in big and n < big[before]):
                value += n                                  # forty | two, three hundred | five, two thousand | one
            else:
                keep = sign if value is None else 1
                end()
                value, sign = n, keep
        elif w == "point" and value is not None and digits is None:
            digits = ""
        elif w in big and value is not None:
            value, digits = round(float(f"{value}.{digits}") * big[w]) if digits else value * big[w], None
            if big[w] >= 1000:
                total, value = total + value, 0
        elif not (w == "and" and before == "hundred"):
            end()
            sign = -1 if w == "minus" else 1
            if w == "minus":
                before = w
                continue
        before = w if w != "and" else before
    end()
    return found


def mark(text, say, used):
    """Attach the spoken wording to the parts of the text that "say" names. Only whole words and numbers match."""
    forms = {form: key for key in say for form in (key, visible(literals(key)))}
    if not forms:
        return text
    def whole(key):
        before = r"(?<![^\W_])" if key[0].isalnum() else r"(?<!\d)" if re.match(r"[.,]\d", key) else r"(?<![^\W_])" if re.match(r"[-\u2212]\.?\d", key) else ""
        after = r"(?![^\W_])" if key[-1].isalnum() else ""
        return (before + (r"(?<!\d[.,])" if key[0].isdigit() else "") + re.escape(key) + after + (r"(?![.,]\d)" if key[-1].isdigit() else ""))
    out, end = "", 0
    for m in re.finditer("|".join(whole(f) for f in sorted(forms, key=len, reverse=True)), visible(text)):   # same length as text
        used.add(forms[m[0]])
        out += text[end:m.start()] + A + text[m.start():m.end()] + B + say[forms[m[0]]] + C
        end = m.end()
    return out + text[end:]


def emphasis(text):
    """Replace the *, _ and ~~ that are formatting with STRONG, EM and STRIKE. The others belong to the text and stay."""
    # Look only at what is shown: not at the words between B and C, and not inside code.
    seen = [i for m in re.finditer(f"{B}.*?{C}|{A}|(.)", text, re.S) if m[1] for i in [m.start()]]
    chars = "".join(text[i] for i in seen)
    chars = re.sub(r"`[^`]*`", lambda m: re.sub(r"[*_~]", "x", m[0]), chars)
    space = lambda c: not c.strip()
    punct = lambda c: unicodedata.category(visible(c))[0] in "PS"
    runs, swap, floor = [], {}, {}                          # floor: below it, no run can open for this kind of closer
    for m in re.finditer(r"\*+|_+", chars):
        before, after = chars[max(0, m.start() - 1):m.start()], chars[m.end():m.end() + 1]
        left = not space(after) and (not punct(after) or space(before) or punct(before))
        right = not space(before) and (not punct(before) or space(after) or punct(after))
        opens, closes = left, right
        if m[0][0] == "_":                                  # only around whole words: not snake_case, not x_{t}
            opens = left and (space(before) or before in "([\"'\u201c*")
            closes = right and re.match(r"[.,;:!?)\]\"'\u201d*]*(\s|$)", chars[m.end():m.end() + 9]) is not None
        elif m[0] == "**" and before and before in ":.!?":  # **Note:**text is common, and clearly meant as bold
            closes = True
        run = dict(ch=m[0][0], at=[seen[i] for i in range(*m.span())], size=len(m[0]), opens=opens, closes=closes)
        while run["closes"] and run["at"]:
            fits = lambda o: o["ch"] == run["ch"] and o["at"] and not (
                (o["closes"] or run["opens"]) and (o["size"] + run["size"]) % 3 == 0 and (o["size"] % 3 or run["size"] % 3))
            kind = run["ch"], run["size"] % 3, run["opens"]
            k = next((k for k in range(len(runs) - 1, floor.get(kind, 0) - 1, -1) if fits(runs[k])), None)
            if k is None:
                floor[kind] = len(runs)
                break
            del runs[k + 1:]
            opener, both = runs[k]["at"], min(2, len(runs[k]["at"]), len(run["at"]))
            for ends in (opener[-both:], run["at"][:both]):
                swap.update({i: "" for i in ends} | {ends[0]: STRONG if both == 2 else EM})
            del opener[-both:], run["at"][:both]
        if run["opens"]:
            runs.append(run)
    for m in re.finditer(r"(?<!~)~~(?=[^\s~])([^~]*[^\s~])~~(?!~)", chars):
        for i in (m.start(), m.end() - 2):
            swap.update({seen[i]: STRIKE, seen[i + 1]: ""})
    return "".join(swap.get(i, c) for i, c in enumerate(text))


def units(text):
    """Inline Markdown -> words: d shown, s spoken, sp space before, cls styles."""
    out, on, sp = [], set(), False
    signs = f"{STRONG}{EM}{STRIKE}`"
    for m in re.finditer(f"{A}(.*?){B}(.*?){C}|([{signs}])|(\\s+)|([^\\s{A}{signs}]+)", emphasis(text)):
        if m[3]:
            on ^= {{STRONG: "b", EM: "i", STRIKE: "x", "`": "c"}[m[3]]}
            if m[3] == STRIKE:                              # the comma is heard as the end of the crossed-out words
                begins = "x" in on
                out.append(dict(d="", s="crossed out:" if begins else ",", sp=sp, cls=[], changed=True)); sp = sp and not begins
        elif m[4]:
            sp = True
        else:
            changed = m[5] is None
            shown = m[1] if changed else m[5]
            cls = on | ({"c"} if "`" in shown else set())
            d = visible(re.sub(f"[{signs}]", "", shown))
            out.append(dict(d=d, s=visible(m[2]) if changed else d, sp=sp, cls=sorted(cls), changed=changed))
            sp = False
    return out


def written(cell):
    return "".join((" " if u["sp"] else "") + u["d"] for u in cell)


def said(text):
    """Spoken-only words; || becomes a pause."""
    return [dict(d="", s="" if w == "||" else w, sp=True, cls=[], changed=True, beat=w == "||")
            for w in text.split()]


def tidy(order):
    """Join template text and cells cleanly: one space between, no doubled full stops."""
    out = []
    for u in order:
        if u["s"] == "." and out and out[-1]["s"][-1:] in ".?!":
            continue
        out.append(u)
    return out


def gap(prev, u):
    """Is there a space before u when spoken?"""
    if prev is None or re.fullmatch(r"[.,;:!?]*[\"')\]\u201d\u2019]*(?:\s.*)?", u["s"], re.S):      # not .5 or .env
        return ""
    return " " if u["sp"] or u.get("apart") or not prev["d"] else ""


TICK = {"x": ("\u2611", "Done:"), "X": ("\u2611", "Done:"), " ": ("\u2610", "To do:"), "~": ("\u25d0", "Waiting for a check:")}


SEPARATOR = r"\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?"       # the line under a table's header


def scan(md):
    """-> (kind, line) for each line, where kind is text, open, code or close. Quote marks are taken off code blocks."""
    fence, quoted, comment, opening, blank, listed = "", 0, False, "", True, False
    lines, done = md.splitlines(), 0
    last_end = max((i for i, line in enumerate(lines) if "-->" in line), default=-1)
    for i, line in enumerate(lines):
        if i < done:
            continue
        if fence and quoted and not line.lstrip().startswith(">"):
            yield "close", fence                            # the quote ended, and the code with it
            fence = ""
        if fence:
            bare = re.sub(rf"^(\s*> ?){{0,{quoted}}}", "", line)
            closed = re.fullmatch(rf"\s*{re.escape(fence)}{re.escape(fence[0])}*\s*", bare)
            yield ("close", fence) if closed else ("code", bare)
            fence = "" if closed else fence
            continue
        if not comment and blank and not listed and re.match(r"( {4}|\t)\s*\S", line):
            done = i                                        # code by indentation
            while done < len(lines) and re.match(r" {4}|\t|\s*$", lines[done]):
                done += 1
            block = "\n".join(re.sub(r"^( {1,4}|\t)", "", x) for x in lines[i:done]).rstrip().split("\n")
            tildes = "~" * max([6, *(len(t) + 1 for x in block for t in re.findall("~+", x))])
            yield from [("open", tildes), *(("code", x) for x in block), ("close", tildes)]
            blank = True
            continue
        if re.match(r"\s*([-*+]|\d+[.)])\s", line):
            listed = True
        elif re.match(r"#|\S", line) and (blank or line[0] == "#"):
            listed = False
        blank = not line.strip()
        prose = re.sub(r"`[^`]*`", "", line)
        if comment or line.lstrip().startswith("<!--"):     # one that is never closed is just text
            comment = "-->" not in prose.rpartition("<!--")[2] and i < last_end
        elif m := re.match(r"((?:\s*>)*)\s*(?:(?:[-*+]|(\d+\.))\s+)?(`{3,}(?=[^`]*$)|~{3,})", line):
            fence, quoted, opening = m[3], m[1].count(">"), line[m.start(3):].strip()
            if m[2]:
                yield "text", m[2]
            yield "open", opening
            continue
        yield "text", line
    need(not fence or quoted, f"a code block is never closed. It opens with: {opening[:60]}")
    if fence:
        yield "close", fence


def clean(md):
    """Drop what is never shown: front matter, comments, link targets, divider lines, layout tags. Code stays as it is."""
    md = md.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    md = re.sub(r"\A---\n[\w-]+:(?: .*)?\n(?:(?:[\w-]+:|[ \t]|- |#).*\n|\n)*---(?:\n|\Z)", "", md)
    code = rf"(?P<code>{CODE})"
    label = r"!?\[(?P<label>(?:`[^`\n]*`|[^\[\]\n`]|\n(?!\s*\n)|\[[^\[\]\n]*\])*)\]"
    target = r"""\(\s*(?:<[^<>\n]*>|(?:[^\s()]|\([^\s()]*\))*)(?:\s+(?:"[^"\n]*"|'[^'\n]*'))?\s*\)"""
    value = r"""(?:"[^"\n]*"|'[^'\n]*'|[^\s"'<>]+)"""
    tag = rf"</?(?:details|summary|div|p|center|span|section|br|hr)(?:\s+(?:open|[\w:-]+={value}))*\s*/?>"
    def prose(text):
        text = re.sub(code + r"|<!--.*?-->", lambda m: m["code"] or "", text, flags=re.S)
        text = literals(text)
        text = re.sub(rf"{code}|{tag}", lambda m: m["code"] or " ", text, flags=re.I)
        text = re.sub(code + r"|<(?P<url>(?:https?://|mailto:)[^\s<>]+)>", lambda m: m["code"] or m["url"], text)
        for _ in range(3):                                  # a picture can be inside a link
            text = re.sub(f"{code}|{label}{target}", lambda m: m["code"] or m["label"], text)
        text = re.sub(r"(?:\A|(?<=\n\n))(?!\s*(?:[#>|]|[-*+] |\d+\. ))(\S[^\n]*)\n(=+|-{2,})[ \t]*(?=\n|\Z)",
                      lambda m: ("# " if m[2][0] == "=" else "## ") + m[1], text)
        return re.sub(r"(?m)^[\s>]*?([-*_])([ \t]*\1){2,}[ \t]*$", "", text)
    out, text = [], []
    for kind, line in scan(md):
        if kind == "text":
            text.append(line)
            continue
        out += [prose("\n".join(text))] if text else []
        text = []
        out.append(line)
    return "\n".join(out + [prose("\n".join(text))]) + "\n"


def parse(md):
    """Headings, paragraphs, quotes, lists, checkboxes, tables and code blocks."""
    blocks, cur, underlined = [], None, False
    lines = [(state, line if state != "text" else re.sub(r"^(> ?)+", "", line.strip())) for state, line in scan(md)]
    is_separator = lambda s: "|" in s and re.fullmatch(SEPARATOR, s.strip())
    for (state, s), (after, under) in zip(lines, lines[1:] + [("", "")]):
        if state != "text":
            if state == "open":
                blocks.append(["pre", ""])
            elif state == "code":
                blocks[-1][1] += s + "\n"
            cur = None
            continue
        item = re.match(r"(?:[-*+]|(\d+)\.) ", s)
        if item and item[1] and item[1] != "1" and (cur == "p" and not re.search(r"[.:;!?][\"')*_]*$", blocks[-1][1])
                                                    or cur in ("p", "ul") and len(item[1]) > 3):
            item = None                                     # a sentence that wrapped before "1990. "
        if not s:
            cur = None
        elif m := re.match(r"(#+) (.*)", s):
            blocks.append(["h1" if len(m[1]) == 1 else "h2", m[2]]); cur = None
        elif item:
            blocks.append(["li", s]); cur = "ol" if item[1] else "ul"
        elif s.startswith("|") or "|" in s and (cur == "table" or after == "text" and is_separator(under)):
            if cur != "table":
                blocks.append(["table", []]); cur, underlined = "table", False
            if is_separator(s) and not underlined:
                underlined = True
                continue
            blocks[-1][1].append([c.strip().replace("\\|", "|") for c in
                                  re.split(r"(?<!\\)\|", re.sub(r"^\||(?<!\\)\|$", "", s))])
        elif cur in ("p", "ul", "ol"):
            blocks[-1][1] += " " + s
        else:
            blocks.append(["p", s]); cur = "p"
    blocks = [b for b in blocks if b[0] != "table" or any(map(any, b[1]))]
    for kind, rows in blocks:
        if kind == "table":                                 # rows may leave out cells at the end
            width = max(map(len, rows), default=0)
            for row in rows:
                row += [""] * (width - len(row))
    return blocks


def default_script(source):
    """A plain script for reading a document as it is, with no AI involved."""
    blocks = parse(source)
    tables = []
    for kind, rows in blocks:
        if kind == "table":
            head = [re.sub(r"[{}|]", "", written(units(h))).strip() for h in rows[0]]
            tables.append({"intro": f"Next is a table. The columns are: {', '.join(filter(None, head))}.",
                           "rows": [" || ".join((f"{h}: " if i and h else "") + f"{{{i}}}." for i, h in enumerate(head) if row[i])
                                    for row in rows[1:]]})
    title = next((t for k, b in blocks if k in ("h1", "h2") and (t := written(units(b)).strip())), "Listen page")
    return {"title": title, "tables": tables, "code": ["A code block, shown on the page." for k, _ in blocks if k == "pre"]}


def validate(spec):
    """Explain a script of the wrong shape, before anything is made from it."""
    text = lambda v: isinstance(v, str)
    texts = lambda v: isinstance(v, list) and all(map(text, v))
    need(isinstance(spec, dict) and text(spec.get("title")) and spec["title"].strip(), "the script needs a title, as text")
    known = {"title", "briefing", "say", "tables", "code"}
    need(set(spec) <= known, f"unknown script keys: {sorted(set(spec) - known)}")
    need(texts(spec.get("briefing", [])), '"briefing" must be a list of paragraphs')
    need(texts(spec.get("code", [])), '"code" must be a list of descriptions, one for each code block')
    say = spec.get("say", {})
    need(isinstance(say, dict) and all(k.strip() and text(v) for k, v in say.items()), '"say" must be {"text in the document": "what to say"}, with no empty key')
    tables = spec.get("tables", [])
    need(isinstance(tables, list), '"tables" must be a list with one entry for each table')
    for i, t in enumerate(tables, 1):
        need(isinstance(t, dict) and text(t.get("intro")), f'table {i} in the script needs an "intro", as text')
        need(set(t) <= {"intro", "rows"}, f'table {i} in the script has unknown keys: {sorted(set(t) - {"intro", "rows"})}')
        need(t.get("rows") is None or text(t["rows"]) or texts(t["rows"]), f'"rows" of table {i} must be one template, or a list of templates')


def script(source, spec):
    """-> blocks: dict(kind, cells=[[unit...]], order=[unit...] in speaking order)."""
    validate(spec)
    say = spec.get("say", {})
    parsed = parse(source)
    for name, kind in (("tables", "table"), ("code", "pre")):
        have, want = len(spec.get(name, [])), sum(k == kind for k, _ in parsed)
        need(have == want, f'the document has {want} {"table" if kind == "table" else "code block"}(s), "{name}" has {have}')
    used, tables, code, out = set(), iter(spec.get("tables", [])), iter(spec.get("code", [])), []
    for para in spec.get("briefing", []):
        u = units(re.sub(r"\{((?:[^{}]|\{[^{}]*\})*?)=>(.*?)\}", f"{A}\\1{B}\\2{C}", para))
        for w in u:
            if w["d"] == "||":
                w.update(d="", s="", beat=True)
        out.append(dict(kind="p", brief=True, cells=[u], order=u))
    for kind, body in parsed:
        if kind == "table":
            head, *rows = [[units(mark(c, say, used)) for c in r] for r in body]
            table = next(tables)
            out.append(dict(kind="thead", cells=head, order=said(table["intro"])))
            templates = table.get("rows")
            if templates is None:
                out += [dict(kind="tr", cells=cells, order=[]) for cells in rows]
                continue
            if isinstance(templates, str):
                templates = [templates] * len(rows)
            need(len(rows) == len(templates), f"{len(rows)} rows but {len(templates)} templates in the table: {table['intro'][:60]}")
            for cells, tpl in zip(rows, templates):
                order = []
                numbers = [int(n) for n in re.findall(r"\{(\d+)\}", tpl)]
                filled = {i for i, c in enumerate(cells) if c}
                need(len(numbers) == len(set(numbers)) and filled <= set(numbers) <= set(range(len(cells))),
                     f"a row has {len(cells)} cells, so its template must use {{0}} to {{{len(cells) - 1}}} once each "
                     f"(empty cells can be left out): {tpl[:80]}")
                apart = False
                for part in re.split(r"(\{\d+\})", tpl):
                    cell = cells[int(part[1:-1])] if part[:1] == "{" else None
                    if cell and apart:                      # "{0} {1}": the space is in the template, not in the cell
                        cell[0]["apart"] = True
                    apart = cell is None and (part[-1:].isspace() or apart and not part)
                    order += said(part) if cell is None else cell
                order = tidy(order)
                out.append(dict(kind="tr", cells=cells, order=order))
        elif kind == "pre":
            shown = [dict(d=body, s="", sp=False, cls=[], changed=True)]
            out.append(dict(kind="pre", cells=[shown], order=said(next(code))))
        else:
            lead = ""
            if kind == "li" and (m := re.match(r"(\d+)\. ", body)):
                lead, body = f"{A}{m[1]}.{B}Number {m[1]}:{C} ", body[m.end():]
            elif kind == "li" and (m := re.match(r"[-*+] \[([ xX~])\] ", body)):
                lead, body = "{}{}{}{}{} ".format(A, TICK[m[1]][0], B, TICK[m[1]][1], C), body[m.end():]
            elif kind == "li":
                body = body[2:]
            u = units(lead + mark(body, say, used))
            out.append(dict(kind=kind, cells=[u], order=u))
    unused = sorted(set(say) - used)
    need(not unused, f'"say" entries not found in the document as whole words, or hidden inside a longer entry: {unused}. Name links, pictures and headings by the words you see, without the address, brackets or #')
    return out


def phrases(blocks):
    """Number the units into calm phrases: about 3 to 7 words, broken where a reader would breathe.

    A phrase stays inside one table cell. Spoken-only words join the cell text they lead into.
    """
    n = 0
    size = lambda ph: sum(len(u["s"].split()) for u in ph)
    for b in blocks:
        cell = {id(u): i for i, c in enumerate(b["cells"]) for u in c}
        run = []                                  # phrases since the last pause
        for u in b["order"] + [dict(beat=True)]:
            if not u.get("beat"):
                cur = run[-1] if run else []
                here = next((cell[id(v)] for v in cur if id(v) in cell), None)
                other = id(u) in cell and here is not None and cell[id(u)] != here
                closing = len(u["s"].split()) == 1 and u["s"][-1:] in ".,;" and not other
                new = not cur or other or re.search(BREAK, cur[-1]["s"])
                hidden = lambda v: not v["d"] and v["s"][-1:] == ":" and id(v) in cell     # "crossed out:" stays with the words it is about
                if cur and here is not None and hidden(cur[-1]):
                    new = other
                elif cur and here is not None and hidden(u):
                    new = True
                elif not new and not closing and size(cur) >= 3 and not (id(u) in cell and here is None):
                    new = size(cur) + len(u["s"].split()) > 7 or cur[-1]["s"][-1:] == "," \
                        or u["s"].lower() in LINKERS or u["s"][:1] == "("
                if not new:
                    cur.append(u); continue
                run.append([u])
                # Never leave "a", "the", "of" hanging at the end of a phrase.
                while len(cur) > 1 and not other and cur[-1]["s"].lower() in LINKERS | {"a", "an", "the", "its"}:
                    run[-1].insert(0, cur.pop())
                continue
            merged = []
            for ph in run:
                prev = merged[-1] if merged else None
                same = prev and len({cell[id(v)] for v in prev + ph if id(v) in cell}) < 2
                if same and size(ph) == 1 and size(prev) <= 8 and not re.search(BREAK, prev[-1]["s"]):
                    prev += ph
                else:
                    merged.append(ph)
            for ph in merged:
                for v in ph:
                    v["p"] = n
                n += 1
            run = []


def pick_device(wanted):
    """"auto" takes the GPU with the most free memory if it has room, otherwise the CPU."""
    import torch
    if wanted != "auto":
        need(re.fullmatch(r"cpu|mps|cuda(:\d+)?", wanted), f"unknown device {wanted}: use auto, cpu, cuda, cuda:1 or mps")
        need(wanted != "mps" or torch.backends.mps.is_available(), "there is no Apple graphics processor (mps) here")
        need(wanted[:4] != "cuda" or int(wanted[5:] or 0) < torch.cuda.device_count(), f"there is no graphics card {wanted} here")
        return wanted
    free = [(torch.cuda.mem_get_info(i)[0], i) for i in range(torch.cuda.device_count())]
    return f"cuda:{max(free)[1]}" if free and max(free)[0] > 4 * 2**30 else "cpu"


def unheard_numbers(text, heard):
    """The numbers that the voice skipped or cut short. heard: (start, end, phonemes) for each piece of the text."""
    lost = []
    for m in re.finditer(r"\d[\d,]*", text):
        pieces = [(text[a:z], p) for a, z, p in heard if a < m.end() and z > m.start()]
        sounds = "".join(p for _, p in pieces)
        letters = sum(len(re.findall(r"[^\W\d_]+", re.sub(r"(?<=\d)['\u2019]?(st|nd|rd|th|s)\b", "", t))) for t, _ in pieces)
        vowels = len(re.findall("[AIOQWYaiuæɑɔəɛɜɪʊʌᵊᵻ]", sounds))
        if vowels < max(1, math.ceil(len(re.sub("[0,]", "", m[0])) / 2)) + letters:     # "twelve" has one vowel for two digits
            lost.append(repr(text[max(0, m.start() - 25):m.end() + 15]))
    return lost


def synthesize(blocks, lexicon, voice, device):
    import warnings
    warnings.filterwarnings("ignore")                           # deprecation notices from inside the voice model
    import espeakng_loader, numpy as np, torch
    from kokoro import KPipeline
    torch.backends.nnpack.set_flags(False)                      # silences a warning on some CPUs
    where = str(espeakng_loader.get_data_path())
    need(len(where) < 160, f"installed in too deep a folder for the speech library, which allows 160 characters: {where}")
    device = pick_device(device)
    if device == "cpu":
        torch.set_num_threads(min(8, os.cpu_count() or 1))      # more only slows it down
    print(f"Making the voice on {device} ...", flush=True)
    pipe = KPipeline(lang_code=voice[0], repo_id="hexgrad/Kokoro-82M", device=device)
    try:
        pipe.load_voice(voice)
    except Exception as e:
        raise ScriptError(f"the voice {voice} could not be loaded: {e}")
    audio, now, missed, silent = [], 0.0, 0, []
    def silence(sec):
        nonlocal now
        audio.append(np.zeros(int(sec * RATE), dtype="float32")); now += int(sec * RATE) / RATE
    def speak(part):
        nonlocal now, missed
        marked, text, spans, prev = "", "", [], None
        for u, word in zip(part, money(u["s"] for u in part)):
            spoken, plain = for_voice(word, lexicon)
            g = gap(prev, u); prev = u
            marked, text = marked + g + spoken, text + g
            spans.append((len(text), len(text) + len(plain)))
            text += plain
        tokens, heard, cursor, skipped = [], [], 0, 0
        plainly = lambda t: t.translate(str.maketrans("\u2018\u2019\u201c\u201d", "''\"\""))     # the voice model curls quotes
        text_plainly = plainly(text)
        for r in pipe(marked, voice=voice):
            for t in r.tokens:
                # Look only a little ahead: a wrong match far away would take the timing of every word before it.
                at = text_plainly.find(plainly(t.text), cursor, cursor + skipped + len(t.text) + 40)
                if at < 0:
                    missed += 1; skipped += len(t.text) + 1; continue
                skipped = 0
                cursor = at + len(t.text)
                heard.append((at, cursor, t.phonemes or ""))
                if t.start_ts is not None and t.end_ts is not None:
                    tokens.append((at, cursor, now + t.start_ts, now + t.end_ts))
            audio.append(r.audio.numpy()); now += len(r.audio) / RATE
        silent.extend(unheard_numbers(text, heard))
        last = tokens[0][2] if tokens else now
        for u, (a, z) in zip(part, spans):
            hit = [t for t in tokens if t[0] < z and t[1] > a]
            if not hit and re.search(r"\w", u["s"]):
                missed += 1; print("no timing:", repr(u["s"]))
            u["t"] = min(t[2] for t in hit) if hit else last
            last = max(t[3] for t in hit) if hit else last
    for i, b in enumerate(blocks):
        if i * 10 // len(blocks) > (i - 1) * 10 // len(blocks):
            print(f"voice {100 * i // len(blocks)}%", flush=True)
        part = []
        for u in b["order"] + [dict(beat=True, end=True)]:
            if not u.get("beat"):
                part.append(u); continue
            if part:
                speak(part); part = []
                silence(PAUSE[b["kind"]] if u.get("end") else BEAT)
    for around in silent:
        print("number not spoken in full:", around)
    print(f"{now / 60:.1f} min of audio, {missed} words without timing, {len(silent)} numbers not spoken in full")
    return np.concatenate(audio)


def render(blocks):
    """-> (briefing html, document html, phrases [time, sentence, spoken, cell], changed sentences, sections)."""
    out, changed, sections, esc = [], [], [], html.escape
    cell_of = {id(u): i for i, (_, c) in enumerate((b, c) for b in blocks for c in b["cells"]) for u in c}
    number = {id(c): i for i, (_, c) in enumerate((b, c) for b in blocks for c in b["cells"])}
    for b in blocks:
        fresh, prev = True, None
        spoken = [u for u in b["order"] if not u.get("beat")]
        after_pause = {id(u) for p, u in zip(b["order"], b["order"][1:]) if p.get("beat")}
        for i, u in enumerate(spoken):
            if fresh or id(u) in after_pause:
                changed.append(0)
            if u["p"] == len(out):
                # Spoken-only words point at the cell they lead into.
                cell = next((cell_of[id(v)] for v in spoken[i:] if id(v) in cell_of), number[id(b["cells"][0])])
                out.append([round(u["t"], 2), len(changed) - 1, "", cell])
            out[-1][2] += (gap(prev, u) if out[-1][2] else "") + u["s"]; prev = u
            changed[-1] |= u["changed"]
            fresh = bool(re.search(STOP, u["s"]))
    def words(cell):
        text, open_p = "", None
        for u in cell:
            p = u.get("p")
            if p != open_p:
                text += "</span>" if open_p is not None else ""
            text += " " if u["sp"] else ""
            if p != open_p:
                text += f'<span class="w" data-p="{p}">' if p is not None else ""
                open_p = p
            text += f'<span class="{" ".join(u["cls"])}">{esc(u["d"])}</span>' if u["cls"] else esc(u["d"])
        return text + ("</span>" if open_p is not None else "")
    several = sum(b["kind"] == "h1" for b in blocks) > 1
    brief, doc, table = "", "", None
    for b in blocks:
        kind, cells = b["kind"], b["cells"]
        if table and kind != "tr":
            doc += "</tbody></table></div>"; table = None
        if b.get("brief"):
            brief += f"<p>{words(cells[0])}</p>"
        elif kind == "thead":
            table = [written(c) for c in cells]
            doc += (f'<div class="scroll"><table class="c{len(table)}"><thead><tr data-c="{number[id(cells[0])]}">'
                    + "".join(f"<th>{esc(h)}</th>" for h in table) + "</tr></thead><tbody>")
        elif kind == "tr":
            doc += "<tr>" + "".join(f'<td data-l="{esc(h)}" data-c="{number[id(c)]}">{words(c)}</td>' for h, c in zip(table, cells)) + "</tr>"
        else:
            if kind == "pre":
                doc += f'<pre data-c="{number[id(cells[0])]}">{esc(cells[0][0]["d"])}</pre>'
                continue
            tag = "p" if kind in ("p", "li") else "h2"
            doc += f'<{tag} class="{kind}">{words(cells[0])}</{tag}>'
            if tag == "h2" and b["order"]:
                sections.append(["Full document" if kind == "h1" and not several else written(cells[0]), out[b["order"][0]["p"]][0]])
    return brief, doc + ("</tbody></table></div>" if table else ""), out, [int(c) for c in changed], [*([["Briefing", 0]] if brief else []), *sections] or [["Document", 0]]


def prepare(document, spec):
    """Read the script against the document, and check that the shown words are the document's own."""
    src = clean(document)
    blocks = script(src, default_script(src) if spec is None else spec)
    need(any(re.search(r"\w", u["s"]) for b in blocks for u in b["order"]), "there is nothing to read aloud in this document")
    ticks = "".join(t for t, _ in TICK.values())
    plain = lambda s: re.sub(rf"[\s*_~`#|>\\{ticks}]+", "", visible(s))
    bare, underlined, header = "", False, False
    for kind, line in scan(src):
        s = re.sub(r"^[\s>]*", "", line.rstrip())
        if kind == "text" and (s[:1] == "|" or header and "|" in s) and not underlined and re.fullmatch(SEPARATOR, s):
            underlined = True                               # only the first one in a table is not a row
            continue
        header = kind == "text" and "|" in s and not re.match(r"#+ |[-*+] |\d+\. ", s)
        underlined = underlined and kind == "text" and "|" in s
        if kind == "text":
            bare += re.sub(r"^[-*+] (\[[ xX~]\] )?", "", s)
        elif kind == "code":
            bare += line
    bare = plain(bare)
    shown = plain("".join(u["d"] for b in blocks if not b.get("brief") for c in b["cells"] for u in c))
    if shown != bare:
        at = next((i for i, (x, y) in enumerate(zip(shown, bare)) if x != y), min(len(shown), len(bare)))
        raise ScriptError(f"the page would not show the document's own text, near: {bare[max(0, at - 40):at + 40]}")
    return blocks


def check(blocks):
    """The spoken text, then every unchanged word a voice is likely to trip over."""
    lines, odd = [], {}
    for b in blocks:
        line, prev = "", None
        for u in b["order"]:
            if u.get("beat"):
                line += " ||"; continue
            line += gap(prev, u) + u["s"]; prev = u
            if not u["changed"] and re.search(r"[$*\\_{}<>=\u2190-\u22ff\u2070-\u209f^~@#+/]|\d{4}\.\d{5}|\d[kKM]\b|\.(md|py|js|ts|txt|json|ya?ml|toml|pdf|csv)\b", u["s"]):
                odd[u["s"]] = odd.get(u["s"], 0) + 1
        if line:
            lines.append(f"[{'briefing' if b.get('brief') else b['kind']}] {line}")
    words = sum(len(u["s"].split()) for b in blocks for u in b["order"])
    lines += ["", f"{words} spoken words, about {max(1, round(words / 145))} min. Awkward words left: {len(odd)}"]
    lines += [f"  {n}x {w}" for w, n in odd.items()]
    def reordered(shown, spoken):
        rest = iter(quantities(spoken))
        return not all(n in rest for n in quantities(shown))    # each one, in the same order
    reworded = {f"  {u['d']}  is spoken as  {u['s']}": 1 for b in blocks for u in b["order"] if u["changed"] and u.get("d") and re.search(r"\w", u["s"]) and reordered(u["d"], u["s"])}
    if reworded:
        lines += [f"Numbers that seem to change when spoken, so check each one: {len(reworded)}", *reworded]
    return "\n".join(lines)


def make(blocks, title, out, name, lexicon=None, voice="af_heart", device="auto", pages=None, pdf=None):
    """Write index.html + audio-*.mp3 (for hosting) and <name>.html (one file with everything inside). pages: those of the file pdf."""
    import soundfile as sf
    out = Path(out)
    need(not out.exists() or out.is_dir(), f"{out} is a file. Choose a folder for the page")
    ours = '<script type="text/plain" id="mp3">'                # in every page this tool has made
    for page in {out / "index.html", out / f"{name}.html"}:
        need(not page.exists() or ours in page.read_text("utf-8", errors="replace"),
             f"{page} was not made by listen-pages, so it is left alone. Choose another output folder")
    phrases(blocks)
    wav = synthesize(blocks, {**json.loads((HERE / "lexicon.json").read_text("utf-8")), **(lexicon or {})}, voice, device)
    out.mkdir(parents=True, exist_ok=True)
    index = out / "index.html"
    old = re.search(r'"audio": "(audio-[0-9a-f]{8}\.mp3)"', index.read_text("utf-8")) if index.exists() else None
    # Constant bitrate: with a variable one, browsers seek to the wrong place, seconds off.
    audio = out / f"audio-{hashlib.sha256(wav.tobytes()).hexdigest()[:8]}.mp3"
    sf.write(audio, wav, RATE, format="MP3", bitrate_mode="CONSTANT", compression_level=.7)
    brief, doc, parts, changed, sections = render(blocks)
    data = json.dumps(dict(phrases=parts, changed=changed, sections=sections, audio=audio.name, dur=round(len(wav) / RATE, 2),
                           **(dict(source=hashlib.sha256(Path(pdf).read_bytes()).hexdigest()[:16], name=name,
                                   pages=[dict(w=round(p["width"], 2), h=round(p["height"], 2), text=p["text"], links=p["links"]) for p in pages]) if pages else {})),
                      ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    pictures = [f"page-{i:03}.webp" for i in range(1, len(pages or []) + 1)]
    if pages:
        from .pdf import layer
        for file, p in zip(pictures, pages):
            (out / file).write_bytes(p["image"])
        library = {f.name: f.read_bytes() for f in (HERE / "pdfjs").glob("*.mjs")}
        for file, code in library.items():                      # writes the highlights into the PDF
            (out / file).write_bytes(code)
    def page(sound):
        shown = doc
        if pages:
            shown = layer(blocks, pages, (lambda i: "data:image/webp;base64," + base64.b64encode(pages[i]["image"]).decode()) if sound else pictures.__getitem__)
        inside = dict(pdf=Path(pdf).read_bytes(), pdfjs=library["pdf.min.mjs"], **{"pdfjs-worker": library["pdf.worker.min.mjs"]}) if pages and sound else {}
        fill = dict(TITLE=html.escape(title), BRIEF=brief, DOC=shown, DATA=data, AUDIO=sound,
                    PDF="".join(f'<script type="text/plain" id="{i}">{base64.b64encode(b).decode()}</script>\n' for i, b in inside.items()),
                    **{k: (HERE / f).read_text("utf-8") if pages else "" for k, f in (("VIEWER", "viewer.js"), ("VIEWCSS", "viewer.css"))})
        return re.sub(r"\[\[(TITLE|BRIEF|DOC|DATA|AUDIO|PDF|VIEWER|VIEWCSS)\]\]", lambda m: fill[m[1]], (HERE / "page.html").read_text("utf-8"))
    index.write_text(page(""), "utf-8")
    single = out / f"{name}.html"
    single.write_text(page(base64.b64encode(audio.read_bytes()).decode()), "utf-8")
    if old and old[1] != audio.name:                            # last, so that a failure leaves the old page working
        (out / old[1]).unlink(missing_ok=True)
    return single, audio
