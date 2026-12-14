// Runs inside the page. Returns what an accessibility-tree agent sees, and what would stop it.
() => {
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const short = (s, n = 60) => { s = clean(s); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
  const visible = e => {
    if (e.checkVisibility && !e.checkVisibility({ contentVisibilityAuto: true, opacityProperty: true, visibilityProperty: true })) return false;
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && s.opacity !== '0';
  };
  const ACTION = /\b(book(ing)?|appointments?|reserv(e|ation|ations)|schedul(e|ing)|buy|order|add to (cart|bag|basket)|checkout|check out|cart|basket|contact|enquir(e|y|ies)|inquir(e|y|ies)|quote|sign ?up|register|subscribe|donate|apply|get started|request)\b/i;

  // The accessible name, roughly as browsers compute it.
  const nameOf = e => {
    if (e.getAttribute('aria-label')) return clean(e.getAttribute('aria-label'));
    const lb = e.getAttribute('aria-labelledby');
    if (lb) return clean(lb.split(/\s+/).map(i => document.getElementById(i)?.innerText || '').join(' '));
    if (e.id) { const l = document.querySelector(`label[for="${CSS.escape(e.id)}"]`); if (l) return clean(l.innerText); }
    const wrap = e.closest('label'); if (wrap) return clean(wrap.innerText);
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.tagName)) {
      if (['submit', 'button', 'reset'].includes(e.type)) return clean(e.value);
      return clean(e.getAttribute('placeholder') || e.title || '');
    }
    const img = e.querySelector('img[alt]');
    return clean(e.innerText || e.textContent || e.title || (img && img.alt) || e.getAttribute('alt') || '');
  };
  const roleOf = e => e.getAttribute('role') || ({ A: 'link', BUTTON: 'button', SELECT: 'combobox', TEXTAREA: 'textbox' }[e.tagName])
    || (e.tagName === 'INPUT' ? ({ radio: 'radio', checkbox: 'checkbox', submit: 'button', button: 'button', reset: 'button', image: 'button' }[e.type] || 'textbox') : e.tagName.toLowerCase());

  const INTERACTIVE = 'a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=link],[role=checkbox],[role=radio],' +
                      '[role=tab],[role=menuitem],[role=combobox],[role=option],[role=switch],[contenteditable=true],summary';
  const elements = [];
  for (const e of document.querySelectorAll(INTERACTIVE)) {
    if (!visible(e)) continue;
    elements.push({ role: roleOf(e), name: short(nameOf(e), 80), href: e.tagName === 'A' ? e.href : null });
  }

  const findings = [];
  const add = (id, severity, element, detail) => findings.push({ id, severity, element: short(element, 80), detail });
  const describe = e => {
    const t = short(e.innerText || e.getAttribute('aria-label') || e.title || '', 40);
    return `<${e.tagName.toLowerCase()}${e.id ? ' id="' + e.id + '"' : ''}${e.className && typeof e.className === 'string' ? ' class="' + short(e.className, 30) + '"' : ''}>${t ? ' "' + t + '"' : ''}`;
  };

  // 1. Things that look clickable but aren't links or buttons.
  const SEMANTIC = 'a[href],button,input,select,textarea,label,summary,[role],[tabindex]';
  // Words of the real, named links and buttons: a fake "Book online" doesn't block when a real "Book an appointment" link is there.
  const realActions = [...document.querySelectorAll('a[href],button,[role=button],[role=link],input[type=submit]')]
    .filter(visible).map(nameOf).filter(n => ACTION.test(n)).map(n => n.match(ACTION)[1].toLowerCase().slice(0, 4));
  // A heading that opens a section below it (accordion or FAQ) rather than an action.
  const opensSection = e => /faq|accordion|toggle|collaps|expand/i.test(String(e.className) + ' ' + String(e.parentElement && e.parentElement.className)) ||
                            !!(e.nextElementSibling && !visible(e.nextElementSibling) && clean(e.nextElementSibling.textContent));
  for (const e of document.querySelectorAll('body *')) {
    if (!visible(e) || e.matches(SEMANTIC) || e.closest(SEMANTIC)) continue;
    const s = getComputedStyle(e);
    const looksClickable = e.hasAttribute('onclick') || (s.cursor === 'pointer' && !(e.parentElement && getComputedStyle(e.parentElement).cursor === 'pointer'));
    if (!looksClickable || !clean(e.innerText) || e.querySelector(SEMANTIC)) continue;
    const text = clean(e.innerText);
    const cta = ACTION.test(text) && text.length <= 40 && !text.includes('?') && !/^(how|what|when|where|why|can|do|does|is|are)\b/i.test(text);
    const section = opensSection(e);
    const covered = cta && realActions.includes(text.match(ACTION)[1].toLowerCase().slice(0, 4));
    add('not-a-button', cta && !section && !covered ? 'blocker' : 'warning', describe(e),
        section ? `"${short(text, 40)}" opens a section, but it's a <${e.tagName.toLowerCase()}>, not a button. Agents that read the page structure can't open it, so what's inside stays hidden from them. Use <button aria-expanded> or <details>.`
                : `"${short(text, 40)}" looks clickable but it's a <${e.tagName.toLowerCase()}>, not a link or button. Agents that read the page structure can't find or press it. Use <a href> or <button>.`);
  }

  // 2. Form fields with no label.
  for (const e of document.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset]):not([type=image]),select,textarea')) {
    if (!visible(e)) continue;
    const labelled = e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.closest('label') ||
                     (e.id && document.querySelector(`label[for="${CSS.escape(e.id)}"]`)) || e.title;
    if (labelled) continue;
    if ((e.type === 'radio' || e.type === 'checkbox')) continue; // usually labelled by the text beside them; checked below by name
    const hint = e.getAttribute('placeholder');
    add('no-label', 'warning', `<${e.tagName.toLowerCase()} name="${e.name || ''}">`,
        hint ? `This field has only a hint ("${short(hint, 30)}") and no label, and the hint disappears once typing starts. Agents guess what to enter. Add a <label>.`
             : `This field has no label at all. Agents can't tell what to enter. Add a <label>.`);
  }

  // 3. Buttons and links with no name (icon-only).
  for (const e of document.querySelectorAll('a[href],button,[role=button]')) {
    if (!visible(e) || nameOf(e)) continue;
    add('no-name', 'warning', describe(e) + (e.href ? ' → ' + short(e.getAttribute('href'), 40) : ''),
        `This ${roleOf(e)} has no text or label, only an icon or image. Agents (and screen readers) see an unnamed ${roleOf(e)}. Add aria-label or visible text.`);
  }

  // 4. Links that go nowhere without JavaScript tricks.
  for (const e of document.querySelectorAll('a')) {
    if (!visible(e)) continue;
    const h = (e.getAttribute('href') || '').trim();
    if (h && h !== '#' && !h.toLowerCase().startsWith('javascript:')) continue;
    if (e.getAttribute('role') === 'button') continue;
    const t = clean(e.innerText);
    if (!t) continue;
    add('fake-link', ACTION.test(t) ? 'warning' : 'info', describe(e),
        `"${short(t, 40)}" is a link with no real address (href="${h || 'missing'}"). Agents can't open it in a new step or tell where it goes. Give it a real URL, or make it a <button>.`);
  }

  // 5. Something covering the page when it loads (cookie banners, pop-ups).
  const area = innerWidth * innerHeight;
  const seen = new Set();
  for (const [x, y] of [[innerWidth / 2, innerHeight / 2], [innerWidth / 4, innerHeight / 3], [innerWidth * 0.75, innerHeight * 0.66]]) {
    let el = document.elementFromPoint(x, y);
    while (el && el !== document.body && el !== document.documentElement) {
      const s = getComputedStyle(el), r = el.getBoundingClientRect();
      if ((s.position === 'fixed' || s.position === 'sticky') && r.width * r.height > area * 0.4 && !seen.has(el)) {
        seen.add(el);
        const buttons = [...el.querySelectorAll('button,a,[role=button]')].map(b => short(nameOf(b), 25)).filter(Boolean);
        const vague = buttons.length && buttons.every(b => /^(ok|okay|got it|close|x|×|yes|continue|i agree|agree)$/i.test(b));
        const pct = Math.round(100 * r.width * r.height / area);
        add('overlay', vague && pct >= 90 ? 'blocker' : 'warning', describe(el),
            `A layer covers ${pct}% of the page when it opens ("${short(el.innerText, 50)}"). ` +
            `Agents can click "through" it and fail without knowing why.` +
            (vague ? ` Its button${buttons.length > 1 ? 's say' : ' says'} only "${buttons.join('", "')}", which doesn't say what it does.` : '') +
            ` Prefer a banner that doesn't cover the page, with clearly named buttons.`);
        break;
      }
      el = el.parentElement;
    }
  }

  // 6. CAPTCHAs. Invisible ones (reCAPTCHA v3 badges, "invisible" widgets) never show a puzzle, so they aren't blockers.
  const captchas = [...document.querySelectorAll('iframe[src*="recaptcha"],iframe[src*="hcaptcha"],iframe[src*="challenges.cloudflare.com"],' +
                                                 '.g-recaptcha,.h-captcha,.cf-turnstile,[data-sitekey]')]
    .filter(c => !/recaptcha\/[^?]*bframe/.test(c.src || ''));   // reCAPTCHA's hidden challenge frame, loaded even when no puzzle shows
  if (captchas.length) {
    // A CAPTCHA bound to a button (class="g-recaptcha" on the submit button) is the invisible kind.
    const invisible = c => /size[=-]invisible/.test(c.src || '') || !!c.closest('.grecaptcha-badge') || c.matches('button,input[type=submit],input[type=button]') ||
                           (c.getAttribute('data-size') || '') === 'invisible' || /invisible/i.test(String(c.className)) ||
                           !!(c.parentElement && /invisible/i.test(String(c.parentElement.className)));
    const shown = captchas.filter(c => !invisible(c));
    const puzzle = shown.find(c => !/turnstile|challenges\.cloudflare/i.test((c.src || '') + ' ' + String(c.className)));
    if (puzzle) add('captcha', 'blocker', describe(puzzle),
        `This page shows a CAPTCHA. AI agents can't (and shouldn't) solve CAPTCHAs, so anything behind it is closed to them. Consider an invisible check instead, or none on booking and contact forms.`);
    else if (shown.length) add('captcha', 'warning', describe(shown[0]),
        `This page uses Cloudflare Turnstile. It usually passes without a puzzle, but it can stop automated browsers, including AI agents.`);
    else add('captcha', 'info', describe(captchas[0]),
        `This page uses an invisible CAPTCHA. It shows no puzzle, so agents usually get through, though some may be scored as bots.`);
  }

  // 7. Sign-in walls.
  // Only a password field people can see: a closed login dropdown in the header isn't a wall.
  if ([...document.querySelectorAll('input[type=password]')].some(visible)) {
    const guest = [...document.querySelectorAll('a,button')].some(b => /guest|without (an )?account|continue as|no account/i.test(clean(b.innerText)));
    add('sign-in', guest ? 'info' : 'warning', location.pathname,
        guest ? `This page asks for a password, but offers a guest option. Good: agents acting for new customers can use it.`
              : `This page asks for a password and offers no guest option. Agents acting for a new customer stop here. Offer guest booking or checkout.`);
  }

  const actions = elements.filter(e => ACTION.test(e.name)).map(e => e.name);
  return { url: location.href, title: document.title, elements, findings, actions,
           text: clean(document.body ? document.body.innerText : '').slice(0, 1500) };
}
