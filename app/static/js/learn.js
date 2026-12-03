/* StockSense Learn page — report card, compare, basics. No external libraries. */
(function () {
  'use strict';

  var PILLAR_TERMS = {
    trend: ['moving_average', 'trend'],
    momentum: ['momentum', 'nifty', 'rsi'],
    stability: ['volatility', 'drawdown', 'beta'],
    quality: ['roe', 'debt_equity'],
    valuation: ['pe', 'pb', 'peg'],
    liquidity: ['liquidity', 'market_cap']
  };
  var glossary = {};
  var currentReq = 0;

  function $(id) { return document.getElementById(id); }
  function esc(v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function inr(v) {
    if (v == null) return '—';
    return '₹' + Number(v).toLocaleString('en-IN', { maximumFractionDigits: v >= 100 ? 0 : 2 });
  }

  async function getJSON(url) {
    var res = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
    if (res.redirected && res.url.indexOf('/login') !== -1) { window.location = res.url; throw new Error('Please log in'); }
    var data;
    try { data = await res.json(); } catch (e) { throw new Error('Unexpected response from server (' + res.status + ')'); }
    if (!res.ok || data.success === false) throw new Error(data.error || ('Request failed (' + res.status + ')'));
    return data;
  }

  function setStatus(el, text, isError) {
    el.textContent = text || '';
    el.classList.toggle('error', !!isError);
  }

  /* ---------------- Tabs ---------------- */
  document.querySelectorAll('.tab').forEach(function (tab) {
    tab.addEventListener('click', function () {
      document.querySelectorAll('.tab').forEach(function (t) {
        t.classList.toggle('active', t === tab);
        t.setAttribute('aria-selected', t === tab ? 'true' : 'false');
      });
      document.querySelectorAll('.mode').forEach(function (m) { m.hidden = m.id !== 'mode-' + tab.dataset.mode; });
      if (tab.dataset.mode === 'basics') loadBasics();
    });
  });

  /* ---------------- AI status ---------------- */
  getJSON('/api/analyze/llm-status').then(function (s) {
    var el = $('aiStatus');
    el.textContent = s.available ? 'AI explanations: Claude' : 'AI explanations: built-in (Claude CLI not found)';
    el.classList.add(s.available ? 'on' : 'off');
    el.title = s.detail || '';
  }).catch(function () { $('aiStatus').textContent = ''; });

  getJSON('/api/analyze/glossary').then(function (g) {
    g.terms.forEach(function (t) { glossary[t.key] = t; });
  }).catch(function () {});

  /* ---------------- Single report ---------------- */
  function horizon() {
    var r = document.querySelector('input[name=horizon]:checked');
    return r ? r.value : 'medium';
  }

  $('searchForm').addEventListener('submit', function (e) {
    e.preventDefault();
    var sym = $('symbolInput').value.trim().toUpperCase();
    if (sym) runReport(sym, horizon());
  });
  document.querySelectorAll('input[name=horizon]').forEach(function (r) {
    r.addEventListener('change', function () {
      var sym = $('symbolInput').value.trim().toUpperCase();
      if (sym && !$('report').hidden) runReport(sym, horizon());
    });
  });
  document.querySelectorAll('.chip').forEach(function (c) {
    c.addEventListener('click', function () { $('symbolInput').value = c.dataset.symbol; runReport(c.dataset.symbol, horizon()); });
  });

  async function runReport(symbol, hz) {
    var req = ++currentReq;
    var btn = document.querySelector('#searchForm .btn-primary');
    btn.disabled = true;
    setStatus($('status'), 'Fetching 5 years of prices and company data for ' + symbol + '…');
    try {
      var data = await getJSON('/api/analyze/' + encodeURIComponent(symbol) + '?horizon=' + hz);
      if (req !== currentReq) return;
      renderReport(data.report);
      setStatus($('status'), '');
      history.replaceState(null, '', '?symbol=' + encodeURIComponent(data.report.ticker) + '&horizon=' + hz);
      loadAiExplanation(symbol, hz, req);
      loadNews(symbol, hz, req);
    } catch (err) {
      if (req !== currentReq) return;
      $('report').hidden = true;
      setStatus($('status'), err.message, true);
    } finally {
      btn.disabled = false;
    }
  }

  async function loadAiExplanation(symbol, hz, req) {
    var box = $('aiExplain');
    if (!box) return;
    try {
      var data = await getJSON('/api/analyze/' + encodeURIComponent(symbol) + '/explain?horizon=' + hz);
      if (req !== currentReq) return;
      box.innerHTML = explanationHtml(data.explanation);
    } catch (err) {
      var note = box.querySelector('.ai-note');
      if (note) note.textContent = 'Could not load the AI explanation; showing the built-in one.';
    }
  }

  async function loadNews(symbol, hz, req) {
    var box = $('newsBox');
    if (!box) return;
    try {
      var data = await getJSON('/api/analyze/' + encodeURIComponent(symbol) + '/news?horizon=' + hz);
      if (req !== currentReq) return;
      box.innerHTML = newsHtml(data);
    } catch (err) {
      if (req !== currentReq) return;
      box.innerHTML = '<h2>In the news</h2><p class="muted">Could not load headlines right now.</p>';
    }
  }

  function fmtDay(iso) {
    var d = iso ? new Date(iso) : null;
    return d && !isNaN(d) ? d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '';
  }

  function newsItemHtml(n) {
    var title = /^https?:\/\//.test(n.url || '')
      ? '<a href="' + esc(n.url) + '" target="_blank" rel="noopener noreferrer nofollow">' + esc(n.title) + '</a>'
      : esc(n.title);
    return '<li class="news-item"' + (n.tone ? ' data-tone="' + esc(n.tone) + '"' : '') + '>' +
      '<div class="news-title">' + title + '</div>' +
      '<div class="muted small">' + esc(n.publisher) + (n.published ? ' · ' + fmtDay(n.published) : '') +
      (n.about && n.about !== 'company' ? ' · about the ' + esc(n.about) : '') + '</div>' +
      (n.why_it_matters ? '<p class="news-why">' + esc(n.why_it_matters) + '</p>' : '') + '</li>';
  }

  function newsHtml(d) {
    var related = d.items.filter(function (n) { return n.about !== 'unrelated'; });
    var other = d.items.filter(function (n) { return n.about === 'unrelated'; });
    var src = d.source === 'claude' ? 'Sorted and explained by Claude' : 'Headlines that mention the company (Claude CLI not available)';
    return '<h2>In the news <span class="muted small">' + src + '</span></h2>' +
      '<p>' + esc(d.overview) + '</p>' +
      (related.length ? '<ul class="news-list">' + related.map(newsItemHtml).join('') + '</ul>' : '') +
      (other.length ? '<details><summary class="muted small">' + other.length + ' headline' + (other.length > 1 ? 's' : '') +
        ' in the feed are about other companies</summary><ul class="news-list">' + other.map(newsItemHtml).join('') + '</ul></details>' : '') +
      '<p class="muted small">' + esc(d.note) + '</p>';
  }

  function resultsHtml(c) {
    if (!c) return '';
    var soon = c.days_until != null && c.days_until <= 7;
    return '<div class="card"><h2>Results day' + (soon ? ' <span class="results-tag">in ' + c.days_until + ' day' + (c.days_until === 1 ? '' : 's') + '</span>' : '') + '</h2>' +
      '<p class="muted">Companies announce their profits every three months. These are the days prices jump most, so the ranges above take them into account.</p>' +
      '<ul class="list">' + c.plain.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul></div>';
  }

  function explanationHtml(ex) {
    var isAi = ex.source === 'claude';
    var badge = isAi
      ? '<span class="badge" title="Written by Claude, then checked: every number must match the computed data">Written by Claude · numbers checked</span>'
      : '<span class="badge tmpl">Built-in explanation</span>';
    return '<h2>' + esc(ex.headline) + ' ' + badge + '</h2>' +
      '<p>' + esc(ex.simple_summary) + '</p>' +
      '<div class="two-col"><div><h3>Going well</h3><ul class="list good">' +
      ex.good_points.map(function (g) { return '<li>' + esc(g) + '</li>'; }).join('') +
      '</ul></div><div><h3>Watch out for</h3><ul class="list warn">' +
      ex.watch_outs.map(function (w) { return '<li>' + esc(w) + '</li>'; }).join('') +
      '</ul></div></div>' +
      '<div class="tip"><strong>Learn more:</strong> ' + esc(ex.learning_tip) + '</div>';
  }

  function termsHtml(key) {
    var terms = (PILLAR_TERMS[key] || []).map(function (k) { return glossary[k]; }).filter(Boolean);
    if (!terms.length) return '';
    return '<details class="terms"><summary>What do these words mean?</summary>' +
      terms.map(function (t) { return '<p><strong>' + esc(t.term) + ':</strong> ' + esc(t.simple) + '</p>'; }).join('') +
      '</details>';
  }

  function pillarHtml(p) {
    var g = p.grade || 'none';
    var width = p.score == null ? 0 : p.score;
    return '<div class="card"><div class="pillar-head"><div><h3>' + esc(p.name) + '</h3>' +
      '<div class="muted small">' + esc(p.question) + '</div></div>' +
      '<div class="grade grade-' + esc(g) + '" aria-label="Grade ' + esc(p.grade || 'not available') + '">' + esc(p.grade || '–') + '</div></div>' +
      '<div class="bar" role="img" aria-label="Score ' + esc(p.score == null ? 'not available' : p.score + ' out of 100') + '"><span style="width:' + width + '%"></span></div>' +
      '<div class="muted small">' + (p.score == null ? 'Not scored (data missing)' : p.score + '/100 · counts for ' + Math.round(p.weight * 100) + '% of the total') + '</div>' +
      '<ul class="signals">' + p.signals.map(function (s) { return '<li class="' + esc(s.tone) + '">' + esc(s.text) + '</li>'; }).join('') + '</ul>' +
      termsHtml(p.key) + '</div>';
  }

  function outlookHtml(r) {
    if (!r.outlook || !r.outlook.length) return '';
    var lo = Infinity, hi = -Infinity;
    r.outlook.forEach(function (o) { lo = Math.min(lo, o.range_90[0], r.price); hi = Math.max(hi, o.range_90[1], r.price); });
    var span = hi - lo || 1;
    function x(v) { return ((v - lo) / span * 100).toFixed(2) + '%'; }
    function w(a, b) { return ((b - a) / span * 100).toFixed(2) + '%'; }
    var rows = r.outlook.map(function (o) {
      return '<div class="range-row"><div class="range-label">' + esc(o.label) + '</div>' +
        '<div class="range-track" role="img" aria-label="' + esc(o.plain) + '">' +
        '<span class="range-band90" style="left:' + x(o.range_90[0]) + ';width:' + w(o.range_90[0], o.range_90[1]) + '"></span>' +
        '<span class="range-band68" style="left:' + x(o.range_68[0]) + ';width:' + w(o.range_68[0], o.range_68[1]) + '"></span>' +
        '<span class="range-now" style="left:' + x(r.price) + '"></span></div>' +
        '<div class="range-text">' + inr(o.range_68[0]) + ' – ' + inr(o.range_68[1]) + ' likely · ' +
        inr(o.range_90[0]) + ' – ' + inr(o.range_90[1]) + ' wide · higher than today in about ' +
        Math.round(o.prob_up * 100) + '% of past cases' +
        (o.results_date ? ' · <span class="results-tag" title="Quarterly results fall in this period, so the range is wider">results due ' + esc(fmtDay(o.results_date)) + '</span>' : '') +
        '</div></div>';
    }).join('');
    return '<div class="card"><h2>Where could the price be?</h2>' +
      '<p class="muted">Not a prediction of one price — a realistic range. Dark band: where it lands about 2 out of 3 times. Light band: 9 out of 10 times.</p>' +
      '<div class="legend"><span><i style="background:var(--band68)"></i>Likely (2 in 3)</span><span><i style="background:var(--band90)"></i>Wide (9 in 10)</span><span><i style="background:var(--text);width:2px"></i>Today ' + inr(r.price) + '</span></div>' +
      rows +
      '<p class="muted small">"Higher than today" is how often NSE stocks were higher after that much time in our 10-year test. We found no chart pattern that reliably beats it for a single stock, so we don\'t pretend to.</p></div>';
  }

  function trackHtml(t) {
    if (!t) return '<div class="card"><h2>How accurate has this been on this stock?</h2><p class="muted">Not enough history to test yet (needs about 1.5 years of prices).</p></div>';
    return '<div class="card"><h2>How accurate has this been on this stock? <span class="rel rel-' + esc(t.reliability) + '">Reliability: ' + esc(t.reliability) + '</span></h2>' +
      '<ul class="list">' + t.plain.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul></div>';
  }

  function renderReport(r) {
    var chg = r.change_1d_pct;
    var chgHtml = chg == null ? '' : ' <span class="' + (chg >= 0 ? 'up' : 'down') + '">' + (chg >= 0 ? '▲ +' : '▼ ') + chg.toFixed(2) + '% today</span>';
    var s = r.score;
    var flags = r.red_flags.length
      ? '<div class="card"><h2>Warning signs</h2>' + r.red_flags.map(function (f) {
          return '<div class="flag ' + esc(f.severity) + '"><strong>' + esc(f.title) + '</strong><span>' + esc(f.text) + '</span></div>';
        }).join('') + '</div>'
      : '';
    var risk = r.risk ? '<div class="card"><h2>How bumpy is the ride?</h2><p>' + esc(r.risk.plain) + '</p></div>' : '';

    var html =
      '<div class="card summary">' +
      '<div class="gauge"><div class="gauge-num">' + (s.value == null ? '–' : s.value) + '<small>/100</small></div>' +
      '<div class="gauge-label tone-' + esc(s.color) + '">' + esc(s.label) + '</div></div>' +
      '<div><div class="company">' + esc(r.name) + '</div>' +
      '<div class="meta">' + esc(r.ticker) + ' · ' + esc(r.exchange || '') + (r.sector ? ' · ' + esc(r.sector) : '') + '</div>' +
      '<div class="price">' + inr(r.price) + chgHtml + ' <span class="meta">(as of ' + esc(r.as_of) + ')</span></div>' +
      '<p style="margin-top:8px">' + esc(s.meaning) + ' <span class="muted">View: ' + esc(r.horizon.label) + '. ' + esc(r.horizon.who) + '</span></p>' +
      '<p class="muted small">This score is a health check of the stock today — not a prediction of its price.</p></div></div>' +
      '<div class="card explain" id="aiExplain">' + explanationHtml(r.explanation) +
      '<p class="muted small ai-note loading-dots" style="margin-top:10px">Asking Claude for a friendlier explanation</p></div>' +
      '<div class="card rc-tabs">' +
      '<div class="seg" id="rcTabs" aria-label="Report sections">' +
      '<button type="button" data-tab="rcChecks" aria-selected="true"><i class="fas fa-list-check" aria-hidden="true"></i>Six checks' +
      (r.red_flags.length ? ' <span class="chip bad">' + r.red_flags.length + '</span>' : '') + '</button>' +
      '<button type="button" data-tab="rcRange"><i class="fas fa-arrows-up-down" aria-hidden="true"></i>Risk &amp; range</button>' +
      '<button type="button" data-tab="rcTrack"><i class="fas fa-bullseye" aria-hidden="true"></i>Track record</button>' +
      '<button type="button" data-tab="rcNews"><i class="fas fa-newspaper" aria-hidden="true"></i>News &amp; results</button>' +
      '</div>' +
      '<div id="rcChecks" role="tabpanel">' + flags + '<div class="pillars">' + r.pillars.map(pillarHtml).join('') + '</div></div>' +
      '<div id="rcRange" role="tabpanel" hidden>' + risk + outlookHtml(r) + '</div>' +
      '<div id="rcTrack" role="tabpanel" hidden>' + trackHtml(r.track_record) +
      '<div class="card"><details><summary><strong>How do we know any of this works?</strong></summary><ul class="list">' +
      r.how_we_know.plain.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul></details></div></div>' +
      '<div id="rcNews" role="tabpanel" hidden>' + resultsHtml(r.results_calendar) +
      '<div class="card" id="newsBox"><h2>In the news</h2><p class="muted small loading-dots">Reading recent headlines</p></div></div>' +
      '</div>' +
      '<p class="disclaimer">' + esc(r.disclaimer) + '</p>';

    var box = $('report');
    box.innerHTML = html;
    box.hidden = false;
    if (window.SS) window.SS.tabs($('rcTabs'));
  }

  /* ---------------- Compare ---------------- */
  $('compareForm').addEventListener('submit', async function (e) {
    e.preventDefault();
    var syms = $('compareInput').value.split(',').map(function (s) { return s.trim().toUpperCase(); }).filter(Boolean);
    setStatus($('compareStatus'), 'Checking ' + syms.join(', ') + '…');
    $('compareResult').innerHTML = '';
    try {
      var data = await getJSON('/api/analyze/compare?symbols=' + encodeURIComponent(syms.join(',')) + '&horizon=medium');
      setStatus($('compareStatus'), data.errors.length ? 'Skipped: ' + data.errors.map(function (x) { return x.symbol; }).join(', ') : '');
      renderCompare(data.stocks);
    } catch (err) {
      setStatus($('compareStatus'), err.message, true);
    }
  });

  function renderCompare(stocks) {
    if (!stocks.length) return;
    var keys = [['trend', 'Trend'], ['momentum', 'Momentum'], ['stability', 'Stability'], ['quality', 'Business quality'], ['valuation', 'Price tag'], ['liquidity', 'Ease of trading']];
    var head = '<tr><th>Check</th>' + stocks.map(function (s) { return '<th>' + esc(s.ticker) + '<div class="muted small">' + inr(s.price) + '</div></th>'; }).join('') + '</tr>';
    var overall = '<tr><td><strong>Overall</strong></td>' + stocks.map(function (s) {
      return '<td><strong>' + (s.score.value == null ? '–' : s.score.value) + '</strong><div class="gauge-label tone-' + esc(s.score.color) + '" style="font-size:.75rem">' + esc(s.score.label) + '</div></td>';
    }).join('') + '</tr>';
    var rows = keys.map(function (k) {
      return '<tr><td>' + k[1] + '</td>' + stocks.map(function (s) {
        var p = s.pillars[k[0]] || {};
        return '<td><span class="grade grade-' + esc(p.grade || 'none') + '" style="display:inline-grid;width:30px;height:30px;font-size:1rem">' + esc(p.grade || '–') + '</span></td>';
      }).join('') + '</tr>';
    }).join('');
    var risk = '<tr><td>Risk level</td>' + stocks.map(function (s) { return '<td>' + esc(s.risk ? s.risk.level : '–') + '</td>'; }).join('') + '</tr>';
    var flags = '<tr><td>Warning signs</td>' + stocks.map(function (s) { return '<td>' + s.red_flags + '</td>'; }).join('') + '</tr>';
    $('compareResult').innerHTML = '<div class="table-scroll"><table class="compare"><thead>' + head + '</thead><tbody>' + overall + rows + risk + flags + '</tbody></table></div>' +
      '<p class="muted small">Grades: A best → E weakest. Click "Report card" and search a symbol for the full explanation.</p>';
  }

  /* ---------------- Basics ---------------- */
  var basicsLoaded = false;
  async function loadBasics() {
    if (basicsLoaded) return;
    basicsLoaded = true;
    try {
      var g = await getJSON('/api/analyze/glossary');
      $('glossaryList').innerHTML = g.terms.map(function (t) { return '<dt>' + esc(t.term) + '</dt><dd>' + esc(t.simple) + '</dd>'; }).join('');
      var m = await getJSON('/api/analyze/method');
      $('methodBox').innerHTML = '<h2>How StockSense was tested</h2><ul class="list">' + m.plain.map(function (l) { return '<li>' + esc(l) + '</li>'; }).join('') + '</ul>';
    } catch (err) {
      basicsLoaded = false;
      $('glossaryList').textContent = err.message;
    }
  }

  /* ---------------- Deep link ---------------- */
  var params = new URLSearchParams(window.location.search);
  if (params.get('horizon')) {
    var radio = document.querySelector('input[name=horizon][value="' + params.get('horizon').replace(/[^a-z]/g, '') + '"]');
    if (radio) radio.checked = true;
  }
  if (params.get('symbol')) {
    $('symbolInput').value = params.get('symbol').toUpperCase().slice(0, 20);
    runReport($('symbolInput').value, horizon());
  }
})();
