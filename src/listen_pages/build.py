"""Turn Markdown plus a listening script into a page that reads itself aloud.

The displayed text always comes from the document. The script only changes what is spoken.
Its format is described in guide.md.
"""
import base64, hashlib, html, json, os, re
from pathlib import Path

HERE = Path(__file__).parent
RATE = 24000
PAUSE = {"h1": .7, "h2": .7, "thead": .7, "tr": .7, "p": .4, "pre": .5, "li": .35}
A, B, C = "\x01", "\x02", "\x03"          # A shown B spoken C
BEAT = .3                                 # seconds of extra silence at ||
STRONG, EM = "\x05", "\x06"                # stand in for ** and * once they are known to be formatting
STOP = r"[.!?][\"')\]\u201d\u2019]*$"         # ends a sentence, also before a closing quote or bracket
BREAK = STOP.replace("?]", "?:;]", 1)     # ends a phrase
LINKERS = set("and or but so because if when while with without for from to in on at of by as than that which who against between into over under per is are was were".split())


class ScriptError(Exception):
    """The listening script does not fit the document. The message says what to change."""


def need(ok, message):
    if not ok:
        raise ScriptError(message)


def for_voice(s, lexicon):
    """What the voice model gets, and the same text without pronunciation marks."""
    def number(m):
        whole, *rest = m[0].split(".")
        if len(rest) > 1:                                   # a version or an address: 2.0.1
            return " point ".join([whole, *rest])
        return whole if rest == ["0"] else f"{whole} point {' '.join(rest[0])}"
    s = re.sub(r"\d+(?:\.\d+)+", number, s)
    if not lexicon:
        return s, s
    words = "|".join(sorted(map(re.escape, lexicon), key=len, reverse=True))
    return re.sub(rf"\b({words})\b", lambda m: f"[{m[1]}](/{lexicon[m[1]]}/)", s), s


def mark(text, say, used):
    keys = sorted(say, key=len, reverse=True)
    if not keys:
        return text
    def sub(m):
        used.add(m[0])
        return A + m[0] + B + say[m[0]] + C
    return re.sub("|".join(map(re.escape, keys)), sub, text)


def emphasis(text):
    """Replace the asterisks that are formatting with STRONG and EM. The others belong to the text and stay."""
    # Look only at what is shown: not at the words between B and C, and not inside code.
    seen = [i for m in re.finditer(f"{B}.*?{C}|{A}|(.)", text, re.S) if m[1] for i in [m.start()]]
    chars = "".join(text[i] for i in seen)
    chars = re.sub(r"`[^`]*`", lambda m: m[0].replace("*", "x"), chars)
    runs, swap, floor = [], {}, {}                          # floor: below it, no run can open for this kind of closer
    for m in re.finditer(r"\*+", chars):
        before, after = chars[m.start() - 1:m.start()], chars[m.end():m.end() + 1]
        run = dict(at=[seen[i] for i in range(*m.span())], size=len(m[0]), opens=bool(after.strip()), closes=bool(before.strip()))
        while run["closes"] and run["at"]:
            fits = lambda o: o["opens"] and o["at"] and not (
                (o["closes"] or run["opens"]) and (o["size"] + run["size"]) % 3 == 0 and (o["size"] % 3 or run["size"] % 3))
            kind = run["size"] % 3, run["opens"]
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
    return "".join(swap.get(i, c) for i, c in enumerate(text))


def units(text):
    """Inline Markdown -> words: d shown, s spoken, sp space before, cls styles."""
    out, on, sp = [], set(), False
    for m in re.finditer(f"{A}(.*?){B}(.*?){C}|([{STRONG}{EM}`])|(\\s+)|([^\\s`{A}{STRONG}{EM}]+)", emphasis(text)):
        if m[3]:
            on ^= {{STRONG: "b", EM: "i", "`": "c"}[m[3]]}
        elif m[4]:
            sp = True
        else:
            changed = m[5] is None
            shown = m[1] if changed else m[5]
            cls = on | ({"c"} if "`" in shown else set())
            d = re.sub(f"[{STRONG}{EM}`]", "", shown)
            out.append(dict(d=d, s=m[2] if changed else d, sp=sp,
                            cls=sorted(cls), changed=changed))
            sp = False
    return out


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
    if prev is None or u["s"][:1] in ".,;:":
        return ""
    return " " if u["sp"] or not prev["d"] else ""


TICK = {"x": ("\u2611", "Done:"), " ": ("\u2610", "To do:"), "~": ("\u25d0", "Waiting for a check:")}


def scan(md):
    """-> (kind, line) for each line, where kind is text, open, code or close. Quote marks are taken off code blocks."""
    fence, quoted, comment, opening = "", 0, False, ""
    lines = md.splitlines()
    last_end = max((i for i, line in enumerate(lines) if "-->" in line), default=-1)
    for i, line in enumerate(lines):
        if fence and quoted and not line.lstrip().startswith(">"):
            yield "close", fence                            # the quote ended, and the code with it
            fence = ""
        if fence:
            bare = re.sub(rf"^(\s*> ?){{0,{quoted}}}", "", line)
            closed = re.fullmatch(rf"\s*{re.escape(fence)}{re.escape(fence[0])}*\s*", bare)
            yield ("close", fence) if closed else ("code", bare)
            fence = "" if closed else fence
            continue
        prose = re.sub(r"`[^`]*`", "", line)
        if comment or line.lstrip().startswith("<!--"):     # one that is never closed is just text
            comment = "-->" not in prose.rpartition("<!--")[2] and i < last_end
        elif m := re.match(r"((?:\s*>)*)\s*(`{3,}(?=[^`]*$)|~{3,})", line):
            fence, quoted, opening = m[2], m[1].count(">"), line[m.end(1):].strip()
            yield "open", opening
            continue
        yield "text", line
    need(not fence or quoted, f"a code block is never closed. It opens with: {opening[:60]}")
    if fence:
        yield "close", fence


def clean(md):
    """Drop what is never shown: front matter, comments, link targets, divider lines. Code stays as it is."""
    md = re.sub(r"\A---\n[\w-]+:(?: .*)?\n(?:(?:[\w-]+:|[ \t]|- |#).*\n|\n)*---(?:\n|\Z)", "", md)
    def prose(text):
        code = r"(?P<code>`[^`\n]+`)"
        text = re.sub(code + r"|<!--.*?-->", lambda m: m["code"] or "", text, flags=re.S)
        text = re.sub(code + r"|!?\[(?P<label>(?:`[^`\n]*`|[^\[\]\n])+)\]\([^)\s]+\)", lambda m: m["code"] or m["label"], text)
        return re.sub(r"(?m)^\s*(-{3,}|\*{3,})\s*$", "", text)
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
    blocks, cur = [], None
    for state, line in scan(md):
        if state != "text":
            if state == "open":
                blocks.append(["pre", ""])
            elif state == "code":
                blocks[-1][1] += line + "\n"
            cur = None
            continue
        s = re.sub(r"^(> ?)+", "", line.strip())
        if not s:
            cur = None
        elif m := re.match(r"(#+) (.*)", s):
            blocks.append(["h1" if len(m[1]) == 1 else "h2", m[2]]); cur = None
        elif s.startswith("|"):
            row = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", re.sub(r"^\||(?<!\\)\|$", "", s))]
            if cur != "table":
                blocks.append(["table", []]); cur = "table"
            if not re.fullmatch(r"[\s|:-]+", s):
                blocks[-1][1].append(row)
        elif re.match(r"([-*+] |\d+\. )", s):
            blocks.append(["li", s]); cur = "text"
        elif cur == "text":
            blocks[-1][1] += " " + s
        else:
            blocks.append(["p", s]); cur = "text"
    blocks = [b for b in blocks if b != ["table", []]]      # lines with only bars and dashes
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
            head = [re.sub(r"[*`{}]", "", h).strip() for h in rows[0]]
            tables.append({"intro": f"Next is a table. The columns are: {', '.join(filter(None, head))}.",
                           "rows": [" || ".join((f"{h}: " if i and h else "") + f"{{{i}}}." for i, h in enumerate(head) if row[i])
                                    for row in rows[1:]]})
    title = next((t for k, b in blocks if k in ("h1", "h2") and (t := re.sub(r"[*`]", "", b).strip())), "Listen page")
    return {"title": title, "tables": tables, "code": ["A code block, shown on the page." for k, _ in blocks if k == "pre"]}


def script(source, spec):
    """-> blocks: dict(kind, cells=[[unit...]], order=[unit...] in speaking order)."""
    known = {"title", "briefing", "say", "tables", "code"}
    need(isinstance(spec, dict) and spec.get("title"), "the script needs a title")
    need(set(spec) <= known, f"unknown script keys: {sorted(set(spec) - known)}")
    say = spec.get("say", {})
    parsed = parse(source)
    for name, kind in (("tables", "table"), ("code", "pre")):
        have, want = len(spec.get(name, [])), sum(k == kind for k, _ in parsed)
        need(have == want, f'the document has {want} {"table" if kind == "table" else "code block"}(s), "{name}" has {have}')
    used, tables, code, out = set(), iter(spec.get("tables", [])), iter(spec.get("code", [])), []
    for para in spec.get("briefing", []):
        u = units(re.sub(r"\{(.*?)=>(.*?)\}", f"{A}\\1{B}\\2{C}", para))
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
                for part in re.split(r"(\{\d+\})", tpl):
                    order += cells[int(part[1:-1])] if part[:1] == "{" else said(part)
                order = tidy(order)
                out.append(dict(kind="tr", cells=cells, order=order))
        elif kind == "pre":
            shown = [dict(d=body, s="", sp=False, cls=[], changed=True)]
            out.append(dict(kind="pre", cells=[shown], order=said(next(code))))
        else:
            lead = ""
            if kind == "li" and (m := re.match(r"(\d+)\. ", body)):
                lead, body = f"{A}{m[1]}.{B}Number {m[1]}:{C} ", body[m.end():]
            elif kind == "li" and (m := re.match(r"[-*+] \[([ x~])\] ", body)):
                lead, body = "{}{}{}{}{} ".format(A, TICK[m[1]][0], B, TICK[m[1]][1], C), body[m.end():]
            elif kind == "li":
                body = body[2:]
            u = units(lead + mark(body, say, used))
            out.append(dict(kind=kind, cells=[u], order=u))
    unused = sorted(set(say) - used)
    need(not unused, f'"say" entries not found in the document, or hidden inside a longer entry: {unused}')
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
                if not new and not closing and size(cur) >= 3 and not (id(u) in cell and here is None):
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
    if wanted != "auto":
        return wanted
    import torch
    free = [(torch.cuda.mem_get_info(i)[0], i) for i in range(torch.cuda.device_count())]
    return f"cuda:{max(free)[1]}" if free and max(free)[0] > 4 * 2**30 else "cpu"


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
    audio, now, missed = [], 0.0, 0
    def silence(sec):
        nonlocal now
        audio.append(np.zeros(int(sec * RATE), dtype="float32")); now += int(sec * RATE) / RATE
    def speak(part):
        nonlocal now, missed
        marked, text, spans, prev = "", "", [], None
        for u in part:
            heard, plain = for_voice(u["s"], lexicon)
            g = gap(prev, u); prev = u
            marked, text = marked + g + heard, text + g
            spans.append((len(text), len(text) + len(plain)))
            text += plain
        tokens, cursor = [], 0
        for r in pipe(marked, voice=voice):
            for t in r.tokens:
                at = text.find(t.text, cursor)
                if at < 0:
                    missed += 1; continue
                cursor = at + len(t.text)
                if t.start_ts is not None and t.end_ts is not None:
                    tokens.append((at, cursor, now + t.start_ts, now + t.end_ts))
            audio.append(r.audio.numpy()); now += len(r.audio) / RATE
        last = tokens[0][2] if tokens else now
        for u, (a, z) in zip(part, spans):
            hit = [t for t in tokens if t[0] < z and t[1] > a]
            if not hit and re.search(r"\w", u["s"]):
                missed += 1; print("no timing:", repr(u["s"]))
            u["t"] = min(t[2] for t in hit) if hit else last
            last = max(t[3] for t in hit) if hit else last
    for b in blocks:
        part = []
        for u in b["order"] + [dict(beat=True, end=True)]:
            if not u.get("beat"):
                part.append(u); continue
            if part:
                speak(part); part = []
                silence(PAUSE[b["kind"]] if u.get("end") else BEAT)
    print(f"{now / 60:.1f} min of audio, {missed} words without timing")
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
    title = lambda c: "".join((" " if u["sp"] else "") + u["d"] for u in c)
    brief, doc, table = "", "", None
    for b in blocks:
        kind, cells = b["kind"], b["cells"]
        if table and kind != "tr":
            doc += "</tbody></table></div>"; table = None
        if b.get("brief"):
            brief += f"<p>{words(cells[0])}</p>"
        elif kind == "thead":
            table = [title(c) for c in cells]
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
                sections.append(["Full document" if kind == "h1" else title(cells[0]), out[b["order"][0]["p"]][0]])
    return brief, doc + ("</tbody></table></div>" if table else ""), out, [int(c) for c in changed], [*([["Briefing", 0]] if brief else []), *sections] or [["Document", 0]]


def prepare(document, spec):
    """Read the script against the document, and check that the shown words are the document's own."""
    src = clean(document)
    blocks = script(src, default_script(src) if spec is None else spec)
    ticks = "".join(t for t, _ in TICK.values())
    plain = lambda s: re.sub(rf"[\s*`#|>\\{ticks}]+", "", s)
    marks = r"^[\s>]*\|[\s|:-]*$|^[\s>]*[-*+] (\[[ x~]\] )?"
    bare = plain("".join(re.sub(marks, "", line.rstrip()) if kind == "text" else line
                         for kind, line in scan(src) if kind in ("text", "code")))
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
            if not u["changed"] and re.search(r"[$*\\_{}<>=\u2190-\u22ff^~@#+/]|\d{4}\.\d{5}|\d[kKM]\b|\.(md|py|js|ts|txt|json|ya?ml|toml|pdf|csv)\b", u["s"]):
                odd[u["s"]] = odd.get(u["s"], 0) + 1
        if line:
            lines.append(f"[{'briefing' if b.get('brief') else b['kind']}] {line}")
    words = sum(len(u["s"].split()) for b in blocks for u in b["order"])
    lines += ["", f"{words} spoken words, about {max(1, round(words / 145))} min. Awkward words left: {len(odd)}"]
    return "\n".join(lines + [f"  {n}x {w}" for w, n in odd.items()])


def make(blocks, title, out, name, lexicon=None, voice="af_heart", device="auto"):
    """Write index.html + audio-*.mp3 (for hosting) and <name>.html (one file with the audio inside)."""
    import soundfile as sf
    out = Path(out)
    ours = '<script type="text/plain" id="mp3">'                # in every page this tool has made
    for page in {out / "index.html", out / f"{name}.html"}:
        need(not page.exists() or ours in page.read_text("utf-8", errors="replace"),
             f"{page} was not made by listen-pages, so it is left alone. Choose another output folder")
    phrases(blocks)
    wav = synthesize(blocks, {**json.loads((HERE / "lexicon.json").read_text("utf-8")), **(lexicon or {})}, voice, device)
    out.mkdir(parents=True, exist_ok=True)
    if (out / "index.html").exists():                           # remove the audio of the page being replaced
        old = re.search(r'"audio": "(audio-[0-9a-f]{8}\.mp3)"', (out / "index.html").read_text("utf-8"))
        if old:
            (out / old[1]).unlink(missing_ok=True)
    # Constant bitrate: with a variable one, browsers seek to the wrong place, seconds off.
    audio = out / f"audio-{hashlib.sha256(wav.tobytes()).hexdigest()[:8]}.mp3"
    sf.write(audio, wav, RATE, format="MP3", bitrate_mode="CONSTANT", compression_level=.7)
    brief, doc, parts, changed, sections = render(blocks)
    data = json.dumps(dict(phrases=parts, changed=changed, sections=sections, audio=audio.name,
                           dur=round(len(wav) / RATE, 2))).replace("<", "\\u003c")
    fill = dict(TITLE=html.escape(title), BRIEF=brief, DOC=doc, DATA=data)
    page = re.sub(r"\[\[(TITLE|BRIEF|DOC|DATA)\]\]", lambda m: fill[m[1]], (HERE / "page.html").read_text("utf-8"))
    (out / "index.html").write_text(page.replace("[[AUDIO]]", ""), "utf-8")
    single = out / f"{name}.html"
    single.write_text(page.replace("[[AUDIO]]", base64.b64encode(audio.read_bytes()).decode()), "utf-8")
    return single
