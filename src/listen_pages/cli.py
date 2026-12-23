"""Command line for listen-pages."""
import argparse, hashlib, json, os, re, sys
from pathlib import Path

from . import __version__, build

LEXICON = Path(os.environ.get("LISTEN_PAGES_LEXICON", Path.home() / ".config/listen-pages/lexicon.json"))


def read_text(path):
    raw = Path(path).read_bytes()
    try:
        return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        raise build.ScriptError(f"{path} is not UTF-8 text. Save it as UTF-8 and try again")


def read_json(path):
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as e:
        raise build.ScriptError(f"{path} is not valid JSON: {e}")


def read_lexicon(path):
    if path == LEXICON and not path.exists():
        return {}
    words = read_json(path)
    build.need(isinstance(words, dict) and all(k and isinstance(v, str) for k, v in words.items()), f'{path} must be {{"word": "phonemes"}}')
    spaced = [k for k in words if re.search(r"\s", k)]
    build.need(not spaced, f'{path} can hold single words only. Use "say" in the script for: {spaced}')
    return words


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")            # Windows pipes default to a code page without phonemes or arrows
    p = argparse.ArgumentParser(prog="listen-pages", description="Turn a Markdown document or a PDF into a page that reads itself aloud.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("guide", help="print how to write a listening script (for AI agents and people)")
    c = sub.add_parser("check", help="print what will be spoken and flag awkward words; makes no audio")
    m = sub.add_parser("make", help="make the page")
    for q in (c, m):
        q.add_argument("document", help="Markdown file, or a PDF")
        q.add_argument("--lexicon", type=Path, default=LEXICON, help=f"your own pronunciations (default: {LEXICON})")
        q.add_argument("script", nargs="?", help="listening script (JSON); without one the document is read as it is")
    m.add_argument("-o", "--out", help="output folder (default: <document>-listen beside the document)")
    m.add_argument("--voice", default="af_heart", help="an English Kokoro voice, such as af_heart, am_michael, bf_emma, bm_george")
    m.add_argument("--device", default="auto", help="auto, cpu, cuda, cuda:1 or mps")
    sub.add_parser("mcp", help="run as an MCP server over stdio")
    a = p.parse_args(argv)
    try:
        if a.command == "guide":
            print((build.HERE / "guide.md").read_text("utf-8"))
        elif a.command == "mcp":
            from .mcp_server import server
            server.run()
        else:
            document = Path(a.document)
            spec, pages, notes = read_json(a.script) if a.script else None, None, ""
            paper = document.suffix.lower() == ".pdf"
            if paper:
                from . import pdf
                words = {**read_json(build.HERE / "lexicon.json"), **read_lexicon(a.lexicon)}
                blocks, title, pages, notes = pdf.prepare(document, spec, words)
            else:
                text = read_text(document)
                blocks = build.prepare(text, spec)
                title = (spec or build.default_script(build.clean(text)))["title"]
            if a.command == "check":
                print(build.check(blocks))
                print(notes)
                return 0
            if a.voice[:1] not in ("a", "b"):
                raise build.ScriptError("only English voices give word timings: use one that starts with a (American) or b (British)")
            lexicon = read_lexicon(a.lexicon)
            single, audio = build.make(blocks, title, a.out or document.with_name(document.stem + "-listen"), document.stem,
                                       lexicon, a.voice, a.device, pages, hashlib.sha256(document.read_bytes()).hexdigest()[:16] if paper else None)
            print(f"Done. Open this file in a browser, or send it to your phone:\n  {single.resolve()}")
            print(f"To host it, upload index.html{', the page-*.webp pictures' if paper else ''} and {audio.name} from the same folder.")
    except (build.ScriptError, OSError) as e:
        print(f"listen-pages: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
