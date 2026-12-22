// What the film may cost, and what it really cost. Only an indication.
import { act, app, h, money, moneys, t } from "./core.js";

const named = (value) => value[app.language] ?? value.en ?? value;
const cell = (amount) => {                         // the euros under the dollars, to fit on a phone
  const [dollars, euros] = moneys(amount).split(" (");
  return [dollars, euros ? h("span.quiet.small", euros.replace(")", "")) : null];
};
const range = ({ low, usual, high }) => (high ? t("cost_range", { low: money(low), high: money(high) }) : "");

const spell = (minutes) => (minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")}`);

/** One line: « about 16 $, between 14 and 26 $ ». */
export function costLine({ costs }) {
  const { usual } = costs.planned;
  return h("p.quiet.small", t("cost_estimate"), " ", usual ? `${t("cost_about", { price: moneys(usual) })}, ${range(costs.planned)}` : t("cost_free"), ". ",
    t("cost_note"));
}

/** The whole film, for each way of sharing the shots. */
export function estimate({ costs }) {
  const line = (mode) => {
    const cost = costs.modes[mode], here = mode === costs.mode;
    return h(`tr${here ? ".here" : ""}`, h("th", { scope: "row" }, t(`share_${mode}`), h("span.quiet.small", t("cost_paid_shots", { n: cost.paid_shots }), cost.minutes ? h("span", ", ", t("cost_time", { time: spell(cost.minutes) })) : null)),
      ["low", "usual", "high"].map((name) => h("td", cell(cost[name]))),
      h("td", here ? h("span.good.small", t("cost_present")) : h("button.tiny", { onclick: () => act("video_mode", { mode }) }, t("cost_choose"))));
  };
  const timed = Object.values(costs.modes).find((mode) => mode.minutes);
  return h("section.panel.stack", h("h3", t("cost_title")), h("div.scroll", h("table.costs", h("thead", h("tr", ["cost_sharing", "cost_low", "cost_usual", "cost_high"]
    .map((name) => h("th", { scope: "col" }, t(name))), h("td"))), h("tbody", ["auto", "local", "paid"].map(line)))),
  h("p.quiet.small", t("cost_note"), " ", timed ? `${t("cost_time_note", { card: timed.on })} ` : "", costs.learned.own ? t("cost_own", { n: costs.learned.shots }) : t("cost_public", { n: costs.learned.enough })));
}

/** Planned and real, shot by shot. */
export function comparison({ costs }) {
  if (!costs.shots.length) return null;
  const row = (name, about, planned, real, tries, lost) => h("tr", h("th", { scope: "row" }, name, h("span.quiet.small", about)), h("td", cell(planned)), h("td", cell(real)),
    h("td", tries), h("td", lost ? h("span.warn", cell(lost)) : money(0)));
  const tries = costs.shots.reduce((sum, shot) => sum + shot.tries, 0), other = costs.more.usual || costs.other_real;
  return h("section.panel.stack", h("h3", t("cost_compare")), h("div.scroll", h("table.costs", h("thead", h("tr", ["cost_shot", "cost_planned", "cost_real", "cost_tries", "cost_lost"]
    .map((name) => h("th", { scope: "col" }, t(name))))),
  h("tbody", costs.shots.map((shot) => row(t("kind_shot", { n: shot.shot }), `${t(`level_${shot.level}`)}, ${named(shot.name)}`, shot.planned.usual, shot.real, String(shot.tries), shot.lost)),
    other ? row(t("cost_other"), "", costs.more.usual, costs.other_real, "", 0) : null),
  h("tfoot", row(t("cost_total"), "", costs.planned.usual, costs.real, String(tries), costs.lost)))), h("p.quiet.small", t("cost_note")));
}
