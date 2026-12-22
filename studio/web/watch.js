// Watching a film, pausing on a defect, circling it, describing it, by hand or by voice.
import { act, app, clock, currentOf, fileUrl, h, icon, linkTo, nameOf, redraw, t, toast } from "./core.js";
import { capture, COLORS, colorVar, launchCorrections, Sheet, spokenColor } from "./draw.js";
import { Microphone } from "./mic.js";

const STAGES = ["animatic", "edit", "finish"], PART = { animatic: "image", edit: "clip", finish: "final" }, FRAME = 1 / 24;
const CLOSED = ["done", "refused"];
const seconds = (remark) => remark.timecode.split(":").reduce((sum, value) => sum * 60 + Number(value), 0);
const numberOf = (color) => String(COLORS.indexOf(color) + 1);
const ratio = () => app.data.project.video.ratio.replace(":", "/");

export class Watch {
  constructor(stage, chat) {
    Object.assign(this, { stage, chat, view: "video", circles: {}, scope: "shot", loop: null });     // circles: colour -> points
    this.video = h("video", { playsInline: true, preload: "auto" });
    this.second = h("video", { playsInline: true, muted: true, preload: "auto" });
    this.sheet = new Sheet(() => this.video.pause(), (color, points) => { this.circles[color] = points; this.marks(); this.controls(); });
    this.first = h("div.film", this.video, this.sheet.canvas);
    this.other = h("div.film", this.second, h("span.tag", t("stage_animatic")));
    this.films = h("div.films", this.first);
    this.bar = h("div.normal.title");
    this.buttons = h("div.normal.actions");
    this.form = h("div.normal.panel.stack");
    this.remarks = h("section.panel.remarks", { "aria-label": t("remarks") });
    this.time = h("section.panel.timeline");
    this.voicebar = h("div.voicebar");
    this.playhead = h("i.playhead");
    this.node = h("main.watch", h("div.left", this.bar, this.films, this.buttons, this.form), h("div.right", this.remarks, chat), this.time, this.voicebar);
    for (const name of ["play", "pause", "seeked", "ended"]) this.video.addEventListener(name, () => this.moved());
    const tick = () => { this.follow(); this.timer = requestAnimationFrame(tick); };
    this.timer = requestAnimationFrame(tick);
    this.keys = (event) => {
      if (event.code !== "Space" || event.target.closest("input, textarea, select, button, dialog, a")) return;
      event.preventDefault();
      this.toggle();
    };
    addEventListener("keydown", this.keys);
    if (location.hash.endsWith("/voice")) this.voiceMode(true);
  }

  close() {
    cancelAnimationFrame(this.timer);
    removeEventListener("keydown", this.keys);
    this.mic?.close();
    this.video.pause();
  }

  tabs() {
    const project = app.data.project;
    return h("span.actions", STAGES.filter((stage) => project.elements[stage]).map((stage) => h(`a.button${stage === this.stage ? ".chosen" : ""}`,
      { href: `#/p/${project.id}/watch/${stage}` }, t(`stage_${stage}`))));
  }

  // --- Where we are ---------------------------------------------------------------------------------
  get lines() { return this.version?.meta?.timeline ?? []; }
  get length() { return this.lines.reduce((sum, line) => sum + line.duration_s, 0) || this.video.duration || 1; }
  get line() { return this.lines.findLast((line) => line.start <= this.video.currentTime + 0.02) ?? this.lines[0]; }
  get mine() { return app.data.project.corrections.filter((remark) => remark.stage === this.stage); }
  get todo() { return this.mine.filter((remark) => remark.status === "todo"); }

  context() {
    return { screen: "watch", stage: this.stage, element: this.stage, shot: this.line?.shot, time_s: Number(this.video.currentTime.toFixed(2)), scope: this.scope,
      color: Object.keys(this.circles).at(-1) };
  }

  picture() { return this.version && this.video.paused ? capture(this.video, this.sheet.marks) : undefined; }

  order(player, shot) {
    const line = this.lines.find((one) => one.shot === shot);
    if (line) this.seek(line.start);
    if (player === "play") this.play();
    if (player === "pause") this.video.pause();
  }

  play() { this.circles = {}; this.chosen = null; this.video.play().catch(() => {}); }
  toggle() { if (this.video.paused) this.play(); else this.video.pause(); }
  seek(to) { this.video.currentTime = Math.min(Math.max(0, to), this.length - 0.05); }

  // --- Drawing the screen ----------------------------------------------------------------------------
  update(data) {
    this.chat.update(data);
    const project = data.project, version = currentOf(this.stage), sketch = currentOf("animatic");
    if (version?.file !== this.version?.file) {
      const time = this.video.currentTime;
      if (version) { this.video.src = fileUrl(version.file); this.video.currentTime = time; } else this.video.removeAttribute("src");
    }
    this.version = version;
    if (sketch && this.sketch !== sketch.file) { this.sketch = sketch.file; this.second.src = fileUrl(sketch.file); }
    const mark = JSON.stringify([project.corrections, project.elements]);
    if (mark === this.mark) return;
    this.mark = mark;
    for (const film of [this.first, this.other]) film.style.setProperty("--ratio", ratio());
    this.list();
    this.rows();
    this.moved();
  }

  moved() { this.head(); this.controls(); this.voices(); this.marks(); }

  head() {
    if (!app.data?.project) return;
    const many = this.todo.length, shot = this.line?.shot;
    const mode = (name) => h(`button.tiny${this.view === name ? ".chosen" : ""}`, { onclick: () => this.show(name) }, t(`view_${name}`));
    this.clock = h("span.quiet");
    redraw(this.bar, h("h2", shot ? t("kind_shot", { n: shot }) : t(`stage_${this.stage}`)), this.clock, h("span.push"), mode("video"),
      this.stage !== "animatic" && currentOf("animatic") ? mode("both") : null, mode("compare"),
      many ? h("button.accent", { onclick: () => launchCorrections(this.stage) }, t(many > 1 ? "launch_corrections" : "launch_correction", { n: many })) : null);
  }

  controls() {
    const playing = !this.video.paused, button = (name, label, action) => h("button.square", { "aria-label": t(label), title: t(label), onclick: action }, icon(name));
    const step = (by) => { this.video.pause(); this.seek(this.video.currentTime + by); };
    this.form.hidden = !this.version;
    if (!this.version) return redraw(this.buttons, h("p.quiet", t("film_empty")), h("a.button", { href: linkTo(this.stage) }, t("assemble")));
    redraw(this.buttons, button("left", "previous_frame", () => step(-FRAME)),
      h("button.main", { "aria-label": t(playing ? "pause" : "play"), onclick: () => this.toggle() }, icon(playing ? "pause" : "play")),
      button("right", "next_frame", () => step(FRAME)),
      h(`button${this.loop ? ".chosen" : ""}`, { "aria-pressed": String(Boolean(this.loop)), onclick: () => {
        this.loop = this.loop ? null : this.line;
        if (this.loop) { this.seek(this.loop.start); this.play(); } else this.controls();
      } }, t("loop_shot")), h("button.link.push", { onclick: () => this.voiceMode(true) }, t("voice_mode")));
    const text = h("input", { id: "remark-text", placeholder: t("describe"), "aria-label": t("describe"), oninput: (event) => app.drafts.set("remark-text", event.target.value),
      onkeydown: (event) => { if (event.key === "Enter") this.add(event.target.value); } });
    text.value = app.drafts.get("remark-text") ?? "";
    const scope = h("select", { id: "remark-scope", "aria-label": t("correct_what"), onchange: (event) => { this.scope = event.target.value; } },
      ["shot", "moment", "episode"].map((name) => h("option", { value: name, selected: name === this.scope }, t(`scope_${name}`))));
    const colour = (name) => h(`button.colour${this.sheet.color === name ? ".chosen" : ""}`, { style: { "--c": colorVar(name) }, "aria-label": numberOf(name),
      "aria-pressed": String(this.sheet.color === name), onclick: () => { this.sheet.color = name; this.controls(); } }, numberOf(name));
    return redraw(this.form, h("div.actions", COLORS.map(colour), h("label.tick.push", h("span", t("correct_what")), scope)),
      h("div.describe", text, h(`button${this.mic ? ".chosen" : ""}`, { onclick: () => this.microphone(!this.mic) }, icon("mic"), t(this.mic ? "listening" : "speak")),
        h("button.main", { onclick: () => this.add(text.value) }, t("add"))));
  }

  marks() {
    if (!app.data?.project) return;
    const now = this.video.currentTime, shot = this.line?.shot;
    const near = (remark) => remark.id === this.chosen || (remark.shot === shot && Math.abs(seconds(remark) - now) < 0.6);
    this.sheet.marks = [...this.mine.filter((remark) => !CLOSED.includes(remark.status) && near(remark)), ...Object.entries(this.circles).map(([color, area]) => ({ color, area }))]
      .map(({ color, area }) => ({ color, area, number: numberOf(color) }));
    this.sheet.draw(this.video.paused ? [] : (this.sheet.marks = []));
  }

  list() {
    const groups = Map.groupBy(this.mine.filter((remark) => !CLOSED.includes(remark.status)), (remark) => remark.shot);
    const choose = (remark) => { this.chosen = remark.id; this.video.pause(); this.seek(seconds(remark)); this.list(); this.marks(); };
    const line = (remark) => h(`div.remark${remark.id === this.chosen ? ".chosen" : ""}`, { style: { "--c": colorVar(remark.color) } }, h("span.number", numberOf(remark.color)),
      h("div", h("button.link", { onclick: () => choose(remark) }, remark.text),
        h("p.quiet.small", [remark.source === "voice" ? "source_voice" : "source_text", `scope_${remark.scope}`, `status_${remark.status}`].map((key) => t(key)).join(" · "))),
      remark.status === "todo" ? h("button.tiny", { "aria-label": t("remove"), title: t("remove"), onclick: () => act("remove_correction", { id: remark.id }) }, icon("close")) : null);
    redraw(this.remarks, h("h2", t("remarks")), groups.size ? null : h("p.quiet", t("no_remark")),
      this.undecided().map(([element]) => h("div.stack", h("p", nameOf(element)), h("button", { onclick: () => this.show("compare", element) }, t("compare_versions")), this.choice(element))),
      [...groups].sort(([a], [b]) => a - b).map(([shot, items]) => [h("p.quiet.small", t("kind_shot", { n: shot }), items.length > 1 ? ` · ${t("remark_group")}` : ""), items.map(line)]),
      h("p.quiet.small", t("wider_request")));
  }

  // --- Before and after ---------------------------------------------------------------------------------
  /** Corrected elements waiting for a choice: [element, { before, after }]. */
  undecided() {
    const found = this.mine.filter((remark) => remark.status === "to_check").flatMap((remark) => Object.entries(remark.results));
    return [...new Map(found.filter(([, result]) => !result.kept))];
  }

  choice(element) {
    const decide = async (keep) => { if (await act("decide", { element, keep_new: keep })) this.show("video"); };
    return h("div.actions", h("button.main", { onclick: () => decide(true) }, t("keep_new")), h("button", { onclick: () => decide(false) }, t("keep_old")));
  }

  show(view, wanted) {
    this.view = view;
    this.video.pause();
    if (view === "compare") {
      const all = this.undecided(), [element, result] = all.find(([name]) => name === wanted) ?? all[0] ?? [];
      const side = (id, label) => {
        const version = app.data.project.elements[element].versions.find((one) => one.id === id), src = version && fileUrl(version.file);
        if (!version) return null;
        const media = src.endsWith(".mp4") ? h("video", { src, autoplay: true, loop: true, muted: true, playsInline: true }) : h("img", { src, alt: t(label) });
        return h("div.film", { style: { "--ratio": ratio() } }, media, h("span.tag", t(label)));
      };
      redraw(this.films, element ? [side(result.before, "before"), side(result.after, "after")] : h("p.quiet", t("nothing_to_compare")));
    } else this.films.replaceChildren(...(view === "both" ? [this.first, this.other] : [this.first]));
    this.head();
  }

  // --- The rows of time ------------------------------------------------------------------------------------
  rows() {
    const { elements } = app.data.project, total = this.length;
    const at = (line) => ({ left: `${(line.start / total) * 100}%`, width: `calc(${(line.duration_s / total) * 100}% - 3px)` });
    const seekAt = (event) => { const box = event.currentTarget.getBoundingClientRect(); this.seek(((event.clientX - box.left) / box.width) * total); };
    const row = (name, look, ...nodes) => [h("span.quiet.small", t(name)), h(look, { onclick: seekAt }, nodes)];
    const every = [1, 2, 5, 10, 15, 30, 60, 120].find((step) => total / step <= 8) ?? 300;
    const ticks = Array.from({ length: Math.ceil(total / every) }, (_, i) => h("span.time", { style: { left: `${((i * every) / total) * 100}%` } }, clock(i * every).replace(/\.0$/, "")));
    const block = (line) => {
      const count = this.todo.filter((remark) => remark.shot === line.shot).length, state = elements[`${PART[this.stage]}:${line.shot}`]?.state ?? "todo";
      return h(`div.block.${count ? "marked" : state === "provisional" ? "review" : state}`, { style: at(line) }, h("strong", t("kind_shot", { n: line.shot })),
        count ? t(count > 1 ? "n_remarks" : "one_remark", { n: count }) : t(`state_${state}`));
    };
    const sketch = (line) => { const image = currentOf(`image:${line.shot}`); return image ? h("img", { src: fileUrl(image.file), alt: "", style: at(line) }) : null; };
    const voice = (line) => h("div.voice-line", { style: at({ start: line.start, duration_s: line.voice_s }), title: line.dialogue }, `« ${line.dialogue} »`);
    redraw(this.time, row("time", "div.track", ticks, this.playhead), row("row_video", "div.track.tall", this.lines.map(block)),
      this.stage === "animatic" ? null : row("row_animatic", "div.track", this.lines.map(sketch)),
      row("row_voice", "div.track", this.lines.filter((line) => line.voice_s && line.dialogue).map(voice)),
      currentOf("music") ? row("row_music", "div.track", h("div.music-line", { style: { left: "0", right: "3px" } }, elements.music.data?.description || t("kind_music"))) : null);
  }

  follow() {
    const now = this.video.currentTime, { paused } = this.video;
    if (this.clock) this.clock.textContent = `${clock(now)}${paused ? ` · ${t("paused")}` : ""}`;
    this.playhead.style.left = `${(now / this.length) * 100}%`;
    if (this.loop && !paused && now > this.loop.start + this.loop.duration_s - 0.06) this.seek(this.loop.start);
    const shot = this.line?.shot;
    if (shot !== this.shown) { this.shown = shot; if (this.version) { this.head(); this.voices(); } }
    if (this.view !== "both") return;
    if (Math.abs(this.second.currentTime - now) > 0.15) this.second.currentTime = now;
    if (this.second.paused !== paused) { if (paused) this.second.pause(); else this.second.play().catch(() => {}); }
  }

  // --- Remarks ---------------------------------------------------------------------------------------
  async add(text, source = "text") {
    if (!text?.trim()) return null;
    this.video.pause();
    // Several circles may wait: « the blue one is too dark » names its own.
    const drawn = Object.keys(this.circles), named = spokenColor(text);
    const color = drawn.includes(named) ? named : drawn.at(-1) ?? this.sheet.color, area = this.circles[color] ?? [];
    const added = await act("add_correction", { stage: this.stage, shot: this.line?.shot, text, color, area, source, scope: this.scope,
      timecode: this.video.currentTime, picture: capture(this.video, area.length ? [{ color, area }] : []) });
    if (!added) return null;
    delete this.circles[color];
    if (source === "text") app.drafts.delete("remark-text");
    this.sheet.color = COLORS[(COLORS.indexOf(color) + 1) % COLORS.length];
    this.last = added.id;
    this.moved();
    return added;
  }

  // --- By voice ----------------------------------------------------------------------------------------
  async voiceMode(on) {
    this.voiceOn = on;
    this.node.classList.toggle("voice", on);
    this.say(t("mic_loading"));
    await this.microphone(on);
    if (on && this.mic) this.say(t("mic_hint"));
  }

  async microphone(on) {
    this.mic?.close();
    this.mic = null;
    if (on) {
      const mic = new Microphone({ playing: () => !this.video.paused, onstart: () => this.video.paused && this.say(t("listening")), onsentence: (heard) => this.hear(heard) });
      this.mic = mic;
      this.moved();
      try { await mic.open(); } catch (error) {
        this.mic = null;
        this.say(t(error.message === "dictation" ? "e_dictation_missing" : "mic_refused"));
        if (!this.voiceOn) toast(this.note);
      }
      if (this.mic !== mic) mic.close();
    }
    this.moved();
  }

  say(note, heard = "") {
    this.note = note;
    this.heard = heard;
    this.voices();
    if (!this.voiceOn && heard) toast(note || heard);
  }

  async hear({ text, command, film, delay_ms }) {
    if (film) return this.say(t("film_heard"));
    if (command) return this.obey(command, text, delay_ms);
    if (!text) return this.video.paused ? this.say(t("heard_nothing")) : null;
    if (!this.video.paused) return this.say(t("say_pause_first"));
    const added = await this.add(text, "voice");
    return added ? this.say(t("noted_shot", { n: added.shot }), text) : null;
  }

  async obey({ name, n }, text, delay = 0) {
    const now = this.video.currentTime, index = this.lines.indexOf(this.line), to = (line) => { if (line) this.seek(line.start); };
    if (name === "pause" && !this.video.paused) {
      this.video.pause();
      this.seek(now - delay / 1000 - app.data.settings.pause_back_s);       // back to what was on screen
    } else if (name === "play") this.play();
    else if (name === "back") this.seek(now - (n ?? 3));
    else if (name === "forward") this.seek(now + (n ?? 3));
    else if (name === "next_shot") to(this.lines[index + 1]);
    else if (name === "previous_shot") to(this.lines[Math.max(0, index - 1)]);
    else if (name === "shot") to(this.lines.find((line) => line.shot === n));
    else if (name === "replay") { to(this.line); this.play(); } else if (name === "undo" && this.last) {
      await act("remove_correction", { id: this.last });
      this.last = null;
      return this.say(t("undone"), text);
    } else if (name === "fix_all") {
      this.say("", text);
      return launchCorrections(this.stage);
    }
    return this.say("", text);
  }

  voices() {
    if (!this.voiceOn || !app.data?.project) return;
    const { elements } = app.data.project, state = (line) => (line === this.line ? "here" : elements[`${PART[this.stage]}:${line.shot}`]?.state ?? "todo");
    redraw(this.voicebar, h(`button.mic${this.mic ? ".on" : ""}`, { "aria-label": t(this.mic ? "mic_stop" : "mic_start"), title: t(this.mic ? "mic_stop" : "mic_start"),
      onclick: () => this.microphone(!this.mic) }, icon("mic")),
    h("div", { "aria-live": "polite" }, h("p.heard", this.heard ? `« ${this.heard} »` : ""), h("p.warn", this.note ?? "")),
    h("div.stack", h("span.quiet", this.line ? t("shot_state", { n: this.line.shot, state: this.video.paused ? t("paused") : clock(this.video.currentTime) }) : ""),
      h("button.link", { onclick: () => this.voiceMode(false) }, t("all_settings"))),
    h("div.pieces", this.lines.map((line) => h(`i.${state(line)}`, { style: { "--size": line.duration_s } }))));
  }
}
