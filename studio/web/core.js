// Small helpers shared by every screen.
export const $ = (id) => document.getElementById(id);
export const pause = (ms) => new Promise((done) => setTimeout(done, ms));

/** What is typed but not saved: kept for each project, and when the page is loaded again. */
class Drafts {
  constructor() { try { this.all = new Map(JSON.parse(sessionStorage.getItem("drafts") ?? "[]")); } catch { this.all = new Map(); } }
  key(id) { const [, screen, project] = location.hash.split("/"); return `${screen === "p" ? project : ""}|${id}`; }
  has(id) { return this.all.has(this.key(id)); }
  get(id) { return this.all.get(this.key(id))?.value; }
  /** saved: the text it started from, to notice that somebody else changed it since. */
  set(id, value, saved) { this.all.set(this.key(id), { value, saved: this.all.get(this.key(id))?.saved ?? saved }); this.keep(); }
  delete(id) { this.all.delete(this.key(id)); this.keep(); }
  older(id, saved) { const from = this.all.get(this.key(id))?.saved; return from !== undefined && from !== saved; }
  starting(prefix) { return [...this.all.keys()].some((key) => key.startsWith(this.key(prefix))); }
  keep() { try { sessionStorage.setItem("drafts", JSON.stringify([...this.all])); } catch { /* full: kept until the page closes */ } }
}
export const app = { data: null, texts: {}, language: "en", drafts: new Drafts() };

/** h("div.card", { onclick }, child, "text"): text is never read as HTML. */
export function h(tag, props = {}, ...children) {
  if (typeof props !== "object" || props === null || props instanceof Node || Array.isArray(props)) {
    children.unshift(props);
    props = {};
  }
  const [name, ...classes] = tag.split(".");
  const node = document.createElement(name || "div");
  if (classes.length) node.className = classes.join(" ");
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "style") for (const [rule, size] of Object.entries(value)) node.style.setProperty(rule, size);
    else if (key in node && key !== "list" && !key.startsWith("aria")) node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(4).filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}

export function t(key, values = {}) {
  let text = app.texts[key] ?? key;
  for (const [name, value] of Object.entries(values)) text = text.replaceAll(`{${name}}`, value);
  return text;
}

export const money = (amount) => new Intl.NumberFormat(app.language, {
  style: "currency", currency: "USD", currencyDisplay: "narrowSymbol", minimumFractionDigits: amount % 1 ? 2 : 0, maximumFractionDigits: amount < 1 ? 3 : 2,
}).format(amount);

/** The amount, with its value in euros if the user wants it. */
export function moneys(amount) {
  const rate = app.data?.settings?.usd_per_euro;
  if (!rate || !amount) return money(amount);
  const euros = new Intl.NumberFormat(app.language, { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(amount / rate);
  return `${money(amount)} (≈ ${euros})`;
}

export const clock = (seconds) => `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(1).padStart(4, "0")}`;
export const languageBox = (change) => h("select", { "aria-label": t("language"), style: { width: "auto" }, onchange: (event) => change(event.target.value) },
  Object.entries(app.data?.languages ?? { en: "English" }).map(([id, name]) => h("option", { value: id, lang: id, selected: id === app.language }, name)));

// The length of the whole film: usual ones, or « 1:20 », « 80 », « 1 min 20 ».
const LENGTHS = [15, 30, 45, 60, 90, 120, 180, 300, 600];
export function lengthText(seconds) {
  const minutes = Math.floor(seconds / 60), rest = Math.round((seconds - minutes * 60) * 10) / 10;
  return minutes ? `${minutes} min${rest ? ` ${rest} s` : ""}` : `${rest} s`;
}
export function readLength(text) {
  const found = String(text).trim().toLowerCase().replace(",", ".").match(/^(?:(\d+)\s*(?:min(?:utes?)?|m|:)\s*)?(\d+(?:\.\d+)?)?\s*(?:s|sec|secondes?|seconds?)?$/);
  if (!found || (found[1] === undefined && found[2] === undefined)) return null;
  const seconds = Number(found[1] ?? 0) * 60 + Number(found[2] ?? 0);
  return seconds >= 5 && seconds <= 7200 ? seconds : null;
}
/** onchange receives seconds, or null while what is typed is not a length. */
export function lengthBox(seconds, onchange) {
  const own = h("input", { "aria-label": t("length_other"), placeholder: "1:20", hidden: seconds !== null, style: { width: "110px" }, oninput: () => onchange(readLength(own.value)) });
  const known = [...new Set([...LENGTHS, ...(seconds ? [seconds] : [])])].sort((a, b) => a - b);
  const list = h("select", { "aria-label": t("film_length"), style: { width: "auto" }, onchange: () => {
    own.hidden = list.value !== "other";
    if (own.hidden) onchange(Number(list.value)); else { onchange(readLength(own.value)); own.focus(); }
  } }, known.map((one) => h("option", { value: String(one), selected: one === seconds }, lengthText(one))), h("option", { value: "other", selected: seconds === null }, t("length_other")));
  return h("span.row", list, own);
}

export const kindOf = (element) => element.split(":")[0];
export const partOf = (element) => element.split(":")[1] ?? "";

export function nameOf(element) {
  const kind = kindOf(element), item = app.data?.project?.elements[element];
  if (kind === "character" || kind === "location") return item?.data?.name || partOf(element);
  return t(`kind_${kind}`, { n: partOf(element) });
}

/** Will this clip, or this shot in its final quality, be made by a paid AI? */
export function paidClip(element) {
  const { project, ais } = app.data, n = partOf(element), { versions, current } = project.elements[`clip:${n}`] ?? {};
  const maker = kindOf(element) === "final" && versions?.find((version) => version.id === current)?.ai;
  return Boolean(maker ? ais.video.all.find((ai) => ai.id === maker)?.paid : project.video_ais[n]?.paid);
}

export const stepTitle = (step) => step.title?.[app.language] ?? step.title?.en ?? t(`step_${step.id}`);
export const fileUrl = (path) => `/files/${app.data.project.id}/${path.split("/").map(encodeURIComponent).join("/")}`;

export function currentOf(element) {
  const item = app.data.project.elements[element];
  return item?.versions.find((version) => version.id === item.current);
}

export function explain(problem) {
  const details = { ...problem.details };
  if (details.element && app.data?.project) details.element = nameOf(details.element);
  const key = `e_${problem.error}`;
  return app.texts[key] ? t(key, details) : t("e_unknown");
}

let toastTimer;
export function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("shown");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("shown"), 6000);
}

/** POST JSON. Shows the problem in plain words and returns null if it is refused. A double click sends it once. */
const sending = new Map();
export function post(url, body = {}) {
  const text = JSON.stringify(body), key = `${url} ${text}`;
  if (!sending.has(key)) sending.set(key, send(url, text).finally(() => sending.delete(key)));
  return sending.get(key);
}

async function send(url, body) {
  let response;
  try {
    response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body });
  } catch { toast(t("not_sent")); return null; }
  const answer = await response.json().catch(() => ({ error: "unknown" }));
  if (!response.ok) { toast(explain(answer)); return null; }
  return answer;
}

export const act = (action, body) => post(`/api/projects/${app.data.project.id}/do/${action}`, body);

export function dialog(...children) {
  const box = $("dialog");
  box.replaceChildren(...children.flat().filter(Boolean));
  if (!box.open) box.showModal();
  return box;
}
export const closeDialog = () => $("dialog").close();

export function confirmBox(text, label, action) {
  dialog(h("p", text), h("div.actions", h("button.main", { onclick: () => { closeDialog(); action(); } }, label),
    h("button.plain", { onclick: closeDialog }, t("cancel"))));
}

/** A text box that keeps what is typed when the screen is drawn again. */
export function field(id, saved, props = {}) {
  const node = h(props.rows ? "textarea" : "input", { ...props, id });
  node.value = app.drafts.get(id) ?? saved ?? "";
  node.addEventListener("input", () => {
    if (node.value === (saved ?? "")) app.drafts.delete(id); else app.drafts.set(id, node.value, saved ?? "");
  });
  return node;
}
export const typed = (id, saved = "") => app.drafts.get(id) ?? saved ?? "";
export const forget = (...ids) => ids.forEach((id) => app.drafts.delete(id));

/** Draw again without losing the cursor or the scroll. */
export function redraw(container, ...children) {
  const active = document.activeElement, inside = container.contains(active) && active !== container, id = inside ? active.id : null;
  const alike = (node) => [...container.querySelectorAll(node.tagName)].filter((one) => one.textContent === node.textContent && one.ariaLabel === node.ariaLabel);
  const rank = inside && !id ? alike(active).indexOf(active) : -1;
  const place = id && "selectionStart" in active ? [active.selectionStart, active.selectionEnd] : null, scroll = container.scrollTop;
  container.replaceChildren(...children.flat(3).filter(Boolean));
  container.scrollTop = scroll;
  const again = id ? document.getElementById(id) : rank >= 0 ? alike(active)[rank] : null;     // a button used with the keyboard
  if (again) { again.focus({ preventScroll: true }); if (place?.[0] != null) try { again.setSelectionRange(...place); } catch { /* number */ } }
}

export function icon(name) {
  const paths = {
    mic: "M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm6-3a6 6 0 0 1-12 0M12 18v3", check: "M5 13l4 4L19 7",
    lock: "M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z", play: "M8 5v14l11-7z", pause: "M8 5v14M16 5v14", left: "M15 5l-7 7 7 7",
    right: "M9 5l7 7-7 7", close: "M6 6l12 12M18 6L6 18", up: "M6 15l6-6 6 6", hold: "M9 6v12M15 6v12", more: "M12 5v14M5 12h14",
  };
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", `icon ${name}`);
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}

/** Show the price, or exactly what is missing, before any paid creation. */
export function showQuote(quote, launch) {
  const links = quote.missing.map((name) => h("a", { href: linkTo(name), onclick: closeDialog }, nameOf(name)));
  const pretend = quote.lines.every((line) => !line.price || line.ai?.startsWith("simulator"));
  dialog(h("h2", quote.missing.length ? t("paid_blocked") : t("paid_title")),
    h("p", quote.lines.filter((line) => line.price).map((line) => `${nameOf(line.element)} : ${moneys(line.price)}`).join(", ")),
    quote.missing.length ? h("p", t("paid_missing"), " ", links.flatMap((link, i) => (i ? [", ", link] : [link]))) : null,
    h("p.quiet", t(quote.too_expensive ? "paid_over" : "paid_left", { left: moneys(quote.left) })),
    pretend ? h("p.quiet", t("paid_pretend")) : null,
    h("div.actions", quote.id ? h("button.accent", { onclick: async () => { closeDialog(); await launch(quote.id); } },
      t("paid_launch", { price: moneys(quote.price) })) : null, h("button.plain", { onclick: closeDialog }, t("stay"))));
}

export async function create(elements, options = {}) {
  const answer = await act("create", { elements, ...options });
  if (answer?.quote && answer.jobs?.length) toast(t("free_started", { n: answer.jobs.length }));
  if (answer?.quote) showQuote(answer.quote, (id) => act("approve", { id }));
  return answer;
}

export function linkTo(element) {
  const project = app.data.project;
  for (const phase of project.phases) for (const step of phase.steps) {
    if (!step.check && step.elements.includes(element)) return `#/p/${project.id}/${step.id}/${encodeURIComponent(element)}`;
  }
  return `#/p/${project.id}`;
}

/** Save a text, after showing what it would make outdated. */
export async function save(element, data, done = () => {}) {
  const run = async () => { const answer = await act("write", { element, data }); if (answer) done(answer); };
  if (!app.data.project.elements[element]) return run();
  const effect = await act("impact", { element, data });
  if (!effect) return;
  if (!effect.redo.length) return run();
  dialog(h("h2", t("back_title", { name: nameOf(element) })), h("p", t("back_redo"), " ", effect.redo.map(nameOf).join(", ")),
    h("p.quiet", t("back_same", { n: effect.same.length }), " ", effect.price ? t("back_price", { price: moneys(effect.price) }) : "",
      " ", t("back_kept")),
    h("div.actions", h("button.main", { onclick: () => { closeDialog(); run(); } }, t("back_do")),
      h("button.plain", { onclick: closeDialog }, t("stay"))));
}

export async function importFile(element, accept) {
  const input = h("input", { type: "file", accept });
  input.addEventListener("change", async () => {
    if (!input.files[0]) return;
    const response = await fetch(`/api/projects/${app.data.project.id}/import/${encodeURIComponent(element)}?name=${encodeURIComponent(input.files[0].name)}`,
      { method: "POST", body: input.files[0] }).catch(() => null);
    if (!response?.ok) toast(response ? explain(await response.json()) : t("not_sent"));
  });
  input.click();
}
