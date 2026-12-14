"""sidcheck-study: scan a list of sites and turn the results into numbers you can publish.

  sidcheck-study sites.csv --out study/

sites.csv has one site per line: a URL, then optionally a comma and a category (like "dentist" or "salon").
A header line starting with "url" is skipped. Each site is read politely: pages that robots.txt closes to all
crawlers are skipped, page loads are spaced out, and only a few pages per site are read. Nothing is submitted.

Finished sites are saved in out/sites/, so running the same command again carries on where it stopped.
The summary names no sites: it's meant for publishing. results.csv, which does, is for you.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import statistics
import subprocess
import signal
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

LABELS = {
    "not-a-button": "Main button isn't a real button",
    "no-label": "Form fields without labels",
    "no-name": "Buttons or links with no name",
    "fake-link": "Links that go nowhere",
    "overlay": "Pop-up covering the page",
    "sign-in": "Sign-in wall with no guest option",
    "captcha": "CAPTCHA (only visible puzzles block)",
    "broken-link": "Links to pages that don't exist",
    "refused": "Turned the automated browser away",
    "robots": "robots.txt blocks AI assistants",
}


def read_sites(path):
    sites, seen = [], set()
    with open(path, encoding="utf-8-sig") as fh:
        for row in csv.reader(fh):
            if not row or not row[0].strip() or row[0].strip().startswith("#") or row[0].strip().lower() == "url":
                continue
            url = row[0].strip()
            if "://" not in url:
                url = "https://" + url
            if url in seen:
                continue
            seen.add(url)
            sites.append((url, (row[1].strip() if len(row) > 1 and row[1].strip() else "other")))
    return sites


def slug(url):
    """A file name for the site: readable, and unique even when two long addresses start the same way."""
    name = re.sub(r"[^a-z0-9]+", "-", url.lower().split("://", 1)[-1]).strip("-")[:60]
    return f"{name}-{hashlib.sha1(url.encode()).hexdigest()[:8]}"


def kill_tree(proc):
    """Stop a scan and the browser it started, not just the Python process."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        proc.kill()


def run_one(url, category, out_dir, pages, delay, timeout, retry_failed=False):
    path = os.path.join(out_dir, "sites", slug(url) + ".json")
    if os.path.exists(path):
        if not retry_failed:
            return url, "kept"
        with open(path, encoding="utf-8") as fh:
            if not json.load(fh).get("failed"):
                return url, "kept"
    cmd = [sys.executable, "-m", "sidcheck.study", "--one", url, "--file", path, "--category", category,
           "--pages", str(pages), "--delay", str(delay)]
    extra = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", **extra)
    try:
        _, stderr = proc.communicate(timeout=timeout)
        if proc.returncode == 0:
            return url, "done"
        err = (stderr.strip().splitlines() or ["failed"])[-1]
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        proc.communicate()
        err = f"took longer than {timeout}s"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"start": url, "category": category, "failed": err}, fh)
    return url, "failed: " + err


def one(url, path, category, pages, delay):
    from .scan import scan
    r = scan(url, max_pages=pages, polite=True, delay=delay)
    r["category"] = category
    for pg in r["pages"]:          # keep the files small: the study only needs findings and counts
        pg.pop("text", None)
        pg["elements"] = len(pg.get("elements") or [])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(r, fh)
    os.replace(tmp, path)


def pct(n, d):
    return f"{round(100 * n / d)}%" if d else "n/a"


def summarize(out_dir, listed):
    rows, results = [], []
    for url, cat in listed:
        path = os.path.join(out_dir, "sites", slug(url) + ".json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                r = json.load(fh)
            r["category"] = cat
            results.append(r)

    def kind(r):
        err = (r.get("failed") or r.get("start_error") or r.get("note") or "").lower()
        if r.get("start_status", 0) in (401, 403, 407, 429, 503):
            return "refused"
        if r.get("score") is not None and not r.get("failed"):
            return "scanned"
        if "robots.txt" in err:
            return "closed"
        if "cert" in err or "ssl" in err:
            return "certificate"
        if "name_not_resolved" in err or "connection_refused" in err or "answered 4" in err or "answered 5" in err:
            return "gone"
        return "failed"

    groups = defaultdict(list)
    for r in results:
        groups[kind(r)].append(r)
    scanned = groups["scanned"]
    reachable = scanned + groups["refused"]   # sites that answered at all

    site_has = Counter()
    site_blocker = Counter()
    for r in reachable:
        ids = {f["id"] for f in r.get("findings", []) if f["severity"] != "info"}
        bids = {f["id"] for f in r.get("findings", []) if f["severity"] == "blocker"}
        site_has.update(ids)
        site_blocker.update(bids)

    with_blocker = [r for r in reachable if any(f["severity"] == "blocker" for f in r.get("findings", []))]
    scores = [r["score"] for r in scanned]
    summary = {
        "listed": len(listed), "finished": len(results), "scanned": len(scanned),
        "refused": len(groups["refused"]), "failed": len(groups["failed"]),
        "closed_by_robots": len(groups["closed"]), "certificate": len(groups["certificate"]), "gone": len(groups["gone"]),
        "with_blocker": len(with_blocker), "answered": len(reachable),
        "task_reached": sum(1 for r in scanned if r.get("task_reached")),
        "median_score": statistics.median(scores) if scores else None,
        "findings": {k: {"sites": site_has[k], "as_blocker": site_blocker[k]} for k in LABELS},
        "by_category": {},
    }
    cats = defaultdict(list)
    for r in reachable:
        cats[r["category"]].append(r)
    for cat, rs in sorted(cats.items()):
        sc = [r["score"] for r in rs if kind(r) == "scanned"]
        summary["by_category"][cat] = {
            "sites": len(rs),
            "with_blocker": sum(1 for r in rs if any(f["severity"] == "blocker" for f in r.get("findings", []))),
            "median_score": statistics.median(sc) if sc else None}

    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)

    for r in results:
        f = r.get("findings", [])
        rows.append({"url": r["start"], "category": r["category"], "outcome": kind(r), "score": r.get("score", ""),
                     "blockers": sum(1 for x in f if x["severity"] == "blocker"),
                     "warnings": sum(1 for x in f if x["severity"] == "warning"),
                     "task_reached": r.get("task_reached", ""),
                     "problems": " ".join(sorted({x["id"] for x in f})),
                     "error": r.get("failed") or r.get("start_error") or ""})
    with open(os.path.join(out_dir, "results.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["url"])
        w.writeheader()
        w.writerows(rows)

    a = len(reachable)
    lines = [
        "# Can AI assistants use small-business websites?", "",
        f"SidCheck tried {len(results)} websites. {len(scanned)} could be read and {len(groups['refused'])} turned its "
        f"automated browser away. Left out: {len(groups['gone'])} no longer online or a dead address, "
        f"{len(groups['certificate'])} with a broken security certificate (browsers show a warning instead of the "
        f"site), {len(groups['closed'])} whose robots.txt closes the whole site to crawlers, and "
        f"{len(groups['failed'])} that didn't load in time.", "",
        f"- **{pct(len(with_blocker), a)}** of sites that answered ({len(with_blocker)} of {a}) have at least one "
        f"problem that would stop an AI assistant.",
        f"- On **{pct(summary['task_reached'], len(scanned))}** of the sites SidCheck could read, an agent can reach a "
        f"book, buy or contact page by following links and buttons.",
        f"- Median agent-ready score: **{summary['median_score']}/100**." if scores else "", "",
        "## What gets in the way", "",
        "| Problem | Sites | Sites where it blocks |", "|---|---|---|",
    ]
    for k, label in sorted(LABELS.items(), key=lambda kv: -site_has[kv[0]]):
        if site_has[k]:
            lines.append(f"| {label} | {site_has[k]} ({pct(site_has[k], a)}) | {site_blocker[k]} ({pct(site_blocker[k], a)}) |")
    if len(cats) > 1:
        lines += ["", "## By kind of business", "", "| Kind | Sites | With a blocker | Median score |", "|---|---|---|---|"]
        for cat, c in summary["by_category"].items():
            lines.append(f"| {cat} | {c['sites']} | {c['with_blocker']} ({pct(c['with_blocker'], c['sites'])}) | "
                         f"{c['median_score'] if c['median_score'] is not None else 'n/a'} |")
    lines += ["", "## How this was measured", "",
              "SidCheck opened each site's home page in a headless browser and followed book, buy and contact links "
              "first, reading a few pages per site. It skipped pages that robots.txt closes to crawlers, waited between "
              "pages, and never filled in or submitted anything. It reads each page the way most AI agents do: as a list "
              "of things to click or fill, each with a name. A blocker is a problem that, on its own, would stop an agent "
              "finishing the task. Sites are not named.", ""]
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(prog="sidcheck-study", description="Scan a list of sites and summarize the results.")
    ap.add_argument("sites", nargs="?", help="CSV or text file: url[,category] per line")
    ap.add_argument("--out", default="study", help="folder for results (default: study)")
    ap.add_argument("--pages", type=int, default=6, help="pages per site (default 6)")
    ap.add_argument("--delay", type=float, default=2.0, help="seconds between pages on one site (default 2)")
    ap.add_argument("--workers", type=int, default=3, help="sites scanned at once (default 3)")
    ap.add_argument("--timeout", type=int, default=180, help="seconds before giving up on a site (default 180)")
    ap.add_argument("--summary-only", action="store_true", help="don't scan, just rebuild the summary")
    ap.add_argument("--retry-failed", action="store_true", help="scan sites that failed last time again")
    ap.add_argument("--one", help=argparse.SUPPRESS)
    ap.add_argument("--file", help=argparse.SUPPRESS)
    ap.add_argument("--category", default="other", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if a.workers < 1 or a.pages < 1 or a.timeout < 10 or a.delay < 0:
        ap.error("--workers and --pages must be at least 1, --timeout at least 10, --delay not negative")
    if a.one:
        return one(a.one, a.file, a.category, a.pages, a.delay)
    if not a.sites:
        ap.error("give the file with the list of sites")
    if not os.path.isfile(a.sites):
        ap.error(f"can't find {a.sites}")
    listed = read_sites(a.sites)
    os.makedirs(os.path.join(a.out, "sites"), exist_ok=True)
    if not a.summary_only:
        print(f"Scanning {len(listed)} sites, {a.workers} at a time.")
        pool = ThreadPoolExecutor(a.workers)
        try:
            jobs = [pool.submit(run_one, u, c, a.out, a.pages, a.delay, a.timeout, a.retry_failed) for u, c in listed]
            for i, job in enumerate(as_completed(jobs), 1):
                url, state = job.result()
                print(f"  [{i}/{len(listed)}] {url}: {state}", flush=True)
        except KeyboardInterrupt:
            pool.shutdown(wait=False, cancel_futures=True)
            print("\nStopped. Finished sites are saved: run the same command to carry on.", file=sys.stderr)
            sys.exit(130)
        pool.shutdown()
    s = summarize(a.out, listed)
    print(f"\n{s['finished']} of {s['listed']} sites done. {s['with_blocker']} of {s['answered']} that answered have a blocker.")
    print(f"Summary: {os.path.abspath(os.path.join(a.out, 'summary.md'))}")


if __name__ == "__main__":
    main()
