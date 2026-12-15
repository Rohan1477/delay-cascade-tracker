"use strict";

// Loads the month's summary, then one day's cascades, then one aircraft's day.
// Text from the API is only ever added as text (append or textContent), never as HTML.

const byId = (id) => document.getElementById(id);

// What the page is showing. The date and tail are also kept in the URL. `root` is the departure time
// of the chosen cascade's first leg, because one aircraft can have two cascades in a day.
const selected = { date: "", tail: "", root: "" };
let meta; // summary.meta: the available dates and the thresholds the pipeline used
const CLEARLY_BETTER = 0.1; // the model must cut a simple guess's error by 10% to be called better
const FEW_DEPARTURES = 500; // an hour with fewer gets a grey bar: a few cascades swing its share
const latestRequest = { results: 0, cascades: 0, chain: 0 }; // number of the newest request

// --- Start ------------------------------------------------------------------

async function start() {
  setStatus("cascades", "Loading…");
  const summary = await load("results", "summary", renderResults);
  if (!summary) {
    // Without the summary there are no dates to pick, so repeat the error at the top of the page.
    setStatus("cascades", byId("results-status").textContent, true);
    return;
  }

  const { dates, default_date, default_tail, month, delay_threshold_min } = meta;
  byId("month").textContent = ` for ${formatDate(month + "-01", { month: "long", year: "numeric" })}`;
  byId("threshold").textContent = delay_threshold_min;

  const dateInput = byId("date");
  dateInput.min = dates[0];
  dateInput.max = dates[dates.length - 1];
  dateInput.disabled = false;
  dateInput.addEventListener("change", () => {
    if (dateInput.value) showDate(dateInput.value);
  });

  // A link can name a date, a tail number or both. With neither, open the example.
  const link = new URLSearchParams(location.search);
  const date = link.get("date") || default_date;
  const tail = link.get("tail") || (link.get("date") ? "" : default_tail);
  dateInput.value = date;
  showDate(date, tail.trim().toUpperCase());
}

// Shows a day's cascades and one aircraft: `tail` if given, otherwise the day's top cascade.
async function showDate(date, tail = "") {
  selected.date = date;
  selected.tail = "";
  updateUrl();
  if (tail) {
    showTail(tail);
  } else {
    byId("chain-heading").textContent = "One aircraft’s day";
    showMessage("chain", "");
  }

  const day = await load("cascades", "cascades?" + new URLSearchParams({ date }), renderCascades);
  if (!day) return;
  markSelected();
  if (tail) {
    scrollListToSelected();
  } else if (day.cascades.length > 0) {
    showTail(day.cascades[0].tail);
  } else {
    showMessage("chain", "There is no cascade to show for this day. Try another date.");
  }
}

function showTail(tail, root = "") {
  selected.tail = tail;
  selected.root = root;
  updateUrl();
  markSelected();
  byId("chain-heading").textContent = `${tail} on ${formatDate(selected.date)}`;
  load("chain", "chain?" + new URLSearchParams({ tail, date: selected.date }), renderChain);
}

function updateUrl() {
  const query = new URLSearchParams({ date: selected.date });
  if (selected.tail) query.set("tail", selected.tail);
  history.replaceState(null, "", "?" + query);
}

// --- Loading ----------------------------------------------------------------

// Fetches `url` and puts what `render` returns into a section of the page.
// Returns the data, or undefined after an error or if a newer request has replaced this one.
async function load(section, url, render) {
  const request = ++latestRequest[section];
  const body = byId(section + "-body");
  setStatus(section, "Loading…");
  body.inert = true; // the old content stays, dimmed and not clickable, until the new arrives

  let data;
  let problem = "";
  try {
    data = await getJson(url);
  } catch (error) {
    problem = error.message;
  }
  if (request !== latestRequest[section]) return undefined; // a later click has taken over

  setStatus(section, problem && `Could not load this. ${problem}`, Boolean(problem));
  body.replaceChildren(...(data ? render(data) : []));
  body.inert = false;
  return data;
}

async function getJson(url) {
  let response;
  let data;
  try {
    response = await fetch(url);
    data = await response.json();
  } catch {
    throw new Error("The server did not answer, or its answer could not be read.");
  }
  if (!response.ok) {
    const hasMessage = typeof data.detail === "string";
    throw new Error(hasMessage ? data.detail : `The server returned error ${response.status}.`);
  }
  return data;
}

// Replaces a section's content with a message, and ignores any request still running for it.
function showMessage(section, message) {
  latestRequest[section] += 1;
  setStatus(section, message);
  byId(section + "-body").replaceChildren();
}

function setStatus(section, message, isError = false) {
  const status = byId(section + "-status");
  status.textContent = message;
  status.className = isError ? "error" : "";
}

// --- The day's cascades -----------------------------------------------------

function renderCascades(day) {
  if (day.cascades.length === 0) {
    return [el("p", "", `No cascades on ${formatDate(day.date)}.`)];
  }
  const count =
    day.total > day.cascades.length
      ? `Top ${day.cascades.length} of ${day.total} cascades`
      : `${day.total} ${day.total === 1 ? "cascade" : "cascades"}`;
  const items = day.cascades.map((cascade) => el("li", "", cascadeButton(cascade)));
  return [
    el("p", "", `${count}, ranked by the total delay of the downstream legs. Select one to see its day.`),
    el("ol", "cascade-list", ...items),
  ];
}

function cascadeButton(cascade) {
  const { root, tail } = cascade;
  // A flight can start a cascade by leaving on time and losing time in the air.
  const start = root.dep_delay >= meta.delay_threshold_min
    ? `left ${lateness(root.dep_delay)}`
    : `reached ${root.dest} ${lateness(root.arr_delay)}`;
  const total = `${formatNumber(cascade.downstream_delay_min)} min over ${cascade.downstream_legs} legs`;

  const button = el("button", "cascade",
    el("span", "cascade-title",
      el("strong", "", `${cascade.rank}. ${tail}`),
      el("strong", "", total)),
    el("span", "", cascade.route.join(" → ")),
    el("span", "note", `Started at ${root.origin}, ${start}`));
  button.type = "button";
  button.dataset.tail = tail;
  button.dataset.root = root.scheduled_departure;
  button.addEventListener("click", () => {
    showTail(tail, root.scheduled_departure);
    // On a phone the timeline is below the list, so bring it into view.
    const heading = byId("chain-heading");
    const top = heading.getBoundingClientRect().top;
    if (top < 0 || top > window.innerHeight * 0.6) heading.scrollIntoView();
  });
  return button;
}

// Marks the chosen cascade, or the aircraft's first one if only a tail number is known.
function markSelected() {
  const buttons = [...document.querySelectorAll(".cascade")];
  const sameTail = buttons.filter((button) => button.dataset.tail === selected.tail);
  const chosen = sameTail.find((button) => button.dataset.root === selected.root) || sameTail[0];
  for (const button of buttons) button.setAttribute("aria-current", button === chosen);
}

// On a phone the list scrolls in its own box, so a selected row far down would start out hidden.
function scrollListToSelected() {
  const row = document.querySelector('.cascade[aria-current="true"]');
  if (!row) return;
  const list = row.closest("ol");
  list.scrollTop = row.offsetTop - list.offsetTop;
}

// --- One aircraft's day -----------------------------------------------------

function renderChain(chain) {
  const { legs, cascades } = chain;
  const scale = timeScale(legs);

  const rows = [];
  legs.forEach((leg, i) => {
    if (i > 0) rows.push(stopRow(legs[i - 1], leg, cascades, scale));
    rows.push(legRow(leg, cascades, scale));
  });
  const timeline = el("div", "timeline", axisRow(scale), el("ol", "", ...rows));
  timeline.style.setProperty("--tick", `${scale.tickPercent}%`); // spacing of the grid lines

  return [
    ...cascadeSentences(chain),
    el("ul", "legend",
      el("li", "", el("span", "key scheduled"), "Scheduled"),
      el("li", "", el("span", "key actual"), "Actual"),
      el("li", "", el("span", "key actual cascade-key"), "Actual, in a cascade"),
      el("li", "", el("span", "key ground"), "On the ground")),
    el("p", "note", "Clock times are local to the airport named beside them."),
    timeline,
    el("details", "", el("summary", "", "Show this day as a table"), chainTable(chain)),
  ];
}

function cascadeSentences({ legs, cascades }) {
  if (cascades.length === 0) {
    return [el("p", "", "This aircraft had no cascade on this day.")];
  }
  return cascades.map((cascade) => {
    const root = legs.find((leg) => leg.seq === cascade.root_seq);
    return el("p", "",
      `${root.origin} → ${root.dest} left ${lateness(root.dep_delay)} and arrived ` +
      `${lateness(root.arr_delay)}. The next ${cascade.downstream_legs} flights also left late, by `,
      el("strong", "", `${formatNumber(cascade.downstream_delay_min)} min in total`), ".");
  });
}

// Turns times into positions, as a percentage of the day's width. The day runs from the first
// time in the data to the last, so every bar fits however late the aircraft ran.
function timeScale(legs) {
  const times = legs.flatMap((leg) => [
    leg.scheduled_departure, leg.actual_departure, leg.scheduled_arrival, leg.actual_arrival,
  ].map(Date.parse));
  const start = Math.min(...times);
  const length = Math.max(...times) - start;
  const hours = length / 3600000;
  const tickHours = [1, 2, 3, 6, 12].find((step) => hours / step <= 8) || 24;
  return {
    hours,
    tickHours,
    tickPercent: (100 * tickHours) / hours,
    percent: (time) => (100 * (Date.parse(time) - start)) / length,
  };
}

// The axis counts hours instead of showing clock times, because the legs cross time zones.
function axisRow(scale) {
  const plot = el("div", "plot");
  for (let hour = 0; hour <= scale.hours; hour += scale.tickHours) {
    const left = (100 * hour) / scale.hours;
    if (left > 92) break; // no room for a label at the right edge; its grid line still shows
    const tick = el("span", "tick", `${hour} h`);
    tick.style.left = `${left}%`;
    plot.append(tick);
  }
  const row = el("div", "row axis", el("div", "note", "Hours from the day’s first departure"), plot);
  row.setAttribute("aria-hidden", "true"); // positions mean nothing to a screen reader
  return row;
}

function legRow(leg, cascades, scale) {
  const cascade = cascadeOf(leg, cascades);
  return el("li", cascade ? "row leg in-cascade" : "row leg",
    el("div", "",
      el("h3", "", `${leg.origin} → ${leg.dest} `, cascade && el("span", "tag", role(leg, cascade))),
      el("p", "", `Left ${leg.origin} ${dayClock(leg, "actual_departure")}, `,
        el("strong", "", lateness(leg.dep_delay))),
      el("p", "", `Arrived ${leg.dest} ${dayClock(leg, "actual_arrival")}, `,
        el("strong", "", lateness(leg.arr_delay)))),
    el("div", "plot",
      timeBar("scheduled", leg.scheduled_departure, leg.scheduled_arrival, scale),
      timeBar("actual", leg.actual_departure, leg.actual_arrival, scale)));
}

function cascadeOf(leg, cascades) {
  return cascades.find((c) => leg.seq >= c.root_seq && leg.seq <= c.last_seq);
}

function role(leg, cascade) {
  const position = leg.seq - cascade.root_seq;
  return position === 0 ? "Root" : `Downstream ${position} of ${cascade.downstream_legs}`;
}

// The row between two legs: a stop, where the delay grew or shrank, or a break in the chain.
function stopRow(previous, leg, cascades, scale) {
  if (leg.break_before) {
    return el("li", "break", el("strong", "", "Break in the chain. "), breakReason(previous, leg));
  }
  const inCascade = cascades.some((c) => leg.seq > c.root_seq && leg.seq <= c.last_seq);
  const left = scale.percent(previous.actual_arrival);
  const right = scale.percent(leg.actual_departure);
  const badge = el("p", "badge", ...stopChange(leg));
  badge.style.setProperty("--middle", `${(left + right) / 2}%`); // centred under the ground line

  return el("li", inCascade ? "row stop in-cascade" : "row stop",
    el("p", "note", `On the ground at ${leg.origin}: ${groundTime(previous, leg)}`),
    el("div", "plot",
      timeBar("ground", previous.actual_arrival, leg.actual_departure, scale),
      badge),
    isPossibleSwap(leg) && el("p", "swap", swapNote(leg)));
}

function timeBar(kind, from, to, scale) {
  const bar = el("div", `bar ${kind}`);
  const left = scale.percent(from);
  bar.style.left = `${left}%`;
  bar.style.width = `${Math.max(0, scale.percent(to) - left)}%`;
  return bar;
}

// What happened to the delay between landing and leaving again.
// absorbed_min is the arrival delay minus the next departure delay, so growth is its negative.
function stopChange(leg) {
  const turn = leg.turn_before;
  if (isPossibleSwap(leg)) return ["Not compared"]; // the two delays are probably unrelated
  if (turn.incoming_arr_delay <= 0 && leg.dep_delay <= 0) return ["No delay here"];
  return changeLabel(-turn.absorbed_min);
}

// A symbol and a word, so the direction never depends on colour.
function changeLabel(growth, subject = "Delay ", decimals = 0) {
  if (growth === 0) return [`${subject}unchanged`];
  const grew = growth > 0;
  const symbol = el("span", grew ? "symbol grew" : "symbol shrank", grew ? "▲" : "▼");
  symbol.setAttribute("aria-hidden", "true");
  const amount = formatNumber(Math.abs(growth), decimals);
  return [symbol, ` ${subject}${grew ? "grew" : "shrank"} ${amount} min`];
}

function groundTime(previous, leg) {
  const scheduled = minutesBetween(previous.scheduled_arrival, leg.scheduled_departure);
  const actual = minutesBetween(previous.actual_arrival, leg.actual_departure);
  // Below zero means the next flight was due out, or recorded as leaving, before this one landed.
  const text = (minutes) => (minutes < 0 ? "none" : `${formatNumber(minutes)} min`);
  return `${text(scheduled)} scheduled, ${text(actual)} actual`;
}

function breakReason(previous, leg) {
  if (leg.break_before === "airport_mismatch") {
    return `The aircraft landed at ${previous.dest}, but its next flight here left from ` +
      `${leg.origin}. A flight in between is not shown, perhaps because it was diverted or is not in ` +
      "the data, so delay is not traced across this gap.";
  }
  if (leg.break_before === "other_date") {
    return "In between, the aircraft flew at least one flight that is listed under another date, " +
      "because one of them ran so late. Delay is not traced across this gap.";
  }
  const ground = minutesBetween(previous.scheduled_arrival, leg.scheduled_departure);
  return `The schedule shows ${ground} min on the ground at ${leg.origin}, over the limit of ` +
    `${meta.max_ground_min} used here. The aircraft may have flown an international flight, which ` +
    "this data does not include, so delay is not traced across this gap.";
}

function isPossibleSwap(leg) {
  return leg.turn_before?.excluded_reason === "short_ground";
}

function swapNote(leg) {
  const ground = leg.turn_before.sched_ground_min;
  const schedule = ground < 0
    ? `This flight was due out ${-ground} min before the previous one was due in.`
    : `Only ${ground} min on the ground was scheduled.`;
  return `Possible aircraft swap. ${schedule} These two flights were probably not planned for ` +
    "the same aircraft, so a cascade is not followed across this stop.";
}

// The same facts as the timeline, plus the scheduled times and the reported causes.
function chainTable({ legs, cascades }) {
  const headers = ["Leg", "Flight", "Before this leg", "Scheduled departure", "Actual departure",
    "Departure delay", "Scheduled arrival", "Actual arrival", "Arrival delay", "Cascade",
    "Causes the airline reported"];
  const rows = legs.map((leg, i) => {
    const cascade = cascadeOf(leg, cascades);
    return [
      `${leg.seq}. ${leg.origin} → ${leg.dest}`,
      leg.flight_number,
      i === 0 ? "First leg" : beforeLeg(legs[i - 1], leg),
      `${dayClock(leg, "scheduled_departure")} ${leg.origin}`,
      `${dayClock(leg, "actual_departure")} ${leg.origin}`,
      lateness(leg.dep_delay),
      `${dayClock(leg, "scheduled_arrival")} ${leg.dest}`,
      `${dayClock(leg, "actual_arrival")} ${leg.dest}`,
      lateness(leg.arr_delay),
      cascade ? role(leg, cascade) : "No",
      causesText(leg.causes),
    ];
  });
  const box = table("Every leg, with times local to each airport", headers, rows);
  box.classList.add("wide");
  return box;
}

function beforeLeg(previous, leg) {
  if (leg.break_before) return `Break in the chain. ${breakReason(previous, leg)}`;
  return el("div", "", ...stopChange(leg), `. Ground time: ${groundTime(previous, leg)}.`,
    isPossibleSwap(leg) && " Possible aircraft swap.");
}

function causesText(causes) {
  if (!causes) return "None reported";
  const names = {
    carrier: "airline", weather: "weather", nas: "air traffic system", security: "security",
    late_aircraft: "late aircraft",
  };
  return Object.keys(names)
    .filter((key) => causes[key] > 0)
    .map((key) => `${names[key]} ${causes[key]} min`)
    .join(", ");
}

// --- The month's results ----------------------------------------------------

function renderResults(summary) {
  meta = summary.meta;
  return [
    el("div", "model", ...modelResults(summary.model)),
    el("div", "columns even",
      el("div", "", ...airportResults(summary.absorption_by_hub)),
      el("div", "", ...hourResults(summary.cascade_starts_by_hour))),
  ];
}

function modelResults(model) {
  const heading = el("h3", "", "Does more ground time go with less delay?");
  if (!model) {
    return [heading, el("p", "", "There is no model result: it could not be fitted to this data.")];
  }
  const { headline, test_mae_min: errors, test_dates: testDates } = model;
  const gain = headline.absorbed_per_10_min_ground;
  const includesZero = headline.interval_low <= 0 && headline.interval_high >= 0;
  const testPeriod = testDates.map((date) => formatDate(date, { month: "short", day: "numeric" }));

  return [
    heading,
    el("p", "headline",
      "Each extra 10 min of scheduled ground time was associated with ",
      el("strong", "", `${formatNumber(Math.abs(gain), 1)} min ${gain < 0 ? "less" : "more"} delay absorbed`),
      ` at the stop (${headline.interval_level * 100}% interval: ` +
      `${formatNumber(headline.interval_low, 1)} to ${formatNumber(headline.interval_high, 1)}` +
      `${headline.interval_low < 0 ? ", where negative means less" : ""}).`),
    includesZero && el("p", "",
      "The interval includes zero, so this data does not show a clear link either way."),
    el("p", "",
      `This covers stops with ${headline.ground_min_from} to ${headline.ground_min_to} min of ` +
      `scheduled ground time. That is ${formatNumber(100 * headline.share_of_late_turns)}% of the stops ` +
      `compared, where an aircraft arrived at least ${model.min_incoming_delay_min} min late and flew on. ` +
      "It is an association. It does not show that adding ground time would cause less delay."),
    el("p", "", `It is also an average over an uneven link: ${headline.by_part.map(partText).join(", and ")}.`),
    el("h3", "", "How far off are the model’s predictions?"),
    el("p", "", modelVerdict(model)),
    valueTable(
      `Average error on ${formatNumber(model.test_turns)} stops from ${testPeriod.join(" to ")}, ` +
        "days the model was not fitted on",
      ["Way to predict the next departure delay", "Average error"],
      [
        { cells: ["This model"], value: errors.model },
        ...simpleGuesses(model).map((guess) => ({ cells: [`Simple guess: ${guess.name}`], value: guess.error })),
      ],
      (value) => `${formatNumber(value, 1)} min`),
  ];
}

function partText(part) {
  return `${formatNumber(part.absorbed_per_10_min_ground, 1)} min per extra 10 for stops of ` +
    `${part.ground_min_from} to ${part.ground_min_to} min`;
}

function simpleGuesses({ test_mae_min: errors, typical_absorbed_min: typical }) {
  return [
    { name: `the incoming delay minus ${formatNumber(typical)} min, the typical amount absorbed`, error: errors.typical_change },
    { name: "the same as the incoming delay", error: errors.same_as_incoming },
    { name: "always the average delay", error: errors.average_delay },
  ];
}

// Compares the model with the best simple guess. The errors are rounded first, as they are in the
// table, so the sentence always agrees with the numbers beside it.
function modelVerdict(model) {
  const round = (value) => Number(value.toFixed(1));
  const error = round(model.test_mae_min.model);
  const best = simpleGuesses(model).reduce((a, b) => (b.error < a.error ? b : a));
  const bestError = round(best.error);

  if (error <= bestError * (1 - CLEARLY_BETTER)) return "The model is better than every simple guess below.";
  const comparison = error < bestError ? "only slightly better than" : error > bestError ? "worse than" : "no better than";
  return `The model is ${comparison} a simple guess: ${best.name}. It describes how delay and ground ` +
    "time go together, but it is not a good way to predict a delay.";
}

function airportResults(airports) {
  // Most delay absorbed first, with the catch-all "Other" row last.
  const sorted = [...airports].sort((a, b) =>
    (a.airport === "Other") - (b.airport === "Other") || b.mean_absorbed - a.mean_absorbed);
  return [
    el("h3", "", "Where do late aircraft make up time?"),
    el("p", "", "A few very long delays can move an average a lot, so compare it with the typical stop."),
    valueTable(
      `Stops where the aircraft arrived at least ${meta.delay_threshold_min} min late, without possible swaps`,
      ["Airport", "Stops", "Ground time, median min", "Typical change (median)", "Average change"],
      sorted.map((row) => ({
        cells: [
          row.airport,
          formatNumber(row.turns),
          formatNumber(row.median_ground_min),
          el("span", "change", ...changeLabel(-row.median_absorbed, "", Number.isInteger(row.median_absorbed) ? 0 : 1)),
        ],
        value: -row.mean_absorbed,
        colour: row.mean_absorbed > 0 ? "shrank" : "grew",
      })),
      (value) => el("span", "change", ...changeLabel(Number(value.toFixed(1)), "", 1))),
  ];
}

function hourResults(hours) {
  return [
    el("h3", "", "When do cascades start?"),
    el("p", "",
      "A cascade needs two more flights later the same day, so evening hours are low by construction. " +
      `Grey bars are hours with under ${FEW_DEPARTURES} departures, too few to trust the share.`),
    valueTable(
      "Share of departures that started a cascade, by scheduled local departure hour",
      ["Hour", "Departures", "Cascades started", "Share"],
      hours.map((row) => ({
        cells: [
          `${String(row.hour).padStart(2, "0")}:00`,
          formatNumber(row.departures),
          formatNumber(row.cascades),
        ],
        value: row.departures ? (100 * row.cascades) / row.departures : 0,
        colour: row.departures < FEW_DEPARTURES ? "few" : "",
      })),
      (value) => (value > 0 && value < 0.1 ? "<0.1%" : `${formatNumber(value, 1)}%`)),
  ];
}

// A table whose last column shows each row's value as text and as a bar. `colour` is optional.
function valueTable(caption, headers, rows, formatValue) {
  const values = rows.map((row) => row.value);
  const low = Math.min(0, ...values);
  const high = Math.max(0, ...values);
  const percent = (value) => (100 * (value - low)) / (high - low || 1);

  return table(caption, headers, rows.map(({ cells, value, colour = "" }) => {
    const fill = el("div", `fill ${colour}`);
    fill.style.left = `${percent(Math.min(0, value))}%`;
    fill.style.width = `${percent(Math.max(0, value)) - percent(Math.min(0, value))}%`;
    return [...cells, el("div", "value", el("span", "", formatValue(value)), el("div", "track", fill))];
  }));
}

// --- Small helpers ----------------------------------------------------------

// Creates an element. Children can be elements or text; false, null and "" are skipped.
function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter(Boolean)); // append() adds strings as plain text
  return node;
}

// A table that scrolls inside its own box when it is too wide for the screen.
function table(caption, headers, rows) {
  const head = el("tr", "", ...headers.map((text) => el("th", "", text)));
  const body = rows.map(([first, ...rest]) => {
    const rowHeader = el("th", "", first);
    rowHeader.scope = "row";
    return el("tr", "", rowHeader, ...rest.map((cell) => el("td", "", cell)));
  });
  const box = el("div", "scroll",
    el("table", "", el("caption", "", caption), el("thead", "", head), el("tbody", "", ...body)));
  box.tabIndex = 0; // lets the keyboard scroll it
  box.setAttribute("role", "region");
  box.setAttribute("aria-label", caption);
  return box;
}

// "2026-09-03T08:00-04:00" is already local to the airport, so the clock time is cut straight
// out of the text. Formatting a Date instead would convert it to the viewer's time zone.
function clock(time) {
  return time.slice(11, 16);
}

// Adds the date when a time falls on a different day from the flight's scheduled departure.
function dayClock(leg, field) {
  const date = leg[field].slice(0, 10);
  if (date === leg.scheduled_departure.slice(0, 10)) return clock(leg[field]);
  return `${clock(leg[field])} on ${formatDate(date, { month: "short", day: "numeric" })}`;
}

function minutesBetween(from, to) {
  return (Date.parse(to) - Date.parse(from)) / 60000;
}

function lateness(minutes) {
  if (minutes === 0) return "on time";
  return `${formatNumber(Math.abs(minutes))} min ${minutes > 0 ? "late" : "early"}`;
}

function formatNumber(value, decimals = 0) {
  return value.toLocaleString("en-US", {
    minimumFractionDigits: decimals, maximumFractionDigits: decimals,
  });
}

// Reads "2026-09-03" as UTC and prints it as UTC, so the viewer's time zone cannot shift the day.
function formatDate(date, options = { weekday: "short", month: "short", day: "numeric", year: "numeric" }) {
  return new Date(date + "T00:00Z").toLocaleDateString("en-US", { ...options, timeZone: "UTC" });
}

start(); // last, so that everything above is defined first
