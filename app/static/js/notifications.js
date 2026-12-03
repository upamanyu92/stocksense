/* Notifications: alerts for this user and the daily brief. Read state lives in the browser (SS.notesSeen). */
(function () {
  'use strict';
  var SS = window.SS, $ = SS.$;
  var list = $('#noteList');
  var items = [], seenAtLoad = SS.notesSeen(), filter = 'all';

  function when(ts) {
    if (!ts) return '';
    var d = new Date(String(ts).replace(' ', 'T') + (/[zZ+]/.test(ts) ? '' : 'Z'));
    if (isNaN(d)) return SS.esc(ts);
    var mins = Math.round((Date.now() - d) / 60000);
    if (mins < 1) return 'just now';
    if (mins < 60) return mins + ' min ago';
    if (mins < 1440) return Math.round(mins / 60) + ' h ago';
    return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  function render() {
    var shown = items.filter(function (n) {
      if (filter === 'new') return n.id > seenAtLoad;
      if (filter === 'brief') return n.symbol === 'DAILY_BRIEF';
      return true;
    });
    if (!shown.length) {
      list.innerHTML = '<li class="empty-state" style="background:none;border:0"><i class="fas fa-bell-slash" aria-hidden="true"></i>' +
        (items.length ? 'Nothing here for this filter.' : 'No notifications yet. Alerts and the daily brief will show here.') + '</li>';
      return;
    }
    list.innerHTML = shown.map(function (n, i) {
      var brief = n.symbol === 'DAILY_BRIEF';
      var isNew = n.id > seenAtLoad;
      return '<li class="reveal" style="--i:' + Math.min(i, 8) + '">' +
        '<i class="fas ' + (brief ? 'fa-newspaper' : 'fa-bolt') + '" aria-hidden="true"></i>' +
        '<div class="grow"><div class="row" style="gap:8px">' +
        '<strong>' + (brief ? 'Daily brief' : SS.esc(SS.cleanSymbol(n.symbol || ''))) + '</strong>' +
        (isNew ? '<span class="chip accent">New</span>' : '') +
        '</div><div>' + SS.esc(n.message || '') + '</div>' +
        '<time datetime="' + SS.esc(n.created_at || '') + '">' + when(n.created_at) + '</time></div>' +
        (brief || !n.symbol ? '' : '<a class="btn btn-sm btn-ghost" href="' + SS.learnUrl(n.symbol) + '">Report card</a>') +
        '</li>';
    }).join('');
  }

  $('#noteFilter').addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-f]');
    if (!btn) return;
    Array.prototype.forEach.call(this.querySelectorAll('button'), function (b) {
      b.setAttribute('aria-selected', b === btn ? 'true' : 'false');
    });
    filter = btn.dataset.f;
    render();
  });

  SS.api('/api/notifications/?limit=100').then(function (d) {
    items = d.notifications || [];
    render();
    if (items.length) SS.markNotesSeen(items[0].id);
  }).catch(function () {
    list.innerHTML = '<li class="notice notice-error">Could not load notifications. Try again in a moment.</li>';
  });
})();
