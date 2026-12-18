/* Agri News Sentiment Monitor – front-end (ECharts + vanilla JS) */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const API = "/api";
  const COLORS = { pos: "#2e8b57", neu: "#d1a21f", neg: "#c8553d", green: "#23764a", wheat: "#e0b43c", soil: "#7a5230" };
  const MODEL_COLORS = { finbert: "#1f77b4", bert: "#8e44ad", generalbert: "#16a085", vader: "#e67e22", textblob: "#7a5230", ensemble: "#23764a" };

  const state = {
    range: "30", start: null, end: null, sources: [], topic: "all", q: "",
    gran: "day", showModels: false, srcKind: "source",
    feed: { sentiment: "all", sort: "newest", page: 1, size: 12 },
    meta: null, data: {}, lastUpdate: null,
  };
  const charts = {};

  // ------------------------------------------------------------------ utils
  const fmt = (v, d = 3) => (v === null || v === undefined || isNaN(v) ? "–" : (v > 0 ? "+" : "") + Number(v).toFixed(d));
  const pct = (a, b) => (b ? ((100 * a) / b).toFixed(1) + "%" : "–");
  const toISO = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const nice = (iso) => iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–";
  const niceTime = (iso) => iso ? new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";
  const labelOf = (s) => (s === null || s === undefined ? "neutral" : s >= 0.05 ? "positive" : s <= -0.05 ? "negative" : "neutral");
  const colorOf = (s) => COLORS[{ positive: "pos", neutral: "neu", negative: "neg" }[labelOf(s)]];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
  const dark = () => document.documentElement.dataset.theme === "dark";
  const ink = () => (dark() ? "#e5eee8" : "#18261d");
  const muted = () => (dark() ? "#93a79a" : "#5d6e63");
  const grid = () => (dark() ? "#24372b" : "#e9ece2");
  const icons = () => window.lucide && lucide.createIcons();

  function mood(index) {
    if (index === null || index === undefined) return ["No data", "rgba(255,255,255,.18)"];
    if (index >= 65) return ["Very positive", COLORS.pos];
    if (index >= 52.5) return ["Positive", COLORS.pos];
    if (index > 47.5) return ["Neutral", COLORS.neu];
    if (index > 35) return ["Negative", COLORS.neg];
    return ["Very negative", COLORS.neg];
  }

  function qs(extra = {}) {
    const p = new URLSearchParams();
    if (state.start) p.set("start", state.start);
    if (state.end) p.set("end", state.end);
    if (state.sources.length) p.set("sources", state.sources.join(","));
    if (state.topic !== "all") p.set("topic", state.topic);
    if (state.q) p.set("q", state.q);
    Object.entries(extra).forEach(([k, v]) => v !== undefined && v !== null && p.set(k, v));
    return p.toString();
  }
  async function get(path, extra) {
    const r = await fetch(`${API}/${path}?${qs(extra)}`);
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return r.json();
  }
  function toast(msg, ms = 3200) {
    const t = $("#toast"); t.textContent = msg; t.classList.add("show");
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), ms);
  }
  function chart(id) {
    if (!charts[id]) charts[id] = echarts.init(document.getElementById(id), null, { renderer: "canvas" });
    return charts[id];
  }
  const baseTooltip = () => ({
    backgroundColor: dark() ? "#14231a" : "#fff", borderColor: dark() ? "#24372b" : "#e3e6da",
    textStyle: { color: ink(), fontFamily: "Inter" }, extraCssText: "border-radius:12px;box-shadow:0 8px 24px rgba(0,0,0,.12);",
  });
  const axisStyle = () => ({
    axisLine: { lineStyle: { color: grid() } }, axisTick: { show: false },
    axisLabel: { color: muted(), fontFamily: "Inter" }, splitLine: { lineStyle: { color: grid(), type: "dashed" } },
  });

  // ------------------------------------------------------------------ range
  function setRange(r) {
    state.range = r;
    if (r === "all") { state.start = state.meta?.date_min || null; state.end = state.meta?.date_max || null; }
    else if (r !== "custom") {
      const e = state.meta?.date_max ? new Date(state.meta.date_max) : new Date();
      const s = new Date(e); s.setDate(s.getDate() - (Number(r) - 1));
      state.start = toISO(s); state.end = toISO(e);
    }
    $("#startDate").value = state.start || ""; $("#endDate").value = state.end || "";
    $$("#rangeChips button").forEach((b) => b.classList.toggle("active", b.dataset.range === r));
  }

  // ------------------------------------------------------------------ meta
  async function loadMeta() {
    const m = await (await fetch(`${API}/meta`)).json();
    state.meta = m;
    $("#heroTotal").textContent = (m.total_articles || 0).toLocaleString("en-IN");
    $("#heroSources").textContent = m.sources.filter((s) => s.enabled && s.group !== "Demo").length;
    $("#demoBanner").classList.toggle("hidden", !m.has_demo);
    $("#cutoffVal").textContent = m.relevance.cutoff;
    $("#updTimes").textContent = `daily at ${m.update_times.join(" & ")} IST`;
    const pill = $("#livePill");
    pill.classList.toggle("busy", !!m.running);
    $("#liveText").textContent = m.running ? "Updating news now…" : m.last_update ? `Updated ${niceTime(m.last_update)}` : "Awaiting first update";
    $("#lastRunText").innerHTML = m.last_update
      ? `Last update <b>${niceTime(m.last_update)}</b>${m.next_update ? ` · next <b>${niceTime(m.next_update)}</b>` : ""}`
      : "First update in progress…";
    $("#modeNote").innerHTML = m.mode === "full"
      ? "Running in <b>full mode</b>: zero-shot relevance and all five sentiment models."
      : "Running in <b>lite mode</b> (no PyTorch found): keyword relevance with VADER and TextBlob. Install <code>requirements-full.txt</code> to enable the transformer models.";
    renderSourceMenu(); renderSourceGrid(); renderWeights();
    const sel = $("#topicSelect");
    if (sel.options.length <= 1) m.topics.forEach((t) => sel.add(new Option(t, t)));
    return m;
  }

  function renderSourceMenu() {
    const groups = {};
    state.meta.sources.filter((s) => s.enabled || s.total).forEach((s) => (groups[s.group] ||= []).push(s));
    $("#sourceMenu").innerHTML = Object.entries(groups).map(([g, list]) =>
      `<div class="dd-group">${esc(g)}</div>` + list.map((s) => `
        <label class="dd-item"><input type="checkbox" value="${esc(s.id)}" ${state.sources.includes(s.id) ? "checked" : ""}/>
        <span>${esc(s.name)}</span><span class="n">${s.total}</span></label>`).join("")).join("") +
      `<div class="dd-actions"><button data-act="clear">Show all</button><button data-act="apply">Apply</button></div>`;
  }
  function updateSourceLabel() {
    const n = state.sources.length;
    $("#sourceLabel").textContent = !n ? "All sources" : n === 1 ? state.meta.sources.find((s) => s.id === state.sources[0])?.name : `${n} sources`;
  }

  function renderSourceGrid() {
    const ic = { Government: "landmark", Newspaper: "newspaper", Market: "bar-chart-big", Aggregator: "globe", API: "plug", Demo: "flask-conical", Archive: "archive" };
    $("#sourceGrid").innerHTML = state.meta.sources.filter((s) => s.group !== "Demo").map((s) => {
      const st = !s.enabled ? `<span class="status off">Add API key in .env</span>`
        : s.last ? (!s.last.ok ? `<span class="status err" title="${esc(s.last.error)}">Fetch error – will retry next update</span>`
          : s.last.via === "backup" ? `<span class="status warn" title="${esc(s.last.note)}">Live via backup route · ${s.last.count} in last fetch</span>`
          : s.last.count === 0 ? `<span class="status off">Reachable · no new items</span>`
          : `<span class="status ok">Live · ${s.last.count} in last fetch</span>`)
        : `<span class="status off">Waiting for update</span>`;
      return `<div class="src-card"><div class="src-ic ${esc(s.group)}"><i data-lucide="${ic[s.group] || "rss"}"></i></div>
        <div><h5>${s.home ? `<a href="${esc(s.home)}" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name)}</h5>
        <div class="meta"><span>${esc(s.group)}</span>·<span>${s.total.toLocaleString("en-IN")} stored</span></div><div class="st">${st}</div></div></div>`;
    }).join("");
    icons();
  }

  function renderWeights() {
    const w = state.meta.weights, max = Math.max(...Object.values(w));
    $("#weightTable tbody").innerHTML = state.meta.models.map((m) => `<tr>
      <td><b>${esc(m.name)}</b>${m.hf ? `<br><small class="muted">${esc(m.hf)}</small>` : ""}</td><td>${esc(m.kind)}</td>
      <td><div class="wbar"><i style="width:${(70 * w[m.key]) / max}px"></i>${w[m.key].toFixed(2)}</div></td></tr>`).join("");
  }

  // ------------------------------------------------------------------ main load
  async function loadAll() {
    $("#periodText").textContent = state.start ? `${nice(state.start)} – ${nice(state.end)}` : "All time";
    $("#exportBtn").href = `${API}/export.csv?${qs({ sentiment: state.feed.sentiment !== "all" ? state.feed.sentiment : null })}`;
    try {
      const yearStart = new Date(state.meta?.date_max || Date.now()); yearStart.setDate(yearStart.getDate() - 364);
      const [summary, trend, breakdown, models, keywords, cal] = await Promise.all([
        get("summary"), get("trend", { granularity: state.gran }), get("breakdown"), get("models"), get("keywords"),
        get("trend", { granularity: "day", start: toISO(yearStart), end: state.meta?.date_max || toISO(new Date()) }),
      ]);
      Object.assign(state.data, { summary, trend, breakdown, models, keywords, cal });
      renderAll();
    } catch (e) { console.error(e); toast("Could not load data – is the server running?"); }
    loadFeed(true);
  }

  function renderAll() {
    renderKPIs(); renderGauge(); renderTrend(); renderDonut(); renderSources(); renderTopics();
    renderCalendar(); renderModels(); renderCorr(); renderWords(); renderExtremes();
  }

  // ------------------------------------------------------------------ KPIs
  function countUp(el, to) {
    const from = Number(el.dataset.v || 0), t0 = performance.now();
    el.dataset.v = to;
    const step = (t) => { const k = Math.min(1, (t - t0) / 700); el.textContent = Math.round(from + (to - from) * (1 - Math.pow(1 - k, 3))).toLocaleString("en-IN"); if (k < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  }
  function delta(el, now, prev, digits, unit = "") {
    if (prev === null || prev === undefined || now === null) { el.textContent = "vs previous period: –"; el.className = ""; return; }
    const d = now - prev; el.className = d > 0 ? "up" : d < 0 ? "down" : "";
    el.textContent = `${d > 0 ? "▲" : d < 0 ? "▼" : "•"} ${Math.abs(d).toFixed(digits)}${unit} vs previous period`;
  }
  function renderKPIs() {
    const s = state.data.summary;
    countUp($("#kpiTotal"), s.n || 0);
    if (s.prev_n !== null && s.prev_n !== undefined) delta($("#kpiTotalDelta"), s.n, s.prev_n, 0); else $("#kpiTotalDelta").textContent = "";
    $("#kpiAvg").textContent = fmt(s.avg); $("#kpiAvg").style.color = colorOf(s.avg);
    delta($("#kpiAvgDelta"), s.avg, s.prev_avg, 3);
    $("#kpiPos").textContent = pct(s.pos, s.n); $("#kpiPosN").textContent = `${(s.pos || 0).toLocaleString("en-IN")} headlines`;
    $("#kpiNeu").textContent = pct(s.neu, s.n); $("#kpiNeuN").textContent = `${(s.neu || 0).toLocaleString("en-IN")} headlines`;
    $("#kpiNeg").textContent = pct(s.neg, s.n); $("#kpiNegN").textContent = `${(s.neg || 0).toLocaleString("en-IN")} headlines`;
    $("#kpiAgree").textContent = s.agree === null ? "–" : (100 * s.agree).toFixed(0) + "%";
    $("#kpiPub").textContent = `${s.npub || 0} publishers · ${s.nsrc || 0} feeds`;
  }

  // ------------------------------------------------------------------ gauge
  function renderGauge() {
    const s = state.data.summary, L = s.latest;
    const v = L?.index ?? null;
    const [m, c] = mood(v);
    $("#moodChip").textContent = m; $("#moodChip").style.background = c;
    $("#gaugeDate").textContent = L ? `Latest day · ${nice(L.date)}` : "No data in this period";
    $("#gaugeScore").textContent = fmt(L?.avg); $("#gaugeCount").textContent = L?.n ?? "–";
    $("#gaugePeriod").textContent = s.index ?? "–";
    chart("gaugeChart").setOption({
      series: [{
        type: "gauge", min: 0, max: 100, splitNumber: 10, startAngle: 205, endAngle: -25, radius: "98%", center: ["50%", "60%"],
        progress: { show: false },
        axisLine: { lineStyle: { width: 18, color: [[0.35, "#b4432e"], [0.475, "#e07a5f"], [0.525, "#e0b43c"], [0.65, "#7fc08f"], [1, "#2e8b57"]] } },
        pointer: { icon: "path://M2.9,0.7L2.9,0.7c1.4,0,2.6,1.2,2.6,2.6v115c0,1.4-1.2,2.6-2.6,2.6l0,0c-1.4,0-2.6-1.2-2.6-2.6V3.3C0.3,1.9,1.4,0.7,2.9,0.7z", width: 8, length: "55%", offsetCenter: [0, "4%"], itemStyle: { color: "#fff" } },
        anchor: { show: true, size: 18, itemStyle: { color: "#fff", borderColor: COLORS.wheat, borderWidth: 4 } },
        axisTick: { distance: -16, length: 4, splitNumber: 5, lineStyle: { color: "rgba(255,255,255,.55)", width: 1 } },
        splitLine: { distance: -16, length: 12, lineStyle: { color: "rgba(255,255,255,.9)", width: 2 } },
        axisLabel: { distance: 26, color: "#fff", fontSize: 12, fontWeight: 700, fontFamily: "Inter",
          textShadowColor: "rgba(0,0,0,.45)", textShadowBlur: 4 },
        detail: { valueAnimation: true, offsetCenter: [0, "44%"], fontSize: 36, fontWeight: 800, fontFamily: "Poppins", color: "#fff", formatter: (x) => (v === null ? "–" : x.toFixed(1)) },
        title: { show: false },
        data: [{ value: v ?? 50 }],
      }],
    });
  }

  // ------------------------------------------------------------------ trend
  function movingAvg(arr, k = 7) {
    return arr.map((_, i) => {
      const w = arr.slice(Math.max(0, i - k + 1), i + 1).filter((x) => x !== null);
      return w.length ? +(w.reduce((a, b) => a + b, 0) / w.length).toFixed(4) : null;
    });
  }
  function renderTrend() {
    const t = state.data.trend;
    const x = t.map((r) => r.period);
    const avg = t.map((r) => (r.avg === null ? null : +r.avg.toFixed(4)));
    const series = [
      { name: "Headlines", type: "bar", yAxisIndex: 1, data: t.map((r) => r.n), barMaxWidth: 14, itemStyle: { color: dark() ? "rgba(224,180,60,.25)" : "rgba(224,180,60,.35)", borderRadius: [4, 4, 0, 0] }, z: 1 },
      {
        name: "Ensemble score", type: "line", data: avg, smooth: 0.3, symbol: "circle", symbolSize: 5, showSymbol: t.length < 60, z: 3,
        lineStyle: { width: 2.5, color: COLORS.green }, itemStyle: { color: COLORS.green },
        areaStyle: { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: "rgba(46,139,87,.28)" }, { offset: 1, color: "rgba(46,139,87,0)" }]) },
        markLine: { silent: true, symbol: "none", lineStyle: { color: muted(), type: "dashed" }, label: { color: muted(), formatter: "neutral" }, data: [{ yAxis: 0 }] },
      },
    ];
    if (state.gran === "day" && t.length > 7) {
      series.push({ name: "7-day average", type: "line", data: movingAvg(avg), smooth: true, showSymbol: false, lineStyle: { width: 2, color: COLORS.wheat, type: [6, 4] }, itemStyle: { color: COLORS.wheat }, z: 4 });
    }
    if (state.showModels) {
      state.meta.models.forEach((m) => {
        if (t.some((r) => r[m.key] !== null)) series.push({ name: m.name, type: "line", data: t.map((r) => (r[m.key] === null ? null : +r[m.key].toFixed(4))), smooth: true, showSymbol: false, lineStyle: { width: 1.3, opacity: .85 }, itemStyle: { color: MODEL_COLORS[m.key] } });
      });
    }
    chart("trendChart").setOption({
      animationDuration: 700,
      grid: { left: 50, right: 50, top: 46, bottom: 70 },
      legend: { top: 0, textStyle: { color: muted() }, icon: "roundRect", itemWidth: 14, itemHeight: 6 },
      tooltip: { ...baseTooltip(), trigger: "axis", axisPointer: { type: "cross", label: { backgroundColor: COLORS.green } },
        formatter: (ps) => {
          const r = t[ps[0].dataIndex];
          return `<b>${esc(r.period)}</b><br/>` + ps.map((p) => `${p.marker} ${p.seriesName}: <b>${p.seriesName === "Headlines" ? p.value : fmt(p.value)}</b>`).join("<br/>") +
            `<br/><span style="color:${COLORS.pos}">● ${r.pos}</span> · <span style="color:${COLORS.neu}">● ${r.neu}</span> · <span style="color:${COLORS.neg}">● ${r.neg}</span> · index <b>${r.index ?? "–"}</b>`;
        } },
      xAxis: { type: "category", data: x, ...axisStyle(), splitLine: { show: false } },
      yAxis: [
        { type: "value", name: "Score", nameTextStyle: { color: muted() }, min: (v) => Math.min(-0.2, Math.floor(v.min * 10) / 10), max: (v) => Math.max(0.2, Math.ceil(v.max * 10) / 10), ...axisStyle() },
        { type: "value", name: "Headlines", nameTextStyle: { color: muted() }, ...axisStyle(), splitLine: { show: false } },
      ],
      visualMap: { show: false, seriesIndex: 1, pieces: [{ lte: -0.05, color: COLORS.neg }, { gt: -0.05, lt: 0.05, color: COLORS.neu }, { gte: 0.05, color: COLORS.pos }] },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 22, bottom: 12, borderColor: "transparent", backgroundColor: dark() ? "#0f1c15" : "#f1f3ea", fillerColor: "rgba(46,139,87,.18)", handleStyle: { color: COLORS.green }, textStyle: { color: muted() }, dataBackground: { lineStyle: { color: COLORS.green }, areaStyle: { color: "rgba(46,139,87,.2)" } } }],
      series,
    }, true);
  }

  // ------------------------------------------------------------------ donut
  function renderDonut() {
    const s = state.data.summary;
    chart("donutChart").setOption({
      tooltip: { ...baseTooltip(), trigger: "item", formatter: (p) => `${p.marker} ${p.name}: <b>${p.value}</b> (${p.percent}%)` },
      legend: { bottom: 0, textStyle: { color: muted() }, icon: "circle" },
      title: { text: s.n ? (s.n).toLocaleString("en-IN") : "0", subtext: "headlines", left: "center", top: "37%", textStyle: { color: ink(), fontFamily: "Poppins", fontSize: 28, fontWeight: 700 }, subtextStyle: { color: muted() } },
      series: [{
        type: "pie", radius: ["52%", "74%"], center: ["50%", "45%"], avoidLabelOverlap: true, padAngle: 2,
        itemStyle: { borderRadius: 8, borderColor: dark() ? "#14231a" : "#fff", borderWidth: 2 },
        label: { position: "inside", formatter: (p) => (p.percent >= 4 ? Math.round(p.percent) + "%" : ""), color: "#fff", fontWeight: 700, fontSize: 12 }, labelLine: { show: false },
        emphasis: { scaleSize: 8 },
        data: [
          { name: "Positive", value: s.pos || 0, itemStyle: { color: COLORS.pos } },
          { name: "Neutral", value: s.neu || 0, itemStyle: { color: COLORS.neu } },
          { name: "Negative", value: s.neg || 0, itemStyle: { color: COLORS.neg } },
        ],
      }],
    }, true);
    charts.donutChart.off("click");
    charts.donutChart.on("click", (p) => { setFeedSentiment(p.name.toLowerCase()); document.getElementById("news").scrollIntoView(); });
  }

  // ------------------------------------------------------------------ sources
  function renderSources() {
    const rows = [...(state.data.breakdown[state.srcKind] || [])].sort((a, b) => a.avg - b.avg);
    const ch = chart("sourceChart");
    ch.setOption({
      grid: { left: 10, right: 50, top: 10, bottom: 20, containLabel: true },
      tooltip: { ...baseTooltip(), trigger: "item", formatter: (p) => { const r = rows[p.dataIndex]; return `<b>${esc(r.name)}</b><br/>Avg score: <b>${fmt(r.avg)}</b><br/>Headlines: ${r.n}<br/><span style="color:${COLORS.pos}">● ${r.pos}</span> · <span style="color:${COLORS.neu}">● ${r.neu}</span> · <span style="color:${COLORS.neg}">● ${r.neg}</span>`; } },
      xAxis: { type: "value", ...axisStyle(), axisLabel: { color: muted(), formatter: (v) => v.toFixed(2) } },
      yAxis: { type: "category", data: rows.map((r) => r.name), ...axisStyle(), axisLabel: { color: ink(), width: 190, overflow: "truncate", fontSize: 11.5 } },
      series: [{ type: "bar", barMaxWidth: 18, data: rows.map((r) => ({ value: +(r.avg ?? 0).toFixed(4), itemStyle: { color: colorOf(r.avg), borderRadius: r.avg >= 0 ? [0, 6, 6, 0] : [6, 0, 0, 6] } })),
        label: { show: true, position: "right", color: muted(), fontSize: 11, formatter: (p) => `n=${rows[p.dataIndex].n}` } }],
    }, true);
    ch.off("click");
    ch.on("click", (p) => {
      const r = rows[p.dataIndex];
      if (state.srcKind === "source") { const s = state.meta.sources.find((x) => x.name === r.name); if (s) { state.sources = [s.id]; updateSourceLabel(); renderSourceMenu(); loadAll(); toast(`Filtered to ${r.name}`); } }
      else { $("#searchInput").value = r.name; state.q = r.name; loadAll(); }
    });
  }

  // ------------------------------------------------------------------ topics
  function renderTopics() {
    const rows = [...state.data.breakdown.topic].sort((a, b) => a.n - b.n);
    const share = (k) => rows.map((r) => +(100 * r[k] / r.n).toFixed(1));
    const ch = chart("topicChart");
    ch.setOption({
      grid: { left: 10, right: 60, top: 30, bottom: 10, containLabel: true },
      legend: { top: 0, textStyle: { color: muted() }, icon: "circle" },
      tooltip: { ...baseTooltip(), trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const r = rows[ps[0].dataIndex]; return `<b>${esc(r.name)}</b> (${r.n} headlines)<br/>Avg score: <b>${fmt(r.avg)}</b><br/>` + ps.map((p) => `${p.marker} ${p.seriesName}: ${p.value}%`).join("<br/>"); } },
      xAxis: { type: "value", max: 100, ...axisStyle(), axisLabel: { color: muted(), formatter: "{value}%" } },
      yAxis: { type: "category", data: rows.map((r) => r.name), ...axisStyle(), axisLabel: { color: ink(), fontSize: 11.5 } },
      series: [
        { name: "Positive", type: "bar", stack: "s", data: share("pos"), itemStyle: { color: COLORS.pos }, barMaxWidth: 22 },
        { name: "Neutral", type: "bar", stack: "s", data: share("neu"), itemStyle: { color: COLORS.neu } },
        { name: "Negative", type: "bar", stack: "s", data: share("neg"), itemStyle: { color: COLORS.neg, borderRadius: [0, 6, 6, 0] },
          label: { show: true, position: "right", color: muted(), fontSize: 11, formatter: (p) => fmt(rows[p.dataIndex].avg, 2) } },
      ],
    }, true);
    ch.off("click");
    ch.on("click", (p) => { const t = rows[p.dataIndex].name; state.topic = t; $("#topicSelect").value = t; loadAll(); toast(`Topic: ${t}`); });
  }

  // ------------------------------------------------------------------ calendar
  function renderCalendar() {
    const cal = state.data.cal;
    const end = state.meta?.date_max || toISO(new Date());
    const s = new Date(end); s.setDate(s.getDate() - 364);
    const ch = chart("calendarChart");
    ch.setOption({
      tooltip: { ...baseTooltip(), formatter: (p) => { const r = cal.find((c) => c.period === p.value[0]); return `<b>${nice(p.value[0])}</b><br/>Score: <b>${fmt(p.value[1])}</b><br/>Headlines: ${r ? r.n : 0}`; } },
      visualMap: { min: -0.5, max: 0.5, calculable: false, orient: "horizontal", left: "center", bottom: 0, itemWidth: 12, itemHeight: 160, textStyle: { color: muted() }, text: ["Positive", "Negative"],
        inRange: { color: ["#b4432e", "#e9a27f", "#f3e2a6", "#9fd0a8", "#1f7a45"] } },
      calendar: { range: [toISO(s), end], top: 26, left: 40, right: 16, cellSize: ["auto", 15], splitLine: { show: false },
        itemStyle: { borderWidth: 3, borderColor: dark() ? "#14231a" : "#fff", color: dark() ? "#1b2c22" : "#f1f3ea" },
        yearLabel: { show: false }, monthLabel: { color: muted(), nameMap: "en" }, dayLabel: { color: muted(), firstDay: 1, nameMap: ["S", "M", "T", "W", "T", "F", "S"] } },
      series: [{ type: "heatmap", coordinateSystem: "calendar", data: cal.map((c) => [c.period, +(c.avg ?? 0).toFixed(4)]) }],
    }, true);
    ch.off("click");
    ch.on("click", (p) => { state.range = "custom"; state.start = state.end = p.value[0]; setRange("custom"); loadAll(); document.getElementById("news").scrollIntoView(); toast(`Showing ${nice(p.value[0])}`); });
  }

  // ------------------------------------------------------------------ models
  function renderModels() {
    const ms = state.data.models.models.filter((m) => m.n > 0);
    const share = (k) => ms.map((m) => +(100 * m[k] / m.n).toFixed(1));
    chart("modelChart").setOption({
      grid: { left: 10, right: 20, top: 40, bottom: 10, containLabel: true },
      legend: { top: 0, textStyle: { color: muted() }, icon: "circle" },
      tooltip: { ...baseTooltip(), trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const m = ms[ps[0].dataIndex]; return `<b>${esc(m.name)}</b> · ${esc(m.kind)}<br/>Avg score: <b>${fmt(m.avg)}</b>${m.weight ? `<br/>Ensemble weight: ${m.weight}` : ""}<br/>` + ps.map((p) => `${p.marker} ${p.seriesName}: ${p.value}%`).join("<br/>"); } },
      xAxis: { type: "category", data: ms.map((m) => m.name), ...axisStyle(), axisLabel: { color: ink(), interval: 0, fontSize: 11, formatter: (v) => v.replace(" ", "\n") } },
      yAxis: { type: "value", max: 100, ...axisStyle(), axisLabel: { color: muted(), formatter: "{value}%" } },
      series: [
        { name: "Positive", type: "bar", stack: "m", data: share("pos"), itemStyle: { color: COLORS.pos }, barMaxWidth: 46 },
        { name: "Neutral", type: "bar", stack: "m", data: share("neu"), itemStyle: { color: COLORS.neu } },
        { name: "Negative", type: "bar", stack: "m", data: share("neg"), itemStyle: { color: COLORS.neg, borderRadius: [6, 6, 0, 0] },
          label: { show: true, position: "top", color: ink(), fontWeight: 600, fontSize: 11, formatter: (p) => fmt(ms[p.dataIndex].avg, 2) } },
      ],
    }, true);
  }
  function renderCorr() {
    const { corr, keys } = state.data.models;
    const names = Object.fromEntries(state.data.models.models.map((m) => [m.key, m.name]));
    chart("corrChart").setOption({
      grid: { left: 10, right: 20, top: 10, bottom: 60, containLabel: true },
      tooltip: { ...baseTooltip(), formatter: (p) => `${esc(names[keys[p.value[0]]])} × ${esc(names[keys[p.value[1]]])}<br/>r = <b>${p.value[2] ?? "–"}</b>` },
      xAxis: { type: "category", data: keys.map((k) => names[k]), ...axisStyle(), splitArea: { show: false }, axisLabel: { color: ink(), interval: 0, fontSize: 10.5, rotate: 25 } },
      yAxis: { type: "category", data: keys.map((k) => names[k]), ...axisStyle(), axisLabel: { color: ink(), fontSize: 10.5 } },
      visualMap: { min: -1, max: 1, calculable: true, orient: "horizontal", left: "center", bottom: 0, itemHeight: 140, itemWidth: 10, textStyle: { color: muted() }, inRange: { color: ["#c8553d", "#f6f0dc", "#1f7a45"] } },
      series: [{ type: "heatmap", data: corr.map(([a, b, v]) => ({ value: [keys.indexOf(a), keys.indexOf(b), v], label: { color: v !== null && Math.abs(v) > 0.55 ? "#fff" : "#18261d" } })), label: { show: true, fontSize: 10.5, formatter: (p) => (p.value[2] === null ? "–" : p.value[2].toFixed(2)) },
        itemStyle: { borderColor: dark() ? "#14231a" : "#fff", borderWidth: 2, borderRadius: 4 } }],
    }, true);
  }

  // ------------------------------------------------------------------ words & extremes
  function renderWords() {
    const ws = state.data.keywords;
    if (!ws.length) { $("#wordCloud").innerHTML = `<p class="muted">Not enough headlines yet.</p>`; return; }
    const max = Math.max(...ws.map((w) => w.n)), min = Math.min(...ws.map((w) => w.n));
    const shuffled = [...ws].sort((a, b) => (a.word.charCodeAt(1) % 7) - (b.word.charCodeAt(1) % 7));
    $("#wordCloud").innerHTML = shuffled.map((w) => {
      const size = 0.78 + (1.25 * (w.n - min)) / Math.max(1, max - min);
      const c = colorOf(w.avg);
      return `<button class="word" style="font-size:${size.toFixed(2)}rem;color:${c};background:${c}1a" title="${w.n} headlines · avg ${fmt(w.avg)}" data-w="${esc(w.word)}">${esc(w.word)}</button>`;
    }).join("");
  }
  function renderExtremes() {
    const s = state.data.summary;
    const item = (a) => `<div class="ext"><span class="sc" style="background:${colorOf(a.ensemble_score)}">${fmt(a.ensemble_score, 2)}</span>
      <div>${a.url ? `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.title)}</a>` : `<a>${esc(a.title)}</a>`}<small>${esc(a.publisher)} · ${nice(a.date)}</small></div></div>`;
    $("#extremes").innerHTML = s.n
      ? `<div class="ext-h">▲ Most positive</div>${s.top_positive.slice(0, 2).map(item).join("")}<div class="ext-h">▼ Most negative</div>${s.top_negative.slice(0, 2).map(item).join("")}`
      : `<p class="muted">No headlines in this period.</p>`;
  }

  // ------------------------------------------------------------------ feed
  async function loadFeed(reset) {
    if (reset) { state.feed.page = 1; $("#feed").innerHTML = Array(6).fill('<div class="skeleton"></div>').join(""); }
    const f = state.feed;
    try {
      const d = await get("articles", { sentiment: f.sentiment, sort: f.sort, page: f.page, size: f.size });
      if (reset) $("#feed").innerHTML = "";
      $("#feedCount").textContent = `${d.total.toLocaleString("en-IN")} headlines match your filters`;
      if (!d.total) {
        $("#feed").innerHTML = `<div class="empty"><div class="big">🌱</div><p><b>No headlines found.</b><br/>Try a wider date range or clear the filters. ${state.meta?.running ? "The first update is running – headlines will appear shortly." : ""}</p></div>`;
      }
      $("#feed").insertAdjacentHTML("beforeend", d.items.map(newsCard).join(""));
      $("#loadMore").classList.toggle("hidden", f.page * f.size >= d.total);
      icons();
    } catch (e) { console.error(e); }
  }
  function newsCard(a) {
    const s = a.ensemble_score, lab = a.ensemble_label || labelOf(s);
    const pos = ((s + 1) / 2) * 100;
    const models = state.meta.models.map((m) => {
      const v = a[`${m.key}_score`]; if (v === null || v === undefined) return "";
      const w = Math.abs(v) * 50, left = v >= 0 ? 50 : 50 - w;
      return `<div class="mb"><span>${esc(m.name)}</span><div class="mb-track"><div class="mb-fill" style="left:${left}%;width:${w}%;background:${colorOf(v)}"></div></div><b>${fmt(v, 2)}</b></div>`;
    }).join("");
    const title = a.url ? `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.title)}</a>` : esc(a.title);
    return `<article class="news" style="--c:${colorOf(s)}">
      <div class="news-top"><span class="src-badge ${esc(a.source_group)}" title="${esc(a.source)}">${esc(a.publisher || a.source)}</span><time>${niceTime(a.published_at)}</time></div>
      <h4>${title}</h4>
      ${a.summary ? `<p>${esc(a.summary)}</p>` : ""}
      <div class="score-row"><span>Negative</span><span>Ensemble <b>${fmt(s)}</b></span><span>Positive</span></div>
      <div class="scorebar"><i style="left:${pos}%"></i></div>
      <div class="news-meta"><span class="pill ${lab}">${lab}</span><span class="topic-tag">${esc(a.topic || "General")}</span>
        <button class="details-btn" data-toggle><i data-lucide="sliders-horizontal"></i> Model scores</button></div>
      <div class="model-bars">${models}<div class="mb"><span>Relevance (r)</span><div class="mb-track"><div class="mb-fill" style="left:0;width:${(a.r_score || 0) * 100}%;background:${COLORS.wheat}"></div></div><b>${(a.r_score ?? 0).toFixed(2)}</b></div></div>
    </article>`;
  }
  function setFeedSentiment(s) {
    state.feed.sentiment = s;
    $$("#sentSeg button").forEach((b) => b.classList.toggle("active", b.dataset.s === s));
    $("#exportBtn").href = `${API}/export.csv?${qs({ sentiment: s !== "all" ? s : null })}`;
    loadFeed(true);
  }

  // ------------------------------------------------------------------ refresh / polling
  async function triggerRefresh() {
    let headers = {};
    if (state.meta?.refresh_requires_token) {
      const t = window.prompt("Enter the admin token (ADMIN_TOKEN in .env) to start an update:");
      if (!t) return; headers["X-Admin-Token"] = t;
    }
    const btn = $("#refreshBtn"); btn.classList.add("spin");
    try {
      const r = await fetch(`${API}/refresh`, { method: "POST", headers });
      const d = await r.json();
      if (!r.ok) { toast(d.detail || "Update refused"); btn.classList.remove("spin"); return; }
      toast(d.message + " – collecting the latest news…");
      pollUntilDone();
    } catch { toast("Could not reach the server"); btn.classList.remove("spin"); }
  }
  function pollUntilDone() {
    const btn = $("#refreshBtn"); btn.classList.add("spin");
    const h = setInterval(async () => {
      const m = await loadMeta();
      if (!m.running) {
        clearInterval(h); btn.classList.remove("spin");
        toast(m.last_run?.message ? `Update finished: ${m.last_run.message}` : "Update finished");
        state.lastUpdate = m.last_update; setRange(state.range === "custom" ? "30" : state.range); loadAll();
      }
    }, 4000);
  }
  async function backgroundCheck() {
    try {
      const prev = state.meta?.last_update;
      const m = await loadMeta();
      if (m.last_update && m.last_update !== prev) { toast("New headlines are available – dashboard refreshed"); loadAll(); }
    } catch { /* offline */ }
  }

  // ------------------------------------------------------------------ theme
  function applyTheme(t) {
    document.documentElement.dataset.theme = t;
    $("#themeToggle").innerHTML = `<i data-lucide="${t === "dark" ? "sun" : "moon"}"></i>`; icons();
    try { localStorage.setItem("agri-theme", t); } catch { /* storage unavailable */ }
    if (state.data.summary) renderAll();
  }

  // ------------------------------------------------------------------ modals
  function openModal(name) {
    const tpl = document.getElementById(`tpl-${name}`); if (!tpl) return;
    $("#modalBody").innerHTML = ""; $("#modalBody").appendChild(tpl.content.cloneNode(true));
    $("#modal").classList.add("open"); $("#modal").setAttribute("aria-hidden", "false"); icons();
  }
  const closeModal = () => { $("#modal").classList.remove("open"); $("#modal").setAttribute("aria-hidden", "true"); };

  // ------------------------------------------------------------------ events
  function bind() {
    $$("#rangeChips button").forEach((b) => b.addEventListener("click", () => { setRange(b.dataset.range); loadAll(); }));
    ["#startDate", "#endDate"].forEach((id) => $(id).addEventListener("change", () => {
      state.start = $("#startDate").value || null; state.end = $("#endDate").value || null;
      if (state.start && state.end && state.start > state.end) [state.start, state.end] = [state.end, state.start];
      state.range = "custom"; $$("#rangeChips button").forEach((b) => b.classList.remove("active")); loadAll();
    }));
    $("#sourceBtn").addEventListener("click", (e) => { e.stopPropagation(); $("#sourceDropdown").classList.toggle("open"); });
    $("#sourceMenu").addEventListener("click", (e) => {
      e.stopPropagation();
      const act = e.target.dataset?.act;
      if (act === "clear") { state.sources = []; renderSourceMenu(); }
      if (act === "apply" || act === "clear") {
        if (act === "apply") state.sources = $$("#sourceMenu input:checked").map((i) => i.value);
        updateSourceLabel(); $("#sourceDropdown").classList.remove("open"); loadAll();
      }
    });
    document.addEventListener("click", () => $("#sourceDropdown").classList.remove("open"));
    $("#topicSelect").addEventListener("change", (e) => { state.topic = e.target.value; loadAll(); });
    $("#searchInput").addEventListener("input", debounce((e) => { state.q = e.target.value.trim(); loadAll(); }, 450));
    $("#refreshBtn").addEventListener("click", triggerRefresh);
    $$("#granSeg button").forEach((b) => b.addEventListener("click", async () => {
      state.gran = b.dataset.g; $$("#granSeg button").forEach((x) => x.classList.toggle("active", x === b));
      state.data.trend = await get("trend", { granularity: state.gran }); renderTrend();
    }));
    $("#modelLines").addEventListener("change", (e) => { state.showModels = e.target.checked; renderTrend(); });
    $$("#srcSeg button").forEach((b) => b.addEventListener("click", () => {
      state.srcKind = b.dataset.k; $$("#srcSeg button").forEach((x) => x.classList.toggle("active", x === b)); renderSources();
    }));
    $$("#sentSeg button").forEach((b) => b.addEventListener("click", () => setFeedSentiment(b.dataset.s)));
    $("#sortSelect").addEventListener("change", (e) => { state.feed.sort = e.target.value; loadFeed(true); });
    $("#loadMore").addEventListener("click", () => { state.feed.page++; loadFeed(false); });
    $("#feed").addEventListener("click", (e) => { const t = e.target.closest("[data-toggle]"); if (t) t.closest(".news").classList.toggle("open"); });
    $("#wordCloud").addEventListener("click", (e) => {
      const w = e.target.closest(".word"); if (!w) return;
      $("#searchInput").value = w.dataset.w; state.q = w.dataset.w; loadAll(); toast(`Searching “${w.dataset.w}”`);
    });
    $("#themeToggle").addEventListener("click", () => applyTheme(dark() ? "light" : "dark"));
    $("#navToggle").addEventListener("click", () => $("#navLinks").classList.toggle("open"));
    $$("#navLinks a").forEach((a) => a.addEventListener("click", () => $("#navLinks").classList.remove("open")));
    $$("[data-modal]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); openModal(a.dataset.modal); }));
    $("#modalClose").addEventListener("click", closeModal);
    $("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
    document.addEventListener("keydown", (e) => e.key === "Escape" && closeModal());
    window.addEventListener("resize", debounce(() => Object.values(charts).forEach((c) => c.resize()), 150));

    // active nav link on scroll
    const links = $$("#navLinks a");
    const obs = new IntersectionObserver((ents) => ents.forEach((en) => {
      if (en.isIntersecting) links.forEach((l) => l.classList.toggle("active", l.getAttribute("href") === `#${en.target.id}`));
    }), { rootMargin: "-40% 0px -55% 0px" });
    ["dashboard", "insights", "news", "method", "sources", "developers"].forEach((id) => { const el = document.getElementById(id); if (el) obs.observe(el); });
  }

  // ------------------------------------------------------------------ visitor counter
  async function visitorCounter() {
    let vid = null, counted = false;
    try {
      vid = localStorage.getItem("agri-vid");
      if (!vid) { vid = (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now().toString(36)); localStorage.setItem("agri-vid", vid); }
      counted = sessionStorage.getItem("agri-counted") === "1"; // one visit per browser session
    } catch { /* storage blocked: count without an id */ }
    try {
      const r = counted || !vid ? await fetch(`${API}/visits`)
        : await fetch(`${API}/visit`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ vid }) });
      const v = await r.json();
      try { sessionStorage.setItem("agri-counted", "1"); } catch { /* ignore */ }
      const show = () => { countUp($("#visTotal"), v.total); countUp($("#visUnique"), v.unique); countUp($("#visToday"), v.today); };
      $("#visSince").textContent = v.since ? `Counting since ${nice(v.since)}` : "";
      const bar = $("#visitorBar");
      if ("IntersectionObserver" in window) {
        const o = new IntersectionObserver((e) => { if (e[0].isIntersecting) { show(); o.disconnect(); } });
        o.observe(bar);
      } else show();
    } catch (e) { console.error(e); }
  }

  // ------------------------------------------------------------------ init
  async function init() {
    $("#year").textContent = new Date().getFullYear();
    let theme = "light";
    try { theme = localStorage.getItem("agri-theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"); } catch { /* ignore */ }
    document.documentElement.dataset.theme = theme;
    $("#themeToggle").innerHTML = `<i data-lucide="${theme === "dark" ? "sun" : "moon"}"></i>`;
    icons(); bind();
    visitorCounter();
    try {
      const m = await loadMeta();
      state.lastUpdate = m.last_update;
      setRange("30");
      await loadAll();
      if (m.running) pollUntilDone();
    } catch (e) { console.error(e); toast("Cannot reach the API. Start the server with: python run.py", 6000); }
    setInterval(backgroundCheck, 10 * 60 * 1000); // look for new data every 10 minutes
  }
  document.addEventListener("DOMContentLoaded", init);
})();
