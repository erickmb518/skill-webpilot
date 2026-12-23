// dev/console.js - Page of the local console: saved routines (select, name, input parameters, webhook, run, edit,
// activate, delete), the extracted data and the whole answer. The code of a routine never comes to this page.
const $ = (id) => document.getElementById(id);
const FIELDS = ["AI_PROVIDER", "aiModel", "AI_KEY", "capService", "capOne", "capTwo", "WEB_PROXY", "WEB_PROXY_PASSWORD"];
let routine = null, timer = null, saveTimer = null, current = null, chatHistory = [], panelReady = false;

const esc = (v) => String(v ?? "").replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
function captchaKey() {  // one line, as in Minha Chave of nexStudio: service:credential
  const s = $("capService").value, one = $("capOne").value.trim(), two = $("capTwo").value;
  if (!s || s === "ia") return s;
  if (s === "webhook") return `webhook:${one}${two ? "|" + two : ""}`;
  return s === "deathbycaptcha" ? `deathbycaptcha:${one}:${two}` : `${s}:${one}`;
}
const secrets = () => {
  const model = $("aiModel").value.trim();
  return {AI_PROVIDER: $("AI_PROVIDER").value + (model ? ":" + model : ""), AI_KEY: $("AI_KEY").value,
          CAPTCHA: captchaKey(), WEB_PROXY: $("WEB_PROXY").value, WEB_PROXY_PASSWORD: $("WEB_PROXY_PASSWORD").value};
};
async function call(method, url, body) {
  const res = await fetch(url, {method, headers: {"Content-Type": "application/json"}, body: body === undefined ? undefined : JSON.stringify(body)});
  const out = await res.json().catch(() => ({}));
  if (!res.ok) { showError(out); throw out; }
  return out;
}
function showError(err) {
  $("errorbox").innerHTML = err ? `<div class="error">${esc(err.what || err.message || "Algo falhou.")}<br>
    ${err.why ? "Por quê: " + esc(err.why) + "<br>" : ""}${err.fix ? "Como corrigir: " + esc(err.fix) : ""}</div>` : "";
}
const sendPanelKeys = () => call("POST", "api/panel-keys", {secrets: secrets()});
FIELDS.forEach((k) => $(k).addEventListener("change", sendPanelKeys));

// ---- routines ----
async function loadList(select) {
  const items = await call("GET", "api/routines");
  $("routine").innerHTML = items.length
    ? items.map((i) => `<option value="${i.id}">${esc(i.name)}${i.active ? "" : " (desativada)"}</option>`).join("")
    : '<option value="">Nenhuma rotina: crie uma</option>';
  const id = select || (routine && routine.id) || (items[0] && items[0].id);
  if (id && items.some((i) => i.id === id)) { $("routine").value = id; await open(id); } else { routine = null; render(); }
}
async function open(id) { routine = await call("GET", `api/routines/${id}`); showError(null); render(); if (panelReady) panelInit(); }
function render() {
  $("detail").hidden = !routine;
  if (!routine) return;
  $("name").value = routine.name;
  $("state").textContent = routine.active ? "Ativa" : "Desativada"; $("state").className = "badge" + (routine.active ? " on" : "");
  $("toggleBtn").textContent = routine.active ? "Desativar" : "Ativar";
  $("summary").textContent = routine.steps ? `${routine.steps} passo(s) gravado(s)` + (routine.start_url ? ` · começa em ${routine.start_url}` : "")
    : "Sem passos ainda: clique em Editar e grave no Estúdio.";
  $("hookUrl").value = routine.webhook.url; $("hookKey").value = routine.webhook.key;
  $("params").innerHTML = "";
  routine.params.forEach((p) => addParamRow(p.name, p.example));
}
function addParamRow(name = "", example = "") {
  const row = document.createElement("div"); row.className = "prow";
  row.innerHTML = `<input placeholder="nome (ex.: cpf_servidor)" aria-label="Nome do parâmetro" value="${esc(name)}">
    <input placeholder="exemplo do valor enviado" aria-label="Exemplo do valor" value="${esc(example)}">
    <button title="Remover parâmetro" aria-label="Remover parâmetro">×</button>`;
  row.querySelectorAll("input").forEach((i) => i.addEventListener("input", scheduleSave));
  row.querySelector("button").onclick = () => { row.remove(); scheduleSave(); };
  $("params").appendChild(row);
  return row;
}
function readParams() {
  return [...$("params").querySelectorAll(".prow")].map((r) => { const [n, e] = r.querySelectorAll("input"); return {name: n.value.trim(), example: e.value}; })
    .filter((p) => p.name);
}
function scheduleSave() { $("saved").textContent = "Salvando…"; clearTimeout(saveTimer); saveTimer = setTimeout(saveRoutine, 700); }
async function saveRoutine() {
  if (!routine) return;
  try {
    routine = await call("PUT", `api/routines/${routine.id}`, {name: $("name").value, params: readParams()});
    showError(null); $("saved").textContent = "Salvo";
    const opt = $("routine").selectedOptions[0]; if (opt) opt.textContent = routine.name + (routine.active ? "" : " (desativada)");
  } catch (e) { $("saved").textContent = "Não salvo"; }
}
$("name").addEventListener("input", scheduleSave);
$("routine").onchange = (ev) => ev.target.value && open(ev.target.value);
$("newBtn").onclick = async () => {
  const made = await call("POST", "api/routines", {name: "Nova rotina"});
  await loadList(made.id); $("name").focus(); $("name").select();
};
$("addParam").onclick = () => addParamRow().querySelector("input").focus();
$("toggleBtn").onclick = async () => { routine = await call("POST", `api/routines/${routine.id}/active`, {active: !routine.active}); await loadList(routine.id); };
$("newKey").onclick = async () => { routine = await call("POST", `api/routines/${routine.id}/key`, {}); render(); };
$("showKey").onclick = () => { const k = $("hookKey"); const show = k.type === "password"; k.type = show ? "text" : "password"; $("showKey").textContent = show ? "Ocultar" : "Mostrar"; };
const copy = async (text, btn) => { await navigator.clipboard.writeText(text); const t = btn.textContent; btn.textContent = "Copiado"; setTimeout(() => (btn.textContent = t), 1200); };
$("copyUrl").onclick = () => copy(routine.webhook.url, $("copyUrl"));
$("copyCurl").onclick = () => {
  const body = JSON.stringify(Object.fromEntries(routine.params.map((p) => [p.name, p.example || ""])));
  copy(`curl -X POST '${routine.webhook.url}' -H 'X-Webhook-Key: ${routine.webhook.key}' -H 'Content-Type: application/json' -d '${body.replace(/'/g, "'\\''")}'`, $("copyCurl"));
};
let deleteArmed = null;
$("deleteBtn").onclick = async () => {
  if (!deleteArmed) {
    $("deleteBtn").textContent = "Confirmar Exclusão";
    deleteArmed = setTimeout(() => { deleteArmed = null; $("deleteBtn").textContent = "Excluir"; }, 4000);
    return;
  }
  clearTimeout(deleteArmed); deleteArmed = null; $("deleteBtn").textContent = "Excluir";
  await call("DELETE", `api/routines/${routine.id}`); routine = null; await loadList();
};
$("editBtn").onclick = () => { panelInit(); $("studio").scrollIntoView({behavior: "smooth"}); };

// ---- run and results ----
function table(rows) {
  if (!rows.length) return '<span class="note">Sem linhas.</span>';
  const cols = [...new Set(rows.flatMap((r) => (r && typeof r === "object" ? Object.keys(r) : ["valor"])))];
  const cell = (r, c) => (r && typeof r === "object" ? r[c] : r);
  return `<div class="scroll"><table><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr>` +
    rows.map((r) => `<tr>${cols.map((c) => `<td title="${esc(cell(r, c))}">${esc(cell(r, c))}</td>`).join("")}</tr>`).join("") + "</table></div>";
}
function showData(result) {
  const blocks = [], simple = [];
  if (Array.isArray(result.rows) && result.rows.length) blocks.push(`<h3>${esc(result.rows_name || "Linhas")} (${result.row_count})</h3>` + table(result.rows));
  for (const [name, value] of Object.entries(result.data || {})) {
    if (Array.isArray(value)) blocks.push(`<h3>${esc(name)} (${value.length})</h3>` + table(value));
    else if (value && typeof value === "object") blocks.push(`<h3>${esc(name)}</h3>` + table([value]));
    else simple.push(`<dt>${esc(name)}</dt><dd>${esc(value)}</dd>`);
  }
  if (simple.length) blocks.unshift(`<dl>${simple.join("")}</dl>`);
  $("data").innerHTML = blocks.join("") || '<span class="note">A rotina terminou sem dados extraídos.</span>';
}
$("runBtn").onclick = async () => {
  showError(null); $("files").innerHTML = ""; $("raw").textContent = "-"; $("datatitle").textContent = "Dados · Executando…";
  $("data").innerHTML = '<span class="note">Executando com os exemplos dos parâmetros de entrada…</span>';
  try { current = (await call("POST", `api/routines/${routine.id}/run`, {secrets: secrets()})).execution_id; }
  catch (e) { $("datatitle").textContent = "Dados"; $("data").innerHTML = ""; return; }
  $("runBtn").disabled = true; clearInterval(timer); timer = setInterval(poll, 700); poll();
};
async function poll() {
  const ex = await (await fetch(`api/run/${current}`)).json();
  if (!["succeeded", "failed", "cancelled"].includes(ex.status)) return;
  clearInterval(timer); $("runBtn").disabled = false;
  const r = ex.result || {};
  $("datatitle").textContent = ex.status === "succeeded"
    ? `Dados · ${r.pages_visited ?? 0} página(s), ${((r.duration_ms || 0) / 1000).toFixed(1)} s` : "Dados · Falhou";
  if (ex.result) showData(ex.result); else $("data").innerHTML = "";
  if (ex.error) { showError(ex.error); $("errorbox").scrollIntoView({block: "nearest"}); }
  $("files").innerHTML = ex.files.map((f) => `<a href="api/run/${current}/files/${f.id}" target="_blank">${esc(f.filename)} (${Math.ceil(f.size / 1024)} KB)</a>`).join("") +
    ex.files.filter((f) => f.filename.endsWith(".png")).map((f) => `<img src="api/run/${current}/files/${f.id}" alt="${esc(f.filename)}">`).join("");
  $("raw").textContent = JSON.stringify({status: ex.status, result: ex.result, error: ex.error}, null, 2);
}

// ---- studio panel (it gets the routine to replay its steps; the page does not) ----
const panel = $("panel");
async function panelInit() {
  await sendPanelKeys();
  const t = await call("GET", "api/panel-token");
  const data = routine ? await call("GET", `api/routines/${routine.id}/panel`) : {};
  panel.contentWindow.postMessage({type: "nexstudio:init", token: t.token, expires_in: t.expires_in, panel_id: "estudio",
    screen: "editor", editable: !!routine, data}, "*");
}
panel.addEventListener("load", () => { panelReady = true; panelInit(); });
setInterval(async () => { if (!panelReady) return; const t = await call("GET", "api/panel-token");
  panel.contentWindow.postMessage({type: "nexstudio:token", token: t.token, expires_in: t.expires_in}, "*"); }, 240000);
window.addEventListener("message", async (ev) => {
  if (ev.source !== panel.contentWindow) return;
  const m = ev.data || {};
  if (m.type === "nexstudio:resize") panel.height = Math.max(120, Math.min(2000, +m.height || 260));
  if (m.type === "nexstudio:save" && routine) {
    routine = await call("POST", `api/routines/${routine.id}/steps`, {changes: m.changes || {}});
    render(); $("saved").textContent = "Passos salvos na rotina";
    $("detail").scrollIntoView({behavior: "smooth", block: "center"});
  }
});

// ---- test chat (plays the Coach over the selected routine) ----
function chatAdd(cls, text) { const d = document.createElement("div"); d.className = cls; d.textContent = text; $("chatlog").appendChild(d); $("chatlog").scrollTop = 1e9; }
async function chatSend() {
  const text = $("chatmsg").value.trim(); if (!text) return;
  $("chatmsg").value = ""; chatAdd("me", text); $("chatsend").disabled = true;
  try {
    const out = await call("POST", "api/chat", {history: chatHistory, message: text, secrets: secrets(), routine_id: routine ? routine.id : ""});
    chatHistory = out.history || chatHistory;
    (out.trace || []).forEach((t) => chatAdd("tr", t));
    chatAdd("ai", out.reply || "");
  } catch (e) { chatAdd("ai", "Falha ao falar com o console: " + (e.what || e.message || "")); }
  $("chatsend").disabled = false;
}
$("chatsend").onclick = chatSend;
$("chatmsg").addEventListener("keydown", (ev) => { if (ev.key === "Enter") chatSend(); });

(async () => {
  const info = await call("GET", "api/info");
  $("info").textContent = `${info.name} ${info.version} · motor Navegador ${info.browser ? "ligado" : "desligado (só o Leve)"}`;
  await loadList();
})();

// The model field shows which model is used when it is left empty (same defaults as webpilot_core/ai/config.py).
const DEFAULT_MODELS = {claude: "claude-opus-5-5", openai: "gpt-5", grok: "grok-4", mistral: "mistral-large-latest",
  gemini: "gemini-3.8-flash", vertex: "gemini-3.8-flash"};
const showModel = () => { $("aiModel").placeholder = `padrão: ${DEFAULT_MODELS[$("AI_PROVIDER").value]}`; };
$("AI_PROVIDER").addEventListener("change", showModel); showModel();
const CAPTCHA_FIELDS = {webhook: ["Endereço", "Token (opcional)"], "2captcha": ["Chave do Serviço"],
  anticaptcha: ["Chave do Serviço"], deathbycaptcha: ["Usuário", "Senha"]};
const showCaptcha = () => {
  const [one, two] = CAPTCHA_FIELDS[$("capService").value] || [];
  $("capOneBox").hidden = !one; $("capTwoBox").hidden = !two;
  $("capOneLabel").textContent = one || ""; $("capTwoLabel").textContent = two || "";
  $("capOne").type = $("capService").value.endsWith("captcha") && !two ? "password" : "text";
};
$("capService").addEventListener("change", showCaptcha); showCaptcha();
