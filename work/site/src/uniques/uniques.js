// Раздел «Уникальные предметы». Всё содержимое уже в HTML; скрипт только прячет лишнее.
// Поиск — по названию предмета и белого предмета (на языке страницы и английскому), по источнику и по свойствам.
// Белый предмет со всеми уникальными, которые из него выходят, показывается целиком: сфера даёт один из них, и
// найденный всегда стоит рядом с остальными. Пока в поле что-то есть, под схемой остаются одни найденные строки
// (строки правил прячутся, схема стоит на месте). Кнопки оставляют предметы одного вида во всех трёх таблицах.
// Запрос и кнопка хранятся в адресе (?q=, ?k=) и остаются после «Назад».
(function () {
  'use strict';
  function $(id) { return document.getElementById(id); }
  // сравнение без регистра; «ё» как «е»; знаки над латинскими буквами не мешают
  function norm(s) {
    return String(s || '').toLowerCase().replace(/ё/g, 'е').normalize('NFD').replace(/([a-z])[\u0300-\u036f]+/g, '$1');
  }
  function address(params) {
    var url = location.pathname + (params.length ? '?' + params.join('&') : '') + location.hash;
    if (url !== location.pathname + location.search + location.hash) history.replaceState(null, '', url);
  }
  function press(pills, attr, value) {
    pills.forEach(function (b) {
      var on = b.getAttribute(attr) === value;
      b.classList.toggle('on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function start() {
    var input = $('q'), box = $('kinds'), kind = '';
    if (!input || !box) return;
    var pills = [].slice.call(box.querySelectorAll('.ls-btn'));
    var sections = [{sec: $('orb'), table: $('t-orb')}, {sec: $('drop'), table: $('t-drop')}, {sec: $('boss'), table: $('t-src')}];
    var groups = [];
    sections.forEach(function (s, index) {
      [].forEach.call(s.table.tBodies, function (body) {
        var from = body.querySelector('td.c-from');
        var g = {el: body, at: index, k: body.getAttribute('data-k') || '', from: from, rows: [],
                 text: norm(body.textContent + '|' + (body.getAttribute('data-s') || ''))};
        // предметы одного источника бывают разных видов: в третьей таблице строки прячутся по одной
        if (index === 2) {
          g.src = norm(from.textContent);
          [].forEach.call(body.rows, function (tr) {
            var text = '';
            [].forEach.call(tr.cells, function (td) { if (td !== from) text += td.textContent + '|'; });
            g.rows.push({el: tr, k: tr.getAttribute('data-k') || '', text: norm(text + (tr.getAttribute('data-s') || ''))});
          });
        }
        groups.push(g);
      });
    });

    function apply() {
      var raw = input.value, q = norm(raw).trim(), count = $('count'), params = [], found = 0, shown = [0, 0, 0];
      if (q) params.push('q=' + encodeURIComponent(raw.trim()));
      if (kind) params.push('k=' + kind);
      address(params);
      groups.forEach(function (g) {
        var n = 0;
        if (g.at === 2) {
          var first = null, whole = q && g.src.indexOf(q) >= 0;
          g.rows.forEach(function (r) {
            var ok = (!kind || r.k === kind) && (!q || whole || r.text.indexOf(q) >= 0);
            r.el.hidden = !ok;
            if (ok) { n++; if (!first) first = r.el; }
          });
          // ячейка источника — в первой из оставшихся строк и высотой во все оставшиеся
          if (first) {
            if (g.from.parentNode !== first) first.insertBefore(g.from, first.firstChild);
            g.from.rowSpan = n;
          }
        } else if ((!kind || g.k === kind) && (!q || g.text.indexOf(q) >= 0)) {
          n = 1;
        }
        g.el.hidden = !n;
        found += n;
        shown[g.at] += n;
      });
      sections.forEach(function (s, index) { s.sec.hidden = !shown[index]; });
      $('none').hidden = found > 0;
      $('page').classList.toggle('searching', !!q);
      press(pills, 'data-k', kind);
      count.hidden = !q || !found;
      count.textContent = count.getAttribute('data-found').replace('{n}', String(found));
    }

    input.hidden = false;
    box.hidden = false;
    var params = new URLSearchParams(location.search), q = params.get('q'), k = params.get('k');
    if (q) input.value = q;
    if (k && pills.some(function (b) { return b.getAttribute('data-k') === k; })) kind = k;
    apply();
    input.addEventListener('input', apply);
    pills.forEach(function (b) {
      b.addEventListener('click', function () { kind = b.getAttribute('data-k'); apply(); });
    });
    window.addEventListener('pageshow', function (e) { if (e.persisted) apply(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
