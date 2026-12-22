// The centre of the screen: one function for each kind of step. The kind comes from my-workflow.json.
import { act, app, closeDialog, confirmBox, create as start, currentOf, dialog, field, fileUrl, forget, h, icon, importFile, kindOf, linkTo, nameOf,
  paidClip, partOf, pause, save, stepTitle, t, toast, typed } from "./core.js";
import { costLine, estimate } from "./costs.js";
import { circleDialog } from "./draw.js";

const COLOUR = { validated: "good", review: "warn", provisional: "warn", redo: "warn", failed: "bad" };
const TO_VALIDATE = ["review", "provisional"];
const open = new Set();
const last = {};              // the picture shown in each step: it does not change by itself
let project, ais, here;
const spot = () => `${project.id}/${here}`;

const item = (element) => project.elements[element];
const go = (element) => { location.hash = linkTo(element); };
const taskOf = (element) => (project.tasks[kindOf(element)] === "convert" ? "video" : project.tasks[kindOf(element)]);
const isClip = (element) => kindOf(element) === "clip";
const named = (value) => value[app.language] ?? value.en ?? value;
const paidFor = (element) => (["clip", "final"].includes(kindOf(element)) ? paidClip(element) : ais[taskOf(element)]?.paid);
const waiting = (element) => TO_VALIDATE.includes(item(element).state);
const ratio = () => ({ "--ratio": project.video.ratio.replace(":", "/") });
const wide = () => (project.video.ratio === "16:9" ? ".landscape" : "");

/** A text typed but not saved would be ignored: say it instead of using the older one. */
function unsaved(elements) {
  const found = elements.find((e) => app.drafts.starting({ shot: `shot-${partOf(e)}-`, music: "music-text", character: `${e}-`, location: `${e}-` }[kindOf(e)] ?? `text-${e}`));
  if (found) toast(t("save_first", { name: nameOf(found) }));
  return Boolean(found);
}
const create = (elements, options) => (unsaved(elements) ? null : start(elements, options));
const validate = (elements, text, look = "button.main") => h(look, { onclick: () => {
  if (unsaved(elements)) return;
  delete last[spot()];                                    // then the next one to validate is shown
  act("validate", { elements });
} }, text);

/** Claude, or another window, has changed a text while it was being typed here. */
function newer(texts) {
  const ids = Object.keys(texts).filter((id) => app.drafts.older(id, texts[id] ?? ""));
  if (!ids.length) return null;
  const note = h("div.actions", h("span.warn", t("text_changed")), h("button.tiny", { onclick: () => {
    for (const id of ids) { forget(id); const box = document.getElementById(id); if (box) box.value = texts[id] ?? ""; }
    note.remove();
  } }, t("text_see")));
  return note;
}

function pick(elements, element, first) {
  const chosen = elements.includes(element) ? element : elements.includes(last[spot()]) ? last[spot()] : elements.find(first) ?? elements[0];
  last[spot()] = chosen;
  return chosen;
}
const keep = (element) => h("button", { onclick: () => act("keep", { elements: [element] }) }, t("keep_anyway"));

function explainError({ code, details = {} }) {
  const values = { ...details };
  if (values.element) values.element = nameOf(values.element);
  return app.texts[`e_${code}`] ? t(`e_${code}`, values) : t("e_unknown");
}

function stateLine(element) {
  const { state, error } = item(element);
  return h(`span.${COLOUR[state] ?? "quiet"}`, { title: state === "provisional" ? t("provisional_help") : null }, t(`state_${state}`),
    state === "failed" && error ? ` : ${explainError(error)}` : "");
}

function whyRedo(element) {
  const { state, outdated } = item(element);
  return state === "redo" ? h("p.warn", t("redo_reason"), " ", outdated.map(nameOf).join(", ")) : null;
}

function media(version, props = {}) {
  if (!version?.file) return null;
  const url = fileUrl(version.file);
  if (/\.mp4$/.test(url)) return h("video", { src: url, preload: "metadata", muted: !props.controls, playsInline: true, ...props });
  return h("img", { alt: "", ...props, src: url });
}

const said = (element) => currentOf(`shot:${partOf(element)}`)?.data?.dialogue;
function tile(element, chosen) {
  return h(`button.tile${chosen ? ".chosen" : ""}`, { style: ratio(), onclick: () => go(element), "aria-pressed": String(Boolean(chosen)) },
    h("span.picture", media(currentOf(element)) ?? t(`state_${item(element).state}`), kindOf(element) === "image" && said(element) ? h("span.said", said(element)) : null),
    h("span", h("strong", ["character", "location"].includes(kindOf(element)) ? nameOf(element) : t("kind_shot", { n: partOf(element) })),
      stateLine(element)));
}

// --- Buttons for one element ---------------------------------------------------------------------------
function showVersions(element) {
  const versions = item(element).versions.filter((version) => version.file).toReversed(), chosen = [versions[1] ?? versions[0], versions[0]];
  const label = (version) => `${t("version", { n: version.id.slice(1) })}${version.ai ? ` · ${version.ai}` : ""}`;
  const side = (number) => {
    const value = chosen[number], here = value.id === item(element).current;
    return h("div.stack", h("select", { "aria-label": t("versions"), onchange: (event) => {
      chosen[number] = versions.find((version) => version.id === event.target.value);
      render();
    } }, versions.map((version) => h("option", { value: version.id, selected: version === value }, label(version)))),
    media(value, { controls: /\.mp4$/.test(value.file) }), h("button", { disabled: here,
      onclick: () => { closeDialog(); act("choose", { element, version: value.id }); } }, t(here ? "chosen" : "choose")));
  };
  const render = () => dialog(h("h2", t("compare_two")), h("div.two", side(0), side(1)),
    h("div.actions", h("button", { onclick: closeDialog }, t("close")))).classList.add("wide");
  render();
}

async function otherAi(element) {
  const known = await (await fetch("/api/tools")).json(), task = taskOf(element);
  dialog(h("h2", t("other_ai")), known.ais.filter((ai) => ai.tasks.includes(task)).map((ai) => h("button", {
    disabled: !ai.status.ready, onclick: () => { closeDialog(); create([element], { ai: ai.id, replace: false }); } },
  ai.name[app.language] ?? ai.name.en ?? ai.name, h("span.quiet", t(ai.paid ? "badge_paid" : "free")))),
  h("div.actions", h("button", { onclick: closeDialog }, t("cancel"))));
}

function detailDialog(element) {
  const box = h("textarea", { rows: 3, placeholder: t("change_detail_example"), "aria-label": t("change_detail") });
  dialog(h("h2", t("change_detail")), box, h("div.actions", h("button.main", { onclick: () => {
    if (!box.value.trim()) return;
    closeDialog();
    create([element], { edit: true, instruction: box.value.trim() });
  } }, t("change_detail")), h("button", { onclick: closeDialog }, t("cancel"))));
  box.focus();
}

function buttons(element, { four = false, picture = false, accept } = {}) {
  const { state, current, validated, versions } = item(element), busy = ["queued", "running"].includes(state), redo = state === "redo";
  return h("div.actions",
    waiting(element) ? validate([element], t("validate_name", { name: nameOf(element) })) : null,
    redo ? h("button.main", { onclick: () => create([element]) }, t("redo")) : null, redo ? keep(element) : null,
    four ? h(`button${current ? "" : ".accent"}`, { disabled: busy, onclick: () => create([element], { count: 4 }) }, t("create_four")) : null,
    !redo && !(four && !current) ? h("button", { disabled: busy, onclick: () => create([element]) }, t(current ? "redo" : "create_one")) : null,
    picture && current && ais[taskOf(element)]?.edit ? h("button", { disabled: busy, onclick: () => detailDialog(element) }, t("change_detail")) : null,
    picture && current && Number(partOf(element)) ? h("button", { onclick: () => circleDialog(element, media(currentOf(element))) }, t("circle_defect")) : null,
    versions.filter((version) => version.file).length > 1 ? h("button", { onclick: () => showVersions(element) }, t("compare")) : null,
    h("button", { disabled: busy, onclick: () => otherAi(element) }, t("other_ai")),
    accept ? h("button", { disabled: busy, title: t("import_rights"), onclick: () => importFile(element, accept) },
      t(accept.startsWith("image") ? "import_picture" : "import")) : null,
    validated && validated === current ? h("button.link", { onclick: () => act("validate", { elements: [element], on: false }) }, t("unvalidate")) : null);
}

function versionsRow(element) {
  const { versions, current, validated } = item(element), files = versions.filter((version) => version.file);
  if (files.length < 2) return null;
  return h("div", h("h3", t("versions")), h("div.versions", files.map((version) => h(`button.tile${version.id === current ? ".chosen" : ""}`, {
    style: ratio(), onclick: () => version.id !== current && act("choose", { element, version: version.id }) },
  h("span.picture", media(version)), h("span", t("version", { n: version.id.slice(1) }), h("br"),
    h("span.quiet", t(version.id === validated ? "validated_version" : version.id === current ? "chosen" : "choose")))))));
}

function groupButtons(elements) {
  const todo = elements.filter((e) => ["todo", "failed"].includes(item(e).state)), redo = elements.filter((e) => item(e).state === "redo");
  const ready = elements.filter(waiting);
  return h("div.actions", todo.length ? h("button.accent", { onclick: () => create(todo) }, t("create_missing", { n: todo.length })) : null,
    redo.length ? h("button.accent", { onclick: () => create(redo) }, t("redo_all", { n: redo.length })) : null,
    ready.length > 1 ? validate(ready, t("validate_all"), "button") : null,
    todo.length || redo.length ? h("span.quiet.small", t([...todo, ...redo].some(paidFor) ? "price_after" : "free_here")) : null);
}

// --- The screens -------------------------------------------------------------------------------------------
function textBlock(element, title, rows) {
  const saved = currentOf(element)?.text ?? "", id = `text-${element}`;
  return h("div.panel.stack", h("label", h("span", t(title)), field(id, saved, { rows })), newer({ [id]: saved }), whyRedo(element),
    h("div.actions", h("button", { onclick: () => save(element, { text: typed(id, saved) }, () => { forget(id); toast(t("saved")); }) }, t("save")),
      waiting(element) ? validate([element], t("validate")) : null, item(element).state === "redo" ? keep(element) : null, stateLine(element)));
}

const SHORT = ["duration_s", "framing", "camera"], LONG = ["action", "dialogue", "sound", "prompt", "motion_prompt"];
function shotCard(number, position, count) {
  const element = `shot:${number}`, data = currentOf(element)?.data ?? {}, id = (name) => `shot-${number}-${name}`;
  const names = (kind) => Object.keys(project.elements).filter((e) => kindOf(e) === kind);
  const select = (name, kind) => {
    const node = h("select", { onchange: (event) => app.drafts.set(id(name), event.target.value) }, h("option", { value: "" }, t("none")),
      names(kind).map((e) => h("option", { value: partOf(e) }, nameOf(e))));
    node.value = app.drafts.get(id(name)) ?? data[name] ?? "";
    return h("label", h("span", t(`f_${name}`)), node);
  };
  const text = (name, props) => h("label", h("span", t(`f_${name}`)), field(id(name), String(data[name] ?? ""), props));
  const chosen = () => app.drafts.get(id("characters")) ?? data.characters ?? [];
  const difficulty = () => {
    const now = String(app.drafts.get(id("difficulty")) ?? data.difficulty ?? project.video_ais[number].level);
    return h("label", h("span", t("f_difficulty")), h("select", { id: id("difficulty"), onchange: (event) => app.drafts.set(id("difficulty"), event.target.value) },
      ["1", "2", "3"].map((level) => h("option", { value: level, selected: level === now }, t(`level_${level}`)))));
  };
  const every = [...SHORT, "difficulty", ...LONG, "location", "speaker", "characters"];
  const collect = () => {
    const found = Object.fromEntries(every.filter((name) => app.drafts.has(id(name))).map((name) => [name, app.drafts.get(id(name))]));
    for (const name of ["duration_s", "difficulty"]) if (name in found) found[name] = Number(String(found[name]).replace(",", "."));
    return found;
  };
  const keepShot = () => {
    const found = collect();
    if ("duration_s" in found && !(found.duration_s >= 0.5 && found.duration_s <= 120)) return toast(t("e_bad_duration"));
    return save(element, found, () => { forget(...every.map(id)); toast(t("saved")); });
  };
  const place = (to) => { const shots = project.shots.filter((n) => n !== number); shots.splice(to, 0, number); act("order_shots", { order: shots }); };
  return h("details", { id: `plan-${number}`, open: open.has(number), ontoggle: (event) => (event.target.open ? open.add(number) : open.delete(number)) },
    h("summary", h("strong", t("kind_shot", { n: number })), h("span.quiet", `${data.duration_s} s`), h("span.cut", data.action), stateLine(element)),
    h("div.stack", newer(Object.fromEntries([...SHORT, ...LONG].map((name) => [id(name), String(data[name] ?? "")]))),
      h("div.fields", SHORT.map((name) => text(name)), difficulty(), select("location", "location"), select("speaker", "character")),
      LONG.map((name) => text(name, name === "sound" ? {} : { rows: 2, ...(name === "dialogue" ? { placeholder: t("dialogue_example") } : {}) })),
      h("div.actions", h("span.quiet.small", t("f_characters")), names("character").map((e) => h("label.tick", h("input", { type: "checkbox",
        checked: chosen().includes(partOf(e)), onchange: (event) => app.drafts.set(id("characters"),
          event.target.checked ? [...chosen(), partOf(e)] : chosen().filter((c) => c !== partOf(e))) }), h("span", nameOf(e))))),
      h("div.actions", h("button.main", { onclick: keepShot }, t("save")),
        waiting(element) ? validate([element], t("validate"), "button") : null,
        h("button", { disabled: !position, onclick: () => place(position - 1) }, t("move_up")),
        h("button", { disabled: position === count - 1, onclick: () => place(position + 1) }, t("move_down")),
        h("button.link", { onclick: () => removeAsk(element) }, t("remove_shot")))));
}

const removeAsk = (element) => confirmBox(t("remove_ask", { name: nameOf(element) }), t("remove"), () => act("remove", { element }));

/** Open a new shot and bring it on screen, as soon as it is there. */
async function reveal(number) {
  open.add(number);
  for (let i = 0; i < 40; i++) {
    const node = document.getElementById(`plan-${number}`);
    if (node) { node.open = true; node.scrollIntoView({ block: "nearest" }); document.getElementById(`shot-${number}-action`)?.focus(); return; }
    await pause(100);
  }
}

function script() {
  const total = project.timeline.reduce((sum, line) => sum + line.duration_s, 0), ready = project.shots.map((n) => `shot:${n}`).filter(waiting);
  return [item("script") ? textBlock("script", "script_text", 9) : null, h("div.title", h("h2", t("shots_title")),
    h("span.quiet", t("total_duration", { n: Math.round(total * 10) / 10, goal: project.video.duration_s }))),
  project.shots.map((n, i) => shotCard(n, i, project.shots.length)),
  h("div.actions", h("button", { onclick: async () => {
    const made = await act("write", { element: "shot:new", data: {} });
    if (made) reveal(Number(partOf(made.element)));
  } }, icon("more"), t("add_shot")), ready.length ? validate(ready, t("validate_all")) : null),
  project.shots.length ? estimate(project) : null];
}

function newSheet(kind) {
  const name = h("input", { "aria-label": t("name") }), step = here;
  const add = async () => {
    if (!name.value.trim()) return toast(t("e_text"));
    closeDialog();
    const made = await act("write", { element: `${kind}:new`, data: { name: name.value.trim(), description: "" } });
    if (made) location.hash = `#/p/${project.id}/${step}/${encodeURIComponent(made.element)}`;      // the page may not know it yet
  };
  dialog(h("h2", t(`new_${kind}`)), h("label", h("span", t("name")), name),
    h("div.actions", h("button.main", { onclick: add }, t("add")), h("button", { onclick: closeDialog }, t("cancel"))));
  name.focus();
}

function sheets(elements, element) {
  const chosen = pick(elements, element, waiting);
  const list = (kind) => h("div.stack", h("div.row", h("h2", t(`${kind}s`)), h("button.tiny", { onclick: () => newSheet(kind) }, t(`new_${kind}`))),
    h(`div.grid${wide()}`, elements.filter((e) => kindOf(e) === kind).map((e) => tile(e, e === chosen))));
  if (!chosen) return [list("character"), list("location")];
  const data = item(chosen).data ?? {}, id = (name) => `${chosen}-${name}`, version = currentOf(chosen);
  const names = ["name", "description", ...(kindOf(chosen) === "character" ? ["voice"] : []), "prompt"];
  const label = { name: "name", description: "description", voice: "voice_description", prompt: "picture_prompt" };
  const write = () => save(chosen, Object.fromEntries(names.filter((n) => app.drafts.has(id(n))).map((n) => [n, typed(id(n))])),
    () => { forget(...names.map(id)); toast(t("saved")); });
  return [h("div.panel.big", version ? media(version, { className: "show" }) : h("p.quiet", t("no_version")),
    h("div.stack", h("div.title", h("h2", nameOf(chosen)), stateLine(chosen)), whyRedo(chosen),
      buttons(chosen, { four: true, picture: true, accept: "image/*" }), versionsRow(chosen),
      newer(Object.fromEntries(names.map((name) => [id(name), data[name]]))),
      names.map((name) => h("label", h("span", t(label[name])), field(id(name), data[name], { description: { rows: 4 }, prompt: { rows: 2 } }[name] ?? {}))),
      h("div.actions", h("button", { onclick: write }, t("save")), h("button.link", { onclick: () => removeAsk(chosen) }, t("remove"))))),
  list("character"), list("location"), groupButtons(elements)];
}

/** Who makes the clip of this shot, and the choice for this shot only. */
function generator(element) {
  const number = Number(partOf(element)), { ai, name, own, level, reason, speaks } = project.video_ais[number], { speech } = project.mix.shots[number];
  return h("div.stack.generator", h("label", h("span", t("generator")), h("select", { id: `generator-${number}`,
    onchange: (event) => act("video_ai", { shots: [number], ai: event.target.value }) },
  h("option", { value: "auto", selected: !own }, own ? t("generator_settings") : t("generator_auto", { name: named(name) })),
  ais.video.all.map((one) => h("option", { value: one.id, selected: own === one.id, disabled: !one.ready && own !== one.id },
    `${named(one.name)} (${t(one.paid ? "badge_paid" : "free")}${one.ready ? "" : `, ${t("generator_missing")}`})`)))),
  h(`p.small.${reason.endsWith("not_ready") ? "warn" : "quiet"}`, { "data-ai": ai }, t(`level_${level}`), ". ", t(`why_${reason}`)),
  speaks && speech !== "voice" && currentOf(`shot:${number}`)?.data?.dialogue ? h("p.small.quiet", t("clip_speaks")) : null);
}

/** How many shots each AI will make. */
function sharing() {
  const count = new Map();
  for (const n of project.shots) {
    const { name, paid } = project.video_ais[n], text = `${named(name)} (${t(paid ? "badge_paid" : "free")})`;
    count.set(text, (count.get(text) ?? 0) + 1);
  }
  return h("p.quiet.small", t("shared"), " ", [...count].map(([text, n]) => `${text} : ${n}`).join(", "), ". ",
    h("a", { href: `#/tools/${project.id}` }, t("share_change")));
}

/** A free clip is smaller than the film: say its real size, and how to have a true enlargement. */
function realSize(version) {
  const { width, height } = version?.meta ?? {}, tool = ais.upscale;
  if (!width || Math.min(width, height) >= 1080) return null;
  return h("p.small.warn", t("real_size", { width, height }), " ", tool ? (tool.ready ? t("enlarge_again")
    : [t("enlarge_missing"), " ", h("a", { href: `#/tools/${project.id}` }, t("tools_budget"))]) : null);
}

function shots(elements, element) {
  if (!elements.length) return h("p.quiet", t("e_no_shot"));
  const chosen = pick(elements, element, (e) => !["validated", "todo"].includes(item(e).state));
  const kind = kindOf(chosen), version = currentOf(chosen);
  return [h(`div.grid${wide()}`, elements.map((e) => tile(e, e === chosen))), groupButtons(elements), kind === "clip" ? [sharing(), costLine(project)] : null,
    h("div.panel.big", version ? media(version, { className: "show", ...(kind === "image" ? {} : { controls: true }) }) : h("p.quiet", t(`state_${item(chosen).state}`)),
      h("div.stack", h("div.title", h("h2", nameOf(chosen)), stateLine(chosen)), whyRedo(chosen), h("p.quiet", currentOf(`shot:${partOf(chosen)}`)?.data?.action),
        kind !== "final" && said(chosen) ? h("p.lines", said(chosen)) : null,
        kind === "clip" ? generator(chosen) : null, kind === "final" ? realSize(version) : null, buttons(chosen, { picture: kind !== "final", accept: { image: "image/*", clip: "video/*" }[kind] }), versionsRow(chosen)))];
}

function audio(elements) {
  const voices = elements.filter((e) => kindOf(e) === "voice"), music = elements.includes("music"), id = "music-text";
  const saved = item("music")?.data?.description ?? "", sound = (element) => (currentOf(element)
    ? h("audio", { controls: true, preload: "metadata", src: fileUrl(currentOf(element).file) }) : null);
  return [h("h2", t("listen_dialogue")), voices.length ? groupButtons(voices) : h("p.quiet", t("no_dialogue")), voices.map((element) => {
    const line = project.timeline.find((one) => one.shot === Number(partOf(element)));
    return h("div.panel.stack", h("div.row", h("strong", t("kind_shot", { n: line.shot })), h("span", `« ${line.dialogue} »`), h("span.push", stateLine(element))),
      sound(element), whyRedo(element), line.voice_s > line.duration_s ? h("div.actions", h("span.warn", t("voice_too_long", { n: line.voice_s.toFixed(1) })),
        h("button.tiny", { onclick: () => save(`shot:${line.shot}`, { duration_s: Math.ceil((line.voice_s + 0.3) * 10) / 10 }) }, t("fit_shot"))) : null,
      buttons(element, { accept: "audio/*" }));
  }), music ? h("h2", t("kind_music")) : null, music ? h("div.panel.stack",
    h("label", h("span", t("music_description")), field(id, saved, { placeholder: t("music_example") })), newer({ [id]: saved }),
    h("div.actions", h("button", { onclick: () => save("music", { description: typed(id, saved) }, () => forget(id)) }, t("save")), stateLine("music")),
    sound("music"), whyRedo("music"), buttons("music", { accept: "audio/*" })) : null];
}

function finishOptions() {
  const change = (values) => act("project_settings", values), { subtitles, look, credits } = project.finish;
  return h("div.panel.stack", h("h3", t("finish_options")),
    h("label.tick", h("input", { type: "checkbox", checked: subtitles, onchange: (event) => change({ subtitles: event.target.checked }) }), h("span", t("subtitles"))),
    h("div.fields", h("label", h("span", t("look")), h("select", { onchange: (event) => change({ look: event.target.value }) },
      ["none", "warm", "cool", "contrast"].map((name) => h("option", { value: name, selected: name === look }, t(`look_${name}`))))),
    h("label", h("span", t("credits")), h("input", { id: "credits", value: credits, onchange: (event) => change({ credits: event.target.value }) }))));
}

// --- The settings of the edit: cuts, transitions, volumes, added sounds -------------------------------------------
const cutting = new Set();
const percentOf = (volume) => `${Math.round(volume * 100)} %`;

function volume(id, label, value, keep) {
  const shown = h("span.quiet.small", percentOf(value));
  return h("label", h("span", t(label), " ", shown), h("input", { id, type: "range", min: 0, max: 2, step: 0.05, value: Math.min(value, 2),
    oninput: (event) => { shown.textContent = percentOf(Number(event.target.value)); }, onchange: (event) => keep(Number(event.target.value)) }));
}

/** A number typed in seconds. Empty: the usual value. */
function secondsBox(id, label, value, keep, usual = "") {
  return h("label", h("span", t(label)), h("input", { id, inputMode: "decimal", value: value ?? "", placeholder: usual, onchange: (event) => {
    const text = event.target.value.trim().replace(",", ".");
    if (text && !(Number(text) >= 0)) { event.target.value = value ?? ""; return toast(t("e_bad_number")); }
    return keep(text ? Number(text) : null);
  } }));
}

function choiceBox(id, label, names, value, keep) {
  return h("label", h("span", t(label)), h("select", { id, onchange: (event) => keep(event.target.value) },
    names.map((name) => h("option", { value: name, selected: name === value }, t(`${label}_${name}`)))));
}

function mixShot(number, position) {
  const mix = project.mix.shots[number], id = (name) => `mix-${number}-${name}`, data = currentOf(`shot:${number}`)?.data ?? {}, clip = currentOf(`clip:${number}`)?.meta ?? {};
  const change = (name) => async (value) => { if (!await act("mix", { shot: number, values: { [name]: value } })) document.getElementById(id(name))?.focus(); };
  const sounds = project.mix.sounds.filter((sound) => sound.shot === number), length = mix.length_s ?? data.duration_s;
  const sound = (one) => {
    const set = (name) => (value) => act("mix", { sound: { id: one.id, [name]: value ?? 0 } });
    return h("div.panel.stack", h("div.row", h("strong.cut", one.name), h("button.link.push", { onclick: () => confirmBox(t("remove_ask", { name: one.name }), t("remove"),
      () => act("mix", { sound: { id: one.id, remove: true } })) }, t("remove"))), h("audio", { controls: true, preload: "metadata", src: fileUrl(one.file) }),
    h("div.fields", secondsBox(`sound-${one.id}-at`, "sound_at", one.at_s, set("at_s"), "0"), volume(`sound-${one.id}-volume`, "sound_volume", one.volume, set("volume"))));
  };
  const said = [`${length} s`, position && mix.join !== "cut" ? t(`join_${mix.join}`) : null, sounds.length ? t("n_sounds", { n: sounds.length }) : null].filter(Boolean).join(" · ");
  return h("details", { open: cutting.has(number), ontoggle: (event) => (event.target.open ? cutting.add(number) : cutting.delete(number)) },
    h("summary", h("strong", t("kind_shot", { n: number })), h("span.quiet", said), h("span.cut", data.action)),
    h("div.stack", h("div.fields", secondsBox(id("start_s"), "mix_start", mix.start_s || null, (value) => change("start_s")(value ?? 0), "0"),
      secondsBox(id("length_s"), "mix_length", mix.length_s, change("length_s"), String(data.duration_s)),
      choiceBox(id("join"), "join", position ? ["cut", "dissolve", "black"] : ["cut", "black"], mix.join, change("join"))),
    clip.made_s ? h("p.quiet.small", t("clip_length", { n: Math.round(clip.made_s * 10) / 10 })) : null,
    h("div.fields", clip.sound ? volume(id("clip_volume"), "clip_volume", mix.clip_volume, change("clip_volume")) : null,
      data.dialogue && !mix.speaks ? volume(id("voice_volume"), "voice_volume", mix.voice_volume, change("voice_volume")) : null,
      data.dialogue && clip.sound ? choiceBox(id("speech"), "speech", ["auto", "clip", "voice"], mix.speech, change("speech")) : null),
    sounds.map(sound), h("div.actions", h("button", { title: t("import_rights"), onclick: () => importFile(`sound:${number}`, "audio/*") }, icon("more"), t("add_sound")))));
}

function mixPanel() {
  return h("div.stack", h("h2", t("mix_title")), h("p.quiet.small", t("mix_note")), project.shots.map(mixShot),
    project.elements.music?.current ? h("div.panel", volume("mix-music", "music_volume", project.mix.music_volume, (value) => act("mix", { music_volume: value }))) : null);
}

/** The edit as separate files, for a professional editing program. */
function handoff() {
  const one = item("handoff");
  if (!one) return null;
  const { state, current } = one, busy = ["queued", "running"].includes(state);
  return h("div.panel.stack", h("h3", t("handoff_title")), h("p.quiet.small", t("handoff_note")), h("div.actions",
    h("button", { disabled: busy, onclick: () => create(["handoff"]) }, t(current ? "handoff_again" : "handoff_make")),
    current ? h("button", { onclick: () => act("open_folder", { element: "handoff" }) }, t("open_folder")) : null, busy || state === "failed" ? stateLine("handoff") : null,
    current && !busy && state !== "failed" ? h(state === "redo" ? "span.warn" : "span.good", t(state === "redo" ? "handoff_old" : "handoff_ready")) : null));
}

function video([element]) {
  const version = currentOf(element), { state } = item(element), watch = `#/p/${project.id}/watch/${element}`;
  const actions = element === "export"
    ? [h("button.accent", { onclick: () => create(["export"], { preset: "best" }) }, t("export_best")),
      h("button", { onclick: () => create(["export"], { preset: "web" }) }, t("export_web")),
      version ? h("a.button", { href: `${fileUrl(version.file)}?download=1` }, t("download")) : null,
      version ? h("button", { onclick: () => act("open_folder", {}) }, t("open_folder")) : null]
    : [version ? h("a.button", { href: watch }, icon("play"), t("watch_correct")) : null,
      h(`button${version && state !== "redo" ? "" : ".accent"}`, { disabled: ["queued", "running"].includes(state), onclick: () => create([element]) },
        t(version ? "assemble_again" : "assemble"))];
  return [version ? h("video.film-shown", { controls: true, src: fileUrl(version.file) }) : h("p.panel.quiet", t("film_empty")),
    h("div.row", stateLine(element), whyRedo(element)), element === "finish" ? finishOptions() : null,
    h("div.actions", waiting(element) ? validate([element], t("validate")) : null, actions, state === "redo" ? keep(element) : null,
      version && element !== "export" ? h("a.push", { href: `${watch}/voice` }, t("voice_mode")) : null),
    element === "export" ? [h("p.quiet", t("ai_label_note")), handoff()] : null, element === "edit" ? mixPanel() : null];
}

function check(elements, step) {
  const ready = elements.filter(waiting);
  return [h(step.done ? "p.good" : "p", t(step.done ? "check_done" : "check_intro")),
    h("div.panel.stack", h("h3", t("check_points")), h("ul", (project.checks[app.language] ?? project.checks.en).map((line) => h("li", line)))),
    ready.length ? h("div.actions", validate(ready, t("validate_all"), "button.accent")) : null,
    h("div.panel", elements.map((e) => h("div.job.checked", h("a", { href: linkTo(e) }, nameOf(e)), stateLine(e),
      waiting(e) ? validate([e], t("validate"), "button.tiny") : h("span"))))];
}

const SCREENS = { text: (elements) => [textBlock("idea", "idea_text", 8), elements.includes("style") ? textBlock("style", "style_text", 3) : null],
  script, sheets, shots, sorting: shots, audio, video, check };

export function stepScreen(data, name, element) {
  ({ project, ais } = data);
  here = name;
  const steps = project.phases.flatMap((phase) => phase.steps), step = steps.find((one) => one.id === name), kind = project.screens[name], next = steps[steps.indexOf(step) + 1];
  const number = steps.filter((one) => !one.check).indexOf(step) + 1, ai = step.elements.length && !step.check ? ais[taskOf(step.elements[0])] : null;
  const body = kind === "script" ? script() : SCREENS[kind](step.elements, kind === "check" ? step : element);
  return [h("div.title", h("h1", number ? `${number}. ` : "", stepTitle(step)),
    step.total > 1 ? h("span.quiet", t("badge_part", { n: step.made, total: step.total })) : null,
    ai && !["clip", "final"].includes(kindOf(step.elements[0])) ? h("span.quiet", `${ai.name[app.language] ?? ai.name.en ?? ai.name}, ${t(ai.access === "online" ? "online" : "on_pc")}, ${t(ai.paid ? "badge_paid" : "free")}`) : null), body,
  step.done && next ? h("div.actions", h("a.button.accent", { href: `#/p/${project.id}/${next.id}` }, t("next_step", { name: stepTitle(next) }))) : null];
}

export function jobsPanel(data) {
  const jobs = data.queue.jobs.filter((job) => job.project === data.project.id);
  if (!jobs.length && !data.queue.paused) return null;
  const run = (action, job) => act("queue", { action, job });
  const button = (name, label, action, job) => h("button", { "aria-label": t(label), title: t(label), onclick: () => run(action, job.id) }, icon(name));
  const when = (job) => (job.state === "running" ? (job.left_s ? t("about_s", { n: job.left_s }) : t("state_running")) : t(job.state === "held" ? "job_held" : "state_queued"));
  return h("div.panel.jobs", h("div.row", h("h3", t("in_progress_title")),
    h("button.tiny.push", { onclick: () => run(data.queue.paused ? "resume_all" : "pause_all") }, t(data.queue.paused ? "queue_resume" : "queue_pause"))),
  jobs.map((job) => h("div.job", h("span", nameOf(job.element)), h("div.bar", h("i", { style: { "--done": `${job.progress * 100}%` } })),
    h("span.quiet.small", when(job)), h("span.icons", job.state === "queued" ? [button("up", "job_first", "first", job), button("hold", "job_hold", "hold", job)] : null,
      job.state === "held" ? button("play", "job_release", "release", job) : null, button("close", "job_cancel", "cancel", job)))));
}
