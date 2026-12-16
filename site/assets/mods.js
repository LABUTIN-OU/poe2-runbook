// Раздел «Свойства». Всё содержимое уже в HTML; скрипт только прячет лишнее и ставит шанс, заранее посчитанный для
// введённого уровня предмета (общий расчёт программы planner/modsref.py: строка несёт шанс на каждом уровне предмета, где
// меняется набор свойств стороны, — «уровень:шанс|…»; здесь он только выбирается, не считается).
// Первая страница: пусто в поле — плитки классов; набран текст — плитки с этим словом в названии и таблица свойств
// «где бывает»; ссылка строки ведёт на страницу класса с видом защиты, стороной и набранным текстом.
// Страница класса: вид защиты и сторона — выбор одного, способы — «да / нет»; поиск по свойству, имени сущности и владыки;
// уровень предмета. Выбор, поиск и уровень хранятся в адресе (?k=, ?s=, ?m=, ?q=, ?l=) и остаются после «Назад».
(function () {
  'use strict';
  function $(id) { return document.getElementById(id); }
  function all(root, selector) { return [].slice.call(root.querySelectorAll(selector)); }
  // сравнение без регистра; «ё» как «е»; знаки над латинскими буквами не мешают
  function norm(s) {
    return String(s || '').toLowerCase().replace(/ё/g, 'е').normalize('NFD').replace(/([a-z])[̀-ͯ]+/g, '$1');
  }
  function address(params) {
    var url = location.pathname + (params.length ? '?' + params.join('&') : '') + location.hash;
    if (url !== location.pathname + location.search + location.hash) history.replaceState(null, '', url);
  }
  function press(buttons, attr, value) {
    buttons.forEach(function (b) {
      var on = b.getAttribute(attr) === value;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  // ---------- первая страница ----------
  function index() {
    var input = $('q'), table = $('t-find'), count = $('count'), none = $('none'), page = $('page');
    if (!input || !table) return;
    var tiles = all(document, '.md-tile').map(function (a) {
      return {el: a, text: norm(a.getAttribute('data-s') + '|' + a.textContent)};
    });
    var groups = all(document, '.md-group');
    var rows = [].slice.call(table.tBodies[0].rows).map(function (tr) {
      return {el: tr, text: norm(tr.cells[0].textContent + '|' + (tr.getAttribute('data-s') || '')),
              links: all(tr, 'a').map(function (a) { return {el: a, base: a.getAttribute('href')}; })};
    });

    function apply() {
      var raw = input.value.trim(), q = norm(raw), found = 0, tilesShown = 0;
      address(q ? ['q=' + encodeURIComponent(raw)] : []);
      tiles.forEach(function (t) {
        var ok = !q || t.text.indexOf(q) >= 0;
        t.el.hidden = !ok;
        if (ok) tilesShown++;
      });
      groups.forEach(function (g) { g.hidden = !g.querySelector('.md-tile:not([hidden])'); });
      rows.forEach(function (r) {
        var ok = !!q && r.text.indexOf(q) >= 0;
        r.el.hidden = !ok;
        if (ok) {
          found++;
          r.links.forEach(function (l) { l.el.setAttribute('href', l.base + '&q=' + encodeURIComponent(raw)); });
        }
      });
      table.hidden = !found;
      page.classList.toggle('searching', !!q);
      count.hidden = !q || !found;
      count.textContent = count.getAttribute('data-found').replace('{n}', String(found));
      none.hidden = !q || found > 0 || tilesShown > 0;
    }

    input.hidden = false;
    var q = new URLSearchParams(location.search).get('q');
    if (q) input.value = q;
    apply();
    input.addEventListener('input', apply);
    window.addEventListener('pageshow', function (e) { if (e.persisted) apply(); });
  }

  // ---------- страница класса ----------
  function klass() {
    var input = $('q'), level = $('lvl'), kindBox = $('kinds'), sideBox = $('sides'), meansBox = $('means');
    if (!input || !sideBox || !meansBox) return;
    var kinds = kindBox ? all(kindBox, '.ls-btn') : [];
    var sides = all(sideBox, '.ls-btn'), ticks = all(meansBox, '.ls-btn');
    var sections = all(document, '.md-sec').map(function (sec) {
      return {el: sec, k: sec.getAttribute('data-k') || '', s: sec.getAttribute('data-s'), rows: all(sec, 'tbody tr').map(function (tr) {
        var pct = tr.querySelector('td.c-pct');
        var steps = (tr.getAttribute('data-c') || '').split('|').filter(Boolean).map(function (x) {
          var at = x.indexOf(':');
          return [parseInt(x.slice(0, at), 10), x.slice(at + 1)];
        });
        return {el: tr, text: norm(tr.textContent), ways: all(tr, '[data-m]'), cells: all(tr, '.md-t[data-l]'),
                lords: all(tr, '.md-way[data-l]'), pct: pct, any: pct ? pct.textContent : '', steps: steps};
      })};
    });
    var note = document.querySelector('.md-lordnote');
    var noteAt = note ? (note.getAttribute('data-at') || '').split(' ') : [];
    // строка правил «Шанс — для этого класса пока не оценён»: только при виде, у которого весов нет
    var blank = document.querySelector('#facts .md-blank');
    var blankAt = blank ? (blank.getAttribute('data-k') || '').split(' ') : [];
    var state = {k: kinds.length ? kinds[0].getAttribute('data-k') : (sections[0] ? sections[0].k : ''), s: 'P',
                 m: {orb: true, ess: true, des: true}, q: '', l: 0};

    function chance(r, lvl) {
      if (!lvl) return r.any;
      var text = '';
      r.steps.forEach(function (st) { if (st[0] <= lvl) text = st[1]; });
      return text;
    }
    // строка подходит: есть способ среди отмеченных и (если набран текст) в ней есть этот текст
    function fits(r, q) {
      var way = r.ways.some(function (w) { return state.m[w.getAttribute('data-m')] && !w.classList.contains('md-note'); });
      return way && (!q || r.text.indexOf(q) >= 0);
    }

    function apply() {
      var raw = input.value.trim(), q = norm(raw), lvl = parseInt(level.value, 10);
      if (!(lvl >= 1 && lvl <= 100)) lvl = 0;
      var found = {P: 0, S: 0}, shown = 0;
      sections.forEach(function (sec) {
        var mine = sec.k === state.k;
        var here = mine && sec.s === state.s;
        sec.el.hidden = !here;
        if (!mine) return;
        sec.rows.forEach(function (r) {
          var ok = fits(r, q);
          if (ok) found[sec.s]++;
          if (!here) return;
          r.el.hidden = !ok;
          if (!ok) return;
          shown++;
          r.ways.forEach(function (w) { w.hidden = !state.m[w.getAttribute('data-m')]; });
          r.cells.forEach(function (c) { c.classList.toggle('hi', !!lvl && parseInt(c.getAttribute('data-l'), 10) > lvl); });
          r.lords.forEach(function (c) { c.classList.toggle('hi', !!lvl && parseInt(c.getAttribute('data-l'), 10) > lvl); });
          if (r.pct) r.pct.textContent = state.m.orb ? chance(r, lvl) : '';
        });
      });
      press(kinds, 'data-k', state.k);
      press(sides, 'data-s', state.s);
      sides.forEach(function (b) {
        var word = b.getAttribute('data-w');
        b.textContent = q ? sideBox.getAttribute('data-found').replace('{side}', word).replace('{n}', String(found[b.getAttribute('data-s')])) : word;
      });
      ticks.forEach(function (b) {
        var on = !!state.m[b.getAttribute('data-m')];
        b.classList.toggle('on', on);
        b.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      if (note) note.hidden = noteAt.indexOf(state.k + ':' + state.s) < 0;
      if (blank) blank.hidden = blankAt.indexOf(state.k) < 0;
      $('none').hidden = shown > 0;
      var params = [];
      if (kinds.length && state.k !== kinds[0].getAttribute('data-k')) params.push('k=' + encodeURIComponent(state.k));
      if (state.s !== 'P') params.push('s=' + state.s);
      var off = ['orb', 'ess', 'des'].filter(function (m) { return state.m[m]; });
      if (off.length < 3) params.push('m=' + (off.join(',') || '-'));
      if (raw) params.push('q=' + encodeURIComponent(raw));
      if (lvl) params.push('l=' + lvl);
      address(params);
    }

    [kindBox, sideBox, meansBox, $('fields')].forEach(function (el) { if (el) el.hidden = false; });
    var params = new URLSearchParams(location.search);
    var k = params.get('k'), s = params.get('s'), m = params.get('m'), q = params.get('q'), l = params.get('l');
    if (k && kinds.some(function (b) { return b.getAttribute('data-k') === k; })) state.k = k;
    if (s === 'P' || s === 'S') state.s = s;
    if (m) ['orb', 'ess', 'des'].forEach(function (x) { state.m[x] = m.split(',').indexOf(x) >= 0; });
    if (q) input.value = q;
    if (l && /^\d{1,3}$/.test(l)) level.value = l;
    apply();
    kinds.forEach(function (b) { b.addEventListener('click', function () { state.k = b.getAttribute('data-k'); apply(); }); });
    sides.forEach(function (b) { b.addEventListener('click', function () { state.s = b.getAttribute('data-s'); apply(); }); });
    ticks.forEach(function (b) {
      b.addEventListener('click', function () { var x = b.getAttribute('data-m'); state.m[x] = !state.m[x]; apply(); });
    });
    input.addEventListener('input', apply);
    level.addEventListener('input', function () { level.value = level.value.replace(/\D+/g, '').slice(0, 3); apply(); });
    window.addEventListener('pageshow', function (e) { if (e.persisted) apply(); });
  }

  function start() {
    if (document.querySelector('.md-index')) index();
    else if (document.querySelector('.md-class')) klass();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
