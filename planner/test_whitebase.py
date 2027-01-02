# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Какую белую базу места крафтить — одна функция на окно и страницы (Desk.white_word): «искать» надетого, «проще взять белую базу», «белая база под
крафт» и «Нужды» зовут одну базу с одним числом; базу, что сама не падает, зовут, только когда её можно выковать, — и говорят из чего. Здесь же —
имя строки, что даёт сразу несколько статов, и одна строка об одной помехе.
Запуск: python -X utf8 -m unittest planner.test_whitebase"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import i18n  # noqa: E402
import server  # noqa: E402
from test_craftrunes import BOLT, COLD, FIRE  # noqa: E402
from test_craftworn import Case, said  # noqa: E402

PEARL, PARTS = 'Pearlescent Amulet', ('Jade Amulet', 'Amber Amulet', 'Lapis Amulet')


class WhiteCase(Case):
    def total(self, white):
        """Итог героя с голой базой против надетого."""
        d = self.d.for_white(self.slot, self.key, white)
        return d.core.cmp(self.slot, self.key, white, self.worn, seen=d.gauge)['whole']['raw'][2]

    def names(self, d=None):
        return [b['name'] for b, _w in (d or self.d).white_bases(self.slot, self.key)]

    def chances(self, **by):
        """Шансы белых баз места — заданные: {название базы: шанс}; прочих — 0. Какие базы считали — в self.asked."""
        self.asked = []

        def odds(d, slot, key, white, sure=False):
            q = by.get(white['base_en'], 0.0)
            self.asked.append((white['base_en'], sure))
            return d.for_white(slot, key, white), None if sure and q < 1 else q
        return mock.patch.object(craftdesk.Desk, 'white_odds', odds)


class OrderTest(WhiteCase):
    def test_the_order_is_the_total_of_the_bare_base(self):
        """Базы места — по итогу героя с голой базой, не больше трёх; ни одна из прочих, что падают, не лучше их. Одинаковые для героя — одна."""
        for slot in ('amulet', 'ring', 'belt'):
            d = self.own(slot)
            got = d.white_bases(slot, self.key)
            self.assertEqual(len(got), craftdesk.WHITE_TOP if slot != 'belt' else len(got), slot)
            mine = [self.total(w) for _b, w in got]
            self.assertEqual(mine, sorted(mine, reverse=True), slot)
            sb = d.slot_base(slot)
            falls = d.drops_at(sb['bases'], d.ilvl)
            rest = [self.total(d.find_white(b, self.worn)) for b in falls if b['name'] not in self.names()]
            if len(got) == craftdesk.WHITE_TOP:
                self.assertLessEqual(max(rest), mine[-1] + 1e-9, slot)
            else:                                       # меньше трёх — только потому, что прочие для героя те же
                self.assertTrue(all(any(abs(x - y) < 1e-9 for y in mine) for x in rest), slot)

    def test_a_base_named_by_the_plan_or_the_defence_is_the_only_one(self):
        d = self.own('body')
        self.assertTrue(d.slot_base('body')['fact'])
        self.assertEqual(self.names(), [d.slot_base('body')['base']['name']])

    def test_a_base_to_forge_needs_its_parts_and_the_bench(self):
        """«Амулет с перламутром» сам не падает. Его зовут, когда падают все три, из чего его куют, верстак уже есть и дорос сам амулет."""
        d = self.own('amulet')
        falls = d.drops_at(d.slot_base('amulet')['bases'], d.ilvl)
        self.assertNotIn(PEARL, [b['name'] for b in falls])
        self.assertEqual([b['name'] for b in d.forged(falls)], [PEARL])
        self.assertIn(PEARL, self.names())
        for part in PARTS:
            self.assertEqual(d.forged([b for b in falls if b['name'] != part]), [], part)
        low = max(d.rule['bench']['zone'], d.game.base(PEARL).get('level') or 1)
        for ilvl, want in ((low - 1, []), (low, [PEARL])):
            with mock.patch.object(d, 'ilvl', ilvl):
                self.assertEqual([b['name'] for b in d.forged(falls)], want, ilvl)
        with mock.patch.dict(d.rule['bench'], recipes={}):      # данные прежней версии: рецептов нет
            self.assertEqual(d.forged(falls), [])

    def test_what_the_hero_cannot_wear_is_not_called(self):
        """База, до которой герой не дорос или на которую не хватит характеристик, уступает следующей; годных нет — остаётся лучшая."""
        d = self.own('amulet')
        first = self.names()[0]
        real = craftdesk.Desk.wears
        for bad, want in (({first}, lambda now: first not in now and len(now) == craftdesk.WHITE_TOP), (None, lambda now: now == [first])):
            d._white_lists.clear()
            craftdesk._BEST.clear()
            with mock.patch.object(craftdesk.Desk, 'wears', lambda d_, key, base, white: base['name'] not in bad and real(d_, key, base, white) if bad else False):
                self.assertTrue(want(self.names()), bad)
        base = d.game.base(first)
        white = d.find_white(base, self.worn)
        self.assertTrue(d.wears(self.key, base, white))
        self.assertFalse(d.wears(self.key, dict(base, req={'level': d.level + 1}), white))
        self.assertFalse(d.wears(self.key, dict(base, req={'int': 900}), white))
        with mock.patch.object(d, 'asked', lambda _key, _item, _req: {'int': 900}):     # столько просит и надетое: счёту характеристик верить нельзя
            self.assertTrue(d.wears(self.key, base, white))

    def test_what_breaks_a_skill_comes_after(self):
        """База, с которой у героя перестанет работать умение (амулет давал ему интеллект), — после тех, с которыми работает всё: среди трёх, кого судят
        шансом, такая есть всегда."""
        d = self.own('amulet')
        was = self.names()
        first, last = was[0], next(b['name'] for b in d.drops_at(d.slot_base('amulet')['bases'], d.ilvl) if b['name'] not in was)
        d._white_lists.clear()
        craftdesk._BEST.clear()
        with mock.patch.object(d, 'halts', lambda _slot, _key, white: None if white['base_en'] == last else {'level': None, 'lacks': [], 'stops': ['перестанет работать']}):
            got = self.names()
        self.assertEqual((got[:2], len(got)), ([last, first], craftdesk.WHITE_TOP))

    def test_no_total_of_the_hero_no_order(self):
        """Героя не посчитать — порядка нет: надетая база, если её можно найти или выковать, иначе база слота."""
        d = self.own('ring')
        with mock.patch.object(craftdesk.Desk, 'weighs', lambda _d: False):
            d._white_lists.clear()
            craftdesk._BEST.clear()
            self.assertEqual(self.names(), [self.worn['base_en']])
            d._white_lists.clear()
            craftdesk._BEST.clear()
            other = d.slot_base('ring')['base']['name']
            self.assertNotEqual(other, self.worn['base_en'])
            real = d.searchable
            with mock.patch.object(d, 'searchable', lambda bases: [b for b in real(bases) if b['name'] != self.worn['base_en']]):
                self.assertEqual(self.names(), [other])


class ChoiceTest(WhiteCase):
    def test_the_greater_chance_wins(self):
        """Из трёх — та, у которой шанс больше; поровну — первая по голой базе; лучше наверняка — дальше не считают."""
        d = self.own('ring')
        a, b, c = self.names()
        for by, want, asked in (({a: 0.3, b: 0.2, c: 0.1}, a, 3), ({a: 0.2, b: 0.3, c: 0.25}, b, 3), ({a: 0.2, b: 0.2, c: 0.2}, a, 3), ({a: 0.1, b: 1.0, c: 0.9}, b, 2)):
            craftdesk._BEST.clear()
            d._whites.clear()
            with self.chances(**by):
                _d, white, q = d.white_word('ring', self.key)
                self.assertEqual((white['base_en'], q, len(self.asked)), (want, by[want], asked), by)
                self.assertEqual(d.white_word('ring', self.key)[1:], (white, q))        # второй раз не считают
                self.assertEqual((len(self.asked), d.white_base('ring', self.key)['name'], d.core.slot_white('ring', self.key)['base_en']), (asked, want, want))

    def test_sure_or_not_costs_no_chance(self):
        """«Наверняка ли» — не счёт шансов: ни у одной не наверняка — None, и выбор ещё впереди."""
        d = self.own('ring')
        a, b, c = self.names()
        with self.chances(**{a: 0.2, b: 0.3}):
            self.assertEqual(d.white_word('ring', self.key, sure=True)[1:], (d.white_bases('ring', self.key)[0][1], None))
            self.assertEqual(self.asked, [(x, True) for x in (a, b, c)])
            self.assertFalse(d.chosen('ring', self.key))
            self.assertEqual(d.white_word('ring', self.key)[1]['base_en'], b)
            self.assertEqual((d.white_word('ring', self.key, sure=True)[2], d.chosen('ring', self.key)), (0.3, True))

    def test_under_a_press_only_the_first_is_counted(self):
        """Окно и страница (brisk) трёх баз не ждут: шанс первой, а посчитал прогрев — его выбор, без счёта."""
        slow = self.own('ring')
        a, b, _c = self.names()
        fast = self.served()
        fast.brisk = True
        self.assertEqual(fast.memo_sig(), slow.memo_sig())
        with self.chances(**{a: 0.2, b: 0.3}):
            self.assertEqual((fast.white_word('ring', self.key)[1]['base_en'], fast.white_word('ring', self.key)[2]), (a, 0.2))
            self.assertEqual((self.asked, fast.chosen('ring', self.key), fast.white_known('ring', self.key)), ([(a, False)], False, False))
            slow.white_word('ring', self.key)
            self.asked.clear()
            self.assertEqual((fast.white_word('ring', self.key)[1]['base_en'], fast.white_word('ring', self.key)[2]), (b, 0.3))
            self.assertEqual((self.asked, fast.white_known('ring', self.key), fast.white_base('ring', self.key)['name']), ([], True, b))


class OneNumberTest(WhiteCase):
    def told(self, d):
        """Что о белой базе места говорят окно надетого, страница и находка: [(база, шанс)]."""
        row, line = d.white_row(self.slot, self.key), d.craft_line(self.slot)
        f = d.for_found(self.slot, self.key, dict(self.worn, name='Находка', ilvl=self.worn['ilvl'] - 1))
        easy = said(f.easier({'got': {}}, self.slot, self.key)['why'])
        return [(said(row['text']), said(row['odds'])) if row else None, (said(line['base']), said(line['odds'])) if line else None, easy]

    def test_the_window_the_page_and_the_find_agree(self):
        """Кольцо, пояс и амулет: одна база, одно число — настоящим счётом; «Нужды» зовут её же."""
        n = 0
        for slot in ('ring', 'belt', 'amulet'):
            d = self.own(slot)
            window, page, easy = self.told(d)
            self.assertEqual(window, page, slot)
            self.assertEqual(d.new_base(slot, self.key, self.worn)['base']['name'], d.white_base(slot, self.key)['name'], slot)
            if window:
                n += 1
                self.assertEqual(easy, 'проще взять белую базу: %s, %s' % window, slot)
        self.assertGreater(n, 0)

    def test_below_a_fifth_it_is_the_whole_craft(self):
        """Синими сферами меньше 20% — число всем крафтом, как скажет окно о ней самой; и он мал — строки нет; ещё считается — тоже, но её досчитают."""
        d = self.own('ring')
        a = self.names()[0]
        for h, row, easy in (({'kind': 'try', 'p': 0.23}, '23%', ', 23%'), ({'kind': 'sell', 'p': None}, None, ''), ({'kind': 'sell', 'p': None, 'wait': True}, None, '')):
            d.seek_due.clear()
            with self.chances(**{a: 0.12}), mock.patch.object(craftdesk.Desk, 'hold_word', lambda *_a, h=h, **_k: h):
                got = d.white_row('ring', self.key)
                self.assertEqual(got and said(got['odds']), row, h)
                name = said(d.white_name(d.white_word('ring', self.key)[1], 'ring'))
                self.assertEqual(said(d.easier({'got': {}}, 'ring', self.key)['why']), 'проще взять белую базу: %s%s' % (name, easy))
                self.assertEqual(list(d.seek_due), [('ring', self.key)] if h.get('wait') else [])

    def test_the_way_to_a_forged_base_is_told_beside_it(self):
        """Тихая строка «перековать: …» — под «искать», в строке страницы и в причине находки; у базы, что падает, её нет."""
        d = self.own('amulet')
        want = 'перековать: ' + ', '.join(said(d.game.name(x)) for x in PARTS)
        other = next(x for x in self.names() if x != PEARL)
        for name, how in ((PEARL, want), (other, None)):
            craftdesk._BEST.clear()
            for memo in (d._whites, d._craft_gates, d._craft_words):
                memo.clear()
            with self.chances(**{name: 0.4}), mock.patch.object(craftdesk.Desk, 'hold_word', lambda *_a, **_k: {'kind': 'try', 'p': 0.4, 'path': {'first': None}}), \
                    mock.patch.object(craftdesk.Desk, 'hold_step', lambda *_a: {'tools': []}):
                row, line, easy = d.white_row('amulet', self.key), d.craft_line('amulet'), d.easier({'got': {}}, 'amulet', self.key)
                self.assertEqual([said(x.get('how')) if x.get('how') else None for x in (row, line, easy)], [how] * 3, name)
                self.assertEqual(said(line['base']), said(row['text']))

    def test_the_answer_of_the_find_carries_the_way(self):
        """Окно находки и «Верстак» получают ту же тихую строку; у ответа без неё поля нет."""
        for how in ({'how': 'перековать: а, б, в'}, {}):
            row = {'row': 'amulet', 'slot': 'amulet', 'key': 'amulet/', 'verdict': 'same', 'answer': dict({'kind': 'sell', 'why': 'проще взять белую базу: г'}, **how)}
            got = server.App._answer_window(None, {'rows': [row], 'pick': 'amulet'}, None, None)
            self.assertEqual({k: x for k, x in got.items() if k == 'how'}, how)
            self.assertEqual({k: x for k, x in server.App._found_of(dict(row['answer'], how='другого места'), got).items() if k == 'how'}, how)
        with open(os.path.join(HERE, 'static', 'index.html'), encoding='utf-8') as f:
            page = f.read()
        self.assertIn('a.how ? `<br>${esc(a.how)}`', page)
        self.assertIn('[c.how, c.later].map(', page)

    def test_bases_of_one_name_are_told_apart(self):
        """Одним именем игра зовёт и разные базы: рядом с названием — чем эта отличается от прочих, что падают в этот слот."""
        d = self.own('ring')
        base = d.white_base('ring', self.key)
        white, twin, name = d.white_of(base), dict(base, id='другая'), said(d.game.base_name(base))
        self.assertEqual(said(d.white_name(white, 'ring')), name)
        with mock.patch.object(d, 'twin_words', lambda same, rest: ('own', 'чем отличается') if (same, rest) == ([base], [twin]) else None):
            for twins, want in ((([base], [twin]), name + ', чем отличается'), (([base, twin], []), name)):         # с нею герою то же — и говорить не о чем
                d._white_names[('ring', craftdesk.basepick.key(d.cat, base))] = twins
                self.assertEqual(said(d.white_name(white, 'ring')), want)

    def test_easier_needs_no_path_that_cannot_win(self):
        """Белая база уже проще: полный крафт находки считают только до её шанса в полтора раза выше, а рядом с верной базой — не считают вовсе."""
        d = self.own('ring')
        a = self.names()[0]
        find = dict(self.worn, name='Находка', ilvl=self.worn['ilvl'] - 1)
        asked = []
        for q, over in ((0.3, 0.445), (1.0, None)):
            asked.clear()
            craftdesk._BEST.clear()
            d._whites.clear()
            f = d.for_found('ring', self.key, find)
            f._gates.clear()
            with self.chances(**{a: q}), mock.patch.object(craftdesk.Desk, 'path_gate', lambda *_a: self.worn), \
                    mock.patch.object(craftpath, 'known', lambda *_a: None), mock.patch.object(craftpath, 'low', lambda *x: asked.append(x[-1]) or True):
                self.assertIsNone(f.path_rung('ring', self.key, find, {'kind': 'sell', 'easy': True, 'got': {}}))
            self.assertEqual([round(x, 4) for x in asked], [] if over is None else [over])


class SeekTest(WhiteCase):
    """Окно надетого отвечает сразу, строка «искать» приходит, когда её посчитали."""

    def setUp(self):
        """Надетому делать нечего: шагов у него нет, и верной замены — тоже."""
        super().setUp()
        self.enterContext(mock.patch.object(craftcore.Core, 'steps', lambda *_a, **_k: []))
        self.enterContext(mock.patch.object(craftdesk.Desk, 'outdone', lambda *_a: False))
        self.enterContext(mock.patch.object(craftdesk.Desk, 'catalyst_for', lambda *_a: None))       # у кольца есть и своя строка «искать»: катализатор
        self.own('ring', ring=self.ring((BOLT, 6, 33), ('life', 8, 131)))
        self.app._path_thread = 'нет'
        with self.app.cond:
            self.app.copied = dict(self.worn, at=1.0)
            self.app.copy_until = 1e12

    def ask(self):
        with self.app.cond:
            return self.app.view('ru')['copy']

    def lines(self, cp):
        return [(said(x.get('label')), said(x.get('text')), said(x.get('odds'))) for x in cp['answer'].get('lines') or ()]

    def test_the_line_comes_after_the_answer(self):
        """Под нажатием — слово без строки и пометка, что она ещё считается; задание — потоку пути; посчитано — строка в окне, пометки нет."""
        app, a = self.app, self.names()[0]
        with self.chances(**{a: 0.4}):
            cp = self.ask()
            self.assertEqual((cp['answer']['mode'], cp['answer'].get('counting'), self.asked), ('worn', True, []))
            self.assertNotIn('искать', [x[0] for x in self.lines(cp)])
            jobs = list(app._path_jobs.values())
            self.assertEqual([(j['slot'], j['key'], j.get('seek'), j['at']) for j in jobs], [('ring', self.key, True, 1.0)])
            app._path_jobs.clear()
            app._path_run(jobs[0])
            cp = self.ask()
            self.assertIsNone(cp['answer'].get('counting'))
            self.assertEqual(self.lines(cp)[-1], ('искать', said(self.d.game.base_name(self.d.game.base(a))), '40%'))
            self.assertEqual(list(app._path_jobs), [])

    def test_the_way_to_forge_is_a_quiet_line_below(self):
        """Базу, что куётся, окно называет строкой «искать», а под нею — тихо — из чего."""
        row = {'label': craftdesk.tr('искать'), 'text': 'Амулет', 'odds': '40%', 'how': 'перековать: а, б, в'}
        with mock.patch.object(craftdesk.Desk, 'white_row', lambda *_a: dict(row)):
            lines = self.ask()['answer']['lines']
        self.assertEqual([(said(x['label']), x['text'], x.get('odds'), x.get('mut'), 'how' in x) for x in lines[-2:]],
                         [('искать', 'Амулет', '40%', None, False), ('', 'перековать: а, б, в', None, True, False)])

    def test_a_failed_count_is_not_asked_again(self):
        """Счёт упал — окно остаётся без строки и больше её не просит."""
        app = self.app
        self.ask()
        job = next(iter(app._path_jobs.values()))
        app._path_jobs.clear()
        with mock.patch.object(craftdesk.Desk, 'white_odds', mock.Mock(side_effect=ValueError('сбой'))), mock.patch.object(i18n, 'say') as say:
            app._path_run(job)
        self.assertIn('ValueError', ' '.join(str(x) for x in say.call_args_list[0][0]))
        cp = self.ask()
        self.assertEqual((cp['answer'].get('counting'), list(app._path_jobs)), (None, []))


class NameTest(WhiteCase):
    def rec(self, line):
        d = self.own('ring')
        page = d.core.parts(self.worn)[1]
        return d, page, sorted((m for m in page['normal'] if [x[0] for x in m['st']] == [line]), key=lambda m: m['st'][0][1])

    def test_a_line_of_all_elements_keeps_its_name(self):
        """Герою из «всем стихиям» полезен один огонь — строку всё равно зовут её именем, и рядом с огнём тоже: у каждой своё число."""
        d, _page, alls = self.rec('base_resist_all_elements_%')
        fires = self.rec('base_fire_damage_resistance_%')[2]
        lines = [(m, {'stats': [FIRE], 'cls': 1}) for m in fires[-2:] + alls[-2:]]
        low = lambda m: '%d%%' % m['st'][0][1]     # noqa: E731
        name, all_ = said(d.goal_name(FIRE)), 'сопротивление всем стихиям'
        self.assertEqual(name, 'сопротивление огню')
        names, lows, src = d.kind_entries([(alls[-1], [FIRE])], lines[2:])
        self.assertEqual(([said(x) for x in names], lows, src), ([all_], [low(alls[-2])], [{0}]))
        names, lows, src = d.kind_entries([(fires[-1], [FIRE]), (alls[-1], [FIRE])], lines)
        self.assertEqual(([said(x) for x in names], lows, src), ([name, all_], [low(fires[-2]), low(alls[-2])], [{0}, {1}]))
        names, _lows, src = d.kind_entries([(alls[-1], [FIRE, COLD, BOLT]), (fires[-1], [FIRE])], lines)
        self.assertEqual(([said(x) for x in names], src), ([all_, name], [{0}, {1}]))

    def test_it_has_a_name_in_every_language(self):
        d, _page, alls = self.rec('base_resist_all_elements_%')
        for lang in ('ru', 'en', 'de', 'es', 'fr', 'pt', 'tr', 'ja', 'ko', 'th'):
            x = self.served(lang)
            got = str(i18n.render(x.wide_name(alls[-1]), lang))
            self.assertNotIn(got, [str(i18n.render(x.goal_name(s), lang)) for s in (FIRE, COLD, BOLT)], lang)
            self.assertNotRegex(got, r'\d|\bN\b|#', lang)

    def test_a_line_of_one_stat_is_called_by_the_stat(self):
        d, page, fires = self.rec('base_fire_damage_resistance_%')
        self.assertIsNone(d.wide_name(fires[0]))
        self.assertIsNone(d.wide_name(None))
        self.assertTrue(all(d.wide_name(m) is None for m in page['normal'] if len(m['st']) > 1))
        # своего имени у «+N ко всем характеристикам» программа не выведет — имена этих статов вместе
        every = next(m for m in d.core.parts(self.d.worn[self.d.keys['amulet']]['item'])[1]['normal'] if [x[0] for x in m['st']] == ['additional_all_attributes'])
        self.assertEqual(said(d.wide_name(every)), 'силу, ловкость и интеллект')


class OnceTest(WhiteCase):
    STOPS = {'level': None, 'lacks': ['12 интеллекта'], 'stops': ['перестанет работать «Подношение боли»']}

    def word(self, told, kind, better=True, h=None):
        """Причина находки, о которой окно говорит словом kind: сама она героя усиливает (better), а умение с нею встанет."""
        d = self.own('ring')
        find = dict(self.worn, name='Находка', ilvl=self.worn['ilvl'] - 1)
        f = d.for_found('ring', self.key, find)
        whole = {'total': 2 if better else -1, 'life': 2 if better else -1, 'dealt': 0, 'whole': 2 if better else -1, 'pure': True, 'own': False, 'split': False}
        res = {'verdict': 'better' if better else 'same', 'whole': whole, 'lines': []}
        word = dict({'kind': kind, 'got': {}, 'why': 'костью может стать лучше' if kind == 'try' else None, 'p': 0.4 if kind == 'try' else None}, **(h or {}))
        with mock.patch.object(f, 'fair', lambda *_a, **_k: word), mock.patch.object(f, 'ripe', lambda *_a: None), mock.patch.object(f, 'path_rung', lambda *_a: None), \
                mock.patch.object(f, 'awaits', lambda *_a: None), mock.patch.object(f, 'beside_worn', lambda *_a: res):
            return said(f.hold_word('ring', self.key, find, word, lacking=self.STOPS, told=told)['why'])

    def test_the_reason_ends_with_the_number(self):
        """О том, что перестанет работать, окно говорит янтарной строкой: причина её не повторяет. У «ПОПРОБОВАТЬ» такой строки нет — причина прежняя."""
        stop = ', но перестанет работать «Подношение боли»'
        self.assertEqual([self.word(told, 'sell') for told in (False, True)], ['почти так же: +2%' + stop, 'почти так же: +2%'])
        self.assertEqual([self.word(told, 'try') for told in (False, True)], ['сейчас почти так же: +2%' + stop + ' · костью может стать лучше'] * 2)
        self.assertEqual([self.word(told, 'try', better=False) for told in (False, True)], ['сейчас почти так же: −1% · костью может стать лучше' + stop] * 2)

    def test_the_worn_is_not_asked_about_itself(self):
        """План зовёт базу по имени, а надето синее: верный шаг надетого выбирают сравнениями с ним же без строки — и счёт не спрашивает о шаге снова
        (окно не отвечало вовсе: RecursionError)."""
        from test_craftdesk import item_text, mod_text
        text = item_text('Кольца', 'Волшебный', 'Кольцо с рубином', '', ilvl=70, mods=[mod_text(self.cat, 'IncreasedLife8', 130)])
        d = self.own('ring', ring=text)
        self.assertEqual(self.worn['rarity'], 'magic')
        find = d.find_white(d.game.base('Topaz Ring'), self.worn)
        f = d.for_found('ring', self.key, find, {'now': 'Кольцо с топазом', 'new': 'Кольцо с рубином', 'delta': -1})
        self.assertIsNotNone(f.gauge['base'])
        self.assertIn(f.plain_word('ring', self.key, find, light=True)['kind'], ('sell', 'try', 'keep'))


if __name__ == '__main__':
    unittest.main()
