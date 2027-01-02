# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Большие числа урона пишутся коротко — «148k → 160k», как на poe.ninja: шестизначные игрок в окне сравнения не прочтёт. Правило
одно, а пишут его двое: сервер — в словах ответа (weapondmg.brief), страница — в строках (brief в static/index.html).
Страница и сервер настоящие, Chrome без окна.

Запуск: python -X utf8 -m unittest planner.test_bignumbers"""
import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import i18n  # noqa: E402
import test_page_ready as pages  # noqa: E402
import weapondmg  # noqa: E402

# было и стало -> как это пишется по-русски
SAID = (((147556, 160475), '148k → 160k'), ((160475, 147556), '160k → 148k'),
        ((147556, 148200), '147,6k → 148,2k'),          # тремя цифрами — одинаковые
        ((147556, 147640), '147,56k → 147,64k'), ((147556, 147556), '148k → 148k'),
        ((23456, 25789), '23,5k → 25,8k'), ((24960, 30000), '25,0k → 30,0k'), ((99960, 112000), '100k → 112k'),
        ((9860, 10432), '9,86k → 10,4k'), ((9996, 10004), '9,996k → 10,00k'),       # рядом — одного вида
        ((999600, 1475560), '1,00M → 1,48M'), ((3400000, 12345678), '3,40M → 12,3M'),
        ((146500, 147500), '147k → 148k'),              # половина — вверх у обоих
        ((0, 147556), '0 → 148k'), ((512, 12000), '512 → 12,0k'),
        # меньше десяти тысяч — целиком, слабое оружие — с десятыми
        ((4034, 3564), '4034 → 3564'), ((9999, 1234), '9999 → 1234'), ((31.5, 34.2), '31,5 → 34,2'), ((99.5, 100), '99,5 → 100'))
PAIRS = [pair for pair, _said in SAID]
LANGS = ('ru', 'en', 'de', 'es', 'fr', 'pt', 'ja', 'ko', 'th', 'tr')


def words(pair, lang='ru'):
    return i18n.render(i18n.join(' → ', weapondmg.brief(*pair)), lang, plain=True)


class WordsTest(unittest.TestCase):
    def test_short_as_on_poe_ninja(self):
        self.assertEqual([(pair, words(pair)) for pair, _said in SAID], list(SAID))

    def test_the_point_is_of_the_language(self):
        self.assertEqual({lang: words((23456, 25789), lang) for lang in LANGS},
                         dict(dict.fromkeys(LANGS, '23,5k → 25,8k'), **dict.fromkeys(('en', 'ja', 'ko', 'th'), '23.5k → 25.8k')))


class PageTest(pages.Pages):
    def opened(self):
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/' % self.port)
        end = time.time() + 60
        while not self.tab.js("typeof brief === 'function' && !!I18N.locale"):
            if time.time() > end:
                self.fail('страница не открылась')
            self.tab.pump(0.05)

    def test_the_page_writes_the_same(self):
        """Строка окна и слова ответа рядом с ней — одними числами, на каждом языке."""
        self.opened()
        for lang in LANGS:
            locale = i18n.page(lang)['locale']
            got = self.tab.js("(() => { const was = I18N.locale; I18N.locale = %s; try { return %s.map(p => brief(...p).join(' → ')); } "
                              "finally { I18N.locale = was; } })()" % (json.dumps(locale), json.dumps(PAIRS)))
            self.assertEqual(got, [words(pair, lang) for pair in PAIRS], lang)

    def test_the_rows(self):
        """Урон героя — «148k → 160k», у края — процент; здоровье и щит — как в игре."""
        self.opened()
        arm = dict(id='hero_damage', short='Урон героя', name='Урон героя', arm=True, unit='', cap=None)
        rows = [dict(arm, now=147556, new=160475, rel=9, delta=1), dict(arm, now=147556, new=130000, rel=-12, delta=-1),
                dict(arm, now=147556, new=148200, rel=0.4, delta=1),
                dict(id='es', short='Энергощит', name='Энергощит', now=300, new=350, hero=14656, heroNew=14706, delta=1, unit='', cap=None)]
        got = self.tab.js("%s.map(ln => { const d = document.createElement('div'); d.innerHTML = cxLine(ln); "
                          "return [...d.querySelectorAll('.pline > span')].map(e => e.textContent).join(' | '); })" % json.dumps(rows))
        self.assertEqual(got, ['Урон героя | 148k → 160k | +9%', 'Урон героя | 148k → 130k | −12%', 'Урон героя | 147,6k → 148,2k | +0,4%',
                               'Энергощит | 14656 → 14706 | +50'])


    def test_what_the_damage_is_made_of(self):
        """«Урон героя» — рамкой: его строка и под ней строки предметов со стрелкой и долей; без них — одной строкой. «Выживаемость» — как была."""
        self.opened()
        arm = dict(id='hero_damage', short='Урон героя', name='Урон героя', arm=True, unit='', cap=None)
        parts = [dict(text='+3 к уровню <b>', up=False, rel=-25), dict(text='24% урона', up=True, rel=1900), dict(text='Скелет 13 уровня', up=True, rel=None)]
        life = [dict(id='hero_survival', short='Выживаемость героя', arm=True, unit='', cap=None, now=100, new=110, rel=10, delta=1),
                dict(id='es', firm=True, short='Энергощит', now=1, new=2, hero=300, heroNew=350, delta=1, minor=True, unit='', cap=None)]
        shot = """(lines, dec) => { const d = document.createElement('div'); d.innerHTML = cxLines(lines, dec);
            const cls = e => [...e.classList].filter(c => /^c-|^cx-(pu|pd|q|dec)$/.test(c)).join(' '), row = e => [...e.querySelectorAll('.pline > span')].map(x => x.textContent).join(' | ');
            return [...d.children].map(e => e.matches('.cx-box') ? [cls(e), row(e.firstChild), ...[...e.querySelectorAll('.cx-parts .pline')].map(p => cls(p) + ': ' + row(p.parentNode))]
                                                                 : cls(e.firstChild) + ': ' + row(e)); }"""
        say = lambda lines, dec=None: self.tab.js('(%s)(%s, %s)' % (shot, json.dumps(lines), json.dumps(dec)))       # noqa: E731
        one = dict(arm, now=149000, new=86200, rel=-42, delta=-1)
        self.assertEqual(say([dict(one, of=parts)] + life, 'hero_damage'), [
            ['c-dn cx-dec', 'Урон героя | 149k → 86,2k | −42%', 'cx-q cx-pd: +3 к уровню <b> |  | −25%', 'cx-q cx-pu: 24% урона |  | +1\u00a0900%', 'cx-q cx-pu: Скелет 13 уровня |  | '],
            ['c-up', 'Выживаемость героя | 100 → 110 | +10%', 'cx-q cx-pu: Энергощит | 300 → 350 | +50']])
        self.assertEqual(say([one], 'hero_damage'), ['c-dn cx-dec: Урон героя | 149k → 86,2k | −42%'])
        self.assertEqual(say([dict(one, new=149000, rel=0, delta=0, of=parts[:1])]), [['', 'Урон героя | 149k → 149k | =', 'cx-q cx-pd: +3 к уровню <b> |  | −25%']])


if __name__ == '__main__':
    unittest.main()
