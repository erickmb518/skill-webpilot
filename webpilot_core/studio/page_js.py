# -*- coding: utf-8 -*-
"""
webpilot_core/studio/page_js.py - Scripts the studio runs inside the page (fixed code, never text from a routine).

They turn what the person points at into something a routine can replay: a CSS selector that matches only that
element, the list of interactive elements (numbered, for the Coach) and an extraction proposal for a point (table,
repeated block with a field, or plain text). The selectors avoid generated ids and classes (three or more digits).
"""

_HELPERS = r"""
const esc = (s) => CSS.escape(s);
const quote = (v) => '"' + String(v).replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"';
const unique = (sel) => { try { return document.querySelectorAll(sel).length === 1; } catch (e) { return false; } };
let NO_HREF = false;
const stable = (s) => s && !/\d{3,}/.test(s) && s.length <= 60;
const goodClasses = (el) => [...el.classList].filter((c) => /^[a-zA-Z][\w-]{1,40}$/.test(c) && stable(c)).slice(0, 2);
function cssPath(el) {
  if (!el || el.nodeType !== 1) return '';
  const tag = el.tagName.toLowerCase();
  if (stable(el.id) && unique('#' + esc(el.id))) return '#' + esc(el.id);
  for (const attr of ['data-testid', 'data-test', 'name', 'aria-label', 'placeholder', 'title']) {
    const v = el.getAttribute(attr);
    if (v && v.length <= 80) { const s = tag + '[' + attr + '=' + quote(v) + ']'; if (unique(s)) return s; }
  }
  if (tag === 'a' && !NO_HREF) {
    const h = el.getAttribute('href');
    if (h && h.length <= 120 && !h.startsWith('javascript')) { const s = 'a[href=' + quote(h) + ']'; if (unique(s)) return s; }
  }
  if (tag === 'input' && el.type) { const s = 'input[type=' + quote(el.type) + ']'; if (unique(s)) return s; }
  const parts = [];
  let cur = el;
  while (cur && cur.nodeType === 1 && cur !== document.documentElement) {
    if (stable(cur.id) && parts.length) { parts.unshift('#' + esc(cur.id)); const s = parts.join(' > '); if (unique(s)) return s; break; }
    let part = cur.tagName.toLowerCase();
    const cls = goodClasses(cur);
    if (cls.length) part += '.' + cls.map(esc).join('.');
    const parent = cur.parentElement;
    if (parent) {
      const sameTag = [...parent.children].filter((c) => c.tagName === cur.tagName);
      const sameSel = sameTag.filter((c) => cls.every((k) => c.classList.contains(k)));
      if (sameSel.length > 1) part += ':nth-of-type(' + (sameTag.indexOf(cur) + 1) + ')';
    }
    parts.unshift(part);
    const s = parts.join(' > ');
    if (unique(s)) return s;
    cur = parent;
  }
  return parts.join(' > ');
}
const textOf = (el) => ((el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('title') || '')
  .replace(/\s+/g, ' ').trim()).slice(0, 80);
const CLICKABLE = 'a,button,input,select,textarea,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[onclick]';
function kindOf(el) {
  const tag = el.tagName.toLowerCase();
  if (tag === 'select') return 'select';
  if (tag === 'textarea' || el.isContentEditable) return 'field';
  if (tag === 'input' && !['button', 'submit', 'reset', 'checkbox', 'radio', 'image', 'file'].includes(el.type)) return 'field';
  return 'click';
}
function describe(el) {
  const kind = kindOf(el);
  const info = {selector: cssPath(el), kind, tag: el.tagName.toLowerCase(), type: el.type || '', text: textOf(el),
                password: el.type === 'password'};
  if (kind === 'select') info.options = [...el.options].slice(0, 100).map((o) => ({value: o.value, label: o.text.trim()}));
  if (kind === 'field') { info.label = (el.labels && el.labels[0] ? textOf(el.labels[0]) : '') || el.placeholder || el.name || ''; }
  return info;
}
"""

ELEMENT_AT = "([x, y]) => {" + _HELPERS + r"""
  const hit = document.elementFromPoint(x, y);
  if (!hit) return null;
  return describe(hit.closest(CLICKABLE) || hit);
}"""

FOCUSED = "() => {" + _HELPERS + r"""
  const el = document.activeElement;
  return el && el !== document.body ? describe(el) : null;
}"""

INTERACTIVE = "([limit]) => {" + _HELPERS + r"""
  const out = [];
  for (const el of document.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,[role=button],[role=link],[role=tab]')) {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2 || getComputedStyle(el).visibility === 'hidden') continue;
    const info = describe(el);
    info.in_view = r.bottom > 0 && r.top < innerHeight;
    delete info.options;
    out.push(info);
    if (out.length >= limit) break;
  }
  return out;
}"""

PICK = "([x, y]) => {" + _HELPERS + r"""
  const el = document.elementFromPoint(x, y);
  if (!el) return null;
  const hint = [el.id, el.className, el.getAttribute('src'), el.getAttribute('alt'), el.getAttribute('name')].join(' ');
  if (['IMG', 'CANVAS'].includes(el.tagName) && /captcha/i.test(hint)) return {kind: 'captcha', selector: cssPath(el)};
  const table = el.closest('table');
  if (table) return {kind: 'table', selector: cssPath(table), rows: table.rows.length};
  const sig = (e) => e.tagName + '.' + goodClasses(e).sort().join('.');
  let cur = el, block = null;
  while (cur && cur.parentElement && cur !== document.body) {
    const p = cur.parentElement;
    if ([...p.children].filter((c) => sig(c) === sig(cur)).length >= 3) { block = cur; break; }
    cur = p;
  }
  if (block) {
    const cls = goodClasses(block);
    const own = block.tagName.toLowerCase() + (cls.length ? '.' + cls.map(esc).join('.') : '');
    const parentSel = cssPath(block.parentElement);
    const blockSel = parentSel ? parentSel + ' > ' + own : own;
    const chain = [];
    for (let e = el; e && e !== block; e = e.parentElement) {
      const c = goodClasses(e);
      chain.unshift(e.tagName.toLowerCase() + (c.length ? '.' + c.map(esc).join('.') : ''));
    }
    const link = el.closest('a') && block.contains(el.closest('a')) ? el.closest('a') : block.querySelector('a[href]');
    let linkSel = null;
    if (link) {
      const lc = [];
      for (let e = link; e && e !== block; e = e.parentElement) {
        const c = goodClasses(e);
        lc.unshift(e.tagName.toLowerCase() + (c.length ? '.' + c.map(esc).join('.') : ''));
      }
      linkSel = lc.join(' ');
    }
    return {kind: 'list', block: blockSel, field: chain.join(' '), image: el.tagName === 'IMG', link: linkSel,
            count: document.querySelectorAll(blockSel).length, text: textOf(el)};
  }
  return {kind: 'text', selector: cssPath(el), text: textOf(el)};
}"""

NEXT_AT = "([x, y]) => {" + _HELPERS + r"""
  NO_HREF = true;
  const hit = document.elementFromPoint(x, y);
  const el = hit && (hit.closest('a,button,[role=button],[role=link]') || hit);
  return el ? {selector: cssPath(el), text: textOf(el)} : null;
}"""

CAPTCHA_NEAR = "(field) => {" + _HELPERS + r"""
  const input = document.querySelector(field);
  if (!input) return null;
  const box = input.getBoundingClientRect();
  const hint = (e) => [e.id, e.className, e.getAttribute('src'), e.getAttribute('alt'), e.getAttribute('name')].join(' ');
  const shown = [...document.querySelectorAll('img, canvas')].filter((e) => {
    const r = e.getBoundingClientRect(); return r.width >= 20 && r.height >= 10;
  });
  const far = (e) => { const r = e.getBoundingClientRect();
    return Math.hypot(r.left + r.width / 2 - (box.left + box.width / 2), r.top + r.height / 2 - (box.top + box.height / 2)); };
  const named = shown.filter((e) => /captcha/i.test(hint(e))).sort((a, b) => far(a) - far(b));
  const form = input.closest('form');
  const near = shown.filter((e) => (!form || form.contains(e)) && far(e) < 250).sort((a, b) => far(a) - far(b));
  const found = named[0] || near[0];
  return found ? cssPath(found) : null;
}"""

HIGHLIGHT_ID = "__webpilot_highlight"
CLEAR_HIGHLIGHT = f"() => {{ const o = document.getElementById('{HIGHLIGHT_ID}'); if (o) o.remove(); }}"
HIGHLIGHT = "([selector, label]) => {" + f"""
  const old = document.getElementById('{HIGHLIGHT_ID}'); if (old) old.remove();
  let found = [];
  try {{ found = [...document.querySelectorAll(selector)].slice(0, 60); }} catch (e) {{ return 0; }}
  if (!found.length) return 0;
  const layer = document.createElement('div'); layer.id = '{HIGHLIGHT_ID}';
  layer.style.cssText = 'position:absolute;left:0;top:0;width:0;height:0;z-index:2147483647;pointer-events:none';
  found.forEach((el, i) => {{
    const r = el.getBoundingClientRect(); if (!r.width && !r.height) return;
    const box = document.createElement('div');
    box.style.cssText = `position:absolute;left:${{r.left + scrollX - 2}}px;top:${{r.top + scrollY - 2}}px;` +
      `width:${{r.width + 4}}px;height:${{r.height + 4}}px;outline:3px solid #f59e0b;background:rgba(245,158,11,.18);` +
      'border-radius:3px;transition:opacity .4s';
    if (i === 0) {{
      const tag = document.createElement('div'); tag.textContent = label;
      tag.style.cssText = 'position:absolute;left:0;top:-22px;background:#f59e0b;color:#1c1917;font:600 12px sans-serif;' +
        'padding:2px 6px;border-radius:3px;white-space:nowrap';
      box.appendChild(tag);
    }}
    layer.appendChild(box);
  }});
  document.body.appendChild(layer);
  found[0].scrollIntoView({{block: 'center', behavior: 'instant'}});
  setTimeout(() => {{ layer.style.opacity = '0'; layer.style.transition = 'opacity .6s'; }}, 3500);
  setTimeout(() => layer.remove(), 4200);
  return found.length;
}}"""
