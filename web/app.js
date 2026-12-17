"use strict";

const $ = (sel) => document.querySelector(sel);
const el = (tag, attrs = {}, ...children) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "style") n.style.cssText = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return n;
};

const EXAMPLE = { seed: "-4172144997902289642", x: -312, z: 2504 };

const STRUCT_ICON = {
  village: ["V", "#e0b04a"], desert_pyramid: ["T", "#e8d48a"], jungle_pyramid: ["T", "#6ccf5a"],
  swamp_hut: ["W", "#a88ad8"], igloo: ["I", "#d6ecff"], ocean_ruin: ["R", "#5fd0d4"],
  shipwreck: ["E", "#c4a484"], monument: ["O", "#3fc1b0"], mansion: ["M", "#b08a6e"],
  pillager_outpost: ["P", "#e2645a"], ruined_portal: ["N", "#c77dff"], ancient_city: ["A", "#5aa7bd"],
  trail_ruins: ["F", "#d89b6a"], trial_chambers: ["C", "#e09a52"],
};

const state = { data: null, current: 0, mode: "biomes", busy: false, claude: null, size: "" };

// ---------------------------------------------------------------- setup

async function init() {
  try {
    const meta = await (await fetch("/api/meta")).json();
    const sel = $("#version");
    for (const v of meta.versions) sel.append(el("option", { value: v }, v));
    sel.value = meta.default_version;
    state.claude = meta.claude;
    renderIdeaSource();
  } catch {
    showError("Impossible de joindre le serveur.");
  }

  setupEffort();
  $("#form").addEventListener("submit", (e) => { e.preventDefault(); run(); });
  $("#idea-form").addEventListener("submit", (e) => { e.preventDefault(); askIdea(); });
  $("#surprise").addEventListener("click", surpriseMe);
  $("#example").addEventListener("click", () => {
    $("#seed").value = EXAMPLE.seed; $("#x").value = EXAMPLE.x; $("#z").value = EXAMPLE.z;
    run();
  });
  document.querySelectorAll(".map-card .seg button").forEach((b) => b.addEventListener("click", () => {
    state.mode = b.dataset.mode;
    document.querySelectorAll(".map-card .seg button").forEach((o) => o.classList.toggle("on", o === b));
    drawMap();
  }));
  // Size of the builds proposed: re-runs the suggestions when a place is already shown.
  document.querySelectorAll("#size-seg button").forEach((b) => b.addEventListener("click", () => {
    setSize(b.dataset.size);
    if (state.data && $("#seed").value.trim()) run();
  }));
  setupMapEvents();
  View3D.init($("#v3d"));
  loadTextures();
  $("#v3d-reset").addEventListener("click", () => { View3D.resetCamera(); $("#v3d").focus({ preventScroll: true }); });
  $("#v3d-full").addEventListener("click", () => View3D.toggleFullscreen());
  setupBuildPanel();

  // A shared link (#seed=…&x=…&z=…&v=…) runs on load and when pasted into an open tab.
  // Our own history.replaceState() does not fire hashchange, so this does not loop.
  window.addEventListener("hashchange", loadFromHash);
  loadFromHash();
}

function loadFromHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (!h.get("seed")) return;
  $("#seed").value = h.get("seed");
  $("#x").value = h.get("x") || 0;
  $("#z").value = h.get("z") || 0;
  if (h.get("v")) $("#version").value = h.get("v");
  setSize(h.get("t") || "");
  run();
}

function setSize(size) {
  state.size = size || "";
  document.querySelectorAll("#size-seg button").forEach((o) => o.classList.toggle("on", o.dataset.size === state.size));
}

function showError(msg) {
  const e = $("#error");
  e.textContent = msg;
  e.hidden = !msg;
}

async function run() {
  if (state.busy) return;
  const seed = $("#seed").value.trim();
  if (!seed) { showError("Entrez une seed."); $("#seed").focus(); return; }
  const params = new URLSearchParams({
    seed, x: $("#x").value || "0", z: $("#z").value || "0", version: $("#version").value,
  });
  if (state.size) params.set("size", state.size);
  state.busy = true;
  $("#go").disabled = true;
  $("#go").textContent = "Analyse du terrain…";
  document.body.classList.add("loading");
  showError("");
  try {
    const res = await fetch("/api/suggest?" + params);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Erreur inconnue.");
    state.data = data;
    state.current = 0;
    history.replaceState(null, "", "#" + new URLSearchParams({
      seed, x: data.input.x, z: data.input.z, v: data.input.version, ...(state.size ? { t: state.size } : {}),
    }));
    render();
    return true;
  } catch (err) {
    showError(err.message || String(err));
    return false;
  } finally {
    state.busy = false;
    $("#go").disabled = false;
    $("#go").textContent = "Proposer un build";
    document.body.classList.remove("loading");
  }
}

// ---------------------------------------------------------------- render

function render() {
  $("#empty").hidden = true;
  $("#results").hidden = false;
  renderMain();
  renderAlternatives();
  renderTerrain();
  renderLegend();
  drawMap();
  View3D.setData(state.data, state.current, STRUCT_ICON);
  showBuild();
}

// "vers le nord", "vers l'est"…
const vers = (dir) => (/^[eo]/.test(dir) ? `vers l'${dir}` : `vers le ${dir}`);

function pips(n) {
  return el("span", { class: "pips", title: `Difficulté ${n}/5` },
    [1, 2, 3, 4, 5].map((i) => el("i", { class: i <= n ? "on" : "" })));
}

function renderMain() {
  const card = $("#main-card");
  card.replaceChildren();
  const s = state.data.suggestions[state.current];
  if (!s) {
    card.append(el("h2", {}, "Aucune idée pour cet endroit"),
      el("p", { class: "pitch" }, "Essayez un point voisin en cliquant sur la carte."));
    return;
  }
  const site = s.site;
  const tp = `/tp @s ${site.x} ${site.y ?? "~"} ${site.z}`;
  const copyBtn = el("button", { class: "copy", type: "button", title: "Copier la commande de téléportation" }, "Copier /tp");
  copyBtn.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(tp); copyBtn.textContent = "Copié !"; }
    catch { copyBtn.textContent = tp; }
    setTimeout(() => (copyBtn.textContent = "Copier /tp"), 1800);
  });

  card.append(
    el("div", { class: `eyebrow ${s.origin || ""}` }, eyebrow(s)),
    el("h2", {}, s.name),
    s.notice ? el("p", { class: "notice" }, s.notice) : "",
    el("p", { class: "pitch" }, s.pitch),
    el("div", { class: "badges" },
      el("span", { class: "badge" }, el("b", {}, "Style"), s.theme.label),
      el("span", { class: "badge" }, el("b", {}, "Taille"), `${s.size} · ${s.footprint}`),
      el("span", { class: "badge" }, el("b", {}, "Difficulté"), pips(s.difficulty)),
      el("span", { class: "badge" }, el("b", {}, "Durée"), s.duration),
    ),
    el("div", { class: "why" },
      el("h4", { style: "margin-top:0" }, "Pourquoi ici ?"),
      el("ul", {}, s.reasons.map((r) => el("li", {}, r))),
    ),
    el("div", { class: "site" },
      el("span", { class: "pin" }),
      el("div", {},
        el("div", {}, site.distance > 8 ? `Emplacement conseillé : ${site.note}` : "Construisez à l'endroit indiqué"),
        el("div", {},
          el("span", { class: "coords" }, `X ${site.x} · Z ${site.z}` + (site.y != null ? ` · Y ≈ ${site.y}` : "")),
          site.distance > 8 ? el("span", { class: "muted" }, ` — à ${site.distance} blocs ${vers(site.direction)}`) : null,
          copyBtn,
        ),
      ),
    ),
    el("h4", {}, `Palette ${s.theme.label}`),
    el("div", { class: "palette" }, s.palette.map((b) =>
      el("div", { class: "block", title: b.id },
        el("span", { class: "sw", style: `background:${b.color}` }),
        el("span", {}, el("span", { class: "role" }, b.role_label), el("span", { class: "name" }, b.name)),
      ))),
    renderMaterials(s),
    el("div", { class: "cols" },
      el("div", {}, el("h4", {}, "Points forts"), el("ul", { class: "features" }, s.features.map((f) => el("li", {}, f)))),
      el("div", {}, el("h4", {}, "Étapes"), el("ol", { class: "steps" }, s.steps.map((f) => el("li", {}, f)))),
    ),
    el("h4", {}, "Conseils"),
    el("ul", { class: "tips" }, s.tips.map((t) => el("li", {}, t))),
  );
}

// ---------------------------------------------------------------- ideas on demand

const ORIGIN_TAG = { claude: "Claude", prompt: "votre demande", surprise: "surprise" };

function eyebrow(s) {
  if (s.origin === "claude") return "Imaginé par Claude pour vous";
  if (s.origin === "prompt") return "D'après votre demande";
  if (s.origin === "surprise") return "🎲 Surprise !";
  const first = state.data.suggestions.find((o) => (o.origin || "catalogue") === "catalogue");
  return s === first ? "Notre proposition" : "Autre idée";
}

function renderIdeaSource() {
  const box = $("#idea-source");
  box.replaceChildren();
  if (!state.claude) return;
  if (state.claude.available) {
    box.append("Les demandes sont confiées à ", el("b", {}, "Claude"), " (réponse en 20 à 60 s).");
  } else {
    box.append("Sans Claude, la demande est comprise par mots-clés (château, phare, pirate, japonais, glace…). ",
      state.claude.reason === "credentials"
        ? "Le SDK Anthropic est installé mais aucune connexion n'est configurée : voir le README."
        : "Pour des idées sur mesure, branchez Claude : voir le README.");
  }
}

// The idea endpoints need the terrain of the point in the form: analyse it first if needed.
async function ensureAnalysis() {
  const d = state.data;
  const same = d && d.input.seed === $("#seed").value.trim() && d.input.version === $("#version").value
    && d.input.x === Number($("#x").value || 0) && d.input.z === Number($("#z").value || 0);
  return same || run();
}

function setBusy(btn, label) {
  state.busy = !!label;
  for (const b of ["#go", "#ask", "#surprise"]) $(b).disabled = !!label;
  if (label) { btn.dataset.label = btn.textContent; btn.textContent = label; }
  else if (btn.dataset.label) btn.textContent = btn.dataset.label;
  document.body.classList.toggle("loading", !!label);
}

function addIdea(card, notice) {
  card.notice = notice || null;
  const list = state.data.suggestions;
  const same = (o) => o.id === card.id && o.theme.id === card.theme.id;
  state.data.suggestions = [card, ...list.filter((o) => !same(o))];
  state.current = 0;
  renderMain(); renderAlternatives(); drawMap();
  View3D.setSuggestion(state.data, state.current, STRUCT_ICON);
  showBuild();
  $(".v3d-card").scrollIntoView({ behavior: "smooth", block: "start" });
}

function ideaParams() {
  const i = state.data.input;
  return { seed: i.seed, x: i.x, z: i.z, version: i.version };
}

async function askIdea() {
  if (state.busy) return;
  const prompt = $("#prompt").value.trim();
  if (!prompt) { showError("Décrivez ce que vous aimeriez construire."); $("#prompt").focus(); return; }
  if (!$("#seed").value.trim()) { showError("Entrez d'abord une seed."); $("#seed").focus(); return; }
  if (!(await ensureAnalysis())) return;
  const btn = $("#ask");
  setBusy(btn, state.claude?.available ? thinkingLabel() : "Recherche…");
  showError("");
  try {
    const res = await fetch("/api/idea", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...ideaParams(), prompt, effort: effort() }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Erreur inconnue.");
    addIdea(data.suggestion, data.notice);
  } catch (err) {
    showError(err.message || String(err));
  } finally {
    setBusy(btn, null);
  }
}

async function surpriseMe() {
  if (state.busy) return;
  if (!$("#seed").value.trim()) { showError("Entrez d'abord une seed."); $("#seed").focus(); return; }
  if (!(await ensureAnalysis())) return;
  const btn = $("#surprise");
  setBusy(btn, "🎲 …");
  showError("");
  try {
    const exclude = state.data.suggestions.map((s) => s.id).join(",");
    const q = new URLSearchParams({ ...ideaParams(), exclude });
    if (state.size) q.set("size", state.size);
    const res = await fetch("/api/surprise?" + q);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Erreur inconnue.");
    addIdea(data.suggestion);
  } catch (err) {
    showError(err.message || String(err));
  } finally {
    setBusy(btn, null);
  }
}

// Textures of the 3D view: the game's own when the server finds them (app/textures.py).
async function loadTextures() {
  const tag = $("#v3d-tex");
  if (!View3D.textured) { tag.textContent = "· couleurs simples (WebGL2 indisponible)"; return; }
  let st = { available: false };
  try { st = await (await fetch("/api/textures")).json(); } catch { /* keep the generated ones */ }
  View3D.useTextures(st.available);
  tag.textContent = st.available ? "· textures Minecraft" : "· textures simplifiées";
  tag.title = st.available
    ? `Textures lues dans votre copie du jeu : ${st.source}`
    : "Aucune copie de Minecraft trouvée sur ce serveur. Pour les vraies textures : "
      + "python -m app.textures --download, ou un client .jar / un pack de ressources dans le dossier textures/ (voir README).";
}

// ---------------------------------------------------------------- 3D preview + comments

const BUILD_CHIPS = ["une tour à gauche", "un étage de plus", "une cheminée", "un jardin derrière", "des lanternes",
  "une clôture", "un toit plat", "des arbres", "un bassin à droite", "une muraille"];
let buildSeq = 0;

function currentCard() { return state.data?.suggestions[state.current]; }

function setupBuildPanel() {
  $("#build-form").addEventListener("submit", (e) => { e.preventDefault(); commentBuild($("#build-comment").value); });
  $("#build-focus").addEventListener("click", () => View3D.focusBuild());
  $("#build-cut").addEventListener("click", () => {
    const c = View3D.cutAway();
    $("#build-cut").textContent = c === null ? "🏠 Voir l'intérieur"
      : `🏠 ${c.floor === 0 ? "Bas" : "Niveau " + c.floor} ▸ ${c.last ? "tout voir" : "monter"}`;
  });
  $("#build-undo").addEventListener("click", () => {
    const s = currentCard();
    const prev = s?.undo?.pop();
    if (!prev) return;
    Object.assign(s, prev);
    s.history = s.history.slice(0, -1);
    applyBuild(s);
  });
  $("#build-reset").addEventListener("click", () => {
    const s = currentCard();
    if (!s?.original) return;
    Object.assign(s, s.original, { history: [], undo: [] });
    applyBuild(s);
  });
  for (const c of BUILD_CHIPS) {
    $("#build-chips").append(el("button", { type: "button", class: "chip", onclick: () => commentBuild(c) }, c));
  }
}

// "Voir l'intérieur" is only offered when the build has rooms or floors to show.
function resetCutButton() {
  const btn = $("#build-cut");
  btn.textContent = "🏠 Voir l'intérieur";
  btn.disabled = !View3D.canCut;
  btn.title = btn.disabled ? "Ce build n'a pas de pièce fermée à montrer"
    : "Enlève le toit et les étages du dessus pour voir les pièces et le mobilier";
}

function buildBody(s, comment) {
  const i = state.data.input;
  return {
    seed: i.seed, x: i.x, z: i.z, version: i.version, model: s.model, palette: s.palette, materials: s.materials,
    name: s.name, pitch: s.pitch, theme: s.theme.id, theme_label: s.theme.label, comment: comment || "",
    effort: effort(),
  };
}

// How long Claude may think (requests and comments), kept between visits.
function effort() { return $("#effort").value; }
function thinkingLabel() {
  return { low: "Claude réfléchit…", medium: "Claude réfléchit…", high: "Claude réfléchit longuement…",
           max: "Claude réfléchit à fond (plusieurs minutes)…" }[effort()];
}
function setupEffort() {
  const sel = $("#effort");
  const saved = localStorage.getItem("effort");
  if (saved && [...sel.options].some((o) => o.value === saved)) sel.value = saved;
  sel.addEventListener("change", () => localStorage.setItem("effort", sel.value));
  if (!state.claude?.available) {  // still selectable: it applies as soon as Claude is configured
    sel.closest("label").title = "Claude n'est pas encore configuré sur ce serveur : ce réglage s'appliquera dès qu'il le sera "
      + "(en attendant, les demandes sont lues par mots-clés).";
  }
}

// Show the current card's build in 3D, fetching its voxels the first time.
async function showBuild() {
  const s = currentCard();
  renderBuildPanel(s);
  resetCutButton();
  if (!s?.model) { View3D.setBuild(null); return; }
  if (s.render) { View3D.setBuild(s.render, s.model.rot); resetCutButton(); return; }
  View3D.setBuild(null);
  const seq = ++buildSeq;
  try {
    const res = await fetch("/api/build", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(buildBody(s)) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Erreur inconnue.");
    s.model = data.model; s.render = data.render; s.materials = data.materials;
    s.original = { model: s.model, render: s.render, materials: s.materials };
    s.history = []; s.undo = [];
    if (seq === buildSeq && s === currentCard()) applyBuild(s);
  } catch (err) {
    $("#build-sum").textContent = "Aperçu indisponible : " + (err.message || err);
  }
}

function applyBuild(s) {
  View3D.setBuild(s.render, s.model.rot);
  resetCutButton();
  const box = $("#mats-box");
  if (box) box.replaceWith(renderMaterials(s));
  renderBuildPanel(s);
}

async function commentBuild(text) {
  const s = currentCard();
  const comment = (text || "").trim();
  if (!s?.render || !comment || state.busy) return;
  const btn = $("#build-apply");
  state.busy = true;
  btn.disabled = true;
  btn.textContent = state.claude?.available ? (effort() === "max" ? "Claude modifie (long)…" : "Claude modifie…") : "…";
  $("#build-comment").value = comment;
  try {
    const res = await fetch("/api/build", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(buildBody(s, comment)) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Erreur inconnue.");
    const changed = data.edit.changes.length > 0 && JSON.stringify(data.model) !== JSON.stringify(s.model);
    if (changed) {
      s.undo.push({ model: s.model, render: s.render, materials: s.materials });
      s.model = data.model; s.render = data.render; s.materials = data.materials;
    }
    s.history.push({ comment, ...data.edit, changed });
    $("#build-comment").value = "";
    applyBuild(s);
    if (changed) View3D.focusBuild();
  } catch (err) {
    s.history.push({ comment, changes: [], unknown: [], notice: err.message || String(err), changed: false });
    renderBuildPanel(s);
  } finally {
    state.busy = false;
    btn.disabled = false;
    btn.textContent = "Appliquer";
  }
}

function renderBuildPanel(s) {
  const log = $("#build-log");
  log.replaceChildren();
  $("#build-undo").disabled = !s?.undo?.length;
  $("#build-reset").disabled = !s?.history?.some((h) => h.changed);
  if (!s?.render) { $("#build-sum").textContent = s?.model ? "Chargement de l'aperçu…" : ""; return; }
  const b = s.render.bounds;
  const blocks = (s.materials || []).filter((m) => m.group === "construction").reduce((t, m) => t + m.count, 0);
  const deep = b.y0 < -1 ? `, fondations jusqu'à ${-b.y0} blocs sous le sol` : "";
  $("#build-sum").textContent = `${s.name} · ${b.x1 - b.x0 + 1} × ${b.z1 - b.z0 + 1} blocs au sol, ${b.y1 + 1} de haut${deep} · ≈ ${nf.format(blocks)} blocs`;
  for (const h of s.history || []) {
    const delta = h.after != null && h.before != null ? h.after - h.before : null;
    log.append(el("li", { class: h.changed ? "" : "nochange" },
      el("div", { class: "you" }, "« ", h.comment, " »"),
      el("div", { class: "reply" },
        h.changes.length ? h.changes.join(" · ") : "Aucun changement.",
        delta ? el("span", { class: "delta" }, ` (${delta > 0 ? "+" : ""}${nf.format(delta)} blocs)`) : null,
        h.source === "claude" ? el("span", { class: "who" }, " — Claude") : null),
      h.notice ? el("div", { class: "muted" }, h.notice) : null,
      h.unknown?.length ? el("div", { class: "muted" }, "Pas compris : « " + h.unknown.join(" », « ") + " »") : null,
    ));
  }
  $("#build-source").textContent = state.claude?.available
    ? "Vos commentaires sont confiés à Claude, qui modifie le modèle 3D."
    : "Sans Claude, les commentaires sont lus par mots-clés : tour, étage, cheminée, jardin, bassin, puits, balcon, "
      + "clôture, muraille, lanternes, arbres, chemin, ponton, grange, serre, drapeau, toit plat / pointu / dôme, "
      + "fenêtres, plus grand… avec à gauche, à droite, devant, derrière ou au nord, au sud… et « enlève » pour retirer.";
}

// ---------------------------------------------------------------- shopping list

const nf = new Intl.NumberFormat("fr-FR");

function stacksText(n, size) {
  if (size === 1 || n < size) return "";
  const k = Math.floor(n / size), r = n % size;
  const unit = (k > 1 ? "stacks" : "stack") + (size === 64 ? "" : ` de ${size}`);
  return `${nf.format(k)} ${unit}` + (r ? ` + ${r}` : "");
}

function matsKey(s) {
  return `mats:${state.data.input.seed_value}:${s.id}:${s.theme.id}`;
}

function renderMaterials(s) {
  const rows = s.materials || [];
  if (!rows.length) return "";  // card.append() would print "null"
  const rowKey = (m) => m.id || m.name;
  let checked;
  try { checked = new Set(JSON.parse(localStorage.getItem(matsKey(s)) || "[]")); }
  catch { checked = new Set(); }

  const blocks = rows.filter((m) => m.group === "construction").reduce((t, m) => t + m.count, 0);
  const slots = rows.reduce((t, m) => t + Math.ceil(m.count / m.stack), 0);
  const shulkers = Math.ceil(slots / 27);
  const bar = el("i");
  const progress = el("div", { class: "mats-progress", title: "Progression de la récolte" }, bar);
  const updateProgress = () => { bar.style.width = `${(100 * checked.size) / rows.length}%`; };

  const copyBtn = el("button", { class: "copy", type: "button" }, "Copier la liste");
  copyBtn.addEventListener("click", async () => {
    const line = (m) => `${checked.has(rowKey(m)) ? "[x]" : "[ ]"} ${nf.format(m.count)} × ${m.name}`
      + (m.id ? ` (${m.id})` : "") + (stacksText(m.count, m.stack) ? ` — ${stacksText(m.count, m.stack)}` : "");
    const text = [`${s.name} — style ${s.theme.label} (quantités estimées)`, "",
      "Construction :", ...rows.filter((m) => m.group === "construction").map(line), "",
      "Objets :", ...rows.filter((m) => m.group !== "construction").map(line)].join("\n");
    try { await navigator.clipboard.writeText(text); copyBtn.textContent = "Copiée !"; }
    catch { copyBtn.textContent = "Copie impossible"; }
    setTimeout(() => (copyBtn.textContent = "Copier la liste"), 1800);
  });

  const tr = (m) => {
    const key = rowKey(m);
    const box = el("input", { type: "checkbox", "aria-label": `${m.name} récupéré` });
    box.checked = checked.has(key);
    const row = el("tr", { class: box.checked ? "done" : "" },
      el("td", {}, el("label", {}, box, el("span", { class: "sw", style: `background:${m.color}` }),
        el("span", {}, el("span", { class: "nm", title: m.id || "" }, m.name),
          (m.roles?.length || m.hint) ? el("span", { class: "sub" }, [m.roles?.join(" · "), m.hint].filter(Boolean).join(" — ")) : null))),
      el("td", { class: "n" }, nf.format(m.count)),
      el("td", { class: "stk" }, stacksText(m.count, m.stack)),
    );
    box.addEventListener("change", () => {
      box.checked ? checked.add(key) : checked.delete(key);
      row.classList.toggle("done", box.checked);
      try { localStorage.setItem(matsKey(s), JSON.stringify([...checked])); } catch { /* private mode */ }
      updateProgress();
    });
    return row;
  };
  const group = (label, list) => list.length
    ? [el("tr", {}, el("th", {}, label), el("th", { style: "text-align:right" }, "Quantité"), el("th", {}, "")), ...list.map(tr)]
    : [];

  updateProgress();
  return el("div", { class: "mats-box", id: "mats-box" },
    el("div", { class: "mats-head" },
      el("h4", {}, "Blocs à rassembler"),
      el("span", { class: "mats-sum" }, el("b", {}, `≈ ${nf.format(blocks)}`), " blocs de construction · ",
        el("b", {}, nf.format(slots)), " emplacements d'inventaire · ",
        el("b", {}, nf.format(shulkers)), shulkers > 1 ? " boîtes de shulker" : " boîte de shulker"),
      copyBtn,
    ),
    progress,
    el("p", { class: "mats-note" }, "Blocs de construction comptés sur l'aperçu 3D (fondations comprises), objets estimés"
      + (s.history?.length ? ", modifications comprises" : "")
      + " : prévoyez 10 à 20 % de marge. Cochez au fur et à mesure, la liste s'en souvient."),
    el("table", { class: "mats" }, el("tbody", {},
      group("Construction", rows.filter((m) => m.group === "construction")),
      group("Objets", rows.filter((m) => m.group !== "construction")),
    )),
  );
}

function renderAlternatives() {
  const box = $("#alternatives");
  box.replaceChildren();
  state.data.suggestions.forEach((s, i) => {
    box.append(el("button", {
      type: "button", class: "alt" + (i === state.current ? " current" : ""),
      onclick: () => {
        state.current = i;
        renderMain(); renderAlternatives(); drawMap();
        View3D.setSuggestion(state.data, state.current, STRUCT_ICON);
        showBuild();
        $(".v3d-card").scrollIntoView({ behavior: "smooth", block: "start" });
      },
    },
      el("span", { class: "alt-name" }, s.name,
        ORIGIN_TAG[s.origin] ? el("span", { class: `alt-tag ${s.origin}` }, ORIGIN_TAG[s.origin]) : null),
      el("span", { class: "alt-pitch" }, s.pitch),
      el("span", { class: "alt-meta" }, pips(s.difficulty), `${s.size} · style ${s.theme.label}`),
      el("span", { class: "mini-pal" }, s.palette.map((b) => el("i", { style: `background:${b.color}`, title: b.name }))),
    ));
  });
}

function renderTerrain() {
  const a = state.data.analysis;
  const inp = state.data.input;
  const dl = $("#terrain");
  dl.replaceChildren();
  const row = (k, v) => dl.append(el("dt", {}, k), el("dd", {}, v));
  if (inp.seed.trim() !== inp.seed_value) row("Seed", `« ${inp.seed} » → ${inp.seed_value}`);
  row("Biome", a.biome_label);
  row("Altitude", `Y ≈ ${a.y} (${a.elevation_label})`);
  row("Relief", `${a.relief_label} (dénivelé ≈ ${a.relief} blocs autour)`);
  row("Eau", a.water.label);
  row("Biomes voisins", a.nearby_biomes.slice(0, 4).map((b) => `${b.label} ${b.share} %`).join(", "));
  row("Spawn", `à ${a.spawn.distance} blocs (X ${a.spawn.x}, Z ${a.spawn.z})`);

  const ul = $("#structures");
  ul.replaceChildren();
  if (!a.structures.length) ul.append(el("li", { class: "none" }, "Aucune structure dans un rayon de 1 000 blocs."));
  for (const st of a.structures.slice(0, 8)) {
    const [letter, color] = STRUCT_ICON[st.kind] || ["?", "#999"];
    ul.append(el("li", {},
      el("span", { class: "ic", style: `background:${color}` }, letter),
      el("span", {}, st.label),
      el("span", { class: "d", title: `X ${st.x}, Z ${st.z}` }, `${st.distance} blocs · ${st.direction}`),
    ));
  }
}

function renderLegend() {
  const m = state.data.map;
  const counts = {};
  for (const b of m.biomes) counts[b] = (counts[b] || 0) + 1;
  const box = $("#legend");
  box.replaceChildren();
  Object.entries(counts).sort((a, b) => b[1] - a[1]).slice(0, 10).forEach(([id]) => {
    const l = m.legend[id];
    box.append(el("span", {}, el("i", { style: `background:${l.color}` }), l.label));
  });
}

// ---------------------------------------------------------------- map

function hexToRgb(h) {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

const RAMP = [
  [40, [24, 52, 110]], [62, [64, 120, 200]],
  [63, [95, 158, 69]], [85, [150, 180, 90]], [115, [176, 150, 104]],
  [150, [150, 150, 150]], [190, [245, 245, 245]],
];
function reliefColor(h) {
  if (h <= RAMP[0][0]) return RAMP[0][1];
  for (let k = 1; k < RAMP.length; k++) {
    const [h1, c1] = RAMP[k];
    const [h0, c0] = RAMP[k - 1];
    if (h <= h1) {
      const t = (h - h0) / Math.max(1e-6, h1 - h0);
      return c0.map((v, i) => v + (c1[i] - v) * t);
    }
  }
  return RAMP[RAMP.length - 1][1];
}

function drawMap() {
  if (!state.data) return;
  const m = state.data.map;
  const cv = $("#map");
  const px = m.size * m.cell;
  cv.width = px; cv.height = px;
  const ctx = cv.getContext("2d");
  const img = ctx.createImageData(px, px);
  const H = (i, j) => m.heights[Math.min(m.size - 1, Math.max(0, j)) * m.size + Math.min(m.size - 1, Math.max(0, i))];
  const colors = {};
  for (const [id, l] of Object.entries(m.legend)) colors[id] = hexToRgb(l.color);

  for (let j = 0; j < m.size; j++) {
    for (let i = 0; i < m.size; i++) {
      const h = H(i, j);
      const base = state.mode === "biomes" ? colors[m.biomes[j * m.size + i]] : reliefColor(h);
      // Hillshade, light from the north-west.
      const slope = (H(i + 1, j) - H(i - 1, j)) + (H(i, j + 1) - H(i, j - 1));
      const shade = Math.max(0.55, Math.min(1.45, 1 + slope * 0.045));
      const rgb = base.map((v) => Math.max(0, Math.min(255, v * shade)));
      for (let dy = 0; dy < m.cell; dy++) {
        for (let dx = 0; dx < m.cell; dx++) {
          const o = ((j * m.cell + dy) * px + (i * m.cell + dx)) * 4;
          img.data[o] = rgb[0]; img.data[o + 1] = rgb[1]; img.data[o + 2] = rgb[2]; img.data[o + 3] = 255;
        }
      }
    }
  }
  ctx.putImageData(img, 0, 0);

  const toPx = (x, z) => [x - m.x0, z - m.z0];
  const inside = ([a, b]) => a >= 0 && b >= 0 && a < px && b < px;

  // Structures
  ctx.font = "bold 9px system-ui, sans-serif";
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  for (const st of state.data.analysis.structures) {
    const p = toPx(st.x, st.z);
    if (!inside(p)) continue;
    const [letter, color] = STRUCT_ICON[st.kind] || ["?", "#999"];
    ctx.beginPath(); ctx.arc(p[0], p[1], 7, 0, Math.PI * 2);
    ctx.fillStyle = color; ctx.fill();
    ctx.lineWidth = 1.5; ctx.strokeStyle = "rgba(0,0,0,.7)"; ctx.stroke();
    ctx.fillStyle = "#111"; ctx.fillText(letter, p[0], p[1] + 0.5);
  }
  // Spawn
  const sp = toPx(state.data.analysis.spawn.x, state.data.analysis.spawn.z);
  if (inside(sp)) {
    ctx.fillStyle = "#fff"; ctx.strokeStyle = "#000"; ctx.lineWidth = 3;
    ctx.font = "bold 14px system-ui, sans-serif";
    ctx.strokeText("★", sp[0], sp[1]); ctx.fillText("★", sp[0], sp[1]);
  }
  // Suggested site
  const s = state.data.suggestions[state.current];
  if (s) {
    const p = toPx(s.site.x, s.site.z);
    if (inside(p)) {
      ctx.save(); ctx.translate(p[0], p[1]); ctx.rotate(Math.PI / 4);
      ctx.fillStyle = "#f2c14e"; ctx.strokeStyle = "#1b1e24"; ctx.lineWidth = 2;
      ctx.fillRect(-6, -6, 12, 12); ctx.strokeRect(-6, -6, 12, 12);
      ctx.restore();
    }
  }
  // The player's point
  const me = toPx(state.data.input.x, state.data.input.z);
  ctx.lineWidth = 4; ctx.strokeStyle = "rgba(0,0,0,.6)";
  ctx.beginPath(); ctx.arc(me[0], me[1], 8, 0, Math.PI * 2); ctx.stroke();
  ctx.lineWidth = 2; ctx.strokeStyle = "#fff";
  ctx.beginPath(); ctx.arc(me[0], me[1], 8, 0, Math.PI * 2); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(me[0] - 13, me[1]); ctx.lineTo(me[0] - 4, me[1]);
  ctx.moveTo(me[0] + 4, me[1]); ctx.lineTo(me[0] + 13, me[1]);
  ctx.moveTo(me[0], me[1] - 13); ctx.lineTo(me[0], me[1] - 4);
  ctx.moveTo(me[0], me[1] + 4); ctx.lineTo(me[0], me[1] + 13); ctx.stroke();
}

function mapPoint(ev) {
  const m = state.data.map;
  const cv = $("#map");
  const r = cv.getBoundingClientRect();
  const scale = cv.width / r.width;
  const bx = Math.floor((ev.clientX - r.left) * scale);
  const bz = Math.floor((ev.clientY - r.top) * scale);
  const i = Math.min(m.size - 1, Math.max(0, Math.floor(bx / m.cell)));
  const j = Math.min(m.size - 1, Math.max(0, Math.floor(bz / m.cell)));
  return { x: m.x0 + bx, z: m.z0 + bz, i, j, left: ev.clientX - r.left, top: ev.clientY - r.top, w: r.width };
}

function setupMapEvents() {
  const cv = $("#map");
  const tip = $("#tooltip");
  cv.addEventListener("mousemove", (ev) => {
    if (!state.data) return;
    const p = mapPoint(ev);
    const m = state.data.map;
    const k = p.j * m.size + p.i;
    const legend = m.legend[m.biomes[k]];
    const near = state.data.analysis.structures.find((s) => Math.hypot(s.x - p.x, s.z - p.z) < 10);
    tip.replaceChildren(
      el("div", {}, el("strong", {}, legend ? legend.label : "?"), ` · Y ≈ ${Math.round(m.heights[k])}`),
      near ? el("div", {}, near.label) : null,
      el("div", { class: "t-coords" }, `X ${p.x} · Z ${p.z} — cliquer pour analyser`),
    );
    tip.hidden = false;
    const flip = p.left > p.w * 0.6;
    tip.style.left = (flip ? p.left - tip.offsetWidth - 12 : p.left + 14) + "px";
    tip.style.top = (p.top + 14) + "px";
  });
  cv.addEventListener("mouseleave", () => (tip.hidden = true));
  cv.addEventListener("click", (ev) => {
    if (!state.data) return;
    const p = mapPoint(ev);
    $("#x").value = p.x; $("#z").value = p.z;
    run();
  });
}

init();
