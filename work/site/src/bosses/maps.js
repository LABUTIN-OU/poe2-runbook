// Страница «Карты» раздела «Боссы»: поиск. Все карты уже в HTML — карточками по алфавиту; биом — свой адрес (рисунки над
// картами и в карточках — ссылки), скрипт только ищет. Поиск — по названию карты на языке страницы, английскому названию и
// именам боссов; карточки, где нет совпадения, прячутся. Enter открывает босса первой найденной карты; запрос хранится в
// адресе (?q=), остаётся после «Назад» и при переходе к другому биому в отборе; биом в карточке открывает все его карты.
// Собирается в assets/maps.js; правится в work/site/src/bosses/maps.js.
(function () {
  'use strict';
  function $(id) { return document.getElementById(id); }
  // сравнение без регистра; «ё» как «е»; знаки над латинскими буквами не мешают («e» находит «é»)
  function norm(s) {
    return String(s || '').toLowerCase().replace(/ё/g, 'е').normalize('NFD').replace(/([a-z])[̀-ͯ]+/g, '$1');
  }

  var rows = [], pills = [];

  function collect() {
    [].forEach.call(document.querySelectorAll('.bc.map'), function (el) {
      rows.push({el: el, text: norm([el.getAttribute('data-name'), el.getAttribute('data-en'),
                                     el.getAttribute('data-boss')].join('|'))});
    });
    [].forEach.call(document.querySelectorAll('.biome-switch a'), function (a) {
      pills.push({el: a, href: a.getAttribute('href')});
    });
  }

  function filter() {
    var raw = $('q').value, q = norm(raw).trim(), shown = 0, count = $('count');
    var search = q ? '?q=' + encodeURIComponent(raw.trim()) : '';
    var url = location.pathname + search + location.hash;
    if (url !== location.pathname + location.search + location.hash) history.replaceState(null, '', url);
    rows.forEach(function (r) {
      r.el.hidden = !!q && r.text.indexOf(q) < 0;
      if (!r.el.hidden) shown++;
    });
    // часть, где ничего не нашлось, прячется вместе со своим заголовком
    [].forEach.call(document.querySelectorAll('.map-sec'), function (sec) {
      sec.hidden = !sec.querySelector('.bc.map:not([hidden])');
    });
    // другой биом — с тем же запросом
    pills.forEach(function (p) { p.el.setAttribute('href', p.href + search); });
    $('none').hidden = shown > 0;
    count.textContent = q ? count.getAttribute('data-found').replace('{n}', String(shown))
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
      var first = null;
      rows.some(function (r) {
        first = !r.el.hidden && r.el.querySelector('a.bc-boss');
        return !!first;
      });
      if (first) {
        e.preventDefault();
        location.href = first.getAttribute('href');
      }
    });
    // страница, восстановленная кнопкой «Назад» из памяти браузера: карточки — по тому, что в поле
    window.addEventListener('pageshow', function (e) { if (e.persisted) filter(); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
