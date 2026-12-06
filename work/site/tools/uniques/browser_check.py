# -*- coding: utf-8 -*-
"""Раздел «Уникальные предметы» в настоящем браузере — на каждом языке сайта: страница на компьютере и на телефоне,
поиск и кнопки. Нужен запущенный сервер со сборкой (serve.py) — его адрес.

    python -X utf8 work/site/tools/uniques/browser_check.py <проект> <адрес сборки> <папка профиля Chrome> <порт> [папка снимков]

Что проверяется на каждом языке: на 1280 кнопки вида предмета стоят в одну строку и страница не шире окна; на
телефоне 390 и 360 бокового прокручивания нет; поиск по названию предмета на языке страницы находит его белый предмет
со всеми соседями и прячет правила, а схема остаётся; пустой поиск возвращает всё; кнопка «Пояса» оставляет пояса во
всех трёх таблицах, и ячейка источника стоит в первой видимой строке. И один раз (картинки у языков общие): браузер
показывает КАЖДУЮ картинку страницы — файл может быть на месте и читаться другими программами, а браузер его не
нарисует (так было с одной картинкой из 744: её нашёл автор на странице)."""
import json
import sys
import time
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
BASE, PROFILE, PORT = sys.argv[2].rstrip('/'), sys.argv[3], int(sys.argv[4])
SHOTS = Path(sys.argv[5]).resolve() if len(sys.argv) > 5 else None
sys.path.insert(0, str(ROOT / 'work' / 'site' / 'tools'))
import cdp  # noqa: E402

SRC = ROOT / 'work' / 'site' / 'src' / 'uniques'
DATA = json.loads((SRC / ('data-%s.json' % (SRC / 'current.txt').read_text(encoding='utf-8').strip())).read_text(encoding='utf-8'))
results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print('%s  %s%s' % ('ok  ' if ok else 'FAIL', name, ('  — ' + str(detail)[:300]) if detail and not ok else ''))


def ready(tab):
    tab.wait("document.readyState === 'complete' && document.getElementById('q') && !document.getElementById('q').hidden")
    time.sleep(0.3)


STATE = """(function(){
  var vis = function(e){ return !!e && !e.hidden && e.getClientRects().length > 0; };
  var pills = [].slice.call(document.querySelectorAll('#kinds .ls-btn'));
  var tops = pills.map(function(b){ return Math.round(b.getBoundingClientRect().top); });
  var src = [].slice.call(document.querySelectorAll('#t-src tbody')).filter(vis);
  return {sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
    rows: tops.filter(function(t, i){ return tops.indexOf(t) === i; }).length, pills: pills.length,
    count: vis(document.getElementById('count')) ? document.getElementById('count').textContent : '',
    none: vis(document.getElementById('none')), facts: vis(document.getElementById('facts')), scheme: vis(document.getElementById('scheme')),
    orb: [].slice.call(document.querySelectorAll('#t-orb tbody')).filter(vis).length,
    drop: [].slice.call(document.querySelectorAll('#t-drop tbody')).filter(vis).length,
    src: src.length,
    srcOk: src.every(function(b){ var rows = [].slice.call(b.rows).filter(vis); var from = b.querySelector('td.c-from'); return rows.length && from.parentNode === rows[0] && from.rowSpan === rows.length; }),
    kinds: [].slice.call(document.querySelectorAll('.uq-table tbody')).filter(vis).map(function(b){ return b.getAttribute('data-k') || [].slice.call(b.rows).filter(vis).map(function(r){ return r.getAttribute('data-k'); }).join(','); }).filter(function(k, i, a){ return a.indexOf(k) === i; }),
    siblings: [].slice.call(document.querySelectorAll('#t-orb tbody')).filter(vis).map(function(b){ return b.querySelectorAll('tr[data-u]').length; })};
})()"""


PICTURES = """(function(){
  var all = [].slice.call(document.images);
  return {all: all.length, waiting: all.filter(function(i){ return !i.complete; }).length,
          broken: all.filter(function(i){ return i.complete && !i.naturalWidth; }).map(function(i){ return i.getAttribute('src'); })};
})()"""


def type_query(tab, text):
    tab.js("(function(){var q=document.getElementById('q'); q.value=%s; q.dispatchEvent(new Event('input', {bubbles:true}));})()" % json.dumps(text))
    time.sleep(0.25)


def main():
    stellar = next(u for u in DATA['uniques'] if u['en'] == 'Astramentis')
    siblings = sum(1 for u in DATA['uniques'] if u['base'] == stellar['base'] and u['way'] == 'orb')
    belts = {'orb': len({u['base'] for u in DATA['uniques'] if u['kind'] == 'belt' and u['way'] == 'orb'}),
             'drop': sum(1 for u in DATA['uniques'] if u['kind'] == 'belt' and u['way'] == 'drop'),
             'src': len({u['source'] for u in DATA['uniques'] if u['kind'] == 'belt' and u['way'] == 'source'})}
    total = {'orb': len({u['base'] for u in DATA['uniques'] if u['way'] == 'orb'}), 'drop': sum(1 for u in DATA['uniques'] if u['way'] == 'drop'),
             'src': len({u['source'] for u in DATA['uniques'] if u['way'] == 'source'})}
    chrome = cdp.Chrome(PROFILE, PORT)
    try:
        tab = chrome.tab()
        errors = []
        for lang in DATA['langs']:
            page = '%s/%suniques/' % (BASE, '' if lang == 'en' else lang + '/') + ('?lang=en' if lang == 'en' else '')
            tab.size(1280, 900, scale=1)
            tab.go(page)
            ready(tab)
            s = tab.js(STATE)
            check('%s 1280: the kind buttons stand in one row (%d buttons), the page is not wider than the window'
                  % (lang, s['pills']), s['rows'] == 1 and s['sw'] <= s['cw'] and s['pills'] == 10, s)
            check('%s: all three tables are whole (%d white items, %d ready-made, %d sources)' % (lang, total['orb'], total['drop'], total['src']),
                  (s['orb'], s['drop'], s['src']) == (total['orb'], total['drop'], total['src']) and s['facts'] and s['scheme'], s)
            if SHOTS and lang in ('ru', 'en', 'de', 'ja', 'th'):
                tab.shot(SHOTS / ('%s-1280.png' % lang))
            if lang == DATA['langs'][0]:
                # все картинки грузятся сразу (на странице они ленивые) — и каждая должна нарисоваться
                tab.js("document.querySelectorAll('img[loading]').forEach(function (i) { i.loading = 'eager'; })")
                tab.wait("[].every.call(document.images, function (i) { return i.complete; })", seconds=120)
                pics = tab.js(PICTURES)
                check('the browser draws every picture of the page (%d)' % pics['all'], not pics['broken'] and not pics['waiting'],
                      pics['broken'][:8])
            type_query(tab, stellar['name'][lang])
            s = tab.js(STATE)
            check('%s: the search for «%s» leaves its white item with all %d uniques, hides the facts, keeps the scheme'
                  % (lang, stellar['name'][lang], siblings),
                  s['orb'] == 1 and s['siblings'] == [siblings] and s['drop'] == 0 and s['src'] == 0 and not s['facts'] and s['scheme']
                  and s['count'] and not s['none'], s)
            type_query(tab, 'zzzqqq')
            s = tab.js(STATE)
            check('%s: a query with no match says so' % lang, s['none'] and s['orb'] + s['drop'] + s['src'] == 0 and s['scheme'], s)
            type_query(tab, '')
            tab.js("document.querySelector('#kinds .ls-btn[data-k=belt]').click()")
            time.sleep(0.25)
            s = tab.js(STATE)
            check('%s: the belts button leaves belts in all three tables (%d · %d · %d), the source cell stays in the first shown row'
                  % (lang, belts['orb'], belts['drop'], belts['src']),
                  (s['orb'], s['drop'], s['src']) == (belts['orb'], belts['drop'], belts['src']) and s['srcOk'] and s['kinds'] == ['belt'], s)
            for width in (390, 360):
                tab.size(width, 844, scale=2, mobile=True)
                tab.go(page.split('?')[0] + ('?lang=en' if lang == 'en' else ''))
                ready(tab)
                s = tab.js(STATE)
                check('%s phone %d: no sideways scroll' % (lang, width), s['sw'] <= s['cw'], s)
                if SHOTS and width == 390 and lang in ('ru', 'de', 'th'):
                    tab.shot(SHOTS / ('%s-390.png' % lang))
        print('%d checks, %d failed' % (len(results), results.count(False)))
    finally:
        chrome.stop()
    if not all(results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
