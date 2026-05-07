"use strict";

// ── State ──────────────────────────────────────────────────────────────────────
const state = {
  prices: {},
  signals: [],
  filter: "all",
  ws: null,
  wsRetries: 0,
};

const ASSET_EMOJI = {
  BTC:"₿", ETH:"⟠", SOL:"◎", BNB:"🔶", XRP:"✕",
  VUAA:"📊", VWCE:"🌍", GOOGL:"🔍", MSFT:"🪟",
  NVDA:"🎮", AAPL:"🍎", META:"👤", EMBC:"🌐",
};

// ── Tabs ───────────────────────────────────────────────────────────────────────
document.querySelectorAll(".tab-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    const tab = btn.dataset.tab;
    document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab-pane").forEach(p => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab${tab}`).classList.add("active");
    if (tab === "Performance") loadPerformance();
  });
});

// ── Filter bar ─────────────────────────────────────────────────────────────────
document.querySelectorAll(".filter-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".filter-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    state.filter = btn.dataset.filter;
    renderSignals();
  });
});

// ── WebSocket ──────────────────────────────────────────────────────────────────
function connectWS() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  state.ws = ws;

  ws.onopen = () => {
    state.wsRetries = 0;
    setStatus("live", "Live");
  };

  ws.onmessage = (evt) => {
    try {
      const msg = JSON.parse(evt.data);
      if (msg.type === "prices") {
        state.prices = msg.data;
        // Update prices on visible signal cards without full re-render
        updatePricesInCards();
      }
    } catch (_) {}
  };

  ws.onclose = () => {
    setStatus("error", "Disconnesso");
    const delay = Math.min(2000 * Math.pow(2, state.wsRetries), 30000);
    state.wsRetries++;
    setTimeout(connectWS, delay);
  };

  ws.onerror = () => ws.close();
}

function setStatus(type, text) {
  const dot = document.getElementById("statusDot");
  const txt = document.getElementById("statusText");
  dot.className = "status-dot " + type;
  txt.textContent = text;
}

// ── Signals ────────────────────────────────────────────────────────────────────
async function loadSignals() {
  try {
    const res = await fetch("/api/signals");
    state.signals = await res.json();
    renderSignals();
  } catch (e) {
    console.error("loadSignals:", e);
  }
}

function filterSignals() {
  const f = state.filter;
  return state.signals.filter(s => {
    if (f === "all") return true;
    if (f === "crypto") return s.asset_type === "crypto" || (s.price_data && s.price_data.type === "crypto");
    if (f === "stock")  return s.asset_type === "stock"  || (s.price_data && s.price_data.type === "stock");
    return s.signal === f.toUpperCase();
  });
}

function renderSignals() {
  const container = document.getElementById("signalCards");
  const filtered = filterSignals();
  document.getElementById("signalCount").textContent = filtered.length;

  if (filtered.length === 0) {
    container.innerHTML = `<p class="empty-msg">Nessun segnale corrisponde al filtro.</p>`;
    return;
  }

  container.innerHTML = filtered.map(sig => buildSignalCard(sig)).join("");
}

function buildSignalCard(sig) {
  const sig_lc = sig.signal.toLowerCase();
  const emoji = ASSET_EMOJI[sig.asset] || "📈";
  const pd = sig.price_data || {};
  const price = pd.price || sig.price || 0;
  const changePct = pd.change_pct_24h ?? sig.change_pct_24h ?? null;
  const ind = sig.indicators || {};
  const confs = sig.confirmations || [];
  const isCrypto = (pd.type || sig.asset_type) === "crypto";

  const currency = isCrypto ? "$" : "€";
  const priceStr = price > 100 ? price.toLocaleString("it-IT", {minimumFractionDigits:2, maximumFractionDigits:2})
                               : price.toFixed(4);

  const changeHtml = changePct !== null
    ? `<span class="card-change ${changePct >= 0 ? "pos" : "neg"}">${changePct >= 0 ? "+" : ""}${changePct.toFixed(2)}%</span>`
    : "";

  // Indicator chips
  const chips = [];
  if (ind.rsi !== null && ind.rsi !== undefined) {
    const rsiClass = ind.rsi < 30 ? "positive" : ind.rsi > 70 ? "negative" : "neutral";
    chips.push(`<span class="ind-chip ${rsiClass}">RSI ${ind.rsi.toFixed(1)}</span>`);
  }
  if (ind.macd !== null && ind.macd !== undefined) {
    const macdClass = ind.macd > 0 ? "positive" : "negative";
    chips.push(`<span class="ind-chip ${macdClass}">MACD ${ind.macd > 0 ? "↑" : "↓"}</span>`);
  }
  if (ind.sma50) {
    chips.push(`<span class="ind-chip">SMA50 ${currency}${formatNum(ind.sma50)}</span>`);
  }
  if (ind.sma200) {
    chips.push(`<span class="ind-chip">SMA200 ${currency}${formatNum(ind.sma200)}</span>`);
  }
  if (ind.golden_cross) chips.push(`<span class="ind-chip positive">🌟 Golden Cross</span>`);
  if (ind.death_cross)  chips.push(`<span class="ind-chip negative">💀 Death Cross</span>`);

  // Alert pills
  const alerts = [];
  if (sig.crash_alert)      alerts.push(`<span class="alert-pill crash">⚠️ Crollo ${sig.change_pct_24h?.toFixed(1)}%</span>`);
  if (sig.pump_alert)       alerts.push(`<span class="alert-pill pump">🚀 Pump +${sig.change_pct_24h?.toFixed(1)}%</span>`);
  if (ind.golden_cross)     alerts.push(`<span class="alert-pill cross">🌟 Golden Cross</span>`);
  if (ind.death_cross)      alerts.push(`<span class="alert-pill cross">💀 Death Cross</span>`);
  if (sig.near_key_level && sig.key_level)
    alerts.push(`<span class="alert-pill level">🎯 Vicino a ${sig.key_level.name}</span>`);

  const confHtml = confs.length
    ? confs.map(c => `<div class="conf-item">${c}</div>`).join("")
    : "";

  return `
  <div class="signal-card ${sig_lc}" data-asset="${sig.asset}">
    <div class="card-top">
      <div class="card-asset">
        <span class="card-asset-emoji">${emoji}</span>
        <div>
          <div class="card-asset-name">${sig.asset}</div>
          <div class="card-asset-type">${isCrypto ? "Crypto" : "Azione / ETF"}</div>
        </div>
      </div>
      <span class="signal-badge ${sig_lc}">${sig.signal}</span>
    </div>
    <div class="card-price-row">
      <span class="card-price" data-price="${sig.asset}">${currency}${priceStr}</span>
      ${changeHtml}
    </div>
    <div class="confidence-bar-wrap">
      <div class="confidence-label">
        <span>Confidenza</span>
        <span>${sig.confidence.toFixed(0)}%</span>
      </div>
      <div class="confidence-bar-bg">
        <div class="confidence-bar-fill ${sig_lc}" style="width:${sig.confidence}%"></div>
      </div>
    </div>
    ${chips.length ? `<div class="indicators-row">${chips.join("")}</div>` : ""}
    ${confHtml ? `<div class="confirmations">${confHtml}</div>` : ""}
    ${alerts.length ? `<div class="alert-pills">${alerts.join("")}</div>` : ""}
  </div>`;
}

function updatePricesInCards() {
  document.querySelectorAll("[data-price]").forEach(el => {
    const asset = el.dataset.price;
    const pd = state.prices[asset];
    if (!pd) return;
    const isCrypto = pd.type === "crypto";
    const currency = isCrypto ? "$" : "€";
    const price = pd.price;
    const str = price > 100
      ? price.toLocaleString("it-IT", {minimumFractionDigits:2, maximumFractionDigits:2})
      : price.toFixed(4);
    el.textContent = `${currency}${str}`;
  });
}

function formatNum(n) {
  if (!n) return "—";
  return n > 100 ? n.toLocaleString("it-IT", {minimumFractionDigits:2, maximumFractionDigits:2}) : n.toFixed(4);
}

// ── Performance ────────────────────────────────────────────────────────────────
async function loadPerformance() {
  try {
    const [perf, history] = await Promise.all([
      fetch("/api/performance").then(r => r.json()),
      fetch("/api/signals/history").then(r => r.json()),
    ]);
    renderPerformance(perf, history);
  } catch (e) {
    console.error("loadPerformance:", e);
  }
}

function renderPerformance(perf, history) {
  document.getElementById("statTotal").textContent = perf.total_signals ?? 0;
  document.getElementById("statAcc24").textContent = perf.accuracy_24h != null ? `${perf.accuracy_24h}%` : "—";
  document.getElementById("statAcc7").textContent  = perf.accuracy_7d  != null ? `${perf.accuracy_7d}%` : "—";
  document.getElementById("statAcc30").textContent = perf.accuracy_30d != null ? `${perf.accuracy_30d}%` : "—";

  const list = document.getElementById("historyList");
  if (!history.length) {
    list.innerHTML = `<p class="empty-msg">Nessun segnale salvato ancora.</p>`;
    return;
  }

  list.innerHTML = history.map(h => {
    const dt = new Date(h.created_at + "Z").toLocaleString("it-IT", {day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"});
    const currency = h.asset_type === "crypto" ? "$" : "€";
    const priceStr = h.price > 100 ? h.price.toLocaleString("it-IT",{minimumFractionDigits:2,maximumFractionDigits:2}) : h.price.toFixed(4);
    const sig_lc = h.signal.toLowerCase();

    let resultHtml = `<span class="history-result pending">In attesa</span>`;
    if (h.correct_24h !== null && h.correct_24h !== undefined) {
      const ok = h.correct_24h === 1;
      resultHtml = `<span class="history-result ${ok ? "correct" : "incorrect"}">${ok ? "✓ Corretto" : "✗ Sbagliato"}</span>`;
    }

    return `
    <div class="history-item">
      <div>
        <div class="history-asset">${ASSET_EMOJI[h.asset]||"📈"} ${h.asset} — <span class="signal-badge ${sig_lc}" style="font-size:11px;padding:2px 8px">${h.signal}</span></div>
        <div class="history-meta">${dt} · ${currency}${priceStr} · ${h.confidence.toFixed(0)}%</div>
      </div>
      <div class="history-right">${resultHtml}</div>
    </div>`;
  }).join("");
}

// ── Settings ───────────────────────────────────────────────────────────────────
async function loadSettings() {
  try {
    const s = await fetch("/api/settings").then(r => r.json());
    document.getElementById("budgetInput").value = s.budget || 100;
    document.getElementById("tgChatId").value   = s.telegram_chat_id || "";
    // Don't show token if already configured
    document.getElementById("tgToken").placeholder = s.telegram_configured
      ? "Token già configurato (lascia vuoto per non cambiare)"
      : "123456789:AAF...";

    // Strategy
    document.querySelectorAll(".strategy-btn").forEach(b => {
      b.classList.toggle("active", b.dataset.strategy === (s.strategy || "balanced"));
    });

    // Toggles
    setToggle("notifyBuy",         s.notify_buy         !== "false");
    setToggle("notifySell",        s.notify_sell        !== "false");
    setToggle("notifyWatch",       s.notify_watch       === "true");
    setToggle("notifyCrash",       s.notify_crash       !== "false");
    setToggle("notifyGoldenCross", s.notify_golden_cross !== "false");
    setToggle("notifyResistance",  s.notify_resistance  !== "false");
  } catch (e) {
    console.error("loadSettings:", e);
  }
}

function setToggle(id, val) {
  const el = document.getElementById(id);
  if (el) el.checked = val;
}

document.querySelectorAll(".strategy-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".strategy-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
  });
});

document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
  const strategy = document.querySelector(".strategy-btn.active")?.dataset.strategy || "balanced";
  const budget   = document.getElementById("budgetInput").value;
  const tgToken  = document.getElementById("tgToken").value.trim();
  const tgChatId = document.getElementById("tgChatId").value.trim();

  const payload = {
    strategy,
    budget,
    notify_buy:          document.getElementById("notifyBuy").checked.toString(),
    notify_sell:         document.getElementById("notifySell").checked.toString(),
    notify_watch:        document.getElementById("notifyWatch").checked.toString(),
    notify_crash:        document.getElementById("notifyCrash").checked.toString(),
    notify_golden_cross: document.getElementById("notifyGoldenCross").checked.toString(),
    notify_resistance:   document.getElementById("notifyResistance").checked.toString(),
  };
  if (tgToken)  payload.telegram_token   = tgToken;
  if (tgChatId) payload.telegram_chat_id = tgChatId;

  try {
    await fetch("/api/settings", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify(payload)});
    showFeedback("settingsFeedback", "✓ Salvato", "var(--buy)");
  } catch (e) {
    showFeedback("settingsFeedback", "Errore nel salvataggio", "var(--sell)");
  }
});

document.getElementById("testNotifyBtn").addEventListener("click", async () => {
  const btn = document.getElementById("testNotifyBtn");
  btn.textContent = "Invio...";
  btn.disabled = true;
  try {
    await fetch("/api/test-notification", {method:"POST"});
    showFeedback("tgFeedback", "✓ Notifica inviata su Telegram!", "var(--buy)");
  } catch (e) {
    showFeedback("tgFeedback", "Errore. Controlla token e chat ID.", "var(--sell)");
  } finally {
    btn.textContent = "Invia notifica di test";
    btn.disabled = false;
  }
});

function showFeedback(id, msg, color) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = msg;
  el.style.color = color;
  setTimeout(() => { el.textContent = ""; }, 3000);
}

// ── PWA install banner ──────────────────────────────────────────────────────────
const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
const isStandalone = window.navigator.standalone;
if (isIOS && !isStandalone) {
  document.getElementById("installBanner").style.display = "block";
}

// ── Service Worker ──────────────────────────────────────────────────────────────
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

// ── Init ────────────────────────────────────────────────────────────────────────
connectWS();
loadSignals();
loadSettings();

// Refresh signals every 5 minutes
setInterval(loadSignals, 5 * 60 * 1000);
