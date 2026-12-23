"""MCP server, for apps whose AI has no shell. Pages are saved in ~/listen-pages/<name>/."""
import json, os, re, subprocess, sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from . import build

HOME = Path(os.environ.get("LISTEN_PAGES_HOME", Path.home() / "listen-pages"))
server = FastMCP("listen-pages", instructions="Turns a Markdown document into a page that reads itself aloud. "
                 "Call listen_guide first, then check_script until it reads well, then make_page, then page_status.")


def folder(name):
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug:
        raise ValueError("name needs at least one letter or digit")
    return HOME / slug, slug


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
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{slug}.md").write_text(document, "utf-8")
    (out / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False), "utf-8")
    with open(out / "log.txt", "w") as log:
        # A separate process: stdout here belongs to the MCP connection.
        subprocess.Popen([sys.executable, "-u", "-m", "listen_pages.cli", "make", out / f"{slug}.md", out / "script.json", "-o", out],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log)
    return f"Started. Call page_status with name {slug!r}. The first run also downloads the voice model (about 330 MB)."


@server.tool()
def page_status(name: str) -> str:
    """Is the page ready? Gives its file path when it is."""
    out, _ = folder(name)
    log = (out / "log.txt").read_text("utf-8") if (out / "log.txt").exists() else "No page with that name was started."
    return log[-1500:] if "Done." in log else f"Not finished. Log so far:\n{log[-1500:]}"
