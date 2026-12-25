# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Складка «Боссы зоны» на «Игре» (bzZone в static/index.html): в храме Атзири четырнадцать боссов, и строка на каждого
уводила «Цели» шага далеко вниз. Страница и сервер настоящие, Chrome без окна: герой входит в зону строками лога.

Запуск: python -X utf8 -m unittest planner.test_bossfold"""
import os
import sys
import time
import unittest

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

if __name__ == '__main__':
    unittest.main()
