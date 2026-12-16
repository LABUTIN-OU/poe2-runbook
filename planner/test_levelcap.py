# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Предел уровня врагов (их заметка 2026-12-16: «камню просто не кого замедлять на карте»): проклятие «не накладывается
на врагов выше N уровня», и N задаёт уровень камня (таблица игры по уровням камня — каталог enemyCap; так же «Морозная
бомба» и «Гроза»). На «Игре» камень, который не действует на врагов текущей боевой зоны, — красный, с тем, до какого
уровня его поднять; уровень камня умения в гнезде мета-умения говорит игрок (лог его не пишет).
Запуск: python -m unittest planner.test_levelcap"""
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import buildplan  # noqa: E402
import core  # noqa: E402
import gamedata  # noqa: E402
import granted  # noqa: E402
import server  # noqa: E402

BL = 'Богохульство (Blasphemy)'
TC = 'Путы времени (Temporal Chains)'
# уровни зон по данным игры: 1, 16, 33, 46, 52
STEPS = [{'id': 's%d' % i, 'zone': z, 'name': 'Шаг %d' % i} for i, z in enumerate(('G1_1', 'G2_1', 'G3_1', 'G4_1_1', 'G4_10'))]
LEVELS = (1, 16, 33, 46, 52)


class LevelCapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = gamedata.load(Path(HERE).parent / 'catalog' / 'data')
        gems = (cls.cat or {}).get('gems') or {}
        if not (gems.get('SkillGemTemporalChains') or {}).get('enemyCap'):
            raise unittest.SkipTest('каталог данных игры без предела уровня врагов')

    def plan(self, goals):
        raw = {'title': 'проба', 'steps': STEPS, 'slots': [], 'goals': goals}
        plan, problems = core.norm_plan(gamedata.with_facts(self.cat, granted.add(self.cat, raw)), self.cat)
        self.assertEqual(problems, [])
        return plan

    def view(self, plan, zones, marks=(), levels=None, hero=60):
        run = core.Run('r', 100)
        # уровень в строке лога о зоне — уровень зоны
        run.events = [{'type': 'zone', 'ts': 100 + 100 * i, 'code': s['zone'], 'level': LEVELS[i], 'name': s['zone'], 'seed': 1}
                      for i, s in enumerate(STEPS[:zones])]
        # уровень героя — из строки лога об уровне: камню по уровню героя он не мешает
        run.events.append({'type': 'level', 'ts': 90, 'level': hero, 'cls': 'Witch', 'name': 'Проба'})
        run.events.sort(key=lambda e: e['ts'])
        run.marks = [{'goal': g, 'status': st, 'ts': 1000 + n} for n, (g, st) in enumerate(marks)]
        run.socket_gem_levels = dict(levels or {})
        return core.derive(plan, run, 5000)

    def caps(self, v, skill):
        return next(r for r in v['holders'] if r['id'] == 'skill:' + skill).get('caps')

    def test_game_table(self):
        """Таблица игры: «Путы времени» 7-го уровня — до 39, 10-го — до 52, 17-го — до 78, с 18-го предела нет; «Морозная
        бомба» — восприимчивость, «Гроза» — Промокание. Редактор получает её в справке о камне (gem_facts)."""
        gems = self.cat['gems']
        tc = gems['SkillGemTemporalChains']['enemyCap']
        self.assertEqual((tc['kind'], tc['levels'][6], tc['levels'][9], tc['levels'][16], tc['levels'][17]), ('curse', 39, 52, 78, 0))
        self.assertEqual(gems['SkillGemFrostBomb']['enemyCap']['kind'], 'exposure')
        self.assertEqual(gems['SkillGemThunderstorm']['enemyCap']['kind'], 'wet')
        self.assertNotIn('enemyCap', gems['SkillGemBlasphemy'])
        self.assertEqual(buildplan.gem_facts(self.cat)['Temporal Chains']['enemyCap'], tc)

    def test_socketed_curse(self):
        """Проклятие в гнезде «Богохульства», герой в зоне 46-го уровня: уровень камня не отмечен — считается уровень
        огранки (7: до 39) — не действует, поднять до 9 (до 47); отмечен 9-й — действует. Камень, который не вставлен,
        и мета-умение, которого у героя нет, — без строки."""
        plan = self.plan([{'id': 'bl', 'kind': 'skill', 'title': BL},
                          {'id': 'tc', 'kind': 'support', 'title': TC, 'for': 'bl'}])
        tc = next(g for g in plan['goals'] if g['id'] == 'tc')
        self.assertEqual((tc['skillGem'], tc['enemyCap']['kind'], tc['levelZones'][6]), (7, 'curse', 23))
        self.assertEqual(self.caps(self.view(plan, 4, [('bl', 2)]), 'bl'), [])
        self.assertEqual(self.caps(self.view(plan, 4, []), 'bl'), [])
        rows = self.caps(self.view(plan, 4, [('bl', 2), ('tc', 2)]), 'bl')
        self.assertEqual([(x['goal'], x['socket'], x['level'], x['marked'], x['cap'], x['zone'], x['dead'], x['to'], x['toCap'])
                          for x in rows], [('tc', True, 7, False, 39, 46, True, 9, 47)])
        self.assertGreaterEqual(rows[0]['top'], 9)          # неогранённые камни до 12-го уровня к 48-й зоне уже падают
        rows = self.caps(self.view(plan, 4, [('bl', 2), ('tc', 2)], levels={'tc': 9}), 'bl')
        self.assertEqual([(x['level'], x['marked'], x['cap'], x['dead'], x['to']) for x in rows], [(9, True, 47, False, None)])

    def test_curse_skill(self):
        """Проклятие — само умение: уровень — отмеченная ступень, иначе стартовый. «Отчаяние» 9-го уровня (до 47) в зоне
        52-го — не действует, поднять до 10 (до 52); в зоне 46-го — действует."""
        plan = self.plan([{'id': 'de', 'kind': 'skill', 'title': 'Отчаяние (Despair)'}])
        dead = self.caps(self.view(plan, 5, [('de', 2)]), 'de')
        self.assertEqual([(x['socket'], x['level'], x['cap'], x['zone'], x['dead'], x['to'], x['toCap']) for x in dead],
                         [(False, 9, 47, 52, True, 10, 52)])
        alive = self.caps(self.view(plan, 4, [('de', 2)]), 'de')
        self.assertEqual([x['dead'] for x in alive], [False])

    def test_level_is_the_players_word(self):
        """Уровень камня в гнезде — слово игрока: только у камня умения в гнезде мета-умения, от уровня огранки до 40."""
        plan = self.plan([{'id': 'bl', 'kind': 'skill', 'title': BL},
                          {'id': 'tc', 'kind': 'support', 'title': TC, 'for': 'bl'},
                          {'id': 'rc', 'kind': 'support', 'title': 'Ритуальное проклятие (Ritualistic Curse)', 'for': 'bl'}])

        class Stub:
            pass
        app = Stub()
        app.plan, app.run, saved = plan, core.Run('r', 100), []
        app.save_run = lambda: saved.append(dict(app.run.socket_gem_levels))
        app._bump = lambda: None
        set_level = server.App.set_socket_gem_level
        for bad in ({'goal': 'tc', 'level': 6}, {'goal': 'tc', 'level': 41}, {'goal': 'tc', 'level': True},
                    {'goal': 'tc', 'level': '9'}, {'goal': 'rc', 'level': 9}, {'goal': 'bl', 'level': 9}, {'goal': 'nope', 'level': 9}):
            self.assertFalse(set_level(app, bad), bad)
        self.assertTrue(set_level(app, {'goal': 'tc', 'level': 10}))
        self.assertEqual(saved[-1], {'tc': 10})
        self.assertTrue(set_level(app, {'goal': 'tc', 'level': None}))
        self.assertEqual(saved[-1], {})


if __name__ == '__main__':
    unittest.main()
