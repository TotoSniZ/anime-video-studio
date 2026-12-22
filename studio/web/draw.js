// Circling a defect on a picture or on a paused film.
import { act, app, closeDialog, dialog, h, kindOf, partOf, showQuote, t, toast } from "./core.js";

export const COLORS = ["orange", "blue", "yellow", "pink", "green"];
const SPOKEN = { orange: /\borange\b/i, blue: /\b(bleue?|blue)\b/i, yellow: /\b(jaune|yellow)\b/i, pink: /\b(rose|pink)\b/i, green: /\b(verte?|green)\b/i };
export const spokenColor = (text) => COLORS.find((name) => SPOKEN[name].test(text));
export const colorVar = (name) => `var(--${name})`;
const real = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();

function paint(pen, width, height, marks) {
  const size = Math.max(3, Math.min(width, height) / 110);
  for (const { color, area, number } of marks) {
    if (!area?.length) continue;
    pen.lineJoin = pen.lineCap = "round";
    pen.beginPath();
    area.forEach(([x, y], i) => (i ? pen.lineTo(x * width, y * height) : pen.moveTo(x * width, y * height)));
    pen.strokeStyle = "#17181c";                  // dark edge: an orange circle stays visible on an orange coat
    pen.lineWidth = size * 2;
    pen.stroke();
    pen.strokeStyle = pen.fillStyle = real(color);
    pen.lineWidth = size;
    pen.stroke();
    if (!number) continue;
    const corner = area.reduce((best, point) => (point[0] - point[1] > best[0] - best[1] ? point : best)), r = size * 3.6;
    const x = Math.min(corner[0] * width + r, width - r), y = Math.max(corner[1] * height - r, r);
    pen.beginPath();
    pen.arc(x, y, r, 0, 7);
    pen.fill();
    pen.fillStyle = "#17181c";
    pen.font = `700 ${r * 1.2}px "Segoe UI", sans-serif`;
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.fillText(number, x, y);
  }
}

/** A transparent sheet over the picture. marks: [{ color, area, number }] with points between 0 and 1. */
export class Sheet {
  constructor(onstart, onend) {
    this.marks = [];
    this.color = COLORS[0];
    this.canvas = h("canvas");
    let points = null;
    const at = (event) => {
      const box = this.canvas.getBoundingClientRect(), inside = (value) => Math.min(1, Math.max(0, value));
      return [inside((event.clientX - box.left) / box.width), inside((event.clientY - box.top) / box.height)];
    };
    this.canvas.addEventListener("pointerdown", (event) => {
      onstart();
      try { this.canvas.setPointerCapture(event.pointerId); } catch { /* pointer already released */ }
      points = [at(event)];
    });
    this.canvas.addEventListener("pointermove", (event) => {
      if (!points) return;
      points.push(at(event));
      this.draw([{ color: this.color, area: points }]);
    });
    const stop = () => {
      const drawn = points;
      points = null;
      if (drawn?.length > 4) {
        const step = Math.ceil(drawn.length / 200);
        onend(this.color, drawn.filter((_, i) => i % step === 0));
      } else if (drawn) this.draw();
    };
    this.canvas.addEventListener("pointerup", stop);
    this.canvas.addEventListener("pointercancel", stop);
    new ResizeObserver(() => this.draw()).observe(this.canvas);
  }

  draw(extra = []) {
    const { canvas } = this;
    canvas.width = canvas.clientWidth * devicePixelRatio;
    canvas.height = canvas.clientHeight * devicePixelRatio;
    paint(canvas.getContext("2d"), canvas.width, canvas.height, [...this.marks, ...extra]);
  }
}

/** The picture with its circles, as Claude will see it. */
export function capture(source, marks) {
  const width = source.videoWidth || source.naturalWidth, height = source.videoHeight || source.naturalHeight;
  if (!width) return undefined;
  const scale = Math.min(1, 1000 / Math.max(width, height)), canvas = h("canvas", { width: Math.round(width * scale), height: Math.round(height * scale) });
  const pen = canvas.getContext("2d");
  pen.drawImage(source, 0, 0, canvas.width, canvas.height);
  paint(pen, canvas.width, canvas.height, marks);
  return canvas.toDataURL("image/jpeg", 0.85);
}

export async function launchCorrections(stage) {
  const answer = await act("launch_corrections", { stage });
  if (answer?.quote) showQuote(answer.quote, (id) => act("approve", { id }));
  else if (answer) toast(t("launched"));
}

/** Circle a defect on one picture or one clip, from its step. */
export function circleDialog(element, media) {
  const stage = kindOf(element) === "image" ? "animatic" : "edit", film = media.tagName === "VIDEO";
  let area = [];
  const sheet = new Sheet(() => film && media.pause(), (color, points) => { area = points; sheet.marks = [{ color, area }]; sheet.draw(); });
  const text = h("input", { placeholder: t("describe"), "aria-label": t("describe") });
  const add = async (launch) => {
    if (!text.value.trim()) return toast(t("e_remark_incomplete"));
    const added = await act("add_correction", { stage, shot: Number(partOf(element)), text: text.value, color: sheet.color, area, source: "text",
      timecode: 0, fix: kindOf(element), picture: capture(media, sheet.marks) });
    if (!added) return null;
    closeDialog();
    return launch ? launchCorrections(stage) : null;
  };
  const time = film ? h("input", { type: "range", min: 0, max: 1000, value: 0, "aria-label": t("time"),
    oninput: (event) => { media.currentTime = (event.target.value / 1000) * (media.duration || 0); } }) : null;
  dialog(h("h2", t("circle_defect")), h("div.films.framed", h("div.film", { style: { "--ratio": app.data.project.video.ratio.replace(":", "/") } }, media, sheet.canvas)),
    time, text, h("div.actions", h("button.accent", { onclick: () => add(true) }, t("launch_correction")), h("button", { onclick: () => add(false) }, t("add")),
      h("button", { onclick: closeDialog }, t("cancel"))));
}
