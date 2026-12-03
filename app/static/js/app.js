/*
  StockSense app shell: theme switch, search palette (⌘K / Ctrl+K or /), market ticker, AI assistant drawer,
  toasts, and small helpers shared by page scripts as window.SS.
*/
(function () {
  'use strict';

  // ---------------------------------------------------------------- helpers
  var SS = window.SS = window.SS || {};
  var $ = SS.$ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = SS.$$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  SS.esc = function (v) {
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  };

  SS.api = function (url, opts) {
    opts = opts || {};
    var init = { credentials: 'same-origin', method: opts.method || 'GET', headers: {} };
    if (opts.body !== undefined) {
      if (opts.body instanceof FormData) init.body = opts.body;
      else { init.body = JSON.stringify(opts.body); init.headers['Content-Type'] = 'application/json'; }
    }
    return fetch(url, init).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok || data.success === false) {
          var err = new Error(data.error || ('Request failed (' + res.status + ')'));
          err.status = res.status; err.data = data;
          throw err;
        }
        return data;
      });
    });
  };

  var inrFmt = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 2 });
  var inr0 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  SS.inr = function (v, opts) {
    if (v == null || isNaN(v)) return '–';
    opts = opts || {};
    var n = Number(v), abs = Math.abs(n), sign = n < 0 ? '−' : (opts.signed && n > 0 ? '+' : '');
    if (opts.compact && abs >= 1e7) return sign + '₹' + (abs / 1e7).toFixed(2) + ' cr';
    if (opts.compact && abs >= 1e5) return sign + '₹' + (abs / 1e5).toFixed(2) + ' L';
    return sign + '₹' + (opts.whole ? inr0.format(abs) : inrFmt.format(abs));
  };
  SS.num = function (v, d) { return v == null || isNaN(v) ? '–' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d == null ? 2 : d, minimumFractionDigits: d == null ? 2 : d }); };
  SS.pct = function (v, d) {
    if (v == null || isNaN(v)) return '–';
    var n = Number(v);
    return (n > 0 ? '+' : n < 0 ? '−' : '') + Math.abs(n).toFixed(d == null ? 2 : d) + '%';
  };
  SS.dir = function (v) { return v > 0 ? 'up' : v < 0 ? 'down' : ''; };
  SS.arrow = function (v) { return v > 0 ? '▲' : v < 0 ? '▼' : '•'; };
  SS.cleanSymbol = function (s) { return String(s || '').replace(/\.NS$/i, ''); };
  SS.learnUrl = function (sym) { return '/learn?symbol=' + encodeURIComponent(SS.cleanSymbol(sym)); };

  /** Inline SVG sparkline: the line coloured by direction, with a faint area underneath. */
  SS.spark = function (values, opts) {
    opts = opts || {};
    var v = (values || []).filter(function (x) { return x != null && !isNaN(x); });
    if (v.length < 2) return '<svg class="spark" aria-hidden="true"></svg>';
    var w = 100, h = 32, min = Math.min.apply(null, v), max = Math.max.apply(null, v), span = (max - min) || 1;
    var pts = v.map(function (y, i) { return [(i / (v.length - 1)) * w, h - 2 - ((y - min) / span) * (h - 4)]; });
    var d = pts.map(function (p, i) { return (i ? 'L' : 'M') + p[0].toFixed(2) + ' ' + p[1].toFixed(2); }).join(' ');
    var up = opts.up != null ? opts.up : v[v.length - 1] >= v[0];
    var color = up ? 'var(--good)' : 'var(--bad)';
    return '<svg class="spark" viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none" aria-hidden="true">' +
      '<path class="area" fill="' + color + '" d="' + d + ' L' + w + ' ' + h + ' L0 ' + h + ' Z"/>' +
      '<path class="line" stroke="' + color + '" vector-effect="non-scaling-stroke" d="' + d + '"/></svg>';
  };

  /** Animate a number into an element (skipped when the user prefers less motion). */
  var reduceMotion = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  SS.countUp = function (el, to, format, ms) {
    if (!el) return;
    format = format || function (x) { return SS.num(x); };
    if (reduceMotion || to == null || isNaN(to)) { el.textContent = format(to); return; }
    var from = Number(el.getAttribute('data-value') || 0), start = performance.now(), dur = ms || 700;
    el.setAttribute('data-value', to);
    function step(now) {
      var t = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - t, 3);
      el.textContent = format(from + (to - from) * e);
      if (t < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  };

  SS.toast = function (msg, type) {
    var box = $('#toasts');
    if (!box) return;
    var icon = type === 'good' ? 'fa-circle-check' : type === 'bad' ? 'fa-circle-exclamation' : 'fa-circle-info';
    var el = document.createElement('div');
    el.className = 'toast ' + (type || 'info');
    el.setAttribute('role', type === 'bad' ? 'alert' : 'status');
    el.innerHTML = '<i class="fas ' + icon + '" aria-hidden="true"></i><span>' + SS.esc(msg) + '</span>';
    box.appendChild(el);
    setTimeout(function () { el.style.transition = 'opacity .3s'; el.style.opacity = '0'; setTimeout(function () { el.remove(); }, 320); }, 3800);
  };

  SS.debounce = function (fn, ms) {
    var t;
    return function () { var a = arguments, c = this; clearTimeout(t); t = setTimeout(function () { fn.apply(c, a); }, ms); };
  };

  /** Segmented tabs: buttons with data-tab="panelId" switch panels with the same id. */
  SS.tabs = function (root, onChange) {
    if (!root) return;
    var buttons = $$('button[data-tab]', root);
    function show(id, focus) {
      buttons.forEach(function (b) {
        var on = b.getAttribute('data-tab') === id;
        b.setAttribute('aria-selected', on ? 'true' : 'false');
        b.tabIndex = on ? 0 : -1;
        var panel = document.getElementById(b.getAttribute('data-tab'));
        if (panel) panel.hidden = !on;
        if (on && focus) b.focus();
      });
      if (onChange) onChange(id);
    }
    root.setAttribute('role', 'tablist');
    buttons.forEach(function (b, i) {
      b.setAttribute('role', 'tab');
      b.addEventListener('click', function () { show(b.getAttribute('data-tab')); });
      b.addEventListener('keydown', function (e) {
        if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
        var next = buttons[(i + (e.key === 'ArrowRight' ? 1 : buttons.length - 1)) % buttons.length];
        show(next.getAttribute('data-tab'), true);
      });
    });
    var first = buttons.filter(function (b) { return b.getAttribute('aria-selected') === 'true'; })[0] || buttons[0];
    if (first) show(first.getAttribute('data-tab'));
    return show;
  };

  // ---------------------------------------------------------------- theme
  function setTheme(next) {
    var apply = function () {
      document.documentElement.setAttribute('data-theme', next);
      try { localStorage.setItem('ss-theme', next); } catch (e) {}
      document.dispatchEvent(new CustomEvent('ss:theme', { detail: next }));
    };
    if (document.startViewTransition && !reduceMotion) document.startViewTransition(apply);
    else apply();
  }
  SS.toggleTheme = function () {
    setTheme(document.documentElement.getAttribute('data-theme') === 'light' ? 'dark' : 'light');
  };
  document.addEventListener('click', function (e) {
    var t = e.target.closest('[data-theme-toggle]');
    if (t) { e.preventDefault(); SS.toggleTheme(); }
  });

  // close the account menu when clicking elsewhere
  document.addEventListener('click', function (e) {
    $$('details.user-menu[open]').forEach(function (d) { if (!d.contains(e.target)) d.removeAttribute('open'); });
  });

  // ---------------------------------------------------------------- ticker
  SS.indices = null;
  function loadIndices() {
    SS.indices = SS.api('/api/dashboard/market-indices').then(function (d) {
      return (d.indices || []).filter(function (i) { return i.type === 'index'; });
    });
    SS.indices.then(renderTicker).catch(function () {});
    return SS.indices;
  }
  SS.loadIndices = loadIndices;
  function renderTicker(list) {
    var box = $('#ticker');
    if (!box) return;
    box.innerHTML = list.filter(function (i) { return i.available; }).map(function (i) {
      return '<span class="tick" title="' + SS.esc(i.name + ' · as of ' + i.as_of) + '">' + SS.esc(i.name) +
        ' <b>' + SS.num(i.value) + '</b> <span class="chg ' + SS.dir(i.p_change) + '">' + SS.arrow(i.p_change) + ' ' + SS.pct(i.p_change) + '</span></span>';
    }).join('');
  }

  // ---------------------------------------------------------------- palette
  var PAGES = [
    { label: 'Home', url: '/premium', icon: 'fa-house', words: 'dashboard overview watchlist' },
    { label: 'Portfolio', url: '/portfolio', icon: 'fa-wallet', words: 'holdings import statement risk allocation trades' },
    { label: 'Learn: stock report card', url: '/learn', icon: 'fa-graduation-cap', words: 'report card explain range' },
    { label: 'Screener', url: '/screener', icon: 'fa-filter', words: 'small cap smallcap screen picks' },
    { label: 'Markets: gainers, losers, all NSE stocks', url: '/stocks', icon: 'fa-chart-column', words: 'markets list prices gainers losers most traded breadth' },
    { label: 'Notifications', url: '/notifications', icon: 'fa-bell', words: 'alerts' }
  ];
  var ACTIONS = [
    { label: 'Switch light / dark theme', icon: 'fa-circle-half-stroke', run: function () { SS.toggleTheme(); }, words: 'theme dark light mode' },
    { label: 'Ask the AI assistant', icon: 'fa-wand-magic-sparkles', run: function () { openAssistant(); }, words: 'ai chat ask help' },
    { label: 'Import a holdings statement', icon: 'fa-file-import', url: '/portfolio#import', words: 'upload xlsx csv groww zerodha' }
  ];
  var palette, pInput, pList, items = [], active = 0, searchSeq = 0;

  function paletteRows(query, stocks) {
    var q = query.trim().toLowerCase();
    var match = function (x) { return !q || (x.label + ' ' + (x.words || '')).toLowerCase().indexOf(q) !== -1; };
    var rows = [];
    if (stocks && stocks.length) {
      rows.push({ group: 'Stocks' });
      stocks.forEach(function (s) {
        rows.push({ label: s.company_name || s.security_id, meta: SS.cleanSymbol(s.security_id) + ' · ' + (s.exchange === 'BSE' ? 'BSE' : 'NSE'),
          icon: 'fa-chart-line', url: SS.learnUrl(s.security_id) });
      });
    } else if (q.length >= 2) {
      rows.push({ group: 'Stocks' });
      rows.push({ label: 'Open report card for “' + query.trim().toUpperCase() + '”', icon: 'fa-chart-line', url: SS.learnUrl(query.trim().toUpperCase()) });
    }
    var pages = PAGES.filter(match), acts = ACTIONS.filter(match);
    if (pages.length) { rows.push({ group: 'Go to' }); rows = rows.concat(pages); }
    if (acts.length) { rows.push({ group: 'Actions' }); rows = rows.concat(acts); }
    return rows;
  }

  function renderPalette(rows) {
    items = rows.filter(function (r) { return !r.group; });
    active = Math.min(active, Math.max(0, items.length - 1));
    var idx = -1;
    pList.innerHTML = rows.map(function (r) {
      if (r.group) return '<li class="palette-group" role="presentation">' + SS.esc(r.group) + '</li>';
      idx += 1;
      return '<li class="palette-item" role="option" id="pi' + idx + '" data-i="' + idx + '" aria-selected="' + (idx === active) + '">' +
        '<i class="fas ' + r.icon + '" aria-hidden="true"></i><span>' + SS.esc(r.label) + '</span>' +
        (r.meta ? '<span class="meta">' + SS.esc(r.meta) + '</span>' : '') + '</li>';
    }).join('') || '<li class="palette-group">No matches</li>';
    pInput.setAttribute('aria-activedescendant', items.length ? 'pi' + active : '');
  }

  function choose(i) {
    var r = items[i];
    if (!r) return;
    palette.close();
    if (r.run) r.run();
    else if (r.url) window.location.href = r.url;
  }

  var searchStocks = SS.debounce(function (q) {
    var seq = ++searchSeq;
    if (q.trim().length < 2) return;
    SS.api('/api/stocks/search?q=' + encodeURIComponent(q.trim())).then(function (d) {
      if (seq !== searchSeq || !palette.open) return;
      var seen = {}, list = (d.results || []).filter(function (s) {
        var key = SS.cleanSymbol(s.security_id).replace(/\.BO$/i, '');
        if (seen[key]) return false;
        seen[key] = 1;
        return /EQUITY|ETF/i.test(s.type || 'EQUITY');
      }).slice(0, 6);
      renderPalette(paletteRows(pInput.value, list));
    }).catch(function () {});
  }, 220);

  function openPalette(prefill) {
    if (!palette) return;
    pInput.value = prefill || '';
    active = 0;
    renderPalette(paletteRows(pInput.value));
    if (!palette.open) palette.showModal();
    pInput.focus();
  }
  SS.openPalette = openPalette;

  function initPalette() {
    palette = $('#palette'); pInput = $('#paletteInput'); pList = $('#paletteList');
    if (!palette) return;
    var kbd = $('[data-kbd]');
    if (kbd && !/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) kbd.textContent = 'Ctrl K';
    pInput.addEventListener('input', function () { active = 0; renderPalette(paletteRows(pInput.value)); searchStocks(pInput.value); });
    pInput.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (!items.length) return;
        active = (active + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length;
        $$('.palette-item', pList).forEach(function (li) { li.setAttribute('aria-selected', li.getAttribute('data-i') === String(active)); });
        var el = $('#pi' + active); if (el) el.scrollIntoView({ block: 'nearest' });
        pInput.setAttribute('aria-activedescendant', 'pi' + active);
      } else if (e.key === 'Enter') { e.preventDefault(); choose(active); }
    });
    pList.addEventListener('click', function (e) { var li = e.target.closest('.palette-item'); if (li) choose(Number(li.getAttribute('data-i'))); });
    palette.addEventListener('click', function (e) { if (e.target === palette) palette.close(); });
    document.addEventListener('click', function (e) { if (e.target.closest('[data-open-palette]')) openPalette(); });
  }

  // ---------------------------------------------------------------- assistant
  var drawer, log;
  function openAssistant(question) {
    if (!drawer) return;
    drawer.classList.add('open');
    drawer.setAttribute('aria-hidden', 'false');
    var input = $('#assistantInput');
    if (question) send(question); else if (input) setTimeout(function () { input.focus(); }, 60);
  }
  SS.ask = openAssistant;
  function closeAssistant() { if (!drawer) return; drawer.classList.remove('open'); drawer.setAttribute('aria-hidden', 'true'); }
  function bubble(text, who) {
    var b = document.createElement('div');
    b.className = 'bubble ' + who;
    b.textContent = text;
    log.appendChild(b);
    log.scrollTop = log.scrollHeight;
    return b;
  }
  function send(text) {
    text = (text || '').trim();
    if (!text) return;
    var sugg = $('#assistantSuggestions'); if (sugg) sugg.remove();
    bubble(text, 'user');
    var typing = document.createElement('div');
    typing.className = 'bubble bot typing';
    typing.innerHTML = '<span></span><span></span><span></span>';
    typing.setAttribute('aria-label', 'Thinking');
    log.appendChild(typing);
    log.scrollTop = log.scrollHeight;
    SS.api('/api/chat/message', { method: 'POST', body: { message: text } }).then(function (d) {
      typing.remove();
      bubble(d.response || 'No answer this time.', 'bot');
    }).catch(function (err) {
      typing.remove();
      bubble('Sorry, that did not work: ' + err.message, 'bot');
    });
  }
  function initAssistant() {
    drawer = $('#assistant'); log = $('#assistantLog');
    if (!drawer) return;
    document.addEventListener('click', function (e) {
      if (e.target.closest('[data-open-assistant]')) { e.preventDefault(); openAssistant(); }
      if (e.target.closest('[data-close-assistant]')) closeAssistant();
      var ask = e.target.closest('[data-ask]');
      if (ask) { e.preventDefault(); openAssistant(ask.getAttribute('data-ask')); }
    });
    $('#assistantForm').addEventListener('submit', function (e) {
      e.preventDefault();
      var input = $('#assistantInput');
      send(input.value);
      input.value = '';
    });
  }

  // ---------------------------------------------------------------- notifications dot
  // Read state lives in this browser: the highest notification id the user has opened the page for.
  SS.notesSeen = function () { var v; try { v = +localStorage.getItem('ss-notes-seen'); } catch (e) {} return v || 0; };
  SS.markNotesSeen = function (id) {
    try { if (id > SS.notesSeen()) localStorage.setItem('ss-notes-seen', String(id)); } catch (e) {}
    var dot = $('#bell .dot'); if (dot) dot.remove();
  };
  function checkNotifications() {
    var bell = $('#bell');
    if (!bell) return;
    SS.api('/api/notifications/?limit=50').then(function (d) {
      var seen = SS.notesSeen();
      var unread = (d.notifications || []).filter(function (n) { return n.id > seen; }).length;
      var dot = $('.dot', bell);
      if (unread && !dot) bell.insertAdjacentHTML('beforeend', '<span class="dot" aria-hidden="true"></span>');
      if (!unread && dot) dot.remove();
      bell.setAttribute('aria-label', unread ? 'Notifications, ' + unread + ' new' : 'Notifications');
    }).catch(function () {});
  }

  // ---------------------------------------------------------------- keyboard
  document.addEventListener('keydown', function (e) {
    var typing = /INPUT|TEXTAREA|SELECT/.test((e.target.tagName || '')) || e.target.isContentEditable;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); return; }
    if (e.key === 'Escape' && drawer && drawer.classList.contains('open')) { closeAssistant(); return; }
    if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === '/') { e.preventDefault(); openPalette(); }
    else if (e.key === 't' || e.key === 'T') { SS.toggleTheme(); }
  });

  // ---------------------------------------------------------------- start
  function start() {
    initPalette();
    initAssistant();
    if ($('#ticker')) {
      loadIndices();
      setInterval(function () { if (!document.hidden) loadIndices(); }, 180000);
    }
    checkNotifications();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
