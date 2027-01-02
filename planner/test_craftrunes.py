# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Руны сопротивлений и железа на странице «Крафт» стоят, как их ставит окно F2 (runeset), — там, где выживаемость героя от них выше:
«Нужды» называют те же руны и то, что останется после них. Герой — в уклонении, на текущих данных игры.
Запуск: python -X utf8 -m unittest planner.test_craftrunes"""
import copy
import itertools
import math
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import craftdesk  # noqa: E402
import i18n  # noqa: E402
import runeset  # noqa: E402
import test_craftdesk as tc  # noqa: E402
from test_craftdesk import PAIR, item_text, mod_text  # noqa: E402

FIRE, COLD, BOLT, CHAOS, IRON = 'res_fire', 'res_cold', 'res_lightning', 'res_chaos', runeset.IRON
LINE = {FIRE: '+%d%% к сопротивлению огню', COLD: '+%d%% к сопротивлению холоду', BOLT: '+%d%% к сопротивлению молнии',
        IRON: '%d%% повышение брони, уклонения и энергетического щита', 'str': '+%d к силе', CHAOS: '+%d%% к сопротивлению хаосу'}
MODS = {FIRE: 'FireResist', COLD: 'ColdResist', BOLT: 'LightningResist', CHAOS: 'ChaosResist', 'life': 'IncreasedLife'}


class Case(tc.NewDeskCase):
    """Герой 81 уровня на картах 82-го: плащ, перчатки, сапоги и шлем на уклонение, пояс, амулет и кольцо."""
    log_text = tc.LOG.replace('Generating level 72 area', 'Generating level 82 area').replace('достигает 70 уровня', 'достигает 81 уровня')
    plan_tree = {'phases': [{'id': 'maps', 'name': 'Карты', 'nodes': []}]}
    stages = [{'id': 'maps', 'name': 'Карты', 'kind': 'dex_armour', 'tree': 'maps', 'stats': ['life', 'evasion', FIRE, COLD, BOLT, CHAOS]}]
    slots = [dict(s, gear=s['gear'].replace('int_armour', 'dex_armour')) for s in tc.SLOTS]
    goals = []
    PIECES = {'body': ('Нательные доспехи', 'Smuggler Coat'), 'gloves': ('Перчатки', 'Spiked Bracers'), 'boots': ('Сапоги', 'Lizardscale Boots'),
              'helmet': ('Шлемы', 'Hunter Hood'), 'ring': ('Кольца', 'Ruby Ring'), 'amulet': ('Амулеты', 'Bloodstone Amulet'), 'belt': ('Пояса', 'Rawhide Belt')}

    def piece(self, slot, *mods, evasion=None, runes=(), sockets=0):
        """Предмет слота slot: mods — [(стат, ступень, число)], runes — [(вид, сколько даёт)]; одинаковые руны игра пишет одной строкой."""
        cls, en = self.PIECES[slot]
        sums = {}
        for kind, n in runes:
            sums[kind] = sums.get(kind, 0) + n
        extra = [['Гнезда:' + ' S' * sockets]] * bool(sockets) + [[LINE[k] % n + ' (rune)' for k, n in sums.items()]] * bool(sums)
        return item_text(cls, 'Редкий', 'Проба', self.cat['lang']['ru']['bases'][en], ilvl=70, extra=extra,
                         props=['Уклонение: %d' % round(evasion * (1 + sums.get(IRON, 0) / 100.0))] if evasion else (),
                         mods=[mod_text(self.cat, MODS[sid] + str(tier), n) for sid, tier, n in mods])

    def dress(self, **pieces):
        for slot, text in pieces.items():
            self.wear(text, slot)
        return self.served()

    def suit(self, **other):
        """Надетое героя: огонь 75, холод 50, молния 37 — и три руны железа (случай автора 30.12: страница велела три руны молнии)."""
        p = self.piece
        return dict({'body': p('body', (FIRE, 8, 44), (COLD, 6, 33), ('life', 13, 250), evasion=700, runes=[(IRON, 18)] * 2, sockets=2),
                     'boots': p('boots', (BOLT, 7, 38), ('life', 9, 150), evasion=300, runes=[(IRON, 18)], sockets=1),
                     'helmet': p('helmet', (FIRE, 7, 39), (COLD, 7, 40), ('life', 12, 215), evasion=300),
                     'gloves': p('gloves', (BOLT, 7, 37), (COLD, 7, 37), ('life', 9, 150), evasion=280),
                     'ring': p('ring', (FIRE, 6, 32), (BOLT, 4, 22), ('life', 8, 130)),
                     'amulet': p('amulet', ('life', 10, 170), (CHAOS, 5, 22)),
                     'belt': p('belt', (FIRE, 4, 20), ('life', 12, 215))}, **other)

    def rows(self, d):
        return {r['id']: r for r in d.needs()}

    def lacks(self, d):
        return {r['id']: r['lack'] for r in d.needs() if r['state'] == 'open'}

    @staticmethod
    def said(row):
        return [(f['what'], PAIR.sub('', str(f['tool'])), str(f['where']), f['lo'], str(f['price']) if f.get('price') else None) for f in row['fixes']]

    @staticmethod
    def gain(d, world):
        """На сколько процентов живучее герой, чьи вещи сменились на world."""
        return (math.exp(d.alive(world) - d.alive()) - 1) * 100

    def best(self, d):
        """Полный перебор: лучшая выживаемость, если в каждое свободное гнездо надетого вставить любую из старших рун — или не менять."""
        ways, places = [], []
        for key, item in d.items():
            for part in d._rune_parts(item) if runeset.takes(self.cat, item) else ():
                if runeset._kind(self.cat, item, part) is not None:
                    places.append((key, item, part))
        for kinds in itertools.product((None, *runeset.KINDS), repeat=len(places)):
            steps = [{'key': key, 'part': part, 'kind': kind, 'tool': d.rune_for(kind, item)[0], 'orb': None, 'same': False}
                     for (key, item, part), kind in zip(places, kinds) if kind]
            ways.append(self.gain(d, d.runed(steps)))
        return max(ways)


class AuthorTest(Case):
    """Огонь 75, холод 50, молния 37, три руны железа. Прежняя раздача закрывала молнию целиком: три руны шторма, 91% при пределе 75%,
    холод оставался 50%."""

    def test_two_bolts_and_a_cold(self):
        """Две руны шторма и руна ледника: 75 / 68 / 73. Цена каждой — уклонение, по очереди."""
        d = self.dress(**self.suit())
        rows = self.rows(d)
        self.assertEqual([rows[x]['total'] for x in (FIRE, COLD, BOLT)], [75, 50, 37])
        self.assertEqual(self.said(rows[BOLT]), [('swap', 'Большая руна шторма', 'Нательный доспех', 18, 'уклонение 1893 → 1767'),
                                                 ('swap', 'Большая руна шторма', 'Нательный доспех', 18, 'уклонение 1767 → 1641')])
        self.assertEqual(self.said(rows[COLD]), [('swap', 'Большая руна ледника', 'Сапоги', 18, 'уклонение 1641 → 1587')])
        self.assertEqual((rows[BOLT]['after'], rows[COLD]['after']), ({'lo': 73, 'hi': 73}, {'lo': 68, 'hi': 68}))
        # и «Улучшение надетого» зовёт те же руны с ценой: у шага самой вещи — от того, что у героя сейчас
        with mock.patch.object(d, 'worn_order', lambda _slot, key, item: (d.worn_pre(key, item)[0], None)):
            said = [str(d.upgrade_of(s)['price']) for s in ('body', 'boots')]
        self.assertEqual(said, ['уклонение 1893 → 1641', 'уклонение 1893 → 1839'])
        self.assertEqual(rows[FIRE]['state'], 'closed')

    def weak(self, belt=20, **other):
        """Огонь 63, холод 54, молния 37; в шлеме — «Руна пустыни» (14%), а падает уже «Большая» (18%)."""
        p = self.piece
        return self.dress(**self.suit(**dict({
            'body': p('body', (FIRE, 5, 25), (COLD, 6, 33), ('life', 13, 250), evasion=700, runes=[(IRON, 18)] * 2, sockets=2),
            'helmet': p('helmet', (FIRE, 5, 36), (COLD, 5, 44), ('life', 12, 215), evasion=300, runes=[(FIRE, 14)], sockets=1),
            'ring': p('ring', (FIRE, 6, 28), (BOLT, 4, 22), ('life', 8, 130)), 'belt': p('belt', (FIRE, 4, belt), ('life', 12, 215))}, **other)))

    def test_a_weak_rune_is_not_kept(self):
        """Слабую руну меняют на сильную того же вида даром: шапке автора (31.12.2026) вместо «Большой руны пустыни» говорили «Готово», потому что
        огонь закрывала руна доспеха."""
        d = self.weak()
        self.assertEqual([d.totals()[0][x] for x in (FIRE, COLD, BOLT)], [63, 54, 37])
        self.assertIn(('helmet/', FIRE, True), [(s['key'], s['kind'], s['same']) for s in d.rune_set()])
        item = d.worn['helmet/']['item']
        a = d.answer('helmet', 'helmet/', item, 'worn')
        self.assertIn('Большая руна пустыни', PAIR.sub('', str(a['step']['tool']) + ' '.join(str(r['text']) for r in a['rows'])))
        self.assertIsNone(d.needless('helmet/', item))

    def test_why_a_stronger_rune_is_not_called(self):
        """Огонь и без неё у предела — окно говорит почему, а не молча «Готово»."""
        d = self.weak(belt=32)
        self.assertGreaterEqual(d.totals()[0][FIRE], 75)
        self.assertEqual(str(d.needless('helmet/', d.worn['helmet/']['item'])), 'руна сильнее не нужна: огонь уже %d%% из 75%%' % d.totals()[0][FIRE])
        self.assertIsNone(d.needless('boots/', d.worn['boots/']['item']))

    def test_it_is_the_best_one(self):
        """Лучше расстановки нет — полный перебор всех рун в каждом гнезде; прежняя раздача заметно слабее."""
        d = self.dress(**self.suit())
        got = self.gain(d, d.runed(d.rune_set()))
        self.assertAlmostEqual(got, self.best(d), delta=0.1)
        self.assertGreater(got, self.gain(d, d.world_of(d.deal(self.lacks(d)))) + 3)

    def test_every_rune_helps(self):
        """Каждая названная руна поднимает выживаемость — и по очереди, и последней: лишней среди них нет."""
        d = self.dress(**self.suit())
        steps = d.rune_set()
        self.assertEqual(len(steps), 3)
        for n in range(3):
            self.assertGreater(d.alive(d.runed(steps[:n + 1])), d.alive(d.runed(steps[:n])))
            self.assertGreater(d.alive(d.runed(steps)), d.alive(d.runed(steps[:n] + steps[n + 1:])))

    def test_the_window_names_the_same_runes(self):
        """Окно F2 о вещи героя, найденной ещё раз, велит сменить те же руны в тех же местах."""
        d = self.dress(**self.suit())
        mine = {}
        for s in d.rune_set():
            now = runeset._kind(self.cat, d.worn[s['key']]['item'], s['part'])[0]
            mine.setdefault((now, s['kind']), set()).add(s['key'])
        for slot in ('body', 'boots', 'helmet', 'ring'):
            with self.subTest(slot=slot):
                key = d.keys[slot]
                worn = d.worn[key]['item']
                new = dict(copy.deepcopy(worn), ilvl=worn['ilvl'] + 1)
                c = d.for_found(slot, key, new).core
                c.prep_seen = dict(c.prep_seen, lean=False)
                got = c.cmp(slot, key, new, worn, seen=c._gauge(slot, key, False)).get('swap')
                if got is None:
                    # в самой вещи этих рун нет, и нужны они без неё: к находке не относятся
                    self.assertFalse([1 for places in mine.values() if key in places])
                    continue
                self.assertEqual({(now, kind): set(places) for now, kind, places in got['runes']}, mine)


class TogetherTest(Case):
    """Руны, что встают в гнёзда одной вещи, окно и страница называют одним шагом."""

    def test_two_runes_of_one_item(self):
        """Плащу герою нужны две руны шторма: обе в заголовке, под ними — на сколько вырастет молния от обеих и что герой за них отдаст. Сапогам —
        одна: шаг прежний."""
        d = self.dress(**self.suit())
        key, item = d.keys['body'], d.worn[d.keys['body']]['item']
        one, = d.worn_pre(key, item)
        mine = [s for s in d.rune_set() if s['key'] == key]
        self.assertEqual((one['uses'], len(one['over']), len(one['of'])), ([s['tool'] for s in mine], 2, 2))
        now, then = d.totals()[0], d.totals(d.runed(mine))[0]
        self.assertEqual([str(x) for x in one['labels']], ['сопротивление молнии +%d%%' % (then[BOLT] - now[BOLT])])
        self.assertEqual(str(one['price']), 'уклонение %d → %d' % (now['evasion'], then['evasion']))
        said = lambda x: i18n.render(x, 'ru')       # noqa: E731
        tool = said(d.step_row(one)['tool'])
        self.assertEqual(tool, 'Большая руна шторма (Greater Storm Rune) + Большая руна шторма (Greater Storm Rune) на место «Большая руна железа (Greater Iron Rune) ×2»')
        a = d.pre_answer('body', item, one)
        self.assertEqual(said(a['answer']), 'Дальше: ' + tool)
        # что даст и чего стоит — строками о герое под шагом, как в сравнении: итог, а в нём — его части (слова автора 31.12.2026)
        self.assertEqual((a['rows'], [x['id'] for x in a['gain']]), ([], ['hero_survival', 'evasion', BOLT]))
        top, foe, bolt = a['gain']
        self.assertEqual((top['rel'], top['delta']), (round(100 * (math.exp(d.alive(d.runed(mine)) - d.alive()) - 1)), 1))
        self.assertEqual((foe['hero'], foe['heroNew'], foe['delta'], bolt['hero'], bolt['heroNew'], bolt['cap'], bolt['delta']),
                         (now['evasion'], then['evasion'], -1, now[BOLT], then[BOLT], 75, 1))
        words, parts = said(craftdesk.gain_words(a['gain'])), said(craftdesk.part_words(d, a['gain']))
        self.assertEqual((words, parts), ('выживаемость +%d%%' % top['rel'], 'молния %d → %d%% · уклонение %d → %d' % (now[BOLT], then[BOLT], now['evasion'], then['evasion'])))
        # у плаща с местами первой — кость, а обе руны разом — «потом»: в окне и на странице
        rows = [(said(r['label']), said(r['text'])) for r in d.answer('body', key, item, 'worn')['rows']]
        n = next(i for i, x in enumerate(rows) if x[0] == 'гнёзда')
        self.assertEqual(rows[n:], [('гнёзда', tool), ('', words), ('', parts)])       # молния — одним числом
        after = d.upgrade_of('body')['after']
        self.assertEqual((said(after['swap']['tool']), said(after['swap']['out'])), (tool.split(' на место')[0], 'Большая руна железа (Greater Iron Rune) ×2'))
        boots, = d.worn_pre(d.keys['boots'], d.worn[d.keys['boots']]['item'])
        self.assertEqual((len(boots['uses']), boots['over'], 'of' in boots), (1, 'Greater Iron Rune', False))


class ArrangeTest(Case):
    """Что ещё следует из одной расстановки."""

    def test_a_need_the_runes_pass_by_says_so(self):
        """Огню не хватает одного процента: руна его закрыла бы, но в тех же гнёздах другие поднимают выживаемость сильнее — у строки «Нужд»
        средств нет, и страница говорит, почему (needs()). Хаоса обычные руны не дают вовсе — у него прежние слова."""
        d = self.dress(**self.suit(belt=self.piece('belt', (FIRE, 3, 19), ('life', 12, 215))))
        rows = self.rows(d)
        self.assertEqual((rows[FIRE]['lack'], rows[FIRE]['fixes'], rows[FIRE].get('outrun')), (1, [], True))
        self.assertEqual([rows[x].get('outrun') for x in (COLD, BOLT, CHAOS)], [None] * 3)

    def test_a_rune_beyond_the_needs_is_a_step_of_the_item(self):
        """Сопротивления полны и без двух рун огня: страница велит на их место руны, что растят саму защиту, — шагами вещи, «Нуждам» они ни при
        чём; у шага — стат, который вырастет."""
        p = self.piece
        d = self.dress(**self.suit(body=p('body', (FIRE, 8, 44), (COLD, 8, 45), ('life', 13, 250), evasion=2400, runes=[(FIRE, 18)] * 2, sockets=2),
                                   boots=p('boots', (BOLT, 8, 45), (COLD, 3, 16), ('life', 9, 150), evasion=300, runes=[(IRON, 18)], sockets=1),
                                   gloves=p('gloves', (BOLT, 8, 45), (COLD, 8, 45), ('life', 9, 150), evasion=280),
                                   ring=p('ring', (FIRE, 6, 32), (BOLT, 8, 45), ('life', 8, 130))))
        rows = self.rows(d)
        self.assertEqual([(rows[x]['state'], rows[x].get('fixes')) for x in (FIRE, COLD, BOLT)], [('closed', None)] * 3)
        key = d.keys['body']
        pre = d.worn_pre(key, d.worn[key]['item'])
        # обе руны — одним шагом: ставят их разом, прибавка и цена общие
        self.assertEqual([(s['act'], len(s['uses']), len(s['over'])) for s in pre], [('rune', 2, 2)])
        self.assertFalse({s['kind'] for s in d.rune_set()} & set(runeset.ELEMENTS))
        for s in pre:
            self.assertRegex(i18n.render(d.step_row(s)['tool'], 'ru'), r'^Большая руна (железа|тела) .* на место «Большая руна пустыни')
            self.assertRegex(i18n.render(d.step_row(s)['aim'], 'ru'), r'^(уклонение|здоровье) \d+ → \d+')

    def test_weak_runes_are_arranged_as_the_strong_ones(self):
        """В гнёздах стоят малые руны, а вставлять герой будет большие: лучшая расстановка — для больших. Где вид остаётся, страница велит ту
        же руну сильнее."""
        p = self.piece
        d = self.dress(**self.suit(body=p('body', (FIRE, 8, 44), (COLD, 6, 33), ('life', 13, 250), evasion=700, runes=[(BOLT, 10), (COLD, 10)], sockets=2),
                                   boots=p('boots', (BOLT, 7, 38), ('life', 9, 150), evasion=300, runes=[(IRON, 14)], sockets=1)))
        self.assertAlmostEqual(self.gain(d, d.runed(d.rune_set())), self.best(d), delta=0.1)
        rows = self.rows(d)
        self.assertEqual([(rows[x]['total'], rows[x]['after']['lo']) for x in (COLD, BOLT)], [(60, 68), (47, 73)])
        self.assertEqual(self.said(rows[COLD]), [('swap', 'Большая руна ледника', 'Нательный доспех', 8, None)])

    def test_a_spare_swap_is_not_called(self):
        """Руна при замене пропадает: четвёртой замены, без которой герой слабее меньше чем на процент, страница не зовёт — в трёх гнёздах другие руны
        дают то же. Меньше трёх нельзя: без любой герой слабее больше чем на процент. Пустого гнезда правило не касается."""
        p = self.piece
        suit = self.suit(body=p('body', (FIRE, 4, 20), (COLD, 5, 28), ('life', 13, 250), evasion=700, runes=[(FIRE, 18), (IRON, 18)], sockets=2),
                         helmet=p('helmet', (FIRE, 7, 39), (COLD, 7, 40), ('life', 12, 215), evasion=300, runes=[(FIRE, 14)], sockets=1))
        d = self.dress(**suit)
        every, got = d.useful(d.rune_steps(d.rune_side(*d.best_runes()))), d.rune_set()
        self.assertEqual(([bool(s['part']) for s in every], [bool(s['part']) for s in got]), ([True] * 4, [True] * 3))
        full = d.alive(d.runed(got))
        self.assertGreater(full, d.alive(d.runed(every)) - runeset.CALL)
        for s in got:
            self.assertLess(d.alive(d.runed([x for x in got if x is not s])), full - runeset.CALL)
        d = self.dress(**dict(suit, boots=p('boots', (BOLT, 7, 38), ('life', 9, 150), evasion=300, sockets=1)))
        self.assertEqual([s['key'] for s in d.rune_set() if not s['part']], ['boots/'])

    def test_soul_cores_stay(self):
        """Сердцевину души расстановка не трогает: молнии — сапоги, холоду средства нет, хоть руна под него и есть."""
        p = self.piece
        d = self.dress(**self.suit(body=p('body', (FIRE, 8, 44), (COLD, 6, 33), ('life', 13, 250), evasion=700, runes=[(CHAOS, 13)] * 2, sockets=2)))
        self.assertEqual([(s['tool'], s['key']) for s in d.rune_set()], [('Greater Storm Rune', 'boots/')])
        rows = self.rows(d)
        self.assertEqual((rows[COLD]['fixes'], rows[COLD].get('outrun')), ([], True))

    def test_the_old_way_when_it_is_better(self):
        """Во всех гнёздах руны силы: в расстановке их нет, менять ей нечего, — а сопротивления на их месте поднимут выживаемость. Страница
        велит прежний расклад: из двух — тот, с которым герой живучее."""
        p = self.piece
        d = self.dress(**self.suit(body=p('body', (FIRE, 8, 44), (COLD, 6, 33), ('life', 13, 250), evasion=700, runes=[('str', 12)] * 2, sockets=2),
                                   boots=p('boots', (BOLT, 7, 38), ('life', 9, 150), evasion=300, runes=[('str', 12)], sockets=1)))
        self.assertEqual(d.rune_set(), [])
        got = d.assign(self.lacks(d))
        self.assertFalse(got['laid'])
        self.assertGreater(self.gain(d, d.world_of(got)), 3)

    def test_a_better_whole_wins(self):
        """Место амулета пусто: новый с сущностью закрывает почти всю молнию, и рунам рядом с ним лучше встать иначе. Страница велит тот расклад
        из двух, с которым герой в итоге живучее."""
        suit = self.suit()
        del suit['amulet']
        d = self.dress(**suit)
        lacks = self.lacks(d)
        got, old = d.assign(lacks), d.deal(lacks)
        self.assertIn('amulet', {x['slot'] for w in old['news'].values() for x in w})
        self.assertGreaterEqual(self.gain(d, d.world_of(got)), max(self.gain(d, d.world_of(x)) for x in (old, d.deal(lacks, d.rune_set()))) - 0.3)

    def test_the_window_would_not_put_it_on(self):
        """Новый амулет с сущностью закрыл бы нужду, но здоровья на надетом много: окно F2 назвало бы новый хуже — страница его и не велит."""
        d = self.dress(**self.suit(amulet=self.piece('amulet', ('life', 13, 250))))
        lacks = self.lacks(d)
        old = d.deal(lacks)
        ways = [(sid, x) for sid, w in old['news'].items() for x in w if x['slot'] == 'amulet']
        self.assertTrue(ways)
        self.assertEqual(d.assign(lacks)['news'], {})

    def test_without_the_hero_the_old_way(self):
        """Выживаемость героя не сосчитать — гнёзда делит перебор «Нужд», как раньше."""
        d = self.dress(**self.suit())
        d._firm = False
        self.assertIsNone(d.rune_set())
        rows = self.rows(d)
        self.assertGreaterEqual(max((rows[x].get('after') or {'lo': 0})['lo'] for x in (COLD, BOLT)), 75)
