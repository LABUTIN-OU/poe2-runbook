# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Петли ударов боссов (catalog/boss_clips.py): правила разбора на сделанных вручную файлах, камера связки,
пересборка по отпечаткам, index.json по договору (work/bestiary/boss-clips/CONTRACT.md); настоящая связка
«Колокольщик + Чёрная ворона» из установленной игры и её набор work/bestiary/boss-clips/<версия>/crowbell (нет игры,
библиотеки Oodle, таблиц клиента или набора — пропуск).

Запуск: python -X utf8 -m unittest catalog.test_boss_clips"""
import json
import math
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import boss_clips as bc  # noqa: E402
import boss_model  # noqa: E402
import boss_pics  # noqa: E402
import game_files  # noqa: E402

ACT = '''animated_object "Metadata/Monsters/Golem/Golem.ao"
{
	// stance1: calm
	movement_speed 400

	Idle = "idle_01";
	Melee = "attack_01";  // the plain swipe
	Taunt = "@Melee";
	GroundSlam = "slam_01" effect "Metadata/Effects/Golem/slam.ao" "animate";

	stance stance2
	{
		Melee = "rage_attack_01";
		HeavyStrike = "rage_heavy_01";
	}

	stance stance3
	{
		ChargeStart = "bell_charge_start_01" effect "Metadata/Effects/Golem/charge.ao" "animate";
		Charge = "bell_charge_01";
		ChargeEnd = "bell_charge_end_01";
		Flurry = "bell_combo_01";
	}

	stance stance4
	{
		Spin = "spin_a";
	}

	stance stance5
	{
		Spin = "spin_b";
	}
}
'''

OT = '''extends "Metadata/Monsters/GolemBase"
client:
{
	on_state_with_bell_1 = { AddAttached( 'Metadata/Monsters/Golem/Bell.ao', bell_jntBnd, 1.0, 1.0, 1 ); }
	create_state_with_bell_1 = { AddAttached( 'Metadata/Monsters/Golem/Bell.ao', bell_jntBnd, 1.0, 1.0, 1 ); }
	// on_state_with_bell_1 = { AddAttached( 'Metadata/Monsters/Golem/Commented.ao', head, 1.0, 1.0, 1 ); }
}
'''
OT_BASE = '''client:
{
	on_state_with_shield_1 = { AddAttached( 'Metadata/Monsters/Golem/Shield.ao', L_Weapon, 1.0, 1.0, 1 ); }
}
'''

RULES = {'stances': [
    {'key': 'calm', 'act': 'common', 'names': {lang: 'c-' + lang for lang in bc.LANGS}},
    {'key': 'rage', 'word': 'Enraged', 'act': 'stance2', 'names': {lang: 'r-' + lang for lang in bc.LANGS}},
    {'key': 'bell', 'word': 'Bell', 'act': 'stance3', 'state': 'with_bell', 'names': {lang: 'b-' + lang for lang in bc.LANGS}}],
    'accepted': {'date': '2026-12-20', 'game': '9.9.9'}}

PIECES = {           # часть -> действие (None — без действия) и бег
    'GolemMeleeSwipe': 'Melee', 'GolemMeleeSwipeEnraged': 'Melee', 'GolemSlamWave': 'HeavyStrike',
    'GolemSlamWaveTriggerGA': None, 'TCGolem': 'ChargeStart', 'GolemMeleeBellCombo': 'Flurry',
    'GolemBellTaunt': 'Taunt', 'GolemSpin': 'Spin', 'GolemChargeBuff': None, 'GolemNothing': None,
    'GolemBellRingGA': None}
ATTACKS = [
    {'key': 'swipe', 'name': 'Swipe', 'pieces': ['GolemMeleeSwipe', 'GolemMeleeSwipeEnraged']},
    {'key': 'wave', 'name': 'Wave', 'pieces': ['GolemSlamWave', 'GolemSlamWaveTriggerGA']},
    {'key': 'ram', 'name': 'Ram', 'pieces': ['TCGolem']},
    {'key': 'combo', 'name': 'Combo', 'pieces': ['GolemMeleeBellCombo']},
    {'key': 'taunt', 'name': 'Taunt', 'pieces': ['GolemBellTaunt']},
    {'key': 'spin', 'name': 'Spin', 'pieces': ['GolemSpin']},
    {'key': 'charge', 'name': 'Charge', 'pieces': ['GolemChargeBuff']},
    {'key': 'mystery', 'name': 'Mystery', 'pieces': ['GolemNothing']},
    {'key': 'ring', 'name': 'Ring', 'pieces': ['GolemBellRingGA']},
]


class TextFiles:
    """Файлы игры для правил разбора: {путь: текст или байты}; нет файла — KeyError, как у game_files.Files."""

    def __init__(self, texts):
        self.texts = {k.lower(): v for k, v in texts.items()}
        self.oodle = None

    def get(self, path, high_first=False):
        v = self.texts[path.lower()]
        return v if isinstance(v, bytes) else v.encode('utf-8')

    def text(self, path):
        return self.get(path).decode('utf-8')


class FakeGame:
    """Как boss_clips.Game: файлы, разновидности, части (GrantedEffects), действия (Animation), расчёт сайта."""

    def __init__(self, acts=None, attacks=ATTACKS, ot=OT, pages=('golem-act', 'golem-map')):
        anims = sorted({a for a in PIECES.values() if a})
        self.files = TextFiles(dict({'Metadata/Monsters/Golem/Golem.act': ACT, 'Metadata/Monsters/Golem/Golem.ot': ot,
                                     'Metadata/Monsters/GolemBase.ot': OT_BASE}, **(acts or {})))
        self.version = '9.9.9'
        stat = {'Id': 'base_movement_velocity_+%'}
        self._t = {'Animation': [{'Id': a} for a in anims],
                   'GrantedEffectStatSets': [{'ConstantStats': [0], 'ConstantStatsValues': [50]}],
                   'Stats': [stat]}
        self.ge = {p: {'Id': p, 'Animation': anims.index(a) if a else None,
                       'StatSet': 0 if p == 'GolemChargeBuff' else None} for p, a in PIECES.items()}
        self.mv = {}
        self.calc = {}
        for n, page in enumerate(pages):
            vid = 'Metadata/Monsters/Golem/Golem%d' % n
            self.mv[vid] = {'Id': vid, 'AOFiles': ['Metadata/Monsters/Golem/Golem.ao'],
                            'ACTFiles': ['Metadata/Monsters/Golem/Golem%s.act' % ('' if n == 0 or not acts else n)],
                            'BaseMonsterTypeIndex': 'Metadata/Monsters/Golem/Golem', 'InheritsFrom': [],
                            'MonsterArmour': None, 'Weapon1_ItemVisualIdentity': [], 'Weapon2_ItemVisualIdentity': []}
            self.calc[page] = {'section': 'act1' if n == 0 else 'maps', 'page': True,
                               'attacks': [dict(a, monster=vid) for a in attacks]}

    def table(self, name):
        return self._t[name]


def plan_of(game=None, rules=RULES):
    game = game or FakeGame()
    return bc.plan_bundle(game, 'golem', list(game.calc), rules)


class ActTest(unittest.TestCase):
    def test_blocks_aliases_effects(self):
        """Строки файла действий по блокам: общий и stance N; «@Melee» — ссылка как есть; эффект строки; комментарии
        не в счёт; бег — movement_speed."""
        acts = bc.parse_act(ACT)
        self.assertEqual(acts['Melee'], {'common': ('attack_01', None), 'stance2': ('rage_attack_01', None)})
        self.assertEqual(acts['Taunt'], {'common': ('@Melee', None)})
        self.assertEqual(acts['GroundSlam']['common'], ('slam_01', 'Metadata/Effects/Golem/slam.ao'))
        self.assertEqual(sorted(acts['Spin']), ['stance4', 'stance5'])
        self.assertEqual(bc.movement_speed(ACT), 400.0)

    def test_stance_word(self):
        """Слово стойки — с большой буквы и целым словом: «Bell» есть в «CrowbellBellCharge», нет в «Crowbell» (имя
        босса) и в «Bellow»; «Enraged» — и в конце Id."""
        self.assertTrue(bc.word_in('Bell', 'CrowbellBellCharge'))
        self.assertTrue(bc.word_in('Bell', 'CrowbellMeleeBellSwipe'))
        self.assertFalse(bc.word_in('Bell', 'CrowbellMeleeSwipe'))
        self.assertFalse(bc.word_in('Bell', 'GolemBellowGA'))
        self.assertTrue(bc.word_in('Enraged', 'CrowbellDoubleSlamTriggerGA1Enraged'))

    def test_one_plain_stance(self):
        """Стойка без слова (общий блок) — ровно одна; правила нет — одна стойка main без имён."""
        self.assertEqual([s['key'] for s in bc.stances_of({})], ['main'])
        with self.assertRaises(boss_model.Refused):
            bc.stances_of({'stances': [{'key': 'a'}, {'key': 'b'}]})


class PlanTest(unittest.TestCase):
    def test_loops_of_the_hits(self):
        """Удары -> петли: стойка по слову в Id части; часть без слова и действие только в одном блоке — его стойка
        (волна — в ярости, разбег — с колоколом); слово есть, а строки в его блоке нет — общая строка в той же стойке
        (вещи стойки на месте); «@Melee» разрешается; разбег — цепочкой ×3."""
        plan = plan_of()
        loops = {lp['key']: lp for lp in plan['loops']}
        self.assertEqual(list(loops), ['calm-attack_01', 'rage-rage_attack_01', 'rage-rage_heavy_01', 'bell-attack_01',
                                       'bell-bell_charge_start_01', 'bell-bell_combo_01'])
        self.assertEqual(loops['bell-bell_charge_start_01']['seq'],
                         [['bell_charge_start_01', 1], ['bell_charge_01', 3], ['bell_charge_end_01', 1]])
        self.assertEqual((loops['bell-attack_01']['act'], loops['bell-attack_01']['hits']), ('common', ['taunt']))
        self.assertEqual(loops['rage-rage_heavy_01']['hits'], ['wave'])
        self.assertEqual(loops['bell-attack_01']['attach'], [['bell_jntBnd', 'Metadata/Monsters/Golem/Bell.ao']])
        self.assertEqual(loops['calm-attack_01']['attach'], [])

    def test_silent_and_refused(self):
        """Без своего движения — удары, у которых ни одна часть не двигает тело; действие в двух блоках без слова —
        отказ, и такой удар не «без движения» (записи в index.json ему не будет)."""
        plan = plan_of()
        self.assertEqual(plan['silent_keys'], ['charge', 'mystery', 'ring'])
        self.assertEqual([(h, p) for h, p, _w in plan['refused']], [('spin', 'GolemSpin')])

    def test_trigger_piece_is_not_played(self):
        """Часть с «Trigger» в Id запускает другая часть: тело её действия не играет — петли у него нет; когда других
        частей с действием нет, она в счёт (иначе удар остался бы без петли)."""
        game = FakeGame()
        game.ge['GolemSlamTrigger'] = dict(game.ge['GolemMeleeSwipe'], Id='GolemSlamTrigger')
        acts = bc.parse_act(ACT)
        self.assertEqual(bc.moving(game, ['GolemSlamWave', 'GolemSlamTrigger'], acts), [('GolemSlamWave', 'HeavyStrike')])
        self.assertEqual(bc.moving(game, ['GolemSlamTrigger', 'GolemNothing'], acts), [('GolemSlamTrigger', 'Melee')])

    def test_partner_is_another_body(self):
        """Напарник босса (mate в расчёте) — другое тело: связка страницы — удары самого босса, те же петли, что и без него; с его
        ударами в счёте у страницы было бы два монстра — отказ."""
        game, alone = FakeGame(), plan_of()
        page = next(iter(game.calc))
        game.calc[page]['attacks'].append({'key': 'mate-swipe', 'name': 'Swipe', 'pieces': ['GolemMeleeSwipe'],
                                           'monster': 'Metadata/Monsters/Golem/Mate', 'mate': 'Metadata/Monsters/Golem/Mate'})
        with self.assertRaises(boss_model.Refused):
            plan_of(game)
        game.calc = bc.own_hits(game.calc)
        plan = plan_of(game)
        self.assertEqual((plan['loops'], plan['silent_keys'], plan['refused']), (alone['loops'], alone['silent_keys'], alone['refused']))

    def test_a_move_without_a_number(self):
        """«Другие приёмы» страницы (others, числа урона нет) в разбор не идут, пока петлю к приёму не назвало правило; назвало — это такой
        же удар: своя запись, петля общая с ударом, который её играет, монстр — босс страницы. Приём напарника не наш, даже названный."""
        game, alone = FakeGame(), plan_of()
        for page in game.calc.values():
            page['others'] = [{'key': 'ice', 'name': 'Ice', 'pieces': ['GolemNothing'], 'monster': 'Metadata/Monsters/Golem/Form2'},
                              {'key': 'walls', 'name': 'walls', 'pieces': ['GolemNothing']},
                              {'key': 'mate-ice', 'name': 'Ice', 'pieces': ['GolemNothing'], 'mate': 'Metadata/Monsters/Golem/Mate'}]
        self.assertEqual(plan_of(game), alone)
        plan = plan_of(game, dict(RULES, hits={'ice': {'clips': ['attack_01'], 'events': ['ring'], 'why': 'остаётся после взмаха'},
                                               'walls': {'clips': [['slam_01', 'idle_01']], 'why': 'встают после удара'}}))
        self.assertEqual([a['key'] for a in plan['attacks']], [a['key'] for a in ATTACKS] + ['ice', 'walls'])
        self.assertEqual({a['monster'] for a in plan['attacks'][-2:]}, {game.calc['golem-act']['attacks'][0]['monster']})
        loops = {lp['key']: lp['hits'] for lp in plan['loops']}
        self.assertEqual((loops['calm-attack_01'][-1], loops['calm-slam_01-idle_01']), ('ice', ['walls']))
        self.assertEqual((plan['silent_keys'], plan['refused'], plan['marks']), (alone['silent_keys'], alone['refused'], {'ice': ['ring']}))
        with self.assertRaises(boss_model.Refused):
            plan_of(game, dict(RULES, hits={'mate-ice': {'clips': ['attack_01']}}))

    def test_hit_fixes_of_the_rule(self):
        """Поправка правила: петли удара — названные анимации (цепочкой — подряд), действия его частей не в счёт; без
        слова стойки — общая; событиями попадания удара считаются только названные."""
        rules = dict(RULES, hits={'combo': {'clips': [['attack_01', 'slam_01'], 'spin_a'], 'events': ['ring']},
                                  'mystery': {'clips': ['idle_01'], 'stance': 'rage'}})
        plan = plan_of(rules=rules)
        loops = {lp['key']: lp for lp in plan['loops']}
        self.assertNotIn('bell-bell_combo_01', loops)
        self.assertEqual(loops['calm-attack_01-slam_01']['seq'], [['attack_01', 1], ['slam_01', 1]])
        self.assertEqual((loops['calm-spin_a']['hits'], loops['rage-idle_01']['hits']), (['combo'], ['mystery']))
        self.assertEqual(plan['marks'], {'combo': ['ring']})
        self.assertNotIn('mystery', plan['silent_keys'])

    def test_hit_that_is_not_played_any_more(self):
        """«clips: []» — движения у удара нет, хотя действие у его части записано: петли не будет, а удар — среди «без своего движения», не
        среди отказов."""
        plan = plan_of(rules=dict(RULES, hits={'combo': {'clips': []}}))
        self.assertNotIn('bell-bell_combo_01', [lp['key'] for lp in plan['loops']])
        self.assertIn('combo', plan['silent_keys'])
        self.assertNotIn('combo', [h for h, _p, _w in plan['refused']])

    def test_plain_walk_moves_too(self):
        """Удар, который играет обычный ход, едет со скоростью хода; ход, который идёт в разбеге, — со скоростью разбега."""
        acts = bc.parse_act(ACT)
        run, charge = ({r[0].split(',')[0].strip() for r in (acts.get(a) or {}).values()} for a in ('Run', 'Charge'))
        self.assertEqual(bc.walks_of(acts), run - charge)
        self.assertEqual(bc.walks_of({'Run': {'': ['run_01, 1'], 'bell': ['charge_01']}, 'Charge': {'': ['charge_01']}}), {'run_01'})
        self.assertEqual(bc.walks_of({}), set())

    def test_walk_speed_of_the_rule(self):
        """Скорость хода — из файла действий, а названа в правиле — оттуда; у связки без такого правила поля нет."""
        plain = plan_of()
        self.assertNotIn('walk', plain)
        self.assertEqual(bc.walk_speed(plain), 400.0)
        self.assertEqual(bc.walk_speed(plan_of(rules=dict(RULES, walk={'speed': 414.5, 'why': 'за петлю — одна клетка пола'}))), 414.5)
        for bad in ({'speed': 0, 'why': 'x'}, {'speed': 10}, {'speed': 10, 'why': 'x', 'cells': 1}):
            with self.assertRaises(bc.Refused):
                plan_of(rules=dict(RULES, walk=bad))

    def test_bad_hit_fix_is_refused(self):
        """Правило с опечаткой не проходит молча: неизвестное поле, чужая стойка, цепочка, которая начинается или
        кончается уходом под пол."""
        many = plan_of(rules=dict(RULES, hits={'combo': {'clips': [['attack_01', ['idle_01', 3], 'slam_01']]}}))
        one = next(x for x in many['loops'] if 'combo' in x['hits'])
        self.assertEqual([['attack_01', 1], ['idle_01', 3], ['slam_01', 1]], one['seq'])
        self.assertTrue(one['key'].endswith('attack_01-idle_01-slam_01'))
        for link in (['idle_01', 1], ['idle_01', 2.5], ['idle_01'], [bc.UNDER, 2], 3):
            with self.assertRaises(bc.Refused):
                plan_of(rules=dict(RULES, hits={'combo': {'clips': [['attack_01', link, 'slam_01']]}}))
        for fix in ({'clip': ['attack_01']}, {'clips': ['attack_01'], 'stance': 'furious'},
                    {'clips': [['attack_01', bc.UNDER]]}, {'clips': [[bc.UNDER, 'attack_01']]}):
            with self.assertRaisesRegex(boss_model.Refused, 'combo'):
                plan_of(rules=dict(RULES, hits={'combo': fix}))

    def test_hit_that_lands_later(self):
        """after правила — секунды после событий удара: без events или не больше нуля — отказ; нет поля — и в разборе его нет."""
        fix = lambda **more: dict(RULES, hits={'combo': more})
        self.assertNotIn('late', plan_of())
        self.assertNotIn('late', plan_of(rules=fix(events=['ring'])))
        self.assertEqual(plan_of(rules=fix(events=['ring'], after=0.5))['late'], {'combo': 0.5})
        self.assertEqual(plan_of(rules=fix(events=['ring', 'bell'], after={'ring': 0.5}))['late'], {'combo': {'ring': 0.5}})
        for bad in ({'after': 0.5}, {'events': ['ring'], 'after': 0}, {'events': ['ring'], 'after': -1}, {'events': ['ring'], 'after': {'bell': 0.5}}, {'events': ['ring'], 'after': {}}, {'events': ['ring'], 'after': {'ring': 0}}):
            with self.assertRaisesRegex(boss_model.Refused, 'combo'):
                plan_of(rules=fix(**bad))

    def test_size_of_the_boss(self):
        """size правила: рост босса из его строки в игре; у страниц связки он разный — отказ; нет поля — и в разборе его нет."""
        game, rules = FakeGame(), dict(RULES, size=True)
        self.assertNotIn('size', plan_of(game))
        self.assertEqual(plan_of(game, rules)['size'], 1.0)
        for v in game.mv.values():
            v['ModelSizeMultiplier'] = 127
        self.assertEqual(plan_of(game, rules)['size'], 1.27)
        game.mv['Metadata/Monsters/Golem/Golem1']['ModelSizeMultiplier'] = 100
        with self.assertRaisesRegex(boss_model.Refused, 'рост'):
            plan_of(game, rules)

    def test_path_and_run_grow_with_the_boss(self):
        """stride правила: путь записей, бег и разбег у босса — во столько раз больше, во сколько он крупнее; без роста (size) — отказ;
        нет поля — всё прежнее, и в разборе его нет."""
        game = FakeGame()
        for v in game.mv.values():
            v['ModelSizeMultiplier'] = 300
        plain, far = plan_of(game, dict(RULES, size=True)), plan_of(game, dict(RULES, size=True, stride=True))
        self.assertEqual(('stride' in plain, plain['charge'], bc.walk_speed(plain)), (False, 600.0, 400.0))
        self.assertEqual((far['stride'], far['charge'], bc.walk_speed(far)), (True, 1800.0, 1200.0))
        self.assertEqual(bc.walk_speed(plan_of(game, dict(RULES, size=True, stride=True, walk={'speed': 410, 'why': 'x'}))), 410.0)
        with self.assertRaisesRegex(boss_model.Refused, 'stride'):
            plan_of(game, dict(RULES, stride=True))

    def test_run_of_its_own_stance(self):
        """Ход стойки со своим movement_speed едет с её скоростью: клубок катится быстрее, чем босс идёт; прочие ходы — с общей."""
        text = 'x "a.ao"\n{\n\tmovement_speed 117\n\tRun = "walk_01";\n\tstance ball\n\t{\n\t\tmovement_speed 292\n\t\tRun = "roll_01";\n\t}\n}\n'
        plan = {'act_text': text, 'stride': True, 'size': 3.0}
        self.assertEqual([bc.walk_speed(plan, c) for c in ('walk_01', 'roll_01', None)], [351.0, 876.0, 351.0])
        self.assertEqual(bc.walk_speed({'act_text': text}, 'roll_01'), 117.0)      # правило без stride — как снято прежде
        self.assertEqual([bc.walk_speed({'act_text': text, 'sinks': True}, c) for c in ('walk_01', 'roll_01')], [117.0, 292.0])      # обычный рост, recipe 5: у стойки свой ход

    def test_wheel_of_the_scenario(self):
        """Клубок называет сценарий монстра: событие, по которому он встаёт, кость, радиус и событие, по которому его снимают; закомментированное
        и колесо, которое никто не снимает, — не в счёт."""
        put = "\ton_event_ballstart = { HideMesh(); AddWheel( 'Metadata/Monsters/Golem/Ball.ao', grp_segment_3, 55 ); }\n"
        ot = lambda *lines: OT.replace('client:\n{\n', 'client:\n{\n' + ''.join(lines), 1)
        wheel = lambda text: plan_of(FakeGame(ot=text)).get('wheel')
        self.assertEqual(wheel(ot(put, '\ton_event_ballend = { ClearWheels(); ShowMesh(); }\n')),
                         {'ao': 'Metadata/Monsters/Golem/Ball.ao', 'bone': 'grp_segment_3', 'radius': 55.0, 'on': 'ballstart', 'off': 'ballend'})
        for text in (OT, ot(put), ot('\t// ' + put.strip() + '\n', '\ton_event_ballend = { ClearWheels(); }\n')):
            self.assertIsNone(wheel(text))
        box = {'Id': None, 'AOFiles': ['ящик.ao']}                       # помощник, снятый как предмет: монстра за ним нет
        self.assertEqual((bc.scenario(None, box), bc.wheel_of(None, box)), ([], None))

    def test_scenario_puts_a_thing_in_the_hand(self):
        """holds стойки: вещь, которую сценарий вешает на босса, — большой меч графа Жеонора. Кость и вещь обязаны стоять в сценарии рядом."""
        game = FakeGame(); variety, bell = next(iter(game.mv.values())), 'Metadata/Monsters/Golem/Bell.ao'
        self.assertEqual(bc.held_of(game.files, variety, [['bell_jntBnd', bell]]), [('bell_jntBnd', bell)])
        for bad in (['head', bell], ['bell_jntBnd', 'Metadata/Monsters/Golem/Commented.ao']):
            self.assertRaises(boss_model.Refused, bc.held_of, game.files, variety, [bad])
        plan = plan_of(rules=dict(RULES, stances=[dict(s, holds=[['bell_jntBnd', bell]]) if s['key'] == 'calm' else s for s in RULES['stances']]))
        self.assertEqual([[list(x) for x in lp['attach']] for lp in plan['loops'] if lp['key'] == 'calm-attack_01'], [[['bell_jntBnd', bell]]])

    def test_held_places(self):
        """Места ударов из effects.places с hold — их круги обязан видеть кадр; без hold — нет."""
        self.assertNotIn('holds', plan_of())
        places = {'б': {'at': [[30, -40, 0.5]], 'hold': 60, 'why': '…'}, 'а': {'at': [[10, -20], [0, 5]], 'hold': 71, 'why': '…'}, 'в': {'at': [[1, 1]], 'why': '…'}}
        self.assertEqual(plan_of(rules=dict(RULES, effects={'places': places}))['holds'], [[10.0, -20.0, 71.0], [0.0, 5.0, 71.0], [30.0, -40.0, 60.0]])

    def test_trail_rule(self):
        """Вид следов: текстура и цвет обязательны, неизвестное поле — отказ; нет поля — общий след."""
        self.assertIsNone(plan_of()['trail'])
        look = bc.trail_look({'trail': {'mask': 't.dds', 'color': [1, 0.5, 0], 'why': 'x'}})
        self.assertEqual(look, {'mask': 't.dds', 'power': 1.0, 'color': [1.0, 0.5, 0.0], 'strength': 0.75})
        for bad in ({'mask': 't.dds'}, {'color': [1, 1, 1]}, {'mask': 't.dds', 'color': [1, 1, 1], 'colour': 1}):
            with self.assertRaises(boss_model.Refused):
                bc.trail_look({'trail': bad})

    def test_charge_speed(self):
        """Разбег: бег файла действий × (1 + base_movement_velocity_+% / 100) — у вороны +45 стоит на части другого удара."""
        self.assertAlmostEqual(plan_of()['charge'], 600.0)

    def test_hits_are_the_union_of_pages(self):
        """Удары связку не делят: у страницы карт на удар меньше, у страницы акта — свой лишний удар; удары связки —
        объединение (ключ один раз, по порядку страниц), петли и «без движения» — по объединению."""
        game = FakeGame()
        game.calc['golem-map']['attacks'] = game.calc['golem-map']['attacks'][:-1]
        extra = dict(ATTACKS[0], key='swipe-twice', monster='Metadata/Monsters/Golem/Golem1')
        game.calc['golem-map']['attacks'].append(extra)
        plan = plan_of(game)
        self.assertEqual([a['key'] for a in plan['attacks']], [a['key'] for a in ATTACKS] + ['swipe-twice'])
        loops = {lp['key']: lp['hits'] for lp in plan['loops']}
        self.assertEqual(loops['calm-attack_01'], ['swipe', 'swipe-twice'])
        self.assertEqual(plan['silent_keys'], ['charge', 'mystery', 'ring'])

    def test_shared_keys_mean_the_same(self):
        """Общий ключ на страницах значит одно и то же: другие части (pieces) у него, или другая анимация удара на другой
        странице, или сценарий не навешивает вещь стойки — связки нет (Refused с причиной)."""
        game = FakeGame()
        game.calc['golem-map']['attacks'][0] = dict(game.calc['golem-map']['attacks'][0], pieces=['GolemMeleeSwipe'])
        with self.assertRaisesRegex(boss_model.Refused, 'swipe'):
            plan_of(game)
        other = ACT.replace('Melee = "attack_01";', 'Melee = "attack_09";')
        with self.assertRaises(boss_model.Refused):
            plan_of(FakeGame(acts={'Metadata/Monsters/Golem/Golem1.act': other}))
        with self.assertRaises(boss_model.Refused):
            plan_of(FakeGame(ot=OT.replace('with_bell', 'with_hat')))

    def test_one_move_with_other_parts(self):
        """Один приём записан на страницах по-разному (у одной страницы ещё и сам вылет): правило говорит это словами (same) — связка
        собирается, удар и его петли одни. Повтор той же части в счёт не идёт; пустое слово — отказ."""
        game = FakeGame()
        shared = {a['key'] for p in ('golem', 'golem-map') if p in game.calc for a in game.calc[p]['attacks']}
        first = game.calc['golem-map']['attacks'][0]
        self.assertIn(first['key'], shared)
        game.calc['golem-map']['attacks'][0] = dict(first, pieces=list(first['pieces']) * 2)
        plain = plan_of(game)
        self.assertEqual([lp['key'] for lp in plain['loops']], [lp['key'] for lp in plan_of()['loops']])
        game.calc['golem-map']['attacks'][0] = dict(first, pieces=list(first['pieces']) + ['GolemNoSuchPiece'])
        with self.assertRaisesRegex(boss_model.Refused, 'same'):
            plan_of(game)
        hits = dict(RULES.get('hits') or {})
        said = dict(RULES, hits=dict(hits, **{first['key']: dict(hits.get(first['key'], {}), same='тот же приём: у страницы карт взрыв записан отдельно')}))
        self.assertEqual([(lp['key'], lp['hits']) for lp in plan_of(game, rules=said)['loops']], [(lp['key'], lp['hits']) for lp in plain['loops']])
        with self.assertRaisesRegex(boss_model.Refused, 'same'):
            plan_of(game, rules=dict(RULES, hits=dict(hits, **{first['key']: {'same': ' '}})))

    def test_state_attachments(self):
        """Вещи состояния — AddAttached из on_state_ / create_state_ сценария разновидности и того, что он наследует;
        закомментированное не в счёт."""
        game = FakeGame()
        v = game.mv['Metadata/Monsters/Golem/Golem0']
        self.assertEqual(bc.state_attachments(game.files, v, 'with_bell'), [('bell_jntBnd', 'Metadata/Monsters/Golem/Bell.ao')])
        self.assertEqual(bc.state_attachments(game.files, v, 'with_shield'), [('L_Weapon', 'Metadata/Monsters/Golem/Shield.ao')])
        self.assertEqual(bc.state_attachments(game.files, v, 'with_hat'), [])


class HelperTest(unittest.TestCase):
    """Помощник, которого ставит сцена боя: хвост голема — своё тело, свой файл действий, а удар записан на странице голема."""
    TAIL = 'Metadata/Monsters/Golem/GolemTail_'
    ACT = 'animated_object "Metadata/Monsters/Golem/Tail.ao"\n{\n\tIdle = "idle_01";\n\tMelee = "tail_attack_01";\n}\n'
    RULES = dict(RULES, helpers={'tail': {'monster': TAIL}})

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        self.game = game = FakeGame()
        game.files.texts['metadata/monsters/golem/tail.act'] = self.ACT
        boss = next(iter(game.mv))
        game.mv[self.TAIL] = dict(game.mv[boss], Id=self.TAIL, AOFiles=['Metadata/Monsters/Golem/Tail.ao'],
                                  ACTFiles=['Metadata/Monsters/Golem/Tail.act'], BaseMonsterTypeIndex=self.TAIL)
        game.ge['GolemTailSlam'] = dict(game.ge['GolemMeleeSwipe'], Id='GolemTailSlam')            # действие Melee: оно есть и у голема
        game.ge['GolemTailQuake'] = dict(game.ge['GolemNothing'], Id='GolemTailQuake')
        for page in game.calc.values():
            page['attacks'].append({'key': 'tail-slam', 'name': 'Tail', 'monster': page['attacks'][0]['monster'],
                                    'pieces': ['GolemTailSlam', 'GolemBellTaunt'], 'scene': {'GolemTailSlam': self.TAIL}})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def quake(self):
        """Ещё удар того же хвоста — без движения."""
        for page in self.game.calc.values():
            page['attacks'].append({'key': 'quake', 'name': 'Quake', 'monster': page['attacks'][0]['monster'],
                                    'pieces': ['GolemTailQuake'], 'scene': {'GolemTailQuake': self.TAIL}})

    def test_own_body_and_own_actions(self):
        """Умение помощника ищут в его файле действий, а не у босса, где под тем же именем стоит чужое движение; приём босса, который
        помощника зовёт, — не удар. Разбор самого босса от этого прежний."""
        plan, plain = plan_of(self.game, self.RULES), plan_of()
        tail = plan['helpers']['tail']
        self.assertEqual([(lp['key'], lp['stance'], lp['seq'], lp['hits']) for lp in tail['loops']],
                         [('tail-tail_attack_01', 'tail', [['tail_attack_01', 1]], ['tail-slam'])])
        self.assertEqual((tail['variety']['AOFiles'], tail['attacks'][0]['pieces']), (['Metadata/Monsters/Golem/Tail.ao'], ['GolemTailSlam']))
        self.assertEqual({k: v for k, v in plan.items() if k not in ('helpers', 'variety')}, {k: v for k, v in plain.items() if k not in ('helpers', 'variety')})
        self.assertEqual((plain['helpers'], bc.hit_clips(self.game, 'golem-act')), ({}, bc.hit_clips(FakeGame(), 'golem-act')))

    def test_same_boss_in_another_body(self):
        """form — не помощник, а сам босс в другом теле (граф Жеонор бьётся волком): удар, названный и у связки, и у него, показывают оба; без hits или у
        вещи арены поля form нет. Улетать за кадр (soar) и растворяться (vanish) это тело умеет, как и босс."""
        own = {'monster': self.TAIL, 'form': True, 'hits': {'swipe': {'clips': ['tail_attack_01'], 'why': 'бьёт и хвостом'}},
               'soar': {'at': {'tail_attack_01': 700}, 'why': 'улетает'}, 'vanish': {'line': 'вид', 'why': 'растворяется'}}
        plan = plan_of(self.game, dict(self.RULES, helpers={'tail': own}, hits={'swipe': {'clips': ['attack_01'], 'why': 'бьёт сам'}}))
        keys = [[lp['key'] for lp in part['loops'] if 'swipe' in lp['hits']] for part in (plan, plan['helpers']['tail'])]
        self.assertTrue(keys[0] and all(k.endswith('attack_01') for k in keys[0]))
        self.assertEqual((keys[1], plan['helpers']['tail']['vanish']), (['tail-tail_attack_01'], 'вид'))
        for bad in ({'monster': self.TAIL, 'form': True}, {'object': 'ящик.ao', 'form': True, 'hits': own['hits']}):
            self.assertRaises(boss_model.Refused, plan_of, self.game, dict(self.RULES, helpers={'tail': bad}))

    def test_a_helper_makes_a_move_without_a_number(self):
        """Приём без числа, названный в hits помощника, снимают на его теле, а не на боссе; у двух помощников сразу — отказ."""
        for page in self.game.calc.values():
            page['others'] = [{'key': 'dust', 'name': 'Dust', 'pieces': ['GolemNothing']}]
        own = {'monster': self.TAIL, 'hits': {'dust': {'clips': ['tail_attack_01'], 'why': 'пыль от хвоста'}}}
        plan = plan_of(self.game, dict(RULES, helpers={'tail': own}))
        self.assertEqual([(lp['key'], lp['hits']) for lp in plan['helpers']['tail']['loops']], [('tail-tail_attack_01', ['tail-slam', 'dust'])])
        self.assertNotIn('dust', [a['key'] for a in plan['attacks']])
        with self.assertRaises(boss_model.Refused):
            plan_of(self.game, dict(RULES, helpers={'tail': own, 'arm': dict(own, monster='Metadata/Monsters/Golem/Arm')}))

    def test_the_rule_names_every_helper(self):
        for rules, why in ((RULES, 'наносит помощник'), (dict(RULES, helpers={'tail': {'monster': self.TAIL, 'accepted': {}}}), 'accepted неизвестны'),
                           (dict(RULES, helpers={'tail': {}}), 'нужны monster'), (dict(RULES, helpers={'a/b': {'monster': self.TAIL}}), 'строчными буквами'),
                           (dict(RULES, helpers={'tail': {'monster': self.TAIL}, 'arm': {'monster': self.TAIL}}), 'с одним monster')):
            with self.assertRaises(boss_model.Refused) as e:
                plan_of(self.game, rules)
            self.assertIn(why, str(e.exception))
        spare = dict(RULES, helpers={'tail': {'monster': self.TAIL}, 'arm': {'monster': 'Metadata/Arm'}})
        self.assertEqual((list(plan_of(self.game, spare)['helpers']), plan_of(rules=spare)['helpers']), (['tail'], {}))      # ударов нет — нечего снимать

    def test_the_boss_shows_it_by_its_own_call(self):
        """Удар помощника, чей ключ стоит в hits самой связки, показывает приём босса — и описывать помощника не нужно. Умения помощника
        при этом не в счёт: движения, слова и бег берутся только у частей самого босса."""
        for page in self.game.calc.values():
            page['attacks'] = [a for a in page['attacks'] if a['key'] != 'charge']        # бег голема — только у умения помощника
            hit = next(a for a in page['attacks'] if a['key'] == 'tail-slam')
            hit['pieces'] = [*hit['pieces'], 'GolemChargeBuff']
            hit['scene'] = dict(hit['scene'], GolemChargeBuff=self.TAIL)
        plan = plan_of(self.game, dict(RULES, hits={'tail-slam': {'clips': ['slam_01'], 'why': 'босс зовёт хвост'}}))
        self.assertEqual((plan['helpers'], [lp['key'] for lp in plan['loops'] if 'tail-slam' in lp['hits']]), ({}, ['calm-slam_01']))
        self.assertEqual(next(a for a in plan['attacks'] if a['key'] == 'tail-slam')['pieces'], ['GolemBellTaunt'])
        self.assertAlmostEqual(plan['charge'], 400.0)
        still = plan_of(self.game, dict(RULES, hits={'tail-slam': {'clips': [], 'why': 'только эффект'}}))
        self.assertIn('tail-slam', still['silent_keys'])

    def test_hit_without_a_motion_is_decided_by_the_rule(self):
        self.quake()
        self.assertEqual([x[:2] for x in plan_of(self.game, self.RULES)['helpers']['tail']['refused']], [('quake', 'tail')])
        told = dict(RULES, helpers={'tail': {'monster': self.TAIL, 'hits': {'quake': {'clips': [], 'why': 'трясётся земля'}}}})
        tail = plan_of(self.game, told)['helpers']['tail']
        self.assertEqual((tail['refused'], tail['silent_keys']), ([], ['quake']))

    def test_index_of_two_bodies(self):
        """В index.json петля помощника стоит под единственной безымянной стойкой босса; у босса с именами стоек имя нужно и ей."""
        done = lambda plan: {lp['key']: {'len': 2.0, 'hits': [0.5]} for part in [plan, *plan['helpers'].values()] for lp in part['loops']}
        one = {'accepted': RULES['accepted'], 'helpers': self.RULES['helpers'], 'stances': [
            {'key': 'main', 'names': {}}], 'hits': {k: {'clips': ['attack_01']} for k in ('swipe', 'wave', 'ram', 'combo', 'taunt', 'spin')}}
        plan = plan_of(self.game, one)
        links = {k: {'reason': 'server'} for k in plan['silent_keys'] + ['tail-slam']}
        idx, why = bc.index_of(self.game, plan, done(plan), links, {}, one)
        self.assertIsNone(why)
        self.assertEqual(idx['hits']['tail-slam'], {'loops': [{'stance': 'main', 'file': 'tail-tail_attack_01', 'len': 2.0, 'hits': [0.5]}]})
        self.assertEqual((idx['stances'], len(idx['hits'])), ([{'key': 'main', 'names': {lang: '' for lang in bc.LANGS}}], len(ATTACKS) + 1))
        for page in self.game.calc.values():      # у вращения действие только в двух чужих стойках — отказ, записи ему нет
            page['attacks'] = [a for a in page['attacks'] if a['key'] != 'spin']
        for names, lacking in (({}, True), ({lang: 'хвост' for lang in bc.LANGS}, False)):
            rules = dict(RULES, helpers={'tail': {'monster': self.TAIL, 'stances': [{'key': 'tail', 'names': names}]}})
            plan = plan_of(self.game, rules)
            idx, why = bc.index_of(self.game, plan, done(plan), {k: {'reason': 'server'} for k in plan['silent_keys']}, {}, rules)
            self.assertEqual((idx is None, 'tail' in (why or '')), (lacking, lacking))
        self.assertEqual([x['key'] for x in idx['stances']], ['calm', 'rage', 'bell', 'tail'])

    def phased(self, lost=()):
        """Голем из двух тел и двух фаз: расчёт сайта говорит, чья фаза у удара, слова сайта — как она зовётся."""
        self.game.calc_file = self.tmp / 'calc-9.9.9.json'
        for lang in bc.LANGS:
            said = {'golem.body': 'тело ' + lang, 'golem.tail': 'хвост ' + lang}
            bc.write_json(self.tmp / ('words.%s.json' % lang), {'manual': {k: v for k, v in said.items() if (lang, k) not in lost}})
        for page in self.game.calc.values():
            page['phases'] = [{'id': page['attacks'][0]['monster'], 'name': 'golem.body'}, {'id': self.TAIL, 'name': 'golem.tail'}]
            page['attacks'] = [{**{k: v for k, v in a.items() if k != 'scene'}, 'phase': int(a['key'] == 'tail-slam')} for a in page['attacks'] if a['key'] != 'spin']
        own = {'monster': self.TAIL, 'form': True, 'cell': {'size': 700, 'why': 'хвост крупнее'}, 'hits': {'tail-slam': {'clips': ['tail_attack_01'], 'why': 'бьёт хвост'}},
               'stances': [{'key': 'tail', 'phase': 1}]}
        return {'accepted': RULES['accepted'], 'stances': [{'key': 'main', 'phase': 0}], 'helpers': {'tail': own},
                'hits': {k: {'clips': ['attack_01'], 'why': 'проба'} for k in ('swipe', 'wave', 'ram', 'combo', 'taunt')}}

    def test_phases_of_one_boss(self):
        """Босс, который меняет тело, — одна связка: у стойки номер фазы, имя ей даёт слово сайта, а в наборе у каждой фазы одна стойка,
        сколько бы планов у неё ни было. Второе тело держит свою клетку пола."""
        rules = self.phased()
        plan = plan_of(self.game, rules)
        self.assertEqual((plan['stances'][0]['names']['ru'], plan['helpers']['tail']['stances'][0]['names']['de'], plan['helpers']['tail']['cell']),
                         ('тело ru', 'хвост de', 700.0))
        done = {lp['key']: {'len': 2.0, 'hits': [0.5]} for part in (plan, plan['helpers']['tail']) for lp in part['loops']}
        idx, why = bc.index_of(self.game, plan, done, {k: {'reason': 'server'} for k in plan['silent_keys']}, {}, rules)
        self.assertIsNone(why)
        self.assertEqual([(s['key'], s['phase'], s['names']['en']) for s in idx['stances']], [('phase-1', 0, 'тело en'), ('phase-2', 1, 'хвост en')])
        self.assertEqual((idx['hits']['tail-slam']['loops'][0]['stance'], idx['hits']['swipe']['loops'][0]['stance']), ('phase-2', 'phase-1'))
        boss = {'look': [0, 0, 0], 'dist': 500.0, 'size': 300.0}
        self.assertEqual(bc.camera_for(dict(plan['helpers']['tail'], look=[1, 2, 3]), None, [], boss)['size'], 700.0)

    def test_a_phase_is_the_one_of_the_site(self):
        """Имя под петлёй — фаза удара в расчёте сайта: другая, без слова хоть на одном языке или написанная в правиле от руки — отказ."""
        rules = self.phased()
        for page in self.game.calc.values():
            next(a for a in page['attacks'] if a['key'] == 'tail-slam')['phase'] = 0
        with self.assertRaisesRegex(boss_model.Refused, 'tail-slam'):
            plan_of(self.game, rules)
        rules = self.phased(lost=[('th', 'golem.tail')])
        with self.assertRaisesRegex(boss_model.Refused, 'th'):
            plan_of(self.game, rules)
        rules = self.phased()
        for stance in ({'key': 'main', 'phase': 7}, {'key': 'main', 'phase': 0, 'names': {'ru': 'сам'}}, {'key': 'main', 'phase': '1'}):
            with self.assertRaises(boss_model.Refused):
                plan_of(self.game, dict(rules, stances=[stance]))

    def test_a_thing_stands_by_the_body_of_its_phase(self):
        body = lambda n, i: {'stances': [{'key': 'x', 'phase': n}], 'variety': {'Id': 'М%d' % i, '_index': i}}      # noqa: E731
        plan = dict(body(0, 1), helpers={'tail': body(1, 2)})
        got = [bc.beside(plan, {'stances': [s]})['variety']['_index'] for s in ({'phase': 1}, {'phase': 0}, {}, {'phase': 5})]
        self.assertEqual(got, [2, 1, 1, 1])

    def test_set_of_two_bodies(self):
        """Помощника снимают своей камерой, но не ближе, чем босса, и с той же клеткой пола; в manifest.json у его петель есть of. Готовое
        не переснимается; другая камера босса — заново и помощник."""
        (self.tmp / 'rules').mkdir()
        bc.write_json(self.tmp / 'rules' / 'golem.json', self.RULES)
        shot, prints, dist = [], {}, [300.0]
        ex = {'frames': 2, 'notes': [], 'parts': [], 'marks': {'hits': [0.5]}, 'travel': 0.0, 'trails': 0, 'pulse': [], 'cut': False}

        def encode(frames, bg, out, threads, log):
            made = {c: out.parent / (out.name + '.' + c) for c in bc.FILES}
            for c, path in made.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(('%s %s %s' % (out.name, c, dist)).encode())
            return made

        def camera(poses, share, top, near=0.0):
            return {'look': [0.0, 0.0, 1.0 if near else 0.0], 'dist': max(120.0, near) if near else dist[0], 'size': 50.0 if near else 100.0}

        def run():
            shot.clear()
            with mock.patch.multiple(
                    bc, stance_box=lambda *a: (0.0, 100.0), body_of=lambda *a: types.SimpleNamespace(events=lambda c: [], raw={}),
                    background=lambda: np.zeros((4, 4, 3)), probe=lambda g, plan, lp, sh: (dict(prints) if lp['stance'] != 'tail' else {}, [], [], {'hits': [0.5]}),
                    export=lambda g, plan, lp, *a: dict(ex, prints={}), ref_poses=lambda x: [], fit_camera=camera, verdict=lambda *a: None,
                    render=lambda folder, *a, **k: shot.append(folder.name) or (Path(folder) / 'frames').mkdir(parents=True, exist_ok=True),
                    figure_check=lambda d: (None, 0.5), game_running=lambda: False, encode=encode, probe_video=lambda p: None, still=lambda a, b, t: t.write_bytes(b'still')):
                return bc.build(self.game, 'golem', {'golem': {'pages': list(self.game.calc)}}, self.tmp / 'set', self.tmp / 'work',
                                types.SimpleNamespace(force=False, dry=False, blender=''), self.tmp / 'rules', log=lambda s: None)
        report = run()
        folder = self.tmp / 'set' / '9.9.9' / 'golem'
        man = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual({k: v.get('of') for k, v in man['loops'].items() if v.get('of')}, {'tail-tail_attack_01': 'tail'})
        self.assertEqual((man['camera'], man['helpers']), ({'look': [0.0, 0.0, 0.0], 'dist': 300.0, 'size': 100.0}, {'tail': {
            'camera': {'look': [0.0, 0.0, 1.0], 'dist': 300.0, 'size': 100.0}}}))
        self.assertEqual(sorted(report['rendered']), sorted(man['loops']))
        idx = json.loads((folder / 'index.json').read_text(encoding='utf-8')) if (folder / 'index.json').is_file() else None
        self.assertIsNone(idx)                                                 # у стойки хвоста нет имени, а у голема стойки с именами
        report = run()
        self.assertEqual((report['rendered'], len(report['kept'])), ([], len(man['loops'])))
        dist[0], prints['golem.ao'] = 400.0, '1'
        report = run()
        now = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(report['rendered']), sorted(man['loops']))
        self.assertEqual((now['camera']['dist'], now['helpers']['tail']['camera']['dist']), (400.0, 400.0))
        self.assertTrue((self.tmp / 'work' / 'golem' / 'tail' / 'camera.json').is_file())


class SilentTest(unittest.TestCase):
    def test_part_of_by_name(self):
        """По названию: слова Id частей удара без движения в имени анимации или событиях петли ровно одного удара —
        часть его; слова стоек правила не в счёт (иначе «Bell» указал бы на все петли с колоколом); нет — сервер;
        поправка правила — поверх."""
        plan = plan_of()
        events = {'bell_combo_01': [{'name': 'ring', 'time': 0.5}], 'attack_01': [{'name': 'ring', 'time': 0.2,
                                                                                    'type': 'SoundEventType'}]}
        links = bc.silent_links(plan, events)
        self.assertEqual(links['charge'], {'part_of': 'ram'})
        self.assertEqual(links['mystery'], {'reason': 'server'})
        self.assertEqual(links['ring'], {'part_of': 'combo'})
        links = bc.silent_links(plan, events, {'mystery': {'part_of': 'swipe'}})
        self.assertEqual(links['mystery'], {'part_of': 'swipe'})

    def test_ambiguous_is_server(self):
        """Слово указывает на петли двух разных ударов — связь не угадывается: приём выбирает сервер."""
        plan = plan_of()
        events = {'attack_01': [{'name': 'ring', 'time': 0.1}], 'bell_combo_01': [{'name': 'ring', 'time': 0.5}]}
        self.assertEqual(bc.silent_links(plan, events)['ring'], {'reason': 'server'})


class Bones:
    """Как boss_model.Reader у скелета из одной кости: каждый кадр анимации она отъезжает на единицу от своего начала."""

    def __init__(self, clips):
        self.clips = clips                        # {анимация: (последний кадр, начало)}

    def skeleton(self, path, clip=None):
        last, x = self.clips.get(clip, (0, 0.0))
        t = np.arange(last + 1, dtype=np.float32)
        still = np.tile(np.float32([0, 0, 0, 1]), (len(t), 1))
        return {'anims': [{'name': k, 'fps': 30} for k in self.clips], 'bones': ['b'],
                'tracks': {0: (None, np.c_[t, still], np.c_[t, x + t, 0 * t, 0 * t].astype(np.float32))} if clip else {}}


class RateTest(unittest.TestCase):
    """Анимация, записанная на 60 или 24 кадрах в секунду, читается на кадрах петли."""

    def test_keys_go_to_the_frames_of_the_loop(self):
        keys = lambda *t: np.array([[x, x * 10.0, 0.0, 0.0] for x in t], np.float32)
        sk = {'anims': [{'name': 'быстрая', 'fps': 60}, {'name': 'своя', 'fps': bc.FPS}, {'name': 'дыхание', 'fps': 24}], 'anim': {'name': 'быстрая', 'fps': 60, 'end': 60},
              'tracks': {'рука': (keys(0, 30, 60), None)}, 'add': {'рука': (keys(0, 24), None)}}
        got = bc.in_frames(sk, 'дыхание')
        np.testing.assert_allclose(got['tracks']['рука'][0][:, 0], [0, 15, 30])
        np.testing.assert_allclose(got['tracks']['рука'][0][:, 1], [0, 300, 600])                # значения прежние, другие только мгновения
        np.testing.assert_allclose(got['add']['рука'][0][:, 0], [0, 30])
        self.assertEqual((got['anim']['fps'], got['tracks']['рука'][1], sk['anim']['fps']), (bc.FPS, None, 60))
        own = dict(sk, anim={'name': 'своя', 'fps': bc.FPS})
        self.assertIs(bc.in_frames(own), own)

    def test_body_and_things_read_the_same_file(self):
        """Телу ключи отдаются на кадрах петли, объекту эффекта — как записаны (часы у него свои); переход петли в начало подменяет
        анимацию только у того, кто его поставил."""
        fast = {'anims': [{'name': 'быстрая', 'fps': 60}], 'anim': {'name': 'быстрая', 'fps': 60}, 'tracks': {0: (np.array([[0, 1.0], [60, 2.0]], np.float32),)}}
        shared, seen = {}, []
        with mock.patch.object(bc.boss_model.Reader, 'skeleton', lambda self, path, anim=None, add=None: seen.append(anim) or fast):
            rd, other = bc.Reader(None, cache=shared), bc.Reader(None, cache=shared)
            self.assertEqual([rd.plain('тело.ast', 'быстрая')['tracks'][0][0][-1, 0], rd.skeleton('тело.ast', 'быстрая')['tracks'][0][0][-1, 0]], [60, 30])
            back = dict(fast, tracks={})
            rd.put('тело.ast', 'быстрая', back)
            self.assertIs(rd.skeleton('тело.ast', 'быстрая'), back)
            self.assertEqual((other.skeleton('тело.ast', 'быстрая')['tracks'][0][0][-1, 0], rd.plain('тело.ast', 'быстрая')['tracks'][0][0][-1, 0]), (30, 60))
        self.assertEqual((seen, rd.used), (['быстрая'], {'тело.ast': {'быстрая'}}))


class TimeTest(unittest.TestCase):
    def test_frames_of_a_chain(self):
        """Одиночная петля не повторяет первый кадр; у цепочки последняя анимация доигрывает свой последний кадр."""
        self.assertEqual(len(bc.frame_list({'a': 55}, [['a', 1]])), 55)
        self.assertEqual(len(bc.frame_list({'s': 65, 'r': 24, 'e': 90}, [['s', 1], ['r', 3], ['e', 1]])), 228)

    def test_hit_moments(self):
        """Попадания — contact, smash, hit_ground и geotrigger*; от начала петли (цепочка — со сдвигом частей); ближе
        0,15 с — одно; за длиной анимации — не в счёт; прочие события — нет."""
        events = {'s': [{'name': 'trample', 'time': 0.1}],
                  'e': [{'name': 'geotrigger', 'time': 0.438}, {'name': 'contact', 'time': 0.5},
                        {'name': 'smash', 'time': 9.0}],
                  'a': [{'name': 'geotrigger1', 'time': 0.803}, {'name': 'geotrigger2', 'time': 1.267},
                        {'name': 'hit_ground', 'time': 1.30}]}
        self.assertEqual(bc.hit_moments([['s', 1], ['r', 3], ['e', 1]], {'s': 65, 'r': 24, 'e': 90}, events), [5.005])
        self.assertEqual(bc.hit_moments([['a', 1]], {'a': 70}, events), [0.803, 1.267])

    def test_hit_moments_by_windows(self):
        """Удар в упор: попадание — окно урона анимации; рядом (ближе 0,15 с) с событием — одно; события ровно через
        0,15 с — разные; с названными именами — только они, без окон."""
        events = {'a': [{'name': 'contact', 'time': 0.5}, {'name': 'vomit', 'time': 1.1}, {'name': 'vomit', 'time': 1.25}]}
        self.assertEqual(bc.hit_moments([['a', 1]], {'a': 60}, events, {'a': [0.6, 0.9]}), [0.5, 0.9])
        self.assertEqual(bc.hit_moments([['a', 1]], {'a': 60}, events, {'a': [0.6]}, ['vomit']), [1.1, 1.25])
        self.assertEqual(bc.hit_moments([['a', 1]], {'a': 60}, {}, {'a': [2.5]}), [])

    def test_dive_moves_under_the_floor(self):
        """Подкоп: пока тела не видно, оно проезжает столько же, сколько наскок (1,5 роста), — плавно; до и после стоит."""
        m = bc.Motion({}, {}, height=200.0)
        m.dives = [(1.0, 2.0)]
        got = [round(float(m.root_at([(0.0, 'a')], t)[1]), 1) for t in (0.5, 1.0, 1.25, 1.5, 2.0, 3.0)]
        self.assertEqual(got, [0.0, 0.0, 46.9, 150.0, 300.0, 300.0])

    def test_under_the_floor(self):
        """Пол: босс стоит в земле или петля уходит под неё глубже четверти роста — то, что ниже, не видно; промежуток
        подкопа — тело было, пропало и вышло снова (в начале и в конце петли — не подкоп)."""
        up, deep = np.array([[0, 0, 5.0], [0, 0, 100.0]]), np.array([[0, 0, -90.0], [0, 0, -30.0]])
        pos = np.stack([up, deep, deep, up])
        cut, hidden = bc.under_floor(pos, 100.0, False)
        self.assertEqual((cut, hidden.tolist()), (True, [False, True, True, False]))
        self.assertEqual(bc.dives_of(hidden), [(1, 2)])
        self.assertEqual(bc.dives_of([True, True, False, True, True]), [])
        shallow = np.stack([up, up - [0, 0, 20.0]])
        self.assertFalse(bc.under_floor(shallow, 100.0, False)[0])
        feather = np.full((3, 10, 3), 50.0)                   # длинное перо ушло в землю, а босс стоит
        feather[1, 0, 2] = -60.0
        self.assertEqual([True, False], [bc.under_floor(feather, 100.0, False, most)[0] for most in (False, True)])
        self.assertTrue(bc.under_floor(pos, 100.0, False, True)[0])
        self.assertTrue(bc.under_floor(feather, 100.0, True, True)[0])
        self.assertTrue(bc.under_floor(shallow, 100.0, True)[0])
        self.assertTrue(bc.sunk(-60.0, 100.0))
        self.assertFalse(bc.sunk(-2.0, 100.0))

    def test_closing_goes_bone_by_bone(self):
        """Отрезок правила замыкается костями: переход начинается с его последних кадров и кончается движением перед
        его началом; повороты остаются единичными; прочие ключи дорожки — прежние."""
        t = np.arange(0, 61, dtype=np.float32)
        turn = np.stack([np.sin(t / 60), 0 * t, 0 * t, np.cos(t / 60)], 1)
        tracks = {0: (None, np.c_[t, turn].astype(np.float32), np.c_[t, t, 0 * t, 0 * t].astype(np.float32))}
        out = bc.closed({'tracks': tracks, 'bones': ['b']}, 20.0, 60.0, 10)
        sc, ro, po = out['tracks'][0]
        self.assertIsNone(sc)
        self.assertEqual((len(po), out['bones']), (71, ['b']))
        self.assertTrue(np.allclose(po[:61], tracks[0][2]))
        x = [float(bc.smooth(po, bc.AFTER + j, 3)[0]) for j in range(10)]
        self.assertLess(abs(x[0] - 50), 3)              # кадр 50 — первый в переходе: почти тот же
        self.assertLess(abs(x[-1] - 19), 3)             # последний — почти кадр 19, перед началом отрезка
        self.assertTrue(np.allclose(np.linalg.norm(ro[61:, 1:5], axis=1), 1.0, atol=1e-5))

    def test_root_motion(self):
        """Перемещение: запись MoveEventType — линейно по своему окну; разбег — бег на анимациях бега; наскок —
        1,5 роста стойки между отрывом и касанием; вперёд — −y игры (в Blender — +y)."""
        events = {'w': [{'type': 'MoveEventType', 'time': 1.0, 'end_time': 2.0, 'position': [0, -100, 0]}],
                  'l': [{'name': 'leave_ground', 'time': 0.5}, {'name': 'hit_ground', 'time': 1.5}]}
        m = bc.Motion(events, {'r': 600.0}, height=200.0)
        self.assertEqual(list(m.root_at([(0.0, 'w')], 1.5)), [0.0, 50.0, 0.0])
        self.assertEqual(list(m.root_at([(0.0, 'w')], 3.0)), [0.0, 100.0, 0.0])
        self.assertEqual(list(m.root_at([(0.0, 's'), (1.0, 'r'), (2.0, 'e')], 2.5)), [0.0, 600.0, 0.0])
        self.assertEqual(list(m.root_at([(0.0, 'l')], 1.0)), [0.0, 150.0, 0.0])

    def test_written_path_grows_with_the_boss(self):
        """Путь записи MoveEventType у крупного босса длиннее во столько же раз; скорость разбега и наскок уже в его росте — их не множат."""
        events = {'w': [{'type': 'MoveEventType', 'time': 1.0, 'end_time': 2.0, 'position': [10, -100, 0]}],
                  'l': [{'name': 'leave_ground', 'time': 0.5}, {'name': 'hit_ground', 'time': 1.5}]}
        m = bc.Motion(events, {'r': 600.0}, height=200.0, stride=3.0)
        self.assertEqual(m.root_at([(0.0, 'w')], 1.5).round(6).tolist(), [15.0, 150.0, 0.0])
        self.assertEqual(m.root_at([(0.0, 'r')], 0.5).round(6).tolist(), [0.0, 300.0, 0.0])
        self.assertEqual(m.root_at([(0.0, 'l')], 1.0).round(6).tolist(), [0.0, 150.0, 0.0])

    def test_rolling_ball(self):
        """Клубок встаёт на место тела с события до события и повёрнут на пройденный путь, делённый на радиус: верх уходит вперёд; части тела,
        которой у клубка нет, не видно — её вершины в его середине; кадры до и после — прежние."""
        faces, tail = np.array([[0, 1, 2]]), np.array([[0, 2, 1]])
        ball = np.array([[0.0, 0.0, -30.0], [0.0, -10.0, -20.0], [5.0, 0.0, -20.0]])   # верх, перед, бок; середина на высоте 20
        still = {'anims': [], 'bones': [{'name': 'b'}], 'tracks': {0: (None, np.array([[0, 0, 0, 0, 1], [30, 0, 0, 0, 1.0]]), None)}}
        rd = types.SimpleNamespace(files=TextFiles({'Ball.ao': 'default_animation = "spin"\nz_translation = 20\n'}), ao_info=lambda ao: {'skeleton': 'ball.ast'},
                                   skeleton=lambda path, clip: still, parts_of=lambda ao, clip, frame: [{'faces': faces, 'pos': ball}])
        body = types.SimpleNamespace(span=lambda clip: (clip, 0, 30))
        wheel = {'ao': 'Ball.ao', 'bone': 'b', 'radius': 10.0, 'on': 'ballstart', 'off': 'ballend'}
        events = {'roll': [{'name': 'ballstart', 'time': 1 / 30}, {'name': 'ballend', 'time': 4 / 30}]}
        quarter = np.pi / 2 * 10.0 * 2.0                                              # четверть оборота клубка вдвое крупнее
        root = np.array([[0.0, k * quarter, 0.0] for k in (0, 0, 1, 2, 2, 2)])
        P = [np.full((5, 3), 7.0) for _ in range(6)]
        with mock.patch.object(bc.boss_model, 'world', lambda sk, frame: np.array([np.eye(4) + np.pad([[0.0, 0.0, -50.0]], ((3, 0), (0, 1)))])):
            got = bc.rolls(rd, 'body.ast', wheel, 2.0, [('roll', n) for n in range(6)], [(0.0, 'roll')], events, body,
                           [{'faces': faces}, {'faces': tail}], [np.arange(3), np.arange(2)], P, root)
        self.assertEqual(got, [(1, 3)])
        self.assertTrue(all((P[n] == 7.0).all() for n in (0, 4, 5)))
        # оси рабочей папки: вперёд +y, вверх +z; z_translation ставит середину клубка на кость, её высота — 50 × 2
        np.testing.assert_allclose(P[1][:3], [[0, 0, 120], [0, 20, 100], [10, 0, 100]], atol=1e-9)
        np.testing.assert_allclose(P[2][:3], [[0, 20, 100], [0, 0, 80], [10, 0, 100]], atol=1e-9)      # верх стал передом, перед — низом
        np.testing.assert_allclose(P[3][:3], [[0, 0, 80], [0, -20, 100], [10, 0, 100]], atol=1e-9)
        np.testing.assert_allclose(P[2][3:], [[0, 0, 100]] * 2, atol=1e-9)


class EventsTest(unittest.TestCase):
    def test_events_and_groups(self):
        """События анимаций .ao — все списки animations = '[…]' (компоненты тела); группы костей следов."""
        text = ("BoneGroups\n{\n\tbone_group = \"R_hand_FX false finger_2 finger_1 wrist\"\n}\n"
                "ClientAnimationController\n{\n\tskeleton = \"rig.ast\"\n\tanimations = '[{\"name\": \"attack_01\", "
                "\"events\": [{\"time\": 0.678, \"name\": \"contact\"}]}]'\n}\n"
                "TrailsEffects\n{\n\tanimations = '[{\"name\": \"attack_01\", \"events\": [{\"type\": "
                "\"TrailsEffectEventType\", \"time\": 0.69, \"end_time\": 0.9, \"bone_group\": \"R_hand_FX\"}]}]'\n}\n")
        ev = bc.ao_events(text)
        self.assertEqual([e.get('name') or e.get('type') for e in ev['attack_01']], ['contact', 'TrailsEffectEventType'])
        self.assertEqual(bc.bone_groups(text), {'R_hand_FX': ['finger_2', 'finger_1', 'wrist']})

    def test_groups_of_the_mesh(self):
        """Группы костей из сетки тела: ровно столько строк, сколько названо; у сетки без них — ничего; та, что в двух сетках, — из первой."""
        sm = 'version 6\r\nMaterials 1\r\n\t"a.mat" 1\r\nBoneGroups 2\r\n\t"grp_head" 2 "head_jntBnd" "aux_head_end"\r\n\t"grp_l_palm" 1 "L_wrist"\r\n\t"лишняя" 1 "x"\r\n'
        texts = {'босс.ao': 'SkinMesh\n{\n\tskin = "тело.sm"\n\tskin = "броня.sm"\n\tskin = "голая.sm"\n}\n', 'тело.sm': sm, 'броня.sm': 'BoneGroups 1\n\t"grp_head" 1 "другая"\n', 'голая.sm': 'version 6\n'}
        files = types.SimpleNamespace(text=texts.__getitem__)
        self.assertEqual(bc.skin_groups(files, 'босс.ao'), {'grp_head': ['head_jntBnd', 'aux_head_end'], 'grp_l_palm': ['L_wrist']})

    def test_groups_of_the_rig(self):
        """Группы костей из разметки скелета (.amd рядом с .ast): скелет — свой, а не предка; нет такого файла или скелета — ничего."""
        amd = 'version 5\r\n1\r\n"attack_01"\r\n\tonce\r\n\r\nBoneGroups 2\r\n\t"grp_head" 2 "head_jntBnd" "mouth"\r\n\t"grp_segment_1" 1 "segment_1"\r\n'
        block = 'ClientAnimationController\n{\n\tskeleton = "%s.ast"\n}\n'
        texts = {'предок.ao': block % 'old', 'босс.ao': 'extends "предок"\n' + block % 'rig', 'немой.ao': block % 'без', 'пустой.ao': '',
                 'old.amd': 'BoneGroups 1\n\t"grp_old" 1 "x"\n', 'rig.amd': amd}
        files = types.SimpleNamespace(text=texts.__getitem__)
        got = [bc.rig_groups(files, ao) for ao in ('босс.ao', 'немой.ao', 'пустой.ao')]
        self.assertEqual(got, [{'grp_head': ['head_jntBnd', 'mouth'], 'grp_segment_1': ['segment_1']}, {}, {}])

    def test_event_of_many_groups(self):
        """Одно событие на несколько групп костей (bone_groups) — по событию на каждую: вихрь Тариэля идёт от обеих кос."""
        text = ("TrailsEffects\n{\n\tanimations = '[{\"name\": \"spin\", \"events\": [{\"type\": \"ParticleEffectEventType\", "
                "\"time\": 0.3, \"bone_groups\": [\"L_blade\", \"R_blade\"]}]}]'\n}\n")
        self.assertEqual([(e['bone_group'], e['time'], 'bone_groups' in e) for e in bc.ao_events(text)['spin']], [('L_blade', 0.3, False), ('R_blade', 0.3, False)])


class ClothTest(unittest.TestCase):
    """Ткань навесных вещей в движении (boss_sway) — только у связки, правило которой её просит."""

    def test_only_by_the_rule(self):
        """Нет поля cloth — ни в разборе, ни в отпечатке его нет: снятое раньше не переснимать; есть — его номер решает вид петли."""
        plain, moving = plan_of(), plan_of(rules=dict(RULES, cloth=1))
        self.assertNotIn('cloth', plain)
        self.assertEqual(moving['cloth'], 1)
        loop = plain['loops'][0]
        self.assertNotIn('cloth', bc.loop_plan(plain, loop, 100.0))
        self.assertEqual(bc.loop_plan(moving, loop, 100.0)['cloth'], 1)
        self.assertEqual([bc.cloth_law(p) for p in (plain, moving, plan_of(rules=dict(RULES, cloth=2)))], [(None, 1), ([], 1), ([], 2)])

    def test_springs_of_the_recording(self):
        """springs: числа физики одной вещи по записи боя — в разборе и отпечатке без объяснения; без поля cloth, без why и с чужим полем — отказ."""
        own = {'thing': 'Щупальца.ao', 'force': 70, 'bend': 400, 'why': 'запись'}
        plan = plan_of(rules=dict(RULES, cloth=2, springs=[own]))
        self.assertEqual(plan['springs'], [{'thing': 'Щупальца.ao', 'force': 70.0, 'bend': 400.0}])
        self.assertEqual(bc.loop_plan(plan, plan['loops'][0], 100.0)['springs'], plan['springs'])
        self.assertNotIn('springs', bc.loop_plan(plan_of(), plan_of()['loops'][0], 100.0))
        for bad in (dict(RULES, springs=[own]), dict(RULES, cloth=2, springs=[dict(own, why='')]), dict(RULES, cloth=2, springs=[dict(own, mass=1)]), dict(RULES, cloth=2, springs=[{'thing': 'Щупальца.ao', 'why': 'w'}])):
            with self.assertRaisesRegex(bc.Refused, 'springs'):
                plan_of(rules=bad)

    def test_wave_moves_only_the_cloth(self):
        """Кадры получают новые места только у вершин вещи с тканью; ход босса ткань слышит в осях игры и в её мере."""
        body, skirt = {'name': 'тело'}, {'name': 'юбка'}
        P = [np.full((5, 3), float(n)) for n in range(2)]
        hung, told = [[{'parts': [skirt]}], [{'parts': [skirt]}]], []

        def drape(rows, root, travel, fps):
            told.append((rows, root.tolist(), travel.tolist(), fps))
            return [np.array([[1.0, 2, 3], [4, 5, 6], [7, 8, 9]]) + 10 * n for n in range(len(rows))]
        with mock.patch.object(bc.boss_sway, 'drape', drape):
            bc.wave(P, hung, [body, skirt], [np.array([0, 1]), np.array([0, 2, 2])], np.array([[0.0, 0, 0], [0, 20, 0]]), np.array([0.0, 40, 0]), 2.0)
        self.assertEqual([p[:2].tolist() for p in P], [[[0.0] * 3] * 2, [[1.0] * 3] * 2])
        self.assertEqual(P[0][2:].tolist(), [[2.0, -4, -6], [14, -16, -18], [14, -16, -18]])
        self.assertEqual(P[1][2:].tolist(), [[22.0, -24, -26], [34, -36, -38], [34, -36, -38]])
        (rows, root, travel, fps), = told
        self.assertEqual((len(rows), root[1], travel, fps), (2, [0.0, -10.0, 0.0], [0.0, -20.0, 0.0], bc.FPS))


class BodyTest(unittest.TestCase):
    AO = ('version 2\nextends "Metadata/Monsters/Base"\nClientAnimationController\n{\n\tskeleton = "rig.ast"\n'
          "\tanimations = '[{\"name\": \"slam\", \"events\": [{\"time\": 1.0, \"name\": \"contact\"}, {\"time\": 2.5, "
          "\"name\": \"vomit\"}, {\"time\": 2.4, \"end_time\": 9.0, \"type\": \"TrailsEffectEventType\"}]}]'\n"
          '\tview_of = "slam"\n\tview_name = "slam_short"\n\tview_begin = 500\n\tview_end = 1500\n}\n')
    BASE = ("ClientAnimationController\n{\n\tanimations = '[{\"name\": \"slam\", \"events\": [{\"time\": 0.2, \"name\": "
            "\"smash\"}]}]'\n}\n")

    def body(self, parts=None):
        return bc.Body(TextFiles({'m.ao': self.AO, 'Metadata/Monsters/Base.ao': self.BASE}), 'm.ao', parts)

    def test_events_of_the_parent_file(self):
        """События тела — и те, что записаны в файле, от которого наследует его .ao."""
        self.assertEqual(sorted(e['time'] for e in self.body().events('slam') if e.get('name')), [0.2, 1.0, 2.5])

    def test_views_and_rule_parts(self):
        """Отрезок анимации (view_of игры или parts правила): события его окна со временем от его начала; конец следа —
        не позже конца отрезка."""
        b = self.body({'tail': ['slam', 2.0, None]})
        self.assertEqual(b.span('slam_short'), ('slam', 15.0, 45.0))
        self.assertEqual([(e['name'], e['time']) for e in b.events('slam_short')], [('contact', 0.5)])
        self.assertEqual(b.span('tail'), ('slam', 60.0, None))
        self.assertEqual([round(e['time'], 3) for e in b.events('tail')], [0.5, 0.4])
        self.assertEqual(b.names([['tail', 1], [bc.UNDER, 1]]), {'tail', 'slam'})

    def test_view_with_events_of_its_own(self):
        """view_exclude_event убирает события основы, а свои события отрезка того же вида остаются: он записывает их вместо тех (удар Яманры на первой арене)."""
        ao = ("ClientAnimationController\n{\n\tskeleton = \"rig.ast\"\n\tanimations = '[{\"name\": \"slam\", \"events\": [{\"time\": 1.0, \"name\": \"contact\"}, "
              "{\"time\": 0.5, \"type\": \"ParticleEffectEventType\", \"filename\": \"old.pet\"}]}, {\"name\": \"slam_first\", \"events\": [{\"time\": 0.6, "
              "\"type\": \"ParticleEffectEventType\", \"filename\": \"new.pet\"}]}]'\n"
              '\tview_of = "slam"\n\tview_name = "slam_first"\n\tview_exclude_event = "ParticleEffectEvent"\n}\n')
        b = bc.Body(TextFiles({'m.ao': ao}), 'm.ao')
        self.assertEqual([[e.get('filename') or e['name'] for e in b.events(c)] for c in ('slam', 'slam_first')], [['contact', 'old.pet'], ['contact', 'new.pet']])

    def test_window_middle(self):
        """Окно урона -> мгновение: середина окна, но не позже 0,1 с от его начала; у отрезка — от его начала."""
        b = self.body({'tail': ['slam', 2.0, None]})
        b.melee = {'slam': [(0.25, 0.30), (0.75, 1.0)]}
        self.assertEqual(b.windows('slam', 120), [1.1, 3.1])
        self.assertEqual(b.windows('tail', 120), [1.1])

    def test_hit_that_lands_later(self):
        """after правила: объект на полу бьёт через столько секунд после события; удар за концом петли — отказ."""
        loop = {'seq': [['slam', 1]], 'hits': ['wave']}

        def got(**late):
            plan = dict({'marks': {'wave': ['vomit']}}, **({'late': late} if late else {}))
            return bc.moments_of(Bones({'slam': (120, 0.0)}), 'rig.ast', plan, loop, {'slam': 120}, self.body())['by_hit']
        self.assertEqual([got(), got(wave=1.058), got(other=1.0)], [{'wave': [2.5]}, {'wave': [3.558]}, {'wave': [2.5]}])
        self.assertEqual(got(wave={'vomit': 1.058}), {'wave': [3.558]})                                        # своё ожидание у каждого события
        with self.assertRaisesRegex(bc.Refused, 'wave'):
            got(wave=1.6)

    def test_resting_tail(self):
        """Отрезок правила в конце цепочки — хвост: босс в покое, и две трети хвоста он переходит в первую позу петли. Отрезок,
        который сам себе петля, замыкается коротко; без отрезка перехода нет."""
        rd, body = Bones({'slam': (60, 0.0), 'idle': (120, 500.0)}), self.body({'rest': ['idle', 0, 1.0]})

        def turned(*seq):
            seq = [[c, 1] for c in seq]
            lengths = bc.lengths_of(rd, 'rig.ast', seq, body)
            back, name, n = bc.turn_of(rd, 'rig.ast', {'seq': seq}, lengths, body)
            return name, n, [round(float(bc.smooth(back['tracks'][0][2], bc.AFTER + j, 3)[0]), 1) for j in range(n)]
        name, n, x = turned('slam', 'rest')
        self.assertEqual((name, n), ('idle', 20))
        self.assertTrue(abs(x[0] - 511) < 5 and abs(x[-1]) < 5 and all(b < a for a, b in zip(x, x[1:])))
        name, n, x = turned('rest')
        self.assertEqual((name, n), ('idle', bc.CLOSE))
        self.assertTrue(all(500 <= v <= 530 for v in x))
        self.assertEqual(turned('slam', 'slam_short'), (None, 0, []))

    def test_only_melee_uses_windows(self):
        """Окна урона — только у умения «в упор» (melee): у удара по области или снаряда в той же анимации их нет."""
        game = types.SimpleNamespace(ge={'A': {'ActiveSkill': 0}, 'B': {'ActiveSkill': 1}, 'C': {}},
                                     table=lambda name: [{'Id': 'melee'}, {'Id': 'geometry_attack'}])
        self.assertEqual([bc.swings(game, p) for p in 'ABCD'], [True, False, False, False])


class LayerTest(unittest.TestCase):
    """Добавочный слой движения (append_anim файла действий): щупальца шевелятся, что бы босс ни делал, и на стыке петли не дёргаются."""

    @staticmethod
    def tracks(long):
        t = np.arange(long + 1, dtype=np.float32)
        a, one = 0.4 * np.sin(2 * np.pi * t / long + 0.7), np.ones((long + 1, 3))
        return {'щупальце': (None, np.c_[t, 0 * t, 0 * t, np.sin(a / 2), np.cos(a / 2)].astype(np.float32), None),
                'тело': (np.c_[t, one].astype(np.float32), np.c_[t, 0 * one, t * 0 + 1].astype(np.float32), np.c_[t, 0 * one].astype(np.float32))}

    def test_named_in_the_actions(self):
        text = 'Melee = "hit_01, hit_02" append_anim "дыхание";\nRun = "run_01"\n\tthen "stop_01" append_anim "дыхание";\n// Idle = "idle_01" append_anim "дыхание";\n'
        self.assertEqual(bc.layers_of(text), {'hit_01': 'дыхание', 'stop_01': 'дыхание'})

    def test_whole_rounds(self):
        """В петле целое число кругов слоя, каждый чуть быстрее или медленнее своего: последний кадр переходит в первый. Кости, которых слой
        не трогает, в него не входят."""
        for total, pace in ((100, 1.2), (60, 1.0), (50, 1.2), (130, 120 / 130)):
            layer = bc.Layer(self.tracks(60), total)
            self.assertEqual((list(layer.tracks), layer.whole, round(layer.pace, 6)), (['щупальце'], True, round(pace, 6)))
            np.testing.assert_allclose(layer.at(total)['щупальце'][1], layer.at(0)['щупальце'][1], atol=1e-6)
            self.assertGreater(np.abs(layer.at(total / 3)['щупальце'][1] - layer.at(0)['щупальце'][1]).max(), 0.02)

    def test_short_loop(self):
        """Круг слоя в короткую петлю не вмещается: он идёт своим ходом и всю петлю переходит к своему началу — без рывка."""
        layer = bc.Layer(self.tracks(60), 30)
        self.assertEqual((layer.whole, layer.pace), (False, 1.0))
        turns = np.array([layer.at(n)['щупальце'][1][0, 1:] for n in range(31)])
        np.testing.assert_allclose(turns[30], turns[0], atol=1e-6)
        np.testing.assert_allclose(np.linalg.norm(turns, axis=1), 1.0, atol=1e-6)
        self.assertLess(np.abs(np.diff(turns, axis=0)).max(), 0.05)

    def test_goes_by_the_loop(self):
        """Слой идёт по кадрам петли, а не анимации под ним; снятый (over без имени), он скелета не меняет."""
        own = {'anims': [{'name': 'удар', 'fps': bc.FPS}, {'name': 'дыхание', 'fps': bc.FPS}], 'anim': {'name': 'удар', 'fps': bc.FPS}, 'tracks': {}}
        with mock.patch.object(bc.boss_model.Reader, 'skeleton', lambda rd, path, anim=None, add=None: dict(own, **({'add': self.tracks(60)} if add else {}))):
            rd = bc.Reader(None)
            rd.over('дыхание', 10, 100)
            got = rd.skeleton('тело.ast', 'удар', rd.append)
            np.testing.assert_allclose(got['add']['щупальце'][1], bc.Layer(self.tracks(60), 100).at(10)['щупальце'][1])
            rd.over(None, 11, 100)
            self.assertEqual((rd.append, 'add' in rd.skeleton('тело.ast', 'удар', rd.append)), (None, False))


    def test_bodies_on_the_body(self):
        """riders: каждое тело на теле идёт своим кругом по кадрам петли; дорожки, что не шевелятся, у него свои, а позу соседа с другой анимацией не трогает."""
        shown = {'idle_01': self.tracks(60), 'idle_02': self.tracks(30)}
        with mock.patch.object(bc.boss_model.Reader, 'skeleton', lambda rd, path, anim=None, add=None: {'anims': [{'name': anim, 'fps': bc.FPS}], 'anim': {'name': anim, 'fps': bc.FPS}, 'tracks': dict(shown[anim])}), \
                mock.patch.object(bc.boss_model.Reader, 'ao_info', lambda rd, ao: {'skeleton': 'труп.ast'}):
            shared = {}
            rd = bc.Reader(None, cache=shared)
            for n in (0, 10):
                rd.ride({'Один.ao': 'idle_01', 'Два.ao': 'idle_02'}, n, 60)
            got = [rd.skeleton('труп.ast', c)['tracks'] for c in ('idle_01', 'idle_02')]
            for tr, c in zip(got, ('idle_01', 'idle_02')):
                np.testing.assert_allclose(tr['щупальце'][1], bc.Layer(shown[c], 60).at(10)['щупальце'][1], atol=1e-6)
                self.assertIn('тело', tr)
            self.assertGreater(len(bc.Reader(None, cache=shared).skeleton('труп.ast', 'idle_01')['tracks']['щупальце'][1]), 1)      # общий кэш поза не портит

    def test_layer_is_in_the_stamp_of_every_loop(self):
        """Кэш скелетов у петель связки общий: слой читает первая, а изменит его патч — переснимать все, кто его носит."""
        shared, tracks = {}, self.tracks(60)
        with mock.patch.object(bc.boss_model.Reader, 'skeleton', lambda _rd, _path, anim=None, add=None: {'tracks': {}, 'add': tracks, 'anims': []}), \
                mock.patch.object(bc, 'in_frames', lambda sk, _add=None: sk):
            for _loop in range(3):
                rd = bc.Reader(None, cache=shared)
                rd.over('дыхание', 0, 1)
                rd.layer('тело.ast', 'удар', 'дыхание')
                self.assertIn('дыхание', rd.used.get('тело.ast', ()))


class ThingTest(unittest.TestCase):
    """Вещь арены, которая бьёт сама (helpers с object): машина за её краем, многогранники по углам."""
    AO = 'Metadata/Arena/Tower.ao'
    OWN = {'object': AO, 'scale': 2.0, 'look': [1, 2, 30], 'lift': 2500, 'hits': {'ring': {'clips': ['work_01'], 'why': 'звонит сама'}}}

    def setUp(self):
        self.game = FakeGame()
        for n, v in enumerate(self.game.mv.values()):
            v['_index'] = 40 + n
        self.game.files.texts[self.AO.lower()] = 'version 2\nClientAnimationController\n{\n\tdefault_animation = "hum_01"\n}\n'

    def plan(self, own=None, **rules):
        return plan_of(self.game, dict(RULES, helpers={'tower': own or self.OWN}, **rules))

    def test_its_own_motion(self):
        """Удар, названный в её hits, показывает она, а не босс; её файл, рост, цель камеры и пол под ней — из правила; покой — её default_animation."""
        plan = self.plan()
        tower = plan['helpers']['tower']
        self.assertEqual([(lp['key'], lp['seq'], lp['hits']) for lp in tower['loops']], [('tower-work_01', [['work_01', 1]], ['ring'])])
        self.assertEqual((tower['variety']['AOFiles'], tower['act_text'], tower['size'], tower['look'], tower['lift']), ([self.AO], 'Idle = "hum_01"', 2.0, [1.0, -2.0, 30.0], 2500.0))
        self.assertNotIn('ring', [a['key'] for a in plan['attacks']])
        self.assertEqual(tower['variety']['_index'], plan['variety']['_index'])         # пыль вокруг неё — с арены босса

    def test_boss_and_thing_answer_together(self):
        """Ключ и в hits связки, и у вещи: сначала показывает босс, потом она."""
        plan = self.plan(dict(self.OWN, hits={'swipe': {'clips': ['work_01'], 'why': 'отвечает на удар'}}))
        both = [[lp['key'] for lp in part['loops'] if 'swipe' in lp['hits']] for part in (plan, plan['helpers']['tower'])]
        self.assertEqual(both, [[], ['tower-work_01']])
        plan = self.plan(dict(self.OWN, hits={'swipe': {'clips': ['work_01'], 'why': 'отвечает на удар'}}), hits={'swipe': {'clips': ['attack_01'], 'why': 'бьёт сам'}})
        both = [[lp['key'] for lp in part['loops'] if 'swipe' in lp['hits']] for part in (plan, plan['helpers']['tower'])]
        self.assertTrue(both[0] and all(k.endswith('attack_01') for k in both[0]))
        self.assertEqual(both[1], ['tower-work_01'])

    def test_refused(self):
        for own in ({'object': self.AO}, dict(self.OWN, monster='Metadata/Arm'), {'monster': 'Metadata/Arm', 'look': [0, 0, 1]}, {'monster': 'Metadata/Arm', 'scale': 2.0}):
            self.assertRaises(boss_model.Refused, self.plan, own)

    def test_camera(self):
        """Вещь больше кадра видна в том же масштабе, что босс, а смотрит камера туда, куда велело правило; без камеры босса масштаба нет."""
        cam = {'look': [0.0, 0.0, 200.0], 'dist': 1700.0, 'size': 1200.0}
        self.assertEqual(bc.camera_for({'look': [1.0, -2.0, 30.0]}, None, None, cam), dict(cam, look=[1.0, -2.0, 30.0]))
        self.assertRaises(boss_model.Refused, bc.camera_for, {'look': [1.0, -2.0, 30.0]}, None, None)


class ServerTest(unittest.TestCase):
    """Чего в файле тела нет, а на записи боя видно: события (told), исчезновение (vanish) и поворот за героем (swing)."""

    def test_told_events(self):
        rule = {'told': {'slam': [{'name': 'пуск', 'time': 1.5, 'position': [0, -10, -100], 'why': 'запись боя'}]}}
        told = bc.told_of(rule)
        self.assertEqual(told, {'slam': [{'type': 'StandardEventType', 'name': 'пуск', 'time': 1.5, 'position': [0.0, -10.0, -100.0]}]})
        b = bc.Body(TextFiles({'m.ao': BodyTest.AO, 'Metadata/Monsters/Base.ao': BodyTest.BASE}), 'm.ao', {'tail': ['slam', 1.0, None]}, told)
        self.assertEqual([[round(e['time'], 3) for e in b.events(c) if e.get('name') == 'пуск'] for c in ('slam', 'tail')], [[1.5], [0.5]])
        for bad in ({'name': 'пуск', 'time': 1.5}, {'name': 'пуск', 'why': '…'}, {'time': 1.5, 'why': '…'}, {'name': 'пуск', 'time': 1, 'why': '…', 'position': [1, 2]}, {'name': 'пуск', 'time': 1, 'why': '…', 'speed': 5}):
            self.assertRaises(boss_model.Refused, bc.told_of, {'told': {'slam': [bad]}})

    def test_body_vanishes(self):
        """Тела не видно, пока величина больше половины. С «auto_reset»: false она держится и в следующих анимациях, пока её не сменит своя."""
        def gone(**more):
            b = bc.Body(TextFiles({'m.ao': BodyTest.AO, 'Metadata/Monsters/Base.ao': BodyTest.BASE}), 'm.ao')
            b.raw = {'нырок': [dict({'type': 'TimelineParameterEventType', 'name': 'вид', 'time': 0.0, 'curve': '2 0 0 Linear 0.2 1 Linear'}, **more)],
                     'выход': [{'type': 'TimelineParameterEventType', 'name': 'вид', 'time': 0.0, 'curve': '2 0 1 Custom 0 0 0.5 0 Linear'}]}
            spans = [('нырок', 0.0, 10.0)] * 10 + [('покой', 0.0, None)] * 5 + None_ + [('выход', 0.0, None)] * 20
            return ''.join('.x'[int(v)] for v in b.gone('вид', spans, [*range(10), *range(5), *range(2), *range(20)]))
        None_ = [None] * 2                                     # между ними босс под полом
        self.assertEqual(gone(auto_reset=False), '....xxxxxx' + 'xxxxx' + 'xx' + 'x' * 8 + '.' * 12)
        self.assertEqual(gone(), '....xxxxxx' + '.....' + '..' + 'x' * 8 + '.' * 12)

    def test_torn_off_part(self):
        """shed: между двумя событиями анимации части тела нет — её точки сходятся в одну; опечатка в событии, части или порядке — отказ."""
        rows = bc.shed_of({'shed': {'рывок': [{'from': 'оторвал', 'to': 'отросла', 'shapes': ['рука'], 'why': 'запись боя'}, {'from': 1.0, 'shapes': ['шип'], 'why': '…'}]}})
        self.assertEqual(rows, {'рывок': [['оторвал', 'отросла', ['рука']], [1.0, None, ['шип']]]})
        parts, maps = [{'shape': 'тело'}, {'shape': 'рука'}, {'shape': None}, {'shape': 'шип'}, {'shape': 'рука'}], [np.arange(k) for k in (3, 2, 4, 1, 2)]
        events = {'рывок': [{'name': 'оторвал', 'time': 0.2}, {'name': 'отросла', 'time': 0.4}]}
        frames = [('покой', 0.25), None] + [('рывок', n / 10) for n in range(12)]
        got = bc.shed_points(rows, parts, maps, events, frames)
        self.assertEqual([(np.flatnonzero(f).tolist(), v.tolist()) for f, v in got], [([4, 5], [3, 4, 10, 11]), ([12, 13], [9])])
        self.assertEqual(bc.shed_points({}, parts, maps, events, frames), [])
        for bad in (['нет такого', None, ['рука']], ['оторвал', 'нет такого', ['рука']], ['отросла', 'оторвал', ['рука']], ['оторвал', None, ['нога']]):
            self.assertRaises(boss_model.Refused, bc.shed_points, {'рывок': [bad]}, parts, maps, events, frames)
        for bad in ({'from': 1}, {'from': 1, 'shapes': ['рука']}, {'shapes': ['рука'], 'why': '…'}, {'from': 1, 'shapes': [], 'why': '…'}, {'from': 1, 'shapes': ['рука'], 'why': '…', 'till': 2}):
            self.assertRaises(boss_model.Refused, bc.shed_of, {'shed': {'рывок': [bad]}})

    SCRIPT = '''extends "Metadata/Monsters/Golem/Parent"
client { StateMachine {
    on_or_create_state_breath_1 = { AddAttached( 'fx/струя.ao', jaw ); PlayTextAudio( 'крик', 'b, c' ); Call( glow ); }
    // on_state_breath_0 = { DisableRendering(); }
    on_state_breath_0 = { RemoveAttachedObjectFromBones( jaw ); SetLightState( off, 0.5 ); RemoveEffectPack( 'fx/чужой.epk' ); }
    leave = { AddEffectPack( 'fx/уход.epk' ); AddEffectPack( 'fx/дым.epk', 0.75 ); Delay( 0.25, { DisableRendering(); HideMeshSegments( рука|плечо, нога ); } ); }
    back = { EnableRendering(); RemoveEffectPack( 'fx/уход.epk' ); ShowMeshSegment( рука ); PlayEffect( 'fx/пыль.ao' ); }
    maybe = { if( GetState( x ) == 1 ) DisableRendering(); }
    grow = { SetObjectSize( 2 ); }
    big = { AddAttached( 'fx/струя.ao', jaw, 1.4 ); }
} }'''

    def test_script_of_monster(self):
        """script: обработчики сценария (.ot) становятся событиями анимации. Свой файл раньше наследуемого, Call и Delay раскрыты, снятая вещь
        кончается; условие, незнакомый вызов, опечатка — отказ."""
        files = TextFiles({'m.ao': BodyTest.AO, 'Metadata/Monsters/Base.ao': BodyTest.BASE, 'Metadata/Monsters/Golem/Golem.ot': self.SCRIPT,
                           'Metadata/Monsters/Golem/Parent.ot': 'client { glow = { SetLightState( on, 0.1 ); } leave = { PlayAnimation( never ); } }'})
        variety = {'Id': 'Golem', 'BaseMonsterTypeIndex': 'Metadata/Monsters/Golem/Golem', 'AOFiles': ['m.ao']}
        got = lambda *rows: bc.script_of(files, variety, {'script': {'slam': [{'at': at, 'do': do, 'why': 'запись боя'} for at, do in rows]}})
        told, shed, hidden = got(('contact', 'on_or_create_state_breath_1'), ('vomit', 'on_state_breath_0'))
        self.assertEqual((told, shed, hidden), ({'slam': [
            {'type': 'AttachedAnimatedObjectEventType', 'time': 1.0, 'filename': 'fx/струя.ao', 'from': {'parent_bone': 'jaw'}, 'end_time': 2.5},
            {'type': 'LightStateEventType', 'time': 1.0, 'end_time': 1.1, 'state_name': 'on'},
            {'type': 'LightStateEventType', 'time': 2.5, 'end_time': 3.0, 'state_name': 'off'}]}, {}, False))
        self.assertEqual(got(('contact', 'on_or_create_state_breath_1'))[0]['slam'][0]['end_time'], 1e6)               # не сняли — до конца анимации
        told, shed, hidden = got((2.0, 'back'), (0.5, 'leave'))                                                         # порядок — по времени, а не по строкам правила
        self.assertEqual([(e['type'], e['time'], e.get('end_time'), e.get('filename') or e.get('ao_type')) for e in told['slam'][:3]], [
            ('EffectPackEventType', 0.5, 2.0, 'fx/уход.epk'), ('EffectPackEventType', 0.5, 1.25, 'fx/дым.epk'), ('AnimatedObjectEventType', 2.0, None, 'fx/пыль.ao')])
        self.assertEqual((shed, hidden), ({'slam': [[0.75, 2.0, ['рука']], [0.75, None, ['нога', 'плечо']]]}, True))
        b = bc.Body(files, 'm.ao', None, told)
        spans, times = [('slam', 0.0, None)] * 90 + [('покой', 0.0, None)] * 3, [*range(90), *range(3)]
        self.assertEqual(np.flatnonzero(b.gone(bc.UNSEEN, spans, times)).tolist(), list(range(23, 60)))
        self.assertEqual(got((1.0, 'DisableRendering()')), ({'slam': [{'type': 'TimelineParameterEventType', 'name': bc.UNSEEN, 'time': 0.0, 'auto_reset': False,
                                                                        'curve': '3 0.0000 0 Linear 0.9999 0 Linear 1.0000 1 Linear'}]}, {}, True))
        for bad in (('contact', 'maybe'), ('contact', 'grow'), ('contact', 'big'), ('contact', 'нет такого'), ('нет такого', 'back')):
            self.assertRaises(boss_model.Refused, got, bad)
        for bad in ({'at': 1.0, 'do': 'back'}, {'do': 'back', 'why': '…'}, {'at': 1.0, 'do': 'back', 'why': '…', 'till': 2}):
            self.assertRaises(boss_model.Refused, bc.script_of, files, variety, {'script': {'slam': [bad]}})

    def test_frames_to_check(self):
        """Кадры для проверки фигуры берутся там, где тело есть."""
        pos, gone = np.zeros((10, 3, 3)), np.array([True, True, False, False, True, True, True, False, False, False])
        self.assertEqual((bc.seen_frames(pos, False), bc.seen_frames(pos, False, np.zeros(10, bool)), bc.seen_frames(pos, False, gone)), ([0, 5], [0, 5], [2, 3]))

    def test_turns_after_the_hero(self):
        """swing: босс поворачивается, ведя луч, — от «вперёд» к +x; между узлами ровно, до первого и после последнего — стоит."""
        rule = {'swing': {'at': {'луч': [[1, 0], [2, 90]]}, 'why': 'запись боя'}}
        nodes = bc.swing_of(rule)
        self.assertEqual(nodes, {'луч': [[1.0, 0.0], [2.0, 90.0]]})
        t = np.arange(91, dtype=np.float32)
        sk = {'parents': [-1], 'bones': [{'m': np.eye(4)}], 'tracks': {0: (None, np.c_[t, 0 * t, 0 * t, 0 * t, 0 * t + 1].astype(np.float32), np.c_[t, 0 * t, 0 * t - 100, 0 * t - 5].astype(np.float32))}}
        _size, turn, place = bc.swung(sk, nodes['луч'])['tracks'][0]
        at = lambda s: [np.round(bc.smooth(place, s * bc.FPS, 3), 3).tolist(), round(2 * float(np.degrees(np.arctan2(*bc.smooth(turn, s * bc.FPS, 4)[2:]))), 3)]
        self.assertEqual([at(0.5), at(2.0), at(3.0)], [[[0.0, -100.0, -5.0], 0.0], [[100.0, 0.0, -5.0], 90.0], [[100.0, 0.0, -5.0], 90.0]])
        half = at(1.5)
        self.assertEqual([half[1], round(-half[0][0] / half[0][1], 3)], [45.0, 1.0])
        body = types.SimpleNamespace(span=lambda c: {'начало': ('начало', 0.0, None), 'хвост': ('луч', 30.0, None)}[c])
        facing = lambda s: bc.facing({'swing': nodes}, body, [(0.0, 'начало'), (2.0, 'хвост')], s)
        self.assertEqual([facing(1.0), facing(2.0), facing(2.5), facing(9.0)], [0.0, 0.0, 45.0, 90.0])
        for bad in ({'at': {'луч': [[1, 0]]}, 'why': '…'}, {'at': {'луч': [[2, 0], [1, 5]]}, 'why': '…'}, {'at': {'луч': [[1, 0], [2, 5]]}}, {'at': {}, 'why': '…'}, {'at': {'луч': [[1, 0], [2, 5, 7, 7]]}, 'why': '…'}):
            self.assertRaises(boss_model.Refused, bc.swing_of, {'swing': bad})

    def test_starts_already_turned(self):
        """«анимация@градусы» в parts: то же движение после разворота — корень повёрнут с первого кадра, а события и окна урона — его же."""
        self.assertEqual([bc.turned(x) for x in ('укус', 'укус@180', None)], [('укус', 0.0), ('укус', 180.0), ('', 0.0)])
        t = np.arange(3, dtype=np.float32)
        sk = {'parents': [-1], 'bones': [{'m': np.eye(4)}], 'tracks': {0: (None, np.c_[t, 0 * t, 0 * t, 0 * t, 0 * t + 1].astype(np.float32), np.c_[t, 0 * t, 0 * t - 100, 0 * t - 5].astype(np.float32))}}
        rd = types.SimpleNamespace(cache={}, skeleton=lambda path, anim, add=None: sk)
        _size, _turn, place = bc.Reader.skeleton(rd, 'rig.ast', 'укус@90')['tracks'][0]
        self.assertEqual(np.round(bc.smooth(place, 0.0, 3), 3).tolist(), [100.0, 0.0, -5.0])
        body = types.SimpleNamespace(span=lambda c: {'туда': ('укус', 0.0, None), 'обратно': ('укус@180', 0.0, None)}[c])
        self.assertEqual([bc.facing({}, body, [(0.0, 'туда'), (2.0, 'обратно')], t) for t in (1.0, 3.0)], [0.0, 180.0])
        b = bc.Body(TextFiles({'m.ao': BodyTest.AO, 'Metadata/Monsters/Base.ao': BodyTest.BASE}), 'm.ao', {'назад': ['slam@180', None, None]})
        self.assertTrue(b.events('slam'))
        self.assertEqual(b.events('назад'), b.events('slam'))

    def test_flies_after_the_hero(self):
        """Узлы swing с местами переносят босса по земле: полёт химеры; поворот — из тех же узлов, путь отрезка — от его начала."""
        nodes = bc.swing_of({'swing': {'at': {'полёт': [[1, 0, 0, 0], [2, 40, 0, -300], [3, 90, 200, -300]]}, 'why': 'запись боя'}})
        body = types.SimpleNamespace(span=lambda c: {'весь': ('полёт', 0.0, None), 'хвост': ('полёт', 60.0, None), 'шаг': ('шаг', 0.0, None)}[c])
        ways = bc.glides_of({'swing': nodes}, body, ['весь', 'хвост', 'шаг'])
        self.assertEqual([(a, b, way.tolist()) for a, b, way in ways['весь']], [(1.0, 2.0, [0.0, -300.0, 0.0]), (2.0, 3.0, [200.0, 0.0, 0.0])])
        self.assertEqual(([w[:2] for w in ways['хвост']], ways['шаг']), ([(-1.0, 0.0), (0.0, 1.0)], []))
        m = bc.Motion({})
        m.moves = {'весь': ways['весь']}
        self.assertEqual([m.root_at([(0.5, 'весь')], t).tolist() for t in (1.0, 2.0, 9.0)], [[0.0, 0.0, 0.0], [0.0, 150.0, 0.0], [200.0, 300.0, 0.0]])
        self.assertEqual(bc.facing({'swing': nodes}, body, [(0.0, 'весь')], 2.5), 65.0)


class FigureTest(unittest.TestCase):
    """Проверка снимка фигуры: пустой снимок — ошибка, если тело на этом кадре должно быть видно."""

    def look(self, frames, empty):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / 'петля'
            home.mkdir()
            camera = {'look': [0.0, 0.0, 100.0], 'dist': 600.0, 'size': 200.0}
            (home.parent / 'camera.json').write_text(json.dumps(camera), encoding='utf-8')
            body = np.array([[x, y, -z] for x in (-40.0, 40.0) for y in (-20.0, 20.0) for z in (0.0, 180.0)], np.float32)
            pos = np.stack([body + np.float32(shift) for shift in frames])
            np.savez(home / 'anim.npz', frames=pos, faces=np.array([[0, 1, 2]]), root=np.zeros((len(pos), 3), np.float32), fps=np.array(30.0), look=np.array([0, 1]))
            for n in (0, 1):
                px = np.zeros((8, 8, 4), np.uint8)
                if n not in empty:
                    px[...] = 200, 200, 200, 255
                Image.fromarray(px).save(home / ('check-%d.png' % n))
            return bc.figure_check(home)[0]

    def test_an_empty_picture_is_a_fault_only_when_the_body_is_in_view(self):
        here, aside = (0.0, 0.0, 0.0), (3000.0, 0.0, 0.0)
        self.assertIsNone(self.look([here, here], ()))
        self.assertEqual(self.look([here, here], (1,)), 'фигура пустая (кадр 1)')
        self.assertIsNone(self.look([aside, here], (0,)))                   # рывок из тумана: на первом кадре волка ещё нет
        self.assertIn('на обоих', self.look([aside, aside], (0, 1)))


class CameraTest(unittest.TestCase):
    @staticmethod
    def poses():
        rng = np.random.default_rng(5)
        out = []
        for k in range(40):
            box = rng.uniform([-50, -50, 0], [50, 50, 300], (400, 3)).astype(np.float32)
            if k == 7:
                box[:, 1] += 400          # один размах далеко в сторону: 97 % кадров важнее одного
            out.append(box)
        return out

    def test_frame_keeps_97_percent(self):
        """Камера связки: одна на все позы; размах одного кадра из сорока за край не тянет камеру прочь; повторный
        расчёт — те же числа (снимок и пересборка сверяют камеру)."""
        cam = bc.fit_camera(self.poses())
        self.assertEqual(cam, bc.fit_camera(self.poses()))
        back, fwd, right, up = bc.camera_axes()
        pos = np.array(cam['look']) + back * cam['dist']
        inside = 0
        for p in self.poses():
            d = p[::2].astype(np.float64) - pos
            z = d @ fwd
            x, y = (d @ right) / z / bc.HALF, (d @ up) / z / bc.HALF
            inside += bool((np.abs(x) <= 1.0).mean() > 0.99 and (np.abs(y) <= 1.0).mean() > 0.99)
        self.assertGreaterEqual(inside, 39)

    def test_places_of_the_hits(self):
        """Место удара на полу камера держит в кадре целиком: круг точек вокруг записи события (или объекта, который оно ставит);
        чего в анимации нет, того правило назвать не может."""
        body = types.SimpleNamespace(raw={'slam_01': [{'name': 'contact', 'position': [10.0, -200.0, 0.0]}, {'name': 'step'},
                                                      {'ao_type': 'Metadata/x/hit.ao', 'offset': [0.0, 50.0, 0.0]}]})
        one, two = bc.zones_of({'zones': {'slam_01': {'contact': 140, 'hit.ao': 20}}}, body)
        self.assertEqual(one.shape, (48, 3))
        np.testing.assert_allclose(one.mean(0), [10.0, 200.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(np.linalg.norm(one - one.mean(0), axis=1), 140.0)
        np.testing.assert_allclose(two.mean(0), [0.0, -50.0, 0.0], atol=1e-6)
        self.assertEqual(bc.zones_of({'zones': {}}, body), [])
        for lost in ({'slam_01': {'нет': 5}}, {'slam_01': {'step': 5}}, {'slam_09': {'contact': 5}}):
            with self.assertRaises(bc.Refused):
                bc.zones_of({'zones': lost}, body)

    def test_places_the_rule_holds(self):
        """Круги hold — по полу арены, их размер босса не касается; места из записей его анимаций растут вместе с ним."""
        body = types.SimpleNamespace(raw={'slam_01': [{'name': 'contact', 'position': [10.0, -200.0, 0.0]}]})
        own, held = bc.zones_of({'zones': {'slam_01': {'contact': 140}}, 'holds': [[30.0, -40.0, 60.0]], 'size': 2.0}, body)
        np.testing.assert_allclose(own.mean(0), [20.0, 400.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(held.mean(0), [30.0, 40.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(np.linalg.norm(held - held.mean(0), axis=1), 60.0)

    def test_whole_share_keeps_every_tip(self):
        """Доля 100 в правиле: в поля встаёт каждая точка каждой позы, и та одна, что далеко в стороне."""
        poses = self.poses()
        for p in poses:
            p[0] = p[1]                               # точка-«кончик лапы» — среди прочих
        poses[3][2] = [0.0, 0.0, 520.0]
        cam = bc.fit_camera(poses, share=100)
        back, fwd, right, up = bc.camera_axes()
        pos = np.array(cam['look']) + back * cam['dist']
        for p in poses:
            d = p[::2].astype(np.float64) - pos
            z = d @ fwd
            self.assertLessEqual(float(np.abs((d @ right) / z / bc.HALF).max()), 0.95)
            self.assertLessEqual(float(np.abs((d @ up) / z / bc.HALF).max()), 0.96)

    def test_room_above_the_boss(self):
        """Поле top правила: верх поз встаёт ниже, низ остаётся у нижнего поля — место дугам, что поднимаются выше тела."""
        poses, tops = self.poses(), []
        back, fwd, right, up = bc.camera_axes()
        for more in ({}, {'top': 0.8}):
            cam = bc.fit_camera(poses, share=100, **more)
            pos = np.array(cam['look']) + back * cam['dist']
            y = np.concatenate([((p[::2] - pos) @ up) / ((p[::2] - pos) @ fwd) / bc.HALF for p in poses])
            tops.append((float(y.max()), float(y.min())))
        self.assertLessEqual(tops[1][0], 0.82)
        self.assertGreater(tops[0][0] - tops[1][0], 0.05)
        self.assertGreaterEqual(tops[1][1], -0.96)

    def test_never_closer_than_near(self):
        """Помощник мельче босса встаёт в кадр в масштабе босса: камера не ближе near, а поза — всё равно посередине."""
        poses = [np.random.default_rng(3).uniform([-20, -20, 0], [20, 20, 60], (400, 3)) + [300, 0, 0]]
        close, far = bc.fit_camera(poses, share=100), bc.fit_camera(poses, share=100, near=900.0)
        self.assertLess(close['dist'], 900.0)
        self.assertEqual((far['dist'], far['size']), (900.0, close['size']))
        back, fwd, right, up = bc.camera_axes()
        d = poses[0] - (np.array(far['look']) + back * far['dist'])
        for axis in (right, up):
            x = d @ axis / (d @ fwd)
            self.assertAlmostEqual(x.min() + x.max(), 0.0, delta=0.004)

    def test_poses_above_the_floor(self):
        """В образец камеры у петли с полом идёт только то, что над ним; кадр, где над полом почти ничего, — не в счёт."""
        tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        try:
            n = bc.REF_VERTS * 100
            up = np.c_[np.zeros((n, 2)), np.linspace(-50, 50, n)]
            pos = np.stack([up, up, up, up - [0, 0, 100.0]]).astype(np.float32)
            np.savez(tmp / 'cut.npz', frames=pos, root=np.zeros((4, 3)), cut=np.array(True))
            np.savez(tmp / 'old.npz', frames=pos, root=np.zeros((4, 3)))
            got = bc.ref_poses([tmp / 'cut.npz'])
            self.assertEqual([len(p) for p in got], [50])
            self.assertTrue((got[0][:, 2] > 0).all())
            self.assertEqual([len(p) for p in bc.ref_poses([tmp / 'old.npz'])], [100, 100])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_camera_moved(self):
        cam = {'look': [0.0, 0.0, 100.0], 'dist': 1000.0, 'size': 400.0}
        self.assertFalse(bc.camera_moved(cam, dict(cam, look=[1.0, 0.0, 100.0])))
        self.assertTrue(bc.camera_moved(cam, dict(cam, dist=1010.0)))
        self.assertTrue(bc.camera_moved(None, cam))
        self.assertTrue(bc.camera_moved(cam, dict(cam, spot={'at': [0.0, 100.0], 'long': 300.0, 'turn': 1.5})))

    def test_light_spot(self):
        """Босс рядом с целью камеры — пятно круглое, как было; далеко — овал накрывает и его, и прежнюю дальнюю границу круга."""
        cam = {'look': [-55.0, 154.0, 27.0], 'dist': 2276.0, 'size': 1553.0}
        self.assertIsNone(bc.light_spot(cam))
        cam = {'look': [-16.0, 548.0, 45.0], 'dist': 2112.0, 'size': 1986.0}
        got, wide = bc.light_spot(cam), bc.FADE_IN * bc.HALF * 2112.0
        along = lambda x, y: ((x - got['at'][0]) * math.cos(got['turn']) + (y - got['at'][1]) * math.sin(got['turn'])) / got['long']
        self.assertLess(abs(along(0.0, 0.0)), 0.6)
        end = 1 + wide / math.hypot(-16.0, 548.0)
        self.assertAlmostEqual(along(-16.0 * end, 548.0 * end), 1.0, places=6)
        self.assertEqual(bc.camera_for({'look': [0.0, 10.0, 30.0], 'oval': True}, None, None, dict(cam, spot=got)), dict(cam, look=[0.0, 10.0, 30.0]))
        self.assertEqual(bc.camera_for({'look': [-16.0, 548.0, 45.0], 'oval': True}, None, None, cam), dict(cam, spot=got))
        self.assertNotIn('spot', bc.camera_for({'look': [-16.0, 548.0, 45.0]}, None, None, cam))

    def test_light_spot_of_the_rule(self):
        """Удар ложится вокруг босса: концы пятна называет правило, а за край кадра пятно не выходит."""
        cam = {'look': [-13.5, 352.4, 34.0], 'dist': 1364.0, 'size': 1285.0}
        pool = bc.pool_of({'pool': {'back': 560, 'front': 880, 'why': 'кольцо'}})
        got = bc.light_spot(cam, pool)
        along = lambda t: (np.array([-13.5, 352.4]) / math.hypot(-13.5, 352.4) * t - got['at']) @ [math.cos(got['turn']), math.sin(got['turn'])] / got['long']
        np.testing.assert_allclose([along(-560), along(880)], [-1.0, 1.0], atol=1e-9)
        self.assertEqual(bc.camera_for({'look': [-13.5, 352.4, 34.0], 'oval': True, 'pool': pool}, None, None, cam), dict(cam, spot=got))
        np.testing.assert_allclose(bc.light_spot(dict(cam, look=[0.0, 0.0, 34.0]), [300, 400])['at'], [0.0, 50.0], atol=1e-9)      # цель под боссом: «вперёд» — к нам
        for wrong in ([560, 1100], [2500, 880]):
            with self.assertRaises(bc.Refused):
                bc.light_spot(cam, wrong)
        for wrong in ({'back': 560, 'front': 880}, {'back': 0, 'front': 880, 'why': 'кольцо'}, {'back': 560, 'why': 'кольцо', 'long': 3}):
            with self.assertRaises(bc.Refused):
                bc.pool_of({'pool': wrong})


class ClimbTest(unittest.TestCase):
    """Камера поднимается за телом, которое взлетает выше кадра (climb_of)."""

    CAM = {'look': [0.0, 0.0, 200.0], 'dist': 1700.0, 'size': 1000.0}

    def flight(self, high, count=120, at=60):
        """Две точки тела — ноги и голова; на кадрах at ± 5 тело взлетает на high."""
        up = np.array([high if abs(n - at) <= 5 else 0.0 for n in range(count)])
        return np.stack([np.stack([[0.0, 0.0, h], [0.0, 0.0, 300.0 + h]]) for h in up]).astype(np.float32), np.zeros((count, 3), np.float32)

    def tops(self, frames, root, climb):
        back, fwd, _right, up = bc.camera_axes(bc.PITCH, bc.YAW)
        q = frames - root[:, None] - np.array([[[0.0, 0.0, c]] for c in climb]) - (np.array(self.CAM['look']) + back * self.CAM['dist'])
        return ((q @ up) / (q @ fwd) / bc.HALF).max(1)

    def test_in_frame(self):
        frames, root = self.flight(200.0)
        self.assertLess(self.tops(frames, root, np.zeros(120)).max(), 1.0)
        self.assertIsNone(bc.climb_of(frames, root, False, self.CAM))

    def test_climbs(self):
        frames, root = self.flight(800.0)
        self.assertGreater(self.tops(frames, root, np.zeros(120)).max(), 1.0)
        got = bc.climb_of(frames, root, False, self.CAM)
        self.assertLessEqual(self.tops(frames, root, got).max(), bc.CLIMB_TOP + 1e-6)
        self.assertAlmostEqual(self.tops(frames, root, got)[60], bc.CLIMB_TOP, places=5)        # не выше нужного
        self.assertEqual((got[0], got[119]), (0.0, 0.0))
        self.assertLess(np.abs(np.diff(got)).max(), got.max() / 10)                         # без рывка
        root = root + np.array([[0.0, -30.0 * n, 0.0] for n in range(120)], np.float32)     # ход по полу подъёму не помеха
        np.testing.assert_allclose(bc.climb_of(frames + root[:, None], root, False, self.CAM), got, atol=0.01)

    def test_flies_out_of_the_frame(self):
        """Босс, который по правилу улетает за кадр (soar): камера за ним не поднимается, а кадры, где он улетел, её не решают —
        даже если отдельные его точки остались на полу."""
        frames, root = self.flight(1500.0)
        self.assertIsNone(bc.climb_of(frames, root, False, self.CAM, 600.0))
        self.assertIsNotNone(bc.climb_of(frames, root, False, self.CAM, 9000.0))
        with tempfile.TemporaryDirectory() as d:
            many = np.repeat(frames, bc.REF_VERTS * 2, axis=1)
            many[60, 0] = 0.0
            for name in ('пике', 'удар'):
                Path(d, name).mkdir()
                np.savez(Path(d, name, 'anim.npz'), frames=many, root=root)
            paths = [Path(d, n, 'anim.npz') for n in ('пике', 'удар')]
            top = lambda poses: max(p[:, 2].max() for p in poses)
            self.assertGreater(top(bc.ref_poses(paths)), 1500.0)
            self.assertGreater(top(bc.ref_poses(paths, soar={str(paths[0]): 600.0})), 1500.0)     # у «удара» своё правило
            self.assertLess(top(bc.ref_poses(paths[:1], soar={str(paths[0]): 600.0})), 600.0)
        plan = {'soar': {'dash_up_01': 600.0}, 'loops': [{'key': 'a', 'seq': [('dash_up_01', 0, 10)]}, {'key': 'b', 'seq': [('idle_01', 0, 10)]}]}
        self.assertEqual([bc.soar_in(plan, k) for k in 'ab'] + [bc.soar_in(dict(plan, soar=None), 'a')], [600.0, None, None])
        self.assertEqual(bc.soar_of({'soar': {'at': {'dash_up_01': 600}, 'why': 'улетает'}}), {'dash_up_01': 600.0})
        for bad in ({'at': {}, 'why': 'а'}, {'at': {'x': 0}, 'why': 'а'}, {'at': {'x': 5}}, {'at': {'x': 5}, 'why': ''}):
            self.assertRaises(bc.Refused, bc.soar_of, {'soar': bad})

    def test_camera_chases_a_high_flight(self):
        """Взлёт, за которым камера поднимается (chase): общего кадра он не держит, а подъём за ним остаётся."""
        rules = {'soar': {'at': {'dash_up_01': 600}, 'chase': {'kick': 500}, 'why': 'высоко'}}
        self.assertEqual([bc.soar_of(rules), bc.soar_of(rules, 'chase')], [{'dash_up_01': 600.0}, {'kick': 500.0}])
        alone = {'soar': {'chase': {'kick': 500}, 'why': 'высоко'}}                      # один высокий взлёт, за кадр никто не улетает
        self.assertEqual([bc.soar_of(alone), bc.soar_of(alone, 'chase')], [{}, {'kick': 500.0}])
        self.assertRaises(bc.Refused, bc.soar_of, {'soar': {'at': {'x': 5}, 'chase': {'y': 0}, 'why': 'а'}})
        frames, root = self.flight(500.0)
        plan = {'share': 100, 'zones': {}, 'soar': {'dash_up_01': 600.0}, 'chase': {'kick': 200.0}, 'loops': [{'key': 'удар', 'seq': [('kick', 0, 10)]}]}
        self.assertEqual([bc.soar_in(plan, 'удар'), bc.soar_in(plan, 'удар', 'chase')], [None, 200.0])
        self.assertEqual(bc.framing(plan)['chase'], {'kick': 200.0})
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'удар').mkdir()
            np.savez(Path(d, 'удар', 'anim.npz'), frames=np.repeat(frames, bc.REF_VERTS * 2, axis=1), root=root)
            path = [Path(d, 'удар', 'anim.npz')]
            near, far = bc.camera_for(plan, None, path), bc.camera_for(dict(plan, chase=None), None, path)
        self.assertLess(near['dist'], far['dist'] * 0.8)
        self.assertGreater(bc.climb_of(frames, root, False, near, bc.soar_in(plan, 'удар')).max(), 200)
        self.assertGreater(bc.climb_of(self.flight(900.0)[0], root, False, near).max(), 500)           # взлетел выше самой камеры

    def test_things_fly_with_the_body(self):
        """Перья улетевшего босса не остаются на полу; кадр, где он ещё на земле, прежний."""
        low, high = np.zeros((10, 3)), np.full((10, 3), 5000.0)
        low[:, 2] = np.linspace(0, 400, 10)
        high[:3, 2] = 50.0
        self.assertIs(low, bc.caught_up(low, 600.0))
        got = bc.caught_up(high, 600.0)
        np.testing.assert_allclose(got[:, 2], [5050.0] * 3 + [5000.0] * 7)
        self.assertEqual(50.0, high[0, 2])

    def test_round_the_loop(self):
        """Взлёт у самого начала: камера начинает подниматься в конце прошлого круга, рывка на стыке нет."""
        got = bc.climb_of(*self.flight(800.0, at=8), False, self.CAM)
        self.assertGreater(got[-1], 0.0)
        self.assertLess(abs(got[0] - got[-1]), got.max() / 10)

    def test_saved(self):
        frames, root = self.flight(800.0)
        with tempfile.TemporaryDirectory() as d:
            np.savez(Path(d, 'anim.npz'), frames=frames, root=root, uv=np.zeros((1, 2)))
            high = bc.follow_up(d, self.CAM)
            stamp = bc.anim_stamp(Path(d, 'anim.npz'))
            self.assertEqual((bc.follow_up(d, self.CAM), bc.anim_stamp(Path(d, 'anim.npz'))), (high, stamp))
            with np.load(Path(d, 'anim.npz')) as z:
                self.assertEqual((sorted(z.files), z['climb'].shape), (['climb', 'frames', 'root', 'uv'], (120,)))
            self.assertEqual(bc.follow_up(d, dict(self.CAM, dist=6000.0)), 0.0)              # другая камера — прежнего подъёма нет
            with np.load(Path(d, 'anim.npz')) as z:
                self.assertNotIn('climb', z.files)


class RebuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, version, loops):
        folder = self.tmp / version / 'golem'
        folder.mkdir(parents=True)
        man = {'loops': {}, 'coding': bc.CODING}
        for key, inputs in loops.items():
            entry = {'plan': 'p', 'inputs': inputs}
            for codec, pat in bc.FILES.items():
                data = ('%s %s' % (key, codec)).encode()
                (folder / pat.format(file=key)).write_bytes(data)
                entry[codec] = bc.sha(data)
            man['loops'][key] = entry
        bc.write_json(folder / 'manifest.json', man)
        return folder

    def test_same_or_changed(self):
        """Петля та же, только если её разбор и отпечатки файлов игры совпали и оба ролика на месте теми же байтами;
        что разошлось — для отчёта."""
        folder = self.put('9.9.9', {'calm-a': {'x.ao': '1', 'x.dds': '2'}, 'bell-b': {'x.ao': '1', 'bell.dds': '3'}})
        base, where = bc.base_manifest(self.tmp, '9.9.9', 'golem')
        self.assertEqual(where, folder)
        self.assertTrue(bc.same_loop(base, 'calm-a', {'plan': 'p', 'inputs': {'x.ao': '1', 'x.dds': '2'}}, where))
        entry = {'plan': 'p', 'inputs': {'x.ao': '1', 'bell.dds': '4'}}
        self.assertFalse(bc.same_loop(base, 'bell-b', entry, where))
        self.assertEqual(bc.changed_inputs(base, 'bell-b', entry), ['bell.dds'])
        self.assertEqual(bc.changed_inputs(base, 'bell-b', dict(entry, plan='q')), ['разбор', 'bell.dds'])
        (folder / 'calm-a.h264.mp4').write_bytes(b'other')
        self.assertFalse(bc.same_loop(base, 'calm-a', {'plan': 'p', 'inputs': {'x.ao': '1', 'x.dds': '2'}}, where))

    def test_frames_stamp(self):
        """Готовые кадры прерванной съёмки годятся, только пока те же сценарий съёмки, камера и поза каждого кадра."""
        tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        try:
            script, cam, anim = tmp / 'boss_clips_blend.py', tmp / 'camera.json', tmp / 'anim.npz'
            script.write_text('samples = 64', encoding='utf-8')
            cam.write_text('{}', encoding='utf-8')
            np.savez(anim, frames=np.zeros((2, 3, 3)))
            with mock.patch.object(bc, 'HERE', tmp):
                seen = [bc.frames_stamp(tmp, cam)]
                self.assertEqual(bc.frames_stamp(tmp, cam), seen[0])
                script.write_text('samples = 16', encoding='utf-8')
                seen.append(bc.frames_stamp(tmp, cam))
                cam.write_text('{"dist": 1}', encoding='utf-8')
                seen.append(bc.frames_stamp(tmp, cam))
                np.savez(anim, frames=np.ones((2, 3, 3)))
                seen.append(bc.frames_stamp(tmp, cam))
                (tmp / 'tex0.png').write_bytes(b'whole')
                np.savez(anim, frames=np.ones((2, 3, 3)), textures=np.array(['tex0.png']))
                seen.append(bc.frames_stamp(tmp, cam))
                (tmp / 'tex0.png').write_bytes(b'half')           # та же поза в другой картинке — другие кадры
                seen.append(bc.frames_stamp(tmp, cam))
            self.assertEqual(len(set(seen)), 6)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_kept_loop_takes_new_marks_and_share_reshoots(self):
        """Повторная сборка: моменты попадания считаются заново и у петли, которую не переснимают (в снимок они не
        входят); другая доля кадров камеры в правиле — другой кадр, переснимать всё; набор сжат другими настройками
        (или до того, как их стали записывать) — ролики заново."""
        plan = plan_of()
        loops = [dict(lp) for lp in plan['loops'][:2]]
        body = types.SimpleNamespace(events=lambda clip: [], spans={})
        entry = {lp['key']: bc.sha(bc.canon(bc.loop_plan(plan, lp, 100.0))) for lp in loops}
        folder = self.put('9.9.9', {lp['key']: {} for lp in loops})
        man = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        for k, rec in man['loops'].items():
            rec.update(plan=entry[k], len=2.0, hits=[0.5], by_hit={'old': [0.1]})
        man['camera'] = {'look': [0, 0, 0], 'dist': 1.0, 'size': 1.0}
        bc.write_json(folder / 'manifest.json', man)
        args = types.SimpleNamespace(force=False, dry=False, blender='')

        def run(share, zones=None, **more):
            with mock.patch.multiple(
                    bc, plan_bundle=lambda *a: dict(plan, loops=[dict(x) for x in loops], share=share, zones=zones or {}, refused=[], **more),
                    stance_box=lambda *a: (0.0, 100.0), body_of=lambda *a: body, background=lambda: np.zeros((4, 4, 3)),
                    probe=lambda *a: ({}, [], [], {'hits': [0.7, 1.2]}), silent_links=lambda *a: {},
                    export=mock.Mock(side_effect=boss_model.Refused('снимать не просили')),
                    fit_camera=lambda *a, **k: man['camera'], index_of=lambda *a: (None, 'проверка')):
                return bc.build(FakeGame(), 'golem', {'golem': {'pages': ['golem-act']}}, self.tmp, self.tmp / 'work',
                                args, log=lambda s: None)
        report = run(bc.SHARE)
        self.assertEqual((report['stale'], sorted(report['kept'])), ({}, sorted(entry)))
        now = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual([(r['hits'], 'by_hit' in r) for r in now['loops'].values()], [([0.7, 1.2], False)] * 2)
        self.assertFalse({'share', 'zones', 'holds', 'top'} & set(now))
        self.assertEqual(now['coding'], bc.CODING)
        args.dry = True
        self.assertEqual(run(100)['stale'], {k: ['доля кадров камеры'] for k in entry})
        self.assertEqual(run(bc.SHARE, {'slam': {'contact': 90}})['stale'], {k: ['места ударов в кадре'] for k in entry})
        self.assertEqual(run(bc.SHARE, holds=[[10.0, -20.0, 71.0]])['stale'], {k: ['места ударов в кадре'] for k in entry})
        self.assertEqual(run(bc.SHARE, top=0.8)['stale'], {k: ['верх поз в кадре'] for k in entry})
        for other in ({'coding': dict(bc.CODING, av1='libsvtav1 -preset 5 -crf 30')}, {}):
            bc.write_json(folder / 'manifest.json', dict({k: v for k, v in now.items() if k != 'coding'}, **other))
            self.assertEqual(run(bc.SHARE)['stale'], {k: ['сжатие'] for k in entry})

    def test_new_page_does_not_lead(self):
        """В связку принятого босса добавилась страница, и по списку она первая: ведёт та, с чьего босса снято, — принятое не
        переснимается. В наборе страницы — как в списке связок, а кто ведёт, помнит manifest.json."""
        plan = plan_of()
        loop = dict(plan['loops'][0])
        folder = self.put('9.9.9', {loop['key']: {}})
        man = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        man['loops'][loop['key']].update(plan=bc.sha(bc.canon(bc.loop_plan(plan, loop, 100.0))), len=2.0, hits=[0.5])
        man.update(pages=['старая'], camera={'look': [0, 0, 0], 'dist': 1.0, 'size': 1.0})
        bc.write_json(folder / 'manifest.json', man)
        asked, listed = [], []

        def run(*pages):
            def planned(_game, _name, order, _rules):
                asked.append(list(order))
                return dict(plan, pages=list(order), loops=[dict(loop)], share=bc.SHARE, zones={}, refused=[])
            with mock.patch.multiple(
                    bc, plan_bundle=planned, stance_box=lambda *a: (0.0, 100.0), background=lambda: np.zeros((4, 4, 3)),
                    body_of=lambda *a: types.SimpleNamespace(events=lambda clip: [], spans={}), probe=lambda *a: ({}, [], [], {'hits': [0.7]}),
                    silent_links=lambda *a: {}, export=mock.Mock(side_effect=boss_model.Refused('снимать не просили')),
                    fit_camera=lambda *a, **k: man['camera'], index_of=lambda _g, plan, *a: (listed.append(plan['pages']), (None, 'проверка'))[1]):
                args = types.SimpleNamespace(force=False, dry=False, blender='')
                got = bc.build(FakeGame(), 'golem', {'golem': {'pages': list(pages)}}, self.tmp, self.tmp / 'work', args, log=lambda s: None)
            now = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
            return got['stale'], now['pages'], now.get('lead')
        self.assertEqual(run('старая'), ({}, ['старая'], None))
        self.assertEqual(run('новая', 'старая'), ({}, ['новая', 'старая'], 'старая'))
        self.assertEqual(run('новая', 'старая'), ({}, ['новая', 'старая'], 'старая'))             # и на следующей сборке ведёт она же
        self.assertEqual((asked, listed), ([['старая']] + [['старая', 'новая']] * 2, [['старая']] + [['новая', 'старая']] * 2))
        self.assertEqual(run('новая')[1:], (['новая'], None))                                      # прежней страницы нет — ведёт первая

    def test_index_names_the_new_folder(self):
        """index.json связки, чьи ролики заменены, называет папку из правила; следующая сборка с теми же роликами её не меняет, даже если
        правило папку уже не называет."""
        plan = plan_of()
        loop = dict(plan['loops'][0])
        folder = self.put('9.9.9', {loop['key']: {}})
        man = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
        man['loops'][loop['key']].update(plan=bc.sha(bc.canon(bc.loop_plan(plan, loop, 100.0))), len=2.0, hits=[0.5])
        man.update(pages=['golem'], camera={'look': [0, 0, 0], 'dist': 1.0, 'size': 1.0})
        bc.write_json(folder / 'manifest.json', man)

        def run(rule):
            with mock.patch.multiple(
                    bc, plan_bundle=lambda *a: dict(plan, loops=[dict(loop)], share=bc.SHARE, zones={}, refused=[]), stance_box=lambda *a: (0.0, 100.0),
                    background=lambda: np.zeros((4, 4, 3)), body_of=lambda *a: types.SimpleNamespace(events=lambda clip: [], spans={}),
                    probe=lambda *a: ({}, [], [], {'hits': [0.7]}), silent_links=lambda *a: {}, load_rules=lambda *a: rule,
                    export=mock.Mock(side_effect=boss_model.Refused('снимать не просили')), fit_camera=lambda *a, **k: man['camera'],
                    index_of=lambda *a: ({'game': '9.9.9', 'accepted': {}}, None)):
                got = bc.build(FakeGame(), 'golem', {'golem': {'pages': ['golem']}}, self.tmp, self.tmp / 'work',
                               types.SimpleNamespace(force=False, dry=False, blender=''), log=lambda s: None)
            if got.get('why'):
                return got['why']
            return json.loads((folder / 'index.json').read_text(encoding='utf-8')).get('folder')
        self.assertEqual(run({'folder': '9.9.9.20261226'}), '9.9.9.20261226')
        self.assertEqual(run({}), '9.9.9.20261226')
        self.assertIn('folder', run({'folder': '9.9.9'}))
        (folder / 'index.json').unlink()
        self.assertIsNone(run({}))

    def test_previous_version_set(self):
        """Набора этой версии ещё нет — сверка с самой поздней прежней версией (ролики берутся оттуда)."""
        self.put('9.9.7', {'a': {}})
        newer = self.put('9.9.8', {'a': {}})
        self.put('9.10.1', {'a': {}})
        self.assertEqual(bc.base_manifest(self.tmp, '9.9.9', 'golem')[1], newer)
        self.assertEqual(bc.base_manifest(self.tmp, '9.9.9', 'other'), ({}, None))

    def test_files_already_on_the_server(self):
        """Набор новой версии с теми же роликами называет папку, где они уже выложены; другой хоть один файл или прежний набор без
        index.json — связка целиком в папке своей версии."""
        loops, stills, was = {'a': {'av1': '1', 'h264': '2'}}, {'still-a.webp': {'from': '2', 'sha': '3'}}, {'game': '9.9.7'}
        base = {'loops': loops, 'stills': stills}
        self.assertEqual(bc.shelf(base, was, loops, stills), '9.9.7')
        self.assertEqual(bc.shelf(base, {'game': '9.9.8', 'folder': '9.9.7'}, loops, stills), '9.9.7')
        for case in ((base, None, loops, stills), (base, was, {'a': {'av1': '1', 'h264': '9'}}, stills), (base, was, dict(loops, b=loops['a']), stills),
                     (base, was, loops, {'still-a.webp': {'sha': '9'}}), ({}, was, loops, {})):
            self.assertIsNone(bc.shelf(*case))

    def test_replaced_clips_get_their_own_folder(self):
        """Ролики сняли заново, а версия игры та же: правило называет новую папку, прежние остаются на сервере. Названная для прежней
        версии после патча не в счёт; не то имя — отказ. Дальше связка с теми же роликами держится этой папки."""
        for rule, version, want in (({}, '9.9.9', None), ({'folder': '9.9.9.20261226'}, '9.9.9', '9.9.9.20261226'), ({'folder': '9.9.9.20261226'}, '9.9.10', None),
                                    ({'folder': '9.9.9.20261226'}, '9.9', None)):
            self.assertEqual(bc.fresh_folder(rule, version), want, (rule, version))
        for bad in ('9.9.9', '9.9.9.1', 'новая', '9.9.9.20261226/x', ''):
            with self.assertRaises(bc.Refused):
                bc.fresh_folder({'folder': bad}, '9.9.9')
        loops = {'a': {'av1': '1', 'h264': '2'}}
        self.assertEqual(bc.shelf({'loops': loops}, {'game': '9.9.9', 'folder': '9.9.9.20261226'}, loops, {}), '9.9.9.20261226')

    def test_ao_print_is_per_loop(self):
        """Отпечаток .ao для петли: события чужой анимации его не меняют, а свои и сам файл — меняют."""
        def text(contact, other, model='skeleton = "rig.ast"'):
            return ("Body\n{\n\t%s\n\tanimations = '[{\"name\": \"a\", \"events\": [{\"name\": \"contact\", \"time\": %s}]},"
                    " {\"name\": \"b\", \"events\": [{\"name\": \"contact\", \"time\": %s}]}]'\n}\n" % (model, contact, other))

        def ao_print(t):
            rec = bc.Recorder(TextFiles({'x.ao': t}))
            rec.text('x.ao')
            return bc.ao_print(rec, 'x.ao', {'a'})
        base = ao_print(text(0.5, 0.7))
        self.assertEqual(ao_print(text(0.5, 0.9)), base)
        self.assertNotEqual(ao_print(text(0.6, 0.7)), base)
        self.assertNotEqual(ao_print(text(0.5, 0.7, 'skeleton = "rig2.ast"')), base)

    def test_graph_of_the_opacity_in_the_print(self):
        """Граф материала идёт в отпечаток петли, только если меняет вид: непрозрачность ставит он, а не альфа текстуры. Иначе
        от одной новой проверки инструмент переснял бы все принятые петли."""
        def link(kind):
            return json.dumps({'links': [{'src': {'type': kind}, 'dst': {'type': 'AlbedoColor', 'swizzle': 'w'}}]})
        texts = {'AlphaTest.fxgraph': '{}', 'Skin.fxgraph': link('SampleTexture'), 'Steel.fxgraph': link('ConstantPixel')}
        for name in ('Skin', 'Steel'):
            texts[name + '.mat'] = json.dumps({'graphinstances': [{'parent': 'AlphaTest.fxgraph'}, {'parent': name + '.fxgraph'}]})
        for name, kind, extra in (('Skin', 'cutout', []), ('Steel', 'opaque', ['AlphaTest.fxgraph', 'Steel.fxgraph'])):
            rec = bc.Recorder(TextFiles(texts))
            self.assertEqual(boss_model.Reader(rec).material_kind(name + '.mat'), kind)
            self.assertEqual(sorted(rec.read), sorted(extra + [name + '.mat']))

    def test_recorder(self):
        """Запись прочитанного: путь -> SHA-256 байтов; touch — файл, уже прочитанный другой петлёй (общий кэш)."""
        shared = {}
        files = TextFiles({'a.sm': 'x', 'b.mat': 'y'})
        one = bc.Recorder(files, shared)
        one.text('a.sm')
        two = bc.Recorder(files, shared)
        two.touch('a.sm')
        self.assertEqual(two.read, {'a.sm': bc.sha(b'x')})
        self.assertEqual(one.read, two.read)


class IndexTest(unittest.TestCase):
    def setUp(self):
        self.plan = plan_of()
        self.game = FakeGame()
        self.done = {lp['key']: {'len': 2.0, 'hits': [0.5]} for lp in self.plan['loops']}

    def links(self):
        return bc.silent_links(self.plan, {})

    def test_every_key_once(self):
        """Каждый ключ удара — ровно одна запись: петли по порядку стоек, без движения по названию (кадр still) или
        сервер; имена стоек — на 10 языках; рамка и файлы — по договору."""
        plan = dict(self.plan, attacks=[a for a in self.plan['attacks'] if a['key'] != 'spin'])
        idx, why = bc.index_of(self.game, plan, self.done, self.links(), {'charge': 'still-bell-bell_charge_start_01.webp'},
                               RULES)
        self.assertIsNone(why)
        self.assertEqual(sorted(idx['hits']), sorted(a['key'] for a in plan['attacks']))
        self.assertEqual([x['stance'] for x in idx['hits']['swipe']['loops']], ['calm', 'rage'])
        self.assertEqual(idx['hits']['charge'], {'silent': {'reason': 'name', 'part_of': 'ram',
                                                            'still': 'still-bell-bell_charge_start_01.webp'}})
        self.assertEqual(idx['hits']['mystery'], {'silent': {'reason': 'server'}})
        self.assertEqual(idx['frame'], {'side': 480, 'bg': '#1b1e21', 'glow': {'rgb': [127, 178, 255], 'alpha': 0.07, 'to': 0.8}})
        self.assertEqual(idx['files'], {'av1': '{file}.av1.mp4', 'h264': '{file}.h264.mp4'})
        self.assertEqual([s['key'] for s in idx['stances']], ['calm', 'rage', 'bell'])
        self.assertEqual(set(idx['stances'][0]['names']), set(bc.LANGS))
        self.assertEqual((idx['format'], idx['game'], idx['accepted']), (1, '9.9.9', RULES['accepted']))

    def test_marks_by_hit(self):
        """Одна петля у двух ударов: у того, которому правило назвало события, — свои моменты попадания."""
        plan = dict(self.plan, attacks=[a for a in self.plan['attacks'] if a['key'] != 'spin'])
        done = dict(self.done, **{'calm-attack_01': {'len': 2.0, 'hits': [0.5], 'by_hit': {'swipe': [1.5]}}})
        idx, _why = bc.index_of(self.game, plan, done, self.links(), {}, RULES)
        self.assertEqual([x['hits'] for x in idx['hits']['swipe']['loops']], [[1.5], [0.5]])

    def test_one_stance_without_a_name(self):
        """Стойка одна, и имени у неё нет: index.json пишется, имена — пустые на всех языках (строка стоек пустая)."""
        rules = {'stances': [{'key': 'main', 'names': {}}], 'accepted': RULES['accepted']}
        plan = plan_of(FakeGame(attacks=[a for a in ATTACKS if a['key'] in ('swipe', 'mystery')]), rules)
        done = {lp['key']: {'len': 2.0, 'hits': [0.5]} for lp in plan['loops']}
        idx, why = bc.index_of(self.game, plan, done, bc.silent_links(plan, {}), {}, rules)
        self.assertIsNone(why)
        self.assertEqual(idx['stances'], [{'key': 'main', 'names': {lang: '' for lang in bc.LANGS}}])

    def test_no_index(self):
        """index.json нет: удар остался без петель (отказ части или петли), связка не принята, у стойки нет имён на
        всех языках."""
        idx, why = bc.index_of(self.game, self.plan, self.done, self.links(), {}, RULES)
        self.assertIsNone(idx)
        self.assertIn('spin', why)
        plan = dict(self.plan, attacks=[a for a in self.plan['attacks'] if a['key'] != 'spin'])
        done = {k: v for k, v in self.done.items() if k != 'rage-rage_heavy_01'}
        self.assertIsNone(bc.index_of(self.game, plan, done, self.links(), {}, RULES)[0])
        self.assertIsNone(bc.index_of(self.game, plan, self.done, self.links(), {}, dict(RULES, accepted=None))[0])
        rules = json.loads(json.dumps(RULES))
        del rules['stances'][1]['names']['tr']
        plan2 = dict(plan, stances=bc.stances_of(rules))
        self.assertIsNone(bc.index_of(self.game, plan2, self.done, self.links(), {}, rules)[0])


class LookTest(unittest.TestCase):
    def test_combat_stance(self):
        """Стойка в бою — как у картинок боссов: Idle общего блока первого файла действий, где она есть, с держимыми
        вещами и добавочным слоем."""
        act = ('animated_object "x"\n{\n\tIdle = "phase2_idle_01" subanim "Metadata/Monsters/X/Staff.ao" "staff_idle" '
               'append_anim "idle_add";\n\tstance stance2\n\t{\n\t\tIdle = "emerge_idle";\n\t}\n}\n')
        files = TextFiles({'a.act': 'animated_object "x"\n{\n\tRun = "run_01";\n}\n', 'b.act': act})
        self.assertEqual(bc.combat_stance(files, {'ACTFiles': ['missing.act', 'a.act', 'b.act']}),
                         {'idle': 'phase2_idle_01', 'subs': [('metadata/monsters/x/staff.ao', 'staff_idle')],
                          'append': 'idle_add'})
        self.assertIsNone(bc.combat_stance(files, {'ACTFiles': ['a.act']}))

    def test_bundle_names_and_order(self):
        """Имя связки — основа файла модели первой страницы; та же основа у двух моделей — с папкой; вторая связка той же
        модели — «-2»; страницы — кампания по актам, карты, вершинные; одна модель в двух файлах .ao — одна связка."""
        crow, witch = ('M/Crow/CrowBell.ao',), ('M/Witch/Witch.ao',)
        groups = [('aaa', {'crowbell': crow, 'black-crow': crow}), ('bbb', {'ignagduk': witch, 'brakka': witch}),
                  ('ccc', {'elvara': witch, 'ignatia': witch}), ('ddd', {'golem-a': ('M/A/Golem.ao',)}),
                  ('eee', {'golem-b': ('M/B/Golem.ao',)}), ('fff', {'anundr': ('M/Worm/Duo.ao',), 'devourer': ('M/Worm/Head.ao',)})]
        sections = {'crowbell': 'act1', 'black-crow': 'maps', 'ignagduk': 'act3', 'brakka': 'maps', 'elvara': 'maps',
                    'ignatia': 'maps', 'golem-a': 'pinnacle', 'golem-b': 'act2', 'devourer': 'act1', 'anundr': 'maps'}
        models, pages = bc.name_groups(groups, sections)
        self.assertEqual(models['crowbell']['pages'], ['crowbell', 'black-crow'])
        self.assertEqual((models['witch']['pages'], models['witch-2']['pages']), (['elvara', 'ignatia'], ['ignagduk', 'brakka']))
        self.assertEqual((pages['golem-a'], pages['golem-b']), ('a-golem', 'b-golem'))
        self.assertEqual(models['head'], {'ao': ['M/Worm/Head.ao', 'M/Worm/Duo.ao'], 'look': 'fff', 'pages': ['devourer', 'anundr']})

    def test_a_known_bundle_keeps_its_name(self):
        """Имя связки из прежнего набора не меняется: ни когда первой встала новая страница, ни когда основу имени носит
        ещё одна модель; новой связке прежнее имя не достаётся, а разошедшаяся на две отдаёт его первой из прежних страниц.
        Прежний набор — папка версии, а в новой версии — самая поздняя из прежних."""
        worm, owl = ('M/Worm/Worm.ao',), ('M/A/Owl.ao',)
        groups = [('aaa', {'anna': ('M/Worm/New.ao',), 'boris': worm}), ('bbb', {'carl': owl}), ('ccc', {'dora': ('M/B/Owl.ao',)}),
                  ('ddd', {'egon': ('M/C/Split.ao',)}), ('eee', {'fred': ('M/C/Split.ao',)})]
        sections = {'anna': 'act1', 'boris': 'maps', 'carl': 'maps', 'dora': 'act1', 'egon': 'maps', 'fred': 'act2'}
        self.assertEqual(bc.name_groups(groups, sections)[1], {'anna': 'new', 'boris': 'new', 'carl': 'a-owl', 'dora': 'b-owl',
                                                               'egon': 'split', 'fred': 'split-2'})
        models, pages = bc.name_groups(groups, sections, {'boris': 'worm', 'carl': 'owl', 'egon': 'split', 'fred': 'split', 'gone': 'x'})
        self.assertEqual(pages, {'anna': 'worm', 'boris': 'worm', 'carl': 'owl', 'dora': 'b-owl', 'egon': 'split-2', 'fred': 'split'})
        self.assertEqual(models['worm'], {'ao': ['M/Worm/New.ao', 'M/Worm/Worm.ao'], 'look': 'aaa', 'pages': ['anna', 'boris']})
        tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        try:
            self.assertEqual(bc.pages_before(tmp / '1.0.1.2.2'), {})
            for version, name in (('1.0.0.5', 'five'), ('1.0.0.12', 'twelve'), ('1.0.1.2.2', 'now')):
                (tmp / version).mkdir()
                (tmp / version / 'bundles.json').write_text(json.dumps({'pages': {'boris': name}}), encoding='utf-8')
            self.assertEqual(bc.pages_before(tmp / '1.0.1.2.2'), {'boris': 'now'})
            (tmp / '1.0.1.2.2' / 'bundles.json').unlink()
            self.assertEqual(bc.pages_before(tmp / '1.0.1.2.2'), {'boris': 'twelve'})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_kin(self):
        """Родня — связки, у страниц которых один скелет и ровно те же удары; больше ни у кого поля kin нет."""
        models = {n: {} for n in ('crow', 'head', 'blood', 'witch')}
        bc.kin_of(models, {'a': 'crow', 'b': 'head', 'c': 'head', 'd': 'blood', 'e': 'witch'},
                  {'a': 'x', 'b': 'y', 'c': 'y', 'd': 'y', 'e': 'z'})
        self.assertEqual(models, {'crow': {}, 'head': {'kin': ['blood']}, 'blood': {'kin': ['head']}, 'witch': {}})

    def test_the_scene_s_hits_do_not_part_kin(self):
        """Удар, который целиком наносит обстановка боя, — у арены, а не у босса; удар с частью от босса — его."""
        for a, scene in (({'key': 'slam', 'pieces': ['Slam']}, False), ({'key': 'statue', 'pieces': ['Ice'], 'scene': {'Ice': 'M/Statue'}}, True),
                         ({'key': 'both', 'pieces': ['Slam', 'Ice'], 'scene': {'Ice': 'M/Statue'}}, False), ({'key': 'bare', 'scene': {}}, False)):
            self.assertEqual(bc.by_scene(a), scene, a['key'])

    def test_wrapper_name_is_not_the_look(self):
        """Одно тело в двух обёртках .ao — один вид; вещь без сетки (свет, частицы) в виде названа по имени."""
        class Reader:
            def __init__(self, things):
                self.things = things

            def ao_info(self, ao):
                return {'skins': [], 'fixed': None if 'Glow' in ao else 'body.fmt', 'shape_mats': {},
                        'attach': [] if 'Glow' in ao else [('head', self.things)]}
        a, b, c = (bc.model_tree(Reader(t), ao) for t, ao in (('Glow1.ao', 'A.ao'), ('Glow1.ao', 'B.ao'), ('Glow2.ao', 'A.ao')))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_rule_like(self):
        """like: чего в правиле нет, берётся у родни; приём (accepted) и папка замены (folder) — нет; цепочка из двух like — отказ."""
        tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        try:
            for name, rule in (('a', {'share': 100, 'about': 'a', 'accepted': 'да', 'folder': '9.9.9.20261226'}), ('b', {'like': 'a', 'about': 'b'}), ('c', {'like': 'b'})):
                (tmp / (name + '.json')).write_text(json.dumps(rule), encoding='utf-8')
            self.assertEqual(bc.load_rules('b', tmp), {'share': 100, 'about': 'b', 'like': 'a'})
            self.assertEqual(bc.load_rules('d', tmp), {})
            with self.assertRaises(bc.Refused):
                bc.load_rules('c', tmp)
            # свои эффекты: только названная анимация, остальное — от родни; само правило родни не меняется
            for name, rule in (('e', {'effects': {'recipe': 2, 'hits': {'x': [1], 'y': [2]}}}), ('f', {'like': 'e', 'effects': {'hits': {'y': [3]}}}),
                               ('g', {'like': 'e', 'effects': {'recipe': 1}}), ('h', {'like': 'e'})):
                (tmp / (name + '.json')).write_text(json.dumps(rule), encoding='utf-8')
            self.assertEqual(bc.load_rules('f', tmp)['effects'], {'recipe': 2, 'hits': {'x': [1], 'y': [3]}})
            self.assertEqual(bc.load_rules('h', tmp)['effects'], bc.load_rules('e', tmp)['effects'])
            with self.assertRaises(bc.Refused):
                bc.load_rules('g', tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class LoadTest(unittest.TestCase):
    def test_painters_by_free_memory(self):
        """Процессов, рисующих эффекты, — сколько задано, а памяти мало — меньше, но хотя бы один; игре остаётся запас."""
        import boss_fx
        self.assertGreater(bc.free_gb(), 0)
        for free, game, want in ((90, False, boss_fx.WORKERS_FREE), (18, False, 4), (7, False, 1), (90, True, boss_fx.WORKERS_GAME), (bc.SPARE_GAME + bc.FX_GB * 1.5, True, 1), (float('inf'), False, boss_fx.WORKERS_FREE)):
            with mock.patch.object(bc, 'free_gb', lambda: free), mock.patch.object(bc, 'game_running', lambda: game):
                self.assertEqual(bc.fx_workers(), want, (free, game))


class FrameTest(unittest.TestCase):
    def test_background_as_the_browser(self):
        """Фон рамки — как его рисует браузер: угол — #1b1e21, в середине — голубое свечение 7 %."""
        bg = bc.background(480)
        self.assertEqual([int(round(x)) for x in bg[0, 0]], [0x1b, 0x1e, 0x21])
        centre = np.array(bc.BG) * 0.93 + np.array(bc.GLOW[0]) * 0.07
        self.assertTrue(np.allclose(bg[240, 240], centre, atol=0.3))


class EncodeTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffmpeg'), 'нет ffmpeg')
    def test_every_frame_once(self):
        """В ролике каждый снятый кадр ровно один раз и по порядку: у фона та же частота кадров, что у петли (с частотой
        ffmpeg по умолчанию, 25, каждый шестой кадр повторялся, а соседний терялся)."""
        import subprocess
        from PIL import Image
        tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        try:
            Image.new('RGB', (64, 64), (27, 30, 33)).save(tmp / 'bg.png')
            (tmp / 'frames').mkdir()
            for i in range(20):
                Image.new('RGBA', (64, 64), (10 * i + 20,) * 3 + (255,)).save(tmp / 'frames' / ('f%04d.png' % i))
            made = bc.encode(tmp / 'frames', tmp / 'bg.png', tmp / 'loop', 2, lambda s: None)
            for codec, path in made.items():
                r = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                                   capture_output=True, check=True)
                level = np.frombuffer(r.stdout, np.uint8).reshape(-1, 64, 64).mean((1, 2))
                self.assertEqual(len(level), 20, codec)
                self.assertTrue((np.diff(level) > 5).all(), '%s: %s' % (codec, level.round().tolist()))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'нет ffmpeg')
    def test_right_hand_is_right(self):
        """Оси игры левые, кадры в папке работы зеркальные: и ролик, и неподвижный кадр поворачивают их лицом."""
        import subprocess
        from PIL import Image
        tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        try:
            Image.new('RGB', (64, 64), (27, 30, 33)).save(tmp / 'bg.png')
            (tmp / 'frames').mkdir()
            im = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
            im.paste((230, 230, 230, 255), (0, 0, 20, 64))         # светлое — слева
            for i in range(4):
                im.save(tmp / 'frames' / ('f%04d.png' % i))
            for codec, path in bc.encode(tmp / 'frames', tmp / 'bg.png', tmp / 'loop', 2, lambda s: None).items():
                r = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', str(path), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
                                   capture_output=True, check=True)
                level = np.frombuffer(r.stdout, np.uint8).reshape(-1, 64, 64).mean((0, 1))
                self.assertTrue(level[50:].min() > 180 > 60 > level[:38].max(), '%s: %s' % (codec, level.round().tolist()))
            bc.still(tmp / 'frames' / 'f0000.png', np.zeros((64, 64, 3)) + 30.0, tmp / 'still.webp')
            level = np.asarray(Image.open(tmp / 'still.webp').convert('L'), float).mean(0)
            self.assertTrue(level[50:].min() > 180 > 60 > level[:38].max())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'нет ffmpeg')
    def test_colours_are_named_in_the_clip(self):
        """Ролик сам говорит, по какой таблице читать его цвета, и по ней выходит то, что снято: без пометки браузер
        читал AV1 по другой таблице, и красное становилось светлее (зелёный канал +12)."""
        import subprocess
        from PIL import Image
        tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))
        red = (165, 57, 59)
        try:
            Image.new('RGB', (64, 64), (27, 30, 33)).save(tmp / 'bg.png')
            (tmp / 'frames').mkdir()
            for i in range(6):
                Image.new('RGBA', (64, 64), red + (255,)).save(tmp / 'frames' / ('f%04d.png' % i))
            for codec, path in bc.encode(tmp / 'frames', tmp / 'bg.png', tmp / 'loop', 2, lambda s: None).items():
                r = subprocess.run(['ffprobe', '-v', 'error', '-of', 'json', '-show_entries',
                                    'stream=color_range,color_space,color_transfer,color_primaries', str(path)],
                                   capture_output=True, text=True, check=True)
                self.assertEqual(json.loads(r.stdout)['streams'], [{'color_range': 'tv', 'color_space': 'bt709',
                                 'color_transfer': 'iec61966-2-1', 'color_primaries': 'bt709'}], codec)
                r = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', str(path), '-vf', 'scale=in_color_matrix=bt709', '-f',
                                    'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True)
                got = np.frombuffer(r.stdout, np.uint8).reshape(-1, 3).mean(0)
                self.assertTrue((np.abs(got - red) < 3).all(), '%s: %s' % (codec, got.round(1).tolist()))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class FindTest(unittest.TestCase):
    def test_file_by_hash(self):
        """Поиск файла игры в индексе: по хэшу пути, и у хэшей больше половины диапазона; нет файла — None."""
        recs = np.zeros(4, game_files.REC)
        recs['h'] = np.array([3, 7, 2 ** 63 + 5, 2 ** 64 - 1], dtype=np.uint64)
        recs['b'], recs['o'], recs['s'] = [0, 1, 0, 1], [10, 20, 30, 40], [1, 2, 3, 4]
        files = game_files.Files.__new__(game_files.Files)
        files.keys = {}
        index = (['first', 'second'], recs)
        self.assertEqual(files._find(index, 7), ('second', 20, 2))
        self.assertEqual(files._find(index, 2 ** 63 + 5), ('first', 30, 3))
        self.assertEqual(files._find(index, 2 ** 64 - 1), ('second', 40, 4))
        self.assertIsNone(files._find(index, 8))
        self.assertIsNone(files._find((['x'], recs[:0]), 7))


DAT = boss_pics.dat_dir(ROOT)
CALC = boss_pics.calc_path(ROOT)
REAL = ((game_files.GAME / 'Bundles2' / '_.index.bin').is_file() and game_files.OODLE.is_file()
        and (DAT / 'MonsterVarieties.json.gz').is_file() and CALC.is_file())
SET = bc.SET_ROOT / boss_pics.stem(boss_pics.catalog_dir(ROOT).name)
CROW_LOOPS = ['calm-attack_01', 'calm-attack_02', 'calm-attack_combo_01', 'calm-groundslam_01', 'calm-leapslam_01',
              'rage-enraged_attack_01', 'rage-enraged_attack_02', 'rage-enraged_attack_combo_01',
              'rage-enraged_groundslam_01', 'rage-enraged_groundslam_02', 'rage-enraged_leapslam_01',
              'bell-bell_attack_01', 'bell-bell_attack_02', 'bell-bell_charge_start_01', 'bell-bell_combo_01',
              'bell-bell_ultimate_01']


class Swap:
    """Файлы игры, в которых один файл подменён (как после патча)."""

    def __init__(self, files, path, data):
        self.files, self.path, self.data = files, path.lower(), data
        self.oodle = files.oodle

    def get(self, path, high_first=False):
        return self.data if path.lower() == self.path else self.files.get(path, high_first)

    def text(self, path):
        raw = self.get(path)
        if raw[:2] == b'\xff\xfe':
            return raw[2:].decode('utf-16-le')
        if len(raw) > 1 and raw[1] == 0:
            return raw.decode('utf-16-le')
        return raw.decode('utf-8-sig')


@unittest.skipUnless(REAL, 'нет установленной игры, библиотеки Oodle, таблиц клиента или расчёта сайта')
class CrowTest(unittest.TestCase):
    """Связка «Колокольщик + Чёрная ворона» из установленной игры: разбор, как у принятой пробы, и пересборка набора."""

    @classmethod
    def setUpClass(cls):
        cls.files = game_files.Files()
        cls.game = bc.Game(cls.files, DAT, CALC)
        cls.rules = bc.load_rules('crowbell')
        cls.plan = bc.plan_bundle(cls.game, 'crowbell', ['crowbell', 'black-crow'], cls.rules)

    def test_plan_as_the_probe(self):
        """13 ударов: 16 петель (5 спокойных, 6 в ярости, 5 с колоколом) и 3 без своего движения — по названию часть
        «Таранного разбега» и «Вращения с колоколом»; колокол — AddAttached состояния with_bell; разбег 414 × 1,45."""
        self.assertEqual([lp['key'] for lp in self.plan['loops']], CROW_LOOPS)
        self.assertEqual(self.plan['silent_keys'], ['charge', 'swollen-miller-charge-trample', 'ultimate'])
        bell = [lp for lp in self.plan['loops'] if lp['stance'] == 'bell']
        self.assertTrue(all(lp['attach'] == [['bell_jntBnd', 'Metadata/Monsters/CrowBell/Attachments/Bell.ao']] for lp in bell))
        self.assertAlmostEqual(self.plan['charge'], 414 * 1.45, places=3)
        events = bc.ao_events(self.files.text('Metadata/Monsters/CrowBell/CrowBell.ao'))
        self.assertEqual(bc.silent_links(self.plan, events),
                         {'charge': {'part_of': 't-c-crowbell'}, 'swollen-miller-charge-trample': {'part_of': 't-c-crowbell'},
                          'ultimate': {'part_of': 'whirl-e-a-a'}})

    def current(self):
        man = SET / 'crowbell' / 'manifest.json'
        if not man.is_file():
            self.skipTest('нет набора связки (work/bestiary/boss-clips/<версия>/crowbell)')
        body = json.loads(man.read_text(encoding='utf-8'))
        if body.get('game_index') != self.files.stamp():
            self.skipTest('игра обновилась после съёмки набора — пересборка скажет, что переснять')
        models = json.loads((SET / 'bundles.json').read_text(encoding='utf-8'))['models']
        return body, models

    def dry(self, models, files=None):
        args = types.SimpleNamespace(force=False, dry=True, blender=str(boss_pics.BLENDER))
        return bc.build(self.game, 'crowbell', models, bc.SET_ROOT, tempfile.gettempdir(), args, log=lambda s: None,
                        files=files)

    def test_rebuild_touches_only_changed_loops(self):
        """Повторная сборка на тех же файлах игры ничего не переснимает; подменённая текстура колокола (её читают только
        петли с колоколом) переснимает ровно пять петель с колоколом, и отчёт называет этот файл."""
        body, models = self.current()
        self.assertEqual(self.dry(models)['stale'], {})
        bell_only = sorted(set(p for k, v in body['loops'].items() if k.startswith('bell-') for p in v['inputs'])
                           - set(p for k, v in body['loops'].items() if not k.startswith('bell-') for p in v['inputs']))
        tex = next(p for p in bell_only if p.lower().endswith('.dds'))
        data = bytearray(self.files.get(tex, high_first=True))
        data[-1] ^= 0xFF
        stale = self.dry(models, Swap(self.files, tex, bytes(data)))['stale']
        self.assertEqual(sorted(stale), [k for k in sorted(CROW_LOOPS) if k.startswith('bell-')])
        self.assertTrue(all(v == [tex] for v in stale.values()))

    def test_rebuild_by_one_animation_event(self):
        """В .ao тела события всех анимаций: сдвинутое попадание анимации attack_01 переснимает одну петлю
        calm-attack_01 — остальные пятнадцать читают тот же файл, но не её события."""
        _body, models = self.current()
        ao = 'Metadata/Monsters/CrowBell/CrowBell.ao'
        text = self.files.text(ao)
        old = '"time": 0.6782100200653076'
        self.assertEqual(text.count(old), 1)
        data = b'\xff\xfe' + text.replace(old, '"time": 0.7012100200653076').encode('utf-16-le')
        stale = self.dry(models, Swap(self.files, ao, data))['stale']
        self.assertEqual(stale, {'calm-attack_01': [ao]})


@unittest.skipUnless(REAL, 'нет установленной игры, библиотеки Oodle, таблиц клиента или расчёта сайта')
class GorianTest(unittest.TestCase):
    """Связка Гориана из установленной игры: стойка одна, босс стоит в земле, часть ударов — по поправкам правила."""

    @classmethod
    def setUpClass(cls):
        cls.game = bc.Game(game_files.Files(), DAT, CALC)
        pages = json.loads((SET / 'bundles.json').read_text(encoding='utf-8'))['models']['bloodwoodhead']['pages']
        cls.plan = bc.plan_bundle(cls.game, 'bloodwoodhead', pages, bc.load_rules('bloodwoodhead'))

    def marks(self, key):
        lp = next(x for x in self.plan['loops'] if x['key'] == key)
        return lp['hits'], bc.probe(self.game, self.plan, lp, self.shared)[3]

    def test_plan_and_marks(self):
        """9 ударов — 9 петель, без движения нет. Моменты: оба взмаха и укус — по окнам урона; у подкопа — выход из
        земли, а не нырок; у рвоты — её восемь событий, у удара по земле в той же анимации — сам удар."""
        self.assertEqual([lp['key'] for lp in self.plan['loops']], [
            'main-acid_spray_01', 'main-attack_01-attack_02', 'main-bite_01', 'main-bite_vomit_01', 'main-rvota',
            'main-spit_01', 'main-spit_epic_01', 'main-submerge_dive_01_01-emerge_01', 'main-submerge_emerge_01'])
        self.assertEqual((self.plan['silent_keys'], self.plan['refused']), ([], []))
        self.shared = {}
        want = {'main-attack_01-attack_02': (['melee-mud-burrower-cleave'], {'hits': [1.173, 3.169]}),
                'main-bite_01': (['melee-mud-burrower-bite'], {'hits': [0.598]}),
                'main-bite_vomit_01': (['slam'], {'hits': [2.098]}),
                'main-submerge_emerge_01': (['epic-burrow'], {'hits': [1.2, 3.0], 'by_hit': {'epic-burrow': [3.0]}})}
        for key, w in want.items():
            self.assertEqual(self.marks(key), w, key)
        self.assertEqual(self.marks('main-rvota')[1]['by_hit'],
                         {'vomit': [0.497, 0.65, 0.8, 0.95, 1.1, 1.25, 1.4, 1.55]})

    def test_stands_in_the_ground(self):
        """Общая стойка уходит под пол — всё, что ниже, у его петель не видно (у вороны не так)."""
        self.assertTrue(bc.sunk(*bc.stance_box(self.game, self.plan, {})))


@unittest.skipUnless(REAL, 'нет установленной игры, библиотеки Oodle, таблиц клиента или расчёта сайта')
class MillerTest(unittest.TestCase):
    """Связка Раздувшегося мельника из установленной игры: у двух ударов своего действия нет — их моменты нашли события."""

    @classmethod
    def setUpClass(cls):
        cls.game = bc.Game(game_files.Files(), DAT, CALC)
        cls.models = json.loads((SET / 'bundles.json').read_text(encoding='utf-8'))['models']
        cls.plan = bc.plan_bundle(cls.game, 'swollenmiller', cls.models['swollenmiller']['pages'], bc.load_rules('swollenmiller'))

    def test_plan_and_marks(self):
        self.assertEqual((self.plan['silent_keys'], self.plan['refused']), ([], []))
        shared, got = {}, {}
        for lp in self.plan['loops']:
            m = bc.probe(self.game, self.plan, lp, shared)[3]
            got[lp['key']] = lp['hits'], sorted(m['by_hit'].values()) if 'by_hit' in m else [m['hits']]
        self.assertEqual(got, {
            'main-attack_01': (['melee-combo'], [[1.22]]), 'main-attack_02': (['melee-slap'], [[0.612]]),
            'main-attack_03': (['melee-backhand'], [[0.704]]), 'main-bump': (['body-slam'], [[0.511, 0.677]]),
            'main-charge_start_01': (['charge'], [[2.815]]), 'main-combo_01': (['melee-trample-combo'], [[1.028, 1.94]]),
            'main-lift': (['combo'], [[0.939]]), 'main-slam_01': (['slam'], [[1.803]])})

    def test_saw_is_solid(self):
        """У пилы альфа текстуры — блеск: дырок от неё нет, а лохмотья одежды альфа режет."""
        reader = boss_model.Reader(self.game.files)
        names = ('SwollenMillerweaponM2c', 'SwollenMillerM2c', 'SwollenMillerM2Beardc')
        self.assertEqual([reader.material_kind('Art/Textures/Monsters/LumberjackZombies/%s.mat' % n) for n in names],
                         ['opaque', 'cutout', 'cutout'])

    def test_bosses_of_the_maps_hit_the_same_way(self):
        """Тьерни, Мёртаг и Кольм бьют тем же: другое у них — размер и числа. Взмах косы растёт с телом, удар по земле — нет."""
        pages = self.models['swollenmillermap']['pages']
        self.assertEqual(sorted(pages), ['colm', 'murtagh', 'tierney'])
        maps = bc.plan_bundle(self.game, 'swollenmillermap', pages, bc.load_rules('swollenmillermap'))
        self.assertEqual([(lp['key'], lp['hits']) for lp in maps['loops']], [(lp['key'], lp['hits']) for lp in self.plan['loops']])
        self.assertEqual((maps['ribbons'], maps['silent_keys']), (True, []))
        self.assertEqual((self.plan.get('size'), maps['size']), (None, 1.2))
        self.assertEqual(self.plan['zones'], {'slam_01': {'contact': 150}, 'attack_01': {'attack_01.ao': 200}})
        self.assertEqual(maps['zones'], {'slam_01': {'contact': 150}, 'attack_01': {'attack_01.ao': 240}})


@unittest.skipUnless(REAL, 'нет установленной игры, библиотеки Oodle, таблиц клиента или расчёта сайта')
class PitTest(unittest.TestCase):
    """Связка Повелителя Ямы из установленной игры: бьёт он тем, что возникает на полу арены, — поэтому удары достают позже
    событий его тела, а у двух петель есть хвост покоя."""

    @classmethod
    def setUpClass(cls):
        cls.game = bc.Game(game_files.Files(), DAT, CALC)
        cls.models = json.loads((SET / 'bundles.json').read_text(encoding='utf-8'))['models']
        name = 'bonecultists-necromancerboss'
        cls.plan = bc.plan_bundle(cls.game, name, cls.models[name]['pages'], bc.load_rules(name))

    def test_plan_and_marks(self):
        self.assertEqual((self.plan['silent_keys'], self.plan['refused'], self.plan['size']), ([], [], 1.27))
        shared, got = {}, {}
        for lp in self.plan['loops']:
            _rec, _i, _n, m = bc.probe(self.game, self.plan, lp, shared)
            got[lp['key']] = m['by_hit']
        self.assertEqual(got, {
            'main-spell_aoe_bonestorm_01-rest': {'storm': [3.385, 3.872, 4.376, 4.868, 5.351]},
            'main-spell_aoe_bullet_hell_01': {'exploding-ball': [2.5 + k / 2 for k in range(14)] + [9.962]},
            'main-spell_aoe_meteor_01': {'mastodon-necro-meteor': [2.537, 3.011, 3.523]},
            'main-spell_aoe_storm_calls_01': {'light-strike': [3.571]},
            'main-spell_cast_right_float_01-rest': {'cluster-burst': [0.977]}})

    def test_tail_of_a_chain_comes_back(self):
        """Хвост покоя: последняя поза петли — почти первая, и между соседними кадрами перехода нет скачка."""
        lp = next(x for x in self.plan['loops'] if x['key'].endswith('float_01-rest'))
        rec, rd = bc.reader_for(self.game, self.plan, {})
        ao, body = self.plan['variety']['AOFiles'][0], bc.body_of(rec, self.plan)
        skeleton = rd.ao_info(ao)['skeleton']
        lengths = bc.lengths_of(rd, skeleton, lp['seq'], body)
        back, _name, n = bc.turn_of(rd, skeleton, lp, lengths, body)
        first = boss_model.world(rd.skeleton(skeleton, lp['seq'][0][0]), 0.0)
        at = [np.array([m[3, :3] for m in boss_model.world(back, bc.AFTER + j)]) for j in range(n)]
        start = np.array([m[3, :3] for m in first])
        self.assertLess(float(np.linalg.norm(at[-1] - start, axis=1).max()), 1.0)
        self.assertLess(max(float(np.linalg.norm(b - a, axis=1).max()) for a, b in zip(at, at[1:])), 5.0)


@unittest.skipUnless(REAL, 'нет установленной игры, библиотеки Oodle, таблиц клиента или расчёта сайта')
class RealLookTest(unittest.TestCase):
    """Вид связки на настоящих моделях (на 1.0.0.5 — 117 связок у 180 страниц)."""

    @classmethod
    def setUpClass(cls):
        cls.game = bc.Game(game_files.Files(), DAT, CALC)

    def look(self, short):
        vid = next(v for v in self.game.mv if v.endswith('/' + short))
        return bc.canon(bc.variety_look(self.game, vid))

    def test_bog_witches_by_stance(self):
        """Болотные ведьмы: модель, материалы и части одни, а стойка в бою у «битвы карг» (Эльвара, Игнация) —
        phase2_idle_01: два вида, как у картинок; Бракка (карты) — как Игнагдук (акт 3)."""
        a, b = self.look('IgnagdukBogWitch'), self.look('IgnagdukBogWitchMap')
        c, d = self.look('IgnagdukBogWitchHagBattleMap2'), self.look('IgnagdukBogWitchHagBattleMap')
        self.assertEqual((a == b, c == d, a == c), (True, True, False))
        self.assertIn('phase2_idle_01', c)

    def test_shown_part_that_is_not_hidden(self):
        """Ваальские статуи: сценарий одной показывает gemShape, но .ao её не прячет — на модель это не влияет, вид один."""
        self.assertEqual(self.look('VaalStatueBoss'), self.look('VaalStatueBossMAP2'))

    def test_crow_bundle_in_the_set(self):
        """bundles.json набора: каждая страница расчёта с моделью — в одной связке; crowbell — акт 1 и карты; у Графа Жеонора акта и карт одна
        связка (ударов 24 и 25 — удары связку не делят). Пожиратель и Анундр — одна модель в двух файлах, Гориан им
        родня; Аурелиан и Бенедикт — тоже одна, но красная метка есть не у обоих: петли разные."""
        path = SET / 'bundles.json'
        if not path.is_file():
            self.skipTest('нет bundles.json набора')
        data = json.loads(path.read_text(encoding='utf-8'))
        with_model = lambda b: any((self.game.mv.get(a['monster']) or {}).get('AOFiles') for a in b['attacks'])
        want = {s for s, b in self.game.calc.items() if b.get('page') and with_model(b)}
        self.assertEqual((set(data['pages']), data['game']), (want, self.game.version))
        self.assertEqual({p: m for m, d in data['models'].items() for p in d['pages']}, data['pages'])
        self.assertEqual(data['models']['mudburrowerhead']['pages'], ['devourer', 'anundr'])
        self.assertEqual((data['models']['mudburrowerhead']['kin'], data['models']['bloodwoodhead']['kin']), (['bloodwoodhead'], ['mudburrowerhead']))
        self.assertNotEqual(data['pages']['aurelian'], data['pages']['benedictus'])
        self.assertIn(data['pages']['benedictus'], data['models'][data['pages']['aurelian']]['kin'])
        for slug, other in (('hadi-of-the-flaming-river', 'trivian'), ('rafiq-of-the-frozen-spring', 'stenor')):   # статуи зала испытания — не их удары
            self.assertIn(data['pages'][other], data['models'][data['pages'][slug]]['kin'], slug)
        self.assertEqual(data['models']['crowbell']['pages'], ['crowbell', 'black-crow'])
        self.assertEqual(data['pages']['count-geonor'], data['pages']['count-geonor-map'])


@unittest.skipUnless((SET / 'crowbell' / 'index.json').is_file(), 'нет набора связки crowbell')
class SetTest(unittest.TestCase):
    """Набор связки по договору (CONTRACT.md, формат 1)."""

    @classmethod
    def setUpClass(cls):
        cls.idx = json.loads((SET / 'crowbell' / 'index.json').read_text(encoding='utf-8'))
        cls.bundles = json.loads((SET / 'bundles.json').read_text(encoding='utf-8'))

    def test_index_by_the_contract(self):
        """Ключи — все удары обеих страниц, у каждого одна запись; петли ссылаются на ролики набора, их стойки — из
        stances (имена на 10 языках), длина ≥ 0,3 с, попадания внутри; still — файл набора; страницы — как в bundles.json."""
        idx = self.idx
        self.assertEqual((idx['format'], idx['bundle']), (1, 'crowbell'))
        self.assertEqual(idx['pages'], self.bundles['models']['crowbell']['pages'])
        self.assertEqual(self.bundles['pages']['black-crow'], 'crowbell')
        stances = {s['key'] for s in idx['stances']}
        self.assertTrue(all(set(s['names']) == set(bc.LANGS) and all(s['names'].values()) for s in idx['stances']))
        if CALC.is_file():
            calc = json.loads(CALC.read_text(encoding='utf-8'))['bosses']
            union = {a['key'] for page in idx['pages'] for a in calc[page]['attacks']}
            self.assertEqual(sorted(union), sorted(idx['hits']))
        loops = silent = 0
        for key, rec in idx['hits'].items():
            self.assertEqual(len(rec), 1, key)
            if 'loops' in rec:
                order = [s['key'] for s in idx['stances']]
                self.assertEqual([x['stance'] for x in rec['loops']], sorted((x['stance'] for x in rec['loops']), key=order.index))
                for lp in rec['loops']:
                    loops += 1
                    self.assertIn(lp['stance'], stances)
                    self.assertGreaterEqual(lp['len'], bc.MIN_LEN)
                    self.assertTrue(all(0 <= h <= lp['len'] for h in lp['hits']), key)
                    for pat in idx['files'].values():
                        self.assertTrue((SET / 'crowbell' / pat.format(file=lp['file'])).is_file(), lp['file'])
            else:
                silent += 1
                s = rec['silent']
                if s['reason'] == 'name':
                    self.assertIn('loops', idx['hits'][s['part_of']])
                    self.assertEqual(s['still'], 'still-%s.webp' % idx['hits'][s['part_of']]['loops'][0]['file'])
                    self.assertTrue((SET / 'crowbell' / s['still']).is_file())
        self.assertEqual((len(idx['hits']), loops, silent), (13, 16, 3))

    def test_videos(self):
        """Ролики: 480 × 480, yuv420p, без звука, кадров — длина × 30; AV1 и H.264 (нет ffprobe — пропуск)."""
        if shutil.which('ffprobe') is None:
            self.skipTest('нет ffprobe')
        lp = self.idx['hits']['melee-swipe']['loops'][0]
        for codec, name in (('av1', 'av1'), ('h264', 'h264')):
            got = bc.probe_video(SET / 'crowbell' / self.idx['files'][codec].format(file=lp['file']))
            self.assertEqual((got['codec'], got['w'], got['h'], got['pix'], got['audio']), (name, 480, 480, 'yuv420p', False))
            self.assertEqual(got['frames'], round(lp['len'] * 30))



class GroundTest(unittest.TestCase):
    """Добавочные анимации (Дориани): приращения к стойке, в которой босс бьёт на ходу."""

    ACT = '''animated_object "x.ao"
{
	Idle = "стоит" append_anim "дышит";
	Удар = "удар_additive" base_layer_override Idle FixedRun;
	// Старый = "старый_additive" base_layer_override Idle FixedRun;
	Прыжок = "прыжок";
	stance stance4
	{
		Idle = "летит, парит";
		Залп = "залп_additive" base_layer_override Idle;
	}
	stance stance5
	{
		Взмах = "взмах_additive" base_layer_override Idle;
	}
}'''

    def test_what_it_is_laid_on(self):
        self.assertEqual(bc.grounds_of(self.ACT), {'удар_additive': 'стоит', 'залп_additive': 'летит', 'взмах_additive': 'стоит'})
        self.assertEqual(bc.grounds_of(self.ACT.replace('Idle = ', 'Иное = ')), {})

    def test_same_pose_as_a_layer(self):
        """Сведённая анимация ставит кости так же, как основа с добавочным слоем; основа короче добавки идёт по кругу, у каждой свои кадры в секунду."""
        turn = lambda axis, deg: np.concatenate([np.eye(3)[axis] * np.sin(np.radians(deg) / 2), [np.cos(np.radians(deg) / 2)]])
        keys = lambda *rows: np.array(rows, np.float32)
        rest = lambda x: {'m': np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [x, 0, 0, 1]], float)}
        base = {'bones': [rest(0.0), rest(10.0), rest(5.0)], 'parents': [-1, 0, 1], 'anim': {'name': 'стоит', 'fps': 30}, 'add': None, 'tracks': {
            0: (None, keys([0, *turn(2, 0)], [1, *turn(2, 20)], [2, *turn(2, 0)]), keys([0, 0, 0, 0], [1, 0, 0, 3], [2, 0, 0, 0])), 1: (keys([0, 1, 2, 1]), keys([0, *turn(0, 30)]), None)}}
        own = {**base, 'anim': {'name': 'удар_additive', 'fps': 60}, 'tracks': {1: (None, keys([0, *turn(1, 0)], [2, *turn(1, 90)], [6, *turn(1, 170)]), keys([0, 0, 0, 0], [3, 7, 0, 0], [6, 0, 0, 0])), 2: (None, None, keys([0, 0, 4, 0], [6, 0, 0, 0]))}}
        got = bc.upon(own, base)
        self.assertEqual(got['anim'], own['anim'])
        for k in range(7):
            want = boss_model.world(dict(base, tracks={i: tuple(None if t is None else np.array([[k, *boss_model.sample(t, k * 0.5 % 2, t.shape[1] - 1)]]) for t in tr) for i, tr in base['tracks'].items()}, add=own['tracks']), float(k))
            for a, b in zip(boss_model.world(got, float(k)), want):
                np.testing.assert_allclose(a, b, atol=1e-5)

    def test_held_things_move_along(self):
        """Держимое движется по часам тела своей анимацией из строки действия (subanim); на нём самом висят свои вещи. Нет строки — поза стойки."""
        text = 'Залп = "залп" subanim "Левая.ao" "залп_л" subanim_continue "Правая.ao" "залп_п";\n// Старый = "старый" subanim "Левая.ao" "нет";\nIdle = "стоит, дышит" subanim "Левая.ao" "стоит_л";'
        self.assertEqual(bc.subs_of(text), {'залп': {'левая.ao': 'залп_л', 'правая.ao': 'залп_п'}, 'стоит': {'левая.ao': 'стоит_л'}})
        rd = bc.Reader(types.SimpleNamespace())
        rd.moves, rd.subs = bc.subs_of(text), {'левая.ao': 'поза'}
        bc.hang(rd, {'attach': [['земля', 'Левая.ao'], ['Левая.ao#катушка', 'Катушка.ao']]})
        self.assertEqual(bc.extras({'weapons': [['рука', 'Меч.ao']]}, {'attach': [['земля', 'Левая.ao'], ['Левая.ao#катушка', 'Катушка.ao']]}), [('рука', 'Меч.ao'), ('земля', 'Левая.ao')])
        got = []
        with mock.patch.object(boss_model.Reader, 'parts_of', lambda self, obj, anim=None, frame=0.0, W=None, depth=0, extra=(), body=None, **k: got.append((obj, anim, frame, list(extra)))):
            for rd.now in (('залп', 12.0), ('бег', 3.0)):
                for obj in ('Левая.ao', 'Правая.ao'):
                    rd.held_parts(obj, None)
        self.assertEqual(got, [('Левая.ao', 'залп_л', 12.0, [('катушка', 'Катушка.ao')]), ('Правая.ao', 'залп_п', 12.0, []),
                               ('Левая.ao', 'поза', 0.0, [('катушка', 'Катушка.ao')]), ('Правая.ao', None, 0.0, [])])

    def test_who_hangs_it(self):
        """Вешает вещь сценарий самого босса или названного другого (машина ставит Дориани на свою платформу); нигде такого нет — отказ."""
        files = types.SimpleNamespace(text=lambda p: {'босс.ot': "on_construction_complete = { AddAttached( 'Меч.ao', рука ); }",
                                                      'машина.ot': "x = { doryani_boss.AddAttached( 'Борт.ao', земля ); doryani_boss.борт.AddAttached( 'Катушка.ao', гнездо ); }"}[p])
        held = lambda *holds: bc.held_of(files, {'Id': 'Босс'}, holds)
        self.assertEqual(held(['рука', 'Меч.ao'], ['земля', 'Борт.ao', 'Машина'], ['Борт.ao#гнездо', 'Катушка.ao', 'Машина']),
                         [('рука', 'Меч.ao'), ('земля', 'Борт.ao'), ('Борт.ao#гнездо', 'Катушка.ao')])
        for bad in (['земля', 'Борт.ao'], ['рука', 'Борт.ao', 'Машина'], ['рука', 'Меч.ao', 'Машина']):
            with self.assertRaises(bc.Refused):
                held(bad)

    def test_turn_back_into_a_quaternion(self):
        q = np.random.default_rng(3).normal(size=(200, 4))
        q /= np.linalg.norm(q, axis=1, keepdims=True)
        back = bc.quats([boss_model.quat_matrix(x) for x in q])
        np.testing.assert_allclose(np.abs((back * q).sum(1)), 1.0, atol=1e-9)
        self.assertTrue(((back[1:] * back[:-1]).sum(1) >= 0).all())


if __name__ == '__main__':
    unittest.main()
