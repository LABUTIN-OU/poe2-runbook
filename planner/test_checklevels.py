# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка билда — единое место, где видно, насколько чисто сделан план (2026-12-02): неточность плана, которую исправит
автор, — «надо править» (в счёте вкладки «Билд»); «к сведению» — только чего не знает программа и черновики.

Руки (сборка 70): проверка судит только то, чего в игре не надеть. Классы периода носят по очереди, а не все сразу —
их пары не судим; замечание — когда пары у периодов рук нет вовсе или к шагу план ждёт в обеих руках то, что вместе не
надеть.

Запуск: python -X utf8 -m unittest planner.test_checklevels"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import buildcheck  # noqa: E402
import gamedata  # noqa: E402

CAT = gamedata.load(HERE.parent / 'catalog' / 'data')
STEPS = [{'id': 'a', 'name': 'Начало'}, {'id': 'b', 'name': 'Середина'}, {'id': 'c', 'name': 'Конец'}]


def plan(main, off, goals=()):
    return {'steps': STEPS, 'goals': list(goals), 'hands': {'main': 'weapon', 'off': 'offhand'},
            'slots': [{'id': 'weapon', 'name': 'Оружие', 'wear': [{'from': None, 'classes': main}]},
                      {'id': 'offhand', 'name': 'Вторая рука', 'wear': [{'from': None, 'classes': off}]}]}


def item(gid, slot, title, need=None, **more):
    return dict({'id': gid, 'slot': slot, 'title': title}, **({'need': need} if need else {}), **more)


@unittest.skipUnless(CAT and CAT.get('hands'), 'в каталоге нет правил рук')
class HandsTest(unittest.TestCase):
    def found(self, p):
        return buildcheck.hand_findings(CAT, p)

    def test_classes_of_a_period_are_worn_in_turn(self):
        # их план (2026-12-02): в «Оружии» до Восхождения — скипетр или жезл, во второй руке — скипетр. Скипетр носят в
        # основной руке, пока не пришёл жезл, потом — во второй: пара жезл + скипетр бывает, замечания нет
        goals = [item('any', 'weapon', 'любое', 'a', any=True), item('wand', 'weapon', 'Жезлы (Wand)', 'b'),
                 item('sceptre', 'offhand', 'Скипетры (Sceptre)', 'b')]
        self.assertEqual(self.found(plan(['Sceptre', 'Wand'], ['Sceptre'], goals)), [])
        self.assertEqual(self.found(plan(['Sceptre', 'Wand'], ['Sceptre'])), [])
        # их же план часом раньше (резервная копия 18:47): к шагу в обеих руках — скипетры; так не надеть
        goals[1] = item('sceptre-main', 'weapon', 'Скипетры (Sceptre)', 'b')
        got = self.found(plan(['Sceptre', 'Wand'], ['Sceptre'], goals))
        self.assertEqual([(f['goal'], f['what'], f['detail']) for f in got],
                         [('sceptre-main', 'Оружие: Скипетры (Sceptre)', 'Скипетры парой не носят'),
                          ('sceptre', 'Вторая рука: Скипетры (Sceptre)', 'Скипетры парой не носят')])

    def test_no_pair_at_all_is_to_fix(self):
        # ни один класс второй руки не встаёт ни при одном классе основной — вторая рука в эти шаги не наденется вовсе
        got = self.found(plan(['Sceptre'], ['Sceptre']))
        self.assertEqual([(f['level'], f['text'], f['where']) for f in got],
                         [('bad', 'Оружие [Скипетры] и Вторая рука [Скипетры] вместе не надеть', 'шаги «Начало» — «Конец»')])
        self.assertEqual(got[0]['detail'], 'Скипетры парой не носят')
        got = self.found(plan(['Crossbow', 'Staff'], ['CrestShield']))
        self.assertEqual(got[0]['detail'], 'оружие двуручное')

    def test_goals_due_together_that_cannot_be_worn_together(self):
        # к шагу «Середина» план ждёт самострел в основной руке и щит во второй: вместе не надеть — замечание у обеих
        # целей, одной строкой (тот же текст и шаги)
        goals = [item('xbow', 'weapon', 'Самострелы (Crossbow)', 'a'), item('shield', 'offhand', 'Гербовые щиты (CrestShield)', 'b')]
        got = self.found(plan(['Crossbow', 'Wand'], ['CrestShield'], goals))
        self.assertEqual([(f['level'], f['goal'], f['what']) for f in got],
                         [('bad', 'xbow', 'Оружие: Самострелы (Crossbow)'), ('bad', 'shield', 'Вторая рука: Гербовые щиты (CrestShield)')])
        self.assertEqual({(f['text'], f['where'], f['detail']) for f in got},
                         {('Оружие [Самострелы] и Вторая рука [Гербовые щиты] вместе не надеть', 'шаги «Середина» — «Конец»',
                           'оружие двуручное')})
        # следующий предмет основной руки можно надеть и раньше его срока: жезл к «Концу» сменит самострел уже к
        # «Середине» — пара жезл + щит бывает, замечания нет
        goals.append(item('wand', 'weapon', 'Жезлы (Wand)', 'c'))
        self.assertEqual(self.found(plan(['Crossbow', 'Wand'], ['CrestShield'], goals)), [])

    def test_goal_is_named_with_its_slot(self):
        # «любое» основной руки — самострел или лук; во второй руке к «Середине» план ждёт щит: при двуручном его не
        # надеть (с луком пара бывает только у колчана). Цель — с названием слота: «любое» само не скажет, о какой руке
        # речь
        goals = [item('any', 'weapon', 'любое', 'a', any=True), item('shield', 'offhand', 'Гербовые щиты (CrestShield)', 'b')]
        got = self.found(plan(['Crossbow', 'Bow'], ['Quiver', 'CrestShield'], goals))
        self.assertEqual([(f['goal'], f['what']) for f in got],
                         [('any', 'Оружие: любое'), ('shield', 'Вторая рука: Гербовые щиты (CrestShield)')])
        self.assertEqual({(f['text'], f['where']) for f in got},
                         {('Оружие [Самострелы, Луки] и Вторая рука [Гербовые щиты] вместе не надеть', 'шаги «Середина» — «Конец»')})
        # к последнему шагу — словами одного шага
        goals[1]['need'] = 'c'
        self.assertEqual({f['where'] for f in self.found(plan(['Crossbow', 'Bow'], ['Quiver', 'CrestShield'], goals))},
                         {'шаг «Конец»'})


if __name__ == '__main__':
    unittest.main()
