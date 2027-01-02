# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Крафт надетого — итогом героя (слово автора 30.12.2026: «крафт надетых выбирает по спискам свойств плана, вбитым вручную»): что делать с надетой
вещью, решает та же мера, какой окно F2 судит находку (Desk.for_worn, craftcore.Core.priced), а не место свойства в списке слота.
Запуск: python -X utf8 -m unittest planner.test_craftworn"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import invest  # noqa: E402
import jewels  # noqa: E402
import server  # noqa: E402
import test_craftrunes as tr  # noqa: E402
from test_craftrunes import BOLT, CHAOS, COLD, FIRE, IRON  # noqa: E402

DARK = 'Очернённое '


def said(x):
    return str(i18n.render(x, 'ru')) if x is not None else ''


class Case(tr.Case):
    """Герой 81 уровня на картах 82-го, в уклонении (test_craftrunes). worn — что надето на месте slot, и Desk, которым ему отвечают."""

    def setUp(self):
        """Урона учебному герою программа не считает, а здесь речь о том, чей итог известен: вещи в проверках урона не меняют."""
        super().setUp()
        self.enterContext(mock.patch.object(craftdesk.Desk, 'known', lambda d: bool(d.window)))

    def own(self, slot='ring', **pieces):
        self.d = self.dress(**self.suit(**pieces))
        self.slot, self.key = slot, self.d.keys[slot]
        self.worn = self.d.worn[self.key]['item']
        self.f = self.d.for_worn(slot, self.key)
        self.core = self.f.core
        return self.d

    def ring(self, *mods, dark=()):
        """Жёлтое кольцо с рубином: mods — [(стат, ступень, число)], dark — такие же очернённые."""
        text = self.piece('ring', *mods)
        for m in dark:
            sid, tier, n = m
            text = text.rstrip('\n') + '\n' + tr.mod_text(self.cat, tr.MODS.get(sid, sid) + str(tier), n, how=DARK) + '\n'
        return text

    def window(self, new):
        """Что окно F2 скажет о вещи new против надетой: проценты итога героя."""
        w = self.d.window
        return herostats.compare(self.d.cat, w['plan'], self.slot, self.key, new, w['worn'], w['extra'], self.d.ilvl, hero=self.d.hero, limits=w['limits'])['whole']

    def answer(self, slot=None):
        slot = slot or self.slot
        key = self.d.keys[slot]
        return self.d.answer(slot, key, self.d.worn[key]['item'], 'worn') or {}

    def rows(self, a):
        return [(said(r.get('label')), said(r.get('text')), said(r.get('odds'))) for r in a.get('rows') or ()]


class MeasureTest(Case):
    def test_the_worn_is_judged_as_a_find_is(self):
        """Ядро надетого — своё: мера окна, герой каков он сейчас. Находке мера прежняя, а без меры окна (или героя) отвечает сам Desk."""
        d = self.own()
        self.assertIsNot(self.f, d)
        self.assertEqual((self.core.own, self.f.counted, d.core.own), (True, True, False))
        self.assertIs(d.for_worn('ring', self.key), self.f)                 # на место — одна копия
        self.assertIs(self.f.for_worn('ring', self.key), self.f)
        self.assertIs(d.worn_core(self.key), self.core)
        self.assertIs(d.world_item(self.key, self.worn), self.worn)
        find = self.core.off(self.worn, len(self.worn['mods']) - 1)
        self.assertFalse(d.for_found('ring', self.key, find).core.own)
        bare = self.desk()                      # Desk без меры окна
        self.assertIs(bare.for_worn('ring', self.key), bare)
        self.assertIs(d.for_worn('ring', 'ring/нет'), d)                    # место пусто
        with mock.patch.object(craftdesk.Desk, 'weighs', lambda d: False):  # урон героя не посчитан: судит список слота, как прежде
            self.assertEqual((d.for_worn('ring', self.key), d.worn_core(self.key).own), (d, False))

    def test_a_property_is_worth_what_the_hero_gains(self):
        """Свойство полезно, когда с ним герой по окну сильнее хоть на процент; сильнее — раньше. Какой список у слота, всё равно."""
        self.own(ring=self.ring((BOLT, 6, 32)))
        got = [(g, self.window(g['new'])['total']) for side in 'PS' for _r, g in self.core.side_lines('ring', self.key, self.worn, side) if g.get('new') is not None]
        self.assertGreater(len(got), 20)
        for g, by in got:
            self.assertEqual(g['cls'] == 1, by >= 1, (g['stats'], by))
        best = sorted((x for x in got if x[0]['cls'] == 1), key=lambda x: self.core.order_key(x[0]))
        self.assertEqual([by for _g, by in best], sorted((by for _g, by in best), reverse=True))
        self.assertGreater(best[0][1], 3)

    def test_the_list_of_the_slot_does_not_matter(self):
        """Тот же герой, а план ставит на кольцо одну ману: совет надетому тот же."""
        said_ = []
        for stats in (None, ['mana']):
            stages = self.stages
            if stats:
                self.tearDown()
                self.stages = [dict(stages[0], stats=stats)]
                self.setUp()
            self.own(ring=self.ring((BOLT, 6, 32), ('life', 8, 130)))
            a = self.answer()
            said_.append((a['kind'], said(a.get('answer')), self.rows(a)))
        self.assertEqual(said_[0], said_[1])
        self.assertEqual(said_[0][0], 'next')

    def test_a_line_is_called_by_what_it_carries(self):
        """С огнём на кольце герой переставит руны, и вырастет другое; свойство всё равно зовут огнём, силу — силой."""
        self.own(ring=self.ring((BOLT, 6, 32)))
        for rec, g in self.core.side_lines('ring', self.key, self.worn, 'S'):
            if rec['id'].startswith(('FireResist', 'ColdResist')) and g['cls'] == 1:
                self.assertEqual(g['stats'], [FIRE if rec['id'].startswith('Fire') else COLD], rec['id'])


class StepTest(Case):
    def test_luck_is_called_from_a_fifth(self):
        """Шаг на удачу надетому: каждая строка цели и нижним числом делает героя сильнее на 5% и больше, а шанс — от 20%. Меньше — «Готово», и видно
        почему."""
        self.own(ring=self.ring((BOLT, 6, 32), ('life', 8, 130)))
        a = self.core.answer('ring', self.key, self.worn)
        steps = [s for s in a['steps'] if not s.get('sure')]
        self.assertTrue(steps)
        for s in steps:
            self.assertTrue(s.get('unknown') or s['p'] >= craftdesk.DEAR_FLOOR)
            for rec, _g in s['aim']:
                self.assertGreaterEqual(self.window(self.core.put(self.worn, rec, low=True))['total'], herostats.WON, rec['id'])
        with mock.patch.object(craftdesk, 'DEAR_FLOOR', 1.01):
            self.own(ring=self.ring((BOLT, 6, 32), ('life', 8, 131)))
            a = self.core.answer('ring', self.key, self.worn)
            self.assertEqual((a['kind'], [s for s in a['steps'] if not s.get('sure')]), ('done', []))
            self.assertLess(a['low']['p'], 1.01)
            self.assertRegex(said(self.answer()['why']), r'^свободны 2 префикса и 2 суффикса|^свободны 2 префикса и 1 суффикс|^свободн')
            self.assertIn('мало: заметно усилит с шансом', said(self.answer()['why']))

    def test_what_helps_is_not_taken_off(self):
        """Очернённую строку снимают Сферой отмены, только когда герою она не даёт ничего: место в списке слота тут ни при чём."""
        for line, helps in (((COLD, 6, 33), True), (('ItemFoundRarityIncrease', 3, None), False)):
            self.own(ring=self.ring((BOLT, 6, 32), ('life', 8, 130), dark=[line]))
            i = next(n for n, m in enumerate(self.worn['mods']) if m.get('how') == 'desecrated')
            g = self.core.gives('ring', self.key, self.worn, i)
            self.assertEqual(g['cls'] == 1, helps, line)
            if helps:
                self.assertEqual(self.core._clear_steps('ring', self.key, self.worn, self.worn, True), [])

    def test_the_search_is_the_white_base_of_the_window(self):
        """«Готово», а под ним — белая база места с тем же шансом, с каким окно сравнивает находку, и только от 20%."""
        self.own()
        d, white = self.d, self.d.white_of(self.cat['bases'][next(k for k, b in self.cat['bases'].items() if b['name'] == 'Prismatic Ring')]['name'])
        for p, row in ((0.19, None), (0.2, '20%'), (0.44, '44%'), (1.0, 'наверняка')):
            with mock.patch.object(craftdesk.Desk, 'white_word', lambda *_a, p=p, **_k: (d, white, p)):
                got = d.white_row('ring', self.key)
                self.assertEqual(got and (said(got['label']), said(got['odds'])), row and ('искать', row))
        with mock.patch.object(craftdesk.Desk, 'white_word', lambda *_a, **_k: (None, None, None)):
            self.assertIsNone(d.white_row('ring', self.key))
        # в кампании вещи находят: нет вероятной белой базы — годится «Поиск», когда лучше надетого хоть каждая пятая находка
        found = {'label': 'искать', 'text': 'Находка', 'odds': '80%'}
        for ilvl, p, row in ((30, 0.8, found), (30, 0.19, None), (82, 0.8, None)):
            with mock.patch.object(craftdesk.Desk, 'white_word', lambda *_a, **_k: (d, white, 0.1)), mock.patch.object(d, 'ilvl', ilvl), \
                    mock.patch.object(craftdesk.Desk, 'find_of', lambda *_a, p=p: {'state': 'odds', 'p': p}), \
                    mock.patch.object(craftdesk.Desk, 'seek_row', lambda *_a, **_k: found):
                self.assertEqual(d.white_row('ring', self.key), row, (ilvl, p))
        with mock.patch.object(craftdesk.Desk, 'white_word', lambda *_a, **_k: (d, white, 0.3)), \
                mock.patch.object(craftcore.Core, 'steps', lambda *_a, **_k: []), mock.patch.object(craftdesk.Desk, 'outdone', lambda *_a: False):
            self.own(ring=self.ring((BOLT, 6, 33), ('life', 8, 131)))
            a = self.answer()
            self.assertEqual((a['kind'], self.rows(a)[-1][::2]), ('done', ('искать', '30%')))


    def test_the_page_says_what_the_window_says(self):
        """Окно надетого, строка его места и «Улучшение надетого» зовут один шаг; у шага на удачу, что только добавляет свойство, — «хуже не станет»."""
        d, seen = self.own(ring=self.ring((BOLT, 6, 32), ('life', 8, 130))), set()
        for slot, key in d.keys.items():
            if not (d.worn.get(key) or {}).get('item'):
                continue
            a, row, up = self.answer(slot), d.row_of(slot), d.upgrade_of(slot)
            tool = said((a.get('step') or {}).get('tool')) if a.get('kind') == 'next' else ''
            self.assertEqual((said((row.get('next') or {}).get('tool')), said((up or {}).get('tool'))), (tool, tool), slot)
            seen.add((a.get('step') or {}).get('act'))
            if (a.get('step') or {}).get('act') in ('bone', 'exalt', 'augment'):
                self.assertIn('хуже не станет', said(a['luck']['why']))
                self.assertNotIn(('', 'хуже не станет', ''), self.rows(a))         # один раз: в причине слова
        self.assertTrue({'rune', 'bone'} & seen, seen)

    def test_a_step_of_luck_says_try_and_its_chance(self):
        """Шаг на удачу надетому — «ПОПРОБОВАТЬ N%», как у находки: общий шанс шага и чем вещь может стать лучше; верный шаг — «УЛУЧШИТЬ»."""
        d = self.own(ring=self.ring((BOLT, 6, 32), ('life', 8, 130)))
        step = lambda **k: dict({'act': 'bone', 'sure': False, 'p': 0.334, 'unknown': False}, **k)      # noqa: E731
        luck = lambda s, goal=None: (lambda x: x and (said(x['odds']), said(x['why'])))(d.worn_luck('ring', self.key, s, goal))      # noqa: E731
        self.assertEqual(luck(step(adds=True)), ('33%', 'костью может стать лучше на 5% и больше · хуже не станет'))
        self.assertEqual(luck(step(act='exalt', pTop=0.21)), ('21%', 'Сферой возвышения может стать лучше на 5% и больше'))
        self.assertEqual(luck(step(act='regal', sure=True, p=1.0), step(p=0.4)), ('40%', 'Сферой царей и костью может стать лучше на 5% и больше'))
        self.assertEqual(luck(step(act='alchemy', p=0.35)), ('35%', ''))
        for s in (step(sure=True), step(certain=True, p=1.0), step(unknown=True, p=0.0), step(act='rune', sure=True, p=1.0)):
            self.assertIsNone(d.worn_luck('ring', self.key, s))
        with mock.patch.object(craftdesk.Desk, 'known', lambda d: False):          # урон героя не посчитан: слово прежнее
            self.assertIsNone(self.own().worn_luck('ring', self.key, step()))
        here = lambda **c: {'row': 0, 'slot': 'ring', 'slotName': 'Кольцо', 'craftLine': dict({'kind': 'next', 'step': {'tool': 'кость'}, 'rows': []}, **c)}      # noqa: E731
        word = lambda **c: (lambda a: (a['kind'], a.get('oddsText'), a['why']))(server.App._answer_window(None, {'rows': [here(**c)], 'pick': 0}, here(**c), None))      # noqa: E731
        self.assertEqual(word(luck={'odds': '33%', 'why': 'костью'}), ('try', '33%', 'костью'))
        self.assertEqual(word(), ('improve', None, None))
        self.assertEqual(word(luck={'odds': '33%', 'why': 'костью'}, small='мало'), ('noinvest', None, 'мало'))

    def test_a_base_better_for_sure_replaces(self):
        """Белая вещь другой базы, как есть, герою уже лучше надетого: «на замену» и что искать — ни шага, ни руны в уходящую вещь."""
        d = self.own('body')
        self.assertEqual(self.answer()['kind'], 'next')
        row = {'label': 'искать', 'text': 'Другая база', 'odds': 'наверняка'}
        with mock.patch.object(craftdesk.Desk, 'find_sure', lambda *_a: True), mock.patch.object(craftdesk.Desk, 'seek_row', lambda *_a, **_k: row):
            d._order.clear()
            a = self.answer()
            self.assertEqual((a.get('replace'), said(a['answer']), a['rows']), (True, 'На замену', [row]))
            self.assertIsNone(d.upgrade_of('body'))

    def test_a_trifle_does_not_hide_the_search(self):
        """Шаг, что своего не стоит (мера ответа F2 о ресурсе), не заслоняет белую базу, из которой вероятно выйдет вещь лучше."""
        self.own('body')
        row = {'label': 'искать', 'text': 'База места', 'odds': '44%'}
        done = {'kind': 'done', 'answer': 'Готово', 'why': 'все места заняты', 'rows': [row]}
        rune = next(s for s in self.d.worn_pre(self.key, self.worn))
        for found, kind, small in ((row, 'done', None), (None, 'next', 'мало')):
            with mock.patch.object(craftdesk.Desk, 'white_row', lambda *_a, found=found: found), \
                    mock.patch.object(craftdesk.Desk, 'ask_measure', lambda _d, what, *_a, **_k: 'мало' if what == 'small' else None):
                got = self.d.weighed('body', self.key, self.worn, 'подпись', None, rune, dict(done), None)
                self.assertEqual((got['kind'], got.get('small')), (kind, small))
                # то же, когда мало даёт и шаг самого ядра
                step = {'kind': 'next', 'step': {'uses': ['Exalted Orb'], 'tool': 'Сфера'}, 'rows': []}
                got = self.d.weighed('body', self.key, self.worn, 'подпись', None, None, dict(step), {'step': {'act': 'exalt'}})
                self.assertEqual((got['kind'], got.get('small'), [dict(r, text=said(r['text'])) for r in got['rows']]), ('done', None, [{'label': '', 'text': 'Сфера · мало'}, row]) if found else ('next', 'мало', []))

    def test_a_base_that_starves_the_skills_is_not_called(self):
        """С новой базой умениям, что в ходу, не хватит духа — её не зовут ни «на замену», ни строкой «искать», хоть бы герой с ней и стал живучее."""
        d = self.own('body')
        plain, need = d.white_of(self.worn['base_en']), {'spirit': 50}
        real = d.totals
        with mock.patch.object(d, 'reserve', lambda *_a: need), \
                mock.patch.object(d, 'totals', lambda swap=None: (dict(real(swap)[0], spirit=20 if swap else 60), real(swap)[1])):
            self.assertTrue(d.starves(self.key, plain))
            d._whites.clear()
            self.assertEqual(d.white_word('body', self.key)[2], 0.0)
            self.assertIs(d.outdone('body', self.key), False)
            self.assertIsNone(d.white_row('body', self.key))
            need['spirit'] = 15                                 # умениям хватит и с ней
            self.assertFalse(d.starves(self.key, plain))
        with mock.patch.object(d, 'reserve', lambda *_a: {'spirit': 50}), mock.patch.object(d, 'totals', lambda swap=None: (dict(real(swap)[0], spirit=20), real(swap)[1])):
            self.assertFalse(d.starves(self.key, plain))        # духа не хватает и сейчас, меньше его не станет


class SureTest(Case):
    def test_runes_are_changed_for_a_percent(self):
        """Стоящие руны меняют, когда весь набор даёт герою хоть процент; в пустое гнездо руну зовут и ради меньшего."""
        d = self.own('body')
        steps = d.rune_set()
        self.assertTrue(any(s['part'] for s in steps))
        self.assertGreaterEqual(d.alive(d.runed(steps)) - d.alive(), craftcore.LEAST)
        with mock.patch.object(craftcore, 'LEAST', 9.0):
            other = self.served()
            self.assertFalse([s for s in other.rune_set() if s['part']])

    def test_the_price_of_a_rune_is_what_the_hero_has_now(self):
        """«Цена» у руны вещи — от нынешнего числа героя: его игрок видит в окне персонажа; «Нужды» считают руны подряд."""
        d = self.own('body')
        now, seen = d.totals()[0], 0
        for f in d.rune_fixes(d.rune_set()):
            for sid, was, then in f.get('alone') or ():
                self.assertEqual(was, now.get(sid) or 0)
                self.assertLess(then, was)
                seen += 1
        self.assertGreater(seen, 0)

    def test_a_unique_gets_its_runes(self):
        """Уникальному свойств не делают, а руны в нём — из того же набора героя: окно называет их, как у жёлтого."""
        told = []
        for rarity in ('rare', 'unique'):
            d = self.own('body')
            d.worn[self.key] = dict(d.worn[self.key], item=dict(self.worn, rarity=rarity))
            d.window = dict(d.window, worn=dict(d.window['worn'], **{self.key: d.worn[self.key]}))
            a = self.answer()
            told.append((a['kind'], said(a['answer']), [(x['id'], x['delta']) for x in a['gain']]))
            self.assertEqual(d.upgrade_of('body')['tool'] is not None, True)
        self.assertEqual(told[0], told[1])
        self.assertRegex(told[0][1], '^Дальше: Большая руна ')

    def test_quality_is_a_step_when_it_shows(self):
        """Качество надетому зовут, когда с полными 20% герой сильнее хоть на процент; полное — не зовут."""
        self.own('body', body=self.piece('body', (FIRE, 8, 44), (COLD, 8, 45), ('life', 13, 250), evasion=2400))
        with mock.patch.object(craftdesk.Desk, 'worn_pre', lambda *_a: []):
            s = self.d.quality_step('body', self.key, self.worn)
            self.assertEqual((s['act'], s['uses'], s['sure']), ('quality', ["Armourer's Scrap"], True))
            self.assertRegex(said(s['label']), r'уклонение [\d ]+ → [\d ]+')
            self.assertEqual(said(s['note']), 'качество 0 → 20%')
            self.assertGreaterEqual(self.window(invest.with_quality(self.cat, self.worn))['total'], 1)
            full = invest.with_quality(self.cat, self.worn)
            self.assertIsNone(self.d.quality_step('body', self.key, full))
            self.assertIsNone(self.d.quality_step('body', self.key, dict(self.worn, corrupted=True)))
            ring = self.d.keys['ring']
            self.assertIsNone(self.d.quality_step('ring', ring, self.d.worn[ring]['item']))

    def test_a_small_quality_is_the_last_step_on_the_maps(self):
        """На картах качество зовут и ради малого числа, когда больше делать нечего (слова автора 31.12.2026); в кампании — нет."""
        self.own('body', body=self.piece('body', (FIRE, 8, 44), (COLD, 8, 45), ('life', 13, 250), evasion=60))
        with mock.patch.object(craftdesk.Desk, 'worn_pre', lambda *_a: []):
            s = self.d.quality_step('body', self.key, self.worn)
            self.assertEqual((s['act'], s['uses']), ('quality', ["Armourer's Scrap"]))
            self.assertRegex(said(s['label']), r'уклонение [\d ]+ → [\d ]+')
            with mock.patch.object(craftdesk.craftplan, 'MAPS_FROM', 99):
                self.assertIsNone(self.d.quality_step('body', self.key, self.worn))


if __name__ == '__main__':
    unittest.main()
