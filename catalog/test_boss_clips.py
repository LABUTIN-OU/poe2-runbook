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
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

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

    def test_state_attachments(self):
        """Вещи состояния — AddAttached из on_state_ / create_state_ сценария разновидности и того, что он наследует;
        закомментированное не в счёт."""
        game = FakeGame()
        v = game.mv['Metadata/Monsters/Golem/Golem0']
        self.assertEqual(bc.state_attachments(game.files, v, 'with_bell'), [('bell_jntBnd', 'Metadata/Monsters/Golem/Bell.ao')])
        self.assertEqual(bc.state_attachments(game.files, v, 'with_shield'), [('L_Weapon', 'Metadata/Monsters/Golem/Shield.ao')])
        self.assertEqual(bc.state_attachments(game.files, v, 'with_hat'), [])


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

    def test_camera_moved(self):
        cam = {'look': [0.0, 0.0, 100.0], 'dist': 1000.0, 'size': 400.0}
        self.assertFalse(bc.camera_moved(cam, dict(cam, look=[1.0, 0.0, 100.0])))
        self.assertTrue(bc.camera_moved(cam, dict(cam, dist=1010.0)))
        self.assertTrue(bc.camera_moved(None, cam))


class RebuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='boss-clips-test-'))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, version, loops):
        folder = self.tmp / version / 'golem'
        folder.mkdir(parents=True)
        man = {'loops': {}}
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

    def test_previous_version_set(self):
        """Набора этой версии ещё нет — сверка с самой поздней прежней версией (ролики берутся оттуда)."""
        self.put('9.9.7', {'a': {}})
        newer = self.put('9.9.8', {'a': {}})
        self.put('9.10.1', {'a': {}})
        self.assertEqual(bc.base_manifest(self.tmp, '9.9.9', 'golem')[1], newer)
        self.assertEqual(bc.base_manifest(self.tmp, '9.9.9', 'other'), ({}, None))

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
        """Имя связки — основа файла модели; та же основа у двух моделей — с папкой; вторая связка той же модели — «-2»;
        страницы — кампания по актам, карты, вершинные."""
        groups = {(('M/Crow/CrowBell.ao',), 'aaa'): ['crowbell', 'black-crow'],
                  (('M/Witch/Witch.ao',), 'bbb'): ['ignagduk', 'brakka'],
                  (('M/Witch/Witch.ao',), 'ccc'): ['elvara', 'ignatia'],
                  (('M/A/Golem.ao',), 'ddd'): ['golem-a'], (('M/B/Golem.ao',), 'eee'): ['golem-b']}
        sections = {'crowbell': 'act1', 'black-crow': 'maps', 'ignagduk': 'act3', 'brakka': 'maps', 'elvara': 'maps',
                    'ignatia': 'maps', 'golem-a': 'pinnacle', 'golem-b': 'act2'}
        models, pages = bc.name_groups(groups, sections)
        self.assertEqual(models['crowbell']['pages'], ['crowbell', 'black-crow'])
        self.assertEqual((models['witch']['pages'], models['witch-2']['pages']), (['elvara', 'ignatia'], ['ignagduk', 'brakka']))
        self.assertEqual((pages['golem-a'], pages['golem-b']), ('a-golem', 'b-golem'))


class FrameTest(unittest.TestCase):
    def test_background_as_the_browser(self):
        """Фон рамки — как его рисует браузер: угол — #1b1e21, в середине — голубое свечение 7 %."""
        bg = bc.background(480)
        self.assertEqual([int(round(x)) for x in bg[0, 0]], [0x1b, 0x1e, 0x21])
        centre = np.array(bc.BG) * 0.93 + np.array(bc.GLOW[0]) * 0.07
        self.assertTrue(np.allclose(bg[240, 240], centre, atol=0.3))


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
class RealLookTest(unittest.TestCase):
    """Вид связки на настоящих моделях (на 1.0.0.5 он делит страницы ровно как картинки сайта: 120 связок)."""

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
        """bundles.json набора: 180 страниц, 120 связок; crowbell — акт 1 и карты; у Графа Жеонора акта и карт одна
        связка (ударов 24 и 25 — удары связку не делят)."""
        path = SET / 'bundles.json'
        if not path.is_file():
            self.skipTest('нет bundles.json набора')
        data = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual((len(data['pages']), len(data['models']), data['game']), (180, 120, self.game.version))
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


if __name__ == '__main__':
    unittest.main()
