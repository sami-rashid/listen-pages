# Contributing

## Reporting a problem

Open an issue with the command you ran, the full message, your system, and a **short made-up document** that shows the problem.
Issues are public, so leave out your real documents.

Reports from macOS and Windows are especially useful, also when everything works.

## Working on the code

```bash
git clone https://github.com/sami-rashid/listen-pages && cd listen-pages
uv venv --python 3.12 && uv pip install -e . pytest
.venv/bin/python -m pytest
```

The tests take a second and don't need the voice model. For a real run:

```bash
.venv/bin/listen-pages make examples/evening-hours.md examples/evening-hours.listen.json
```

| File | What it holds |
|---|---|
| `src/listen_pages/build.py` | The whole pipeline: read the document, apply the script, group phrases, make the voice, build the page |
| `src/listen_pages/pdf.py` | Reads a PDF: its parts and their order, what to say, and where the words are on the page |
| `src/listen_pages/viewer.js`, `viewer.css` | The viewer tools of a PDF page: select, highlights, notes, search, panel, rotate, print, save. Its first lines say what it needs from the page |
| `src/listen_pages/pdfjs/` | PDF.js 6.5.438, unchanged, from the `pdfjs-dist` package. It only writes the highlights into the PDF |
| `src/listen_pages/page.html` | The player, for both kinds of page |
| `src/listen_pages/guide.md` | The instructions every assistant follows. The one place for the script format |
| `src/listen_pages/cli.py`, `mcp_server.py` | The command line and the MCP server |
| `skills/listen-page/SKILL.md` | The skill for Claude Code and Codex. It points to the guide |

## Three things to keep

1. **The page shows the document's own text.** Only speech is reworded, and `prepare()` enforces it.
2. **Audio stays at a constant bitrate.** With a variable one, browsers seek seconds off, and the highlighting drifts.
3. **Highlighting stays calm:** a few words at a time, soft colours, slow fades.

For a release, change the version in `src/listen_pages/__init__.py` and `.claude-plugin/plugin.json` together.
