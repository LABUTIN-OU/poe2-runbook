# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка страниц враждебными планами — одной командой, на пробной странице:

    python -X utf8 planner/hostile_pages.py [--port 4771] [--no-csp] [--planner <папка>] [--families img,dquote]

Что делает. Пробная папка (временная): библиотека с одним своим планом героя «Проба» (план проекта с вымышленными
кодами и названиями фильтров; написан для прежней версии игры — на маршруте этой, for_this_game; к нему hostile.enrich дописывает записи, в которых заполнено каждое поле схемы), лог (до «Пробы»
играли ещё двумя), фильтры, настройки игры, «буфер обмена» — файл. Сервер программы (server.py этой папки или --planner) на свободном
порту 4771–4779; Chrome без окна (DevTools по своему порту, свой временный профиль). Каждый враждебный план
(hostile.text_plans: в каждом текстовом поле — разметка с обработчиком, закрытие атрибута и тега, ссылки javascript:
и data:, кавычки… со своим номером) идёт настоящим путём: файл плана → POST /api/plans {import} (библиотека) →
{use} (план выбран героем). Потом каждый вид (VIEWS): «Игра» (список героев и планов, «Новый план», «Настройки», раскрытые
цели, каждый шаг ленты с его боями и ударами босса, карты дерева, окна под мышью, окно сравнения скопированного предмета) и она же на
шаге карт (их боссы и тиры, поиск карты, атлас), «Крафт» (слоты, «Возможные свойства» и поиск свойства), «Разбор» (каждая часть игры,
каждый шаг, окна под мышью; рядом с другими героями и о том, кто погиб), «Редактор» — все вкладки, каждая до последней карточки,
окна поверх игры: список шага (/?ov=list, раскрытый Alt), ответ на копию (/?ov=answer) — предмета, ресурса, который вкладывают в
надетое, камня, который вставляют в умение, и самоцвета, о котором ответ говорит шагом плана, — окно дерева (/?ov=tree), счётчик опыта (/?ov=xp). Последним — «Редактор» в правке, на
своей копии этого плана (Mine): по вкладкам подряд испробованы кнопка, список и поле каждого вида, меню узлов на картах, запись.
Враждебный план программа вправе не записать, план героя — нет. Герой носит одну вещь и огранил два умения (SKILLS). Память браузера
перед каждым видом пуста: что раскрыто на одном, на другом ничего не закроет. Чего проверка искала и не встретила ни на одном виде,
она назовёт: там она ничего не видела (absent).

Что считается провалом:
  * отметка: window.__hit — код из плана выполнился;
  * разметка из плана легла разметкой (элемент с data-zz или тег x-zz появился в документе хоть на миг — следит
    MutationObserver с первого мгновения страницы) или ссылка javascript: / data: в href / src;
  * нарушение Content-Security-Policy (страница пыталась выполнить то, что политика запрещает) — с исправленными
    страницами их быть не должно; с --no-csp политика выключена (Page.setBypassCSP) — проверка одних esc;
  * ошибка JavaScript (исключение, необработанное обещание, console.error) или пустая страница.
Ошибки сети (картинка 404 у вымышленного рисунка цели) — не провал, считаются отдельно.

Вид читается, когда он нарисован: на нём стоит то, что страница ставит только с данными (MARKS), а не заглушка
«Подключаюсь…» или «Загрузка…», и страница получила всё, что спросила (WATCH). Не дождались за READY_WAIT секунд — вид
«не готов»: он не прочитан, «чисто» о нём не говорится, и плану героя это не прощается. Ошибка страницы на плане героя —
тоже «не готов»: нарисована она не вся, а чужим планам эту ошибку прощают. И вид, с вкладки которого увело нажатие: что
на ней не раскрыто, осталось непрочитанным. «Пусто» — окно поверх игры, которому нечего показать и на плане героя (план
пройден, свободных очков нет).

Ни одна кнопка, которая открывает браузер системы (/api/open) или выбирает папку игры (/api/game), не нажимается, а сами эти
адреса у страницы закрыты (Network.setBlockedURLs). Других узлов, кроме 127.0.0.1, для этого Chrome нет (--host-resolver-rules):
наружу ничего не уходит.

Итог — строка «0 срабатываний из N» (N — вставок, которые побывали на страницах: поля × виды) и подробности в JSON;
код выхода 0 — чисто, 1 — есть провалы, 2 — проверка не прошла: есть неготовые виды, что-то не встретилось ни на одном виде
(absent), программа чего-то не посчитала (failures), порт занят, сервер или Chrome не запустились, сама проверка оборвалась на ошибке.
"""
import argparse
import base64
import ctypes
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildplan  # noqa: E402
import core  # noqa: E402
import hostile  # noqa: E402
import landmarks  # noqa: E402
import planfiles  # noqa: E402
import planlib  # noqa: E402

PORTS = range(4771, 4780)
CHROMES = [r'C:\Program Files\Google\Chrome\Application\chrome.exe',
           r'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe',
           r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
           r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe']

# Подробная копия (Ctrl+Alt+C): по простой программа просит подробную, и «Возможных свойств» и ответа о ресурсе на странице нет
ITEM = '''Класс предмета: Нательные доспехи
Редкость: Редкий
Колючий спаситель
Полные латы
--------
Броня: 358 (augmented)
--------
Требуется: Уровень 36, 54 Сила
--------
Уровень предмета: {n}
--------
{{ Префикс "Массивный" (Уровень: 7) — Здоровье }}
+95(85-99) к максимуму здоровья
{{ Префикс "Шипованный" (Уровень: 10) — Броня }}
+36(28-56) к броне
'''
RESOURCE = '''Класс предмета: Валюта
Редкость: Валюта
Сфера возвышения
--------
Размер стопки: 3/20
'''
GEM = '''Класс предмета: Неогранённые камни поддержки
Редкость: Валюта
Неогранённый камень поддержки (уровень 5)
--------
Размер стопки: 3/20
'''
# Гнёзд у героя ещё нет: ответ называет шаг плана, к которому первое из них откроется
JEWEL = '''Класс предмета: Самоцветы
Редкость: Редкий
Колючий осколок
Сапфир
--------
Уровень предмета: 75
--------
{ Префикс "Shimmering" (Уровень: 1) }
12(12-18)% увеличение максимума энергетического щита
'''
CLIP = 1 << 14              # байт в файле копии — всегда столько (clip_in); самая длинная вещь проверок — сотни байт
# Умение с его камнем поддержки: чей это призрак, данные игры не говорят, и окно F2 называет его словами плана. И умение, которое план
# уже снял, а герой нет. Камень программа узнаёт по названию в скобках — во враждебном плане оно остаётся
SPECTRE = 'Spectre: Proba'
SKILLS = {'qz-spectre': ' (%s)' % SPECTRE, 'qz-support': ' (Brutality I)', 'qz-old': ' (Spark)'}

# Сторож страницы — ставится до её собственных скриптов (Page.addScriptToEvaluateOnNewDocument): нарушения политики,
# ошибки, вставленная разметка и опасные ссылки — всё, что появилось хоть на миг.
PROBE = r'''
(() => {
  const S = window.__probe = {csp: [], err: [], zz: [], links: [], inline: [], seen: new Set()};
  // какие поля плана побывали на странице текстом (номер поля стоит в каждой вставке): счёт покрытия
  const TAG = /(?:__hit=|x-zz&gt;|x-zz>|Ш)(\d+)/g;
  const tags = s => { if (s) for (const m of String(s).matchAll(TAG)) S.seen.add(+m[1]); };
  addEventListener('securitypolicyviolation', e => S.csp.push([e.violatedDirective, String(e.blockedURI || ''),
    String(e.sample || '').slice(0, 80), e.lineNumber || 0]));
  addEventListener('error', e => { if (e instanceof ErrorEvent) S.err.push(String(e.message) + ' @' + e.lineno + ':' + e.colno); }, true);
  addEventListener('unhandledrejection', e => S.err.push('rejection: ' + String(e.reason && (e.reason.stack || e.reason)).slice(0, 300)));
  const ce = console.error.bind(console);
  console.error = (...a) => { S.err.push('console.error: ' + a.map(String).join(' ').slice(0, 300)); ce(...a); };
  const bad = v => /^\s*(javascript|data|vbscript):/i.test(v || '');
  const look = n => {
    if (!n || n.nodeType !== 1) return;
    tags(n.textContent);
    for (const el of [n, ...n.querySelectorAll('*')]) {
      for (const a of ['title', 'aria-label', 'value', 'placeholder', 'alt']) if (el.hasAttribute(a)) tags(el.getAttribute(a));
      if (el.hasAttribute('data-zz') || el.localName === 'x-zz') S.zz.push(el.outerHTML.slice(0, 160));
      for (const a of ['href', 'src', 'action', 'formaction', 'xlink:href', 'srcdoc'])
        if (el.hasAttribute(a) && (a === 'srcdoc' || bad(el.getAttribute(a)))) S.links.push(el.localName + ' ' + a + '=' + el.getAttribute(a).slice(0, 80));
      for (const at of el.attributes) if (/^on/i.test(at.name)) S.inline.push(el.localName + ' ' + at.name + '=' + at.value.slice(0, 60));
    }
  };
  new MutationObserver(ms => {
    for (const m of ms) {
      for (const n of m.addedNodes) { if (n.nodeType === 3) tags(n.data); else look(n); }
      if (m.type === 'attributes') look(m.target);
    }
  }).observe(document, {childList: true, subtree: true, attributes: true, characterData: true,
                         attributeFilter: ['href', 'src', 'data-zz', 'srcdoc', 'title', 'value']});
})();
'''

# Чего страница ещё ждёт (open): ответов программы и дел, которые сама отложила на миг. Какие ответы до неё не дошли
# (lost; дошёл со второго раза — снимается) и сколько состояний принёс ей поток событий (states). Ставится до скриптов
# страницы (read_view) и говорит точно при любой нагрузке: ответ и состояние считаются пришедшими, когда страница их
# разложила и успела спросить следующее. __calm — пауза действий: после нажатия ждёт и ответов на него. __act ведёт сами
# действия: пока они идут, перерисовать страницу могут только они, иначе то, что ещё не нажато, осталось бы без щелчка. __once —
# много правок подряд: то, что страница откладывает после каждой (проверка плана — секунда), она делает один раз, в конце.
WATCH = r'''
(() => {
  const C = window.__calls = {open: [], lost: [], states: 0, held: null, later: null, last: 0};
  const set = window.setTimeout, stop = window.clearTimeout, every = window.setInterval;
  const sleep = ms => new Promise(r => set(r, ms));
  const done = name => C.open.splice(C.open.indexOf(name), 1);
  const follow = (name, run) => {
    C.open.push(name);
    const end = () => set(() => done(name), 0);
    return run().then(v => { C.lost = C.lost.filter(x => x !== name); end(); return v; },
                      e => { C.lost.push(name); end(); throw e; });
  };
  // при многих прогонах сразу Windows отказывает в новом соединении (net::ERR_NO_BUFFER_SPACE), а страница такой запрос
  // не повторит и останется без части вида: спросить за неё ещё, до трёх раз (GET — без method)
  const ask = window.fetch;
  const get = (a, n) => ask.apply(window, a).catch(e => {
    if (!n || (a[1] && a[1].method)) throw e;
    return sleep(500).then(() => get(a, n - 1));
  });
  window.fetch = (...a) => follow(String(a[0] && a[0].url || a[0]), () => get(a, 3));
  for (const k of ['json', 'text', 'blob', 'arrayBuffer']) {
    const read = Response.prototype[k];
    Response.prototype[k] = function () { return follow(this.url.replace(location.origin, ''), () => read.call(this)); };
  }
  // отложенное: перерисовка, повтор запроса, запрос после паузы. Дольше 2,5 с — уборка и часы, их вид не ждёт
  const soon = new Map();
  window.setTimeout = (f, ms = 0, ...a) => {
    if (typeof f !== 'function' || ms > 2500) return set(f, ms, ...a);
    if (C.later && ms >= 300) {
      C.later.set(--C.last, () => f(...a));
      return C.last;
    }
    const name = 'отложенное на ' + ms + ' мс', id = set(() => {
      soon.delete(id);
      try { f(...a); } finally { done(name); }
    }, ms);
    soon.set(id, name);
    C.open.push(name);
    return id;
  };
  window.clearTimeout = id => {
    if (C.later && C.later.delete(id)) return;
    if (soon.has(id)) done(soon.get(id));
    soon.delete(id);
    stop(id);
  };
  window.setInterval = (f, ms, ...a) => every(() => { if (!C.held) f(...a); }, ms);
  // поток состояний: общий на все окна (static/stream.js), не загрузился — свой EventSource
  const came = (from, m, state) => {
    if (C.held) {
      m.stopImmediatePropagation();
      C.held.push(() => from.dispatchEvent(new MessageEvent('message', {data: m.data})));
    } else if (state) set(() => C.states++, 0);
  };
  window.SharedWorker = class extends SharedWorker {
    constructor(...a) { super(...a); this.port.addEventListener('message', m => came(this.port, m, m.data && m.data.data)); }
  };
  window.EventSource = class extends EventSource {
    constructor(...a) { super(...a); this.addEventListener('message', m => came(this, m, m.data)); }
  };
  window.__calm = async ms => {
    await sleep(ms);
    while (C.open.length) await sleep(20);
  };
  window.__once = async run => {
    C.later = new Map();
    try {
      return await run();
    } finally {
      const later = C.later;
      C.later = null;
      for (const go of later.values()) go();
      await window.__calm(0);
    }
  };
  window.__act = async run => {
    C.held = [];
    try {
      await window.__calm(0);
      return await run();
    } finally {
      const held = C.held;
      C.held = null;
      for (const show of held) show();
    }
  };
})();
'''

# Как нажимать — начало действий обеих проверок (ACTIONS здесь и в lang_pages.py). Кнопки «отметить», «надеть», «убрать», ссылки
# и выбор героя / плана не нажимаются (OUT); план правит один tryout, и только свою копию (Mine). После каждого нажатия страницу
# читает __look, если проверка его поставила. give — что дала с собой проверка: готовые правки и файлы (read_view).
PRESS = r'''
(async (kind, give) => {
  const wait = window.__calm;
  const OUT = 'a, [data-fpage], [data-planfile], [data-cxpick], [data-cxrun], [data-cxgone], [data-cxrm], [data-cxyes], ' +
    '[data-cxadd], [data-cxsame], [data-goal], [data-move], [data-hold], [data-wear], [data-off], [data-set], [data-forget], ' +
    '[data-copydrop], [data-copyrow], [data-amark], [data-afrom], [data-atlasask], [data-hattr], [data-pendoff], [data-cfgv], ' +
    '[data-lang], [data-lgt], [data-leave], [data-gamepick]';
  const SKIP = OUT + ', input, select, textarea';
  const tab = () => (document.querySelector('#hbar .tabs .on') || {dataset: {}}).dataset.tab;
  // parts — строки, которые страница поставила в el подряд («не сохранено: …; …»): каждую прочитать отдельно
  const look = (el, parts) => { if (window.__look) window.__look(el, parts); };
  const press = async (el, pause) => {
    el.click();
    await wait(pause);
    look();
  };
  // что искали и было ли оно на странице (yes). Чего нет ни на одном виде, того проверка не видела — и скажет об этом (absent).
  // Имя шага и рода карты в sel — из плана: в счёте их нет
  const met = window.__met = {};
  const meet = (name, yes) => { met[name] = met[name] || yes; };
  const every = sel => {
    for (const part of sel.split(', ')) meet(part.replace(/(data-(?:peek|tkind)=)"[^"]+"/, '$1"…"'), !!document.querySelector(part));
    return Array.from(document.querySelectorAll(sel));
  };
  // что по sel можно нажать: [[ключ, кнопка], …]. Ключ — свои data-* из sel и счёт среди таких же: по нему кнопку находят
  // и после перерисовки
  const found = sel => {
    const same = {};
    return every(sel).map(el => {
      const own = el.getAttributeNames().filter(a => sel.includes('[' + a)).map(a => a + '=' + el.getAttribute(a)).join(' ');
      return [own + ' #' + (same[own] = (same[own] || 0) + 1), el];
    }).filter(([, el]) => !el.matches(SKIP) && !el.closest('a') && !el.disabled);
  };
  // нажать каждую кнопку по разу, кроме did. Нажатие перерисовывает страницу и снимает остальные, поэтому следующая ищется
  // заново. Со вкладки редактора вправе увести только кнопки away, и нажимают их последними: что не раскрыто до них,
  // осталось бы непрочитанным
  const click = async (sel, max = 40, pause = 40, away = false, did = new Set()) => {
    let n = 0;
    for (let next; n < max && (next = found(sel).find(([key]) => !did.has(key))); n++) {
      const [key, el] = next, at = tab();
      did.add(key);
      await press(el, pause);
      if (!away && tab() !== at) throw new Error('со вкладки ' + at + ' увело нажатие ' + key);
    }
    return n;
  };
  // «Дерево»: каждая версия каждого рода. Другой род («атлас», «восхождение») убирает версии прежнего
  const trees = async pause => {
    for (const kind of Array.from(every('[data-tkind]'), b => b.dataset.tkind)) {
      await click('[data-tkind="' + kind + '"]', 1, pause);
      await click('[data-tver]', 40, pause);
    }
  };
  // карточки вкладки редактора — все, до конца самого длинного плана: раскрыть карточку и всё внутри неё. Нажатие
  // перерисовывает вкладку со всем, что на ней раскрыто, поэтому открытыми остаются последние восемь. Снизу вверх: свой список
  // слота открыт с самого начала, и его кнопка его закроет — строки внутри к этому времени раскрыты, а закрывать их уже незачем
  const cards = async pause => {
    const sel = '[data-more], [data-rmore], [data-smore], [data-stopen], [data-sso]', all = found(sel).map(([key]) => key);
    const did = new Set(all), open = [], stands = card => found(sel).some(([key]) => key === card);
    const one = async (card, max) => {
      did.delete(card);
      await click(sel, max, pause, false, did);
    };
    for (const card of all.reverse()) {
      if (!stands(card)) throw new Error('на вкладке ' + tab() + ' пропала карточка ' + card);
      await one(card, Infinity);
      const old = open.push(card) > 8 && open.shift();
      if (old && stands(old)) await one(old, 1);
    }
    await click('[data-tmap]', 40, pause);
  };
  // «Игра»: лента показывает семь шагов. Отлистать её к началу маршрута и пройти до конца: карточка каждого шага и на
  // ней каждый бой. Потом — обратно к текущему шагу
  const steps = async pause => {
    while (await click('.route > [data-strip]:first-child', 1, pause));
    do {
      for (const id of Array.from(document.querySelectorAll('.route > [data-peek]'), b => CSS.escape(b.dataset.peek))) {
        await click('.route > [data-peek="' + id + '"]', 1, pause);
        await click('details.bz > summary', Infinity, pause);
        await moves();
      }
    } while (await click('.route > [data-strip]:last-child', 1, pause));
    await click('[data-peek=""]', 1, pause);
  };
  // «Крафт»: «ещё N — слабее», «Возможные свойства» каждой стороны предмета, с каждым способом и видом вставок и без него
  const craft = async pause => {
    await click('[data-crp], [data-pm="open"]', 2, pause);
    for (const side of 'PSK') {
      await click('[data-pms="' + side + '"]', 1, pause);
      await click('[data-pm="mean"], [data-pm="kind"]', Infinity, pause);
    }
    await seek(pause);
  };
  // «Разбор»: каждая часть игры и каждый акт, строка каждого шага, каждый порядок. Потом — рядом с одним героем, рядом с двумя и о
  // том, кем играли раньше всех (в пробе он погиб): у них свои слова
  const review = async pause => {
    const whole = async () => {
      await click('[data-rvo]', 1, pause);
      await peep();
      for (const n of every('tr.rv-st').keys()) {
        const row = document.querySelectorAll('tr.rv-st')[n];
        if (!row.matches('.rv-open')) await press(row, pause);
      }
      await click('[data-rvo]', 40, pause);
    };
    // герой n из списка list, который открывает кнопка opens; список сравнения остаётся открытым
    const hero = async (opens, list, n) => {
      if (!document.querySelector(list)) await click(opens, 1, pause);
      const row = every(list + ' button').at(n);
      if (!row) return;
      await press(row, pause);
      await whole();
    };
    await click('#rv-part button:not(#rv-actb)', Infinity, pause);
    for (let n = 0, acts = 1; n < acts; n++) {
      await click('#rv-actb', 1, pause);
      const rows = every('#rv-alist button:not(:disabled)');
      acts = rows.length;
      if (rows[n]) await press(rows[n], pause);
    }
    await click('#rv-part button', 1, pause);       // вся игра
    await whole();
    for (const n of [0, 1]) await hero('#rv-cmph', '#rv-blist', n);
    await hero('#rv-hpick', '#rv-hlist:not([hidden])', -1);
  };
  // поле поиска (карта или босс, свойство): весь список, по букве, пустой ответ, потом первая строка — и что нашлось
  const type = async (el, text, pause) => {
    el.value = text;
    el.dispatchEvent(new Event('input', {bubbles: true}));
    await wait(pause);
    look();
  };
  const seek = async pause => {
    for (const el of every('[data-pick], #pm-q')) {
      el.focus();
      for (const text of ['', 'a', 'qzqz', '']) await type(el, text, pause);
      const row = el.matches('#pm-q') ? null : every('.pk-list:not([hidden]) [data-pkrow]')[0];
      if (row) await press(row, pause);
      el.blur();
      await wait(pause);
      await moves('.bz-res');
    }
  };
  // «Игра»: карточка каждого умения. У умения вещи, которого в плане нет, — и камни, которые в него встают: список, по букве, пустой ответ.
  // Кнопки «снять» и «вынуть камень» — отметки в забеге: их видно, а нажать их нельзя
  const skills = async pause => {
    for (const did = new Set(); await click('[data-skill]', 1, pause, false, did);) {
      every('[data-off], [data-sock]');
      if (await click('[data-sockadd]', 1, 300)) for (const text of ['a', 'qzqz', '']) await type(every('[data-sockq]')[0], text, pause);
    }
  };
  const escape = async () => {
    document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true})); await wait(100);
  };
  // файл, который отдал игрок, — в список планов: так же его отдаёт кнопка «Добавить план из файла»
  const hand = async (text, pause) => {
    const file = Object.assign(document.createElement('input'), {type: 'file', id: 'ctxfile', hidden: true}), box = new DataTransfer();
    document.body.append(file);
    box.items.add(new File([text], 'qx.json'));
    file.files = box.files;
    file.dispatchEvent(new Event('change', {bubbles: true}));
    await wait(pause);
    file.remove();
  };
  // меню шапки: «Настройки», из них «О программе» и в нём условия files, «Герои и планы», «Новый план»
  const header = async (...files) => {
    await click('[data-cfg="toggle"]', 1, 300);
    const open = every('[data-cfgv="about:open"]')[0], shut = '#abt [data-abt="shut"]';
    if (open) {
      await press(open, 700);
      window.__about = [];
      for (const name of files) {
        if (!await click('#abt [data-abt="file:' + name + '"]', 1, 700)) continue;
        const pre = document.querySelector('#abt pre.abx');
        if (pre && pre.textContent.length > 200) window.__about.push(name);
        await click(shut, 1, 200);
      }
      await click(shut, 1, 200);
    }
    await escape();
    await click('[data-ctx="toggle"]', 1, 300);
    await click('[data-cxall]', 1, 200);
    // о чём программа сперва спрашивает: первое нажатие — только вопрос. План сменился бы без вопроса, когда герой не в игре или
    // программа ещё спрашивает, какой план его
    for (const sel of ['[data-cxrun]', '[data-cxgone$=":on"]', '[data-cxrm]']) for (const el of every(sel).slice(0, 1)) await press(el, 100);
    const {plans} = await (await fetch('/api/plans')).json(), other = every('.planrow:not(.cur)[data-cxpick]')[0];
    if (other && plans.inGame && !plans.ask) await press(other, 100);
    // файлы, которые отдал игрок: не план — отказ, страницы и самой программы; присланный план, который уже есть, — вопрос, заменить
    // ли его (свой план программа добавила бы ещё одним без вопроса)
    const got = plans.list.find(p => p.received);
    for (const text of ['qzqz', '{}', ...(got ? [await (await fetch('/api/plan-file?plan=' + encodeURIComponent(got.id))).text()] : [])]) {
      await hand(text, 200);
      look();
    }
    for (const el of every('[data-cxsame="cancel"]')) await press(el, 40);
    // «Новый план»: каждая основа (у шаблона кампании свои слова) и что из неё взять
    await click('[data-cxnew]', 1, 300);
    const base = () => every('#ctxnew [data-nw="base"]')[0];
    for (let i = 0; base() && i < base().options.length; i++) {
      base().selectedIndex = i;
      base().dispatchEvent(new Event('change', {bubbles: true}));
      await click('#ctxnew [data-nw^="take:"]', 2, 40);
      look();
    }
    await escape();
  };
  // мышь на el (в точке at, а нет её — посередине)
  const mouse = (el, types, at) => {
    const r = el.getBoundingClientRect(), [clientX, clientY] = at || [r.x + r.width / 2, r.y + r.height / 2];
    for (const type of types.split(' ')) el.dispatchEvent(new PointerEvent(type, {bubbles: !/enter|leave/.test(type), clientX, clientY}));
  };
  // окно, которое открылось под мышью, читается одно, без всей страницы
  const popped = () => {
    for (const el of document.querySelectorAll('#rv-pop, #rv-tip, #minfo')) {
      const seen = el.getClientRects().length > 0;
      meet('#' + el.id, seen);
      if (seen) look(el);
    }
  };
  // окна под мышью: плитки времени «Игры»; в «Разборе» — график, попытки всех героев, строки актов и полосы шагов (у них окно
  // одно, разные в нём только числа: хватает первых)
  const peep = async () => {
    const same = {};
    for (const el of every('.tt[data-tk], .rv-graph, .rv-all, td.rv-sp, .rv-bar')) {
      if ((same[el.className] = (same[el.className] || 0) + 1) > 12) continue;
      mouse(el, 'pointerenter pointermove');
      await wait(0);
      popped();
      mouse(el, 'pointerleave');
    }
    mouse(document.body, 'pointermove');
  };
  // удары босса со своим движением: подпись под его картинкой. at — где: у найденной карты или на всём виде
  const moves = async (at = 'body') => {
    for (const row of every('.bz-row[data-mv]').filter(x => x.closest(at))) {
      row.click();
      await wait(0);
      look(row.closest('[data-bzmv]'));
    }
  };
  // узлы карты по видам — одинаково нарисованные (форма, размер, цвет): вид -> точки. Карты у чужого плана может и не быть:
  // восхождения нет в игре, ни одной версии нет
  const dots = box => {
    const kinds = new Map(), b = box && box.getBoundingClientRect();
    for (const el of box ? box.querySelectorAll('.mn') : []) {
      const r = el.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
      if (x < b.left || x > b.right || y < b.top || y > b.bottom) continue;
      const kind = [el.localName, Math.round(r.width), el.getAttribute('class')].join(' ');
      if (!kinds.has(kind)) kinds.set(kind, []);
      kinds.get(kind).push([x, y]);
    }
    return kinds;
  };
  // карта box: навести на несколько узлов каждого вида, потом один такой нажать — откроется его меню или скажут, почему его не взять.
  // Карта «Игры» показывает, какой узел нажимается (mpick); выбор в её меню пишется в забег (OUT) — его только открыть
  const nodes = async (sel, pause) => {
    const box = () => every(sel)[0], did = new Set(), game = sel !== '#tmap .mbox';
    for (const list of game ? [] : dots(box()).values()) {
      for (let i = 0; i < list.length; i += Math.ceil(list.length / 4)) { mouse(box(), 'pointermove', list[i]); popped(); }
    }
    for (;;) {
      mouse(document.body, 'pointermove');
      const next = [...dots(box())].find(([kind]) => !did.has(kind));
      if (!next) return;
      did.add(next[0]);
      const at = !game ? next[1][0] : next[1].find(x => { mouse(box(), 'pointermove', x); return box().classList.contains('mpick'); });
      if (!at) continue;
      mouse(box(), 'pointerdown pointerup', at);
      await wait(pause);
      look();
      if (every('.mmenu').length) await pokes(pause, '.mmenu', did);
      if (document.querySelector('.mmenu')) await escape();
    }
  };
  // «Игра»: меню узлов на картах дерева и атласа
  const menus = async pause => {
    for (const map of ['tree', 'atlas']) await nodes('.tmap[data-kind="' + map + '"] .mbox', pause);
  };
  // «Игра» с раскрытым разом: плитки, боссы карты и тиров, поиск карты, окна под мышью, меню узлов, каждое дерево атласа
  const tiles = async pause => {
    await click('[data-open]', Infinity, pause);
    await click('details.bz > summary', Infinity, pause);
    await moves();
    await seek(pause);
    await peep();
    await menus(pause);
    await click('[data-atree]', Infinity, pause);
  };
  // «Редактор» в правке: каждого вида кнопку — нажать, список — выбрать в нём другое, поле — вписать. Вид — свои data-*, класс и слова
  // кнопки: у кнопок, которые делают одно и то же, они одни, в чьей бы строке ни стояли; слова — чьё-то название (стат, версия) —
  // хватает дюжины. Второе нажатие («точно удалить?») — последним: после него трогать бывает нечего. Карточки раскрывает edit
  const CARDS = '[data-more], [data-rmore], [data-smore], [data-stopen], [data-sso]';
  const NOT = OUT + ', ' + CARDS + ', [data-tkind], [data-treeopen], [data-goto], [data-gostep], [data-gostage], [data-plancopy], [type="file"]';
  const own = el => el.getAttributeNames().filter(a => a.startsWith('data-'));
  const group = el => el.localName + ' ' + own(el).join(' ') + ' ' + el.className + (/[|].*[|]own$/.exec(el.dataset.ssk) || '');
  const kindOf = el => group(el) + ' | ' + (el.localName === 'button' ? (el.textContent + ' · ' + el.title).replace(/\d+/g, '#')
    : (el.dataset.pick || '').split(':')[0] || el.dataset.f || el.dataset.rf || '') + (el.dataset.pick !== undefined && !el.value ? ' пусто' : '');
  const same = el => own(el).map(a => a + '=' + el.getAttribute(a)).join(' ');
  const pokes = async (pause, within, did) => {
    const at = tab();
    const all = () => [...document.querySelectorAll(['button', 'input', 'select', 'textarea'].map(x => within + ' ' + x).join(', '))]
      .filter(el => !el.matches(NOT) && !el.disabled && el.getClientRects().length);
    // сначала поля, потом кнопки: «удалить» и «✕» уносят с собой соседей, другая версия дерева — всё, что было у этой. Из полей
    // последние — списки: выбранное в них меняет карточку
    const tried = {}, asked = [], ask = el => el.classList.contains('ask'), field = el => el.localName !== 'button';
    const open = async el => {
      did.add(same(el));
      el.focus();
      await wait(pause);
      look();
    };
    const leave = async () => {
      if (document.activeElement) document.activeElement.blur();
      await wait(pause);
    };
    const order = [el => field(el) && el.dataset.pick === undefined, field, el => !ask(el) && !el.matches('[data-tver]'), el => !ask(el), () => true];
    for (;;) {
      const fresh = all().filter(el => !did.has(kindOf(el)) && (tried[group(el)] || 0) < 12);
      let el = order.map(ok => fresh.find(ok)).find(Boolean);
      // список у каждого поля свой: у слота — его предметы и статы, у шага — его зоны и цели. Поле уже испробованного вида —
      // раскрыть, пока его не унесла кнопка
      const list = el && field(el) ? null : all().find(x => x.dataset.pick !== undefined && !did.has(same(x)));
      if (list) {
        await open(list);
        await leave();
        continue;
      }
      // нажато всё, а вопрос («точно удалить?») сняло другое нажатие: спросить снова и ответить
      while (!el && asked.length) {
        const was = asked.shift();
        el = all().find(x => kindOf(x) === was);
      }
      if (!el) break;
      const key = same(el), kind = kindOf(el), find = () => all().find(x => same(x) === key);
      did.add(kind);
      tried[group(el)] = (tried[group(el)] || 0) + 1;
      if (el.localName === 'button') {
        await press(el, pause);
        if (tab() !== at) throw new Error('со вкладки ' + at + ' увело нажатие ' + key);
        // та же кнопка с другими словами — нажать её снова значит вернуть, как было
        const back = find();
        if (back && !ask(back)) did.add(kindOf(back));
        if (back && ask(back) && !did.has(kindOf(back))) asked.push(kind);
      } else if (el.dataset.pick !== undefined) {
        // список: весь, по букве, пустой ответ, а новая цель без названия — ещё и отказ записать; потом — первая строка
        const bare = !el.value;
        await open(el);
        for (const text of ['a', 'qzqz', '']) if (find()) await type(find(), text, pause);
        if (bare) await press(document.querySelector('#save'), pause);
        const row = every('.pk-list:not([hidden]) [data-pkrow]')[0];
        if (row) await press(row, pause);
        await leave();
      } else {
        const was = el.value;
        if (el.localName === 'select') el.selectedIndex = el.selectedIndex === el.options.length - 1 ? 0 : el.options.length - 1;
        else await type(el, el.type === 'number' ? '7' : 'qzqz', pause);
        // такого в этом поле быть не может: программа откажется записать, и слово вернётся прежнее
        if ((find() || el).matches('.bad')) {
          await press(document.querySelector('#save'), pause);
          await type(find() || el, was, pause);
        }
        (find() || el).dispatchEvent(new Event('change', {bubbles: true}));
        await wait(pause);
        look();
      }
    }
  };
  // вкладка в правке: карты «Дерева», каждая с её кнопками; на других вкладках — сначала карточки (записанную цель удаляют
  // со второго раза, а добавленную здесь — сразу), из карточек маршрута — те, где есть поле или цель нового вида; потом то,
  // что вне карточек
  const edit = async pause => {
    const did = new Set(), kinds = Array.from(every('[data-tkind]'), b => b.dataset.tkind);
    // чем цели маршрута разные: свои поля и то, что о ней знает справочник игры (вид, варианты, «без него не пройти»…)
    const plan = tab() === 'route' ? await (await fetch('/api/build')).json() : null, had = new Set();
    const facts = new Map(plan ? plan.landmarks.map(x => [x.id, x]) : []), parts = (x, name) => Object.keys(x || {}).map(k => name + ':' + k);
    const about = g => { const x = facts.get(g.ref || g.id) || {}; return parts(g, x.kind).concat(parts(x, x.kind)); };
    const news = id => !plan || plan.route.goals.filter(g => g.need === id).flatMap(about)
      .concat(parts(plan.route.steps.find(x => x.id === id), '')).filter(x => !had.has(x) && had.add(x)).length > 0;
    for (const kind of kinds) {
      await click('[data-tkind="' + kind + '"]', 1, pause);
      await nodes('#tmap .mbox', pause);
      await pokes(pause, '#app', new Set());
    }
    for (const [card, el] of found('[data-more], [data-rmore], [data-smore]').filter(([, el]) => news(el.dataset.rmore))) {
      const seen = new Set(found(CARDS).map(([key]) => key).filter(key => key !== card));
      if (!await click(CARDS, Infinity, pause, false, seen)) throw new Error('на вкладке ' + tab() + ' пропала карточка ' + card);
      await pokes(pause, '#app', did);
      seen.delete(card);
      await click(CARDS, 1, pause, false, seen);
    }
    if (kinds.length) return;
    await pokes(pause, '#app', did);
    // строки раскрытого с самого начала: открыть закрытые, потом — те, что были открыты
    for (let n = 0; n < 2 && await click('[data-stopen], [data-sso]', Infinity, pause); n++) await pokes(pause, '#app', did);
  };
  // правка вкладок tabs подряд, на одной странице. «Билд» и «Маршрут» — два файла плана: их правка записывается, а не вышло —
  // проверка узнаёт, что сказала страница (unsaved); на других вкладках отказ — законный ответ на такую правку. В конце — что
  // программа нашла в таком плане, вопрос при уходе со страницы и ещё одна запись
  const tryout = async (tabs, pause) => {
    const save = async () => {
      const button = document.querySelector('#save');
      if (button.disabled) return 'записывать нечего';
      await press(button, pause);
      return button.disabled ? '' : document.querySelector('#msg').textContent;
    };
    window.__unsaved = [];
    await window.__once(async () => {
      for (const at of tabs) {
        if (tab() !== at) await press(document.querySelector('[data-tab="' + at + '"]'), pause);
        await edit(pause);
        const no = tabs.length > 1 && /^(build|route)$/.test(at) ? await save() : '';
        if (no) window.__unsaved.push(at + ': ' + no);
      }
    });
    const last = tab();
    await press(document.querySelector('[data-tab="build"]'), pause);
    // вопрос есть, пока есть что терять: без правок страница ушла бы
    for (const sel of document.querySelector('#save').disabled ? [] : ['a[data-mode]:not(.on)', '[data-leave="stay"]']) {
      await press(document.querySelector(sel), pause);
    }
    const no = await save();
    if (no && tabs.length === 1 && /^(build|route)$/.test(last)) window.__unsaved.push(last + ': ' + no);
  };
'''

# Что сделать на странице, чтобы показалось всё, что она умеет показать из плана.
ACTIONS = PRESS + r'''
  const hover = async () => {
    for (const el of Array.from(document.querySelectorAll('[title]')).slice(0, 120)) {
      el.dispatchEvent(new PointerEvent('pointermove', {bubbles: true})); el.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
      await wait(10);
    }
    for (const box of document.querySelectorAll('.mbox')) {
      const dots = Array.from(box.querySelectorAll('circle'));
      const step = Math.max(1, Math.floor(dots.length / 80));
      for (let i = 0; i < dots.length; i += step) {
        const r = dots[i].getBoundingClientRect();
        if (!r.width) continue;
        box.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, clientX: r.x + r.width / 2, clientY: r.y + r.height / 2}));
        await wait(8);
      }
    }
    for (const el of Array.from(document.querySelectorAll('svg line, svg path, svg rect')).slice(0, 60)) {
      const r = el.getBoundingClientRect();
      el.dispatchEvent(new PointerEvent('pointermove', {bubbles: true, clientX: r.x + 1, clientY: r.y + 1}));
      await wait(5);
    }
  };
  if (!/^(answer|list|tree|xp|edit)$/.test(kind)) await header('LICENSE', 'NOTICE.md', 'THIRD-PARTY.md');
  if (kind === 'play') {
    await click('[data-open]', 60);
    await steps(30);
    await click('[data-map]', 8, 80);
    await click('[data-skill], [data-jump]', 30);
    await peep();
    await hover();
    await click('[data-open]', 60);
  } else if (kind === 'tiles') {
    await tiles(30);
    await hover();
  } else if (kind === 'review') {
    await review(30);
    await hover();
  } else if (kind === 'craft') {
    await craft(30);
    await hover();
  } else if (kind === 'admin') {
    await trees(30);
    await cards(30);
    await hover();
    await click('[data-plancopy]', 1, 300);
    await escape();
    await click('[data-treeopen], [data-goto], [data-gostep], [data-gostage]', 10, 80, true);
  } else if (kind === 'edit') {
    await tryout(['build', 'route', 'tree', 'stages', 'items', 'gems', 'other'], 15);
  } else if (kind === 'list' || kind === 'tree' || kind === 'xp') {
    if (window.ovArm) { window.ovArm(2); await wait(600); }
    await hover();
  }
  await wait(400);
  return true;
})
'''

COLLECT = r'''(() => {
  const P = window.__probe || {csp: [], err: [], zz: [], links: [], inline: []};
  if (document.body) { for (const m of (document.body.innerText || '').matchAll(/(?:__hit=|x-zz>|Ш)(\d+)/g)) (P.seen || new Set()).add(+m[1]); }
  return {hit: window.__hit === undefined ? null : String(window.__hit), csp: P.csp, err: P.err, zz: P.zz.slice(0, 20),
          seen: Array.from(P.seen || []), about: window.__about || null, met: window.__met || {},
          unsaved: window.__unsaved || [],
          zzN: P.zz.length, links: P.links.slice(0, 20), inline: P.inline.slice(0, 20), inlineN: P.inline.length,
          text: (document.body ? document.body.innerText.trim().length : 0)};
})()'''


# --- DevTools по веб-сокету (стандартная библиотека, без сторонних пакетов) -----------------------------------

class Socket:
    def __init__(self, url):
        u = urllib.parse.urlparse(url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(('GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                           'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n' % (u.path, u.hostname, u.port, key)).encode())
        self.buf = bytearray()
        while b'\r\n\r\n' not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError('DevTools: нет ответа')
            self.buf += chunk
        head, _, rest = bytes(self.buf).partition(b'\r\n\r\n')
        if b' 101 ' not in head.split(b'\r\n')[0]:
            raise ConnectionError('DevTools: %r' % head[:80])
        self.buf = bytearray(rest)

    def send(self, text):
        data = text.encode('utf-8')
        head = bytearray([0x81])
        n = len(data)
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack('>H', n)
        else:
            head.append(0x80 | 127)
            head += struct.pack('>Q', n)
        mask = os.urandom(4)
        body = bytearray(data)
        for i in range(n):
            body[i] ^= mask[i & 3]
        self.sock.sendall(bytes(head) + mask + bytes(body))

    def _take(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(1 << 20)
            if not chunk:
                raise ConnectionError('DevTools закрыл соединение')
            self.buf += chunk
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def recv(self):
        msg = bytearray()
        while True:
            b1, b2 = self._take(2)
            n = b2 & 0x7f
            if n == 126:
                n = struct.unpack('>H', self._take(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._take(8))[0]
            if b2 & 0x80:
                self._take(4)
            payload = self._take(n)
            op = b1 & 0x0f
            if op == 0x8:
                raise ConnectionError('DevTools закрыл соединение')
            if op in (0x9, 0xa):
                continue
            msg += payload
            if b1 & 0x80:
                return msg.decode('utf-8', 'replace')


class DevTools:
    def __init__(self, url):
        self.ws = Socket(url)
        self.n = 0
        self.events = []
        self.watched = False      # счётчик запросов (WATCH) уже встаёт в страницы этой вкладки

    def call(self, method, timeout=60, **params):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({'id': mid, 'method': method, 'params': params}))
        end = time.time() + timeout
        while True:
            self.ws.sock.settimeout(max(0.05, end - time.time()))
            try:
                msg = json.loads(self.ws.recv())
            except socket.timeout:
                raise TimeoutError(method)
            if msg.get('id') == mid:
                if 'error' in msg:
                    raise RuntimeError('%s: %s' % (method, msg['error']))
                return msg.get('result') or {}
            if 'method' in msg:
                self.events.append(msg)

    def pump(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.ws.sock.settimeout(max(0.05, end - time.time()))
            try:
                msg = json.loads(self.ws.recv())
            except socket.timeout:
                return
            if 'method' in msg:
                self.events.append(msg)

    def js(self, expr, timeout=60):
        res = self.call('Runtime.evaluate', timeout=timeout, expression=expr, returnByValue=True, awaitPromise=True)
        if res.get('exceptionDetails'):
            raise RuntimeError('JS: %s' % json.dumps(res['exceptionDetails'], ensure_ascii=False)[:400])
        return (res.get('result') or {}).get('value')


# --- пробная папка, сервер, браузер ---------------------------------------------------------------------------

def stop(why):
    """Проверка не состоялась: сказать почему и выйти с кодом 2 — единица значит, что найдены ошибки."""
    print(why, file=sys.stderr, flush=True)
    raise SystemExit(2)


def exit_code(main):
    """Код выхода проверки main. Оборвалась на ошибке — 2, как всякая, которая не состоялась: единица значит, что найдены ошибки."""
    try:
        return main()
    except Exception:
        traceback.print_exc()
        return 2


def launch(args, **kw):
    """Запускает программу, которую Windows закроет вместе с проверкой, даже когда проверку оборвали снаружи: иначе её
    сервер и Chrome без окна остались бы работать."""
    if not launch.job:
        k = ctypes.WinDLL('kernel32')
        k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = ctypes.c_void_p
        launch.job = ctypes.c_void_p(k.CreateJobObjectW(None, None))
        limits = (ctypes.c_uint32 * 36)()       # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        limits[4] = 0x2000                      # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k.SetInformationJobObject(launch.job, 9, limits, ctypes.sizeof(limits))
        k.AssignProcessToJobObject(launch.job, ctypes.c_void_p(k.GetCurrentProcess()))
    return subprocess.Popen(args, **kw)


launch.job = None


def answers(port):
    """С порта кто-то отвечает."""
    try:
        socket.create_connection(('127.0.0.1', port), timeout=0.3).close()
    except OSError:
        return False
    return True


def free_port():
    """Порт, который можно занять и с которого никто не отвечает. Проверки, запущенные разом, увидели бы свободным один и тот же:
    взял его тот, кто первым занял этот номер на 127.0.0.2, — и держит, пока не возьмёт другой или не кончит работу."""
    for port in PORTS:
        mark = socket.socket()
        with socket.socket() as s:
            try:
                mark.bind(('127.0.0.2', port))
                s.bind(('127.0.0.1', port))
            except OSError:
                mark.close()
                continue
        if not answers(port):
            if free_port.mark:
                free_port.mark.close()
            free_port.mark = mark
            return port
        mark.close()
    stop('нет свободного порта среди %d–%d' % (PORTS[0], PORTS[-1]))


free_port.mark = None


def base_plan(project):
    """Маршрут, билд и группы плана проекта (первого в библиотеке), коды фильтров — вымышленные, названия — «Фильтр N»;
    нет планов — свой маленький план hostile.base()."""
    lib = planlib.scan(project / 'plans')
    if not lib:
        return hostile.base()
    rec = lib[0]
    parts = planfiles.read_parts(rec['path'], rec['manifest'])
    route, build = parts['route'], parts['build']
    codes = {}
    for s in route.get('steps') or []:
        if s.get('filter') and s['filter'] != 'none':
            s['filter'] = codes.setdefault(s['filter'], 'TrialAa%d' % (len(codes) + 1))
        if 'filterName' in s:
            s['filterName'] = 'Фильтр %s' % s.get('filter', '')[-1:]
    return route, build, list(rec['manifest'].get('groups') or [])


def for_this_game(project, out):
    """Папка проекта, чей первый план верен для этой версии игры, — сама project или копия в out. План, написанный для прежней версии,
    называет цели, которых в справочнике игры уже нет, и «Редактор» такой маршрут не запишет: вид «не готов», а виновата не страница.
    Билд у копии — прежний, а маршрут — шаблон кампании этой версии, с которого начинают и новый план. Шаг, которого в нём нет, билду
    заменяет ближайший прежний, который есть; фильтр шага — от плана: в шаблоне фильтров нет. Слова маршрута автора при этом не
    показаны: здесь на их месте всё равно враждебные, а проверке языка (lang_pages) нужны его — она берёт план как есть."""
    lib, know = planlib.scan(project / 'plans')[:1], project / 'knowledge'
    marks = landmarks.load(know / 'landmarks.json')[0]
    if not (lib and marks and (know / planlib.TEMPLATE).is_file()):
        return project
    src, parts = lib[0]['path'].parent, planfiles.part_paths(lib[0]['path'], lib[0]['manifest'])
    old, new = (json.loads(p.read_text(encoding='utf-8-sig')) for p in (parts['route'], know / planlib.TEMPLATE))
    odd = landmarks.resolve(old.get('goals'), marks)[1]
    if not odd:
        return project
    steps = {s['id']: s for s in new['steps']}
    near, at = {}, new['steps'][0]['id']
    for s in old['steps']:
        if s['id'] in steps:
            at = s['id']
            steps[at].update({k: s[k] for k in ('filter', 'filterName') if k in s})
        near[s['id']] = at
    build = re.sub(r'("(?:need|from|use|until)": *)"([^"]+)"', lambda m: '%s"%s"' % (m[1], near.get(m[2], m[2])),
                   buildplan.read_text(parts['build'])[0])
    build = re.sub(r'("routeId": *)"[^"]*"', lambda m: '%s"%s"' % (m[1], new['id']), build)
    now = Path(tempfile.mkdtemp(prefix='plan-', dir=out))
    to = now / 'plans' / src.name
    shutil.copytree(src, to)
    for part, words in (('route', json.dumps(new, ensure_ascii=False, indent=2)), ('build', build)):
        (to / parts[part].relative_to(src.resolve())).write_text(words, encoding='utf-8', newline='')
    print('  план «%s» написан для прежней версии игры (замечаний справочника к маршруту: %d): его билд — на маршруте %s' % (
        src.name, len(odd), new['id']), flush=True)
    return now


def with_skills(route, build):
    """План, в котором есть SKILLS: все — с первого шага, на нём же план снимает старое."""
    first = route['steps'][0]['id']
    spectre, support, old = ({'id': x, 'title': 'Проба' + SKILLS[x], 'need': first} for x in SKILLS)
    return dict(build, goals=build['goals'] + [dict(spectre, kind='skill'), dict(support, kind='support', **{'for': spectre['id']}),
                                               dict(old, kind='skill', until=first)])


def named(data):
    """Враждебный план data, в котором у SKILLS остались названия игры — в скобках, и других скобок там нет."""
    build = json.loads(data['build'])
    for g in build['goals']:
        if g['id'] in SKILLS:
            g['title'] = re.sub('[()]', '', g['title'])[:200 - len(SKILLS[g['id']])] + SKILLS[g['id']]
    return dict(data, build=json.dumps(build, ensure_ascii=False, indent=2))


def as_written(data):
    """Файл плана data, в котором билд записан, как его пишет программа: герой — в одну строку. Иначе она не записала бы правку."""
    hero = '  "hero": ' + json.dumps(json.loads(data['build']).get('hero'), ensure_ascii=False)
    return dict(data, build=re.sub(r'(?ms)^  "hero": \{$.*?^  \}', lambda m: hero, data['build']))


def play(out, heroes):
    """Лог пробной папки: heroes — [(строки лога героя, id его плана)] по порядку игры."""
    (out / 'logs' / 'Client.txt').write_text(''.join(x + '\n' for lines, _ in heroes for x in lines), encoding='utf-8')
    born = [core.line_ts(next(x for x in lines if ' Generating level ' in x)) for lines, _ in heroes]
    (out / 'runs' / 'plans.json').write_text(
        json.dumps([{'run': core.run_id(t), 'plan': pid} for t, (_, pid) in zip(born, heroes)]), encoding='utf-8')


def prepare(out, route, build, groups):
    """Пробная папка: библиотека с планом героя, фильтры, настройки игры, буфер, лог. До героя «Проба» играли «Вегой», она погибла,
    и «Лирой», она прервала попытку: с ними сравнивает «Разбор», их показывают «Герои и планы»."""
    for d in ('plans', 'runs', 'archive', 'OnlineFilters', 'logs'):
        (out / d).mkdir(parents=True, exist_ok=True)
    pid = planlib.add(out / 'plans', as_written(hostile.bundle(route, build, groups, title='План героя Проба', uid='0b0b0b0b')))
    man = out / 'plans' / pid / planlib.MANIFEST
    raw = json.loads(man.read_text(encoding='utf-8'))
    raw.pop('received', None)
    planlib.write_manifest(man, raw)
    codes = sorted({s['filter'] for s in route.get('steps') or [] if s.get('filter') and s['filter'] != 'none'})
    for i, code in enumerate(codes, 1):
        (out / 'OnlineFilters' / code).write_text('#name:Фильтр %d\n#type:filter\nShow\n' % i, encoding='utf-8')
    (out / 'config.ini').write_text('[UI]\nitem_filter=%s\nlanguage=ru\n' % (codes[0] if codes else 'None'),
                                    encoding='utf-8')
    stamp = lambda x: time.strftime('%Y/%m/%d %H:%M:%S', time.localtime(x))     # noqa: E731
    zones = [(1, 'G1_1', 'Берег реки'), (2, 'G1_2', 'Клирфелл'), (3, 'G1_3', 'Грязевая нора'), (4, 'G1_4', 'Грельвуд')]
    heroes = []
    for ago, hero, pace, path in ((30, 'Вега', 50, zones[:3]), (20, 'Лира', 70, zones[:2] + [None] + zones[1:]), (10, 'Проба', 60, zones)):
        t = time.time() - 60 * ago
        lines = [stamp(t) + ' 1 a [INFO Client 1] [HTTP2] User agent: PoE poe2_production/tags/0.5.5h Windows x64']
        for i, zone in enumerate(path):
            t += pace
            if not zone:                    # вышла из игры; дальше — новая копия той же карты
                lines.append(stamp(t) + ' 1 a [INFO Client 1] [SCENE] Set Source [(unknown)]')
                continue
            lvl, code, name = zone
            lines += [stamp(t) + ' 1 a [DEBUG Client 1] Generating level %d area "%s" with seed %d' % (lvl, code, i + 1),
                      stamp(t + 1) + ' 1 a [INFO Client 1] [SCENE] Set Source [%s]' % name,
                      stamp(t + 30) + ' 1 a [INFO Client 1] : %s (Чародейка) достигает %d уровня' % (hero, i + 2)]
        heroes.append((lines + [stamp(t + 40) + ' 1 a [INFO Client 1] : Вега был повержен.'] * (hero == 'Вега'), pid))
    play(out, heroes)
    return pid


def state(port, path='/api/view'):
    """Что программа отдаёт странице: состояние — то, что показывает «Игра», — или ответ на path."""
    with urllib.request.urlopen('http://127.0.0.1:%d%s' % (port, path), timeout=60) as r:
        return json.load(r)


def is_own(port, out):
    """С порта отвечает сервер пробной папки out: лог игры у каждой свой."""
    try:
        return Path(state(port)['log']['path']) == out / 'logs' / 'Client.txt'
    except Exception:
        return False


def wait_state(port, ready):
    """Ждёт состояние программы, о котором ready говорит «да», -> оно или None: не дождались за READY_WAIT секунд."""
    end = time.monotonic() + READY_WAIT
    while True:
        got = ask(state, port)[0]
        if got and ready(got):
            return got
        if time.monotonic() > end:
            return None
        time.sleep(0.1)


def go(port, step):
    """Игрок перевёл героя на шаг step маршрута."""
    post(port, '/api/mark', {'moveTo': step})
    return wait_state(port, lambda v: (v.get('step') or {}).get('id') == step) or stop('шаг %s не стал текущим' % step)


def first_map(route):
    """Первый шаг карт маршрута: до него у «Игры» нет ни атласа, ни боссов карт. None — карт в плане нет."""
    return next((s['id'] for s in route['steps'] if isinstance(s.get('level'), int)), None)


def clip_in(out, text):
    """Кладёт текст в файл, который программа пробы читает вместо буфера обмена: одной записью поверх прежней, хвост — пустые строки.
    Сторож программы смотрит время и размер файла, потом читает. Файл, который сперва опустошали, потом наполняли, он изредка
    брал дважды, и второе взятие прежней вещи сходило у lay за новую: ответ программы был не о той."""
    data = text.encode('utf-8')
    if len(data) > CLIP:
        stop('скопированное длиннее %d байт: %s' % (CLIP, ' '.join(text.split())[:80]))
    file = os.open(out / 'clip.txt', os.O_WRONLY | os.O_CREAT | os.O_BINARY)
    try:
        os.write(file, data.ljust(CLIP, b'\n'))
    finally:
        os.close(file)


def lay(port, out, text):
    """Кладёт вещь в «буфер обмена» пробной папки и ждёт, пока программа её возьмёт: страница, открытая раньше, показала бы
    прошлую. Взяла — показывает не ту, что до этого; по часам не сказать: они идут шагами, и у прошлой вещи бывает то же время.
    -> состояние программы с этой вещью или None."""
    def shown(v):
        return [(v.get(k) or {}).get('at') for k in ('copy', 'way')]
    was = wait_state(port, shown)
    clip_in(out, text)
    return was and wait_state(port, lambda v: any(a and a != b for a, b in zip(shown(v), shown(was))))


def put_on(port, out, text):
    """Герой надевает вещь: копия и «Надеть» — в слот, который назвала программа. -> слот или None: надеть её некуда."""
    got = lay(port, out, text) or stop('программа не взяла вещь: ' + ' '.join(text.split())[:80])
    pick = (got.get('copy') or {}).get('pick')
    return pick if pick and post(port, '/api/mark', {'wear': {'row': pick}}).get('ok') else None


def start_server(planner, out, port, project):
    """Запускает сервер программы на пробной папке out. Windows пускает второй сервер и на занятый порт, а отвечает
    первый: проверка прочитала бы чужую программу и сказала о ней «чисто». Поэтому до запуска с порта не отвечает никто,
    а после — свой сервер."""
    if answers(port):
        stop('порт %d занят: проверка читала бы чужую программу' % port)
    cmd = [sys.executable, '-X', 'utf8', '-u', str(planner / 'server.py'), '--port', str(port),
           '--log', str(out / 'logs' / 'Client.txt'), '--plans', str(out / 'plans'), '--runs', str(out / 'runs'),
           '--archive', str(out / 'archive'), '--filters', str(out / 'OnlineFilters'), '--config', str(out / 'config.ini'),
           '--settings', str(out / 'settings.json'), '--clip-file', str(out / 'clip.txt'), '--lang', 'ru', '--offline']
    if (project / 'catalog' / 'data').is_dir():
        cmd += ['--catalog', str(project / 'catalog' / 'data')]
    if (project / 'knowledge').is_dir():
        cmd += ['--knowledge', str(project / 'knowledge')]
    clip_in(out, '')            # появись файл вместе с первой вещью, её взяли бы дважды
    log = open(out / 'server.log', 'w', encoding='utf-8')
    proc = launch(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(out))
    for _ in range(120):
        time.sleep(0.25)
        try:
            urllib.request.urlopen('http://127.0.0.1:%d/api/plans' % port, timeout=1).read()
        except Exception:
            if proc.poll() is not None:
                stop('сервер не запустился: %s' % (out / 'server.log'))
            continue
        if is_own(port, out):
            return proc
        break
    proc.kill()
    stop('с порта %d не ответил сервер этой проверки: %s' % (port, out / 'server.log'))


def start_chrome(out):
    exe = next((c for c in CHROMES if Path(c).is_file()), None)
    if not exe:
        stop('нет Chrome или Edge')
    prof = out / 'chrome'
    # для этого Chrome в мире есть только 127.0.0.1
    args = [exe, '--headless=new', '--remote-debugging-port=0', '--user-data-dir=%s' % prof, '--no-first-run',
            '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1',
            '--no-default-browser-check', '--disable-extensions', '--disable-background-networking', '--disable-sync',
            '--disable-component-update', '--disable-default-apps', '--disable-domain-reliability', '--no-pings',
            '--metrics-recording-only', '--window-size=1280,900', 'about:blank']
    proc = launch(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(300):
        time.sleep(0.2)
        try:
            port = int((prof / 'DevToolsActivePort').read_text().split()[0])
            targets = json.load(urllib.request.urlopen('http://127.0.0.1:%d/json/list' % port))
            page = next(t for t in targets if t.get('type') == 'page')
        except (OSError, ValueError, IndexError, StopIteration):
            continue        # Chrome ещё пишет файл порта или не открыл вкладку
        return proc, page['webSocketDebuggerUrl']
    proc.terminate()
    stop('Chrome не открыл DevTools')


def post(port, path, body):
    req = urllib.request.Request('http://127.0.0.1:%d%s' % (port, path), method='POST',
                                 data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode('utf-8') or '{}')


# --- виды ----------------------------------------------------------------------------------------------------
TABS = ('build', 'tree', 'route', 'stages', 'items', 'gems', 'other')
VIEWS = ([('play', '/', 'play'), ('play:maps', '/', 'tiles'), ('craft', '/craft', 'craft'), ('review', '/review', 'review')]
         + [('admin#' + t, '/admin#' + t, 'admin') for t in TABS]
         + [('ov=list', '/?ov=list', 'list'), ('ov=answer', '/?ov=answer', 'answer'), ('ov=answer:res', '/?ov=answer', 'answer'),
            ('ov=answer:gem', '/?ov=answer', 'answer'), ('ov=answer:jewel', '/?ov=answer', 'answer'),
            ('ov=tree', '/?ov=tree', 'tree'), ('ov=xp', '/?ov=xp', 'xp')]
         + [('edit', '/admin#build', 'edit')])
# По чему видно, что вид нарисован: это страница ставит, только когда данные пришли и разложены. Признака заглушки
# («Подключаюсь…», «Загрузка…», длина текста) здесь нет нарочно: заглушек много, и новая прошла бы молча, а пропавший
# признак сразу даёт «не готов». У списка шага, счётчика опыта и дерева поверх игры признака нет — им бывает нечего
# показать; они готовы, когда страница разложила состояние. «Разбор» стоит и тогда, когда он не посчитан, — его признак внутри.
MARKS = {'play': '#app > .foot', 'craft': '#app > .cr-card', 'review': '#app > .rv #rv-tiles > *', 'admin': '#app > section',
         'edit': '#app:not(.ro) > section', 'answer': '#cmp', 'way': '#way', 'tiles': '#app > .foot', 'skills': '#app > .foot',
         'menu': '#app > .foot, #app > section', 'files': '#app > .foot, #app > section', 'refuse': '#app:not(.ro) > section'}
COPIED = {'play': '#cmp', 'tiles': '#cmp', 'craft': '#cr-table .cr-item'}       # и ответ на скопированный предмет, где вид его показывает
READY_WAIT = 60       # секунд ждать вид: дальше он «не готов», а не «чисто»
ACTIONS_WAIT = 600    # секунд на все нажатия вида: у длинного плана их сотни, и каждое перерисовывает страницу
STATE = r'''((marks) => {
  const C = window.__calls, seen = s => Array.from(document.querySelectorAll(s)).some(e => e.getClientRects().length);
  if (!C) return 'счётчик запросов не поставлен';
  const none = marks.filter(s => !seen(s));
  const text = ((document.querySelector('#app') || document.body || {}).innerText || '').trim().slice(0, 60);
  return none.length ? 'нет ' + none.join(', ') + (text ? '; на странице: «' + text + '»' : '')
    : !marks.length && !C.states ? 'состояние от программы не пришло'
    : seen('.cx-spin') ? 'программа ещё считает ответ'
    : C.lost.length ? 'ответ не пришёл: ' + C.lost.join(', ')
    : C.open.length ? 'страница ещё ждёт: ' + C.open.join(', ') : '';
})(%s)'''


def set_page(dt):
    """Страница проверки: события браузера видны, наружу ничего не уходит, окно 1280×900 — и в работе: без этого поле не
    получает курсора, а список подсказок открывается от него."""
    for domain in ('Page', 'Runtime', 'Log', 'Network'):
        dt.call(domain + '.enable')
    dt.call('Network.setBlockedURLs', urls=['*/api/open*', '*/api/game*'])
    dt.call('Emulation.setDeviceMetricsOverride', width=1280, height=900, deviceScaleFactor=1, mobile=False)
    dt.call('Emulation.setFocusEmulationEnabled', enabled=True)


def ask(question, *args, **kw):
    """Спрашивает страницу (question — dt.js или dt.call) -> (ответ, '') или (None, почему его нет)."""
    try:
        return question(*args, **kw), ''
    except TimeoutError as e:
        return None, 'страница не ответила вовремя: %s' % e
    except (OSError, RuntimeError, ValueError) as e:
        return None, str(e)[:300] or type(e).__name__


def wait_drawn(dt, *marks):
    """Ждёт, пока на странице видны все marks и она получила всё, что спросила. '' — дождались, иначе — чего не
    хватило за READY_WAIT секунд."""
    end = time.monotonic() + READY_WAIT
    while True:
        late, silent = ask(dt.js, STATE % json.dumps(marks), 10)
        if not (late or silent) or time.monotonic() > end:
            return late or silent
        dt.pump(0.25)


def read_view(dt, port, url, kind, actions, collect, item=False, before=1.2, after=0.6, give=None):
    """Открывает вид с чистой страницы и чистой памятью браузера (в ней — раскрытое на прошлом виде: щелчок закрыл бы его,
    не прочитав), ждёт, пока он нарисован, раскрывает на нём всё (actions) и собирает (collect).
    'late' в собранном — чего вид не дождался: '' — прочитан весь, иначе он не готов и «чисто» о нём не говорится.
    item — скопирован предмет: на «Игре» и «Крафте» ждать и ответа на него. before, after — сколько секунд вид ещё стоит до
    нажатий и после них; give — что взять с собой действиям вида: им это второй аргумент."""
    dt.call('Page.navigate', url='about:blank')
    dt.call('Storage.clearDataForOrigin', origin='http://127.0.0.1:%d' % port, storageTypes='local_storage')
    dt.pump(0.2)
    dt.events.clear()
    if not dt.watched:
        dt.call('Page.addScriptToEvaluateOnNewDocument', source=WATCH)
        dt.watched = True
    marks = [MARKS[kind]] if kind in MARKS else []
    tab = ['#hbar .tabs .on[data-tab="%s"]' % url.partition('#')[2]] if kind in ('admin', 'edit', 'refuse') else []
    went, silent = ask(dt.call, 'Page.navigate', url='http://127.0.0.1:%d%s' % (port, url))
    late = silent or went.get('errorText')
    late = 'страница не открылась: ' + late if late else wait_drawn(
        dt, *marks, *tab, *([COPIED[kind]] if item and kind in COPIED else []))
    if not late:
        dt.pump(before)
        late = ask(dt.js, 'window.__act(() => (%s)(%s, %s))' % (actions.strip(), json.dumps(kind), json.dumps(give)), ACTIONS_WAIT)[1]
        dt.pump(after)
        # нажатия спросили новое — читать, когда пришло и оно (вкладку и окно сравнения они могли сменить и закрыть)
        late = 'раскрыт не весь: ' + late if late else wait_drawn(dt, *marks)
    got, silent = ask(dt.js, collect)
    late = late or silent
    if late and 'net::' not in late:
        # почему ответ не дошёл, знает сеть: программа не приняла соединение, оборвала ответ…
        why = {ev['params']['errorText'] for ev in dt.events
               if ev['method'] == 'Network.loadingFailed' and not ev['params'].get('canceled')}
        late += ' (%s)' % ', '.join(sorted(why)) if why else ''
    return dict(got or {}, late=late)


def thing(name, n):
    """Что скопировано, когда открыт вид name: предмет, каждый раз другой (n), ресурс, камень или самоцвет."""
    return {'ov=answer:res': RESOURCE, 'ov=answer:gem': GEM, 'ov=answer:jewel': JEWEL}.get(name) or ITEM.format(n=40 + n)


class Mine:
    """Свой план на основе присланного: правят только его. Копия новая у каждого вида: прошлую он правил и записал."""

    def __init__(self, port):
        self.port, self.given, self.copy = port, None, None

    def deed(self, **deed):
        got = post(self.port, '/api/plans', deed)
        return got if got.get('ok') else stop('с планом не вышло: %s — %s' % (deed, got))

    def take(self):
        self.leave()
        self.given = state(self.port)['plans']['current']
        self.copy = self.deed(copy=self.given, title='Qz')['plan']
        self.deed(use=self.copy)

    def leave(self):
        """Герой снова идёт по присланному, копии нет."""
        if self.copy:
            self.deed(use=self.given)
            self.deed(remove=self.copy)
            self.copy = None


# Чего на страницах может не быть и при исправной проверке: от чего зависит
RARE = {'[data-crp]': 'список «что брать» длиннее шести строк — от вещи',
        '[data-gostep]': 'проверка билда назвала шаг маршрута — от плана',
        '[data-off]': 'к шагу героя план ничего не снимает',
        '#abt [data-abt="file:THIRD-PARTY.md"]': 'файл лежит только рядом с собранной программой'}


def absent(views, rare=RARE):
    """Чего проверка искала и не нашла ни на одном виде (views — их met): там она ничего не видела — прочитано не всё.
    rare — не в счёт."""
    none = sorted(k for k in {k for v in views for k in v} if not any(v.get(k) for v in views))
    if none:
        print('  НЕ ВСТРЕТИЛОСЬ НИ РАЗУ, нажимать было нечего: ' +
              ', '.join('%s (бывает: %s)' % (k, rare[k]) if k in rare else k for k in none), flush=True)
    return [k for k in none if k not in rare]


def thrown(dt):
    """Ошибки, которые страница бросила, пока её читали."""
    ex = [(ev.get('params') or {}).get('exceptionDetails') or {} for ev in dt.events if ev['method'] == 'Runtime.exceptionThrown']
    return ['exception: %s @%s:%s' % (((d.get('exception') or {}).get('description') or d.get('text') or '')[:300],
                                      d.get('lineNumber'), d.get('columnNumber')) for d in ex]


def visit(dt, port, name, url, kind, item=None, out=None):
    if item is not None and not lay(port, out, item):
        return {'late': 'программа не взяла скопированное', 'events': []}
    res = read_view(dt, port, url, kind, ACTIONS, COLLECT, item is not None)
    ex = thrown(dt)
    for ev in dt.events:
        if ev['method'] == 'Log.entryAdded':
            e = (ev.get('params') or {}).get('entry') or {}
            if e.get('level') == 'error':
                where = 'network' if e.get('source') == 'network' else 'log'
                ex.append('%s: %s %s' % (where, (e.get('text') or '')[:200], (e.get('url') or '')[-80:]))
    res['events'] = ex
    return res


def chosen(ap, names, among, what='вида'):
    """Виды (или наборы) из among с названиями names (через запятую; не сказано — все). Название, которого нет, — отказ с
    кодом 2: прогон без него сказал бы «чисто»."""
    names = names.split(',') if names else [v[0] for v in among]
    odd = set(names) - {v[0] for v in among}
    if odd:
        ap.error('нет такого %s: %s. Есть: %s' % (what, ', '.join(sorted(odd)), ', '.join(v[0] for v in among)))
    return [v for v in among if v[0] in names]


# Расчёт не удался — страница это место пропускает или пишет «не посчитано», и вид сошёл бы за прочитанный. Программа говорит об
# этом в своём журнале, по-русски (--lang ru).
RE_FAILED = re.compile(r'не (?:посчитан|сравн[её]н|сверен|прочитан|переведен|записан|перенес[её]н)|Не удалось|not (?:counted|added|made)|'
                       r'Ошибка|Traceback|\b(?:failed|error|lost)\b|\w(?:Error|Exception)\b')
# место в коде, «server.py:7491 lost»: его пишут замеры (lagwatch.py) на занятой машине, и имя функции о сбое не говорит
RE_PLACE = re.compile(r'\b\w+\.py:\d+ \w+')
RE_LEFT = re.compile(r'\b(?:Connection(?:Aborted|Reset)|BrokenPipe)Error: .*')
RE_NO_PICTURE = re.compile(r"\bFileNotFoundError: .*[\\/]icons[\\/]+[^\\/]+\.webp'")
BROKE, TRACE = 'Exception occurred during processing of request from', 'Traceback (most recent call last):'


def failures(out, meant=()):
    """Чего программа на пробной папке out не посчитала: строки её журнала — кроме тех, где есть слова meant: такой сбой проверка
    устроила сама. Страница бросила качать видео удара, потому что
    на нём уже другой удар, — не ошибка программы, а записано оно как ошибка: BROKE, TRACE и последней строкой RE_LEFT. Бросила она
    запрос картинки, которой нет, — ответ «нет» не дошёл, и перед тем записано и оно: ещё один TRACE и RE_NO_PICTURE. Брошенные
    разом пишут вперемешку, и строка одного может начаться внутри чужой: поэтому они сочтены, а не вычеркнуты по порядку."""
    log = out / 'server.log'
    text = log.read_text(encoding='utf-8', errors='replace') if log.is_file() else ''
    text, left = RE_LEFT.subn('', text.replace(BROKE, ''))
    text, bare = RE_NO_PICTURE.subn('', text)
    lines = text.replace(TRACE, '').splitlines() + [TRACE] * (text.count(TRACE) - left - bare)
    got = [x.strip()[:300] for x in lines if RE_FAILED.search(RE_PLACE.sub('', x)) and not any(w in x for w in meant)]
    for x in sorted(set(got)):
        print('  ПРОГРАММА НЕ ПОСЧИТАЛА: ' + x, flush=True)
    return got


EMPTY = 'страница пуста'


def judge(res, csp_on):
    """Что в ответе вида — провал: (отметки, разметка/ссылки, нарушения политики, ошибки страницы) — и чего вид не
    дождался ('' — прочитан весь). Непрочитанный вид — не ошибка страницы: ошибку, которая есть и на плане героя,
    прощают, а его прощать нельзя."""
    hits = [res['hit']] if res.get('hit') else []
    markup = list(res.get('zz') or []) + list(res.get('links') or [])
    inline = [x for x in res.get('inline') or [] if 'data-zz' in x or '__hit' in x]
    csp = list(res.get('csp') or [])
    # сообщения консоли о нарушении политики — уже в csp (с политикой) или их нет вовсе (без неё): ошибкой второй раз не считаются
    errors = [e for e in list(res.get('err') or []) + [e for e in res.get('events') or [] if not e.startswith('network:')]
              if 'Content Security Policy' not in e]
    late = res.get('late') or ''
    if not late and not res.get('text'):
        errors.append(EMPTY)
    return hits, markup + inline, csp, errors, late


def main(argv=None):
    ap = argparse.ArgumentParser(description='Проверка страниц враждебными планами')
    ap.add_argument('--port', type=int, help='порт пробного сервера (по умолчанию — первый свободный из 4771–4779)')
    ap.add_argument('--planner', default=str(HERE), help='папка planner, чей сервер и страницы проверяются')
    ap.add_argument('--project', default=str(HERE.parent), help='папка проекта: план героя, каталог, справочник')
    ap.add_argument('--no-csp', action='store_true', help='выключить Content-Security-Policy (проверка одних esc)')
    ap.add_argument('--families', help='только эти наборы (через запятую)')
    ap.add_argument('--views', help='только эти виды (через запятую): ' + ', '.join(v[0] for v in VIEWS))
    ap.add_argument('--out', help='куда положить пробную папку и отчёт (по умолчанию — временная)')
    ap.add_argument('--keep', action='store_true', help='оставить в пробной папке и профиль Chrome')
    args = ap.parse_args(argv)
    views = chosen(ap, args.views, VIEWS)

    project, planner = Path(args.project).resolve(), Path(args.planner).resolve()
    out = Path(args.out).resolve() if args.out else Path(tempfile.mkdtemp(prefix='hostile-'))
    out.mkdir(parents=True, exist_ok=True)
    route, build, groups = base_plan(for_this_game(project, out))
    route, build = hostile.enrich(route, build)
    build = with_skills(route, build)
    prepare(out, route, build, groups)
    plans = chosen(ap, args.families, hostile.text_plans(route, build, groups), 'набора')
    port = args.port or free_port()
    server = start_server(planner, out, port, project)
    chrome, ws = start_chrome(out)
    report = {'port': port, 'csp': not args.no_csp, 'planner': str(planner), 'plans': [], 'baseline': []}
    totals = {'hits': 0, 'markup': 0, 'csp': 0, 'errors': 0, 'visits': 0, 'placements': 0, 'fields': 0, 'network': 0,
              'notReady': 0, 'empty': 0}
    try:
        dt = DevTools(ws)
        set_page(dt)
        dt.call('Page.addScriptToEvaluateOnNewDocument', source=PROBE)
        if args.no_csp:
            dt.call('Page.setBypassCSP', enabled=True)
        # надетая вещь: с ней сравнивают скопированную и в неё вкладывают ресурс
        if not put_on(port, out, ITEM.format(n=40)):
            print('  вещь не надета, места для неё нет: окну F2 о ресурсе сравнивать не с чем', flush=True)
        for goal in ('qz-spectre', 'qz-old'):
            if not post(port, '/api/mark', {'goal': goal, 'status': 2}).get('ok'):
                stop('герой не взял умение плана: ' + goal)
        # прежде враждебных — план героя как есть: ошибки, которые есть и без чужих данных, — не от плана
        n, met, mine, maps = 0, [], Mine(port), first_map(route)

        def look(name, url, kind):
            at = state(port)['step']['id'] if kind == 'tiles' and maps else None
            if kind == 'edit':
                mine.take()
            if at:
                go(port, maps)
            res = visit(dt, port, name, url, kind, thing(name, n), out)
            if at:
                go(port, at)
            if name == 'ov=answer:gem' and not res.get('late') and SPECTRE not in (ask(dt.js, 'document.body.innerText')[0] or ''):
                res = dict(res, late='окно не назвало умения плана')       # отказ: слов плана в нём нет
            met.append(res.get('met') or {})
            return res

        for name, url, kind in views:
            n += 1
            res = look(name, url, kind)
            hits, markup, csp, errors, late = judge(res, not args.no_csp)
            fell = [e for e in errors if e != EMPTY]
            if fell and not late:
                late = 'ошибка страницы на плане героя: ' + ' '.join(fell[0].split())[:200]
            late = late or ' '.join(res.get('unsaved') or ())
            report['baseline'].append({'view': name, 'csp': csp, 'errors': errors, 'late': late})
            if late:
                totals['notReady'] += 1
                print('  %-9s %-15s СТРАНИЦА НЕ ГОТОВА: %s' % ('свой план', name, late), flush=True)
        base_errors = {(b['view'], e) for b in report['baseline'] for e in b['errors']}
        for family, data, file_name, tags in plans:
            mine.leave()
            res = post(port, '/api/plans', {'import': as_written(named(data)), 'file': file_name})
            row = {'family': family, 'fields': len(tags), 'import': res, 'views': []}
            report['plans'].append(row)
            if not res.get('ok'):
                totals['errors'] += 1
                print('  %-9s план не принят: %s' % (family, res.get('problems')), flush=True)
                continue
            pid = res['plan']
            use = post(port, '/api/plans', {'use': pid})
            if not use.get('ok'):
                totals['errors'] += 1
                print('  %-9s план не выбран: %s' % (family, use), flush=True)
                continue
            totals['fields'] += len(tags)
            for name, url, kind in views:
                n += 1
                res = look(name, url, kind)
                hits, markup, csp, errors, late = judge(res, not args.no_csp)
                errors = [e for e in errors if (name, e) not in base_errors]
                net = sum(1 for e in res.get('events') or [] if e.startswith('network:'))
                totals['visits'] += 1
                totals['placements'] += len(tags)
                totals['hits'] += len(hits)
                totals['markup'] += len(markup)
                totals['csp'] += len(csp)
                totals['errors'] += len(errors)
                totals['network'] += net
                totals['notReady'] += 1 if late else 0
                totals['empty'] += 1 if not late and not res.get('text') else 0
                if res.get('about') is not None:
                    totals['about'] = totals.get('about', 0) + 1
                    totals['aboutFiles'] = sorted(set(totals.get('aboutFiles', [])) | set(res['about']))
                seen = {t for t in res.get('seen') or [] if t in tags}
                row.setdefault('seen', set()).update(seen)
                row['views'].append({'view': name, 'seen': len(seen), 'hit': [(h, tags.get(int(h)) if str(h).isdigit() else None) for h in hits],
                                     'markup': markup[:10], 'csp': csp[:10], 'errors': errors[:10], 'network': net,
                                     'late': late, 'unsaved': res.get('unsaved') or []})
                bad = hits or markup or csp or errors
                words = (['ПРОВАЛ ' + json.dumps({'hit': hits, 'markup': markup[:2], 'csp': csp[:2],
                                                  'errors': errors[:2]}, ensure_ascii=False)[:600]] if bad else []) + (
                    ['СТРАНИЦА НЕ ГОТОВА: ' + late] if late else [])
                print('  %-9s %-15s %s' % (family, name, ' · '.join(words) or ('чисто' if res.get('text') else 'пусто')),
                      flush=True)
    finally:
        try:
            chrome.terminate()
        except Exception:
            pass
        server.terminate()
        try:
            server.wait(10)
            chrome.wait(10)
        except Exception:
            pass
    for row in report['plans']:
        row['seen'] = len(row.get('seen') or ())
    totals['seenBest'] = max([row['seen'] for row in report['plans']] or [0])
    report['failures'] = failures(out)
    # по каждому плану здесь кто-то идёт: такой план не убирают
    report['absent'] = absent(met, dict(RARE, **{'[data-cxrm]': 'план, по которому никто не идёт'})) if views == VIEWS else []
    report['totals'] = totals
    path = out / 'hostile-report.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    fails = totals['hits'] + totals['markup'] + totals['csp'] + totals['errors']
    print('Политика страниц: %s. Планов: %d, полей в плане: %s, видов: %d, открытий страниц: %d.' % (
        'включена' if not args.no_csp else 'ВЫКЛЮЧЕНА (--no-csp)', len(plans), '/'.join(sorted({str(p[3] and len(p[3])) for p in plans})),
        len(views), totals['visits']))
    print('%d срабатываний из %d (вставок, побывавших на страницах); разметка из плана: %d; нарушений политики: %d; '
          'ошибок страниц: %d; ошибок сети (картинки): %d.' % (totals['hits'], totals['placements'], totals['markup'],
                                                                totals['csp'], totals['errors'], totals['network']))
    print('Покрытие: на страницах текстом побывало до %d из %s полей плана (по наборам: %s).' % (
        totals['seenBest'], '/'.join(sorted({str(len(p[3])) for p in plans})),
        ', '.join('%s %d' % (row['family'], row['seen']) for row in report['plans'])))
    if totals.get('about'):
        print('Окно «О программе» открыто на %d видах, показаны файлы: %s.' % (totals['about'], ', '.join(totals['aboutFiles']) or '—'))
    print('Видов, которые не нарисовались: %d, пустых: %d. Отчёт: %s' % (totals['notReady'], totals['empty'], path))
    if not args.keep and not args.out:
        shutil.rmtree(out / 'chrome', ignore_errors=True)
    return 2 if totals['notReady'] or report['failures'] or report['absent'] else (1 if fails else 0)


if __name__ == '__main__':
    sys.exit(exit_code(main))
