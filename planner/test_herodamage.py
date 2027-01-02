# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Ядро счёта урона героя и времени боя (herodamage.py): правила на учебных числах и числа игры на настоящем файле
каталога (damage.json.gz) — сверенные с poe2db до единицы.

Запуск: python -X utf8 -m unittest planner.test_herodamage"""
import math
import os
import sys
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import herodamage as hd  # noqa: E402
import pinned  # noqa: E402

ROOT = Path(HERE).parent


def toy():
    """Учебные данные: таблица уровня на 4 уровня; чары героя (огонь 80–120, сотворение 0,5 с, перезарядка 2 с);
    призыв «Thing» (атака без перезарядки, время атаки 1,25 с — множитель урона 1; чары холода только по приказу,
    перезарядка 4 с); камень приказа к ним; поддержки; босс с сопротивлением огню 40%, бронёй вида 100%."""
    def skill(name, types, cast, per, sets, support=False):
        return {'name': name, 'types': types, 'support': support, 'cast': cast, 'per': per, 'sets': sets}

    def st(sid, lv, flags=(), const=None, eff=(1, 0, 0), label=None):
        out = {'id': sid, 'flags': list(flags), 'const': const or {}, 'eff': list(eff), 'lv': lv}
        if label:
            out['label'] = label
        return out
    return {
        'levels': {'damage': [10, 20, 30, 40], 'minionDamage': [50.7, 100.9, 200.2, 300.0],
                   'life': [100, 1000, 2000, 3000], 'armour': [0, 0, 100, 0], 'evasion': [0, 0, 0, 0],
                   'accuracy': [0, 0, 0, 0], 'ailment': [0, 0, 0, 0]},
        'rarity': {'magic': {'life': 148, 'es': 21}, 'rare': {'life': 700, 'es': 100},
                   'unique': {'life': 2800, 'es': 400}},
        'skills': {
            'Bolt': skill('Bolt', ['Spell', 'Projectile'], 500, {'1': {'actor': 1, 'cd': 2000, 'uses': 1}},
                          [st('Bolt', {'1': {'actor': 1, 'crit': 1000, 'mult': 0,
                                             'dmg': {'spell_minimum_base_fire_damage': 80,
                                                     'spell_maximum_base_fire_damage': 120}}}, label='Base'),
                           st('BoltInfused', {'1': {'actor': 1, 'crit': 0, 'mult': 0,
                                                    'dmg': {'spell_minimum_base_cold_damage': 800,
                                                            'spell_maximum_base_cold_damage': 1200}}},
                              label='ColdInfused')]),
            'Summon': skill('Summon Thing', ['Minion', 'CreatesMinion', 'Persistent'], 0, {'1': {'actor': 1}},
                            [st('Summon', {'1': {'actor': 1}})]),
            'CommandFrost': skill('Command: {0}', ['CommandsMinions'], 400, {'1': {'actor': 1}},
                                  [st('CommandFrost', {'1': {'actor': 1}}, flags=['skill_is_command'])]),
            'Hit': skill('Hit', ['Attack', 'Melee'], 1000, {'1': {'actor': 1}},
                         [st('Hit', {'1': {'actor': 1, 'crit': 0, 'mult': -2000}})]),
            'Frost': skill('Frost', ['Spell'], 1000, {'1': {'actor': 1, 'cd': 4000, 'uses': 2}},
                           [st('Frost', {'1': {'actor': 1, 'crit': 0, 'mult': 0,
                                               'frac': {'spell_minimum_base_cold_damage': 0.5,
                                                        'spell_maximum_base_cold_damage': 1.5}}},
                               flags=['is_commandable_skill'])]),
            'SupportX': skill(None, [], 0, {}, [st('SupportX', {'1': {'actor': 1}},
                                                   flags=['hits_ignore_enemy_fire_resistance'],
                                                   const={'support_command_skill_damage_+%_final': 20})],
                              support=True),
        },
        'minions': {'Summon': ['M/Thing']},
        'monsters': {'M/Thing': {'name': 'Thing', 'dmg': 150, 'life': 100, 'aspd': 1250, 'crit': 5, 'spread': 20,
                                 'res': {}, 'skills': ['Hit', 'Frost'], 'mods': [], 'esLife': 0, 'armour': 0},
                     'M/Boss': {'name': 'Boss', 'dmg': 100, 'life': 300, 'aspd': 1000, 'crit': 5, 'spread': 20,
                                'res': {'fire': [0, 0, 0, 40], 'cold': [0, 0, 0, -10]}, 'skills': [], 'mods': [],
                                'esLife': 10, 'armour': 100}},
        'bosses': {'Boss': ['M/Boss']},
    }


GEMS = {'G/Bolt': {'name': 'Bolt', 'skills': ['Bolt']},
        'G/Thing': {'name': 'Thing', 'skills': ['Summon', 'CommandFrost']},
        'G/Summon': {'name': 'Thing', 'skills': ['Summon']},
        'G/SupportX': {'name': 'Support X', 'skills': ['SupportX']}}


class RulesTest(unittest.TestCase):
    def test_minion_level(self):
        # Path of Building PoE2 (таблица игры MinionGemLevelScaling) и poe2db: 2 × уровень камня, выше 100 не бывает
        self.assertEqual([hd.minion_level(n) for n in (1, 16, 20, 40, 60)], [2, 32, 40, 80, 100])

    def test_spell_factor(self):
        # Ice Shard скелета-мага льда на уровне 68: доля 0,8 × 3,885209 × 1,05 × (1 + 0,25 × 67) × 1,0345^67 = 562,1
        self.assertAlmostEqual(0.8 * hd.spell_factor([1.05, 0.25, 0.0345], 68), 562.1, places=0)

    def test_convert(self):
        # 100 физического, 60% в огонь, 50% в холод: сумма больше 100 — по долям (55 и 45), физического не остаётся
        out = hd._convert({'physical': [100.0, 100.0]}, {('physical', 'fire'): 60, ('physical', 'cold'): 50})
        self.assertNotIn('physical', out)
        self.assertAlmostEqual(out['fire'][0], 54.545, places=2)
        self.assertAlmostEqual(out['cold'][0], 45.455, places=2)

    def test_rate_cooldown_caps(self):
        # сотворение 0,5 с, перезарядка 2 с: 0,5 в секунду; +100% скорости перезарядки — 1 в секунду
        src = {'time': 0.5, 'cd': 2.0}
        self.assertAlmostEqual(hd.rate_of(src), 0.5)
        self.assertAlmostEqual(hd.rate_of(src, cdr=100), 1.0)
        self.assertAlmostEqual(hd.rate_of({'time': 0.5, 'cd': 0}, speed=50), 3.0)

    def test_cooldown_server_tick(self):
        # перезарядка 2 с при +30% скорости: 1,538 с — вверх до шага 33 мс: 1,551 с (одно применение в запасе)
        s = {'holder': 'hero', 'tags': set(), 'hit': {'fire': [1, 1]}, 'dot': {}, 'crit': 0, 'time': 0.5,
             'cd': 2.0, 'uses': 1}
        self.assertAlmostEqual(hd.scaled(s, {'base_cooldown_speed_+%': 30})['cd'], 47 * 0.033)
        s['uses'] = 2
        self.assertAlmostEqual(hd.scaled(s, {'base_cooldown_speed_+%': 30})['cd'], 2.0 / 1.3)


class SourcesTest(unittest.TestCase):
    def setUp(self):
        self.data = toy()

    def sources(self, *entries):
        return hd.hero_sources(self.data, GEMS, list(entries))

    def test_hero_spell_main_set_only(self):
        # вариант с настоем (ColdInfused) — при условии: в счёт не идёт, назван
        (s,), ctx = self.sources({'gem': 'G/Bolt', 'level': 1})
        self.assertEqual((s['holder'], s['mode'], s['hit'], s['crit'], s['time'], s['cd']),
                         ('hero', 'cast', {'fire': [80, 120]}, 10.0, 0.5, 2.0))
        self.assertEqual(s['notes'], ['не в счёте: ColdInfused'])
        self.assertEqual(ctx['persistentTypes'], 0)

    def test_a_spell_that_only_ignites(self):
        # «Стена пламени», уровень 5 (poe2db, 1.0): горение 5,3 огня в секунду и «Ignites as though dealing 16 to 24» — удара нет, поджог от
        # этой силы — 20% её середины в секунду: 5,33 + 4. До 1.0.1.12 сила поджога шла ударом раз в секунду, и бой выходил втрое короче
        wall = self.data['skills']['Bolt']
        wall['sets'][0]['lv']['1']['dmg'] = {'spell_minimum_base_fire_damage': 16, 'spell_maximum_base_fire_damage': 24,
                                             'base_fire_damage_to_deal_per_minute': 320}
        self.assertEqual(self.sources({'gem': 'G/Bolt', 'level': 1})[0][0]['hit'], {'fire': [16, 24]})      # бьёт и жжёт
        wall['types'] = ['Spell', 'DamageOverTime', 'Area']
        (s,), _ctx = self.sources({'gem': 'G/Bolt', 'level': 1})
        self.assertEqual((s['hit'], round(s['dot']['fire'], 2)), ({}, 9.33))
        x = hd.scaled(s, {'fire_damage_+%': 50, 'spell_damage_+%': 50})
        self.assertEqual((x['hit'], round(x['dot']['fire'], 2)), ({}, 18.67))

    def test_minion_attack(self):
        # камень 1 — приспешник уровня 2: целая часть 100,9 → 100 × 150% = 150 (время атаки 1,25 с > 1 — множитель 1),
        # ±20% — 120…180, атака 80% — 96…144
        srcs, ctx = self.sources({'gem': 'G/Summon', 'level': 1, 'count': 3})
        (hit,) = srcs                                  # чары только по приказу — без приказа их нет
        self.assertEqual((hit['mode'], hit['level'], hit['count']), ('auto', 2, 3))
        self.assertEqual([round(x, 6) for x in hit['hit']['physical']], [96.0, 144.0])
        self.assertAlmostEqual(hit['time'], 1.25)
        self.assertEqual(ctx['persistentTypes'], 1)

    def test_minion_attack_time_below_one(self):
        # время атаки 0,8 с: урон ×0,8 (флага «не зависит от скорости» в выгрузке нет — меньшее)
        self.data['monsters']['M/Thing']['aspd'] = 800
        (hit,), _ = self.sources({'gem': 'G/Summon', 'level': 1})
        # 100 × 150% × 0,8 = 120, ±20% — 96…144 (целые), атака 80% — 76,8…115,2
        self.assertEqual([round(x, 6) for x in hit['hit']['physical']], [76.8, 115.2])
        self.assertAlmostEqual(hit['time'], 0.8)

    def test_command_needs_its_gem(self):
        # приказ своего камня призыва: чары приспешника по приказу, приказ занимает и героя (0,4 с)
        srcs, _ = self.sources({'gem': 'G/Thing', 'level': 1})
        frost = [s for s in srcs if s['skill'] == 'Frost'][0]
        self.assertEqual((frost['mode'], frost['count'], frost['heroTime']), ('command', 1, 0.4))
        # уровень 2 без прироста; множитель разновидности 150% на чарах — правило не известно (RULES
        # minionSpellMultiplier): low — меньшее из 1 и 1,5, high — большее
        self.assertEqual(frost['hit']['cold'], [round(0.5 * 3.885209), round(1.5 * 3.885209)])
        high, _ = hd.hero_sources(self.data, GEMS, [{'gem': 'G/Thing', 'level': 1}], 'high')
        frost = [s for s in high if s['skill'] == 'Frost'][0]
        self.assertEqual(frost['hit']['cold'], [round(0.5 * 3.885209) * 1.5, round(1.5 * 3.885209) * 1.5])

    def test_a_minion_the_data_does_not_name(self):
        # зверя и призрака выбирает игрок: урона в данных нет, камень назван; подношение не бьёт, у скелета урон есть
        summon = self.data['skills']['Summon']
        self.data['skills'].update(Beast=dict(summon, name='Companion: {0}'), Spike=dict(summon, name='Offering', types=summon['types'] + ['Offering']))
        gems = dict(GEMS, **{'G/Beast': {'name': 'Companion: {0}', 'skills': ['Beast']}, 'G/Spike': {'name': 'Offering', 'skills': ['Spike']}})
        srcs, ctx = hd.hero_sources(self.data, gems, [{'gem': g, 'level': 1} for g in ('G/Beast', 'G/Spike', 'G/Summon')])
        self.assertEqual((ctx['unseen'], {s['gem'] for s in srcs}, len(ctx['notes'])), (['G/Beast'], {'G/Summon'}, 2))

    def test_command_from_other_gem_by_name(self):
        # отдельный камень приказа: приспешник, чьё умение под номером приказа называется как камень
        gems = dict(GEMS, **{'G/Frost': {'name': 'Frost', 'skills': ['CommandFrost']}})
        srcs, ctx = hd.hero_sources(self.data, gems, [{'gem': 'G/Summon', 'level': 1}, {'gem': 'G/Frost', 'level': 1}])
        self.assertEqual(sorted(s['skill'] for s in srcs), ['Frost', 'Hit'])
        gems['G/Frost']['name'] = 'Other'
        srcs, ctx = hd.hero_sources(self.data, gems, [{'gem': 'G/Summon', 'level': 1}, {'gem': 'G/Frost', 'level': 1}])
        self.assertEqual([s['skill'] for s in srcs], ['Hit'])
        self.assertEqual(ctx['notes'], ['Other: приказ без приспешника у героя'])

    def test_mods_by_holder_tag_type(self):
        (s,), _ = self.sources({'gem': 'G/Bolt', 'level': 1})
        mods = {'fire_damage_+%': 50, 'spell_damage_+%': 50, 'minion_damage_+%': 1000, 'cold_damage_+%': 1000,
                'damage_+%_while_shapeshifted': 30, 'hit_damage_stun_multiplier_+%': 40}
        sc = hd.scaled(s, mods)
        self.assertAlmostEqual(sc['hit']['fire'], 100 * 2.0)                # 100 × (1 + 100%)
        self.assertEqual(sc['used'], ['fire_damage_+%', 'spell_damage_+%'])
        self.assertEqual(sc['unknown'], ['damage_+%_while_shapeshifted'])   # условный — не в счёте, назван;
        # оглушение урона по здоровью не прибавляет — его нет и в «не в счёте»

    def test_support_more_and_ignore(self):
        srcs, _ = self.sources({'gem': 'G/Thing', 'level': 1, 'supports': ['G/SupportX']},
                               {'gem': 'G/Bolt', 'level': 1, 'supports': ['G/SupportX']})
        frost = [s for s in srcs if s['skill'] == 'Frost'][0]
        sc = hd.scaled(frost, {})                                             # поддержки — свои у источника
        avg = (round(0.5 * 3.885209) + round(1.5 * 3.885209)) / 2            # low: множитель разновидности ×1
        self.assertAlmostEqual(sc['hit']['cold'], avg * 1.2, places=6)       # приказ: +20% more
        self.assertEqual(sc['ignore'], [])                                    # огня у чар холода нет
        bolt = [s for s in srcs if s['skill'] == 'Bolt'][0]
        sb = hd.scaled(bolt, {})
        self.assertEqual((sb['ignore'], sb['hit']['fire']), (['fire'], 100.0))  # не приказ — без +20%

    def test_summon_own_stat_to_minion(self):
        # свой стат умения призыва (+50 к прибавке крита, как у Келари) — приспешнику; тот же стат героя из дерева
        # приспешнику не прибавляет
        self.data['skills']['Summon']['sets'][0]['const'] = {'base_critical_strike_multiplier_+': 50}
        (hit,), _ = self.sources({'gem': 'G/Summon', 'level': 1})
        self.assertEqual(hit['own'], {'base_critical_strike_multiplier_+': 50})
        self.assertAlmostEqual(hd.scaled(hit, {})['critBonus'], 1.5)
        hit['own'] = {}
        self.assertAlmostEqual(hd.scaled(hit, {'base_critical_strike_multiplier_+': 50})['critBonus'], 1.0)

    def test_per_count_more_heft_gain(self):
        # «Сборище»: 7% more за каждый вид постоянных приспешников (обстановка 3) — ×1,21; «Тяжесть»: верх
        # физического ×1,3; 20% физического в придачу хаосом — от базы до «Тяжести», со своими «увеличениями»
        # (окно игры: у хаоса Келари разброс базы ±20%, у физического — шире)
        (hit,), _ = self.sources({'gem': 'G/Summon', 'level': 1})
        mods = {'support_varied_troops_damage_+%_final_per_different_persistent_ominion': 7,
                'support_heft_maximum_physical_damage_+%_final': 30,
                'minions_deal_%_of_physical_damage_as_additional_chaos_damage': 20}
        sc = hd.scaled(hit, mods, {'persistentTypes': 3})
        phys = (96 + 144 * 1.3) / 2
        self.assertAlmostEqual(sc['hit']['physical'], phys * 1.21, places=6)
        self.assertAlmostEqual(sc['hit']['chaos'], (96 + 144) / 2 * 0.2 * 1.21, places=6)
        self.assertEqual([round(x, 6) for x in sc['range']['chaos']], [round(96 * 0.2 * 1.21, 6),
                                                                       round(144 * 0.2 * 1.21, 6)])
        self.assertEqual(hd.scaled(hit, mods)['hit']['physical'], phys)      # без обстановки «Сборище» — 0

    def test_schedule_one_action_at_a_time(self):
        # приспешник: атака 1,25 с и чары по приказу (1 с, перезарядка 4 с): чары 0,25 в с занимают 0,25 его
        # времени, атаке остаётся 0,75 — 0,6 в с; герою приказ стоит 0,4 с × 0,25 = 0,1 его времени
        srcs, _ = self.sources({'gem': 'G/Thing', 'level': 1})
        hit = [s for s in srcs if s['skill'] == 'Hit'][0]
        frost = [s for s in srcs if s['skill'] == 'Frost'][0]
        uses = [(1000.0 if s is frost else 100.0, s['time'], s['cd']) for s in srcs]
        rates = dict(zip([s['skill'] for s in srcs], hd.schedule(srcs, uses)))
        self.assertAlmostEqual(rates['Frost'], 0.25)
        self.assertAlmostEqual(rates['Hit'], 0.75 / 1.25)
        self.assertEqual(hit['actor'], frost['actor'])
        # по одному: атака — 0,8 в с; чары по приказу — не чаще перезарядки 4 с и сотворения приказа 0,4 с
        self.assertAlmostEqual(hd.alone(hit, hit['time'], hit['cd']), 0.8)
        self.assertAlmostEqual(hd.alone(frost, frost['time'], frost['cd']), 0.25)


class BossTest(unittest.TestCase):
    def setUp(self):
        self.data = toy()

    def test_pool_rarity(self):
        # уровень 2: 1000 × 300% = 3000; уникальный ×29 — 87 000; энергощит 10% от 3000 × 5 = 1500
        p = hd.boss_pool(self.data, 'M/Boss', 2)
        self.assertEqual((p['life'], p['es']), (87000.0, 1500.0))
        self.assertEqual(hd.boss_pool(self.data, 'M/Boss', 2, rarity='normal')['life'], 3000.0)
        self.assertAlmostEqual(hd.boss_pool(self.data, 'M/Boss', 2, life_more=20)['life'], 104400.0)

    def test_a_rare_boss(self):
        """Командир лиги — редкий монстр на арене босса: здоровье, энергощит и сопротивления — его редкости, и бой короче. Редкость, названная
        при вызове, важнее; у прочих монстров — как было."""
        plain = toy()
        self.data['monsters']['M/Boss'].update(rarity='rare', res={'fire': [15, 15, 20, 40]})
        p = hd.boss_pool(self.data, 'M/Boss', 2)
        self.assertEqual((p['life'], p['es'], hd.boss_life(self.data, 'M/Boss', 2)), (24000.0, 600.0, 24600.0))       # 3000 × 8; 10% от 3000 × 2
        self.assertEqual((hd.boss_resist(self.data, 'M/Boss'), hd.boss_resist(self.data, 'M/Boss', 'unique')), ({'fire': 20}, {'fire': 40}))
        self.assertEqual(hd.boss_pool(self.data, 'M/Boss', 2, rarity='unique')['life'], 87000.0)
        self.assertEqual((hd.boss_rarity(plain, 'M/Boss'), hd.boss_rarity(plain, 'нет такого'), hd.boss_rarity(self.data, 'M/Boss')),
                         ('unique', 'unique', 'rare'))
        srcs, ctx = hd.hero_sources(self.data, GEMS, [{'gem': 'G/Bolt', 'level': 1}])
        f = hd.fight(self.data, srcs, {}, 'M/Boss', 2, ctx)
        self.assertEqual((f['pool'], f['resist']), (24600.0, {'fire': 20}))
        self.assertAlmostEqual(f['dps'], 88.0 / 2.013)                      # 80% от 100 × 1,1
        low, _ = hd.hero_sources(self.data, GEMS, [{'gem': 'G/Bolt', 'level': 1}], bound='low')
        high, _ = hd.hero_sources(self.data, GEMS, [{'gem': 'G/Bolt', 'level': 1}], bound='high')
        both = [hd.attack_times(d, low, high, 'M/Boss', 2, hd.scale_all(low, {}, ctx, 'low', grow=False), hd.scale_all(high, {}, ctx, 'high', grow=False))
                for d in (self.data, plain)]
        self.assertLess(both[0][0]['slow']['uses'] * 3, both[1][0]['slow']['uses'])

    def test_armour_against_physical(self):
        # броня 100 × (1 + 100%) = 200 на уровне 3; удар 20 физического: 200 / (200 + 200) = 50%; удар 2 — до 75%
        s = {'hit': {'physical': 20.0}, 'dot': {}, 'crit': 0.0, 'critBonus': 1.0, 'pen': {}, 'ignore': []}
        self.assertAlmostEqual(hd.use_damage(s, {}, 200.0)[0], 10.0)
        s['hit'] = {'physical': 2.0}
        self.assertAlmostEqual(hd.use_damage(s, {}, 200.0)[0], 0.5)

    def test_fight(self):
        # чары 100 огня, крит 10% × +100%; перезарядка 2 с — вверх до шага 33 мс: 61 × 0,033 = 2,013 с; огонь босса
        # 40% — 60 × 1,1 / 2,013 = 32,79 в секунду; запас на уровне 2: 87 000 + 1 500 — не меньше 2 699 с
        srcs, ctx = hd.hero_sources(self.data, GEMS, [{'gem': 'G/Bolt', 'level': 1}])
        f = hd.fight(self.data, srcs, {}, 'M/Boss', 2, ctx)
        self.assertAlmostEqual(f['dps'], 66.0 / 2.013)
        self.assertEqual((f['life'], f['es'], f['pool']), (87000.0, 1500.0, 88500.0))
        self.assertAlmostEqual(f['seconds'], 88500 / (66.0 / 2.013))
        self.assertAlmostEqual(f['hits'], f['seconds'] / 2.013)
        (row,) = f['rows']
        self.assertAlmostEqual(row['aloneSeconds'], f['seconds'])          # одно умение — то же время
        self.assertEqual(math.ceil(row['aloneHits']), 1341)               # 88 500 / 66 = 1 340,9 применений
        f2 = hd.fight(self.data, srcs, {'base_reduce_enemy_fire_resistance_%': 40}, 'M/Boss', 2, ctx)
        self.assertAlmostEqual(f2['dps'], 110.0 / 2.013)
        self.assertTrue(math.isinf(hd.fight(self.data, [], {}, 'M/Boss', 2)['seconds']))


def real_data():
    """Файл урона каталога 0.5.5.10 (catalog/data/0.5.5.10/damage.json.gz) или None: числа проверок — poe2db и окно игры
    на данных этой версии; после установки данных новой версии папка остаётся (pinned)."""
    folder = pinned.folder(ROOT)
    path = folder / 'damage.json.gz' if folder else None
    return hd.load(path) if path and path.is_file() else None


DATA = real_data()


@unittest.skipUnless(DATA, 'нет damage.json.gz в каталоге рядом')
class GameNumbersTest(unittest.TestCase):
    """Числа игры — как у poe2db (страницы камней и монстров, прочитаны 2026-12-03)."""
    SNIPER = 'Metadata/Monsters/Skeletons/PlayerSummoned/SkeletonArcherPlayerSummoned'
    FROST = 'Metadata/Monsters/Skeletons/PlayerSummoned/SkeletonFrostMagePlayerSummoned'

    def test_minion_damage_and_life(self):
        # poe2db «Skeletal Sniper», уровень 68: Minion Damage 1 114, Damage 268, Life 4 541, базовая атака 188—349
        m = DATA['monsters'][self.SNIPER]
        self.assertEqual(round(hd.level_value(DATA, 'minionDamage', 68) * m['dmg'] / 100), 1114)
        self.assertEqual(round(hd.level_value(DATA, 'damage', 68) * m['dmg'] / 100), 268)
        self.assertEqual(round(hd.level_value(DATA, 'life', 68) * m['life'] / 100), 4541)
        base = hd.level_value(DATA, 'damage', 68) * m['dmg'] / 100
        self.assertEqual((round(base * (1 - m['spread'] / 100)), round(base * (1 + m['spread'] / 100))), (188, 349))

    def test_sniper_attack_as_path_of_building(self):
        # Path of Building PoE2 (Minions.lua, CalcActiveSkill.lua): уровни приспешника 20 / 40 — 40–74 / 164–304
        for gem, want in ((10, [40, 74]), (20, [164, 304])):
            srcs, _ = hd.hero_sources(DATA, {'g': {'skills': ['SummonSkeletalSnipersPlayer']}}, [{'gem': 'g',
                                                                                                  'level': gem}])
            basic = [s for s in srcs if s['skill'] == 'MinionMeleeBow'][0]
            self.assertEqual(basic['hit']['physical'], want)

    def test_frost_mage_spell(self):
        # poe2db «Skeletal Frost Mage», уровень 68: Ice Shard 562,1—843,2 (без множителя разновидности 60%);
        # Path of Building, уровень приспешника 40: 132–198 (тоже без множителя)
        st = DATA['skills']['FrostBoltSkeletonMageMinion']['sets'][0]
        frac = st['lv']['1']['frac']
        k = hd.spell_factor(st['eff'], 68)
        self.assertEqual((round(frac['spell_minimum_base_cold_damage'] * k, 1),
                          round(frac['spell_maximum_base_cold_damage'] * k, 1)), (562.1, 843.2))
        k = hd.spell_factor(st['eff'], 40)
        self.assertEqual((round(frac['spell_minimum_base_cold_damage'] * k),
                          round(frac['spell_maximum_base_cold_damage'] * k)), (132, 198))

    def test_spark_levels(self):
        # poe2db «Spark»: Deals (1—11) to (10—216) Lightning Damage, уровни 1 и 20
        st = DATA['skills']['SparkPlayer']['sets'][0]
        got = [(st['lv'][n]['dmg']['spell_minimum_base_lightning_damage'],
                st['lv'][n]['dmg']['spell_maximum_base_lightning_damage']) for n in ('1', '20')]
        self.assertEqual(got, [(1, 10), (11, 216)])

    def test_minion_links(self):
        for gid, tail in (('SummonSkeletalSnipersPlayer', 'SkeletonArcherPlayerSummoned'),
                          ('SummonSkeletalFrostMagesPlayer', 'SkeletonFrostMagePlayerSummoned'),
                          ('SummonSandDjinnPlayer', 'SandDjinn')):
            self.assertEqual([m.rsplit('/', 1)[-1] for m in DATA['minions'][gid]], [tail])

    def test_commands_of_djinn(self):
        # приказы Келари: свой камня призыва (номер 0 — «Kelari's Brutality») и отдельные камни по номеру
        mid = 'Metadata/Monsters/MarakethSamdDjinn/SandDjinn'
        self.assertEqual(hd.commandables(DATA, mid),
                         ['KnifeThrowSandDjinn', 'ExplosiveTeleportSandDjinn', 'HandSlamSandDjinn'])

    def test_boss_resist_as_site(self):
        # те же сопротивления, что у расчёта сайта: Арбитр пепла — огонь 45, холод −15
        self.assertEqual(hd.boss_resist(DATA, DATA['bosses']['DemonClawBoss'][0]), {'fire': 45, 'cold': -15})

    def test_boss_life(self):
        # poe2db (без редкости): Граф Жеонор, уровень 15 — 318; Ксешт, уровень 79 — 357 869; с редкостью ×29
        # Ксешт уровня 82 — 13,76 млн (руководство timesaver.gg к 0.5.4c: «~14,5 млн»)
        geonor = DATA['bosses']['BaronBossHumanForm'][0]
        self.assertEqual(round(hd.boss_pool(DATA, geonor, 15, rarity='normal')['life']), 318)
        xesht = 'Metadata/Monsters/Breach/BreachOverseerBoss/ItThatReturned'
        self.assertEqual(round(hd.boss_pool(DATA, xesht, 79, rarity='normal')['life']), 357869)
        self.assertEqual(round(hd.boss_pool(DATA, xesht, 82)['life'] / 1e4) / 100, 13.76)
        self.assertEqual(DATA['rarity']['unique'], {'life': 2800, 'es': 400})

    def test_limit_cap(self):
        # «Клеймо Ружана»: тип Limit, 3 бомбы сразу, взрыв через 3 с — не чаще 1 в секунду, хотя перезарядки нет
        srcs, _ = hd.hero_sources(DATA, {'g': {'skills': ['SummonFireDjinnPlayer', 'CommandFireDjinnLivingBombPlayer']}},
                                  [{'gem': 'g', 'level': 16}])
        brand = [s for s in srcs if s['skill'] == 'LivingBombFireDjinn'][0]
        self.assertEqual((brand['mode'], brand['cd'], brand['cap'], brand['heroTime']), ('command', 0.0, 1.0, 0.4))
        self.assertAlmostEqual(hd.alone(brand, brand['time'], brand['cd']), 1.0)
        self.assertEqual(brand['stats'], {'active_skill_damage_+%_final_vs_burning_enemies': 50})
        # свой стат призыва Ружана — по числу умений героя «недавно»: условие, не в счёте, назван
        self.assertEqual(hd.scaled(brand, {})['unknown'],
                         ['active_skill_damage_+%_final_vs_burning_enemies',
                          'djinn_damage_+%_final_per_number_of_damaging_skills_my_parent_has_used_recently'])

    def test_commands_of_the_djinns(self):
        # приказ — строка счёта: чьё умение приспешника и сколько секунд героя; свой приказ — у камня призыва, остальные — отдельными камнями
        gems = {'kelari': {'name': 'Kelari, the Tainted Sands', 'skills': ['SummonSandDjinnPlayer', 'CommandSandDjinnKnifeThrowPlayer']},
                'deception': {'name': "Kelari's Deception", 'skills': ['CommandSandDjinnExplosiveTeleportPlayer']},
                'ball': {'name': 'Fireball', 'skills': ['FireballPlayer']}}
        self.assertEqual(hd.calls(DATA, gems, ['kelari', 'deception', 'ball', 'нет такого']),
                         {'kelari': ('KnifeThrowSandDjinn', 0.4), 'deception': ('ExplosiveTeleportSandDjinn', 0.4)})
        self.assertEqual(hd.calls(DATA, gems, ['deception', 'ball']), {})       # без самого джинна приказывать некому

    def test_doubt_not_counted(self):
        # «Explosive Demise» поджигателя: урон — доля здоровья приспешника (arsonist_destructive_link_%_of_life_as_
        # fire_damage), базы уровня нет — в счёт не идёт, назван
        srcs, ctx = hd.hero_sources(DATA, {'g': {'skills': ['SummonSkeletalArsonistsPlayer',
                                                            'CommandSkeletalArsonistPlayer']}}, [{'gem': 'g', 'level': 16}])
        demise = [s for s in srcs if s['skill'] == 'DestructiveLinkSkeletonBombadierMinion'][0]
        self.assertEqual(hd.doubt_of(demise), ['arsonist_destructive_link_%_of_life_as_fire_damage'])
        f = hd.fight(DATA, srcs, {}, DATA['bosses']['BaronBossHumanFormMap'][0], 65, ctx)
        row = [r for r in f['rows'] if r['skill'] == 'DestructiveLinkSkeletonBombadierMinion'][0]
        self.assertEqual(row['dps'], 0.0)

    KELARI = 'Metadata/Monsters/MarakethSamdDjinn/SandDjinn'
    # окно умений автора, 2026-12-04, «Келари, Порочные пески» 19-го уровня: часть — (физический мин, макс),
    # (хаос мин, макс), средний урон за удар
    WINDOW = {'Projectile': ((1968, 3832), (197, 295), 4939.22),
              'Eruption': ((2559, 4982), (256, 383), 6421.3),
              'Deception': ((8105, 15797), (810, 1215), 20352.7)}

    def test_kelari_window(self):
        # Окно умений автора: камень 19-го уровня (16 своих + 3 от вещей) — приспешник 38-го. Поддержки по окну:
        # «Приказание II», «Средоточие» (+30% урона по области: «Извержение» и «Обман» ровно в 1,3 раза больше
        # «Снаряда»), «Тяжесть» (верх физического ×1,3; хаос в придачу — от базы, без неё), «Сборище». Дерево плана
        # «Карты»: шанс крита приспешников +100%, прибавка крита +40, перезарядка приказов +72% и приспешников +20%,
        # 10% физического в придачу хаосом; скорость действий +5% (в плане +6%: было бы 0,75 с, в окне 0,76).
        # Неизвестное одно — «увеличение» урона героя с вещами и «Сборище» вместе (вещей и числа видов приспешников
        # ядро не знает): +566,983%, подобрано по одному числу окна (мин физического «Снаряда»); остальные 17 чисел
        # окна — проверка: 11 целых урона, 3 средних удара, шанс и прибавка крита, перезарядка.
        gems = {'kelari': {'name': 'Kelari, the Tainted Sands',
                           'skills': ['SummonSandDjinnPlayer', 'CommandSandDjinnKnifeThrowPlayer']},
                'deception': {'name': "Kelari's Deception", 'skills': ['CommandSandDjinnExplosiveTeleportPlayer']},
                'bidding': {'skills': ['SupportBiddingPlayerTwo']},
                'concentrated': {'skills': ['SupportConcentratedAreaPlayer']},
                'heft': {'skills': ['SupportHeftPlayer']}}
        srcs, ctx = hd.hero_sources(DATA, gems, [{'gem': 'kelari', 'level': 19,
                                                  'supports': ['bidding', 'concentrated', 'heft']},
                                                 {'gem': 'deception', 'level': 19}])
        mods = {'minion_damage_+%': 566.983, 'minion_critical_strike_chance_+%': 100,
                'minion_critical_strike_multiplier_+': 40, 'minion_command_skill_cooldown_speed_+%': 72,
                'minion_cooldown_recovery_+%': 20, 'minions_deal_%_of_physical_damage_as_additional_chaos_damage': 10,
                'minion_attack_and_cast_speed_+%': 5}
        brut = [s for s in srcs if s['skill'] == 'KnifeThrowSandDjinn'][0]
        dec = [s for s in srcs if s['skill'] == 'ExplosiveTeleportSandDjinn'][0]
        erup = hd.minion_skill_source(DATA, self.KELARI, 'KnifeThrowSandDjinn', 38, part='Eruption')
        erup['own'] = brut['own']
        self.assertEqual((brut['level'], brut['part'], brut['mode'], dec['mode']), (38, 'Projectile', 'command',
                                                                                    'command'))
        self.assertEqual(brut['notes'], ['не в счёте: Eruption'])
        for name, src in (('Projectile', brut), ('Eruption', erup), ('Deception', dec)):
            sc = hd.scaled(src, mods, ctx)
            phys, chaos, avg = self.WINDOW[name]
            got_p = tuple(round(x) for x in sc['range']['physical'])
            got_c = tuple(round(x) for x in sc['range']['chaos'])
            self.assertEqual((got_p, got_c), (phys, chaos), name)
            # средний урон за удар окна — от целых: среднее × (1 + шанс крита × прибавка крита)
            self.assertAlmostEqual((sum(got_p) + sum(got_c)) / 2 * (1 + sc['crit'] * sc['critBonus']), avg,
                                   places=1)
            self.assertEqual((round(sc['crit'], 4), round(sc['critBonus'], 4)), (0.3, 1.9), name)
            self.assertIn('base_critical_strike_multiplier_+', sc['used'])       # +50 Келари — свой стат призыва
        for src, uses in ((brut, 2), (dec, 3)):
            sc = hd.scaled(src, mods, ctx)
            self.assertEqual((round(sc['time'], 2), round(sc['cd'], 2), src['uses']), (0.76, 2.25, uses))
        # рост урона «Обмана» при подряд применениях (+50% за каждое, до 300%) — не в счёте, назван
        self.assertIn('djinn_damage_+%_final_per_teleport_in_sequence', hd.scaled(dec, mods, ctx)['unknown'])

    def test_sniper_window(self):
        # Окно умений автора (2026-12-04): «Скелет-снайпер» 17-го уровня (14 своих + 3 от вещей) — приспешник 34-го;
        # поддержка — «Последний вздох» (Last Gasp, урона не прибавляет); «Модификатор урона приспешников +164%» — число
        # самого окна. Подобранного числа урона нет: база 139 × 115% → 159 ± 47 = 112–206 (Path of Building: 111–207),
        # × 2,64 — 296–544, хаос в придачу 10% — 30–54; уровень 33 или 35 дал бы середину 393 или 451, в окне 420.
        # Скорость атаки — +6% дерева: 1,06 / 1,5 = 0,7067 атаки в секунду, окно пишет 0,71 и урон в секунду считает от
        # округлённого: 526,68 × 0,71 = 373,94 (точный счёт дал бы 372,19).
        srcs, ctx = hd.hero_sources(DATA, {'g': {'skills': ['SummonSkeletalSnipersPlayer']}}, [{'gem': 'g',
                                                                                              'level': 17}])
        basic = [s for s in srcs if s['skill'] == 'MinionMeleeBow'][0]
        self.assertEqual((basic['level'], basic['hit']['physical']), (34, [112, 206]))
        mods = {'minion_damage_+%': 164, 'minions_deal_%_of_physical_damage_as_additional_chaos_damage': 10,
                'minion_critical_strike_chance_+%': 100, 'minion_critical_strike_multiplier_+': 40,
                'minion_attack_and_cast_speed_+%': 6}
        sc = hd.scaled(basic, mods, ctx)
        got_p = tuple(round(x) for x in sc['range']['physical'])
        got_c = tuple(round(x) for x in sc['range']['chaos'])
        self.assertEqual((got_p, got_c), ((296, 544), (30, 54)))
        avg = (sum(got_p) + sum(got_c)) / 2 * (1 + sc['crit'] * sc['critBonus'])
        self.assertAlmostEqual(avg, 526.68, places=2)                        # средний урон за удар
        self.assertEqual((round(sc['crit'], 4), round(sc['critBonus'], 4)), (0.1, 1.4))   # 5% × 2; 100 + 40
        self.assertEqual(round(1 / sc['time'], 2), 0.71)                     # атак в секунду
        self.assertAlmostEqual(avg * round(1 / sc['time'], 2), 373.94, places=2)   # урон в секунду окна

    def test_gas_arrow_rate(self):
        # poe2db «Gas Arrow»: Attack Speed 120% of base, Cooldown 6 s — 1,5 / 1,2 = 1,25 с, не чаще раза в 6 с
        srcs, _ = hd.hero_sources(DATA, {'g': {'skills': ['SummonSkeletalSnipersPlayer',
                                                          'CommandSkeletalSniperPlayer']}}, [{'gem': 'g', 'level': 16}])
        gas = [s for s in srcs if s['skill'] == 'GasShotSkeletonSniperMinion'][0]
        self.assertEqual(gas['mode'], 'command')
        self.assertAlmostEqual(gas['time'], 1.25)
        self.assertAlmostEqual(hd.rate_of(gas), 1 / 6.0)


class FightMonstersTest(unittest.TestCase):
    """Кто бьётся в бою — по монстрам зоны (zone_slots), и атаки нескольких монстров одним списком (combine). Сверка
    ведущей 2026-12-04: варианты одного босса для разных карт складывались как два босса подряд."""

    PLACED = {'StatueA', 'StatueB', 'Chief', 'Witch', 'Hag', 'Twin1', 'Twin2'}

    def slots(self, records, here, names=None):
        return hd.zone_slots(records, here, self.PLACED, (names or {}).get)

    def test_variant_of_the_zone(self):
        # вариант для другой карты (стоит только в другой зоне) — не этот бой
        self.assertEqual(self.slots([['StatueA', 'StatueB']], ['StatueB']), [['StatueB']])
        self.assertEqual(self.slots([['StatueA', 'StatueB']], ['StatueA', 'Other']), [['StatueA']])

    def test_forms_nowhere_are_fought(self):
        # фазы, которых нет ни в одной зоне (их ставит бой), — в бою подряд; так же — монстры записи, что не стоят нигде
        self.assertEqual(self.slots([['Chief', 'Fallen', 'Consumed']], ['Chief']), [['Chief'], ['Fallen'], ['Consumed']])
        self.assertEqual(self.slots([['Phase1', 'Phase2']], []), [['Phase1'], ['Phase2']])

    def test_pair_of_one_record_and_same_monster(self):
        # два монстра одной записи в зоне: разные имена — пара (подряд), одно имя — варианты (место одно, дольший)
        names = {'Witch': 'Isolde', 'Hag': 'Heldra', 'Twin1': 'Same', 'Twin2': 'Same'}
        self.assertEqual(self.slots([['Witch', 'Hag']], ['Hag', 'Witch'], names), [['Witch'], ['Hag']])
        self.assertEqual(self.slots([['Twin1', 'Twin2']], ['Twin1', 'Twin2'], names), [['Twin1', 'Twin2']])
        # пара разных записей одной зоны — подряд, у каждой свой монстр
        self.assertEqual(self.slots([['StatueA', 'StatueB'], ['Witch']], ['StatueA', 'Witch']), [['StatueA'], ['Witch']])

    def test_zone_of_other_boss(self):
        # в зоне нет ни одного монстра записи — зона не этого боя
        self.assertIsNone(self.slots([['StatueA', 'StatueB']], ['Witch']))
        self.assertIsNone(self.slots([[]], ['Witch']))

    def test_combine(self):
        def att(skill, fast, slow):
            return {'skill': skill, 'minion': None, 'mode': 'cast', 'fast': {'seconds': fast, 'uses': 1, 'left': []},
                    'slow': {'seconds': slow, 'uses': 1, 'left': []}}
        one = [att('a', 2.0, 3.0), att('b', 4.0, 4.0), att('c', 1.0, 9.0)]
        two = [att('a', 5.0, 6.0), att('b', 1.0, 8.0)]
        got = {a['skill']: (a['fast']['seconds'], a['slow']['seconds']) for a in hd.combine([one, two], 'sum')}
        # подряд — сумма; атаки «c» против второго монстра нет — не атака боя
        self.assertEqual(got, {'a': (7.0, 9.0), 'b': (5.0, 12.0)})
        got = hd.combine([one, two], 'max')
        self.assertEqual([(a['skill'], a['fast']['seconds'], a['slow']['seconds']) for a in got],
                         [('b', 4.0, 8.0), ('a', 5.0, 6.0)])
        # один список — он сам; исходные списки не меняются (они в памяти сервера)
        self.assertIs(hd.combine([one]), one)
        self.assertEqual((one[0]['fast']['seconds'], two[0]['fast']['seconds']), (2.0, 5.0))


if __name__ == '__main__':
    unittest.main()
