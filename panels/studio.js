// panels/studio.js - Script of the Studio panel (served by webpilot_core/studio/panel_routes.py).
(() => {
  const $ = (id) => document.getElementById(id);
  let token = "", data = {}, editable = false, mode = "navigate", info = null, version = -1, busy = false, frameBusy = false;
  let lastNotice = "", markingNext = false, steps = [], params = [], shownSteps = 0;
  let vw = 1366, vh = 900, seq = -1, lastBmp = null, unsent = 0, inflight = 0, awaiting = [], wheelSending = false;
  let inputs = Promise.resolve();
  const enqueue = (fn) => { inputs = inputs.then(fn).catch(() => {}); return inputs; };  // clicks and keys in order, none dropped
  let streamAbort = null, popup = null, typed = "", typeTimer = null, commitTimer = null;
  const isWindow = new URLSearchParams(location.search).get("janela") === "1" && !!window.opener;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const toParent = (msg) => { if (isWindow) window.opener.postMessage(msg, "*"); else if (parent !== window) parent.postMessage(msg, "*"); };
  if (isWindow) document.body.classList.add("window");

  window.addEventListener("message", (ev) => {
    const m = ev.data || {};
    if (m.type === "nexstudio:init") {
      token = m.token; data = m.data || {}; editable = !!m.editable;
      const item = data.artifact || data;
      $("startUrl").value = (item.start_url || "").includes("{{") ? "" : (item.start_url || "");
      $("replayRow").hidden = !(item.steps || []).length;
      $("saveBtn").hidden = !editable;
      resize(); refreshState();
    } else if (m.type === "nexstudio:token") {
      token = m.token;
      if (popup && !popup.closed) popup.postMessage({type: "studio:token", token, data, editable}, "*");
    } else if (m.type === "studio:hello" && popup && ev.source === popup) {
      popup.postMessage({type: "studio:token", token, data, editable}, "*");
    } else if (m.type === "studio:token" && isWindow) {
      const first = !token; token = m.token; data = m.data || {}; editable = !!m.editable;
      $("saveBtn").hidden = !editable; if (first) refreshState();
    } else if (m.type === "studio:save" && popup && ev.source === popup) {
      parent.postMessage({type: "nexstudio:save", changes: m.changes}, "*");
    }
  });
  if (isWindow) window.opener.postMessage({type: "studio:hello"}, "*");
  let lastHeight = 0;
  function resize() {  // the frame takes the height of what is shown: no scroll bar inside the panel
    if (isWindow || parent === window) return;
    const css = getComputedStyle(document.body);
    const height = Math.max(120, Math.min(2000, Math.ceil(document.body.offsetHeight + parseFloat(css.marginTop) + parseFloat(css.marginBottom))));
    if (Math.abs(height - lastHeight) < 2) return;
    lastHeight = height;
    parent.postMessage({type: "nexstudio:resize", height}, "*");
  }
  if (!isWindow && parent !== window) {
    document.documentElement.style.overflow = "hidden";
    new ResizeObserver(resize).observe(document.body);
  }
  const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  function say(text, ok = true) {  // the start screen has its own line: an error opening the studio must show there
    for (const id of ["msg", "startMsg"]) { $(id).className = "msg " + (ok ? "ok" : "err"); $(id).textContent = text || ""; }
    if (text) pulse($("msg"));  // the same message twice still shows that something happened
  }
  function pulse(el) { el.classList.remove("pulse"); void el.offsetWidth; el.classList.add("pulse"); }
  async function working(btn, fn) {  // the button shows it is busy, then a check mark when it worked
    btn.classList.add("working"); btn.disabled = true;
    const label = btn.textContent;
    try {
      await fn();
      btn.classList.add("done"); btn.textContent = "✓ " + label;
      setTimeout(() => { btn.classList.remove("done"); btn.textContent = label; }, 1400);
    } finally { btn.classList.remove("working"); btn.disabled = false; }
  }
  function fail(body) { say([body.what || body.message, body.why && "Por quê: " + body.why, body.fix && "Como corrigir: " + body.fix].filter(Boolean).join(" "), false); }

  function pick(obj, keys) { const out = {}; for (const k of keys) if (obj[k]) out[k] = obj[k]; return out; }
  async function api(path, body) {
    const res = await fetch("studio/" + path, {method: body === undefined ? "GET" : "POST", signal: AbortSignal.timeout(15000),
      headers: {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
      body: body === undefined ? undefined : JSON.stringify(body)});
    if (path === "frame") return res;
    const out = await res.json().catch(() => ({ok: false, message: "resposta inválida do estúdio"}));
    if (!res.ok || out.ok === false) { fail(out); throw out; }
    return out;
  }
  async function run(fn) {
    if (busy) return;
    busy = true;
    try { await fn(); }
    catch (e) { if (e instanceof Error) say("Algo falhou no painel: " + e.message + ". Recarregue a página e tente de novo.", false); }
    finally { busy = false; }  // errors of the studio API were already shown by fail()
  }
  function saySave(text, ok) { $("saveMsg").className = "msg " + (ok ? "ok" : "err"); $("saveMsg").textContent = text; }

  function show(open) {
    const away = !!(popup && !popup.closed);
    const was = $("live").hidden;
    $("start").hidden = open || away; $("live").hidden = !open || away; $("detached").hidden = !away;
    if (was !== $("live").hidden) { resize(); if (streamAbort) streamAbort.abort(); }
  }
  function apply(st) {
    if (!st.open) { show(false); return; }
    show(true);
    if (document.activeElement !== $("addr")) $("addr").value = st.url;
    if (st.viewport) { vw = st.viewport[0]; vh = st.viewport[1]; }
    if (st.version !== version) {
      version = st.version; steps = st.steps || []; params = st.params || [];
      renderSteps();
      if (st.notice && st.notice !== lastNotice) { lastNotice = st.notice; say(st.notice); }
    }
  }
  async function refreshState() { if (!token) return; try { apply(await api("state")); } catch (e) {} }
  function renderSteps() {
    $("stepsTitle").textContent = `Passos Gravados (${steps.length})`;
    const grew = steps.length > shownSteps; shownSteps = steps.length;
    $("steps").innerHTML = steps.map((s, i) => `<div class="step"><div class="t">${i + 1}. ${esc(s.title || s.action)}
      <small>${esc(s.selector || s.url || s.key || (s.fields || []).join(", ") || s.value || "")}</small></div>
      <button data-up="${i}" title="Subir">↑</button><button data-del="${i}" title="Remover">×</button></div>`).join("")
      || '<small style="color:var(--mu)">Clique na tela para gravar passos.</small>';
    const last = $("steps").lastElementChild;
    if (grew && last && last.classList.contains("step")) { last.classList.add("new"); last.scrollIntoView({block: "nearest"}); }
  }
  $("steps").onclick = (ev) => {
    const up = ev.target.dataset.up, del = ev.target.dataset.del;
    if (del !== undefined) run(async () => { await api("steps", {operation: "remove", index: +del}); await refreshState(); });
    if (up !== undefined && +up > 0) run(async () => { await api("steps", {operation: "move", index: +up, to: +up - 1}); await refreshState(); });
  };

  let pageY = 0, pageH = 0, pageUrl = "", map = null, mapBusy = false, mapAt = 0;
  let inflightAt = 0, edge = {top: "#fff", bottom: "#fff"};
  function shift() {  // a guess that is not confirmed soon is dropped: the real frame always wins
    const now = performance.now();
    awaiting = awaiting.filter((a) => now - a.t < 900);
    const flying = inflight && now - inflightAt < 1500 ? inflight : 0;
    return unsent + flying + awaiting.reduce((sum, a) => sum + a.amount, 0);
  }
  function mapCovers(y) { return !!map && map.url === pageUrl && map.h >= y + vh - 4; }
  function target() {  // where the page will be once the scrolls arrive, never past its top or bottom
    const max = Math.max(0, (pageH || vh) - vh);
    let y = Math.min(max, Math.max(0, pageY + shift()));
    if (!mapCovers(y)) y = Math.min(pageY + vh * 0.5, Math.max(pageY - vh * 0.5, y));  // keep half of the real frame in view
    return Math.round(y);
  }
  function paint() {
    if (!lastBmp) return;
    const c = $("screen"), ctx = c.getContext("2d");
    if (c.width !== lastBmp.width || c.height !== lastBmp.height) { c.width = lastBmp.width; c.height = lastBmp.height; }
    const k = c.width / vw, y = target();
    if (y === pageY) { ctx.drawImage(lastBmp, 0, 0); return; }
    ctx.fillStyle = y > pageY ? edge.bottom : edge.top; ctx.fillRect(0, 0, c.width, c.height);
    if (mapCovers(y)) {  // the part the scroll reveals, from the small picture of the whole page
      const mk = map.bmp.width / map.w;
      ctx.drawImage(map.bmp, 0, y * mk, map.bmp.width, vh * mk, 0, 0, c.width, c.height);
    }
    ctx.drawImage(lastBmp, 0, Math.round((pageY - y) * k));
  }
  function edges(bmp) {  // page colour at the top and bottom of the frame, for the area a guess reveals without the map
    try {
      const probe = new OffscreenCanvas(1, 2), ctx = probe.getContext("2d");
      ctx.drawImage(bmp, 0, 0, bmp.width, 2, 0, 0, 1, 1);
      ctx.drawImage(bmp, 0, bmp.height - 2, bmp.width, 2, 0, 1, 1, 1);
      const d = ctx.getImageData(0, 0, 1, 2).data;
      return {top: `rgb(${d[0]},${d[1]},${d[2]})`, bottom: `rgb(${d[4]},${d[5]},${d[6]})`};
    } catch (e) { return {top: "#fff", bottom: "#fff"}; }
  }
  async function draw(bytes, number, meta) {
    try {
      const bmp = await createImageBitmap(new Blob([bytes], {type: "image/jpeg"}));
      if (lastBmp) lastBmp.close();
      lastBmp = bmp; pageY = meta.y || 0; pageH = meta.h || pageH; edge = edges(bmp);
      if (meta.vw) { vw = meta.vw; vh = meta.vh; }
      if (meta.url && meta.url !== pageUrl) { pageUrl = meta.url; awaiting = []; }
      awaiting = awaiting.filter((a) => number <= a.seq); paint(); loadMap();
    } catch (e) {}
  }
  async function loadMap() {
    const stale = !map || map.url !== pageUrl || Math.abs(map.h - Math.min(pageH, 12000)) > 150;
    if (!stale || mapBusy || !pageUrl || performance.now() - mapAt < 2000) return;
    mapBusy = true; mapAt = performance.now();
    try {
      await sleep(400);  // let the page settle after loading
      const res = await fetch("studio/map", {headers: {"Authorization": "Bearer " + token}, signal: AbortSignal.timeout(10000)});
      if (res.ok) {
        const buf = new Uint8Array(await res.arrayBuffer());
        const n = ((buf[0] << 24) | (buf[1] << 16) | (buf[2] << 8) | buf[3]) >>> 0;
        const meta = JSON.parse(new TextDecoder().decode(buf.slice(4, 4 + n)));
        const bmp = await createImageBitmap(new Blob([buf.slice(4 + n)], {type: "image/jpeg"}));
        if (map) map.bmp.close();
        map = {bmp, h: meta.h, w: meta.w, url: meta.url};
      }
    } catch (e) {}
    mapBusy = false;
  }
  async function streamLoop() {
    for (;;) {
      if ($("live").hidden || !token || document.hidden) { await sleep(300); continue; }
      try {
        streamAbort = new AbortController();
        const res = await fetch("studio/live?after=" + seq, {headers: {"Authorization": "Bearer " + token},
          signal: AbortSignal.any([streamAbort.signal, AbortSignal.timeout(25000)])});  // a stalled request never freezes the screen
        if (res.status === 422) { seq = -1; show(false); await sleep(1000); continue; }
        if (!res.ok) throw new Error("sem tela");
        const buf = new Uint8Array(await res.arrayBuffer());
        let number = 0; for (let i = 0; i < 8; i++) number = number * 256 + buf[i];
        const n = ((buf[8] << 24) | (buf[9] << 16) | (buf[10] << 8) | buf[11]) >>> 0;
        const meta = JSON.parse(new TextDecoder().decode(buf.slice(12, 12 + n)));
        if (number !== seq && buf.length > 12 + n) { seq = number; await draw(buf.slice(12 + n), number, meta); }
      } catch (e) {
        if (e && e.name === "AbortError") { seq = -1; continue; }
        if (e && e.name === "TimeoutError") continue;
        await sleep(700);
      }
    }
  }
  setInterval(() => { if (awaiting.length) paint(); }, 250);
  window.studioView = () => ({pageY, pageH, vw, vh, pageUrl, map: map && {h: map.h, url: map.url}, seq});  // for tests
  setInterval(refreshState, 2500);

  function point(ev) {
    const c = $("screen");
    return {x: Math.round(ev.offsetX * vw / c.clientWidth), y: Math.round(ev.offsetY * vh / c.clientHeight)};
  }
  function ripple(ev) {
    const r = document.createElement("div"); r.className = "ripple";
    r.style.left = ev.offsetX + "px"; r.style.top = ev.offsetY + "px";
    $("screen").parentElement.appendChild(r); setTimeout(() => r.remove(), 500);
  }
  $("screen").addEventListener("click", (ev) => {
    $("screen").focus(); ripple(ev);
    commitTyping();
    if (mode === "navigate" && !markingNext) {
      const p = point(ev), record = $("record").checked;
      enqueue(async () => {
        const out = await api("act", {action: "click_at", ...p, record});
        say(out.message);
        if (out.info && out.info.kind !== "click") openField(out.info); else $("fieldCard").hidden = true;
        refreshState();
      });
      return;
    }
    clickTools(ev);
  });
  const clickTools = (ev) => run(async () => {
    const p = point(ev);
    if (markingNext) {
      markingNext = false; document.body.classList.remove("mode-next");
      const found = await api("next", p);
      const step = readStep(); step.next_selector = found.selector; step.max_pages = step.max_pages || 5;
      $("extractStep").value = JSON.stringify(step, null, 2); pulse($("extractStep"));
      say(found.message + " Anotado no passo (next_selector); a troca de página só acontece quando a rotina roda. Teste e adicione."); return;
    }
    if (mode === "extract") {
      const out = await api("pick", p);
      $("extractCard").hidden = false; $("extractStep").value = JSON.stringify(out.step, null, 2);
      renderPreview(out); say(out.message); return;
    }
  });
  function sendWheel() {
    if (wheelSending || !unsent) return;
    wheelSending = true;
    enqueue(async () => {
      const amount = Math.round(unsent); unsent = 0; inflight = amount; inflightAt = performance.now();
      try {
        const out = await api("act", {action: "scroll", amount, record: $("record").checked});
        if (!(seq > out.seq)) awaiting.push({amount, seq: out.seq, t: performance.now()});  // else the frame already shows it
      } catch (e) {}
      inflight = 0; wheelSending = false; paint(); sendWheel();
    });
  }
  $("screen").addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const before = target();
    unsent += ev.deltaMode === 1 ? ev.deltaY * 40 : ev.deltaY;
    const room = target() - before, asked = (ev.deltaMode === 1 ? ev.deltaY * 40 : ev.deltaY);
    if (room !== asked) unsent -= asked - room;  // at the top or bottom: do not ask the page to go further
    paint(); sendWheel();
  }, {passive: false});
  const SPECIAL = ["Enter", "Tab", "Backspace", "Delete", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"];
  const EDITING = ["Backspace", "Delete", "ArrowLeft", "ArrowRight", "Home", "End"];
  let dirty = false;  // typed into the focused field since it was last recorded
  function flushTyping() {
    clearTimeout(typeTimer); typeTimer = null;
    if (!typed) return;
    const text = typed; typed = "";
    enqueue(() => api("act", {action: "type", text, record: false}));
  }
  function commitTyping() {  // record the field typed into, before anything that may leave it
    clearTimeout(commitTimer); flushTyping();
    if (dirty && $("record").checked) enqueue(() => api("act", {action: "commit_typing", record: true}).then(refreshState));
    dirty = false;
  }
  function mirror(key, printable) {  // what is typed on the screen also shows in the selected field's card
    if (!info || info.kind === "select" || $("fieldCard").hidden) return;
    const box = $("fieldValue");
    if (printable) box.value += key; else if (key === "Backspace") box.value = box.value.slice(0, -1);
    else if (key === "Delete") box.value = "";
  }
  $("screen").addEventListener("keydown", (ev) => {
    if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const printable = ev.key.length === 1;
    if (!printable && !SPECIAL.includes(ev.key)) return;
    ev.preventDefault();
    if (printable || EDITING.includes(ev.key)) {
      dirty = true; clearTimeout(commitTimer);
      mirror(ev.key, printable);
      if (printable) { typed += ev.key; if (!typeTimer) typeTimer = setTimeout(flushTyping, 120); }
      else { flushTyping(); enqueue(() => api("act", {action: "press", key: ev.key, record: false})); }
      commitTimer = setTimeout(commitTyping, 900);
      return;
    }
    commitTyping();
    const record = ev.key === "Enter" && $("record").checked;
    enqueue(() => api("act", {action: "press", key: ev.key, record}).then(() => { if (record) refreshState(); }));
  });

  document.addEventListener("paste", (ev) => {  // Ctrl+V on the screen types the copied text in the page field
    if (document.activeElement !== $("screen")) return;
    const text = (ev.clipboardData && ev.clipboardData.getData("text/plain") || "").replace(/\r?\n/g, " ");
    if (!text) return;
    ev.preventDefault();
    dirty = true; clearTimeout(commitTimer);
    if (info && info.kind !== "select" && !$("fieldCard").hidden) $("fieldValue").value += text;
    typed += text; if (!typeTimer) typeTimer = setTimeout(flushTyping, 120);
    commitTimer = setTimeout(commitTyping, 900);
  });

  function openField(f) {
    info = f; $("fieldCard").hidden = false;
    $("fieldLabel").textContent = (f.kind === "select" ? "Lista: " : "Campo: ") + (f.label || f.text || f.selector);
    $("fieldValue").hidden = f.kind === "select"; $("optionRow").hidden = f.kind !== "select";
    $("fieldValue").type = f.password ? "password" : "text"; $("fieldValue").value = "";
    const isCaptcha = f.kind !== "select" && /captcha/i.test(`${f.selector} ${f.label || ""}`);
    $("fieldFrom").value = isCaptcha ? "captcha" : f.password ? "param" : "typed"; showFrom();
    if (f.kind === "select") $("optionValue").innerHTML = (f.options || []).map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("");
    $("screen").focus();  // type on the screen, or use this card to record as key or parameter
  }
  function knownParams() {  // the routine's input parameters plus the ones created in this studio
    const declared = ((data.artifact || data).params || []).map((p) => p.name);
    return [...new Set([...declared, ...params])].filter(Boolean);
  }
  function fillParams() {
    const names = knownParams(), keep = $("paramName").value;
    $("paramName").innerHTML = names.map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("") +
      '<option value="__new__">Novo Parâmetro…</option>';
    $("paramName").value = names.includes(keep) ? keep : (names[0] || "__new__");
    showNew();
  }
  function showNew() { $("paramNewRow").hidden = $("paramRow").hidden || $("paramName").value !== "__new__"; }
  $("paramName").onchange = showNew;
  function showFrom() {  // Captcha: the plugin reads the image next to the field, nothing to type here
    const from = $("fieldFrom").value;
    $("paramRow").hidden = from !== "param";
    if (from === "param") fillParams(); else showNew();
    $("fieldValue").placeholder = from === "param" ? "Vazio: digita o exemplo do parâmetro" : "";
    if (info && info.kind !== "select") $("fieldValue").hidden = from === "captcha";
  }
  $("fieldFrom").onchange = showFrom;
  const chosenParam = () => $("paramName").value === "__new__" ? $("paramNew").value.trim() : $("paramName").value;
  async function fill(enter) {
    if (!info) return;
    const select = info.kind === "select";
    const out = await api("act", {action: select ? "select" : "fill", selector: info.selector, record: $("record").checked,
      value: select ? $("optionValue").value : $("fieldValue").value, value_from: $("fieldFrom").value, param: chosenParam()});
    $("fieldValue").value = "";
    if (enter) await api("act", {action: "press", key: "Enter", selector: info.selector, record: $("record").checked});
    say(out.message); $("fieldCard").hidden = true; info = null; await refreshState();
  }
  $("fillBtn").onclick = () => run(() => fill(false));
  $("fillEnterBtn").onclick = () => run(() => fill(true));
  $("fieldValue").addEventListener("keydown", (ev) => { if (ev.key === "Enter") run(() => fill(true)); });

  function readStep() { try { return JSON.parse($("extractStep").value); } catch (e) { say("O passo de extração não é um JSON válido.", false); throw e; } }
  function renderPreview(out) {
    const rows = Array.isArray(out.preview) ? out.preview : [{valor: out.preview}];
    const cols = [...new Set(rows.flatMap((r) => typeof r === "object" && r ? Object.keys(r) : ["valor"]))];
    $("preview").innerHTML = `<small style="color:var(--mu)">${out.count} resultado(s) nesta página</small><table><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>` +
      rows.map((r) => `<tr>${cols.map((c) => `<td title="${esc(r && r[c])}">${esc(r && typeof r === "object" ? r[c] : r)}</td>`).join("")}</tr>`).join("") + "</table>";
  }
  $("testBtn").onclick = () => run(() => working($("testBtn"), async () => {
    const out = await api("extract", {step: readStep()}); renderPreview(out); pulse($("preview"));
    say(out.message + " Os itens lidos ficam marcados na tela por alguns segundos.");
  }));
  $("addBtn").onclick = () => run(() => working($("addBtn"), async () => {
    const out = await api("extract", {step: readStep(), add: true}); renderPreview(out); pulse($("preview"));
    say(out.message + " Veja o passo novo em Passos Gravados."); await refreshState();
  }));
  $("nextBtn").onclick = () => {  // toggles: clicking again gives up marking
    markingNext = !markingNext; document.body.classList.toggle("mode-next", markingNext);
    say(markingNext ? "Agora clique, na tela, no botão de próxima página da lista." : "Marcar Próxima cancelado.");
  };

  document.querySelectorAll(".seg button").forEach((b) => b.onclick = () => {
    mode = b.dataset.mode; document.querySelectorAll(".seg button").forEach((x) => x.setAttribute("aria-pressed", x === b));
    document.body.classList.toggle("mode-extract", mode === "extract"); $("extractCard").hidden = mode !== "extract";
    say(mode === "extract" ? "Clique no dado que quer extrair: uma tabela, um item de lista ou um texto." : "");
  });
  $("openBtn").onclick = () => run(async () => {
    const item = data.artifact || data;
    say("Abrindo o navegador…");
    const out = await api("open", {start_url: $("startUrl").value.trim(), steps: $("replay").checked ? item.steps : null,
      params: (item.params || []).map((p) => ({name: p.name, example: p.example || ""})), replay: $("replay").checked && !$("replayRow").hidden,
      ai_model: (item.options || {}).ai_model || "", options: pick(item.options || {}, ["captcha_service", "captcha_webhook", "proxy_url"])});
    version = -1; if (streamAbort) streamAbort.abort(); apply(out); say(out.replay ? out.replay.message : "Estúdio aberto.");
  });
  $("goBtn").onclick = () => run(async () => { const out = await api("act", {action: "goto", url: $("addr").value.trim(), record: $("record").checked}); say(out.message); await refreshState(); });
  $("addr").addEventListener("keydown", (ev) => { if (ev.key === "Enter") $("goBtn").click(); });
  $("backBtn").onclick = () => run(async () => { say((await api("act", {action: "back", record: false})).message); });
  $("enterBtn").onclick = () => run(async () => { say((await api("act", {action: "press", key: "Enter", record: $("record").checked})).message); await refreshState(); });
  $("clearBtn").onclick = () => run(async () => { await api("steps", {operation: "clear"}); await refreshState(); });
  $("closeBtn").onclick = () => run(async () => { await api("close", {}); show(false); say(""); });
  $("saveBtn").onclick = () => run(async () => {
    saySave("", true);
    let st;
    try { st = await api("steps", {operation: "list"}); }
    catch (e) { saySave("Não deu para ler os passos: " + (e.what || e.message || "erro do estúdio") + ".", false); throw e; }
    if (!st.steps.length) { saySave("Nenhum passo gravado para enviar.", false); return; }
    const item = data.artifact || data;
    const known = new Set((item.params || []).map((p) => p.name));
    const merged = [...(item.params || []), ...st.routine.params.filter((p) => !known.has(p.name))];
    const changes = {steps: st.steps, engine: "browser", params: merged};
    if (st.routine.start_url && !(item.start_url || "").includes("{{")) changes.start_url = st.routine.start_url;
    toParent(isWindow ? {type: "studio:save", changes} : {type: "nexstudio:save", changes});
    say(`${st.steps.length} passo(s) enviados ao editor.`);
    saySave(`${st.steps.length} passo(s) enviados ao editor da rotina.`, true);
  });
  $("fullBtn").onclick = () => {
    const on = document.body.classList.toggle("full");
    $("fullBtn").textContent = on ? "Sair da Tela Cheia" : "Tela Cheia"; $("stepsBtn").hidden = !on; resize();
  };
  $("stepsBtn").onclick = () => document.body.classList.toggle("steps-open");
  $("popBtn").hidden = isWindow;
  $("popBtn").onclick = () => {
    popup = window.open(location.href.split("?")[0] + "?janela=1", "webpilot_estudio", "popup=yes,width=1440,height=940,resizable=yes");
    if (!popup) {
      say("Esta tela não permite abrir outra janela; usei a Tela Cheia no lugar.", false);
      if (!document.body.classList.contains("full")) $("fullBtn").click();
      return;
    }
    show(true);
    const watch = setInterval(() => { if (!popup || popup.closed) { clearInterval(watch); popup = null; refreshState(); show(true); } }, 1000);
  };
  $("focusPopBtn").onclick = () => popup && popup.focus();
  $("reattachBtn").onclick = () => { if (popup) popup.close(); popup = null; refreshState(); };
  streamLoop();
})();
