// Страница «Ролики»: как прислать свой ролик удара. Босс и удар — в адресе (?boss=asinia&atk=blast) и названы в
// заголовке; без удара — кадр для начала страницы босса. Кнопка открывает письмо на почту сайта (assets/config.js,
// contact) с темой «Ролик: <босс> — <удар>» и заготовленными строками; в теме — и английское имя босса с ключом удара,
// чтобы автор понял, о чём письмо, на каком бы языке оно ни было. Формы загрузки нет: ролик ставит на сайт автор.
// Имена — assets/bosses-<код>.js (window.BOSS_NAMES: [имя, английское имя, {ключ удара: имя}]), слова — в атрибутах
// страницы. Собирается в assets/clips.js; правится в work/site/src/bosses/clips.js.
(function () {
  'use strict';
  var C = window.RUNBOOK_SITE || {}, N = window.BOSS_NAMES || {};
  function $(id) { return document.getElementById(id); }
  // имя из адреса — только своё свойство таблицы имён: «constructor», «__proto__», «toString» — не босс и не удар
  function own(obj, key) {
    return obj && key != null && Object.prototype.hasOwnProperty.call(obj, key) ? obj[key] : null;
  }

  function start() {
    var p = new URLSearchParams(location.search);
    var slug = p.get('boss'), key = p.get('atk');
    var boss = own(N, slug);
    var atk = boss && key ? own(boss[2], key) : null;
    var frame = !!boss && !key;
    var head = $('clip-for'), mail = $('mail');
    var what = boss ? boss[0] + (atk ? ' — ' + atk : frame ? ' — ' + head.getAttribute('data-frame') : '') : '';
    var tag = boss ? ' [' + (boss[1] !== boss[0] ? boss[1] + ' · ' : '') + (atk ? key : frame ? 'frame' : slug) + ']' : '';
    var subject = mail.getAttribute('data-subject') + (what ? ': ' + what + tag : '');
    if (what) {
      head.textContent = what;
      document.title = what + ' · ' + document.title;
    }
    if (frame) {
      ['what-shoot', 'what-next'].forEach(function (id) { $(id).textContent = $(id).getAttribute('data-frame'); });
    }

    var addr = C.contact || '';
    if (/^[^@\s]+@[^@\s]+$/.test(addr)) {
      var body = mail.getAttribute('data-body').split('|').join(' \r\n') + ' \r\n';
      mail.href = 'mailto:' + addr + '?subject=' + encodeURIComponent(subject) + '&body=' + encodeURIComponent(body);
    } else if (/^https:\/\//.test(addr)) {
      mail.href = addr;
    } else {
      mail.hidden = true;
    }
    // адрес виден и текстом: письмо по ссылке открывается не у всех
    $('addr').textContent = addr;
    $('addr-line').hidden = !addr;
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
