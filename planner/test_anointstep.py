# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Зачарование надетого амулета шагом совета: какой узел (anoint.todo), чем и что он даст герою (Desk.anoint_step)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import anoint  # noqa: E402
import craftdesk  # noqa: E402
import herostats  # noqa: E402
import i18n  # noqa: E402
import test_craftdesk as tc  # noqa: E402

EMOTIONS = ['LiquidEnvy', 'LiquidGuilt', 'LiquidFear']
GEO = {'anoint': {'emotions': EMOTIONS, 'nodes': {'end': [1, [0, 1, 0]], 'mid': [2, [1, 1, 1]], 'late': [3, [0, 0, 2]], 'far': [4, [0, 1, 1]]}}}
CAT = {'emotions': {'Liquid Envy': 1, 'Liquid Guilt': 1, 'Liquid Fear': 70},
       'lang': {'ru': {'anoint': {'line': 'Активирует {0}', 'nodes': {'1': 'Конец', '2': 'Середина', '3': 'Поздний', '4': 'Дальний'}},
                       'bases': {}}, 'en': {'anoint': {'line': 'Allocates {0}', 'nodes': {'1': 'End', '2': 'Middle', '3': 'Late', '4': 'Far'}}}}}


class TodoTest(unittest.TestCase):
    """Из каких узлов выбирать: тот, что назвал план, иначе — ещё не взятые узлы его дерева."""

    def ids(self, tree, level=65):
        anoint._CACHE.clear()
        self.addCleanup(anoint._CACHE.clear)
        return [x[0] for x in anoint.todo(tree, {'amulet'}, CAT, GEO, 'ru', level)]

    def test_the_node_of_the_plan_is_the_only_one(self):
        tree = {'plan': [{'id': 'end'}, {'id': 'mid'}], 'have': [], 'items': [{'id': 'far', 'slot': 'amulet', 'name': 'Дальний'}],
                'anoint': [{'name': 'Дальний', 'amulet': True, 'state': 'todo'}]}
        self.assertEqual(self.ids(tree), ['far'])
        self.assertEqual(self.ids(dict(tree, anoint=[{'name': 'Дальний', 'amulet': True, 'state': 'item'}])), [])        # уже на амулете
        self.assertEqual(self.ids(dict(tree, anoint=[{'name': 'Конец', 'amulet': True, 'state': 'plan'}] + tree['anoint'])), ['far'])    # на нём другой

    def test_the_path_of_the_tree_when_the_plan_names_none(self):
        tree = {'plan': [{'id': x} for x in ('small', 'end', 'mid', 'late')], 'have': ['mid']}
        self.assertEqual(self.ids(tree), ['end'])                       # взятый очком — не нужен, поздний — эмоции ещё не падают
        self.assertEqual(self.ids(tree, 70), ['end', 'late'])
        self.assertEqual(self.ids(dict(tree, anoint=[{'name': 'Дальний', 'amulet': True, 'state': 'out'}])), [])     # выбрал игрок

    def test_the_recipe_keeps_its_order(self):
        anoint._CACHE.clear()
        got = anoint.todo({'plan': [{'id': 'end'}]}, {'amulet'}, CAT, GEO, 'ru', 65)
        self.assertEqual(got, [('end', 'Конец', ['Liquid Envy', 'Liquid Guilt', 'Liquid Envy'])])


class StepTest(tc.NewDeskCase):
    """Окно F2 и «Крафт» на надетый амулет."""

    def worn(self, *mods, oils=(('n1', 'Слабый', ['Liquid Envy'] * 3), ('n2', 'Сильный', ['Liquid Envy', 'Liquid Paranoia', 'Diluted Liquid Guilt'])), **more):
        c = self.cat
        self.wear(tc.item_text('Амулеты', 'Редкий', 'Проба', 'Амулет с перламутром', ilvl=75, **more,
                               mods=[tc.mod_text(c, x) for x in mods or ('IncreasedLife8', 'FireResist6', 'ColdResist6', 'LightningResist6')]), 'amulet')
        d = self.served()
        d.oils = list(oils)
        said = {'n1': 2, 'n2': 5}
        line = lambda rel: {'id': herostats.DAMAGE, 'name': 'Урон героя', 'short': 'Урон героя', 'now': 100, 'new': 100 + rel, 'unit': '', 'rel': rel, 'delta': 1, 'd': 0, 'cls': 'grow', 'minor': False}
        real = craftdesk.Desk.ask_measure
        self.enterContext(mock.patch.object(craftdesk.Desk, 'ask_measure', lambda s, what, *a, **k: [line(said[a[1]])] if what == 'noded' else real(s, what, *a, **k)))
        key = d.keys['amulet']
        return d, key, d.worn[key]['item']

    def test_the_strongest_node_and_its_three_emotions(self):
        d, key, item = self.worn()
        s = d.anoint_step(key, item)
        self.assertEqual((s['node'], s['uses'], s['sure']), ('Сильный', ['Liquid Envy', 'Liquid Paranoia', 'Diluted Liquid Guilt'], True))
        rows = i18n.render(d.then_rows(item, s), 'ru')
        self.assertEqual([(x['label'], x['text']) for x in rows][0], ('на амулет', 'Сильный'))
        self.assertEqual((rows[1]['text'].count(' + '), rows[2]['text'], rows[2]['odds'], len(rows)), (2, 'урон +5%', 'наверняка', 3))
        a = i18n.render(d.pre_answer('amulet', item, s), 'ru')
        self.assertEqual([(x['label'], x['text']) for x in a['rows']][:1], [('на амулет', 'Сильный')])
        self.assertEqual([x['rel'] for x in a['gain']], [5])
        card = i18n.render(d.after_of(item, s), 'ru')
        self.assertEqual((card['label'], [x['text'] for x in card['lines']]), ('на амулет · Сильный', ['урон +5%']))

    def test_it_is_never_ready_while_the_amulet_is_plain(self):
        d, key, item = self.worn()
        a = d.answer('amulet', key, item, 'worn')
        told = str(i18n.render(a, 'ru'))
        self.assertIn('Сильный', told)
        self.assertNotEqual(a['kind'], 'done')
        up = i18n.render(d.upgrade_of('amulet'), 'ru')
        self.assertIn('Сильный', str(up))
        d.oils = []
        self.assertIsNone(d.anoint_step(key, item))

    def test_not_for_every_item(self):
        d, key, item = self.worn()
        self.assertIsNone(d.anoint_step(key, dict(item, corrupted=True)))
        self.assertIsNone(d.anoint_step(d.keys['body'], d.worn[d.keys['body']]['item']))
        with mock.patch.object(d, 'ilvl', 40):              # в кампании амулет меняют чаще, чем падают эмоции
            self.assertIsNone(d.anoint_step(key, item))


if __name__ == '__main__':
    unittest.main()
