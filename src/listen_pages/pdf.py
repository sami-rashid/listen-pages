"""Read a paper aloud on its own pages: which words to say, in what order, and where they are.

Positions are in PDF points from the top left of the page. The result is the same kind of blocks that build.py makes from
Markdown, except that a word also carries `box`: (page, left, top, right, bottom).
"""
import ctypes, html, io, json, math, re, statistics, unicodedata
from collections import Counter
from importlib.resources import files

from .build import need, said

BODY = {"text", "list_item", "section_header", "title", "caption", "formula", "table", "picture", "paragraph", "code", "document_index"}
MATH = r"CMMI|CMSY|CMEX|CMBSY|CMMIB|MSBM|MSAM|EUFM|EUSM|RSFS|Math|MTSY|MTMI|MTEX|TXMI|TXSY|PXMI|PXSY|txsym|Symbol|LMMI|LMSY|LMEX|wasy|stmary"
ROMAN = {r: i for i, r in enumerate("I II III IV V VI VII VIII IX X XI XII XIII XIV XV".split(), 1)}
NAMES = dict(zip("αβγδεϵζηθϑικλµμνξπρστυφϕχψωΓΔ∆ΘΛΞΠΣΦΨΩ",
                 "alpha beta gamma delta epsilon epsilon zeta eta theta theta iota kappa lambda mu mu nu xi pi rho sigma tau upsilon phi phi chi psi omega "
                 "gamma delta delta theta lambda xi pi sigma phi psi omega".split()))
NAMES |= {"=": "equals", "<": "is less than", ">": "is greater than", "≤": "is at most", "≥": "is at least", "≈": "is about", "≠": "is not equal to",
          "∈": "in", "→": "to", "⇒": "implies", "↦": "maps to", "+": "plus", "−": "minus", "-": "minus", "±": "plus or minus", "·": "times", "×": "times", "/": "over",
          "∼": "is drawn from", "∝": "is proportional to", "∞": "infinity", "∇": "gradient", "∂": "partial", "∀": "for all", "∪": "union", "∩": "and", "⊂": "within",
          "⊆": "within", "≪": "is much less than", "≫": "is much greater than", "≜": "is defined as", "≡": "is the same as", "ℓ": "L", "%": "percent", "|": "given", "↑": "up", "↓": "down"}
NAMES |= {"…": "to"}
ACCENTS = {"ˆ": "hat", "¯": "bar", "˜": "tilde", "˙": "dot", "^": "hat", "~": "tilde"}
UNIT, UNITS = "ms", {"m": "\u334d", "s": "\u32db"}           # after a number in upright letters: meters and seconds
NAMES |= {UNITS["m"]: "meters", UNITS["s"]: "seconds"}
AFTER_NUMBER = {"m/s": "meters per second", "m": "meters", "s": "seconds", "ms": "milliseconds", "Hz": "hertz", "kHz": "kilohertz", "km/h": "kilometers per hour",
                "cm": "centimeters", "mm": "millimeters", "km": "kilometers", "m/s2": "meters per second squared", "min": "minutes", "h": "hours", "GB": "gigabytes", "MB": "megabytes"}
QUIET = set("()[]{},.;:∥‖⟨⟩'\"!√")
SHORT = {"e.g.": "for example", "i.e.": "that is", "vs.": "versus", "w.r.t.": "with respect to", "Fig.": "Figure", "Figs.": "Figures", "Eq.": "Equation",
         "Eqs.": "Equations", "Eqn.": "Equation", "Sec.": "Section", "Secs.": "Sections", "Tab.": "Table", "Ref.": "Reference", "al.": "al", "resp.": "respectively",
         "cf.": "compare", "etc.": "and so on", "approx.": "about", "↑": "up", "↓": "down"}
NUMBERED = r"\[\d+[a-z]?(?:\s*[,;\u2013\u2014-]\s*\d+[a-z]?)*\]"
YEARS = r"\((?:(?:see|e\.g\.|cf\.|also|and)[,\s]*)*[^()\d]{2,90}?,?\s(?:19|20)\d\d[a-z]?(?:\s*[;,][^()]{0,400}?(?:19|20)\d\d[a-z]?)*(?:,\s*(?:Sec|Fig|p|Tab|App)[^()]{0,20})?\)"


def words_known():
    out = set()
    for name in ("us_gold.json", "us_silver.json"):
        out |= {w.lower() for w in json.loads((files("misaki") / "data" / name).read_text("utf-8"))}
    return out


def layout(path):
    """The parts of each page in reading order: (label, [(page, left, top, right, bottom)...])."""
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
    except ImportError:
        need(False, 'reading a PDF needs the PDF extra: install "listen-pages[pdf]"')
    options = PdfPipelineOptions()
    options.do_ocr = options.do_table_structure = False
    doc = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}).convert(path).document
    parts = []
    for item, _ in doc.iterate_items(traverse_pictures=False):
        boxes = [(p.page_no - 1, *p.bbox.to_top_left_origin(doc.pages[p.page_no].size.height).as_tuple()) for p in item.prov]
        if boxes and item.label.value in BODY:
            parts.append((item.label.value, boxes))
    return parts


def frame(page):
    """-> place(left, bottom, right, top): a box in the file's own coordinates, as it is seen: from the top left, with the page turned the right way."""
    (l, b, r, t), (L, B, R, T) = page.get_mediabox(), page.get_cropbox()
    l, b, r, t = min(l, r), min(b, t), max(l, r), max(b, t)
    if min(r, R) > max(l, L) and min(t, T) > max(b, B):
        l, b, r, t = max(l, L), max(b, B), min(r, R), min(t, T)
    wide, high, turn = r - l, t - b, page.get_rotation()
    def place(x0, y0, x1, y1):
        x0, y0, x1, y1 = min(x0, x1) - l, t - max(y0, y1), max(x0, x1) - l, t - min(y0, y1)
        return {90: (high - y1, x0, high - y0, x1), 180: (wide - x1, high - y1, wide - x0, high - y0), 270: (y0, wide - x1, y1, wide - x0)}.get(turn, (x0, y0, x1, y1))
    return place


def letters(path):
    """Every letter with its place, size and font, page by page, in the file's own order; and each page's size and picture."""
    import pypdfium2 as pdfium, pypdfium2.raw as raw
    pages, out = [], []
    with pdfium.PdfDocument(path) as pdf:
        for number, page in enumerate(pdf):
            width, height = page.get_size()
            place, turned = frame(page), page.get_rotation()
            text, found, upright = page.get_textpage(), [], []
            for i in range(text.count_chars()):
                code = raw.FPDFText_GetUnicode(text.raw, i)
                if 0xDC00 <= code < 0xE000 or 0xD800 <= code < 0xDC00 and i + 1 == text.count_chars():
                    continue                                # the second half of the letter before
                if 0xD800 <= code < 0xDC00:                 # emoji, and the special letters of some formulas
                    code = 0x10000 + ((code - 0xD800) << 10) + (raw.FPDFText_GetUnicode(text.raw, i + 1) - 0xDC00 & 0x3FF)
                c = unicodedata.normalize("NFKC", chr(code))[:1] if code >= 0x1D400 else chr(code)
                if c in "\r\n":
                    found.append(("\n", None, 0, "", 0)); upright.append(found[-1]); continue
                name, flags, x, y = ctypes.create_string_buffer(120), ctypes.c_int(), ctypes.c_double(), ctypes.c_double()
                raw.FPDFText_GetFontInfo(text.raw, i, name, 120, ctypes.byref(flags))
                raw.FPDFText_GetCharOrigin(text.raw, i, ctypes.byref(x), ctypes.byref(y))
                l, b, r, t = text.get_charbox(i, loose=True)
                box = place(l, b, r, t)
                size = raw.FPDFText_GetFontSize(text.raw, i)
                if size <= 1.5:                             # the size is in the text matrix instead
                    size = box[3] - box[1]
                found.append((c, (number, *box), size, name.value.decode("latin1"), -place(x.value, y.value, x.value, y.value)[1] if turned else y.value))
                if abs((math.degrees(raw.FPDFText_GetCharAngle(text.raw, i)) + turned + 180) % 360 - 180) < 10 or c.isspace():
                    upright.append(found[-1])               # text that runs sideways cannot be selected line by line
            image = io.BytesIO()
            page.render(scale=min(2.8, 2400 / width)).to_pil().convert("RGB").save(image, "WEBP", quality=72, method=5)
            pages.append(dict(width=width, height=height, image=image.getvalue(), text=lines(upright), links=links(pdf, page)))
            out.append(found)
    return pages, out


def lines(found):
    """What can be selected and searched on a page: [top, height, "the line", [left, right of each word...]] for each line."""
    out, words, word = [], [], []
    def close():
        nonlocal words, word
        if word:
            words.append(word); word = []
        if words:
            boxes = [(min(c[1][1] for c in w), min(c[1][2] for c in w), max(c[1][3] for c in w), max(c[1][4] for c in w)) for w in words]
            top, bottom = statistics.median(b[1] for b in boxes), statistics.median(b[3] for b in boxes)
            text = ["".join(c[0] for c in w if c[0].isprintable()) or "\ufffd" for w in words]       # a sign that has no letter keeps its place
            if words[-1][-1][0] in "\x02\ufffe":              # a hyphen that is there only because the line ended
                text[-1] = text[-1].replace("\ufffd", "") + "\u00ad"
            if bottom - top > .5 and (boxes[-1][2] - boxes[0][0] > .4 * (bottom - top) or len("".join(text)) < 3):
                line = [round(top, 1), round(bottom - top, 1), " ".join(text), [round(x, 1) for b in boxes for x in (b[0], b[2])]]
                high, was = line[1], out[-1] if out else None
                if was and was[0] < line[0] + high and line[0] < was[0] + was[1] and -.8 * min(high, was[1]) < line[3][0] - was[3][-1] < .6 * max(high, was[1]):
                    near = line[3][0] - was[3][-1] < .12 * max(high, was[1])       # the line went on after something raised or lowered
                    top, end = min(was[0], line[0]), max(was[0] + was[1], line[0] + high)
                    was[:] = [top, round(end - top, 1), was[2] + ("" if near else " ") + line[2], was[3][:-1] + line[3][1:] if near else was[3] + line[3]]
                else:
                    out.append(line)
        words = []
    for c in found:
        if c[1] is None:
            close(); continue
        before = word[-1] if word else words[-1][-1] if words else None
        if before and not c[0].isspace():
            high = max(1, before[1][4] - before[1][2])
            if c[1][1] < before[1][1] - high or c[1][1] - before[1][3] > 3 * high or min(c[1][4], before[1][4]) < max(c[1][2], before[1][2]):
                close()                                     # another line or column, though the file does not say so
        if c[0].isspace():
            if word:
                words.append(word); word = []
        else:
            word.append(c)
    close()
    return out


def links(pdf, page):
    """[left, top, right, bottom, web address or [page, top]] for each link. Only web and mail addresses: nothing that could run."""
    import pypdfium2.raw as raw
    out, at, link = [], ctypes.c_int(0), raw.FPDF_LINK()
    while raw.FPDFLink_Enumerate(page, ctypes.byref(at), ctypes.byref(link)):
        r, to = raw.FS_RECTF(), None
        if not raw.FPDFLink_GetAnnotRect(link, ctypes.byref(r)):
            continue
        dest, action = raw.FPDFLink_GetDest(pdf, link), raw.FPDFLink_GetAction(link)
        kind = raw.FPDFAction_GetType(action) if action else 0
        if kind == raw.PDFACTION_URI:
            size = raw.FPDFAction_GetURIPath(pdf, action, None, 0)
            text = ctypes.create_string_buffer(size)
            raw.FPDFAction_GetURIPath(pdf, action, text, size)
            address = text.value.decode("utf-8", "replace")
            to = address if re.match(r"(https?://|mailto:)", address, re.I) else None
        elif dest or kind == raw.PDFACTION_GOTO:
            dest = dest or raw.FPDFAction_GetDest(pdf, action)
            number = raw.FPDFDest_GetDestPageIndex(pdf, dest) if dest else -1
            if 0 <= number < len(pdf):
                has, xyz = [ctypes.c_int() for _ in range(3)], [ctypes.c_float() for _ in range(3)]
                raw.FPDFDest_GetLocationInPage(dest, *map(ctypes.byref, has + xyz))
                down = frame(pdf[number])(xyz[0].value, xyz[1].value, xyz[0].value, xyz[1].value)[1] if has[1].value else 0
                to = [number, round(max(0, down), 1) if math.isfinite(down) else 0]
        box = frame(page)(r.left, r.bottom, r.right, r.top)
        if to and all(map(math.isfinite, box)):
            out.append([*(round(v, 1) for v in box), to])
    return out


def assign(parts, chars):
    """Give each letter to the part of the page it stands in. -> letters per part, and how many belong to none."""
    floats = [boxes[0] for label, boxes in parts if label in ("table", "picture")]
    within = lambda b, p, x, y, slack=0: b[0] == p and b[1] - slack <= x <= b[3] + slack and b[2] - slack <= y <= b[4] + slack
    middle = lambda b: ((b[1] + b[3]) / 2, (b[2] + b[4]) / 2)
    parts = [(label, boxes) for label, boxes in parts
             if label in ("table", "picture", "caption") or not any(within(f, boxes[0][0], *middle(boxes[0])) for f in floats)]
    area = lambda b: (b[3] - b[1]) * (b[4] - b[2])
    got, loose = [[[] for _ in boxes] for _, boxes in parts], 0
    for number, page in enumerate(chars):
        here = sorted(((label not in ("table", "picture"), area(b), i, j) for i, (label, boxes) in enumerate(parts) for j, b in enumerate(boxes) if b[0] == number))
        last = None
        for ch in page:
            if ch[1] is None or ch[0].isspace():
                if last:
                    got[last[0]][last[1]].append((" " if ch[1] else "\n", None, 0, "", 0))
                continue
            x, y = middle(ch[1])
            home = next(((i, j) for *_, i, j in here if within(parts[i][1][j], number, x, y, 2)), None)
            if home is None:
                loose += 1; continue
            if last and last != home:
                got[home[0]][home[1]].append(("\n", None, 0, "", 0))
            got[home[0]][home[1]].append(ch); last = home
    return parts, got, loose


def tokens(chars, known, seen):
    """Letters -> words [text, letters, space before]. Words split at the end of a line are joined again."""
    out, cur, gap, newline = [], [], False, False
    def close():
        nonlocal cur
        if cur:
            out.append(["".join(c[0] for c in cur), cur, gap, newline])
        cur = []
    pending = None                                          # the first half of a word split over two lines
    for ch in chars:
        if ch[1] is None:
            if cur and (cur[-1][0] in "\x02\ufffe\u00ad" or cur[-1][0] in "-\u2010" and ch[0] == "\n" and len(cur) > 1):
                pending = True
                continue
            close(); gap = True; newline = newline and not out or ch[0] == "\n"
            continue
        if cur and (pending or cur[-1][0] in "\x02\ufffe\u00ad"):
            cur.append(("\x03", None, 0, "", 0)); pending = None     # where the line ended
        if not cur:
            start = gap
        cur.append(ch)
        if len(cur) == 1:
            gap = start
    close()
    fixed = []
    for text, letters_, space, line in out:
        if "\x03" in text:
            a, b = text.split("\x03", 1)
            a, b = a.rstrip("\x02\ufffe\u00ad-\u2010"), b.replace("\x03", "")
            x, y = re.search(r"[^\W\d_]*$", a)[0].lower(), re.match(r"[^\W\d_]*", b)[0].lower()
            joined = not x or not y or f"{x}-{y}" not in seen and (x + y in known or x + y in seen or not (x in known and y in known and ("-" in a or len(x) > 2 and len(y) > 2)))
            text = a + ("" if joined and y else "-") + b
        letters_ = [c for c in letters_ if c[1]]
        fixed.append([text.replace("\x02", "-"), letters_, space])
    if fixed:
        fixed[0][2] = False
    return fixed


def math_words(letters_, base, known):
    """How a person would say a short formula. None if it is too long or has parts that need a picture."""
    groups, level, line = [], 0, None                       # [level, letters]
    for n, (c, box, size, font, y) in enumerate(letters_):
        if ord(c) < 32 or "EX" in font and c not in "()[]":
            return None
        now = 0 if size > .85 * base else (1 if line is None or y > line + .6 else -1)
        if now == 0:
            line = y
            before = letters_[n - 1][0] if n else ""
            if c in UNIT and (before.isdigit() or before in UNIT + "/") and not re.search("MI", font):
                c = UNITS[c]
        if c == "-" and not re.search(MATH, font):
            c = " "                                         # a hyphen, not a minus: lambda-returns
        if groups and groups[-1][0] == now:
            groups[-1][1] += c
        else:
            groups.append([now, c])
    for a, b in zip(groups, groups[1:]):                    # "r c squared", not "r squared c"
        if a[0] == 1 and b[0] == -1:
            a[:], b[:] = b[:], a[:]
    small = [g for level, g in groups if level]
    if len(small) > 6 or any("=" in g for g in small):
        return None
    out, accent, norm = [], None, False
    for level, group in groups:
        group = re.sub(r",?(\.{3}|…),?", "…", re.sub(r"(?<=\()·(?=[|,)])", "", group))
        if level > 0 and re.fullmatch(r"[\u2212-]?\d+", group):
            out.append({"2": "squared", "3": "cubed"}.get(group, "to the " + re.sub("[\u2212-]", "minus ", group)))
            continue
        for piece in re.findall(r"\d+(?:\.\d+)?|[A-Za-z]+|.", group):
            if piece in ACCENTS and level == 0:
                accent = ACCENTS[piece]; continue
            if piece == "," and level == 0 and out:
                out[-1] += ","
            elif piece in "∥‖":
                norm = not norm
                out += ["the size of"] if norm else []
                continue
            elif re.fullmatch(r"[A-Za-z]+", piece):
                name = len(piece) > 2 and (piece.isupper() or level and re.search("[aeiou]", piece) or piece.lower() in known or len(piece) > 3)
                out.extend([piece] if name or len(piece) > 1 and piece.isupper() and not level else piece.upper())
            elif piece in "′'":
                out.append("prime")
            elif piece in "∗⋆*":
                out.append("star")
            elif piece in NAMES:
                out.append(NAMES[piece])
            elif piece in QUIET or piece.isspace():
                continue
            elif re.fullmatch(r"\d+(\.\d+)?|\w", piece):
                out.append(piece)
            else:
                return None
            if accent and out:
                out.append(accent); accent = None
    spoken = " ".join(out)
    for a, b in (("meters over seconds", "meters per second"), ("seconds to the minus 1", "per second"), ("meters to the minus 1", "per meter")):
        spoken = spoken.replace(a, b)
    return spoken if spoken and len(spoken.split()) <= 18 else None


def number_of(text):
    m = re.search(r"\((\d+[a-z]?|[A-Z]\.?\d+)\)\s*$", text)
    return m[1] if m else None


def unit(d, s, sp, boxes, changed):
    return dict(d=d, s=s, sp=sp, cls=[], changed=changed, boxes=boxes)


class Reader:
    def __init__(self, path, spec, lexicon):
        self.spec, self.lexicon, self.known = spec, lexicon, words_known()
        self.pages, chars = letters(path)
        need(sum(map(len, chars)) > 200, "this PDF has no text in it (it may be a scan), so there is nothing to read aloud")
        self.parts, self.got, self.loose = assign(layout(path), chars)
        real = [c for page in chars for c in page if c[1]]
        fonts = Counter(c[3] for c in real)
        self.computer_modern = bool(re.search(r"CM(R|BX|TI|SS)\d|LMRoman|SFRM", fonts.most_common(1)[0][0]))
        body = [c[2] for (label, _), g in zip(self.parts, self.got) if label == "text" for frag in g for c in frag if c[1]]
        self.body = statistics.median(body) if body else 10
        self.seen = {w.lower() for page in chars for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", "".join(c[0] for c in page).replace("\x02", " "))}
        for page in self.pages:
            for a, b in zip(page["text"], page["text"][1:]):    # a hyphen at the end of a line: only for the line, or part of the word?
                if a[2].endswith("\u00ad"):
                    first, second = a[2].split(" ")[-1][:-1].lower(), re.split(r"[^\w-]", b[2].lower())[0]
                    head = re.split(r"[^\w]", first)[-1]
                    if f"{head}-{second}" in self.seen or head + second not in self.known and head + second not in self.seen and head in self.known and second.split("-")[0] in self.known:
                        a[2] = a[2][:-1] + "-"
        self.read, self.asked = dict(spec.get("read", {})), []
        self.used_say, self.skipped, self.dropped = set(), Counter(), []

    def mathy(self, c):
        return bool(re.search(MATH, c[3])) or not self.computer_modern and bool(re.search(r"CMR|CMBX\d", c[3])) or c[0] in "∈≤≥≈∑∥⋆"

    def ask(self, kind, page, text):
        """Name a formula, table or figure, so that a script can say what it means."""
        name = f"{kind}{sum(k.startswith(kind) and k[len(kind):].isdigit() for k, *_ in self.asked) + 1}"
        self.asked.append((name, page + 1, re.sub(r"\s+", " ", text).strip()))
        return self.read.get(name)

    def sentence(self, fragments, heading=False):
        """One part of the page -> its words, with what to say for each. One cell for each column or page it runs over."""
        cells = []
        for frag in fragments:
            words = tokens(frag, self.known, self.seen)
            if len(words) > 1 and re.fullmatch("[A-Z]", words[0][0]) and words[0][1][0][2] > 1.6 * words[1][1][0][2] and words[1][0][:1].isupper():
                words[:2] = [[words[0][0] + words[1][0], words[0][1] + words[1][1], False]]                     # a large first letter
            runs, i = [], 0
            sizes = [c[2] for _, ls, _ in words for c in ls]
            base = statistics.median(sizes) if sizes else self.body
            def is_math(k):
                text, ls, _ = words[k]
                return any(self.mathy(c) for c in ls) and not re.fullmatch(r"[\d.,%()\[\]\u2013-]+[.,;:]?", text)
            glue = lambda k: re.fullmatch(r"[\d.,()\[\]{}=+<>|/\u2212-]+", words[k][0]) or all(c[2] < .85 * base for c in words[k][1])
            while i < len(words):
                j = i
                if is_math(i):
                    while runs and runs[-1][0] == "text" and all(c[2] < .85 * base for c in words[runs[-1][1]][1]) :
                        i = runs.pop()[1]
                    j += 1
                    while j < len(words) and (is_math(j) or glue(j) and not re.fullmatch(NUMBERED + r"[.,;:]?", words[j][0])):
                        j += 1
                    while j > i + 1 and not is_math(j - 1) and not all(c[2] < .85 * base for c in words[j - 1][1]):
                        j -= 1
                    runs.append(("math", i, j)); i = j
                else:
                    runs.append(("text", i, i + 1)); i += 1
            cell = []
            for kind, i, j in runs:
                text, ls, sp = words[i]
                if kind == "text":
                    small = all(c[2] < .8 * base for c in ls)
                    if small and re.fullmatch(r"[\d,*†‡§]+", text) and cell:      # a footnote mark
                        cell.append(unit(text, "", False, self.boxes(ls), True)); self.skipped["footnote marks"] += 1
                        continue
                    note = re.fullmatch(r"(.*[^\W\d_]{3}[.,]?)(\d{1,2})([.,;:]?)", text)
                    if note and all(c[2] < .8 * base for c in ls[len(note[1]):len(note[1]) + len(note[2])]):
                        cell.append(unit(text, note[1] + note[3], sp, self.boxes(ls), True)); self.skipped["footnote marks"] += 1
                        continue
                    cell.append(unit(text, text, sp, self.boxes(ls), False))
                    continue
                every = [c for _, l, _ in words[i:j] for c in l]
                shown = "".join((" " if k > i and words[k][2] else "") + words[k][0] for k in range(i, j))
                tail = ""
                inside = lambda a, z: sum(c[0] == z for c in every) - sum(c[0] == a for c in every)
                while every and (every[-1][0] in ".,;:" or every[-1][0] == ")" and inside("(", ")") > 0):
                    tail = every.pop()[0] + tail
                lead = every.pop(0)[0] if len(every) > 1 and every[0][0] == "(" and inside(")", "(") > 0 else ""
                spoken = math_words(every, base, self.known)
                if spoken is None:
                    spoken = self.ask("math", every[0][1][0] if every else 0, shown) or "this expression"
                cell.append(unit(shown, lead + spoken + tail, sp, self.boxes(every), True))
            cells.append(cell)
        for a, b in zip(cells, cells[1:]):                  # a word split over two columns
            if a and b and re.search(r"[^\W\d_]-$|[\x02\u00ad]$", a[-1]["d"]) and not a[-1]["changed"]:
                x, y = a[-1]["d"].rstrip("-\x02\u00ad"), b[0]["d"]
                whole = x + y if re.sub(r"\W", "", x + y).lower() in self.known | self.seen or not {x.lower(), y.lower()} <= self.known else f"{x}-{y}"
                a[-1].update(s=whole); b[0].update(s="", changed=True)
            elif b:
                b[0]["sp"] = True
        self.reword([u for cell in cells for u in cell], heading)
        for cell in cells:
            for u in cell:                                  # what is only left out needs no "Spoken as"
                u["changed"] = u["changed"] and bool(re.search(r"\w", u["s"]))
        return cells

    @staticmethod
    def boxes(ls):
        """One box for each line the letters stand on."""
        out = []
        for _, (p, l, t, r, b), *_ in ls:
            if out and out[-1][0] == p and l >= out[-1][1] - 1 and min(b, out[-1][4]) - max(t, out[-1][2]) > .3 * min(b - t, out[-1][4] - out[-1][2]):
                o = out[-1]; out[-1] = (p, min(o[1], l), min(o[2], t), max(o[3], r), max(o[4], b))
            else:
                out.append((p, l, t, r, b))
        return out

    def reword(self, us, heading):
        """Leave out citations and web addresses, and say abbreviations, numbered headings and the script's own words."""
        def place():
            text, spans = "", []
            for u in us:
                text += " " if u["sp"] and text else ""
                spans.append((len(text), len(text) + len(u["d"]))); text += u["d"]
            return text, spans
        text, spans = place()
        def replace(a, z, words):
            """Say these words instead of text[a:z]. Letters around them in the same word are kept."""
            hit = [k for k, (x, y) in enumerate(spans) if x < z and y > a]
            for n, k in enumerate(hit):
                x, y = spans[k]
                before, after = text[x:max(x, a)], text[min(y, z):y]
                keep = us[k]["s"] if us[k]["changed"] and not (a <= x and y <= z) else None
                if keep is not None:
                    before, after = "", keep if after else ""
                us[k].update(s=before + (words if n == 0 else "") + after, changed=True)
        for pattern, what in ((rf"\s?{NUMBERED}(?:(?:,\s*|\s*[\u2013-]\s*|,?\s+and\s+){NUMBERED})*", "citations"), (YEARS, "citations"),
                              (r"(?:https?://|www\.)\S+?(?=[.,;)]*(?:\s|$))", "web addresses")):
            for m in re.finditer(pattern, text):
                a = m.start() + (m[0][:1].isspace())
                if what == "citations" and re.search(r"[=∈]\s*$|\b(?:in|range|interval|to|onto) $", text[:a]) and re.fullmatch(r"\[\d+,\s*\d+\]", m[0].strip()):
                    continue                                # [0, 1] is an interval
                words = "the link" if what == "web addresses" else ""
                if what == "citations" and "[" in m[0] and re.search(r"\b(of|in|to|by|from|see|with|and|than|unlike|like|extending|following|per|on|use|uses|adopt|follow)\s*$", text[:a], re.I) \
                        and not re.match(r"\s*[a-z]+(ed|ing)\b", text[m.end():]):
                    words = f"reference {m[0].strip()[1:-1]}" if re.fullmatch(r"\s?\[\d+\]", m[0]) else "earlier work"
                replace(a, m.end(), words)
                self.skipped[what] += 1
        for u in us:
            if u["changed"] and u["s"] != u["d"]:
                continue
            m = re.fullmatch(r"([(\[\u201c\"]*)(.+?)([,;:)\]]*)", u["s"])
            if m and m[2] in SHORT:
                u.update(s=m[1] + SHORT[m[2]] + m[3], changed=True)
            elif u["s"] in "•▪◦‣■▶➢" and u["s"] or u is us[0] and u["s"] in "–∗-*":
                u.update(s="", changed=True)
            elif u["s"][:1] in "↑↓":
                u.update(s=f"{SHORT[u['s'][0]]} {u['s'][1:]}", changed=True)
        for a, b in zip([{"d": ""}] + us, us):
            m = re.fullmatch(r"(\(?)([IVX]+)((?:-[A-Z])?(?:\.\d+)?)([.,;:)]*)", b["d"])
            named = re.fullmatch(r"\(?(Section|Sections|Sec\.|TABLE|Table|Tables|Figure|Appendix|subsubsection)", a["d"])
            if m and m[2] in ROMAN and (named or m[1] and m[3]):
                stop = "." if a["d"] in ("TABLE", "Table") and a is us[0] and not m[4] else m[4]
                b.update(s=f"{m[1]}{ROMAN[m[2]]}{m[3].replace('-', ' ').replace('.', ' ')}{stop}", changed=True)
            m = re.fullmatch(r"([^\s.,;:)]+)([.,;:)]*)", b["d"])
            if m and m[1] in AFTER_NUMBER and re.fullmatch(r"[~(<>]*\d[\d.,]*", a["d"]) and not b["changed"]:
                b.update(s=AFTER_NUMBER[m[1]] + m[2], changed=True)
            m = re.fullmatch(r"(\d[\d.]*)(Hz|kHz|ms|GB|MB|km|cm|mm)([.,;:)]*)", b["d"])
            if m:
                b.update(s=f"{m[1]} {AFTER_NUMBER[m[2]]}{m[3]}", changed=True)
        if heading and us:
            m = re.fullmatch(r"([IVX]+)\.", us[0]["d"])
            if m and m[1] in ROMAN:
                us[0].update(s=f"Section {ROMAN[m[1]]}.", changed=True)
        long = re.findall(r"[^\W\d_]{4,}", text)
        shouting = sum(w.isupper() for w in long) > .7 * max(1, len(long))
        def calm(m):
            """Capitals that are a word, not an abbreviation: the voice would spell some of them out."""
            w = m[0].lower()
            word = w in self.known or w[-1:] == "s" and w[:-1] in self.known
            if m[0] in self.lexicon or not (shouting and word or len(w) > 4 and re.search("[aeiou].*[aeiouy]", w)):
                return m[0]
            return w if m.start() else w.capitalize()
        for u in us:
            if not (u["changed"] and u["s"] != u["d"]):
                u["s"] = re.sub(r"[A-Z]{2,}(?![a-z])", calm, u["s"])
        for shown, spoken in self.spec.get("say", {}).items():
            for m in re.finditer((r"(?<!\w)" if shown[:1].isalnum() else "") + re.escape(shown) + (r"(?!\w)" if shown[-1:].isalnum() else ""), text):
                replace(*m.span(), spoken); self.used_say.add(shown)

    def blocks(self):
        out, skipping, started, abstract = [], None, False, False
        order = list(range(len(self.parts)))
        for a, b in zip(range(len(order)), range(1, len(order))):      # the caption first, then the table or figure it is about
            if self.parts[order[a]][0] in ("table", "picture") and self.parts[order[b]][0] == "caption":
                order[a], order[b] = order[b], order[a]
        text_of = lambda n: re.sub(r"\s+", " ", "".join(c[0] for f in self.got[n] for c in f)).strip()
        first = next((i for i, n in enumerate(order) if self.parts[n][1][0][0] == 0 and re.match(r"abstract\b", text_of(n), re.I)), 0)
        for i, n in enumerate(order):
            (label, boxes), frags = self.parts[n], self.got[n]
            raw = "".join(c[0] for f in frags for c in f)
            plain = re.sub(r"\s+", " ", raw).strip()
            title = not started and label in ("title", "section_header")
            if label in ("section_header", "title"):
                skipping = None
                if re.fullmatch(r"(?:[\dIVX]+\.?\s*)?(references|bibliography|acknowledge?ments?|references and notes)\W*", plain, re.I):
                    skipping = "the reference list" if re.search("ref|bib", plain, re.I) else "the acknowledgements"
            if title:
                skipping = "authors and addresses"; started = True
            elif skipping == "authors and addresses" and re.match(r"abstract", plain, re.I):
                skipping = None
            prose = len(plain) > 350 and sum(w in self.known for w in re.findall(r"[a-z]{3,}", plain)) > 35      # no list of authors
            if skipping == "authors and addresses" and prose:
                skipping = None
            if not title and not skipping and not prose and boxes[0][0] == 0 and (i < first or re.search(r"\w@\w|\}@", plain)):
                self.skipped["authors and addresses"] += 1; self.dropped.append(plain)
                continue
            if skipping and not title:
                if plain:
                    if skipping == "authors and addresses":
                        self.dropped.append(plain)
                    self.skipped[skipping] += 1
                continue
            page = boxes[0][0]
            if label == "formula":
                real = [c for f in frags for c in f if c[1]]
                if sum(map(self.mathy, real)) < .4 * len(real) and sum(w in self.known for w in re.findall(r"[a-z]{3,}", plain)) > 3:
                    label = "text"
            if label in ("table", "picture", "formula", "code", "document_index"):
                kind = {"formula": "equation", "picture": "figure"}.get(label, "table" if label == "table" else "listing")
                words = self.ask(kind, page, raw)
                if words is None and label == "formula":
                    number = number_of(plain)
                    words = f"Equation {number}." if number else "An equation."
                    if out and out[-1].get("equation") and not number:
                        continue
                shown = unit("", "", False, [], True)
                out.append(dict(kind="li", cells=[[shown]], order=said(words or ""), area=boxes, equation=label == "formula", float=label != "formula"))
                continue
            if not plain:
                continue
            sizes = [c[2] for f in frags for c in f if c[1]]
            if label == "text" and statistics.median(sizes) < .88 * self.body and not abstract:
                self.skipped["small print"] += 1; self.dropped.append(plain)
                continue
            heading = label in ("section_header", "title")
            abstract = heading and bool(re.match(r"abstract", plain, re.I))
            cells = [c for c in self.sentence(frags, heading) if c]
            spoken = [u for c in cells for u in c if u["s"].strip()]
            if heading and spoken and not re.search(r"[.!?:]$", spoken[-1]["s"]):
                spoken[-1]["s"] += "."
            last = next((b for b in reversed(out) if not b.get("float")), None)
            if label == "text" and re.match("[a-z]", plain) and last and last["kind"] == "p" and last["order"] and not re.search(r"[.:!?]\W*$", last["cells"][-1][-1]["d"]):
                last["cells"] += cells; last["order"] += spoken; last["area"] = last["area"] + boxes      # it went on after a figure
                cells[0][0]["sp"] = True
                continue
            out.append(dict(float=label == "caption", kind="h1" if title else "h2" if heading else "li" if label == "list_item" else "p", cells=cells, order=spoken, area=boxes))
        return out


def prepare(path, spec, lexicon=()):
    """-> (blocks, title, pages, notes): the paper's words on its own pages, ready for build.make."""
    spec = spec or {}
    text = lambda v: isinstance(v, str)
    need(isinstance(spec, dict) and set(spec) <= {"title", "briefing", "say", "read"}, 'a script for a PDF can have "title", "briefing", "say" and "read"')
    need(all(isinstance(spec.get(k, {}), dict) and all(a and text(b) for a, b in spec.get(k, {}).items()) for k in ("say", "read")), '"say" and "read" must be {"name": "what to say"}')
    need(isinstance(spec.get("briefing", []), list) and all(map(text, spec.get("briefing", []))), '"briefing" must be a list of paragraphs')
    reader = Reader(path, spec, lexicon)
    blocks = reader.blocks()
    names = {n for n, *_ in reader.asked}
    need(set(reader.read) <= names, f'"read" names things that are not in this PDF: {sorted(set(reader.read) - names)}')
    need(set(spec.get("say", {})) <= reader.used_say, f'"say" entries not found in the PDF: {sorted(set(spec.get("say", {})) - reader.used_say)}')
    need(any(b["order"] for b in blocks), "there is nothing to read aloud in this PDF")
    from .build import script
    title = spec.get("title") or next((" ".join(u["d"] for u in b["cells"][0]) for b in blocks if b["kind"] == "h1"), "Paper")
    brief = script("", dict(title=title, briefing=spec["briefing"])) if spec.get("briefing") else []
    total = sum(len(f) for g in reader.got for f in g) or 1
    notes = [f"Left out: {', '.join(f'{n} {what}' for what, n in reader.skipped.items()) or 'nothing'}.",
             *(f"  left out: {t[:110]}" for t in reader.dropped),
             f"Letters outside every part of a page (page numbers, running titles): {100 * reader.loose / (total + reader.loose):.1f}%.",
             'Needs words. Add them to "read" in the script, by name:' if any(n not in reader.read for n in names) else "",
             *(f"  {n} (page {p}): {t[:150]}" for n, p, t in reader.asked if n not in reader.read)]
    return brief + blocks, title, reader.pages, "\n".join(filter(None, notes))


def layer(blocks, pages, source):
    """The pages as pictures, with a box over each phrase. source(i) is the address of picture i."""
    marks = [[] for _ in pages]
    number = {id(c): i for i, c in enumerate(c for b in blocks for c in b["cells"])}
    rect = lambda l, t, r, b: f'<rect x="{l:.1f}" y="{t:.1f}" width="{r - l:.1f}" height="{b - t:.1f}" rx="2"/>'
    for b in blocks:
        if b.get("brief"):
            continue
        place = lambda box: f'data-l="{box[1]:.0f}" data-r="{box[3]:.0f}"'
        if not any(u["d"] for c in b["cells"] for u in c):
            for box in b["area"]:
                if b["order"]:
                    marks[box[0]].append(f'<g class="area" data-c="{number[id(b["cells"][0])]}" {place(box)}>{rect(*box[1:])}</g>')
            continue
        lines = {}                                          # (phrase, page) -> one box for each line
        for cell in b["cells"]:
            for u in cell:
                if "p" not in u:
                    continue
                for p, l, t, r, bottom in u["boxes"]:
                    of = lines.setdefault((u["p"], p), [])
                    if of and min(bottom, of[-1][3]) - max(t, of[-1][1]) > .3 * min(bottom - t, of[-1][3] - of[-1][1]) and l >= of[-1][0] - 1:
                        o = of[-1]; of[-1] = [min(o[0], l), min(o[1], t), max(o[2], r), max(o[3], bottom)]
                    else:
                        of.append([l, t, r, bottom])
        for (phrase, p), of in lines.items():
            column = min((a for a in b["area"] if a[0] == p), key=lambda a: abs((a[1] + a[3]) - (of[0][0] + of[0][2])), default=(p, *of[0]))
            marks[p].append(f'<g class="w" data-p="{phrase}" {place(column)}>' + "".join(rect(l - 1.5, t - .5, r + 1.5, bottom + .5) for l, t, r, bottom in of) + "</g>")
    return '<div id="pages"><div id="sheet">' + "".join(
        f'<section style="--w:{p["width"]:.2f};--h:{p["height"]:.2f}" data-w="{p["width"]:.1f}"><div class="leaf"><img src="{html.escape(source(i))}" alt="Page {i + 1}" {"loading=lazy " if i > 1 else ""}decoding="async">'
        f'<svg viewBox="0 0 {p["width"]:.2f} {p["height"]:.2f}" preserveAspectRatio="none">{"".join(marks[i])}</svg></div></section>' for i, p in enumerate(pages)) + "</div></div>"
