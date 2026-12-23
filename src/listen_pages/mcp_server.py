"""MCP server, for apps whose AI has no shell. Pages are saved in ~/listen-pages/<name>/."""
import hashlib, json, os, re, subprocess, sys, unicodedata
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import build

JOBS = {}                                    # slug -> the process making that page
HOME = Path(os.environ.get("LISTEN_PAGES_HOME", Path.home() / "listen-pages"))
server = FastMCP("listen-pages", instructions="Turns a Markdown document into a page that reads itself aloud. "
                 "Call listen_guide first, then check_script until it reads well, then make_page, then page_status.")


def folder(name):
    name = unicodedata.normalize("NFC", name).casefold().replace("+", " plus ").replace("#", " sharp ")
    slug = re.sub(r"[\W_]+", "-", name).strip("-")
    if len(slug) > 60:                       # shortened names must stay different
        slug = f"{slug[:50].strip('-')}-{hashlib.sha256(slug.encode()).hexdigest()[:8]}"
    if not slug:
        raise ValueError("name needs at least one letter or digit")
    return HOME / slug, slug


def finished(out):
    return (out / "log.txt").exists() and re.search("^Done. Open this file", (out / "log.txt").read_text("utf-8", errors="replace"), re.M)


@server.tool()
def listen_guide() -> str:
    """How to write a good listening script. Read this before the other tools."""
    return (build.HERE / "guide.md").read_text("utf-8")


@server.tool()
def check_script(document: str, script: dict) -> str:
    """Show exactly what would be spoken, and flag awkward words. document is the full Markdown text. Makes no audio."""
    try:
        return build.check(build.prepare(document, script))
    except build.ScriptError as e:
        return f"Fix the script: {e}"


@server.tool()
def make_page(name: str, document: str, script: dict) -> str:
    """Start making the page. document is the full Markdown text. Takes seconds to minutes: follow it with page_status."""
    try:
        build.prepare(document, script)
    except build.ScriptError as e:
        return f"Fix the script: {e}"
    out, slug = folder(name)
    if slug in JOBS and JOBS[slug].poll() is None and finished(out):
        JOBS[slug].wait(30)                  # the page is ready, the process is only closing
    if slug in JOBS and JOBS[slug].poll() is None:
        return f"{slug!r} is still being made. Follow it with page_status."
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{slug}.md").write_text(document, "utf-8")
    (out / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False), "utf-8")
    with open(out / "log.txt", "w", encoding="utf-8") as log:
        # A separate process: stdout here belongs to the MCP connection.
        JOBS[slug] = subprocess.Popen([sys.executable, "-u", "-m", "listen_pages.cli", "make", out / f"{slug}.md", out / "script.json", "-o", out],
                                      stdin=subprocess.DEVNULL, stdout=log, stderr=log, env={**os.environ, "PYTHONUTF8": "1"})
    return f"Started. Call page_status with name {slug!r}. The first run also downloads the voice model (about 330 MB)."


@server.tool()
def page_status(name: str) -> str:
    """Is the page ready? Gives its file path when it is."""
    out, slug = folder(name)
    if not (out / "log.txt").exists():
        return "No page with that name was started."
    code = JOBS[slug].poll() if slug in JOBS else None          # before the log, so that a finished page has its last line
    log = (out / "log.txt").read_text("utf-8", errors="replace")[-1500:]
    if finished(out):
        return log
    if code is not None:
        return f"Failed. Nothing is running. The end of the log:\n{log}"
    if slug not in JOBS:
        return f"Not finished, and not started from this session, so it may have stopped. If the log does not change, call make_page again. Log so far:\n{log}"
    return f"Not finished. Log so far:\n{log}"
