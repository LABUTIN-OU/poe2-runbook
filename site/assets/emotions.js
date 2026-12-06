// Раздел «Жидкие эмоции». Всё содержимое уже в HTML; скрипт только прячет лишнее.
// Страница рецептов: поиск по узлам и кнопки карт. Поиск — по названию узла (на языке страницы и английскому) и по
// тому, что узел даёт; пока в поле что-то есть, под схемой остаются одни найденные рецепты (строки правил прячутся,
// лестница эмоций стоит на месте — с ней сверяют найденное). Кнопка оставляет в большой таблице рецепты, все три
// эмоции которых падают на этих картах.
// Страница самоцветов: кнопки вида самоцвета — у каждой эмоции остаются свойства только для этого вида.
// Запрос и кнопки хранятся в адресе (?q=, ?t=, ?j=) и остаются после «Назад».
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

  // ---------- рецепты амулета ----------
  function recipes() {
    var input = $('q'), main = [], special = [], tier = '';
    var pills = [].slice.call(document.querySelectorAll('#tiers .ls-btn'));

    function collect(id, into) {
      [].forEach.call($(id).querySelectorAll('tbody tr'), function (tr) {
        into.push({el: tr, t: +tr.getAttribute('data-t'), text: norm(tr.cells[0].textContent + '|' + tr.cells[1].textContent)});
      });
    }

    function apply() {
      var raw = input.value, q = norm(raw).trim(), count = $('count'), params = [];
      if (q) params.push('q=' + encodeURIComponent(raw.trim()));
      if (tier !== '') params.push('t=' + tier);
      address(params);

      var found = 0, shown = 0, extra = 0;
      main.forEach(function (r) {
        var hit = !q || r.text.indexOf(q) >= 0;
        if (hit) found++;
        r.el.hidden = !hit || (tier !== '' && r.t > +tier);
        if (!r.el.hidden) shown++;
      });
      special.forEach(function (r) {
        r.el.hidden = !!q && r.text.indexOf(q) < 0;
        if (!r.el.hidden) extra++;
      });
      // часть без найденных строк прячется целиком; большая таблица остаётся с кнопками, если строки спрятала кнопка
      $('hidden').hidden = !extra;
      $('recipes').hidden = !found;
      $('rec').hidden = !shown;
      $('none-rec').hidden = !found || shown > 0;
      $('none').hidden = found + extra > 0;
      $('page').classList.toggle('searching', !!q);
      press(pills, 'data-t', tier);
      // число найденного — под полем, пока в нём что-то есть и что-то нашлось
      count.hidden = !q || found + extra === 0;
      count.textContent = count.getAttribute('data-found').replace('{n}', String(shown + extra));
    }

    collect('rec', main);
    collect('rec-hidden', special);
    input.hidden = false;
    $('tiers').hidden = false;
    var params = new URLSearchParams(location.search), q = params.get('q'), t = params.get('t');
    if (q) input.value = q;
    if (t && pills.some(function (b) { return b.getAttribute('data-t') === t; })) tier = t;
    apply();
    input.addEventListener('input', apply);
    pills.forEach(function (b) {
      b.addEventListener('click', function () { tier = b.getAttribute('data-t'); apply(); });
    });
    // страница, восстановленная кнопкой «Назад» из памяти браузера: строки — по тому, что в поле
    window.addEventListener('pageshow', function (e) { if (e.persisted) apply(); });
  }

  // ---------- самоцветы ----------
  function jewels() {
    var box = $('jtypes'), page = $('page'), kind = '';
    var pills = [].slice.call(box.querySelectorAll('.ls-btn'));
    var lines = [].map.call(document.querySelectorAll('.jl'), function (li) {
      return {el: li, kinds: (li.getAttribute('data-j') || '').split(' '), only: li.classList.contains('jalt')};
    });

    function apply() {
      address(kind ? ['j=' + kind] : []);
      // «Все»: свойства трёх видов и своё свойство алмаза; вид: только его строки (у алмаза — и «одно из трёх»)
      lines.forEach(function (r) {
        r.el.hidden = kind ? r.kinds.indexOf(kind) < 0 : r.only;
      });
      // какой вид выбран — знает и CSS: у свойства «для любого самоцвета» четыре картинки сменяются одной
      if (kind) page.setAttribute('data-j', kind); else page.removeAttribute('data-j');
      press(pills, 'data-j', kind);
    }

    box.hidden = false;
    var j = new URLSearchParams(location.search).get('j');
    if (j && pills.some(function (b) { return b.getAttribute('data-j') === j; })) kind = j;
    apply();
    pills.forEach(function (b) {
      b.addEventListener('click', function () { kind = b.getAttribute('data-j'); apply(); });
    });
  }

  function start() {
    if ($('q') && $('rec')) recipes();
    if ($('jtypes')) jewels();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
