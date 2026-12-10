/* Renewal forecast sandbox: front end. Vanilla JS, inline SVG, no network. */
(function () {
  'use strict';
  var DATA = JSON.parse(document.getElementById('data').textContent);
  var root = document.documentElement;
  var $ = function (id) { return document.getElementById(id); };
  var SVGNS = 'http://www.w3.org/2000/svg';

  /* ---- theme toggle (same behaviour as the portfolio site) ---- */
  function mode() {
    var set = root.getAttribute('data-theme');
    if (set) return set;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  function labelToggle() {
    var next = mode() === 'dark' ? 'light' : 'dark';
    var b = $('theme-toggle');
    b.setAttribute('aria-label', 'Switch to ' + next + ' theme');
    b.setAttribute('title', 'Switch to ' + next + ' theme');
    root.setAttribute('data-mode', mode());
  }
  $('theme-toggle').addEventListener('click', function () {
    var next = mode() === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    try { localStorage.setItem('theme', next); } catch (e) {}
    labelToggle();
  });
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', labelToggle);
  labelToggle();

  /* ---- static fills ---- */
  document.querySelectorAll('[data-fill]').forEach(function (el) {
    el.textContent = String(DATA[el.getAttribute('data-fill')]);
  });

  var LABELS = DATA.labels;
  var METHODS = DATA.methods;
  var SEGMENTS = DATA.segments;
  var QUARTERS = DATA.quarters;
  var QLABEL = DATA.quarter_labels;

  function option(sel, value, text) {
    var o = document.createElement('option');
    o.value = value; o.textContent = text; sel.appendChild(o);
  }
  METHODS.forEach(function (m) { option($('method'), m, LABELS[m]); });
  option($('compare'), '', 'Nothing');
  METHODS.forEach(function (m) { option($('compare'), m, LABELS[m]); });
  SEGMENTS.forEach(function (s) { option($('segment'), s, s === 'All' ? 'All customer sizes' : s); });
  $('method').value = 'health_weighted';
  $('compare').value = 'naive';

  var state = { quarterIndex: QUARTERS.length - 1 };

  function pct(x, digits) { return (x * 100).toFixed(digits === undefined ? 1 : digits) + '%'; }
  function pp(x) { return (x > 0 ? '+' : x < 0 ? '−' : '') + Math.abs(x).toFixed(1) + ' pp'; }

  /* Forecast for one method, segment and quarter, with the stress sliders applied. */
  function forecast(method, seg, qi) {
    var f = DATA.forecasts[method][seg][qi];
    var s = Number($('stress').value) / 100, h = Number($('haircut').value) / 100;
    var loss = (f.churn + f.contraction) * (1 + s);
    loss = Math.min(loss, f.start);
    var grr = Math.min(1, (f.start - loss) / f.start);
    var nrr = (f.start - loss + f.expansion * (1 - h)) / f.start;
    var out = { grr: grr, nrr: nrr };
    if (f.grr_low !== null && f.grr_low !== undefined) {
      var dg = grr - f.grr, dn = nrr - f.nrr;
      out.grr_low = Math.min(1, f.grr_low + dg); out.grr_high = Math.min(1, f.grr_high + dg);
      out.nrr_low = f.nrr_low + dn; out.nrr_high = f.nrr_high + dn;
    }
    return out;
  }
  function actual(seg, qi, metric) { return DATA.actual[seg][qi][metric]; }

  /* ---- chart ---- */
  function el(name, attrs, parent) {
    var e = document.createElementNS(SVGNS, name);
    Object.keys(attrs).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(e);
    return e;
  }

  function drawChart(metric) {
    var method = $('method').value, compare = $('compare').value, seg = $('segment').value;
    if (compare === method) compare = '';
    var W = 460, H = 300, m = { l: 44, r: 76, t: 12, b: 30 };
    var pw = W - m.l - m.r, ph = H - m.t - m.b;

    var series = [{ key: 'actual', cls: 'actual', name: 'Actual',
      values: QUARTERS.map(function (_, i) { return actual(seg, i, metric); }) }];
    var main = QUARTERS.map(function (_, i) { return forecast(method, seg, i); });
    series.push({ key: method, cls: 'primary', name: LABELS[method],
      values: main.map(function (f) { return f[metric]; }) });
    if (compare) {
      series.push({ key: compare, cls: 'secondary', name: LABELS[compare],
        values: QUARTERS.map(function (_, i) { return forecast(compare, seg, i)[metric]; }) });
    }
    var band = main[0][metric + '_low'] !== undefined ? main : null;

    var all = [];
    series.forEach(function (s) { all = all.concat(s.values); });
    if (band) band.forEach(function (f) { all.push(f[metric + '_low'], f[metric + '_high']); });
    var lo = Math.floor(Math.min.apply(null, all) * 50) / 50;
    var hi = Math.ceil(Math.max.apply(null, all) * 50) / 50;
    if (hi - lo < 0.06) { lo -= 0.03; hi += 0.03; }
    var x = function (i) { return m.l + (QUARTERS.length === 1 ? pw / 2 : i * pw / (QUARTERS.length - 1)); };
    var y = function (v) { return m.t + (hi - v) / (hi - lo) * ph; };

    var host = $(metric + '-chart');
    host.textContent = '';
    var svg = el('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', tabindex: '0',
      'aria-labelledby': metric + '-title', 'aria-describedby': metric + '-readout' }, host);

    var step = (hi - lo) > 0.2 ? 0.05 : 0.02;
    for (var t = Math.ceil(lo / step) * step; t <= hi + 1e-9; t += step) {
      el('line', { 'class': 'grid-line', x1: m.l, x2: W - m.r, y1: y(t), y2: y(t) }, svg);
      el('text', { 'class': 'tick', x: m.l - 8, y: y(t) + 4, 'text-anchor': 'end' }, svg).textContent = pct(t, 0);
    }
    el('line', { 'class': 'axis', x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b }, svg);
    QUARTERS.forEach(function (q, i) {
      el('text', { 'class': 'tick', x: x(i), y: H - m.b + 20, 'text-anchor': 'middle' }, svg).textContent = QLABEL[i];
    });

    if (band) {
      var top = band.map(function (f, i) { return x(i) + ',' + y(f[metric + '_high']); });
      var bot = band.map(function (f, i) { return x(i) + ',' + y(f[metric + '_low']); }).reverse();
      el('polygon', { 'class': 'band', points: top.concat(bot).join(' ') }, svg);
    }

    var cursor = el('line', { 'class': 'axis', x1: 0, x2: 0, y1: m.t, y2: H - m.b, 'stroke-dasharray': '2 3' }, svg);

    /* draw back to front: secondary, primary, actual on top */
    series.slice().reverse().forEach(function (s) {
      var d = s.values.map(function (v, i) { return (i ? 'L' : 'M') + x(i) + ' ' + y(v); }).join(' ');
      el('path', { 'class': 'series s-' + s.cls, d: d }, svg);
      s.values.forEach(function (v, i) {
        if (s.cls === 'actual') {
          el('rect', { 'class': 'dot dot-actual', x: x(i) - 5, y: y(v) - 5, width: 10, height: 10 }, svg);
        } else {
          el('circle', { 'class': 'dot dot-' + s.cls, cx: x(i), cy: y(v), r: 4.5 }, svg);
        }
      });
    });

    /* direct labels at the right edge, nudged apart */
    var labels = series.map(function (s) { return { s: s, y: y(s.values[s.values.length - 1]) }; })
      .sort(function (a, b) { return a.y - b.y; });
    for (var k = 1; k < labels.length; k++) {
      if (labels[k].y - labels[k - 1].y < 16) labels[k].y = labels[k - 1].y + 16;
    }
    labels.forEach(function (l) {
      el('text', { 'class': 'label label-' + l.s.cls, x: W - m.r + 8, y: l.y + 5 }, svg).textContent =
        l.s.cls === 'actual' ? 'Actual' : (l.s.cls === 'primary' ? 'Forecast' : 'Compare');
    });

    /* hover and keyboard readout */
    function show(i) {
      state.quarterIndex = i;
      cursor.setAttribute('x1', x(i)); cursor.setAttribute('x2', x(i));
      var parts = [];
      series.forEach(function (s) { parts.push(s.name + ' ' + pct(s.values[i])); });
      if (band) parts.push('range ' + pct(band[i][metric + '_low']) + ' to ' + pct(band[i][metric + '_high']));
      $(metric + '-readout').textContent = QLABEL[i] + ': ' + parts.join('  ·  ');
    }
    QUARTERS.forEach(function (_, i) {
      var half = pw / Math.max(1, QUARTERS.length - 1) / 2;
      var r = el('rect', { 'class': 'hit', x: x(i) - half, y: m.t, width: half * 2, height: ph }, svg);
      r.addEventListener('mouseenter', function () { show(i); syncOther(metric, i); });
    });
    svg.addEventListener('keydown', function (e) {
      var i = state.quarterIndex;
      if (e.key === 'ArrowRight' || e.key === 'ArrowUp') i = Math.min(QUARTERS.length - 1, i + 1);
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') i = Math.max(0, i - 1);
      else if (e.key === 'Home') i = 0;
      else if (e.key === 'End') i = QUARTERS.length - 1;
      else return;
      e.preventDefault(); show(i); syncOther(metric, i);
    });
    show(Math.min(state.quarterIndex, QUARTERS.length - 1));
    charts[metric] = show;

    /* legend */
    var legend = $(metric + '-legend');
    legend.textContent = '';
    series.forEach(function (s) {
      var li = document.createElement('li');
      li.innerHTML = '<span class="swatch ' + s.cls + '" aria-hidden="true"></span>';
      li.appendChild(document.createTextNode(s.name));
      legend.appendChild(li);
    });
    if (band) {
      var li = document.createElement('li');
      li.innerHTML = '<span class="swatch band" aria-hidden="true"></span>';
      li.appendChild(document.createTextNode('Likely range, P10 (pessimistic) to P90 (optimistic)'));
      legend.appendChild(li);
    }

    /* table view */
    var head = '<tr><th scope="col">Quarter</th>' + series.map(function (s) {
      return '<th scope="col">' + s.name + '</th>'; }).join('') +
      (band ? '<th scope="col">Pessimistic <small>(P10)</small></th><th scope="col">Optimistic <small>(P90)</small></th>' : '') + '</tr>';
    var body = QUARTERS.map(function (q, i) {
      return '<tr><th scope="row">' + QLABEL[i] + '</th>' + series.map(function (s) {
        return '<td>' + pct(s.values[i]) + '</td>'; }).join('') +
        (band ? '<td>' + pct(band[i][metric + '_low']) + '</td><td>' + pct(band[i][metric + '_high']) + '</td>' : '') +
        '</tr>';
    }).join('');
    $(metric + '-table').innerHTML = '<table><thead>' + head + '</thead><tbody>' + body + '</tbody></table>';
  }

  var charts = {};
  function syncOther(metric, i) {
    var other = metric === 'grr' ? 'nrr' : 'grr';
    if (charts[other]) charts[other](i);
  }

  /* ---- error table and tiles ---- */
  var ERROR_HEADS =
    '<th scope="col" title="Mean absolute error on GRR, in percentage points">GRR average miss <small>(MAE)</small></th>' +
    '<th scope="col" title="Forecast minus actual GRR: positive means too optimistic">GRR runs high or low <small>(bias)</small></th>' +
    '<th scope="col" title="Mean absolute error on NRR, in percentage points">NRR average miss <small>(MAE)</small></th>' +
    '<th scope="col" title="Forecast minus actual NRR: positive means too optimistic">NRR runs high or low <small>(bias)</small></th>';
  function errors(method, seg) {
    var g = 0, gb = 0, n = 0, nb = 0, inside = 0, banded = 0;
    QUARTERS.forEach(function (_, i) {
      var f = forecast(method, seg, i);
      var eg = (f.grr - actual(seg, i, 'grr')) * 100, en = (f.nrr - actual(seg, i, 'nrr')) * 100;
      g += Math.abs(eg); gb += eg; n += Math.abs(en); nb += en;
      if (f.nrr_low !== undefined) {
        banded++;
        var a = actual(seg, i, 'nrr');
        if (a >= f.nrr_low && a <= f.nrr_high) inside++;
      }
    });
    var k = QUARTERS.length;
    return { grrMae: g / k, grrBias: gb / k, nrrMae: n / k, nrrBias: nb / k,
             coverage: banded ? inside / banded : null };
  }

  function drawErrors() {
    var seg = $('segment').value, method = $('method').value;
    var rows = METHODS.map(function (m) { return { m: m, e: errors(m, seg) }; });
    var best = function (key) {
      return rows.reduce(function (a, b) { return Math.abs(b.e[key]) < Math.abs(a.e[key]) ? b : a; }).m;
    };
    var bg = best('grrMae'), bn = best('nrrMae');
    var html = '<table><caption>' + QLABEL[0] + ' to ' + QLABEL[QLABEL.length - 1] + ', ' +
      (seg === 'All' ? 'all customer sizes' : seg) + ', each quarter forecast from earlier quarters only (walk-forward). ' +
      'Misses are in percentage points (pp). Positive bias means the forecast ran too high. ' +
      'The smallest miss in each column is marked.</caption><thead><tr><th scope="col">Method</th>' +
      ERROR_HEADS + '<th scope="col" title="Share of quarters where actual NRR landed between P10 and P90">' +
      'Actual inside range <small>(band coverage)</small></th></tr></thead><tbody>';
    rows.forEach(function (r) {
      html += '<tr><th scope="row">' + LABELS[r.m] + '</th>' +
        '<td' + (r.m === bg ? ' class="best"' : '') + '>' + r.e.grrMae.toFixed(2) + ' pp' + (r.m === bg ? ' (lowest)' : '') + '</td>' +
        '<td>' + pp(r.e.grrBias) + '</td>' +
        '<td' + (r.m === bn ? ' class="best"' : '') + '>' + r.e.nrrMae.toFixed(2) + ' pp' + (r.m === bn ? ' (lowest)' : '') + '</td>' +
        '<td>' + pp(r.e.nrrBias) + '</td>' +
        '<td>' + (r.e.coverage === null ? 'n/a' : pct(r.e.coverage, 0)) + '</td></tr>';
    });
    $('error-table').innerHTML = html + '</tbody></table>';

    var e = errors(method, seg);
    var tiles = [
      ['Average miss on NRR', e.nrrMae.toFixed(1) + ' pp', 'How far ' + LABELS[method] + ' missed actual NRR, on average (MAE).'],
      ['NRR runs high or low', pp(e.nrrBias), e.nrrBias < 0 ? 'Ran low on average: too pessimistic (bias).' : 'Ran high on average: too optimistic (bias).'],
      ['Average miss on GRR', e.grrMae.toFixed(1) + ' pp', 'How far the same method missed actual GRR, on average (MAE).']
    ];
    $('tiles').innerHTML = tiles.map(function (t) {
      return '<div class="frame"><p class="kicker">' + t[0] + '</p><p class="metric">' + t[1] +
        '</p><p style="margin:0;color:var(--text-secondary)">' + t[2] + '</p></div>';
    }).join('');
  }

  function drawSweep() {
    var s = DATA.sweep;
    if (!s) { $('robust-text').textContent = 'Seed sweep was skipped for this run.'; return; }
    $('sweep-count').textContent = String(s.seeds) + ' other';
    $('robust-text').textContent = 'The same test, rerun on ' + s.seeds + ' other made-up books (seeds 1 to ' + s.seeds +
      ', all customer sizes). ' + LABELS.health_weighted + ' has the smaller NRR miss in ' + pct(s.health_beats_naive_nrr, 0) +
      ' of them. One book could be luck; this checks the method, not the draw. The simulation is left out here because ' +
      'its middle result tracks the health-weighted forecast.';
    var html = '<table><thead><tr><th scope="col">Method</th>' +
      '<th scope="col" title="Seeds times forecast quarters">Quarters tested <small>(seed-quarters)</small></th>' +
      ERROR_HEADS + '</tr></thead><tbody>';
    s.summary.forEach(function (r) {
      html += '<tr><th scope="row">' + LABELS[r.method] + '</th><td>' + r.quarters + '</td><td>' +
        r.grr_mae_pp.toFixed(2) + ' pp</td><td>' + pp(r.grr_bias_pp) + '</td><td>' +
        r.nrr_mae_pp.toFixed(2) + ' pp</td><td>' + pp(r.nrr_bias_pp) + '</td></tr>';
    });
    $('sweep-table').innerHTML = html + '</tbody></table>';
  }

  function render() {
    $('stress-out').textContent = '+' + $('stress').value + '%';
    $('haircut-out').textContent = '−' + $('haircut').value + '%';
    drawChart('grr');
    drawChart('nrr');
    drawErrors();
  }

  ['method', 'compare', 'segment', 'stress', 'haircut'].forEach(function (id) {
    $(id).addEventListener('input', render);
  });
  $('reset').addEventListener('click', function () {
    $('method').value = 'health_weighted'; $('compare').value = 'naive'; $('segment').value = 'All';
    $('stress').value = 0; $('haircut').value = 0; render();
  });

  drawSweep();
  render();
})();
