# SidCheck

**Can AI assistants book, buy and contact on your website?**

[![CI](https://github.com/SidEra-Labs-HQ/sidcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/SidEra-Labs-HQ/sidcheck/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/sidcheck.svg)](https://pypi.org/project/sidcheck/)
[![MIT license](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

More people now ask an AI assistant to do things for them: "book me a dentist on Tuesday", "order this", "ask the
plumber for a quote". The assistant opens the business's website and tries. If the site confuses it, it gives up
quietly and picks someone else. The owner never finds out.

SidCheck reads your site the way AI agents do and tells you, in plain words, what would stop one and how to fix it.
It's free, open source, and needs no AI model or API key.

In a study of 100 small-business websites, 10% had a problem that would stop an AI assistant outright and 79% had
buttons with no name. [Read the study](https://sidera-labs-hq.github.io/insights/can-ai-assistants-use-small-business-websites/).

```
pip install sidcheck
python -m playwright install chromium
sidcheck yourclinic.com
```

```
Agent-ready score: 75/100
The main action on this site can't be reached by following links or buttons.

BLOCKER  <div class="cta"> "Book an appointment"   (on /)
  "Book an appointment" looks clickable but it's a <div>, not a link or button. Agents that read the page
  structure can't find or press it. Use <a href> or <button>.
```

## What it checks

| Problem | Why it stops agents |
|---|---|
| Buttons that aren't buttons | A `<div>` with a click handler looks like a button to people, but agents reading the page structure can't see or press it. |
| Form fields with no label | A grey hint like "Jane Doe" isn't a label. Agents have to guess what each field wants. |
| Buttons and links with no name | An icon-only button is an unnamed button to an agent (and to a screen reader). |
| Links that go nowhere | `href="#"` or `javascript:` links can't be followed. |
| Pop-ups covering the page | A cookie wall that covers everything, with a button that just says "OK", traps agents. |
| Sign-in walls | Booking or checkout that needs an account, with no guest option, stops agents acting for new customers. |
| CAPTCHAs | Agents can't (and shouldn't) solve them. |
| Bot protection | Some firewalls turn away AI agents along with spam bots. |
| robots.txt | Telling assistants like ChatGPT-User or Claude-User to stay away, often by accident when the aim was to stop AI training. |

SidCheck follows your book, buy and contact links first, because that's the path an agent takes.

Most of these fixes also make your site work better with screen readers.

## Options

```
sidcheck example.com --html report.html   # a report page you can open or share
sidcheck example.com --view               # print the list of things an agent can click or fill on each page
sidcheck example.com --json results.json  # full results
sidcheck example.com --pages 25           # read more pages (default 12)
sidcheck example.com --fail-under 80      # exit with an error below this score, for CI
```

Exit codes: `0` checked, `1` score below `--fail-under`, `2` the site couldn't be loaded (or bad options),
`130` stopped with Ctrl+C.

## Studies: many sites at once

```
sidcheck-study sites.csv --out study/
```

`sites.csv` lists one site per line, optionally with a kind of business: `https://example-dental.com,dentist`.
SidCheck reads each one politely (it skips pages robots.txt closes to crawlers, waits 2 seconds between pages, reads
6 pages per site, three sites at a time) and writes:

- `summary.md`: the headline numbers and a table of what gets in the way. It names no sites, so you can publish it.
- `results.csv`: one row per site, for you.

If a run stops, run the same command again: finished sites are kept. Add `--retry-failed` to try sites that failed
last time.

To build a list, `python tools/build_sites.py` picks 100 independent businesses of 10 kinds in 9 UK and US cities
from OpenStreetMap, leaving out chains, booking platforms, social media pages and public bodies. Map data
© OpenStreetMap contributors, ODbL.

## How it works

SidCheck opens your pages in a headless browser and builds the same view most AI agents use: the list of things
on the page you can click or fill, each with its name. Then it looks for what's missing, unnamed or in the way.
It only reads pages. It never fills in or submits forms, and it doesn't try to get around bot protection: if your
site turns it away, it says so.

## Limits

SidCheck is an early prototype (v0.1). Be aware that:

- It reads pages; it doesn't book or buy. Some problems only show up when a real agent tries the task.
- It follows links and buttons, so a booking flow inside a script-only widget may not be reached.
- It flags patterns that commonly stop agents. A site can pass and still confuse a particular agent, or be flagged
  for something a particular agent copes with.
- It runs a headless browser that says what it is. Sites that turn automated browsers away are reported as such,
  not worked around.
- Most fixes also help screen-reader users, but SidCheck isn't a full accessibility audit.

## Development

```
python -m venv .venv
.venv/Scripts/pip install -e .        # .venv/bin/pip on macOS and Linux
python -m unittest discover tests
```

`tests/demo_site.py` is a small clinic booking site with one working version and four broken ones. The tests
check that SidCheck flags each broken one for the right reason and finds nothing wrong with the working one.

## License

MIT. Made by [SidEra Labs](https://sidera-labs-hq.github.io/), an independent lab making open-source tools that are
useful with or without AI. More on the [SidCheck page](https://sidera-labs-hq.github.io/projects/sidcheck/).
