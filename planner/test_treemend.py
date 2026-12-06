# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Клики дерева, которые лог записал, а игра не применила (core.TreeMend): узел «снят» по логу, а в игре стоит.
Запуск: python -m unittest planner.test_treemend"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core  # noqa: E402
import server  # noqa: E402
import wearcheck  # noqa: E402

# s — старт класса; a — b — c — d — цепочка от старта; e висит на c, f — на a, x — на b, y — на f;
# g — далеко, ни с чем из этого не связан
NEAR = {'s': {'a'}, 'a': {'s', 'b', 'f'}, 'b': {'a', 'c', 'x'}, 'c': {'b', 'd', 'e'}, 'd': {'c'}, 'e': {'c'},
        'f': {'a', 'y'}, 'x': {'b', 'y'}, 'y': {'x', 'f'}, 'g': set()}


def click(op, nid, ts):
    return {'type': 'passive', 'ts': ts, 'op': op, 'id': nid, 'name': nid.upper()}


def run(*events):
    """Что уходит в забег: события после поправки, по порядку — (op, id, поправлено ли)."""
    m = core.TreeMend(NEAR, {'s': [7, 7, 15]})
    out = []
    for e in events:
        out += m.feed(e)
    return [(e['op'], e['id'], bool(e.get('mend'))) if e.get('type') == 'passive' else (e['type'],) for e in out], m


class MendTest(unittest.TestCase):
    def test_a_refund_never_applied_comes_back(self):
        """Узел пометили к возврату (строка «снято») и «Применить» не нажали — в игре он стоит. Следующий узел за ним
        игра дала взять — значит, он взят: лог возвращает его перед этим кликом, под тем же именем."""
        got, m = run(click('take', 'a', 1), click('take', 'b', 2), click('drop', 'b', 3), click('take', 'c', 9))
        self.assertEqual(got, [('take', 'a', False), ('take', 'b', False), ('drop', 'b', False),
                               ('take', 'b', True), ('take', 'c', False)])
        self.assertEqual(m.taken, {'a', 'b', 'c'})

    def test_an_applied_refund_stays_gone(self):
        """Возврат применили: дальше берут узлы, которые держатся и без снятого, — ничего не возвращается."""
        got, _ = run(click('take', 'a', 1), click('take', 'b', 2), click('drop', 'b', 3), click('take', 'f', 9))
        self.assertNotIn(True, [g[2] for g in got])

    def test_a_whole_click_comes_back(self):
        """Клик метит ветку целиком — строки пачкой в одну секунду; отмена возвращает её целиком. Возвращается вся
        пачка, по порядку, в каком узлы можно взять (каждый рядом со взятым), хотя пути нужна только её часть."""
        got, m = run(click('take', 'a', 1), click('take', 'b', 2), click('take', 'c', 3), click('take', 'd', 4),
                     click('drop', 'd', 7), click('drop', 'c', 7), click('drop', 'b', 7), click('take', 'e', 20))
        self.assertEqual([g[1] for g in got if g[2]], ['b', 'c', 'd'])
        self.assertEqual(m.taken, {'a', 'b', 'c', 'd', 'e'})

    def test_separate_clicks_are_separate(self):
        """Две пометки разными кликами: доказано правилом игры только то, без чего узел не взять; другой клик мог быть
        применён — он не возвращается."""
        got, _ = run(click('take', 'a', 1), click('take', 'b', 2), click('take', 'f', 3), click('drop', 'f', 5),
                     click('drop', 'b', 6), click('take', 'c', 9))
        self.assertEqual([g[1] for g in got if g[2]], ['b'])

    def test_at_equal_length_the_later_refund_comes_back(self):
        """Узел y можно было взять и через x (снят раньше), и через f (снят позже): возвращается снятый позже —
        поздние пометки и есть те, что не применили."""
        got, _ = run(click('take', 'a', 1), click('take', 'b', 2), click('take', 'x', 3), click('take', 'f', 4),
                     click('drop', 'x', 5), click('drop', 'f', 6), click('take', 'y', 9))
        self.assertEqual([g[1] for g in got if g[2]], ['f'])

    def test_the_clicked_node_of_a_returned_click_is_taken_once(self):
        """Взят снова узел из отменённой пачки: остальное из пачки возвращается, а сам он — своим кликом, один раз."""
        got, m = run(click('take', 'a', 1), click('take', 'b', 2), click('take', 'c', 3),
                     click('drop', 'c', 5), click('drop', 'b', 5), click('drop', 'a', 5), click('take', 'c', 9))
        self.assertEqual(got[-3:], [('take', 'a', True), ('take', 'b', True), ('take', 'c', False)])
        self.assertEqual(m.dropped, {})

    def test_nothing_to_prove_nothing_changes(self):
        """Узел без взятых соседей, а снятых рядом нет (дерево героя началось до лога, узел без связи — самоцвет) —
        поправлять нечем."""
        got, _ = run(click('take', 'a', 1), click('drop', 'a', 2), click('take', 'g', 3), click('take', 'd', 4))
        self.assertNotIn(True, [g[2] for g in got])

    def test_other_trees_and_other_heroes_are_not_mended(self):
        """Узлы атласа и восхождения — свои деревья; после строки уровня с другим именем или гибели героя клики
        забега уже не его — не поправляются."""
        got, _ = run(click('take', 'a', 1), click('take', 'AtlasX', 2), click('drop', 'AscendancyY', 3))
        self.assertNotIn(True, [g[2] for g in got])
        lvl = lambda name: {'type': 'level', 'ts': 1, 'name': name, 'cls': 'Чародейка', 'level': 5}   # noqa: E731
        for other in (lvl('Другой'), {'type': 'death', 'ts': 5, 'name': 'Проба'}):
            got, m = run(lvl('Проба'), click('take', 'a', 2), click('take', 'b', 3), click('drop', 'b', 4), other,
                         click('take', 'c', 9))
            self.assertTrue(m.blind)
            self.assertNotIn(True, [g[2] for g in got if len(g) > 1])
        got, m = run(lvl('Проба'), click('take', 'a', 2), click('take', 'b', 3), click('drop', 'b', 4), lvl('Проба'),
                     click('take', 'c', 9))
        self.assertIn(('take', 'b', True), got)


# Их случай 2 декабря в малом: перекачка, гнездо снято только в логе, следующий узел за ним взят.
# Узлы — настоящие, из данных дерева: старт ведьмы и чародейки → energy_shield15 → 14 → 21 → 27.
LOG = [
    '2026/12/02 10:00:00 1 a [DEBUG Client 1] Generating level 1 area "G1_1" with seed 1',
    '2026/12/02 10:00:00 1 a [INFO Client 1] [SCENE] Set Source [The Riverbank]',
] + ['2026/12/02 10:0%d:00 1 a [INFO Client 1] : Проба (Чародейка) достигает %d уровня' % (n, n) for n in range(2, 7)] + [
    '2026/12/02 10:10:0%d 1 a [INFO Client 1] Successfully allocated passive skill id: %s, name: Энергетический щит' % (i, n)
    for i, n in enumerate(['energy_shield15', 'energy_shield14', 'energy_shield21'])
] + [
    '2026/12/02 10:10:09 1 a [INFO Client 1] Successfully unallocated passive skill id: energy_shield21, name: Энергетический щит',
    '2026/12/02 10:10:30 1 a [INFO Client 1] Successfully allocated passive skill id: energy_shield27, name: Энергетический щит',
]
PLAN = {'steps': [{'id': 'riverbank', 'zone': 'G1_1', 'name': 'Берег реки'}], 'goals': [],
        'stages': [{'id': 'start', 'name': 'Начало', 'tree': 'es'}],
        'tree': {'phases': [{'id': 'es', 'name': 'Энергощит', 'nodes': [
            {'id': n, 'name': 'Энергетический щит'} for n in ('energy_shield15', 'energy_shield14', 'energy_shield21',
                                                            'energy_shield27')]}]}}


class AppTest(unittest.TestCase):
    def start(self, lines):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'Client.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        (root / 'plan.json').write_text(json.dumps(PLAN, ensure_ascii=False), encoding='utf-8')
        app = server.App(root / 'Client.txt', root / 'plan.json', root / 'runs')
        with app.cond:
            app.load_plan()
            app.poll_log(initial=True)
            app.attach_run()
        return app

    def test_the_game_rule_gives_back_what_the_log_dropped(self):
        """Новый герой 6-го уровня (5 очков) взял три узла, третий пометил к возврату и не применил, потом взял
        четвёртый — за третьим. По логу три снятых и взятых вперемешку, по игре — четыре узла подряд и одно
        свободное очко: так и считает программа, и на странице, и в счёте атрибутов."""
        app = self.start(LOG)
        self.assertEqual(wearcheck.taken(app.run.events)[0],
                         ['energy_shield15', 'energy_shield14', 'energy_shield21', 'energy_shield27'])
        back = [e for e in app.run.events if e.get('mend')]
        self.assertEqual([(e['id'], e['name']) for e in back], [('energy_shield21', 'Энергетический щит')])
        t = app.view()['tree']
        self.assertEqual((t['free'], t['taken'], t['have'][-1]), (1, 4, 'energy_shield27'))
        self.assertEqual(t['next'], [])          # «брать дальше» не предлагает узел, который уже стоит

    def test_an_applied_refund_is_left_alone(self):
        """Возврат применили и взяли узел с другой стороны от старта — забег как в логе."""
        lines = LOG[:-1] + ['2026/12/02 10:10:30 1 a [INFO Client 1] Successfully allocated passive skill id: spells18, name: Урон чарами']
        app = self.start(lines)
        self.assertEqual(wearcheck.taken(app.run.events)[0], ['energy_shield15', 'energy_shield14', 'spells18'])
        self.assertFalse([e for e in app.run.events if e.get('mend')])


if __name__ == '__main__':
    unittest.main()
