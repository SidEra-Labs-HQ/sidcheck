"""Crawl a site the way an AI agent reads it, and collect what would stop one."""
import re
import time
import urllib.error
import urllib.request
import urllib.robotparser
from importlib.resources import files
from urllib.parse import urldefrag, urljoin, urlparse

PAGE_JS = files("sidcheck").joinpath("page.js").read_text(encoding="utf-8")
ACCOUNT = re.compile(r"\b(log ?in|sign ?in|my account|account|register|sign ?up)\b", re.I)
ACTION = re.compile(r"\b(book(ing)?|appointments?|reserv(e|ation|ations)|schedul(e|ing)|buy|order|add to (cart|bag|basket)|checkout|check out|cart|basket|contact|enquir(e|y|ies)|inquir(e|y|ies)|quote|sign ?up|register|subscribe|donate|apply|get started|request)\b", re.I)
SKIP = re.compile(r"\.(pdf|zip|jpe?g|png|gif|svg|webp|mp4|mp3|docx?|xlsx?)$|^(mailto|tel|javascript):", re.I)
# Agents that fetch pages for a person, or for AI search answers. Training crawlers (GPTBot, ClaudeBot,
# Google-Extended, CCBot) are left out on purpose: blocking them doesn't stop assistants acting for customers.
AGENTS = ["ChatGPT-User", "OAI-SearchBot", "Claude-User", "Claude-SearchBot", "Perplexity-User", "PerplexityBot"]


def same_site(a, b):
    strip = lambda h: (h or "").lower().removeprefix("www.")
    return strip(urlparse(a).hostname) == strip(urlparse(b).hostname)


def read_robots(start, timeout=10):
    """robots.txt for the site, read with a time limit. None if there isn't one or it can't be read."""
    u = urlparse(start)
    if u.scheme not in ("http", "https"):
        return None
    rp = urllib.robotparser.RobotFileParser(f"{u.scheme}://{u.netloc}/robots.txt")
    try:
        req = urllib.request.Request(rp.url, headers={"User-Agent": "SidCheck"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            rp.parse(r.read(512_000).decode("utf-8", "replace").splitlines())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):        # same rule as Python's robotparser: a locked robots.txt closes the site
            rp.disallow_all = True
        else:
            return None
    except Exception:
        return None
    return rp


def robots_findings(start, rp):
    """Which AI agents robots.txt turns away from the start page."""
    if rp is None:
        return []
    blocked = [a for a in AGENTS if not rp.can_fetch(a, start)]
    if not blocked:
        return []
    return [{"id": "robots", "severity": "warning", "element": "/robots.txt",
             "detail": f"robots.txt tells these AI assistants and AI search agents to stay away: {', '.join(blocked)}. "
                       f"Assistants that respect it may not open your pages when a customer asks them to. If you only "
                       f"meant to stop AI training, block only the training crawlers (GPTBot, ClaudeBot, Google-Extended).",
             "pages": ["/robots.txt"]}]


def scan(start, max_pages=12, timeout_ms=20000, on_page=None, polite=False, delay=0.0):
    """Read up to max_pages pages. polite=True skips pages robots.txt closes to all crawlers ("*")."""
    from playwright.sync_api import sync_playwright, Error as PWError

    if not urlparse(start).scheme:
        start = "https://" + start
    pages, queue, seen = [], [(start, None)], {urldefrag(start)[0]}
    rp, skipped = read_robots(start), []
    with sync_playwright() as p:
        browser = launch(p)
        # SidCheck says who it is (headless Chrome, unchanged) and never tries to get around bot protection.
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-GB")
        tab = ctx.new_page()
        site = start
        while queue and len(pages) < max_pages:
            # Pages reached from a book/buy/contact link go first: that's the path an agent would take.
            queue.sort(key=lambda q: 0 if q[1] and ACTION.search(q[1]) else 1)
            url, via = queue.pop(0)
            if polite and rp is not None and not rp.can_fetch("SidCheck", url):
                skipped.append(url)
                continue
            if pages and delay:
                time.sleep(delay)
            try:
                resp = tab.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                try:
                    tab.wait_for_load_state("networkidle", timeout=4000)
                except PWError:
                    pass
                status = resp.status if resp else 0
                data = tab.evaluate(PAGE_JS)
            except PWError as e:
                pages.append({"url": url, "via": via, "status": 0, "error": str(e).splitlines()[0], "findings": [],
                              "elements": [], "actions": [], "title": "", "text": ""})
                continue
            final = urldefrag(tab.url)[0]
            if pages and any(urldefrag(pg["url"])[0] == final for pg in pages):
                continue        # a redirect landed on a page already read (like example.com and www.example.com)
            seen.add(final)
            data.update(url=tab.url, via=via, status=status)
            if not pages:
                site = tab.url      # follow a redirect to another domain, like brand.com -> brand.co.uk
                if not same_site(site, start):
                    rp = read_robots(site)
            on_task_path = bool(via and ACTION.search(via))
            if status in (401, 403, 407, 429, 503):
                data["findings"].insert(0, {"id": "refused", "severity": "blocker", "element": url,
                    "detail": f"The site answered {status} to SidCheck's automated browser, so SidCheck stopped there. "
                              f"Bot protection may be turning away AI agents along with spam bots. If you want "
                              f"assistants to use your site, check your firewall or CDN bot settings."})
            elif status >= 400 and not pages:
                data["error"] = f"the address answered {status} (page not found or broken)"
            elif status >= 400:
                data["findings"].insert(0, {"id": "broken-link", "severity": "blocker" if on_task_path else "warning",
                    "element": f'"{via}" → {url}',
                    "detail": f'The link "{via}" leads to a page that answers {status}' +
                              (" (not found)" if status in (404, 410) else "") +
                              ". Agents (and people) following it hit a dead end. Fix or remove the link."})
            for f in data["findings"]:
                # A sign-in page reached by a "Log in / Register" link was asked for: it's not in the way of a task.
                if f["id"] == "sign-in" and f["severity"] == "warning" and on_task_path and not ACCOUNT.search(via or ""):
                    f["severity"] = "blocker"
            pages.append(data)
            if on_page:
                on_page(data)
            if data.get("error"):
                break           # the address itself is broken: there's nothing to follow
            for el in data["elements"]:
                h = el.get("href")
                if not h or SKIP.search(h):
                    continue
                h = urldefrag(urljoin(tab.url, h))[0]
                if same_site(h, site) and h not in seen:
                    seen.add(h)
                    queue.append((h, el["name"]))
        browser.close()
    r = summarize(start, pages, robots_findings(site, rp))
    r["site"] = site
    r["skipped_by_robots"] = skipped
    return r


def launch(p):
    """Use Playwright's Chromium if it's installed, otherwise the Chrome or Edge already on this computer."""
    errors = []
    for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            return p.chromium.launch(headless=True, **kw)
        except Exception as e:
            errors.append(str(e).splitlines()[0])
    raise SystemExit("SidCheck needs a browser. Run:  python -m playwright install chromium\n" + "\n".join(errors))


def summarize(start, pages, extra):
    grouped = {}
    for pg in pages:
        path = urlparse(pg["url"]).path or "/"
        for f in pg["findings"]:
            key = (f["id"], f["element"], f["detail"])
            g = grouped.setdefault(key, {**f, "pages": []})
            if path not in g["pages"]:
                g["pages"].append(path)
    findings = list(grouped.values()) + extra
    order = {"blocker": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["id"]))

    actions = sorted({a for pg in pages for a in pg["actions"]})
    task_pages = [pg for pg in pages if pg.get("via") and ACTION.search(pg["via"])]
    blockers = [f for f in findings if f["severity"] == "blocker"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    score = max(0, 100 - 25 * len(blockers) - min(30, 5 * len(warnings)))
    if not task_pages and not any(f["id"] == "not-a-button" and f["severity"] == "blocker" for f in findings):
        note = "SidCheck found no book, buy or contact link an agent could follow from the pages it read."
    elif not task_pages:
        note = "The main action on this site can't be reached by following links or buttons."
    else:
        note = f"Agents can reach: {', '.join(sorted({pg['via'] for pg in task_pages})[:6])}."
    first = pages[0] if pages else {}
    if not pages or first.get("error"):
        score, note = None, f"SidCheck couldn't load {start}: {first.get('error') or 'robots.txt closes it to crawlers'}"
    return {"start": start, "score": score, "note": note, "actions": actions, "findings": findings,
            "start_status": first.get("status", 0), "start_error": first.get("error"),
            "task_reached": bool(task_pages),
            "pages": [{k: pg.get(k) for k in ("url", "title", "status", "via", "error", "elements", "text")} for pg in pages]}
