"""Command line for listen-pages."""
import argparse, json, os, sys
from pathlib import Path

from . import __version__, build

LEXICON = Path(os.environ.get("LISTEN_PAGES_LEXICON", Path.home() / ".config/listen-pages/lexicon.json"))


def read_json(path):
    try:
        return json.loads(Path(path).read_text("utf-8"))
    except json.JSONDecodeError as e:
        raise build.ScriptError(f"{path} is not valid JSON: {e}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")            # Windows pipes default to a code page without phonemes or arrows
    p = argparse.ArgumentParser(prog="listen-pages", description="Turn a Markdown document into a page that reads itself aloud.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("guide", help="print how to write a listening script (for AI agents and people)")
    c = sub.add_parser("check", help="print what will be spoken and flag awkward words; makes no audio")
    m = sub.add_parser("make", help="make the page")
    for q in (c, m):
        q.add_argument("document", help="Markdown file")
        q.add_argument("script", nargs="?", help="listening script (JSON); without one the document is read as it is")
    m.add_argument("-o", "--out", help="output folder (default: <document>-listen beside the document)")
    m.add_argument("--voice", default="af_heart", help="an English Kokoro voice, such as af_heart, am_michael, bf_emma, bm_george")
    m.add_argument("--device", default="auto", help="auto, cpu, cuda, cuda:1 or mps")
    m.add_argument("--lexicon", default=LEXICON, help=f"your own pronunciations (default: {LEXICON})")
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
            text, spec = document.read_text("utf-8"), read_json(a.script) if a.script else None
            blocks = build.prepare(text, spec)
            if a.command == "check":
                print(build.check(blocks))
                return 0
            if a.voice[:1] not in "ab":
                raise build.ScriptError("only English voices give word timings: use one that starts with a (American) or b (British)")
            title = (spec or build.default_script(build.clean(text)))["title"]
            lexicon = read_json(a.lexicon) if Path(a.lexicon).exists() else {}
            single = build.make(blocks, title, a.out or document.with_name(document.stem + "-listen"), document.stem,
                                lexicon, a.voice, a.device)
            print(f"Done. Open this file in a browser, or send it to your phone:\n  {single.resolve()}")
            print(f"To host it, upload index.html and {next(single.parent.glob('audio-*.mp3')).name} from the same folder.")
    except (build.ScriptError, OSError) as e:
        print(f"listen-pages: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
