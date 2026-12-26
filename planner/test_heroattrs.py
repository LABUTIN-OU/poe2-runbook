# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Характеристики героя: награды маршрута, доля бонусов надетого и округление.

Правило игры. Характеристика — сумма числом (класс, дерево, награды, надетое) с «#% повышение» дерева, целым к ближайшему: у
героя с суммой 137 и повышением на 7% (146,59) окно пишет 147, и камень с требованием 147 у него работает (poe.ninja, герои
лестницы, work/weapon-sets/model/СВЕРКА.md; так же считает Path of Building). Татуировка акта 4 «+5 к ловкости» — такая же
прибавка числом, как узел: она стоит до процента.

Одна функция на всю программу — heromodel.attr_total: шапка «Игры» и окно F2 (wearcheck), замена предмета (herostats.hero_attr),
«Проверка билда» (attrneed). Числа в проверках посчитаны рукой.
Запуск: python -m unittest planner.test_heroattrs"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import attrneed  # noqa: E402
import gamedata  # noqa: E402
import herostats  # noqa: E402
import pinned  # noqa: E402
import wearcheck  # noqa: E402

REAL = Path(HERE).parent / 'catalog' / 'data'
GEO = {'near': {}, 'starts': {'witch': [7, 7, 15]}, 'classes': {'Witch': {'id': 'Witch', 'base': [7, 7, 15], 'start': 'witch', 'ascendancies': []}}}
JEWELS, TALISMAN = 'equipped_jewellery_effect_of_bonuses_+%', 'minions_get_amulet_stats_instead_of_you'


class RoundTest(unittest.TestCase):
    TREE = {'base': {'str': 7, 'dex': 7, 'int': 15}, 'flat': {'str': 0, 'dex': 0, 'int': 0}, 'notes': [], 'unset': []}

    def bounds(self, flat, inc, proof=None):
        """Герой, у которого интеллекта числом flat (15 — класса, остальное — надетого) и повышение дерева на inc процентов."""
        tree = dict(self.TREE, inc={'str': 0, 'dex': 0, 'int': inc})
        return wearcheck.bounds(tree, {'ring1/': {'int': flat - 15}}, proof or {})

    def test_to_the_nearest(self):
        """137 × 1,07 = 146,59 → 147; 135 × 1,07 = 144,45 → 144; 50 × 1,01 = 50,5 → 51 (половина — вверх); без повышения — сумма."""
        got = [self.bounds(flat, inc)['attrs']['int']['value'] for flat, inc in ((137, 7), (135, 7), (50, 1), (137, 0))]
        self.assertEqual(got, [147, 144, 51, 137])

    def test_a_requirement_met_exactly(self):
        """Требование 147 у героя со 137 и 7% выполнено — «надеть» без оговорок; при 136 (145,52 → 146) — нет."""
        for flat, state in ((137, 'ok'), (136, 'no')):
            self.assertEqual(wearcheck.judge(self.bounds(flat, 7), {'int': 147}, {}, {}, [])['state'], state)

    def test_how_much_is_enough(self):
        """Надетое требует 147, а по счёту меньше: у героя наверняка не меньше 137 числом (137 × 1,07 = 146,59 → 147; 136 дало бы 146)."""
        x = self.bounds(100, 7, {'int': (147, 'Сапоги')})['attrs']['int']
        self.assertEqual((x['value'], x['lo_flat'], x['lo'], x['hi']), (107, 137, 147, None))

    def test_a_swap_is_counted_the_same_way(self):
        """Замена предмета, что давал 10 интеллекта, на +13: 137 − 10 + 13 = 140; 140 × 1,07 = 149,8 → 150."""
        hero = {'attrParts': {'int': (137, 7)}}
        self.assertEqual((herostats.hero_attr(hero, 'int'), herostats.hero_attr(hero, 'int', 10, 13)), (147, 150))


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class RewardTest(unittest.TestCase):
    """Татуировка акта 4 («+5 к интеллекту») — в счёт героя: из строки лога или по отметке цели, один раз."""
    LINES = {'inc': ['10% increased Intelligence']}

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)

    def value(self, events=(), view=None, nodes=()):
        taken = [{'type': 'passive', 'op': 'take', 'id': n} for n in nodes]
        st = wearcheck.hero_state(self.cat, {'hero': {'class': 'Witch'}, 'slots': []}, view or {}, taken + list(events), {}, {},
                                  self.LINES, GEO, cls='Witch')
        return st['b']['attrs']['int']['value']

    def test_before_the_percent(self):
        """Ведьма: 15 интеллекта, с татуировкой 20; с узлом «10% повышение» 15 × 1,1 = 16,5 → 17, с обоими 20 × 1,1 = 22; с двумя наградами
        25 × 1,1 = 27,5 → 28 (прибавь их после процента — вышло бы 17 + 10 = 27)."""
        said = {'type': 'reward', 'text': '+5 к интеллекту', 'keys': ['additional_intelligence']}
        self.assertEqual([self.value(), self.value([said]), self.value(nodes=['inc']), self.value([said], nodes=['inc']),
                          self.value([said, said], nodes=['inc'])], [15, 20, 17, 22, 28])
        # цель закрыл не лог, а игрок отметкой: та же прибавка
        self.assertEqual(self.value(view={'gainedHand': {'int': 5}}, nodes=['inc']), 22)

    def test_in_the_run_once(self):
        """Забег целиком: награда из лога закрывает цель «+5 к силе» — у героя на 5 силы и на 10 здоровья больше, и ровно один раз; то же
        по отметке игрока без строки лога."""
        import server
        import test_server
        tattoo = {'id': 'tattoo', 'group': 'Награды', 'title': '+5 к силе', 'reward': 'additional_strength', 'gives': {'str': 5}, 'need': 'clearfell'}
        plan = dict(test_server.PLAN, hero={'class': 'Witch'}, goals=test_server.PLAN['goals'] + [tattoo],
                    stages=[{'id': 'start', 'name': 'Старт', 'stats': ['str', 'life']}],
                    slots=test_server.PLAN['slots'] + [{'id': 'ring1', 'name': 'Кольцо 1', 'classes': ['Ring'], 'gear': 'Ring'}])
        level = test_server.ln('20:12:00', ': Proba (Ведьма) достигает 10 уровня')
        said = '2026/11/11 20:13:00 1000 abcd [INFO Client 1] : Игрок Proba получил +5 к силе.\n'

        def hero(extra, mark=False):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / 'Client.txt').write_text(test_server.LOG + level + extra, encoding='utf-8')
                (root / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
                app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs')
                with app.cond:
                    app.load_plan()
                    app.set_client_lang('ru')
                    app.poll_log(initial=True)
                    app.attach_run()
                if mark:
                    app.mark('tattoo', 2)
                self.assertTrue(app.take_copy(test_server.RING_A, ts=10.0))
                self.assertTrue(app.wear({'row': 'slot:ring1:'}))
                v = app.view()
                goal = next(g for c in v['cards'] for g in c['goals'] if g['id'] == 'tattoo')
                card = {ln['id']: ln['hero'] for r in v['holders'] if r.get('slot') == 'ring1' for ln in r['item']['lines']}
                return goal['status'], next(a['value'] for a in v['heroAttrs']['attrs'] if a['id'] == 'str'), card['str'], card['life']
        # здоровье 10-го уровня: 28 + 9 × 12 = 136 и по 2 за единицу силы (7 у Ведьмы) — 150; с татуировкой 12 силы — 160
        self.assertEqual([hero(''), hero(said), hero('', mark=True)], [(0, 7, 7, 150), (2, 12, 12, 160), (2, 12, 12, 160)])


@unittest.skipUnless(pinned.new_world(), pinned.NEW_WORLD)
class PlanTest(unittest.TestCase):
    """«Проверка билда»: характеристики героя по плану — награда с шага, на котором она в плане, и предметы с долей бонусов."""
    LINES = {'inc': ['10% increased Intelligence'], 'ring': [], 'dead': []}
    VALUES = {'ring': [[JEWELS, 25]], 'dead': [[TALISMAN, 1]]}

    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(REAL)

    def plan(self, *nodes):
        slot = lambda i, name, c: {'id': i, 'name': name, 'wear': [{'classes': [c]}]}   # noqa: E731
        stat = lambda i, s, a, n: {'id': i, 'slot': s, 'part': i, 'stat': a, 'min': n, 'title': i, 'need': 'a'}   # noqa: E731
        return {'hero': {'class': 'Witch'}, 'steps': [{'id': 'a', 'name': 'Берег'}, {'id': 'b', 'name': 'Лес'}],
                'stages': [{'id': 's', 'name': 'Начало', 'tree': 'v'}],
                'tree': {'phases': [{'id': 'v', 'name': 'Дерево', 'nodes': [{'id': n} for n in nodes]}]},
                'slots': [slot('ring1', 'Кольцо 1', 'Ring'), slot('amulet', 'Амулет', 'Amulet'), slot('belt', 'Пояс', 'Belt')],
                'goals': [stat('ring-int', 'ring1', 'int', 9), stat('amulet-int', 'amulet', 'int', 18), stat('belt-int', 'belt', 'int', 10),
                          {'id': 'tattoo', 'title': '+5 к интеллекту', 'gives': {'int': 5}, 'need': 'b'}]}

    def hero(self, pos, *nodes):
        h = attrneed.hero_at(self.plan(*nodes), self.LINES, GEO, pos, cat=self.cat, values=self.VALUES)
        return h['gear']['int'], h['rewards']['int'], h['total']['int']

    def test_the_reward_counts_from_its_step(self):
        """15 класса + 37 на предметах = 52; со второго шага ещё +5 татуировки — 57; с узлом «10% повышение» 57 × 1,1 = 62,7 → 63."""
        self.assertEqual([self.hero(0), self.hero(1), self.hero(1, 'inc')], [(37, 0, 52), (37, 5, 57), (37, 5, 63)])

    def test_the_share_of_rings_and_the_amulet(self):
        """Узел «25% усиление бонусов колец и амулетов»: кольцо 9 → 11 (11,25), амулет 18 → 22 (22,5), пояс — 10: 43. «Талисман
        некроманта»: амулет — не герою: 9 + 10 = 19."""
        self.assertEqual([self.hero(0, 'ring'), self.hero(0, 'dead'), self.hero(0, 'ring', 'dead')],
                         [(43, 0, 58), (19, 0, 34), (21, 0, 36)])

    def test_the_words_of_a_shortage(self):
        """Чего не хватило — с наградой отдельным слагаемым: 15 + 37 + 5 = 57."""
        plan = self.plan()
        plan['goals'].append({'id': 'robe', 'slot': 'belt', 'title': 'x', 'need': 'b'})
        real = attrneed.sources
        attrneed.sources = lambda cat, p: ([{'goal': 'robe', 'tab': 'items', 'what': 'Мантия', 'at': 1, 'until': 1, 'need': {'int': 60}}], [])
        try:
            found, _ = attrneed.check(self.cat, plan, self.LINES, GEO, values=self.VALUES)
        finally:
            attrneed.sources = real
        self.assertEqual([(f['need'], f['have'], f['detail']) for f in found],
                         [(60, 57, 'класс 15 + дерево «Дерево» 0 + предметы по плану 37 + награды 5')])


if __name__ == '__main__':
    unittest.main()
