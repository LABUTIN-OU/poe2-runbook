// Страница босса: переключатель уровня боя и строки таблицы, которые ведут к карточке удара.
// Всё остальное — уже в HTML: числа худшего уровня показаны, числа других уровней лежат в data-v («|» между уровнями,
// в порядке кнопок). Кнопки не перестраиваются: нажатие меняет их состояние, фокус остаётся на месте.
// Собирается в assets/boss.js (work/site/tools/build_site.py); правится в work/site/src/bosses/boss.js.
(function () {
  'use strict';

  function levels() {
    var box = document.getElementById('level-switch');
    if (!box) return;
    var buttons = [].slice.call(box.querySelectorAll('.ls-btn'));
    var marked = [].slice.call(document.querySelectorAll('[data-v]'));
    var cur = buttons.length - 1;
    function show(i) {
      cur = i;
      buttons.forEach(function (b, j) {
        b.classList.toggle('on', j === i);
        b.setAttribute('aria-pressed', j === i ? 'true' : 'false');
      });
      marked.forEach(function (el) {
        var v = el.getAttribute('data-v').split('|');
        if (v[i] != null) el.textContent = v[i];
      });
    }
    buttons.forEach(function (b, i) {
      b.addEventListener('click', function () { if (i !== cur) show(i); });
    });
    box.hidden = false;
  }

  // строка таблицы целиком ведёт к карточке своего удара (ссылка — имя удара)
  function rows() {
    [].forEach.call(document.querySelectorAll('.atk-table tbody tr'), function (tr) {
      var link = tr.querySelector('.c-name a');
      if (!link) return;
      tr.addEventListener('click', function (e) {
        if (!e.target.closest('a')) link.click();
      });
    });
  }

  function start() {
    levels();
    rows();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
