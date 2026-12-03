/* StockSense Home: market pulse, portfolio snapshot, watchlist with live prices, latest screener picks. */
(function () {
  'use strict';
  var SS = window.SS, $ = SS.$, esc = SS.esc;
  var REFRESH_MS = 120000;
  var lastPrices = {};

  function greet() {
    var h = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hour12: false, timeZone: 'Asia/Kolkata' }).format(new Date()));
    var part = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
    var el = $('#greeting');
    el.textContent = el.textContent.replace(/^Welcome/, part);
  }

  function prettyDate(iso) {
    if (!iso) return '';
    var d = new Date(iso + 'T00:00:00');
    return d.toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' });
  }

  // ------------------------------------------------------------ market pulse
  function renderPulse(list) {
    var ok = list.filter(function (i) { return i.available; });
    $('#pulse').innerHTML = list.map(function (i) {
      if (!i.available) return '<div class="pulse-tile"><span class="pulse-name">' + esc(i.name) + '</span><span class="faint small">No data right now</span></div>';
      return '<div class="pulse-tile"><span class="pulse-name">' + esc(i.name) + '</span>' +
        '<span class="pulse-value num">' + SS.num(i.value) + '</span>' +
        '<span class="pulse-chg ' + SS.dir(i.p_change) + '">' + SS.arrow(i.p_change) + ' ' + SS.num(Math.abs(i.change)) + ' (' + SS.pct(i.p_change) + ')</span>' +
        SS.spark(i.spark) + '</div>';
    }).join('');
    var asOf = ok.length ? ok[0].as_of : null;
    $('#pulseAsOf').textContent = asOf ? 'Close on ' + prettyDate(asOf) + ' · last 30 days' : 'No data';
    var up = ok.filter(function (i) { return i.p_change > 0; }).length;
    if (ok.length) {
      $('#asOf').textContent = up === ok.length ? 'All three indices are up today.' : up === 0 ? 'All three indices are down today.'
        : up + ' of ' + ok.length + ' indices are up today.';
    }
  }

  // ------------------------------------------------------------ portfolio snapshot
  function renderPortfolio(d) {
    var box = $('#pfSnapshot'), s = d.summary || {}, hs = d.holdings || [];
    if (!hs.length) {
      box.innerHTML = '<div class="empty-state"><i class="fas fa-file-import" aria-hidden="true"></i><p>Import your broker\'s holdings statement to see value, profit and risk here.</p>' +
        '<a class="btn-accent btn-sm" href="/portfolio#import">Import statement</a></div>';
      return;
    }
    var day = hs.reduce(function (sum, h) {
      if (!h.price_available || h.day_change_pct == null) return sum;
      var prev = h.price / (1 + h.day_change_pct / 100);
      return sum + h.quantity * (h.price - prev);
    }, 0);
    var total = s.total_current_value || 0;
    var top = hs.slice().sort(function (a, b) { return (b.current_value || 0) - (a.current_value || 0); }).slice(0, 3);
    box.innerHTML = '<div class="pf-value num" id="pfValue">₹0</div>' +
      '<div class="pf-line"><span>Overall <b class="' + SS.dir(s.total_pnl) + '">' + SS.inr(s.total_pnl, { signed: true, whole: true }) + ' (' + SS.pct(s.pnl_percent, 1) + ')</b></span>' +
      '<span>Today <b class="' + SS.dir(day) + '">' + SS.inr(day, { signed: true, whole: true }) + '</b></span>' +
      '<span>' + esc(s.holdings_count) + ' holdings</span></div>' +
      '<div class="weights">' + top.map(function (h) {
        var w = total ? (h.current_value / total) * 100 : 0;
        return '<div class="weight-row"><span class="name" title="' + esc(h.company_name) + '">' + esc(SS.cleanSymbol(h.stock_symbol)) + '</span>' +
          '<div class="bar"><span style="width:' + w.toFixed(1) + '%"></span></div><span class="num">' + w.toFixed(0) + '%</span></div>';
      }).join('') + '</div>';
    SS.countUp($('#pfValue'), total, function (x) { return SS.inr(x, { whole: true }); });
  }

  function loadPortfolio() {
    return SS.api('/api/portfolio/refresh-prices', { method: 'POST', body: {} }).then(renderPortfolio).catch(function () {
      $('#pfSnapshot').innerHTML = '<p class="muted">Could not load your portfolio.</p>';
    });
  }

  // ------------------------------------------------------------ watchlist
  var watch = [];

  function renderWatch(quotes) {
    var body = $('#wlTable tbody');
    if (!watch.length) {
      body.innerHTML = '<tr><td colspan="5"><div class="empty-state"><i class="fas fa-eye" aria-hidden="true"></i>' +
        '<p>Add stocks you want to follow. Prices, today\'s move and a 30-day line show up here.</p></div></td></tr>';
      return;
    }
    body.innerHTML = watch.map(function (w) {
      var sym = String(w.stock_symbol || '').toUpperCase(), q = (quotes || {})[sym] || {};
      var flash = '';
      if (q.price != null && lastPrices[sym] != null && q.price !== lastPrices[sym]) flash = q.price > lastPrices[sym] ? ' flash-up' : ' flash-down';
      if (q.price != null) lastPrices[sym] = q.price;
      return '<tr class="clickable' + flash + '" data-href="' + esc(SS.learnUrl(sym)) + '" tabindex="0">' +
        '<td><span class="sym">' + esc(SS.cleanSymbol(sym)) + '</span><span class="sub">' + esc(w.company_name || '') + '</span></td>' +
        '<td class="num">' + (q.available ? SS.inr(q.price) : quotes ? '<span class="faint">no data</span>' : '<span class="skeleton" style="display:inline-block;width:60px"></span>') + '</td>' +
        '<td class="num ' + SS.dir(q.change_pct) + '">' + (q.available ? SS.pct(q.change_pct) : '') + '</td>' +
        '<td class="spark-cell">' + (q.available ? SS.spark(q.spark) : '') + '</td>' +
        '<td class="num"><button type="button" class="btn-icon" data-remove="' + esc(sym) + '" aria-label="Remove ' + esc(SS.cleanSymbol(sym)) + ' from watchlist"><i class="fas fa-xmark" aria-hidden="true"></i></button></td></tr>';
    }).join('');
  }

  function loadQuotes() {
    if (!watch.length) return Promise.resolve();
    var syms = watch.map(function (w) { return w.stock_symbol; }).join(',');
    return SS.api('/api/stocks/quotes?symbols=' + encodeURIComponent(syms)).then(function (d) { renderWatch(d.quotes || {}); })
      .catch(function () { renderWatch({}); });
  }

  function loadWatchlist() {
    return SS.api('/api/watchlist/').then(function (d) {
      watch = d.watchlist || [];
      renderWatch(null);
      return loadQuotes();
    }).catch(function () { $('#wlTable tbody').innerHTML = '<tr><td colspan="5" class="muted">Could not load your watchlist.</td></tr>'; });
  }

  function initWatchTable() {
    var table = $('#wlTable');
    table.addEventListener('click', function (e) {
      var rm = e.target.closest('[data-remove]');
      if (rm) {
        e.stopPropagation();
        var sym = rm.getAttribute('data-remove');
        SS.api('/api/watchlist/remove', { method: 'POST', body: { stock_symbol: sym } }).then(function () {
          SS.toast(SS.cleanSymbol(sym) + ' removed from your watchlist', 'good');
          watch = watch.filter(function (w) { return String(w.stock_symbol).toUpperCase() !== sym; });
          loadQuotes(); if (!watch.length) renderWatch({});
        }).catch(function (err) { SS.toast(err.message, 'bad'); });
        return;
      }
      var row = e.target.closest('tr[data-href]');
      if (row) window.location.href = row.getAttribute('data-href');
    });
    table.addEventListener('keydown', function (e) {
      var row = e.target.closest('tr[data-href]');
      if (row && e.key === 'Enter') window.location.href = row.getAttribute('data-href');
    });
  }

  // add-to-watchlist search
  function initWatchSearch() {
    var input = $('#wlSearch'), list = $('#wlResults'), results = [], active = -1, seq = 0;
    function close() { list.hidden = true; input.setAttribute('aria-expanded', 'false'); active = -1; }
    function render() {
      list.innerHTML = results.map(function (r, i) {
        return '<li role="option" id="wl' + i + '" data-i="' + i + '" aria-selected="' + (i === active) + '">' + esc(r.company_name || r.security_id) +
          '<small>' + esc(SS.cleanSymbol(r.security_id)) + ' · ' + (r.exchange === 'BSE' ? 'BSE' : 'NSE') + '</small></li>';
      }).join('') || '<li aria-disabled="true">No matches</li>';
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
      input.setAttribute('aria-activedescendant', active >= 0 ? 'wl' + active : '');
    }
    function add(r) {
      var sym = SS.cleanSymbol(r.security_id).toUpperCase();
      close(); input.value = '';
      SS.api('/api/watchlist/add', { method: 'POST', body: { stock_symbol: sym, company_name: r.company_name || sym } }).then(function () {
        SS.toast(sym + ' added to your watchlist', 'good');
        loadWatchlist();
      }).catch(function (err) { SS.toast(err.message, 'bad'); });
    }
    var search = SS.debounce(function () {
      var q = input.value.trim(), mine = ++seq;
      if (q.length < 2) { close(); return; }
      SS.api('/api/stocks/search?q=' + encodeURIComponent(q)).then(function (d) {
        if (mine !== seq) return;
        var seen = {};
        results = (d.results || []).filter(function (r) {
          var k = SS.cleanSymbol(r.security_id).replace(/\.BO$/i, '');
          if (seen[k]) return false; seen[k] = 1; return true;
        }).slice(0, 6);
        active = results.length ? 0 : -1;
        render();
      }).catch(close);
    }, 220);
    input.addEventListener('input', search);
    input.addEventListener('keydown', function (e) {
      if (list.hidden) return;
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (!results.length) return;
        active = (active + (e.key === 'ArrowDown' ? 1 : results.length - 1)) % results.length; render();
      } else if (e.key === 'Enter') { e.preventDefault(); if (results[active]) add(results[active]); }
      else if (e.key === 'Escape') close();
    });
    list.addEventListener('mousedown', function (e) {
      var li = e.target.closest('li[data-i]');
      if (li) { e.preventDefault(); add(results[Number(li.getAttribute('data-i'))]); }
    });
    input.addEventListener('blur', function () { setTimeout(close, 120); });
  }

  // ------------------------------------------------------------ screener picks
  function loadPicks() {
    var box = $('#screenerPicks');
    return SS.api('/api/screener/latest').then(function (d) {
      var r = d.result;
      if (!r || !r.top || !r.top.length) {
        box.innerHTML = '<div class="empty-state"><i class="fas fa-filter" aria-hidden="true"></i><p>No screen has been run yet.</p></div>';
        return;
      }
      box.innerHTML = '<p class="faint small" style="margin:0 0 8px">Small caps where earnings, momentum and buying all agree · ' + esc(prettyDate(r.as_of)) + '</p>' +
        '<ol class="picks">' + r.top.slice(0, 5).map(function (s, i) {
          return '<li><a href="' + esc(SS.learnUrl(s.symbol)) + '"><span class="rank">' + (i + 1) + '</span>' +
            '<span class="name"><b>' + esc(s.symbol) + '</b><small>' + esc(s.name) + '</small></span>' +
            '<span class="score-pill" title="Combined score out of 100">' + Math.round(s.judgement.composite) + '</span></a></li>';
        }).join('') + '</ol>';
    }).catch(function () { box.innerHTML = '<p class="muted">Screener results are unavailable.</p>'; });
  }

  // ------------------------------------------------------------ start
  function start() {
    greet();
    (SS.indices || SS.loadIndices()).then(renderPulse).catch(function () { $('#pulse').innerHTML = '<p class="muted">Market data is unavailable right now.</p>'; });
    document.addEventListener('visibilitychange', function () { if (!document.hidden && SS.indices) SS.indices.then(renderPulse); });
    initWatchTable();
    initWatchSearch();
    loadPortfolio();
    loadWatchlist();
    loadPicks();
    setInterval(function () {
      if (document.hidden) return;
      loadQuotes();
      if (SS.indices) SS.indices.then(renderPulse);
    }, REFRESH_MS);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
