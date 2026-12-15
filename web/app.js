/* CISD Signal Bot dashboard: reads the snapshot the hourly GitHub job publishes to the `live` branch. */
"use strict";

const DATA = new URLSearchParams(location.search).get("data")
  || "https://raw.githubusercontent.com/cgrade/cisd-signal-bot/live";
const REFRESH_MS = 5 * 60 * 1000;
const STALE_S = 2 * 3600;
const TF = { H4: { key: "4h", entry: "15min" }, D1: { key: "1D", entry: "1h" }, W1: { key: "1W", entry: "4h" } };
const TF_SEC = { "15min": 900, "1h": 3600, "4h": 14400, "1D": 86400, "1W": 604800 };
const TF_LABEL = { "15min": "15m", "1h": "1H", "4h": "4H", "1D": "Daily", "1W": "Weekly" };
const C = { buy: "#26a69a", sell: "#ef5350", amber: "#f0b429", blue: "#4c8dff", violet: "#b388ff",
  grey: "#8a96a3", green: "#4caf50", red: "#ff5252" };

let state = null;
let candleCache = {};
let chart = null;

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
};

function decimals(pip) { return Math.max(0, Math.round(Math.log10(1 / pip)) + 1); }
function fmtPx(x, pip) { return x == null ? "–" : Number(x).toFixed(decimals(pip)); }
function fmtTime(t) {
  if (!t) return "–";
  const d = new Date(t * 1000);
  return d.toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
    timeZone: "UTC" }) + " UTC";
}
function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 172800) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}
function pipOf(sym) {
  const s = state.symbols.find((x) => x.symbol === sym);
  return s ? s.pip : 0.0001;
}

async function getJSON(path) {
  const r = await fetch(`${DATA}/${path}?t=${Math.floor(Date.now() / 60000)}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

async function load() {
  $("updated").textContent = "loading…";
  try {
    state = await getJSON("state.json");
  } catch (e) {
    $("updated").textContent = "no data yet";
    showBanner("Couldn't load the live data. If the hourly job hasn't run yet, start it once from the "
      + "repository's Actions tab (workflow “live”). " + e.message);
    return;
  }
  candleCache = {};
  render();
}

function showBanner(text) {
  const b = $("stale");
  b.textContent = text;
  b.hidden = !text;
}

function render() {
  $("updated").textContent = `updated ${ago(state.generated_at)} · ${fmtTime(state.generated_at)}`;
  const age = Date.now() / 1000 - state.generated_at;
  const weekend = [6].includes(new Date().getUTCDay());
  showBanner(age > STALE_S && !weekend
    ? `Data is ${ago(state.generated_at).replace(" ago", "")} old: the hourly job may have failed or been paused. `
      + "Check the repository's Actions tab." : "");

  renderMarkets();
  const syms = state.symbols.filter((s) => !s.error);
  const forming = syms.flatMap((s) => s.forming);
  const signals = syms.flatMap((s) => s.signals).sort((a, b) => b.time - a.time);
  const live = signals.filter((s) => s.status === "open" || s.status === "waiting_fill");
  const closed = signals.filter((s) => !(s.status === "open" || s.status === "waiting_fill"));

  fill("forming", forming, formingRow, "Nothing forming right now.");
  fill("live", live, signalRow, "No live signals.");
  fill("closed", closed, signalRow, "No closed signals in the last 30 days.");

  const done = closed.filter((s) => s.status === "won" || s.status === "lost");
  const total = done.reduce((a, s) => a + (s.r || 0), 0);
  $("tally").textContent = done.length
    ? `${done.filter((s) => s.status === "won").length}/${done.length} won · ${total >= 0 ? "+" : ""}${total.toFixed(1)}R`
    : "";
}

function fill(id, items, rowFn, emptyText) {
  const box = $(id);
  box.replaceChildren();
  if (!items.length) { box.append(el("div", "empty", emptyText)); return; }
  items.forEach((it) => box.append(rowFn(it)));
}

function renderMarkets() {
  const box = $("markets");
  box.replaceChildren();
  for (const s of state.symbols) {
    const card = el("div", "market");
    const head = el("div", "market-head");
    head.append(el("b", "", s.symbol));
    head.append(el("span", "price", s.error ? s.error : fmtPx(s.price, s.pip)));
    card.append(head);
    if (s.error) { box.append(card); continue; }
    const bias = el("div", "bias");
    for (const [tf, v] of Object.entries(s.structure)) {
      bias.append(el("span", "pill " + (v > 0 ? "up" : v < 0 ? "down" : ""),
        `${TF_LABEL[tf]} structure ${v > 0 ? "▲" : v < 0 ? "▼" : "–"}`));
    }
    card.append(bias);
    const t = el("table", "crt");
    for (const c of s.crt) {
      const tr = el("tr");
      tr.append(el("td", "", `${TF_LABEL[c.tf]} CRT`));
      tr.append(el("td", "", `${fmtPx(c.c1_low, s.pip)} – ${fmtPx(c.c1_high, s.pip)}`));
      let txt = "inside range";
      if (c.swept.length === 2) txt = "both sides swept";
      else if (c.lean === "SELL") txt = `high swept → ${fmtPx(c.c1_low, s.pip)}`;
      else if (c.lean === "BUY") txt = `low swept → ${fmtPx(c.c1_high, s.pip)}`;
      const td = el("td", c.lean === "SELL" ? "side SELL" : c.lean === "BUY" ? "side BUY" : "", txt);
      tr.append(td);
      t.append(tr);
    }
    card.append(t);
    box.append(card);
  }
}

function rowShell(item, badgeText, badgeCls) {
  const r = el("button", "row");
  r.type = "button";
  const a = el("div");
  a.append(el("div", "sym", item.symbol));
  a.append(el("div", "meta", `${item.profile} · ${item.level_kind}`));
  r.append(a);
  r.append(el("div", "side " + item.side, item.side));
  const mid = el("div");
  r.append(mid);
  r.append(el("span", "badge " + badgeCls, badgeText));
  return [r, mid];
}

function signalRow(sg) {
  const pip = pipOf(sg.symbol);
  const label = { won: "won +3R", lost: "lost −1R", open: "in trade", waiting_fill: "limit waiting",
    expired: "limit expired", cancelled: "TP hit before fill", skipped: "skipped (busy)" }[sg.status] || sg.status;
  const [r, mid] = rowShell(sg, label, sg.status);
  mid.append(el("div", "nums",
    `${sg.entry_type === "limit" ? "Limit" : "Market"} ${fmtPx(sg.entry, pip)} · SL ${fmtPx(sg.sl, pip)} · TP ${fmtPx(sg.tp, pip)}`));
  mid.append(el("div", "meta", `confirmed ${fmtTime(sg.time)}`
    + (sg.exit_time ? ` · closed ${fmtTime(sg.exit_time)}` : "")));
  r.addEventListener("click", () => openViewer(sg, "signal"));
  return r;
}

function formingRow(f) {
  const pip = pipOf(f.symbol);
  const [r, mid] = rowShell(f, "forming", "forming");
  const dir = f.side === "SELL" ? "below" : "above";
  mid.append(el("div", "nums",
    `Needs a ${TF_LABEL[f.cisd_tf]} close ${dir} ${fmtPx(f.confirm_close_beyond, pip)}`));
  mid.append(el("div", "meta", `tapped ${fmtTime(f.tap_time)} · sweep ${fmtPx(f.sweep, pip)}`
    + (f.crt_target != null ? ` · CRT target ${fmtPx(f.crt_target, pip)}` : "")));
  r.addEventListener("click", () => openViewer(f, "forming"));
  return r;
}

// ---------------------------------------------------------------- chart viewer

async function candles(sym, tf) {
  const key = `${sym}_${tf}`;
  if (!candleCache[key]) candleCache[key] = await getJSON(`candles/${key}.json`);
  return candleCache[key];
}

function snap(times, t) {             // open time of the bar that contains t
  let lo = 0, hi = times.length - 1, ans = times[0];
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= t) { ans = times[mid]; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

let current = null;

function openViewer(item, kind) {
  current = { item, kind };
  const tfs = TF[item.profile];
  $("viewer-title").textContent = `${item.symbol} ${item.side} · ${item.profile} CRT`
    + (kind === "forming" ? " · forming" : ` · ${fmtTime(item.time)}`);
  const tabs = $("tabs");
  tabs.replaceChildren();
  for (const [which, tf] of [["key", tfs.key], ["entry", tfs.entry]]) {
    const b = el("button", "", `${TF_LABEL[tf]} ${which === "key" ? "(CRT & key level)" : "(entry)"}`);
    b.type = "button";
    b.dataset.which = which;
    b.addEventListener("click", () => draw(which));
    tabs.append(b);
  }
  $("viewer").hidden = false;
  draw("entry");
}

function closeViewer() {
  $("viewer").hidden = true;
  if (chart) { chart.remove(); chart = null; }
  current = null;
}

async function draw(which) {
  const { item, kind } = current;
  const tf = TF[item.profile][which];
  [...$("tabs").children].forEach((b) => b.classList.toggle("on", b.dataset.which === which));
  if (chart) { chart.remove(); chart = null; }
  const box = $("chart");
  box.replaceChildren();
  const pip = pipOf(item.symbol);
  let rows;
  try { rows = await candles(item.symbol, tf); } catch (e) { box.append(el("div", "empty", e.message)); return; }
  if (!current || current.item !== item) return;

  const LC = window.LightweightCharts;
  chart = LC.createChart(box, {
    autoSize: true,
    layout: { background: { color: "#171d24" }, textColor: "#c9d1d9" },
    grid: { vertLines: { color: "#1f2730" }, horzLines: { color: "#1f2730" } },
    timeScale: { timeVisible: tf !== "1D" && tf !== "1W", secondsVisible: false, rightOffset: 8 },
    crosshair: { mode: 0 },
  });
  const prec = decimals(pip);
  const series = chart.addSeries(LC.CandlestickSeries, {
    upColor: C.buy, downColor: C.sell, borderVisible: false, wickUpColor: C.buy, wickDownColor: C.sell,
    priceFormat: { type: "price", precision: prec, minMove: Math.pow(10, -prec) },
  });
  const data = rows.map(([time, open, high, low, close]) => ({ time, open, high, low, close }));
  series.setData(data);
  const times = data.map((d) => d.time);

  const legend = [];
  const line = (price, color, title, style = 0) => {
    if (price == null) return;
    series.createPriceLine({ price, color, lineWidth: 2, lineStyle: style, axisLabelVisible: true, title });
    legend.push([color, `${title} ${fmtPx(price, pip)}`, style !== 0]);
  };
  if (item.crt_high != null) {
    line(item.crt_high, C.grey, "CRT high", 1);
    line(item.crt_low, C.grey, "CRT low", 1);
  }
  if (item.level_kind !== "crt" && item.level_top != null) {
    if (item.level_top === item.level_bottom) line(item.level_top, C.amber, `${item.level_kind}`, 2);
    else { line(item.level_top, C.amber, `${item.level_kind} top`, 2); line(item.level_bottom, C.amber, `${item.level_kind} bottom`, 2); }
  }
  if (kind === "signal") {
    line(item.entry, C.blue, "entry");
    line(item.sl, C.red, "SL");
    line(item.tp, C.green, "TP 3R");
  } else {
    line(item.confirm_close_beyond, C.violet, "CISD close beyond", 2);
    line(item.crt_target, C.green, "CRT target", 2);
  }

  const marks = [];
  const mk = (t, position, shape, color, text) => { if (t) marks.push({ time: snap(times, t), position, shape, color, text }); };
  const sell = item.side === "SELL";
  if (item.crt_time) mk(item.crt_time, sell ? "aboveBar" : "belowBar", "square", C.grey, "C1");
  mk(item.tap_time, sell ? "aboveBar" : "belowBar", "circle", C.amber, "tap");
  if (which === "entry") mk(item.lsc_time, sell ? "aboveBar" : "belowBar", "square", C.violet, "LSC");
  if (kind === "signal") {
    mk(item.time - TF_SEC[TF[item.profile].entry], sell ? "aboveBar" : "belowBar", sell ? "arrowDown" : "arrowUp",
      sell ? C.sell : C.buy, "CISD");
    if (item.exit_time) mk(item.exit_time, "inBar", "circle", item.status === "won" ? C.green : C.red,
      item.status === "won" ? "TP" : "SL");
  }
  marks.sort((a, b) => a.time - b.time);
  LC.createSeriesMarkers(series, marks);

  const sec = TF_SEC[tf];
  const startT = item.crt_time || item.tap_time;
  const endT = item.exit_time || (kind === "signal" ? item.time : times[times.length - 1]);
  const from = Math.max(times[0], startT - (which === "key" ? 25 : 30) * sec);
  const to = Math.min(times[times.length - 1] + 8 * sec, endT + (which === "key" ? 6 : 20) * sec);
  if (startT < times[0]) legend.push([C.grey, "older than the stored candles: showing what's available", false]);
  chart.timeScale().setVisibleRange({ from, to: Math.max(to, from + 20 * sec) });

  const lg = $("legend");
  lg.replaceChildren();
  for (const [color, text, dash] of legend) {
    const s = el("span");
    const i = el("i", dash ? "dash" : "");
    i.style.borderColor = color;
    s.append(i, document.createTextNode(text));
    lg.append(s);
  }
  lg.append(el("span", "", "C1 = CRT range candle · tap = price reached the key level · LSC = candle that dug in · CISD = confirmation close"));
}

$("close").addEventListener("click", closeViewer);
$("viewer").addEventListener("click", (e) => { if (e.target.id === "viewer") closeViewer(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && current) closeViewer(); });
$("refresh").addEventListener("click", load);
setInterval(load, REFRESH_MS);
load();
