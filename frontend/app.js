const $ = (id) => document.getElementById(id);
const state = { running: true, fixed_balance: null, risk_percent: null, first: true };

const TYPE_LABELS = {
  regular_bullish: "Regular Bullish",
  regular_bearish: "Regular Bearish",
  hidden_bullish: "Hidden Bullish",
  hidden_bearish: "Hidden Bearish",
};

const MODE_LABELS = {
  paper: "تداول ورقي",
  demo: "تنفيذ تجريبي على Deriv",
  live: "تداول حقيقي",
};

const STATUS_LABELS = {
  executed: "منفذة",
  rejected: "مرفوضة",
  detected: "مكتشفة",
  open: "مفتوحة",
  closed: "مغلقة",
};

function money(value) {
  const n = Number(value || 0);
  const sign = n > 0 ? "+" : "";
  return `${sign}$${n.toFixed(2)}`;
}

function num(value, digits = 4) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  return Number(value).toFixed(digits);
}

function clock(ts) {
  if (!ts) return "—";
  const d = new Date(Number(ts) * 1000);
  return d.toLocaleTimeString("en-GB", { hour12: false });
}

function esc(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function dirTag(direction) {
  return direction === "bullish"
    ? '<span class="tag buy">شراء</span>'
    : '<span class="tag sell">بيع</span>';
}

function pnlClass(value) {
  const n = Number(value || 0);
  if (n > 0) return "good";
  if (n < 0) return "bad";
  return "muted";
}

function renderCapital(capital) {
  const cards = [
    { label: "رأس المال الثابت", value: `$${num(capital.fixed_balance, 2)}`, cls: "accent" },
    { label: "حد المخاطرة للصفقة", value: `$${num(capital.risk_limit, 2)}`, cls: "accent" },
    { label: "الرصيد الحالي", value: `$${num(capital.balance, 2)}`, cls: "" },
    { label: "Equity", value: `$${num(capital.equity, 2)}`, cls: pnlClass(capital.equity - capital.balance) },
    { label: "صفقات مفتوحة", value: num(capital.open_positions, 0), cls: "" },
    { label: "المخاطرة المفتوحة", value: `$${num(capital.open_risk, 2)}`, cls: "accent" },
    { label: "الربح المحقق", value: money(capital.realized), cls: pnlClass(capital.realized) },
    { label: "صفقات مغلقة / رابحة", value: `${num(capital.closed, 0)} / ${num(capital.wins, 0)}`, cls: "" },
  ];
  $("capital-grid").innerHTML = cards.map((c) => `
    <div class="stat">
      <div class="label">${c.label}</div>
      <div class="value ${c.cls}">${c.value}</div>
    </div>`).join("");
}

function renderStatus(system) {
  const items = [
    ["الأصول المكتشفة", system.assets_discovered],
    ["الأصول النشطة", system.assets_active],
    ["محيدة بسبب السبريد", system.assets_quarantined],
    ["غير مؤهلة", system.assets_ineligible],
    ["معدل التحديث", `${system.tick_rate}/s`],
    ["آخر دورة فحص", system.last_scan ? clock(system.last_scan) : "—"],
    ["مدة التشغيل", `${Math.floor(system.uptime / 60)}د`],
  ];
  $("status-strip").innerHTML = items.map(([label, value]) =>
    `<span class="item">${label}<b>${esc(value)}</b></span>`).join("");
  $("error-note").textContent = system.last_error ? `خطأ: ${system.last_error}` : "";
}

function renderPositions(positions) {
  const body = document.querySelector("#positions-table tbody");
  $("positions-hint").textContent = positions.length
    ? `${positions.length} صفقة قيد الإدارة المستقلة`
    : "لا توجد صفقات مفتوحة";
  if (!positions.length) {
    body.innerHTML = '<tr><td colspan="13" class="empty">لا توجد صفقات مفتوحة — المحرك ينتظر إشارة مؤكدة</td></tr>';
    return;
  }
  body.innerHTML = positions.map((p) => `
    <tr>
      <td><b>${esc(p.symbol)}</b></td>
      <td>${dirTag(p.direction)}</td>
      <td class="num">${num(p.entry, 5)}</td>
      <td class="num">${num(p.lot, 2)}</td>
      <td class="num">$${num(p.risk, 2)}</td>
      <td class="num">${num(p.sl, 5)}</td>
      <td class="num">${num(p.tp, 5)}</td>
      <td class="num">${num(p.price, 5)}</td>
      <td class="num ${pnlClass(p.pnl)}">${money(p.pnl)}</td>
      <td class="num ${pnlClass(p.r)}">${num(p.r, 2)}R</td>
      <td>${p.secured ? '<span class="tag buy">مؤمّنة</span>' : '<span class="tag muted">مفتوحة</span>'}
          ${p.trailing ? '<span class="tag htf">تريلينج</span>' : ""}</td>
      <td><span class="tag htf">${esc(p.htf)}</span></td>
      <td><button class="btn tiny danger" data-close="${p.trade_id}">إغلاق</button></td>
    </tr>`).join("");

  body.querySelectorAll("[data-close]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      await fetch(`/api/trades/${btn.dataset.close}/close`, { method: "POST" });
      refresh();
    });
  });
}

function renderSignals(signals) {
  const body = document.querySelector("#signals-table tbody");
  if (!signals.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty">لم تُكتشف إشارات بعد — يتم فحص كل إغلاق شمعة M1</td></tr>';
    return;
  }
  body.innerHTML = signals.map((s) => `
    <tr>
      <td class="num">${clock(s.created_at)}</td>
      <td><b>${esc(s.symbol)}</b></td>
      <td>${dirTag(s.direction)}</td>
      <td>${esc(TYPE_LABELS[s.divergence_type] || s.divergence_type)}</td>
      <td class="num">${num(s.rsi_cur, 2)}</td>
      <td class="num">${num(s.rsi_ref, 2)}</td>
      <td><span class="tag htf">${esc(s.htf)}</span></td>
      <td class="num">1:${num(s.target_r, 0)}</td>
      <td><span class="tag ${esc(s.status)}">${esc(STATUS_LABELS[s.status] || s.status)}</span></td>
      <td class="muted">${esc(s.reason || "")}</td>
    </tr>`).join("");
}

function renderAssets(assets) {
  const body = document.querySelector("#assets-table tbody");
  const active = assets.filter((a) => !a.quarantined && a.eligible).length;
  $("assets-hint").textContent = `${active} أصل مؤهل من ${assets.length}`;
  if (!assets.length) {
    body.innerHTML = '<tr><td colspan="5" class="empty">جاري اكتشاف الأصول…</td></tr>';
    return;
  }
  body.innerHTML = assets.map((a) => `
    <tr>
      <td><b>${esc(a.symbol)}</b></td>
      <td class="muted">${esc(a.name)}</td>
      <td class="num">${num(a.price, 5)}</td>
      <td class="num">${a.spread_bps === null ? "—" : num(a.spread_bps, 1)}</td>
      <td>${a.quarantined
        ? '<span class="tag rejected">محيد</span>'
        : a.eligible ? '<span class="tag executed">نشط</span>' : '<span class="tag muted">غير مؤهل</span>'}</td>
    </tr>`).join("");
}

function renderHistory(trades) {
  const body = document.querySelector("#history-table tbody");
  const closed = trades.filter((t) => t.status === "closed");
  $("history-hint").textContent = `${closed.length} صفقة مغلقة`;
  if (!closed.length) {
    body.innerHTML = '<tr><td colspan="7" class="empty">لا توجد صفقات مغلقة بعد</td></tr>';
    return;
  }
  body.innerHTML = closed.map((t) => `
    <tr>
      <td><b>${esc(t.symbol)}</b></td>
      <td>${dirTag(t.direction)}</td>
      <td class="num">${num(t.entry_price, 5)}</td>
      <td class="num">${num(t.exit_price, 5)}</td>
      <td class="num ${pnlClass(t.pnl)}">${money(t.pnl)}</td>
      <td>${t.close_reason === "tp" ? '<span class="tag buy">TP</span>'
        : t.close_reason === "sl" ? '<span class="tag sell">SL</span>'
        : `<span class="tag muted">${esc(t.close_reason || "—")}</span>`}</td>
      <td><span class="tag htf">${esc(t.htf || "none")}</span></td>
    </tr>`).join("");
}

function renderHeader(system) {
  const sourceChip = $("source-chip");
  const isLive = system.source === "deriv";
  sourceChip.className = `chip ${isLive ? "live" : "sim"}`;
  sourceChip.querySelector("span").textContent = isLive ? "بيانات Deriv الحية" : "بيانات محاكاة";
  const connChip = $("conn-chip");
  connChip.className = `chip ${system.connected ? "live" : "off"}`;
  connChip.querySelector("span").textContent = system.connected ? "متصل" : "غير متصل";
  const btn = $("engine-btn");
  state.running = system.running;
  btn.textContent = system.running ? "إيقاف المحرك" : "تشغيل المحرك";
  btn.className = `btn ${system.running ? "danger" : "primary"}`;
}

function renderSettings(capital) {
  if (state.first) {
    $("balance-input").value = capital.fixed_balance;
    $("risk-input").value = capital.risk_percent;
    state.first = false;
  }
}

function renderExecution(execution) {
  const hint = $("exec-hint");
  if (!execution) {
    hint.textContent = "—";
    return;
  }
  const mode = MODE_LABELS[execution.mode] || execution.mode;
  hint.textContent = execution.ready
    ? `التنفيذ: ${mode} · حساب ${execution.account}`
    : `التنفيذ: ورقي (${mode}) — بيانات Deriv غير مكتملة`;
}

function render(data) {
  renderHeader(data.system);
  renderCapital(data.capital);
  renderStatus(data.system);
  renderPositions(data.positions);
  renderSignals(data.signals);
  renderAssets(data.assets);
  renderHistory(data.trades);
  renderSettings(data.capital);
  renderExecution(data.execution);
  $("footer-note").textContent =
    `MK47 · ${MODE_LABELS[data.system.mode] || "تداول ورقي"} · آخر تحديث ${clock(data.server_time)}`;
}

async function refresh() {
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    render(await response.json());
  } catch (error) {
    $("error-note").textContent = `تعذر تحديث البيانات: ${error.message}`;
  }
}

$("engine-btn").addEventListener("click", async () => {
  await fetch("/api/engine", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ running: !state.running }),
  });
  refresh();
});

$("settings-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const response = await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      fixed_balance: Number($("balance-input").value),
      risk_percent: Number($("risk-input").value),
    }),
  });
  const note = $("save-note");
  if (response.ok) {
    note.textContent = "تم الحفظ — حد المخاطرة محدّث";
    setTimeout(() => { note.textContent = ""; }, 2500);
  } else {
    note.textContent = "قيمة غير صالحة";
    note.style.color = "var(--bad)";
  }
  refresh();
});

$("exec-test-btn").addEventListener("click", async () => {
  const btn = $("exec-test-btn");
  const note = $("exec-note");
  btn.disabled = true;
  note.style.color = "";
  note.textContent = "جارٍ إرسال أمر تجريبي…";
  try {
    const response = await fetch("/api/execution/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: "R_100", direction: "bullish", stake: 2 }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.detail || `HTTP ${response.status}`);
    const contract = payload.transaction?.contract_id || "—";
    note.textContent = `تم قبول الأمر · عقد ${contract}`;
  } catch (error) {
    note.style.color = "var(--bad)";
    note.textContent = `فشل التنفيذ: ${error.message}`;
  } finally {
    btn.disabled = false;
    refresh();
  }
});

refresh();
setInterval(refresh, 1500);
