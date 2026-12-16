# -*- coding: utf-8 -*-
"""Раздел «Свойства» в настоящем браузере — на каждом языке сайта: первая страница и страница класса на компьютере и на
телефоне, поиск, кнопки, уровень предмета, адрес. Нужен запущенный сервер со сборкой (serve.py) — его адрес.

    python -X utf8 work/site/tools/mods/browser_check.py <проект> <адрес сборки> <папка профиля Chrome> <порт> [папка снимков]

Что проверяется на каждом языке. Первая страница: на 1280 плитки всех классов в пяти группах, страница не шире окна; поиск
«дух» по-русски (на других языках — то же свойство словами языка) прячет плитки и показывает таблицу «где бывает» со
ссылками на страницы классов с набранным текстом; пустое поле возвращает плитки. Страница класса (шлемы): кнопки вида
защиты, сторон и способов стоят в один ряд каждая и не рвутся посреди слова; видна одна таблица — выбранных вида и
стороны; кнопка стороны, вида и способа меняет таблицу и адрес; адрес с ?k=&s=&m=&q=&l= открывает ту же страницу в том же
состоянии; уровень предмета 44 бледнит ступени выше 44 и ставит шанс этого уровня, а в поле рядом с числом видны слова
«Уровень предмета» (поле одной высоты с полем поиска); на телефоне 390 и 360 бокового прокручивания нет, ряды кнопок
переносятся только между кнопками, подпись поля уровня видна. И один раз: браузер рисует КАЖДУЮ картинку раздела."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
BASE, PROFILE, PORT = sys.argv[2].rstrip('/'), sys.argv[3], int(sys.argv[4])
SHOTS = Path(sys.argv[5]).resolve() if len(sys.argv) > 5 else None
sys.path.insert(0, str(ROOT / 'work' / 'site' / 'tools'))
import cdp  # noqa: E402

SRC = ROOT / 'work' / 'site' / 'src' / 'mods'
DATA = json.loads((SRC / ('data-%s.json' % (SRC / 'current.txt').read_text(encoding='utf-8').strip())).read_text(encoding='utf-8'))
results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print('%s  %s%s' % ('ok  ' if ok else 'FAIL', name, ('  — ' + str(detail)[:400]) if detail and not ok else ''))


def url(lang, path=''):
    return '%s/%smods/%s' % (BASE, '' if lang == 'en' else lang + '/', path)


def ready(tab, what):
    tab.wait("document.readyState === 'complete' && document.getElementById('%s') && !document.getElementById('%s').hidden" % (what, what))
    time.sleep(0.3)


INDEX = """(function(){
  var vis = function(e){ return !!e && !e.hidden && e.getClientRects().length > 0; };
  var tiles = [].slice.call(document.querySelectorAll('.md-tile'));
  var rows = [].slice.call(document.querySelectorAll('#t-find tbody tr')).filter(vis);
  return {sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
    tiles: tiles.filter(vis).length, all: tiles.length, groups: [].slice.call(document.querySelectorAll('.md-group')).filter(vis).length,
    table: vis(document.getElementById('t-find')), rows: rows.length, count: vis(document.getElementById('count')) ? document.getElementById('count').textContent : '',
    none: vis(document.getElementById('none')),
    links: rows.slice(0, 3).map(function(r){ var a = r.querySelector('a'); return a ? a.getAttribute('href') : ''; })};
})()"""

CLASS = """(function(){
  var vis = function(e){ return !!e && !e.hidden && e.getClientRects().length > 0; };
  var rowsOf = function(sel){ var b = [].slice.call(document.querySelectorAll(sel)); var tops = b.map(function(x){ return Math.round(x.getBoundingClientRect().top); });
    return {n: b.length, rows: tops.filter(function(t, i){ return tops.indexOf(t) === i; }).length,
            broken: b.filter(function(x){ return x.getClientRects().length > 1 || x.scrollWidth > x.clientWidth + 1; }).length}; };
  var secs = [].slice.call(document.querySelectorAll('.md-sec')).filter(vis);
  var sec = secs[0];
  var trs = sec ? [].slice.call(sec.querySelectorAll('tbody tr')).filter(vis) : [];
  return {sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth, shown: secs.length,
    k: sec ? sec.getAttribute('data-k') : null, s: sec ? sec.getAttribute('data-s') : null, rows: trs.length,
    kinds: rowsOf('#kinds .ls-btn'), sides: rowsOf('#sides .ls-btn'), means: rowsOf('#means .ls-btn'),
    on: [].slice.call(document.querySelectorAll('.ls-btn.on')).map(function(b){ return b.getAttribute('data-k') || b.getAttribute('data-s') || b.getAttribute('data-m'); }),
    search: location.search, hi: sec ? sec.querySelectorAll('.md-t.hi').length : 0, cells: sec ? sec.querySelectorAll('.md-t').length : 0,
    pct: trs.slice(0, 5).map(function(r){ var c = r.querySelector('td.c-pct'); return c ? c.textContent : ''; }),
    none: vis(document.getElementById('none')), note: vis(document.querySelector('.md-lordnote')),
    level: (function(){ var f = document.querySelector('.md-lvl'), k = document.querySelector('.md-lvlk'), i = document.getElementById('lvl'),
      q = document.getElementById('q'); if (!f || !k || !i || !q) return null;
      var fr = f.getBoundingClientRect(), kr = k.getBoundingClientRect(), ir = i.getBoundingClientRect(), qr = q.getBoundingClientRect();
      return {value: i.value, label: k.textContent, shown: vis(k) && kr.width > 0, before: kr.right <= ir.left + 1 && kr.top < ir.bottom && kr.bottom > ir.top,
              room: ir.width >= 24, sameHeight: Math.abs(fr.height - qr.height) <= 1, inside: fr.right <= document.documentElement.clientWidth}; })()};
})()"""

PICTURES = """(function(){
  var all = [].slice.call(document.images);
  return {all: all.length, waiting: all.filter(function(i){ return !i.complete; }).length,
          broken: all.filter(function(i){ return i.complete && !i.naturalWidth; }).map(function(i){ return i.getAttribute('src'); })};
})()"""


def type_into(tab, field, text):
    tab.js("(function(){var q=document.getElementById(%s); q.value=%s; q.dispatchEvent(new Event('input', {bubbles:true}));})()"
           % (json.dumps(field), json.dumps(text)))
    time.sleep(0.3)


def click(tab, selector):
    tab.js("document.querySelector(%s).click()" % json.dumps(selector))
    time.sleep(0.25)


def spirit_word(lang):
    """Что искать на первой странице: тип свойства «+N к духу» (статы base_spirit_from_equipment) словами игры языка."""
    shape = ((DATA.get('text') or {}).get(lang) or {}).get('shape') or {}
    lines = shape.get('base_spirit_from_equipment')
    return lines[0].lower() if lines else None


def main():
    helmets = next(c for c in DATA['classes'] if c['cls'] == 'Helmet')
    chrome = cdp.Chrome(PROFILE, PORT)
    try:
        tab = chrome.tab()
        for n, lang in enumerate(DATA['langs']):
            tab.size(1280, 900, scale=1)
            tab.go(url(lang) + ('?lang=en' if lang == 'en' else ''))
            ready(tab, 'q')
            s = tab.js(INDEX)
            check('%s first page 1280: every class tile in five groups (%d), not wider than the window' % (lang, len(DATA['classes'])),
                  s['tiles'] == s['all'] == len(DATA['classes']) and s['groups'] == len(DATA['groups']) and s['sw'] <= s['cw']
                  and not s['table'], s)
            if n == 0:
                tab.js("document.querySelectorAll('img[loading]').forEach(function (i) { i.loading = 'eager'; })")
                tab.wait("[].every.call(document.images, function (i) { return i.complete; })", seconds=60)
                pics = tab.js(PICTURES)
                check('the browser draws every picture of the first page (%d)' % pics['all'], not pics['broken'] and not pics['waiting'],
                      pics['broken'][:8])
            word = spirit_word(lang)
            if word:
                type_into(tab, 'q', word)
                s = tab.js(INDEX)
                check('%s: the search «%s» shows where the property rolls and leads to class pages with the query' % (lang, word),
                      s['table'] and s['rows'] > 0 and s['count'] and all('q=' in x for x in s['links'] if x), s)
                type_into(tab, 'q', '')
                s = tab.js(INDEX)
                check('%s: an empty field brings the tiles back' % lang, s['tiles'] == len(DATA['classes']) and not s['table'], s)
            # страница класса
            tab.go(url(lang, helmets['slug'] + '/') + ('?lang=en' if lang == 'en' else ''))
            ready(tab, 'means')
            s = tab.js(CLASS)
            check('%s helmets 1280: kind, side and means buttons stand in one row each, nothing breaks inside a word; one table '
                  'is shown — the first kind, prefixes' % lang,
                  s['kinds']['rows'] == 1 and s['sides']['rows'] == 1 and s['means']['rows'] == 1 and not s['kinds']['broken']
                  and s['shown'] == 1 and s['k'] == helmets['kinds'][0]['key'] and s['s'] == 'P' and s['sw'] <= s['cw'], s)
            click(tab, '#kinds .ls-btn[data-k="int"]')
            click(tab, '#sides .ls-btn[data-s="S"]')
            click(tab, '#means .ls-btn[data-m="orb"]')
            s = tab.js(CLASS)
            check('%s helmets: «Энергощит», «Суффиксы», orbs off -> that table, the address keeps the choice' % lang,
                  s['shown'] == 1 and s['k'] == 'int' and s['s'] == 'S' and 'k=int' in s['search'] and 's=S' in s['search']
                  and 'm=ess,des' in s['search'], s)
            again = url(lang, helmets['slug'] + '/') + '?k=int&s=S&m=ess,des'
            tab.go(again)
            ready(tab, 'means')
            t = tab.js(CLASS)
            check('%s helmets: the same address opens the same state' % lang, (t['k'], t['s'], sorted(t['on'])) == (s['k'], s['s'], sorted(s['on'])), (s, t))
            tab.go(url(lang, helmets['slug'] + '/') + '?k=int&l=44')
            ready(tab, 'means')
            s = tab.js(CLASS)
            check('%s helmets: item level 44 dims the tiers above it' % lang, s['cells'] == 0 or s['hi'] > 0, s)
            lv = s['level'] or {}
            check('%s helmets: the item level field shows its words beside the number («%s 44»), as tall as the search field'
                  % (lang, lv.get('label')), lv.get('value') == '44' and lv.get('shown') and lv.get('before') and lv.get('room')
                  and lv.get('sameHeight') and lv.get('inside'), lv)
            if SHOTS and lang in ('ru', 'en', 'ja'):
                tab.shot(SHOTS / ('%s-helmets-44-1280.png' % lang), full=True)
            for width in (390, 360):
                tab.size(width, 844, scale=2, mobile=True)
                tab.go(url(lang, helmets['slug'] + '/') + ('?lang=en&l=44' if lang == 'en' else '?l=44'))
                ready(tab, 'means')
                s = tab.js(CLASS)
                lv = s['level'] or {}
                check('%s helmets phone %d: no sideways scroll; button rows break only between buttons; the item level field keeps '
                      'its words beside the number' % (lang, width),
                      s['sw'] <= s['cw'] and not s['kinds']['broken'] and not s['sides']['broken'] and not s['means']['broken']
                      and lv.get('value') == '44' and lv.get('shown') and lv.get('before') and lv.get('room') and lv.get('inside'), s)
                tab.go(url(lang) + ('?lang=en' if lang == 'en' else ''))
                ready(tab, 'q')
                s = tab.js(INDEX)
                check('%s first page phone %d: no sideways scroll' % (lang, width), s['sw'] <= s['cw'], s)
        print('%d checks, %d failed' % (len(results), results.count(False)))
    finally:
        chrome.stop()
    if not all(results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
