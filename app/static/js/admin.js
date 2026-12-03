/* System page (admins): worker, digest, disk, integrations. */
(function () {
  'use strict';
  var SS = window.SS, $ = SS.$;
  var log = [];

  function pill(ok, onText, offText) {
    return '<i class="fas fa-circle ' + (ok ? 'up' : 'faint') + '" style="font-size:.6rem" aria-hidden="true"></i>' + (ok ? onText : offText);
  }
  function time(ts) {
    var d = new Date(ts);
    return isNaN(d) ? '' : d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function worker() {
    return SS.api('/api/system/background-status').then(function (d) {
      $('#workerState').innerHTML = pill(d.running, 'Running', 'Stopped');
      $('#workerStart').disabled = !!d.running;
      $('#workerStop').disabled = !d.running;
      (d.recent_updates || []).forEach(function (u) { log.unshift(u); });
      log = log.slice(0, 40);
      if (log.length) {
        $('#workerLog').innerHTML = log.map(function (u) {
          var cls = u.status === 'error' ? 'down' : u.status === 'completed' ? 'up' : '';
          return '<li><span class="faint">' + time(u.timestamp) + '</span> ' + SS.esc(u.type || 'job') + ' <span class="' + cls + '">' +
            SS.esc(u.status || '') + '</span>' + (u.message ? ' · ' + SS.esc(u.message) : '') + '</li>';
        }).join('');
      }
    }).catch(function () { $('#workerState').textContent = 'Status unavailable'; });
  }

  function workerAction(which) {
    var btn = $(which === 'start' ? '#workerStart' : '#workerStop');
    btn.disabled = true;
    SS.api('/api/system/background_worker/' + which, { method: 'POST' })
      .then(function (d) { SS.toast(d.message || ('Worker ' + (which === 'start' ? 'started' : 'stopped')), 'good'); })
      .catch(function (e) { SS.toast((e.data && e.data.error) || 'Could not ' + which + ' the worker', 'bad'); })
      .then(worker);
  }

  var digestOn = false;
  function digest() {
    return SS.api('/api/system/digest/status').then(function (d) {
      digestOn = !!d.digest_email_enabled;
      $('#digestState').innerHTML = pill(digestOn, 'On', 'Off');
      var b = $('#digestToggle');
      b.disabled = false;
      b.innerHTML = digestOn ? '<i class="fas fa-pause" aria-hidden="true"></i>Turn off' : '<i class="fas fa-envelope" aria-hidden="true"></i>Turn on';
    }).catch(function () { $('#digestState').textContent = 'Status unavailable'; });
  }

  function disk() {
    SS.api('/api/system/status').then(function (d) {
      var u = d.disk_usage || {};
      if (u.error || u.percent_used == null) { $('#disk').innerHTML = '<p class="faint small">Disk usage unavailable.</p>'; return; }
      // On APFS "used" counts only this volume, so show the space actually left on the disk.
      var usedPct = u.total_gb ? Math.max(0, Math.min(100, (1 - u.free_gb / u.total_gb) * 100)) : u.percent_used;
      $('#disk').innerHTML =
        '<div class="row" style="justify-content:space-between"><strong class="num">' + SS.num(u.free_gb, 0) + ' GB free</strong>' +
        '<span class="faint small">of ' + SS.num(u.total_gb, 0) + ' GB</span></div>' +
        '<div class="meter" role="img" aria-label="' + Math.round(usedPct) + '% of the disk in use"><span style="width:' + usedPct.toFixed(1) + '%' +
        (u.is_low ? ';background:var(--bad)' : usedPct > 90 ? ';background:var(--warn)' : '') + '"></span></div>' +
        (u.is_low ? '<p class="down small">Low on space: the worker pauses downloads below the threshold.</p>' : '');
    }).catch(function () { $('#disk').innerHTML = '<p class="faint small">Disk usage unavailable.</p>'; });
    SS.api('/api/system/uptime').then(function (d) {
      $('#uptime').innerHTML = '<i class="fas fa-clock" aria-hidden="true"></i>Up ' + SS.esc(d.uptime);
    }).catch(function () {});
  }

  function integrations() {
    var box = $('#integrations');
    box.innerHTML = '<div class="skeleton" style="height:80px"></div>';
    SS.api('/api/system/integrations/status').then(function (d) {
      box.innerHTML = (d.integrations || []).map(function (i) {
        return '<div class="integration"><div class="row"><strong>' + SS.esc(i.name) + '</strong>' +
          '<span class="chip ' + (i.online ? 'good' : 'bad') + '">' + (i.online ? 'OK' : 'Down') + '</span></div>' +
          '<p>' + SS.esc(i.detail || '') + '</p></div>';
      }).join('') || '<p class="faint small">No integrations configured.</p>';
    }).catch(function () { box.innerHTML = '<p class="faint small">Could not check integrations.</p>'; });
  }

  $('#workerStart').addEventListener('click', function () { workerAction('start'); });
  $('#workerStop').addEventListener('click', function () { workerAction('stop'); });
  $('#digestToggle').addEventListener('click', function () {
    this.disabled = true;
    SS.api('/api/system/digest/' + (digestOn ? 'disable' : 'enable'), { method: 'POST' })
      .then(function () { SS.toast('Digest turned ' + (digestOn ? 'off' : 'on'), 'good'); })
      .catch(function (e) { SS.toast((e.data && e.data.error) || 'Could not change the digest', 'bad'); })
      .then(digest);
  });
  $('#iRecheck').addEventListener('click', integrations);

  worker(); digest(); disk(); integrations();
  setInterval(function () { if (!document.hidden) worker(); }, 15000);
})();
