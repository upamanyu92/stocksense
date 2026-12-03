/* StockSense Portfolio: holdings at today's prices, allocation, calculated risk facts, trades, AI review, import. */
(function () {
  'use strict';
  var SS = window.SS, $ = SS.$, $$ = SS.$$, esc = SS.esc;
  var holdings = [], sortKey = 'current_value', sortDir = -1, filter = '';

  // ------------------------------------------------------------ holdings + summary
  function dayMove(h) {
    if (!h.price_available || h.day_change_pct == null) return 0;
    return h.quantity * (h.price - h.price / (1 + h.day_change_pct / 100));
  }

  function renderSummary(s) {
    var total = s.total_current_value || 0;
    var day = holdings.reduce(function (sum, h) { return sum + dayMove(h); }, 0);
    var prev = total - day;
    SS.countUp($('#sValue'), total, function (x) { return SS.inr(x, { whole: true }); });
    SS.countUp($('#sInvested'), s.total_invested || 0, function (x) { return SS.inr(x, { whole: true }); });
    var pnl = $('#sPnl'); pnl.className = 'value ' + SS.dir(s.total_pnl);
    SS.countUp(pnl, s.total_pnl || 0, function (x) { return SS.inr(x, { whole: true, signed: true }); });
    $('#sPnlPct').innerHTML = '<span class="' + SS.dir(s.pnl_percent) + '">' + SS.pct(s.pnl_percent) + '</span> on the money invested';
    var dayEl = $('#sDay'); dayEl.className = 'value ' + SS.dir(day);
    SS.countUp(dayEl, day, function (x) { return SS.inr(x, { whole: true, signed: true }); });
    $('#sDayPct').innerHTML = prev > 0 ? '<span class="' + SS.dir(day) + '">' + SS.pct(day / prev * 100) + '</span> since the previous close' : '&nbsp;';
    $('#sCount').textContent = (s.holdings_count || 0) + ' holdings';
    var dates = holdings.map(function (h) { return h.as_of; }).filter(Boolean).sort();
    if (dates.length) $('#pfAsOf').textContent = 'Valued at closing prices as of ' + new Date(dates[dates.length - 1] + 'T00:00:00').toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) + '.';
  }

  function renderHoldings() {
    var body = $('#holdTable tbody');
    if (!holdings.length) {
      body.innerHTML = '<tr><td colspan="9"><div class="empty-state"><i class="fas fa-file-import" aria-hidden="true"></i>' +
        '<p>No holdings yet. Import your broker\'s holdings statement or add a trade.</p>' +
        '<button type="button" class="btn-accent btn-sm" data-dialog="importDialog">Import statement</button></div></td></tr>';
      return;
    }
    var total = holdings.reduce(function (s, h) { return s + (h.current_value || 0); }, 0);
    var rows = holdings.filter(function (h) {
      return !filter || (h.stock_symbol + ' ' + (h.company_name || '')).toLowerCase().indexOf(filter) !== -1;
    }).sort(function (a, b) {
      var x = a[sortKey], y = b[sortKey];
      if (typeof x === 'string' || typeof y === 'string') return String(x || '').localeCompare(String(y || '')) * sortDir;
      return ((x == null ? -Infinity : x) - (y == null ? -Infinity : y)) * sortDir;
    });
    body.innerHTML = rows.map(function (h) {
      var w = total ? (h.current_value / total) * 100 : 0;
      return '<tr class="clickable" tabindex="0" data-href="' + esc(SS.learnUrl(h.stock_symbol)) + '">' +
        '<td><span class="sym">' + esc(SS.cleanSymbol(h.stock_symbol)) + '</span><span class="sub" title="' + esc(h.company_name) + '">' + esc(h.company_name || '') + '</span></td>' +
        '<td class="num">' + SS.num(h.quantity, h.quantity % 1 ? 2 : 0) + '</td>' +
        '<td class="num">' + SS.inr(h.avg_buy_price) + '</td>' +
        '<td class="num">' + (h.price_available ? SS.inr(h.price) : '<span class="faint" title="No price data for this symbol">no data</span>') + '</td>' +
        '<td class="num ' + SS.dir(h.day_change_pct) + '">' + (h.price_available ? SS.pct(h.day_change_pct) : '') + '</td>' +
        '<td class="num">' + SS.inr(h.current_value, { whole: true }) + '<span class="sub">' + w.toFixed(1) + '% of total</span></td>' +
        '<td class="num ' + SS.dir(h.pnl) + '">' + SS.inr(h.pnl, { whole: true, signed: true }) + '<span class="sub ' + SS.dir(h.pnl) + '">' + SS.pct(h.pnl_percent, 1) + '</span></td>' +
        '<td class="spark-cell">' + (h.price_available ? SS.spark(h.spark) : '') + '</td>' +
        '<td class="num"><button type="button" class="btn-icon" data-del-holding="' + esc(h.id) + '" data-name="' + esc(SS.cleanSymbol(h.stock_symbol)) + '" aria-label="Remove ' + esc(SS.cleanSymbol(h.stock_symbol)) + '"><i class="fas fa-trash-can" aria-hidden="true"></i></button></td></tr>';
    }).join('') || '<tr><td colspan="9" class="muted">No holdings match “' + esc(filter) + '”.</td></tr>';
    $$('#holdTable th button.sort').forEach(function (b) {
      var on = b.getAttribute('data-sort') === sortKey;
      b.closest('th').setAttribute('aria-sort', on ? (sortDir > 0 ? 'ascending' : 'descending') : 'none');
      b.innerHTML = esc(b.textContent.replace(/ [▲▼]$/, '')) + (on ? (sortDir > 0 ? ' ▲' : ' ▼') : '');
    });
  }

  function renderAllocation() {
    var total = holdings.reduce(function (s, h) { return s + (h.current_value || 0); }, 0);
    if (!holdings.length || !total) { $('#allocStocks').innerHTML = $('#allocPnl').innerHTML = '<p class="muted">No holdings yet.</p>'; return; }
    var byValue = holdings.slice().sort(function (a, b) { return b.current_value - a.current_value; });
    $('#allocStocks').innerHTML = byValue.map(function (h) {
      var w = h.current_value / total * 100;
      return '<div class="alloc-row"><span class="name">' + esc(SS.cleanSymbol(h.stock_symbol)) + '</span><div class="bar"><span style="width:' + w.toFixed(1) + '%"></span></div><span class="num">' + w.toFixed(1) + '%</span></div>';
    }).join('');
    var byPnl = holdings.slice().sort(function (a, b) { return (b.pnl || 0) - (a.pnl || 0); });
    var maxAbs = Math.max.apply(null, byPnl.map(function (h) { return Math.abs(h.pnl || 0); })) || 1;
    $('#allocPnl').innerHTML = byPnl.map(function (h) {
      var w = Math.abs(h.pnl || 0) / maxAbs * 100, good = (h.pnl || 0) >= 0;
      return '<div class="alloc-row"><span class="name">' + esc(SS.cleanSymbol(h.stock_symbol)) + '</span><div class="bar"><span style="width:' + w.toFixed(1) + '%;background:var(' + (good ? '--good' : '--bad') + ')"></span></div>' +
        '<span class="num ' + SS.dir(h.pnl) + '">' + SS.inr(h.pnl, { compact: true, signed: true, whole: true }) + '</span></div>';
    }).join('');
  }

  function load(showToast) {
    var btn = $('#refreshBtn');
    btn.disabled = true;
    return SS.api('/api/portfolio/refresh-prices', { method: 'POST', body: {} }).then(function (d) {
      holdings = d.holdings || [];
      renderSummary(d.summary || {});
      renderHoldings();
      renderAllocation();
      if (showToast) SS.toast('Prices refreshed', 'good');
      var missing = holdings.filter(function (h) { return !h.price_available; }).length;
      if (missing && showToast !== false) SS.toast(missing + ' holding(s) have no price data and keep their last value', 'info');
    }).catch(function (err) {
      $('#holdTable tbody').innerHTML = '<tr><td colspan="9" class="muted">Could not load holdings: ' + esc(err.message) + '</td></tr>';
    }).then(function () { btn.disabled = false; });
  }

  // ------------------------------------------------------------ risk facts
  function loadRisk() {
    var box = $('#riskBox');
    return SS.api('/api/portfolio/facts').then(function (d) {
      var f = d.facts;
      if (!f || !f.holdings_count) { box.innerHTML = '<p class="muted">Add holdings to see how concentrated your portfolio is.</p>'; return; }
      var tone = f.concentration === 'High' ? 'chip-bad' : f.concentration === 'Moderate' ? 'chip-warn' : 'chip-good';
      box.innerHTML = '<div class="facts">' +
        '<div class="stat"><div class="label">Concentration</div><div class="value"><span class="chip ' + tone + '" style="font-size:1rem;height:32px">' + esc(f.concentration) + '</span></div><div class="sub">based on the weights below</div></div>' +
        '<div class="stat"><div class="label">Spread like</div><div class="value">' + esc(f.effective_holdings) + '</div><div class="sub">equal holdings (of ' + esc(f.holdings_count) + ')</div></div>' +
        '<div class="stat"><div class="label">Largest holding</div><div class="value">' + esc(f.largest_weight_percent) + '%</div><div class="sub">of money invested</div></div>' +
        '<div class="stat"><div class="label">Below buy price</div><div class="value">' + esc(f.losing_holdings) + '</div><div class="sub">' + esc(f.deep_losses.length) + ' down 30% or more</div></div></div>' +
        '<ul class="flag-list">' + (f.risk_flags.length ? f.risk_flags.map(function (x) {
          return '<li><i class="fas fa-triangle-exclamation" aria-hidden="true"></i><span>' + esc(x) + '</span></li>';
        }).join('') : '<li class="ok"><i class="fas fa-circle-check" aria-hidden="true"></i><span>No major concentration or loss warnings.</span></li>') + '</ul>' +
        '<p class="faint small" style="margin:12px 0 0">Calculated from your holdings; no AI involved. "Spread like N equal holdings" is 1 ÷ the sum of squared weights.</p>';
    }).catch(function () { box.innerHTML = '<p class="muted">Risk facts are unavailable.</p>'; });
  }

  // ------------------------------------------------------------ trades
  function loadTrades() {
    var body = $('#tradeTable tbody');
    return SS.api('/api/portfolio/transactions?limit=200').then(function (d) {
      var t = d.transactions || [];
      body.innerHTML = t.length ? t.map(function (x) {
        var src = x.source === 'holdings_statement' ? 'Statement' : x.source === 'manual' ? 'Manual' : String(x.source || '').replace('_import', ' file');
        return '<tr><td class="num" style="text-align:left">' + esc(x.transaction_date) + '</td>' +
          '<td><span class="chip ' + (x.transaction_type === 'SELL' ? 'chip-bad' : 'chip-good') + '">' + esc(x.transaction_type) + '</span></td>' +
          '<td><span class="sym">' + esc(SS.cleanSymbol(x.stock_symbol)) + '</span></td>' +
          '<td class="num">' + SS.num(x.quantity, x.quantity % 1 ? 2 : 0) + '</td><td class="num">' + SS.inr(x.price) + '</td>' +
          '<td class="faint">' + esc(src) + '</td>' +
          '<td class="num"><button type="button" class="btn-icon" data-del-trade="' + esc(x.id) + '" aria-label="Delete trade"><i class="fas fa-trash-can" aria-hidden="true"></i></button></td></tr>';
      }).join('') : '<tr><td colspan="7"><div class="empty-state"><p>No trades recorded yet.</p></div></td></tr>';
    }).catch(function () { body.innerHTML = '<tr><td colspan="7" class="muted">Trades are unavailable.</td></tr>'; });
  }

  // ------------------------------------------------------------ AI review
  function mdLite(text) {
    return esc(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  }
  function runReview(kind) {
    $$('#aiKinds button').forEach(function (b) { b.setAttribute('aria-selected', b.getAttribute('data-kind') === kind ? 'true' : 'false'); });
    var out = $('#aiOutput');
    out.innerHTML = '<span class="typing"><span></span><span></span><span></span></span> Writing the review…';
    $('#aiMeta').textContent = '';
    SS.api('/api/settings/portfolio-analysis', { method: 'POST', body: { type: kind } }).then(function (d) {
      out.innerHTML = mdLite(d.analysis || 'No review available.');
      var by = d.model_used === 'none' ? '' : d.model_used && /template/i.test(d.model_used) ? 'Calculated template' : 'Written by Claude from calculated facts';
      $('#aiMeta').textContent = by + (d.cached ? ' · saved earlier' : '');
    }).catch(function (err) { out.textContent = 'The review failed: ' + err.message; });
  }

  // ------------------------------------------------------------ dialogs
  function openDialog(id) { var d = document.getElementById(id); if (d && !d.open) d.showModal(); }

  function initImport() {
    var input = $('#importFile'), zone = $('#dropZone'), btn = $('#importBtn'), result = $('#importResult'), file = null;
    function pick(f) {
      file = f || null;
      $('#dropName').textContent = file ? file.name : '.xlsx, .xls or .csv, up to 10 MB';
      btn.disabled = !file;
      result.innerHTML = '';
    }
    input.addEventListener('change', function () { pick(input.files[0]); });
    ['dragenter', 'dragover'].forEach(function (ev) { zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.add('over'); }); });
    ['dragleave', 'drop'].forEach(function (ev) { zone.addEventListener(ev, function (e) { e.preventDefault(); zone.classList.remove('over'); }); });
    zone.addEventListener('drop', function (e) { if (e.dataTransfer.files[0]) pick(e.dataTransfer.files[0]); });
    btn.addEventListener('click', function () {
      if (!file) return;
      var fd = new FormData(); fd.append('file', file);
      var url = /\.csv$/i.test(file.name) ? '/api/portfolio/import/csv' : '/api/portfolio/import/xlsx';
      btn.disabled = true; btn.innerHTML = '<i class="fas fa-spinner fa-spin" aria-hidden="true"></i>Importing…';
      SS.api(url, { method: 'POST', body: fd }).then(function (d) {
        var holdingsKind = d.kind === 'holdings';
        var problems = (d.errors || []).map(function (e) { return '<li>' + esc(e.error) + '</li>'; }).join('');
        result.innerHTML = '<div class="notice notice-success"><i class="fas fa-circle-check" aria-hidden="true"></i> ' +
          esc(d.imported) + (holdingsKind ? ' holdings imported from the statement as on ' + esc(d.as_of) + '.' : ' trades imported.') + '</div>' +
          (problems ? '<div class="notice notice-warning">Not imported:<ul>' + problems + '</ul></div>' : '');
        SS.toast('Import finished', 'good');
        load(false); loadTrades(); loadRisk();
      }).catch(function (err) {
        var problems = ((err.data && err.data.errors) || []).map(function (e) { return '<li>' + esc(e.error) + '</li>'; }).join('');
        result.innerHTML = '<div class="notice notice-error">' + esc(err.message) + (problems ? '<ul>' + problems + '</ul>' : '') + '</div>';
      }).then(function () { btn.disabled = !file; btn.innerHTML = '<i class="fas fa-upload" aria-hidden="true"></i>Import'; });
    });
  }

  function initTrade() {
    var form = $('#tradeForm');
    form.date.value = new Date().toISOString().slice(0, 10);
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var body = {
        stock_symbol: SS.cleanSymbol(form.symbol.value.trim().toUpperCase()),
        transaction_type: form.querySelector('input[name=type]:checked').value,
        quantity: Number(form.quantity.value), price: Number(form.price.value), transaction_date: form.date.value
      };
      SS.api('/api/portfolio/transactions', { method: 'POST', body: body }).then(function () {
        $('#tradeDialog').close();
        form.reset(); form.date.value = new Date().toISOString().slice(0, 10);
        SS.toast(body.transaction_type === 'SELL' ? 'Sale recorded' : 'Purchase recorded', 'good');
        load(false); loadTrades(); loadRisk();
      }).catch(function (err) { SS.toast(err.message, 'bad'); });
    });
  }

  // ------------------------------------------------------------ start
  function start() {
    SS.tabs($('#pfTabs'), function (id) {
      $('#holdFilter').hidden = id !== 'tabHoldings';
      if (id === 'tabRisk') loadRisk();
      if (id === 'tabTrades') loadTrades();
      if (id === 'tabAi' && !$('#aiOutput').getAttribute('data-ran')) { $('#aiOutput').setAttribute('data-ran', '1'); runReview('summary'); }
    });
    $('#aiKinds').addEventListener('click', function (e) { var b = e.target.closest('button[data-kind]'); if (b) runReview(b.getAttribute('data-kind')); });
    $('#holdFilter').addEventListener('input', SS.debounce(function (e) { filter = e.target.value.trim().toLowerCase(); renderHoldings(); }, 120));
    $('#holdTable thead').addEventListener('click', function (e) {
      var b = e.target.closest('button.sort'); if (!b) return;
      var k = b.getAttribute('data-sort');
      sortDir = k === sortKey ? -sortDir : (k === 'stock_symbol' ? 1 : -1); sortKey = k; renderHoldings();
    });
    $('#holdTable').addEventListener('click', function (e) {
      var del = e.target.closest('[data-del-holding]');
      if (del) {
        e.stopPropagation();
        if (!window.confirm('Remove ' + del.getAttribute('data-name') + ' from your portfolio? Its trades stay in the Trades tab.')) return;
        SS.api('/api/portfolio/holdings/' + encodeURIComponent(del.getAttribute('data-del-holding')), { method: 'DELETE' })
          .then(function () { SS.toast('Holding removed', 'good'); load(false); loadRisk(); }).catch(function (err) { SS.toast(err.message, 'bad'); });
        return;
      }
      var row = e.target.closest('tr[data-href]'); if (row) window.location.href = row.getAttribute('data-href');
    });
    $('#holdTable').addEventListener('keydown', function (e) { var row = e.target.closest('tr[data-href]'); if (row && e.key === 'Enter') window.location.href = row.getAttribute('data-href'); });
    $('#tradeTable').addEventListener('click', function (e) {
      var del = e.target.closest('[data-del-trade]'); if (!del) return;
      if (!window.confirm('Delete this trade? The holding is recalculated from the remaining trades.')) return;
      SS.api('/api/portfolio/transactions/' + encodeURIComponent(del.getAttribute('data-del-trade')), { method: 'DELETE' })
        .then(function () { SS.toast('Trade deleted', 'good'); loadTrades(); load(false); }).catch(function (err) { SS.toast(err.message, 'bad'); });
    });
    document.addEventListener('click', function (e) { var b = e.target.closest('[data-dialog]'); if (b) openDialog(b.getAttribute('data-dialog')); });
    $('#refreshBtn').addEventListener('click', function () { load(true); });
    initImport();
    initTrade();
    load(false);
    if (location.hash === '#import') openDialog('importDialog');
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
