/* CISD Signal Bot dashboard.
 * Reads the snapshot the hourly GitHub job publishes to the `live` branch (state.json + candles/*.json).
 * Key level = higher-timeframe reference area (amber band). POI = lower-timeframe entry point (blue band).
 */
"use strict";

const DATA = new URLSearchParams(location.search).get("data")
  || "https://raw.githubusercontent.com/cgrade/cisd-signal-bot/live";
const REFRESH_MS = 5 * 60 * 1000;
const STALE_S = 2 * 3600;
const TF = { H4: { key: "4h", entry: "15min" }, D1: { key: "1D", entry: "1h" }, W1: { key: "1W", entry: "4h" } };
const TF_SEC = { "15min": 900, "1h": 3600, "4h": 14400, "1D": 86400, "1W": 604800 };
const TF_LABEL = { "15min": "15m", "1h": "1H", "4h": "4H", "1D": "Daily", "1W": "Weekly" };
const KIND = { fvg: "FVG", ob: "order block", ms_ob: "Morning Star OB", swing: "old high/low", crt: "CRT range" };
const POI = { cisd_ob: "CISD block (minor OB)", ltf_fvg: "entry-TF FVG" };
const COL = { buy: "#2bb39a", sell: "#f0606a", key: "#f5b83d", poi: "#5b9dff", crt: "#9aa7b6",
  entry: "#e6edf3", won: "#3fbf6f", lost: "#f0606a", cisd: "#c792ff" };
const STATUS = { forming: "forming", open: "in trade", waiting_fill: "limit waiting", won: "won +3R",
  lost: "lost −1R", expired: "limit expired", cancelled: "TP before fill", skipped: "skipped" };
const TABS = [["forming", "Forming"], ["live", "Live"], ["closed", "Closed"]];

let state = null;
let candleCache = {};
let chart = null;
const ui = { tab: null, symbol: "ALL", key: null, which: "key" };

// ------------------------------------------------------------------ helpers

const $ = (id) => document.getElementById(id);
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}
const decimals = (pip) => Math.max(0, Math.round(Math.log10(1 / pip)) + 1);
const px = (x, pip) => (x == null ? "–" : Number(x).toFixed(decimals(pip)));
function when(t) {
  if (!t) return "–";
  return new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", day: "2-digit", month: "short",
    hour: "2-digit", minute: "2-digit", timeZone: "UTC" }) + " UTC";
}
function ago(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 90) return "just now";
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 172800) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}
const sym = (name) => state.symbols.find((s) => s.symbol === name) || { pip: 0.0001 };
const kindName = (item) => (item.level_kind === "swing" ? (item.side === "SELL" ? "old high" : "old low")
  : KIND[item.level_kind] || item.level_kind);

async function getJSON(path) {
  const r = await fetch(`${DATA}/${path}?t=${Math.floor(Date.now() / 60000)}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  return r.json();
}

// ------------------------------------------------------------------ data

async function load() {
  $("updated").textContent = "loading…";
  try {
    state = await getJSON("state.json");
  } catch (e) {
    $("updated").textContent = "no data yet";
    banner("Couldn't load the live data. If the hourly job hasn't run yet, start it once from the repository's "
      + "Actions tab (workflow “live”). " + e.message);
    showEmptyChart("No data yet.");
    return;
  }
  candleCache = {};
  render();
}

function banner(text) {
  $("stale").textContent = text || "";
  $("stale").hidden = !text;
}

function allItems() {
  const out = { forming: [], live: [], closed: [] };
  for (const s of state.symbols) {
    if (s.error) continue;
    for (const f of s.forming || []) {
      out.forming.push({ ...f, kind: "forming", status: "forming", key: `${f.symbol}|${f.profile}|forming` });
    }
    for (const g of s.signals || []) {
      const live = g.status === "open" || g.status === "waiting_fill";
      out[live ? "live" : "closed"].push({ ...g, kind: "signal", key: g.id });
    }
  }
  out.live.sort((a, b) => b.time - a.time);
  out.closed.sort((a, b) => b.time - a.time);
  out.forming.sort((a, b) => b.tap_time - a.tap_time);
  return out;
}

// ------------------------------------------------------------------ render

function render() {
  $("updated").textContent = `updated ${ago(state.generated_at)}`;
  $("updated").title = when(state.generated_at);
  const age = Date.now() / 1000 - state.generated_at;
  const saturday = new Date().getUTCDay() === 6;
  banner(age > STALE_S && !saturday
    ? `Data is ${ago(state.generated_at).replace(" ago", "")} old: the hourly job may have failed or been paused. `
      + "Check the repository's Actions tab." : "");

  renderStrip();
  renderSymbolSelect();

  const groups = allItems();
  const filt = (arr) => arr.filter((x) => ui.symbol === "ALL" || x.symbol === ui.symbol);
  const counts = Object.fromEntries(TABS.map(([k]) => [k, filt(groups[k]).length]));
  if (!ui.tab) ui.tab = TABS.map(([k]) => k).find((k) => counts[k]) || "forming";

  const tabs = $("tabs");
  tabs.replaceChildren();
  for (const [k, label] of TABS) {
    const b = el("button", "tab" + (k === ui.tab ? " on" : ""));
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(k === ui.tab));
    b.append(label, el("span", "n", String(counts[k])));
    b.addEventListener("click", () => { ui.tab = k; ui.key = null; render(); });
    tabs.append(b);
  }

  const list = filt(groups[ui.tab]);
  const box = $("list");
  box.replaceChildren();
  if (!list.length) {
    box.append(el("div", "empty", {
      forming: "Nothing forming. A setup appears here when a key-timeframe candle sweeps the previous one into a key level.",
      live: "No live trades or waiting limits.",
      closed: "No closed signals in the last 30 days." }[ui.tab]));
  }
  for (const it of list) box.append(itemCard(it));

  renderTally(filt(groups.closed));

  let sel = list.find((x) => x.key === ui.key) || list[0];
  if (sel) select(sel);
  else overview(ui.symbol === "ALL" ? (state.symbols.find((s) => !s.error) || {}).symbol : ui.symbol);
}

function renderStrip() {
  const box = $("strip");
  box.replaceChildren();
  for (const s of state.symbols) {
    const b = el("button", "mkt" + (ui.symbol === s.symbol ? " on" : ""));
    b.type = "button";
    const head = el("div", "mkt-head");
    head.append(el("b", "", s.symbol), el("span", "px", s.error ? s.error : px(s.price, s.pip)));
    b.append(head);
    if (!s.error) {
      const r1 = el("div", "mkt-row");
      for (const [tf, v] of Object.entries(s.structure || {})) {
        r1.append(el("span", "chip " + (v > 0 ? "up" : v < 0 ? "down" : ""),
          `${TF_LABEL[tf]} ${v > 0 ? "▲ bullish" : v < 0 ? "▼ bearish" : "– range"}`));
      }
      const r2 = el("div", "mkt-row");
      for (const c of s.crt || []) {
        const txt = c.swept.length === 2 ? "both swept" : c.lean === "SELL" ? "high swept → SELL"
          : c.lean === "BUY" ? "low swept → BUY" : "inside";
        r2.append(el("span", "chip " + (c.lean === "BUY" ? "up" : c.lean === "SELL" ? "down" : ""),
          `${c.profile} CRT: ${txt}`));
      }
      b.append(r1, r2);
    }
    b.title = "Show only this market (click again for all)";
    b.addEventListener("click", () => {
      ui.symbol = ui.symbol === s.symbol ? "ALL" : s.symbol;
      ui.key = null;
      render();
    });
    box.append(b);
  }
}

function renderSymbolSelect() {
  const sel = $("symbol");
  sel.replaceChildren();
  for (const v of ["ALL", ...state.symbols.map((s) => s.symbol)]) {
    const o = el("option", "", v === "ALL" ? "All markets" : v);
    o.value = v;
    o.selected = v === ui.symbol;
    sel.append(o);
  }
}

function itemCard(it) {
  const pip = sym(it.symbol).pip;
  const tfs = TF[it.profile];
  const b = el("button", `item ${it.side}` + (it.key === ui.key ? " on" : ""));
  b.type = "button";
  b.dataset.key = it.key;
  const top = el("div", "item-top");
  const name = el("div");
  name.append(el("b", "", it.symbol), el("span", `side-word ${it.side}`, it.side));
  top.append(name, el("span", `badge ${it.status}`, STATUS[it.status] || it.status));
  b.append(top);
  b.append(el("div", "sub", `${TF_LABEL[tfs.key]} ${kindName(it)} → ${TF_LABEL[tfs.entry]} entry`));
  if (it.kind === "forming") {
    b.append(el("div", "nums", `needs ${TF_LABEL[tfs.entry]} close ${it.side === "SELL" ? "below" : "above"} `
      + px(it.confirm_close_beyond, pip)));
    b.append(el("div", "sub", `tapped ${ago(it.tap_time)}`));
  } else {
    b.append(el("div", "nums", `${it.entry_type === "limit" ? "Limit" : "Market"} ${px(it.entry, pip)} · `
      + `SL ${px(it.sl, pip)} · TP ${px(it.tp, pip)}`));
    b.append(el("div", "sub", `confirmed ${ago(it.time)}` + (it.r != null && it.status !== "open"
      ? ` · ${it.r >= 0 ? "+" : ""}${it.r.toFixed(1)}R` : "")));
  }
  b.addEventListener("click", () => { ui.key = it.key; ui.which = "key"; render(); });
  return b;
}

function renderTally(closed) {
  const done = closed.filter((s) => s.status === "won" || s.status === "lost");
  const box = $("tally");
  box.replaceChildren();
  if (!done.length) return;
  const won = done.filter((s) => s.status === "won").length;
  const net = done.reduce((a, s) => a + (s.r || 0), 0);
  box.append("Last 30 days: ", el("b", "", `${won} won / ${done.length - won} lost`),
    ` · net ${net >= 0 ? "+" : ""}${net.toFixed(1)}R · win rate ${Math.round(100 * won / done.length)}%`);
}

// ------------------------------------------------------------------ details

function select(it) {
  ui.key = it.key;
  if (ui.which !== "key" && ui.which !== "entry") ui.which = "key";
  [...$("list").children].forEach((c) => c.classList.toggle("on", c.dataset && c.dataset.key === it.key));
  const tfs = TF[it.profile];
  $("title").textContent = `${it.symbol} · ${it.side} · ${it.profile} CRT`;
  $("subtitle").textContent = `Key level on ${TF_LABEL[tfs.key]} (reference only) → POI and entry on `
    + `${TF_LABEL[tfs.entry]} · ${it.kind === "forming" ? "forming, tapped " + when(it.tap_time) : "confirmed " + when(it.time)}`;
  renderTfToggle([["key", `${TF_LABEL[tfs.key]} · key level`], ["entry", `${TF_LABEL[tfs.entry]} · entry`]],
    (w) => { ui.which = w; draw(it); });
  $("checks-title").textContent = "Why this setup";
  renderChecks(it.checks);
  renderTrade(it);
  draw(it);
}

function renderTfToggle(opts, onPick) {
  const box = $("tfs");
  box.replaceChildren();
  for (const [w, label] of opts) {
    const b = el("button", w === ui.which ? "on" : "", label);
    b.type = "button";
    b.addEventListener("click", () => {
      [...box.children].forEach((c) => c.classList.toggle("on", c === b));
      onPick(w);
    });
    box.append(b);
  }
}

function renderChecks(checks) {
  const box = $("checks");
  box.replaceChildren();
  for (const c of checks || []) {
    const li = el("li");
    const [cls, mark, word] = c.ok === true ? ["yes", "✓", "met"] : c.ok === false ? ["no", "✗", "failed"]
      : ["wait", "…", "pending"];
    const ic = el("span", `ic ${cls}`, mark);
    ic.setAttribute("aria-label", word);
    li.append(ic, el("span", "", c.label));
    box.append(li);
  }
  if (!checks || !checks.length) box.append(el("li", "muted", "No checklist in this snapshot (older data)."));
}

function dl(rows) {
  const box = $("trade");
  box.replaceChildren();
  for (const [k, v, cls] of rows) {
    if (v == null) continue;
    box.append(el("dt", "", k), el("dd", cls || "", v));
  }
}

function renderTrade(it) {
  const pip = sym(it.symbol).pip;
  const tfs = TF[it.profile];
  const level = it.level_top == null ? "–" : it.level_top === it.level_bottom ? px(it.level_top, pip)
    : `${px(it.level_bottom, pip)} – ${px(it.level_top, pip)}`;
  const poi = it.poi_top == null ? null : `${px(it.poi_bottom, pip)} – ${px(it.poi_top, pip)}`;
  if (it.kind === "forming") {
    $("trade-title").textContent = "Watching";
    dl([
      ["Direction", it.side, it.side],
      ["Key level", `${TF_LABEL[tfs.key]} ${kindName(it)} ${level}`],
      ["CISD needs", `${TF_LABEL[tfs.entry]} close ${it.side === "SELL" ? "below" : "above"} ${px(it.confirm_close_beyond, pip)}`],
      ["POI so far", poi && `CISD block ${poi}`],
      ["Stop would be", `beyond the sweep ${px(it.sweep, pip)}`],
      ["CRT target side", px(it.crt_target, pip)],
      ["Tapped", when(it.tap_time)],
    ]);
    return;
  }
  $("trade-title").textContent = "Trade";
  const risk = Math.abs(it.entry - it.sl) / pip;
  dl([
    ["Direction", it.side, it.side],
    ["Entry", `${it.entry_type === "limit" ? "Limit" : "Market"} ${px(it.entry, pip)}`],
    ["POI", it.poi_kind ? `${POI[it.poi_kind] || it.poi_kind} ${poi}` : null],
    ["Stop loss", px(it.sl, pip)],
    ["Take profit (3R)", px(it.tp, pip)],
    ["Risk", `${risk.toFixed(1)} pips`],
    ["Key level", `${TF_LABEL[tfs.key]} ${kindName(it)} ${level}`],
    ["Status", STATUS[it.status] || it.status, it.status],
    ["Result", it.r != null && it.status !== "open" ? `${it.r >= 0 ? "+" : ""}${it.r.toFixed(2)}R` : null,
      it.status],
    ["Confirmed", when(it.time)],
    ["Filled", it.fill_time ? when(it.fill_time) : null],
    ["Closed", it.exit_time && it.status !== "open" ? when(it.exit_time) : null],
    ["Limit expires", it.entry_type === "limit" && !it.fill_time ? when(it.expiry) : null],
  ]);
}

function overview(name) {
  ui.key = null;
  const s = name ? sym(name) : null;
  $("title").textContent = s && s.symbol ? `${s.symbol} · no setup selected` : "No markets";
  $("subtitle").textContent = "Showing the current CRT range on each key timeframe. Setups appear in the list on the left.";
  $("checks-title").textContent = "CRT right now";
  $("checks").replaceChildren();
  for (const c of (s && s.crt) || []) {
    const li = el("li");
    const lean = c.lean ? `${c.swept[0]} swept → watching for ${c.lean}` : c.swept.length === 2
      ? "both sides swept" : "price still inside C1";
    li.append(el("span", "ic wait", "•"), el("span", "", `${c.profile}: C1 ${px(c.c1_low, s.pip)} – `
      + `${px(c.c1_high, s.pip)} · ${lean}`));
    $("checks").append(li);
  }
  $("trade-title").textContent = "Market";
  dl(s && s.symbol ? [["Price", px(s.price, s.pip)], ["Last bar", when(s.last_bar)],
    ...Object.entries(s.structure || {}).map(([tf, v]) => [`${TF_LABEL[tf]} structure`,
      v > 0 ? "bullish" : v < 0 ? "bearish" : "no break yet", v > 0 ? "BUY" : v < 0 ? "SELL" : ""])] : []);
  const crts = (s && s.crt) || [];
  const pick = crts.find((c) => c.profile === "D1") || crts[0];
  if (!pick) { showEmptyChart("No data for this market."); $("tfs").replaceChildren(); return; }
  if (!["4h", "1D", "1W"].includes(ui.which)) ui.which = pick.tf;
  renderTfToggle(crts.map((c) => [c.tf, `${TF_LABEL[c.tf]} CRT`]), (w) => { ui.which = w; drawOverview(s); });
  drawOverview(s);
}

// ------------------------------------------------------------------ chart

/* A filled price band between two times, drawn under the candles (Lightweight Charts series primitive). */
class Band {
  constructor(o) { this.o = o; this.views = [new BandView(this, "bottom"), new BandView(this, "top")]; }
  attached({ chart: c, series }) { this.chart = c; this.series = series; }
  detached() { this.chart = null; this.series = null; }
  updateAllViews() {}
  paneViews() { return this.views; }
}
class BandView {
  constructor(src, layer) { this.src = src; this.layer = layer; }   // fill under the candles, label on top
  zOrder() { return this.layer; }
  renderer() {
    const src = this.src;
    const layer = this.layer;
    return {
      draw(target) {
        const { o, chart: c, series } = src;
        if (!c || !series) return;
        target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
          const ts = c.timeScale();
          const half = (ts.options().barSpacing || 6) / 2;
          const y1 = series.priceToCoordinate(o.top);
          const y2 = series.priceToCoordinate(o.bottom);
          if (y1 == null || y2 == null) return;
          let x1 = o.from == null ? 0 : ts.timeToCoordinate(o.from);
          let x2 = o.to == null ? mediaSize.width : ts.timeToCoordinate(o.to);
          if (x1 == null) x1 = 0; else x1 -= half;
          if (x2 == null) x2 = mediaSize.width; else if (o.to != null) x2 += half;
          const top = Math.min(y1, y2);
          const h = Math.max(2, Math.abs(y2 - y1));
          if (layer === "bottom") {
            ctx.fillStyle = o.fill;
            ctx.fillRect(x1, top, x2 - x1, h);
          }
          if (layer === "bottom" && o.stroke) {
            ctx.strokeStyle = o.stroke;
            ctx.lineWidth = 1;
            ctx.setLineDash(o.dash ? [4, 3] : []);
            ctx.strokeRect(x1 + 0.5, top + 0.5, x2 - x1 - 1, h - 1);
            ctx.setLineDash([]);
          }
          if (layer === "top" && o.label) {
            ctx.font = "600 11px Inter, system-ui, sans-serif";
            const lx = Math.max(x1, 0) + 6;
            const w = ctx.measureText(o.label).width;
            // Only label a band that can hold the text; the key under the chart names every band.
            if (h >= 16 && Math.min(x2, mediaSize.width) - lx >= w + 10) {
              ctx.fillStyle = "rgba(13,17,23,0.78)";
              ctx.fillRect(lx - 4, top + 2, w + 8, 15);
              ctx.fillStyle = o.text || o.stroke;
              ctx.fillText(o.label, lx, top + 13);
            }
          }
        });
      },
    };
  }
}

async function candles(name, tf) {
  const k = `${name}_${tf}`;
  if (!candleCache[k]) candleCache[k] = await getJSON(`candles/${k}.json`);
  return candleCache[k];
}

function snap(times, t) {   // open time of the bar that contains t
  if (t == null || !times.length) return null;
  if (t < times[0]) return times[0];
  let lo = 0, hi = times.length - 1, ans = times[0];
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] <= t) { ans = times[mid]; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

function showEmptyChart(msg) {
  if (chart) { chart.remove(); chart = null; }
  $("chart").replaceChildren();
  $("chart-msg").textContent = msg;
  $("chart-msg").hidden = false;
  $("key").replaceChildren();
}

function newChart(tf, pip) {
  if (chart) { chart.remove(); chart = null; }
  $("chart").replaceChildren();
  $("chart-msg").hidden = true;
  const LC = window.LightweightCharts;
  chart = LC.createChart($("chart"), {
    autoSize: true,
    layout: { background: { color: "#151b23" }, textColor: "#c3ccd6", fontSize: 12 },
    grid: { vertLines: { color: "#1c232d" }, horzLines: { color: "#1c232d" } },
    rightPriceScale: { borderColor: "#262f3b" },
    timeScale: { borderColor: "#262f3b", timeVisible: tf !== "1D" && tf !== "1W", secondsVisible: false,
      rightOffset: 10 },
    crosshair: { mode: 0 },
  });
  const prec = decimals(pip);
  const series = chart.addSeries(LC.CandlestickSeries, {
    upColor: COL.buy, downColor: COL.sell, borderVisible: false, wickUpColor: COL.buy, wickDownColor: COL.sell,
    priceFormat: { type: "price", precision: prec, minMove: Math.pow(10, -prec) },
  });
  return series;
}

async function loadRows(name, tf) {
  try {
    return await candles(name, tf);
  } catch (e) {
    showEmptyChart(`Couldn't load ${TF_LABEL[tf]} candles: ${e.message}`);
    return null;
  }
}

async function draw(it) {
  const tfs = TF[it.profile];
  const tf = ui.which === "entry" ? tfs.entry : tfs.key;
  const pip = sym(it.symbol).pip;
  const rows = await loadRows(it.symbol, tf);
  if (!rows || ui.key !== it.key) return;
  const series = newChart(tf, pip);
  const data = rows.map(([time, open, high, low, close]) => ({ time, open, high, low, close }));
  series.setData(data);
  const times = data.map((d) => d.time);
  const last = times[times.length - 1];
  const sec = TF_SEC[tf];
  const keySec = TF_SEC[tfs.key];
  const sell = it.side === "SELL";
  const end = it.exit_time ? snap(times, it.exit_time) : null;
  const key = [];

  // C1 (CRT range candle)
  if (it.crt_time != null && it.crt_high != null) {
    series.attachPrimitive(new Band({ top: it.crt_high, bottom: it.crt_low, from: snap(times, it.crt_time),
      to: snap(times, it.crt_time + keySec - sec), fill: "rgba(154,167,182,0.10)", stroke: "rgba(154,167,182,0.55)",
      dash: true, label: "C1 range", text: COL.crt }));
    for (const [p, t] of [[it.crt_high, "C1 high"], [it.crt_low, "C1 low"]]) {
      series.createPriceLine({ price: p, color: COL.crt, lineWidth: 1, lineStyle: 1, axisLabelVisible: true, title: t });
    }
    key.push(["box", "rgba(154,167,182,0.35)", "C1 = CRT range candle (dotted: its high/low)"]);
  }
  // Key level: reference area only
  if (it.level_top != null && it.level_kind !== "crt") {
    const from = snap(times, Math.min(it.tap_time, it.crt_time || it.tap_time) - 6 * keySec);
    if (it.level_top === it.level_bottom) {
      series.createPriceLine({ price: it.level_top, color: COL.key, lineWidth: 2, lineStyle: 2,
        axisLabelVisible: true, title: `KEY ${kindName(it)}` });
      key.push(["dash", COL.key, `Key level (${TF_LABEL[tfs.key]} ${kindName(it)}): reference, no orders here`]);
    } else {
      series.attachPrimitive(new Band({ top: it.level_top, bottom: it.level_bottom, from, to: end,
        fill: "rgba(245,184,61,0.16)", stroke: "rgba(245,184,61,0.7)",
        label: `KEY LEVEL · ${TF_LABEL[tfs.key]} ${kindName(it)}`, text: COL.key }));
      key.push(["box", "rgba(245,184,61,0.45)", `Key level (${TF_LABEL[tfs.key]} ${kindName(it)}): reference, no orders here`]);
    }
  }
  // POI: where an order may sit
  if (it.poi_top != null) {
    series.attachPrimitive(new Band({ top: it.poi_top, bottom: it.poi_bottom, from: snap(times, it.lsc_time),
      to: end, fill: "rgba(91,157,255,0.20)", stroke: "rgba(91,157,255,0.85)",
      label: `POI · ${it.kind === "forming" ? "CISD block (forming)" : POI[it.poi_kind] || it.poi_kind}`, text: COL.poi }));
    key.push(["box", "rgba(91,157,255,0.5)", `POI (${TF_LABEL[tfs.entry]}): entry point, limit allowed`]);
  }
  if (it.eq != null) {
    series.createPriceLine({ price: it.eq, color: "rgba(230,237,243,0.35)", lineWidth: 1, lineStyle: 3,
      axisLabelVisible: false, title: "50%" });
    key.push(["dash", "rgba(230,237,243,0.5)", "50% of the dealing range (premium above, discount below)"]);
  }
  if (it.kind === "signal") {
    series.createPriceLine({ price: it.entry, color: COL.entry, lineWidth: 2, lineStyle: 0, axisLabelVisible: true,
      title: it.entry_type === "limit" ? "LIMIT" : "ENTRY" });
    series.createPriceLine({ price: it.sl, color: COL.lost, lineWidth: 2, lineStyle: 0, axisLabelVisible: true, title: "SL" });
    series.createPriceLine({ price: it.tp, color: COL.won, lineWidth: 2, lineStyle: 0, axisLabelVisible: true, title: "TP 3R" });
    key.push(["line", COL.entry, "Entry"], ["line", COL.lost, "Stop loss"], ["line", COL.won, "Take profit (3R)"]);
  } else {
    series.createPriceLine({ price: it.confirm_close_beyond, color: COL.cisd, lineWidth: 2, lineStyle: 2,
      axisLabelVisible: true, title: "CISD close beyond" });
    key.push(["dash", COL.cisd, `A ${TF_LABEL[tfs.entry]} close beyond this line confirms the CISD`]);
  }

  const marks = [];
  const mk = (t, position, shape, color, text) => {
    const s = snap(times, t);
    if (s != null && t >= times[0]) marks.push({ time: s, position, shape, color, text });
  };
  const above = sell ? "aboveBar" : "belowBar";
  mk(it.tap_time, above, "circle", COL.key, "tap");
  if (ui.which === "entry") mk(it.lsc_time, above, "square", COL.poi, "LSC");
  if (it.kind === "signal") {
    mk(it.time - TF_SEC[tfs.entry], sell ? "aboveBar" : "belowBar", sell ? "arrowDown" : "arrowUp",
      sell ? COL.sell : COL.buy, "CISD");
    if (it.fill_time && it.entry_type === "limit") mk(it.fill_time, "inBar", "circle", COL.entry, "filled");
    if (it.exit_time) mk(it.exit_time, "inBar", "circle", it.status === "won" ? COL.won : COL.lost,
      it.status === "won" ? "TP" : it.status === "lost" ? "SL" : "exit");
  }
  marks.sort((a, b) => a.time - b.time);
  const seen = new Set();
  window.LightweightCharts.createSeriesMarkers(series, marks.filter((m) => {
    const k = `${m.time}|${m.text}`;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  }));

  const startT = it.crt_time || it.tap_time;
  const endT = it.exit_time || (it.kind === "signal" ? it.time : last);
  const back = ui.which === "key" ? 14 : 40;
  const fwd = ui.which === "key" ? 8 : 24;
  const from = Math.max(times[0], startT - back * sec);
  // Leave empty space on the right when the setup is at the end of the data (forming or live).
  const to = Math.min(last + 16 * sec, Math.max(endT + fwd * sec, from + 30 * sec));
  chart.timeScale().setVisibleRange({ from, to });
  if (startT < times[0]) key.push(["dash", COL.crt, "Setup is older than the stored candles: showing what is available"]);
  renderKey(key);
}

async function drawOverview(s) {
  const c = (s.crt || []).find((x) => x.tf === ui.which) || (s.crt || [])[0];
  if (!c) return;
  const rows = await loadRows(s.symbol, c.tf);
  if (!rows || ui.key !== null) return;
  const series = newChart(c.tf, s.pip);
  const data = rows.map(([time, open, high, low, close]) => ({ time, open, high, low, close }));
  series.setData(data);
  const times = data.map((d) => d.time);
  series.attachPrimitive(new Band({ top: c.c1_high, bottom: c.c1_low, from: snap(times, c.c1_time), to: null,
    fill: "rgba(154,167,182,0.08)", stroke: "rgba(154,167,182,0.55)", dash: true,
    label: `${TF_LABEL[c.tf]} C1 range → C2 forming`, text: COL.crt }));
  series.createPriceLine({ price: c.c1_mid, color: "rgba(230,237,243,0.35)", lineWidth: 1, lineStyle: 3,
    axisLabelVisible: false, title: "C1 50%" });
  const sec = TF_SEC[c.tf];
  chart.timeScale().setVisibleRange({ from: Math.max(times[0], c.c1_time - 40 * sec),
    to: times[times.length - 1] + 6 * sec });
  renderKey([["box", "rgba(154,167,182,0.35)", "C1 = last closed candle; a sweep of its high or low by C2 starts a setup"]]);
}

function renderKey(items) {
  const box = $("key");
  box.replaceChildren();
  for (const [shape, color, text] of items) {
    const s = el("span");
    const i = el("i", shape === "box" ? "" : shape);
    if (shape === "box") i.style.background = color; else i.style.borderColor = color;
    s.append(i, document.createTextNode(text));
    box.append(s);
  }
}

// ------------------------------------------------------------------ wiring

$("symbol").addEventListener("change", (e) => { ui.symbol = e.target.value; ui.key = null; render(); });
$("refresh").addEventListener("click", load);
setInterval(load, REFRESH_MS);
load();
