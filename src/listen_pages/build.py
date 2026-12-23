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
LINKERS = set("and or but so because if when while with without for from to in on at of by as than that which who against between into over under per is are was were".split())


class ScriptError(Exception):
    """The listening script does not fit the document. The message says what to change."""


def need(ok, message):
    if not ok:
        raise ScriptError(message)


def for_voice(s, lexicon):
    """What the voice model gets, and the same text without pronunciation marks."""
    s = re.sub(r"(\d+)\.0(?!\d)", r"\1", s)
    s = re.sub(r"(\d+)\.(\d+)", lambda m: f"{m[1]} point {' '.join(m[2])}", s)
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


def units(text):
    """Inline Markdown -> words: d shown, s spoken, sp space before, cls styles."""
    out, on, sp = [], set(), False
    for m in re.finditer(f"{A}(.*?){B}(.*?){C}|(\\*\\*|\\*|`)|(\\s+)|([^\\s*`{A}]+)", text):
        if m[3] and m[3] != "`" and "c" in on:      # a literal * in code
            out.append(dict(d=m[3], s=m[3], sp=sp, cls=sorted(on), changed=False)); sp = False
        elif m[3]:
            on ^= {{"**": "b", "*": "i", "`": "c"}[m[3]]}
        elif m[4]:
            sp = True
        else:
            changed = m[5] is None
            shown = m[1] if changed else m[5]
            cls = on | ({"c"} if "`" in shown else set())
            d = re.sub(r"`([^`]*)`|\*|`", lambda m: m[1] or "", shown)     # keep a * inside code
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


def clean(md):
    """Drop what is never shown: front matter, comments, link targets, divider lines."""
    md = re.sub(r"\A---\n.*?\n---\n", "", md, flags=re.S)
    md = re.sub(r"<!--.*?-->", "", md, flags=re.S)
    md = re.sub(r"!?\[([^\]\n]+)\]\([^)\s]+\)", r"\1", md)
    return re.sub(r"(?m)^\s*(-{3,}|\*{3,})\s*$", "", md)


def parse(md):
    """Headings, paragraphs, quotes, lists, checkboxes, tables and code blocks."""
    blocks, cur = [], None
    for line in md.splitlines():
        s = line.strip()
        if cur == "pre":
            if s.startswith("```"):
                cur = None
            else:
                blocks[-1][1] += line + "\n"
            continue
        s = re.sub(r"^(> ?)+", "", s)
        if not s:
            cur = None
        elif s.startswith("```"):
            blocks.append(["pre", ""]); cur = "pre"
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
    return blocks


def default_script(source):
    """A plain script for reading a document as it is, with no AI involved."""
    blocks = parse(source)
    tables = []
    for kind, rows in blocks:
        if kind == "table":
            head = [re.sub(r"[*`]", "", h).strip() for h in rows[0]]
            tables.append({"intro": f"Next is a table. The columns are: {', '.join(filter(None, head))}.",
                           "rows": "{0}. || " + " || ".join(f"{h}: {{{i}}}." for i, h in enumerate(head) if i)})
    title = next((re.sub(r"[*`]", "", b) for k, b in blocks if k in ("h1", "h2")), "Listen page")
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
                need(sorted(numbers) == list(range(len(cells))),
                     f"a row has {len(cells)} cells, so its template must use {{0}} to {{{len(cells) - 1}}} once each: {tpl[:80]}")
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
                new = not cur or other or re.search(r"[.!?:;][\"')]*$", cur[-1]["s"])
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
                if same and size(ph) == 1 and size(prev) <= 8 and prev[-1]["s"][-1:] not in ".!?:;":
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
            fresh = bool(re.search(r"[.!?][\"')]*$", u["s"]))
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
            if tag == "h2":
                sections.append(["Full document" if kind == "h1" else title(cells[0]), out[b["order"][0]["p"]][0]])
    return brief, doc + ("</tbody></table></div>" if table else ""), out, [int(c) for c in changed], [*([["Briefing", 0]] if brief else []), *sections] or [["Document", 0]]


def prepare(document, spec):
    """Read the script against the document, and check that the shown words are the document's own."""
    src = clean(document)
    blocks = script(src, default_script(src) if spec is None else spec)
    ticks = "".join(t for t, _ in TICK.values())
    plain = lambda s: re.sub(rf"[\s*`#|>\\{ticks}]+", "", s)
    bare = re.sub(r"(?m)^\s*\|[-| :]+\|\s*$|^[\s>]*[-*+] (\[[ x~]\] )?|^\s*```.*$", "", src)
    shown = "".join(u["d"] for b in blocks if not b.get("brief") for c in b["cells"] for u in c)
    shown, bare = plain(re.sub(r"(?m)^\s*[-*+] ", "", shown)), plain(bare)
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
    phrases(blocks)
    wav = synthesize(blocks, {**json.loads((HERE / "lexicon.json").read_text("utf-8")), **(lexicon or {})}, voice, device)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("audio-*.mp3"):
        old.unlink()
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
