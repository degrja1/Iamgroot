// Wheel Strategy single-page app — vanilla JS, no build step.
// All numeric formatting + API calls live here. Routes are mirrored from FastAPI.

const api = {
  health: () => fetch('/api/health').then(r => r.json()),
  quote: (s) => fetch(`/api/stocks/${s}/quote`).then(r => r.json()),
  indicators: (s, interval='1d') => fetch(`/api/stocks/${s}/indicators?period=5y&interval=${interval}`).then(r => r.json()),
  smz: (s, interval='1d') => fetch(`/api/stocks/${s}/smart-money-zone?interval=${interval}&period=2y`).then(r => r.json()),
  ivRank: (s) => fetch(`/api/options/${s}/iv-rank`).then(r => r.json()),
  expirations: (s) => fetch(`/api/options/${s}/expirations`).then(r => r.json()),
  chain: (s, exp) => fetch(`/api/options/${s}/chain?expiration=${exp}&include_greeks=true`).then(r => r.json()),
  cspScan: (s, p) => fetch(`/api/strategies/csp/${s}?${new URLSearchParams(p)}`).then(r => r.json()),
  ccScan:  (s, p) => fetch(`/api/strategies/cc/${s}?${new URLSearchParams(p)}`).then(r => r.json()),
  positions: () => fetch('/api/positions/').then(r => r.json()),
  posSummary: () => fetch('/api/positions/summary').then(r => r.json()),
  addPosition: (b) => fetch('/api/positions/', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(b)}).then(r => r.json()),
  closePosition: (id) => fetch(`/api/positions/${id}`, {method:'DELETE'}).then(r => r.json()),
  getSettings: () => fetch('/api/settings/').then(r => r.json()),
  updateSettings: (b) => fetch('/api/settings/', {method:'PUT', headers:{'Content-Type':'application/json'}, body: JSON.stringify(b)}).then(r => r.json()),
  watchlist: () => fetch('/api/watchlist/').then(r => r.json()),
  addWatch: (b) => fetch('/api/watchlist/', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(b)}).then(r => r.json()),
  delWatch: (id) => fetch(`/api/watchlist/${id}`, {method:'DELETE'}).then(r => r.json()),
  alerts: () => fetch('/api/watchlist/alerts').then(r => r.json()),
};

// ---------- formatting ------------------------------------------------------
const fmt = {
  money: (v) => v == null ? '—' : `$${Number(v).toLocaleString(undefined,{minimumFractionDigits: 2, maximumFractionDigits: 2})}`,
  num: (v, d=2) => v == null ? '—' : Number(v).toFixed(d),
  pct: (v, d=2) => v == null ? '—' : `${(Number(v)*100).toFixed(d)}%`,
  int: (v) => v == null ? '—' : Number(v).toLocaleString(),
  signed: (v) => v == null ? '—' : (v >= 0 ? '+' : '') + Number(v).toFixed(2),
};

function cls(v) {
  if (v == null || v === 0) return 'muted';
  return v > 0 ? 'pos' : 'neg';
}

// ---------- tab routing -----------------------------------------------------
function showTab(name) {
  document.querySelectorAll('.tab-panel').forEach(p => p.classList.add('hidden'));
  document.getElementById(`tab-${name}`).classList.remove('hidden');
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  if (name === 'positions') loadPositions();
  if (name === 'watchlist') { loadWatchlist(); loadAlerts(); }
  if (name === 'chain' && !chainState.bootstrapped) { initChain(); chainState.bootstrapped = true; }
}

document.querySelectorAll('.tab-btn').forEach(b => b.addEventListener('click', () => showTab(b.dataset.tab)));

// ---------- DASHBOARD -------------------------------------------------------
let priceChart = null, macdChart = null;

// Cache the full series so lookback changes don't re-hit the backend. Changing
// the bar interval (daily/weekly/monthly/yearly) refetches.
const dashState = { series: null, timeframe: '1Y', interval: '1d', smz: null, symbol: 'AAPL' };

// Slice the cached series to the requested lookback window. Daily arrays are
// sliced together at the same starting index; the weekly SMA/HMA arrays have
// their own date columns and are sliced independently by comparing dates.
function sliceSeries(series, tf) {
  if (tf === 'MAX') return series;
  const now = new Date();
  const cutoff = new Date(now);
  if (tf === 'YTD') {
    cutoff.setMonth(0, 1);
  } else {
    const daysBack = { '1M': 30, '3M': 91, '6M': 182, '1Y': 365, '2Y': 730, '5Y': 3650 }[tf] || 365;
    cutoff.setDate(cutoff.getDate() - daysBack);
  }
  const cutoffStr = cutoff.toISOString().slice(0, 10);
  const startIdx = series.dates.findIndex(d => d >= cutoffStr);
  if (startIdx <= 0) return series;

  const sliceWeekly = (dates, values) => {
    if (!dates) return { dates: [], values: [] };
    const i = dates.findIndex(d => d >= cutoffStr);
    if (i === -1) return { dates: [], values: [] };
    return { dates: dates.slice(i), values: values.slice(i) };
  };
  const sma = sliceWeekly(series.sma_200w_dates, series.sma_200w);
  const hma = sliceWeekly(series.hma_1w_dates,   series.hma_1w);

  // Slice OHLC arrays if present; fall back gracefully if the backend only sent close.
  const sliceArr = (a) => a ? a.slice(startIdx) : undefined;

  return {
    dates: series.dates.slice(startIdx),
    open:  sliceArr(series.open),
    high:  sliceArr(series.high),
    low:   sliceArr(series.low),
    close: series.close.slice(startIdx),
    macd: series.macd.slice(startIdx),
    signal: series.signal.slice(startIdx),
    histogram: series.histogram.slice(startIdx),
    sma_200w_dates: sma.dates,
    sma_200w: sma.values,
    hma_1w_dates: hma.dates,
    hma_1w: hma.values,
  };
}

function applyTimeframe(tf) {
  dashState.timeframe = tf;
  document.querySelectorAll('#tf-selector .tf-btn').forEach(b =>
    b.classList.toggle('active', b.dataset.tf === tf));
  if (!dashState.series) return;
  const sliced = sliceSeries(dashState.series, tf);
  const rangeLabel = sliced.dates.length
    ? `${sliced.dates[0]} → ${sliced.dates[sliced.dates.length - 1]} · ${sliced.dates.length} bars`
    : '';
  const rangeEl = document.getElementById('tf-range');
  if (rangeEl) rangeEl.textContent = rangeLabel;
  drawPriceChart(sliced);
  drawMacdChart(sliced);
}

document.querySelectorAll('#tf-selector .tf-btn').forEach(b =>
  b.addEventListener('click', () => applyTimeframe(b.dataset.tf))
);

// Interval dropdown: changing it refetches with the new bar size
const intervalEl = document.getElementById('interval-selector');
if (intervalEl) {
  intervalEl.addEventListener('change', () => {
    dashState.interval = intervalEl.value;
    // On coarser intervals, auto-widen the default lookback for a reasonable view
    const defaults = { '1d': '1Y', '1wk': '2Y', '1mo': '5Y', '1y': 'MAX' };
    dashState.timeframe = defaults[dashState.interval] || dashState.timeframe;
    loadDashboard();
  });
}

// ---------- Smart Money Zone card -----------------------------------------
async function loadSmz() {
  const sym = (document.getElementById('dash-symbol').value || dashState.symbol).trim().toUpperCase();
  const interval = document.getElementById('smz-interval').value || '1d';
  const box = document.getElementById('smz-content');
  box.innerHTML = '<span class="muted">loading…</span>';
  try {
    const r = await api.smz(sym, interval);
    if (r.detail) { box.innerHTML = `<span class="text-rose-300">${r.detail}</span>`; return; }
    dashState.smz = r;
    renderSmzCard(r);
    // Redraw price chart with overlays
    if (dashState.series) applyTimeframe(dashState.timeframe);
  } catch (e) {
    box.innerHTML = `<span class="text-rose-300">failed to load</span>`;
  }
}

function renderSmzCard(r) {
  const trendBadge = r.trend === 'uptrend'
    ? '<span class="pill-buy">Uptrend</span>'
    : r.trend === 'downtrend'
    ? '<span class="pill-warn">Downtrend</span>'
    : '<span class="pill-info">Neutral</span>';
  const posBadge = r.position === 'in_zone'
    ? '<span class="pill-buy">In Zone</span>'
    : r.position === 'above_zone' || r.position === 'below_zone'
    ? `<span class="pill-info">${r.position === 'above_zone' ? 'Above' : 'Below'} Zone</span>`
    : '<span class="muted">—</span>';
  const confBadge = r.confidence === 'high' ? '<span class="pill-buy">High confidence</span>'
    : r.confidence === 'medium' ? '<span class="pill-info">Medium</span>'
    : '<span class="muted">Low</span>';
  const fourCandle = r.four_candle_confirmed
    ? '<span class="pos">✓ 4-candle confirmed</span>'
    : '<span class="muted">4-candle not yet confirmed</span>';

  // Build the action button if there's a tradable signal
  let actionBtn = '';
  if (r.signal_action === 'csp' && r.zone_lo != null && r.zone_hi != null) {
    const mid = ((r.zone_lo + r.zone_hi) / 2).toFixed(2);
    actionBtn = `<button class="btn-primary mt-3" id="smz-action">Sell CSP near SMZ ($${mid})</button>`;
  } else if (r.signal_action === 'cc' && r.zone_lo != null && r.zone_hi != null) {
    const mid = ((r.zone_lo + r.zone_hi) / 2).toFixed(2);
    actionBtn = `<button class="btn-primary mt-3" id="smz-action">Sell CC near SMZ ($${mid})</button>`;
  }

  const levels = r.fib_levels || {};
  const fmtL = v => v == null ? '—' : fmt.money(v);

  // Overall structure badge
  const struct = r.structure;
  const structBadge = struct
    ? (struct.label === 'bullish' ? `<span class="pill-buy">Structure: Bullish</span>`
       : struct.label === 'bearish' ? `<span class="pill-warn">Structure: Bearish</span>`
       : `<span class="pill-info">Structure: Neutral</span>`)
    : '';
  const structRationale = struct ? `<div class="text-xs muted mt-1">${struct.rationale}</div>` : '';

  // Historical zones table — most recent at the top
  const zones = Array.isArray(r.historical_zones) ? r.historical_zones.slice().reverse() : [];
  const hitRate = (() => {
    const reached = zones.filter(z => z.reached);
    if (!reached.length) return null;
    const held = reached.filter(z => z.outcome === 'held').length;
    return { reached: reached.length, held, pct: held / reached.length };
  })();
  const outcomePill = o => o === 'held' ? '<span class="pill-buy">held</span>'
                        : o === 'broken' ? '<span class="pill-warn">broken</span>'
                        : '<span class="muted">pending</span>';
  const historyRows = zones.slice(0, 20).map(z => `
    <tr>
      <td>${z.activated_date}</td>
      <td>${z.kind === 'buy' ? '<span class="pos">buy</span>' : '<span class="neg">sell</span>'}</td>
      <td>${fmt.money(z.zone_lo)} – ${fmt.money(z.zone_hi)}</td>
      <td>${z.reached ? z.reached_date : '<span class="muted">—</span>'}</td>
      <td>${outcomePill(z.outcome)}</td>
    </tr>`).join('');

  const historySection = zones.length ? `
    <div class="mt-4 pt-3 border-t border-slate-800">
      <div class="flex items-center justify-between mb-2">
        <div class="text-xs uppercase tracking-wide muted">Previous zones (reference)</div>
        ${hitRate ? `<div class="text-xs muted">Hit rate: <span class="pos">${hitRate.held}/${hitRate.reached}</span> (${(hitRate.pct*100).toFixed(0)}%) held when reached</div>` : ''}
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-xs">
          <thead><tr>
            <th>Activated</th><th>Kind</th><th>Zone</th><th>First reach</th><th>Outcome</th>
          </tr></thead>
          <tbody>${historyRows}</tbody>
        </table>
      </div>
    </div>` : '';

  document.getElementById('smz-content').innerHTML = `
    <div class="flex flex-wrap gap-2 mb-3">${trendBadge} ${posBadge} ${confBadge} ${structBadge}</div>
    <div class="text-sm mb-1">${r.signal}</div>
    ${structRationale}
    <div class="text-xs ${r.four_candle_confirmed ? '' : 'muted'} mt-2 mb-3">${fourCandle}</div>
    <div class="grid grid-cols-2 md:grid-cols-5 gap-2 text-xs">
      <div><div class="muted uppercase tracking-wide text-[10px]">Swing high</div><div>${fmtL(r.swing_high)}</div></div>
      <div><div class="muted uppercase tracking-wide text-[10px]">0.618</div><div>${fmtL(levels['0.618'])}</div></div>
      <div><div class="muted uppercase tracking-wide text-[10px]">0.786 (SMZ top)</div><div class="pos">${fmtL(levels['0.786'])}</div></div>
      <div><div class="muted uppercase tracking-wide text-[10px]">0.816 (SMZ bot)</div><div class="pos">${fmtL(levels['0.816'])}</div></div>
      <div><div class="muted uppercase tracking-wide text-[10px]">Swing low</div><div>${fmtL(r.swing_low)}</div></div>
    </div>
    ${actionBtn}
    ${historySection}
  `;

  // Wire the action button
  const btn = document.getElementById('smz-action');
  if (btn) btn.addEventListener('click', () => smzToScanner(r));
}

async function smzToScanner(r) {
  const sym = dashState.symbol;
  const mid = (r.zone_lo + r.zone_hi) / 2;
  if (r.signal_action === 'csp') {
    const spot = r.current_price;
    const discount = Math.min(Math.max((spot - mid) / spot, 0), 0.95);
    document.getElementById('csp-symbol').value = sym;
    await loadExpirationsInto(sym, 'csp-expiration');
    document.getElementById('csp-discount').value = discount.toFixed(4);
    document.getElementById('csp-window').value = '0.08';
    showTab('csp');
    runCspScan(mid);
  } else if (r.signal_action === 'cc') {
    document.getElementById('cc-symbol').value = sym;
    await loadExpirationsInto(sym, 'cc-expiration');
    try {
      const positions = await api.positions();
      const sharesPos = (positions || []).find(p => p.symbol === sym && p.leg === 'shares' && !p.closed_at);
      if (sharesPos) {
        document.getElementById('cc-shares').value = sharesPos.quantity;
        if (sharesPos.cost_basis != null) document.getElementById('cc-cost').value = sharesPos.cost_basis;
      }
    } catch (_) {}
    document.getElementById('cc-window').value = '0.08';
    showTab('cc');
    runCcScan(mid);
  }
}

document.getElementById('smz-reload').addEventListener('click', loadSmz);
document.getElementById('smz-interval').addEventListener('change', loadSmz);

async function loadDashboard() {
  const sym = document.getElementById('dash-symbol').value.trim().toUpperCase();
  if (!sym) return;
  dashState.symbol = sym;
  dashState.smz = null;
  document.getElementById('dash-quote').textContent = 'loading…';
  try {
    const [q, ind, iv] = await Promise.allSettled([
      api.quote(sym), api.indicators(sym, dashState.interval), api.ivRank(sym)
    ]);

    if (q.status === 'fulfilled') {
      const Q = q.value;
      const chg = Q.change_pct == null ? '' : ` (${(Q.change_pct*100).toFixed(2)}%)`;
      document.getElementById('dash-quote').innerHTML =
        `<div class="text-2xl font-bold">${fmt.money(Q.price)}</div>
         <div class="${cls(Q.change)}">${fmt.signed(Q.change)}${chg}</div>
         <div class="text-xs muted">${Q.name || sym} · prev ${fmt.money(Q.previous_close)} · β ${fmt.num(Q.beta)}</div>`;
    }

    if (iv.status === 'fulfilled' && !iv.value.detail) {
      const I = iv.value;
      const rank = I.iv_rank;
      const tag = rank >= 50 ? '<span class="pill-buy">elevated</span>' : rank >= 25 ? '<span class="pill-info">moderate</span>' : '<span class="pill-warn">low</span>';
      document.getElementById('iv-content').innerHTML =
        `<div class="flex items-baseline gap-2"><div class="text-3xl font-bold">${rank.toFixed(0)}</div><div class="text-sm muted">/ 100</div>${tag}</div>
         <div class="text-xs muted mt-1">ATM IV ${(I.atm_iv*100).toFixed(1)}% · 1y low ${(I.series_low*100).toFixed(1)}% · high ${(I.series_high*100).toFixed(1)}%</div>
         <div class="text-xs muted mt-1">Higher rank = richer premiums to sell. Proxy: 30-day realised vol.</div>`;
    } else {
      document.getElementById('iv-content').innerHTML = '<span class="muted">IV rank unavailable for this symbol.</span>';
    }

    if (ind.status === 'fulfilled' && !ind.value.detail) {
      const S = ind.value.snapshot;
      const m = S.macd;
      const macdCls = m.histogram > 0 ? 'pos' : 'neg';
      document.getElementById('macd-content').innerHTML =
        `<div class="${macdCls} text-2xl font-bold">${m.histogram?.toFixed(3) ?? '—'}</div>
         <div class="text-xs muted">MACD ${m.macd?.toFixed(3)} · Signal ${m.signal?.toFixed(3)}</div>
         <div class="text-xs mt-1">${m.cross ? `Recent <b>${m.cross}</b> cross.` : 'No recent cross.'}</div>`;
      const distance = S.sma_200w_distance_pct;
      const slope = S.hma_1w_slope;
      document.getElementById('trend-content').innerHTML =
        `<div><span class="muted">200W SMA:</span> ${fmt.money(S.sma_200w)}
          <span class="${cls(distance)} ml-2">${distance==null ? '' : (distance>=0?'+':'')+(distance*100).toFixed(1)+'%'}</span></div>
         <div class="mt-1"><span class="muted">1W HMA:</span> ${fmt.money(S.hma_1w)} <span class="muted">(${slope ?? '—'})</span></div>
         <div class="text-xs muted mt-2">Price above 200WMA + HMA up = constructive trend.</div>`;

      // Cache full series and render at the currently selected timeframe
      dashState.series = ind.value.series;
      applyTimeframe(dashState.timeframe);
    } else {
      document.getElementById('macd-content').textContent = 'Insufficient history.';
      document.getElementById('trend-content').textContent = '—';
    }

    // Load Smart Money Zone in parallel — doesn't block the rest of the dashboard
    loadSmz().catch(() => {});
  } catch (e) {
    console.error(e);
    document.getElementById('dash-quote').textContent = 'error';
  }
}

function drawPriceChart(s) {
  if (priceChart) priceChart.destroy();
  const ctx = document.getElementById('chart-price').getContext('2d');

  // Build candles from OHLC. If OHLC isn't present (back-compat), fall back to a line.
  const hasOhlc = Array.isArray(s.open) && Array.isArray(s.high) && Array.isArray(s.low);
  const datasets = [];

  if (hasOhlc) {
    const wicks = [], bodies = [], wickColors = [], bodyColors = [];
    for (let i = 0; i < s.dates.length; i++) {
      const o = s.open[i], h = s.high[i], l = s.low[i], c = s.close[i];
      const up = c >= o;
      wicks.push([l, h]);
      // Keep a minimum body height so doji bars still render visibly
      const bodyLo = Math.min(o, c);
      const bodyHi = Math.max(o, c);
      const spread = Math.max(bodyHi - bodyLo, (h - l) * 0.01 || 0.001);
      bodies.push([bodyLo, bodyLo + spread]);
      const col = up ? 'rgba(16,185,129,0.95)' : 'rgba(244,63,94,0.95)';
      wickColors.push(col);
      bodyColors.push(col);
    }
    // grouped:false stops Chart.js from allocating a separate x-slot per bar
    // dataset — both wick and body stack on the same x-position so the wick
    // runs vertically through the center of the body (traditional candlestick).
    datasets.push({
      type: 'bar', label: 'Wick', data: wicks,
      backgroundColor: wickColors, borderWidth: 0,
      barPercentage: 0.12, categoryPercentage: 0.9,
      grouped: false, order: 2,
    });
    datasets.push({
      type: 'bar', label: 'Candle', data: bodies,
      backgroundColor: bodyColors, borderWidth: 0,
      barPercentage: 0.8, categoryPercentage: 0.9,
      grouped: false, order: 1,
    });
  } else {
    datasets.push({ type: 'line', label: 'Close', data: s.close, borderColor: '#22d3ee', borderWidth: 1.5, pointRadius: 0, tension: 0.1 });
  }

  datasets.push({ type: 'line', label: '200W SMA', data: alignSeries(s.dates, s.sma_200w_dates, s.sma_200w), borderColor: '#fbbf24', borderWidth: 1.5, pointRadius: 0, borderDash:[5,4], order: 0 });
  datasets.push({ type: 'line', label: '1W HMA',   data: alignSeries(s.dates, s.hma_1w_dates,   s.hma_1w),  borderColor: '#a78bfa', borderWidth: 1.5, pointRadius: 0, order: 0 });
  // Overlay HISTORICAL Smart Money Zones first (they go behind everything).
  const smz = dashState.smz;
  if (smz && Array.isArray(smz.historical_zones) && smz.historical_zones.length) {
    for (const z of smz.historical_zones) {
      const activeEnd = z.outcome_date || s.dates[s.dates.length - 1];
      const top = s.dates.map(d => (d >= z.activated_date && d <= activeEnd) ? z.zone_hi : null);
      const bot = s.dates.map(d => (d >= z.activated_date && d <= activeEnd) ? z.zone_lo : null);
      // Color by outcome: held=green, broken=red, pending=amber
      const [stroke, bg] = z.outcome === 'held'    ? ['rgba(16,185,129,0.55)', 'rgba(16,185,129,0.10)']
                        :  z.outcome === 'broken'  ? ['rgba(244,63,94,0.45)',  'rgba(244,63,94,0.08)']
                        :                            ['rgba(251,191,36,0.45)', 'rgba(251,191,36,0.07)'];
      datasets.push({ type: 'line', label: `Past ${z.kind} ${z.activated_date}`,
        data: top, borderColor: stroke, borderWidth: 0.5, pointRadius: 0, borderDash: [2,3],
        fill: '+1', backgroundColor: bg, spanGaps: false, order: 10,
        hidden: false,
      });
      datasets.push({ type: 'line', label: `Past ${z.kind} bot ${z.activated_date}`,
        data: bot, borderColor: stroke, borderWidth: 0.5, pointRadius: 0, borderDash: [2,3],
        spanGaps: false, order: 10,
      });
    }
  }

  // CURRENT Smart Money Zone + Fib levels (drawn on top of history)
  if (smz && smz.fib_levels && smz.zone_lo != null && smz.zone_hi != null) {
    const n = s.dates.length;
    const flat = v => new Array(n).fill(v);
    const trend = smz.trend;
    const fib = smz.fib_levels;
    datasets.push({ type: 'line', label: 'SMZ top (0.786)', data: flat(smz.zone_hi),
      borderColor: 'rgba(16,185,129,0.6)', borderWidth: 1, pointRadius: 0, borderDash:[2,3],
      fill: '+1', backgroundColor: trend === 'uptrend' ? 'rgba(16,185,129,0.15)' : 'rgba(244,63,94,0.15)', order: 0 });
    datasets.push({ type: 'line', label: 'SMZ bot (0.816)', data: flat(smz.zone_lo),
      borderColor: 'rgba(16,185,129,0.6)', borderWidth: 1, pointRadius: 0, borderDash:[2,3], order: 0 });
    if (fib['0.618'] != null) {
      datasets.push({ type: 'line', label: 'Fib 0.618', data: flat(fib['0.618']),
        borderColor: 'rgba(148,163,184,0.5)', borderWidth: 1, pointRadius: 0, borderDash:[4,4], order: 0 });
    }
    if (smz.swing_high != null) datasets.push({ type: 'line', label: 'Swing high', data: flat(smz.swing_high),
      borderColor: 'rgba(248,113,113,0.5)', borderWidth: 1, pointRadius: 0, borderDash:[8,4], order: 0 });
    if (smz.swing_low != null) datasets.push({ type: 'line', label: 'Swing low', data: flat(smz.swing_low),
      borderColor: 'rgba(74,222,128,0.5)', borderWidth: 1, pointRadius: 0, borderDash:[8,4], order: 0 });
  }
  // Auto-fit the y-axis to the visible price range (plus a bit of padding) so
  // the chart doesn't start at zero and squash the candles into a thin strip
  // at the top. We take the min/max from OHLC and extend to include any overlay
  // that falls within a reasonable distance of the price action.
  let yMin, yMax;
  if (hasOhlc) {
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < s.low.length; i++) {
      const l = s.low[i], h = s.high[i];
      if (l != null && isFinite(l) && l < lo) lo = l;
      if (h != null && isFinite(h) && h > hi) hi = h;
    }
    if (isFinite(lo) && isFinite(hi) && hi > lo) {
      // Only pull in overlay values if they're within 20% of the price range —
      // this keeps a far-away 200WMA from pushing the view out of shape.
      const consider = (arr) => {
        if (!arr) return;
        for (const v of arr) {
          if (v == null || !isFinite(v)) continue;
          if (v >= lo * 0.80 && v <= hi * 1.20) {
            if (v < lo) lo = v;
            if (v > hi) hi = v;
          }
        }
      };
      consider(s.sma_200w);
      consider(s.hma_1w);
      const smz = dashState.smz;
      if (smz) consider([smz.zone_lo, smz.zone_hi, smz.swing_low, smz.swing_high]);

      const pad = Math.max((hi - lo) * 0.06, (hi + lo) * 0.0005);
      yMin = lo - pad;
      yMax = hi + pad;
    }
  }

  priceChart = new Chart(ctx, {
    type: 'bar',
    data: { labels: s.dates, datasets },
    options: {
      responsive: true, animation: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { labels: { color: '#cbd5e1', boxWidth: 12, font: { size: 10 },
          filter: (item) => item.text !== 'Wick' && !item.text.startsWith('Past ') } },
        tooltip: {
          // Drop the Wick (OHLC comes from Candle once) and every historical-zone
          // overlay before they even reach the label callback.
          filter: (item) => {
            const l = item.dataset.label || '';
            return l !== 'Wick' && !l.startsWith('Past ');
          },
          callbacks: {
            label: (ctx) => {
              const i = ctx.dataIndex;
              if (ctx.dataset.label === 'Candle' && hasOhlc) {
                return [
                  `O ${fmt.money(s.open[i])}`,
                  `H ${fmt.money(s.high[i])}`,
                  `L ${fmt.money(s.low[i])}`,
                  `C ${fmt.money(s.close[i])}`,
                ];
              }
              return `${ctx.dataset.label}: ${fmt.money(ctx.parsed.y)}`;
            },
          },
        },
      },
      scales: {
        x: { stacked: false, ticks: { color: '#64748b', maxTicksLimit: 12 } },
        y: {
          beginAtZero: false,
          min: yMin,
          max: yMax,
          ticks: { color: '#64748b' },
          grace: '2%',
        },
      },
    },
  });
}

function drawMacdChart(s) {
  if (macdChart) macdChart.destroy();
  const ctx = document.getElementById('chart-macd').getContext('2d');
  macdChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: s.dates,
      datasets: [
        { type: 'bar', label: 'Hist', data: s.histogram, backgroundColor: s.histogram.map(v => v >= 0 ? 'rgba(16,185,129,0.6)' : 'rgba(239,68,68,0.6)') },
        { type: 'line', label: 'MACD', data: s.macd, borderColor: '#22d3ee', borderWidth: 1.5, pointRadius: 0 },
        { type: 'line', label: 'Signal', data: s.signal, borderColor: '#fbbf24', borderWidth: 1.5, pointRadius: 0 },
      ],
    },
    options: { responsive: true, animation: false, plugins: { legend: { labels: { color: '#cbd5e1' } } },
      scales: { x: { ticks: { color: '#64748b', maxTicksLimit: 12 } }, y: { ticks: { color: '#64748b' } } } },
  });
}

// Aligns a sparse series (weekly dates) onto the daily x-axis by date map.
function alignSeries(allDates, sparseDates, sparseValues) {
  const map = new Map();
  sparseDates.forEach((d, i) => map.set(d, sparseValues[i]));
  return allDates.map(d => map.has(d) ? map.get(d) : null);
}

document.getElementById('dash-load').addEventListener('click', loadDashboard);
document.getElementById('dash-symbol').addEventListener('keydown', e => { if (e.key === 'Enter') loadDashboard(); });

// ---------- CHAIN -----------------------------------------------------------
const chainState = { bootstrapped: false, expirations: [], current: null, symbol: 'AAPL', spot: null };

async function initChain() {
  document.getElementById('chain-run').addEventListener('click', loadChainExpirations);
  document.getElementById('chain-symbol').addEventListener('keydown', e => {
    if (e.key === 'Enter') loadChainExpirations();
  });
  await loadChainExpirations();
}

async function loadChainExpirations() {
  const sym = document.getElementById('chain-symbol').value.trim().toUpperCase();
  if (!sym) return;
  chainState.symbol = sym;
  const list = document.getElementById('chain-exp-list');
  list.innerHTML = '<span class="muted text-xs">loading…</span>';
  try {
    const [q, exps] = await Promise.all([api.quote(sym), api.expirations(sym)]);
    chainState.expirations = exps.expirations || [];
    chainState.spot = q.price;
    document.getElementById('chain-spot').innerHTML =
      `<span class="muted">spot</span> <b>${fmt.money(q.price)}</b>`;
    list.innerHTML = chainState.expirations.map(d =>
      `<button class="px-2 py-1 rounded text-xs border border-slate-700 hover:border-emerald-400" data-exp="${d}">${d}</button>`
    ).join('');
    list.querySelectorAll('[data-exp]').forEach(b =>
      b.addEventListener('click', () => loadChain(b.dataset.exp))
    );
    if (chainState.expirations.length) loadChain(chainState.expirations[0]);
  } catch (e) {
    list.innerHTML = '<span class="text-rose-300 text-xs">failed to load chain</span>';
  }
}

async function loadChain(expiration) {
  chainState.current = expiration;
  document.querySelectorAll('#chain-exp-list [data-exp]').forEach(b =>
    b.classList.toggle('bg-emerald-700', b.dataset.exp === expiration)
  );
  const cols = ['Vol', 'OI', 'Bid', 'Mid', 'Ask'];
  document.getElementById('chain-subhead').innerHTML =
    cols.map(c => `<th class="text-center">${c}</th>`).join('') +
    '<th class="text-center"></th>' +
    cols.slice().reverse().map(c => `<th class="text-center">${c}</th>`).join('');
  document.getElementById('chain-body').innerHTML = '<tr><td class="muted" colspan="11">loading…</td></tr>';

  const chain = await api.chain(chainState.symbol, expiration);
  if (chain.detail) {
    document.getElementById('chain-body').innerHTML = `<tr><td class="text-rose-300" colspan="11">${chain.detail}</td></tr>`;
    return;
  }

  // Index by strike so we can pair the two sides
  const byStrike = new Map();
  chain.calls.forEach(c => { byStrike.set(c.strike, { call: c, put: null }); });
  chain.puts.forEach(p => {
    const row = byStrike.get(p.strike) || { call: null, put: null };
    row.put = p; byStrike.set(p.strike, row);
  });

  // Limit to strikes within window of spot
  const win = +document.getElementById('chain-window').value || 0.20;
  const lo = chain.underlying_price * (1 - win);
  const hi = chain.underlying_price * (1 + win);
  const strikes = [...byStrike.keys()].filter(s => s >= lo && s <= hi).sort((a, b) => a - b);
  const spot = chain.underlying_price;

  const cell = (v, money=false) => v == null ? '<span class="muted">—</span>' : (money ? fmt.money(v) : fmt.int(v));
  const html = strikes.map(s => {
    const { call, put } = byStrike.get(s);
    const callItm = s < spot;
    const putItm  = s > spot;
    const callBg = callItm ? 'bg-emerald-900/30' : '';
    const putBg  = putItm  ? 'bg-rose-900/30'    : '';
    const dataCall = call ? `data-call="1" data-strike="${s}" data-exp="${chainState.current}"` : '';
    const dataPut  = put  ? `data-put="1" data-strike="${s}" data-exp="${chainState.current}"`  : '';
    return `
      <tr>
        <td class="${callBg} text-right cursor-pointer hover:bg-emerald-700/40" ${dataCall}>${cell(call?.volume)}</td>
        <td class="${callBg} text-right cursor-pointer hover:bg-emerald-700/40" ${dataCall}>${cell(call?.open_interest)}</td>
        <td class="${callBg} text-right cursor-pointer hover:bg-emerald-700/40" ${dataCall}>${cell(call?.bid, true)}</td>
        <td class="${callBg} text-right cursor-pointer hover:bg-emerald-700/40" ${dataCall}>${cell(call?.mid, true)}</td>
        <td class="${callBg} text-right cursor-pointer hover:bg-emerald-700/40" ${dataCall}>${cell(call?.ask, true)}</td>
        <td class="text-center font-bold ${Math.abs(s-spot) < 0.5 ? 'text-amber-300' : ''}">${fmt.money(s)}</td>
        <td class="${putBg} text-right cursor-pointer hover:bg-rose-700/40" ${dataPut}>${cell(put?.bid, true)}</td>
        <td class="${putBg} text-right cursor-pointer hover:bg-rose-700/40" ${dataPut}>${cell(put?.mid, true)}</td>
        <td class="${putBg} text-right cursor-pointer hover:bg-rose-700/40" ${dataPut}>${cell(put?.ask, true)}</td>
        <td class="${putBg} text-right cursor-pointer hover:bg-rose-700/40" ${dataPut}>${cell(put?.open_interest)}</td>
        <td class="${putBg} text-right cursor-pointer hover:bg-rose-700/40" ${dataPut}>${cell(put?.volume)}</td>
      </tr>`;
  }).join('');
  document.getElementById('chain-body').innerHTML = html || '<tr><td class="muted" colspan="11">no strikes in window</td></tr>';

  // Wire click-through
  document.querySelectorAll('#chain-body [data-call]').forEach(td =>
    td.addEventListener('click', () => prefillCc(td.dataset.strike, td.dataset.exp))
  );
  document.querySelectorAll('#chain-body [data-put]').forEach(td =>
    td.addEventListener('click', () => prefillCsp(td.dataset.strike, td.dataset.exp))
  );
}

// When jumping in from the Chain tab we pass the clicked strike as `anchorStrike`
// so the scanner centres its window exactly on that strike instead of on spot.
async function prefillCsp(strike, expiration) {
  const sym = chainState.symbol;
  const spot = chainState.spot;
  let discount = spot > 0 ? (spot - +strike) / spot : 0.08;
  discount = Math.min(Math.max(discount, 0), 0.95); // API accepts 0..0.95
  document.getElementById('csp-symbol').value = sym;
  await loadExpirationsInto(sym, 'csp-expiration');
  document.getElementById('csp-expiration').value = expiration;
  document.getElementById('csp-discount').value = discount.toFixed(4);
  document.getElementById('csp-window').value = '0.06';
  showTab('csp');
  runCspScan(+strike);
}

async function prefillCc(strike, expiration) {
  const sym = chainState.symbol;
  document.getElementById('cc-symbol').value = sym;
  await loadExpirationsInto(sym, 'cc-expiration');
  document.getElementById('cc-expiration').value = expiration;
  // Pull shares + cost basis from open positions if we have a 'shares' position
  try {
    const positions = await api.positions();
    const sharesPos = (positions || []).find(p => p.symbol === sym && p.leg === 'shares' && !p.closed_at);
    if (sharesPos) {
      document.getElementById('cc-shares').value = sharesPos.quantity;
      if (sharesPos.cost_basis != null) document.getElementById('cc-cost').value = sharesPos.cost_basis;
    }
  } catch (_) {}
  document.getElementById('cc-window').value = '0.06';
  showTab('cc');
  runCcScan(+strike);
}

// ---------- CSP SCANNER -----------------------------------------------------
async function loadExpirationsInto(symbol, selectId) {
  const sel = document.getElementById(selectId);
  sel.innerHTML = '<option>loading…</option>';
  try {
    const r = await api.expirations(symbol);
    sel.innerHTML = (r.expirations || []).map(d => `<option value="${d}">${d}</option>`).join('');
  } catch (e) {
    sel.innerHTML = '<option value="">(no chains)</option>';
  }
}

// Column groups: the "per 1 contract" block is the single-trade variance view,
// the "max" block is sized to the cash you actually have.
const cspCols = [
  { k: 'strike', label: 'Strike', f: v => fmt.money(v) },
  { k: 'pct_below_spot', label: '% below', f: v => fmt.pct(v, 2) },
  { k: 'mid', label: 'Mid', f: v => fmt.money(v) },
  { k: 'iv', label: 'IV', f: v => fmt.pct(v, 1) },
  { k: 'delta', label: 'Δ', f: v => fmt.num(v, 3) },
  { k: 'prob_assignment', label: 'P(assign)', f: v => fmt.pct(v, 1) },
  { k: 'premium_per_contract', label: 'Prem / 1ct', f: v => fmt.money(v), grp: 'one' },
  { k: 'capital_per_contract', label: 'Cap / 1ct', f: v => fmt.money(v), grp: 'one' },
  { k: 'contracts', label: 'Max cts', f: v => fmt.int(v), grp: 'max' },
  { k: 'premium_received', label: 'Prem (max)', f: v => fmt.money(v), grp: 'max' },
  { k: 'capital_required', label: 'Cap (max)', f: v => fmt.money(v), grp: 'max' },
  { k: 'roi', label: 'ROI', f: v => fmt.pct(v, 2) },
  { k: 'annualised_roi', label: 'Annual ROI', f: v => fmt.pct(v, 1) },
  { k: 'stop_loss_short_sell', label: 'Stop-loss', f: v => fmt.money(v) },
  { k: 'open_interest', label: 'OI', f: v => fmt.int(v) },
  { k: 'volume', label: 'Vol', f: v => fmt.int(v) },
];

function grpClass(c) {
  return c.grp === 'one' ? ' style="background:rgba(56,189,248,0.07)"'
       : c.grp === 'max' ? ' style="background:rgba(16,185,129,0.07)"' : '';
}

async function runCspScan(anchorStrike) {
  const symbol = document.getElementById('csp-symbol').value.trim().toUpperCase();
  const expiration = document.getElementById('csp-expiration').value;
  const investment = +document.getElementById('csp-investment').value || 10000;
  const discount = +document.getElementById('csp-discount').value || 0.08;
  const win = +document.getElementById('csp-window').value || 0.15;
  if (!symbol || !expiration) return;
  document.getElementById('csp-summary').textContent = 'scanning…';
  const params = { expiration, investment, target_discount_pct: discount, strike_window_pct: win };
  if (anchorStrike) params.anchor_strike = anchorStrike;
  const r = await api.cspScan(symbol, params);
  if (r.detail) { document.getElementById('csp-summary').textContent = r.detail; return; }
  document.getElementById('csp-summary').innerHTML =
    `<b>${r.symbol}</b> spot ${fmt.money(r.spot)} · target strike ${fmt.money(r.target_strike)} · ` +
    `cash deployed ${fmt.money(r.investment)} · ${r.days_to_expiry}d to ${r.expiration}`;

  document.getElementById('csp-head').innerHTML = cspCols.map(c => `<th${grpClass(c)}>${c.label}</th>`).join('');
  document.getElementById('csp-body').innerHTML = (r.rows || []).map(row =>
    `<tr>${cspCols.map(c => `<td${grpClass(c)}>${c.f(row[c.k])}</td>`).join('')}</tr>`
  ).join('') || '<tr><td class="muted" colspan="16">No strikes matched. Widen the window %.</td></tr>';
}

document.getElementById('csp-symbol').addEventListener('change', e => loadExpirationsInto(e.target.value.toUpperCase(), 'csp-expiration'));
document.getElementById('csp-run').addEventListener('click', () => runCspScan());

// ---------- CC MANAGER ------------------------------------------------------
const ccCols = [
  { k: 'strike', label: 'Strike', f: v => fmt.money(v) },
  { k: 'pct_above_spot', label: '% above', f: v => fmt.pct(v, 2) },
  { k: 'mid', label: 'Mid', f: v => fmt.money(v) },
  { k: 'iv', label: 'IV', f: v => fmt.pct(v, 1) },
  { k: 'delta', label: 'Δ', f: v => fmt.num(v, 3) },
  { k: 'prob_assignment', label: 'P(called)', f: v => fmt.pct(v, 1) },
  { k: 'premium_per_contract', label: 'Prem / 1ct', f: v => fmt.money(v), grp: 'one' },
  { k: 'total_return_per_contract_if_called', label: 'Total / 1ct if called', f: v => fmt.money(v), grp: 'one' },
  { k: 'premium_received', label: 'Prem (max)', f: v => fmt.money(v), grp: 'max' },
  { k: 'return_dollar_from_shares_if_called', label: 'Shares P&L (max)', f: v => fmt.money(v), grp: 'max' },
  { k: 'total_return_if_called', label: 'Total $ (max)', f: v => fmt.money(v), grp: 'max' },
  { k: 'total_return_pct_if_called', label: 'Total % if called', f: v => fmt.pct(v, 2) },
  { k: 'open_interest', label: 'OI', f: v => fmt.int(v) },
  { k: 'volume', label: 'Vol', f: v => fmt.int(v) },
];

async function runCcScan(anchorStrike) {
  const symbol = document.getElementById('cc-symbol').value.trim().toUpperCase();
  const expiration = document.getElementById('cc-expiration').value;
  const shares = +document.getElementById('cc-shares').value || 100;
  const cost   = +document.getElementById('cc-cost').value;
  const win    = +document.getElementById('cc-window').value || 0.15;
  if (!symbol || !expiration || !cost) return;
  document.getElementById('cc-summary').textContent = 'scanning…';
  const params = { expiration, shares_owned: shares, cost_basis: cost, strike_window_pct: win };
  if (anchorStrike) params.anchor_strike = anchorStrike;
  const r = await api.ccScan(symbol, params);
  if (r.detail) { document.getElementById('cc-summary').textContent = r.detail; return; }
  document.getElementById('cc-summary').innerHTML =
    `<b>${r.symbol}</b> spot ${fmt.money(r.spot)} · ${r.shares_owned} shares @ ${fmt.money(r.cost_basis_per_share)} ·
     value ${fmt.money(r.current_position_value)} · unrealised
     <span class="${cls(r.current_unrealised_pl)}">${fmt.money(r.current_unrealised_pl)}</span> ·
     ${r.contracts_writable} contract(s) writable · ${r.days_to_expiry}d to ${r.expiration}` +
     (r.warning ? `<div class="text-amber-300 mt-1">${r.warning}</div>` : '');

  document.getElementById('cc-head').innerHTML = ccCols.map(c => `<th${grpClass(c)}>${c.label}</th>`).join('');
  document.getElementById('cc-body').innerHTML = (r.rows || []).map(row =>
    `<tr>${ccCols.map(c => `<td${grpClass(c)}>${c.f(row[c.k])}</td>`).join('')}</tr>`
  ).join('') || '<tr><td class="muted" colspan="14">No strikes matched. Widen the window %.</td></tr>';
}

document.getElementById('cc-symbol').addEventListener('change', e => loadExpirationsInto(e.target.value.toUpperCase(), 'cc-expiration'));
document.getElementById('cc-run').addEventListener('click', () => runCcScan());

// ---------- POSITIONS + ACCOUNT --------------------------------------------
const posCols = [
  { k: 'symbol', label: 'Symbol' },
  { k: 'leg',    label: 'Leg' },
  { k: 'quantity', label: 'Qty' },
  { k: 'strike',   label: 'Strike', f: v => fmt.money(v) },
  { k: 'expiration', label: 'Exp' },
  { k: 'days_to_expiry', label: 'DTE' },
  { k: 'premium',  label: 'Premium', f: v => fmt.money(v) },
  { k: 'cost_basis', label: 'Cost basis', f: v => fmt.money(v) },
  { k: 'live_price', label: 'Live', f: v => fmt.money(v) },
  { k: 'unrealised_pl', label: 'Unreal. P&L', f: v => v==null?'—':`<span class="${cls(v)}">${fmt.money(v)}</span>` },
];

let accountCash = 10000;

async function loadAccount() {
  try {
    const [s, sum] = await Promise.all([api.getSettings(), api.posSummary()]);
    accountCash = s.cash_balance ?? 10000;
    const cashInput = document.getElementById('acct-cash');
    if (document.activeElement !== cashInput) cashInput.value = accountCash;
    const card = (label, val, cl='') =>
      `<div class="metric"><div class="lbl">${label}</div><div class="text-lg font-semibold ${cl}">${val}</div></div>`;
    document.getElementById('acct-summary').innerHTML =
      card('Cash balance', fmt.money(sum.cash_balance)) +
      card('CSP cash reserved', fmt.money(sum.csp_cash_reserved)) +
      card('Free buying power', fmt.money(sum.free_buying_power), sum.free_buying_power < 0 ? 'neg' : 'pos') +
      card('Shares cost value', fmt.money(sum.shares_cost_value));
  } catch (e) { /* settings table may not exist on a very old db; ignored */ }
}

document.getElementById('acct-save').addEventListener('click', async () => {
  const v = +document.getElementById('acct-cash').value;
  if (!Number.isFinite(v)) return;
  await api.updateSettings({ cash_balance: v });
  accountCash = v;
  // Keep the CSP scanner's default investment in sync
  document.getElementById('csp-investment').value = v;
  loadAccount();
});

async function loadPositions() {
  await loadAccount();
  const rows = await api.positions();
  document.getElementById('pos-head').innerHTML = posCols.map(c => `<th>${c.label}</th>`).join('') + '<th>Action</th>';
  document.getElementById('pos-body').innerHTML = (rows || []).map(r => {
    const cells = posCols.map(c => `<td>${c.f ? c.f(r[c.k]) : (r[c.k] ?? '—')}</td>`).join('');
    // Shares rows get a "Sell CC" quick link; option rows just get "close".
    const action = r.leg === 'shares'
      ? `<button class="pill-buy mr-2" data-sellcc="${r.id}">Sell CC</button>`
      : '';
    return `<tr>${cells}<td>${action}<button class="text-rose-300" data-close="${r.id}">close</button></td></tr>`;
  }).join('') || '<tr><td class="muted">No open positions.</td></tr>';

  document.querySelectorAll('[data-close]').forEach(b =>
    b.addEventListener('click', async () => { await api.closePosition(b.dataset.close); loadPositions(); })
  );
  document.querySelectorAll('[data-sellcc]').forEach(b =>
    b.addEventListener('click', () => {
      const r = (rows || []).find(x => String(x.id) === b.dataset.sellcc);
      if (r) sellCcFromPosition(r);
    })
  );
}

// Jump straight from an owned-shares position into the CC manager, pre-loaded.
async function sellCcFromPosition(pos) {
  document.getElementById('cc-symbol').value = pos.symbol;
  await loadExpirationsInto(pos.symbol, 'cc-expiration');
  document.getElementById('cc-shares').value = pos.quantity;
  if (pos.cost_basis != null) document.getElementById('cc-cost').value = pos.cost_basis;
  document.getElementById('cc-window').value = '0.15';
  showTab('cc');
  runCcScan();
}

document.getElementById('pos-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const leg = fd.get('leg');
  const body = {
    leg,
    symbol: fd.get('symbol'),
    quantity: +fd.get('quantity'),
    strike: fd.get('strike') ? +fd.get('strike') : null,
    expiration: fd.get('expiration') || null,
  };
  const price = fd.get('price') ? +fd.get('price') : null;
  if (leg === 'shares') body.cost_basis = price; else body.premium = price;
  await api.addPosition(body);
  e.target.reset();
  loadPositions();
});

// ---------- WATCHLIST -------------------------------------------------------
const wlCols = [
  { k: 'symbol', label: 'Symbol' },
  { k: 'target_discount_pct', label: 'Discount %', f: v => fmt.pct(v, 1) },
  { k: 'iv_rank_min', label: 'IV Rank ≥', f: v => v==null?'—':v.toFixed(0) },
  { k: 'price_below', label: 'Alert <', f: v => v==null?'—':fmt.money(v) },
  { k: 'price_above', label: 'Alert >', f: v => v==null?'—':fmt.money(v) },
  { k: 'notes', label: 'Notes' },
];

async function loadWatchlist() {
  const rows = await api.watchlist();
  document.getElementById('wl-head').innerHTML = wlCols.map(c => `<th>${c.label}</th>`).join('') + '<th></th>';
  document.getElementById('wl-body').innerHTML = (rows || []).map(r =>
    `<tr>${wlCols.map(c => `<td>${c.f ? c.f(r[c.k]) : (r[c.k] ?? '—')}</td>`).join('')}<td><button class="text-rose-300" data-wldel="${r.id}">remove</button></td></tr>`
  ).join('') || '<tr><td class="muted">Watchlist empty.</td></tr>';
  document.querySelectorAll('[data-wldel]').forEach(b =>
    b.addEventListener('click', async () => { await api.delWatch(b.dataset.wldel); loadWatchlist(); })
  );
}

async function loadAlerts() {
  const box = document.getElementById('wl-alerts');
  box.innerHTML = '<div class="muted text-sm">checking alerts…</div>';
  try {
    const r = await api.alerts();
    if (!r.triggered || r.triggered.length === 0) {
      box.innerHTML = '<div class="card text-sm muted">No active alerts.</div>';
      return;
    }
    box.innerHTML = '<div class="card"><h3 class="card-title">Alerts</h3>' +
      r.triggered.map(t => `<div class="text-sm"><b>${t.symbol}</b> ${fmt.money(t.price)} — ${t.reasons.join(' · ')}</div>`).join('') +
      '</div>';
  } catch (e) { box.innerHTML = ''; }
}

document.getElementById('wl-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const body = {
    symbol: fd.get('symbol'),
    target_discount_pct: +fd.get('target_discount_pct') || 0.08,
    iv_rank_min: fd.get('iv_rank_min') ? +fd.get('iv_rank_min') : null,
    price_below: fd.get('price_below') ? +fd.get('price_below') : null,
    price_above: fd.get('price_above') ? +fd.get('price_above') : null,
  };
  await api.addWatch(body);
  e.target.reset();
  loadWatchlist();
});

// ---------- bootstrap -------------------------------------------------------
(async function init() {
  const h = await api.health().catch(() => ({}));
  document.getElementById('provider-pill').textContent = `data: ${h.provider || '?'}`;
  showTab('dashboard');
  loadExpirationsInto('AAPL', 'csp-expiration');
  loadExpirationsInto('RKLB', 'cc-expiration');
  loadDashboard();
  // Pull cash balance and use it as the CSP scanner's default investment size.
  try {
    const s = await api.getSettings();
    if (s && s.cash_balance != null) {
      accountCash = s.cash_balance;
      document.getElementById('csp-investment').value = s.cash_balance;
      if (s.default_discount_pct != null) document.getElementById('csp-discount').value = s.default_discount_pct;
    }
  } catch (_) {}
})();
