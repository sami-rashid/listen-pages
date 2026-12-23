---
name: listen-page
description: Make a listen page, a web page that reads a Markdown document, a PDF such as a research paper, or a long reply aloud with highlighted phrases. Use when the user asks to listen to something, have it read out, or make an audio version, or says a word on their listen page sounds wrong.
---

# Listen page

The `listen-pages` command does the work. You write the listening script.

1. **Find the command.** Run `listen-pages --version`. If it is missing, tell the user that it needs a download of several GB (the
   speech software and a voice model) and [uv](https://docs.astral.sh/uv/), and install it once they agree:

   ```bash
   uv tool install --python 3.12 git+https://github.com/sami-rashid/listen-pages
   ```

   To read PDFs, install `"listen-pages[pdf] @ git+https://github.com/sami-rashid/listen-pages"` instead.

2. **Read the guide.** Run `listen-pages guide` and follow its steps in order. It covers the script format, writing for the ear, the
   check, and delivery.

With no document named, use your last long reply, saved word for word as a `.md` file.

**After feedback on a word:** fix it in the user's lexicon, or in `say` if it belongs to that document alone. Then check and make the
page again in the same folder.
