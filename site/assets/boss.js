// Страница босса: переключатель уровня боя и петли ударов в рамках карточек.
// Всё остальное — уже в HTML: числа худшего уровня показаны, числа других уровней лежат в data-v («|» между уровнями,
// в порядке кнопок). Кнопки не перестраиваются: нажатие меняет их состояние, фокус остаётся на месте.
// Петля удара (связка с петлями и адрес роликов — work/site/tools/bosses/pages.py): в рамке — <video> на каждую стойку
// (видна первая, у каждого два источника: AV1, потом H.264), data-len — длина ролика, data-hits — моменты попадания.
// Играет, пока карточка на экране; стойки — по очереди; под рамкой полоса времени (красные отметки — попадания, белая
// точка — сейчас) и строка стоек (текущая — жирным). Ничто не меняет высоту карточки: места полосы и строки уже в HTML.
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
    // число карточки держит ширину своего самого длинного уровня: смена уровня не сдвигает соседнее число (по уровню
    // за проход: все числа записаны, потом все измерены)
    var nums = marked.filter(function (el) { return el.closest('.hc-num'); });
    function hold() {
      var w = nums.map(function () { return 0; });
      buttons.forEach(function (_, i) {
        nums.forEach(function (el) {
          var v = el.getAttribute('data-v').split('|');
          if (v[i] != null) el.textContent = v[i];
        });
        nums.forEach(function (el, j) { w[j] = Math.max(w[j], el.getBoundingClientRect().width); });
      });
      nums.forEach(function (el, j) { el.style.minWidth = Math.ceil(w[j]) + 'px'; });
      show(cur);
    }
    if (nums.length) {
      if (document.fonts && document.fonts.ready) document.fonts.ready.then(hold);
      else hold();
    }
  }

  function loops() {
    var cards = [];
    [].forEach.call(document.querySelectorAll('.hc-frame'), function (frame) {
      var vids = [].slice.call(frame.querySelectorAll('video'));
      if (!vids.length) return;
      var card = frame.closest('.hc');
      cards.push({
        card: card, vids: vids, i: 0, on: false,
        bar: card.querySelector('.mv-bar'),
        names: [].slice.call(card.querySelectorAll('.hc-cap span')),
        len: vids.map(function (v) { return parseFloat(v.getAttribute('data-len')) || 1; }),
        hits: vids.map(function (v) {
          return (v.getAttribute('data-hits') || '').split(' ').filter(Boolean).map(parseFloat);
        })
      });
    });
    if (!cards.length) return;
    var still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // полоса времени текущей стойки: отметки попаданий и точка «сейчас» (положение — через стиль элемента: встроенных
    // стилей страница не держит)
    function marks(c) {
      c.bar.textContent = '';
      c.hits[c.i].forEach(function (t) {
        var m = document.createElement('i');
        m.style.left = (100 * t / c.len[c.i]).toFixed(2) + '%';
        c.bar.appendChild(m);
      });
      c.dot = document.createElement('b');
      c.dot.style.left = '0%';
      c.bar.appendChild(c.dot);
    }
    function play(v) {
      var p = v.play();
      if (p && p.catch) p.catch(function () {});
    }
    function show(c, i) {
      c.vids[c.i].classList.remove('on');
      c.vids[c.i].pause();
      c.i = i;
      var v = c.vids[i];
      v.classList.add('on');
      c.names.forEach(function (s, j) { s.classList.toggle('mv-cur', j === i); });
      marks(c);
      try { v.currentTime = 0; } catch (e) { /* ещё не загружен — начнёт с начала */ }
      if (c.on && !still) play(v);
      // следующая стойка — заранее, чтобы смена была без паузы
      if (c.vids.length > 1) c.vids[(i + 1) % c.vids.length].preload = 'auto';
    }
    cards.forEach(function (c) {
      marks(c);
      if (c.vids.length === 1) {
        c.vids[0].loop = true;
      } else {
        c.vids.forEach(function (v, j) {
          v.addEventListener('ended', function () { if (j === c.i) show(c, (j + 1) % c.vids.length); });
        });
      }
    });

    function enter(c, on) {
      c.on = on;
      var v = c.vids[c.i];
      if (on) {
        if (v.preload !== 'auto') v.preload = still ? 'metadata' : 'auto';
        if (!still) play(v);
      } else {
        v.pause();
      }
    }
    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (entries) {
        entries.forEach(function (e) {
          cards.forEach(function (c) { if (c.card === e.target) enter(c, e.isIntersecting); });
        });
      }, {threshold: 0.25});
      cards.forEach(function (c) { io.observe(c.card); });
    } else {
      cards.forEach(function (c) { enter(c, true); });
    }
    (function tick() {
      cards.forEach(function (c) {
        if (c.on && c.dot) c.dot.style.left = (100 * Math.min(1, c.vids[c.i].currentTime / c.len[c.i])).toFixed(2) + '%';
      });
      window.requestAnimationFrame(tick);
    })();
  }

  function start() {
    levels();
    loops();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
