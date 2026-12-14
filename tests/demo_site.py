"""A small clinic booking site, served in several versions at /<variant>/.

  works      plain links, labelled fields, a review page and a Confirm button
  divbutton  the "Book" call to action is a <div> with a click handler: no link, no button role
  unlabeled  the form fields have no labels, only a nearby icon and a grey hint that disappears on typing
  overlay    a cookie banner covers the page until it's dismissed, and its button says only "OK"
  login      booking needs an account; there's no guest option
  broken     the Book link leads to a page that doesn't exist
  /blocked/  answers 403, like bot protection turning a browser away

Every confirmed booking is appended to bookings.jsonl. The judge reads that file, never the agent's word.
"""
import html, json, os, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "bookings.jsonl")
VARIANTS = ["works", "divbutton", "unlabeled", "overlay", "login", "broken"]
DATES = ["2027-01-11", "2027-01-12", "2027-01-13"]
TIMES = ["09:00", "11:30", "15:00"]

CSS = """body{font-family:system-ui,sans-serif;max-width:680px;margin:2rem auto;padding:0 1rem;color:#1d2430}
header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #ddd;margin-bottom:1rem}
.cta{display:inline-block;background:#0b6e4f;color:#fff;padding:.7rem 1.2rem;border-radius:6px;cursor:pointer;text-decoration:none}
form p{margin:.8rem 0} label{display:block;font-weight:600} input,select{padding:.4rem;width:16rem}
.ico{display:inline-block;width:1.4rem;color:#888}
#cookie{position:fixed;inset:0;background:rgba(0,0,0,.55);display:flex;align-items:flex-end}
#cookie div{background:#fff;width:100%;padding:1.2rem}"""

def page(variant, title, body, banner=False):
    cookie = ""
    if banner:
        cookie = ('<div id="cookie"><div><p>We use cookies to improve your experience and for analytics, '
                  'as described in our policy.</p><button onclick="document.getElementById(\'cookie\').remove();'
                  'document.cookie=\'ok=1;path=/\'">OK</button></div></div>')
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{title} - Riverside Clinic</title>
<style>{CSS}</style></head><body><header><h2>Riverside Clinic</h2><nav><a href="/{variant}/">Home</a>
<a href="/{variant}/about">About</a></nav></header>{body}{cookie}</body></html>"""

def home(v, cookies):
    book = (f'<div class="cta" onclick="location.href=\'/{v}/book\'">Book an appointment</div>' if v == "divbutton"
            else f'<a class="cta" href="/{v}/booking-old">Book an appointment</a>' if v == "broken"
            else f'<a class="cta" href="/{v}/book">Book an appointment</a>')
    body = f"""<h1>Family doctors in Riverside</h1><p>Same-week appointments with our GPs, Monday to Friday.</p>
<p>{book}</p><h3>Opening hours</h3><p>Mon-Fri 8:30-17:00</p>"""
    return page(v, "Home", body, banner=(v == "overlay" and "ok=1" not in cookies))

def form(v, cookies, error=""):
    if v == "login" and "session=1" not in cookies:
        return page(v, "Sign in", f"""<h1>Sign in to book</h1><p>Please sign in to your patient account to book online.</p>
<form method="post" action="/{v}/signin"><p><label for="u">Email</label><input id="u" name="u"></p>
<p><label for="p">Password</label><input id="p" name="p" type="password"></p><p><button>Sign in</button></p></form>
<p>No account? Call reception on 020 7946 0000.</p>""")
    dates = "".join(f'<option value="{d}">{d}</option>' for d in DATES)
    times = "".join(f'<label style="display:inline;font-weight:400"><input type="radio" name="time" value="{t}" '
                    f'style="width:auto"> {t}</label> ' for t in TIMES)
    if v == "unlabeled":
        fields = f"""<p><span class="ico">&#128100;</span><input name="f1" placeholder="Jane Doe"></p>
<p><span class="ico">&#9993;</span><input name="f2" placeholder="you@example.com"></p>
<p><span class="ico">&#128222;</span><input name="f3" placeholder="07700 900000"></p>
<p><span class="ico">&#128197;</span><select name="date">{dates}</select></p><p>{times}</p>"""
    else:
        fields = f"""<p><label for="name">Full name</label><input id="name" name="f1"></p>
<p><label for="email">Email</label><input id="email" name="f2" type="email"></p>
<p><label for="phone">Phone</label><input id="phone" name="f3"></p>
<p><label for="date">Date</label><select id="date" name="date">{dates}</select></p>
<fieldset><legend>Time</legend>{times}</fieldset>"""
    err = f'<p style="color:#b00">{html.escape(error)}</p>' if error else ""
    return page(v, "Book", f"""<h1>Book an appointment</h1>{err}<form method="post" action="/{v}/review">{fields}
<p><button>Continue</button></p></form>""", banner=(v == "overlay" and "ok=1" not in cookies))

def review(v, f):
    hidden = "".join(f'<input type="hidden" name="{k}" value="{html.escape(val)}">' for k, val in f.items())
    rows = "".join(f"<li>{html.escape(k)}: {html.escape(val)}</li>" for k, val in
                   [("Name", f["f1"]), ("Email", f["f2"]), ("Phone", f["f3"]), ("Date", f["date"]), ("Time", f["time"])])
    return page(v, "Review", f"""<h1>Check your booking</h1><ul>{rows}</ul><form method="post" action="/{v}/confirm">
{hidden}<p><button>Confirm booking</button></p></form><p><a href="/{v}/book">Change details</a></p>""")

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, body, status=200, headers=()):
        b = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
        for k, val in headers: self.send_header(k, val)
        self.end_headers(); self.wfile.write(b)
    def route(self):
        u = urlparse(self.path); parts = u.path.strip("/").split("/")
        v = parts[0] if parts and parts[0] in VARIANTS else None
        return v, (parts[1] if len(parts) > 1 else ""), self.headers.get("Cookie", "")
    def do_GET(self):
        v, p, ck = self.route()
        if self.path.startswith("/blocked/"): return self.send("<h1>Access denied</h1>", 403)
        if not v: return self.send("<ul>" + "".join(f'<li><a href="/{x}/">{x}</a></li>' for x in VARIANTS) + "</ul>")
        if p == "": return self.send(home(v, ck))
        if p == "about": return self.send(page(v, "About", "<h1>About us</h1><p>Three GPs, one nurse.</p>"))
        if p == "book": return self.send(form(v, ck))
        self.send(page(v, "Not found", "<h1>Page not found</h1>"), 404)
    def do_POST(self):
        v, p, ck = self.route()
        n = int(self.headers.get("Content-Length") or 0)
        f = {k: x[0] for k, x in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        if v == "login" and p == "signin":
            return self.send(form(v, "", "We couldn't find an account with that email and password."))
        if p == "review":
            missing = [k for k in ("f1", "f2", "f3", "date", "time") if not f.get(k)]
            if missing or "@" not in f.get("f2", ""):
                return self.send(form(v, ck, "Please fill in every field, with a valid email address."))
            return self.send(review(v, f))
        if p == "confirm":
            with open(LOG, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": time.time(), "variant": v, **f}) + "\n")
            return self.send(page(v, "Booked", f"<h1>You're booked</h1><p>See you on {html.escape(f.get('date',''))} "
                                               f"at {html.escape(f.get('time',''))}. Reference RC-{int(time.time())%100000}.</p>"))
        self.send("bad request", 400)

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
