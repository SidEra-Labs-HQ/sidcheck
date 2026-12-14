"""sidcheck <url>: can AI agents book, buy and contact on this site?"""
import argparse
import html
import json
import os
import sys

from . import __version__
from .scan import scan

MARK = {"blocker": "BLOCKER", "warning": "warning", "info": "info"}


def color(s, code):
    return f"\033[{code}m{s}\033[0m" if sys.stdout.isatty() and os.environ.get("NO_COLOR") is None else s


def text_report(r, show_view=False):
    out = [f"\nSidCheck {__version__}: {r['start']}", f"Pages read: {len(r['pages'])}"]
    s = r["score"]
    out.append(color(f"Agent-ready score: {s}/100", "32" if s >= 85 else "33" if s >= 60 else "31"))
    out.append(r["note"])
    if not r["findings"]:
        out.append(color("\nNo problems found. Agents should be able to use what SidCheck read.", "32"))
    for f in r["findings"]:
        sev = MARK[f["severity"]]
        sev = color(sev, "31;1" if f["severity"] == "blocker" else "33" if f["severity"] == "warning" else "36")
        pages = ", ".join(f["pages"][:4]) + (f" and {len(f['pages']) - 4} more" if len(f["pages"]) > 4 else "")
        out += [f"\n{sev}  {f['element']}   (on {pages})", f"  {f['detail']}"]
    if show_view:
        for pg in r["pages"]:
            out.append(f"\n--- What an agent sees on {pg['url']} ---")
            if pg.get("error"):
                out.append(f"  couldn't load: {pg['error']}")
            for e in pg["elements"]:
                out.append(f"  [{e['role']}] {e['name'] or '(no name)'}")
    return "\n".join(out) + "\n"


def html_report(r):
    esc = html.escape
    sev_color = {"blocker": "#b3261e", "warning": "#a15c00", "info": "#1a5fb4"}
    items = "".join(
        f'<li><b style="color:{sev_color[f["severity"]]}">{f["severity"].upper()}</b> <code>{esc(f["element"])}</code>'
        f'<br>{esc(f["detail"])}<br><small>On: {esc(", ".join(f["pages"]))}</small></li>' for f in r["findings"]
    ) or "<li>No problems found.</li>"
    views = "".join(
        f'<details><summary>{esc(pg["url"])} ({len(pg["elements"])} things to click or fill)</summary><ul>'
        + "".join(f'<li><code>{esc(e["role"])}</code> {esc(e["name"]) or "<i>(no name)</i>"}</li>' for e in pg["elements"])
        + "</ul></details>" for pg in r["pages"]
    )
    s = r["score"]
    ring = "#2e7d32" if s >= 85 else "#a15c00" if s >= 60 else "#b3261e"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>SidCheck: {esc(r['start'])}</title><style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1d2430}}
.score{{font-size:3rem;font-weight:700;color:{ring}}} li{{margin:.9rem 0}} code{{background:#f2f2f2;padding:0 .3rem}}
details{{margin:.4rem 0}} small{{color:#666}}</style></head><body>
<h1>Can AI agents use {esc(r['start'])}?</h1>
<div class="score">{s}/100</div><p>{esc(r['note'])}</p>
<h2>What to fix</h2><ul>{items}</ul>
<h2>Your site the way agents see it</h2><p>Agents don't look at your design. They read a list like this: each thing
they can click or fill, with its name. If something important is missing here, or has no name, agents can't use it.</p>
{views}<p><small>Made with SidCheck {__version__}, free and open source.</small></p></body></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sidcheck", description="Can AI agents book, buy and contact on your website? "
                                 "SidCheck reads your site the way agents do and tells you what to fix.")
    ap.add_argument("url", help="the site to check, like example.com")
    ap.add_argument("--pages", type=int, default=12, help="most pages to read (default 12)")
    ap.add_argument("--json", metavar="FILE", help="also write the full results as JSON")
    ap.add_argument("--html", metavar="FILE", help="also write a report page you can open or share")
    ap.add_argument("--view", action="store_true", help="print what an agent sees on each page")
    ap.add_argument("--fail-under", type=int, metavar="SCORE", help="exit with an error if the score is lower (for CI)")
    ap.add_argument("--version", action="version", version=f"sidcheck {__version__}")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    def progress(pg):
        print(f"  read {pg['url']}", file=sys.stderr)

    r = scan(a.url, max_pages=a.pages, on_page=progress)
    sys.stdout.write(text_report(r, a.view))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=2)
    if a.html:
        with open(a.html, "w", encoding="utf-8") as fh:
            fh.write(html_report(r))
        print(f"Report: {os.path.abspath(a.html)}")
    if a.fail_under is not None and r["score"] < a.fail_under:
        sys.exit(1)


if __name__ == "__main__":
    main()
