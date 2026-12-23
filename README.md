# Listen pages

Turn a document, a research paper or a long AI reply into a web page that reads itself aloud. The phrase being spoken lights up softly, like
song lyrics. Tap any phrase to play from there.

It is made for people who find it easier to listen than to read through page after page.

<p>
<img src="docs/phone.png" width="250" alt="A listen page on a phone: the briefing in large text, with the current phrase bright and the rest dimmed">
<img src="docs/desktop.png" width="560" alt="A listen page on a computer: a table with the current cell highlighted, and the player below">
</p>

**Try it:** download [examples/evening-hours.html](examples/evening-hours.html) and open it in a browser. It is made from
[this document](examples/evening-hours.md) and [this script](examples/evening-hours.listen.json).

## What makes it different from a read-aloud button

- **It speaks like a person.** Your AI assistant writes a short script first: how to say each symbol, path and formula, and how to
  read each table so that it makes sense by ear.
- **It starts with a briefing.** About two minutes on what matters, before the full text.
- **The page shows your document's own text.** Only the speech is reworded. The tool checks this and stops if they differ.
- **It watches the numbers.** After making the voice, it checks that every number was spoken, and lists any that your assistant seems to have changed.
- **It highlights phrases, not single words,** with slow fades. That is calmer to follow.
- **It is yours.** The voice runs on your computer, and the finished page is one file that works offline.

On the page: tap a phrase or table cell to play from it, double-tap the left or right edge to move a sentence, choose a section, and
set the speed from 0.8× to 2.5×. It remembers your place. On a keyboard, space plays and
pauses, and the left and right arrows move a sentence. Tab to the text to pick a phrase with the arrows, and press Enter to play from it.

## What you need

| | |
|---|---|
| **An AI assistant** | Claude Code, Codex, or any app that supports skills or MCP. It writes the script, using your own plan. You can also [use the tool without one](#use-it-without-an-ai). |
| **[uv](https://docs.astral.sh/uv/getting-started/installation/)** | Installs the tool, and Python 3.12 if you don't have it. |
| **Disk space** | About 6 GB on Linux, mostly PyTorch, plus 330 MB for the voice model. |
| **A graphics card** | Optional. A 2.5-minute page took about 20 seconds with one, and about 35 seconds on 8 processor cores. |

The voice is [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), a free model that downloads itself the first time. You need no API key.

Tested on Linux. macOS on Apple silicon and Windows should work, but nobody has confirmed it yet. PyTorch 2.7 has no version for
Intel Macs. Reports are welcome.

## Install

**1. The tool**, for everyone:

```bash
uv tool install --python 3.12 git+https://github.com/sami-rashid/listen-pages
```

**2. Your assistant.** Pick one.

<details open>
<summary><b>Claude Code</b></summary>

```bash
claude plugin marketplace add sami-rashid/listen-pages
claude plugin install listen-pages@listen-pages
```

Then, in a new session: `/listen-pages:listen-page report.md`, or just "make a listen page for report.md".
</details>

<details>
<summary><b>Codex</b></summary>

```bash
codex plugin marketplace add sami-rashid/listen-pages
codex plugin add listen-pages@listen-pages
```

Then, in a new session: `$listen-page report.md`. The first run downloads the voice model, so Codex may ask to allow network access.
</details>

<details>
<summary><b>Claude Desktop, Cursor and other MCP apps</b></summary>

Add this to the app's MCP settings:

```json
{
  "mcpServers": {
    "listen-pages": { "command": "listen-pages", "args": ["mcp"] }
  }
}
```

If the app can't find the command, use its full path, which `which listen-pages` prints (`where listen-pages` on Windows). Pages are saved in `~/listen-pages/`.
Then ask: "Use listen-pages to make a listen page from this document."
</details>

<details>
<summary><b>Any other assistant that can run commands</b></summary>

Tell it: "Run `listen-pages guide` and follow it to make a listen page for report.md." If it supports
[agent skills](https://agentskills.io), copy [skills/listen-page](skills/listen-page) into its skills folder.
</details>

## How it works

```mermaid
flowchart LR
  D[Your document] --> A[Your AI writes a listening script]
  A --> C[listen-pages check: read the speech, fix awkward words]
  C --> M[listen-pages make: voice, timings, page]
  M --> P[One HTML file: open, send or host it]
```

1. **Script.** The assistant reads the document and writes a small JSON file: the briefing, what to say in place of awkward text, and how
   to read each table.
2. **Check.** The tool prints everything that will be spoken, and lists words a voice is likely to trip over.
3. **Make.** Kokoro speaks the text and reports when each word is said. The tool groups the words into phrases and
   builds the page.

The script format, and advice on writing for the ear, are in [the guide](src/listen_pages/guide.md).

## Use it without an AI

```bash
listen-pages make report.md
```

This reads the document as it is. Tables are read row by row with their column names, and code blocks are only mentioned. There is no
briefing. You can write a script by hand too.

## Research papers and other PDFs

A PDF is read aloud **on its own pages**. The highlight moves over the original page, and the view follows it from column to column.

- **It reads what a person would read:** two columns in the right order, abbreviations and short formulas as words. Citations, author
  details, page headers and the reference list are left out, and `check` lists what was.
- **Your assistant explains the rest.** In the script it says what each equation and table means. Without a script, equations are
  announced by number and tables by their caption.
- **Zoom as you like:** pinch, or Ctrl with the mouse wheel. The page button in the bar switches between the whole page and one column.
- **It is a PDF viewer too.** Select text to copy it, highlight it in four colours, add a note, or listen from there. The list button in the bar opens the
  contents, page pictures and your highlights, and has search (also Ctrl+F), rotate, print and **Save PDF**.
- **Save PDF** writes your highlights and notes into a copy of the original file as ordinary PDF annotations, so other PDF apps should show them.

Highlights are kept in your browser, for this paper. Save the PDF to keep them for good or move them. If the page is hosted, it does not hold the original
PDF, so Save PDF asks you to choose it. On claude.ai the page can also keep highlights with your account, so that they follow you from
one device to another: declare the `db`, `user` and `downloads` capabilities for it.

This needs an extra part, which finds the columns, headings and equations. Install the tool like this instead, then use a `.pdf` file in the commands below:

```bash
uv tool install --python 3.12 "listen-pages[pdf] @ git+https://github.com/sami-rashid/listen-pages"
```

## Commands

| Command | What it does |
|---|---|
| `listen-pages make DOC [SCRIPT]` | Makes the page. `-o` sets the folder, `--voice` the voice, `--device` where it runs |
| `listen-pages check DOC [SCRIPT]` | Prints what will be spoken. Makes no audio |
| `listen-pages guide` | Prints the guide |
| `listen-pages mcp` | Runs the MCP server |

- **Voices:** any English one from [Kokoro's list](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md), such as `af_heart` (the
  default), `am_michael`, `bf_emma` or `bm_george`.
- **Pronunciation:** if a name sounds wrong, tell your assistant, or add it to `~/.config/listen-pages/lexicon.json` yourself. See
  [the guide](src/listen_pages/guide.md#pronunciation).

## Sharing a page

`make` writes two versions into the output folder. `report.html` is one file with the audio inside, to open or send. `index.html` and
`audio-*.mp3` are for a website: upload them to the same folder, for a PDF together with the `page-*.webp` pictures and the two `pdf*.mjs` files. Either one contains your whole document, so share it with the
same care.

## Privacy

The voice is made on your computer, and the finished page contacts nothing. Your AI assistant does read the document, under
its own terms. The tool goes online only for the voice model and a small language model, and for PDFs a layout model: it downloads
them once, and asks Hugging Face at each run whether the voice is still current. Your text is never sent.

## Limits

- **English only.** Kokoro gives word timings only for its English voices.
- **Markdown and PDF only.** Ask your assistant to convert other formats first. Nested lists are shown flat, images appear as their description, and links as plain text.
- **The script can be wrong.** An AI writes the briefing and the spoken wording. When the voice departs from the text, the page can show a "Spoken as" line, so that you can compare. The speech bubble in the bar turns it on and off.
- **PDFs:** no scans, because they hold no text. Highlights that are already in the PDF are shown, but cannot be changed. Long formulas need your assistant's words. The MCP server takes only Markdown so far.
- **Long documents** make large files: about 0.4 MB a minute, or 0.55 MB in the one-file version. For a PDF, the one-file version also holds the original and 2.3 MB for saving into it.

## If something goes wrong

| Problem | What to do |
|---|---|
| "installed in too deep a folder" | The speech library can't handle long paths. Set `UV_TOOL_DIR` to a short one and install again |
| Out of graphics memory | Add `--device cpu` |
| Pages take very long to make | Without a graphics card, a long document takes minutes. Try a short one first |
| An app can't find `listen-pages` | Run `uv tool update-shell`, then restart the app, or use the full path |
| The script is refused | The message says what to change. Your assistant can fix it |

To update: `uv tool upgrade listen-pages`. To remove: `uv tool uninstall listen-pages`, then remove the plugin in your assistant.

## Contributing

Bug reports and improvements are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence and credits

The code here is under the [MIT licence](LICENSE). It builds on [Kokoro](https://github.com/hexgrad/kokoro) and
[Misaki](https://github.com/hexgrad/misaki) (Apache 2.0). The PDF part uses [Docling](https://github.com/docling-project/docling) (MIT) and
[pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (Apache 2.0 and BSD), and its pages carry a copy of
[PDF.js](https://github.com/mozilla/pdf.js) (Apache 2.0), which saves the highlights. Installing it also installs phonemizer and
[eSpeak NG](https://github.com/espeak-ng/espeak-ng), which are GPL-3.0. That matters if you bundle everything into a product of your own.
