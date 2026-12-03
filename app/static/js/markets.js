/* Markets: breadth, movers and every NSE stock from the latest daily file (/api/stocks/market). */
(function () {
  'use strict';
  var SS = window.SS, $ = SS.$;
  var state = { sort: 'traded_value', q: '', page: 1 };
  var firstLoad = true, seq = 0;

  function cr(v) {
    if (v == null) return '–';
    if (v >= 1e7) return '₹' + SS.num(v / 1e7, v >= 1e9 ? 0 : 1) + ' cr';
    return '₹' + SS.num(v / 1e5, 1) + ' L';
  }
  function stockCell(r) {
    return '<a href="' + SS.learnUrl(r.symbol) + '" class="stock-cell"><strong>' + SS.esc(r.symbol) + '</strong>' +
      (r.series === 'BE' ? ' <span class="chip warn" title="Trade-for-trade: every trade must be settled by delivery">T2T</span>' : '') +
      '<span class="faint small">' + SS.esc(r.name) + '</span></a>';
  }

  function renderBreadth(b, asOf) {
    var t = b.total || 1;
    var seg = function (n, cls, label) {
      return n ? '<span class="' + cls + '" style="flex:' + n + '" title="' + label + ': ' + n + '"></span>' : '';
    };
    $('#breadth').innerHTML =
      '<div class="breadth-bar" role="img" aria-label="' + b.advances + ' stocks rose, ' + b.declines + ' fell, ' + b.unchanged + ' unchanged">' +
      seg(b.advances, 'b-up', 'Rose') + seg(b.unchanged, 'b-flat', 'Unchanged') + seg(b.declines, 'b-down', 'Fell') + '</div>' +
      '<div class="breadth-legend">' +
      '<span><i class="b-up"></i><strong class="num">' + b.advances.toLocaleString('en-IN') + '</strong> rose (' + Math.round(b.advances / t * 100) + '%)</span>' +
      '<span><i class="b-flat"></i><strong class="num">' + b.unchanged.toLocaleString('en-IN') + '</strong> unchanged</span>' +
      '<span><i class="b-down"></i><strong class="num">' + b.declines.toLocaleString('en-IN') + '</strong> fell (' + Math.round(b.declines / t * 100) + '%)</span>' +
      '</div>';
    var ratio = b.declines ? b.advances / b.declines : null;
    $('#breadthNote').textContent = ratio == null ? '' : 'Advance/decline ratio ' + ratio.toFixed(2) +
      (ratio >= 1.5 ? ' · a broad rise' : ratio <= 0.67 ? ' · a broad fall' : ' · mixed');
    var d = new Date(asOf + 'T00:00:00');
    $('#mkAsOf').textContent = 'Every stock listed on NSE at the close of ' +
      d.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) + '.';
  }

  function renderMovers(el, rows, kind) {
    if (!rows.length) { el.innerHTML = '<li class="faint small">No stocks</li>'; return; }
    el.innerHTML = rows.map(function (r, i) {
      var right = kind === 'traded'
        ? '<span class="num">' + cr(r.traded_value) + '</span><span class="num small ' + SS.dir(r.change_pct) + '">' + SS.pct(r.change_pct) + '</span>'
        : '<span class="num ' + SS.dir(r.change_pct) + '"><strong>' + SS.pct(r.change_pct) + '</strong></span><span class="num small faint">₹' + SS.num(r.close) + '</span>';
      return '<li class="reveal" style="--i:' + i + '"><a href="' + SS.learnUrl(r.symbol) + '">' +
        '<span class="mv-name"><strong>' + SS.esc(r.symbol) + '</strong><span class="faint small">' + SS.esc(r.name) + '</span></span>' +
        '<span class="mv-val">' + right + '</span></a></li>';
    }).join('');
  }

  function renderTable(d) {
    var tbody = $('#mkTable tbody');
    $('#mkCount').textContent = d.total.toLocaleString('en-IN') + (state.q ? ' match' + (d.total === 1 ? '' : 'es') : ' stocks');
    if (!d.rows.length) {
      tbody.innerHTML = '<tr><td colspan="7"><div class="empty-state">No stock matches “' + SS.esc(state.q) + '”.</div></td></tr>';
    } else {
      tbody.innerHTML = d.rows.map(function (r) {
        var range = r.low != null && r.high != null ? SS.num(r.low) + ' – ' + SS.num(r.high) : '–';
        return '<tr class="clickable" data-href="' + SS.learnUrl(r.symbol) + '">' +
          '<td>' + stockCell(r) + '</td>' +
          '<td class="num">' + SS.num(r.close) + '</td>' +
          '<td class="num ' + SS.dir(r.change_pct) + '">' + SS.arrow(r.change_pct) + ' ' + SS.pct(r.change_pct) + '</td>' +
          '<td class="num faint">' + range + '</td>' +
          '<td class="num">' + cr(r.traded_value) + '</td>' +
          '<td class="num">' + (r.delivery_pct == null ? '–' : SS.num(r.delivery_pct, 1) + '%') + '</td>' +
          '<td><button type="button" class="btn-icon" data-watch="' + SS.esc(r.symbol) + '" data-name="' + SS.esc(r.name) +
          '" aria-label="Add ' + SS.esc(r.symbol) + ' to watchlist" title="Add to watchlist"><i class="far fa-star" aria-hidden="true"></i></button></td>' +
          '</tr>';
      }).join('');
    }
    var p = $('#mkPager');
    p.innerHTML = d.pages > 1
      ? '<button type="button" class="btn btn-sm" data-page="' + (d.page - 1) + '"' + (d.page <= 1 ? ' disabled' : '') + ' aria-label="Previous page"><i class="fas fa-chevron-left" aria-hidden="true"></i></button>' +
        '<span>Page ' + d.page + ' of ' + d.pages + '</span>' +
        '<button type="button" class="btn btn-sm" data-page="' + (d.page + 1) + '"' + (d.page >= d.pages ? ' disabled' : '') + ' aria-label="Next page"><i class="fas fa-chevron-right" aria-hidden="true"></i></button>'
      : '';
  }

  function load() {
    var mine = ++seq;
    var url = '/api/stocks/market?per_page=25&page=' + state.page + '&sort=' + state.sort + '&q=' + encodeURIComponent(state.q);
    SS.api(url).then(function (d) {
      if (mine !== seq) return;
      if (firstLoad) {
        renderBreadth(d.breadth, d.as_of);
        renderMovers($('#mvGainers'), d.movers.gainers, 'gain');
        renderMovers($('#mvLosers'), d.movers.losers, 'loss');
        renderMovers($('#mvTraded'), d.movers.most_traded, 'traded');
        firstLoad = false;
      }
      renderTable(d);
    }).catch(function (e) {
      if (mine !== seq) return;
      var msg = (e.data && e.data.error) || 'Could not load market prices. Try again in a moment.';
      $('#mkTable tbody').innerHTML = '<tr><td colspan="7"><div class="notice notice-error">' + SS.esc(msg) + '</div></td></tr>';
      if (firstLoad) { $('#breadth').innerHTML = '<p class="faint small">' + SS.esc(msg) + '</p>'; }
    });
  }

  $('#mkSort').addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-sort]');
    if (!btn) return;
    Array.prototype.forEach.call(this.querySelectorAll('button'), function (b) {
      b.setAttribute('aria-selected', b === btn ? 'true' : 'false');
    });
    state.sort = btn.dataset.sort; state.page = 1; load();
  });
  $('#mkSearch').addEventListener('input', SS.debounce(function () {
    state.q = this.value.trim(); state.page = 1; load();
  }, 250));
  $('#mkPager').addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-page]');
    if (!btn || btn.disabled) return;
    state.page = +btn.dataset.page; load();
    $('#mkTable').closest('.card-scroll').scrollTop = 0;
  });
  $('#mkTable').addEventListener('click', function (e) {
    var watch = e.target.closest('button[data-watch]');
    if (watch) {
      e.stopPropagation();
      watch.disabled = true;
      SS.api('/api/watchlist/add', { method: 'POST', body: { stock_symbol: watch.dataset.watch, company_name: watch.dataset.name } })
        .then(function () {
          watch.innerHTML = '<i class="fas fa-star" aria-hidden="true"></i>';
          watch.setAttribute('aria-label', watch.dataset.watch + ' is on your watchlist');
          SS.toast(watch.dataset.watch + ' added to your watchlist', 'good');
        })
        .catch(function (err) {
          watch.disabled = false;
          SS.toast((err.data && (err.data.error || err.data.message)) || 'Could not add to watchlist', 'bad');
        });
      return;
    }
    if (e.target.closest('a')) return;
    var row = e.target.closest('tr[data-href]');
    if (row) location.href = row.dataset.href;
  });

  load();
})();
