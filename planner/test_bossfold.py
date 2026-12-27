# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Складка «Боссы зоны» на «Игре» (bzZone в static/index.html): в храме Атзири четырнадцать боссов, и строка на каждого
уводила «Цели» шага далеко вниз. Страница и сервер настоящие, Chrome без окна: герой входит в зону строками лога.

Запуск: python -X utf8 -m unittest planner.test_bossfold"""
import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_bossview as view  # noqa: E402
import test_page_ready as pages  # noqa: E402

# что на странице: складки боёв верхнего уровня и строки внутри раскрытой складки зоны
ROWS = """(() => {
  const id = d => d.dataset.bz, all = [...document.querySelectorAll('details.bz')];
  const fold = all.find(d => id(d) === 'zs') || null, inside = fold ? all.filter(d => d !== fold && fold.contains(d)) : [];
  return {top: all.filter(d => !inside.includes(d)).map(id), inside: inside.map(id), open: all.filter(d => d.open).map(id),
          label: fold && fold.querySelector('.sh').textContent, text: fold && fold.querySelector('summary .bz-cnt').textContent,
          word: fold && [...fold.querySelector('summary .bz-lv').classList].find(c => c.startsWith('v-')),
          pics: inside.filter(d => d.querySelector('summary img')).length, off: document.querySelectorAll('.bz-off').length};
})()"""


# слова счёта у складки и у каждой строки внутри неё
SAID = """(() => { const text = d => d.querySelector('summary .bz-cnt').textContent, all = [...document.querySelectorAll('details.bz')];
  return [all.filter(d => d.dataset.bz === 'zs').map(text)[0], all.filter(d => /^z:w/.test(d.dataset.bz)).map(text)]; })()"""


class NoNumbers(view.Desk):
    """«Крафт», у которого чисел героя нет."""

    def totals(self, swap=None):
        raise KeyError('life')


class BossFoldTest(pages.Pages):
    desk = {'ru': view.Desk(view.WEAK)}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with cls.app.cond:
            cls.app._desk_args['ru'] = ('stub',)
            cls.app.desk_for = lambda lang: cls.desk[lang]

    def enter(self, *zones):
        """Герой прошёл зоны zones — [(код, уровень)] — строками лога, страница открыта заново -> бои зоны по программе."""
        for code, level in zones:
            line = view.area('', level, code, code).replace('2026/11/11 ', time.strftime('%Y/%m/%d %H:%M:%S'))
            with open(self.app.log_path, 'a', encoding='utf-8', newline='\n') as f:
                f.write(line)
            with self.app.cond:
                self.app.poll_log()
        with self.app.cond:
            self.app.move_to(next(s['id'] for s in self.app.plan['steps'] if s.get('level')))     # герой на этапе карт
            bz = self.app.view()['bz']
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/' % self.port)
        return bz

    def wait(self, ready, seconds=60):
        end = time.time() + seconds
        while True:
            try:
                got = self.tab.js(ROWS)
            except RuntimeError:                    # страница ещё меняется
                got = None
            if got and ready(got):
                return got
            if time.time() > end:
                self.fail('страница не дождалась боссов зоны: %s' % got)
            self.tab.pump(0.05)

    def press(self, bz):
        self.tab.js("document.querySelector('details.bz[data-bz=\"%s\"] > summary').click()" % bz)

    def test_temple_bosses_are_one_fold(self):
        """Храм Атзири: одна складка вместо четырнадцати строк. Слово и счёт — по худшему удару каждого босса; раскрыта —
        те же строки с картинками, и каждая раскрывается сама. Босс карты, откуда вошли, — своей строкой."""
        own = self.enter(('MapRugosa', 70), ('IncursionHubEndgame', 71), ('IncursionTemple', 71))['zone']
        temple = [x for x in own if x['zone'] == 'IncursionTemple']
        self.assertEqual((len(temple), own[-1]['key']), (14, 'syvora'))
        got = self.wait(lambda g: 'zs' in g['top'])
        self.assertEqual((got['label'], got['inside'], [x for x in got['top'] if x[:1] == 'z']), ('Боссы зоны', [], ['zs', 'z:syvora']))
        one = sum(1 for x in temple if x['danger']['c']['one'])
        may = sum(1 for x in temple if not x['danger']['c']['one'] and x['danger']['c']['may'])
        self.assertGreater(one, 1)
        self.assertGreater(may, 1)
        self.assertEqual(got['text'], 'с одного удара убьют %d из 14 боссов · могут убить ещё %d' % (one, may))
        words = ['easy', 'fair', 'hard', 'deadly']
        self.assertEqual(got['word'], 'v-' + words[max(words.index(x['danger']['lv']) for x in temple)])
        self.press('zs')
        got = self.wait(lambda g: g['inside'])
        self.assertEqual(got['inside'], ['z:' + x['key'] for x in temple])
        self.assertEqual((got['open'], got['pics']), (['zs'], sum(1 for x in temple if x.get('pics'))))
        self.press(got['inside'][3])
        got = self.wait(lambda g: len(g['open']) > 1)
        self.assertEqual(got['open'], ['zs', got['inside'][3]])
        self.press('zs')
        self.assertEqual(self.wait(lambda g: not g['inside'])['label'], 'Боссы зоны')

    def test_few_bosses_are_rows(self):
        """До трёх боссов в зоне — строки, как и были: Симулякр обмана (двое), карта (один)."""
        for zones, keys in (([('MapRugosa', 70), ('Delirium_Act1Town', 80)], ['kosis', 'omniphobia-fear-manifest']),
                            ([('MapRugosa', 70)], ['syvora'])):
            self.assertEqual([x['key'] for x in self.enter(*zones)['zone']], keys)
            got = self.wait(lambda g: 'z:' + keys[-1] in g['top'])
            self.assertEqual([x for x in got['top'] if x[:1] == 'z'], ['z:' + k for k in keys])
            self.assertIsNone(got['label'])

    def test_no_hero_numbers(self):
        """Чисел героя нет — сказать «убьют 10 из 14» не о ком: строки боссов без счёта, складки нет."""
        self.addCleanup(self.desk.__setitem__, 'ru', self.desk['ru'])
        self.desk['ru'] = NoNumbers({})
        bz = self.enter(('MapRugosa', 70), ('IncursionTemple', 71))
        self.assertEqual((bz['hero'], len(bz['zone'])), (None, 15))
        got = self.wait(lambda g: g['off'] >= 15)
        self.assertEqual([x for x in got['top'] if x[:1] == 'z'], [])

    def said(self, lang, counts):
        """Боссы зоны со счётом ударов counts — [(убьют, могут убить, всего)] — на странице на языке lang: (слова складки, слова строк)."""
        with self.app.cond:
            state = json.loads(self.app.view_json('ru'))
        one = next(x for x in state['bz']['zone'] if x['danger'])
        state['bz']['zone'] = [dict(one, key='w%d' % i, map=None, danger=dict(one['danger'], c={'one': a, 'may': b, 'safe': m - a - b}, m=m, top=54.2))
                               for i, (a, b, m) in enumerate(counts)]
        script = self.tab.call('Page.addScriptToEvaluateOnNewDocument', source="localStorage.setItem('lang', '%s')" % lang)['identifier']
        try:
            with mock.patch.object(self.app, 'view_json', lambda _lang: json.dumps(state)):
                self.tab.call('Page.navigate', url='http://127.0.0.1:%d/' % self.port)
                self.wait(lambda g: 'zs' in g['top'])
                self.press('zs')
                self.wait(lambda g: len(g['inside']) == len(counts))
                return self.tab.js(SAID)
        finally:
            self.tab.call('Page.removeScriptToEvaluateOnNewDocument', identifier=script)
            self.tab.js("localStorage.removeItem('lang')")

    def test_words_follow_their_numbers(self):
        """Глагол — по числу убивающих, «удар» и «босс» — по числу, из которого считают; до 1.0.1.7 было «может убить 1 из 1 ударов»."""
        self.enter(('MapRugosa', 70), ('IncursionTemple', 71))
        rows = {(0, 1, 1): 'может убить 1 из 1 удара', (1, 0, 1): 'убьёт 1 из 1 удара', (0, 0, 1): 'не убьёт ни один из 1 удара · самый сильный — 54%',
                (1, 1, 5): 'убьёт 1 из 5 ударов · может убить ещё 1', (2, 4, 9): 'убьют 2 из 9 ударов · могут убить ещё 4',
                (21, 0, 21): 'убьёт 21 из 21 удара', (0, 3, 22): 'могут убить 3 из 22 ударов', (0, 0, 4): 'не убьёт ни один из 4 ударов · самый сильный — 54%'}
        self.assertEqual(self.said('ru', list(rows)), ['с одного удара убьют 4 из 8 боссов · могут убить ещё 2', list(rows.values())])
        for one, may, words in ((21, 31, 'с одного удара убьёт 21 из 81 босса · может убить ещё 31'), (0, 2, 'могут убить 2 из 81 босса'), (0, 0, 'с одного удара убьют 0 из 81 босса')):
            self.assertEqual(self.said('ru', [(1, 0, 3)] * one + [(0, 1, 3)] * may + [(0, 0, 3)] * (81 - one - may))[0], words)
        self.assertEqual(self.said('en', list(rows)), ['4 of 8 bosses one-shot you · 2 more may kill you', [
            '1 of 1 hit may kill', '1 of 1 hit kills', 'the only hit does not kill · 54%', '1 of 5 hits kills · 1 more may kill', '2 of 9 hits kill · 4 more may kill',
            '21 of 21 hits kill', '3 of 22 hits may kill', 'none of 4 hits kills · strongest — 54%']])
        for lang, word in (('de', 'Treffern'), ('es', 'golpes'), ('fr', 'coups'), ('pt', 'golpes')):
            self.assertEqual([t for t in self.said(lang, list(rows))[1][:3] if word in t], [], lang)


if __name__ == '__main__':
    unittest.main()
