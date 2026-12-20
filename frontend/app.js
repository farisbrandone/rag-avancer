"use strict";

const $ = (id) => document.getElementById(id);
const SUGGESTIONS = [
  ["ASTM A53", "Quels types de tubes la norme ASTM A53 couvre-t-elle ?"],
  ["API 5L", "Quels procédés de fabrication de tubes soudés l'API 5L décrit-elle ?"],
  ["Acier", "Comment calcule-t-on le carbone équivalent (CE) d'un acier ?"],
  ["Essais", "En quoi consiste l'essai d'aplatissement d'un tube ?"],
];
const STAGES = {
  retrieving: "Recherche des passages dans le catalogue",
  writing: "Rédaction de la réponse",
};
const HISTORY_KEY = "rag-tubes-history";

let turns = [];          // { question, answer, sources, seconds, error, stopped }
let ready = false;
let running = null;      // AbortController de la réponse en cours
let pageCount = 1;
let view = { page: 0, sources: [] };

const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

/* ---------- Rendu Markdown + formules ---------- */
function renderMarkdown(source) {
  const formulas = [];
  const keep = (display) => (_, tex) => {
    formulas.push(katex.renderToString(tex, { displayMode: display, throwOnError: false }));
    return `@@F${formulas.length - 1}@@`;
  };
  const text = source
    .replace(/\\\[([\s\S]+?)\\\]/g, keep(true))
    .replace(/\$\$([\s\S]+?)\$\$/g, keep(true))
    .replace(/\\\(([\s\S]+?)\\\)/g, keep(false));
  const html = marked.parse(text, { gfm: true, breaks: true })
    .replace(/@@F(\d+)@@/g, (whole, i) => formulas[i] ?? whole);
  // Nettoyage en dernier : il couvre aussi les formules réinsérées.
  return DOMPurify.sanitize(html, { FORBID_TAGS: ["img", "form", "input", "button", "style"] });
}

/* ---------- Historique ---------- */
function saveHistory() {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(turns.slice(-30)));
  } catch { /* stockage plein ou bloqué : la discussion reste utilisable */ }
}
function loadHistory() {
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_KEY));
    return Array.isArray(saved) ? saved : [];
  } catch { return []; }
}

/* ---------- Échanges ---------- */
function createTurn(turn) {
  const root = el("article", "turn");
  const stage = el("p", "stage");
  stage.setAttribute("role", "status");
  const answer = el("div", "answer");
  const sources = el("div", "sources");
  const failure = el("p", "failure");
  failure.setAttribute("role", "alert");
  const foot = el("div", "foot");
  root.append(el("h2", "ask", turn.question), stage, answer, failure, sources, foot);

  const copy = el("button", "quiet", "Copier");
  copy.type = "button";
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(turn.answer);
      copy.textContent = "Copié";
    } catch { copy.textContent = "Copie refusée"; }
    setTimeout(() => (copy.textContent = "Copier"), 1500);
  };
  const retry = el("button", "quiet", "Reposer la question");
  retry.type = "button";
  retry.onclick = () => ask(turn.question);
  const time = el("span");
  foot.append(copy, retry, time);

  const ui = { root };
  ui.setStage = (name) => {
    stage.hidden = !name;
    stage.textContent = name ? STAGES[name] : "";
  };
  ui.drawAnswer = () => { answer.innerHTML = renderMarkdown(turn.answer); };
  ui.drawSources = () => {
    sources.replaceChildren();
    sources.hidden = !turn.sources.length;
    if (sources.hidden) return;
    sources.append("Pages consultées :");
    for (const page of new Set(turn.sources.map((s) => s.page))) {
      const button = el("button", "source", `PDF p. ${page}`);
      button.type = "button";
      button.setAttribute("aria-pressed", "false");
      button.onclick = () => openPage(page, turn.sources, button);
      sources.append(button);
    }
  };
  ui.firstSource = () => sources.querySelector("button");
  ui.finish = () => {
    ui.setStage(null);
    failure.hidden = !turn.error && !turn.stopped;
    failure.textContent = turn.error || (turn.stopped ? "Réponse interrompue." : "");
    foot.hidden = false;
    copy.hidden = !turn.answer;
    time.textContent = turn.seconds ? `${String(turn.seconds).replace(".", ",")} s` : "";
  };

  failure.hidden = foot.hidden = true;
  ui.setStage(null);
  ui.drawAnswer();
  ui.drawSources();
  $("thread").append(root);
  return ui;
}

async function* readEvents(body) {
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const [event, data] = block.split("\n");
      yield { type: event.slice(7), data: JSON.parse(data.slice(6)) };
    }
  }
}

const scroller = $("scroll");
const nearBottom = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 90;
const toBottom = () => { scroller.scrollTop = scroller.scrollHeight; };

async function ask(question) {
  if (running || !ready) return;
  const controller = (running = new AbortController());
  const turn = { question, answer: "", sources: [], seconds: null, error: null, stopped: false };
  turns.push(turn);
  const ui = createTurn(turn);
  ui.setStage("retrieving");
  refresh();
  toBottom();

  // Un seul rendu par image, même si les mots arrivent plus vite.
  let frame = 0;
  const draw = () => {
    frame = 0;
    const follow = nearBottom();
    ui.drawAnswer();
    if (follow) toBottom();
  };

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      signal: controller.signal,
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      turn.error = body.error || "Le serveur a refusé la question. Réessayez.";
    } else {
      let complete = false;
      for await (const { type, data } of readEvents(response.body)) {
        if (type === "status") ui.setStage(data.stage);
        else if (type === "sources") {
          turn.sources = data;
          const follow = nearBottom();
          ui.drawSources();
          if (innerWidth > 1000) ui.firstSource()?.click();
          if (follow) toBottom();
        } else if (type === "token") {
          if (!turn.answer) ui.setStage(null);
          turn.answer += data.text;
          frame ||= requestAnimationFrame(draw);
        } else if (type === "error") { turn.error = data.message; complete = true; }
        else if (type === "done") { turn.seconds = data.seconds; complete = true; }
      }
      if (!complete) turn.error = "La connexion s'est coupée avant la fin de la réponse. Réessayez.";
    }
  } catch (error) {
    if (error.name === "AbortError") turn.stopped = true;
    else turn.error = "Le serveur ne répond pas. Vérifiez qu'il est lancé, puis réessayez.";
  }

  cancelAnimationFrame(frame);
  const follow = nearBottom();
  ui.drawAnswer();
  ui.finish();
  if (follow) toBottom();
  running = null;
  saveHistory();
  refresh();
}

/* ---------- Visionneuse ---------- */
function openPage(page, sources, button) {
  view = { page, sources };
  document.querySelectorAll('.source[aria-pressed="true"]')
    .forEach((b) => b.setAttribute("aria-pressed", "false"));
  button?.setAttribute("aria-pressed", "true");
  $("viewer").hidden = false;
  $("layout").classList.add("with-viewer");
  drawPage();
}
function drawPage() {
  const { page } = view;
  const cited = view.sources.filter((s) => s.page === page);
  $("page-label").textContent = `Page ${page} / ${pageCount}`;
  $("page-image").src = `/api/pages/${page}.png`;
  $("page-image").alt = `Page ${page} du catalogue`;
  $("open-pdf").href = `/api/document#page=${page}`;
  $("prev").disabled = page <= 1;
  $("next").disabled = page >= pageCount;

  // Deux passages peuvent se recouvrir : chaque rectangle n'est tracé qu'une fois.
  const boxes = new Map(cited.flatMap((s) => s.boxes).map((b) => [b.join(), b]));
  $("marks").replaceChildren(...[...boxes.values()].map(([x0, y0, x1, y1]) => {
    const mark = el("div", "mark");
    mark.style.cssText =
      `left:${x0 * 100}%;top:${y0 * 100}%;width:${(x1 - x0) * 100}%;height:${(y1 - y0) * 100}%`;
    return mark;
  }));

  const excerpts = $("excerpts");
  excerpts.replaceChildren();
  excerpts.scrollTop = 0;
  if (cited.length) {
    excerpts.append(el("h2", "", cited.length > 1 ? "Passages trouvés sur cette page" : "Passage trouvé sur cette page"));
    for (const text of new Set(cited.map((s) => s.excerpt))) excerpts.append(el("blockquote", "", text));
  } else {
    excerpts.append(el("p", "", "Cette page n'a pas servi à la réponse."));
  }
}
function turnPage(step) {
  const page = view.page + step;
  if (page < 1 || page > pageCount) return;
  view.page = page;
  drawPage();
}
function closeViewer() {
  $("viewer").hidden = true;
  $("layout").classList.remove("with-viewer");
  document.querySelector('.source[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
}
$("prev").onclick = () => turnPage(-1);
$("next").onclick = () => turnPage(1);
$("close").onclick = closeViewer;
$("zoom").onclick = () => {
  const zoomed = $("sheet").classList.toggle("zoomed");
  $("zoom").setAttribute("aria-pressed", zoomed);
  $("zoom").textContent = zoomed ? "Réduire" : "Agrandir";
  const mark = $("marks").firstElementChild;
  if (zoomed && mark) mark.scrollIntoView({ block: "center", inline: "center" });
};
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !$("viewer").hidden) closeViewer();
});

/* ---------- Saisie ---------- */
const input = $("question");
function refresh() {
  $("welcome").hidden = turns.length > 0;
  $("reset").hidden = !turns.length || Boolean(running);
  $("send").textContent = running ? "Arrêter" : "Envoyer";
  $("send").disabled = !running && (!ready || !input.value.trim());
  document.querySelectorAll(".suggestions button").forEach((b) => (b.disabled = !ready));
}
function fitInput() {
  input.style.height = "auto";
  input.style.height = `${input.scrollHeight + 2}px`;
}
input.addEventListener("input", () => { fitInput(); refresh(); });
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!running) $("composer").requestSubmit();
  }
});
$("composer").addEventListener("submit", (event) => {
  event.preventDefault();
  if (running) return running.abort();
  const question = input.value.trim();
  if (!question || !ready) return;
  input.value = "";
  fitInput();
  ask(question);
});
$("reset").onclick = () => {
  turns = [];
  $("thread").replaceChildren();
  closeViewer();
  saveHistory();
  refresh();
  input.focus();
};

/* ---------- Thème ---------- */
const root = document.documentElement;
const labelTheme = () => {
  $("theme").textContent = root.dataset.theme === "dark" ? "Thème clair" : "Thème sombre";
};
$("theme").onclick = () => {
  root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("theme", root.dataset.theme);
  labelTheme();
};

/* ---------- État du moteur ---------- */
async function checkHealth() {
  const status = $("status");
  let state = "error", text = "Serveur injoignable";
  try {
    const health = await (await fetch("/api/health")).json();
    pageCount = health.pages;
    state = health.status;
    text = { loading: "Démarrage du moteur", ready: "Moteur prêt" }[state] || health.error;
  } catch { /* on garde « Serveur injoignable » */ }
  ready = state === "ready";
  status.dataset.state = state;
  if (status.textContent !== text) status.textContent = text;
  refresh();
  setTimeout(checkHealth, ready ? 20000 : 1500);
}

for (const [label, question] of SUGGESTIONS) {
  const button = el("button");
  button.type = "button";
  button.append(el("b", "", label), el("span", "", question));
  button.onclick = () => ask(question);
  const item = el("li");
  item.append(button);
  $("suggestions").append(item);
}
turns = loadHistory();
for (const turn of turns) createTurn(turn).finish();
labelTheme();
refresh();
toBottom();
checkHealth();
