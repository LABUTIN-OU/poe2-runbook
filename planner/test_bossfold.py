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
import server  # noqa: E402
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


# слова о том, чей урон не посчитан: в «Не в счёте» раскрытых боёв и на месте времени; marks — сколько разметки в них пришло из имён
WHOSE = """(() => { const all = s => [...document.querySelectorAll(s)], left = all('.bz-def').filter(e => e.firstChild.textContent === 'Не в счёте');
  const why = all('p.sub').filter(e => e.textContent.includes('не посчитан'));
  return {left: left.map(e => e.lastChild.innerText.split('\\n')), why: why.map(e => [e.textContent, !!e.closest('details.bz')]),
          marks: [...left, ...why].filter(e => e.querySelector('i')).length}; })()"""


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

    def test_a_boss_without_numbers_is_called_without_its_loot(self):
        """Боссов на шаге двое, чисел у них нет: в строке «Удары» — имя места, без английского и без добычи. До 26.12.2026 жирным стояло
        «Ритуал крови: Молоток для перековки, Алый амулет»."""
        self.enter(('MapRugosa', 70))
        with self.app.cond:
            plan, step = self.app.plan, self.app.view()['step']['id']
            self.addCleanup(plan.__setitem__, 'goals', plan['goals'])
            plan['goals'] = plan['goals'] + [{'id': 'boss-%d' % n, 'kind': 'boss', 'title': title, 'need': step} for n, title in enumerate((
                'Ритуал крови (Rite of Blood): Молоток для перековки (Reforging Hammer), Алый амулет (Crimson Amulet)', 'Круги на полях (Crop Circle)'))]
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/' % self.port)
        end, got = time.time() + 60, []
        while len(got) < 2 and time.time() < end:
            self.tab.pump(0.05)
            got = self.tab.js("[...document.querySelectorAll('.bz-off .bz-who')].map(x => x.textContent)")
        self.assertEqual(got, ['Ритуал крови', 'Круги на полях'])

    def test_whose_damage_is_not_counted(self):
        """Удара зверя программа не знает. Время боя есть — без кого оно, строкой в «Не в счёте»; нет его — почему, на месте времени: в бою, а
        у босса карты — под строкой его тира, где была бы складка «Тиры». Имя зверя пишет автор плана — разметкой страницы оно не станет."""
        self.enter(('MapRugosa', 70))
        self.wait(lambda g: 'z:syvora' in g['top'])
        self.press('z:syvora')
        whom, hit, real = 'программа не знает урона «<i>Зверь</i>»', {'name': 'Удар', 'seconds': 12.0}, server.App._damage_view
        no = 'Урон героя не посчитан: ' + whom

        def told(time_=None, tier=False, **said):
            """Блок боссов, каким его прислала бы программа: said — слова, time_ — время всех боёв, tier — это боссы карт."""

            def view_(app, v, lang, rules=None):
                real(app, v, lang, rules)
                v['bz'].update(dict({'without': None, 'uncounted': None}, **said))
                for f in filter(None, [*v['bz']['goals'].values(), *v['bz']['zone']]):
                    f['time'] = time_
                    f.update(() if tier else {'map': None})
            self.enterContext(mock.patch.object(server.App, '_damage_view', view_))
            with self.app.cond:
                self.app._bump()

        def read(ready):
            end = time.time() + 60
            while not ready(got := self.tab.js(WHOSE)):
                self.assertLess(time.time(), end, got)
                self.tab.pump(0.05)
            return got
        told(uncounted=no)
        self.assertEqual(read(lambda g: len(g['why']) > 1), {'left': [], 'why': [[no, True], [no, False]], 'marks': 0})
        told(uncounted=no, tier=True)
        self.assertEqual(read(lambda g: len(g['why']) == 1), {'left': [], 'why': [[no, False]], 'marks': 0})
        told({'best': hit, 'top': [hit]}, without=whom)
        got = read(lambda g: g['left'])
        self.assertEqual((len(got['left']), len(got['left'][0]), got['left'][0][-1], got['why'], got['marks']), (1, 2, whom, [], 0))
        told({'best': hit, 'top': [hit]}, without=whom, unknownSlots=0)
        self.assertEqual(read(lambda g: g['left'] and len(g['left'][0]) < 2)['left'], [[whom]])
        told({'best': hit, 'top': [hit]}, unknownSlots=0)
        self.assertEqual(read(lambda g: not g['left']), {'left': [], 'why': [], 'marks': 0})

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

    def test_the_line_of_the_window(self):
        """Окно F2 на карте: «Удар босса убьёт» — одно число, под ним, в той же рамке, — из чего оно. Цвет строки — по числу, «могут» —
        без цвета; число после округления то же — строка тихая. Картинка принята автором 2026-12-30."""
        self.tab.call('Page.navigate', url='http://127.0.0.1:%d/' % self.port)
        end = time.time() + 60
        while not self.tab.js("typeof cxBoss === 'function' && !!I18N.locale && !!document.querySelector('.goal, .sec, .hrow')"):
            if time.time() > end:
                self.fail('страница не открылась')
            self.tab.pump(0.05)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'index.html'), encoding='utf-8') as f:
            page = f.read()
        old = page[page.index('function bzCmp(row) {'):]
        old = old[:old.index('\n}\n') + 2]                    # прежний вид живёт внутри страницы, снаружи его не позвать
        side = lambda risk, one, may: {'risk': risk, 'one': one, 'may': may, 'safe': 129 - one - may}       # noqa: E731

        def told(fn, before, after):
            x = {'tier': 13, 'total': 129, 'before': side(*before), 'after': side(*after)}
            return self.tab.js("""((fn, x) => { """ + old + """ const d = document.createElement('div'); d.innerHTML = fn === 'cx' ? cxBoss(x) : bzCmp({bz: x});
              const box = d.querySelector('.cx-box'), tone = e => ['c-up', 'c-dn', 'cx-pu', 'cx-pd', 'cx-q'].filter(c => e.classList.contains(c)).join(' ');
              return [box ? 'рамка ' + tone(box) : ''].concat([...d.querySelectorAll('.pline')].map(e =>
                [...e.children].map(c => c.innerHTML.replace(/<[^>]+>/g, ' ').trim()).filter(Boolean).join(' | ') + ' [' + tone(e) + ']')); })(%s, %s)"""
                               % (json.dumps(fn), json.dumps(x)))
        whole = 'Удар босса убьёт Боссы карт T13 | '
        self.assertEqual(told('cx', (79, 85, 32), (80, 91, 26)), ['рамка c-dn', whole + '79 → 80% | +1% [c-dn]',
                                                                  'наверняка | 85 → 91 из 129 | +6 [cx-pd cx-q]', 'могут | 32 → 26 из 129 | −6 [cx-q]'])
        # «наверняка» больше, а одно число меньше: решает оно
        self.assertEqual(told('cx', (79, 85, 32), (77, 87, 30)), ['рамка c-up', whole + '79 → 77% | −2% [c-up]',
                                                                  'наверняка | 85 → 87 из 129 | +2 [cx-pd cx-q]', 'могут | 32 → 30 из 129 | −2 [cx-q]'])
        self.assertEqual(told('cx', (79, 85, 32), (78, 85, 29)), ['рамка c-up', whole + '79 → 78% | −1% [c-up]', 'могут | 32 → 29 из 129 | −3 [cx-q]'])
        self.assertEqual(told('cx', (79, 85, 32), (79, 84, 33)), ['рамка ', whole + '79 → 79% | = [cx-q]',
                                                                  'наверняка | 85 → 84 из 129 | −1 [cx-pu cx-q]', 'могут | 32 → 33 из 129 | +1 [cx-q]'])
        self.assertEqual(told('cx', (79, 85, 32), (78, 85, 32)), ['', whole + '79 → 78% | −1% [c-up]'])       # расшифровка та же — рамки нет
        # прежний вид сравнения — то же число
        self.assertEqual(told('bz', (79, 85, 32), (80, 91, 26)), ['', 'Удар босса убьёт 79 → 80% Боссы карт T13 · наверняка 85 → 91 из 129 · могут 32 → 26 | ▼ +1% [c-dn]'])
        self.assertEqual(told('bz', (79, 85, 32), (78, 85, 29)), ['', 'Удар босса убьёт 79 → 78% Боссы карт T13 · могут 32 → 29 из 129 | ▲ −1% [c-up]'])
        self.assertEqual(told('bz', (79, 85, 32), (79, 84, 33)), ['', 'Удар босса убьёт 79 → 79% Боссы карт T13 · наверняка 85 → 84 из 129 · могут 32 → 33 | = []'])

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
