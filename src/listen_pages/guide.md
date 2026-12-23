# How to make a listen page

A listen page shows a document and reads it aloud, softly highlighting the phrase being spoken. The page always shows the
document's own text. You write a **listening script**: a JSON file that says what to speak where that differs from the text.

## Steps

1. Read the whole document. Write the script as `<document>.listen.json`.
2. Run the check (`listen-pages check DOCUMENT SCRIPT`, or the `check_script` tool). Read all of its output as if hearing it.
   Done when every line sounds like speech, every number matches the document (the check lists the ones that seem to change), and each word listed as awkward is either handled in
   `say` or fine as it is.
3. Make the page (`listen-pages make DOCUMENT SCRIPT`, or `make_page` and then `page_status`). It should report 0 words
   without timing and 0 numbers not spoken in full. Reword any number it names in `say`, and make the page again.
4. Give the listener the page, its length, and the name of any table left unspoken. Ask which words sounded wrong.

The document must be Markdown. Convert other formats first. To read out a chat reply, save it word for word as a `.md` file.

## The script

```json
{
  "title": "Evening hours trial",
  "briefing": ["The trial worked. Visits rose by {18%=>18 percent}.", "One thing needs you: choose the closing time."],
  "say": {"~18%": "about 18 percent", "`hours.csv`": "the hours file"},
  "tables": [
    {
      "intro": "Next is a table of three branches. For each one: visits before, then visits during the trial.",
      "rows": "{0}. || Before, {1}. During the trial, {2}."
    }
  ],
  "code": ["A short Python example that adds up the visits."]
}
```

- **`title`** (required): the name of the page.
- **`briefing`**: paragraphs shown and spoken before the document. `{shown=>spoken}` marks a difference.
- **`say`**: `{"text in the document": "what to say"}`. The key is the exact Markdown text, on one line. The longest match wins.
  A key matches whole words and numbers only, so `5%` does not touch `15%`. Every key must occur in the document.
  Name links, pictures and headings by the words you see: `the plan`, not `[the plan](plan.md)` or `## The plan`.
- **`tables`**: one entry for each table, in order.
  - `intro` is spoken before the table.
  - `rows` is one template for every row, or a list with one template per row. `{0}`, `{1}` and so on are the cells, and each is
    used exactly once (empty ones can be left out). Leave `rows` out to speak only the intro.
- **`code`**: one spoken description for each fenced code block, in order.
- `||`, with a space on each side, is a short pause, in briefings, intros, rows and code descriptions.

Leave out any part the document does not need.

## Writing for the ear

- **Briefing:** 150 to 300 words that the listener could act on without hearing the rest: what it says, what changed, what
  is uncertain, and last, what they must decide, or that nothing needs them. Every claim comes from the document and keeps
  its caveat. For a document under 400 words, two or three sentences.
- **Symbols, formulas, paths, ids and shorthand:** say them the way a person in that field would. Name a paper by its short title,
  not its number. Keep the meaning and every figure. Keep each `say` entry to one short clause, because it is highlighted as
  one block.
- **Tables:** first say what the table is, what its columns are, and the takeaway if the document states one. Open each row
  with its name. Put `||` between a column's name and long content, so that the listener isn't caught out. Keep the same column order in
  every row. For more than about 10 rows, or a table meant for looking things up, speak only the intro.
- **Numbers:** decimals, percentages, minus signs, `>=`, `10⁻³`, `1e-5`, `$4.2k` and plain integers are already read well. Ranges with a hyphen (`5-10`),
  fractions and units often are not. A list such as `115,118` is read as one number, so reword it.

## Pronunciation

The voice spells out most acronyms (API, GPU, ICML). To fix one that sounds wrong, add it to `~/.config/listen-pages/lexicon.json`,
which applies to every page, as [Kokoro phonemes](https://github.com/hexgrad/misaki/blob/main/EN_PHONES.md):

```json
{"SQL": "sˈikwᵊl"}
```

Each entry is a single word, without spaces.

For a word in one document only, use `say` with a respelling.

## Delivering the page

The output folder holds two versions of the same page:

- `<document>.html` is one file with the audio inside. Open it in a browser, or send it.
- `index.html` with `audio-*.mp3` is for hosting. Upload both to the same folder.

A document can be private. Upload it anywhere only if the listener asked for that. When they did and you can publish Claude artifacts from
files, publish `index.html` and the `audio-*.mp3` together; each file can be up to 32 MB, which is about 75 minutes of audio.
When updating a page, remove its old `audio-*.mp3`.

## A PDF, such as a research paper

`listen-pages check paper.pdf` and `listen-pages make paper.pdf script.json` work like the commands above. The page shows the
paper's own pages and lights up the words on them. Citations, authors, page headers and the reference list are left out. This
needs the PDF extra: `listen-pages[pdf]`.

The script is optional, and has another shape:

```json
{
  "title": "...",
  "briefing": ["as above"],
  "read": {"equation3": "Equation 3. What it means, in words.", "table1": "What the table shows. || Then the main rows.", "math2": "the few words that fit into the sentence"},
  "say": {"text in the paper": "what to say"}
}
```

`check` lists the names that `read` can use, with the text of each one. Look at the page itself before you describe an equation
or a table, because the extracted text loses fractions and columns. Without words, an equation is announced by its number, a
long formula inside a sentence is "this expression", and a table is skipped after its caption. `check` also lists what was left
out. Make sure that no real content is in that list.
