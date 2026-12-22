// The page: where we are, the updates from the Studio, the home screen and the conversation.
import { $, act, app, closeDialog, confirmBox, dialog, explain, h, icon, languageBox, lengthBox, lengthText, money, linkTo, moneys, nameOf, paidClip, pause, post, redraw, stepTitle, t, toast } from "./core.js";
import { Microphone } from "./mic.js";
import { jobsPanel, stepScreen } from "./steps.js";
import { installLine, toolsScreen } from "./tools.js";
import { Watch } from "./watch.js";

let shownAt = Date.now() / 1000, place = null, shell = null, watch = null, drawn = {}, poll = null, mic = null;
let known = { version: -1, claude: "" };

function where() {
  const [screen = "", project, step, element] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  if (screen === "p" && project) return { screen: step === "watch" ? "watch" : "project", project, step, element };
  return { screen: screen === "tools" ? "tools" : "home", project: screen === "tools" ? project : undefined };
}

async function useLanguage(language) {
  if (app.language === language && app.texts.title) return;
  app.language = language;
  const read = async (name) => (await fetch(`/web/locales/${name}.json`)).json();
  app.texts = language === "en" ? await read("en") : { ...await read("en"), ...await read(language) };      // not translated yet: in English
  document.documentElement.lang = language;
  shell = null;
  watch?.close();
  watch = null;
}

const stateOf = () => (app.closed ? "closed" : app.data?.claude ?? "disconnected");
function claudeState() {
  const state = stateOf();
  return h("span.row", h(`span.state.${state}`, { role: "status" }, state === "closed" ? t("studio_closed") : t(`claude_${state}`)),
    ["not_listening", "disconnected"].includes(state)
      ? h("button.tiny", { onclick: async () => { const done = await post("/api/restart-claude"); if (done) toast(t(done.ok ? "restarting" : "restart_failed")); } }, t("restart")) : null);
}

function spentLine(project) {
  return h("a.button", { href: `#/tools/${project.id}`, title: t("tools_budget") }, t("spent"), " ",
    h("strong", `${money(project.spent)} ${t("of")} ${money(project.budget.max)}`), project.pretend ? h("span.quiet.small", t("pretend")) : null);
}

// --- Home -----------------------------------------------------------------------------------------
function shape(video) {
  const kind = { "9:16": "vertical", "4:5": "vertical", "16:9": "horizontal", "1:1": "square" }[video.ratio];
  return `${lengthText(video.duration_s)}, ${t(kind)}`;
}

/** Change the length at any time. The shots only follow if the user asks Claude for it. */
function changeLength(project) {
  let wanted = project.video.duration_s;
  dialog(h("h2", t("film_length")), lengthBox(wanted, (seconds) => { wanted = seconds; }), h("div.actions",
    h("button.main", { onclick: async () => {
      if (!wanted) return toast(t("e_bad_length"));
      closeDialog();
      const done = await act("project_settings", { duration_s: wanted });
      if (!done) return;
      if (!done.shots_s || Math.abs(done.shots_s - wanted) <= wanted * 0.05) return toast(t("saved"));
      confirmBox(t("length_fit", { now: lengthText(done.shots_s), wanted: lengthText(wanted) }), t("length_fit_yes"),
        () => say(t("length_fit_words", { wanted: lengthText(wanted) })));
    } }, t("save")), h("button", { onclick: closeDialog }, t("cancel"))));
}

async function begin() {
  const idea = (app.drafts.get("idea-box") ?? "").trim();
  if (!idea) return toast(t("e_text"));
  const length = app.drafts.has("length") ? app.drafts.get("length") : usualLength(app.data);
  if (!length) return toast(t("e_bad_length"));
  const made = await post("/api/projects", { idea, language: app.language, template: app.drafts.get("template"), duration_s: length });
  if (made) { app.drafts.delete("idea-box"); app.drafts.delete("length"); location.hash = `#/p/${made.id}`; }
}

const usualLength = (data) => (data.templates.find((one) => one.id === app.drafts.get("template")) ?? data.templates[0])?.duration_s ?? 45;

function home(data) {
  const box = h("textarea", { id: "idea-box", rows: 3, placeholder: t("idea_example"), "aria-label": t("what_video"),
    oninput: (event) => app.drafts.set("idea-box", event.target.value) });
  box.value = app.drafts.get("idea-box") ?? "";
  const chosen = app.drafts.get("template") ?? data.templates[0]?.id;
  const template = h("select", { "aria-label": t("template"), style: { width: "auto" }, onchange: (event) => { app.drafts.set("template", event.target.value); if (!app.drafts.has("length")) draw(); } },
    data.templates.map((one) => h("option", { value: one.id, selected: one.id === chosen }, one.name[app.language] ?? one.name.en)));
  return [h("h1", t("what_video")), box,
    h("div.actions", h("button.accent", { onclick: begin }, t("lets_go")), h("label.row", h("span", t("length")), lengthBox(app.drafts.has("length") ? app.drafts.get("length") : usualLength(data), (seconds) => app.drafts.set("length", seconds))), template, h("p.quiet.small", { style: { flex: "1 1 300px" } }, t("home_note"))),
    data.settings.welcomed ? null : h("div.panel.row", h("p", t("rights_note")),
      h("button.push", { onclick: () => post("/api/tools", { welcomed: true }) }, t("understood"))),
    h("h2", t("your_projects")),
    data.projects.length ? data.projects.map((project) => h("div.project-line",
      h("div", h("a", { href: `#/p/${project.id}` }, project.title), h("p.quiet.small", shape(project.video), " · ",
        project.progress.finished ? t("finished") : [project.progress.step_number
          ? `${t("step_of", { n: project.progress.step_number, total: project.progress.steps })} : ` : "", t(`step_${project.progress.step}`)])),
      h("span.quiet", `${t("spent")} ${money(project.spent)}`),
      h("button.tiny", { onclick: () => confirmBox(t("archive_ask"), t("archive"), () => post(`/api/projects/${project.id}/archive`)) }, t("archive"))))
      : h("p.quiet", t("no_project"))];
}

// --- Steps on the left ----------------------------------------------------------------------------
function badge(step) {
  const paid = step.elements.some((element) => /^(clip|final):/.test(element) && paidClip(element));
  if (step.active) return h("span.badge", step.total > 1 ? t("badge_part", { n: step.made, total: step.total }) : t("badge_active"));
  if (step.failed) return h("span.badge.warn", t("badge_failed", { n: step.failed }));
  if (step.redo) return h("span.badge.warn", t("badge_redo", { n: step.redo }));
  if (step.check) return null;
  if (step.review) return h("span.badge.warn", t("badge_review", { n: step.review }));
  if (step.done) return null;
  if (step.made && step.made < step.total) return h("span.badge", t("badge_part", { n: step.made, total: step.total }));
  return paid ? h("span.badge.warn", t("badge_paid")) : h("span.badge", t("badge_open"));
}

function stepsColumn(data) {
  const project = data.project, here = currentStep(project);
  const sign = (step) => {
    if (step.active) return h("span.dot.active");
    if (step.done && !step.redo && !step.review) return icon("check");
    return h(`span.dot${!step.check && (step.review || step.redo || step.failed) ? ".warn" : ""}`);
  };
  return project.phases.map((phase, i) => h("section", h("h2", t("phase", { n: i + 1, name: phase.title?.[app.language] ?? phase.title?.en ?? t(`phase_${phase.id}`) })),
    phase.steps.map((step) => h(`a.step${step.id === here ? ".here" : ""}`,
      { href: `#/p/${project.id}/${step.id}`, "aria-current": step.id === here ? "step" : null }, sign(step), h("span", stepTitle(step)), badge(step)))));
}

const currentStep = (project) => (place.step && project.screens[place.step] ? place.step : project.progress.step);

// --- Conversation -----------------------------------------------------------------------------------
function context() {
  const project = app.data.project;
  if (!project) return { language: app.language };
  if (watch) return { ...watch.context(), language: app.language };
  const element = place.element;
  const shot = element && /^(shot|image|voice|clip|final):\d+$/.test(element) ? Number(element.split(":")[1]) : undefined;
  return { step: currentStep(project), screen: project.screens[currentStep(project)], element, shot, language: app.language };
}

async function say(text) {
  const words = text.trim();
  if (!words) return;
  const box = $("chat-box"), typed = box?.value.trim() === words;       // emptied at once: what is typed next is not lost
  if (typed) { box.value = ""; app.drafts.delete("chat-box"); }
  const sent = await post("/api/messages", { text: words, project: place.project, context: context(), picture: watch?.picture() });
  if (!sent && typed && !$("chat-box")?.value) { app.drafts.set("chat-box", words); if ($("chat-box")) $("chat-box").value = words; }
}

function approval(card) {
  const names = (card.elements ?? card.redo ?? []).map(nameOf).join(", ");
  return h("div.card", h("strong", t(card.kind === "spend" ? "card_spend" : "card_change")),
    card.kind === "change" ? h("p", nameOf(card.element), h("br"), h("span.quiet", t("back_redo"), " ", names)) : h("p", names),
    card.price ? h("p", h("strong", moneys(card.price))) : null,
    h("div.actions", h("button.accent.tiny", { onclick: () => act("answer_approval", { id: card.id, yes: true }) },
      card.kind === "spend" ? t("paid_launch", { price: money(card.price) }) : t("accept")),
    h("button.tiny", { onclick: () => act("answer_approval", { id: card.id, yes: false }) }, t("refuse"))));
}

function messages(data) {
  const nodes = [], last = data.messages.at(-1);
  for (const message of data.messages) {
    nodes.push(h("p.user", message.text));
    if (message.reply !== null) nodes.push(h("p.claude", message.reply));
    else nodes.push(h("p.note", t(message.delivered_at ? "working" : "waiting")));
  }
  if (last?.reply && last.choices.length) nodes.push(h("div.actions", last.choices.map((choice) => h("button.tiny", { onclick: () => say(choice) }, choice))));
  for (const card of data.project?.approvals ?? []) nodes.push(approval(card));
  return nodes.length ? nodes : [h("p.note", t("empty"))];
}

async function dictate(button) {
  if (mic) { mic.close(); mic = null; button.classList.remove("on"); return; }
  button.classList.add("on");
  toast(t("mic_loading"));
  mic = new Microphone({ once: true, onsentence: ({ text }) => {
    mic = null;
    $("chat-mic")?.classList.remove("on");
    if (text) say(text); else toast(t("heard_nothing"));
  } });
  try { await mic.open(); toast(t("listening")); } catch (error) {
    mic = null;
    button.classList.remove("on");
    if (error.message !== "dictation") toast(t("mic_refused"));
  }
}

function chat() {
  const box = h("textarea", { id: "chat-box", rows: 2, placeholder: t("placeholder"), "aria-label": t("placeholder"),
    oninput: (event) => app.drafts.set("chat-box", event.target.value),
    onkeydown: (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); say(event.target.value); }
    } });
  box.value = app.drafts.get("chat-box") ?? "";
  const list = h("div.messages", { "aria-live": "polite" });
  const node = h("section.panel.chat", { "aria-label": "Claude" }, h("h2", "Claude"), list,
    h("div.speakline", box, h("button.mic", { id: "chat-mic", "aria-label": t("speak"), title: t("speak"),
      onclick: (event) => dictate(event.currentTarget) }, icon("mic"))));
  let mark = "";
  node.update = (data) => {
    const now = JSON.stringify([data.messages, data.project?.approvals]);
    if (now === mark) return;
    mark = now;
    list.replaceChildren(...messages(data));
    list.scrollTop = list.scrollHeight;
  };
  return node;
}

// --- Drawing -----------------------------------------------------------------------------------------
const busyWith = (container) => (container.contains(document.activeElement) && document.activeElement.tagName === "SELECT")
  || [...container.querySelectorAll("audio, video[controls]")].some((media) => !media.paused);

/** Draw a part again only if what it shows has changed. */
function part(name, container, signature, build, gentle = false) {
  const mark = JSON.stringify(signature);
  if (drawn[name] === mark) return;
  if (gentle && drawn[name] && drawn[name].startsWith(mark.slice(0, 1)) && busyWith(container)) { setTimeout(draw, 700); return; }
  drawn[name] = mark;
  redraw(container, build());
}

/** The page follows the progress of the project, until somebody uses a step: then this step stays open. */
function stay() {
  if (place.step || !app.data.project) return;
  place.step = currentStep(app.data.project);
  history.replaceState(null, "", `#/p/${place.project}/${place.step}`);
}

function install(...nodes) {
  $("app").replaceChildren(...nodes);
  drawn = {};
  return nodes;
}

function draw() {
  const data = app.data;
  if (!data || !app.texts.title) return;
  const back = () => h("a", { href: "#/" }, t("projects"));
  if (place.screen === "home") {
    if (!data.projects) return;
    shell ??= install(h("header.top"), h("main.home"));
    part("top", shell[0], [stateOf()], () => [h("h1", "Studio"), h("span.push"), languageBox((language) => post("/api/tools", { language })), h("a", { href: "#/tools" }, t("tools_budget")), claudeState()]);
    part("home", shell[1], [data.projects, data.settings], () => home(data));
    return;
  }
  if (place.screen === "tools") {
    shell ??= install(h("header.top"), h("main.tools"));
    part("top", shell[0], [stateOf()], () => [back(), h("h1", t("tools_budget")), h("span.push"), claudeState()]);
    const mark = JSON.stringify(Object.entries(data.installs).map(([name, one]) => [name, one.state, one.step]).concat([[data.project?.costs, data.settings.usd_per_euro]]));
    if (drawn.tools !== mark) { drawn.tools = mark; toolsScreen(shell[1], place.project); } else installLine(data.installs);
    return;
  }
  const project = data.project;
  if (!project || project.id !== place.project) return;
  const head = (mark, middle) => part("top", shell[0], [stateOf(), project.title, project.spent, project.budget, project.video, mark],
    () => [mark ? h("a", { href: linkTo(mark) }, t("back_steps")) : back(), h("h1", project.title), middle(), h("span.push"), spentLine(project), claudeState()]);
  if (place.screen === "watch") {
    const stage = project.elements[place.element] ? place.element : project.elements.edit?.current ? "edit" : "animatic";
    if (!watch || watch.stage !== stage) {
      watch?.close();
      watch = new Watch(stage, chat());
      shell = install(h("header.top"), watch.node);
    }
    head(stage, () => watch.tabs());
    watch.update(data);
    return;
  }
  shell ??= install(h("header.top"), h("main.work", h("nav.panel.steps", { "aria-label": t("projects") }),
    h("div.centre", { onfocusin: stay, onpointerdown: stay, oninput: stay }, h("div.screen"), h("div")), chat()));
  const [left, centre, talk] = shell[1].children, step = currentStep(project);
  head("", () => h("button.link", { title: t("change_length"), onclick: () => changeLength(project) }, shape(project.video)));
  part("steps", left, [project.phases, step, project.video_ais, project.shots.map((n) => project.elements[`clip:${n}`]?.current)], () => stepsColumn(data));
  if (left.dataset.step !== step) { left.dataset.step = step; left.querySelector(".here")?.scrollIntoView({ block: "nearest", inline: "center" }); }
  const { progress, updated_at, spent, approvals, reserved, pretend, ...content } = project;
  const here = `${step} ${place.element ?? ""}`;
  if (drawn.here !== here) { drawn.here = here; delete drawn.screen; }
  part("screen", centre.children[0], [content, data.ais], () => stepScreen(data, step, place.element), true);
  part("jobs", centre.children[1], [data.queue], () => jobsPanel(data));
  talk.update(data);
}

function move() {
  const next = where(), other = place?.project !== next.project;
  if (!place || other || next.screen !== place.screen) { shell = null; watch?.close(); watch = null; closeDialog(); }
  place = next;
  if (other || next.screen === "home") { known = { version: -1, claude: "" }; poll?.abort(); }
  draw();
}

/** Claude opened a step for the user. */
function follow(show) {
  if (!show || show.at <= shownAt || !place.project) return;
  shownAt = show.at;
  if (document.activeElement?.closest(".centre") && /^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName)) return;      // somebody is typing here
  const { step, shot, player } = show;
  if (player || show.screen === "watch") {
    if (place.screen !== "watch") location.hash = `#/p/${place.project}/watch`;
    setTimeout(() => watch?.order(player, shot), 600);
  } else if (step) {
    const kind = { images: "image", clips: "clip", sorting: "clip", conversion: "final" }[step];
    location.hash = `#/p/${place.project}/${step}${shot && kind ? `/${kind}:${shot}` : ""}`;
  }
}

window.addEventListener("hashchange", move);
$("dialog").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.isComposing || event.target.tagName !== "INPUT") return;
  event.preventDefault();
  $("dialog").querySelector("button.main")?.click();
});
$("dialog").addEventListener("close", () => $("dialog").classList.remove("wide"));

await useLanguage("en");
move();
while (true) {
  try {
    poll = new AbortController();
    const asked = place.project ?? "";
    const query = new URLSearchParams({ version: known.version, claude: known.claude, project: asked });
    const response = await fetch(`/api/updates?${query}`, { signal: poll.signal });
    if (response.status === 403) { location.reload(); break; }      // the Studio restarted
    const next = await response.json();
    if (asked !== (place.project ?? "")) continue;
    if (!response.ok) { toast(explain(next)); location.hash = "#/"; await pause(300); continue; }
    app.data = next;
    app.closed = false;
    if (next.settings.language) await useLanguage(next.settings.language);
    known = next;
    draw();
    follow(next.show);
  } catch (error) {
    if (error.name === "AbortError") continue;
    if (error instanceof TypeError && /fetch|network/i.test(error.message)) app.closed = true; else console.error(error);
    if (app.closed) draw();
    known = { version: -1, claude: "" };
    await pause(1000);
  }
}
