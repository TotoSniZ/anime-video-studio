// « Tools and budget »: one AI for each need, access keys, budget, language.
import { comparison, estimate } from "./costs.js";
import { app, confirmBox, h, money, post, redraw, t, toast } from "./core.js";

const named = (value) => value[app.language] ?? value.en ?? value;

function cost(ai) {
  const price = ai.price ?? {};
  if (!ai.paid) return t("free");
  return price.per_image ? t("per_image", { price: money(price.per_image) })
    : t("per_s", { price: [...new Set([price.draft_per_s ?? price.per_s, price.final_per_s])].filter(Boolean).map(money).join(" - ") });
}

const percent = (state) => (/^\d+ %$/.test(state.line) ? state.line : "");

/** The percentage alone, without drawing the screen again. */
export function installLine(installs) {
  for (const node of document.querySelectorAll("[data-install]")) node.textContent = percent(installs[node.dataset.install] ?? { line: "" });
}

export async function toolsScreen(container, projectId) {
  const known = await (await fetch("/api/tools")).json(), { installs, project } = app.data;
  const again = () => toolsScreen(container, projectId);
  const change = async (values) => { const done = await post("/api/tools", values); again(); return done; };

  const install = (name) => {
    const state = app.data.installs[name] ?? installs[name], recipe = known.installs[name];
    if (state?.state === "running") return h("span.row", h("span.warn.small", t("install_running", { n: state.step, total: state.steps }), " ",
      h("span", { "data-install": name }, percent(state))), h("button.tiny", { onclick: () => change({ install_stop: name }) }, t("install_stop")));
    return h("span.row", state?.state === "failed" ? h("span.bad.small", { title: state.line }, t("install_failed")) : state?.state === "stopped" ? h("span.quiet.small", t("install_stopped")) : null,
      h("button.tiny", { onclick: () => confirmBox(t("install_ask", { size: recipe.size_gb, source: recipe.source }), t("install"), () => change({ install: name })) }, t("install")));
  };
  const readiness = (ai) => {
    const { ready, reason } = ai.status;
    if (ready) return h("span.good.small", t("ready"));
    if (ai.install && ["not_installed", "model_missing"].includes(reason)) return install(ai.install);
    return h("span.warn.small", t(app.texts[reason] ? reason : "not_installed"));
  };
  const choice = (task, ai, chosen = known.chosen[task]) => h("div.ai", h("input", { type: "radio", name: `${task}${ai.paid}`, id: `${task}-${ai.id}`, checked: chosen === ai.id, onchange: () => change({ task, ai: ai.id }) }),
    h("label", { htmlFor: `${task}-${ai.id}` }, h("strong", named(ai.name)), h("span", `${t(ai.access === "online" ? "online" : "on_pc")}, ${cost(ai)}`, ai.render_time ? `, ${t("render_time", { minutes: ai.render_time.minutes, seconds: ai.render_time.clip_s, card: ai.render_time.on })}` : "",
      ai.paid ? `, ${t("checked_on", { date: new Date(ai.checked_on).toLocaleDateString(app.language) })}` : "")), readiness(ai));
  const video = () => {
    const mode = known.video.mode, all = known.ais.filter((ai) => ai.tasks.includes("video"));
    return h("section.panel.stack", h("h3", t("task_video")),
      h("label", h("span", t("share_shots")), h("select", { id: "video-mode", onchange: (event) => change({ video_mode: event.target.value }) },
        ["auto", "local", "paid"].map((id) => h("option", { value: id, selected: id === mode }, t(`share_${id}`))))),
      h("p.quiet.small", t(`share_${mode}_help`)),
      h("div", h("h4", t("video_free")), all.filter((ai) => !ai.paid).map((ai) => choice("video", ai, known.video.local))),
      h("div", h("h4", t("video_paid")), all.filter((ai) => ai.paid).map((ai) => choice("video", ai, known.video.paid))));
  };
  const keyPanel = ([name, saved]) => {
    const box = h("input", { type: "password", autocomplete: "off", placeholder: t(saved ? "key_saved" : "your_key"), "aria-label": t("online_key", { name }) });
    const keep = async () => { if (box.value.trim() && await change({ key: { service: name, value: box.value } })) toast(t("key_saved")); };
    return h("section.panel.stack", h("h3", t("online_key", { name })), h("div.speakline", box, h("button.main", { onclick: keep }, t("save"))),
      h("p.quiet.small", t("online_key_note")), saved ? h("button.link", { onclick: () => change({ key: { service: name, value: "" } }) }, t("key_remove")) : null);
  };
  const number = (label, value, keep) => h("label", h("span", label), h("input", { type: "number", min: 0, step: "any", value, onchange: (event) => keep(Number(event.target.value)) }));
  const local = (name, tool, state) => h("div.ai", h("span"), h("div", h("strong", t(name)), h("p.quiet.small", `${tool}, ${t("on_pc")}, ${t("free")}`)), state);
  const ready = h("span.good.small", t("ready"));

  redraw(container, project?.shots.length ? [h("h2", t("cost_film", { title: project.title })), estimate(project), comparison(project)] : null, h("h2", t("an_ai_each")),
    ["image", "video", "voice", "music"].map((task) => (task === "video" ? video()
      : h("section.panel", h("h3", t(`task_${task}`)), known.ais.filter((ai) => ai.tasks.includes(task)).map((ai) => choice(task, ai))))),
    h("section.panel", known.ais.filter((ai) => ai.tasks.includes("upscale")).map((ai) => local("task_upscale", named(ai.name), readiness(ai))),
      local("task_dictation", "Whisper", known.dictation.ready ? ready : install("dictation")),
      local("task_edit", "FFmpeg", known.ffmpeg ? ready.cloneNode(true) : h("span.bad.small", t("not_installed")))),
    Object.entries(known.keys).map(keyPanel),
    h("section.panel.stack", project ? number(`${t("budget_project")} (${project.title}, ${t("spent")} ${money(project.spent)})`, project.budget.max,
      (value) => post(`/api/projects/${projectId}/do/project_settings`, { budget: value })) : null,
    number(t("budget_max"), known.budget, (value) => change({ budget: value })), number(t("euro_rate"), app.data.settings.usd_per_euro, (value) => change({ usd_per_euro: value })), h("p.quiet.small", t("euro_note")), h("p.quiet.small", t("budget_note"))),
    h("section.panel.stack", h("label", h("span", t("language")), h("select", { onchange: (event) => change({ language: event.target.value }) },
      [["fr", "Français"], ["en", "English"]].map(([id, name]) => h("option", { value: id, selected: id === app.language }, name)))),
    number(t("pause_back"), app.data.settings.pause_back_s, (value) => change({ pause_back_s: value }))),
    projectId ? h("a", { href: `#/p/${projectId}` }, t("close")) : null);
}
