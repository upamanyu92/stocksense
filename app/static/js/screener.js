/* StockSense small-cap screener page. All numbers come from /api/screener/latest; nothing is calculated here. */
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };
  var pct = function (v, d) { return v == null ? '–' : (v >= 0 ? '+' : '') + (v * 100).toFixed(d || 0) + '%'; };
  var rupees = function (v) { return v == null ? '–' : '₹' + Number(v).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
  var crore = function (v) { return v == null ? '–' : '₹' + Math.round(v / 1e7).toLocaleString('en-IN') + ' cr'; };
  var CHART_TITLES = {
    'family_scores.png': 'Family scores for the top picks',
    'prices.png': 'Last year of prices with 50/200-day averages and the stop level',
    'delivery.png': 'Delivery % each session',
    'industries.png': 'Top picks by industry',
    'market_cap.png': 'Market value of each top pick',
    'backtest.png': 'Picks minus random baskets, each period'
  };

  function scoreCell(v) {
    if (v == null) return '<td class="num"><span class="score" title="not enough data">–</span></td>';
    var alpha = (0.08 + 0.5 * Math.max(0, Math.min(100, Number(v) || 0)) / 100).toFixed(2);
    return '<td class="num"><span class="score" style="background: rgba(59,130,246,' + alpha + ')">' + esc(Math.round(Number(v))) + '</span></td>';
  }

  function tabButton(panelId) { return document.querySelector('#scTabs [data-tab="' + panelId + '"]'); }

  function api(url, opts) {
    return fetch(url, Object.assign({ credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } }, opts || {}))
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok || data.success === false) throw new Error(data.error || ('Request failed (' + res.status + ')'));
          return data;
        });
      });
  }

  function renderStats(r) {
    var kept = r.top.length + r.also_kept_count;
    var items = [
      [r.universe_count, 'stocks in the ' + r.index + ' list'],
      [r.survivors_count, 'passed the hard filters'],
      [kept, 'had enough signals agreeing'],
      [r.top.length, 'top picks']
    ];
    $('stats').innerHTML = items.map(function (x) {
      return '<div class="stat"><div class="label">' + esc(x[1]) + '</div><div class="value num">' + esc(x[0]) + '</div></div>';
    }).join('');
  }

  function renderCheck(bt) {
    var box = $('checkBox');
    if (!bt) {
      box.innerHTML = '<h2 class="card-title" id="checkTitle">Does it beat random picks?</h2><p class="faint small">The random-basket check did not run for this screen.</p>';
      return;
    }
    var lo = bt.excess_95ci[0], hi = bt.excess_95ci[1];
    var tone = lo > 0 ? 'good' : (hi < 0 ? 'bad' : 'neutral');
    box.innerHTML = '<h2 class="card-title" id="checkTitle">Does it beat random picks?</h2>' +
      '<div class="verdict ' + tone + '"><i class="fas ' + (tone === 'good' ? 'fa-circle-check' : tone === 'bad' ? 'fa-circle-xmark' : 'fa-scale-balanced') + '" aria-hidden="true"></i><div>' +
      '<p style="margin:0 0 4px"><strong>' + esc(bt.verdict) + '</strong></p>' +
      '<p class="muted" style="margin:0 0 6px">Over ' + esc(bt.period_count) + ' periods of ' + esc(bt.hold_days) + ' trading days, the price-signal picks returned ' +
      esc(pct(bt.mean_excess_vs_random, 1)) + ' more than random baskets from the same list on average (95% interval ' +
      esc(pct(lo, 1)) + ' to ' + esc(pct(hi, 1)) + '), and beat the typical random basket in ' + esc(bt.periods_beating_random_median) +
      ' of ' + esc(bt.period_count) + ' periods.</p></div></div>' +
      '<details class="disclose"><summary>What this check cannot tell you</summary><ul class="limits">' +
      bt.limits.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul></details>';
  }

  function renderTop(r) {
    var fams = r.families.filter(function (f) { return f.available; });
    var head = '<thead><tr><th class="num">#</th><th>Stock</th>' +
      fams.map(function (f) { return '<th class="num">' + esc(f.name) + '</th>'; }).join('') +
      '<th class="num">Composite</th><th class="num">Price</th><th class="num">Stop</th><th class="num">Worst gap</th>' +
      '<th class="num">Traded / day</th><th>Engine</th></tr></thead>';
    var span = 8 + fams.length;
    var rows = r.top.map(function (s, i) {
      var risk = s.risk || {}, eng = s.engine || {};
      var notChecked = s.not_checked.length ? '<span class="tag" title="Not checked: ' + esc(s.not_checked.join(', ')) + '">' + esc(s.not_checked.length) + ' not checked</span>' : '';
      var main = '<tr><td class="num">' + (i + 1) + '</td><td><span class="sym">' + esc(s.symbol) + '</span>' + notChecked +
        '<span class="sub">' + esc(s.name) + ' · ' + esc(s.industry) + '</span></td>' +
        fams.map(function (f) { return scoreCell(s.families[f.key]); }).join('') +
        scoreCell(s.judgement.composite) +
        '<td class="num">' + esc(rupees(risk.price)) + '</td>' +
        '<td class="num">' + (risk.stop ? esc(rupees(risk.stop)) + '<span class="sub">' + esc(pct(-risk.stop_distance)) + '</span>' : '–') + '</td>' +
        '<td class="num">' + esc(pct(risk.worst_gap)) + '</td>' +
        '<td class="num">' + esc(crore(s.traded_value)) + '</td>' +
        '<td>' + (eng.health_label ? esc(eng.health_score + ' ' + eng.health_label) + '<span class="sub">Risk ' + esc(eng.risk_level || '–') + '</span>' : '–') + '</td></tr>';
      var why = s.signals.slice();
      if (eng.range68_3m) why.push('Likely 3-month range (2 in 3): ' + rupees(eng.range68_3m[0]) + ' – ' + rupees(eng.range68_3m[1]));
      if (eng.red_flags && eng.red_flags.length) why.push('Red flags: ' + eng.red_flags.join(', '));
      if (s.not_checked.length) why.push('Not checked: ' + s.not_checked.join(', '));
      return main + '<tr class="why"><td></td><td colspan="' + (span - 1) + '"><ul>' +
        why.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') + '</ul></td></tr>';
    }).join('');
    $('topTable').innerHTML = '<caption class="sr-only">Top stocks with family scores, stop level and risk</caption>' + head + '<tbody>' + rows + '</tbody>';
    tabButton('tabTop').lastChild.textContent = r.top.length ? 'Top ' + r.top.length + ' picks' : 'No picks';
    $('topNote').textContent = 'Data as of ' + r.as_of + ' · run ' + r.generated_at.replace('T', ' ');
    $('familyLegend').textContent = 'Each family is scored 0–100 against the ' + r.survivors_count + ' stocks that passed the filters; ' +
      'a family agrees at ' + r.rules.agree_at + '+. The stop is ' + r.rules.stop + '. A stop does not protect against overnight gaps: ' +
      '"Worst gap" is the biggest overnight fall in the last 3 years.';
  }

  function renderTables(r) {
    $('funnelTable').innerHTML = '<thead><tr><th>Stage</th><th class="num">Removed</th><th class="num">Remaining</th></tr></thead><tbody>' +
      r.funnel.map(function (f) {
        return '<tr><td>' + esc(f.stage) + '</td><td class="num">' + esc(f.removed == null ? '' : f.removed) + '</td><td class="num">' + esc(f.remaining) + '</td></tr>';
      }).join('') + '</tbody>';
    $('coverageTable').innerHTML = '<thead><tr><th>Rule</th><th class="num">Passed</th><th class="num">Failed</th><th class="num">Not checked</th><th class="num">Skipped</th></tr></thead><tbody>' +
      (Array.isArray(r.coverage) ? r.coverage : Object.keys(r.coverage || {}).map(function (k) {
        return Object.assign({ rule: k }, r.coverage[k]);   // runs saved before coverage became a list
      })).map(function (c) {
        return '<tr><td>' + esc(c.rule) + '</td><td class="num">' + esc(c.pass || 0) + '</td><td class="num">' + esc(c.fail || 0) +
          '</td><td class="num">' + esc(c.unknown || 0) + '</td><td class="num">' + esc(c.skipped || 0) + '</td></tr>';
      }).join('') + '</tbody>';
    var unused = r.families.filter(function (f) { return !f.available; }).map(function (f) { return f.name; });
    $('notUsed').textContent = (unused.length ? 'Signal families with no data source yet: ' + unused.join(', ') + '. ' : '') +
      (r.governance_file_used ? 'Your governance file was used.' : 'No governance file, so pledge, promoter-holding, audit and ASM/GSM checks were not run.');
    tabButton('nearBox').hidden = !r.near_misses.length;
    $('nearTable').innerHTML = '<thead><tr><th>Stock</th><th class="num">Composite</th><th>Why it was left out</th></tr></thead><tbody>' +
      r.near_misses.map(function (n) {
        return '<tr><td><span class="sym">' + esc(n.symbol) + '</span><span class="sub">' + esc(n.industry) + '</span></td><td class="num">' +
          esc(n.composite) + '</td><td>' + esc(n.reasons.join('; ')) + '</td></tr>';
      }).join('') + '</tbody>';
    $('removedSummary').textContent = 'Removed (' + r.removed.length + ')';
    $('removedTable').innerHTML = '<thead><tr><th>Stock</th><th>Rule</th><th>Detail</th></tr></thead><tbody>' +
      r.removed.map(function (x) {
        return '<tr><td>' + esc(x.symbol) + '</td><td>' + esc(x.rule) + '</td><td>' + esc(x.detail) + '</td></tr>';
      }).join('') + '</tbody>';
    var charts = r.charts || [];
    tabButton('chartsBox').hidden = !charts.length;
    $('charts').innerHTML = charts.map(function (c) {
      var src = '/screener/charts/' + encodeURIComponent(r.run_id) + '/' + encodeURIComponent(c);
      var title = CHART_TITLES[c] || c;
      return '<figure><img loading="lazy" src="' + src + '" alt="' + esc(title) + '"><figcaption>' + esc(title) + '</figcaption></figure>';
    }).join('');
    $('disclaimer').textContent = r.disclaimer;
  }

  function load() {
    return api('/api/screener/latest').then(function (data) {
      var r = data.result;
      $('emptyState').hidden = !!r;
      $('results').hidden = !r;
      if (!r) return;
      renderStats(r);
      renderCheck(r.backtest);
      renderTop(r);
      renderTables(r);
    }).catch(function (err) {
      setStatus(err.message, true);
    });
  }

  function setStatus(text, isError) {
    var el = $('runStatus');
    el.textContent = text || '';
    el.classList.toggle('error', !!isError);
  }

  var polling = null;
  function poll() {
    api('/api/screener/status').then(function (s) {
      var btn = $('runBtn');
      if (btn) btn.disabled = s.running;
      if (s.running) {
        setStatus('Running: ' + (s.step || 'starting') + '…');
        if (!polling) polling = setInterval(poll, 3000);
        return;
      }
      if (polling) { clearInterval(polling); polling = null; load(); }
      setStatus(s.error || '', !!s.error);
    }).catch(function () {});
  }

  if (window.SS) window.SS.tabs($('scTabs'));
  var btn = $('runBtn');
  if (btn) {
    btn.addEventListener('click', function () {
      var position = Number($('positionInput').value) || 500000;
      btn.disabled = true;
      api('/api/screener/run', { method: 'POST', body: JSON.stringify({ position_inr: position }) })
        .then(function () { setStatus('Started…'); poll(); })
        .catch(function (err) { btn.disabled = false; setStatus(err.message, true); });
    });
  }
  load();
  poll();
})();
