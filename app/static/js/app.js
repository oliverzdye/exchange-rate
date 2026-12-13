/* 前端 SPA 逻辑 · 暗色财经终端 */
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);
const isFilePreview = location.protocol === "file:";

let ovMarket = "CNY";
let charts = {};
let profile = localStorage.getItem("fx_profile") || "export"; // export 收美元(出口) / import 付美元(进口)
let evFilter = "all"; // all / high（事件重要性筛选）

/* 暗色主题色板 */
const C = {
  primary: "#38bdf8",
  up: "#f87171",
  down: "#34d399",
  text: "#e7eef7",
  dim: "#5b6b82",
  grid: "#1c2942",
  violet: "#a78bfa",
};

/* ============ 术语词典（面向非专业人士，注释避免嵌套术语） ============
   只收录非财经从业者可能不懂的术语；"利多/顺差/结汇/关税"等新闻高频词不标注。 */
const GLOSSARY = {
  "在岸人民币": "在中国大陆境内交易的人民币汇率，价格由央行指导和市场共同决定，波动相对可控。",
  "离岸人民币": "在中国大陆境外（主要是香港）交易的人民币汇率，完全由市场买卖决定，波动更大。",
  "美元指数": "衡量美元相对一篮子主要货币整体强弱的指标，指数上升代表美元整体在变强。",
  "现汇买入价": "银行买入美元（也就是你用美元换人民币）时给你的价格。",
  "利差": "两个国家利率之间的差距，会影响资金在两国之间的流动方向。",
  "动量": "一段时间内价格涨跌的惯性，上涨的往往继续上涨，用来衡量趋势的强度。",
  "波动率": "价格上下跳动的剧烈程度，数值越大说明涨跌越剧烈。",
  "年化波动率": "把一段时间的价格涨跌幅度折算成一整年的标准，数值越大说明价格越不稳定。",
  "置信区间": "预测结果的\"可能范围\"，比如 80% 的区间表示未来汇率有 80% 的概率落在这个范围内。",
  "置信带": "图表中用阴影画出的预测范围，代表未来汇率大概率落在的区间。",
  "置信度": "模型对自己方向判断有多有把握的评分，数值越高代表越有把握。",
  "中位数": "把所有可能的汇率结果从小到大排列，取最中间的那个，是预测的\"最可能值\"。",
  "P10": "预测区间的下沿，表示未来汇率约有 10% 的概率低于这个值。",
  "P25": "预测区间的中间偏下边界，约 25% 的概率低于这个值。",
  "P75": "预测区间的中间偏上边界，约 75% 的概率低于这个值。",
  "P90": "预测区间的上沿，表示未来汇率约有 10% 的概率高于这个值。",
  "P10–P90": "预测的波动范围：未来汇率有约八成的概率会落在这个区间内。",
  "P10-P90": "预测的波动范围：未来汇率有约八成的概率会落在这个区间内。",
  "P25–P75": "预测的核心波动范围：未来汇率有一半的概率会落在这个区间内。",
  "P25-P75": "预测的核心波动范围：未来汇率有一半的概率会落在这个区间内。",
  "方向命中率": "模型预测涨跌方向正确的次数占总次数的比例，越高越可信。",
  "MAE": "平均绝对误差，衡量预测值与真实值平均差多少，越小越准。",
  "RMSE": "均方根误差，比平均误差更惩罚大偏差，越小越准。",
  "MAPE": "平均相对误差百分比，把误差换算成相对真实值的百分比，越小越准。",
  "购买力平价": "一种长期理论：认为两国汇率最终会趋近于\"让同样一件东西在两国卖同样价钱\"的水平。",
  "套息资金": "借入利率低的货币、换成利率高的货币来赚取利息差的资金。",
  "逆周期因子": "央行用来抑制汇率单边过快波动的调节工具。",
  "荣枯线": "采购经理指数 PMI 的 50 分界线，高于 50 表示经济在扩张，低于 50 表示在收缩。",
  "PMI": "采购经理指数，通过调查企业的景气度来反映经济冷热，相当于经济的\"体温计\"。",
  "LPR": "贷款市场报价利率，中国央行指导的贷款利率基准，影响企业和个人的贷款成本。",
  "FOMC": "美联储议息会议，决定美国加不加息、加多少，是影响美元走势最重要的会议。",
  "点阵图": "美联储各位官员对未来利率水平投下的预测点，用来看未来更可能加息还是降息。",
  "非农": "美国每月公布的非农业新增就业人数，是判断美国经济强弱的关键数据。",
  "核心CPI": "剔除食品和能源价格后的物价涨幅，更能反映真实的通胀趋势。",
  "权重": "一个因素对最终结论影响力的大小占比。",
  "即期": "当前立刻成交的价格，区别于未来某个日期才成交的价格。",
  "SPOT": "即期价格，也就是当前立刻成交的价格。",
  "MEDIAN": "中位数，预测的最可能值。",
  "ARIMA": "一种常用的预测模型，根据历史数据的规律外推未来走势。",
  "指数平滑": "一种预测方法，越近期的数据权重越大，用来捕捉趋势的延续。",
  "净情绪": "把近 72 小时与汇率相关的新闻逐条打分后加权平均成 −1 ~ +1 的一个数：每条新闻按「影响强度 × 相关性 × 时间衰减（半衰期 48 小时）」加权，越新越重。正数表示新闻整体偏向利多人民币（预期升值），负数表示偏向利空人民币（预期贬值），越接近 0 说明多空消息基本抵消。括号里的「多 / 空」分别是判为利多、利空的新闻条数。它只用于解释方向与提示关注度，不参与汇率点位预测。",
};

const _termKeys = Object.keys(GLOSSARY).sort((a, b) => b.length - a.length);
const _termRe = new RegExp("(" + _termKeys.map(escapeRe).join("|") + ")", "g");

function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
/* 自动标注：把文本中的专业术语替换为带 i 图标的可悬停元素（一次替换，避免嵌套）
   去重：同一术语在一次渲染周期内只在首次出现处标注，相邻位置不重复解释 */
let _seenTerms = new Set();
function _resetSeen() { _seenTerms = new Set(); }
function annotateTerms(text) {
  if (text == null) return "";
  const s = escapeHtml(String(text));
  return s.replace(_termRe, (m) => {
    if (_seenTerms.has(m)) return m;
    _seenTerms.add(m);
    return `<span class="term" data-g="${m}" tabindex="0" role="button">${m}<sup class="tmi">i</sup></span>`;
  });
}

/* ---------- 术语 tooltip 交互 ---------- */
let _tipTimer = null;
function _tipEl() { return document.getElementById("termTip"); }
function _showTip(term, key) {
  const tip = _tipEl();
  tip.innerHTML = `<div class="tname">${key}</div>${GLOSSARY[key] || ""}`;
  tip.classList.add("show");
  const r = term.getBoundingClientRect();
  const tw = tip.offsetWidth, th = tip.offsetHeight;
  let x = r.left + r.width / 2 - tw / 2;
  let y = r.top - th - 8;
  if (y < 8) y = r.bottom + 8;           // 上方放不下则放下方
  x = Math.max(8, Math.min(x, window.innerWidth - tw - 8));
  tip.style.left = x + "px";
  tip.style.top = y + "px";
}
function _hideTip() {
  _tipEl().classList.remove("show");
}
document.addEventListener("mouseover", (e) => {
  const t = e.target.closest(".term");
  if (!t) return;
  _showTip(t, t.dataset.g);
});
document.addEventListener("mouseout", (e) => {
  if (e.target.closest(".term")) _hideTip();
});
document.addEventListener("click", (e) => {
  const t = e.target.closest(".term");
  if (t) _showTip(t, t.dataset.g);
  else if (!_tipEl().contains(e.target)) _hideTip();
});
document.addEventListener("keydown", (e) => {
  const t = e.target.closest(".term");
  if (!t || (e.key !== "Enter" && e.key !== " ")) return;
  e.preventDefault();
  _showTip(t, t.dataset.g);
});
document.addEventListener("scroll", _hideTip, true);

function renderGlossary() { /* 术语表区块已移除；词典仅供术语标注使用 */ }

/* ---------- 工具 ---------- */
async function api(path, opts) {
  if (isFilePreview) throw new Error("请打开本地服务加载数据");
  // 前后端分离部署时，window.API_BASE 指向后端（CloudBase）服务地址；本地/同源为空字符串
  const base = window.API_BASE || "";
  const r = await fetch(base + "/api" + path, opts);
  if (!r.ok) {
    const body = await r.text();
    let message = body;
    try {
      const detail = JSON.parse(body).detail;
      if (typeof detail === "string") message = detail;
    } catch { /* 非 JSON 响应使用原始错误文本。 */ }
    throw new Error(message || r.statusText);
  }
  return r.json();
}
function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 3600);
}
function fmt(n, d = 4) { return n == null ? "--" : Number(n).toFixed(d); }
function numCls(a, b) { return a > b ? "up" : a < b ? "down" : ""; }
const MARKET_LABELS = { CNY: "在岸 CNY", CNH: "离岸 CNH", DXY: "美元指数" };
const SOURCE_LABELS = {
  live: "实时源正常",
  yahoo: "Yahoo Finance",
  "sina-daily": "新浪离岸日线",
  "sina-spot": "仅有新浪最新报价",
  unavailable: "行情暂不可用",
  "db-cache": "本地缓存兜底",
  "demo-seed": "演示数据",
  unknown: "来源未知",
};
function marketLabel(market) { return MARKET_LABELS[market] || market; }
function sourceLabel(source) { return SOURCE_LABELS[source] || source || SOURCE_LABELS.unknown; }
function profileLabel() { return profile === "export" ? "收美元 · 出口" : "付美元 · 进口"; }
function updateProfileContext() {
  const el = $("#contextProfile");
  if (el) el.textContent = profileLabel();
}
let overviewContext = {};
function updateDataContext(ov = overviewContext) {
  overviewContext = ov;
  const source = (ov.sources || {})[ovMarket] || "unknown";
  const ds = ov.data_status || {};
  const freshness = ds.latest_data_date
    ? `${sourceLabel(source)} · ${ds.latest_data_date}${ds.lag_days != null ? ` · 滞后 ${ds.lag_days} 天` : ""}`
    : sourceLabel(source);
  const validating = $("#view-backtest").classList.contains("active");
  $("#contextMarket").textContent = marketLabel(validating ? $("#btMarket").value : ovMarket);
  $("#contextFreshness").textContent = validating ? "历史日线回测" : freshness;
  const heroStatus = $("#heroStatus");
  if (heroStatus) heroStatus.innerHTML = `<span class="status-dot"></span><span>${escapeHtml(freshness)}</span>`;
  updateProfileContext();
}
/* 业务视角：出口收美元 / 进口付美元 → 判断某方向对用户有利/不利 */
function myStance(direction) {
  const up = direction.includes("走强") || direction.includes("贬值");
  const down = direction.includes("走弱") || direction.includes("升值");
  if (up) return profile === "export" ? "有利" : "不利";
  if (down) return profile === "export" ? "不利" : "有利";
  return "中性";
}
function chart(id) {
  if (charts[id]) return charts[id];
  const el = document.getElementById(id);
  if (!el) return null;
  const inst = echarts.init(el, "dark");
  inst.setOption({ backgroundColor: "transparent" }); // 透出卡片底色
  charts[id] = inst;
  return inst;
}
/* 统一暗色坐标轴样式 */
function axis(extra = {}) {
  return Object.assign({
    axisLine: { lineStyle: { color: C.grid } },
    axisLabel: { color: C.dim, fontSize: 10 },
    splitLine: { lineStyle: { color: C.grid, type: "dashed" } },
  }, extra);
}
window.addEventListener("resize", () => Object.values(charts).forEach((c) => c.resize()));

/* ---------- 路由 ---------- */
function switchView(name) {
  $$(".view").forEach((v) => v.classList.remove("active"));
  $("#view-" + name).classList.add("active");
  $$("nav button").forEach((b) => {
    const active = b.dataset.view === name;
    b.classList.toggle("active", active);
    if (active) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  });
  setTimeout(() => Object.values(charts).forEach((c) => c.resize()), 60);
  if (!isFilePreview) {
    updateDataContext();
    if (name === "backtest") loadBacktest();
  }
}
$$("nav button").forEach((b) =>
  b.addEventListener("click", () => switchView(b.dataset.view))
);

/* ---------- 总览 ---------- */
async function loadOverview() {
  _resetSeen();
  try {
    const ov = await api("/overview");
    updateDataContext(ov);
    $("#overviewForecastTitle").textContent = `先看结论 · ${marketLabel(ovMarket)}`;
    $("#overviewChartTitle").textContent = `近 30 天 ${marketLabel(ovMarket)} 走势`;
    const srcs = ov.sources || {};
    const currentSource = srcs[ovMarket] || "unknown";
    const ds = ov.data_status || {};
    const sourceWarn = ["sina-spot", "unavailable", "db-cache", "demo-seed"].includes(currentSource);
    const failWarn = (ds.consecutive_failures || 0) > 0 || ds.stale;
    const banner = $("#demoBanner");
    if (currentSource === "demo-seed") {
      banner.textContent = `⚠ ${marketLabel(ovMarket)} 当前使用演示数据，预测仅供界面参考。请点击右上角「刷新」重试。`;
    } else if (currentSource === "db-cache") {
      banner.textContent = `⚠ ${marketLabel(ovMarket)} 当前使用本地缓存，行情可能滞后。请结合更新时间判断。`;
    } else if (currentSource === "sina-spot" || currentSource === "unavailable") {
      banner.textContent = `${marketLabel(ovMarket)} 真实历史数据不足，暂不提供历史预测。`;
    } else if (failWarn) {
      banner.textContent = `⚠ 数据更新异常：最近成功刷新 ${ds.last_success_at || "从未"}，`
        + `最新行情 ${ds.latest_data_date || "未知"}（滞后 ${ds.lag_days ?? "-"} 天），`
        + `连续失败 ${ds.consecutive_failures || 0} 次。详见 /api/data-status 与服务日志。`;
    }
    banner.style.display = (sourceWarn || failWarn) ? "block" : "none";
    const prev = await api("/history?market=CNY&days=2");
    const prevVal = prev.values.length > 1 ? prev.values[0] : null;
    const cur = ov.rates.CNY;
    $("#rateCNY").textContent = fmt(cur);
    $("#rateCNY").className = "num " + (prevVal ? numCls(cur, prevVal) : "");
    $("#rateCNYSub").textContent = prevVal
      ? `Δ ${(cur - prevVal >= 0 ? "+" : "")}${(cur - prevVal).toFixed(4)}`
      : "";
    $("#rateCNH").textContent = fmt(ov.rates.CNH);
    $("#rateSpread").textContent = fmt(ov.spread_cnh_cny);
    $("#rateSpread").className = "num " + (ov.spread_cnh_cny > 0 ? "up" : "down");
    $("#rateBOC").textContent = ov.boc_spot ? fmt(ov.boc_spot) : "暂无";
    $("#bocSub").textContent = ov.boc_spot ? "银行结算参考" : "中行牌价抓取不可用";

    renderForecastCards(ov.forecast_cards[ovMarket],
      ovMarket === "CNH" ? "真实离岸历史数据不足，暂无预测" : "暂无预测");
    renderDecisionSummary(ov.forecast_cards[ovMarket]);
    renderPowerBar(await api("/factors"));
    renderEvents("#ovEvents", (await api("/calendar")).events.slice(0, 6));
    await renderOvChart(ovMarket);
    if (ov.alerts_fired && ov.alerts_fired.length) {
      toast(`⚠ 预警触发：${ov.alerts_fired.map(a => `${a.market} ${fmt(a.current)} ${a.op === "above" ? "≥" : "≤"} ${a.threshold}`).join("；")}`);
    }
  } catch (e) { toast("数据加载失败：" + e.message); }
}

const HORIZON_LABELS = { "1W": "1 周", "2W": "2 周", "4W": "4 周（约 1 个月）", "8W": "8 周（约 2 个月）", "13W": "13 周（约 3 个月）", "26W": "26 周（约 6 个月）" };
function horizonLabel(h) { return HORIZON_LABELS[h] || h; }
const HZ_NAME = { "1W": "1 周", "2W": "2 周", "4W": "4 周", "8W": "8 周", "13W": "13 周", "26W": "26 周" };
const HZ_SUB = { "1W": "5 个交易日", "2W": "10 个交易日", "4W": "约 1 个月", "8W": "约 2 个月", "13W": "约 3 个月", "26W": "约 6 个月" };
const HZ_CLS = { "1W": "w1", "2W": "w2", "4W": "w4", "8W": "w8", "13W": "w13", "26W": "w26" };

function forecastWarning({ degraded, model_backend }) {
  if (!degraded) return "";
  return model_backend === "fallback"
    ? "模型依赖不可用，当前为基础回退模式"
    : "回测方向命中率较基准的提升未超过 2 个百分点，仅供参考";
}

function renderForecastCards(cards, emptyMessage) {
  const el = $("#forecastCards");
  if (!cards || !Object.keys(cards).length) { el.innerHTML = `<div class="loading">${emptyMessage}</div>`; return; }
  el.innerHTML = Object.entries(cards).map(([h, c]) => {
    const dirCls = c.direction.includes("走强") ? "up" : c.direction.includes("走弱") ? "down" : "";
    const badge = c.calibrated ? `置信度 ${c.confidence}%` : `置信度 ${c.confidence}%（隐含）`;
    const pup = c.p_up != null ? `美元走强概率 ${(c.p_up * 100).toFixed(1)}% · ` : "";
    const stance = myStance(c.direction);
    const stanceCls = stance === "有利" ? "good" : stance === "不利" ? "bad" : "";
    const delta = c.prev_end != null ? +(c.end - c.prev_end).toFixed(4) : null;
    const deltaTxt = delta != null
      ? ` · 较上期 <span class="${delta > 0 ? "up" : delta < 0 ? "down" : ""}">${delta >= 0 ? "+" : ""}${delta.toFixed(4)}</span>`
      : "";
    const warning = forecastWarning(c);
    return `<div class="card fc-card ${dirCls === "up" ? "dir-up" : dirCls === "down" ? "dir-down" : ""}">
      <div class="fc-card-head">
        <div class="h">${horizonLabel(h)}</div>
        <span class="conf-badge">${badge}</span>
      </div>
      <div class="dir ${dirCls}">${c.direction}</div>
      <div class="range">${fmt(c.p10_end)} – ${fmt(c.p90_end)}</div>
      <div class="interval">${annotateTerms("MEDIAN")} <b>${fmt(c.end)}</b> · ${annotateTerms("P10–P90")}</div>
      ${c.path_min != null ? `<div class="interval" style="margin-top:3px;color:var(--text-3)" title="期末区间是期末时点的概率范围，非期间最高最低价；期间波动为预测路径上的预计最低~最高">期间预计 ${fmt(c.path_min)} – ${fmt(c.path_max)}</div>` : ""}
      <div class="interval" style="margin-top:3px">${pup}${c.calibrated ? annotateTerms("回测") + "校准" : "未经回测校准"}${deltaTxt}</div>
      <div class="stance ${stanceCls}">我方视角：${stance}</div>
      ${warning ? `<div class="degraded-tag">⚠ ${warning}</div>` : ""}
    </div>`;
  }).join("");
}

function renderDecisionSummary(cards) {
  const el = $("#decisionSummary");
  if (!el) return;
  const c = cards && (cards["4W"] || cards["13W"] || Object.values(cards)[0]);
  if (!c) {
    el.innerHTML = '<div class="loading">暂无可用的决策结论</div>';
    return;
  }
  const stance = myStance(c.direction);
  const horizon = c === cards["13W"] ? "约 3 个月" : c === cards["4W"] ? "约 1 个月" : "当前期限";
  const action = stance === "有利"
    ? (profile === "export" ? "可考虑分批结汇，保留一部分弹性" : "可考虑分批锁定购汇，降低追价风险")
    : stance === "不利"
    ? (profile === "export" ? "建议分批结汇，避免一次押注单点" : "建议优先锁定刚性购汇需求")
    : "多空接近，建议分批操作并设置目标价";
  el.innerHTML = `
    <div class="decision-summary-main">
      <div>
        <div class="decision-kicker">${horizon} · ${profileLabel()}</div>
        <div class="decision-title">${c.direction}</div>
        <div class="decision-copy">对当前业务视角<span class="stance-inline ${stance === "有利" ? "good" : stance === "不利" ? "bad" : ""}">${stance}</span>，${action}。</div>
      </div>
      <div class="decision-metrics">
        <div><b>${fmt(c.end)}</b><span>期末中位数</span></div>
        <div><b>${c.p_up != null ? `${(c.p_up * 100).toFixed(1)}%` : "--"}</b><span>美元走强概率</span></div>
        <button class="decision-cta" id="decisionCta">去操作中心 <span>↗</span></button>
      </div>
    </div>`;
  $("#decisionCta").onclick = () => switchView("tools");
}

function renderPowerBar(f) {
  const s = f.summary;
  $("#powerBar").innerHTML = `
    <div class="bull" style="width:${s.bull_pct}%">${s.bull_pct >= 12 ? "USD+ " + s.bull_pct + "%" : ""}</div>
    <div class="mid" style="width:${s.neutral_pct}%"></div>
    <div class="bear" style="width:${s.bear_pct}%">${s.bear_pct >= 12 ? "CNY+ " + s.bear_pct + "%" : ""}</div>`;
  $("#powerLegend").innerHTML = `
    <span><span class="dot" style="background:var(--up)"></span>利多美元 ${s.bull_pct}%</span>
    <span><span class="dot" style="background:var(--down)"></span>利多人民币 ${s.bear_pct}%</span>
    <span><span class="dot" style="background:#1e293b"></span>中性 ${s.neutral_pct}%</span>`;
  const adv = (f.deep && f.deep.bottom_line)
    ? f.deep.bottom_line
    : s.bull_pct > s.bear_pct + 10
    ? "综合来看美元偏强，持有美元应收款的结汇时点相对有利，购汇需求建议尽早锁定或分批。"
    : s.bear_pct > s.bull_pct + 10
    ? "综合来看人民币偏强，购汇（付汇）成本可能上升，建议提前锁定；结汇可适当等待更优价位。"
    : "多空因素相对均衡，建议采用分批策略（如按 25%/25%/50% 分三批）降低择时风险。";
  $("#powerAdvice").innerHTML = annotateTerms(adv);
}

async function renderOvChart(market = ovMarket) {
  const h = await api(`/history?market=${market}&days=30`);
  if (!h.dates.length) {
    chart("ovChart").setOption({ title: { text: "暂无真实历史行情", left: "center", top: "middle", textStyle: { color: C.dim } } }, true);
    return;
  }
  chart("ovChart").setOption({
    grid: { left: 52, right: 16, top: 16, bottom: 28 },
    xAxis: axis({ type: "category", data: h.dates }),
    yAxis: axis({ type: "value", scale: true }),
    tooltip: { trigger: "axis", backgroundColor: "#16233c", borderColor: C.grid, textStyle: { color: C.text, fontSize: 12 } },
    series: [{ name: marketLabel(market), type: "line", data: h.values, showSymbol: false,
      lineStyle: { width: 2, color: C.primary },
      areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1,
        colorStops: [{ offset: 0, color: "rgba(56,189,248,.30)" }, { offset: 1, color: "rgba(56,189,248,0)" }] } } }],
  }, true);
}

function _countdown(n) {
  if (n == null) return "";
  if (n === 0) return "今天";
  if (n === 1) return "明天";
  if (n < 0) return "已发生";
  return `${n} 天后`;
}
function renderEvents(sel, events) {
  const list = evFilter === "high" ? events.filter((e) => e.importance === "高") : events;
  $(sel).innerHTML = `
    <div class="ev-filter">
      <button class="fbtn ${evFilter === "all" ? "on" : ""}" data-f="all">全部</button>
      <button class="fbtn ${evFilter === "high" ? "on" : ""}" data-f="high">仅高影响</button>
    </div>
    <div class="timeline">${list.map((e) => `
      <div class="tl-item ${e.importance === "高" ? "high" : ""}">
        <div class="date">${e.date}
          <span class="imp ${e.importance === "高" ? "high" : ""}">${e.importance}影响</span>
          <span class="cnt ${e.days_until === 0 ? "today" : ""}">${_countdown(e.days_until)}</span>
        </div>
        <div class="name">${annotateTerms(e.name)}</div>
        <div class="note">${annotateTerms(e.impact)}</div>
        ${e.watch ? `<div class="note" style="margin-top:5px;color:var(--text-3)"><b style="color:var(--primary)">盯盘要点</b>　${annotateTerms(e.watch)}</div>` : ""}
      </div>`).join("")}</div>`;
  $(sel).querySelectorAll("[data-f]").forEach((b) =>
    b.addEventListener("click", () => { evFilter = b.dataset.f; renderEvents(sel, events); }));
}

/* ---------- 新闻（新浪财经爬虫） ---------- */
function newsTone(net) {
  // 方向约定：net>0 利多人民币（USDCNY 下行，绿）；net<0 利空人民币（红）
  if (net > 0.12) return ["偏多人民币", "down"];
  if (net < -0.12) return ["偏空人民币", "up"];
  return ["多空均衡", ""];
}

let newsPage = 1;
let newsPages = 1;

async function loadNews(page) {
  _resetSeen();
  const feed = $("#newsFeed");
  if (!feed) return;
  if (page) newsPage = Number(page) || 1;
  const pager = $("#newsPager");
  if (pager) pager.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  try {
    const d = await api(`/news?page=${newsPage}&page_size=8`);
    const agg = d.aggregate || {};
    const net = Number(agg.net || 0);
    const [toneText, toneCls] = newsTone(net);
    const mood = $("#newsMood");
    mood.className = "news-mood " + toneCls;
    mood.innerHTML = `<span class="term" data-g="净情绪">净情绪<sup class="tmi">i</sup></span> <b>${net >= 0 ? "+" : ""}${net.toFixed(2)}</b> · ${toneText} · 近 ${agg.count || 0} 条（多 ${agg.bull || 0} / 空 ${agg.bear || 0}）`
      + (d.stale ? ' <span class="tag">可能过期</span>' : "");

    newsPage = Number(d.page || 1);
    newsPages = Number(d.pages || 1);
    renderNewsPager(d);

    const items = d.items || [];
    if (!items.length) {
      feed.innerHTML = '<div class="loading" style="padding:16px">近一周暂无新闻，点击右上角「抓取最新」触发抓取</div>';
      return;
    }
    feed.innerHTML = items.map((n) => {
      const s = Number(n.sentiment || 0);
      const tag = s > 0.1 ? ["利多人民币", "down"] : s < -0.1 ? ["利空人民币", "up"] : ["中性", ""];
      const time = String(n.published_at || "").replace("T", " ").slice(5, 16);
      const kws = (n.keywords || []).slice(0, 4)
        .map((k) => `<span class="kw">${escapeHtml(k)}</span>`).join("");
      return `<div class="news-item">
        <div class="news-meta">
          <span class="news-tag ${tag[1]}">${tag[0]}</span>
          <span class="news-cat">${escapeHtml(n.category || "")}</span>
          <span class="news-src">${n.source ? escapeHtml(n.source) : "正文未标注来源"}</span>
          <span class="news-time">${time}</span>
        </div>
        <a class="news-title" href="${escapeHtml(n.url)}" target="_blank" rel="noopener">${escapeHtml(n.title)}</a>
        <div class="news-kw">${kws}</div>
      </div>`;
    }).join("");
  } catch (e) {
    feed.innerHTML = '<div class="loading" style="padding:16px">新闻加载失败：' + escapeHtml(e.message) + '</div>';
    if (pager) pager.innerHTML = "";
  }
}

/* 分页组件：默认每页 8 条，页码窗口最多 5 个，样式与页面按钮保持一致 */
function renderNewsPager(d) {
  const box = $("#newsPager");
  if (!box) return;
  const total = Number(d.total || 0);
  const pages = Math.max(1, Number(d.pages || 1));
  const cur = Math.max(1, Math.min(Number(d.page || 1), pages));
  if (pages <= 1) {
    box.innerHTML = `<span class="pg-info">近一周共 ${total} 条</span>`;
    box.classList.toggle("empty", total === 0);
    return;
  }
  box.classList.remove("empty");
  const start = Math.max(1, Math.min(cur - 2, pages - 4));
  const end = Math.min(pages, start + 4);
  let nums = "";
  for (let i = start; i <= end; i++) {
    nums += `<button class="pg-btn${i === cur ? " on" : ""}" data-p="${i}">${i}</button>`;
  }
  box.innerHTML = `
    <span class="pg-info">近一周共 ${total} 条 · 第 ${cur}/${pages} 页</span>
    <div class="pg-btns">
      <button class="pg-btn" data-p="${cur - 1}"${cur <= 1 ? " disabled" : ""}>‹ 上一页</button>
      ${nums}
      <button class="pg-btn" data-p="${cur + 1}"${cur >= pages ? " disabled" : ""}>下一页 ›</button>
    </div>`;
}

/* ---------- 预测详情 ---------- */
let forecastHistoryDays = 30;
let forecastData = null;
let forecastRequest = 0;

async function loadForecast() {
  _resetSeen();
  const request = ++forecastRequest;
  const market = $("#fcMarket").value, horizon = $("#fcHorizon").value;
  forecastData = null;
  $("#modelDetail").innerHTML = '<div class="loading">正在加载预测与证据…</div>';
  try {
    const d = await api(`/forecast?market=${market}&horizon=${horizon}`);
    if (request !== forecastRequest) return;
    renderFcChart(d);
    renderModelDetail(d);
    forecastData = d;
    const source = sourceLabel(d.source);
    $("#forecastSourceNote").textContent = `数据来源状态：${source} · 模型后端：${d.model_backend === "fallback" ? "基础回退模式" : "ARIMA + Holt"}。预测区间仅用于辅助判断。`;
  } catch (e) {
    if (request !== forecastRequest) return;
    charts.fcChart?.clear();
    $("#fcHistoryChange").dataset.direction = "";
    ["#fcHistoryChange", "#fcMedianEnd", "#fcRangeEnd"].forEach((id) => { $(id).textContent = "—"; });
    $("#forecastSourceNote").textContent = "";
    $("#modelDetail").innerHTML = `<div class="error-state">预测加载失败：${escapeHtml(e.message)}<button class="btn secondary" id="forecastRetry">重试</button></div>`;
    $("#forecastRetry").onclick = () => loadForecast();
  }

  let factorsLoaded = false;
  try {
    const f = await api("/factors");
    if (request !== forecastRequest) return;
    renderFactorBalance(f);
    factorsLoaded = true;
    renderDeepDive(f);
    renderFactorList(f);
    const calendar = await api("/calendar");
    if (request !== forecastRequest) return;
    renderEvents("#fcEvents", calendar.events.slice(0, 12));
    await renderSpreadChart();
  } catch (e) {
    if (request !== forecastRequest) return;
    if (!factorsLoaded) renderFactorBalance({ factors: [] });
    toast("预测详情的补充数据加载失败：" + e.message);
  }
}

function renderFcChart(d) {
  const historyDates = d.history.dates.slice(-forecastHistoryDays);
  const history = d.history.values.slice(-forecastHistoryDays);
  const dates = [...historyDates, ...d.dates];
  const forecastStart = historyDates.at(-1);
  const last = history.at(-1) ?? d.last;
  const baseline = d.rw?.last ?? d.last;
  const rates = [last, baseline, ...history, ...d.median, ...d.p10, ...d.p90];
  const min = Math.min(...rates), max = Math.max(...rates);
  const targetStep = Math.max((max - min) / 5, 0.001);
  const magnitude = 10 ** Math.floor(Math.log10(targetStep));
  const step = [1, 2, 5, 10].find((value) => value * magnitude >= targetStep) * magnitude;
  const axisMin = Math.floor(min / step - 0.25) * step;
  const axisMax = Math.ceil(max / step + 0.25) * step;
  const padding = new Array(Math.max(0, historyDates.length - 1)).fill(null);
  const bridge = (values, origin = last) => historyDates.length ? [...padding, origin, ...values] : values;
  const bandWidth = (upper, lower) => upper.map((value, i) => value - lower[i]);
  const outerBand = "rgba(56,189,248,.18)";
  const innerBand = "rgba(56,189,248,.38)";
  const band = (data, color) => ({
    type: "line", stack: "band", data, showSymbol: false, silent: true,
    lineStyle: { opacity: 0 }, areaStyle: color ? { color, opacity: 1 } : undefined,
    tooltip: { show: false },
  });

  const historyChange = $("#fcHistoryChange");
  const change = history.length > 1 ? Number(((last / history[0] - 1) * 100).toFixed(2)) : null;
  historyChange.textContent = change == null ? "—" : `${change > 0 ? "+" : ""}${change.toFixed(2)}%`;
  historyChange.dataset.direction = change > 0 ? "up" : change < 0 ? "down" : "";
  $("#fcMedianEnd").textContent = fmt(d.end);
  $("#fcRangeEnd").textContent = `${fmt(d.p10_end)} – ${fmt(d.p90_end)}`;

  const selectedSeries = Object.fromEntries(Array.from(forecastLegendButtons, (button) => [
    button.dataset.series, button.getAttribute("aria-pressed") === "true",
  ]));
  chart("fcChart").setOption({
    backgroundColor: "transparent",
    grid: { left: 56, right: 18, top: 12, bottom: 32 },
    legend: { show: false, data: Object.keys(selectedSeries), selected: selectedSeries },
    tooltip: {
      trigger: "axis", confine: true, backgroundColor: "#16233c", borderColor: C.grid,
      textStyle: { color: C.text, fontSize: 12 },
      formatter: (points) => {
        const i = points[0]?.dataIndex;
        if (i == null) return "";
        const date = escapeHtml(dates[i]);
        const forecastIndex = i - historyDates.length;
        if (forecastIndex < 0) return `${date}<br>历史汇率 <b>${fmt(history[i])}</b>`;
        return [
          `${date} · 预测`,
          `预测中位 <b>${fmt(d.median[forecastIndex])}</b>`,
          `80% 区间 <b>${fmt(d.p10[forecastIndex])} – ${fmt(d.p90[forecastIndex])}</b>`,
          `50% 区间 <b>${fmt(d.p25[forecastIndex])} – ${fmt(d.p75[forecastIndex])}</b>`,
          `基准（持平） ${fmt(baseline)}`,
        ].join("<br>");
      },
    },
    xAxis: axis({ type: "category", data: dates, boundaryGap: false,
      axisLabel: { color: "#9db0c7", fontSize: 11, hideOverlap: true, formatter: (date) => date.slice(5) } }),
    yAxis: axis({ type: "value", min: axisMin, max: axisMax, interval: step,
      axisLabel: { color: "#9db0c7", fontSize: 11, formatter: (value) => value.toFixed(3) } }),
    series: [
      {
        ...band(bridge(d.p10)),
        markArea: forecastStart && d.dates.length ? {
          silent: true, itemStyle: { color: "rgba(56,189,248,.05)" },
          data: [[{ xAxis: forecastStart }, { xAxis: dates.at(-1) }]],
        } : undefined,
        markLine: forecastStart && d.dates.length ? {
          silent: true, symbol: "none", label: { show: false },
          lineStyle: { color: "rgba(56,189,248,.46)", type: "dashed" },
          data: [{ xAxis: forecastStart }],
        } : undefined,
      },
      band(bridge(bandWidth(d.p25, d.p10), 0), outerBand),
      band(bridge(bandWidth(d.p75, d.p25), 0), innerBand),
      band(bridge(bandWidth(d.p90, d.p75), 0), outerBand),
      {
        name: "历史", type: "line", data: [...history, ...new Array(d.dates.length).fill(null)],
        showSymbol: false, lineStyle: { width: 2, color: C.text }, itemStyle: { color: C.text }, z: 5,
        markPoint: forecastStart ? {
          silent: true, symbol: "circle", symbolSize: 6, label: { show: false },
          itemStyle: { color: C.text }, data: [{ coord: [forecastStart, last] }],
        } : undefined,
      },
      {
        name: "预测中位", type: "line", data: bridge(d.median), showSymbol: false,
        lineStyle: { width: 2, color: C.primary, type: "dashed" }, itemStyle: { color: C.primary }, z: 6,
      },
      {
        name: "随机游走基准", type: "line", data: bridge(new Array(d.dates.length).fill(baseline), baseline),
        showSymbol: false, lineStyle: { width: 1.4, color: "#9db0c7", type: "dotted" }, z: 4,
      },
    ],
  }, true);
}

function renderModelDetail(d) {
  const stance = myStance(d.direction);
  const warning = forecastWarning(d);
  const rows = [
    ["当前汇率 SPOT", fmt(d.last)],
    [`${horizonLabel(d.horizon)}期末预测中位`, `<b style="color:var(--primary)">${fmt(d.end)}</b>`],
    ["80% 区间 P10–P90", `${fmt(d.p10_end)} – ${fmt(d.p90_end)}`],
    ["50% 区间 P25–P75", `${fmt(d.p25[d.p25.length - 1])} – ${fmt(d.p75[d.p75.length - 1])}`],
    ["期间预计波动", d.path_min != null ? `${fmt(d.path_min)} – ${fmt(d.path_max)}（非期末区间）` : "—"],
    ["方向判断", `<b>${d.direction}</b>`],
    ["我方视角", stance],
    ["美元走强概率", `${(d.p_up * 100).toFixed(1)}%`],
    ["模型后端", d.model_backend === "fallback" ? "基础回退模式" : "ARIMA + Holt"],
    ...(d.prev_end != null ? [["较上期期末预测", `<b>${fmt(d.prev_end)}</b>${d.prev_end !== d.end ? `（Δ ${(d.end - d.prev_end) >= 0 ? "+" : ""}${(d.end - d.prev_end).toFixed(4)}）` : ""}`]] : []),
    ["ARIMA 期末点", fmt(d.models.arima)],
    ["HOLT 期末点", fmt(d.models.holt)],
  ];
  $("#modelDetail").innerHTML = rows.map(([k, v]) =>
    `<div class="kv-row"><span class="k">${annotateTerms(k)}</span><span class="v">${v}</span></div>`).join("")
    + (warning ? `<div class="degraded-tag" style="margin-top:10px">⚠ ${warning}</div>` : "");
}

function renderFactorBalance({ factors }) {
  const body = $("#factorBalanceRows");
  if (!factors.length) {
    body.innerHTML = '<tr><td colspan="3" class="factor-balance-empty">暂无驱动因素数据</td></tr>';
    return;
  }

  const categories = new Map();
  for (const { category, direction, weight } of factors) {
    if (!categories.has(category)) categories.set(category, { usd: 0, cny: 0 });
    const totals = categories.get(category);
    if (direction > 0) totals.usd += weight;
    if (direction < 0) totals.cny += weight;
  }

  const strongest = ({ usd, cny }) => Math.max(usd, cny);
  const rows = [...categories].sort(([, a], [, b]) => strongest(b) - strongest(a));
  const max = strongest(rows[0][1]) || 1;
  const bar = (score) => {
    const width = +(score / max * 100).toFixed(2);
    return `<span class="factor-balance-track" aria-hidden="true"><i class="factor-balance-fill" style="width:${width}%"></i></span>`;
  };
  body.innerHTML = rows.map(([name, { usd, cny }]) => `
    <tr>
      <th scope="row">${escapeHtml(name)}</th>
      <td><div class="factor-balance-value factor-balance-usd${usd === 0 ? " is-zero" : ""}">${fmt(usd, 2)}${bar(usd)}</div></td>
      <td><div class="factor-balance-value factor-balance-cny${cny === 0 ? " is-zero" : ""}">${bar(cny)}${fmt(cny, 2)}</div></td>
    </tr>`).join("");
}

const ARROW = { 1: ["↑", "a1", "利多美元"], "-1": ["↓", "a-1", "利多人民币"], 0: ["｜", "a0", "中性"] };
function renderDeepDive(f) {
  const d = f.deep;
  if (!d) return;
  const scen = d.scenarios && d.scenarios.length ? `
    <div class="dd-block">
      <div class="dd-label">情景推演（基于 26 周（约半年）预测带）</div>
      <table class="scen-table">
        <tr><th>情景</th><th>汇率区间</th><th>触发条件</th><th>财务含义</th></tr>
        ${d.scenarios.map((s) => `
          <tr>
            <td>${annotateTerms(s.name)}<span class="scen-tag">${s.prob}</span></td>
            <td class="rng">${s.range}</td>
            <td>${annotateTerms(s.trigger)}</td>
            <td>${annotateTerms(s.meaning)}</td>
          </tr>`).join("")}
      </table>
    </div>` : "";
  $("#deepDive").innerHTML = `
    <div class="card dd-card">
      <div class="dd-block">
        <div class="dd-label">${annotateTerms("主导逻辑")}</div>
        <div class="dd-text">${annotateTerms(d.dominant_logic)}</div>
      </div>
      <div class="dd-block">
        <div class="dd-label">因素张力 — ${annotateTerms("多空")}冲突点</div>
        <div class="dd-list">${d.tensions.map((t) => `<div class="dd-item">${annotateTerms(t)}</div>`).join("")}</div>
      </div>
      <div class="dd-block">
        <div class="dd-label risk">一致预期风险 — 逆向思考</div>
        <div class="dd-text">${annotateTerms(d.consensus_risk)}</div>
      </div>
      ${scen}
      <div class="dd-block">
        <div class="dd-label warn">分析盲区 — 本研判看不到什么</div>
        <div class="dd-list">${d.blind_spots.map((t) => `<div class="dd-item warn">${annotateTerms(t)}</div>`).join("")}</div>
      </div>
      <div class="dd-block">
        <div class="dd-label">底线判断</div>
        <div class="dd-text" style="color:var(--text)"><b>${annotateTerms(d.bottom_line)}</b></div>
      </div>
    </div>`;
}

function renderFactorList(f) {
  $("#factorList").innerHTML = f.factors.map((x) => {
    const [sym, cls, label] = ARROW[String(x.direction)];
    const row = (k, cls, v) => v ? `<div class="fx-row"><span class="k ${cls}">${k}</span><span class="v">${v}</span></div>` : "";
    const chg = x.change === "up" ? ["▲ 升", "up"] : x.change === "down" ? ["▼ 降", "down"] : x.change === "flat" ? ["◆ 平", ""] : null;
    const ctr = x.contribution != null ? x.contribution : (x.direction * x.weight);
    const ctrCls = ctr > 0 ? "up" : ctr < 0 ? "down" : "";
    return `<div class="card factor-card ${cls.replace("a", "d")}">
      <div class="factor-head">
        <span class="name">${x.name}</span>
        <span class="cat">${x.category}</span>
        <span class="arrow ${cls}">${sym} ${label} · ${x.window}</span>
        ${chg ? `<span class="chg ${chg[1]}" title="数值较上期变化">${chg[0]}</span>` : ""}
      </div>
      <div class="factor-summary">${annotateTerms(x.summary)}</div>
      <div class="factor-detail">${annotateTerms(x.detail)}</div>
      <div class="fx-rows">
        ${row("传导机制", "m", annotateTerms(x.mechanism))}
        ${row("反驳观点", "c", annotateTerms(x.counter))}
        ${row("可推翻条件", "f", annotateTerms(x.falsify))}
        ${row("相互作用", "i", annotateTerms(x.interaction))}
        ${row("对你的含义", "p", annotateTerms(x.implication))}
      </div>
      <div class="weight-bar"><i style="width:${Math.min(x.weight * 100, 100)}%"></i></div>
      <div class="factor-meta">
        <span>W ${x.weight.toFixed(2)}</span>
        <span class="ctr ${ctrCls}" title="规则权重下的净方向贡献（正=利多美元，负=利多人民币）；属结构性排序，非统计因果">贡献 ${ctr > 0 ? "+" : ""}${ctr.toFixed(2)}</span>
        <span>${x.value} (prev ${x.prev})</span>
        <span>${x.source} · ${x.as_of}</span>
      </div>
    </div>`;
  }).join("");
}

async function renderSpreadChart() {
  const a = await api("/history?market=CNH&days=180");
  const b = await api("/history?market=CNY&days=180");
  const map = new Map(b.dates.map((d, i) => [d, b.values[i]]));
  const data = a.dates.map((d, i) => map.has(d) ? +(a.values[i] - map.get(d)).toFixed(4) : null);
  chart("spreadChart").setOption({
    grid: { left: 60, right: 16, top: 16, bottom: 28 },
    xAxis: axis({ type: "category", data: a.dates }),
    yAxis: axis({ type: "value", axisLabel: { color: C.dim, fontSize: 10, formatter: (v) => v.toFixed(3) } }),
    tooltip: { trigger: "axis", backgroundColor: "#16233c", borderColor: C.grid, textStyle: { color: C.text, fontSize: 12 } },
    series: [{ type: "line", data, showSymbol: false,
      lineStyle: { width: 1.6, color: C.violet } }],
  });
}

/* ---------- 回测 ---------- */
let backtestRequest = 0;

function renderBacktestPerspective() {
  const paying = profile === "import";
  $("#btPerspectiveNote").textContent = paying
    ? "付美元（购汇）：期末汇率低于起点时，等待购汇更有利。"
    : "收美元（结汇）：期末汇率高于起点时，等待结汇更有利。";
  $$("#btStatsGrid [data-settle-better]").forEach((el) => {
    const value = paying ? el.dataset.buyBetter : el.dataset.settleBetter;
    el.textContent = value === "" ? "等待更有利 · —" : `等待更有利 · ${value}%`;
  });
  $$("#btTable [data-rate-change]").forEach((el) => {
    const value = el.dataset.rateChange;
    const change = Number(value) * (paying ? -1 : 1);
    el.textContent = value === "" ? "—" : change > 0 ? "有利" : change < 0 ? "不利" : "持平";
  });
}

async function loadBacktest() {
  _resetSeen();
  const request = ++backtestRequest;
  const market = $("#btMarket").value;
  const box = $("#btStats");
  box.textContent = `正在读取${marketLabel(market)}的周度滚动回测…`;
  box.style.display = "";
  $("#btStatsGrid").style.display = "none";
  $("#btTable").textContent = "";
  charts.btChart?.clear();
  try {
    const bt = await api(`/backtest?market=${market}`);
    if (request !== backtestRequest) return;
    if (bt.error) {
      box.textContent = bt.error;
      box.style.display = "";
      $("#btStatsGrid").style.display = "none";
      return;
    }
    const s = bt.stats || {};
    $("#btStatsGrid").innerHTML = [
      `<div class="bt-head">
        <span>预测周期</span>
        <span>${annotateTerms("方向命中率")}</span>
        <span>朴素基线命中率</span>
        <span>区间覆盖率</span>
        <span>模型 ${annotateTerms("MAE")}</span>
        <span>随机游走 ${annotateTerms("MAE")}</span>
        <span>${annotateTerms("MAPE")}</span>
        <span>${annotateTerms("RMSE")}</span>
      </div>`,
      ...Object.entries(s).map(([h, m]) => `
      <div class="bt-row ${HZ_CLS[h] || ""}">
        <div class="bt-hz">
          <div class="hz-name">${HZ_NAME[h] || h}</div>
          <div class="hz-sub">${HZ_SUB[h] || ""} · ${m.n} 次样本</div>
        </div>
        <div class="bt-hit">
          <div class="hit-num">${m.direction_hit_rate}%</div>
          <div class="hit-bar"><i style="width:${m.direction_hit_rate}%"></i></div>
          <div class="bt-note" data-settle-better="${m.settle_better_pct ?? ""}" data-buy-better="${m.buy_better_pct ?? ""}"></div>
        </div>
        <div class="bt-base">${m.naive_hit_rate != null ? m.naive_hit_rate + "%" : "—"}</div>
        <div class="bt-metric cov ${m.coverage_pct != null && (m.coverage_pct < 60 || m.coverage_pct > 95) ? "warn" : ""}">${m.coverage_pct != null ? m.coverage_pct + "%" : "—"}</div>
        <div class="bt-metric">${m.mae}</div>
        <div class="bt-metric rw">${m.rw_mae}</div>
        <div class="bt-metric">${m.mape_pct}%</div>
        <div class="bt-metric">${m.rmse}</div>
      </div>`),
      `<div class="bt-note">「等待更有利」以全部回测样本为分母，汇率持平不计为有利，计算未纳入点差和手续费。「朴素基线」沿用前 20 个交易日的涨跌方向。「随机游走」以起点汇率作为预测值。区间覆盖率目标为 80%。</div>`,
    ].join("");

    const detail = (bt.detail && bt.detail["4W"]) || [];
    // 明细表倒序展示（最新锚点在最前），图表仍按时间正序左→右
    const tableDetail = [...detail].reverse();
    if (detail.length) {
      chart("btChart").setOption({
        grid: { left: 56, right: 20, top: 20, bottom: 50 },
        tooltip: { trigger: "axis", backgroundColor: "#16233c", borderColor: C.grid, textStyle: { color: C.text, fontSize: 12 } },
        legend: { bottom: 0, textStyle: { color: C.dim } },
        xAxis: axis({ type: "category", data: detail.map((r) => r.actual_date) }),
        yAxis: axis({ type: "value", scale: true }),
        series: [
          { name: "预测中位", type: "line", data: detail.map((r) => r.predicted),
            lineStyle: { type: "dashed", color: C.primary, width: 2 } },
          { name: "实际值", type: "line", data: detail.map((r) => r.actual),
            lineStyle: { color: C.text, width: 2 } },
        ],
      });
      const LIMIT = 20;
      $("#btTable").innerHTML = `<table id="btDetailTable" class="bt-collapsed" style="width:100%;border-collapse:collapse;font-size:12.5px;font-family:var(--mono)">
        <tr style="color:var(--text-3);text-align:left">
          <th style="padding:9px 6px">锚点日</th><th>预测日</th><th>预测值</th><th>实际值</th><th>误差</th><th>${annotateTerms("方向命中率")}</th><th>等待换汇</th></tr>
        ${tableDetail.map((r, i) => `<tr class="${i >= LIMIT ? "bt-extra" : ""}" style="border-top:1px solid var(--border)">
          <td style="padding:9px 6px">${r.anchor}</td><td>${r.actual_date}</td>
          <td>${r.predicted}</td><td>${r.actual}</td><td>${r.abs_err}</td>
          <td>${r.direction_hit ? "✅" : "❌"}</td><td data-rate-change="${r.rate_change ?? ""}"></td></tr>`).join("")}
      </table>
      ${tableDetail.length > LIMIT ? `<div style="text-align:center;padding:10px 0 2px">
        <button class="bt-toggle" id="btToggleBtn">展开全部（共 ${tableDetail.length} 行）▾</button></div>` : ""}`;
      const tg = $("#btToggleBtn");
      if (tg) tg.onclick = () => {
        const collapsed = $("#btDetailTable").classList.toggle("bt-collapsed");
        tg.textContent = collapsed ? `展开全部（共 ${tableDetail.length} 行）▾` : "收起 ▴";
      };
    }
    renderBacktestPerspective();
    box.style.display = "none";
    $("#btStatsGrid").style.display = "";
  } catch (e) {
    if (request === backtestRequest) box.textContent = "回测失败：" + e.message;
  }
}

/* ---------- 工具箱 ---------- */
async function loadTools() {
  _resetSeen();
  await Promise.allSettled([loadAlerts(), loadReport()]);
}

async function runSimulate() {
  _resetSeen();
  const amount = +$("#simAmount").value;
  const market = $("#simMarket").value;
  const action = $("#simAction").value;
  const horizon = $("#simHorizon").value;
  const budget = parseFloat($("#simBudget").value) || null;
  $("#simBtn").disabled = true;
  try {
    const qs = `/simulate?amount=${amount}&market=${market}&action=${action}&horizon=${horizon}` + (budget ? `&budget=${budget}` : "");
    const r = await api(qs);
    const isSettle = action === "settle";
    const stance = myStance(r.direction || "");
    const stanceCls = stance === "有利" ? "good" : stance === "不利" ? "bad" : "";
    const budgetCard = r.diff_vs_budget != null ? `
      <div class="grid cols-2" style="margin-top:12px">
        <div class="card stat"><div class="v">${fmt(r.budget_rate)}</div><div class="k">预算汇率</div></div>
        <div class="card stat"><div class="v ${r.diff_vs_budget >= 0 ? "up" : "down"}">¥${r.diff_vs_budget >= 0 ? "+" : ""}${r.diff_vs_budget.toLocaleString()}</div>
          <div class="k">相对预算差额（预测期末 vs 预算汇率）</div></div>
      </div>` : "";
    $("#simResult").innerHTML = `
      <div class="stance-line ${stanceCls}">当前业务视角（${profile === "export" ? "收美元·出口" : "付美元·进口"}）：预测方向对我方<b>${stance}</b></div>
      <div class="grid cols-4" style="margin-top:10px">
        <div class="card stat"><div class="v">${fmt(r.current)}</div><div class="k">当前汇率</div></div>
        <div class="card stat"><div class="v">${fmt(r.end_median)}</div><div class="k">${horizonLabel(horizon)}期末预测${annotateTerms("中位数")}</div></div>
        <div class="card stat"><div class="v" style="font-size:19px">${fmt(r.p10_end)}–${fmt(r.p90_end)}</div><div class="k">80% ${annotateTerms("置信区间")}</div></div>
        <div class="card stat"><div class="v">${r.prob_better_than_now}%</div><div class="k">优于当前汇率概率</div></div>
      </div>
      <div class="grid cols-3" style="margin-top:12px">
        <div class="card stat"><div class="v">¥${r.now_value.toLocaleString()}</div><div class="k">立即${isSettle ? "结汇" : "购汇"}金额</div></div>
        <div class="card stat"><div class="v">¥${r.expected_value.toLocaleString()}</div><div class="k">预测期末${isSettle ? "预期结汇" : "预期支出"}</div></div>
        <div class="card stat"><div class="v" style="font-size:19px">¥${r.best_case.toLocaleString()}<br><span style="font-size:12px;color:var(--text-3)">~¥${r.worst_case.toLocaleString()}</span></div><div class="k">最好 / 最坏情形</div></div>
      </div>
      ${budgetCard}
      <div class="report-card" style="margin-top:12px"><b style="color:var(--primary)">💡 操作建议</b>　${annotateTerms(r.advice)}</div>`;
  } catch (e) { toast("模拟失败：" + e.message); }
  $("#simBtn").disabled = false;
}

async function loadAlerts() {
  try {
    const { alerts } = await api("/alerts");
    $("#alertList").innerHTML = alerts.length ? alerts.map((a) => `
      <div class="alert-item">
        <div class="info">
          <div class="cond">${a.market} ${a.op === "above" ? "≥" : "≤"} ${a.threshold} <span class="tag">${escapeHtml(a.note || "无备注")}</span></div>
          <div class="meta">${a.triggered_at ? `<span class="tag fired">已于 ${a.triggered_at} 触达</span>` : "● 监控中"}</div>
        </div>
        <button class="btn danger" data-del="${a.id}">删除</button>
      </div>`).join("")
      : '<div class="loading" style="padding:16px">暂无预警，添加一个目标汇率吧</div>';
    $$("#alertList [data-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          await api("/alerts/" + b.dataset.del, { method: "DELETE" });
          await loadAlerts();
        } catch (e) { toast("删除预警失败：" + e.message); }
      }));
  } catch (e) {
    $("#alertList").innerHTML = `<div class="error-state">预警加载失败：${escapeHtml(e.message)}<button class="btn secondary" id="alertRetry">重试</button></div>`;
    $("#alertRetry").onclick = () => loadAlerts();
  }
}

async function loadReport() {
  try {
    const market = $("#reportMarket")?.value || "CNY";
    const r = await api(`/report?market=${market}`);
    $("#reportContent").textContent = r.content;
  } catch (e) { $("#reportContent").textContent = "报告生成失败：" + e.message; }
}

/* ---------- 事件绑定 ---------- */
$("#ovMarket").addEventListener("change", async (e) => {
  ovMarket = e.target.value;
  _resetSeen();
  try {
    const ov = await api("/overview");
    updateDataContext(ov);
    $("#overviewForecastTitle").textContent = `先看结论 · ${marketLabel(ovMarket)}`;
    $("#overviewChartTitle").textContent = `近 30 天 ${marketLabel(ovMarket)} 走势`;
    renderForecastCards(ov.forecast_cards[ovMarket],
      ovMarket === "CNH" ? "真实离岸历史数据不足，暂无预测" : "暂无预测");
    renderDecisionSummary(ov.forecast_cards[ovMarket]);
    await renderOvChart(ovMarket);
  } catch (err) { toast("切换市场失败：" + err.message); }
});
["#fcMarket", "#fcHorizon"].forEach((s) =>
  $(s).addEventListener("change", () => loadForecast()));
const forecastRangeButtons = $$("#fcHistoryRange button");
forecastRangeButtons.forEach((button) => button.addEventListener("click", () => {
  const days = Number(button.dataset.days);
  if (days === forecastHistoryDays) return;
  forecastHistoryDays = days;
  forecastRangeButtons.forEach((b) => b.setAttribute("aria-pressed", b === button));
  if (forecastData) renderFcChart(forecastData);
}));
const forecastLegendButtons = $$("#fcChartLegend button");
forecastLegendButtons.forEach((button) => button.addEventListener("click", () => {
  const selected = button.getAttribute("aria-pressed") === "true";
  button.setAttribute("aria-pressed", !selected);
  charts.fcChart?.dispatchAction({ type: selected ? "legendUnSelect" : "legendSelect", name: button.dataset.series });
}));
$("#reportMarket").addEventListener("change", () => loadReport());
$("#simBtn").addEventListener("click", runSimulate);
$("#alAdd").addEventListener("click", async () => {
  const t = +$("#alThreshold").value;
  if (!t) return toast("请输入目标汇率");
  try {
    await api(`/alerts?market=${$("#alMarket").value}&op=${$("#alOp").value}&threshold=${t}&note=${encodeURIComponent($("#alNote").value)}`, { method: "POST" });
    $("#alThreshold").value = ""; $("#alNote").value = "";
    toast("预警已添加");
    loadAlerts();
  } catch (e) { toast("添加预警失败：" + e.message); }
});
$("#reportRefresh").addEventListener("click", async (e) => {
  e.target.disabled = true;
  try {
    const market = $("#reportMarket").value;
    const r = await api(`/report/refresh?market=${market}`, { method: "POST" });
    $("#reportContent").textContent = r.content;
    toast("报告已重新生成");
  } catch (err) { toast(err.message); }
  e.target.disabled = false;
});
$("#refreshBtn").addEventListener("click", async (e) => {
  e.target.disabled = true; e.target.textContent = "⟳ 刷新中…";
  try {
    const r = await api("/refresh", { method: "POST" });
    const detail = Object.entries(r.sources || {}).map(([m, v]) => `${m}：${sourceLabel(v)}`).join(" · ");
    const degraded = Object.values(r.sources || {}).some((v) =>
      ["demo-seed", "db-cache", "sina-spot", "unavailable"].includes(v));
    toast((r.refreshing ? "已触发后台刷新（预测重算中）：" : (degraded ? "⚠ 数据已刷新（部分数据源降级）：" : "数据已刷新：")) + detail);
    if (r.refreshing) {
      // 后台重算约需一分钟，完成后再拉一次展示最新预测
      setTimeout(() => { loadOverview(); if ($("#view-forecast").classList.contains("active")) loadForecast(); }, 60000);
    } else {
      loadOverview();
      if ($("#view-forecast").classList.contains("active")) loadForecast();
    }
  } catch (err) { toast(err.message); }
  e.target.disabled = false; e.target.textContent = "⟳ 刷新";
});

$("#newsRefreshBtn").addEventListener("click", async (e) => {
  e.target.disabled = true; e.target.textContent = "⟳ 抓取中…";
  try {
    const r = await api("/news/refresh", { method: "POST" });
    toast(r.already_running ? "新闻抓取进行中…" : "已触发新闻抓取，数秒后自动刷新");
    setTimeout(() => loadNews(1), 8000);   // 抓取完成后回到第 1 页
  } catch (err) { toast("触发失败：" + err.message); }
  e.target.disabled = false; e.target.textContent = "⟳ 抓取最新";
});

$("#newsPager").addEventListener("click", (e) => {
  const b = e.target.closest(".pg-btn");
  if (!b || b.disabled) return;
  const p = Number(b.dataset.p);
  if (!p || p === newsPage || p < 1 || p > newsPages) return;
  loadNews(p);
});

/* ---------- 预警分钟级轮询 ---------- */
setInterval(async () => {
  try {
    const { fired } = await api("/alerts/check");
    if (fired && fired.length) {
      fired.forEach((a) =>
        toast(`🔔 预警触发：${a.market} 现价 ${fmt(a.current)} 已${a.op === "above" ? "高于" : "低于"} ${a.threshold}`));
      loadAlerts();
    }
  } catch (e) { /* 静默失败 */ }
}, 60_000);

/* ---------- Service Worker (PWA) ---------- */
if (!isFilePreview && "serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
}

/* ---------- 初始化 ---------- */
(async function init() {
  // 术语表 + 免责声明术语标注
  renderGlossary();
  const disc = $("#disclaimer");
  if (disc) disc.innerHTML = annotateTerms(disc.textContent);

  // 业务视角切换（收/付美元）
  const pbtn = $("#profileBtn");
  const refreshProfileBtn = () => {
    pbtn.textContent = "视角：" + (profile === "export" ? "收美元" : "付美元");
    updateProfileContext();
    $("#btProfile").value = profile;
    renderBacktestPerspective();
  };
  refreshProfileBtn();
  const setProfile = (value) => {
    profile = value;
    localStorage.setItem("fx_profile", profile);
    refreshProfileBtn();
    if (isFilePreview) return;
    loadOverview();
    if ($("#view-forecast").classList.contains("active")) loadForecast();
  };
  pbtn.addEventListener("click", () => setProfile(profile === "export" ? "import" : "export"));
  $("#btProfile").addEventListener("change", (e) => setProfile(e.target.value));
  $("#btMarket").addEventListener("change", () => {
    if (isFilePreview) return;
    updateDataContext();
    loadBacktest();
  });

  if (isFilePreview) {
    $("#filePreviewBanner").style.display = "block";
    $("#contextFreshness").textContent = "文件预览";
    $("#heroStatus span:last-child").textContent = "文件预览";
    return;
  }

  await loadOverview();
  loadNews();
  loadForecast();
  loadTools();
})();
