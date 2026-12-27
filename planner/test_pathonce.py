# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Счёт пути (craftpath) не спрашивает об одном и том же дважды — проверка числом счётов, а не секундами: о белом кинжале, когда
кинжалы в обеих руках, окно F2 отвечало 49 секунд, потому что каждое состояние пути собирало, читало и сравнивало предмет
заново. И ответы счёта — те же, что у самих предметов без сокращений.

Запуск: python -X utf8 -m unittest planner.test_pathonce"""
import collections
import contextlib
import os
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import craftcore  # noqa: E402
import craftdesk  # noqa: E402
import craftpath  # noqa: E402
import craftplan  # noqa: E402
import herostats  # noqa: E402
import itemstats  # noqa: E402
import test_craftcore  # noqa: E402
import test_craftdesk as tc  # noqa: E402

WALKS = 32          # путей в счёте проверки: она о повторах, а не о точности шанса
DAGGER = ['Физический урон: 20-37', 'Шанс критического удара: 15,00%', 'Атак в секунду: 1,75']


class OnceCase(test_craftcore.CoreCase):
    """Герой DeskCase и счёт пути белой базы того, что на нём надето."""

    def place(self, core, slot):
        """(место, надетое, белая база надетого — уровня того, что падает)."""
        key = core.d.keys[slot]
        worn = core.d.worn[key]['item']
        return key, worn, dict(core.d.white_of(worn.get('base_en'), core.d.ilvl), advanced=True)

    def path(self, core, slot, walls=()):
        """Один счёт: (ответ, {read — сколько раз прочитан предмет, items — сколько разных, compare — сколько сравнений, ways — сколько
        решений}). walls — чем обернуть методы ядра на это время: [(имя, обёртка(метод))]."""
        n, items, read, compare = collections.Counter(), set(), itemstats.passport, herostats.compare

        def reads(cat, item, *a, **kw):
            n['read'] += 1
            items.add(repr((herostats.signature(item), item.get('rarity'), [(m.get('values'), m.get('how')) for m in item.get('mods') or ()],
                            [p.get('text') for p in item.get('plain') or ()])))
            return read(cat, item, *a, **kw)

        def compares(*a, **kw):
            n['compare'] += 1
            return compare(*a, **kw)
        key, worn, white = self.place(core, slot)
        tc.forget()
        with contextlib.ExitStack() as on:
            for x in [mock.patch.object(itemstats, 'passport', reads), mock.patch.object(herostats, 'compare', compares),
                      mock.patch.object(craftpath, 'N_MAX', WALKS)] + [
                          mock.patch.object(craftcore.Core, name, wall(getattr(craftcore.Core, name))) for name, wall in walls]:
                on.enter_context(x)
            got = craftpath.chance(core, slot, key, white, worn)
        self.assertEqual(got['n'], WALKS, slot)
        return got, dict(n, items=len(items), ways=len(craftpath._STEP))


class HandsCase(OnceCase):
    """Герой 1.0 с кинжалами в обеих руках: строки, что ему нужны, — урон, скорость атаки, сопротивления и здоровье."""
    new = True
    slots = [{'id': 'weapon', 'name': 'Оружие', 'classes': ['Sceptre', 'Dagger'], 'hand': 'main'},
             {'id': 'offhand', 'name': 'Вторая рука', 'classes': ['Dagger'], 'hand': 'off'}] + tc.SLOTS[1:]
    goals = [g for g in tc.GOALS if g.get('slot') != 'weapon']
    stages = [dict(tc.STAGES[0], stats=[
        'local_physical_damage', 'local_minimum_added_physical_damage_local_maximum_added_physical_damage', 'local_attack_speed',
        'res_fire', 'res_cold', 'res_lightning', 'life'])]

    def setUp(self):
        super().setUp()
        lines = [tc.mod_text(self.cat, x) for x in ('LocalIncreasedPhysicalDamagePercent2', 'LocalIncreasedAttackSpeed1')]
        for slot, name in (('weapon', 'Правый'), ('offhand', 'Левый')):
            self.wear(tc.item_text('Кинжалы', 'Редкий', name + ' клинок', 'Заряженный кортик', ilvl=60, props=DAGGER, mods=lines), slot)


class OnceTest(HandsCase):
    def test_both_hands_ask_everything_once(self):
        """Счёт кинжала каждой руки: паспорт предмета — раз (чтений не больше чем в полтора раза больше разных предметов, было
        вчетверо), и на решение — не больше сорока сравнений с надетым (было семьдесят): строку, которую уже сравнивали на таком же
        предмете, заново не сравнивают."""
        core = self.core()
        for slot in ('weapon', 'offhand'):
            n = self.path(core, slot)[1]
            with self.subTest(slot=slot, what='паспорта'):
                self.assertLess(n['read'], 1.5 * n['items'], n)
            with self.subTest(slot=slot, what='сравнения'):
                self.assertLess(n['compare'], 40 * n['ways'], n)


class UnheardTest(HandsCase):
    """Строка, которой не слышит ни одно сравнение места (мана за убийство: этому герою её не считают ни крафт, ни окно)."""

    def setUp(self):
        super().setUp()
        core = self.core()
        self.key, self.worn, white = self.place(core, 'offhand')
        self.count = craftpath._Count(core)
        self.my = self.count.core
        recs = {m['id']: m for m in self.my.parts(white)[1]['normal']}
        self.white, self.hit = white, recs['LocalIncreasedPhysicalDamagePercent3']
        self.mana = [recs['ManaGainedFromEnemyDeath%d' % n] for n in (2, 5)]

    def ask(self, item):
        """Всё, что счёт спрашивает о предмете против надетого, и сколько сравнений это стоило."""
        way = herostats.compare
        with mock.patch.object(herostats, 'compare', side_effect=way) as seen:
            mods = len(item['mods'])
            got = (self.my.versus('offhand', self.key, item, self.worn), self.my.clearly('offhand', self.key, item, self.worn),
                   [self.my.gain('offhand', self.key, item, craftdesk.without(self.cat, item, i))['cls'] for i in range(mods)
                    if item['mods'][i]['fam'] == self.hit['fams'][0]])
        return got, seen.call_count

    def test_it_asks_nothing_new(self):
        """Кинжал с такой строкой сравнивается с надетым так же, как без неё, — и ни одного нового сравнения не требует."""
        plain = craftpath._with(self.my, self.white, self.hit, None, None, 'magic')
        was, asked = self.ask(plain)
        self.assertGreater(asked, 0)
        for rec in self.mana:
            with self.subTest(rec=rec['id']):
                item = craftpath._with(self.my, plain, rec, None, None, 'magic')
                self.assertEqual(self.ask(item), (was, 0))

    def test_its_tiers_share_a_decision(self):
        """Состояния пути, что разнятся только ступенью такой строки, решаются раз: шаг ядра о втором уже не спрашивают."""
        states = []
        for rec in self.mana:
            item = craftpath._with(self.my, self.white, rec, None, None, 'magic')
            states.append(craftpath.State(self.white, ((rec, None, None),), 'magic', item))
        mkey, _pkey, _seed = craftpath._keys(self.my, 'offhand', self.key, self.white, self.worn)
        way = craftpath.step_of
        with mock.patch.object(craftpath, 'step_of', side_effect=way) as seen:
            got = [craftpath._decide(self.my, 'offhand', self.key, s, self.worn, mkey)[1] for s in states]
        self.assertEqual(seen.call_count, 1)
        self.assertEqual(got[0], got[1])


class SameTest(HandsCase):
    """Ответы счёта — те же, что без сокращений: каждый разный вопрос задан и ядру, что сравнивает сами предметы."""

    def whole(self, mine):
        """Ядро того же счёта, что меряет предметы целиком (как ядро окна), — со своей, пустой памятью."""
        return craftcore.Core(mine.d, [n.get('id') for n in mine.voided.values()], memo={}, world=mine.world, gone=mine.gone)

    def questions(self, core, slot):
        """Счёт пути и то, о чём он спрашивал: [(метод, предмет, против чего, ключи, ответ)] без повторов, и ядро счёта."""
        asked, mine = {}, []

        def wall(name):
            def wrap(way):
                def ask(self_, slot_, key, new, ref, *a, **kw):
                    got = way(self_, slot_, key, new, ref, *a, **kw)
                    if self_.brief:
                        mine[:] = [self_]
                        ways = tuple(sorted((k, v) for k, v in kw.items() if k != 'parent'))
                        asked.setdefault((name, craftcore.sig(new), craftcore.sig(ref), a, ways), (new, ref, a, dict(ways), got))
                    return got
                return ask
            return name, wrap
        self.path(core, slot, [wall(x) for x in ('versus', 'clearly', 'gain')])
        return [(k[0],) + v for k, v in asked.items()], mine[0]

    def check(self, core, slot, part):
        """Каждый part-й вопрос счёта — заново, ядром без памяти счёта, что меряет предметы целиком."""
        asked, mine = self.questions(core, slot)
        full = self.whole(mine)
        view = {'gain': lambda g: (g['cls'], g['value'], g['tier'], g['amount'], g['stats'])}
        key = core.d.keys[slot]
        self.assertGreater(len(asked), 100, slot)
        for name, new, ref, a, kw, got in asked[::part]:
            want = getattr(full, name)(slot, key, new, ref, *a, **kw)
            see = view.get(name, lambda x: x)
            self.assertEqual(see(got), see(want), (slot, name, [m['lines'] for m in new['mods']], [m['lines'] for m in (ref or {}).get('mods') or ()]))

    def test_both_hands(self):
        """Кинжалы в обеих руках."""
        core = self.core()
        for slot in ('weapon', 'offhand'):
            with self.subTest(slot=slot):
                self.check(core, slot, 4)

    def test_armour(self):
        """Шлем: собственный энергощит, пределы сопротивлений."""
        self.check(self.core(), 'helmet', 4)

    def test_items_are_the_ones_built_anew(self):
        """Предмет, что ядро собрало раз и отдаёт всем, — тот же, что собранный заново, и счёт его не менял."""
        made = {}

        def wall(way):
            def put(self_, item, rec, how=None, low=False, val=None):
                got = way(self_, item, rec, how, low, val)
                made.setdefault((id(item), id(rec), how, low, val), (item, rec, how, low, val, got))
                return got
            return put
        self.path(self.core(), 'offhand', [('put', wall)])
        self.assertGreater(len(made), 200)
        for item, rec, how, low, val, got in list(made.values())[::4]:
            self.assertEqual(got, craftdesk.with_rec(self.cat, item, rec, how, low, val), rec['id'])

    def test_a_memory_cleared_half_way_changes_nothing(self):
        """Собранные предметы и ответы о них забывают перед каждым шагом пути (предел памяти счёта, craftpath._bound): шанс, решения
        и первый шаг — те же."""
        core, said = self.core(), []
        for most in (craftpath.MADE_MAX, 1):
            with mock.patch.object(craftpath, 'MADE_MAX', most), mock.patch.object(craftpath, 'MEMO_MAX', min(most, craftpath.MEMO_MAX)):
                got, n = self.path(core, 'offhand')
            first = got.pop('first') or {}
            said.append((got, n['ways'], {k: first.get(k) for k in ('act', 'side', 'tool', 'lvl', 'p', 'pTop')}))
        self.assertEqual(said[0], said[1])

    def test_a_rare_step_is_refused_only_when_none_fits(self):
        """Жёлтые предметы со случайными строками: редкому шагу отказывают без отбора целей (out_of_reach), только когда порога не
        проходит ни один шаг ядра, что считает их все."""
        core = self.core()
        key, worn, white = self.place(core, 'offhand')
        mine = craftpath._Count(core).core
        full, dice, said = self.whole(mine), random.Random(5), collections.Counter()
        bar = mine.sure('offhand', key, worn)[0] or worn
        for n in range(12):
            item = mine.turn(white, 'rare')
            for _i in range(1 + n % 5):
                recs = [m for s in craftcore.SIDES for m in mine.pool(item, s) if self.room(mine, item, s)]
                item = mine.put(item, dice.choice(recs)) if recs else item
            steps = [full.detail(dict(s), 'offhand', key, item) for split in (False, True)
                     for s in full.steps('offhand', key, item, bar, False, host=bar, split=split)
                     if s['act'] in ('bone', 'exalt') and not s.get('unknown') and not s.get('reveal') and (not s.get('lord') or s.get('certain'))]
            best = max([s.get('pTop', s.get('p')) or 0.0 for s in steps] or [0.0])
            for need in (0.02, 0.05, 0.1, 0.2, 0.4):
                no = mine.out_of_reach('offhand', key, item, bar, need)
                said[no] += 1
                self.assertFalse(no and best >= need, (need, best, [m['lines'] for m in item['mods']]))
        self.assertGreater(min(said[True], said[False]), 5, said)

    def room(self, core, item, side):
        """Есть ли на стороне side предмета свободное место."""
        p = core.parts(item)
        return craftplan.free_of(self.cat, p[1], 'rare', p[2])[side] > 0


class OldWorldTest(SameTest):
    """То же — на данных 0.5.5.10: герой DeskCase со скипетром и шлемом."""
    new = False
    slots, goals, stages = tc.SLOTS, tc.GOALS, tc.STAGES

    def setUp(self):
        OnceCase.setUp(self)

    def test_both_hands(self):
        self.check(self.core(), 'weapon', 2)

    test_items_are_the_ones_built_anew = test_a_rare_step_is_refused_only_when_none_fits = None
    test_a_memory_cleared_half_way_changes_nothing = None


if __name__ == '__main__':
    unittest.main()
