# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки catalog/insert_acts.py: новые разделы сюжета шаблона — в свой план.

    python -X utf8 -m unittest catalog.test_insert_acts
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import core  # noqa: E402
import insert_acts  # noqa: E402
import planlib  # noqa: E402
import routeplan  # noqa: E402

AREAS = {'G1_1': {}, 'G4_1': {}, 'G4_9': {'waypoint': True, 'links': ['G5_1']}, 'G5_1': {'waypoint': True},
         'G5_2': {'waypoint': True},
         'G6_1': {}, 'P1_1': {'waypoint': True}, 'G_Endgame_Town': {'waypoint': True, 'town': True}}
TEMPLATE = {'steps': [{'id': 'a4', 'zone': 'G4_9', 'name': 'A4'}, {'id': 'a5', 'zone': 'G5_1', 'name': 'A5'},
                      {'id': 'a5b', 'zone': 'G5_2', 'name': 'A5b'}, {'id': 'a6', 'zone': 'G6_1', 'name': 'A6'},
                      {'id': 'i1', 'zone': 'P1_1', 'name': 'I1'}, {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'M'}],
            'goals': [{'id': 'boss-x', 'need': 'a5'}, {'id': 'q-ref', 'need': 'a6', 'ref': 'mech'},
                      {'id': 'boss-i', 'need': 'i1'}, {'id': 'boss-y', 'need': 'a5b'}]}
PLAN = {'steps': [{'id': 'start', 'zone': 'G1_1', 'name': 'S'}, {'id': 'mid', 'zone': 'G4_1', 'name': 'Mid'},
                  {'id': 'a5', 'zone': 'G4_9', 'name': 'Plan own a5'}, {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'M'},
                  {'id': 'maps-65', 'level': 65, 'name': 'Maps 65'}],
        'goals': [{'id': 'g-start', 'need': 'start'}, {'id': 'q-ref', 'need': 'mid'}, {'id': 'g-maps', 'need': 'maps'}]}


class MergeTest(unittest.TestCase):
    def test_new_acts_go_before_maps(self):
        """Акты 5–6 (их в плане нет, они после его последнего акта) — перед первым шагом карт, в порядке шаблона;
        интерлюдии — нет; id автора не меняются: новому шагу с занятым id — «-2»."""
        res = insert_acts.merge(PLAN, TEMPLATE, AREAS, {'boss-x'})
        self.assertEqual([s['id'] for s in res['steps']], ['start', 'mid', 'a5', 'a5-2', 'a5b', 'a6', 'maps', 'maps-65'])
        rep = res['report']
        self.assertEqual([(b['section'], b['steps'], b['after'], b['before']) for b in rep['blocks']],
                         [('Акт 5', ['a5-2', 'a5b'], 'a5', 'maps'), ('Акт 6', ['a6'], 'a5b', 'maps')])
        self.assertEqual(rep['skipped'], ['Интерлюдия 1'])
        # шаг перед блоком называет точку перехода первой зоны блока (она там есть); город и зона без точки — нет
        self.assertEqual(rep['touched'], [('a5', 'G5_1')])
        self.assertEqual(res['steps'][2]['touch'], [{'zone': 'G5_1'}])
        self.assertNotIn('touch', PLAN['steps'][2])                      # план, который передали, не меняется
        # цели: ссылка на справочник по своему id, занятому целью билда, — не переносится; цель с ref — «-2»; новые
        # цели — за последней целью плана на шагах до блока
        self.assertEqual(rep['goalsSkipped'], ['boss-x'])
        self.assertIn(('q-ref', 'q-ref-2'), rep['renamed'])
        self.assertEqual([(g['id'], g['need']) for g in res['goals']],
                         [('g-start', 'start'), ('q-ref', 'mid'), ('boss-y', 'a5b'), ('q-ref-2', 'a6'), ('g-maps', 'maps')])

    def test_chosen_acts_and_interludes(self):
        res = insert_acts.merge(PLAN, TEMPLATE, AREAS, acts={6})
        self.assertEqual([s['id'] for s in res['steps']], ['start', 'mid', 'a5', 'a6', 'maps', 'maps-65'])
        self.assertEqual(res['report']['skipped'], ['Акт 5', 'Интерлюдия 1'])
        res = insert_acts.merge(PLAN, TEMPLATE, AREAS, interludes=True)
        self.assertEqual([s['id'] for s in res['steps']],
                         ['start', 'mid', 'a5', 'a5-2', 'a5b', 'a6', 'i1', 'maps', 'maps-65'])
        # между шагами шаблона (a6 → i1) точки — как в шаблоне: инструмент их не добавляет
        self.assertEqual(res['report']['touched'], [('a5', 'G5_1')])

    def test_no_waypoint_for_a_zone_that_is_not_next_door(self):
        """Точка перехода на стыке — только к соседней зоне (связи данных игры): между актами связи нет — точки нет."""
        areas = dict(AREAS, G4_9={'waypoint': True, 'links': ['G4_1']})
        res = insert_acts.merge(PLAN, TEMPLATE, areas, {'boss-x'})
        self.assertEqual(res['report']['touched'], [])
        self.assertNotIn('touch', res['steps'][2])
        self.assertEqual([s['id'] for s in res['steps']], ['start', 'mid', 'a5', 'a5-2', 'a5b', 'a6', 'maps', 'maps-65'])

    def test_named_template_steps_stay_out(self):
        """--skip: названные шаги шаблона (шаг события в конце раздела) и их цели в план не идут; отчёт их называет."""
        res = insert_acts.merge(PLAN, TEMPLATE, AREAS, skip={'a5b', 'нет-такого'})
        self.assertEqual([s['id'] for s in res['steps']], ['start', 'mid', 'a5', 'a5-2', 'a6', 'maps', 'maps-65'])
        self.assertEqual(res['report']['left'], ['a5b'])
        self.assertNotIn('boss-y', [g['id'] for g in res['goals']])
        self.assertEqual([(b['section'], b['steps']) for b in res['report']['blocks']],
                         [('Акт 5', ['a5-2']), ('Акт 6', ['a6'])])

    def test_nothing_to_insert(self):
        """Всё, что есть в шаблоне после последнего раздела плана, в плане уже есть — маршрут как был."""
        res = insert_acts.merge(TEMPLATE, TEMPLATE, AREAS, interludes=True)
        self.assertEqual((res['steps'], res['goals'], res['report']['blocks']), (TEMPLATE['steps'], TEMPLATE['goals'], []))

    def test_section_ranks_like_the_program(self):
        """Места разделов — как у core.step_acts: возврат и шаг события — в разделе шага перед ними."""
        steps = [{'zone': 'G1_1'}, {'zone': 'G4_1'}, {'zone': 'G2_13'}, {'event': 'ascend3'}, {'zone': 'P1_1'},
                 {'level': 65}]
        self.assertEqual(insert_acts.section_ranks(steps), [1, 4, 4, 4, core.RANK_INTERLUDE, core.RANK_MAPS])


@unittest.skipUnless((ROOT / 'catalog' / 'data' / 'current.txt').is_file(), 'нет каталога данных игры')
class RealTemplateTest(unittest.TestCase):
    def test_cut_sections_come_back_as_in_the_template(self):
        """План из шаблона кампании без разделов сюжета (интерлюдий — в шаблоне 0.5; актов 5–6 — в шаблоне 1.0, где
        интерлюдий нет): инструмент возвращает их шагами шаблона на их места — программа принимает маршрут (как при
        сохранении в редакторе), и шаги плана = шаги шаблона знак в знак; план и билд не трогаются, черновик — в --out."""
        text = (ROOT / 'knowledge' / planlib.TEMPLATE).read_bytes().decode('utf-8-sig')
        tpl = json.loads(text)
        titles = [str(t) for t in core.step_acts(tpl['steps'])]
        interludes = any(t.startswith('Интерлюдия') for t in titles)
        gone = [t for t in dict.fromkeys(titles) if (t.startswith('Интерлюдия') if interludes else t in ('Акт 5', 'Акт 6'))]
        cut = {s['id'] for s, t in zip(tpl['steps'], titles) if t in gone}
        self.assertTrue(cut)
        route = routeplan.render(text, {'steps': [s for s in tpl['steps'] if s['id'] not in cut],
                                        'goals': [g for g in tpl['goals'] if g.get('need') not in cut]})
        with tempfile.TemporaryDirectory() as tmp:
            pid = planlib.create(Path(tmp) / 'plans', 'Проба', route, planlib.empty_build('Проба', tpl.get('id')),
                                 planlib.TEMPLATE_GROUPS, {'template': 'campaign'})
            folder = Path(tmp) / 'plans' / pid
            before = {p.name: p.read_bytes() for p in folder.iterdir()}
            code = insert_acts.main(['--plan', str(folder), '--out', str(Path(tmp) / 'out')]
                                    + (['--interludes'] if interludes else []))
            self.assertIn(code, (0, 1))                 # 1 — новые замечания «Проверки билда» (выбор награды интерлюдий)
            got = json.loads((Path(tmp) / 'out' / 'route.json').read_text(encoding='utf-8'))
            self.assertEqual(got['steps'], tpl['steps'])
            self.assertEqual(sorted(g['id'] for g in got['goals']), sorted(g['id'] for g in tpl['goals']))
            self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)    # сам план не тронут
            self.assertIn('Вставлено %s' % gone[0], (Path(tmp) / 'out' / 'report.txt').read_text(encoding='utf-8'))
            # ничего не вставлять — нечего и писать (интерлюдии — только с ключом; акт, который в плане есть, — не блок)
            self.assertEqual(insert_acts.main(['--plan', str(folder), '--out', str(Path(tmp) / 'none')]
                                              + ([] if interludes else ['--acts', '4'])), 0)
            self.assertFalse((Path(tmp) / 'none').exists())

    def test_goals_of_records_gone_from_the_game_are_dropped_on_request(self):
        """План прежней версии игры держит цель-ссылку на запись справочника, которой в игре больше нет: программа
        такой маршрут не принимает (ничего не записано); с ключом --drop-gone цель уходит, отчёт её называет, шаги и
        прочие цели — как были."""
        text = (ROOT / 'knowledge' / planlib.TEMPLATE).read_bytes().decode('utf-8-sig')
        tpl = json.loads(text)
        titles = [str(t) for t in core.step_acts(tpl['steps'])]
        last = [t for t in dict.fromkeys(titles) if t.startswith('Акт')][-1]
        cut = {s['id'] for s, t in zip(tpl['steps'], titles) if t == last}
        steps = [s for s in tpl['steps'] if s['id'] not in cut]
        goals = [g for g in tpl['goals'] if g.get('need') not in cut] + [{'id': 'boss-nobody', 'need': steps[0]['id']}]
        route = routeplan.render(text, {'steps': steps, 'goals': goals})
        with tempfile.TemporaryDirectory() as tmp:
            pid = planlib.create(Path(tmp) / 'plans', 'Проба', route, planlib.empty_build('Проба', tpl.get('id')),
                                 planlib.TEMPLATE_GROUPS, {'template': 'campaign'})
            folder = Path(tmp) / 'plans' / pid
            before = {p.name: p.read_bytes() for p in folder.iterdir()}
            self.assertEqual(insert_acts.main(['--plan', str(folder), '--out', str(Path(tmp) / 'refused')]), 1)
            self.assertFalse((Path(tmp) / 'refused' / 'route.json').exists())      # программа маршрут не приняла
            code = insert_acts.main(['--plan', str(folder), '--drop-gone', '--out', str(Path(tmp) / 'out')])
            self.assertIn(code, (0, 1))
            got = json.loads((Path(tmp) / 'out' / 'route.json').read_text(encoding='utf-8'))
            self.assertNotIn('boss-nobody', [g['id'] for g in got['goals']])
            self.assertEqual(got['steps'], tpl['steps'])
            self.assertEqual(sorted(g['id'] for g in got['goals']), sorted(g['id'] for g in tpl['goals']))
            self.assertIn('Убраны цели-ссылки на записи справочника, которых в игре больше нет (--drop-gone): 1 — '
                          'boss-nobody (шаг %s)' % steps[0]['id'], (Path(tmp) / 'out' / 'report.txt').read_text(encoding='utf-8'))
            self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)    # сам план не тронут


if __name__ == '__main__':
    unittest.main()
