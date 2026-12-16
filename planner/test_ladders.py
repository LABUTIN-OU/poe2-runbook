# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Порядок замен (ladders.order): у слота — порядок маршрута (ступени части — по сроку, части носителя — по первому
сроку, без срока — в конце), у умения — порядок плана (гнёзда — по месту первого камня, камни гнезда — как записаны);
цели вне носителей не двигаются; перевод прежнего файла билда (ladders.upgrade); и что из этого видит «Игра»
(core.derive: что надето, что дальше, номер гнезда).
Запуск: python -m unittest planner.test_ladders"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core  # noqa: E402
import ladders  # noqa: E402

STEPS = [{'id': s, 'name': s, 'zone': z} for s, z in (('a', 'G1_1'), ('b', 'G1_2'), ('c', 'G1_3'), ('d', 'G1_4'), ('e', 'G1_5'))]


def ids(goals):
    return [g['id'] for g in goals]


def stat(gid, part, n, need=None, slot='w', use='a'):
    g = {'id': gid, 'slot': slot, 'part': part, 'stat': part, 'min': n, 'title': 'от %s' % n}
    if use:
        g['use'] = use
    if need:
        g['need'] = need
    return g


def sup(gid, skill, part=None, need=None):
    g = {'id': gid, 'kind': 'support', 'for': skill, 'title': gid}
    if part:
        g['part'] = part
    if need:
        g['need'] = need
    return g


class OrderTest(unittest.TestCase):
    def test_stat_rungs_follow_the_route(self):
        """Их случай (2026-12-02): «от +1» к a, «от +3» к d, другой стат к e, «от 2» к b — в файле в порядке добавления.
        Цели стата встают вместе и по сроку; чужая цель между ними остаётся на своём месте."""
        goals = [{'id': 'item', 'slot': 'w', 'use': 'a', 'title': 'Скипетр', 'need': 'a'},
                 stat('m1', 'minion', 1, 'a'), stat('m3', 'minion', 3, 'd'), stat('ally', 'ally', 75, 'e'),
                 {'id': 'gold', 'title': '7000 золота', 'need': 'a'},
                 stat('m2', 'minion', 2, 'b')]
        before = [dict(g) for g in goals]
        out = ladders.order(goals, STEPS)
        self.assertEqual(ids(out), ['item', 'm1', 'm2', 'm3', 'gold', 'ally'])
        # исходный список не меняется, повторный вызов ничего не меняет
        self.assertEqual(goals, before)
        self.assertEqual(ids(ladders.order(out, STEPS)), ids(out))

    def test_parts_go_by_their_first_deadline(self):
        """Стат, добавленный позже, но нужный раньше, стоит первым; предметы периода — перед статами."""
        goals = [stat('es', 'es', 200, 'd'), stat('res', 'res', 30, 'b'), stat('es2', 'es', 300, 'e'),
                 {'id': 'item', 'slot': 'w', 'use': 'a', 'title': 'любой', 'need': 'c'}]
        self.assertEqual(ids(ladders.order(goals, STEPS)), ['item', 'res', 'es', 'es2'])

    def test_undated_last_then_number_then_file(self):
        """Без срока — после всех со сроком; при одном сроке у целей по стату меньшее число раньше, иначе — как
        записаны; срок — шаг, которого в маршруте нет, — как без срока."""
        goals = [stat('free', 'x', 1), stat('late3', 'x', 3, 'c'), stat('late2', 'x', 2, 'c'), stat('early', 'x', 5, 'a'),
                 stat('gone', 'x', 1, 'zz')]
        self.assertEqual(ids(ladders.order(goals, STEPS)), ['early', 'late2', 'late3', 'free', 'gone'])
        items = [{'id': 'i2', 'slot': 'w', 'title': 'B', 'need': 'b'}, {'id': 'i1', 'slot': 'w', 'title': 'A', 'need': 'b'},
                 {'id': 'i0', 'slot': 'w', 'title': 'C', 'need': 'a'}]
        self.assertEqual(ids(ladders.order(items, STEPS)), ['i0', 'i2', 'i1'])

    def test_holders_are_apart(self):
        """Периоды слота, слоты и умения не смешиваются; уровень камня и цели без носителя не двигаются."""
        goals = [stat('p1', 'x', 2, 'c'), stat('q1', 'x', 1, 'b', use='d'), stat('p2', 'x', 1, 'a'),
                 stat('h1', 'x', 2, 'd', slot='helmet', use=None), stat('q2', 'x', 0, 'a', use='d'),
                 stat('h2', 'x', 1, 'c', slot='helmet', use=None),
                 {'id': 'sk', 'kind': 'skill', 'title': 'Умение', 'need': 'a'},
                 {'id': 'gem8', 'kind': 'gem', 'part': 'level', 'for': 'sk', 'title': '8', 'need': 'e'},
                 {'id': 'gem6', 'kind': 'gem', 'part': 'level', 'for': 'sk', 'title': '6', 'need': 'b'},
                 {'id': 'note', 'title': 'Прочее'}]
        out = ladders.order(goals, STEPS)
        self.assertEqual(ids(out), ['p2', 'q2', 'p1', 'h2', 'q1', 'h1', 'sk', 'gem8', 'gem6', 'note'])

    # их решение 2026-12-15: камни поддержки планируют по важности — гнёздами по порядку, а не по шагам
    SOCKETS = [{'id': 'sk', 'kind': 'skill', 'title': 'Умение'},
               sup('late', 'sk', 'p', 'd'), sup('early', 'sk', 'q', 'b'), sup('early-2', 'sk', 'q', 'e'),
               sup('loose', 'sk', None, 'a'), sup('undated', 'sk', None),
               {'id': 'sk2', 'kind': 'skill', 'title': 'Другое'}, sup('o1', 'sk2', None, 'e'), sup('o2', 'sk2', None, 'a'),
               sup('orphan', 'nobody', None, 'a')]

    def test_sockets_go_in_plan_order(self):
        """Гнёзда умения — в порядке плана: по месту первого своего камня, камни гнезда — как записаны; срок на порядок не
        влияет; камень без части — сам себе гнездо; камни разных умений не смешиваются, камень без своего умения не
        двигается."""
        out = ladders.order(self.SOCKETS, STEPS)
        self.assertEqual(ids(out), ['sk', 'late', 'early', 'early-2', 'loose', 'undated', 'sk2', 'o1', 'o2', 'orphan'])
        # камни одного гнезда, записанные вразбивку, встают вместе — на место первого из них
        mixed = [{'id': 'sk', 'kind': 'skill', 'title': 'Умение'}, sup('a1', 'sk', 'a'), sup('b1', 'sk', 'b'),
                 sup('a2', 'sk', 'a'), {'id': 'gold', 'title': 'Золото'}, sup('b2', 'sk', 'b')]
        self.assertEqual(ids(ladders.order(mixed, STEPS)), ['sk', 'a1', 'a2', 'b1', 'gold', 'b2'])

    def test_old_build_keeps_the_order_it_was_shown_in(self):
        """Файл билда до плана по порядку (version 2): камни встают так, как их показывали по срокам (гнёзда — по первому
        сроку, замена — по сроку), сроков у них больше нет; записанные ступени уровня камня уходят; цели слота и прочие
        не трогаются; версия — новая. Новый файл (version 3) не переводится; повторный перевод ничего не меняет."""
        slot = stat('m1', 'minion', 1, 'b')
        goals = self.SOCKETS[:6] + [{'id': 'gem8', 'kind': 'gem', 'part': 'level', 'for': 'sk', 'title': '8', 'need': 'e'},
                                    slot] + self.SOCKETS[6:]
        build = {'version': 2, 'title': 'Билд', 'goals': goals}
        before = [dict(g) for g in goals]
        out = ladders.upgrade(build, STEPS)
        self.assertEqual(ids(out['goals']), ['sk', 'loose', 'early', 'early-2', 'late', 'undated', 'm1', 'sk2', 'o2', 'o1',
                                             'orphan'])
        self.assertEqual([g for g in out['goals'] if g.get('kind') == 'support' and 'need' in g], [])
        self.assertEqual((out['version'], out['title'], out['goals'][6]), (ladders.GEMS_BY_PLAN, 'Билд', slot))
        self.assertEqual(goals, before)                                  # исходный файл не меняется
        # в новом виде порядок плана держится: перевод уже не нужен
        self.assertIs(ladders.upgrade(out, STEPS), out)
        self.assertEqual(ids(ladders.order(out['goals'], STEPS)), ids(out['goals']))
        # файл без версии — тоже прежний; без целей — только новая версия; не словарь — как есть
        self.assertEqual(ids(ladders.upgrade({'goals': goals}, STEPS)['goals']), ids(out['goals']))
        self.assertEqual(ladders.upgrade({'version': 2}, STEPS), {'version': ladders.GEMS_BY_PLAN})
        self.assertIsNone(ladders.upgrade(None, STEPS))

    def test_tolerates_odd_input(self):
        self.assertIsNone(ladders.order(None, STEPS))
        self.assertEqual(ladders.order(['x', {'id': 'a', 'slot': 'w'}, 7], None), ['x', {'id': 'a', 'slot': 'w'}, 7])
        self.assertEqual(ladders.order([], STEPS), [])


def at_step(raw, step, gear=None):
    """Состояние «Игры» на шаге step: план в рабочем виде (core.norm_plan) и забег, переведённый на этот шаг."""
    plan, problems = core.norm_plan(raw)
    run = core.Run('t', 1000)
    run.moves = [{'ts': 1000, 'step': step}]
    run.gear = gear or {}
    return core.derive(plan, run, 2000), problems


class GameTest(unittest.TestCase):
    """«Игра» строит лесенку по маршруту, как бы цели ни лежали в файле (их случай: скипетр, уровень умений
    приспешников +1 к вознесению, +2 к Утцаалю, +3 к картам; +2 добавили последним)."""

    RAW = {'steps': STEPS,
           'slots': [{'id': 'w', 'name': 'Оружие', 'wear': [{'classes': ['Sceptre']}]}],
           'goals': [{'id': 'sc', 'slot': 'w', 'title': 'любой', 'any': True, 'need': 'a'},
                     stat('m1', 'minion', 1, 'a', use=None), stat('m3', 'minion', 3, 'd', use=None),
                     stat('m2', 'minion', 2, 'b', use=None)]}

    def minion(self, view):
        row = next(h for h in view['holders'] if h['id'].startswith('slot:w:'))
        return next(p for p in row['parts'] if p['key'] == 'minion')

    def test_late_rung_is_the_one_the_route_asks_for(self):
        """После шага «+2» с +1 на скипетре дальше — «от 2» с опозданием, а не «от 3»."""
        view, problems = at_step(self.RAW, 'c', {'w/': {'minion': 1}})
        self.assertEqual(problems, [])
        p = self.minion(view)
        self.assertEqual(p['chain'], ['m1', 'm2', 'm3'])
        self.assertEqual((p['have']['id'], p['next']['id'], p['next']['urgency'], p['next']['needName']),
                         ('m1', 'm2', 'overdue', 'b'))

    def test_worn_rung_is_the_highest_one(self):
        """С +3 на скипетре надета ступень «от 3»: последняя по маршруту, а не последняя в файле."""
        view, _ = at_step(self.RAW, 'd', {'w/': {'minion': 3}})
        p = self.minion(view)
        self.assertEqual((p['have']['id'], p['next'], p['gap']), ('m3', None, 0))

    def test_socket_numbers_on_the_page_follow_the_plan(self):
        """Места камней поддержки на странице и «гнездо N» в плане умения — в порядке плана, а не по срокам."""
        raw = {'steps': STEPS, 'slots': [],
               'goals': [{'id': 'sk', 'kind': 'skill', 'title': 'Умение', 'need': 'a'},
                         sup('late', 'sk', 'p', 'c'), sup('early', 'sk', 'q', 'b'), sup('early-2', 'sk', 'q', 'e')]}
        view, problems = at_step(raw, 'a')
        self.assertEqual(problems, [])
        row = next(h for h in view['holders'] if h['id'] == 'skill:sk')
        self.assertEqual([p['chain'] for p in row['parts']], [['late'], ['early', 'early-2']])
        self.assertEqual([(t['where'], t['id']) for t in row['timeline'] if t['id'] != 'sk'],
                         [('гнездо 2', 'early'), ('гнездо 1', 'late'), ('гнездо 2', 'early-2')])


if __name__ == '__main__':
    unittest.main()
