# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Строка руки в окне сравнения (handrow): какой список плана судит предмет, когда план уже ждёт другого, и когда надетое
перекладывают во вторую руку, а не снимают. Программу целиком с тем же правилом проверяют test_server и test_pobcount.

Запуск: python -X utf8 -m unittest planner.test_handrow"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gamedata  # noqa: E402
import handrow  # noqa: E402
import hands  # noqa: E402

CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
HAVE = bool(CAT and CAT.get('hands'))

# Скипетр со щитом, с шага s3 — копьё со скипетром во второй руке, с s6 — посох, о второй руке план молчит
PLAN = {'steps': [{'id': 's%d' % n} for n in range(8)], 'goals': [{'id': 'g', 'slot': 'offhand', 'title': 'щит'},
                                                                 {'id': 'h', 'slot': 'offhand', 'title': 'скипетр', 'use': 's3'}],
        'hands': {'main': 'weapon', 'off': 'offhand'},
        'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'classes': ['Sceptre']}, {'from': 's3', 'classes': ['Spear']}, {'from': 's6', 'classes': ['Staff']}]},
                  {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'classes': ['CrestShield']}, {'from': 's3', 'classes': ['Sceptre']},
                                                                  {'from': 's6', 'classes': ['CrestShield', 'Focus', 'Sceptre']}]}]}
LISTS = ((0, {'weapon': {'order': ['spirit'], 'sum': ['minion_level']}, 'offhand': {'order': ['life'], 'sum': ['block', 'int'], 'tie': ['es']}}),
         (3, {'weapon': {'sum': ['weapon_damage', 'dex']}, 'offhand': {'order': ['minion_level'], 'sum': ['ally_damage'], 'tie': ['mana']}}),
         (6, {'weapon': {'sum': ['spell_level']}, 'offhand': {}}))


def step(n):
    """Билд шага n, каким его видит сравнение: списки слотов, их пороги и какие базы судят."""
    lists = next(got for a, got in reversed(LISTS) if a <= n)
    kind = lambda s: next(w['classes'][0] for w in reversed(next(x for x in PLAN['slots'] if x['id'] == s)['wear']) if int(w.get('from', 's0')[1:]) <= n)     # noqa: E731
    return {'lists': {s: {g: [{'id': i} for i in got.get(g) or ()] for g in ('order', 'sum', 'tie')} for s, got in lists.items()},
            'floors': {'weapon/': ['пороги оружия %d' % n], 'offhand/': ['пороги второй %d' % n]},
            'slots': [{'id': s, 'gear': kind(s), 'specs': [(kind(s), n)]} for s in ('weapon', 'offhand')]}


def ids(at, slot):
    return {g: [x['id'] for x in rows] for g, rows in at['lists'][slot].items() if rows}


class ListTest(unittest.TestCase):
    def judged(self, pos, cls, had, left=None, slot='weapon'):
        at = step(pos)
        got = handrow.judged(PLAN, at, pos, slot, 'offhand' if slot == 'weapon' else 'weapon', cls, had, left, step)
        return None if got is at else (ids(got, slot), got['floors'][slot + '/'], next(s for s in got['slots'] if s['id'] == slot))

    def test_periods(self):
        rows = handrow.periods(PLAN, 'weapon')
        self.assertEqual(rows, [(0, 2, frozenset({'Sceptre'})), (3, 5, frozenset({'Spear'})), (6, 7, frozenset({'Staff'}))])
        self.assertEqual([sorted(handrow.expected(rows, n)) for n in (0, 4, 7)], [['Sceptre'], ['Spear'], ['Staff']])
        self.assertEqual([handrow.nearest(rows, n, 'Sceptre') for n in (1, 4, 7)], [None, 2, 2])         # сейчас, прошедший — его последний шаг
        self.assertEqual([handrow.nearest(rows, n, 'Staff') for n in (0, 7)], [6, None])                 # будущий — его первый шаг
        self.assertIsNone(handrow.nearest(rows, 4, 'Wand'))
        # место, о котором план молчит (slotwear.silent): игра пускает туда многое, но автор никого не ждёт
        quiet = dict(PLAN, slots=[dict(s, place=True) for s in PLAN['slots']])
        self.assertEqual([(a, b) for a, b, _c in handrow.periods(quiet, 'offhand')], [(0, 2), (3, 5)])

    def test_the_list_of_the_slot(self):
        """Слот ждёт класса нового или надетого — судит его же список."""
        self.assertIsNone(self.judged(1, 'Sceptre', 'Sceptre'))
        self.assertIsNone(self.judged(1, 'Spear', 'Sceptre'))           # копьё раньше срока: надет скипетр, которого план ждёт
        self.assertIsNone(self.judged(4, 'Spear', 'Spear'))

    def test_the_list_of_the_other_hand(self):
        """План ждёт копьё, а скипетр — уже во второй руке: скипетр против скипетра меряют как скипетры — списком, порогами и базами
        второй руки."""
        got, floors, seat = self.judged(4, 'Sceptre', 'Sceptre')
        self.assertEqual(got, {'order': ['minion_level'], 'sum': ['ally_damage'], 'tie': ['mana']})
        self.assertEqual((floors, seat['id'], seat['gear'], seat['specs']), (['пороги второй 4'], 'weapon', 'Sceptre', [('Sceptre', 4)]))

    def test_the_list_of_another_time(self):
        """Такой предмет план не ждёт сейчас ни в одной руке: список — слота в ближайшем периоде, где его носят."""
        self.assertEqual(self.judged(4, 'CrestShield', 'CrestShield', slot='offhand')[0], {'order': ['life'], 'sum': ['block', 'int'], 'tie': ['es']})
        self.assertIsNone(self.judged(4, 'Wand', 'Wand'))               # жезлов в плане нет: судит список слота
        early = self.judged(1, 'Staff', 'Staff')
        self.assertEqual((early[0], early[2]['gear']), ({'sum': ['spell_level']}, 'Staff'))

    def test_what_leaves(self):
        """Со щитом герой теряет его защиту: прочие статы — прежнего билда, в счёт не идут. Чего план ждёт сейчас, у того весь список."""
        self.assertEqual(self.judged(4, 'Spear', None, 'CrestShield')[0], {'sum': ['weapon_damage', 'dex', 'life', 'block'], 'tie': ['es']})
        got, floors, seat = self.judged(4, 'Spear', 'Sceptre')
        self.assertEqual(got, {'order': ['minion_level'], 'sum': ['weapon_damage', 'dex', 'ally_damage'], 'tie': ['mana']})
        self.assertEqual((floors, seat['gear']), (['пороги оружия 4', 'пороги второй 4'], 'Spear'))
        self.assertIsNone(self.judged(4, 'Spear', None, 'Quiver'))

    def test_a_plan_with_one_list(self):
        at = {'stats': [{'id': 'life'}], 'slots': []}
        self.assertIs(handrow.judged(PLAN, at, 4, 'weapon', 'offhand', 'Sceptre', 'Sceptre', None, step), at)


@unittest.skipUnless(HAVE, 'каталог данных игры без правил рук')
class MoveTest(unittest.TestCase):
    """Когда надетое в основной руке перекладывают во вторую (Rows.moving)."""
    one = staticmethod(lambda cls, name: {'cls_id': cls, 'name': name, 'base': name, 'tags': [], 'rarity': 'rare'})

    def moving(self, pos, item, main, off=None, closed=()):
        worn = {k: {'item': x} for k, x in (('weapon/', main), ('offhand/', off)) if x}
        rows = handrow.Rows(CAT, step(pos), PLAN, pos, step, worn, {'weapon': 'weapon/', 'offhand': 'offhand/'}, hands.Rules(CAT, PLAN['hands']), None, closed)
        got = rows.moving(item)
        return got and tuple(x and x['name'] for x in got)

    def test_when_it_moves(self):
        sceptre, shield, spear = self.one('Sceptre', 'скипетр'), self.one('CrestShield', 'щит'), self.one('Spear', 'копьё')
        self.assertEqual(self.moving(4, spear, sceptre, shield), ('скипетр', 'щит'))       # план ждёт скипетр во второй руке
        self.assertIsNone(self.moving(1, spear, sceptre, shield))                          # ещё не ждёт: копьё встанет и к щиту
        self.assertEqual(self.moving(1, spear, sceptre), ('скипетр', None))                # вторая рука пуста
        self.assertEqual(self.moving(4, self.one('Wand', 'жезл'), sceptre, shield), ('скипетр', 'щит'))

    def test_when_it_does_not(self):
        sceptre, spear, knife = self.one('Sceptre', 'скипетр'), self.one('Spear', 'копьё'), self.one('Dagger', 'кинжал')
        self.assertIsNone(self.moving(4, self.one('Sceptre', 'другой'), sceptre))          # два скипетра парой не носят
        self.assertIsNone(self.moving(4, self.one('Staff', 'посох'), sceptre))             # двуручное — без пары
        self.assertIsNone(self.moving(4, knife, self.one('Dagger', 'другой')))             # кинжал ко второму кинжалу кладут и так: во вторую руку
        self.assertIsNone(self.moving(4, sceptre, spear))                                  # копьё во второй руке не держат
        self.assertIsNone(self.moving(4, spear, None, sceptre))                            # основная пуста: перекладывать нечего
        self.assertIsNone(self.moving(4, spear, sceptre, spear))                           # предмет уже лежит там
        self.assertIsNone(self.moving(4, spear, sceptre, closed={'offhand'}))              # место закрыто


if __name__ == '__main__':
    unittest.main()
