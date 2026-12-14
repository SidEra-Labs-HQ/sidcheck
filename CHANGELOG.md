# Changelog

## 0.1.1

Fewer false alarms, found by checking a 100-site study by hand.

- Invisible CAPTCHAs (reCAPTCHA v3 badges, invisible widgets, CAPTCHAs bound to a submit button, and reCAPTCHA's
  hidden challenge frame) are reported as information, not blockers. Only a visible puzzle blocks.
- A page answering 404 or another error is a broken link, not bot protection. Only 401, 403, 407, 429 and 503 count as
  the site refusing SidCheck.
- A login form hidden in a closed dropdown isn't a sign-in wall, and a sign-in page reached by a "Log in" or
  "Register" link isn't in the way of a task.
- FAQ questions, accordion headings, and a fake "Book online" next to a real booking link are warnings, not blockers.
- The same page reached at both www and non-www addresses is read once.
- `sidcheck-study` splits sites it couldn't read by cause: gone, certificate, closed by robots.txt, refused, failed.

## 0.1.0

- `sidcheck <url>`: reads a site the way AI agents do and reports what would stop one: buttons that aren't buttons,
  fields without labels, unnamed buttons and links, links that go nowhere, pop-ups covering the page, sign-in walls,
  CAPTCHAs, bot protection, and robots.txt rules that turn AI assistants away. Text, HTML and JSON reports.
- `sidcheck-study`: scans a list of sites politely and writes a summary that names no sites.
