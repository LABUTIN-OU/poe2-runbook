// Страница «Боссы»: поиск. Все боссы уже в HTML — карточками по разделам игры; скрипт только ищет.
// Поиск — по имени на языке страницы, английскому имени и месту. Пока есть запрос — найденные без разделов, сверху то, что
// совпало с началом имени, в двух группах: сильнейший удар посчитан для героя с сопротивлениями 0% (акты) или 75%. Enter
// открывает первую карточку со страницей, Tab ведёт к ней; запрос хранится в адресе (?q=) и после «Назад» на месте.
// Собирается в assets/bosses.js; правится в work/site/src/bosses/bosses.js.
(function () {
  'use strict';
  function $(id) { return document.getElementById(id); }
  // сравнение без регистра; «ё» как «е»; знаки над латинскими буквами не мешают («e» находит «é»)
  function norm(s) {
    return String(s || '').toLowerCase().replace(/ё/g, 'е').normalize('NFD').replace(/([a-z])[̀-ͯ]+/g, '$1');
  }

  var items = [], found = [];

  // карточки разделов и карточки боссов карт: их список — на странице «Карты», здесь они только для поиска (<template>)
  function collect() {
    var more = $('more'), rows = [].slice.call(document.querySelectorAll('#sections .bc'));
    if (more && more.content) rows = rows.concat([].slice.call(more.content.querySelectorAll('.bc')));
    rows.forEach(function (el, i) {
      items.push({el: el, order: i, href: el.getAttribute('href'), name: norm(el.getAttribute('data-name')),
                  // data-also — имена других фаз босса: «Жеонор, порочный волк» находит графа
                  en: norm([el.getAttribute('data-en'), el.getAttribute('data-also')].join('|')), place: norm(el.getAttribute('data-place'))});
    });
  }

  // вес совпадения: начало имени, имя, английское имя, место
  function rank(it, q) {
    if (it.name.indexOf(q) === 0) return 0;
    if (it.name.indexOf(q) >= 0) return 1;
    if (it.en.indexOf(q) >= 0) return 2;
    if (it.place.indexOf(q) >= 0) return 3;
    return -1;
  }

  function filter() {
    var input = $('q'), raw = input.value, q = norm(raw).trim(), res = $('results'), count = $('count');
    // запрос — в адресе: после «Назад» со страницы босса он на месте
    var url = location.pathname + (q ? '?q=' + encodeURIComponent(raw.trim()) : '') + location.hash;
    if (url !== location.pathname + location.search + location.hash) history.replaceState(null, '', url);

    var groups = [].slice.call(res.children);
    groups.forEach(function (g) { g.hidden = true; g.lastChild.textContent = ''; });
    found = [];
    if (q) {
      items.forEach(function (it) {
        var r = rank(it, q);
        if (r >= 0) found.push({it: it, r: r});
      });
      found.sort(function (x, y) { return x.r - y.r || x.it.order - y.it.order; });
      // две группы — по герою, для которого посчитан удар; первой — та, где лучшее совпадение
      found.forEach(function (f) {
        var g = groups.filter(function (x) { return x.getAttribute('data-res') === f.it.el.getAttribute('data-res'); })[0];
        if (g.hidden) { g.hidden = false; res.appendChild(g); }
        g.lastChild.appendChild(f.it.el.cloneNode(true));
      });
    }
    $('sections').hidden = !!q;
    $('toc').hidden = !!q;
    res.hidden = !q || !found.length;
    $('none').hidden = !q || found.length > 0;
    count.textContent = q ? count.getAttribute('data-found').replace('{n}', String(found.length))
      : count.getAttribute('data-total');
  }

  function start() {
    var input = $('q');
    if (!input) return;
    collect();
    input.hidden = false;
    var q = new URLSearchParams(location.search).get('q');
    if (q) input.value = q;
    filter();
    input.addEventListener('input', filter);
    input.addEventListener('keydown', function (e) {
      if (e.key !== 'Enter') return;
      var first = found.filter(function (f) { return f.it.href; })[0];
      if (first) {
        e.preventDefault();
        location.href = first.it.href;
      }
    });
    // страница, восстановленная кнопкой «Назад» из памяти браузера: список — по тому, что в поле
    window.addEventListener('pageshow', function (e) { if (e.persisted) filter(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
