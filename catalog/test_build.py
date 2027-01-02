# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверка сборщика каталога на маленьких данных того же вида, что в выгрузках игры.
Запуск: python -m unittest catalog.test_build"""
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import fetch_icons  # noqa: E402


def mod(name, level, stats, on, gen='prefix', kind='IncreasedLife', domain='item', essence=False):
    return {'name': name, 'required_level': level, 'generation_type': gen, 'domain': domain, 'type': kind,
            'is_essence_only': essence, 'stats': [{'id': i, 'min': lo, 'max': hi} for i, lo, hi in stats],
            'spawn_weights': [{'tag': t, 'weight': w} for t, w in on]}


def text(ids, *variants):
    return {'ids': ids, 'English': [{'format': fmt, 'string': s} for fmt, s in variants]}


TEXTS = build.build_stat_texts([
    text(['base_maximum_life'], (['+#'], '{0} to maximum [Life]')),
    text(['local_armour'], (['+#'], '{0} to [Armour]')),
    text(['global_armour'], (['+#'], '{0} to [Armour]')),
    text(['min_fire', 'max_fire'], (['#', '#'], 'Adds {0} to {1} [Fire|Fire] Damage')),
    text(['speed'], (['#'], '{0}% increased Movement Speed'), (['#'], '{0}% reduced Movement Speed')),
])
MODS = {
    'Life1': mod('Hale', 1, [('base_maximum_life', 10, 19)], [('body_armour', 1), ('ring', 1), ('default', 0)]),
    'Life2': mod('Healthy', 6, [('base_maximum_life', 20, 29)], [('body_armour', 1), ('ring', 1), ('default', 0)]),
    'Life3': mod('Prime', 80, [('base_maximum_life', 200, 214)], [('body_armour', 1), ('default', 0)]),
    'Fire1': mod('Heated', 1, [('min_fire', 1, 2), ('max_fire', 3, 4)], [('crossbow', 1), ('default', 0)], kind='LocalFire'),
    'Hybrid1': mod('Oyster', 8, [('local_armour', 6, 13), ('base_maximum_life', 7, 10)], [('body_armour', 1)], kind='ArmourLife'),
    'ArmourBody': mod('Lacquered', 1, [('local_armour', 16, 27)], [('str_armour', 1), ('default', 0)], kind='Armour'),
    'ArmourBelt': mod('Lacquered', 1, [('global_armour', 12, 22)], [('belt', 1), ('default', 0)], kind='Armour'),
    'Essence': mod('Essences', 1, [('base_maximum_life', 30, 39)], [('ring', 1)], essence=True),
    'Monster': mod('x', 1, [('base_maximum_life', 1, 1)], [('default', 1)], domain='monster'),
    'Never': mod('y', 1, [('base_maximum_life', 1, 1)], [('default', 0)]),
    'Hidden': mod('z', 1, [('secret_stat', 1, 1)], [('ring', 1)], kind='Secret'),
}


class BuildTest(unittest.TestCase):
    def test_text_of_a_stat(self):
        self.assertEqual(build.shape('{0} to maximum [EnergyShield|Energy Shield]'.replace('{0}', '+#')),
                         '# to maximum Energy Shield')
        self.assertEqual(TEXTS['base_maximum_life'], ['# to maximum Life'])
        # одна строка текста — два свойства; у строки бывает и второе написание (уменьшение)
        self.assertEqual(TEXTS['min_fire max_fire'], ['Adds # to # Fire Damage'])
        self.assertEqual(TEXTS['speed'], ['#% increased Movement Speed', '#% reduced Movement Speed'])

    def test_families_and_their_lines(self):
        fams = build.build_mods(MODS, TEXTS)
        # не идут: аффиксы сущностей, чудовищ и те, что сами не выпадают нигде
        self.assertEqual(set(fams), {'Armour|prefix|global_armour', 'Armour|prefix|local_armour',
                                     'ArmourLife|prefix|local_armour base_maximum_life',
                                     'IncreasedLife|prefix|base_maximum_life', 'LocalFire|prefix|min_fire max_fire',
                                     'Secret|prefix|secret_stat'})
        life = fams['IncreasedLife|prefix|base_maximum_life']
        self.assertEqual([(m['id'], m['level'], m['vals']) for m in life['mods']],
                         [('Life1', 1, [[10, 19]]), ('Life2', 6, [[20, 29]]), ('Life3', 80, [[200, 214]])])
        # пара «от и до» — одна строка текста, гибрид — две, свойство без текста — строк нет
        self.assertEqual(life['lines'], ['base_maximum_life'])
        self.assertEqual(fams['LocalFire|prefix|min_fire max_fire']['lines'], ['min_fire max_fire'])
        self.assertEqual(fams['ArmourLife|prefix|local_armour base_maximum_life']['lines'],
                         ['local_armour', 'base_maximum_life'])
        self.assertIsNone(fams['Secret|prefix|secret_stat']['lines'])

    def test_tiers_depend_on_the_base(self):
        life = build.build_mods(MODS, TEXTS)['IncreasedLife|prefix|base_maximum_life']
        body = build.tiers(life, ['str_armour', 'body_armour', 'armour', 'default'])
        ring = build.tiers(life, ['ring', 'default'])
        # тир — как в игре: 1 — лучший из тех, что бывают на этой базе
        self.assertEqual([(m['id'], m['tier']) for m in body], [('Life1', 3), ('Life2', 2), ('Life3', 1)])
        self.assertEqual([(m['id'], m['tier']) for m in ring], [('Life1', 2), ('Life2', 1)])
        self.assertEqual(build.tiers(life, ['crossbow', 'default']), [])
        # решает первая метка аффикса, которая есть у базы
        m = {'on': [['no_life', 0], ['ring', 1], ['default', 0]]}
        self.assertTrue(build.fits(m, ['ring', 'default']))
        self.assertFalse(build.fits(m, ['ring', 'no_life', 'default']))

    def test_language_layer(self):
        items = '\n'.join(json.dumps(x, ensure_ascii=False) for x in (
            {'name': 'Полные латы', 'refName': 'Full Plate', 'namespace': 'ITEM'},
            {'name': 'Скелет-снайпер', 'refName': 'Skeletal Sniper', 'namespace': 'GEM'},
            {'name': 'Сфера', 'refName': 'Orb', 'namespace': 'CURRENCY'})) + '\n'
        stats = '\n'.join(json.dumps(x, ensure_ascii=False) for x in (
            {'ref': '# to Armour', 'matchers': [{'string': '# к броне'}], 'id': 'local_armour'},
            {'ref': 'Adds # to # Fire Damage', 'matchers': [{'string': 'Добавляет от # до # урона от огня'}]},
            {'ref': '#% increased Movement Speed', 'matchers': [{'string': '#% повышение скорости передвижения'},
                                                               {'string': '#% снижение скорости передвижения'}]}))
        ru = build.build_lang(items, stats, TEXTS)
        self.assertEqual(ru['bases'], {'Full Plate': 'Полные латы'})
        self.assertEqual(ru['gems'], {'Skeletal Sniper': 'Скелет-снайпер'})
        # один и тот же текст у двух свойств игры: перевод получают оба (броня доспеха и броня пояса)
        self.assertEqual((ru['stats']['local_armour'], ru['stats']['global_armour']), (['# к броне'], ['# к броне']))
        self.assertEqual(ru['stats']['min_fire max_fire'], ['Добавляет от # до # урона от огня'])
        self.assertEqual(len(ru['stats']['speed']), 2)
        self.assertNotIn('base_maximum_life', ru['stats'])       # перевода нет — строки нет

    def test_gems(self):
        gem = lambda name, kind, level, **more: dict({'base_item': {'display_name': name, 'release_state': 'released'},
                                                      'gem_type': kind, 'color': 'b', 'crafting_level': level}, **more)
        gems = build.build_gems({
            'Metadata/Items/Gems/SkillGemSkeletalSniper': gem(
                'Skeletal Sniper', 'active', 1, tags=['minion'], grants_skills=['SummonSkeletalSnipersPlayer'],
                requirement_weights={'dexterity': 0, 'intelligence': 100, 'strength': 0}),
            'Metadata/Items/Gem/SupportGemBidding': gem('Bidding I', 'support', 1,
                                                        icon_dds_file='Art/2DArt/SkillIcons/Support/4k/BiddingSupport.dds'),
            'Metadata/Items/Gems/SupportGemBidding': gem('Bidding (old)', 'support', 2),
            'Metadata/Items/Gems/Unreleased': {'base_item': {'display_name': 'x', 'release_state': 'unreleased'}},
            'Metadata/Items/Gems/Nameless': {'base_item': {}}})
        # id — последнее слово пути; одно слово у двух камней — второй назван путём целиком
        self.assertEqual(sorted(gems), ['Gems/SupportGemBidding', 'SkillGemSkeletalSniper', 'SupportGemBidding'])
        self.assertEqual(gems['SkillGemSkeletalSniper'], {
            'name': 'Skeletal Sniper', 'type': 'active', 'color': 'b', 'level': 1, 'req': {'int': 100},
            'tags': ['minion'], 'skills': ['SummonSkeletalSnipersPlayer']})
        self.assertEqual((gems['SupportGemBidding']['name'], gems['SupportGemBidding']['req']), ('Bidding I', {}))

    def test_gem_spirit(self):
        """Резерв духа камня по уровням — из данных умений (skills.json); камень восхождения помечен."""
        gem = lambda name, skills: {'base_item': {'display_name': name, 'release_state': 'released'},
                                    'gem_type': 'active', 'crafting_level': 1, 'grants_skills': skills}
        skills = {
            'SummonReaver': {'per_level': {'1': {'reservations': {'spirit': 90}}, '2': {'reservations': {'spirit': 65}},
                                           '4': {'reservations': {'spirit': 41}}}},
            'CommandReaver': {'per_level': {'1': {}}},
            'Spectre': {'static': {'reservations': {'spirit': 50}}},
            'Bomb': {'per_level': {'1': {}}, 'static': {}},
        }
        gems = build.build_gems({
            'Metadata/Items/Gems/SkillGemSkeletalReaver': gem('Skeletal Reaver', ['CommandReaver', 'SummonReaver']),
            'Metadata/Items/Gems/SkillGemSummonSpectre': gem('Spectre: {0}', ['Spectre']),
            'Metadata/Items/Gems/SkillGemFrostBomb': gem('Frost Bomb', ['Bomb']),
            'Metadata/Items/Gem/SkillGemAscendancySummonSandDjinn': gem('Kelari, the Tainted Sands', ['Djinn']),
        }, skills=skills)
        # пропущенный уровень — как предыдущий; без уровней — одно число на все; не резервирует — поля нет
        self.assertEqual(gems['SkillGemSkeletalReaver']['spirit'], [90, 65, 65, 41])
        self.assertEqual(gems['SkillGemSummonSpectre']['spirit'], [50])
        self.assertNotIn('spirit', gems['SkillGemFrostBomb'])
        self.assertEqual((gems['SkillGemAscendancySummonSandDjinn'].get('ascendancy'), gems['SkillGemFrostBomb'].get('ascendancy')),
                         (True, None))
        # правило гнёзд — своя таблица с источником: уровень героя у умения восхождения, сфера у камня умения, уровень
        # самого умения у умения от предмета (таблица игры GrantedSkillSocketNumbers, 2026-12-15)
        game = json.loads((Path(build.__file__).resolve().parent / 'extra' / 'game.json').read_text(encoding='utf-8'))
        self.assertEqual(game['gemSockets'], {'level': {'3': 36, '4': 64, '5': 90}, 'skill': {'3': 10, '4': 15, '5': 20},
                                              'orbs': {'3': "Lesser Jeweller's Orb", '4': "Greater Jeweller's Orb",
                                                       '5': "Perfect Jeweller's Orb"}})
        self.assertIn('Uncut_Skill_Gem', game['gemSocketsSource'])
        self.assertIn('GrantedSkillSocketNumbers', game['gemSocketsSource'])

    def test_gem_spends(self):
        """Камень тратит рунический барьер, когда у любого его умения цена в барьере (costs) или свойство, что её добавляет: доля
        максимума, доля цены умения. Урон «в размере #% от цены в барьере» цены не добавляет."""
        gem = lambda name, *skills: {'base_item': {'display_name': name}, 'gem_type': 'active', 'crafting_level': 1,        # noqa: E731
                                     'grants_skills': list(skills)}
        stat = lambda *ids: {'stat_sets': [{'static': {'stats': [{'id': i, 'type': 'constant', 'value': 20} for i in ids]}}]}        # noqa: E731
        skills = {'Nova': {'costs': ['Mana']}, 'Fall': {'costs': ['Ward']}, 'Channel': {'costs': ['Mana', 'WardPerMinute']},
                  'Share': stat('base_ward_cost_+_%_of_maximum_ward'), 'Part': stat('base_skill_ward_cost_as_%_of_life_and_mana_cost'),
                  'Hurt': stat('added_physical_damage_%_ward_cost')}
        gems = build.build_gems({'G/' + k: gem(k, *names) for k, names in {
            'Nova': ['Nova'], 'Fall': ['Fall'], 'Second': ['Nova', 'Fall'], 'Channel': ['Channel'], 'Share': ['Share'], 'Part': ['Part'],
            'Hurt': ['Hurt']}.items()}, skills=skills)
        self.assertEqual({k: g.get('spends') for k, g in gems.items()}, {
            'Nova': None, 'Fall': ['ward'], 'Second': ['ward'], 'Channel': ['ward'], 'Share': ['ward'], 'Part': ['ward'], 'Hurt': None})

    def test_gem_life(self):
        """Камень поддержки, с которым умение удерживает здоровье вместо духа, — по свойству игры у любого его умения; другие свойства и
        ноль — не он."""
        gem = lambda *skills: {'base_item': {'display_name': 'x'}, 'gem_type': 'support', 'crafting_level': 1, 'grants_skills': list(skills)}     # noqa: E731
        stat = lambda i, v: {'stat_sets': [{}, {'static': {'stats': [{'id': 'other', 'type': 'constant', 'value': 7}, {'id': i, 'type': 'constant', 'value': v}]}}]}      # noqa: E731
        skills = {'Blood': stat(build.LIFE_FOR_SPIRIT, 66), 'Zero': stat(build.LIFE_FOR_SPIRIT, 0), 'Plain': stat('base_spirit', 30)}
        gems = build.build_gems({'G/' + k: gem(*names) for k, names in {
            'Blood': ['Blood'], 'Second': ['Plain', 'Blood'], 'Zero': ['Zero'], 'Plain': ['Plain'], 'None': []}.items()}, skills=skills)
        self.assertEqual({k: g.get('lifeForSpirit') for k, g in gems.items()}, {'Blood': 66, 'Second': 66, 'Zero': None, 'Plain': None, 'None': None})

    def test_gem_reserve_mult(self):
        """Камень поддержки, с которым умение удерживает духа больше: число — у первого из умений камня, где оно есть; у камня умения и
        без числа поля нет."""
        gem = lambda kind, *skills: {'base_item': {'display_name': 'x'}, 'gem_type': kind, 'crafting_level': 1, 'grants_skills': list(skills)}     # noqa: E731
        gems = build.build_gems({'G/Strong': gem('support', 'Plain', 'Strong', 'Other'), 'G/Plain': gem('support', 'Plain'), 'G/None': gem('support'),
                                 'G/Skill': gem('active', 'Strong')}, skills={'Plain': {}, 'Strong': {'reserve_mult': 140}, 'Other': {'reserve_mult': 90}})
        self.assertEqual({k: g.get('reserveMult') for k, g in gems.items()}, {'Strong': 140, 'Plain': None, 'None': None, 'Skill': None})

    def test_a_skill_of_an_ascendancy_node_is_marked_by_the_game_table(self):
        """Отметку восхождения ставит таблица игры — узлы, которые дают умение (ascendancy_nodes), а не имя камня: «Exsanguinate» зовётся
        SkillGemExsanguinate. Камень, который огранивают, ею не становится, дай его узел хоть сам; имя SkillGemAscendancy… —
        по-прежнему отметка: выгрузка repoe-fork узлов не называет."""
        gem = lambda name, level, **kw: dict({'base_item': {'display_name': name}, 'gem_type': 'active', 'crafting_level': level}, **kw)  # noqa: E731
        gems = build.build_gems({
            'Metadata/Items/Gems/SkillGemExsanguinate': gem('Exsanguinate', 0, ascendancy_nodes=['AscendancyWitch2Notable4']),
            'Metadata/Items/Gem/SkillGemAscendancyMeteoricSlam': gem('Meteoric Slam', 0),
            'Metadata/Items/Gems/SkillGemFrostBomb': gem('Frost Bomb', 1, ascendancy_nodes=['AscendancyWitch2Notable9']),
            'Metadata/Items/Gems/SkillGemRattle': gem('Rattle', 0)})
        self.assertEqual({k: g.get('ascendancy') for k, g in gems.items()}, {
            'SkillGemExsanguinate': True, 'SkillGemAscendancyMeteoricSlam': True, 'SkillGemFrostBomb': None, 'SkillGemRattle': None})

    def test_gem_reserve(self):
        """Как камень занимает дух (reserve): метки умения, бесплатные приспешники и сколько их по умолчанию; умение дух
        занимает, а числа нет (джинн), — unknown; камень-заготовка призрака — тоже unknown (цену задаёт связанный монстр),
        его spirit остаётся как в данных. Камень поддержки и умение без резерва — без reserve."""
        gem = lambda name, skills, kind='active': {'base_item': {'display_name': name, 'release_state': 'released'},  # noqa: E731
                                                   'gem_type': kind, 'crafting_level': 1, 'grants_skills': skills}
        stats = lambda **kv: [{'static': {'stats': [{'id': k, 'type': 'constant', 'value': v} for k, v in kv.items()]}}]  # noqa: E731
        minion = ['Minion', 'HasReservation', 'Persistent', 'MultipleReservation']
        skills = {
            'SummonWarriors': {'active_skill': {'types': minion}, 'per_level': {'1': {'reservations': {'spirit': 60}}},
                               'stat_sets': stats(first_X_minions_have_0_base_spirit_reservation=2, skill_desired_initial_amount=2)},
            'Djinn': {'active_skill': {'types': ['Minion', 'HasReservation', 'Persistent']},
                      'stat_sets': stats(skill_desired_amount_override=1)},
            'Spectre': {'active_skill': {'types': minion}, 'static': {'reservations': {'spirit': 50}}},
            'Bomb': {'active_skill': {'types': ['Spell', 'Area']}, 'per_level': {'1': {}}},
            'Clarity': {'static': {'reservations': {'spirit': 10}}},
        }
        gems = build.build_gems({
            'Metadata/Items/Gems/SkillGemSkeletalWarriorWeaponSkill': gem('Skeletal Warrior', ['SummonWarriors']),
            'Metadata/Items/Gem/SkillGemAscendancySummonSandDjinn': gem('Kelari, the Tainted Sands', ['Djinn']),
            'Metadata/Items/Gems/SkillGemSummonSpectre': gem('Spectre: {0}', ['Spectre']),
            'Metadata/Items/Gems/SkillGemFrostBomb': gem('Frost Bomb', ['Bomb']),
            'Metadata/Items/Gems/SupportGemClarity': gem('Clarity I', ['Clarity'], 'support'),
        }, skills=skills)
        self.assertEqual(gems['SkillGemSkeletalWarriorWeaponSkill']['reserve'], {'types': minion, 'free': 2, 'count': 2})
        self.assertEqual(gems['SkillGemAscendancySummonSandDjinn']['reserve'],
                         {'types': ['Minion', 'HasReservation', 'Persistent'], 'count': 1, 'unknown': True})
        self.assertEqual((gems['SkillGemSummonSpectre']['reserve'], gems['SkillGemSummonSpectre']['spirit']),
                         ({'types': minion, 'unknown': True}, [50]))
        self.assertNotIn('reserve', gems['SkillGemFrostBomb'])
        self.assertEqual((gems['SupportGemClarity'].get('reserve'), gems['SupportGemClarity']['spirit']), (None, [10]))
        # предел статов — в таблице статов (дух — по умениям, атрибуты — по требованиям); правило резерва — с источником
        extra = Path(build.__file__).resolve().parent / 'extra'
        table = json.loads((extra / 'stats.json').read_text(encoding='utf-8'))['stats']
        self.assertEqual({k: v['limit'] for k, v in table.items() if v.get('limit')},
                         {'spirit': 'reserve', 'str': 'require', 'dex': 'require', 'int': 'require'})
        game = json.loads((extra / 'game.json').read_text(encoding='utf-8'))
        self.assertEqual(game['reservation']['efficiency']['reservation_efficiency_+%_of_minion_skills'], ['Minion'])
        self.assertIn('poe2wiki.net/wiki/Reservation', game['reservationSource'])

    def test_meta_sockets(self):
        """Мета-умение (метка meta): в его гнёзда игра пускает камни умений, которые поддерживает его часть-поддержка
        (support_gem: выражение меток в обратной польской записи — AND, OR, NOT). «Богохульство» занимает дух за каждое
        проклятие в гнёздах (blasphemy_base_spirit_reservation_per_socketed_curse) — не unknown."""
        self.assertTrue(build.type_match(['Spell', 'Triggerable', 'AND'], {'Spell', 'Triggerable', 'Area'}))
        self.assertFalse(build.type_match(['Spell', 'Triggerable', 'AND'], {'Spell'}))
        self.assertTrue(build.type_match(['AppliesCurse', 'Mark', 'OR'], {'Mark'}))
        # что осталось на стеке — через «или»; NOT — над верхним
        self.assertTrue(build.type_match(['Meta', 'UsedByProxy', 'Persistent', 'NOT', 'AND'], {'UsedByProxy'}))
        self.assertFalse(build.type_match(['Meta', 'UsedByProxy', 'Persistent', 'NOT', 'AND'], {'UsedByProxy', 'Persistent'}))
        self.assertFalse(build.type_match(['AND'], {'Spell'}))           # не по форме — не подходит
        gem = lambda name, skills, kind='active', level=7, tags=(): {  # noqa: E731
            'base_item': {'display_name': name, 'release_state': 'released'}, 'gem_type': kind, 'crafting_level': level,
            'grants_skills': skills, 'tags': list(tags)}
        curse = ['Spell', 'Area', 'Duration', 'Triggerable', 'AppliesCurse']
        skills = {
            'BlasphemyPlayer': {'active_skill': {'types': ['Buff', 'HasReservation', 'Aura', 'Persistent', 'Meta']},
                                'stat_sets': [{'static': {'stats': [{'id': 'blasphemy_base_spirit_reservation_per_socketed_curse',
                                                                     'type': 'constant', 'value': 60}]}}]},
            'SupportBlasphemyPlayer': {'support_gem': {'allowed_types': ['AppliesCurse'], 'excluded_types': ['InbuiltTrigger']}},
            'TemporalChainsPlayer': {'active_skill': {'types': curse}},
            'EnfeeblePlayer': {'active_skill': {'types': curse}},
            'HiddenCursePlayer': {'active_skill': {'types': curse + ['InbuiltTrigger']}},
            'FireballPlayer': {'active_skill': {'types': ['Spell', 'Projectile', 'Triggerable']}},
            'CastOnCritPlayer': {'active_skill': {'types': ['Buff', 'HasReservation', 'Meta', 'Persistent']}},
            'SupportCastOnCritPlayer': {'support_gem': {'allowed_types': ['Spell', 'Triggerable', 'AND'],
                                                        'excluded_types': ['InbuiltTrigger']}},
            'SupportBigPlayer': {'support_gem': {'allowed_types': ['Spell'], 'excluded_types': None}},
        }
        gems = build.build_gems({
            'Metadata/Items/Gems/SkillGemBlasphemy': gem('Blasphemy', ['BlasphemyPlayer', 'SupportBlasphemyPlayer'], 'spirit', 8,
                                                         ['aura', 'meta']),
            'Metadata/Items/Gems/SkillGemCastOnCritical': gem('Cast on Critical', ['CastOnCritPlayer', 'SupportCastOnCritPlayer'],
                                                              'spirit', 14, ['meta']),
            'Metadata/Items/Gems/SkillGemTemporalChains': gem('Temporal Chains', ['TemporalChainsPlayer']),
            'Metadata/Items/Gems/SkillGemEnfeeble': gem('Enfeeble', ['EnfeeblePlayer'], level=3),
            'Metadata/Items/Gems/SkillGemHiddenCurse': gem('Hidden Curse', ['HiddenCursePlayer']),
            'Metadata/Items/Gems/SkillGemItemCurse': gem('Item Curse', ['EnfeeblePlayer'], level=0),
            'Metadata/Items/Gems/SkillGemFireball': gem('Fireball', ['FireballPlayer'], level=1),
            'Metadata/Items/Gems/SupportGemBig': gem('Big Support', ['SupportBigPlayer'], 'support', 1),
        }, skills=skills)
        # по уровню огранки, потом по имени; не огранить (уровень 0), исключённое и сами мета-умения — нет
        self.assertEqual(gems['SkillGemBlasphemy']['accepts'], ['SkillGemEnfeeble', 'SkillGemTemporalChains'])
        self.assertEqual(gems['SkillGemCastOnCritical']['accepts'], ['SkillGemFireball', 'SkillGemEnfeeble', 'SkillGemTemporalChains'])
        self.assertEqual(gems['SkillGemBlasphemy']['reserve'],
                         {'types': ['Buff', 'HasReservation', 'Aura', 'Persistent', 'Meta'], 'perCurse': 60})
        for key in ('SkillGemTemporalChains', 'SkillGemFireball', 'SupportGemBig'):
            self.assertNotIn('accepts', gems[key])
        # меток поддержки в источниках нет (старая выгрузка) — мета-умение без accepts
        bare = {k: {kk: vv for kk, vv in v.items() if kk != 'support_gem'} for k, v in skills.items()}
        self.assertNotIn('accepts', build.build_gems({'Metadata/Items/Gems/SkillGemBlasphemy': gem(
            'Blasphemy', ['BlasphemyPlayer', 'SupportBlasphemyPlayer'], 'spirit', 8, ['meta'])}, skills=bare)['SkillGemBlasphemy'])

    def test_enemy_cap(self):
        """Предел уровня врагов по уровням камня (skills.json: level_caps): у камня — enemyCap {kind, levels}; 0 и 100 и
        выше — предела нет; у поддержки — нет."""
        gem = lambda name, skills, kind='active': {'base_item': {'display_name': name, 'release_state': 'released'},  # noqa: E731
                                                   'gem_type': kind, 'crafting_level': 1, 'grants_skills': skills}
        skills = {'Curse': {'active_skill': {'types': ['Spell', 'AppliesCurse']},
                            'level_caps': {'skill_curses_cannot_apply_to_targets_above_level': {'1': 20, '2': 23, '3': 0}}},
                  'Bomb': {'active_skill': {'types': ['Spell']},
                           'level_caps': {'frost_bomb_exposure_does_not_apply_to_enemies_of_level_higher_than_X': {'1': 20, '2': 100}}},
                  'Plain': {'active_skill': {'types': ['Spell']}}}
        gems = build.build_gems({'Metadata/Items/Gems/SkillGemCurse': gem('Curse', ['Curse']),
                                 'Metadata/Items/Gems/SkillGemBomb': gem('Bomb', ['Bomb']),
                                 'Metadata/Items/Gems/SkillGemPlain': gem('Plain', ['Plain'])}, skills=skills)
        self.assertEqual(gems['SkillGemCurse']['enemyCap'], {'kind': 'curse', 'levels': [20, 23, 0]})
        self.assertEqual(gems['SkillGemBomb']['enemyCap'], {'kind': 'exposure', 'levels': [20, 0]})
        self.assertNotIn('enemyCap', gems['SkillGemPlain'])

    def test_unique_grants(self):
        """Умения уникальных предметов — выжимка карточек poe2db (catalog/unique_grants.py): строки «Grants Skill: [Level N]
        …» английских карточек; сборщик дописывает их к уникальным каталога, а уникальный, которого poe2db зовёт иначе,
        находит по рисунку; пустую базу берёт из карточки."""
        import tempfile
        import unique_grants
        card = {'name': 'Grasp of Undeath', 'base': 'Galvanic Wand', 'art': 'Art/X/Rod',
                'implicit': [['Grants Skill: Mana Drain', 'Mana_Drain'], ['Grants Skill: Level 7 Raise Husk', 'Raise_Husk']],
                'lines': ['+10 to maximum Mana']}
        other = {'name': 'Vow of Noama', 'base': 'Some Ring', 'art': 'Art/X/Vow', 'implicit': [],
                 'lines': ['Grants Skill: Level 8 Dancing Mirages']}
        self.assertEqual(unique_grants.grants_of(card), [{'skill': 'Mana Drain', 'level': None}, {'skill': 'Raise Husk', 'level': 7}])
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'poe2db.json'
            src.write_text(json.dumps({'read': '2026-12-13', 'address': 'x', 'langs': {'en': [card, other, {'name': 'Plain', 'lines': []}]}}),
                           encoding='utf-8')
            dig = unique_grants.digest(src)
        self.assertEqual(sorted(dig['grants']), ['Grasp of Undeath', 'Vow of Noama'])
        uniques = {'Grasp of Undeath': {'class': 'Wand', 'art': 'Art/X/Rod', 'bases': []},
                   'Vow of Naoma': {'class': 'Ring', 'art': 'Art/X/Vow', 'bases': ['Gold Ring']}}
        self.assertEqual(build.add_unique_grants(uniques, dig), [])
        self.assertEqual(uniques['Grasp of Undeath']['bases'], ['Galvanic Wand'])          # не знали — из карточки
        self.assertEqual(uniques['Vow of Naoma']['bases'], ['Gold Ring'])                  # знали — свои
        self.assertEqual(uniques['Vow of Naoma']['grants'], [{'skill': 'Dancing Mirages', 'level': 8}])
        self.assertEqual(build.add_unique_grants({}, dig), ['Grasp of Undeath', 'Vow of Noama'])

    def test_a_skill_of_a_pair(self):
        """Умение без уровня на карточке — умение самой базы, а «Parry» меч даёт только вместе с другим мечом (weapon_pairs камня: таблица игры
        CharacterMeleeSkills). Одному мечу его не записываем; баклеру, что даёт его с чем угодно, и умению с уровнем — да."""
        gem = lambda name, *pairs: dict({'base_item': {'display_name': name}}, **({'weapon_pairs': [list(p) for p in pairs]} if pairs else {}))   # noqa: E731
        gems = {'P1': gem('Parry', ('Any', 'Buckler')), 'P2': gem('Parry', ('One Hand Sword', 'One Hand Sword'), ('Two Hand Sword', 'One Hand Sword')),
                'C': gem('Claw Stab', ('Claw', 'Any'), ('Unarmed', 'Claw')), 'F': gem('Fireball')}
        bases = {n: {'name': n, 'class': c} for n, c in (('Shortsword', 'One Hand Sword'), ('Iron Buckler', 'Buckler'), ('Fang', 'Claw'), ('Staff', 'Staff'))}
        self.assertEqual(build.pair_skills(gems, bases), {'One Hand Sword': {'Parry'}, 'Buckler': set(), 'Claw': set(), 'Staff': set()})
        parry, level = {'skill': 'Parry', 'level': None}, {'skill': 'Siege', 'level': 8}
        given = {'Red': [parry], 'Elys': [parry, level], 'Own': [{'skill': 'Parry', 'level': 3}], 'Wheel': [parry], 'Stab': [{'skill': 'Claw Stab', 'level': None}]}
        dig = {'grants': given, 'cards': {}}
        made = lambda: {n: {'class': 'X', 'bases': [b]} for n, b in (('Red', 'Shortsword'), ('Elys', 'Shortsword'), ('Own', 'Shortsword'),      # noqa: E731
                                                                     ('Wheel', 'Iron Buckler'), ('Stab', 'Fang'))}
        uniques = made()
        self.assertEqual(build.add_unique_grants(uniques, dig, bases, gems), [])
        self.assertEqual({n: u.get('grants') for n, u in uniques.items()}, dict(given, Red=None, Elys=[level]))
        uniques = made()                    # таблицы у источника нет — как на карточке
        self.assertEqual((build.add_unique_grants(uniques, dig, bases, {'F': gem('Fireball')}), {n: u['grants'] for n, u in uniques.items()}), ([], given))

    def test_unique_requirements(self):
        """Требования, которые предмет меняет себе сам, — числа его карточки: прибавка, процент, «не требует вовсе». Строка о требованиях чужих
        вещей и камней — не они."""
        import unique_grants
        card = lambda *lines, own=(): {'name': 'X', 'implicit': [[x, ''] for x in own], 'lines': list(lines)}         # noqa: E731
        every = lambda lo, hi: {a: [lo, hi] for a in ('str', 'dex', 'int')}                                          # noqa: E731
        self.assertEqual([unique_grants.needs_of(x) for x in (
            card('+100 Strength Requirement', '+200 Intelligence Requirement', '+10 to maximum Mana'), card('-15 Strength Requirement', '+(40—50) Dexterity Requirement'),
            card('(20—30)% increased Attribute Requirements'), card('25% reduced Attribute Requirements'), card('50% increased Strength Requirement'),
            card(own=['Has no Attribute Requirements']),
            card('Equipment and Skill Gems have 25% increased Attribute Requirements', 'Skill Gems have no Attribute Requirements'))],
            [{'add': {'str': [100, 100], 'int': [200, 200]}}, {'add': {'str': [-15, -15], 'dex': [40, 50]}}, {'inc': every(20, 30)}, {'inc': every(-25, -25)},
             {'inc': {'str': [50, 50]}}, {'none': True}, None])
        uniques = {'Hammer': {'class': 'Mace', 'art': 'A'}, 'Helm': {'class': 'Helmet', 'art': 'B'}, 'Plain': {'class': 'Belt'}}
        dig = {'needs': {'Hammer': {'add': {'int': [200, 200]}}, 'Hlem': {'none': True}, 'Gone': {'none': True}}, 'cards': {'Hlem': {'art': 'B'}}}
        self.assertEqual(build.add_unique_needs(uniques, dig), ['Gone'])
        self.assertEqual({n: u.get('needs') for n, u in uniques.items()}, {'Hammer': {'add': {'int': [200, 200]}}, 'Helm': {'none': True}, 'Plain': None})

    def test_unique_boosts(self):
        """Чьи бонусы усиливает предмет: строка карточки — свойство игры из раздела bonuses таблицы статов, по описанию самой игры."""
        import gzip
        import unique_grants
        bow = {'name': 'Widow', 'lines': ['(150—250)% increased bonuses gained from Equipped Quiver', '10% increased Attack Speed']}
        belt = {'name': 'Mind', 'lines': ['20% reduced bonuses gained from left Equipped Ring', '5% increased bonuses gained from Equipped Hat']}
        self.assertEqual([unique_grants.boosts_of(x) for x in (bow, belt, {'name': 'Plain'})],
                         [[['{0}% increased bonuses gained from Equipped Quiver', 150, 250]],
                          [['{0}% increased bonuses gained from left Equipped Ring', -20, -20], ['{0}% increased bonuses gained from Equipped Hat', 5, 5]], []])
        dig = {'boosts': {x['name']: unique_grants.boosts_of(x) for x in (bow, belt)}, 'cards': {}}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'dat').mkdir()
            csd = ''.join('description\r\n\t1 %s\r\n\t2\r\n\t\t1|# "{0}%% [Increased|increased] bonuses gained from %s"\r\n'
                          '\t\t#|-1 "{0}%% reduced bonuses gained from %s" negate 1\r\n' % (sid, of, of)
                          for sid, of in (('quiver_effect', 'Equipped [Quiver]'), ('left_ring', 'left Equipped Ring')))
            (Path(tmp) / 'dat' / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(csd.encode('utf-16')))
            uniques = {'Widow': {'class': 'Bow'}, 'Mind': {'class': 'Belt'}}
            lost = build.add_unique_boosts(uniques, dig, {'quiver_effect': {}, 'left_ring': {}}, tmp)
        self.assertEqual({n: u.get('boosts') for n, u in uniques.items()}, {'Widow': [['quiver_effect', 150, 250]], 'Mind': [['left_ring', -20, -20]]})
        self.assertEqual(lost, ['Mind («{0}% increased bonuses gained from Equipped Hat»)'])

    def test_uniques_the_game_list_misses(self):
        """Уникальное снаряжение, которого игра не внесла в список вкладки тайника («Goldshaper» 1.0.1), — по карточке poe2db и
        таблице названий игры: вид — как у других уникальных на базах того же класса, названия — на всех языках. Плитка (база не
        снаряжение каталога), карточка без названия у игры и та, чей рисунок уже есть под другим именем, не берутся."""
        uniques = {'Trephina': {'class': 'Mace', 'art': 'Art/X/Trephina', 'bases': ['Forge Maul'], 'icon': 'uniq-trephina'},
                   'Vow of Naoma': {'class': 'Ring', 'art': 'Art/X/Vow', 'bases': ['Gold Ring'], 'icon': 'uniq-vow'}}
        bases = {'M1': {'name': 'Forge Maul', 'class': 'Two Hand Mace'}, 'M2': {'name': 'Construct Hammer', 'class': 'Two Hand Mace'},
                 'R1': {'name': 'Gold Ring', 'class': 'Ring'}, 'S1': {'name': 'Broadsword', 'class': 'One Hand Sword'}}
        card = lambda base, art: {'base': base, 'art': art}                                 # noqa: E731
        cards = {'Goldshaper': card('Construct Hammer', 'Art/Y/Goldshaper'), 'Clear Skies': card('Delirium Tablet', 'Art/Y/Tablet'),
                 'Vow of Noama': card('Gold Ring', 'Art/X/Vow'), 'Nameless': card('Construct Hammer', 'Art/Y/Nameless'),
                 'Lone Sword': card('Broadsword', 'Art/Y/Lone'), 'Trephina': card('Forge Maul', 'Art/X/Trephina')}
        words = {'columns': {'Text': ['Goldshaper', 'Clear Skies', 'Lone Sword'],
                             'Text2': {'en': ['Goldshaper', 'Clear Skies', 'Lone Sword'], 'ru': ['Златоформа', 'Ясное небо', 'Меч'],
                                       'th': ['Goldshaper', None, None]}}}
        langs = {'ru': {'Трепан': 'Trephina'}}
        self.assertEqual(build.add_card_uniques(uniques, langs, {'cards': cards}, bases, words), ['Goldshaper'])
        self.assertEqual(uniques['Goldshaper'], {'class': 'Mace', 'art': 'Art/Y/Goldshaper', 'bases': ['Construct Hammer'],
                                                 'icon': 'uniq-goldshaper'})
        self.assertEqual(langs['ru'], {'Трепан': 'Trephina', 'Златоформа': 'Goldshaper'})
        self.assertFalse(langs.get('th'))                              # название как английское — слою нечего добавить
        self.assertEqual(sorted(uniques), ['Goldshaper', 'Trephina', 'Vow of Naoma'])
        self.assertEqual(build.add_card_uniques(uniques, langs, {'cards': cards}, bases, words), [])
        self.assertEqual(build.add_card_uniques({}, {}, None, {}, None), [])

    def test_the_base_the_game_names(self):
        """База, которую у уникального называет сама игра (base источника — путь записи), — главная: её название первое, base — запись
        каталога; прочие базы источника стоят после неё. Не назвала — базы как были; базы нет в каталоге — замечание."""
        bases = {'Armours/M1': {'name': 'Maji Platemail'}, 'Armours/E1': {'name': 'Explorer Armour'}, 'Armours/A1': {'name': 'Ascetic Garb'},
                 'Armours/A2': {'name': 'Ascetic Garb'}}
        uniques = {'Pragmatism': {'bases': ['Runemastered Explorer Armour', 'Maji Platemail', 'Explorer Armour'], 'base': 'Metadata/Items/Armours/M1'},
                   'Sorrowshroud': {'bases': ['Ascetic Garb'], 'base': 'Metadata/Items/Armours/A2'},
                   'New': {'bases': [], 'base': 'Metadata/Items/Armours/E1'}, 'Ring': {'bases': ['Iron Ring']},
                   'Lost': {'bases': ['Explorer Armour'], 'base': 'Metadata/Items/Armours/Zz'}}
        notes = build.add_game_bases(uniques, bases)
        self.assertEqual(uniques, {
            'Pragmatism': {'bases': ['Maji Platemail', 'Runemastered Explorer Armour', 'Explorer Armour'], 'base': 'Armours/M1'},
            'Sorrowshroud': {'bases': ['Ascetic Garb'], 'base': 'Armours/A2'}, 'New': {'bases': ['Explorer Armour'], 'base': 'Armours/E1'},
            'Ring': {'bases': ['Iron Ring']}, 'Lost': {'bases': ['Explorer Armour']}})
        self.assertEqual(notes, ['«Lost»: игра называет базу Metadata/Items/Armours/Zz — в каталоге её нет',
                                 '«Pragmatism»: по таблице игры база — «Maji Platemail», источник первой ставил «Runemastered Explorer Armour»'])

    def test_bases_nobody_names(self):
        """Базы уникальных, которых не назвал ни один источник сборки, — из ручной таблицы (catalog/extra/uniques.json): только
        в пустое место, только с источником (src) и только база каталога; что не взято — замечанием. Уникальный без базы, о
        котором таблица молчит, — тоже: новая версия игры принесла такой."""
        bases = {'S1': {'name': 'Temporal Blade'}, 'W1': {'name': 'Bone Wand'}, 'W2': {'name': 'Galvanic Wand'}}
        uniques = {n: {'class': 'X', 'bases': list(have)} for n, have in (
            ('Requiem', ()), ('Named', ('Galvanic Wand',)), ('No Source', ()), ('Odd Base', ()), ('Heirloom', ()), ('Silent', ()),
            ('Came Back', ('Bone Wand',)))}
        hand = {'bases': {'Requiem': {'base': 'Temporal Blade', 'src': 'таблицы игры'},
                          'Named': {'base': 'Bone Wand', 'src': 'вики'}, 'No Source': {'base': 'Bone Wand'},
                          'Odd Base': {'base': 'Bone Wnad', 'src': 'вики'}, 'Gone': {'base': 'Bone Wand', 'src': 'вики'}},
                'none': {'Heirloom': 'в игре его нет', 'Came Back': 'в игре его нет'}}
        given, notes = build.add_known_bases(uniques, hand, bases)
        self.assertEqual(given, ['Requiem'])
        self.assertEqual({n: u['bases'] for n, u in uniques.items()}, {
            'Requiem': ['Temporal Blade'], 'Named': ['Galvanic Wand'], 'No Source': [], 'Odd Base': [], 'Heirloom': [], 'Silent': [],
            'Came Back': ['Bone Wand']})
        self.assertEqual(notes, [
            '«Gone»: такого уникального в каталоге нет — запись не нужна',
            '«Named»: базу уже называет источник (Galvanic Wand), в таблице — Bone Wand: запись пора убрать',
            '«No Source»: база «Bone Wand» не взята — нет источника (src)',
            '«Odd Base»: база «Bone Wnad» не взята — такой базы в каталоге нет',
            '«Came Back»: база нашлась (Bone Wand) — из none его пора убрать',
            '«No Source»: базу не называет ни один источник — найти её или записать в none',
            '«Odd Base»: базу не называет ни один источник — найти её или записать в none',
            '«Silent»: базу не называет ни один источник — найти её или записать в none'])
        # таблицы нет — базы как у источников, а каждый без базы назван
        self.assertEqual(build.add_known_bases({'A': {'bases': []}, 'B': {'bases': ['Bone Wand']}}, None, bases),
                         ([], ['«A»: базу не называет ни один источник — найти её или записать в none']))

    def test_the_table_of_unique_bases(self):
        """Ручная таблица баз уникальных: у каждой записи база и источник, у каждого «базы нет» — что известно; один уникальный
        не стоит и там и там."""
        hand = json.loads((Path(build.__file__).resolve().parent / 'extra' / 'uniques.json').read_text(encoding='utf-8'))
        self.assertTrue(hand['about'] and hand['date'] and hand['game'])
        self.assertEqual([n for n, row in hand['bases'].items() if not (row.get('base') and row.get('src'))], [])
        self.assertEqual([n for n, why in hand['none'].items() if not why], [])
        self.assertFalse(set(hand['bases']) & set(hand['none']))

    def test_unique_cells(self):
        """Ячейки оберегов уникальных (флаконы и обереги, задание 2, дополнение 1) — числа английских карточек poe2db:
        неявное свойство пояса «Has (1—3) Charm Slots», свои ячейки «Has +2 Charm Slots», ячейки героя «+(1—3) Charm
        Slots»; верх — сумма верхних чисел. Сборщик кладёт их уникальным (charmSlots) тем же правилом поиска, что умения."""
        import tempfile
        import unique_grants
        belt = {'name': 'Bijouborne', 'art': 'Art/X/Bijou', 'implicit': [['Has (1—3) Charm Slots', '']],
                'lines': ['(10—50)% reduced Charm Effect Duration', 'Has +2 Charm Slots']}
        body = {'name': 'Pragmatism', 'art': 'Art/X/Prag', 'implicit': [], 'lines': ['+(1—3) Charm Slots', 'Charms cannot be Used']}
        self.assertEqual(unique_grants.cells_of(belt), {'implicit': [1, 3], 'local': [2, 2], 'top': 5})
        self.assertEqual(unique_grants.cells_of(body), {'global': [1, 3], 'top': 3})
        self.assertIsNone(unique_grants.cells_of({'name': 'Plain', 'lines': ['+10 to maximum Mana']}))
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'poe2db.json'
            src.write_text(json.dumps({'read': '2026-12-16', 'address': 'x', 'langs': {'en': [belt, body]}}), encoding='utf-8')
            dig = unique_grants.digest(src)
        self.assertEqual(sorted(dig['cells']), ['Bijouborne', 'Pragmatism'])
        uniques = {'Bijouborne': {'class': 'Belt', 'art': 'Art/X/Bijou'}, 'Pragmatism': {'class': 'Body Armour', 'art': 'Art/X/Prag'}}
        self.assertEqual(build.add_unique_cells(uniques, dig), [])
        self.assertEqual((uniques['Bijouborne']['charmSlots']['top'], uniques['Pragmatism']['charmSlots']['global']), (5, [1, 3]))
        self.assertEqual(build.add_unique_cells({}, dig), ['Bijouborne', 'Pragmatism'])

    def test_unique_hands(self):
        """Уникальные, которые сами меняют правило рук: на карточке — строка, какой игра пишет свойство исключения на предмете
        («Giant's Blood» — название ключевого узла), или строка его описания («You can wield …»). Сборщик записывает id
        исключения уникальному (hands) тем же правилом поиска, что умения."""
        import gzip
        import unique_grants
        gloves = {'name': 'Treefingers', 'art': 'Art/X/Tree', 'implicit': [],
                  'lines': ['(30—60)% increased Armour', 'Ignore Strength Requirements of main hand Weapon', "Giant's Blood"]}
        helm = {'name': 'Bringer', 'art': 'Art/X/Rain', 'implicit': [['Grants Skill: Raise Shield', 'Raise_Shield']],
                'lines': ['You can wield Two-Handed Axes, Maces and Swords  in one hand', '+10 to maximum Mana']}
        plain = {'name': 'Plain', 'art': 'Art/X/Plain', 'lines': ["Can't use Body Armour"]}
        self.assertEqual(unique_grants.rules_of(gloves), ['Ignore Strength Requirements of main hand Weapon', "Giant's Blood"])
        self.assertEqual(unique_grants.rules_of(helm), ['You can wield Two-Handed Axes, Maces and Swords in one hand'])
        hands = {'exceptions': [{'id': 'giants-blood', 'stats': ['keystone_giants_blood', 'can_wield'],
                                 'lines': ['You can wield Two-Handed Axes, Maces and Swords in one hand']},
                                {'id': 'other', 'stats': ['keystone_other'], 'lines': ['You can equip a Focus while wielding a Staff']}]}
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'poe2db.json'
            src.write_text(json.dumps({'read': '2026-12-25', 'address': 'x', 'langs': {'en': [gloves, helm, plain]}}), encoding='utf-8')
            dig = unique_grants.digest(src)
            (Path(tmp) / 'dat').mkdir()
            csd = ("description\r\n\t1 keystone_giants_blood\r\n\t1\r\n\t\t1|# \"[GiantsBlood|Giant's Blood]\"\r\n"
                   'description\r\n\t1 keystone_other\r\n\t1\r\n\t\t1|# "Other"\r\n')
            (Path(tmp) / 'dat' / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(csd.encode('utf-16')))
            uniques = {'Treefingers': {'class': 'Gloves', 'art': 'Art/X/Tree'}, 'The Bringer': {'class': 'Helmet', 'art': 'Art/X/Rain'},
                       'Plain': {'class': 'Belt', 'art': 'Art/X/Plain'}}
            self.assertEqual(build.add_unique_hands(uniques, dig, hands, tmp), [])
            self.assertEqual({n: u.get('hands') for n, u in uniques.items()},
                             {'Treefingers': ['giants-blood'], 'The Bringer': ['giants-blood'], 'Plain': None})
            self.assertEqual(build.add_unique_hands({}, dig, hands, tmp), ['Bringer', 'Treefingers'])
            # свойство у предмета бывает, а карточка показывает другое (may); такого уникального в каталоге нет — он в ответе
            hands['exceptions'].append({'id': 'free', 'stats': ['no_needs'], 'may': ['Treefingers', 'Plain', 'Gone']})
            self.assertEqual(build.add_unique_hands(uniques, dig, hands, tmp), ['Gone'])
            self.assertEqual({n: u.get('hands') for n, u in uniques.items()},
                             {'Treefingers': ['free', 'giants-blood'], 'The Bringer': ['giants-blood'], 'Plain': ['free']})

    def test_nodes_without_a_path(self):
        """Откуда узлы дерева без пути: радиус самоцвета вокруг ключевого узла — число его свойства, кольца вокруг гнезда и круг узла
        Восхождения — таблица радиусов игры. Источник, с которым данные игры не сошлись, в правила не идёт — он в замечаниях."""
        import gzip
        key, sock = build.LOOSE_AT
        line = 'Non-Keystone Passive Skills in Very Large Radius of allocated Keystone Passive Skills can be allocated without being connected to your tree'
        mods = {'Key': {'stats': [{'id': key, 'min': 1, 'max': 1}, {'id': build.RADIUS_STAT, 'min': 1000, 'max': 1000}]},
                'Sock': {'stats': [{'id': sock, 'min': 1, 'max': 1}]}, 'Ring': {'stats': [{'id': build.RING_STAT, 'min': 1, 'max': 2}]}}
        hand = {'src': 'проба', 'from': [{'unique': 'A', 'mod': 'Key'}, {'unique': 'B', 'mod': 'Sock', 'ring': 'Ring'}, {'stat': 'around_keystones'}]}
        table = {'table': 'PassiveJewelRadii', 'rows': 3, 'columns': {'ID': ['VerySmall', 'Small', 'VeryLarge'], 'RingInnerRadius': [650, 800, 1650],
                                                                      'RingOuterRadius': [950, 1100, 1950], 'Radius': [800, 1000, 1500]}}
        with tempfile.TemporaryDirectory() as tmp:
            dat = Path(tmp) / 'dat'
            dat.mkdir()

            def say(text):
                csd = 'description\r\n\t1 around_keystones\r\n\t1\r\n\t\t1|# "%s"\r\n' % text
                (dat / 'passive_skill_stat_descriptions.csd.gz').write_bytes(gzip.compress(csd.encode('utf-16')))
            say(line.replace('Keystone Passive', '[KeystonePassives|Keystone] Passive'))
            (dat / 'PassiveJewelRadii.json.gz').write_bytes(gzip.compress(json.dumps(table).encode('utf-8')))
            a, b, node = ({'unique': 'A', 'by': 'keystone', 'radius': 1000}, {'unique': 'B', 'by': 'socket', 'rings': [[1, 650, 950], [2, 800, 1100]]},
                          {'lines': [line], 'by': 'taken', 'radius': 1500})
            self.assertEqual(build.loose_rules(hand, mods, tmp), ({'src': 'проба', 'from': [a, b, node]}, []))
            # константа игры: самоцвет достаёт на 84/100 своего числа — в единицах дерева все радиусы и кольца
            tree = [dict(a, radius=840), dict(b, rings=[[1, 546, 798], [2, 672, 924]]), dict(node, radius=1260)]
            self.assertEqual(build.loose_rules(hand, mods, tmp, 0.84), ({'src': 'проба', 'from': tree}, []))
            say(line.replace('Very Large', 'Gigantic'))                                   # такого размера в таблице игры нет
            rules, notes = build.loose_rules(hand, dict(mods, Key={'stats': []}), tmp)
            self.assertEqual((rules['from'], [re.search('без пути: (.+?) —', n).group(1) for n in notes]), ([b], ['A', 'around_keystones']))
            (dat / 'PassiveJewelRadii.json.gz').unlink()
            rules, notes = build.loose_rules(hand, mods, tmp)
            self.assertEqual((rules['from'], len(notes)), ([a], 2))
        self.assertEqual(build.loose_rules(None, mods, None), ({'from': []}, []))

    def test_the_reach_of_a_jewel_on_the_tree(self):
        """Константа игры PassiveTreeJewelDistanceMultiplier — из таблицы GameConstants; таблицы или строки нет — числа свойств как есть
        и замечание. Целый радиус остаётся целым."""
        import gzip
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'dat').mkdir()

            def put(*rows):
                cols = {c: [r[i] for r in rows] for i, c in enumerate(('Id', 'Value', 'Divisor'))}
                (Path(tmp) / 'dat' / 'GameConstants.json.gz').write_bytes(gzip.compress(json.dumps({'rows': len(rows), 'columns': cols}).encode('utf-8')))
            self.assertEqual((build.reach_scale(tmp)[0], len(build.reach_scale(tmp)[1]), build.reach_scale(None)[0]), (1, 1, 1))
            put(['Other', 5, 1])
            self.assertEqual((build.reach_scale(tmp)[0], len(build.reach_scale(tmp)[1])), (1, 1))
            put(['Other', 5, 1], [build.REACH, 84, 100])
            self.assertEqual(build.reach_scale(tmp), (0.84, []))
        got = [build.on_tree(v, by) for v, by in ((1000, 0.84), (1150, 0.84), (1010, 0.84), (1000, 1))]
        self.assertEqual(got, [840, 966, 848.4, 1000])
        self.assertEqual([type(v) for v in got], [int, int, float, int])

    def test_ring_lines(self):
        """Строка каждого размера кольца — по номеру размера, как бы ни стояли варианты в описании игры; вариант без номера — не размер."""
        said = lambda word: [(word % 2, ['2'], []), (word % 1, ['1'], []), (word % 0, ['#'], [])]        # noqa: E731
        every = [(('other',), {'en': said('Other %d')}), ((build.RING_STAT,), {'en': said('Ring %d'), 'ru': said('Кольцо %d')})]
        self.assertEqual(build.ring_lines(every), {'en': ['Ring 1', 'Ring 2'], 'ru': ['Кольцо 1', 'Кольцо 2']})
        self.assertEqual(build.ring_lines(every[:1]), {})

    def test_gem_pictures(self):
        """У камня — его рисунок из данных игры и имя файла картинки: по ним картинки скачиваются все сразу."""
        gem = lambda name, kind, icon: {'base_item': {'display_name': name, 'release_state': 'released'},       # noqa: E731
                                        'gem_type': kind, 'icon_dds_file': icon}
        gems = build.build_gems({
            'Gems/SkillGemFrostBomb': gem('Frost Bomb', 'active', 'Art/2DArt/SkillIcons/4k/SorceressFrostBomb.dds'),
            'Gems/SkillGemBoon': gem("Alchemist's Boon", 'spirit', 'Art/2DArt/SkillIcons/4k/AlchemistsBoon.dds'),
            'Gems/SupportGemHeft': gem('Heft I', 'support', 'Art/2DArt/SkillIcons/Support/4k/HeftSupport.dds'),
            'Gems/SupportGemHeft2': gem('Heft II', 'support', 'Art/2DArt/SkillIcons/Support/4k/HeftSupport.dds'),
            'Gems/SkillGemAxe1': gem('Axe Slash', 'active', 'Art/2DArt/SkillIcons/4k/OneHandAxeDefaultSkill.dds'),
            'Gems/SkillGemAxe2': gem('Axe Slash', 'active', 'Art/2DArt/SkillIcons/4k/TwoHandAxeDefaultSkill.dds'),
            # без картинки: рисунка нет, рисунок — пустое имя в папке, служебные записи
            'Gems/SupportGemNoArt': gem('Infusion', 'support', ''),
            'Gems/SupportGemFolder': gem("Arbiter's Reach", 'support', '4k/'),
            'Gems/SkillGemRemoved': gem('Removed Skill', 'active', 'Art/2DArt/SkillIcons/4k/Removed.dds'),
            'Gems/SkillGemDnt': gem('[DNT-UNUSED] Axe Chop', 'active', 'Art/2DArt/SkillIcons/passives/4k/axedmg.dds'),
            # значка умения нет — рисунок самого камня-предмета; у заготовки «Coming Soon» картинки нет
            'Gems/SupportGemLineage': gem("Breachlord's Rift", 'support', '4k/'),
            'Gems/SkillGemSoon': gem('Coming Soon', 'active', '')},
            items={'Gems/SupportGemLineage': {'visual_identity': {'dds_file': 'Art/2DItems/Gems/Lineage/BreachlordsRemorse.dds'}},
                   'Gems/SkillGemSoon': {'visual_identity': {'dds_file': 'Art/2DItems/Gems/VaalGems/VaalSmite.dds'}},
                   'Gems/SupportGemHeft': {'visual_identity': {'dds_file': 'Art/2DItems/Gems/Support/Heft.dds'}}})
        self.assertEqual({k: (g.get('icon'), g.get('art')) for k, g in gems.items()}, {
            'SkillGemFrostBomb': ('skill-frost-bomb', 'Art/2DArt/SkillIcons/4k/SorceressFrostBomb'),
            'SkillGemBoon': ('skill-alchemist-s-boon', 'Art/2DArt/SkillIcons/4k/AlchemistsBoon'),
            'SupportGemHeft': ('sup-heft', 'Art/2DArt/SkillIcons/Support/4k/HeftSupport'),
            'SupportGemHeft2': ('sup-heft', 'Art/2DArt/SkillIcons/Support/4k/HeftSupport'),
            'SkillGemAxe1': ('skill-axe-slash', 'Art/2DArt/SkillIcons/4k/OneHandAxeDefaultSkill'),
            'SkillGemAxe2': ('skill-axe-slash', 'Art/2DArt/SkillIcons/4k/TwoHandAxeDefaultSkill'),
            'SupportGemNoArt': (None, None), 'SupportGemFolder': (None, None),
            'SkillGemRemoved': (None, None), 'SkillGemDnt': (None, None),
            'SupportGemLineage': ('sup-breachlord-s-rift', 'Art/2DItems/Gems/Lineage/BreachlordsRemorse'),
            'SkillGemSoon': (None, None)})
        # что скачивать: по картинке на имя файла — у рангов и у одноимённых умений она одна (первая)
        self.assertEqual(fetch_icons.wanted_gems(gems), {
            'skill-frost-bomb': 'Art/2DArt/SkillIcons/4k/SorceressFrostBomb',
            'skill-alchemist-s-boon': 'Art/2DArt/SkillIcons/4k/AlchemistsBoon',
            'sup-heft': 'Art/2DArt/SkillIcons/Support/4k/HeftSupport',
            'skill-axe-slash': 'Art/2DArt/SkillIcons/4k/OneHandAxeDefaultSkill',
            'sup-breachlord-s-rift': 'Art/2DItems/Gems/Lineage/BreachlordsRemorse'})
        # рисунки умений CDN хранит под путём строчными буквами, рисунки баз — как в данных игры
        self.assertEqual(fetch_icons.addresses('Art/2DArt/SkillIcons/4k/SorceressFrostBomb', lower=True), [
            'https://cdn.poe2db.tw/image/art/2dart/skillicons/4k/sorceressfrostbomb.webp',
            'https://cdn.poe2db.tw/image/Art/2DArt/SkillIcons/4k/SorceressFrostBomb.webp'])
        self.assertEqual(fetch_icons.addresses('Art/2DItems/Rings/Ring1')[0], 'https://cdn.poe2db.tw/image/Art/2DItems/Rings/Ring1.webp')
        self.assertEqual(fetch_icons.addresses('art/x', lower=True), ['https://cdn.poe2db.tw/image/art/x.webp'])

    def test_uncut_gem_rules(self):
        """С какой зоны падает неогранённый камень каждого уровня — из баз игры; остальное — своя таблица."""
        base = lambda name, drop: {'name': name, 'drop_level': drop}
        rules = build.build_rules({
            'Metadata/Items/Gems/SkillGemUncut9': base('Uncut Skill Gem (Level 9)', 32),
            'Metadata/Items/Gems/SkillGemUncut10': base('Uncut Skill Gem (Level 10)', 37),
            'Metadata/Items/Gems/SkillGemUncut11': base('Uncut Skill Gem (Level 11)', 42),
            'Metadata/Items/Gems/SkillGemUncut15': base('Uncut Skill Gem (Level 15)', 62),
            'Metadata/Items/Gems/SkillGemUncutQuest1': base('Uncut Skill Gem (Level 1)', 1),
            'Metadata/Items/Gems/SupportGemUncut2': base('Uncut Support Gem (Level 2)', 16),
            'Metadata/Items/Gems/SkillGemUncut': base('Uncut Skill Gem', 4),
        }, {'gemHero': [0, 3], 'mapGems': [[62, 15, 15], [70, 15, 17]]})
        self.assertEqual(rules['uncut'], {'skill': {'9': 32, '10': 37, '11': 42, '15': 62}, 'support': {'2': 16}})
        self.assertEqual(rules['gemHero'], [0, 3])
        import check_gem_levels as check
        # в зоне 40 с обычного чудовища падает только 10-й камень; с редкого (зона + 2) — уже 11-й
        self.assertEqual(check.level_at(rules['uncut']['skill'], 40), 10)
        self.assertEqual(check.gem_levels_in(rules, 40), {10, 11})
        # сферы гнёзд камня умения: рисунок — из таблицы предметов игры, картинка названа как у ресурсов крафта; сфера,
        # которой в таблице нет, без картинки; ручное правило само не меняется
        hand = {'gemSockets': {'level': {'3': 36}, 'orbs': {'3': "Lesser Jeweller's Orb", '4': "Greater Jeweller's Orb"}}}
        orbs = build.build_rules({
            'Metadata/Items/Currency/Lesser': {'name': "Lesser Jeweller's Orb", 'drop_level': 25,
                                               'visual_identity': {'dds_file': 'Art/2DItems/Currency/CurrencyRerollSocketNumbers01.dds'}},
        }, hand)
        self.assertEqual(orbs['gemSockets']['icons'], {'3': {'art': 'Art/2DItems/Currency/CurrencyRerollSocketNumbers01',
                                                              'icon': 'cur-currencyrerollsocketnumbers01'}})
        # с какого уровня зоны сфера падает — из той же таблицы; сферы, которой в таблице нет, тут тоже нет
        self.assertEqual(orbs['gemSockets']['drops'], {'3': 25})
        self.assertNotIn('drops', hand['gemSockets'])
        self.assertEqual(orbs['gemSockets']['level'], {'3': 36})
        self.assertNotIn('icons', hand['gemSockets'])
        # загрузчик картинок берёт их тем же видом, что ресурсы крафта
        self.assertEqual(fetch_icons.wanted_currency({'icons': {'Regal Orb': {'art': 'Art/R', 'icon': 'cur-r'}}}, orbs),
                         {'cur-r': 'Art/R', 'cur-currencyrerollsocketnumbers01': 'Art/2DItems/Currency/CurrencyRerollSocketNumbers01'})
        self.assertEqual(fetch_icons.wanted_currency({}), {})
        self.assertEqual(check.gem_levels_in(rules, 36), {9, 10})
        self.assertEqual(check.gem_levels_in(rules, 20), set())          # ниже 9-го в этой таблице нет
        # с порога 15-го камня (зона 62) — только 15-й и выше, диапазоном по уровню зоны
        self.assertEqual((check.gem_levels_in(rules, 65), check.gem_levels_in(rules, 71)), ({15}, {15, 16, 17}))
        # зона под самым порогом: с обычных чудовищ ещё прежний уровень, с редких — уже 15-й, но не 20-й
        self.assertEqual((check.gem_levels_in(rules, 60), check.gem_levels_in(rules, 59)), ({11, 15}, {11}))

    def test_waystones(self):
        """Путевые камни: тир -> зона и сила аффиксов; у аффикса — видимые строки, плата и числа по силе."""
        way = lambda n, band, domain='area': {'name': 'Waystone (Tier %d)' % n, 'domain': domain,
                                              'tags': ['high_level_map', band, 'map', 'default']}
        items = {'Metadata/Items/Maps/MapKeyTier4': way(4, 'map_key_low'),
                 'Metadata/Items/Maps/MapKeyTier16': way(16, 'map_key_highest'),
                 'Metadata/Items/Maps/Copy': way(5, 'map_key_low', domain='item'),
                 'Metadata/Items/Armours/Plate': {'name': 'Full Plate', 'domain': 'item', 'tags': ['armour']}}
        formats = {}
        texts = build.build_stat_texts([
            text(['pen'], (['#'], 'Monster Damage Penetrates {0}% Elemental Resistances')),
            text(['crit'], (['#'], 'Monsters have {0}% increased [Critical|Critical Hit] Chance')),
            text(['multi'], (['+#'], 'Monsters have {0}% [Critical|Critical Damage Bonus]')),
            text(['chains'], (['ignore'], 'Players are periodically [Curse|Cursed] with [TemporalChains|Temporal Chains]')),
        ], formats)
        drop, rarity, pack = (
            'map_map_item_drop_chance_+%_final_from_map', 'map_item_drop_rarity_+%_final_from_map',
            'map_pack_size_+%_final_from_map')
        area = lambda *a, **k: mod(*a, domain='area', **k)
        mods = {
            'Pen1': area('Penetrating', 1, [('pen', 6, 8), (drop, 20, 20), (rarity, 16, 16)],
                         [('map_key_low', 1), ('default', 0)], kind='MapPen'),
            'Pen4': area('Penetrating', 1, [('pen', 14, 16), (drop, 20, 20), (rarity, 16, 16)],
                         [('map_key_highest', 1), ('default', 0)], kind='MapPen'),
            'Crit1': area('Destructive', 1, [('crit', 80, 120), ('multi', 11, 15), (drop, 15, 15), (pack, 9, 9)],
                          [('map_key_low', 1), ('default', 0)], kind='MapCrit'),
            'Chains': area('of Slowing', 1, [('chains', 1, 1), (drop, 20, 20), (pack, 8, 8)], [('default', 1)],
                           gen='suffix', kind='MapChains'),
            'Dead': area('x', 1, [('pen', 1, 1)], [('default', 0)], kind='MapDead'),
            'Gear': mod('Hale', 1, [('pen', 1, 1)], [('ring', 1)], kind='NotAMap'),
        }
        w = build.build_waystones(items, mods, texts, formats)
        self.assertEqual(w['tiers'], {
            '4': {'name': 'Waystone (Tier 4)', 'area': 68, 'band': 'map_key_low'},
            '16': {'name': 'Waystone (Tier 16)', 'area': 80, 'band': 'map_key_highest'}})
        # не идут: аффиксы вещей и те, что на камне сами не появляются
        self.assertEqual(set(w['mods']), {'MapPen', 'MapCrit', 'MapChains'})
        self.assertEqual(w['mods']['MapPen'], {
            'gen': 'prefix', 'stats': ['pen'], 'lines': ['pen'], 'fmt': ['#%'], 'pay': {'drop': 20, 'rarity': 16},
            'bands': {'map_key_low': [[6, 8]], 'map_key_highest': [[14, 16]]}})
        crit = w['mods']['MapCrit']
        # две строки одного аффикса; плата в видимые свойства не попадает
        self.assertEqual((crit['stats'], crit['lines'], crit['pay']), (['crit', 'multi'], ['crit', 'multi'],
                                                                         {'drop': 15, 'pack': 9}))
        self.assertEqual(crit['bands'], {'map_key_low': [[80, 120], [11, 15]]})
        # аффикс одной силы на все тиры
        self.assertEqual((w['mods']['MapChains']['gen'], w['mods']['MapChains']['bands']), ('suffix', {'any': [[1, 1]]}))

    def test_item_parts_for_the_stat_layer(self):
        """Свойства и собственные свойства баз, вставки в гнёзда, таблица статов героя, «написания наоборот»."""
        texts = build.build_stat_texts([
            text(['life'], (['+#'], '{0} to maximum [Life]')),
            text(['cold'], (['+#'], '{0}% to [Resistances|Cold Resistance]')),
            text(['min_cold', 'max_cold'], (['#', '#'], 'Adds {0} to {1} [Cold|Cold] Damage')),
            text(['speed'], (['#'], '{0}% increased Movement Speed'), (['#'], '{0}% reduced Movement Speed')),
        ])
        prop = lambda **more: dict({'armour': None, 'energy_shield': None, 'evasion': None, 'block': None, 'ward': None,
                                    'movement_speed': None}, **more)
        items = {
            'Metadata/Items/Armours/Body/PlateVerisium': {
                'name': 'Runeforged Full Plate', 'item_class': 'Body Armour', 'domain': 'item', 'release_state': 'released',
                'tags': ['str_armour', 'runeforged', 'armour'], 'drop_level': 33, 'implicits': [],
                'properties': prop(armour={'min': 135, 'max': 135}, ward={'min': 70, 'max': 70})},
            'Metadata/Items/Armours/Body/Plate': {
                'name': 'Full Plate', 'item_class': 'Body Armour', 'domain': 'item', 'release_state': 'released',
                'tags': ['str_armour', 'armour'], 'drop_level': 33, 'implicits': [],
                'properties': prop(armour={'min': 270, 'max': 270}, movement_speed=-500)},
            'Metadata/Items/Armours/Shields/Buckler': {
                'name': 'Leather Buckler', 'item_class': 'Buckler', 'domain': 'item', 'release_state': 'released',
                'tags': ['buckler', 'shield', 'armour'], 'drop_level': 5, 'implicits': [],
                'properties': prop(evasion={'min': 16, 'max': 16}, block=20, movement_speed=-150)},
            'Metadata/Items/Amulets/Blood': {
                'name': 'Bloodstone Amulet', 'item_class': 'Amulet', 'domain': 'item', 'release_state': 'released',
                'tags': ['amulet'], 'drop_level': 1, 'implicits': ['AmuletLife', 'Gone'], 'properties': prop(),
                'skills_granted': ['Metadata/Items/Gems/SkillGemBloodBoil']},
            'Metadata/Items/SoulCores/RuneCold': {'name': 'Glacial Rune', 'item_class': 'SoulCore', 'domain': 'undefined'},
        }
        bases = build.build_bases(items)
        self.assertEqual((bases['Armours/Body/Plate']['props'], bases['Armours/Body/Plate']['speed']), ({'armour': 270}, -5))
        self.assertEqual(bases['Armours/Body/PlateVerisium']['props'], {'armour': 135, 'ward': 70})    # рунический барьер базы
        self.assertEqual(bases['Armours/Shields/Buckler']['props'], {'evasion': 16, 'block': 20})      # шанс блока выгрузка пишет числом, не броском
        self.assertNotIn('implicits', bases['Armours/Body/Plate'])
        self.assertEqual(bases['Amulets/Blood']['implicits'], ['AmuletLife', 'Gone'])
        self.assertNotIn('props', bases['Amulets/Blood'])
        # умения, которые база даёт сама, — ключами камней; у базы без них поля нет
        self.assertEqual(bases['Amulets/Blood']['grants'], ['SkillGemBloodBoil'])
        self.assertNotIn('grants', bases['Armours/Body/Plate'])
        mods = {'AmuletLife': mod('', 1, [('life', 30, 40)], [], gen='unique'), 'Other': mod('', 1, [('life', 1, 2)], [])}
        # собственные свойства — только те, что названы у баз и есть в данных
        self.assertEqual(build.build_implicits(items, mods, texts),
                         {'AmuletLife': {'stats': ['life'], 'vals': [[30, 40]], 'lines': ['life']}})
        aug = build.build_augments({'Metadata/Items/SoulCores/RuneCold': {
            'type_id': 'Rune', 'required_level': 15, 'categories': {
                'Armour': {'stat_text': ['+14% to [Resistances|Cold Resistance]'], 'stats': [{'id': 'cold', 'local': False}]},
                'Martial Weapon': {'stat_text': ['Adds 6 to 10 [Cold|Cold] Damage'],
                                   'stats': [{'id': 'min_cold', 'local': True}, {'id': 'max_cold', 'local': True}]},
                'Sceptre': {'stat_text': ['1% faster per 15 Spirit, up to 40%'], 'stats': [{'id': 'odd', 'local': False}]},
                'Wand or Staff': {'stat_text': [], 'stats': []}}}}, items, texts)
        rune = aug['RuneCold']
        self.assertEqual((rune['name'], rune['type'], rune['level'], sorted(rune['on'])),
                         ('Glacial Rune', 'Rune', 15, ['Armour', 'Martial Weapon', 'Sceptre']))
        self.assertEqual(rune['on']['Armour'], {'stats': ['cold'], 'vals': [14], 'lines': ['cold']})
        self.assertEqual(rune['on']['Martial Weapon'], {'stats': ['min_cold', 'max_cold'], 'vals': [6, 10], 'lines': ['min_cold max_cold']})
        # чисел в тексте не столько, сколько свойств — числа не берём; текста у свойства нет — строк нет
        self.assertEqual(rune['on']['Sceptre'], {'stats': ['odd'], 'vals': None, 'lines': None})
        stats = build.build_stats({'order': ['res_cold', 'nope'], 'stats': {
            'res_cold': {'ids': ['cold', 'renamed'], 'local': ['gone'], 'cap': 75}}}, texts)
        self.assertEqual(stats, {'stats': {'res_cold': {'ids': ['cold'], 'local': [], 'cap': 75}}, 'order': ['res_cold'],
                                 'missing': ['res_cold: renamed', 'res_cold: gone']})
        ru = build.build_lang('', json.dumps({'ref': '#% increased Movement Speed', 'matchers': [
            {'string': '#% повышение скорости передвижения'},
            {'string': '#% снижение скорости передвижения', 'negate': True}]}, ensure_ascii=False), texts)
        self.assertEqual(ru['less'], {'speed': ['#% снижение скорости передвижения']})

    def test_a_base_knows_whether_it_drops(self):
        """Падает ли база обычным предметом (catalog/extra/drops.json — poe2wiki, Cargo «items»): у каждой базы поле drop —
        n (падает), r (только особым путём), d (не падает); базы без записи — «-» (вики не знает: не выпущена); без
        правила поля нет. Правило — с источником и датой, признаки — только n, r, d."""
        prop = {'armour': None, 'energy_shield': None, 'evasion': None, 'block': None, 'movement_speed': None}
        ring = lambda name: {'name': name, 'item_class': 'Ring', 'domain': 'item', 'release_state': 'released',   # noqa: E731
                             'tags': ['ring'], 'drop_level': 8, 'implicits': [], 'properties': prop}
        items = {'Metadata/Items/Rings/R1': ring('Ruby Ring'), 'Metadata/Items/Rings/R2': ring('Two-Stone Ring'),
                 'Metadata/Items/Rings/R3': ring('Unreleased Ring')}
        bases = build.build_bases(items, {'flags': {'Rings/R1': 'n', 'Rings/R2': 'd'}})
        self.assertEqual([bases[k]['drop'] for k in ('Rings/R1', 'Rings/R2', 'Rings/R3')], ['n', 'd', '-'])
        self.assertNotIn('drop', build.build_bases(items)['Rings/R1'])
        rule = json.loads((Path(build.__file__).resolve().parent / 'extra' / 'drops.json').read_text(encoding='utf-8'))
        self.assertTrue(rule['src'] and rule['date'] and rule['note'] and rule['game'])
        self.assertLessEqual(set(rule['flags'].values()), {'n', 'r', 'd'})

    def test_a_base_that_cannot_be_had_by_itself(self):
        """База, которой не получить самой по себе, — признак d по данным самой игры, что бы ни говорил источник: запись
        разработки, награда гонки, база уникального предмета. Сделанная рунами сама не падает: доспех — r, пока можно получить
        базу, из которой его куют (по пути; нет такой — по названию), иначе d; оружие на такой базе бывает только уникальным — d. Без
        правила признака нет ни у одной."""
        prop = {'armour': None, 'energy_shield': None, 'evasion': None, 'block': None, 'movement_speed': None}
        base = lambda name, *tags: {'name': name, 'item_class': 'Boots', 'domain': 'item', 'release_state': 'released',    # noqa: E731
                                    'tags': ['boots', *tags], 'drop_level': 8, 'implicits': [], 'properties': prop}
        forged = lambda name: base(name, 'runeforged', 'armour')      # noqa: E731
        want = {'Dex1': (base('Suede Boots'), 'n'), 'Dex2': (base('Lost Boots'), 'd'),
                'DexUnique1': (base('Featherweight Boots'), 'd'), 'DexUnique': (base('Temporal Boots'), 'd'),
                'Uniquely1': (base('Uniquely Boots'), 'n'), 'Dex3': (base('[DNT-UNUSED] Unused Boots'), 'd'),
                'Race1': (base('Golden Greaves', 'demigods'), 'd'), 'Dex4Demigod': (base('Golden Boots'), 'd'),
                'Dex1Verisium': (forged('Runeforged Suede Boots'), 'r'), 'Dex1Verisium2': (forged('Runemastered Suede Boots'), 'r'),
                'Dex1VerisiumUnique1': (forged('Runemastered Suede Boots'), 'd'),
                'Dex2Verisium1': (forged('Runeforged Lost Boots'), 'd'), 'Dex2Verisium2': (forged('Runemastered Lost Boots'), 'd'),
                # название общее у трёх баз: куют каждую из своей
                'Dex5': (base('Shared Boots'), 'n'), 'Dex5Unique1': (base('Shared Boots'), 'd'), 'Dex6': (base('Shared Boots'), 'd'),
                'Dex5Verisium': (forged('Runeforged Shared Boots'), 'r'), 'Dex6Verisium': (forged('Runeforged Shared Boots'), 'd'),
                # путь другой — по названию
                'OwnVerisium1': (forged('Runeforged Suede Boots'), 'r'), 'OwnVerisium2': (forged('Runeforged Lost Boots'), 'd'),
                'OwnVerisium3': (forged('Runeforged Unknown Boots'), 'd'),
                # не доспех: такая база — у уникального предмета
                'Bow1': (base('Crude Bow'), 'n'), 'BowVerisium1': (base('Runeforged Crude Bow', 'runeforged'), 'd')}
        items = {'Metadata/Items/Boots/' + k: b for k, (b, _drop) in want.items()}
        got = build.build_bases(items, {'flags': {'Boots/' + k: 'd' if k in ('Dex2', 'Dex6') else 'n' for k in want}})
        self.assertEqual({k: got['Boots/' + k]['drop'] for k in want}, {k: drop for k, (_b, drop) in want.items()})
        self.assertFalse([k for k, b in build.build_bases(items).items() if 'drop' in b])

    def test_edits_of_the_drop_table(self):
        """Правки признаков поверх таблиц: пост GGG (post) и то, чего в нём нет (fix) — с источником и датой. Запись — было,
        стало, название, почему: «было» — признак таблицы, «стало» — то, что читает сборщик («-» — записи в таблице нет: источники
        расходятся); одну базу двумя правками не правят."""
        rule = json.loads((Path(build.__file__).resolve().parent / 'extra' / 'drops.json').read_text(encoding='utf-8'))
        table = dict({k: v for block in rule['more'] for k, v in block['flags'].items()}, **rule['flags'])
        seen = set()
        for name in ('post', 'fix'):
            block = rule[name]
            self.assertTrue(block['src'] and block['date'] and block['game'] and block['note'] and block['set'], name)
            for key, (was, became, title, why) in block['set'].items():
                self.assertTrue(was in 'nrd-' and became in 'nrd-' and was != became and title and why, (name, key))
                self.assertEqual(table.get(key, '-'), became, (name, key))
            self.assertFalse(seen & set(block['set']))
            seen |= set(block['set'])

    def test_numbers_of_a_weapon_base(self):
        """Свои числа базы оружия: урон, ударов в секунду, крит, перезарядка. Скрытое свойство базы переводит часть урона в
        другой вид — вниз до целого (Нож карги: 6–13 и 25% холодом — в копии предмета 4–9 физического и 1–3 холодом);
        скрытая прибавка добавляет свой вид. Не оружие — None."""
        mods = {'Cold25': {'stats': [{'id': 'local_weapon_implicit_hidden_%_base_damage_is_cold', 'min': 25, 'max': 25}]},
                'AllFire': {'stats': [{'id': 'local_weapon_implicit_hidden_%_base_damage_is_fire', 'min': 100, 'max': 100}]},
                'Bolt': {'stats': [{'id': 'local_weapon_implicit_hidden_added_minimum_lightning_damage', 'min': 1, 'max': 1},
                                   {'id': 'local_weapon_implicit_hidden_added_maximum_lightning_damage', 'min': 20, 'max': 20}]},
                'Other': {'stats': [{'id': 'local_attack_speed_+%', 'min': 10, 'max': 10}]}}
        numbers = {'physical_damage_min': 6, 'physical_damage_max': 13, 'attack_time': 588, 'critical_strike_chance': 1300}
        base = lambda *own: {'properties': dict(numbers), 'implicits': list(own)}      # noqa: E731
        self.assertEqual(build.weapon_base(base('Other'), mods), {'dmg': {'phys': [6, 13]}, 'aps': 1.7007, 'crit': 13.0})
        self.assertEqual(build.weapon_base(base('Cold25'), mods)['dmg'], {'phys': [4, 9], 'cold': [1, 3]})
        self.assertEqual(build.weapon_base(base('AllFire'), mods)['dmg'], {'fire': [6, 13]})
        self.assertEqual(build.weapon_base(base('Bolt', 'Gone'), mods)['dmg'], {'phys': [6, 13], 'lightning': [1, 20]})
        self.assertEqual(build.weapon_base({'properties': dict(numbers, reload_time=800)})['reload'], 0.8)
        self.assertIsNone(build.weapon_base({'properties': {'armour': None}}))
        self.assertIsNone(build.weapon_base({}))

    def test_weights_of_a_class_without_estimates(self):
        """Классу, которому poe2db не дал ни одного веса (в 1.0 — кинжалы), вес ступени — медиана по другим страницам; свойства,
        которого больше нет нигде, — типичный вес той же ступени этой же страницы. Страницы с весами не меняются."""
        row = lambda i, lvl, w, side='P', fam=None, **more: dict({'id': i, 'lvl': lvl, 'side': side, 'fams': [fam or i[:-1]],   # noqa: E731
                                                                   'st': [[(fam or i[:-1]).lower(), 1, 2]], 'w': w}, **more)
        swords = {'class': 'Sword', 'normal': [row('Phys1', 1, 1000), row('Phys2', 20, 400), row('Fire1', 1, 600, est='typical')]}
        axes = {'class': 'Axe', 'normal': [row('Phys1', 1, 800), row('Phys2', 20, 200)]}
        knives = {'class': 'Dagger', 'normal': [row('Phys1', 1, 1), row('Phys2', 20, 1), row('Venom1', 1, 1), row('Venom2', 20, 1)]}
        pages = {'Swords': swords, 'Axes': axes, 'Daggers': knives}
        before, notes = json.dumps([swords, axes]), []
        build.class_weights(pages, notes)
        self.assertEqual(json.dumps([swords, axes]), before)
        self.assertEqual([(r['id'], r['w'], r['est']) for r in knives['normal']],
                         [('Phys1', 900, 'class'), ('Phys2', 300, 'class'), ('Venom1', 900, 'typical'), ('Venom2', 300, 'typical')])
        self.assertEqual(knives['est'], 'class')
        self.assertEqual(notes, ['страница весов Daggers: poe2db не дал ни одного веса — вес оценён по другим классам у 2 свойств, '
                                 'по типичной ступени — у 2'])
        # частоту строки сменила GGG (est ggg, catalog/poe2db_digest.py tune) — классу без весов идёт вес до поправки
        tuned = [row('Phys1', 1, 1250, est='ggg', was=1000), row('Phys2', 20, 400), row('Fire1', 1, 750, est='ggg', was=600, wasEst='typical')]
        bare = {'class': 'Dagger', 'normal': [row('Phys1', 1, 1), row('Phys2', 20, 1), row('Fire1', 1, 1)]}
        build.class_weights({'Rings': {'class': 'Ring', 'normal': tuned}, 'Daggers': bare})
        self.assertEqual([(r['id'], r['w'], r['est']) for r in bare['normal']],
                         [('Phys1', 1000, 'class'), ('Phys2', 400, 'class'), ('Fire1', 1000, 'typical')])
        # оценивать не по чему — флаги остаются
        alone = {'Daggers': {'class': 'Dagger', 'normal': [row('Phys1', 1, 1)]}}
        build.class_weights(alone)
        self.assertEqual((alone['Daggers']['normal'][0]['w'], 'est' in alone['Daggers']), (1, False))

    def test_names_of_the_resources(self):
        """Ресурсы окна F2, которых «Крафт» к трате не называет: их рисунки нужны шапке окна."""
        got = build.resource_names({'a': {'name': 'Uncut Skill Gem (Level 9)', 'item_class': 'UncutSkillGemStackable'},
                                    'b': {'name': 'Uncut Spirit Gem (Level 4)', 'item_class': 'UncutReservationGemStackable'},
                                    'c': {'name': 'Simple Dagger', 'item_class': 'Dagger'}, 'd': None})
        self.assertEqual(got[-2:], ['Uncut Skill Gem (Level 9)', 'Uncut Spirit Gem (Level 4)'])
        self.assertIn('Divine Orb', got)
        self.assertNotIn('Simple Dagger', got)

    def test_zone_flags(self):
        """Уровни зон по прохождению: флаги таблицы зон игры (мягкие столбцы dat-export.json) — у зоны raise (каждый
        поставленный флаг — +1) и enter (флаг входа — только тот, что стоит в чьём-то списке). Нет столбцов, есть один из
        двух, значения не того вида, ключ soft убран — флагов нет, и программа считает по младшему уровню."""
        import gzip
        import tempfile

        def folder(tmp, **cols):
            (Path(tmp) / 'dat').mkdir(parents=True, exist_ok=True)
            tab = {'table': 'WorldAreas', 'rows': 4, 'columns': dict({'Id': ['G1_7', 'G1_8', 'G1_9', 'G1_11']}, **cols)}
            (Path(tmp) / 'dat' / 'WorldAreas.json.gz').write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            return tmp
        enter, lists = [[7], [8], [9], [11, None]], [[], [9, 9], [8], None]
        with tempfile.TemporaryDirectory() as tmp:
            flags, state = build.area_flags(folder(tmp, FlagOnEntered=enter, QuestFlags=lists))
            self.assertEqual(state, 'ok')
            # Мавзолей: флаг «был в Гробнице» (9), Гробница — «был в Мавзолее» (8); у зон, чей флаг входа ничей, его нет
            self.assertEqual(flags, {'G1_8': {'raise': [9], 'enter': [8]}, 'G1_9': {'raise': [8], 'enter': [9]}})
            areas = build.build_areas({'G1_8': {'name': 'Mausoleum of the Praetor', 'area_level': 8},
                                       'G1_7': {'name': 'Cemetery of the Eternals', 'area_level': 7}}, flags)
            self.assertEqual(list(areas['G1_8']), ['name', 'act', 'level', 'town', 'waypoint', 'parent', 'links', 'bosses',
                                                   'raise', 'enter'])
            self.assertNotIn('raise', areas['G1_7'])
            self.assertEqual(build.area_flags(folder(tmp, FlagOnEntered=enter, QuestFlags=[[], ['x'], [], []]))[1], 'bad')
            self.assertEqual(build.area_flags(folder(tmp, FlagOnEntered=enter, QuestFlags=[[], [True], [], []]))[1], 'bad')
            self.assertEqual(build.area_flags(folder(tmp, QuestFlags=lists)), ({}, 'one'))
            self.assertEqual(build.area_flags(folder(tmp)), ({}, 'none'))
            self.assertEqual(build.area_flags(None), ({}, 'none'))
            # выключатель — ключа soft у WorldAreas нет: столбцы в таблице есть, а флагов нет
            spec = json.loads((Path(build.__file__).resolve().parent / 'extra' / 'dat-export.json').read_text(encoding='utf-8'))
            for t in spec['tables']:
                t.pop('soft', None)
            self.assertEqual(build.area_flags(folder(tmp, FlagOnEntered=enter, QuestFlags=lists), spec), ({}, 'off'))

    def test_areas_and_bases(self):
        areas = build.build_areas({
            'NULL': {'name': 'NULL'},
            'G1_4': {'name': 'The Grelwood', 'act': 1, 'area_level': 4, 'has_waypoint': True, 'is_town': False,
                     'parent_town': 'G1_town', 'connections': ['G1_2', 'Gone'], 'bosses': ['Metadata/Monsters/Plant/Eater_']},
            'G1_2': {'name': 'Clearfell', 'act': 1, 'area_level': 2, 'connections': []}})
        self.assertEqual(sorted(areas), ['G1_2', 'G1_4'])
        self.assertEqual(areas['G1_4'], {'name': 'The Grelwood', 'act': 1, 'level': 4, 'town': False, 'waypoint': True,
                                         'parent': 'G1_town', 'links': ['G1_2'], 'bosses': ['Eater_']})
        bases = build.build_bases({
            'Metadata/Items/Weapons/Sceptres/S1': {'name': 'Rattling Sceptre', 'item_class': 'Sceptre', 'domain': 'item',
                                                   'release_state': 'released', 'tags': ['sceptre', 'onehand', 'default'],
                                                   'drop_level': 1, 'requirements': {'level': 1, 'strength': 0}},
            'Metadata/Items/X/Hidden': {'name': 'h', 'item_class': 'HiddenItem', 'domain': 'item', 'tags': []},
            # флакон — тоже база каталога (работа «Флаконы и обереги»): свои числа — полем flask; база раздела flask
            # другого класса (служебная заготовка) в каталог не идёт
            'Metadata/Items/Flasks/F': {'name': 'f', 'item_class': 'LifeFlask', 'domain': 'flask', 'tags': ['flask'],
                                        'drop_level': 4, 'properties': {'charges_max': 65, 'charges_per_use': 10,
                                                                        'duration': 50, 'life_per_use': 90}},
            'Metadata/Items/Flasks/Odd': {'name': 'x', 'item_class': 'HiddenItem', 'domain': 'flask', 'tags': ['flask']},
            'Metadata/Items/X/Old': {'name': 'o', 'item_class': 'Ring', 'domain': 'item', 'release_state': 'unreleased'}})
        self.assertEqual(bases, {'Weapons/Sceptres/S1': {'name': 'Rattling Sceptre', 'class': 'Sceptre',
                                                         'tags': ['sceptre', 'onehand', 'default'], 'level': 1,
                                                         'req': {'level': 1}},
                                 'Flasks/F': {'name': 'f', 'class': 'LifeFlask', 'tags': ['flask'], 'level': 4, 'req': {},
                                              'flask': {'life': 90, 'charges': 65, 'use': 10, 'secs': 5}}})

    def test_craft_part(self):
        """Часть о крафте: веса свойств страницы класса (выжимка poe2db) сведены с данными игры — у свойства
        его свойства с числами и строки текста; хэш вместо id находится по имени, уровню и стороне; названия
        валюты и сущностей сверены с таблицей предметов."""
        mods = {
            'Spirit1': {'domain': 'item', 'generation_type': 'prefix', 'name': "Lord's", 'required_level': 1,
                        'groups': ['Spirit'], 'stats': [{'id': 'spirit_pct', 'min': 10, 'max': 14}]},
            'Spirit2': {'domain': 'item', 'generation_type': 'prefix', 'name': "Baron's", 'required_level': 8,
                        'groups': ['Spirit'], 'stats': [{'id': 'spirit_pct', 'min': 15, 'max': 19}]},
            'Lich1': {'domain': 'desecrated', 'generation_type': 'suffix', 'name': 'of Amanamu', 'required_level': 65,
                      'groups': ['Gems'], 'stats': [{'id': 'minion_gems', 'min': 1, 'max': 2}]},
            'Ess1': {'domain': 'item', 'generation_type': 'prefix', 'name': 'Essence', 'required_level': 60,
                     'groups': ['Allies'], 'is_essence_only': True, 'stats': [{'id': 'ally_damage', 'min': 75, 'max': 89}]},
        }
        texts = {'spirit_pct': ['#% increased Spirit'], 'minion_gems': ['# to Level of all Minion Skills'],
                 'ally_damage': ['Allies deal #% increased Damage']}
        page = {'slug': 'Sceptres', 'class': 'Sceptre', 'attr': None,
                'normal': [{'id': 'Spirit1', 'name': "Lord's", 'lvl': 1, 'side': 'P', 'w': 1000, 'fams': ['Spirit'], 'text': 'x'},
                           {'id': 'a' * 64, 'name': "Baron's", 'lvl': 8, 'side': 'P', 'w': 800, 'fams': ['Spirit'], 'text': 'x'},
                           {'id': 'b' * 64, 'name': 'of Nowhere', 'lvl': 3, 'side': 'S', 'w': 50, 'fams': ['Odd'], 'text': 'odd text'},
                           {'id': 'Broken', 'lvl': 'x', 'side': 'P'}],
                'essence': [{'essence': 'Greater Essence of Command', 'id': 'Ess1', 'lvl': 60, 'side': 'P', 'fams': ['Allies'],
                             'removes': False, 'alloy': False},
                            {'essence': 'Essence of Nothing', 'id': 'Ess1', 'lvl': 60, 'side': 'P', 'fams': ['Allies']}],
                'desecrated': [{'id': 'Lich1', 'name': 'of Amanamu', 'lvl': 65, 'side': 'S', 'w': 1, 'fams': ['Gems'],
                                'lord': 'amanamu'}]}
        rules = {'grades': {'exalt': [['Exalted Orb', 0], ['Greater Exalted Orb', 35]]},
                 'bones': {'jaw': {'classes': ['Sceptre'], 'preserved': 'Preserved Jawbone'}},
                 'omens': {'echoes': 'Omen of Typo'}, 'slots': {'rare': 3}}
        names = {'Exalted Orb', 'Greater Exalted Orb', 'Preserved Jawbone', 'Greater Essence of Command'}
        craft = build.build_craft({'Sceptres': dict(page, attr=None), 'Helmets_int': dict(page, attr='Int', **{'class': 'Helmet'})},
                                  mods, texts, {'spirit_pct': '#%', 'minion_gems': '+#'}, rules, names)
        sc = craft['pages']['Sceptres']
        self.assertEqual((sc['class'], sc['attr'], craft['pages']['Helmets_int']['attr']), ('Sceptre', None, 'int'))
        self.assertEqual([(m['id'], m['w'], m['st'], m['lines'], m['fmt']) for m in sc['normal'][:2]],
                         [('Spirit1', 1000, [['spirit_pct', 10, 14]], ['spirit_pct'], ['#%']),
                          ('Spirit2', 800, [['spirit_pct', 15, 19]], ['spirit_pct'], ['#%'])])     # хэш найден по имени
        odd = sc['normal'][2]
        self.assertEqual((odd['id'], odd['w'], odd['st'], odd['text']), ('poe2db:bbbbbbbbbbbb', 50, [], 'odd text'))
        self.assertEqual(len(sc['normal']), 3)                                   # кривая запись не взята
        self.assertEqual([(m['id'], m['essence'], m['removes'], 'w' in m) for m in sc['essence']],
                         [('Ess1', 'Greater Essence of Command', False, False), ('Ess1', 'Essence of Nothing', False, False)])
        self.assertEqual([(m['id'], m['lord'], m['name'], m['fmt']) for m in sc['desecrated']],
                         [('Lich1', 'amanamu', 'of Amanamu', ['+#'])])
        self.assertEqual((sc['perfect_essence'], craft['matched'], craft['rules']), ([], 2, rules))
        self.assertEqual(craft['notes'], [
            'в правилах крафта предмет «Omen of Typo», которого нет в таблице предметов игры',
            'свойств, которых нет в данных игры: 2 (их вес учтён, что они дают — неизвестно)',
            'сущности «Essence of Nothing» нет в таблице предметов игры'])
        # выжимка лежит в папке источников отдельной папкой; нет её — части о крафте нет
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build.read_digest(tmp), {})
            self.assertEqual(build.read_digest(None), {})
            (Path(tmp) / 'poe2db').mkdir()
            (Path(tmp) / 'poe2db' / 'Sceptres.json').write_text(json.dumps(page), encoding='utf-8')
            (Path(tmp) / 'poe2db' / 'broken.json').write_text('{', encoding='utf-8')
            (Path(tmp) / 'poe2db' / 'SOURCE.txt').write_text('откуда', encoding='utf-8')
            self.assertEqual(list(build.read_digest(tmp)), ['Sceptres'])

    def test_artificers_orb_and_socket_limits(self):
        """Сфера астромантии (задание 38): её имя в правилах средств — значит, её уровень выпадения и рисунок приходят
        обычным путём (craft_drops, craft_icons); таблица «класс → предел» — из ручного правила, меток баз и правил рук:
        нательный доспех 2, двуручное 2, прочая броня и оружие 1; бижутерия, колчан, ловушки — 0; класс из «not» — 0;
        кривое правило — заметкой, класс без правила — 0."""
        items = {'Metadata/Items/Currency/CurrencyAddEquipmentSocket': {
            'name': "Artificer's Orb", 'drop_level': 5, 'release_state': 'released',
            'visual_identity': {'dds_file': 'Art/2DItems/Currency/CurrencyAddEquipmentSocket.dds'}}}
        rules = {'items': {'socket': "Artificer's Orb"},
                 'sockets': {'on': ['Armour', 'Martial Weapon', 'Wand or Staff', 'Sceptre'],
                             'limit': {'twoHand': 2, 'class': {'Body Armour': 2}, 'other': 1}, 'not': ['FishingRod']}}
        craft = build.build_craft({}, {}, {}, rules=rules, names={"Artificer's Orb"})
        self.assertEqual(craft['notes'], [])
        self.assertEqual(build.craft_drops(craft, {}, items), {"Artificer's Orb": 5})
        self.assertEqual(build.craft_icons(craft, {}, items), {"Artificer's Orb": {
            'art': 'Art/2DItems/Currency/CurrencyAddEquipmentSocket', 'icon': 'cur-currencyaddequipmentsocket'}})
        kinds = {'Body Armour': ['armour'], 'Helmet': ['armour'], 'Focus': ['armour', 'focus'],
                 'Buckler': ['armour', 'buckler', 'shield'], 'Bow': ['ranged', 'twohand', 'weapon'],
                 'Spear': ['onehand', 'weapon'], 'Staff': ['staff', 'twohand'], 'Wand': ['onehand', 'wand'],
                 'Sceptre': ['onehand', 'sceptre'], 'Talisman': ['twohand', 'weapon'], 'Ring': ['ring'], 'Belt': ['belt'],
                 'Quiver': ['quiver'], 'TrapTool': ['trap', 'twohand'], 'FishingRod': ['twohand', 'weapon']}
        bases = {cls: {'class': cls, 'tags': t} for cls, t in kinds.items()}
        hands = {'classes': {c: {'two': 'twohand' in t} for c, t in kinds.items()
                             if c not in ('Body Armour', 'Helmet', 'Ring', 'Belt')}}
        part, notes = build.craft_sockets(craft, bases, hands)
        self.assertEqual(notes, [])
        self.assertEqual(part, {'orb': "Artificer's Orb", 'max': {
            'Belt': 0, 'Body Armour': 2, 'Bow': 2, 'Buckler': 1, 'FishingRod': 0, 'Focus': 1, 'Helmet': 1, 'Quiver': 0,
            'Ring': 0, 'Sceptre': 1, 'Spear': 1, 'Staff': 2, 'Talisman': 2, 'TrapTool': 0, 'Wand': 1}})
        # класс, у которого сфера подходит не всем базам, — не взят; кривое правило — заметками
        bases['x'] = {'class': 'Helmet', 'tags': ['helmet']}
        bad = dict(rules, sockets={'on': ['Armour', 'Martial Weapon', 'Typo'], 'limit': {'twoHand': 9, 'class': {'Gown': 2}, 'other': 1},
                                   'not': []})
        part, notes = build.craft_sockets(dict(craft, rules=bad), bases, hands)
        self.assertEqual((part['max']['Helmet'], part['max']['Bow'], part['max']['Body Armour']), (0, 0, 1))
        self.assertEqual(notes, ['в правиле гнёзд предел «twoHand» — не число 0–6',
                                 'у класса «Helmet» сфера подходит не всем базам — класс не взят',
                                 'в правиле гнёзд класс «Gown», которого нет среди баз каталога',
                                 'в правиле гнёзд категория «Typo», которой нет ни у вставок, ни среди классов'])
        # правила нет — части нет
        self.assertEqual(build.craft_sockets({'rules': {}}, bases, hands), ({}, []))

    def test_augments_that_drop_in_zones(self):
        """Вставки, что падают в зонах по уровню (задание 46): список из правила sockets.zone — по алфавиту, только имена
        вставок каталога; чужое имя — заметкой, в список не входит; правила нет — ключа нет (None)."""
        augments = {'RuneFire': {'name': 'Desert Rune'}, 'RuneFireLesser': {'name': 'Lesser Desert Rune'},
                    'RuneSpecial9': {'name': "Farrul's Rune of the Chase"}, 'RuneWard1Normal': {'name': 'Ward Rune'}}
        craft = {'rules': {'sockets': {'on': ['Armour'], 'zone': ["Farrul's Rune of the Chase", 'Lesser Desert Rune',
                                                                  'Desert Rune', 'Rune of Nowhere']}}}
        zone, notes = build.craft_zone(craft, augments)
        self.assertEqual(zone, ['Desert Rune', "Farrul's Rune of the Chase", 'Lesser Desert Rune'])
        self.assertEqual(notes, ['в правиле вставок из зон (sockets.zone) имя «Rune of Nowhere», которого нет среди '
                                 'вставок каталога'])
        self.assertEqual(build.craft_zone({'rules': {'sockets': {'on': ['Armour']}}}, augments), (None, []))
        self.assertEqual(build.craft_zone({'rules': {}}, augments), (None, []))

    def test_augment_limits(self):
        """«Limited to: N» (задание 46; у всех вставок — задание 7А работы «Возможные свойства»): у каждой вставки с пределом —
        число из поля limit таблицы вставок; общий предел рода — ещё и отдельно (вставка → род, род → название из строки
        игры); вставки без предела нет, непонятное поле — заметкой."""
        augments = {'Metadata/Items/SoulCores/RuneSpecial9': {'limit': '1'},
                    'Metadata/Items/SoulCores/EmergentVigour': {'limit': '1 [Ancient|Ancient Augment]'},
                    'Metadata/Items/SoulCores/RuneFire': {'limit': None},
                    'Metadata/Items/SoulCores/Odd': {'limit': 'many'}}
        items = {'Metadata/Items/SoulCores/RuneSpecial9': {'name': "Farrul's Rune of the Chase"},
                 'Metadata/Items/SoulCores/EmergentVigour': {'name': 'Emergent Vigour'},
                 'Metadata/Items/SoulCores/RuneFire': {'name': 'Desert Rune'},
                 'Metadata/Items/SoulCores/Odd': {'name': 'Odd Rune'}}
        self.assertEqual(build.craft_limits(augments, items), (
            {'Emergent Vigour': 1, "Farrul's Rune of the Chase": 1}, {'Emergent Vigour': 'Ancient'},
            {'Ancient': 'Ancient Augment'}, ['у вставки «Odd Rune» в таблице игры предел «many» — не число']))
        self.assertEqual(build.craft_limits({}, items), ({}, {}, {}, []))

    def test_liege_omens_have_icons(self):
        """Предзнаменования владык (задание 42): кость с ними называет их к трате — их рисунок приходит тем же путём, что и
        уровень выпадения (craft_drops), из имён правила liegeOmens.names; имя, которого в таблице предметов нет, — без
        рисунка; прочие строки правила (кости, владыки) рисунков не добавляют."""
        def omen(n, name):
            return {'name': name, 'drop_level': 1, 'release_state': 'released',
                    'visual_identity': {'dds_file': 'Art/2DItems/Currency/Omens/OmenOnAbyssGuarenteedLichTypeMod%d.dds' % n}}
        items = {'Metadata/Items/Currency/OmenOnAbyssGuarenteeLichTypeMod1': omen(1, 'Omen of the Sovereign'),
                 'Metadata/Items/Currency/OmenOnAbyssGuarenteeLichTypeMod2': omen(2, 'Omen of the Liege'),
                 'Metadata/Items/Currency/OmenOnAbyssGuarenteeLichTypeMod3': omen(3, 'Omen of the Blackblooded')}
        rules = {'liegeOmens': {'names': ['Omen of the Sovereign', 'Omen of the Liege', 'Omen of the Blackblooded',
                                          'Omen of the Nobody'], 'bones': ['jaw', 'collar'],
                                'lords': {'Omen of the Sovereign': 'ulaman', 'Omen of the Liege': 'amanamu',
                                          'Omen of the Blackblooded': 'kurgal'}},
                 'dropFloor': {'Omen of the Sovereign': 65, 'Omen of the Liege': 65, 'Omen of the Blackblooded': 65}}
        craft = build.build_craft({}, {}, {}, rules=rules, names={x['name'] for x in items.values()})
        self.assertEqual(build.craft_icons(craft, {}, items), {
            'Omen of the Blackblooded': {'art': 'Art/2DItems/Currency/Omens/OmenOnAbyssGuarenteedLichTypeMod3',
                                         'icon': 'cur-omenonabyssguarenteedlichtypemod3'},
            'Omen of the Liege': {'art': 'Art/2DItems/Currency/Omens/OmenOnAbyssGuarenteedLichTypeMod2',
                                  'icon': 'cur-omenonabyssguarenteedlichtypemod2'},
            'Omen of the Sovereign': {'art': 'Art/2DItems/Currency/Omens/OmenOnAbyssGuarenteedLichTypeMod1',
                                      'icon': 'cur-omenonabyssguarenteedlichtypemod1'}})
        self.assertEqual(build.craft_drops(craft, {}, items), {
            'Omen of the Blackblooded': 65, 'Omen of the Liege': 65, 'Omen of the Sovereign': 65})
        # правила владык нет — их рисунков нет
        self.assertEqual(build.craft_icons(build.build_craft({}, {}, {}, rules={}, names=set()), {}, items), {})

    def test_class_names_from_the_game_table(self):
        """Как игра называет класс предмета — из её таблицы классов; только классы, чьи базы есть в каталоге."""
        table = {'Shield': {'name': 'Shields', 'category': '[Shield]'}, 'Focus': {'name': 'Foci'},
                 'Warstaff': {'name': 'Quarterstaves'}, 'Currency': {'name': 'Stackable Currency'},
                 'Odd': {'name': ' '}, 'Bad': 'x'}
        bases = {'a': {'class': 'Shield'}, 'b': {'class': 'Focus'}, 'c': {'class': 'Warstaff'}, 'd': {'class': 'Odd'},
                 'e': {'class': 'Bad'}, 'f': {'class': 'Sceptre'}, 'g': {}}
        self.assertEqual(build.build_class_names(table, bases), {'Focus': 'Foci', 'Shield': 'Shields', 'Warstaff': 'Quarterstaves'})
        self.assertIn('item_classes.json', build.SOURCES)

    def test_base_knows_its_picture(self):
        """У базы — её рисунок из данных игры и имя файла картинки. Один рисунок у нескольких баз —
        одна картинка; одинаковое последнее слово пути у разных рисунков — имя вместе с папкой."""
        def item(name, dds):
            return {'name': name, 'item_class': 'Ring', 'domain': 'item', 'tags': ['ring'],
                    'visual_identity': {'dds_file': dds, 'id': name}}
        bases = build.build_bases({
            'Metadata/Items/Rings/A': item('Iron Ring', 'Art/2DItems/Rings/Basetypes/IronRing.dds'),
            'Metadata/Items/Rings/B': item('Runed Iron Ring', 'Art/2DItems/Rings/Basetypes/IronRing.dds'),
            'Metadata/Items/Rings/C': item('Gold Ring', 'Art/2DItems/Rings/Basetypes/Ring 02.dds'),
            'Metadata/Items/Rings/D': item('Other Ring', 'Art/2DItems/Amulets/Ring 02.dds'),
            'Metadata/Items/Rings/E': {'name': 'Plain', 'item_class': 'Ring', 'domain': 'item', 'tags': ['ring']}})
        self.assertEqual({b['name']: (b.get('art'), b.get('icon')) for b in bases.values()}, {
            'Iron Ring': ('Art/2DItems/Rings/Basetypes/IronRing', 'art-ironring'),
            'Runed Iron Ring': ('Art/2DItems/Rings/Basetypes/IronRing', 'art-ironring'),
            'Gold Ring': ('Art/2DItems/Rings/Basetypes/Ring 02', 'art-basetypes-ring-02'),
            'Other Ring': ('Art/2DItems/Amulets/Ring 02', 'art-amulets-ring-02'),
            'Plain': (None, None)})


    def test_unique_items_and_their_names(self):
        """Уникальные: английское имя (таблица игры), класс, свой рисунок и имя файла картинки (uniq-…), базы — из
        таблицы предметов Exiled Exchange 2, имена на языках — оттуда же. Переименованный в игре уникальный находится
        по рисунку; одно имя у двух уникальных на языке — список; у вариантов одного имени — рисунок первого;
        одинаковое последнее слово у разных рисунков — имя картинки по всему пути."""
        import base64

        def icon(f):
            raw = json.dumps([25, 14, {'f': f, 'w': 2, 'h': 1, 'scale': 1, 'realm': 'poe2'}]).encode()
            return 'https://web.poecdn.com/gen/image/%s/2feba3dafb/x.png' % base64.urlsafe_b64encode(raw).decode().rstrip('=')

        def uniq(name, cls, dds, alt=False):
            return {'id': name, 'name': name, 'item_class': cls, 'is_alternate_art': alt,
                    'visual_identity': {'dds_file': dds, 'id': name}}

        def rows(*items):
            return '\n'.join(json.dumps({'name': n, 'refName': ref, 'namespace': 'UNIQUE', 'unique': {'base': base},
                                         'icon': icon(f)}) for n, ref, base, f in items)
        table = {'1': uniq("Meginord's Girdle", 'Belt', 'Art/2DItems/Belts/Uniques/MeginordsGirdle.dds'),
                 '2': uniq('Byrnabas', 'Belt', 'Art/2DItems/Belts/Uniques/Byrnabas.dds'),
                 '3': uniq('Guiding Palm', 'Sceptre', 'Art/2DItems/Sceptres/Uniques/GuidingPalmFire.dds'),
                 '4': uniq('Guiding Palm', 'Sceptre', 'Art/2DItems/Sceptres/Uniques/GuidingPalmCold.dds'),
                 '5': uniq("Atziri's Disdain", 'Helmet', 'Art/2DItems/Helmets/Uniques/Disdain.dds'),
                 '6': uniq("Atziri's Contempt", 'Helmet', 'Art/2DItems/Helmets/Uniques/Contempt.dds'),
                 '7': uniq('Ring Girdle', 'Ring', 'Art/2DItems/Rings/Uniques/MeginordsGirdle.dds'),
                 '8': uniq('Old Art', 'Ring', 'Art/2DItems/Rings/Uniques/OldArt.dds', alt=True)}
        en = rows(("Meginord's Girdle", "Meginord's Girdle", 'Rawhide Belt', '2DItems/Belts/Uniques/MeginordsGirdle'),
                  ('Brynabas', 'Brynabas', 'Wide Belt', '2DItems/Belts/Uniques/Byrnabas'),
                  ('INCOMPLETE', 'INCOMPLETE', 'War Spear', '2DItems/Weapons/Spear'))
        de = rows(('Meginords Gurt', "Meginord's Girdle", 'Rawhide Belt', '2DItems/Belts/Uniques/MeginordsGirdle'),
                  ('Atziris Verachtung', "Atziri's Disdain", 'Helm A', '2DItems/Helmets/Uniques/Disdain'),
                  ('Atziris Verachtung', "Atziri's Contempt", 'Helm B', '2DItems/Helmets/Uniques/Contempt'))
        uniques, names = build.build_uniques(table, {'en': en, 'de': de})
        self.assertEqual(uniques["Meginord's Girdle"], {'class': 'Belt', 'art': 'Art/2DItems/Belts/Uniques/MeginordsGirdle',
                                                         'bases': ['Rawhide Belt'],
                                                         'icon': 'uniq-belts-uniques-meginordsgirdle'})
        self.assertEqual(uniques['Ring Girdle']['icon'], 'uniq-rings-uniques-meginordsgirdle')
        self.assertEqual((uniques['Byrnabas']['bases'], uniques['Byrnabas']['icon']), (['Wide Belt'], 'uniq-byrnabas'))
        self.assertEqual(uniques['Guiding Palm']['art'], 'Art/2DItems/Sceptres/Uniques/GuidingPalmFire')
        self.assertNotIn('Old Art', uniques)
        self.assertNotIn('INCOMPLETE', uniques)
        self.assertEqual(names, {'de': {'Meginords Gurt': "Meginord's Girdle",
                                        'Atziris Verachtung': ["Atziri's Disdain", "Atziri's Contempt"]}})
        self.assertEqual(build.ee2_art(icon('2DItems/Belts/Uniques/MeginordsGirdle')), 'Art/2DItems/Belts/Uniques/MeginordsGirdle')
        self.assertIsNone(build.ee2_art('%NOT_FOUND%'))
        # картинки уникальных качаются тем же загрузчиком; пробел в пути рисунка экранируется
        self.assertEqual(fetch_icons.wanted_uniques(uniques, {'Belt'}),
                         {'uniq-belts-uniques-meginordsgirdle': 'Art/2DItems/Belts/Uniques/MeginordsGirdle',
                          'uniq-byrnabas': 'Art/2DItems/Belts/Uniques/Byrnabas'})
        self.assertEqual(fetch_icons.addresses('Art/2DItems/Armours/Uniques/The Auspex')[0],
                         'https://cdn.poe2db.tw/image/Art/2DItems/Armours/Uniques/The%20Auspex.webp')

    def test_unique_names_from_the_game_table(self):
        """Имена уникальных на языках клиента берутся и из таблицы названий самой игры (dat/Words: Text — внутреннее
        слово, Text2 — название в клиенте): у уникального, которого в таблицах Exiled Exchange 2 ещё нет, имя на языке
        есть только там. Строка ищется по внутреннему слову (ref_name) и берётся, только если её английское название —
        имя этого уникального; название, равное английскому, слоя не даёт; одно имя у двух уникальных — список; таблицы
        нет или она пуста — имена как были."""
        def uniq(name, dds, ref=None):
            u = {'id': name, 'name': name, 'item_class': 'Belt', 'is_alternate_art': False,
                 'visual_identity': {'dds_file': dds, 'id': name}}
            if ref:
                u['ref_name'] = ref
            return u
        table = {'1': uniq("Meginord's Girdle", 'Art/2DItems/Belts/Uniques/MeginordsGirdle.dds'),
                 '2': uniq('Byrnabas', 'Art/2DItems/Belts/Uniques/Byrnabas.dds', ref='Brynabas'),
                 '3': uniq('Horns of Brynden', 'Art/2DItems/Helmets/Uniques/Horns.dds'),
                 '4': uniq('Vow of Naoma', 'Art/2DItems/Amulets/Uniques/Vow.dds'),
                 '5': uniq('Pale Demand', 'Art/2DItems/Rings/Uniques/Pale.dds'),
                 '6': uniq('Other Version', 'Art/2DItems/Rings/Uniques/Other.dds')}
        de = json.dumps({'name': 'Meginords Gurt', 'refName': "Meginord's Girdle", 'namespace': 'UNIQUE',
                         'unique': {'base': 'Rawhide Belt'}, 'icon': ''})
        english = ['Prefix', "Meginord's Girdle", 'Byrnabas', 'Horns of Brynden', 'Vow of Naoma', 'Pale Demand',
                   'Renamed Since']
        words = {'table': 'Words', 'rows': 7, 'columns': {
            'Wordlist': [49, 6, 6, 6, 6, 6, 6],
            # первая строка — слово другого списка с тем же внутренним словом: её название не имя уникального
            'Text': ['Horns of Brynden', "Meginord's Girdle", 'Brynabas', 'Horns of Brynden', 'Vow of Naoma', 'Pale Demand',
                     'Other Version'],
            'Text2': {'en': english, 'th': list(english),
                      'de': ['Präfix', 'Meginords Gurt', 'Byrnabas DE', 'Hörner von Brynden', 'Hörner von Brynden',
                             'Pale Demand', 'Andere'],
                      'ru': ['Приставка', 'Пояс Мегинорда', 'Барнабас', 'Рога Бриндена', 'Клятва Наомы', 'Pale Demand',
                             'Другое']}}}
        _, names = build.build_uniques(table, {'de': de}, words)
        self.assertEqual(names['de'], {'Meginords Gurt': "Meginord's Girdle", 'Byrnabas DE': 'Byrnabas',
                                       'Hörner von Brynden': ['Horns of Brynden', 'Vow of Naoma']})
        self.assertEqual(names['ru'], {'Пояс Мегинорда': "Meginord's Girdle", 'Барнабас': 'Byrnabas',
                                       'Рога Бриндена': 'Horns of Brynden', 'Клятва Наомы': 'Vow of Naoma'})
        self.assertEqual(sorted(names), ['de', 'ru'])                     # тайский клиент пишет имена по-английски
        # клиент новее таблиц Exiled Exchange 2 (1.0.1 перевела и переназвала): первым — имя клиента, прежнее — в конце;
        # прежнее английское («Byrnabas») рядом с местным не остаётся, а непереведённое («Pale Demand») — остаётся
        old = '\n'.join(json.dumps({'name': name, 'refName': en, 'namespace': 'UNIQUE', 'unique': {}, 'icon': ''})
                        for name, en in (('Byrnabas', 'Byrnabas'), ('Alter Gurt', "Meginord's Girdle"), ('Pale Demand', 'Pale Demand')))
        _, late = build.build_uniques(table, {'de': old}, words)
        self.assertEqual(list(late['de'].items()), [
            ('Pale Demand', 'Pale Demand'), ('Meginords Gurt', "Meginord's Girdle"), ('Byrnabas DE', 'Byrnabas'),
            ('Hörner von Brynden', ['Horns of Brynden', 'Vow of Naoma']), ('Alter Gurt', "Meginord's Girdle")])
        plain = {'de': {'Meginords Gurt': "Meginord's Girdle"}}
        self.assertEqual(build.build_uniques(table, {'de': de})[1], plain)
        self.assertEqual(build.build_uniques(table, {'de': de}, {'table': 'Words', 'rows': 0, 'columns': {}})[1], plain)


def gmod(*args, **kw):
    """Свойство mods.json, как mod, и с группами игры (groups — род свойства)."""
    m = mod(*args, **kw)
    m['groups'] = [m['type']]
    return m


class CraftGameSetTest(unittest.TestCase):
    """Набор обычных свойств страницы весов «Крафта» = таблица игры (задание 3 работы «База знаний модификаций крафта»,
    16.12.2026). Выжимка poe2db показывает не всё (у самострела нет свойств гранат базы «Trarthan Cannon»), а её прежнее
    правило «чужих строк» убирало свои строки (шанс критического удара у перчаток). Сборщик: ступень таблицы игры, которой
    в выжимке нет, добавляется с оценкой «типичная ступень» (est typical) — за своими ступенями, а нет их — в конец; строка
    выжимки не по таблице игры и строка без id игры не берутся; база, что обычным предметом не падает, и база другого рода
    в счёт не идут; страница без падающих баз не сверяется; без баз и семейств каталога — всё как прежде."""

    MODS = {
        'Life1': gmod('Hale', 1, [('base_maximum_life', 10, 19)], [('gloves', 1), ('default', 0)]),
        'Life2': gmod('Healthy', 6, [('base_maximum_life', 20, 29)], [('gloves', 1), ('default', 0)]),
        'Mana1': gmod('Beryl', 1, [('base_maximum_mana', 10, 14)], [('gloves', 1), ('default', 0)], kind='IncreasedMana'),
        'Res1': gmod('of the Whelpling', 1, [('fire_res', 6, 10)], [('gloves', 1), ('default', 0)], 'suffix', 'FireResistance'),
        'Res2': gmod('of the Salamander', 12, [('fire_res', 11, 15)], [('gloves', 1), ('default', 0)], 'suffix',
                     'FireResistance'),
        'Res3': gmod('of the Drake', 24, [('fire_res', 16, 20)], [('gloves', 1), ('default', 0)], 'suffix', 'FireResistance'),
        'EsRate4': gmod('of Ardour', 48, [('es_rate', 16, 19)], [('body_armour', 0), ('int_armour', 1), ('default', 0)],
                        'suffix', 'EnergyShieldRegeneration'),
        'Crit1': gmod('of Menace', 5, [('crit', 10, 14)], [('gloves', 1), ('helmet', 1), ('default', 0)], 'suffix', 'Crit'),
        'Crit2': gmod('of Havoc', 20, [('crit', 15, 19)], [('gloves', 1), ('helmet', 1), ('default', 0)], 'suffix', 'Crit'),
        'Crit3': gmod('of Disaster', 30, [('crit', 20, 24)], [('gloves', 1), ('helmet', 1), ('default', 0)], 'suffix', 'Crit'),
        # только на базе, что обычным предметом не падает, и только на перчатках другого рода — не свои для Gloves_int
        'Gift1': gmod('Divine', 10, [('base_maximum_life', 30, 39)], [('demigods', 1), ('default', 0)], kind='Gift'),
        'Armour1': gmod('Lacquered', 1, [('local_armour', 16, 27)], [('str_armour', 1), ('default', 0)], kind='Armour'),
        'Ignite1': gmod('of Flame', 15, [('ignite', 51, 60)], [('wand', 1), ('default', 0)], 'suffix', 'Ignite'),
    }
    TEXTS = {'base_maximum_life': ['# to maximum Life'], 'fire_res': ['#% to Fire Resistance'],
             'crit': ['#% increased Critical Hit Chance'], 'es_rate': ['#% increased Energy Shield Recharge Rate'],
             'local_armour': ['# to Armour'], 'ignite': ['#% increased Flammability Magnitude'],
             'base_maximum_mana': ['# to maximum Mana']}
    FORMATS = {'base_maximum_life': '+#', 'fire_res': '+#%', 'crit': '#%', 'es_rate': '#%', 'local_armour': '+#',
               'ignite': '#%', 'base_maximum_mana': '+#'}
    BASES = {
        'Armours/Gloves/G1': {'name': 'Silk Gloves', 'class': 'Gloves', 'tags': ['int_armour', 'gloves', 'armour', 'default'],
                              'drop': 'n'},
        'Armours/Gloves/G2': {'name': 'Golden Bracers', 'class': 'Gloves',
                              'tags': ['demigods', 'int_armour', 'gloves', 'armour', 'default'], 'drop': 'd'},
        'Armours/Gloves/G3': {'name': 'Rawhide Gloves', 'class': 'Gloves', 'tags': ['str_armour', 'gloves', 'armour', 'default'],
                              'drop': 'n'},
        'Armours/Boots/B1': {'name': 'Old Boots', 'class': 'Boots', 'tags': ['int_armour', 'boots', 'armour', 'default'],
                             'drop': 'd'},
    }

    @staticmethod
    def row(mid, name, lvl, side, w, fams):
        return {'id': mid, 'name': name, 'lvl': lvl, 'side': side, 'w': w, 'fams': fams, 'text': 'x'}

    def digest(self):
        r = self.row
        return {
            'Gloves_int': {'slug': 'Gloves_int', 'class': 'Gloves', 'attr': 'Int', 'essence': [], 'desecrated': [], 'normal': [
                r('Life1', 'Hale', 1, 'P', 1000, ['IncreasedLife']), r('Life2', 'Healthy', 6, 'P', 800, ['IncreasedLife']),
                r('Mana1', 'Beryl', 1, 'P', 1, ['IncreasedMana']),                   # своя, флаг 1 вместо веса
                r('Res1', 'of the Whelpling', 1, 'S', 1000, ['FireResistance']),
                r('Res2', 'of the Salamander', 12, 'S', 500, ['FireResistance']),
                r('EsRate4', 'of Ardour', 48, 'S', 600, ['EnergyShieldRegeneration']),
                r('Ignite1', 'of Flame', 15, 'S', 1, ['Ignite']),                   # строка жезла с флагом — чужая
                r('b' * 64, 'of Nowhere', 3, 'S', 50, ['Odd'])]},                  # без id игры
            'Boots_int': {'slug': 'Boots_int', 'class': 'Boots', 'attr': 'Int', 'essence': [], 'desecrated': [],
                          'normal': [r('Life1', 'Hale', 1, 'P', 1000, ['IncreasedLife'])]}}

    def test_page_takes_the_game_table(self):
        fams = build.build_mods(self.MODS, self.TEXTS, self.FORMATS)
        craft = build.build_craft(self.digest(), self.MODS, self.TEXTS, self.FORMATS, {}, (), self.BASES, fams)
        gloves = craft['pages']['Gloves_int']['normal']
        # чего нет в выжимке — за своими ступенями (Res3 — за Res2) или в конец (Crit — своих ступеней на странице нет);
        # чужая строка жезла и строка без id игры — не взяты; свойства только базы, что не падает (Gift1), и только
        # перчаток другого рода (Armour1) — не свои
        self.assertEqual([m['id'] for m in gloves],
                         ['Life1', 'Life2', 'Mana1', 'Res1', 'Res2', 'Res3', 'EsRate4', 'Crit1', 'Crit2', 'Crit3'])
        # вес — типичная ступень стороны страницы: у суффиксов ступень 0 — медиана 1000 и 600, ступень 1 — 500, глубже
        # известных — самая глубокая известная (Res3 — третья ступень своей строки, Crit3 — тоже); своя строка с флагом 1
        # (Mana1, первая ступень своей строки) — тоже оценка: у префиксов ступень 0 — 1000 (дополнение 1, правило 2)
        self.assertEqual([(m['id'], m['w'], m.get('est')) for m in gloves if m.get('est')],
                         [('Mana1', 1000, 'typical'), ('Res3', 500, 'typical'), ('Crit1', 1000, 'typical'),
                          ('Crit2', 500, 'typical'), ('Crit3', 500, 'typical')])
        # строка из таблицы игры — как строка выжимки: те же поля в том же порядке; оценённая строка-флаг — тоже
        self.assertEqual(gloves[7], {'id': 'Crit1', 'lvl': 5, 'side': 'S', 'fams': ['Crit'], 'st': [['crit', 10, 14]],
                                     'lines': ['crit'], 'fmt': ['#%'], 'est': 'typical', 'w': 1000})
        self.assertEqual([list(gloves[i]) for i in (7, 2)], [['id', 'lvl', 'side', 'fams', 'st', 'lines', 'fmt', 'est', 'w']] * 2)
        # страница без падающих баз — как в выжимке; без id игры в счёт «свойств, которых нет в данных игры» ничего не
        # осталось — замечания о нём нет
        self.assertEqual([(m['id'], m['w']) for m in craft['pages']['Boots_int']['normal']], [('Life1', 1000)])
        self.assertEqual(craft['notes'], [
            'страница весов Boots_int: падающих баз нет — набор свойств с таблицей игры не сверен',
            'страница весов Gloves_int, сверка с таблицей игры: добавлено 4, отброшено 2, флагов оценено 1; добавлены (по '
            'таблице игры выпадают, в выжимке poe2db их нет; вес — оценка «типичная ступень»): Res3, Crit1, Crit2, Crit3; '
            'флаг 1 вместо веса у своих строк — оценка «типичная ступень»: Mana1; отброшены (по таблице игры на базах '
            'страницы их нет): Ignite1, poe2db:bbbbbbbbbbbb'])

    def test_the_frequency_changed_by_ggg(self):
        """Вес, умноженный по словам GGG (est ggg, catalog/poe2db_digest.py tune), идёт в страницу как есть; прежний вес и его
        пометка (was, wasEst) остаются выжимке. Оценки других строк страницы — те же, что без поправки: типичная ступень
        считается по весу до неё."""
        fams = build.build_mods(self.MODS, self.TEXTS, self.FORMATS)
        page = lambda digest, *given: build.build_craft(digest, self.MODS, self.TEXTS, self.FORMATS, {}, (), *given)       # noqa: E731
        plain, digest = page(self.digest(), self.BASES, fams), self.digest()
        rows = {r['id']: r for r in digest['Gloves_int']['normal']}
        rows['Res1'].update(w=800, est='ggg', was=1000)
        rows['Mana1'].update(w=1250, est='ggg', was=1000, wasEst='typical')
        for given in ((self.BASES, fams), ()):          # каталог программы и раздел сайта «Свойства»
            craft = page(digest, *given)
            got = craft['pages']['Gloves_int']['normal']
            self.assertEqual([(m['id'], m['w'], m['est']) for m in got if m.get('est') == 'ggg'],
                             [('Mana1', 1250, 'ggg'), ('Res1', 800, 'ggg')])
            self.assertEqual([m['id'] for m in got if 'was' in m or 'wasEst' in m], [])
            self.assertIn('страница весов Gloves_int: у 2 свойств частоту сменила GGG, а poe2db её ещё не показывает — вес прежний, '
                          'умноженный по словам GGG (catalog/poe2db_digest.py, CHANGES)', craft['notes'])
            if given:
                other = lambda c: [(m['id'], m['w'], m.get('est')) for m in c['pages']['Gloves_int']['normal']         # noqa: E731
                                   if m['id'] not in ('Mana1', 'Res1')]
                self.assertEqual(other(craft), other(plain))
        self.assertFalse([n for n in plain['notes'] if 'GGG' in n])

    def test_without_the_game_data_the_page_is_the_digest(self):
        """Без баз и семейств каталога (так страницы собирает и раздел сайта «Свойства») — страницы как в выжимке."""
        craft = build.build_craft(self.digest(), self.MODS, self.TEXTS, self.FORMATS, {}, ())
        self.assertEqual([(m['id'], m['w']) for m in craft['pages']['Gloves_int']['normal']],
                         [('Life1', 1000), ('Life2', 800), ('Mana1', 1), ('Res1', 1000), ('Res2', 500), ('EsRate4', 600),
                          ('Ignite1', 1), ('poe2db:bbbbbbbbbbbb', 50)])
        self.assertEqual(craft['notes'], ['свойств, которых нет в данных игры: 1 (их вес учтён, что они дают — неизвестно)'])

    def test_a_class_without_weights_is_weighed_for_the_program_only(self):
        """Класс, которому poe2db не дал ни одного веса: каталогу программы (даны базы и семейства) — оценка по другим
        классам; разделу сайта «Свойства» (одни базы) — как в выжимке, флаг 1: там такой класс без шанса."""
        digest = self.digest()
        for row in digest['Gloves_int']['normal']:
            row['w'] = 1
        fams = build.build_mods(self.MODS, self.TEXTS, self.FORMATS)
        page = lambda *given: build.build_craft(digest, self.MODS, self.TEXTS, self.FORMATS, {}, (), *given)['pages']['Gloves_int']  # noqa: E731
        mine, site = page(self.BASES, fams), page(self.BASES)
        self.assertEqual(mine['est'], 'class')
        self.assertEqual([(m['w'], m['est']) for m in mine['normal'] if m['id'] == 'Life1'], [(1000, 'class')])
        self.assertNotIn('est', site)
        self.assertEqual({(m['w'], m.get('est')) for m in site['normal']}, {(1, None)})

    def test_bases_of_a_page(self):
        """Базы страницы — правило planner/craftplan.class_page: класс, род доспеха, у страницы с bases — только они; база без
        признака n не в счёт, а признака нет вовсе (каталог без catalog/extra/drops.json) — в счёт все."""
        names = lambda page, bases: [b['name'] for b in build.page_bases(page, bases)]  # noqa: E731
        self.assertEqual(names({'class': 'Gloves', 'attr': 'int'}, self.BASES), ['Silk Gloves'])
        self.assertEqual(names({'class': 'Gloves', 'attr': None}, self.BASES), ['Silk Gloves', 'Rawhide Gloves'])
        self.assertEqual(names({'class': 'Gloves', 'attr': None, 'bases': ['Rawhide Gloves']}, self.BASES), ['Rawhide Gloves'])
        bare = {k: {f: v for f, v in b.items() if f != 'drop'} for k, b in self.BASES.items()}
        self.assertEqual(names({'class': 'Gloves', 'attr': 'int'}, bare), ['Silk Gloves', 'Golden Bracers'])
        self.assertEqual(names({'class': 'Boots', 'attr': 'int'}, self.BASES), [])
        # не падает ни одна — те, что получают особым путём; каких не получить — никогда
        rare = {k: dict(b, drop='r' if b['name'] == 'Silk Gloves' else b.get('drop')) for k, b in self.BASES.items()}
        self.assertEqual(names({'class': 'Gloves', 'attr': 'int'}, rare), ['Silk Gloves'])
        self.assertEqual(names({'class': 'Gloves', 'attr': None}, rare), ['Rawhide Gloves'])


class CraftFinishTest(unittest.TestCase):
    """Чем доводят готовый предмет (правила corrupt и raise): по ним проверка плана складывает числа одного предмета
    (planner/craftplan.Total). Зачарования порчи — из таблицы свойств игры, средства — с названиями и уровнями таблицы
    предметов."""

    def test_enchantments_of_corruption(self):
        """Раздел item, вид corrupted, и усиленное к нему — по имени; без веса — нет ни того, ни другого. Усиленное без
        обычного — не снаряжения (его дают самоцветам). Числа — как в строке игры (said), порядок — алфавит."""
        on, off = [('boots', 1), ('default', 0)], [('boots', 0), ('default', 0)]
        mods = {'CorruptionLife1': mod('', 1, [('life', 30, 40)], on, gen='corrupted'),
                'CorruptionUpgradeLife1': mod('', 1, [('life', 120, 160)], on, gen='unique'),
                'CorruptionLeech1': mod('', 1, [('leech', 300, 300)], on, gen='corrupted'),
                'CorruptionUpgradeLeech1': mod('', 1, [('leech', 900, 900)], off, gen='unique'),
                'CorruptionOld1': mod('', 1, [('life', 1, 1)], off, gen='corrupted'),
                'CorruptionJewel1': mod('', 1, [('life', 5, 6)], on, gen='corrupted', domain='misc'),
                'CorruptionUpgradeJewel1': mod('', 1, [('life', 14, 16)], [('default', 1)], gen='unique'),
                'Life1': mod('Hale', 1, [('life', 10, 19)], on)}
        mods['CorruptionLeech1']['stats'][0]['said'] = [3, 3]
        on = [list(x) for x in on]
        self.assertEqual(build.craft_corrupted(mods), [
            {'id': 'CorruptionLeech1', 'on': on, 'st': [['leech', 3, 3]]},
            {'id': 'CorruptionLife1', 'on': on, 'st': [['life', 30, 40]]},
            {'id': 'CorruptionUpgradeLife1', 'on': on, 'st': [['life', 120, 160]], 'up': True}])

    def test_names_and_levels_of_the_means(self):
        """Средства правил corrupt и raise получают уровень выпадения и сверяются с таблицей предметов, как и остальные."""
        rules = {'corrupt': {'by': 'Vaal Orb', 'socket': 1},
                 'raise': [{'zone': 65, 'classes': ['Ring'], 'quality': 75}, {'by': 'Omen of Typo', 'roll': 22}]}
        self.assertEqual(build.finishers(rules), ['Vaal Orb', 'Omen of Typo'])
        self.assertEqual(build.finishers({}), [])
        craft = build.build_craft({}, {}, {}, rules=rules, names={'Vaal Orb'})
        self.assertEqual(craft['notes'], ['в правилах крафта предмет «Omen of Typo», которого нет в таблице предметов игры'])
        items = {'Metadata/Items/Currency/CurrencyCorrupt': {'name': 'Vaal Orb', 'drop_level': 35, 'release_state': 'released'}}
        self.assertEqual(build.craft_drops(craft, {}, items), {'Vaal Orb': 35})


def lord_row(mid, text, name="Amanamu's", side='P', fams=('WeaponCasterDamagePrefix',), lord='amanamu'):
    """Очернённая строка выжимки poe2db."""
    return {'id': mid, 'name': name, 'lvl': 65, 'side': side, 'w': 1, 'fams': list(fams), 'text': text, 'lord': lord}


class CraftRowOwnerTest(unittest.TestCase):
    """Чья строка страницы весов (22.12.2026). Id страница poe2db не даёт, его подбирает выжимка — по имени, уровню, стороне и
    меткам, а они у прежнего свойства, оставленного в таблице игры с весом 0, и у нового одни: пять очернённых строк фокуса,
    посоха и жезла 1.0 («на N% больше») несли id и числа прежнего «увеличения». Для сборщика id — подсказка: строка
    принадлежит свойству, о котором игра пишет то же самое теми же числами и которое на базах страницы выпадает; взято другое
    или не сошёлся текст — это названо замечанием, молча не подменяется ничего. Набор очернённых свойств страницы — ровно
    таблица игры, как и обычных."""

    WAND = [('wand', 1), ('default', 0), ('amanamu_mod', 1)]
    MODS = {
        'OldCost': gmod("Amanamu's", 65, [('cost_+%', 74, 89)], [('wand', 0), ('default', 0), ('amanamu_mod', 0)],
                        kind='WeaponCasterDamagePrefix', domain='desecrated'),
        'NewCost': gmod("Amanamu's", 65, [('cost_+%_final', 43, 49)], WAND, kind='WeaponCasterDamagePrefix', domain='desecrated'),
        'Curse': gmod("Amanamu's", 65, [('curse_+%', 10, 18)], WAND, kind='CurseEffect', domain='desecrated'),
        'Leech': gmod('of Kurgal', 65, [('leech_+%', 5, 9)], [('wand', 1), ('default', 0), ('kurgal_mod', 1)], 'suffix', 'Leech',
                      'desecrated'),
        'StaffOnly': gmod('of Kurgal', 65, [('leech_+%', 20, 29)], [('staff', 1), ('default', 0), ('kurgal_mod', 1)], 'suffix',
                          'Leech', 'desecrated'),
        'OldSpell': gmod('Glyphic', 70, [('spell_+%', 105, 119)], [('wand', 0), ('default', 0)], kind='WeaponCasterDamagePrefix'),
        'NewSpell': gmod('Glyphic', 70, [('spell_+%_final', 47, 51)], [('wand', 1), ('default', 0)], kind='WeaponCasterDamagePrefix'),
        'EssInt': gmod('Essence', 40, [('int_+', 25, 33)], [('default', 0)], 'suffix', 'Attribute', essence=True),
    }
    LINES = {'cost_+%': '{0}% increased [Spell] Damage with [Spell|Spells] that cost Life',
             'cost_+%_final': '{0}% more [Spell] Damage with [Spell|Spells] that cost Life',
             'curse_+%': '{0}% increased Curse Magnitudes', 'leech_+%': '{0}% increased Mana Leeched',
             'spell_+%': '{0}% increased [Spell] Damage', 'spell_+%_final': '{0}% more [Spell] Damage',
             'int_+': '{0:+d} to [Intelligence]'}
    TEXTS = {i: [t.replace('{0}', '#')] for i, t in LINES.items()}
    BASES = {'Weapons/Wands/W1': {'name': 'Withered Wand', 'class': 'Wand', 'tags': ['wand', 'onehand', 'default'], 'drop': 'n'},
             'Weapons/Staves/S1': {'name': 'Ashen Staff', 'class': 'Staff', 'tags': ['staff', 'twohand', 'default'], 'drop': 'n'}}
    COST = '(43—49)% more Spell Damage with Spells that cost Life'
    CURSE, LEECH = '(10—18)% increased Curse Magnitudes', '(5—9)% increased Mana Leeched'

    @classmethod
    def setUpClass(cls):
        cls.descs = build.digest_tools().item_tools().parse_descriptions(''.join(
            'description\n\t1 %s\n\t1\n\t\t# "%s"\n' % x for x in cls.LINES.items()))

    def page(self, rows, part='desecrated', descs=True, bases=True, mods=None):
        digest = {'Wands': {'slug': 'Wands', 'class': 'Wand', 'attr': None, part: rows}}
        craft = build.build_craft(digest, mods or self.MODS, self.TEXTS, {}, {}, (), self.BASES if bases else None, None,
                                  self.descs if descs is True else descs)
        return craft['pages']['Wands'][part], craft['notes']

    def full(self, *rows):
        """Строки страницы, где есть всё, что жезлу даёт таблица игры, — набор сходится, замечаний о нём нет."""
        return list(rows) + [lord_row('Curse', self.CURSE, fams=['CurseEffect']),
                             lord_row('Leech', self.LEECH, 'of Kurgal', 'S', ['Leech'], 'kurgal')]

    def test_row_takes_the_property_the_game_writes(self):
        """Id прежнего свойства, а текст и вес — нового: строка — нового, со своими числами; что было и что взято — названо."""
        rows, notes = self.page(self.full(lord_row('OldCost', self.COST)))
        self.assertEqual(rows[0], {'id': 'NewCost', 'lvl': 65, 'side': 'P', 'fams': ['WeaponCasterDamagePrefix'],
                                   'st': [['cost_+%_final', 43, 49]], 'lines': ['cost_+%_final'], 'fmt': ['#'],
                                   'lord': 'amanamu', 'name': "Amanamu's"})
        self.assertEqual([r['id'] for r in rows], ['NewCost', 'Curse', 'Leech'])
        self.assertEqual(notes, [
            'страница весов Wands: у 1 строк id выжимки — не того свойства, взято то, о котором игра пишет то же и которое на '
            'странице выпадает: «%s» — NewCost, а не OldCost («(74—89)%% increased Spell Damage with Spells that cost Life», '
            'не выпадает)' % self.COST])
        # верный id — ни подмены, ни замечания; обычная строка судится так же
        rows, notes = self.page(self.full(lord_row('NewCost', self.COST)))
        self.assertEqual(([r['id'] for r in rows], notes), (['NewCost', 'Curse', 'Leech'], []))
        plain = {'id': 'OldSpell', 'name': 'Glyphic', 'lvl': 70, 'side': 'P', 'w': 500, 'fams': ['WeaponCasterDamagePrefix'],
                 'text': '(47—51)% more Spell Damage'}
        rows, notes = self.page([plain], 'normal')
        self.assertEqual((rows[0]['id'], rows[0]['st'], rows[0]['w']), ('NewSpell', [['spell_+%_final', 47, 51]], 500))
        self.assertIn('NewSpell, а не OldSpell', '\n'.join(notes))

    def test_nothing_is_replaced_without_proof(self):
        """Текста выжимки нет ни у одного свойства с этим именем, уровнем и стороной — id остаётся, а несовпадение названо."""
        for text in ('(43—50)% more Spell Damage with Spells that cost Life', '(43—49)% more Spell Damage with Spells that cost Mana'):
            rows, notes = self.page(self.full(lord_row('NewCost', text)))
            self.assertEqual([r['id'] for r in rows], ['NewCost', 'Curse', 'Leech'])
            self.assertEqual(notes, ['страница весов Wands: у 1 строк текст выжимки — не тот, что в игре, id оставлен: «%s» — NewCost, '
                                     'а игра пишет «%s»' % (text, self.COST)])

    def test_two_properties_with_one_line(self):
        """Строку пишут два свойства, и оба выпадают (булавы: «стоимость умений атак» — у всех и у этого класса): верная
        подсказка остаётся, неверная — берётся то, чьи группы как у строки, а не решено и ими — id остаётся."""
        twin = dict(self.MODS, Twin=dict(self.MODS['NewCost'], groups=['Other']))
        rows = lambda mid, fams, mods: [r['id'] for r in self.page(self.full(lord_row(mid, self.COST, fams=fams)), mods=mods,  # noqa: E731
                                                                     bases=False)[0]][0]
        own = ['WeaponCasterDamagePrefix']
        self.assertEqual([rows('NewCost', own, twin), rows('Twin', own, twin)], ['NewCost', 'Twin'])
        self.assertEqual([rows('OldCost', own, twin), rows('OldCost', ['Other'], twin)], ['NewCost', 'Twin'])
        same = dict(self.MODS, Twin=self.MODS['NewCost'])
        self.assertEqual(rows('OldCost', own, same), 'OldCost')
        # та же строка у свойства, которого игра не даёт (веса 0) или даёт не этому классу, — берётся то, что выпадает здесь
        for on in ([('wand', 0), ('default', 0)], [('staff', 1), ('default', 0)]):
            dead = dict(self.MODS, Dead=dict(self.MODS['NewCost'], spawn_weights=[{'tag': t, 'weight': w} for t, w in on]))
            self.assertEqual(self.page(self.full(lord_row('Dead', self.COST)), mods=dead)[0][0]['id'], 'NewCost')

    def test_essence_by_its_numbers(self):
        """Сущность: id даёт сама страница, вес 0 не ошибка (сама не выпадает), слова у неё общие на все исходы; другие числа —
        замечание."""
        row = {'id': 'EssInt', 'essence': 'Greater Essence of the Infinite', 'lvl': 40, 'side': 'S', 'fams': ['Attribute'],
               'text': '+(25—33) to Strength, Dexterity or Intelligence', 'removes': False, 'alloy': False}
        rows, notes = self.page([row], 'essence')
        self.assertEqual(([r['id'] for r in rows], [n for n in notes if 'текст' in n or 'id выжимки' in n]), (['EssInt'], []))
        _, notes = self.page([dict(row, text='+(25—34) to Strength, Dexterity or Intelligence')], 'essence')
        self.assertIn('страница весов Wands: у 1 строк текст выжимки — не тот, что в игре, id оставлен: «+(25—34) to Strength, '
                      'Dexterity or Intelligence» — EssInt, а игра пишет «+(25—33) to Intelligence»', notes)

    def test_not_compared_is_said(self):
        """Описаний игры нет — строки не сверены, и это сказано; сверку не просили (descs не дан) — замечания нет."""
        rows, notes = self.page(self.full(lord_row('NewCost', self.COST)), descs={})
        self.assertEqual(([r['id'] for r in rows], notes), (['NewCost', 'Curse', 'Leech'], [
            'строки страниц весов с текстом игры не сверены: описаний игры (dat/stat_descriptions.csd.gz) нет']))
        rows, notes = self.page([lord_row('OldCost', self.COST)], descs=None, bases=False)
        self.assertEqual(([r['id'] for r in rows], notes), (['OldCost'], []))

    def test_lords_of_the_page_are_the_game_table(self):
        """Строка, что на базах страницы не выпадает (свойство посоха), вторая строка того же свойства и строка без id игры не
        берутся; свойство, что выпадает, а в выжимке его нет, добавлено — за последней строкой своей стороны и владыки — с теми
        же полями, что у прочих; что добавлено и отброшено — названо."""
        rows, notes = self.page([
            lord_row('NewCost', self.COST), lord_row('Leech', self.LEECH, 'of Kurgal', 'S', ['Leech'], 'kurgal'),
            lord_row('Leech', self.LEECH, 'of Kurgal', 'S', ['Leech'], 'kurgal'),
            lord_row('StaffOnly', '(20—29)% increased Mana Leeched', 'of Kurgal', 'S', ['Leech'], 'kurgal'),
            lord_row('c' * 64, '1% to nothing', 'of Nobody', 'S', ['Odd'], None)])
        self.assertEqual([r['id'] for r in rows], ['NewCost', 'Curse', 'Leech'])
        self.assertEqual(rows[1], {'id': 'Curse', 'lvl': 65, 'side': 'P', 'fams': ['CurseEffect'], 'st': [['curse_+%', 10, 18]],
                                   'lines': ['curse_+%'], 'fmt': ['#'], 'lord': 'amanamu', 'name': "Amanamu's"})
        self.assertEqual(list(rows[1]), list(rows[0]))
        self.assertEqual(notes, [
            'страница весов Wands, очернённые свойства, сверка с таблицей игры: добавлено 1, отброшено 3; добавлены (на базах '
            'страницы выпадают, в выжимке poe2db их нет): Curse; отброшены (на базах страницы не выпадают или уже есть): Leech, '
            'StaffOnly, poe2db:cccccccccccc'])

    def test_table_without_desecrated_properties(self):
        """Раздела desecrated в таблице игры нет вовсе — судить не по чему: страница как в выжимке, и это сказано."""
        mods = {k: m for k, m in self.MODS.items() if m['domain'] != 'desecrated'}
        rows, notes = self.page([lord_row('NewCost', self.COST)], mods=mods)
        self.assertEqual([(r['id'], r['st'], r['text']) for r in rows], [('NewCost', [], self.COST)])
        self.assertIn('страница весов Wands: раздела desecrated в таблице игры нет — набор очернённых свойств не сверен', notes)


# Вырезка описаний свойств игры (dat/stat_descriptions.csd) в её же виде: физ. урон % и болты самострела — как в игре 1.0,
# прочее — придумано под правила
CSD_ZERO = '''description
\t2 local_physical_damage_+% local_weapon_no_physical_damage
\t5
\t\t# 1|# "No [Physical] Damage"
\t\t# #|-1 "No [Physical] Damage"
\t\t#|-100 # "No [Physical] Damage"
\t\t1|# 0 "{0}% increased [Physical] Damage" canonical_line
\t\t-99|-1 0 "{0}% reduced [Physical] Damage" negate 1
\tlang "Russian"
\t5
\t\t# 1|# "Не наносит [Physical|физический] урон"
\t\t# #|-1 "Не наносит [Physical|физический] урон"
\t\t#|-100 # "Не наносит [Physical|физический] урон"
\t\t1|# 0 "{0}% увеличение [Physical|физического] урона" canonical_line
\t\t-99|-1 0 "{0}% уменьшение [Physical|физического] урона" negate 1
description
\t1 local_accuracy_rating
\t1
\t\t# "{0:+d} to [Accuracy|Accuracy] Rating"
\tlang "Russian"
\t1
\t\t# "{0:+d} к меткости"
description
\t2 base_number_of_crossbow_bolts quality_display_base_number_of_crossbow_bolts_is_gem
\t2
\t\t1 # "Loads an additional bolt"
\t\t2|# # "Loads {0} additional bolts"
description
\t3 odd_a odd_b odd_c
\t1
\t\t# # !0 "Odd cannot"
description
\t2 ref_d ref_e
\t1
\t\t1|# 0 "{0} with {1}"
'''


class ZeroStatsTest(unittest.TestCase):
    """Ключ описания игры из нескольких статов годится свойству, которое несёт часть из них: недостающие — нули, строка —
    варианты игры, чьи условия ноль принимают (задание 3, вторая часть, 16.12.2026). «% увеличения физического урона» у
    оружия — ключ «local_physical_damage_+% local_weapon_no_physical_damage», а у свойства только первый стат: без правила у
    трёх семейств (физ. урон %, он же с меткостью, болты самострела) не было строк ни на странице «Крафта», ни в копии."""

    MODS = {
        'Phys1': mod('Heavy', 1, [('local_physical_damage_+%', 40, 49)], [('weapon', 1)]),
        'Hybrid1': mod("Squire's", 8, [('local_physical_damage_+%', 15, 19), ('local_accuracy_rating', 16, 20)], [('weapon', 1)]),
        'Bolt1': mod('of Bolts', 1, [('base_number_of_crossbow_bolts', 1, 1)], [('crossbow', 1)], gen='suffix'),
        'Odd1': mod('Odd', 1, [('odd_a', 1, 1)], [('ring', 1)], gen='suffix'),       # у недостающего «не ноль» — строки нет
        'Ref1': mod('Ref', 1, [('ref_d', 1, 1)], [('ring', 1)], gen='suffix'),       # вариант зовёт число недостающего — нет
        'Unique1': mod('x', 1, [('local_weapon_no_physical_damage', 1, 1)], [('default', 0)], gen='unique'),
    }

    def parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            import gzip
            (Path(tmp) / 'dat').mkdir()
            (Path(tmp) / 'dat' / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(CSD_ZERO.encode('utf-16')))
            texts, formats, conds, variants = {}, {}, {}, []
            build.add_csd_texts(texts, formats, tmp)
            build.parse_csd(CSD_ZERO, variants=variants)
        return texts, formats, conds, variants

    def test_conditions_of_a_variant(self):
        self.assertEqual([build.csd_accepts(c, 0) for c in ('#', '0', '1|#', '#|-1', '-1|1', '-99|-1', '!0', '!5', 'x')],
                         [True, True, False, False, True, False, False, True, False])
        self.assertEqual([build.csd_range(c) for c in ('#', '0', '1|#', '#|-1', '-99|-1', '!0')],
                         [(None, None), (0, 0), (1, None), (None, -1), (-99, -1), (None, None)])
        _t, _f, _c, variants = self.parse()
        ids, by = variants[0]
        self.assertEqual(ids, ('local_physical_damage_+%', 'local_weapon_no_physical_damage'))
        self.assertEqual(by['en'][2:], [('No Physical Damage', ['#|-100', '#'], False),
                                        ('{0}% increased Physical Damage', ['1|#', '0'], False),
                                        ('{0}% reduced Physical Damage', ['-99|-1', '0'], True)])
        self.assertEqual(len(by['ru']), 5)

    def test_lines_from_a_part_of_the_stats(self):
        texts, formats, conds, variants = self.parse()
        got = build.add_zero_texts(texts, formats, conds, variants, self.MODS)
        self.assertEqual(sorted(got), ['base_number_of_crossbow_bolts', 'local_physical_damage_+%'])
        # строка — с числом первой; вид числа и условия на число — по вариантам игры
        self.assertEqual(texts['local_physical_damage_+%'],
                         ['#% increased Physical Damage', 'No Physical Damage', '#% reduced Physical Damage'])
        self.assertEqual((formats['local_physical_damage_+%'], formats['base_number_of_crossbow_bolts']), ('#%', '#'))
        self.assertEqual(conds['local_physical_damage_+%'], [('#% increased Physical Damage', [(1, None)]),
                                                             ('No Physical Damage', [(None, -100)]),
                                                             ('#% reduced Physical Damage', [(-99, -1)])])
        self.assertEqual(texts['base_number_of_crossbow_bolts'], ['Loads # additional bolts', 'Loads an additional bolt'])
        # на языках — те же варианты своего блока; «наоборот» — варианты negate; блока языка нет — нет и здесь (слой языка
        # возьмёт основной, английский: build_client_layers)
        phys = got['local_physical_damage_+%']
        self.assertEqual(phys['by']['ru'], ['{0}% увеличение физического урона', 'Не наносит физический урон',
                                            '{0}% уменьшение физического урона'])
        self.assertEqual(phys['neg'], {'en': ['{0}% reduced Physical Damage'], 'ru': ['{0}% уменьшение физического урона']})
        self.assertEqual((sorted(got['base_number_of_crossbow_bolts']['by']), got['base_number_of_crossbow_bolts']['neg']),
                         (['en'], {}))
        # строки свойств: у гибрида — ключ из части статов и свой ключ меткости; у свойства со всеми статами описания —
        # полный ключ, как прежде
        by_stat = {}
        for key in texts:
            for s in key.split():
                by_stat.setdefault(s, []).append(key)
        self.assertEqual(build.text_lines(['local_physical_damage_+%', 'local_accuracy_rating'], texts, by_stat),
                         ['local_physical_damage_+%', 'local_accuracy_rating'])
        self.assertEqual(build.text_lines(['local_physical_damage_+%', 'local_weapon_no_physical_damage'], texts, by_stat),
                         ['local_physical_damage_+% local_weapon_no_physical_damage'])
        self.assertIsNone(build.text_lines(['odd_a'], texts, by_stat))
        # ключи строк свойств предметов — для слоёв языка (свойство уникального — не префикс и не суффикс — не в счёт)
        self.assertEqual(build.item_prop_keys(self.MODS, texts),
                         {'local_physical_damage_+%', 'local_accuracy_rating', 'base_number_of_crossbow_bolts'})


class UniqueLinesTest(unittest.TestCase):
    """Какие строки уникальных предметов держит слой языка: все строки свойств этой игры, а свойств первой части и помеченных самой
    игрой «UNUSED» — нет. До 25.12.2026 сотни таких строк («Не восстанавливает ману») каталог не знал, и на странице другого
    языка они оставались словами клиента."""
    ONE = [('default', 0)]
    MODS = {
        'UniqueNoManaRecovery1': mod('', 1, [('flask_no_mana', 1, 1)], ONE, gen='unique', domain='flask'),
        'HandWrapsUniqueWard1': mod('', 1, [('ward_on_kill', 1, 3), ('hidden_value', 1, 1)], ONE, gen='unique'),
        'UniqueNoDamage1': mod('', 1, [('local_weapon_no_physical_damage', 1, 1)], ONE, gen='unique'),
        'UniqueFlashy1UNUSED': mod('', 1, [('flashy', 1, 1)], ONE, gen='unique'),
        'FlashyUnique__1': mod('', 1, [('old_line', 1, 1)], ONE, gen='unique'),
        'JewelRingRadiusValuesUnique__1': mod('', 1, [('ring_radius', 1, 5)], ONE, gen='unique', domain='misc'),
        'UniqueMonster1': mod('', 1, [('monster_line', 1, 1)], ONE, gen='unique', domain='monster'),
        'UniqueLookalike1': mod('Unique', 1, [('affix_line', 1, 1)], ONE)}
    TEXTS = {'flask_no_mana': ['No Mana Recovery'], 'ward_on_kill': ['#% of Ward on kill'], 'flashy': ['Flashy'], 'old_line': ['Old'],
             'local_physical_damage_+% local_weapon_no_physical_damage': ['No Physical Damage'], 'ring_radius': ['Only in Small Ring'],
             'monster_line': ['Monster'], 'affix_line': ['Affix']}

    def test_only_the_lines_of_this_game(self):
        self.assertEqual(sorted(x for stats in build.unique_props(self.MODS) for x in stats),
                         ['flask_no_mana', 'hidden_value', 'local_weapon_no_physical_damage', 'ring_radius', 'ward_on_kill'])
        # стат без текста игра не пишет; стат, который игра описывает вместе с другим, — ключ всего описания, а не второй с теми же словами
        self.assertEqual(build.unique_prop_keys(self.MODS, self.TEXTS),
                         {'flask_no_mana', 'ward_on_kill', 'local_physical_damage_+% local_weapon_no_physical_damage', 'ring_radius'})

    def test_a_hidden_number_does_not_hide_the_line(self):
        """Собственное свойство базы, у которого один стат игра не показывает (доля урона, что идёт молнией; требование уровня), своих
        строк не теряет; у свойства без статов их нет, у скрытого целиком — тоже."""
        items = {'Metadata/Items/Talismans/T%d' % n: {'name': 'T%d' % n, 'item_class': 'Talisman', 'domain': 'item', 'release_state': 'released',
                                                       'tags': ['talisman'], 'drop_level': 1, 'implicits': [mid], 'properties': {}}
                 for n, mid in enumerate(('Shock', 'Dark', 'Parry'))}
        mods = {'Shock': mod('', 1, [('hidden_lightning', 30, 30), ('ward_on_kill', 20, 30)], [], gen='unique'),
                'Dark': mod('', 1, [('hidden_lightning', 30, 30)], [], gen='unique'), 'Parry': mod('', 1, [], [], gen='unique')}
        got = build.build_implicits(items, mods, self.TEXTS)
        self.assertEqual({k: x['lines'] for k, x in got.items()}, {'Shock': ['ward_on_kill'], 'Dark': None, 'Parry': []})
        self.assertEqual(got['Shock']['vals'], [[30, 30], [20, 30]])


class AnointNodesTest(unittest.TestCase):
    """Какие узлы даёт зачарование амулета, говорит сама игра — таблица итогов её рецептов."""

    def test_nodes_of_the_game_recipes(self):
        """dat/BlightCraftingResults.PassiveSkill — номер строки PassiveSkills у итога рецепта; узел называется его
        номером PassiveSkillGraphId. Итог без узла, номер строки мимо таблицы и узел без номера не берутся; нет одной из
        таблиц — пусто (остаётся список Exiled Exchange 2)."""
        import gzip

        def put(tmp, name, rows, columns):
            (Path(tmp) / 'dat').mkdir(exist_ok=True)
            doc = {'table': name, 'rows': rows, 'columns': columns}
            (Path(tmp) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(doc).encode('utf-8')))
        self.assertEqual(build.recipe_nodes(None), [])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build.recipe_nodes(tmp), [])
            put(tmp, 'PassiveSkills', 4, {'Id': ['a', 'b', 'c', 'd'], 'Name': {'en': ['A', 'B', 'C', 'D'], 'ru': ['А', 'Б', 'В', 'Г']},
                                          'PassiveSkillGraphId': [101, 0, 303, 404]})
            self.assertEqual(build.recipe_nodes(tmp), [])
            put(tmp, 'BlightCraftingResults', 5, {'Id': ['Key1', 'Key2', 'Key3', 'Key4', 'Key5'],
                                                  'PassiveSkill': [2, None, 0, 1, 9]})
            self.assertEqual(build.recipe_nodes(tmp), ['101', '303'])


class HandsTest(unittest.TestCase):
    """Правила рук: таблица catalog/extra/hands.json вместе с тем, что игра знает сама (метки баз, моды, описания свойств)."""

    def test_hand_rules_against_game_data(self):
        import gzip
        bases = {'a': {'class': 'Sceptre', 'tags': ['sceptre', 'onehand']}, 'b': {'class': 'Staff', 'tags': ['staff', 'twohand']},
                 'c': {'class': 'Blade', 'tags': ['blade', 'onehand']}, 'd': {'class': 'Helmet', 'tags': ['helmet', 'armour']},
                 'e': {'class': 'Focus', 'tags': ['focus', 'armour']}}
        rules = {'classes': {'Sceptre': {'hands': ['main', 'off'], 'with': ['Focus'], 'src': ['wiki']},
                             'Staff': {'hands': ['main'], 'with': [], 'src': ['wiki']},
                             'Focus': {'hands': ['off'], 'src': ['wiki']},
                             'Wand': {'hands': ['main'], 'with': ['Orb'], 'src': ['wiki']}},
                 'exceptions': [{'id': 'iop', 'stats': ['can_equip_staff_with_focus'], 'main': 'Staff', 'off': 'Focus'}]}
        mods = {'M1': {'stats': [{'id': 'can_equip_staff_with_focus', 'min': 1, 'max': 1}]}, 'M2': {'stats': [{'id': 'other'}]}}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'dat').mkdir()
            csd = ('description\r\n\t1 can_equip_staff_with_focus\r\n\t1\r\n\t\t# "You can equip a [Focus] while '
                   'wielding a [Staff]\\nSecond line"\r\n\tlang "Russian"\r\n\t1\r\n\t\t# "Фокус"\r\n\r\n')
            (Path(tmp) / 'dat' / 'passive_skill_stat_descriptions.csd.gz').write_bytes(gzip.compress(csd.encode('utf-16')))
            h = build.build_hands(rules, bases, mods, tmp)
        # держат в руках — по меткам баз; правила нет у «Blade» — его называет missing (проверка каталога)
        self.assertEqual((h['held'], h['missing']), (['Blade', 'Focus', 'Sceptre', 'Staff'], ['Blade']))
        self.assertEqual((h['classes']['Staff']['two'], h['classes']['Sceptre']['two']), (True, False))
        self.assertEqual(h['notes'], ['класса «Wand» нет в данных игры', 'у класса «Wand» во второй руке класс без правила «Orb»'])
        ex = h['exceptions'][0]
        self.assertEqual((ex['mods'], ex['lines']), (['M1'], ['You can equip a Focus while wielding a Staff']))
        self.assertEqual(build.build_hands({}, bases), {})

    def test_banned_skills_by_the_kinds_of_the_game(self):
        """Правило bans: умения — по меткам игры у главного умения камня; у патронов арбалета — у выстрела; что срабатывает само — не судим."""
        act = lambda *types, **more: {'active_skill': dict({'types': list(types)}, **more)}       # noqa: E731
        skills = {'Throw': act('Attack', 'Projectile', weapons=['Spear']), 'Ammo': act('Attack', 'CrossbowAmmoSkill'), 'Shot': act('Attack', 'Projectile', weapons=['Crossbow']),
                  'Cry': act('Warcry'), 'CryShot': act('Attack', 'Projectile', 'Triggered'), 'Own': act('Attack', 'Projectile', 'Triggered'), 'Spark': act('Spell', 'Projectile')}
        gem = lambda name, *ids, **more: dict({'name': name, 'type': 'active', 'skills': list(ids)}, **more)     # noqa: E731
        gems = {str(n): g for n, g in enumerate((gem('Throw', 'Throw'), gem('Rounds', 'Ammo', 'Shot'), gem('Cry', 'Cry', 'CryShot'), gem('Own', 'Own'), gem('Spark', 'Spark'),
                                                 gem('Caltrops', 'Throw', type='support'), gem('Empty')))}
        self.assertEqual(build.banned_skills({'types': ['Attack', 'Projectile']}, gems, skills), {'Rounds': ['Crossbow'], 'Throw': ['Spear']})
        self.assertEqual(build.banned_skills({'types': ['Warcry']}, gems, skills), {'Cry': []})
        self.assertEqual((build.banned_skills({}, gems, skills), build.banned_skills({'types': ['Warcry']}, None, None)), ({}, {}))

    def test_hand_rules_that_change_another_place(self):
        """Свойство из нескольких строк — два правила: первая строка («You can wield …») и та, что названа в says («Triple
        Attribute requirements …»), — каждое узнаётся по своей. Строки, класса или метки, которых в данных игры нет, сборка
        не принимает молча."""
        import gzip
        bases = {'a': {'class': 'Mace', 'tags': ['mace', 'onehand', 'weapon']}, 'b': {'class': 'Ring', 'tags': ['ring']}}
        rules = {'classes': {'Mace': {'hands': ['main', 'off'], 'src': ['wiki']}}, 'exceptions': [
            {'id': 'both', 'stats': ['keystone_blood'], 'main': 'Mace', 'off': 'Mace'},
            {'id': 'needs', 'stats': ['keystone_blood'], 'says': 'Triple requirements of Martial Weapons', 'needs': {'times': 3, 'tag': 'weapon'}},
            {'id': 'rings', 'stats': ['no_other_ring'], 'closes': 'Ring'}]}
        csd = ('description\r\n\t1 keystone_blood\r\n\t1\r\n\t\t# "You can wield it in one hand\\nTriple requirements of [Martial] Weapons"\r\n'
               'description\r\n\t1 no_other_ring\r\n\t1\r\n\t\t# "Can\'t use other Rings"\r\n')

        def made(rules):
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / 'dat').mkdir()
                (Path(tmp) / 'dat' / 'passive_skill_stat_descriptions.csd.gz').write_bytes(gzip.compress(csd.encode('utf-16')))
                return build.build_hands(json.loads(json.dumps(rules)), bases, {}, tmp)
        h = made(rules)
        self.assertEqual(({e['id']: e['lines'] for e in h['exceptions']}, h['notes']), ({
            'both': ['You can wield it in one hand'], 'needs': ['Triple requirements of Martial Weapons'], 'rings': ["Can't use other Rings"]}, []))
        rules['exceptions'][1].update(says='Double requirements', needs={'times': 2, 'tag': 'blade'})
        rules['exceptions'][2]['closes'] = 'Amulet'
        h = made(rules)
        self.assertEqual((h['exceptions'][1]['lines'], h['notes']), ([], [
            'исключение «needs»: метки «blade» нет ни у одной базы', 'исключение «needs»: строки «Double requirements» нет в данных игры',
            'исключение «rings»: класса «Amulet» нет в данных игры']))


class GameTablesTest(unittest.TestCase):
    """Таблицы игры на языках клиента (catalog/dat_pack.py) -> тексты лога и названия зон."""

    def test_pack_and_log_text(self):
        import dat_pack
        import gzip
        by_lang = {
            'en': [{'Id': 'AsalaDone', 'Text': 'It is done.', 'NPCs': [0]}, {'Id': 'Mute', 'Text': '', 'NPCs': []}],
            'ru': [{'Id': 'AsalaDone', 'Text': 'Дело сделано.', 'NPCs': [0]}, {'Id': 'Mute', 'Text': '', 'NPCs': []}]}
        audio = dat_pack.pack_table('NPCTextAudio', by_lang, ['Id', 'Text', 'NPCs'])
        # код и говорящие — общие для всех языков, текст — по языкам
        self.assertEqual(audio['columns']['Id'], ['AsalaDone', 'Mute'])
        self.assertEqual(audio['columns']['Text']['ru'], ['Дело сделано.', ''])
        npcs = dat_pack.pack_table('NPCs', {'en': [{'Id': 'N/Asala', 'Name': 'Sekhema Asala'}],
                                            'ru': [{'Id': 'N/Asala', 'Name': 'Сехема Асала'}]}, ['Id', 'Name'])
        backend = dat_pack.pack_table('BackendErrors', {
            'en': [{'Id': 'LevelUp', 'Text': '{0} ({1}) is now level {2}'}, {'Id': 'Other', 'Text': 'x'}],
            'ru': [{'Id': 'LevelUp', 'Text': '{0} ({1}) достигает {2} уровня'}, {'Id': 'Other', 'Text': 'y'}]}, ['Id', 'Text'])
        areas = dat_pack.pack_table('WorldAreas', {'en': [{'Id': 'G1_1', 'Name': 'The Riverbank'}],
                                                   'ru': [{'Id': 'G1_1', 'Name': 'Берег реки'}]}, ['Id', 'Name'])
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            for name, tab in (('NPCTextAudio', audio), ('NPCs', npcs), ('BackendErrors', backend), ('WorldAreas', areas)):
                (Path(d) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            log = build.build_log_text(d)
            names = build.build_area_names(d)
        self.assertEqual(sorted(log), ['en', 'ru'])
        self.assertEqual(log['ru'], {'npc': ['Сехема Асала'], 'say': {'AsalaDone': ['Дело сделано.', 0]},
                                     'msg': {'LevelUp': '{0} ({1}) достигает {2} уровня'}})
        self.assertEqual(names['ru'], {'G1_1': 'Берег реки'})
        # описания свойств игры: шаблоны по языкам, разметка снята, упрощённого китайского нет
        csd = ('description\r\n\t1 base_cold_damage_resistance_%\r\n\t1\r\n'
               '\t\t# "{0:+d}% to [Resistances|Cold Resistance]"\r\n'
               '\tlang "Simplified Chinese"\r\n\t1\r\n\t\t# "[Resistances|冰霜抗性] {0:+d}%"\r\n'
               '\tlang "Russian"\r\n\t2\r\n\t\t1|# "{0:+d}% к сопротивлению [Resistances|холоду]"\r\n'
               '\t\t#|-1 "{0}% к сопротивлению холоду" negate 1\r\n'
               'no_description dummy_stat\r\n')
        self.assertEqual(build.parse_csd(csd), [(('base_cold_damage_resistance_%',), {
            'en': ['{0:+d}% to Cold Resistance'],
            'ru': ['{0:+d}% к сопротивлению холоду', '{0}% к сопротивлению холоду']})])
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            (Path(d) / 'dat' / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(csd.encode('utf-16')))
            self.assertEqual(build.build_stat_lines(d)['ru']['base_cold_damage_resistance_%'][0],
                             '{0:+d}% к сопротивлению холоду')
        # без папки dat частей нет — каталог собирается как раньше
        self.assertEqual((build.build_log_text(None), build.build_area_names(None)), ({}, {}))

    def test_names_for_pages(self):
        """Названия из игры для страницы на другом языке: по английскому названию, без разметки клиента; одно
        английское название с разными переводами — самый частый; узлы дерева — по id узла."""
        import dat_pack
        import gzip
        bases = dat_pack.pack_table('BaseItemTypes', {
            'en': [{'Id': 'A', 'Name': 'Rattling Sceptre'}, {'Id': 'B', 'Name': 'Frost Bomb'}, {'Id': 'C', 'Name': 'Same'}],
            'ru': [{'Id': 'A', 'Name': 'Гремящий скипетр'}, {'Id': 'B', 'Name': 'Морозная бомба'}, {'Id': 'C', 'Name': 'Same'}],
            'de': [{'Id': 'A', 'Name': 'Rasselndes Zepter'}, {'Id': 'B', 'Name': '<size:37>{Frostbombe}'}, {'Id': 'C', 'Name': 'Same'}]},
            ['Id', 'Name'])
        monsters = dat_pack.pack_table('MonsterVarieties', {
            'en': [{'Id': 'M1', 'Name': 'Zombie'}, {'Id': 'M2', 'Name': 'Zombie'}, {'Id': 'M3', 'Name': 'Zombie'}],
            'ru': [{'Id': 'M1', 'Name': 'Зомби'}, {'Id': 'M2', 'Name': 'Зомби'}, {'Id': 'M3', 'Name': 'Зомби'}],
            'de': [{'Id': 'M1', 'Name': 'Zombie'}, {'Id': 'M2', 'Name': 'Untoter'}, {'Id': 'M3', 'Name': 'Untoter'}]}, ['Id', 'Name'])
        passives = dat_pack.pack_table('PassiveSkills', {
            'en': [{'Id': 'fire37', 'Name': 'Volcanic Skin', 'PassiveSkillGraphId': 5},
                   {'Id': 'jewel1', 'Name': 'Jewel Socket', 'PassiveSkillGraphId': 6}],
            'ru': [{'Id': 'fire37', 'Name': 'Вулканическая кожа', 'PassiveSkillGraphId': 5},
                   {'Id': 'jewel1', 'Name': 'Гнездо для [Jewel|самоцвета]', 'PassiveSkillGraphId': 6}],
            'de': [{'Id': 'fire37', 'Name': 'Vulkanische Haut', 'PassiveSkillGraphId': 5},
                   {'Id': 'jewel1', 'Name': '[Jewel|Juwelen]fassung', 'PassiveSkillGraphId': 6}]}, ['Id', 'Name', 'PassiveSkillGraphId'])
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            for name, tab in (('BaseItemTypes', bases), ('MonsterVarieties', monsters), ('PassiveSkills', passives)):
                (Path(d) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            names = build.build_names(d)
        # английского нет — это само название; русский есть: план пишет названия по-своему (узел, взятый на карте, —
        # английским), а русская страница показывает название игры
        self.assertEqual(sorted(names), ['de', 'ru'])
        self.assertEqual(names['de']['names'], {'Rattling Sceptre': 'Rasselndes Zepter', 'Frost Bomb': 'Frostbombe',
                                                'Zombie': 'Untoter', 'Volcanic Skin': 'Vulkanische Haut',
                                                'Jewel Socket': 'Juwelenfassung'})
        # ссылка клиента на понятие игры («[Jewel|Juwelen]») — словом, как его показывает игра
        self.assertEqual(names['de']['nodes'], {'fire37': 'Vulkanische Haut', 'jewel1': 'Juwelenfassung'})
        self.assertEqual(names['ru']['nodes'], {'fire37': 'Вулканическая кожа', 'jewel1': 'Гнездо для самоцвета'})
        self.assertEqual(names['ru']['names']['Rattling Sceptre'], 'Гремящий скипетр')
        self.assertEqual(build.plain_name('<size:37>{ระเบิดน้ำแข็ง} '), 'ระเบิดน้ำแข็ง')
        self.assertEqual(build.plain_name('Lanzar al\xa0recibir daño'), 'Lanzar al recibir daño')
        # турецкий клиент: у названия две формы — обычная (название) и притяжательная (в составном имени предмета);
        # склеивать их нельзя («YüzüğüYüzük»)
        self.assertEqual(build.plain_name('<if:possessive>{Yakut Yüzüğü}<else>{Yakut Yüzük}'), 'Yakut Yüzük')
        self.assertEqual(build.possessive_name('<if:possessive>{Yakut Yüzüğü}<else>{Yakut Yüzük}'), 'Yakut Yüzüğü')
        self.assertIsNone(build.possessive_name('Yakut Yüzük'))
        self.assertIsNone(build.possessive_name(None))

    def test_names_of_map_marks(self):
        """Метки карты мира (MapPins) дополняют названия: чего нет в других таблицах — названо, как на карте; что там есть,
        остаётся прежним, сколько бы меток ни писали его иначе («Les Abysses» — «Abysse»); метки, которую клиент сам оставил
        английской, в каталоге нет."""
        import dat_pack
        import gzip
        cols = ['Id', 'Name']
        rows = lambda *names: [{'Id': 'X%d' % i, 'Name': n} for i, n in enumerate(names)]      # noqa: E731
        zones = dat_pack.pack_table('WorldAreas', {'en': rows('Abyss', 'Clearfell'), 'fr': rows('Les Abysses', 'Clearfell')}, cols)
        marks = dat_pack.pack_table('MapPins', {
            'en': rows('Abyss', 'Abyss', 'Abyss', 'Dread Crab', 'Dread Crab', 'Dread Crab', 'Clearfell', 'Chained Beast', ''),
            'fr': rows('Abysse', 'Abysse', 'Abysse', 'Crabe', 'Crabe de la Terreur', 'Crabe de la Terreur', 'Bois défriché',
                       'Chained Beast', '')}, cols)
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            for name, tab in (('WorldAreas', zones), ('MapPins', marks)):
                (Path(d) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            with_marks = build.build_names(d)
            (Path(d) / 'dat' / 'MapPins.json.gz').unlink()
            without = build.build_names(d)
        self.assertEqual(without, {'fr': {'names': {'Abyss': 'Les Abysses'}, 'nodes': {}, 'marks': {}}})
        # слова самой карты — своим списком: метку справочника маршрута зовут по нему, и та, что на карте осталась английской, — в нём
        self.assertEqual(with_marks, {'fr': {'names': {'Abyss': 'Les Abysses', 'Clearfell': 'Bois défriché',
                                                       'Dread Crab': 'Crabe de la Terreur'}, 'nodes': {},
                                             'marks': {'Abyss': 'Abysse', 'Chained Beast': 'Chained Beast', 'Clearfell': 'Bois défriché',
                                                       'Dread Crab': 'Crabe de la Terreur'}}})
        self.assertEqual(list(with_marks['fr']['names']), sorted(with_marks['fr']['names']))      # порядок — по алфавиту, как прежде

    def test_words_of_the_map(self):
        """Слово метки, когда меток с одним английским словом несколько: самое частое, а поровну — переведённое. Механика, которой на
        карте нет (MARK_ROWS), — словом словаря игры; метка с тем же словом была бы главнее."""
        col = lambda *rows: {'columns': {'Id': [r[0] for r in rows], 'Name': {'en': [r[1] for r in rows], 'fr': [r[2] for r in rows]}}}  # noqa: E731
        pins = col(('a', 'Vaal Beacon', 'Phare vaal'), ('b', 'Vaal Beacon', 'Phare'), ('c', 'Vaal Beacon', 'Phare vaal'),
                   ('d', 'The Undercroft', 'The Undercroft'), ('e', 'The Undercroft', 'La Crypte'), ('f', '[DNT] x', 'y'), ('g', 'Empty', ''))
        terms = {'columns': {'Id': ['Shrine', 'Power'], 'Term': {'en': ['Shrine', 'Power'], 'fr': ['[Shrine|Autel]', 'Puissance']}}}
        self.assertEqual(build.mark_words({'MapPins': pins, 'KeywordPopups': terms}, 'fr'),
                         {'Shrine': 'Autel', 'The Undercroft': 'La Crypte', 'Vaal Beacon': 'Phare vaal'})
        own = col(('a', 'Shrine', 'Sanctuaire'))
        self.assertEqual(build.mark_words({'MapPins': own, 'KeywordPopups': terms}, 'fr'), {'Shrine': 'Sanctuaire'})
        self.assertEqual((build.mark_words({'MapPins': own}, 'de'), build.mark_words({}, 'fr')), ({}, {}))

    def test_names_of_mechanics_by_row(self):
        """Механики и Восхождение — строки таблиц по Id (NAME_ROWS): остального из этих таблиц («Power», второй сундук с тем же
        английским именем) в каталоге нет; своё слово строка даёт, только когда названия нет ни в других таблицах, ни у меток;
        таблица, которой нет на языке («Ascendancy» по-турецки), заменяется следующей; таблиц нет — каталог прежний."""
        import dat_pack
        import gzip
        table = lambda name, col, ids, **langs: dat_pack.pack_table(                          # noqa: E731
            name, {lang: [{'Id': i, col: n} for i, n in zip(ids, names)] for lang, names in langs.items()}, ['Id', col])
        old = [table('ClientStrings', 'Text', ['A', 'B'], en=['Expedition', 'x'], fr=['Expédition', 'y'], tr=['Expedition', 'z']),
               table('MapPins', 'Name', ['P'], en=['Breach'], fr=['Brèche'], tr=['Breach'])]
        new = [table('Chests', 'Name', ['Metadata/Chests/StrongBoxes/Arcanist', 'Metadata/Chests/StrongBoxes/BasicStrongbox', 'T'],
                     en=['Strongbox', 'Strongbox', 'Test'], fr=['Coffre', 'Coffre-fort', 'Essai'], tr=['Sandık', 'Kasa', 'Deneme']),
               table('KeywordPopups', 'Term', ['Power', 'RogueExile', 'ContainsBreach', 'ContainsExpedition', 'Strongbox'],
                     en=['Power', 'Rogue Exile', 'Breach', 'Expedition', 'Strongbox'],
                     fr=['Puissance', '[RogueExile|Exilé renégat]', 'Faille', 'Fouille', 'Coffres-forts'],
                     tr=['Güç', 'Haydut Sürgün', 'Yarık', 'Expedition', 'Kasalar']),
               table('PassiveSkillStatCategories', 'Name', ['Ascendancy'], en=['Ascendancy'], fr=['Ascendance']),
               table('ShopTag', 'Name', ['AscendancyTheme', 'Shoes'], en=['Ascendancy', 'Shoes'], fr=['Ascendance', 'Chaussures'],
                     tr=['Yükseliş', 'Ayakkabı'])]
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            seen = []
            for tables in (old, new):
                for tab in tables:
                    (Path(d) / 'dat' / (tab['table'] + '.json.gz')).write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
                seen.append({lang: x['names'] for lang, x in build.build_names(d).items()})
        self.assertEqual(seen[0], {'fr': {'Breach': 'Brèche', 'Expedition': 'Expédition'}, 'tr': {}})
        self.assertEqual(seen[1], {
            'fr': {'Ascendancy': 'Ascendance', 'Breach': 'Brèche', 'Expedition': 'Expédition', 'Rogue Exile': 'Exilé renégat',
                   'Strongbox': 'Coffre-fort'},
            # «Expedition» по-турецки английским оставили обе таблицы — в каталоге его нет, на странице останется слово клиента
            'tr': {'Ascendancy': 'Yükseliş', 'Breach': 'Yarık', 'Rogue Exile': 'Haydut Sürgün', 'Strongbox': 'Kasa'}})
        self.assertEqual(list(seen[1]['fr']), sorted(seen[1]['fr']))

    def test_ui_word_first_translated(self):
        """Слово интерфейса — первая из строк с одним английским текстом, которую клиент языка перевёл: турецкий
        клиент игры 1.0 пишет окно раскрытия по-английски («The Well of Souls»), а сам колодец в мире — «Ruhlar
        Çukuru»; у прочих языков первая строка переведена — она и берётся; не переведена ни одна — первая как есть."""
        well, reveal = build.UI_STRINGS['well'], build.UI_STRINGS['reveal']
        en = {'UnveilingUITitle': 'The Well of Souls', 'AbyssWellInteractableText': 'The Well of Souls',
              'UnveilingWindowUnveilButton': 'Reveal'}
        tr = dict(en, AbyssWellInteractableText='Ruhlar Çukuru')
        ru = {'UnveilingUITitle': 'Колодец душ', 'AbyssWellInteractableText': 'Колодец душ',
              'UnveilingWindowUnveilButton': 'Раскрыть'}
        self.assertEqual((build.ui_word(tr, en, well), build.ui_word(tr, en, reveal)), ('Ruhlar Çukuru', 'Reveal'))
        self.assertEqual((build.ui_word(ru, en, well), build.ui_word(ru, en, reveal)), ('Колодец душ', 'Раскрыть'))
        self.assertEqual(build.ui_word(en, en, well), 'The Well of Souls')
        self.assertEqual(build.ui_word({}, en, well), '')


def base(name, cls, tags, domain='item', implicits=(), state='released'):
    return {'name': name, 'item_class': cls, 'tags': list(tags), 'domain': domain, 'implicits': list(implicits),
            'release_state': state, 'drop_level': 20, 'requirements': {}, 'properties': {},
            'visual_identity': {'dds_file': 'Art/2DItems/Jewels/%s.dds' % name.replace(' ', '')}}


def jmod(name, stats, on, gen='prefix', kind='Kind', domain='misc', tags=()):
    return dict(mod(name, 1, stats, on, gen=gen, kind=kind, domain=domain), implicit_tags=list(tags))


# Самоцветы на маленьких данных того же вида, что в выгрузке игры: Сапфир (intjewel), Утерянный сапфир (свой радиус),
# кольцо — снаряжение, сфера — не снаряжение.
J_ITEMS = {
    'Metadata/Items/Rings/Ring1': base('Iron Ring', 'Ring', ['ring', 'default']),
    'Metadata/Items/Jewels/JewelInt': base('Sapphire', 'Jewel', ['jewel', 'intjewel', 'default'], domain='misc'),
    'Metadata/Items/Jewels/JewelDex': base('Emerald', 'Jewel', ['jewel', 'dexjewel', 'default'], domain='misc'),
    'Metadata/Items/Jewels/JewelRadiusInt': base('Time-Lost Sapphire', 'Jewel', ['jewel', 'int_radius_jewel', 'radius_jewel',
                                                                                 'default'], domain='misc',
                                                 implicits=['JewelRadiusImplicit']),
    'Metadata/Items/Currency/CurrencyCorrupt': dict(base('Vaal Orb', 'StackableCurrency', ['currency'], domain='misc'),
                                                    drop_level=35),
    'Metadata/Items/Currency/JewelCatalyst': dict(base('Refined Tul\'s Catalyst', 'StackableCurrency', ['currency'],
                                                       domain='misc'), drop_level=50),
    'Metadata/Items/Currency/Emotion1': base('Diluted Liquid Guilt', 'StackableCurrency', ['currency'], domain='misc'),
}
J_TEXTS = {}
J_FORMATS = {}
J_CONDS = {}
J_TEXTS.update(build.build_stat_texts([
    {'ids': ['cold_damage_+%'], 'English': [
        {'format': ['#'], 'string': '{0}% increased [Cold] Damage', 'condition': [{'min': 1, 'max': None}]},
        {'format': ['#'], 'string': '{0}% reduced [Cold] Damage', 'condition': [{'min': None, 'max': -1}]}]},
    text(['recover_life_on_kill'], (['#'], 'Recover {0}% of maximum Life on Kill')),
    {'ids': ['local_jewel_display_radius_change'], 'English': [
        {'format': ['ignore'], 'string': 'Upgrades Radius to Medium', 'condition': [{'min': 1, 'max': 1}]},
        {'format': ['ignore'], 'string': 'Upgrades Radius to Large', 'condition': [{'min': 2, 'max': 2}]},
        {'format': ['ignore'], 'string': 'Upgrades Radius to Very Large', 'condition': [{'min': 3, 'max': 3}]}]},
    text(['local_suffix_effect'], (['#'], '{0}% increased Effect of Suffixes')),
    {'ids': ['local_jewel_small_passive_in_radius_effect_+%'], 'English': [
        {'format': ['#'], 'string': '{0}% increased Effect of Small Passive Skills in Radius',
         'condition': [{'min': 1, 'max': None}]},
        {'format': ['#'], 'string': '{0}% reduced Effect of Small Passive Skills in Radius',
         'condition': [{'min': None, 'max': -1}], 'index_handlers': [['negate']]}]},
    text(['local_prefixes_allowed'], (['+#'], '{0} Prefix Modifier allowed')),
    text(['local_suffixes_allowed'], (['+#'], '{0} Suffix Modifier allowed')),
    text(['additional_strength'], (['+#'], '{0} to [Strength|Strength]')),
    text(['spell_damage_+%'], (['#'], '{0}% increased [Spell] Damage')),
], J_FORMATS, J_CONDS))
J_MODS = {
    'RingCold': mod('Chilled', 1, [('cold_damage_+%', 10, 20)], [('ring', 1), ('default', 0)], kind='ColdDamagePercentage'),
    'JewelCold': jmod('Chilling', [('cold_damage_+%', 5, 15)], [('intjewel', 1), ('default', 0)], kind='ColdDamagePercentage',
                      tags=['damage', 'cold']),
    'JewelRadiusCold': jmod('Chilling', [('cold_damage_+%', 1, 2)], [('int_radius_jewel', 1), ('default', 0)],
                            kind='ColdDamagePercentage', tags=['damage', 'cold']),
    'JewelLifeOnKill': jmod('of Life', [('recover_life_on_kill', 1, 2)], [('intjewel', 1), ('default', 0)], gen='suffix',
                            kind='LifeOnKill', tags=['life']),
    'JewelRadiusMedium': jmod('Greater', [('local_jewel_effect_base_radius', 150, 150), ('local_jewel_display_radius_change', 1, 1)],
                              [('radius_jewel', 1), ('default', 0)], kind='JewelRadiusLargerRadius'),
    'JewelRadiusLarge': jmod('Grand', [('local_jewel_effect_base_radius', 300, 300), ('local_jewel_display_radius_change', 2, 2)],
                             [('radius_jewel', 1), ('default', 0)], kind='JewelRadiusLargerRadius'),
    'CraftedRadiusVeryLarge': jmod('', [('local_jewel_effect_base_radius', 500, 500), ('local_jewel_display_radius_change', 3, 3)],
                                   [('default', 0)], kind='JewelRadiusLargerRadius'),
    # игра 1.0: большой радиус и в цену — малые умения в радиусе слабее (свойство в две строки, −25 пишется «25% reduced»)
    'JewelRadiusLargeWeaker': jmod('Grand', [('local_jewel_effect_base_radius', 300, 300), ('local_jewel_display_radius_change', 2, 2),
                                             ('local_jewel_small_passive_in_radius_effect_+%', -25, -25)],
                                   [('radius_jewel', 1), ('default', 0)], kind='JewelRadiusLargerRadiusTwo'),
    'CraftedSuffixEffect': jmod('', [('local_suffix_effect', 40, 60)], [('default', 0)], kind='LocalSuffixEffect'),
    'CraftedSuffixAllowed': jmod('', [('local_prefixes_allowed', 0, 0), ('local_suffixes_allowed', 1, 1)], [('default', 0)],
                                 kind='PrefixSuffixAllowed'),
    'CraftedRadiusCold': jmod('', [('cold_damage_+%', 3, 4)], [('default', 0)], gen='suffix', kind='ColdDamagePercentage'),
    'AbyssJewelSpell': jmod('Lightless', [('spell_damage_+%', 4, 8)], [('intjewel', 1)], domain='desecrated',
                            kind='HybridAbyssSpell', tags=['caster', 'damage']),
    'AbyssRadiusCold': jmod('Lightless', [('cold_damage_+%', 1, 1)], [('int_radius_jewel', 1)], domain='desecrated',
                            kind='HybridAbyssRadiusCold', tags=['cold']),
    'CorruptionJewelStrength1': jmod('', [('additional_strength', 4, 6)], [('default', 1)], gen='corrupted', kind='Strength'),
    'CorruptionUpgradeJewelStrength1': jmod('', [('additional_strength', 14, 16)], [('default', 1)], gen='unique',
                                            domain='item', kind='Strength'),
    'JewelRadiusImplicit': jmod('', [('local_jewel_effect_base_radius', 1000, 1000)], [], gen='unique',
                                kind='JewelEffectBaseRadius'),
}
J_WRAPS = {'small': 'Small Passive Skills in Radius also grant {0}', 'notable': 'Notable Passive Skills in Radius also grant {0}'}
J_REFS = build.trade_refs('\n'.join(json.dumps(x) for x in (
    {'ref': 'Small Passive Skills in Radius also grant #% increased Cold Damage', 'trade': {'ids': {'explicit': ['e.1']}}},
    {'ref': 'Notable Passive Skills in Radius also grant #% increased Cold Damage',
     'trade': {'ids': {'desecrated': ['d.1'], 'crafted': ['c.1']}}})))


class GemNamesTest(unittest.TestCase):
    """Имя камня на языке клиента, когда одно английское название — у нескольких записей игры (gem_names): его даёт запись,
    которую видит игрок. До 23.12.2026 побеждала просто последняя, и «Кратер» по-русски был «Crater»: так русская таблица
    зовёт умение, которое этот камень поддержки вызывает."""
    GEMS = {'SupportCrater': {'name': 'Crater', 'level': 3}, 'TriggeredCrater': {'name': 'Crater', 'level': 0},
            'Leylines': {'name': 'Leylines', 'level': 0}, 'AscendancyLeylines': {'name': 'Leylines', 'level': 0, 'ascendancy': 'X'},
            'Parry': {'name': 'Parry', 'level': 0}, 'MeleeParry': {'name': 'Parry', 'level': 0},
            'NewDash': {'name': 'Dash', 'level': 5}, 'OldDash': {'name': 'Dash', 'level': 7}}

    def names(self, *rows, granted=()):
        """(имена, имена остальных записей) по строкам [(код, местное имя)] — одни и те же, в каком порядке строки ни стоят."""
        rows = [('Metadata/Items/Gems/' + code, local) for code, local in rows]
        got = [build.gem_names(self.GEMS, dict(x), granted) for x in (rows, rows[::-1])]
        self.assertEqual(got[0], got[1])
        return got[0]

    def test_the_gem_a_player_cuts_gives_the_name(self):
        self.assertEqual(self.names(('SupportCrater', 'Кратер'), ('TriggeredCrater', 'Crater')), ({'Crater': 'Кратер'}, {}))
        # и когда клиент оставил английским сам камень, а перевёл вызванное умение: имя второй записи — только для чтения копии
        self.assertEqual(self.names(('SupportCrater', 'Crater'), ('TriggeredCrater', 'หลุม')), ({'Crater': 'Crater'}, {'Crater': ['หลุม']}))

    def test_then_a_skill_of_an_ascendancy_or_an_item(self):
        self.assertEqual(self.names(('Leylines', 'Lignes telluriques'), ('AscendancyLeylines', 'Leylines')),
                         ({'Leylines': 'Leylines'}, {'Leylines': ['Lignes telluriques']}))
        self.assertEqual(self.names(('Parry', 'Parade'), ('MeleeParry', 'Parer'), granted={'Parry'}), ({'Parry': 'Parade'}, {'Parry': ['Parer']}))

    def test_then_the_translated_one(self):
        self.assertEqual(self.names(('Parry', 'Парирование'), ('MeleeParry', 'Parry')), ({'Parry': 'Парирование'}, {}))

    def test_of_equals_the_last_as_before(self):
        rows = {'A/NewDash': 'Finta', 'A/OldDash': 'Arremetida'}
        self.assertEqual(build.gem_names(self.GEMS, rows), ({'Dash': 'Arremetida'}, {'Dash': ['Finta']}))

    def test_words_as_the_client_shows_them(self):
        self.assertEqual(self.names(('SupportCrater', '<size:37>{หลุม}'), ('Unknown', 'x'), ('Parry', ''), ('MeleeParry', None)),
                         ({'Crater': 'หลุม'}, {}))

    def test_the_layer(self):
        """Слой языка: имена — в gems, имена остальных записей — в gemsOther, и только там, где они есть."""
        import dat_pack
        import gzip
        rows = {'en': ('Crater', 'Crater', 'Parry', 'Parry'), 'ru': ('Кратер', 'Crater', 'Парирование', 'Parry'),
                'th': ('Crater', 'หลุม', 'แพรี่', 'ปัด')}
        codes = ('SupportCrater', 'TriggeredCrater', 'Parry', 'MeleeParry')
        tabs = {'BaseItemTypes': dat_pack.pack_table('BaseItemTypes', {
            lang: [{'Id': 'Metadata/Items/Gems/' + c, 'Name': n} for c, n in zip(codes, names)] for lang, names in rows.items()}, ['Id', 'Name'])}
        for name, cols in (('ClientStrings', ['Id', 'Text']), ('ItemClasses', ['Id', 'Name']), ('Characters', ['Name']),
                           ('Ascendancy', ['Name']), ('PassiveSkills', ['Id', 'Name', 'PassiveSkillGraphId'])):
            tabs[name] = dat_pack.pack_table(name, {lang: [{c: 'x' if c in ('Id', 'PassiveSkillGraphId') else lang for c in cols}] for lang in rows}, cols)
        # и базы: имена — в bases, имена остальных записей — в basesOther, и тоже только там, где они есть
        for lang, said in (('en', ('Buckler', 'Buckler')), ('ru', ('Баклер', 'Щиток')), ('th', ('โล่', 'โล่'))):
            cols = tabs['BaseItemTypes']['columns']
            cols['Name'][lang] = list(build.dat_column(tabs['BaseItemTypes'], 'Name', lang)) + list(said)
        cols['Id'] = list(cols['Id']) + ['Metadata/Items/Buckler1', 'Metadata/Items/BucklerUnique1']
        cat = {'bases': {'Buckler1': {'name': 'Buckler', 'grants': ['Parry'], 'drop': 'n'}, 'BucklerUnique1': {'name': 'Buckler', 'drop': 'd'}},
               'gems': self.GEMS, 'mods': {}, 'lang': {}}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            for name, tab in tabs.items():
                (Path(d) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            layers = build.build_client_layers(d, cat, [((), {})], {}, [])
        self.assertEqual({lang: x['gems'] for lang, x in layers.items()},
                         {'en': {'Crater': 'Crater', 'Parry': 'Parry'}, 'ru': {'Crater': 'Кратер', 'Parry': 'Парирование'},
                          'th': {'Crater': 'Crater', 'Parry': 'แพรี่'}})
        self.assertEqual({lang: x.get('gemsOther') for lang, x in layers.items()},
                         {'en': None, 'ru': None, 'th': {'Crater': ['หลุม'], 'Parry': ['ปัด']}})
        self.assertEqual({lang: (x['bases'], x.get('basesOther')) for lang, x in layers.items()},
                         {'en': ({'Buckler': 'Buckler'}, None), 'ru': ({'Buckler': 'Баклер'}, {'Buckler': {'Щиток': ['BucklerUnique1']}}),
                          'th': ({'Buckler': 'โล่'}, None)})


class BaseNamesTest(unittest.TestCase):
    """Имя базы на языке клиента, когда одно английское название — у нескольких записей игры (base_names): его даёт запись, что падает.
    До 24.12.2026 побеждала последняя, и план звал «Храмовый скипетр» «Скипетром святыни»: так игра зовёт запись под один уникальный
    предмет."""

    def names(self, *rows):
        """Ответ base_names на строки (запись, английское название, признак выпадения, местное имя) — в этом порядке."""
        bases = {rid: dict({'name': en}, **({'drop': drop} if drop else {})) for rid, en, drop, _local in rows}
        return build.base_names(bases, {'Metadata/Items/' + rid: local for rid, _en, _drop, local in rows})

    def test_the_one_that_falls_gives_the_name(self):
        a, b = ('Sceptre6a', 'Shrine Sceptre', 'n', 'Храмовый скипетр'), ('SceptreUnique1', 'Shrine Sceptre', 'd', 'Скипетр святыни')
        for rows in ((a, b), (b, a)):
            self.assertEqual(self.names(*rows), ({'Shrine Sceptre': 'Храмовый скипетр'}, {},
                                                 {'Shrine Sceptre': {'Скипетр святыни': ['SceptreUnique1']}}))
        # порядок — basepick.FALLS: особым путём — раньше записи без отметки, та — раньше базы, которой не получить
        for best, other in (('n', 'r'), ('r', None), (None, 'd')):
            for rows in ((('A', 'X', best, 'Имя'), ('B', 'X', other, 'Другое')), (('B', 'X', other, 'Другое'), ('A', 'X', best, 'Имя'))):
                self.assertEqual(self.names(*rows), ({'X': 'Имя'}, {}, {'X': {'Другое': ['B']}}), (best, other))

    def test_of_several_that_fall(self):
        """Самое частое из имён, из равных — первой записи: её показывает плитка (basepick.named)."""
        self.assertEqual(self.names(('A', 'X', 'n', 'Раз'), ('B', 'X', 'n', 'Два'), ('C', 'X', 'n', 'Два')),
                         ({'X': 'Два'}, {}, {'X': {'Раз': ['A']}}))
        self.assertEqual(self.names(('A', 'X', 'n', 'Раз'), ('B', 'X', 'n', 'Два'), ('C', 'X', 'd', 'Два')),
                         ({'X': 'Раз'}, {}, {'X': {'Два': ['B', 'C']}}))

    def test_made_of_the_one_that_falls(self):
        """Сделанная база не падает: имя — у сделанной из падающей. «Boots4Cruel…» — не «Boots4…» с хвостом."""
        plain = (('Boots4Cruel', 'Studded Boots', 'd', '鋲付きのブーツ'), ('Boots4', 'Studded Boots', 'n', 'スタッドブーツ'))
        made = (('Boots4CruelVerisium', 'Runeforged Studded Boots', None, 'ルーンの鋲付きのブーツ'),
                ('Boots4Verisium', 'Runeforged Studded Boots', None, 'ルーンのスタッドブーツ'))
        for rows in (plain + made, made + plain, plain[::-1] + made[::-1]):
            main, _forms, other = self.names(*rows)
            self.assertEqual(main, {'Studded Boots': 'スタッドブーツ', 'Runeforged Studded Boots': 'ルーンのスタッドブーツ'})
            self.assertEqual(other['Runeforged Studded Boots'], {'ルーンの鋲付きのブーツ': ['Boots4CruelVerisium']})
        # самой базы нет или сделана не из неё — как у любых других: первая
        self.assertEqual(self.names(*made)[0], {'Runeforged Studded Boots': 'ルーンの鋲付きのブーツ'})
        self.assertEqual(self.names(('Boots4', 'Studded Boots', 'n', 'スタッドブーツ'), ('Z1', 'Runeforged Studded Boots', None, 'い'),
                                    ('Z2', 'Runeforged Studded Boots', None, 'ろ'))[0]['Runeforged Studded Boots'], 'い')

    def test_form_of_a_magic_name(self):
        """Турецкая притяжательная форма — у той записи, что даёт имя; своя форма другой записи — среди её имён, без записей."""
        both = lambda form, name: '<if:possessive>{%s}<else>{%s}' % (form, name)            # noqa: E731
        self.assertEqual(self.names(('A', 'Ring', 'n', both('Yüzüğü', 'Yüzük'))), ({'Ring': 'Yüzük'}, {'Ring': 'Yüzüğü'}, {}))
        self.assertEqual(self.names(('A', 'Ring', 'n', both('Yüzük', 'Yüzük'))), ({'Ring': 'Yüzük'}, {}, {}))
        self.assertEqual(self.names(('B', 'Ring', 'd', both('Halkası', 'Halka')), ('A', 'Ring', 'n', both('Yüzüğü', 'Yüzük'))),
                         ({'Ring': 'Yüzük'}, {'Ring': 'Yüzüğü'}, {'Ring': {'Halka': ['B'], 'Halkası': []}}))

    def test_words_as_the_client_shows_them(self):
        """Разметки клиента в имени нет; записи без имени на этом языке не в счёт, даже когда падает именно такая."""
        self.assertEqual(self.names(('A', 'X', 'n', '<size:37>{หลุม}'), ('B', 'X', 'n', None), ('C', 'Y', 'n', ''), ('D', 'Z', None, 'z')),
                         ({'X': 'หลุม', 'Z': 'z'}, {}, {}))
        self.assertEqual(self.names(('A', 'X', 'n', None), ('B', 'X', 'd', 'Имя')), ({'X': 'Имя'}, {}, {}))
        # путь базы в каталоге — без приставки игры, а у старых записей — с ней и в другом регистре
        self.assertEqual(build.base_names({'Metadata/items/Swords/Old1': {'name': 'X', 'drop': 'n'}}, {'Metadata/Items/Swords/Old1': 'Имя'})[0],
                         {'X': 'Имя'})

    def test_the_table_of_names_says_the_same(self):
        """Таблица названий зовёт базу тем же именем, что слой; другую вещь с тем же английским названием не трогает."""
        layers = {'ru': {'bases': {'Shrine Sceptre': 'Храмовый скипетр', 'Ring': 'Ring', 'Boots': 'Сапоги'},
                         'basesOther': {'Shrine Sceptre': {'Скипетр святыни': ['B']}, 'Boots': {'Ботинки': ['C']}}}}
        names = {'ru': {'names': {'Shrine Sceptre': 'Скипетр святыни', 'Ring': 'Кольцо', 'Boots': 'Поступь', 'Zz': 'Зз'}, 'nodes': {}},
                 'xx': {'names': {'Shrine Sceptre': 'x'}, 'nodes': {}}}
        build.one_base_name(names, layers)
        self.assertEqual(names, {'ru': {'names': {'Shrine Sceptre': 'Храмовый скипетр', 'Ring': 'Кольцо', 'Boots': 'Поступь', 'Zz': 'Зз'}, 'nodes': {}},
                                 'xx': {'names': {'Shrine Sceptre': 'x'}, 'nodes': {}}})


class ItemSkillNamesTest(unittest.TestCase):
    """Умение, которое даёт предмет, зовётся именем умения (name_item_skills): его клиент пишет в строке «Дарует умение». Имя камня того же
    умения бывает другим или остаётся английским: «Lightless Stalker» и «Бессветный охотник»."""
    #        код: (вид, уровень, восхождение, код умения, имена камня en / ru / de, имена умения en / ru / de)
    ROWS = {'Stalker': (None, 0, None, 'stalker', ('Lightless Stalker', 'Lightless Stalker', 'Lichtloser Pirscher'),
                        ('Lightless Stalker', 'Бессветный охотник', 'Lichtloser Pirscher')),
            'Requiem': (None, 0, None, 'requiem_ammo', ('Requiem', 'Реквием', 'Requiem'),
                        ('Compose Requiem', 'Сочинение реквиема', 'Requiem komponieren')),
            'Stakes': (None, 0, None, 'stakes', ('Graven Stakes', 'Graven Stakes', 'Geschnitzte Pflöcke'),
                       ('Load Graven Stakes', 'Load Graven Stakes', '<size:20>{Geschnitzte Pflöcke laden}')),
            'Chains': (None, 3, None, 'chains', ('Temporal Chains', 'Временные цепи', 'Temporale Ketten'), ('Temporal Chains', 'Цепи времени', 'Zeitketten')),
            'Leylines': (None, 0, 'X', 'leylines', ('Leylines', 'Леи', 'Leylinien'), ('Leylines', 'Лей-линии', 'Leylines')),
            'SupportUnleash': ('support', 2, None, 'unleash_support', ('Unleash', 'Высвобождение', 'Entfesseln'), ('Unleash', 'Усиление', 'Verstärkung')),
            'Unleash': (None, 0, None, 'unleash', ('Unleash', None, None), ('Unleash', 'Раскрытие', 'Entfesselung')),
            'Spectre': (None, 0, None, 'spectre', ('Spectre: {0}', 'Призрак: {0}', 'Spektrum: {0}'), ('Spectre: {0}', 'Дух: {0}', 'Geist: {0}')),
            'Hidden': (None, 0, None, 'hidden', ('Hidden', 'Скрытое', 'Verborgen'), ('Hidden', 'Другое', 'Anderes'))}
    LANGS = ('en', 'ru', 'de')

    def named(self, table=True, ids=True, bases=('Stalker', 'Stakes', 'Chains', 'Leylines', 'Unleash', 'Spectre'), uniques=('Requiem', 'Unleash')):
        """(сколько камней, {язык: gems}, {язык: gemsOther}) после name_item_skills."""
        import dat_pack
        import gzip
        cat = {'gems': {c: {'name': r[4][0], 'type': r[0], 'level': r[1], 'ascendancy': r[2], 'skills': [c + 'Player'] if r[3] else []}
                        for c, r in self.ROWS.items()},
               'bases': {'Staff1': {'name': 'Staff', 'grants': list(bases)}, 'Staff2': {'name': 'Bow'}},
               'uniques': {'The Last Lament': {'grants': [{'skill': en} for en in uniques]}, 'Requiem': {}, "Kaom's Heart": {'grants': None}},
               'lang': {lang: {'gems': {r[4][0]: r[4][n] for r in self.ROWS.values() if r[4][n]}} for n, lang in enumerate(self.LANGS)}}
        cat['lang']['xx'] = {'gems': {'Requiem': 'xx'}}                   # языка нет в таблице: имена — как были
        if uniques:
            cat['lang']['de']['gemsOther'] = {'Requiem': ['Totenmesse'], 'Hidden': ['Versteckt']}        # имена других записей, от gem_names
        skills = {c + 'Player': {'active_skill': dict({'types': []}, **({'id': r[3]} if ids else {}))} for c, r in self.ROWS.items() if r[3]}
        rows = [r for r in self.ROWS.values() if r[3]]
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            if table:
                tab = dat_pack.pack_table('ActiveSkills', {lang: [{'Id': r[3], 'DisplayedName': r[5][n]} for r in rows]
                                                           for n, lang in enumerate(self.LANGS)}, ['Id', 'DisplayedName'])
                (Path(d) / 'dat' / 'ActiveSkills.json.gz').write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            n = build.name_item_skills(cat, d, skills)
        self.assertEqual(cat['lang'].pop('xx'), {'gems': {'Requiem': 'xx'}})
        return n, {lang: x['gems'] for lang, x in cat['lang'].items()}, {lang: x.get('gemsOther') for lang, x in cat['lang'].items()}

    def test_the_words_written_on_the_item(self):
        n, gems, other = self.named()
        self.assertEqual(n, 7)
        self.assertEqual({en: gems['ru'][en] for en in ('Lightless Stalker', 'Requiem')},
                         {'Lightless Stalker': 'Бессветный охотник', 'Requiem': 'Сочинение реквиема'})
        self.assertEqual((gems['de']['Graven Stakes'], other['de']['Graven Stakes']), ('Geschnitzte Pflöcke laden', ['Geschnitzte Pflöcke']))
        self.assertEqual(other['ru']['Requiem'], ['Реквием'])             # прежнее имя — чтобы узнать умение в чужом плане

    def test_a_word_of_another_thing_stays_with_it(self):
        """Камень, который огранивают, умение восхождения и камень поддержки зовутся, как звались; слово уникального предмета — тоже, кроме
        русского слоя: по-русски план пишет имя каждой вещи сам. Имя умения рядом — в gemsOther."""
        _n, gems, other = self.named()
        self.assertEqual([gems['ru'][en] for en in ('Temporal Chains', 'Leylines', 'Unleash')], ['Временные цепи', 'Леи', 'Высвобождение'])
        self.assertEqual([other['ru'][en] for en in ('Temporal Chains', 'Leylines', 'Unleash')], [['Цепи времени'], ['Лей-линии'], ['Раскрытие']])
        self.assertEqual((gems['de']['Requiem'], other['de']['Requiem']), ('Requiem', ['Requiem komponieren', 'Totenmesse']))
        self.assertEqual(other['de']['Hidden'], ['Versteckt'])            # имена других записей остаются

    def test_what_the_client_left_in_english(self):
        """Умение без перевода не вытесняет имени камня, но узнаётся и по-английски; английский слой имён не меняет."""
        _n, gems, other = self.named()
        self.assertEqual((gems['ru']['Graven Stakes'], other['ru']['Graven Stakes']), ('Graven Stakes', ['Load Graven Stakes']))
        self.assertEqual({en: x for en, x in gems['en'].items() if en != x}, {})
        self.assertEqual(other['en'], {'Graven Stakes': ['Load Graven Stakes'], 'Requiem': ['Compose Requiem']})

    def test_only_a_skill_that_an_item_gives(self):
        """Умение, которого не даёт ни один предмет, и имя с местом для монстра остаются как были."""
        _n, gems, other = self.named()
        self.assertEqual([gems['ru'][en] for en in ('Hidden', 'Spectre: {0}')], ['Скрытое', 'Призрак: {0}'])
        self.assertEqual({'Hidden', 'Spectre: {0}'} & (set(other['ru']) | set(other['de']) - {'Hidden'}), set())

    def test_without_the_table_or_the_codes_nothing_changes(self):
        before = {lang: {r[4][0]: r[4][n] for r in self.ROWS.values() if r[4][n]} for n, lang in enumerate(self.LANGS)}
        for how in ({'table': False}, {'ids': False}, {'bases': (), 'uniques': ()}):
            n, gems, other = self.named(**how)
            self.assertEqual((n, gems, other['en'], other['ru']), (0, before, None, None), how)
            self.assertEqual(other['de'], {'Requiem': ['Totenmesse'], 'Hidden': ['Versteckt']} if how.get('uniques') != () else None, how)


class CsdTextsTest(unittest.TestCase):
    """Тексты свойств, которых нет в таблице текстов источников, — из описаний самой игры (add_csd_texts)."""

    def test_stats_of_one_english_line_are_read_from_the_joint_record(self):
        """Файлы Exiled Exchange 2 под игру 1.0: свойства с одной английской строкой собраны в запись {resolve, stats:
        [записи]}. Сборщик читает их по отдельности (ee2_stats) — написания и коды торговли у таких свойств те же, что у
        обычной записи; первым остаётся общее написание, а написание для единицы («value»: 1) — после него."""
        plain = {'ref': '#% increased Movement Speed', 'better': 1, 'id': 'speed',
                 'matchers': [{'string': '#% повышение скорости передвижения'}], 'trade': {'ids': {'explicit': ['e.1']}}}
        joint = {'resolve': {'strat': 'trivial-merge'}, 'stats': [
            {'ref': '# Charm Slot', 'better': 1, 'id': 'num_charm_slots', 'trade': {'ids': {'rune': ['r.2']}},
             'matchers': [{'string': '# ячейки для оберегов'}, {'string': '# ячейка для оберегов', 'value': 1}]},
            {'ref': 'Has # Charm Slot', 'better': 1, 'id': 'local_charm_slots', 'trade': {'ids': {'implicit': ['i.3']}},
             'matchers': [{'string': 'Имеет # ячейки для оберегов'}]}]}
        text = '\n'.join(json.dumps(x, ensure_ascii=False) for x in (plain, joint)) + '\n'
        self.assertEqual([r['id'] for r in build.ee2_stats(text)], ['speed', 'num_charm_slots', 'local_charm_slots'])
        self.assertEqual(list(build.ee2_stats('')), [])
        ru = build.build_lang('', text, {'speed': ['#% increased Movement Speed'], 'charms': ['# Charm Slot'],
                                         'belt': ['Has # Charm Slot']})
        self.assertEqual(ru['stats'], {'speed': ['#% повышение скорости передвижения'],
                                       'charms': ['# ячейки для оберегов', '# ячейка для оберегов'],
                                       'belt': ['Имеет # ячейки для оберегов']})
        refs = build.trade_refs(text)
        self.assertEqual((refs[build.shape('# Charm Slot')], refs[build.shape('Has # Charm Slot')]), ({'rune'}, {'implicit'}))
        # одна английская строка у двух свойств, а на другом языке строки разные: у каждого свойства первыми идут написания
        # его собственной записи (id записи), чужие — после
        two = {'resolve': {'strat': 'select', 'test': ['Belt', None]}, 'stats': [
            {'ref': 'Has # Charm Slot', 'id': 'local_additional_charm_slots', 'matchers': [{'string': '# к ячейкам для оберегов'}]},
            {'ref': 'Has # Charm Slot', 'id': 'local_charm_slots',
             'matchers': [{'string': 'Имеет # ячейки для оберегов'}, {'string': 'Имеет # ячейку для оберегов', 'value': 1}]}]}
        ru = build.build_lang('', json.dumps(two, ensure_ascii=False), {
            'local_charm_slots': ['Has # Charm Slot'], 'local_additional_charm_slots': ['Has # Charm Slot'], 'other': ['Has # Charm Slot']})
        self.assertEqual(ru['stats']['local_charm_slots'],
                         ['Имеет # ячейки для оберегов', 'Имеет # ячейку для оберегов', '# к ячейкам для оберегов'])
        self.assertEqual(ru['stats']['local_additional_charm_slots'],
                         ['# к ячейкам для оберегов', 'Имеет # ячейки для оберегов', 'Имеет # ячейку для оберегов'])
        self.assertEqual(ru['stats']['other'],
                         ['# к ячейкам для оберегов', 'Имеет # ячейки для оберегов', 'Имеет # ячейку для оберегов'])

    def test_affix_line_starts_with_the_wording_that_has_a_number(self):
        """Строку аффикса программа пишет первым написанием — оно должно быть с местом числа. У файлов Exiled Exchange 2
        под 1.0 первым у «…вызвать остаточную волну» стояло написание без числа (number_first); строки не из аффиксов
        и строки, где числа нет ни в одном написании, остаются как есть."""
        stats = {'your_slam_aftershock_chance_%': ['Slam Skills you use yourself cause an additional Aftershock',
                                                   '#% Surpassing chance for Slam Skills you use yourself to cause an Aftershock',
                                                   'third # wording'],
                 'local_weapon_daze_chance_%': ['Dazes on Hit', '#% chance to Daze on Hit'],
                 'base_maximum_life': ['# to maximum Life', 'other'], 'cannot_be_stunned': ['Cannot be Stunned']}
        moved = build.number_first(stats, {'your_slam_aftershock_chance_%', 'base_maximum_life', 'cannot_be_stunned', 'absent'})
        self.assertEqual(moved, ['your_slam_aftershock_chance_%'])
        self.assertEqual(stats['your_slam_aftershock_chance_%'],
                         ['#% Surpassing chance for Slam Skills you use yourself to cause an Aftershock',
                          'Slam Skills you use yourself cause an additional Aftershock', 'third # wording'])
        self.assertEqual(stats['local_weapon_daze_chance_%'], ['Dazes on Hit', '#% chance to Daze on Hit'])   # не аффикс
        self.assertEqual((stats['base_maximum_life'], stats['cannot_be_stunned']),
                         (['# to maximum Life', 'other'], ['Cannot be Stunned']))
        self.assertEqual(build.number_first(None, {'x'}), [])

    def test_line_of_an_essence_with_a_range_is_an_affix_line_too(self):
        """Свойства сущностей и владык в семейства аффиксов не входят, а строка с разными числами пишется с числом
        (ranged_lines): игра 1.0.1, «Клятвокровная Сущность» — первым у строки стоит случай 100%. Строка с постоянным числом и
        строка-сосед того же свойства без диапазона остаются, как их пишет игра."""
        row = lambda st, lines: {'st': st, 'lines': lines}      # noqa: E731
        craft = {'pages': {'Bows': {'normal': [row([['a', 1, 5]], ['a'])], 'noweights': True, 'essence': [
            row([['blood_%', 21, 27], ['fixed_%', 100, 100]], ['blood_%', 'fixed_%']), row([['none', None, None]], ['none']),
            row([['two_min', 1, 2], ['two_max', 3, 3]], ['two_min two_max'])]}}}
        self.assertEqual(build.ranged_lines(craft), {'a', 'blood_%', 'two_min two_max'})
        self.assertEqual((build.ranged_lines(None), build.ranged_lines({})), (set(), set()))

    def test_missing_keys_are_added_and_new_wordings_appended(self):
        import gzip
        csd = ('description\r\n\t1 wand_mod_all_spell_damage_+%_final\r\n\t2\r\n'
               '\t\t1|# "{0}% more [SpellDamage|Spell Damage]"\r\n\t\t#|-1 "{0}% less [SpellDamage|Spell Damage]" negate 1\r\n'
               'description\r\n\t1 maximum_darkness\r\n\t1\r\n\t\t# "{0:+d} to Maximum Darkness"\r\n'
               'description\r\n\t1 base_maximum_life\r\n\t1\r\n\t\t# "{0:+d} to maximum Life"\r\n'
               'description\r\n\t1 local_bleed_on_hit\r\n\t1\r\n\t\t# "Inflicts Bleeding on Hit"\r\n'
               'description\r\n\t1 base_number_of_traps_allowed\r\n\t1\r\n\t\t# "{0:+d} to Trap Limit"\r\n'
               'description\r\n\t1 reload_speed_+%\r\n\t2\r\n'
               '\t\t1|# "{0}% increased Crossbow Reload Speed"\r\n\t\t#|-1 "{0}% reduced Crossbow Reload speed" negate 1\r\n'
               'description\r\n\t2 a_min a_max\r\n\t1\r\n\t\t# # "Adds {0} to {1} Damage for 4 seconds\\nSecond line"\r\n')
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'dat').mkdir()
            (Path(tmp) / 'dat' / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(csd.encode('utf-16')))
            texts = {'base_maximum_life': ['# to maximum Life'], 'local_bleed_on_hit': ['Causes Bleeding on Hit'],
                     'base_number_of_traps_allowed': ['Can have up to # Trap placed at a time', 'Can have up to # Traps placed at a time'],
                     'reload_speed_+%': ['#% increased Crossbow Reload Speed', '#% reduced Crossbow Reload Speed']}
            formats = {'base_maximum_life': '+#', 'local_bleed_on_hit': '#', 'base_number_of_traps_allowed': '#', 'reload_speed_+%': '#%'}
            grown = []
            self.assertEqual(build.add_csd_texts(texts, formats, tmp, grown), 3)              # ключей, которых не было
            # текст, который в таблице есть и в новой игре тот же, не тронут — и его вид числа тоже
            self.assertEqual((texts['base_maximum_life'], formats['base_maximum_life']), (['# to maximum Life'], '+#'))
            # строку переписали: написание новой игры дописано В КОНЕЦ, прежнее осталось первым
            self.assertEqual(texts['local_bleed_on_hit'], ['Causes Bleeding on Hit', 'Inflicts Bleeding on Hit'])
            # переписали целиком — вид числа берётся новой игры («+1 to Trap Limit»)
            self.assertEqual(texts['base_number_of_traps_allowed'][-1], '# to Trap Limit')
            self.assertEqual(formats['base_number_of_traps_allowed'], '+#')
            # одно написание прежнее, одно новое — дописано новое, вид числа прежний
            self.assertEqual(texts['reload_speed_+%'], ['#% increased Crossbow Reload Speed', '#% reduced Crossbow Reload Speed',
                                                        '#% reduced Crossbow Reload speed'])
            self.assertEqual(formats['reload_speed_+%'], '#%')
            self.assertEqual(sorted(grown), ['base_number_of_traps_allowed', 'local_bleed_on_hit', 'reload_speed_+%'])
            self.assertEqual(texts['wand_mod_all_spell_damage_+%_final'], ['#% more Spell Damage', '#% less Spell Damage'])
            self.assertEqual(formats['wand_mod_all_spell_damage_+%_final'], '#%')
            self.assertEqual((texts['maximum_darkness'], formats['maximum_darkness']), (['# to Maximum Darkness'], '+#'))
            # число прямо в тексте — тоже #, перевод строки шаблона — настоящий
            self.assertEqual(texts['a_min a_max'], ['Adds # to # Damage for # seconds\nSecond line'])
            again = []
            self.assertEqual(build.add_csd_texts(texts, formats, tmp, again), 0)             # второй раз менять нечего
            self.assertEqual(again, [])
        self.assertEqual(build.add_csd_texts({}, {}, None), 0)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build.add_csd_texts({}, {}, tmp), 0)


def described(*blocks):
    """Описания свойств, как их читает сборщик (parse_csd, every), — из коротких записей: (коды, {язык: [варианты строками
    файла игры]}); первым — основной, английский блок."""
    names, lines = {code: name for name, code in build.CSD_LANGS.items()}, []
    for codes, by in blocks:
        lines += ['description', '\t%d %s' % (len(codes.split()), codes)]
        for lang, rows in by.items():
            lines += (['\tlang "%s"' % names[lang]] if lang != 'en' else []) + ['\t%d' % len(rows)] + ['\t\t' + r for r in rows]
    every = []
    build.parse_csd('\r\n'.join(lines) + '\r\n', every=every)
    return every


class MarkupTest(unittest.TestCase):
    """Разметка игры в описаниях свойств: «[Ключ|слово]» игрок видит словом. В самом переводе игры она местами сломана, и до
    25.12.2026 обрывок ключа доходил до игрока: по-турецки свойство оружия называлось «[CullingStrike|İnfaz Darbesi»."""

    # как написано в файле игры → что видит игрок
    TORN = [
        ('[CullingStrike|İnfaz Darbesi', 'İnfaz Darbesi'),                                      # нет закрывающей скобки
        ('ㅤ+{0}% de dano de {Fire|fogo] [Spell|mágico]', 'ㅤ+{0}% de dano de fogo mágico'),      # не та скобка
        ('birlikte [Presence|yanındaki[ [Allies|müttefikleri] de etkiler', 'birlikte yanındaki müttefikleri de etkiler'),
        ("zur Stufe der Fertigkeit [TemporalChains|Temporal Chains|'Fesseln der Zeit']", "zur Stufe der Fertigkeit 'Fesseln der Zeit'"),
        ('방패를 올린 동안 [Hit|명중]을 [Block]막아낼] 시', '방패를 올린 동안 명중을 막아낼 시'),                   # слово за скобкой ключа
        ('ao se [Shapeshift]|transformar] para', 'ao se transformar para'),
        ('Ваши [Critical|Критические] удары] имеют эффект', 'Ваши Критические удары имеют эффект'),       # лишняя скобка
        ('Каждая единица свирепости[Rage|] также', 'Каждая единица свирепости также'),                    # слово до разметки
        ('ค่าต้านทาน] Cold|น้ำแข็ง [Total|สุทธิ] {0}%', 'ค่าต้านทาน น้ำแข็ง สุทธิ {0}%'),                               # ключ без скобок
        ('[Hit|Hits|ปะทะ]', 'ปะทะ')]
    WHOLE = [
        ('{0:+d}% to [Resistances|Fire Resistance]', '{0:+d}% to Fire Resistance'), ('Adds {0} to {1} [Fire] Damage', 'Adds {0} to {1} Fire Damage'),
        ('[Critical|Critical Hit] and [Critical|Critical]', 'Critical Hit and Critical'), ('{0}% — {1:+d} без разметки', '{0}% — {1:+d} без разметки'),
        ('', ''), (None, '')]

    def test_a_player_sees_only_the_word(self):
        for raw, want in self.TORN + self.WHOLE:
            with self.subTest(raw=raw):
                self.assertEqual(build.unmark(raw), want)
                self.assertEqual(build.unmark(want), want)           # второй раз снимать нечего

    def test_the_descriptions_and_the_other_source_are_read_by_one_rule(self):
        """И описания игры, и таблица Exiled Exchange 2 (у неё те же обрывки) дают чистую фразу; «-#}» — число, от места которого
        осталась скобка."""
        every = described(('local_culling_strike', {'en': ['# "[CullingStrike|Culling Strike]"'], 'tr': ['# "[CullingStrike|İnfaz Darbesi"']}))
        self.assertEqual({lang: rows[0][0] for lang, rows in every[0][1].items()}, {'en': 'Culling Strike', 'tr': 'İnfaz Darbesi'})
        self.assertEqual([build.shape(x) for x in ('Каждая единица свирепостиRage| также дарует #% увеличение', '-#} к порогу оглушения',
                                                   '+#% к [Resistances|сопротивлению огню]')],
                         ['Каждая единица свирепости также дарует #% увеличение', '-# к порогу оглушения', '#% к сопротивлению огню'])


class GamePhrasesTest(unittest.TestCase):
    """Написания строк свойств — фразами игры (settle_phrases): # — только место числа свойства, число самого текста — текстом,
    знак — по описанию игры и числам свойств. Прежде # стоял на любом числе, а фраза, общая у увеличения и уменьшения, значила
    уменьшение (22.12.2026)."""

    def settled(self, every, layers, signs=None, wraps=None):
        layers = {code: {k: {key: list(v) if isinstance(v, list) else v for key, v in part.items()} for k, part in x.items()}
                  for code, x in layers.items()}
        changed = build.settle_phrases(layers, every, signs or {}, wraps)
        return layers, changed

    def test_a_number_of_the_text_stays_text(self):
        every = described(
            ('guard_%', {'en': ['# "Gain [Guard] for 4 seconds equal to {0}% of Damage Blocked"'],
                         'ru': ['# "Дарует [Guard|оборону] на 4 секунды в размере {0}% от заблокированного урона"']}),
            ('strikes_once_every_6_sec', {'en': ['# "Your Strikes are Boosted once every 6 seconds"']}),
            ('spread_radius', {'en': ['# "Ignites spread to Enemies that\\nstay within 1.5 metres for 0.5 seconds"']}))
        layers, changed = self.settled(every, {
            'en': {'stats': {'guard_%': ['Gain Guard for # seconds equal to #% of Damage Blocked'],
                             'strikes_once_every_6_sec': ['Your Strikes are Boosted once every # seconds'],
                             'spread_radius': ['Ignites spread to Enemies that\nstay within # metres for # seconds']}, 'less': {}},
            # Exiled Exchange 2 держит число прежней версии — встаёт число игры; у немецкого клиента своего блока нет — английский
            'ru': {'stats': {'guard_%': ['Дарует оборону на 3 секунды в размере #% от заблокированного урона', 'строка торговли: 5']}},
            'de': {'stats': {'strikes_once_every_6_sec': ['Your Strikes are Boosted once every # seconds']}}})
        self.assertEqual(layers['en']['stats'], {
            'guard_%': ['Gain Guard for 4 seconds equal to #% of Damage Blocked'],
            'strikes_once_every_6_sec': ['Your Strikes are Boosted once every 6 seconds'],
            'spread_radius': ['Ignites spread to Enemies that\nstay within 1.5 metres for 0.5 seconds']})
        # написания, которого у игры нет, правило не трогает
        self.assertEqual(layers['ru']['stats'], {'guard_%': [
            'Дарует оборону на 4 секунды в размере #% от заблокированного урона', 'строка торговли: 5']})
        self.assertEqual(layers['de']['stats'], {'strikes_once_every_6_sec': ['Your Strikes are Boosted once every 6 seconds']})
        self.assertEqual(changed, {'en': 3, 'ru': 1, 'de': 1})
        # число свойства стоит в своём # — мест писать незачем; второй раз менять нечего
        self.assertFalse([x for x in layers.values() if 'places' in x or x.get('less')])
        self.assertEqual(self.settled(every, layers), (layers, {'en': 0, 'ru': 0, 'de': 0}))

    def test_the_plus_of_each_language(self):
        """Знак «+» перед числом у каждого языка свой: «20% increased …» по-английски — «+20% к …» по-русски, и наоборот. В самих фразах его
        нет (# — место числа), слой помнит его у ключа (plus). До 1.0.1.7 знак брали с английской строки — в русской он терялся или был лишним."""
        every = described(
            ('crit_+%', {'en': ['1|# "{0}% increased Bonus"', '#|-1 "{0}% reduced Bonus" negate 1'],
                         'ru': ['1|# "{0:+d}% к бонусу"', '#|-1 "{0:+d}% к бонусу"']}),
            ('levels', {'en': ['# "{0:+d} to Level"'], 'ru': ['# "Уровень выше на {0}"'], 'de': ['# "+{0} zur Stufe"']}),
            ('low high', {'en': ['# # "Adds {0} to {1} Damage"'], 'ru': ['# # "Добавляет от {0} до {1:+d} урона"']}),
            ('hybrid', {'en': ['# gem_quality "{0:+d} to Hybrid"', '# "{0} to Hybrid"']}))
        layers, _changed = self.settled(every, {
            code: {'stats': {key: ['#'] for key in ('crit_+%', 'levels', 'low high', 'hybrid', 'нет в игре')}, 'less': {}} for code in ('en', 'ru', 'de')})
        # немецкий: своей строки нет — английская, её пишет и клиент
        self.assertEqual({code: x.get('plus') for code, x in layers.items()},
                         {'en': {'levels': [0]}, 'ru': {'crit_+%': [0], 'low high': [1]}, 'de': {'levels': [0]}})

    def test_words_that_depend_on_the_number(self):
        """«Имеет 1 ячейку», но «Имеет 2 ячейки»: слой помнит, какую фразу каким числам пишет игра, — условиями её файла, числами
        строки (секунды, а не миллисекунды). До 25.12.2026 он держал обе и не знал, какая чья."""
        every = described(
            ('charm_slots', {'en': ['1 "Has {0} [Charm] Slot"', '2|# "Has {0} [Charm] Slots"'],
                             'ru': ['1 "Имеет {0} ячейку"', '2|# "Имеет {0} ячейки"']}),
            ('rage_ms', {'en': ['1000 "Rage lasts {0} second\\nlonger" milliseconds_to_seconds 1', '1|# "Rage lasts {0} seconds\\nlonger" milliseconds_to_seconds 1',
                                '#|-1 "Rage lasts {0} seconds\\nshorter" milliseconds_to_seconds 1 negate 1']}),
            ('spirit_%', {'en': ['# gem_quality "{0}% increased Efficiency"', '1|# "{0}% increased Efficiency of Skills"',
                                 '#|-1 "{0}% reduced Efficiency of Skills" negate 1']}),
            ('speed_%', {'en': ['1|# "{0}% increased Speed"', '#|-1 "{0}% reduced Speed" negate 1']}))
        texts = {'charm_slots': ['Has # Charm Slot', 'Has # Charm Slots'], 'speed_%': ['#% increased Speed', '#% reduced Speed'],
                 'rage_ms': ['Rage lasts # second\nlonger', 'Rage lasts # seconds\nlonger', 'Rage lasts # seconds\nshorter'],
                 'spirit_%': ['#% increased Efficiency', '#% increased Efficiency of Skills', '#% reduced Efficiency of Skills']}
        layers, _changed = self.settled(every, {
            'en': {'stats': dict(texts), 'less': {'rage_ms': ['Rage lasts # seconds\nshorter'], 'speed_%': ['#% reduced Speed'],
                                                  'spirit_%': ['#% reduced Efficiency of Skills']}},
            'ru': {'stats': {'charm_slots': ['строка торговли', 'Имеет # ячейку', 'Имеет # ячейки']}, 'less': {}}})
        self.assertEqual(layers['en']['when'], {
            'charm_slots': [['Has # Charm Slot', '1'], ['Has # Charm Slots', '2|#']],
            'rage_ms': [['Rage lasts # second\nlonger', '1'], ['Rage lasts # seconds\nlonger', '0.001|#'],
                        ['Rage lasts # seconds\nshorter', '#|-0.001']],
            # строка качества камня умения — не о предмете: фраза остаётся узнаваемой, но не пишется
            'spirit_%': [['#% increased Efficiency of Skills', '1|#'], ['#% reduced Efficiency of Skills', '#|-1']]})
        self.assertEqual(layers['ru']['when'], {'charm_slots': [['Имеет # ячейку', '1'], ['Имеет # ячейки', '2|#']]})
        # без числа строку зовут общими словами; написание, которого у игры нет, — на своём месте
        self.assertEqual({k: v[0] for k, v in layers['en']['stats'].items()}, {
            'charm_slots': 'Has # Charm Slots', 'rage_ms': 'Rage lasts # seconds\nlonger', 'speed_%': '#% increased Speed',
            'spirit_%': '#% increased Efficiency of Skills'})
        self.assertEqual({k: sorted(v) for k, v in layers['en']['stats'].items()}, {k: sorted(v) for k, v in texts.items()})
        self.assertEqual(layers['ru']['stats']['charm_slots'][0], 'строка торговли')
        # два описания у одного ключа: какими словами пишет клиент, по файлу не сказать
        twice = every + described(('charm_slots', {'en': ['# "Holds {0} Charms"']}))
        self.assertNotIn('charm_slots', self.settled(twice, {'en': {'stats': dict(texts), 'less': {}}})[0]['en']['when'])

    def test_a_decrease_is_not_the_general_phrase(self):
        """Без числа строку зовут словами прибавки. В португальском файле у «Spirit Reservation Efficiency of Skills» обе фразы предмета — убыль:
        первой остаётся прежняя, а не «-#% de eficiência …». У числа проклятий прибавка есть — она и встаёт вперёд убыли."""
        said = {'spirit_%': ['Eficiência aumentada em #%', '-#% de eficiência das habilidades', 'Eficiência das habilidades reduzida em #%'],
                'curses_+': ['# maldição a menos', '# maldição adicional', '# maldições adicionais']}
        every = described(
            ('spirit_%', {'en': ['# "{0}% increased Efficiency"'], 'pt': [
                '# gem_quality "Eficiência aumentada em {0}%"', '#|-1 "-{0}% de eficiência das habilidades" negate 1',
                '#|-1 "Eficiência das habilidades reduzida em {0}%" negate 1']}),
            ('curses_+', {'en': ['# "{0} additional Curses"'], 'pt': [
                '-1 "{0} maldição a menos" negate 1', '1 "{0} maldição adicional"', '2|# "{0} maldições adicionais"']}))
        layers, _changed = self.settled(every, {'en': {'stats': {'spirit_%': ['#% increased Efficiency'], 'curses_+': ['# additional Curses']}},
                                                'pt': {'stats': said, 'less': {'spirit_%': said['spirit_%'][1:], 'curses_+': said['curses_+'][:1]}}})
        self.assertEqual({k: v[0] for k, v in layers['pt']['stats'].items()},
                         {'spirit_%': 'Eficiência aumentada em #%', 'curses_+': '# maldições adicionais'})
        self.assertEqual({k: sorted(v) for k, v in layers['pt']['stats'].items()}, {k: sorted(v) for k, v in said.items()})
        # слова от числа не зависят, а первой в файле языка стоит убыль: прибавка впереди, если число ею бывает и по-английски строку зовут ею
        every = described(('curses_+', {'en': ['1|# "{0} additional Curses"', '#|-1 "{0} fewer Curses" negate 1'],
                                        'ko': ['#|-1 "저주 {0}개 감소" negate 1', '1|# "추가 저주 {0}개"']}))
        more, less, more_ko, less_ko = '# additional Curses', '# fewer Curses', '추가 저주 #개', '저주 #개 감소'
        for mine, ways, korean in (([more, less], {1}, more_ko), ([more, less], {1, -1}, more_ko), ([less, more], {1, -1}, less_ko),
                                   ([more, less], {-1}, less_ko), ([more, less], set(), less_ko)):
            start = {'en': {'stats': {'curses_+': mine}, 'less': {'curses_+': [less]}},
                     'ko': {'stats': {'curses_+': [less_ko, more_ko]}, 'less': {'curses_+': [less_ko]}}}
            layers, _changed = self.settled(every, start, {'curses_+': ways})
            self.assertEqual([layers[x]['stats']['curses_+'][0] for x in ('en', 'ko')], [mine[0], korean], ways)

    def test_a_half_translated_line(self):
        """Турецкий перевод игры неполный: у «Has # Sockets» своя фраза есть только для одного гнезда, у шанса сокрушить — только в строке
        качества камня. На странице — она при любом числе, а английскую, которую пишет клиент, программа по-прежнему узнаёт."""
        every = described(
            ('sockets', {'en': ['1 "Has {0} [Socket]"', '2|# "Has {0} [Socket|Sockets]"'], 'tr': ['1 "{0} yuvası vardır"', '2|# "Has {0} sockets."']}),
            ('crush_%', {'en': ['# gem_quality "{0}% chance to Crush"', '1|99 "{0}% chance to Crush"', '100|# "Always Crush"'],
                         'tr': ['# gem_quality "Ezme şansı %{0}"', '1|99 "{0}% chance to Crush."', '100|# "Always Crush."']}),
            ('speed_%', {'en': ['1|# "{0}% increased Speed"', '#|-1 "{0}% reduced Speed" negate 1'],
                         'tr': ['1|# "%{0} artmış hız"', '#|-1 "{0}% reduced Speed." negate 1']}))
        layers, _changed = self.settled(every, {
            'en': {'stats': {'sockets': ['Has # Socket', 'Has # Sockets'], 'crush_%': ['#% chance to Crush', 'Always Crush'],
                             'speed_%': ['#% increased Speed', '#% reduced Speed']}, 'less': {'speed_%': ['#% reduced Speed']}},
            'tr': {'stats': {'sockets': ['Has # sockets.', '# yuvası vardır'], 'speed_%': ['%# artmış hız', '#% reduced Speed.'],
                             'crush_%': ['#% chance to Crush.', 'Ezme şansı %#', 'Always Crush.']}, 'less': {'speed_%': ['#% reduced Speed.']}}})
        self.assertEqual(layers['tr']['stats'], {'sockets': ['# yuvası vardır', 'Has # sockets.'], 'speed_%': ['%# artmış hız', '#% reduced Speed.'],
                                                 'crush_%': ['Ezme şansı %#', 'Always Crush.', '#% chance to Crush.']})
        self.assertNotIn('when', layers['tr'])
        self.assertEqual(layers['tr']['less'], {'speed_%': ['#% reduced Speed.']})      # убыли по-турецки нет — слова игры
        self.assertIn('sockets', layers['en']['when'])

    def test_a_name_is_not_a_number(self):
        """«Legacy of {0}» — имя по номеру: числа у строки нет, на его месте «…», а имена, что перечисляет сайт торговли, — после."""
        text = '''description
\t1 local_unique_mages_legacy_1
\t1
\t\t# "Legacy of {0}" mages_legacy_index 1
\tlang "Russian"
\t1
\t\t# "Наследие - {0}" mages_legacy_index 1
description
\t2 skill_level_+_level skill_level_+_skill
\t1
\t\t# # "{0:+d} to Level of all {1} Skills" specific_skill 2
description
\t1 keystone_hash
\t1
\t\t# "Passives in Radius of {} can be Allocated\\nwithout being connected to your tree" passive_hash 1
'''
        every, one = [], 'local_unique_mages_legacy_1'
        build.parse_csd(text, every=every)
        self.assertEqual(build.csd_phrases((one,), every[0][1]['ru']), [('Наследие - ' + build.CSD_NAME, [None], None, '#')])
        two = ('skill_level_+_level', 'skill_level_+_skill')
        self.assertEqual([x[:2] for x in build.csd_phrases(two, every[1][1]['en'])], [('# to Level of all %s Skills' % build.CSD_NAME, [0, None])])
        tree = 'Passives in Radius of # can be Allocated\\nwithout being connected to your tree'
        layers = {'en': {'stats': {one: ['Legacy of Gold', 'Legacy of Ruby', 'Legacy of #'], 'keystone_hash': [tree.replace('#', 'Oasis'), tree]}},
                  'ru': {'stats': {one: ['Наследие - Сера', 'Наследие - Рубин', 'Наследие - #']}}}
        layers['en']['stats'][' '.join(two)] = ['# to Level of all # Skills']
        build.settle_phrases(layers, every, {})
        self.assertEqual(layers['ru']['stats'][one], ['Наследие - …', 'Наследие - Сера', 'Наследие - Рубин'])
        self.assertEqual([x.replace('\\n', '\n') for x in layers['en']['stats']['keystone_hash']],
                         [x.replace('\\n', '\n') for x in (tree.replace('#', '…'), tree.replace('#', 'Oasis'))])
        self.assertEqual(layers['en']['stats'][' '.join(two)], ['# to Level of all … Skills'])
        self.assertFalse([x for lang in layers.values() for x in ('places', 'when') if lang.get(x)])

    def test_every_handler_of_the_game_is_known(self):
        """Обработчик описаний игры пишет на месте {n} число (dat_items.HANDLERS) или имя (CSD_NAMES): незнакомый — новая версия игры, и какой
        он, решают по её файлу. Одно умение игрока (прострел) — исключение: на предметах его строки нет."""
        import gzip
        now = REAL / 'current.txt'
        file = REAL / (now.read_text(encoding='utf-8').strip() if now.is_file() else '-') / 'dat' / 'stat_descriptions.csd.gz'
        if not file.is_file():
            self.skipTest('нет описаний игры')
        every, seen = [], set()
        build.parse_csd(gzip.decompress(file.read_bytes()).decode('utf-16'), every=every)
        for _codes, by in every:
            for _text, _conds, words in by.get('en') or ():
                for hands in build.csd_hands(words).values():
                    seen.update(hands)
        known = set(build.item_tools().HANDLERS) | set(build.CSD_NAMES) | {'divide_by_twenty_then_double_0dp'}
        self.assertEqual(seen - known, set())
        self.assertFalse(set(build.item_tools().HANDLERS) & set(build.CSD_NAMES))

    def test_words_chosen_by_a_number_the_line_does_not_say(self):
        """«Умения ветра … подпитанными замёрзшей землёй» и «… заряженной землёй» — одна строка двух статов, и чисел в ней нет ни у той,
        ни у другой фразы; у «от огня» число сказано словом, а «физического» о нём молчит. Какая когда — условия игры в слое when;
        порядок написаний прежний. Где фразы различает знак или само число, писать нечего."""
        every = described(
            ('cold_ground shock_ground', {'en': ['!0 0 "Boosted by Chilled Ground"', '0 !0 "Boosted by Shocked Ground"'],
                                          'ru': ['!0 0 "Замёрзшей землёй"', '0 !0 "Заряженной землёй"']}),
            ('base_min base_max is_fire', {'en': ['# # 0 "Has {0} to {1} Physical damage"', '# # 1 "Has {0} to {1} Fire damage"']}),
            ('speed_% hidden', {'en': ['1|# # "{0}% increased Speed"', '#|-1 # "{0}% reduced Speed" negate 1']}),
            ('full_%', {'en': ['1|99 "{0}% chance to Stun"', '100|# "Always Stun"']}))
        texts = {'cold_ground shock_ground': ['Boosted by Shocked Ground', 'Boosted by Chilled Ground'],
                 'base_min base_max is_fire': ['Has # to # Fire damage', 'Has # to # Physical damage'],
                 'speed_% hidden': ['#% increased Speed', '#% reduced Speed'], 'full_%': ['#% chance to Stun', 'Always Stun']}
        layers, _changed = self.settled(every, {
            'en': {'stats': dict(texts), 'less': {'speed_% hidden': ['#% reduced Speed']}},
            'ru': {'stats': {'cold_ground shock_ground': ['Заряженной землёй', 'Замёрзшей землёй']}, 'less': {}}})
        self.assertEqual(layers['en']['when'], {
            'cold_ground shock_ground': [['Boosted by Chilled Ground', '!0 0'], ['Boosted by Shocked Ground', '0 !0']],
            'base_min base_max is_fire': [['Has # to # Physical damage', '# # 0'], ['Has # to # Fire damage', '# # 1']]})
        self.assertEqual(layers['ru']['when'], {
            'cold_ground shock_ground': [['Замёрзшей землёй', '!0 0'], ['Заряженной землёй', '0 !0']]})
        self.assertEqual(layers['en']['stats'], texts)

    def test_one_kind_of_a_line_break(self):
        """Перенос в фразе — настоящий: два знака «\\n» из описания игры видел бы игрок. Фразы, что отличались им одним, — одна."""
        layers = {'ru': {'stats': {'a_%': ['#% силы\nв бою', '#% удачи', '#% силы\\nв бою'], 'b': ['# раз']}, 'less': {'a_%': ['#% силы\\nв бою']},
                         'places': {'a_%': {'#% силы\\nв бою': [None]}}}, 'de': {'areas': {}}}
        build.one_break(layers)
        self.assertEqual(layers, {
            'ru': {'stats': {'a_%': ['#% силы\nв бою', '#% удачи'], 'b': ['# раз']}, 'less': {'a_%': ['#% силы\nв бою']},
                   'places': {'a_%': {'#% силы\nв бою': [None]}}}, 'de': {'areas': {}}})
        data = Path(build.__file__).resolve().parent / 'data'
        for ver in ((data / 'current.txt').read_text(encoding='utf-8').strip(), '0.5.5.10'):
            for path in sorted((data / ver).glob('lang-*.json')):
                layer = json.loads(path.read_text(encoding='utf-8'))
                self.assertFalse([k for part in ('stats', 'less', 'places') for k, v in (layer.get(part) or {}).items()
                                  if any('\\n' in s for s in v)], (ver, path.name))

    def test_where_the_numbers_stand(self):
        """places: числа статов не по порядку, число, о котором фраза молчит, и одно число о двух статах сразу."""
        every = described(
            ('chance_% cap_%', {'en': ['# # "Up to {1}% in total: {0}% increased Chance each second"']}),
            ('boost dose_%', {'en': ['# # "Once every 2 seconds, gain {1}% of Damage"']}),
            ('own_% ally_%', {'en': ['1|# 0 "Enemies you kill have {0}% chance to Explode"',
                                     '0 1|# "Enemies your Allies kill have {1}% chance to Explode"',
                                     '1|# 1|# "Enemies you or your Allies kill have {0}% chance to Explode"']}))
        layers, _changed = self.settled(every, {'en': {'stats': {
            'chance_% cap_%': ['Up to #% in total: #% increased Chance each second'],
            'boost dose_%': ['Once every # seconds, gain #% of Damage'],
            'own_% ally_%': ['Enemies you or your Allies kill have #% chance to Explode', 'Enemies you kill have #% chance to Explode']}}})
        self.assertEqual(layers['en']['stats']['boost dose_%'], ['Once every 2 seconds, gain #% of Damage'])
        self.assertEqual(layers['en']['places'], {
            'chance_% cap_%': {'Up to #% in total: #% increased Chance each second': [1, 0]},
            'boost dose_%': {'Once every 2 seconds, gain #% of Damage': [None, 0]},
            'own_% ally_%': {'Enemies you or your Allies kill have #% chance to Explode': [0, 0]}})

    def test_a_number_said_in_words(self):
        """Вариант для одного значения игра пишет словами: 100% — «всегда», число текста рядом — не его. А «1 second later» при
        «{0} seconds later» — само число свойства: #."""
        every = described(
            ('onslaught_on_hit_%', {'en': ['1|99 "{0}% chance to gain Onslaught for 4 seconds on Hit"',
                                           '100|# "Gain Onslaught for 4 seconds on Hit"']}),
            ('loss_delay_ms_+', {'en': ['1000 "Rage loss starts 1 second later"',
                                        '# "Rage loss starts {0} seconds later" milliseconds_to_seconds 1']}),
            ('daze_%', {'en': ['1|99 "{0}% chance to Daze on Hit"', '100 "Daze for 4 seconds on Hit"']}),
            ('mode', {'en': ['1 "Radius is Small"', '2 "Radius is Medium"', '-1 "Radius is Tiny"']}))
        layers, _changed = self.settled(every, {'en': {'stats': {
            'onslaught_on_hit_%': ['#% chance to gain Onslaught for # seconds on Hit', 'Gain Onslaught for # seconds on Hit'],
            'loss_delay_ms_+': ['Rage loss starts # seconds later', 'Rage loss starts # second later'],
            'daze_%': ['#% chance to Daze on Hit', 'Daze for # seconds on Hit'],
            'mode': ['Radius is Small', 'Radius is Medium', 'Radius is Tiny']}}})
        self.assertEqual(layers['en']['stats']['onslaught_on_hit_%'], [
            '#% chance to gain Onslaught for 4 seconds on Hit', 'Gain Onslaught for 4 seconds on Hit'])
        self.assertEqual(layers['en']['stats']['loss_delay_ms_+'], ['Rage loss starts # seconds later', 'Rage loss starts # second later'])
        # число текста стоит на том же месте, что число свойства в общей фразе, — но это не оно
        self.assertEqual(layers['en']['stats']['daze_%'], ['#% chance to Daze on Hit', 'Daze for 4 seconds on Hit'])
        self.assertEqual(layers['en']['places'], {'onslaught_on_hit_%': {'Gain Onslaught for 4 seconds on Hit': ['100']},
                                                  'daze_%': {'Daze for 4 seconds on Hit': ['100']},
                                                  'mode': {'Radius is Medium': ['2'], 'Radius is Tiny': ['-1']}})
        self.assertFalse(layers['en'].get('less'))      # слова одного значения — не «наоборот»: их число говорит places

    def test_the_sign_is_the_sign_of_the_game(self):
        """«Наоборот» (less) — фраза, где минуса у отрицательного числа нет. Общая у обоих знаков фраза — минус, только если плюса у
        стата не бывает. Отметка Exiled Exchange 2 («медленнее» — минус против его английской строки) игре уступает."""
        both = ['1|# "Вызывает увеличенное на {0}% накопление"', '#|-1 "Вызывает увеличенное на {0}% накопление" negate 1']
        every = described(
            ('stun_+%', {'en': ['1|# "{0}% increased Buildup"', '#|-1 "{0}% reduced Buildup" negate 1'], 'ru': both}),
            ('delay_+%', {'en': ['1|# "{0}% slower Activation"', '#|-1 "{0}% faster Activation" negate 1']}),
            ('luck', {'en': ['1|# "Chance is Lucky"', '#|-1 "Chance is Unlucky"'],
                      'ru': ['1|# "Шанс удачлив"', '#|-1 "Шанс неудачлив"']}),
            ('resist_%', {'en': ['1|# "{0:+d}% to Resistance"', '#|-1 "{0:+d}% to Resistance"']}),
            ('per_minion_+%', {'en': ['1|# "{0}% increased Damage per Minion"', '#|-1 "{0}% reduced Damage per Minion"']}),
            ('penalty_+%', {'en': ['-100 "No Penalty"', '#|-1 "{0}% reduced Penalty" negate 1', '1|# "{0}% increased Penalty"']}))
        layers = {'en': {'stats': {'stun_+%': ['#% increased Buildup', '#% reduced Buildup'],
                                   'delay_+%': ['#% faster Activation', '#% slower Activation'],
                                   'luck': ['Chance is Lucky', 'Chance is Unlucky'], 'resist_%': ['#% to Resistance'],
                                   'per_minion_+%': ['#% increased Damage per Minion', '#% reduced Damage per Minion'],
                                   'penalty_+%': ['#% increased Penalty', '#% reduced Penalty', 'No Penalty']},
                         'less': {'delay_+%': ['#% slower Activation'], 'stun_+%': ['#% reduced Buildup'], 'penalty_+%': ['No Penalty']}},
                  'ru': {'stats': {'stun_+%': ['Вызывает увеличенное на #% накопление'], 'luck': ['Шанс удачлив', 'Шанс неудачлив']},
                         'less': {'stun_+%': ['Вызывает увеличенное на #% накопление']}}}

        def less(signs):
            got, _changed = self.settled(every, layers, signs)
            return got['en'].get('less'), got['ru'].get('less')
        en = {'stun_+%': ['#% reduced Buildup'], 'delay_+%': ['#% faster Activation'], 'luck': ['Chance is Unlucky'],
              'penalty_+%': ['#% reduced Penalty'], 'per_minion_+%': ['#% reduced Damage per Minion']}
        self.assertEqual(less({'stun_+%': {1}}), (en, {'luck': ['Шанс неудачлив']}))
        self.assertEqual(less({'stun_+%': {1, -1}}), (en, {'luck': ['Шанс неудачлив']}))
        self.assertEqual(less({'stun_+%': {-1}}), (en, {'stun_+%': ['Вызывает увеличенное на #% накопление'], 'luck': ['Шанс неудачлив']}))

    def test_signs_of_the_numbers(self):
        """Какого знака бывают числа стата: у свойств игры (mods.json) и у вставок (augment_numbers); ноль — ничего не говорит."""
        mods = {'a': {'stats': [{'id': 'up', 'min': 5, 'max': 9}, {'id': 'down', 'min': -9, 'max': -5}]},
                'b': {'stats': [{'id': 'both', 'min': -3, 'max': 4}, {'id': 'none', 'min': 0, 'max': 0}, {'id': 'up', 'min': 0, 'max': 3}]},
                'c': {}}
        self.assertEqual(build.stat_signs(mods, [{'vals': {'up': 2, 'rune': -30}}]), {
            'up': {1}, 'down': {-1}, 'both': {1, -1}, 'rune': {-1}})
        self.assertEqual(build.stat_signs(None), {})

    def test_the_line_of_a_radius_jewel(self):
        """Строка радиуса утерянного самоцвета — обёртка языка вокруг строки самого свойства: число и знак — те же."""
        every = described(('freeze_+%', {'en': ['1|# "{0}% increased Freeze per 5 Rage"', '#|-1 "{0}% reduced Freeze per 5 Rage" negate 1']}))
        wrap = {'en': {'small': 'Small Passive Skills in Radius also grant {0}'}}
        head = 'Small Passive Skills in Radius also grant '
        layers, _changed = self.settled(every, {'en': {
            'stats': {'radius_small:freeze_+%': [head + '#% increased Freeze per # Rage', head + '#% reduced Freeze per # Rage'],
                      'radius_notable:freeze_+%': ['Notable: #% increased Freeze per # Rage']},
            'less': {'radius_small:freeze_+%': [head + '#% reduced Freeze per # Rage']}}}, wraps=wrap)
        self.assertEqual(layers['en'], {
            'stats': {'radius_small:freeze_+%': [head + '#% increased Freeze per 5 Rage', head + '#% reduced Freeze per 5 Rage'],
                      'radius_notable:freeze_+%': ['Notable: #% increased Freeze per # Rage']},      # обёртки нет — не тронута
            'less': {'radius_small:freeze_+%': [head + '#% reduced Freeze per 5 Rage']}})


class JewelTest(unittest.TestCase):
    """Самоцветы: базы и свойства раздела misc — теми же записями, что вещи; строки утерянных в обёртке радиуса; часть
    jewels — очернённые, свойства жидких эмоций, зачарования осквернения, радиус, средства."""

    def info(self):
        info = build.jewel_info(J_ITEMS, J_MODS)
        info['kinds'], notes = build.radius_kinds(J_MODS, J_TEXTS, J_REFS, J_WRAPS, info['radius'])
        self.assertEqual(notes, [])
        return info

    def test_jewel_bases_are_gear(self):
        bases = build.build_bases(J_ITEMS)
        # самоцветы — из раздела misc, сфера — нет; утерянный знает своё собственное свойство радиуса
        self.assertEqual(sorted(b['name'] for b in bases.values()),
                         ['Emerald', 'Iron Ring', 'Sapphire', 'Time-Lost Sapphire'])
        self.assertEqual(bases['Jewels/JewelRadiusInt']['implicits'], ['JewelRadiusImplicit'])
        self.assertEqual(bases['Jewels/JewelInt']['class'], 'Jewel')
        info = build.jewel_info(J_ITEMS, J_MODS)
        # метки самоцветов — те, которых нет у прочего снаряжения; утерянного — с собственным свойством радиуса
        self.assertEqual(info['tags'], {'jewel', 'intjewel', 'dexjewel', 'int_radius_jewel', 'radius_jewel'})
        self.assertEqual(info['radius'], {'int_radius_jewel', 'radius_jewel'})

    def test_radius_wrapper_from_the_trade_table(self):
        info = self.info()
        # обычное свойство утерянного — обёртка с кодом торговли explicit, очернённое — desecrated
        self.assertEqual(info['kinds'], {'JewelRadiusCold': 'small', 'AbyssRadiusCold': 'notable'})
        # обе обёртки с одним видом кода — какая, не известно: замечание, а не выбор наугад
        refs = dict(J_REFS)
        refs['Notable Passive Skills in Radius also grant #% increased Cold Damage'] = {'explicit'}
        kinds, notes = build.radius_kinds(J_MODS, J_TEXTS, refs, J_WRAPS, info['radius'])
        self.assertNotIn('JewelRadiusCold', kinds)
        self.assertEqual(len(notes), 1)
        self.assertEqual(build.radius_key('small', 'cold_damage_+%'), 'radius_small:cold_damage_+%')
        self.assertEqual(build.radius_inner('radius_notable:a b'), (None, 'radius_notable:a b'))
        self.assertEqual(build.radius_inner('radius_notable:a radius_notable:b'), ('notable', 'a b'))
        self.assertEqual(build.radius_inner('cold_damage_+%'), (None, 'cold_damage_+%'))

    def test_radius_wrapper_from_the_game(self):
        """Обёртку называет сама игра — поле radius_jewel_type (catalog/dat_mods.py, столбец Mods.RadiusJewelType): оно
        сильнее таблицы торговли; поля нет или значение незнакомое — таблица торговли, как раньше. Двойник утерянного без
        обёртки сливается с простым свойством того же рода в одно семейство (на 1.0.0.2 — 15 семейств); с обёрткой из данных
        игры они врозь."""
        info = build.jewel_info(J_ITEMS, J_MODS)
        mods = dict(J_MODS, JewelRadiusCold=dict(J_MODS['JewelRadiusCold'], radius_jewel_type=2),
                    AbyssRadiusCold=dict(J_MODS['AbyssRadiusCold'], radius_jewel_type=3))
        # таблицы торговли нет вовсе — обёртка всё равно есть; 3 — своя строка, без обёртки
        self.assertEqual(build.radius_kinds(mods, J_TEXTS, {}, J_WRAPS, info['radius']), ({'JewelRadiusCold': 'notable'}, []))
        self.assertEqual([build.game_wrap(m) for m in ({'radius_jewel_type': 1}, {'radius_jewel_type': 3}, {'radius_jewel_type': 9},
                                                       {})], [(True, 'small'), (True, None), (False, None), (False, None)])
        key = 'ColdDamagePercentage|prefix|cold_damage_+%|misc'
        info['kinds'], _ = build.radius_kinds(J_MODS, J_TEXTS, {}, J_WRAPS, info['radius'])
        self.assertEqual([m['id'] for m in build.build_mods(J_MODS, J_TEXTS, J_FORMATS, info)[key]['mods']],
                         ['JewelRadiusCold', 'JewelCold'])
        info['kinds'], _ = build.radius_kinds(dict(J_MODS, JewelRadiusCold=dict(J_MODS['JewelRadiusCold'], radius_jewel_type=1)),
                                              J_TEXTS, {}, J_WRAPS, info['radius'])
        self.assertEqual(info['kinds'], {'JewelRadiusCold': 'small'})
        self.assertEqual([m['id'] for m in build.build_mods(J_MODS, J_TEXTS, J_FORMATS, info)[key]['mods']], ['JewelCold'])

    def test_jewel_families_follow_the_items(self):
        info = self.info()
        texts, formats = dict(J_TEXTS), dict(J_FORMATS)
        build.add_radius_texts(texts, formats, J_WRAPS, build.radius_line_keys(J_MODS, texts, info['kinds']))
        self.assertEqual(texts['radius_small:cold_damage_+%'],
                         ['Small Passive Skills in Radius also grant #% increased Cold Damage',
                          'Small Passive Skills in Radius also grant #% reduced Cold Damage'])
        self.assertEqual(formats['radius_small:cold_damage_+%'], formats['cold_damage_+%'])
        fams = build.build_mods(J_MODS, texts, formats, info)
        # семейства вещей — первыми и такими же, как без самоцветов; самоцветы — следом, с доменом в ключе
        alone = build.build_mods(J_MODS, J_TEXTS, J_FORMATS)
        self.assertEqual(list(fams)[:len(alone)], list(alone))
        self.assertEqual({k: fams[k] for k in alone}, alone)
        cold = fams['ColdDamagePercentage|prefix|cold_damage_+%|misc']
        self.assertEqual((cold['lines'], [m['id'] for m in cold['mods']]), (['cold_damage_+%'], ['JewelCold']))
        sapphire, emerald = ['jewel', 'intjewel', 'default'], ['jewel', 'dexjewel', 'default']
        # ступень одна; что бывает на самоцвете, решают метки базы — тем же gamedata.tiers, что у вещей
        self.assertEqual([(t['id'], t['tier']) for t in build.tiers(cold, sapphire)], [('JewelCold', 1)])
        self.assertEqual(build.tiers(cold, emerald), [])
        self.assertEqual(build.tiers(fams['ColdDamagePercentage|prefix|cold_damage_+%'], sapphire), [])
        # строка утерянного — в обёртке радиуса: свои свойства и строки, rad и inner
        rad = fams['ColdDamagePercentage|prefix|radius_small:cold_damage_+%|misc']
        self.assertEqual((rad['stats'], rad['lines'], rad['rad'], rad['inner']),
                         (['radius_small:cold_damage_+%'], ['radius_small:cold_damage_+%'], 'small', ['cold_damage_+%']))
        # размер радиуса: видна одна строка (сам радиус числом скрыт), ступеней две; что само не выпадает — не здесь
        size = fams['JewelRadiusLargerRadius|prefix|local_jewel_effect_base_radius local_jewel_display_radius_change|misc']
        self.assertEqual(size['lines'], ['local_jewel_display_radius_change'])
        lost = ['jewel', 'int_radius_jewel', 'radius_jewel', 'default']
        self.assertEqual([(t['id'], t['tier']) for t in build.tiers(size, lost)],
                         [('JewelRadiusMedium', 2), ('JewelRadiusLarge', 1)])
        self.assertFalse([k for k, f in fams.items() for m in f['mods'] if m['id'].startswith('Crafted')])

    def test_written_texts_by_numbers(self):
        # у строки с несколькими написаниями — то, чьё условие подходит числам свойства
        lines = ['local_jewel_display_radius_change']
        self.assertEqual(build.mod_texts(['r', 'local_jewel_display_radius_change'], [[300, 300], [2, 2]], lines, J_TEXTS,
                                         J_CONDS), [['Upgrades Radius to Large']])
        self.assertEqual(build.mod_texts(['cold_damage_+%'], [[5, 15]], ['cold_damage_+%'], J_TEXTS, J_CONDS),
                         [['#% increased Cold Damage']])
        self.assertEqual(build.row_numbers('(10—20)% increased Armour'), [(10, 20)])
        self.assertEqual(build.row_numbers('+1 Suffix Modifier allowed'), [(1, 1)])
        self.assertEqual(build.row_shape('+(1—2) to Maximum Rage'), '# to Maximum Rage')

    def test_emotions_bind_to_game_mods(self):
        info = self.info()
        texts, formats = dict(J_TEXTS), dict(J_FORMATS)
        bases = build.build_bases(J_ITEMS)
        rows = [['Diluted Liquid Guilt', 'Sapphire', 'prefix', '(5—15)% increased Cold Damage'],
                ['Potent Liquid Ferocity', 'Sapphire', 'prefix', '(40—60)% increased Effect of Suffixes'],
                ['Potent Liquid Contempt', 'Sapphire', 'prefix', '+1 Suffix Modifier allowed'],
                ['Liquid Disgust', 'Emerald', 'suffix', 'Recover (1—2)% of maximum Life on Kill'],
                ['Ancient Potent Liquid Melancholy', 'Time-Lost Sapphire', 'prefix', 'Upgrades Radius to Very Large'],
                ['Ancient Potent Liquid Ferocity', 'Time-Lost Sapphire', 'suffix',
                 'Notable Passive Skills in Radius also grant (3—4)% increased Cold Damage'],
                ['Ancient Diluted Liquid Guilt', 'Time-Lost Sapphire', 'prefix',
                 'Small Passive Skills in Radius also grant (1—2)% increased Cold Damage'],
                ['Liquid Envy', 'Sapphire', 'prefix', '(5—15)% increased Spell Damage'],
                ['Diluted Liquid Guilt', 'Emerald', 'prefix', '(5—16)% increased Cold Damage'],
                ['Nothing', 'Ruby', 'prefix', 'x']]
        bound, notes = build.bind_emotions(rows, bases, J_MODS, texts, info, J_REFS, J_WRAPS, J_CONDS)
        got = {(r['emotion'], r['base']): (r['mod'], r['set'], r.get('rad')) for r in bound}
        self.assertEqual(got[('Diluted Liquid Guilt', 'Sapphire')], ('JewelCold', 'normal', None))
        self.assertEqual(got[('Potent Liquid Ferocity', 'Sapphire')], ('CraftedSuffixEffect', 'crafted', None))
        # «+1 допустимых свойств-суффиксов»: свойство префиксов с нулём не видно — строка одна
        self.assertEqual(got[('Potent Liquid Contempt', 'Sapphire')], ('CraftedSuffixAllowed', 'crafted', None))
        # свойство из набора другого вида (жизнь при убийстве бывает только у Сапфира)
        self.assertEqual(got[('Liquid Disgust', 'Emerald')], ('JewelLifeOnKill', 'other', None))
        # «Очень большой» — по условию описания: не средний и не большой из обычного набора
        self.assertEqual(got[('Ancient Potent Liquid Melancholy', 'Time-Lost Sapphire')],
                         ('CraftedRadiusVeryLarge', 'crafted', None))
        # обёртка строки: значимые (ремесленное — в таблице торговли с кодом crafted), малые — как у свойства игры
        self.assertEqual(got[('Ancient Potent Liquid Ferocity', 'Time-Lost Sapphire')], ('CraftedRadiusCold', 'crafted', 'notable'))
        self.assertEqual(got[('Ancient Diluted Liquid Guilt', 'Time-Lost Sapphire')], ('JewelRadiusCold', 'normal', 'small'))
        # очернённое свойство — не обычный набор: строки эмоции у него нет; база не из каталога; числа не те
        self.assertNotIn(('Liquid Envy', 'Sapphire'), got)
        self.assertEqual(got[('Diluted Liquid Guilt', 'Emerald')], ('JewelCold', 'other', None))
        self.assertEqual(sorted(notes), sorted([
            'эмоция «Liquid Envy» на «Sapphire»: строки «(5—15)% increased Spell Damage» среди свойств игры нет',
            'эмоция «Diluted Liquid Guilt» на «Emerald»: числа строки «(5—16)% increased Cold Damage» не те, что у '
            'свойства игры JewelCold',
            'в таблице эмоций база «Ruby», которой нет среди баз каталога']))

    def test_emotion_property_in_two_lines(self):
        """Свойство в две строки (1.0: древняя густая меланхолия) пишется в таблице строками через \\n: находит свойство
        игры с тем же числом строк, каждая строка — на своём месте; числа — по строке и без знака («25% reduced» — это −25
        игры). Одна из двух строк, строки не по порядку или не то число — свойства нет; однострочная строка двухстрочному
        свойству не отвечает."""
        info = self.info()
        texts = dict(J_TEXTS)
        bases = build.build_bases(J_ITEMS)
        two = 'Upgrades Radius to Large\n25% reduced Effect of Small Passive Skills in Radius'
        rows = [['Ancient Potent Liquid Melancholy', 'Time-Lost Sapphire', 'prefix', two],
                ['Swapped', 'Time-Lost Sapphire', 'prefix', '25% reduced Effect of Small Passive Skills in Radius\nUpgrades Radius to Large'],
                ['Wrong number', 'Time-Lost Sapphire', 'prefix', 'Upgrades Radius to Large\n30% reduced Effect of Small Passive Skills in Radius'],
                ['One line', 'Time-Lost Sapphire', 'prefix', 'Upgrades Radius to Large']]
        bound, notes = build.bind_emotions(rows, bases, J_MODS, texts, info, J_REFS, J_WRAPS, J_CONDS)
        got = {r['emotion']: (r['mod'], r['set']) for r in bound}
        self.assertEqual(got['Ancient Potent Liquid Melancholy'], ('JewelRadiusLargeWeaker', 'normal'))
        self.assertNotIn('Swapped', got)
        self.assertEqual(got['Wrong number'], ('JewelRadiusLargeWeaker', 'normal'))      # строка та, числа не те — замечание
        self.assertEqual(got['One line'], ('JewelRadiusLarge', 'normal'))               # однострочная — однострочному
        self.assertEqual(sorted(notes), sorted([
            'эмоция «Swapped» на «Time-Lost Sapphire»: строки «25% reduced Effect of Small Passive Skills in Radius\n'
            'Upgrades Radius to Large» среди свойств игры нет',
            'эмоция «Wrong number» на «Time-Lost Sapphire»: числа строки «Upgrades Radius to Large\n30% reduced Effect of '
            'Small Passive Skills in Radius» не те, что у свойства игры JewelRadiusLargeWeaker']))
        self.assertEqual(build.plain_ranges([(-25, -25), (-15, -5), (3, 7)]), [(25, 25), (5, 15), (3, 7)])

    def test_jewel_part(self):
        info = self.info()
        texts, formats = dict(J_TEXTS), dict(J_FORMATS)
        bases = build.build_bases(J_ITEMS)
        hand = {'about': 'x', 'slots': {'rare': {'prefix': 2, 'suffix': 2}, 'src': 'рук.'},
                'tools': {'names': {'corrupt': 'Vaal Orb', 'gone': 'No Such Orb'}, 'src': 'текст предмета'},
                'catalysts': {'tags': {"Refined Tul's Catalyst": 'cold', 'Refined Nothing': 'cold'}, 'src': 'текст'},
                'quality': {'max': 20},
                'emotions': {'src': 'poe2db', 'rows': [['Diluted Liquid Guilt', 'Sapphire', 'prefix', '(5—15)% increased Cold Damage']]}}
        bound, more = build.bind_emotions(hand['emotions']['rows'], bases, J_MODS, texts, info, J_REFS, J_WRAPS, J_CONDS)
        build.add_radius_texts(texts, formats, J_WRAPS, build.radius_line_keys(J_MODS, texts, info['kinds'], bound))
        jw = build.build_jewels(hand, J_ITEMS, J_MODS, texts, formats, info, bound, more)
        self.assertEqual(jw['classes'], ['Jewel'])
        self.assertEqual([r['id'] for r in jw['desecrated']], ['AbyssJewelSpell', 'AbyssRadiusCold'])
        spell, cold = jw['desecrated']
        self.assertEqual((spell['side'], spell['lines'], spell['on']), ('P', ['spell_damage_+%'], [['intjewel', 1]]))
        self.assertEqual((cold['lines'], cold['rad']), (['radius_notable:cold_damage_+%'], 'notable'))
        self.assertEqual([(r['emotion'], r['id'], r['set']) for r in jw['crafted']], [('Diluted Liquid Guilt', 'JewelCold', 'normal')])
        # зачарование осквернения и оно же усиленное: усиленное знает, какое усилено
        self.assertEqual([(r['id'], r['lines']) for r in jw['corruption']], [('CorruptionJewelStrength1', ['additional_strength'])])
        self.assertEqual([(r['id'], r['from']) for r in jw['upgraded']], [('CorruptionUpgradeJewelStrength1', 'CorruptionJewelStrength1')])
        self.assertNotIn('side', jw['corruption'][0])
        # радиус: собственное свойство базы и что его увеличивает, по ступеням строки «Улучшает радиус до …»
        self.assertEqual(jw['radius'], {'base': 1000, 'sizes': [
            {'mod': 'JewelRadiusMedium', 'add': 150, 'step': 1, 'set': 'normal'},
            {'mod': 'JewelRadiusLarge', 'add': 300, 'step': 2, 'set': 'normal'},
            {'mod': 'JewelRadiusLargeWeaker', 'add': 300, 'step': 2, 'set': 'normal'},
            {'mod': 'CraftedRadiusVeryLarge', 'add': 500, 'step': 3, 'set': 'crafted'}]})
        self.assertEqual(jw['tools'], {'corrupt': {'name': 'Vaal Orb', 'drop': 35}})
        self.assertEqual(jw['catalysts'], {"Refined Tul's Catalyst": {'tag': 'cold', 'drop': 50,
                                                                       'mods': ['AbyssRadiusCold', 'JewelCold', 'JewelRadiusCold']}})
        # строки эмоций — в crafted, а не в правилах; ручные правила — как записаны
        self.assertEqual(jw['rules']['emotions'], {'src': 'poe2db'})
        self.assertEqual(jw['notes'], ['в правилах катализатор «Refined Nothing», которого нет в таблице предметов игры',
                                       'в правилах средство «No Such Orb», которого нет в таблице предметов игры',
                                       'у правила «quality» нет src'])

    def test_jewel_craft_pages(self):
        """Кусок 3: страница весов на каждую базу самоцвета — того же вида, что страницы poe2db: обычные свойства по
        меткам базы (вес — данных игры: 1, равные — оценка), очернённые (варианты черепа; владык нет), строки эмоций базы;
        база, которой обычным предметом не бывает (drop d), страницы не получает; места — правило класса."""
        info = self.info()
        texts, formats = dict(J_TEXTS), dict(J_FORMATS)
        hand = {'slots': {'magic': {'prefix': 1, 'suffix': 1}, 'rare': {'prefix': 2, 'suffix': 2}, 'src': 'рук.'},
                'emotions': {'src': 'poe2db', 'rows': [['Diluted Liquid Guilt', 'Sapphire', 'prefix', '(5—15)% increased Cold Damage'],
                                                       ['Liquid Disgust', 'Sapphire', 'suffix', 'Recover (1—2)% of maximum Life on Kill']]}}
        bases = build.build_bases(J_ITEMS)
        bound, more = build.bind_emotions(hand['emotions']['rows'], bases, J_MODS, texts, info, J_REFS, J_WRAPS, J_CONDS)
        build.add_radius_texts(texts, formats, J_WRAPS, build.radius_line_keys(J_MODS, texts, info['kinds'], bound))
        fams = build.build_mods(J_MODS, texts, formats, info)
        jw = build.build_jewels(hand, J_ITEMS, J_MODS, texts, formats, info, bound, more)
        pages, notes = build.jewel_pages(bases, J_MODS, fams, jw)
        self.assertEqual(notes, [])
        self.assertEqual(sorted(pages), ['Jewel_Emerald', 'Jewel_Sapphire', 'Jewel_Time-Lost_Sapphire'])
        sap = pages['Jewel_Sapphire']
        self.assertEqual((sap['class'], sap['bases'], sap['equal'], sap['reveal'], sap['slots']),
                         ('Jewel', ['Sapphire'], True, 'desecrated', {'magic': 1, 'rare': 2}))
        self.assertEqual([(m['id'], m['side'], m['w'], m['fams']) for m in sap['normal']],
                         [('JewelCold', 'P', 1, ['ColdDamagePercentage']), ('JewelLifeOnKill', 'S', 1, ['LifeOnKill'])])
        self.assertEqual(sap['normal'][0]['st'], [['cold_damage_+%', 5, 15]])
        # очернённые — только простые (у утерянного — обёртка радиуса), род — своей группой (варианты раскрытия разные)
        self.assertEqual([(m['id'], m['side'], m['fams'], m['w']) for m in sap['desecrated']],
                         [('AbyssJewelSpell', 'P', ['HybridAbyssSpell'], 1)])
        self.assertEqual([(m['emotion'], m['id'], m['side']) for m in sap['crafted']],
                         [('Diluted Liquid Guilt', 'JewelCold', 'P'), ('Liquid Disgust', 'JewelLifeOnKill', 'S')])
        self.assertEqual((sap['essence'], sap['perfect_essence']), ([], []))
        # Изумруд: свойства Сапфира на нём не бывают (вес — первая метка базы, как gamedata.fits)
        self.assertEqual(pages['Jewel_Emerald']['normal'], [])
        # утерянный: свойство узлов в радиусе — с обёрткой и в статах, и в строке (rad — каких узлов), свойство самого радиуса — без неё
        lost = pages['Jewel_Time-Lost_Sapphire']
        self.assertEqual((lost['bases'], lost['slots'], lost['reveal'], lost['crafted']), (['Time-Lost Sapphire'], sap['slots'], 'desecrated', []))
        self.assertEqual([(m['id'], m.get('rad'), m['lines']) for m in lost['normal'] + lost['desecrated']], [
            ('JewelRadiusCold', 'small', ['radius_small:cold_damage_+%']),
            ('JewelRadiusMedium', None, ['local_jewel_display_radius_change']),
            ('JewelRadiusLarge', None, ['local_jewel_display_radius_change']),
            ('JewelRadiusLargeWeaker', None, ['local_jewel_display_radius_change', 'local_jewel_small_passive_in_radius_effect_+%']),
            ('AbyssRadiusCold', 'notable', ['radius_notable:cold_damage_+%'])])
        self.assertEqual(lost['normal'][0]['st'], [['radius_small:cold_damage_+%', 1, 2]])
        self.assertFalse([m for p in (sap, pages['Jewel_Emerald']) for part in ('normal', 'desecrated', 'crafted') for m in p[part] if 'rad' in m])
        self.assertEqual(build.weight_on([['dexjewel', 1], ['intjewel', 3], ['default', 0]], ['jewel', 'intjewel', 'default']), 3)
        self.assertEqual(build.weight_on([['default', 0]], ['jewel']), 0)
        # база, что обычным предметом не бывает (признак d), — без страницы
        bases['Jewels/JewelInt']['drop'] = 'd'
        self.assertEqual(sorted(build.jewel_pages(bases, J_MODS, fams, jw)[0]), ['Jewel_Emerald', 'Jewel_Time-Lost_Sapphire'])

    def test_drop_flags_of_another_source(self):
        """Признак «падает обычным предметом» из другого источника (drops.json → more, свой src): база, которой в таблице вики
        нет, его получает; признак вики он не перекрывает."""
        drops = {'flags': {'Rings/R1': 'n'}, 'more': [{'src': 'poe2db', 'flags': {'Jewels/JewelInt': 'n', 'Rings/R1': 'd'}}]}
        bases = build.build_bases(J_ITEMS, drops)
        self.assertEqual(bases['Jewels/JewelInt']['drop'], 'n')
        self.assertEqual(bases['Jewels/JewelDex']['drop'], '-')
        rule = json.loads((Path(build.__file__).resolve().parent / 'extra' / 'drops.json').read_text(encoding='utf-8'))
        for block in rule['more']:
            self.assertTrue(block['src'] and block['date'] and block['game'])
            self.assertLessEqual(set(block['flags'].values()), {'n', 'r', 'd'})
            self.assertFalse(set(block['flags']) & set(rule['flags']))

    def test_radius_lines_in_client_layer(self):
        """Строка утерянного на языке клиента — обёртка игры этого языка вокруг написаний строки свойства."""
        import dat_pack
        import gzip
        strings = dat_pack.pack_table('ClientStrings', {
            'en': [{'Id': 'ModStatJewelAddToSmall', 'Text': '[SmallPassive|Small Passive] Skills in Radius also grant {0}'},
                   {'Id': 'JewelRadiusLabel', 'Text': 'Radius'}, {'Id': 'JewelRadiusLarge', 'Text': 'Large'}],
            'ru': [{'Id': 'ModStatJewelAddToSmall', 'Text': '[SmallPassive|Малые пассивные] умения в радиусе также дают: {0}'},
                   {'Id': 'JewelRadiusLabel', 'Text': 'Радиус'}, {'Id': 'JewelRadiusLarge', 'Text': 'Большой'}]}, ['Id', 'Text'])
        empty = lambda name, cols: dat_pack.pack_table(name, {'en': [], 'ru': []}, cols)      # noqa: E731
        tabs = {'ClientStrings': strings, 'BaseItemTypes': empty('BaseItemTypes', ['Id', 'Name']),
                'ItemClasses': empty('ItemClasses', ['Id', 'Name']), 'Characters': empty('Characters', ['Name']),
                'Ascendancy': empty('Ascendancy', ['Name']),
                'PassiveSkills': empty('PassiveSkills', ['Id', 'Name', 'PassiveSkillGraphId'])}
        csd = ('description\r\n\t1 cold_damage_+%\r\n\t2\r\n\t\t1|# "{0}% increased [Cold] Damage"\r\n'
               '\t\t#|-1 "{0}% reduced [Cold] Damage" negate 1\r\n'
               '\tlang "Russian"\r\n\t2\r\n\t\t1|# "{0}% увеличение урона от холода"\r\n'
               '\t\t#|-1 "{0}% уменьшение урона от холода" negate 1\r\n')
        negated = {}
        descs = build.parse_csd(csd, negated)
        cat = {'bases': {}, 'gems': {}, 'lang': {},
               'mods': {'k': {'lines': ['radius_small:cold_damage_+%', 'cold_damage_+%']}}}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            for name, tab in tabs.items():
                (Path(d) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            layers = build.build_client_layers(d, cat, descs, negated, [])
            self.assertEqual(build.radius_wraps(d), {'small': 'Small Passive Skills in Radius also grant {0}'})
        ru = layers['ru']
        self.assertEqual(ru['stats']['radius_small:cold_damage_+%'],
                         ['Малые пассивные умения в радиусе также дают: #% увеличение урона от холода',
                          'Малые пассивные умения в радиусе также дают: #% уменьшение урона от холода'])
        self.assertEqual(ru['less']['radius_small:cold_damage_+%'],
                         ['Малые пассивные умения в радиусе также дают: #% уменьшение урона от холода'])
        # подписи копии: «Радиус: Большой»
        self.assertEqual((ru['copy']['radius'], ru['copy']['radii']), ('Радиус', {'Большой': 'large'}))
        self.assertEqual(layers['en']['stats']['radius_small:cold_damage_+%'][0],
                         'Small Passive Skills in Radius also grant #% increased Cold Damage')


REAL = Path(__file__).resolve().parent / 'sources'
_REAL = {}


def real_catalogue():
    """Каталог из сохранённых источников проекта — один на прогон: его читают несколько наборов проверок (только читают)."""
    if 'cat' not in _REAL:
        _REAL['cat'] = build.build(build.current(REAL), ('ru', 'en'))
    return _REAL['cat']


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class JewelRealDataTest(unittest.TestCase):
    """Самоцветы на сохранённых источниках проекта: всё, что сборщик знает о них, и ни одного замечания."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()

    def test_counts_and_no_notes(self):
        cat = self.cat
        jewel_bases = sorted(b['name'] for b in cat['bases'].values() if b['class'] == 'Jewel')
        self.assertEqual(jewel_bases, ['Diamond', 'Emerald', 'Ruby', 'Sapphire', 'Time-Lost Diamond', 'Time-Lost Emerald',
                                       'Time-Lost Ruby', 'Time-Lost Sapphire', 'Timeless Jewel'])
        fams = {k: f for k, f in cat['mods'].items() if k.endswith('|misc')}
        mods = [m for f in fams.values() for m in f['mods']]
        # Числа — таблиц игры 1.0.0.2 (аффиксы каталога — catalog/dat_mods.py, 11.12.2026). В 0.5.5.10 было: 70 + 90 у
        # простых, 72 + 88 у утерянных (файл фактов, раздел 2), всего 320, с обёрткой радиуса 156, очернённых 44, третья
        # ступень радиуса +500. В 1.0 игра убрала у самоцветов скорость атаки по видам оружия, шансы ослепления,
        # кровотечения, отравления и др. и изменила ступень CraftedJewelRadiusExtraLargeSize (500 → 300).
        # Ожидания 69 + 74 у простых, 82 + 91 у утерянных и 138 с обёрткой (каталог 11.12.2026 до 22 ч) были ошибкой каталога,
        # а не игрой: обёртку радиуса сборщик брал только из таблицы торговли Exiled Exchange 2 (0.5.5), где новых строк 1.0
        # нет, — 16 свойств утерянных остались без обёртки, 15 из них слились в одно семейство с простым свойством того же
        # рода (JewelTrapDamage и JewelRadiusTrapDamage, мечи, кинжалы, Sand Disk, тени, Fissure …), а правило ниже относило
        # всё такое семейство к утерянным. Теперь обёртка — из данных игры (Mods.RadiusJewelType — поле radius_jewel_type).
        # Доказано страницами poe2db с данными 1.0, строки сверены в обе стороны (11.12.2026): Изумруд 76 из 76, Рубин 53
        # (29 + 24), Сапфир 60 (26 + 34), Алмаз 158 (75 + 83) — простых свойств ровно 75 + 83; утерянный Рубин 56 из 56, и
        # слова обёртки (Small / Notable) у всех 56 — те же, что в RadiusJewelType.
        side = lambda gen, radius: sum(len(f['mods']) for f in fams.values() if f['gen'] == gen          # noqa: E731
                                       and any(t.endswith('radius_jewel') for m in f['mods'] for t, w in m['on'] if w) == radius)
        self.assertEqual((side('prefix', False), side('suffix', False), side('prefix', True), side('suffix', True)),
                         (75, 83, 76, 82))
        # простое свойство и его двойник утерянного — в разных семействах
        self.assertEqual([k for k, f in fams.items() if len({any(t.endswith('radius_jewel') and w for t, w in m['on'])
                                                             for m in f['mods']}) > 1], [])
        self.assertEqual(len(mods), 316)
        self.assertEqual(sum(len(f['mods']) for f in fams.values() if f.get('rad')), 154)
        jw = cat['jewels']
        self.assertEqual(jw['notes'], [])
        self.assertEqual((len(jw['desecrated']), len(jw['crafted']), len(jw['corruption']), len(jw['upgraded'])), (42, 96, 11, 7))
        # числа свойств игры — 1000, +150, +300 и +300 — в единицах дерева: × 0,84 (reach_scale); вневременной — 1500
        self.assertEqual(jw['radius']['base'], 840)
        self.assertEqual([s['add'] for s in jw['radius']['sizes']], [126, 252, 252])
        self.assertEqual({r['within'] for r in cat['stats']['conquered'].values()}, {1260})
        self.assertEqual({k: v['drop'] for k, v in jw['tools'].items() if k in ('corrupt', 'desecrate')},
                         {'corrupt': 35, 'desecrate': 65})
        self.assertEqual({v['drop'] for v in jw['catalysts'].values()}, {50})

    def test_jewel_craft_pages_and_tools(self):
        """Страницы весов четырёх простых баз и четырёх утерянных (наборы по меткам вида — файл фактов, раздел 2), очернённые 27 + 3
        и 12, признак выпадения по poe2db, средства самоцветов в таблице уровней выпадения «Крафта». Числа — таблиц игры
        1.0.0.2 (в 0.5.5.10: Рубин 29 + 21, Изумруд 30 + 44, Сапфир 23 + 35, Алмаз 70 + 90, очернённых 29 + 3). Те же строки
        на страницах poe2db с данными 1.0, сверено в обе стороны 11.12.2026: Изумруд 34 + 42, Рубин 29 + 24, Сапфир
        26 + 34, Алмаз 75 + 83; очернённых у Рубина, Сапфира и Алмаза — 27 + 3. Утерянные — таблицы игры 1.0.1.2.2."""
        cat = self.cat
        pages = {k: p for k, p in cat['craft']['pages'].items() if p['class'] == 'Jewel'}
        lost = {k: pages.pop(k) for k in [k for k in pages if 'Time' in k]}
        self.assertEqual(sorted(pages), ['Jewel_Diamond', 'Jewel_Emerald', 'Jewel_Ruby', 'Jewel_Sapphire'])
        side = lambda p, part: tuple(sum(1 for m in p[part] if m['side'] == s) for s in 'PS')     # noqa: E731
        self.assertEqual({k: side(p, 'normal') for k, p in pages.items()},
                         {'Jewel_Ruby': (29, 24), 'Jewel_Emerald': (34, 42), 'Jewel_Sapphire': (26, 34), 'Jewel_Diamond': (75, 83)})
        self.assertEqual({side(p, 'desecrated') for p in pages.values()}, {(27, 3)})
        self.assertEqual({k: len(p['crafted']) for k, p in pages.items()},
                         {'Jewel_Ruby': 15, 'Jewel_Emerald': 15, 'Jewel_Sapphire': 15, 'Jewel_Diamond': 35})
        named = {b: (side(p, 'normal'), len(p['desecrated']), len(p['crafted'])) for p in lost.values() for b in p['bases']}
        self.assertEqual(named, {'Time-Lost Ruby': ((31, 25), 12, 14), 'Time-Lost Emerald': ((35, 43), 12, 14),
                                 'Time-Lost Sapphire': ((28, 35), 12, 14), 'Time-Lost Diamond': ((76, 82), 12, 34)})
        drop = {b['name']: b['drop'] for b in cat['bases'].values() if b['class'] == 'Jewel'}
        self.assertEqual(drop, {'Ruby': 'n', 'Emerald': 'n', 'Sapphire': 'n', 'Diamond': 'r', 'Time-Lost Diamond': 'r',
                                'Timeless Jewel': 'd', 'Time-Lost Ruby': '-', 'Time-Lost Emerald': '-', 'Time-Lost Sapphire': '-'})
        drops = cat['craft']['drops']
        # эмоции — только из Делириума, механики карт: пол 65 у тех, кому таблица игры пишет 1 (dropFloor, источник — src)
        self.assertEqual((drops['Preserved Cranium'], drops['Diluted Liquid Ire'], drops['Concentrated Liquid Isolation']),
                         (65, 65, 77))
        ancient = {n: lv for n, lv in drops.items() if n.startswith('Ancient ') and 'Liquid' in n}
        self.assertEqual((len(ancient), min(ancient.values()), ancient['Ancient Concentrated Liquid Isolation']), (13, 65, 77))
        # древние и густые эмоции падают с узлами атласа; древняя густая — с обоими
        atlas = cat['craft']['rules']['dropAtlas']
        self.assertEqual(set(atlas['AtlasDeliriumNotable16']), set(ancient))
        self.assertEqual({n.replace('Ancient ', '') for n in atlas['AtlasDeliriumNotable17']},
                         {'Potent Liquid Ferocity', 'Potent Liquid Contempt', 'Potent Liquid Melancholy'})
        self.assertIn('https://poe2db.tw/us/Liquid_Emotions', cat['craft']['rules']['src']['dropFloor'])
        self.assertEqual(cat['craft']['rules']['bones']['cranium'], {'classes': ['Jewel'], 'preserved': 'Preserved Cranium'})

    def test_words_of_the_russian_client(self):
        ru = self.cat['lang']['ru']
        self.assertEqual([ru['bases'][n] for n in ('Ruby', 'Emerald', 'Sapphire', 'Diamond', 'Time-Lost Ruby')],
                         ['Рубин', 'Изумруд', 'Сапфир', 'Алмаз', 'Утерянный рубин'])
        self.assertIn('Малые пассивные умения в радиусе также дают: #% увеличение урона от холода',
                      ru['stats']['radius_small:cold_damage_+%'])
        self.assertIn('Приспешники имеют #% к сопротивлению всем стихиям', ru['stats']['minion_elemental_resistance_%'])
        self.assertEqual(ru['copy']['radius'], 'Радиус')


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class BaseNamesRealTest(unittest.TestCase):
    """Имена баз на сохранённых источниках проекта — против таблицы предметов самой игры (BaseItemTypes), по записи базы."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()
        tab = build.read_dat(build.current(REAL), 'BaseItemTypes')
        by_key = {build.base_key(rid): rid for rid in cls.cat['bases']}
        rows = [(by_key[build.base_key(x)], n) for n, x in enumerate(tab['columns']['Id']) if build.base_key(x) in by_key]
        # {язык: {запись базы: (имя, притяжательная форма)}} — как их пишет клиент
        cls.said = {}
        for lang in cls.cat['lang']:
            local = build.dat_column(tab, 'Name', lang)
            if local:
                cls.said[lang] = {rid: (build.plain_name(local[n]), build.possessive_name(local[n])) for rid, n in rows if build.plain_name(local[n])}

    def test_a_base_has_the_name_of_what_falls(self):
        """На каждом языке база зовётся именем, которое стоит на падающей вещи. Было не так у «Храмового скипетра» по-русски и
        по-португальски и у «Studded Boots» по-испански, японски и китайски."""
        self.assertGreater(len(self.said), 9)
        falls = {}
        for rid, b in self.cat['bases'].items():
            if b.get('drop') == 'n':
                falls.setdefault(b['name'], []).append(rid)
        self.assertGreater(len(falls), 700)
        for lang, said in self.said.items():
            mine = self.cat['lang'][lang]['bases']
            self.assertEqual({en: mine.get(en) for en, recs in falls.items() if mine.get(en) not in {said[r][0] for r in recs if r in said} | (
                set() if any(r in said for r in recs) else {mine.get(en)})}, {}, lang)
        self.assertEqual(self.cat['lang']['ru']['bases']['Shrine Sceptre'], 'Храмовый скипетр')

    def test_no_name_of_the_game_is_lost(self):
        """Имя каждой записи базы на каждом языке где-нибудь да есть: у базы (bases) или у остальных (basesOther) — со своей записью;
        притяжательная форма — в basesPossessive или там же. Лишних имён и записей среди остальных нет."""
        for lang, said in self.said.items():
            layer = self.cat['lang'][lang]
            main, forms, other = layer['bases'], layer.get('basesPossessive') or {}, layer.get('basesOther') or {}
            want, known = {}, {en: set() for en in other}
            for rid, (name, form) in said.items():
                en = self.cat['bases'][rid]['name']
                if name != main[en]:
                    want.setdefault(en, {}).setdefault(name, []).append(rid)
                if form not in (None, main[en], forms.get(en)):
                    known.setdefault(en, set()).add(form)
            self.assertEqual({en: {x: ids for x, ids in more.items() if ids} for en, more in other.items()}, want, lang)
            self.assertEqual({en: {x for x, ids in more.items() if not ids} for en, more in other.items()}, known, lang)

    def test_the_table_of_names_agrees(self):
        """Таблица названий зовёт базу тем же именем, что слой языка: одного из имён базы, но не того, в ней нет."""
        for lang, layer in self.cat['lang'].items():
            names = (self.cat['names'].get(lang) or {}).get('names') or {}
            self.assertEqual({en: names[en] for en, more in (layer.get('basesOther') or {}).items() if names.get(en) in more}, {}, lang)


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class UniqueLinesRealTest(unittest.TestCase):
    """Строки уникальных предметов нынешней игры — на настоящем каталоге."""

    @classmethod
    def setUpClass(cls):
        import gzip
        cls.cat, src = real_catalogue(), build.current(REAL)
        cls.mods = json.loads((src / 'mods.json').read_text(encoding='utf-8'))
        cls.descs = build.parse_csd(gzip.decompress((src / 'dat' / 'stat_descriptions.csd.gz').read_bytes()).decode('utf-16'))

    def test_every_line_of_their_properties_is_known(self):
        """Каждый стат свойства уникального предмета, о котором игра что-то пишет, есть в строках каталога на каждом языке клиента."""
        told = {s for ids, by in self.descs if by.get('en') for s in ids}
        want = {s for stats in build.unique_props(self.mods) for s in stats if s in told}
        self.assertGreater(len(want), 1200)
        for lang, pack in self.cat['lang'].items():
            have = {s for key in pack['stats'] for s in key.split()}
            self.assertEqual(sorted(want - have)[:5], [], lang)

    def test_the_lines_of_the_unique_items_themselves(self):
        """Список уникальных раздела сайта (вики и poe2db, не наши правила отбора): строка вещи, какую игра пишет в описаниях свойств,
        в каталоге есть — на каждом из десяти языков. Не нашлась — свойство пришло из первой части под прежним именем: его запись
        ставят в OLD_UNIQUE_MODS."""
        import itemstats
        path = REAL.parent.parent / 'work' / 'site' / 'src' / 'uniques' / ('data-%s.json' % build.current(REAL).name)
        if not path.is_file():
            self.skipTest('нет данных раздела сайта этой версии')
        bare = lambda text: itemstats.search_form(re.sub(r'\(([-+]?[\d.,]+)[—–-]([-+]?[\d.,]+)\)', r'\1', text).replace('+', ''))      # noqa: E731
        said = {}
        for ids, by in self.descs:
            for lang, temps in by.items():
                said.setdefault(lang, {}).update((bare(build.placeholders_to_shape(t)), ' '.join(ids)) for t in temps)
        seen, bad = 0, {}
        for lang in ('en', 'ru', 'de', 'es', 'fr', 'ja', 'ko', 'pt', 'th', 'tr'):
            # свойство из двух сообщений («Чары выпускают … ⏎ Чары выпускают снаряды кольцом») список сайта держит двумя строками
            have = {bare(x) for shapes in self.cat['lang'][lang]['stats'].values() for sh in shapes for x in (sh, *sh.split('\n'))}
            for u in json.loads(path.read_text(encoding='utf-8'))['uniques']:
                for text in u['lines'].get(lang) or ():
                    form = bare(text)
                    if form in said[lang] and u['cls'] != 'Relic':      # строки реликвий — в другом файле описаний игры
                        seen += 1
                        if form not in have:
                            bad.setdefault((lang, form), (said[lang][form], u['en']))
        self.assertEqual({k: v for k, v in bad.items() if not v[0].startswith('dummy_display')}, {})     # «Дарует умение: …» читают иначе
        self.assertGreater(seen, 18000)


    def test_a_number_written_twice(self):
        """Во фразе строки # больше, чем у строки статов, лишь тогда, когда игра пишет одно число дважды («#% увеличение брони ⏎ #%
        увеличение уклонения»), и стат у такой строки один: на этом стоит itemstats.write_line."""
        want, got = {ids[0] for ids, by in self.descs if len(ids) == 1 and any(x.count('{0') > 1 for x in by.get('en') or ())}, set()
        for lang, pack in self.cat['lang'].items():
            got |= {key for key, shapes in pack['stats'].items() for x in shapes if x.count('#') > len(key.split())}
        self.assertGreater(len(got), 3)
        self.assertEqual(got - want, set())


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class UniqueBasesRealTest(unittest.TestCase):
    def test_every_unique_has_a_base(self):
        """База есть у каждого уникального предмета, кроме тех, о ком таблица catalog/extra/uniques.json говорит, что её не
        называет никто; запись таблицы, которую уже называет источник, — лишняя."""
        cat = real_catalogue()
        hand = json.loads((Path(build.__file__).resolve().parent / 'extra' / 'uniques.json').read_text(encoding='utf-8'))
        known = {b['name'] for b in cat['bases'].values()}
        uniques = cat['uniques']
        self.assertEqual(sorted(n for n, u in uniques.items() if not u.get('bases')), sorted(hand['none']))
        self.assertEqual({n: uniques[n]['bases'] for n in hand['bases']}, {n: [row['base']] for n, row in hand['bases'].items()})
        self.assertEqual({n: u['bases'] for n, u in uniques.items() if set(u.get('bases') or ()) - known}, {})

    def test_the_base_is_the_one_the_game_names(self):
        """Уникальный стоит на той базе, которую называет таблица самой игры: её название первое, base — её запись. Кованой первая база не
        бывает: на ней вещь только перековали. Было не так у «Pragmatism» и «Runeseeker's Call»."""
        cat = real_catalogue()
        said = {u['name']: u['base'] for u in json.loads((build.current(REAL) / 'uniques.json').read_text(encoding='utf-8')).values()
                if u.get('base') and not u.get('is_alternate_art')}
        self.assertGreater(len(said), 280)
        self.assertEqual({n: (path, cat['uniques'][n].get('base')) for n, path in said.items()
                          if build.base_key(cat['uniques'][n].get('base')) != build.base_key(path)}, {})
        self.assertEqual({n: u['bases'] for n, u in cat['uniques'].items() if u.get('base') and u['bases'][0] != cat['bases'][u['base']]['name']}, {})
        self.assertEqual({n: u['bases'] for n, u in cat['uniques'].items() if u['bases'] and re.match('Runeforged|Runemastered', u['bases'][0])}, {})
        self.assertEqual([cat['uniques'][n]['bases'][0] for n in ('Pragmatism', "Runeseeker's Call")], ['Maji Platemail', 'Runic Fork'])


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class GemNamesRealTest(unittest.TestCase):
    """Имена камней на сохранённых источниках проекта — против таблицы предметов самой игры (BaseItemTypes), по коду камня."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()
        cls.tab = build.read_dat(build.current(REAL), 'BaseItemTypes')
        cls.at = {}             # {код камня: номера строк таблицы}
        for n, path in enumerate(cls.tab['columns']['Id']):
            gid = path.rsplit('/', 1)[-1]
            if gid in cls.cat['gems']:
                cls.at.setdefault(gid, []).append(n)

    def said(self, lang, pick):
        """{английское название: имена записей камней, для которых pick(запись), на языке lang}."""
        out, local = {}, build.dat_column(self.tab, 'Name', lang)
        for gid, rows in self.at.items():
            gem = self.cat['gems'][gid]
            if gem.get('name') and pick(gem):
                out.setdefault(gem['name'], set()).update({build.plain_name(local[n]) for n in rows} - {''})
        return {en: names for en, names in out.items() if names}

    def test_every_gem_a_player_cuts_is_named_by_its_own_record(self):
        """На каждом языке клиента имя камня, который огранивают, — имя такой записи, а не умения, которое он вызывает, и не
        одноимённого умения предмета. Было не так у 4 камней по-русски, у 1 по-испански, у 1 по-японски и у 1 по-тайски."""
        langs = [lang for lang in self.cat['lang'] if build.dat_column(self.tab, 'Name', lang)]
        self.assertGreater(len(langs), 9)
        for lang in langs:
            cut, gems = self.said(lang, lambda g: g.get('level')), self.cat['lang'][lang]['gems']
            self.assertGreater(len(cut), 700, lang)
            self.assertEqual({en: (gems.get(en), names) for en, names in cut.items() if gems.get(en) not in names}, {}, lang)

    def test_no_name_of_the_game_is_lost(self):
        """Имя каждой записи камня на каждом языке где-нибудь да есть: у камня (gems) или у остальных (gemsOther)."""
        for lang, layer in self.cat['lang'].items():
            if not build.dat_column(self.tab, 'Name', lang):
                continue
            gems, other = layer['gems'], layer.get('gemsOther') or {}
            self.assertEqual({en: names - {gems.get(en), en} - set(other.get(en) or ()) for en, names in self.said(lang, bool).items()
                              if names - {gems.get(en), en} - set(other.get(en) or ())}, {}, lang)
            self.assertEqual([en for en, more in other.items() if not more or {gems.get(en), en} & set(more)], [], lang)

    def test_every_word_of_the_game_about_a_price_in_ward_is_known(self):
        """Свойства умений игры о цене и трате барьера: каждое — или цена (build.SPENDS), или число от неё. Новое свойство патча тест
        назовёт: без него камень, что тратит барьер, остался бы без отметки, а запас героя — завышенным."""
        beside = {'added_cold_damage_%_ward_cost', 'added_physical_damage_%_ward_cost', 'active_skill_generates_%_of_ward_spent_as_glory',
                  'runic_fortress_stun_threshold_+%_final_per_10_ward_spent', 'support_healing_runes_healing_per_ward_spent_%',
                  'rune_ward_requires_%_maximum_ward_to_perform', 'animus_exchange_gain_%_maximum_life_spent_as_ward'}
        skills = json.loads((build.current(REAL) / 'skills.json').read_text(encoding='utf-8'))
        said = {x['id'] for r in skills.values() for ss in r['stat_sets'] for x in ss['static']['stats']
                if re.search(r'(^|_)ward(_|$)', x['id']) and re.search(r'cost|spen[dt]|requires', x['id'])}
        self.assertEqual(said - beside, set(build.SPENDS['ward']))
        # своя цена в барьере — у умений игры (таблица GrantedEffects); помечены камни и таких умений, и поддержки
        self.assertEqual({c for r in skills.values() for c in r.get('costs') or ()} - {'Mana'}, {'Ward', 'WardPerMinute'})
        spends = {g['name'] for g in self.cat['gems'].values() if g.get('spends') == ['ward']}
        self.assertLessEqual({'Skyfall', 'Refutation', 'Runic Reprieve', 'Runic Infusion', "Olroth's Hubris", 'Fist Of Kalguur'}, spends)
        # цены в таблице игры у них нет, о трате говорит описание: «constantly drains your Runic Ward», «Spend Runic Ward to instantly Revive …»
        self.assertLessEqual({'Leylines', 'Eternal March'}, spends)
        self.assertFalse({'Ice Nova', 'Animus Exchange', 'Remnants of Kalguur', 'Iron Ward', 'Sorcery Ward'} & spends)

    def test_names_of_the_russian_client(self):
        self.assertEqual({en: self.cat['lang']['ru']['gems'][en] for en in (
            'Accelerated Growth', 'Bone Shrapnel', 'Crater', 'Elemental Discharge', 'Ice Fragments', 'Parry', 'Decay')},
            {'Accelerated Growth': 'Ускоренный рост', 'Bone Shrapnel': 'Костяная шрапнель', 'Crater': 'Кратер',
             'Elemental Discharge': 'Разряд стихий', 'Ice Fragments': 'Куски льда', 'Parry': 'Парирование', 'Decay': 'Тлен'})
        # чего русский клиент не перевёл, остаётся английским; что перевёл в 1.0.1 (до того — одно английское) — по-русски
        self.assertEqual({en: self.cat['lang']['ru']['gems'][en] for en in ('Fervent Cry', 'Rapid Reposition', 'Blazing Glare', "Greatwolf's Bane")},
                         {'Fervent Cry': 'Fervent Cry', 'Rapid Reposition': 'Rapid Reposition', 'Blazing Glare': 'Слепящий свет',
                          "Greatwolf's Bane": 'Проклятие Великого волка'})

    def test_a_skill_of_an_item_has_the_name_written_on_the_item(self):
        """Имя, которым клиент пишет умение в строке «Дарует умение» (ActiveSkills), есть в слое каждого языка: у самого умения (gems) или среди
        имён, по которым его узнают (gemsOther). Раньше не хватало 159 имён, из них 51 — французского. Русские имена — со строк предметов на
        сайте торговли."""
        folder = build.current(REAL)
        tab, skills = build.read_dat(folder, 'ActiveSkills'), json.loads((folder / 'skills.json').read_text(encoding='utf-8'))
        at = {x: n for n, x in enumerate(tab['columns']['Id'])}
        bases = {t for b in self.cat['bases'].values() for t in b.get('grants') or ()}
        given = bases | {x['skill'] for u in self.cat['uniques'].values() for x in u.get('grants') or () if isinstance(x, dict) and x.get('skill')}
        rows = [(g['name'], at[skills[g['skills'][0]]['active_skill']['id']]) for gid, g in self.cat['gems'].items()
                if g.get('type') != 'support' and (gid in given or g['name'] in given) and g.get('skills')]
        self.assertGreater(len(rows), 200)
        for lang, layer in self.cat['lang'].items():
            local = build.dat_column(tab, 'DisplayedName', lang)
            if local:
                lost = {en: build.plain_name(local[n]) for en, n in rows
                        if build.plain_name(local[n]) not in {'', layer['gems'].get(en), en} | set((layer.get('gemsOther') or {}).get(en) or ())}
                self.assertEqual(lost, {}, lang)
        self.assertEqual({en: self.cat['lang']['ru']['gems'][en] for en in (
            'Lightless Stalker', 'Requiem', 'Idle Hands', "Valako's Charge", 'Spirit of Ngamahu', 'Skeletal Warrior')},
            {'Lightless Stalker': 'Бессветный охотник', 'Requiem': 'Сочинение реквиема', 'Idle Hands': 'Праздные руки', "Valako's Charge": 'Раж Валако',
             'Spirit of Ngamahu': 'Духи Нгамаху', 'Skeletal Warrior': 'Приспешник скелет-воин'})


@unittest.skipUnless(all((build.current(REAL) / f).exists() for f in ('mods.json', 'base_items.json', 'poe2db')),
                     'нужны catalog/sources (mods.json, base_items.json, poe2db/)')
class CraftGameSetRealTest(unittest.TestCase):
    """Страницы весов «Крафта» из сохранённых источников проекта = таблица игры — сверка ведущей 16.12.2026 правилами самой
    программы: свойство каталога своё для страницы, если gamedata.fits — «да» хотя бы для одной базы с признаком n, у
    которой страница класса (planner/craftplan.class_page; page_of с задания 4 отдаёт страницу, отобранную по базе) — эта
    страница; недостающих и лишних нет ни на одной странице, базы страницы у сборщика (page_bases) — те же, что у
    программы. До этой сверки каталог 1.0.0.3.2-early терял 25 ступеней: шанс
    критического удара перчаток (Gloves_int, Gloves_str_int — по 5; выжимка убрала как «чужие»: оценка poe2db — у шлемов
    и амулетов), перезарядку энергетического щита нательных доспехов (Body_Armours_int, _str_int — по 3; так же) и три
    свойства гранат самострела (9; на странице poe2db их нет — они только на базе «Trarthan Cannon», метка cannon) —
    теперь они на страницах, и вес у каждой — не флаг 1."""

    @classmethod
    def setUpClass(cls):
        folder = build.current(REAL)
        items = json.loads((folder / 'base_items.json').read_text(encoding='utf-8'))
        mods = json.loads((folder / 'mods.json').read_text(encoding='utf-8'))
        drops = Path(build.__file__).resolve().parent / 'extra' / 'drops.json'
        cls.bases = build.build_bases(items, json.loads(drops.read_text(encoding='utf-8')) if drops.is_file() else {})
        cls.fams = build.build_mods(mods, {})
        cls.craft = build.build_craft(build.read_digest(folder), mods, {}, None, {}, (), cls.bases, cls.fams)

    def test_every_page_is_the_game_table(self):
        import craftplan  # noqa: E402 — planner/: путь к нему кладёт сборщик (build.py)
        import gamedata  # noqa: E402
        pages = self.craft['pages']
        cat = {'craft': {'pages': pages}}
        tiers = [m for fam in self.fams.values() for m in fam['mods']]
        found = {}
        for b in self.bases.values():
            page = craftplan.class_page(cat, b) if b.get('drop') in ('n', 'r') else None
            if page is not None:
                found.setdefault(id(page), {}).setdefault(b['drop'], []).append(b)
        self.assertTrue(pages)
        for slug, page in pages.items():
            mine = found.get(id(page)) or {}
            mine = mine.get('n') or mine.get('r')
            self.assertTrue(mine, slug)                       # у каждой страницы poe2db есть падающая база, а нет — особым путём
            self.assertEqual([b['name'] for b in build.page_bases(page, self.bases)], [b['name'] for b in mine], slug)
            own = {m['id'] for m in tiers if any(gamedata.fits(m, b['tags']) for b in mine)}
            have = [m['id'] for m in page['normal']]
            self.assertEqual(len(have), len(set(have)), slug)
            self.assertEqual((sorted(own - set(have)), sorted(set(have) - own)), ([], []), slug)

    def test_lost_tiers_are_back(self):
        crit = ['CriticalStrikeChance%d' % i for i in range(1, 6)]
        recharge = ['EnergyShieldRechargeRate4', 'EnergyShieldRechargeRate5______', 'EnergyShieldRechargeRate6']
        grenade = (['GrenadeSkillAdditionalCooldownUse3', 'GrenadeSkillAdditionalProjectile1',
                    'GrenadeSkillAdditionalProjectile2'] + ['GrenadeSkillCooldownRecovery%d' % i for i in range(1, 7)])
        want = {'Gloves_int': crit, 'Gloves_str_int': crit, 'Body_Armours_int': recharge, 'Body_Armours_str_int': recharge,
                'Crossbows': grenade}
        for slug, ids in want.items():
            weight = {m['id']: m['w'] for m in self.craft['pages'][slug]['normal']}
            self.assertEqual([(i, weight.get(i, 0) > 1) for i in ids], [(i, True) for i in ids], slug)
        # строк без id игры нет — замечания о них нет
        self.assertFalse([n for n in self.craft['notes'] if n.startswith('свойств, которых нет в данных игры')])

    def test_no_own_line_keeps_the_flag(self):
        """Своя строка с флагом 1 вместо веса получает оценку (дополнение 1 к заданию 3): на страницах poe2db нет ни одной
        строки с весом 1. «Скорость сотворения чар» колец (5 ступеней) и амулетов (6): оценка «типичная ступень», с 1.0.1 ещё и
        умноженная по словам GGG (est ggg; test_the_frequency_ggg_changed)."""
        pages = self.craft['pages']
        self.assertEqual([(slug, m['id']) for slug, p in pages.items() for m in p['normal'] if m['w'] <= 1], [])
        cast = {slug: [m['est'] for m in pages[slug]['normal'] if m['id'].startswith('CastSpeedJewellery')]
                for slug in ('Rings', 'Amulets')}
        self.assertEqual(cast, {'Rings': ['ggg'] * 5, 'Amulets': ['ggg'] * 6})

    def test_the_frequency_ggg_changed(self):
        """Частоту свойств, которую сменила GGG (catalog/poe2db_digest.py CHANGES), в страницах видно: ни у одной строки записи
        нет прежнего веса — он умножен (est ggg) или poe2db уже дал новый."""
        pd = build.digest_tools()
        for change in pd.CHANGES:
            for slug in change['pages']:
                rows = [m for m in self.craft['pages'][slug]['normal'] if set(m['fams']) & set(change['fams'])]
                self.assertTrue(rows, (slug, change['fams']))
                self.assertEqual([(m['id'], m['w'], m.get('est')) for m in rows
                                  if m.get('est') != 'ggg' and (m.get('est') or m['w'] == change['was'])], [], slug)
                if change['was']:
                    self.assertEqual([(m['id'], m['w']) for m in rows if m.get('est') == 'ggg'
                                      and m['w'] != round(change['was'] * change['by'])], [], slug)


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class CraftFinishRealTest(unittest.TestCase):
    """Чем доводят готовый предмет, на сохранённых источниках: числа ручных правил corrupt, raise и bench — те же, что в
    данных игры, где игра их пишет. Разошлись — поправить правило: проверка плана «так рано не получить» считает по нему."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()
        cls.craft = cls.cat['craft']

    def test_enchantments_of_corruption(self):
        """Сто зачарований, и у каждого — усиленное: у тех же баз, того же свойства, больше обычного."""
        plain = {r['id']: r for r in self.craft['corrupted'] if not r.get('up')}
        up = {r['id'].replace('CorruptionUpgrade', 'Corruption'): r for r in self.craft['corrupted'] if r.get('up')}
        self.assertEqual((len(plain), set(up)), (100, set(plain)))
        for mid, r in plain.items():
            self.assertEqual(r['on'], up[mid]['on'], mid)
            self.assertTrue(any(w and any(tag in b['tags'] for b in self.cat['bases'].values()) for tag, w in r['on']), mid)
            for (sid, lo, hi), (sid_up, lo_up, hi_up) in zip(r['st'], up[mid]['st']):
                self.assertGreaterEqual(max(abs(lo_up), abs(hi_up)), max(abs(lo), abs(hi)), mid)
                if mid not in ('CorruptionIgniteChanceIncrease1', 'CorruptionShockChanceIncrease1'):
                    self.assertEqual(sid, sid_up, mid)

    def test_levels_of_the_means(self):
        rules, areas = self.craft['rules'], self.cat['areas']
        self.assertEqual({n: self.craft['drops'][n] for n in build.finishers(rules)},
                         {'Vaal Orb': 35, 'Omen of Sanctification': 80})
        siphoner = next(r for r in rules['raise'] if r.get('roll') == 10)
        self.assertEqual(areas['IncursionTemple']['level'], siphoner['zone'])
        self.assertEqual(areas['G2_13']['level'], rules['bench']['zone'])

    def test_quality_of_jewellery(self):
        """Предел качества: 20% и 10% нагнетателем, свойство базы и строка сущности — из данных игры."""
        rows = self.craft['rules']['raise']
        self.assertTrue(all(set(r) - {'zone', 'by', 'classes'} in ({'roll'}, {'quality'}) for r in rows))
        rule = {c: r['quality'] for r in rows if r.get('quality') for c in r['classes']}
        limit = 'local_maximum_quality_+'
        for cls in ('Ring', 'Amulet', 'Body Armour'):
            bases = [b for b in self.cat['bases'].values() if b['class'] == cls]
            own = max([v[1] for b in bases for i in b.get('implicits') or () for r in [self.cat['implicits'][i]]
                       for s, v in zip(r['stats'], r['vals']) if s == limit] or [0])
            line = max([x[2] for p in self.craft['pages'].values() if p['class'] == cls for part in p.values()
                        if isinstance(part, list) for m in part for x in m['st'] if x[0] == limit] or [0])
            self.assertEqual(rule[cls], 20 + 10 + own + line, cls)
        takes = {self.cat['bases'][k]['class'] for k, b in self.cat['bases'].items() for i in b.get('implicits') or ()
                 if 'item_can_have_catalyst_quality_in_addition_to_base_quality' in self.cat['implicits'][i]['stats']}
        self.assertEqual(set(rule), {'Ring', 'Amulet'} | takes)

    def test_grades_of_the_bench(self):
        """Три малых — обычная, три обычных — большая: 16 родов рун и 19 родов сущностей."""
        below, same, above = self.craft['rules']['bench']['grades']
        drops = self.craft['drops']
        kinds = [n[len(below):] for n in drops if n.startswith(below)]
        kinds = [n for n in kinds if same + n in drops and above + n in drops]
        runes, essences = [n for n in kinds if n.endswith(' Rune')], [n for n in kinds if n.startswith('Essence of ')]
        self.assertEqual((len(runes), len(essences), len(kinds)), (16, 19, 35))


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class CraftLordsRealTest(unittest.TestCase):
    """Очернённые свойства страниц весов на сохранённых источниках: у каждой строки — то свойство, о котором игра пишет то
    же, что выжимка, и ровно те, что выпадают. 22.12.2026: пять строк трёх страниц стояли с id прежних свойств игры, у
    которых все веса 0, — «увеличение» вместо «больше», с другими числами."""

    # страница, прежнее свойство → новое и его числа в игре 1.0
    PAIRS = [
        ('Foci', 'AbyssModFocusKurgalPrefixInvocationSpellDamage', 'AbyssModFocusKurgalPrefixInvocationMoreSpellDamage',
         [['abyss_mod_damage_+%_final_with_invocated_spells', 17, 25]]),
        ('Staves', 'AbyssModStaffAmanamuPrefixSpellDamageWithSpellsThatCostLife',
         'AbyssModStaffAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife',
         [['abyss_mod_spell_damage_+%_final_with_spells_that_cost_life', 71, 81]]),
        ('Wands', 'AbyssModWandAmanamuPrefixSpellDamageWithSpellsThatCostLife',
         'AbyssModWandAmanamuPrefixMoreSpellDamageWithSpellsThatCostLife',
         [['abyss_mod_spell_damage_+%_final_with_spells_that_cost_life', 43, 49]]),
        ('Wands', 'AbyssModWandAmanamuPrefixHybridSpellAndMinionDamage',
         'AbyssModWandAmanamuPrefixHybridMoreSpellAndIncreasedMinionDamage',
         [['minion_damage_+%', 55, 64], ['wand_mod_all_spell_damage_+%_final', 33, 37]]),
        ('Wands', 'AbyssModWandKurgalPrefixInvocatedSpellDamage', 'AbyssModWandKurgalPrefixInvocatedMoreSpellDamage',
         [['abyss_mod_damage_+%_final_with_invocated_spells', 45, 55]])]

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()
        folder = build.current(REAL)
        cls.mods = json.loads((folder / 'mods.json').read_text(encoding='utf-8'))
        cls.digest = build.read_digest(folder)
        cls.game = build.digest_tools().GameText(cls.mods, build.digest_tools().descriptions(folder))

    def test_five_pairs_of_1_0(self):
        pages, notes = self.cat['craft']['pages'], '\n'.join(self.cat['craft']['notes'])
        everywhere = {r['id'] for p in pages.values() for part in ('normal', 'essence', 'perfect_essence', 'desecrated')
                      for r in p[part]}
        for slug, old, new, st in self.PAIRS:
            rows = [r for r in pages[slug]['desecrated'] if r['id'] == new]
            self.assertEqual([r['st'] for r in rows], [st], new)
            self.assertNotIn(old, everywhere)
            self.assertFalse(any(w['weight'] for w in self.mods[old]['spawn_weights']), old)
            # id выжимки — ещё прежний: замена названа в замечаниях сборки
            if any(r['id'] == old for r in self.digest[slug]['desecrated']):
                self.assertIn('%s, а не %s' % (new, old), notes)

    @staticmethod
    def drops(m, tags):
        return next((w['weight'] for w in m['spawn_weights'] if w['tag'] in tags), 0) > 0

    def test_every_row_is_the_line_of_the_page(self):
        """Каждой очернённой строке выжимки — своё свойство страницы каталога, о котором игра пишет то же теми же числами.
        Со страницами остальных классов (22.12.2026) пришли ещё два случая: строка свойства, которое на базах страницы не
        выпадает (таблица игры, lord_set её отбросил), и строка мечей, где poe2db писал не то, что игра («увеличение» штрафа
        вместо «уменьшение»), — свойство у неё по таблице игры, а разницу называет сборка. На страницах от 24.12.2026 (игра
        1.0.1) обе строки мечей исправлены: таких строк больше нет."""
        notes, odd = '\n'.join(self.cat['craft']['notes']), []
        for slug, page in self.digest.items():
            bases = build.page_bases(self.cat['craft']['pages'][slug], self.cat['bases'])
            left = [r['id'] for r in self.cat['craft']['pages'][slug]['desecrated']]
            for r in page['desecrated']:
                own = [mid for mid in left if self.game.says(mid, r['text'])]
                if not own and not any(self.drops(self.mods[r['id']], b['tags']) for b in bases):
                    continue
                if not own:
                    self.assertIn('«%s» — %s, а игра пишет' % (r['text'], r['id']), notes, slug)
                    own = [r['id']]
                    odd.append((slug, r['id']))
                left.remove(r['id'] if r['id'] in own else own[0])
            self.assertEqual(left, [], slug)
        self.assertEqual(sorted(odd), [])

    def test_every_page_has_what_drops_there(self):
        """Набор очернённых свойств страницы — ровно таблица игры: первая метка свойства, что есть у падающей базы страницы, —
        с весом; повторов нет, владыка и имя — того же свойства."""
        for slug in self.digest:                    # страницы самоцветов собирает своё правило, владык у них нет
            page = self.cat['craft']['pages'][slug]
            bases = build.page_bases(page, self.cat['bases'])
            self.assertTrue(bases, slug)
            own = sorted(mid for mid, m in self.mods.items() if m.get('domain') == 'desecrated'
                         and m['generation_type'] in ('prefix', 'suffix') and any(self.drops(m, b['tags']) for b in bases))
            self.assertEqual(sorted(r['id'] for r in page['desecrated']), own, slug)
            for r in page['desecrated']:
                m = self.mods[r['id']]
                self.assertIn('%s_mod' % r['lord'], [w['tag'] for w in m['spawn_weights'] if w['weight']], r['id'])
                self.assertEqual((r['name'], r['lvl'], r['side']),
                                 (m['name'], m['required_level'], m['generation_type'][0].upper()), r['id'])


class LayerOrderTest(unittest.TestCase):
    """Порядок написаний строки свойства в слое языка (merge_layer, words_behind): первым — Exiled Exchange 2, пока его слова
    не отстали от клиента; прежнее написание не пропадает — по нему узнаётся копия, снятая до обновления игры."""

    GAME_EN = {'stats': {'pierce': ['#% Surpassing chance to Pierce a target'], 'poison': ['Poisons deal Damage #% faster'],
                         'gold': ['#% increased Gold found in this Area'], 'scare': ['#% chance to Intimidate for # seconds'],
                         'cull': ['Critical Hits have Culling Strike'], 'forms': ['#% increased bonuses from forms']}}
    EE2_EN = {'stats': {'pierce': ['#% Surpassing chance to Pierce a target'], 'poison': ['Poisons deal Damage #% faster'],
                        'gold': ['#% increased Gold found in your Maps'], 'scare': ['#% chance to Intimidate for 4 seconds'],
                        'cull': ['Critical Hits have Culling Strike'], 'forms': ['#% increased bonuses from forms']}}
    GAME = {'stats': {'pierce': ['#% к превосходящему шансу пронзить врага'], 'poison': ['Яд наносит урон на #% быстрее'],
                      'gold': ['#% больше золота в области'], 'scare': ['#% шанс устрашить на # секунды'],
                      'cull': ['Критические удары] добивают'], 'forms': ['#% increased bonuses from forms']},
            'less': {'poison': ['Яд наносит урон на #% медленнее']}, 'gameEnglish': ['forms']}
    EE2 = {'stats': {'pierce': ['#% Surpassing chance to Pierce a target'], 'poison': ['Яды наносят урон на #% быстрее'],
                     'gold': ['#% больше золота на ваших картах'], 'scare': ['#% шанс устрашить на 4 секунды'],
                     'cull': ['Критические удары добивают'], 'forms': ['#% увеличение бонусов форм'], 'trade': ['Строка торговли']},
           'less': {'poison': ['Яды наносят урон на #% медленнее']}}

    def test_words_of_the_client_first_where_the_table_is_behind(self):
        got = build.merge_layer(self.GAME, self.EE2, {}, (self.GAME_EN, self.EE2_EN))['stats']
        self.assertEqual(got['pierce'], ['#% к превосходящему шансу пронзить врага', '#% Surpassing chance to Pierce a target'])
        self.assertEqual(got['poison'], ['Яд наносит урон на #% быстрее', 'Яды наносят урон на #% быстрее'])

    def test_the_table_stays_first_otherwise(self):
        got = build.merge_layer(self.GAME, self.EE2, {}, (self.GAME_EN, self.EE2_EN))['stats']
        # другое описание; те же слова с числом текста; скобка разметки; у клиента нет строки этого языка; у клиента нет ключа
        self.assertEqual([got[k][0] for k in ('gold', 'scare', 'cull', 'forms', 'trade')],
                         ['#% больше золота на ваших картах', '#% шанс устрашить на 4 секунды', 'Критические удары добивают',
                          '#% увеличение бонусов форм', 'Строка торговли'])
        self.assertEqual(build.merge_layer(self.GAME, self.EE2, {})['stats']['pierce'][0], '#% Surpassing chance to Pierce a target')

    def test_the_opposite_line_by_its_own_english(self):
        """У «наоборот» (less) — свои английские строки: нет их — сравнить не с чем, порядок прежний."""
        en = [{'less': {'poison': ['Poisons deal Damage #% slower']}}] * 2
        for english, first in ((en, 'Яд наносит урон на #% медленнее'), ((self.GAME_EN, self.EE2_EN), 'Яды наносят урон на #% медленнее')):
            self.assertEqual(build.merge_layer(self.GAME, self.EE2, {}, english)['less']['poison'][0], first)


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class GameLinesRealTest(unittest.TestCase):
    """Строки игры у свойств предметов на сохранённых источниках (задание 3, вторая часть, 16.12.2026): у каждого семейства
    аффиксов, что выпадает на падающих базах, есть строки; у каждой строки страниц весов и у каждого стата свойства
    предметов (вещи и сущности, очернённые, самоцветы), который игра описывает, — написание на всех 10 языках клиента. До
    правки: 3 семейства без строк (физ. урон % оружия, он же с меткостью, болты самострела — ключ описания игры из двух
    статов, а свойство несёт один), 147 статов свойств без строки в слоях языка; у описаний без блока языка (французский у
    «больше урона от чар», русский у «бонусов форм») написания не было — клиент пишет основную, английскую строку."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()
        cls.langs = sorted(cls.cat['lang'])

    def test_families_that_drop_have_lines(self):
        import gamedata  # noqa: E402 — planner/: путь к нему кладёт сборщик (build.py)
        drop = [b for b in self.cat['bases'].values() if b.get('drop') == 'n']
        bare = [f['type'] for f in self.cat['mods'].values() if not f.get('lines')
                and any(gamedata.fits(m, b['tags']) for m in f['mods'] for b in drop)]
        self.assertEqual(bare, [])
        lines = {f['type']: (f['lines'], f['fmt']) for f in self.cat['mods'].values()
                 if f['type'] in ('LocalPhysicalDamagePercent', 'LocalIncreasedPhysicalDamagePercentAndAccuracyRating',
                                  'AdditionalAmmo')}
        self.assertEqual(lines, {
            'LocalPhysicalDamagePercent': (['local_physical_damage_+%'], ['#%']),
            'LocalIncreasedPhysicalDamagePercentAndAccuracyRating': (['local_physical_damage_+%', 'local_accuracy_rating'],
                                                                     ['#%', '+#']),
            'AdditionalAmmo': (['base_number_of_crossbow_bolts'], ['#'])})

    def test_every_page_line_in_every_language(self):
        self.assertEqual(len(self.langs), 11)          # десять языков клиента и турецкий (у игры — с 1.0)
        bad = []
        for slug, page in self.cat['craft']['pages'].items():
            for part in ('normal', 'essence', 'perfect_essence', 'desecrated', 'crafted'):
                for m in page.get(part) or ():
                    if not m.get('lines'):
                        bad.append((slug, part, m['id']))
                    for key in m.get('lines') or ():
                        miss = [lang for lang in self.langs if not (self.cat['lang'][lang].get('stats') or {}).get(key)]
                        if miss:
                            bad.append((slug, part, m['id'], key, miss))
        self.assertEqual(bad, [])

    def test_every_item_property_in_every_language(self):
        """У каждого стата, что несёт свойство предметов любого класса (вещи и сущности, очернённые, самоцветы) и что игра
        описывает, — строка в каждом слое языка, и на этом языке; английская в неанглийском слое — только там, где у
        описания игры нет блока этого языка (клиент пишет основную, английскую), и такой ключ назван в gameEnglish слоя
        (дополнение 2 к заданию 3: 25 пар «тип свойства — язык» из перечня раздела сайта — так у самой игры 1.0.0.3.2;
        в 1.0.0.4.3 игра дописала корейскую строку «Surpassing chance to Pierce» — пары с ko больше нет)."""
        import gzip
        folder = build.current(REAL)
        mods = json.loads((folder / 'mods.json').read_text(encoding='utf-8'))
        blocks = {}
        for ids, by in build.parse_csd(gzip.decompress(
                (folder / 'dat' / 'stat_descriptions.csd.gz').read_bytes()).decode('utf-16')):
            for s in ids:
                blocks.setdefault(s, set()).update(by)
        en = self.cat['lang']['en']['stats']
        keys = {}
        for key in en:
            for s in key.split():
                keys.setdefault(s, []).append(key)
        bad, count, english = [], 0, set()
        for stats in build.item_props(mods):
            for s in stats:
                if s not in blocks:
                    continue                # такой стат игра не пишет вовсе
                count += 1
                fit = [k for k in keys.get(s, ()) if set(k.split()) <= set(stats)]
                if not fit:
                    bad.append((s, None))
                    continue
                key = max(fit, key=lambda k: len(k.split()))
                for lang in self.langs:
                    layer = self.cat['lang'][lang]
                    forms = layer['stats'].get(key)
                    if not forms:
                        bad.append((s, key, lang, 'нет строки'))
                    elif lang != 'en' and forms[0] in en.get(key, ()):
                        # строку программа пишет первым написанием: английская — только если у игры нет блока этого языка,
                        # и это сказано в gameEnglish
                        if any(lang in blocks.get(x, ()) for x in key.split()) or key not in layer.get('gameEnglish', ()):
                            bad.append((s, key, lang, 'английская'))
                        english.add((key, lang))
        self.assertGreater(count, 3000)
        self.assertEqual(bad, [])
        # у самой игры нет строки этого языка — так у «бонусов форм» и «Surpassing chance to Pierce» по-французски и
        # по-португальски (корейскую строку пронзания игра дописала в 1.0.0.4.3, русские и испанские — в 1.0.1)
        self.assertEqual([sorted(lang for k, lang in english if k == key) for key in ('shapeshift_form_stats_effect_+%', 'base_chance_to_pierce_%')],
                         [['fr', 'pt', 'tr']] * 2)
        self.assertNotIn('local_physical_damage_+%', {k for k, lang in english if lang != 'tr'})
        # турецкий блок у описаний игры 1.0 — лишь у 4994 из 11 396: остальные строки турецкий клиент пишет по-английски
        self.assertIn(('local_physical_damage_+%', 'tr'), english)
        self.assertGreater(sum(1 for _k, lang in english if lang == 'tr'), 300)

    def test_line_of_the_game_in_every_language(self):
        stats = {lang: self.cat['lang'][lang]['stats'] for lang in self.langs}
        # описание без французского блока: клиент пишет основную, английскую строку — так и слой, и ключ назван в gameEnglish;
        # русскую игра дописала в 1.0.1
        self.assertEqual([stats[lang]['shapeshift_form_stats_effect_+%'][0] for lang in ('fr', 'en', 'ru')],
                         ['#% increased bonuses gained from Shapeshifting forms'] * 2
                         + ['#% увеличение бонусов, получаемых от форм, в которые вы превращаетесь'])
        self.assertEqual(stats['de']['shapeshift_form_stats_effect_+%'][0], '#% erhöhte erhaltene Boni von Gestaltwandelformen')
        game_english = {lang: set(self.cat['lang'][lang].get('gameEnglish') or ()) for lang in self.langs}
        self.assertEqual(sorted(lang for lang, keys in game_english.items() if 'shapeshift_form_stats_effect_+%' in keys),
                         ['fr', 'pt', 'tr'])
        # у турецкого клиента своей строки нет и тут (турецкий блок у описаний игры 1.0 — лишь у половины)
        self.assertEqual((game_english['en'], 'local_physical_damage_+%' in set().union(
            *(keys for lang, keys in game_english.items() if lang != 'tr'))), (set(), False))
        self.assertIn('local_physical_damage_+%', game_english['tr'])
        # строка из части статов описания: недостающий стат — ноль, вариант игры для нуля, число первым
        self.assertEqual([stats[lang]['local_physical_damage_+%'][0] for lang in ('ru', 'en', 'de')],
                         ['#% увеличение физического урона', '#% increased Physical Damage', '#% erhöhter physischer Schaden'])
        self.assertEqual(self.cat['lang']['ru']['less']['local_physical_damage_+%'], ['#% уменьшение физического урона'])

    def test_the_first_words_in_every_language(self):
        """Первой фразой строку зовут без числа. Она — на языке слоя, если игра перевела хоть одну с теми же местами чисел (турецкий перевод
        игры неполный), и не убыль у того, что бывает прибавкой: «ещё одно проклятие» на пяти языках звалось «на одно меньше»."""
        same = lambda text: ' '.join(text.replace('+', '').split()).lower().rstrip('.')      # noqa: E731
        en = {key: {same(x) for x in forms} for key, forms in self.cat['lang']['en']['stats'].items()}
        bad, half = [], 0
        for lang in self.langs:
            layer = self.cat['lang'][lang]
            for key, forms in layer['stats'].items():
                own = [x for x in forms if same(x) not in en.get(key, ()) and x.count('#') == forms[0].count('#')]
                half += lang == 'tr' and 0 < len(own) < len(forms)
                if lang != 'en' and own and same(forms[0]) in en.get(key, ()):
                    bad.append((lang, key, forms[0], own[0]))
        self.assertEqual(bad, [])
        self.assertGreater(half, 50)
        curses = 'number_of_additional_curses_allowed'
        self.assertEqual([lang for lang in self.langs if self.cat['lang'][lang]['stats'][curses][0] in self.cat['lang'][lang]['less'].get(curses, ())], [])

    def test_copy_of_a_weapon_with_physical_damage(self):
        """Копия оружия с «% увеличения физического урона» узнаётся: до правки у семейства не было строк — копия такого
        свойства не находила (fam None), и сравнение по статам его не видело."""
        import itemcopy  # noqa: E402
        ru = ('Класс предмета: Самострелы\nРедкость: Редкий\nБуря костей\nПрочный самострел\n--------\n'
              'Уровень предмета: 30\n--------\n'
              '{ Префикс "Тяжёлый" (Уровень: 8) — Урон, Физический, Атака }\n45(40-49)% увеличение физического урона\n'
              '{ Префикс "Оруженосца" (Уровень: 8) — Урон, Физический, Атака }\n17(15-19)% увеличение физического урона\n'
              '+18(16-20) к меткости\n')
        en = ('Item Class: Crossbows\nRarity: Rare\nBone Storm\nSturdy Crossbow\n--------\nItem Level: 30\n--------\n'
              '{ Prefix Modifier "Heavy" (Tier: 8) — Damage, Physical, Attack }\n45(40-49)% increased Physical Damage\n'
              '{ Prefix Modifier "Squire\'s" (Tier: 8) — Damage, Physical, Attack }\n17(15-19)% increased Physical Damage\n'
              '+18(16-20) to Accuracy Rating\n')
        want = ['LocalPhysicalDamagePercent|prefix|local_physical_damage_+%',
                'LocalIncreasedPhysicalDamagePercentAndAccuracyRating|prefix|local_physical_damage_+% local_accuracy_rating']
        for text in (ru, en):
            item = itemcopy.identify(self.cat, itemcopy.parse(text))
            self.assertEqual((item['cls_id'], [m['fam'] for m in item['mods']]), ('Crossbow', want))


# Описания игры (вид stat_descriptions.csd) для чисел строк вставок: два числа в строке, вариант «наоборот» (negate), число в
# самом тексте, вариант словами для одного значения, строка без числа, число со знаком из текста, число с обработчиком, «+»
# самого текста, стат с описанием рядом со статом без описания (скрытым)
CSD_AUG = '''description
\t2 local_minimum_added_fire_damage local_maximum_added_fire_damage
\t1
\t\t# # "Adds {0} to {1} [Fire|Fire] Damage"
description
\t1 maximum_mana_+%
\t2
\t\t1|# "{0}% increased maximum [Mana|Mana]"
\t\t#|-1 "{0}% reduced maximum [Mana|Mana]" negate 1
description
\t1 spell_skills_fire_2_additional_projectiles_final_chance_%
\t1
\t\t# "{0}% chance for [Spell] Skills to fire 2 additional [Projectile|Projectiles]"
description
\t1 number_of_additional_arrows
\t2
\t\t1 "Bow [Attack|Attacks] fire an additional Arrow"
\t\t# "Bow [Attack|Attacks] fire {0} additional Arrows"
description
\t1 base_cannot_be_ignited
\t1
\t\t# "Cannot be [Ignite|Ignited]"
description
\t1 physical_attack_damage_taken_+
\t1
\t\t# "{0:+d} Physical Damage taken from [Attack] [Hit|Hits]"
description
\t1 local_critical_strike_chance
\t1
\t\t# "{0:+d}% to [Critical|Critical Hit] Chance" divide_by_one_hundred 1
description
\t1 gain_armour_equal_to_strength
\t1
\t\t# "+1 to [Armour] per [Strength]"
description
\t1 local_maximum_suffixes_allowed_+
\t2
\t\t-1|1 "{0:+d} Suffix Modifier allowed"
\t\t# "{0:+d} Suffix Modifiers allowed"
'''


def aug(kind, level, limit, **cats):
    """Запись таблицы вставок игры: категория -> (строки текста игры, статы)."""
    return {'type_id': kind, 'required_level': level, 'limit': limit,
            'categories': {c.replace('_', ' '): {'stat_text': t, 'stats': [{'id': s} for s in st]} for c, (t, st) in cats.items()}}


class AugmentNumbersTest(unittest.TestCase):
    """Задание 7А работы «Возможные свойства», К1 (17.12.2026): у каждой категории вставки — числа каждой строки по порядку
    текста игры (nums), вид числа строки (fmt) и сам текст игры по-английски дословно (text, Дополнение 2). До правки у 91
    категории из 503 чисел не было вовсе (vals: None — чисел в тексте не столько, сколько статов: «25% chance for Spell
    Skills to fire 2 additional Projectiles», «Bow Attacks fire an additional Arrow»), а у «30% reduced maximum Mana» число
    было без признака варианта «наоборот»."""

    SRC = {
        'Metadata/Items/SoulCores/RuneFire': aug('Rune', 15, None, Martial_Weapon=(['Adds 7 to 11 [Fire|Fire] Damage'], [
            'local_minimum_added_fire_damage', 'local_maximum_added_fire_damage'])),
        'Metadata/Items/SoulCores/IdolTwo': aug('Idol', 50, '1', Wand_or_Staff=([
            '25% chance for [Spell] Skills to fire 2 additional [Projectile|Projectiles]', '30% reduced maximum [Mana|Mana]'], [
            'spell_skills_fire_2_additional_projectiles_final_chance_%', 'maximum_mana_+%'])),
        'Metadata/Items/SoulCores/RuneArrow': aug('Rune', 50, '1', Bow=(['Bow [Attack|Attacks] fire an additional Arrow'], [
            'number_of_additional_arrows'])),
        'Metadata/Items/SoulCores/RuneLegacy': aug('Rune', 0, "1 [AldursLegacy|Aldur's Legacy]", Body_Armour=([
            'Cannot be [Ignite|Ignited]', '-10 Physical Damage taken from [Attack] [Hit|Hits]'], [
            'base_cannot_be_ignited', 'physical_attack_damage_taken_+']), Two_Hand_Mace=([
            '+3% to [Critical|Critical Hit] Chance'], ['local_critical_strike_chance'])),
        'Metadata/Items/SoulCores/RuneOdd': aug('Rune', 0, None, Helmet=(['Something else entirely'], ['maximum_mana_+%']),
                                               Boots=(['A secret'], ['secret_stat'])),
        'Metadata/Items/SoulCores/RuneFace': aug('Rune', 65, None, Gloves=(['+1 to [Armour] per [Strength]'], [
            'gain_armour_equal_to_strength'])),
        'Metadata/Items/SoulCores/RuneSuffix': aug('Rune', 0, '1', All=(['[AllowedModCountChange|+1 Suffix Modifier allowed]'], [
            'local_maximum_suffixes_allowed_+', 'local_maximum_mods_allowed_+']), Buckler=([], [
            'local_maximum_suffixes_allowed_+', 'local_maximum_mods_allowed_+'])),
        'Metadata/Items/SoulCores/RunePrice': aug('Rune', 0, '1', Ring=(['30% reduced maximum [Mana|Mana]'], ['maximum_mana_+%']),
                                                 Boots=(['30% increased maximum [Mana|Mana]'], ['maximum_mana_+%']), Helmet=([
                                                     '-10 Physical Damage taken from [Attack] [Hit|Hits]',
                                                     'Adds 7 to 11 [Fire|Fire] Damage'], [
                                                     'physical_attack_damage_taken_+', 'local_minimum_added_fire_damage',
                                                     'local_maximum_added_fire_damage'])),
    }
    ITEMS = {'Metadata/Items/SoulCores/RuneFire': {'name': 'Desert Rune'}, 'Metadata/Items/SoulCores/IdolTwo': {'name': 'Two Idol'},
             'Metadata/Items/SoulCores/RuneArrow': {'name': 'Arrow Rune'}, 'Metadata/Items/SoulCores/RuneLegacy': {'name': 'Legacy Rune'},
             'Metadata/Items/SoulCores/RuneOdd': {'name': 'Odd Rune'}, 'Metadata/Items/SoulCores/RuneFace': {'name': 'Face Rune'},
             'Metadata/Items/SoulCores/RuneSuffix': {'name': 'Suffix Rune'},
             'Metadata/Items/SoulCores/RunePrice': {'name': 'Price Rune'}}

    def run_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            import gzip
            (Path(tmp) / 'dat').mkdir()
            (Path(tmp) / 'dat' / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(CSD_AUG.encode('utf-16')))
            texts, formats = {}, {}
            build.add_csd_texts(texts, formats, tmp)
        hands, facts = [], []
        build.parse_csd(CSD_AUG, handlers=hands)
        out = build.build_augments(self.SRC, self.ITEMS, texts)
        before = json.loads(json.dumps(out))
        lost = build.augment_numbers(out, self.SRC, hands, formats, facts)
        return out, before, lost, hands, facts

    def test_a_price_keeps_its_minus(self):
        """«30% reduced maximum Mana» — −30 и в vals, не только в nums (22.12.2026): по vals «Крафт» пишет строку вставки и
        считает её, и цена вставки выходила прибавкой. Минус — и у числа, и у слова; числа рядом с ценой — без него."""
        out, _before, _lost, _h, _facts = self.run_numbers()
        on = out['RunePrice']['on']
        self.assertEqual({k: (r['stats'], r['vals'], r['nums']) for k, r in on.items()}, {
            'Ring': (['maximum_mana_+%'], [-30], [[-30]]), 'Boots': (['maximum_mana_+%'], [30], [[30]]),
            'Helmet': (['physical_attack_damage_taken_+', 'local_minimum_added_fire_damage', 'local_maximum_added_fire_damage'],
                       [-10, 7, 11], [[-10], [7, 11]])})

    def test_handlers_of_the_game_description(self):
        _out, _before, _lost, hands, _facts = self.run_numbers()
        mana = next(vs for codes, vs in hands if codes == ('maximum_mana_+%',))
        self.assertEqual(mana, [('{0}% increased maximum Mana', ['1|#'], []), ('{0}% reduced maximum Mana', ['#|-1'], ['negate', '1'])])
        crit = next(vs for codes, vs in hands if codes == ('local_critical_strike_chance',))
        self.assertEqual(crit, [('{0:+d}% to Critical Hit Chance', ['#'], ['divide_by_one_hundred', '1'])])

    def test_numbers_of_every_line(self):
        out, before, lost, _h, facts = self.run_numbers()
        on = {(a['name'], c): r for a in out.values() for c, r in a['on'].items()}
        # два числа строки; число стата и число самого текста — по порядку текста, у строки «наоборот» — со знаком минус
        self.assertEqual((on['Desert Rune', 'Martial Weapon']['nums'], on['Desert Rune', 'Martial Weapon']['fmt']), ([[7, 11]], ['#']))
        self.assertEqual((on['Two Idol', 'Wand or Staff']['nums'], on['Two Idol', 'Wand or Staff']['fmt']), ([[25, 2], [-30]], ['#%', '#%']))
        # вариант словами ровно для одного значения — числом варианта; строка без числа — пустой список; минус самого
        # текста — минус; число с обработчиком — как пишет игра (3, а не 300)
        self.assertEqual(on['Arrow Rune', 'Bow']['nums'], [[1]])
        self.assertEqual((on['Legacy Rune', 'Body Armour']['nums'], on['Legacy Rune', 'Body Armour']['fmt']), ([[], [-10]], ['#', '+#']))
        self.assertEqual((on['Legacy Rune', 'Two Hand Mace']['nums'], on['Legacy Rune', 'Two Hand Mace']['fmt']), ([[3]], ['+#%']))
        # прежние поля — как были, у чисел vals прибавился знак; новые — только nums, fmt и text
        for (name, cat_name), r in on.items():
            old = before[next(k for k, a in before.items() if a['name'] == name)]['on'][cat_name]
            self.assertEqual({k: v for k, v in r.items() if k not in ('nums', 'fmt', 'text', 'vals')},
                             {k: v for k, v in old.items() if k != 'vals'})
            self.assertEqual(r['vals'] and [abs(v) for v in r['vals']], old['vals'])
        # text — дословно, без разметки, по строкам lines; строку не сверить или строк нет — весь текст игры категории
        self.assertEqual(on['Two Idol', 'Wand or Staff']['text'],
                         ['25% chance for Spell Skills to fire 2 additional Projectiles', '30% reduced maximum Mana'])
        self.assertEqual(on['Legacy Rune', 'Body Armour']['text'], ['Cannot be Ignited', '-10 Physical Damage taken from Attack Hits'])
        self.assertEqual((on['Odd Rune', 'Helmet']['text'], on['Odd Rune', 'Boots']['text']), (['Something else entirely'], ['A secret']))
        # по строке с числами — числа статов для augment_fill: со знаком игры, у варианта словами — число условия; с ними
        # описание игры, его английский вариант этой строки и статы вставки
        got = {(f['name'], f['key']): f for f in facts}
        self.assertEqual(len(facts), sum(len(r['lines']) for r in on.values() if 'nums' in r))
        mana = got['Two Idol', 'maximum_mana_+%']
        self.assertEqual((mana['nums'], mana['vals'], mana['codes'], mana['en'], mana['cat']), (
            [-30], {'maximum_mana_+%': -30.0}, ('maximum_mana_+%',), ('{0}% reduced maximum Mana', ['#|-1'], ['negate', '1']),
            'Wand or Staff'))
        self.assertEqual(mana['have'], ('spell_skills_fire_2_additional_projectiles_final_chance_%', 'maximum_mana_+%'))
        self.assertEqual((got['Arrow Rune', 'number_of_additional_arrows']['nums'], got['Arrow Rune', 'number_of_additional_arrows']['vals']),
                         ([1], {'number_of_additional_arrows': 1.0}))
        fire = got['Desert Rune', 'local_minimum_added_fire_damage local_maximum_added_fire_damage']
        self.assertEqual((fire['nums'], fire['vals']), ([7, 11], {'local_minimum_added_fire_damage': 7.0, 'local_maximum_added_fire_damage': 11.0}))
        self.assertEqual((before['IdolTwo']['on']['Wand or Staff']['vals'], before['RuneArrow']['on']['Bow']['vals']), (None, None))
        # «+» самого текста игры — и в виде числа строки (Legacy of Facebreaker: «+1 to Armour per Strength», Дополнение 5)
        self.assertEqual((on['Face Rune', 'Gloves']['nums'], on['Face Rune', 'Gloves']['fmt']), ([[1]], ['+#']))
        # стат без описания игры (скрытый) строк у остальных не отнимает: строка — у описанного, vals нет, как и было
        # («Триумф Серли»); текста игры нет — строк нет («Идол Шёлка» у баклера)
        suffix = on['Suffix Rune', 'All']
        self.assertEqual((suffix['lines'], suffix['vals'], suffix['nums'], suffix['fmt'], suffix['text']),
                         (['local_maximum_suffixes_allowed_+'], None, [[1]], ['+#'], ['+1 Suffix Modifier allowed']))
        self.assertEqual((on['Suffix Rune', 'Buckler']['lines'], on['Suffix Rune', 'Buckler']['text']), (None, []))
        # чисел взять неоткуда — категория без nums и в перечне: текст не сверить с описанием игры, строки текста нет
        self.assertNotIn('nums', on['Odd Rune', 'Helmet'])
        self.assertNotIn('nums', on['Odd Rune', 'Boots'])
        self.assertEqual(lost, [('Odd Rune', 'Helmet', 'Something else entirely', 'строку «maximum_mana_+%» не сверить с описанием игры'),
                                ('Odd Rune', 'Boots', 'A secret', 'у свойства нет строки текста (lines)'),
                                ('Suffix Rune', 'Buckler', '—', 'у свойства нет строки текста (lines)')])


# Описания игры для правила записи строки вставки (Дополнение 5 задания 7): число самого текста в английском и тайском
# порядке, число текста раньше числа стата, «наоборот», строка без числа у значения от 100, своё число японского текста,
# вариант «весь блокированный урон», вариант словами, секунды из миллисекунд, другой пересчёт числа, неизвестный пересчёт,
# два варианта с разным порядком мест чисел, «+1» самого текста, две тысячи с точкой между разрядами (pt «2.000»), «+» у
# числа стата в другом порядке мест (de, zh), «+» у числа в шаблоне pt, которого нет в английском виде числа, и число без
# «+» в шаблоне ko, у которого fmt «+» поставил бы
CSD_FILL = """description
\t1 spell_skills_fire_2_additional_projectiles_final_chance_%
\t1
\t\t# "{0}% chance for [Spell] Skills to fire 2 additional [Projectile|Projectiles]"
\tlang "Thai"
\t1
\t\t# "สกิลเวท มีโอกาสยิงโพรเจกไทล์ เพิ่มเติม 2 ลูก {0}%"
description
\t1 gain_guard_%_of_max_ward_for_2s_every_4s
\t1
\t\t# "Every 4 seconds, gain [Guard] equal to {0}% of maximum [RunicWard|Runic Ward] for 2 seconds"
description
\t1 maximum_mana_+%
\t2
\t\t1|# "{0}% increased maximum [Mana|Mana]"
\t\t#|-1 "{0}% reduced maximum [Mana|Mana]" negate 1
\tlang "German"
\t2
\t\t1|# "{0}% erhöhtes maximales Mana"
\t\t#|-1 "{0}% verringertes maximales Mana" negate 1
description
\t1 curse_on_block_enfeeble_chance_%
\t2
\t\t1|99 "{0}% chance to Curse Enemies with [Enfeeble] on [Block]"
\t\t100|# "Curse Enemies with [Enfeeble] on [Block]"
description
\t1 base_life_gained_on_enemy_death
\t1
\t\t# "Gain {0} Life per enemy killed"
\tlang "Japanese"
\t1
\t\t# "倒した敵1体ごとに{0}のライフを獲得する"
description
\t1 damage_blocked_%_recouped_as_mana
\t2
\t\t100 "All Damage [Block|Blocked] is Recouped as Mana"
\t\t# "{0}% of Damage [Block|Blocked] is Recouped as Mana"
\tlang "German"
\t2
\t\t100 "Geblockter Schaden wird als Mana wiedergewonnen"
\t\t# "{0}% des geblockten Schadens werden als Mana wiedergewonnen"
description
\t1 number_of_additional_arrows
\t2
\t\t1 "Bow [Attack|Attacks] fire an additional Arrow"
\t\t# "Bow [Attack|Attacks] fire {0} additional Arrows"
description
\t1 companions_onslaught_on_mark_hit_ms
\t2
\t\t1000 "Companions gain [Onslaught] for {0} second when they Hit your Marked targets" milliseconds_to_seconds 1
\t\t# "Companions gain [Onslaught] for {0} seconds when they Hit your Marked targets" milliseconds_to_seconds 1
\tlang "German"
\t2
\t\t1000 "Gefährten erhalten für {0} Sekunde Ansturm" milliseconds_to_seconds 1
\t\t# "Gefährten erhalten für {0} Sekunden Ansturm" milliseconds_to_seconds 1
description
\t1 local_critical_strike_chance
\t1
\t\t# "{0:+d}% to [Critical|Critical Hit] Chance" divide_by_one_hundred 1
\tlang "French"
\t1
\t\t# "{0:+d}% de Chances de Coup critique" divide_by_ten_1dp_if_required 1
description
\t1 odd_things_count
\t1
\t\t# "{0} odd things" add_one 1
\tlang "Spanish"
\t2
\t\t5 "cinco cosas raras" add_one 1
\t\t# "{0} cosas raras" add_one 1
description
\t2 armour_per_x_strength_a armour_per_x_strength_b
\t2
\t\t1|# # "{0} Armour per {1} Strength"
\t\t#|-1 # "{1} Strength per {0} Armour"
\tlang "Traditional Chinese"
\t2
\t\t1|# # "每{1}力量{0}護甲"
\t\t#|-1 # "每{1}力量{0}護甲"
description
\t1 gain_armour_equal_to_strength
\t1
\t\t# "+1 to [Armour] per [Strength]"
\tlang "Traditional Chinese"
\t1
\t\t# "每1力量+1護甲值"
description
\t1 energy_shield_recharge_starts_after_spending_2000_mana_every_2_seconds
\t1
\t\t# "Energy Shield Recharge starts after spending a total of 2000 Mana, no more than once every 2 seconds"
\tlang "Portuguese"
\t1
\t\t# "Recarga do escudo de energia se inicia após gastar um total de 2.000 de mana, não mais que uma vez a cada 2 segundos"
description
\t1 evasion_rating_per_10_maximum_ward
\t1
\t\t# "{0:+d} to [Evasion|Evasion Rating] per 10 maximum [RunicWard|Runic Ward]"
\tlang "German"
\t1
\t\t# "{0:+d} zu Ausweichwert pro 10 maximaler Runenschutz"
\tlang "Traditional Chinese"
\t1
\t\t# "每10最大符文守護{0:+d}閃避值"
\tlang "Korean"
\t1
\t\t# "최대 룬 결계 10당 회피 {0}"
description
\t1 companion_damage_per_dead_companion
\t1
\t\t# "Companions deal {0}% more Damage for each different type of dead Companion you have"
\tlang "Portuguese"
\t1
\t\t# "Companheiros causam +{0}% de dano para cada tipo de companheiro morto diferente que você tiver"
"""

RE_LINE_NUMBER = re.compile(r'(?:(?<![\w.])-)?\d+(?:\.\d+)?')


def rule_line(layer, key, nums, fmt='#'):
    """Строка вставки на языке слоя по правилу К1 (Дополнение 5 задания 7 и «Уточнение 2») — как её пишет часть Б: целое
    augmentFill — число стата nums[целое], строка — число самого текста, как есть; «+» из fmt — у «#», что берёт nums[0];
    None — на этом языке не пишется (augmentOff или не записать: тогда английская строка, потом text)."""
    less = (layer.get('less') or {}).get(key)
    neg = any(n < 0 for n in nums) and bool(less)
    spell = ((less if neg else (layer.get('stats') or {}).get(key)) or [None])[0]
    if key in (layer.get('augmentOff') or ()) or not isinstance(spell, str):
        return None
    n = spell.count('#')
    at = (layer.get('augmentFill') or {}).get(key, list(range(n)))
    if n > len(at) or any(not isinstance(i, str) and i >= len(nums) for i in at[:n]):
        return None
    for i in at[:n]:
        plus = '+' if not isinstance(i, str) and i == 0 and not neg and fmt.startswith('+') and nums[0] > 0 else ''
        spell = spell.replace('#', i if isinstance(i, str) else plus + '%g' % (abs(nums[i]) if neg else nums[i]), 1)
    return spell


def plus_extra(line, text):
    """Есть ли в записанной строке «+» у числа, у которого текст игры его не пишет (дополнение 3: лишнего «+» быть не должно;
    без «+», который игра пишет, — можно). Числа строки и текста — те же, по порядку."""
    def signs(t):
        return [m.start() > 0 and t[m.start() - 1] == '+' for m in RE_LINE_NUMBER.finditer(t or '')]
    return any(a and not b for a, b in zip(signs(line), signs(text)))


def numbers_wrong(line, text, nums):
    """Сверка en («Уточнение к дополнению 5»): числа записанной строки — числа text, а где в text цифр нет, — числа nums."""
    want = line_numbers(text) if line_numbers(text) else [float(x) for x in nums]
    return line_numbers(line) != want and line_numbers(line) != line_numbers(text)


def line_numbers(text):
    """Числа строки по порядку, со знаком минус перед числом («-20%»; в «4-6» минус — не знак)."""
    return [float(x) for x in RE_LINE_NUMBER.findall(text or '')]


class AugmentFillTest(unittest.TestCase):
    """Задание 7А, Дополнение 5 (17.12.2026): правило К1 — augmentFill (номера nums для «#», где «по очереди» неверно) и
    augmentOff (на языке верно не записать). Верно — то, что пишет сама игра: вариант описания этого языка, который игра
    берёт для значения вставки. До правки augmentOff считал «первые n чисел на n «#»»: строки, где число текста стоит раньше
    числа стата, уходили в английский, хоть верная расстановка есть (на русской странице — 21 строка)."""

    SRC = {
        'Metadata/Items/SoulCores/IdolTwo': aug('Idol', 50, '1', Wand_or_Staff=([
            '25% chance for [Spell] Skills to fire 2 additional [Projectile|Projectiles]', '30% reduced maximum [Mana|Mana]'], [
            'spell_skills_fire_2_additional_projectiles_final_chance_%', 'maximum_mana_+%'])),
        'Metadata/Items/SoulCores/RuneMana': aug('Rune', 10, None, Helmet=(['30% increased maximum [Mana|Mana]'], ['maximum_mana_+%'])),
        'Metadata/Items/SoulCores/RuneGuard': aug('Rune', 30, None, Armour=([
            'Every 4 seconds, gain [Guard] equal to 20% of maximum [RunicWard|Runic Ward] for 2 seconds'], [
            'gain_guard_%_of_max_ward_for_2s_every_4s'])),
        'Metadata/Items/SoulCores/RuneRondel': aug('Rune', 65, None, Buckler=(['Curse Enemies with [Enfeeble] on [Block]'], [
            'curse_on_block_enfeeble_chance_%'])),
        'Metadata/Items/SoulCores/RuneRebirth': aug('Rune', 5, None, Martial_Weapon=(['Gain 15 Life per enemy killed'], [
            'base_life_gained_on_enemy_death'])),
        'Metadata/Items/SoulCores/RuneAlkem': aug('Rune', 65, None, Shield=(['30% of Damage [Block|Blocked] is Recouped as Mana'], [
            'damage_blocked_%_recouped_as_mana'])),
        'Metadata/Items/SoulCores/RuneArrow': aug('Rune', 50, '1', Bow=(['Bow [Attack|Attacks] fire an additional Arrow'], [
            'number_of_additional_arrows'])),
        'Metadata/Items/SoulCores/IdolMark': aug('Idol', 40, None, Gloves=([
            'Companions gain [Onslaught] for 4 seconds when they Hit your Marked targets'], ['companions_onslaught_on_mark_hit_ms'])),
        'Metadata/Items/SoulCores/RuneCrit': aug('Rune', 20, None, Two_Hand_Mace=(['+3% to [Critical|Critical Hit] Chance'], [
            'local_critical_strike_chance'])),
        'Metadata/Items/SoulCores/RuneOdd': aug('Rune', 1, None, Helmet=(['7 odd things'], ['odd_things_count'])),
        'Metadata/Items/SoulCores/RuneArmourA': aug('Rune', 1, None, Gloves=(['3 Armour per 10 Strength'], [
            'armour_per_x_strength_a', 'armour_per_x_strength_b'])),
        'Metadata/Items/SoulCores/RuneArmourB': aug('Rune', 1, None, Boots=(['4 Strength per -2 Armour'], [
            'armour_per_x_strength_a', 'armour_per_x_strength_b'])),
        'Metadata/Items/SoulCores/RuneFace': aug('Rune', 65, None, Gloves=(['+1 to [Armour] per [Strength]'], [
            'gain_armour_equal_to_strength'])),
        'Metadata/Items/SoulCores/RuneThesis': aug('Rune', 1, None, Gloves=([
            'Energy Shield Recharge starts after spending a total of 2000 Mana, no more than once every 2 seconds'], [
            'energy_shield_recharge_starts_after_spending_2000_mana_every_2_seconds'])),
        'Metadata/Items/SoulCores/RuneGlancing': aug('Rune', 1, None, Body_Armour=([
            '+3 to [Evasion|Evasion Rating] per 10 maximum [RunicWard|Runic Ward]'], ['evasion_rating_per_10_maximum_ward'])),
        'Metadata/Items/SoulCores/IdolGreust': aug('Idol', 1, None, Sceptre=([
            'Companions deal 10% more Damage for each different type of dead Companion you have'], [
            'companion_damage_per_dead_companion'])),
    }
    EN = {'spell_skills_fire_2_additional_projectiles_final_chance_%': ['#% chance for Spell Skills to fire 2 additional Projectiles'],
          'gain_guard_%_of_max_ward_for_2s_every_4s': ['Every 4 seconds, gain Guard equal to #% of maximum Runic Ward for 2 seconds'],
          'maximum_mana_+%': ['#% increased maximum Mana', '#% reduced maximum Mana'],
          'curse_on_block_enfeeble_chance_%': ['#% chance to Curse Enemies with Enfeeble on Block', 'Curse Enemies with Enfeeble on Block'],
          'base_life_gained_on_enemy_death': ['Gain # Life per enemy killed'],
          'damage_blocked_%_recouped_as_mana': ['#% of Damage Blocked is Recouped as Mana'],
          'number_of_additional_arrows': ['Bow Attacks fire # additional Arrows', 'Bow Attacks fire an additional Arrow'],
          'companions_onslaught_on_mark_hit_ms': ['Companions gain Onslaught for # seconds when they Hit your Marked targets'],
          'local_critical_strike_chance': ['#% to Critical Hit Chance'],
          'odd_things_count': ['# odd things'],
          'armour_per_x_strength_a armour_per_x_strength_b': ['# Armour per # Strength'],
          'gain_armour_equal_to_strength': ['1 to Armour per Strength', '# to Armour per Strength'],
          'energy_shield_recharge_starts_after_spending_2000_mana_every_2_seconds': [
              'Energy Shield Recharge starts after spending a total of 2000 Mana, no more than once every 2 seconds'],
          'evasion_rating_per_10_maximum_ward': ['# to Evasion Rating per 10 maximum Runic Ward'],
          'companion_damage_per_dead_companion': ['Companions deal #% more Damage for each different type of dead Companion you have']}

    def run_fill(self):
        with tempfile.TemporaryDirectory() as tmp:
            import gzip
            (Path(tmp) / 'dat').mkdir()
            (Path(tmp) / 'dat' / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(CSD_FILL.encode('utf-16')))
            texts, formats = {}, {}
            build.add_csd_texts(texts, formats, tmp)
        hands, every, facts = [], [], []
        build.parse_csd(CSD_FILL, handlers=hands, every=every)
        items = {path: {'name': path.rsplit('/', 1)[-1]} for path in self.SRC}
        out = build.build_augments(self.SRC, items, texts)
        lost = build.augment_numbers(out, self.SRC, hands, formats, facts)
        self.assertEqual(lost, [])
        en = self.EN
        layers = {
            'en': {'stats': dict(en), 'less': {'maximum_mana_+%': ['#% reduced maximum Mana']}},
            'th': {'stats': dict(en, **{'spell_skills_fire_2_additional_projectiles_final_chance_%': [
                'สกิลเวท มีโอกาสยิงโพรเจกไทล์ เพิ่มเติม # ลูก #%']})},
            'ja': {'stats': dict(en, base_life_gained_on_enemy_death=['倒した敵#体ごとに#のライフを獲得する'])},
            # у «наоборот» нет less, а первое написание — «verringertes»; «весь блокированный урон» — первым; секунда
            # единственным числом — первой; описания «гвардии» на немецком нет — английское описание игры, как у клиента
            'de': {'stats': dict(en, **{
                'maximum_mana_+%': ['#% verringertes maximales Mana', '#% erhöhtes maximales Mana'],
                'damage_blocked_%_recouped_as_mana': ['Geblockter Schaden wird als Mana wiedergewonnen',
                                                      '#% des geblockten Schadens werden als Mana wiedergewonnen'],
                'companions_onslaught_on_mark_hit_ms': ['Gefährten erhalten für # Sekunde Ansturm', 'Gefährten erhalten für # Sekunden Ansturm'],
                'gain_guard_%_of_max_ward_for_2s_every_4s': [
                    'Every # seconds, gain Guard equal to #% of maximum Runic Ward for # seconds'],
                'evasion_rating_per_10_maximum_ward': ['# zu Ausweichwert pro # maximaler Runenschutz']})},
            'fr': {'stats': dict(en, local_critical_strike_chance=['#% de Chances de Coup critique'])},
            'pt': {'stats': dict(en, energy_shield_recharge_starts_after_spending_2000_mana_every_2_seconds=[
                'Recarga do escudo de energia se inicia após gastar um total de # de mana, não mais que uma vez a cada # segundos'],
                companion_damage_per_dead_companion=[
                'Companheiros causam #% de dano para cada tipo de companheiro morto diferente que você tiver'])},
            'es': {'stats': dict(en, odd_things_count=['# cosas raras'])},
            'zh-Hant': {'stats': dict(en, **{'armour_per_x_strength_a armour_per_x_strength_b': ['每#力量#護甲'],
                                             'gain_armour_equal_to_strength': ['每#力量#護甲值'],
                                             'evasion_rating_per_10_maximum_ward': ['每#最大符文守護#閃避值']})},
            'ko': {'stats': dict({k: v for k, v in en.items() if k != 'maximum_mana_+%'},
                                 evasion_rating_per_10_maximum_ward=['최대 룬 결계 #당 회피 #'])},
        }
        why = build.augment_fill(layers, facts, every)
        return out, facts, layers, why

    def test_places_and_refusals(self):
        _out, _facts, layers, why = self.run_fill()
        # «Every 4 seconds, gain … #% … for 2 seconds» при nums [4, 20, 2]: на «#» — число стата 20, номер 1; «2 additional» —
        # текстом, «по очереди» верно; «reduced» — less, число без знака; «an additional Arrow» — [1] в «# additional Arrows»
        self.assertEqual(layers['en']['augmentFill'], {'gain_guard_%_of_max_ward_for_2s_every_4s': [1]})
        self.assertEqual(why['en'], {
            # игра при значении от 100 пишет строку без числа, а в написании «#»
            'curse_on_block_enfeeble_chance_%': ['у «#» нет числа в строке игры'],
            # у второй вставки игра пишет другой вариант: места чисел в нём — в другом порядке
            'armour_per_x_strength_a armour_per_x_strength_b': [
                'написание — другой вариант игры, не тот, что игра берёт для значения вставки']})
        self.assertEqual(layers['en']['augmentOff'], sorted(why['en']))
        # число самого текста — строкой ВСЕГДА («Уточнение 2»): тайское «2 ลูก» раньше числа стата; японское «1体» — своё число
        # языка, в nums его нет — строкой, на языке страницы
        self.assertEqual(layers['th']['augmentFill'], {
            'gain_guard_%_of_max_ward_for_2s_every_4s': [1], 'spell_skills_fire_2_additional_projectiles_final_chance_%': ['2', 0]})
        self.assertEqual(layers['ja']['augmentFill']['base_life_gained_on_enemy_death'], ['1', 0])
        # «每1力量+1護甲值»: оба числа — числа самого текста, со знаком шаблона; у двух вставок нужны разные расстановки
        self.assertEqual(layers['zh-Hant']['augmentFill'], {
            'evasion_rating_per_10_maximum_ward': ['10', 0], 'gain_armour_equal_to_strength': ['1', '+1'],
            'gain_guard_%_of_max_ward_for_2s_every_4s': [1]})
        self.assertEqual(why['zh-Hant']['armour_per_x_strength_a armour_per_x_strength_b'], ['разным вставкам нужны разные расстановки'])
        self.assertEqual(why['ko']['maximum_mana_+%'], ['написания нет'])
        self.assertEqual(why['fr']['local_critical_strike_chance'], ['игра пересчитывает число на этом языке иначе'])
        self.assertEqual(why['es']['odd_things_count'], ['вариант игры для значения вставки не определить'])
        # pt «2.000» и «2» — числа самого текста: строками, как в шаблоне
        self.assertEqual(layers['pt']['augmentFill']['energy_shield_recharge_starts_after_spending_2000_mana_every_2_seconds'],
                         ['2.000', '2'])

    def test_plus_sign_as_the_game_writes_it(self):
        """«+» из fmt — у «#», что берёт nums[0] («Уточнение 2», п. 3): de «+3 zu Ausweichwert pro 10 …» — [0, "10"], zh «每10
        …+3閃避值» — ["10", 0]. Лишнего «+» быть не должно: ko «최대 룬 결계 10당 회피 3» — у игры «+» нет, а fmt его поставил бы —
        не записать. Без «+», который игра пишет, — можно (дополнение 3): pt «Companheiros causam +10%» при «10% more» по-
        английски пишется «10%», en «1 to Armour per Strength» при «+1» у игры — как есть."""
        _out, facts, layers, why = self.run_fill()
        self.assertEqual(next(f['fmt'] for f in facts if f['key'] == 'evasion_rating_per_10_maximum_ward'), '+#')
        self.assertEqual(layers['de']['augmentFill']['evasion_rating_per_10_maximum_ward'], [0, '10'])
        self.assertEqual(layers['zh-Hant']['augmentFill']['evasion_rating_per_10_maximum_ward'], ['10', 0])
        self.assertEqual(why['ko']['evasion_rating_per_10_maximum_ward'],
                         ['знак «+» из fmt встал бы не у того числа: игра у этого числа его не пишет'])
        for code, key in (('pt', 'companion_damage_per_dead_companion'), ('en', 'gain_armour_equal_to_strength')):
            self.assertNotIn(key, layers[code]['augmentOff'])
            self.assertNotIn(key, layers[code]['augmentFill'])

    def test_number_written_into_the_text(self):
        self.assertEqual([build.csd_number(x) for x in ('15', '0.5', '0,5', '2.000', '2,000', '1.250', '12.5')],
                         [15.0, 0.5, 0.5, 2000.0, 2000.0, None, 12.5])

    def test_variant_the_game_takes(self):
        _out, _facts, layers, why = self.run_fill()
        de = layers['de']
        # английское описание игры у языка без своего блока: 4 и 2 — числа самого текста, строками; число стата — номер 1
        self.assertEqual(de['augmentFill']['gain_guard_%_of_max_ward_for_2s_every_4s'], ['4', 1, '2'])
        # «весь блокированный урон» первым, а у вставки 30%: не тот вариант
        self.assertEqual(why['de']['damage_blocked_%_recouped_as_mana'],
                         ['написание без числа стата — не тот вариант, что игра берёт для значения вставки'])
        # «verringertes» при +30% — вариант «наоборот» (у руны маны); при -30% без less — «-30% verringertes»: числа такого нет
        self.assertEqual(why['de']['maximum_mana_+%'], ['написание — другой вариант игры, не тот, что игра берёт для значения вставки',
                                                         'числа места нет в строке игры по-английски'])
        # «für 4 Sekunde»: та же строка другой формой слова (4000 мс — не 1000, игра пишет «Sekunden»), число верное — пишется
        self.assertNotIn('companions_onslaught_on_mark_hit_ms', de['augmentOff'])
        self.assertTrue(all(set(layer) >= {'augmentFill', 'augmentOff'} for layer in layers.values()))

    def test_written_lines_have_the_game_numbers(self):
        """Сверка en («Уточнение к дополнению 5»): числа строки, записанной правилом, — числа text, а где в text цифр нет
        («an additional Arrow»), — числа nums. Подложенные ошибки — расстановки и знака — ловятся."""
        out, facts, layers, _why = self.run_fill()

        def wrong(layer):
            bad = []
            for a in out.values():
                for row in a['on'].values():
                    for key, nums, text in zip(row['lines'], row['nums'], row['text']):
                        line = rule_line(layer, key, nums)
                        if line is not None and numbers_wrong(line, text, nums):
                            bad.append((a['name'], key, line))
            return bad
        self.assertEqual(wrong(layers['en']), [])
        planted = dict(layers['en'], augmentFill={'gain_guard_%_of_max_ward_for_2s_every_4s': [0]})
        self.assertEqual(wrong(planted), [('RuneGuard', 'gain_guard_%_of_max_ward_for_2s_every_4s',
                                           'Every 4 seconds, gain Guard equal to 4% of maximum Runic Ward for 2 seconds')])
        # и без строки augmentFill («по очереди») — тоже
        self.assertEqual(len(wrong(dict(layers['en'], augmentFill={}))), 1)
        # без less: «-30% increased maximum Mana» — в nums -30, а игра пишет «30% reduced»: число со знаком другое
        self.assertEqual(wrong(dict(layers['en'], less={})), [('IdolTwo', 'maximum_mana_+%', '-30% increased maximum Mana')])


class SocketLimitsTest(unittest.TestCase):
    """Задание 7А, К2 и К3 (17.12.2026): предел у каждой вставки, у которой он есть (до правки — только у вставок списка
    зон), общий предел рода — отдельным ключом; правило «чем делают безупречную руну» сверяется с таблицей предметов."""

    def test_limit_of_every_augment(self):
        items = {'A': {'name': 'Plain Rune'}, 'B': {'name': 'Legacy of X'}, 'C': {'name': "Kurgal's Gaze"},
                 'D': {'name': 'Iron Rune'}, 'E': {'name': 'Odd Rune'}, 'F': {'name': 'Idol Two'}}
        table = {'A': {'limit': '1'}, 'B': {'limit': "1 [AldursLegacy|Aldur's Legacy]"}, 'C': {'limit': '1 [Ancient|Ancient Augment]'},
                 'D': {'limit': None}, 'E': {'limit': 'some'}, 'F': {'limit': '2 [Idol]'}}
        self.assertEqual(build.craft_limits(table, items), (
            {'Idol Two': 2, "Kurgal's Gaze": 1, 'Legacy of X': 1, 'Plain Rune': 1},
            {'Idol Two': 'Idol', "Kurgal's Gaze": 'Ancient', 'Legacy of X': 'AldursLegacy'},
            {'AldursLegacy': "Aldur's Legacy", 'Ancient': 'Ancient Augment', 'Idol': 'Idol'},
            ['у вставки «Odd Rune» в таблице игры предел «some» — не число']))

    def test_made_names_a_game_item(self):
        rule = {'sockets': {'made': {'by': 'Masterwork Rune', 'from': 'Greater', 'to': 'Perfect'}}}
        self.assertEqual(build.build_craft({}, {}, {}, None, rule, ('Masterwork Rune',))['notes'], [])
        bad = {'sockets': {'made': {'by': 'Masterwork Rune X', 'from': 'Greater', 'to': 'Perfect'}}}
        self.assertEqual(build.build_craft({}, {}, {}, None, bad, ('Masterwork Rune',))['notes'],
                         ['в правилах крафта предмет «Masterwork Rune X», которого нет в таблице предметов игры'])


@unittest.skipUnless((build.current(REAL) / 'augments.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class SocketsRealTest(unittest.TestCase):
    """Вставки на сохранённых источниках (задание 7А, 17.12.2026): числа каждой строки у всех категорий, где строки есть
    (504 из 505; у «Idol of Silk» на баклере текста игры нет вовсе — строк нет), текст игры у всех 505, правило записи
    строки на языке (augmentFill, augmentOff — Дополнение 5 и «Уточнение 2» к нему), пределы всех 226 вставок, общий
    предел рода у 89, правило безупречной руны. Помощник «Крафта» от этого не меняется: вставки списка зон с пределом —
    те же 21 (insert_falls смотрит предел после списка зон); vals — те же числа, у цены — с минусом (22.12.2026); у «Триумфа
    Серли» и «Идола лисы» строки есть, vals — нет."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()
        cls.on = {(a['name'], c): r for a in cls.cat['augments'].values() for c, r in a['on'].items()}

    def test_numbers_of_every_line(self):
        without = sorted(k for k, r in self.on.items() if 'nums' not in r)
        self.assertEqual(without, [('Idol of Silk', 'Buckler')])
        self.assertTrue(all(r['lines'] is None for k, r in self.on.items() if k in without))
        for k, r in self.on.items():
            if 'nums' in r:
                self.assertEqual((len(r['nums']), len(r['fmt'])), (len(r['lines']), len(r['lines'])), k)
                # где vals есть — те же числа текста игры, и знак тот же
                if r['vals'] is not None:
                    self.assertEqual(sorted(x for line in r['nums'] for x in line), sorted(r['vals']), k)
        self.assertGreaterEqual(sum(1 for r in self.on.values() if min(r['vals'] or [0]) < 0), 19)
        self.assertEqual(len(self.on) - len(without), 504)     # 1.0.1: ещё Bat Idol — сапоги и скипетр
        # стат без описания игры строк у остальных не отнимает (Дополнение 5, п. 3): помощник их по-прежнему не видит
        self.assertEqual({k: (self.on[k]['lines'], self.on[k]['vals']) for k in (("Serle's Triumph", 'All'), ('Fox Idol', 'Body Armour'))}, {
            ("Serle's Triumph", 'All'): (['local_maximum_suffixes_allowed_+'], None),
            ('Fox Idol', 'Body Armour'): (['local_non_fox_idols_gain_additional_socketable_mods'], None)})

    def test_numbers_as_the_game_writes_them(self):
        def got(name, cat_name):
            r = self.on[name, cat_name]
            return r['nums'], r['fmt']
        self.assertEqual(got('Desert Rune', 'Armour'), ([[14]], ['+#%']))
        self.assertEqual(got('Iron Rune', 'Wand or Staff'), ([[40]], ['#%']))
        self.assertEqual(got("Thane Girt's Rune of Wildness", 'Wand or Staff'), ([[25, 2]], ['#%']))
        self.assertEqual(got('Idol of the Pharisee', 'Sceptre'), ([[60], [-30]], ['#%', '#%']))
        self.assertEqual(got("Countess Seske's Rune of Archery", 'Bow'), ([[1]], ['#']))
        self.assertEqual(got("Atziri's Soul Core of Devotion", 'Helmet'), ([[], [1]], ['#', '#%']))
        self.assertEqual(got('Legacy of Ashrend', 'Body Armour'), ([[], [-10]], ['#', '+#']))
        self.assertEqual(got("Amanamu's Gaze", 'Boots'), ([[1, 15, 40]], ['#%']))
        # «+» самого текста игры (Дополнение 5, п. 2): «+1 to Armour per Strength»
        self.assertEqual(got('Legacy of Facebreaker', 'Gloves'), ([[1]], ['+#']))
        self.assertEqual(got("Serle's Triumph", 'All'), ([[1]], ['+#']))
        self.assertEqual(got('Fox Idol', 'Body Armour'), ([[]], ['#']))
        # знак «+» вида числа и текста игры: без «+» в виде — только у строки без «+» в тексте; «+» в виде без «+» в тексте —
        # только у отрицательного числа («-20% to all Elemental Resistances»)
        for k, r in self.on.items():
            for nums, fmt, text in zip(r.get('nums') or (), r.get('fmt') or (), r['text']):
                m = re.search(r'([+-]?)\d', text)
                if m and m.group(1) == '+':
                    self.assertTrue(fmt.startswith('+'), k)
                elif fmt.startswith('+'):
                    self.assertTrue(m and m.group(1) == '-', k)

    def test_text_of_every_category(self):
        self.assertTrue(all(isinstance(r.get('text'), list) for r in self.on.values()))
        self.assertTrue(all(len(r['text']) == len(r['lines']) for r in self.on.values() if 'nums' in r))
        self.assertEqual(self.on["Amanamu's Gaze", 'Boots']['text'], [
            '1% increased Movement Speed per 15 Spirit, up to a maximum of 40%\nOther Modifiers to Movement Speed except for '
            'Sprinting do not apply'])
        self.assertEqual((self.on['Idol of Silk', 'Buckler']['text'], self.on['Fox Idol', 'Body Armour']['text']),
                         ([], ['Other Idols socketed in this item gain the benefits of their Bonded modifiers']))

    def test_rule_of_writing(self):
        """Правило К1 (Дополнение 5, «Уточнение 2» к нему, дополнение 3) в 1.0.0.5: ключей augmentFill / augmentOff — en, ru
        5/1, de, fr, es, tr 5/2, pt, zh-Hant, th, ja, ko 6/2. С 22.12.2026 # во фразе — только число свойства (settle_phrases):
        чисел самого текста в расстановке почти нет. Вторая сверка — с выгрузкой предметов на языке
        (tools/augment_fill_check.py дополнения): ни одного другого числа."""
        lang = self.cat['lang']
        self.assertEqual({k: (len(x['augmentFill']), len(x['augmentOff'])) for k, x in lang.items()}, {
            'de': (5, 2), 'en': (5, 1), 'es': (5, 2), 'fr': (5, 2), 'ja': (6, 2), 'ko': (6, 2), 'pt': (6, 2), 'ru': (5, 1),
            'th': (6, 2), 'zh-Hant': (6, 2), 'tr': (5, 2)})
        self.assertTrue(all(x['augmentOff'] == sorted(x['augmentOff']) for x in lang.values()))
        # элемент — целое (номер числа стата в nums) или строка (число самого текста, как в шаблоне игры)
        self.assertTrue(all(isinstance(e, (int, str)) for x in lang.values() for v in x['augmentFill'].values() for e in v))
        # «Барьерная руна защиты» [4, 20, 2], «… симбиоза» [1, 30], «Руна накопления» [20, 32], «Наследие Олровасары» [20, 120],
        # «Наследие Злобного соцветия» [5, 5] — на «#» число стата, номер 1 — на всех языках
        mine = {'energy_shield_recharge_rate_+%_per_X_maximum_ward': [1], 'gain_guard_%_of_max_ward_for_2s_every_4s': [1],
                'local_maximum_added_cold_damage_equal_to_total_monster_power_of_enemies_hit_in_past_20_seconds_up_to_X': [1],
                'local_maximum_added_lightning_damage_equal_to_total_monster_power_of_enemies_hit_in_past_20_seconds_up_to_X': [1],
                'x%_damage_taken_recouped_as_life_per_5_rage': [1]}
        for code, x in lang.items():
            self.assertEqual({k: v for k, v in x['augmentFill'].items() if k != 'number_of_additional_arrows'}, mine, code)
        for code in ('en', 'ru'):
            self.assertNotIn('number_of_additional_arrows', lang[code]['augmentFill'])
            # только «Наследие Ронделя де Эзо»: игра пишет строку без числа
            self.assertEqual(lang[code]['augmentOff'], ['curse_on_block_enfeeble_chance_%'])
        # «Наследие Живого побега», «Наследие Плоскостопов», «Наследие Мордобоев»: числа самого текста — во фразе, расстановка
        # им не нужна, и «+1» — со знаком, как пишет игра
        said = {'overgrow_next_plant_skill_after_spending_200_mana': 'After spending 200 mana your next Plant skill will be Overgrown',
                'overkill_damage_%_to_nearby_enemies': 'Deal #% of Overkill damage to enemies within 2 metres of the enemy killed',
                'gain_armour_equal_to_strength': '+1 to Armour per Strength'}
        self.assertEqual({k: lang['en']['stats'][k][0] for k in said}, said)
        # «Наследие Альким Эира» у щитов: первым — вариант «весь блокированный урон», а у вставки 30%
        alkem = {code for code, x in lang.items() if 'damage_blocked_%_recouped_as_mana' in x['augmentOff']}
        self.assertEqual(alkem, {'de', 'es', 'fr', 'pt', 'ja', 'ko', 'th', 'zh-Hant', 'tr'})
        # пример «Уточнения 2» и своё число японского текста («倒した敵1体ごとに…»): стоят во фразе
        self.assertEqual(lang['de']['stats']['+_deflection_rating_per_10_maximum_ward'][0], '# zu Abwendungswert pro 10 maximalem Runenschutz')
        self.assertEqual(lang['ja']['stats']['base_life_gained_on_enemy_death'][0], '倒した敵1体ごとに#のライフを獲得する')
        self.assertEqual(lang['de']['stats']['gain_armour_equal_to_strength'], ['+1 zu Rüstung pro Stärke'])
        # pt «Идол Груста»: шаблон пишет «+10%», а по-английски «10% more» — в fmt «+» нет: блок пишет «10%» (дополнение 3)
        self.assertEqual(lang['pt']['augmentOff'], ['curse_on_block_enfeeble_chance_%', 'damage_blocked_%_recouped_as_mana'])
        # «an additional Arrow» — [1] в «Bow Attacks fire # additional Arrows» — верное число
        self.assertNotIn('number_of_additional_arrows', set().union(*(set(x['augmentOff']) for x in lang.values())))

    def test_english_lines_have_the_numbers_of_the_game_text(self):
        """Сверка en (Дополнение 5, «Уточнение», дополнение 3): числа каждой строки, записанной правилом, — числа text, а где в
        text цифр нет, — числа nums; лишнего «+» нет (без «+», который пишет игра, — можно); подложенные ошибки — расстановки
        и знака — ловятся."""
        en = self.cat['lang']['en']

        def wrong(layer):
            bad = []
            for (name, cat_name), r in self.on.items():
                for key, nums, fmt, text in zip(r.get('lines') or (), r.get('nums') or (), r.get('fmt') or (), r['text']):
                    line = rule_line(layer, key, nums, fmt)
                    if line is not None and (numbers_wrong(line, text, nums) or plus_extra(line, text)):
                        bad.append((name, cat_name, line))
            return bad
        self.assertEqual(wrong(en), [])
        # «Наследие Мордобоев»: «+1» — слова самой игры, и строка — с ним
        self.assertEqual(rule_line(en, 'gain_armour_equal_to_strength', [1], '+#'), '+1 to Armour per Strength')
        planted = dict(en, augmentFill=dict(en['augmentFill'], **{'gain_guard_%_of_max_ward_for_2s_every_4s': [0]}))
        self.assertEqual(wrong(planted), [('Warding Rune of Protection', 'Armour',
                                           'Every 4 seconds, gain Guard equal to 4% of maximum Runic Ward for 2 seconds')])
        # без less: «-30% increased maximum Mana» вместо «30% reduced maximum Mana»
        self.assertIn(('Idol of the Pharisee', 'Martial Weapon Wand or Staff', '-30% increased maximum Mana'), wrong(dict(en, less={})))

    def test_limit_of_every_augment(self):
        s = self.cat['craft']['sockets']
        self.assertEqual((len(s['limit']), set(s['limit'].values())), (226, {1}))
        from collections import Counter
        self.assertEqual(Counter(s['family'].values()), Counter({'AldursLegacy': 73, 'Ancient': 16}))
        self.assertEqual(s['familyName'], {'AldursLegacy': "Aldur's Legacy", 'Ancient': 'Ancient Augment'})
        self.assertTrue(set(s['family']) <= set(s['limit']))
        # помощник не меняется: из списка зон предел — у тех же 21 вставки, у прочих зонных его нет (обычные руны 13 родов)
        zone_limited = set(s['zone']) & set(s['limit'])
        self.assertEqual(len(zone_limited), 21)
        self.assertTrue(all(' Rune of ' in n or n.startswith('Rune of ') for n in zone_limited), sorted(zone_limited))
        import re
        self.assertTrue(all(re.fullmatch(r"(Lesser |Greater )?\w+ Rune", n) for n in set(s['zone']) - zone_limited))

    def test_perfect_rune_is_made(self):
        rules = self.cat['craft']['rules']
        made = rules['sockets']['made']
        self.assertEqual(made, {'by': 'Masterwork Rune', 'from': 'Greater', 'to': 'Perfect'})
        names = {a['name'] for a in self.cat['augments'].values()}
        self.assertIn(made['by'], names)
        pairs = {n: made['to'] + n[len(made['from']):] for n in names if n.startswith(made['from'] + ' ')}
        pairs = {g: p for g, p in pairs.items() if p in names}
        self.assertEqual(len(pairs), 15)
        # каждая безупречная руна — из своей большой, и ни одна не падает (dropCeiling 0)
        self.assertEqual(set(pairs.values()), {n for n in names if n.startswith(made['to'] + ' ')})
        self.assertTrue(all(rules['dropCeiling'].get(p) == 0 for p in pairs.values()))


# --- флаконы и обереги (работа «Флаконы и обереги», задание 1) -------------------------------------------------------

FLASK_ITEMS = {
    'Metadata/Items/Flasks/FourFlaskLife9': {
        'name': 'Ultimate Life Flask', 'item_class': 'LifeFlask', 'domain': 'flask', 'tags': ['life_flask', 'flask', 'default'],
        'drop_level': 60, 'implicits': [],
        'properties': {'charges_max': 75, 'charges_per_use': 10, 'duration': 30, 'life_per_use': 920},
        'visual_identity': {'dds_file': 'Art/2DItems/Flasks/Basetypes/FlaskLife09.dds'}},
    'Metadata/Items/Flasks/FourCharm8': {
        'name': 'Ruby Charm', 'item_class': 'UtilityFlask', 'domain': 'flask', 'tags': ['utility_flask', 'flask', 'default'],
        'drop_level': 5, 'implicits': ['CharmImplicitUseOnFireDamage1'],
        'properties': {'charges_max': 40, 'charges_per_use': 20, 'duration': 40},
        'grants_buff': {'id': 'utility_charm_fire_resistance', 'stats': {'base_fire_damage_resistance_%': 25}, 'flags': []},
        'visual_identity': {'dds_file': 'Art/2DItems/Charms/Basetypes/RubyCharm.dds'}},
    'Metadata/Items/Rings/FourRing1': {
        'name': 'Iron Ring', 'item_class': 'Ring', 'domain': 'item', 'tags': ['ring', 'default'], 'drop_level': 1,
        'implicits': [], 'visual_identity': {'dds_file': 'Art/2DItems/Rings/Basetypes/Ring1.dds'}},
}


def flask_mod(gen, stat, lo, hi, weights, level=1, domain='flask', kind='T'):
    return {'domain': domain, 'generation_type': gen, 'type': kind, 'name': 'n', 'required_level': level,
            'stats': [{'id': stat, 'min': lo, 'max': hi}], 'spawn_weights': [{'tag': t, 'weight': w} for t, w in weights]}


FLASK_MODS = {
    # суффикс флакона: вес на метке default — её носит и кольцо
    'FlaskChargesUsed6': flask_mod('suffix', 'local_charges_used_+%', -32, -30, [('default', 1)], 83, kind='FlaskChargesUsed'),
    'FlaskIncreasedRecoveryAmount8': flask_mod('prefix', 'local_flask_amount_to_recover_+%', 76, 80,
                                               [('life_flask', 1), ('mana_flask', 1), ('default', 0)], 83,
                                               kind='FlaskIncreasedRecoveryAmount'),
    # устаревший суффикс без веса — не в семейства (часть flasks, legacy)
    'FlaskCurseImmunity1': flask_mod('suffix', 'local_flask_remove_curses_on_use', 1, 1, [], 18, kind='FlaskCurseImmunity'),
    'UniqueFlaskExtraCharges1': flask_mod('unique', 'local_max_charges_+%', 30, 40, []),
    'CharmImplicitUseOnFireDamage1': flask_mod('unique', 'local_flask_use_on_fire_damage_taken', 1, 1, []),
    # суффикс кольца того же вида: на кольце бывает, на флаконе — тоже по весу (раздел item)
    'RingLife1': flask_mod('prefix', 'base_maximum_life', 10, 19, [('ring', 1), ('default', 0)], 1, 'item', 'IncreasedLife'),
    'ConquerorsBeltAdditionalCharmSlot1': flask_mod('suffix', 'num_charm_slots', 1, 1, [('belt', 1), ('default', 0)], 65,
                                                    '30', 'GlobalAdditionalCharm'),
}
FLASK_TEXTS = {k: [k] for k in ('local_charges_used_+%', 'local_flask_amount_to_recover_+%', 'local_flask_remove_curses_on_use',
                                'local_max_charges_+%', 'local_flask_use_on_fire_damage_taken', 'base_maximum_life',
                                'num_charm_slots')}


class FlaskTest(unittest.TestCase):
    """Флаконы и обереги в каталоге: база со своими числами (из полей выгрузки), семейства раздела flask с ключом «…|flask»
    и полем need — свойство флакона на прочих базах не бывает, хоть вес стоит на метке default; часть flasks."""

    def test_base_numbers(self):
        bases = build.build_bases(FLASK_ITEMS)
        self.assertEqual(bases['Flasks/FourFlaskLife9']['flask'], {'life': 920, 'charges': 75, 'use': 10, 'secs': 3})
        # оберег: длительность 4 с (в таблице — 40 десятых), что даёт, и когда срабатывает — собственным свойством
        self.assertEqual(bases['Flasks/FourCharm8']['flask'], {
            'charges': 40, 'use': 20, 'secs': 4,
            'buff': {'id': 'utility_charm_fire_resistance', 'stats': {'base_fire_damage_resistance_%': 25}, 'flags': []}})
        self.assertEqual(bases['Flasks/FourCharm8']['implicits'], ['CharmImplicitUseOnFireDamage1'])
        self.assertEqual(bases['Flasks/FourFlaskLife9']['icon'], 'art-flasklife09')
        self.assertNotIn('flask', bases['Rings/FourRing1'])
        # время с долями (Великий флакон маны: 25 десятых) — дробным числом
        half = dict(FLASK_ITEMS['Metadata/Items/Flasks/FourFlaskLife9'], properties={
            'charges_max': 70, 'charges_per_use': 10, 'duration': 25, 'mana_per_use': 90}, item_class='ManaFlask')
        self.assertEqual(build.flask_base(half), {'mana': 90, 'charges': 70, 'use': 10, 'secs': 2.5})
        # выгрузка без чисел флакона — поля нет
        self.assertIsNone(build.flask_base(dict(half, properties={})))

    def test_need_keeps_flask_mods_off_other_bases(self):
        import gamedata
        info = build.flask_info(FLASK_ITEMS)
        self.assertEqual((info['need'], info['bases'], info['notes']), (['flask'], 2, []))
        fams = build.build_mods(FLASK_MODS, FLASK_TEXTS, {}, None, info)
        flask_keys = sorted(k for k in fams if k.endswith('|flask'))
        self.assertEqual(flask_keys, ['FlaskChargesUsed|suffix|local_charges_used_+%|flask',
                                      'FlaskIncreasedRecoveryAmount|prefix|local_flask_amount_to_recover_+%|flask'])
        suffix = fams['FlaskChargesUsed|suffix|local_charges_used_+%|flask']
        self.assertEqual(suffix['mods'][0]['need'], ['flask'])
        # строки флакона меняют сам флакон: в «свойства игры» редактора не идут (gamedata.affix_lines)
        self.assertIs(suffix['local'], True)
        self.assertEqual(sorted(gamedata.affix_lines({'mods': fams, 'stats': {}})), ['base_maximum_life'])
        ring, life, charm = (FLASK_ITEMS[k]['tags'] for k in ('Metadata/Items/Rings/FourRing1',
                                                               'Metadata/Items/Flasks/FourFlaskLife9',
                                                               'Metadata/Items/Flasks/FourCharm8'))
        # вес суффикса — на default: без need он лёг бы и на кольцо
        self.assertTrue(gamedata.fits(dict(suffix['mods'][0], need=[]), ring))
        self.assertEqual(gamedata.tiers(suffix, ring), [])
        self.assertEqual(len(gamedata.tiers(suffix, life)), 1)
        self.assertEqual(len(gamedata.tiers(suffix, charm)), 1)
        prefix = fams['FlaskIncreasedRecoveryAmount|prefix|local_flask_amount_to_recover_+%|flask']
        self.assertEqual((len(gamedata.tiers(prefix, life)), len(gamedata.tiers(prefix, charm))), (1, 0))
        # семейство кольца — как было: без need
        ring_fam = fams['IncreasedLife|prefix|base_maximum_life']
        self.assertNotIn('need', ring_fam['mods'][0])
        self.assertEqual(len(gamedata.tiers(ring_fam, ring)), 1)
        # нет общей метки у баз флаконов — семейств флаконов в mods нет, замечание называет
        bare = {k: dict(v, tags=['default']) for k, v in FLASK_ITEMS.items()}
        none = build.flask_info(bare)
        self.assertEqual(none['need'], [])
        self.assertTrue(none['notes'])
        self.assertFalse([k for k in build.build_mods(FLASK_MODS, FLASK_TEXTS, {}, None, none) if k.endswith('|flask')])

    def test_flask_part(self):
        info = build.flask_info(FLASK_ITEMS)
        augments = {'RuneOfTheAncients16': {'name': 'Rune of Liberation', 'on': {'Martial Or Caster Weapon': {
            'stats': ['num_charm_slots'], 'vals': [1], 'lines': ['num_charm_slots']}}}}
        nodes = [{'id': 'charms8', 'graph': 33099, 'name': "Hunter's Talisman", 'stats': {'num_charm_slots': 1}, 'src': 's'}]
        rules = {k: {'value': 1, 'src': 's'} for k in build.FLASK_RULE_KEYS}
        part = build.build_flasks({'rules': rules, 'slotNodes': nodes}, FLASK_ITEMS, FLASK_MODS, FLASK_TEXTS, info, augments)
        self.assertEqual((part['classes'], part['need']), (['LifeFlask', 'ManaFlask', 'UtilityFlask'], ['flask']))
        # свойство уникального — да; собственное свойство оберега (тот же вид unique в данных) — нет: оно в implicits
        self.assertEqual(sorted(part['unique']), ['UniqueFlaskExtraCharges1'])
        self.assertEqual(part['unique']['UniqueFlaskExtraCharges1'], {
            'stats': ['local_max_charges_+%'], 'vals': [[30, 40]], 'lines': ['local_max_charges_+%']})
        self.assertEqual(sorted(part['legacy']), ['FlaskCurseImmunity1'])
        self.assertEqual(part['legacy']['FlaskCurseImmunity1']['gen'], 'suffix')
        # источники ячеек оберегов: свойство пояса лиги, руна, узел дерева
        self.assertEqual(part['slots']['mods']['ConquerorsBeltAdditionalCharmSlot1'], {
            'stat': 'num_charm_slots', 'domain': '30', 'gen': 'suffix', 'level': 65, 'vals': [1, 1], 'on': [['belt', 1]],
            'type': 'GlobalAdditionalCharm'})
        self.assertEqual(part['slots']['augments'], {'RuneOfTheAncients16': {
            'name': 'Rune of Liberation', 'category': 'Martial Or Caster Weapon', 'stat': 'num_charm_slots', 'vals': 1}})
        self.assertEqual(part['slots']['nodes'], nodes)
        self.assertEqual((part['notes'], part['mute']), ([], []))
        # правило без источника и узел, которого нет в таблице игры, — замечания
        rules['quality'] = {'value': {'max': 20}}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            tab = {'rows': 1, 'columns': {'Id': ['charms9'], 'Name': {'en': ['X']}, 'PassiveSkillGraphId': [1]}}
            import gzip
            (Path(d) / 'dat' / 'PassiveSkills.json.gz').write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            part = build.build_flasks({'rules': rules, 'slotNodes': nodes}, FLASK_ITEMS, FLASK_MODS, FLASK_TEXTS, info,
                                      augments, d)
        self.assertEqual(len(part['notes']), 2)
        self.assertTrue(any('«quality» без источника' in n for n in part['notes']))
        self.assertTrue(any('charms8' in n for n in part['notes']))
        # баз флаконов нет — части нет
        self.assertEqual(build.build_flasks({}, {}, FLASK_MODS, FLASK_TEXTS, {'need': [], 'bases': 0}, {}), {})

    def test_copy_strings(self):
        """Строки подсказки флакона в слое языка (copy.flask): из ClientStrings, формы одной и многих единиц, места чисел."""
        cs = {'Id': ['ItemDisplayFlaskLifeRecovery1Second', 'ItemDisplayFlaskLifeRecoveryNSeconds', 'ItemDisplayChargesNCharges',
                     'ItemDescriptionFlask'],
              'Text': {'en': ['Recovers {0} Life over {1} Second', 'Recovers {0} Life over {1} Seconds',
                              'Currently has {0} Charges', 'Right click to drink. Refill at [Wells|Wells].'],
                       'ru': ['Восстанавливает {0} здоровья за {1} сек.', 'Восстанавливает {0} здоровья за {1} сек.',
                              'Содержит зарядов: {0}', 'Щёлкните ПКМ, чтобы выпить. Пополняется у [Wells|колодцев].']}}
        tabs = {'ClientStrings': {'rows': 4, 'columns': cs}}
        for name, cols in (('BaseItemTypes', ('Id', 'Name', 'ItemClass')), ('ItemClasses', ('Id', 'Name')),
                           ('Characters', ('Id', 'Name')), ('Ascendancy', ('Id', 'Name')),
                           ('PassiveSkills', ('Id', 'Name', 'PassiveSkillGraphId'))):
            tabs[name] = {'rows': 0, 'columns': {c: ({'en': [], 'ru': []} if c == 'Name' else []) for c in cols}}
        cat = {'bases': {}, 'gems': {}, 'lang': {}}
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'dat').mkdir()
            import gzip
            for name, tab in tabs.items():
                (Path(d) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(tab).encode('utf-8')))
            layers = build.build_client_layers(d, cat, [((), {})], {}, [])
        self.assertEqual(layers['ru']['copy']['flask'], {
            'life': ['Восстанавливает {0} здоровья за {1} сек.'], 'has': ['Содержит зарядов: {0}'],
            'drink': ['Щёлкните ПКМ, чтобы выпить. Пополняется у колодцев.']})
        self.assertEqual(layers['en']['copy']['flask']['life'],
                         ['Recovers {0} Life over {1} Second', 'Recovers {0} Life over {1} Seconds'])


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat').is_dir(),
                     'нужны catalog/sources (с dat/)')
class FlaskRealDataTest(unittest.TestCase):
    """Флаконы и обереги на сохранённых источниках проекта (игра 1.0.0.5): 32 базы со своими числами, свойства со
    ступенями, строки на языках клиента, источники ячеек оберегов — и ни одного замечания."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()

    def test_bases_and_numbers(self):
        mine = {b['name']: b for b in self.cat['bases'].values() if b['class'] in build.FLASK_CLASSES}
        self.assertEqual(sorted({b['class'] for b in mine.values()}), ['LifeFlask', 'ManaFlask', 'UtilityFlask'])
        self.assertEqual([sum(1 for b in mine.values() if b['class'] == c) for c in build.FLASK_CLASSES], [9, 10, 13])
        self.assertTrue(all(b.get('flask') for b in mine.values()))
        # числа — таблиц игры 1.0.0.5 (файл фактов работы, раздел 2; у 31 базы они те же, что у выгрузки repoe-fork 0.5.5.10)
        self.assertEqual(mine['Ultimate Life Flask']['flask'], {'life': 920, 'charges': 75, 'use': 10, 'secs': 3})
        self.assertEqual(mine['Greater Mana Flask']['flask'], {'mana': 90, 'charges': 70, 'use': 10, 'secs': 2.5})
        self.assertEqual(mine['Anemic Flask']['flask'], {'mana': 333, 'charges': 50, 'use': 10, 'secs': 3})
        self.assertEqual(mine['Thawing Charm']['flask'], {'charges': 40, 'use': 40, 'secs': 3, 'buff': {
            'id': 'utility_charm_freeze_immunity', 'stats': {}, 'flags': ['base_immune_to_freeze']}})
        self.assertEqual(mine['Golden Charm']['flask']['buff']['stats'], {'base_item_found_rarity_+%': 15})
        self.assertEqual((mine['Golden Charm']['flask']['secs'], mine['Golden Charm']['level']), (1, 50))
        self.assertEqual(mine['Thawing Charm']['implicits'], ['CharmImplicitUseOnFreeze1'])
        self.assertIn('CharmImplicitUseOnFreeze1', self.cat['implicits'])
        self.assertEqual(self.cat['lang']['ru']['bases']['Thawing Charm'], 'Тающий оберег')
        self.assertEqual(self.cat['lang']['ru']['bases']['Anemic Flask'], 'Бледный флакон')
        self.assertEqual({c: self.cat['lang']['en']['classNames'][c] for c in build.FLASK_CLASSES},
                         {'LifeFlask': 'Life Flasks', 'ManaFlask': 'Mana Flasks', 'UtilityFlask': 'Charms'})

    def test_families_never_on_other_bases(self):
        import gamedata
        fams = {k: f for k, f in self.cat['mods'].items() if k.endswith('|flask')}
        self.assertEqual(len(fams), 18)
        self.assertEqual(sum(len(f['mods']) for f in fams.values() if f['gen'] == 'prefix'), 70)
        self.assertEqual(sum(len(f['mods']) for f in fams.values() if f['gen'] == 'suffix'), 24)
        self.assertTrue(all(f['lines'] for f in fams.values()))
        others = {tuple(b['tags']) for b in self.cat['bases'].values() if b['class'] not in build.FLASK_CLASSES}
        self.assertFalse([k for k, f in fams.items() for tags in others if gamedata.tiers(f, list(tags))])
        life = next(b['tags'] for b in self.cat['bases'].values() if b['class'] == 'LifeFlask')
        used = fams['FlaskChargesUsed|suffix|local_charges_used_+%|flask']
        self.assertEqual([(t['tier'], t['level'], t['vals']) for t in gamedata.tiers(used, life)][-1], (1, 83, [[-32, -30]]))
        ru = self.cat['lang']['ru']['stats']
        self.assertIn('#% уменьшение количества используемых зарядов', ru['local_charges_used_+%'])
        self.assertEqual(ru['charm_gain_X_guard_for_duration'], ['Также дарует # обороны'])
        # строки флаконов есть на всех языках клиента
        self.assertFalse([lang for lang, layer in self.cat['lang'].items()
                          if not all(k in (layer.get('stats') or {}) for f in fams.values() for k in f['lines'])])

    def test_flask_part_and_copy_strings(self):
        part = self.cat['flasks']
        self.assertEqual(part['notes'], [])
        self.assertEqual((len(part['unique']), len(part['legacy'])), (64, 11))
        self.assertEqual(sorted(part['slots']['augments']), ['RuneOfTheAncients16', 'TalismanSpecial6'])
        self.assertEqual(part['slots']['mods']['BeltImplicitCharmSlots2']['vals'], [1, 2])
        self.assertEqual([n['id'] for n in part['slots']['nodes']], [
            'charms8', 'AscendancyHuntress3Notable3_', 'QuestFlagRewardPassiveMedallionSerpentActive____',
            'QuestFlagRewardPassiveMedallionHyenaActive'])
        self.assertTrue(all(r.get('src') for r in part['rules'].values()))
        self.assertEqual(self.cat['lang']['ru']['copy']['flask']['consumes'], ['Расходует {0} из {1} зарядов при использовании'])
        self.assertEqual(self.cat['lang']['en']['copy']['flask']['lasts'], ['Lasts {0} Second', 'Lasts {0} Seconds'])
        self.assertTrue(all((layer.get('copy') or {}).get('flask', {}).get('life') for layer in self.cat['lang'].values()))


class AffinityTest(unittest.TestCase):
    """Родство — бонусы самоцвета за надетые предметы со свойством нужной метки: таблицы игры Affinities, AffinityTypes, Tags и
    Stats вместе со свойствами предметов."""

    @staticmethod
    def put(tmp, name, columns):
        import gzip
        (Path(tmp) / 'dat').mkdir(exist_ok=True)
        rows = len(next(v for v in columns.values() if isinstance(v, list)))
        doc = {'table': name, 'rows': rows, 'columns': columns}
        (Path(tmp) / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(doc).encode('utf-8')))

    def tables(self, tmp, skip=None):
        got = {
            'Affinities': {'Id': {'en': ['Lesser Vitae Affinity', 'Greater Molten Affinity'], 'de': ['Geringe Affinität', 'Große Affinität']},
                           'AffinityTier': [0, 2], 'AffinityType': [1, 0],
                           **{'Stat%d' % i: v for i, v in enumerate(([0, 3], [2, 1], [None, 0], [None] * 2, [None] * 2, [None] * 2, [None] * 2), 1)},
                           **{'Value%d' % i: v for i, v in enumerate(([40, 5], [120, 7], [0, 9], [0, 0], [0, 0], [0, 0], [0, 0]), 1)}},
            'AffinityTypes': {'Tag': [2, 1]},
            'Tags': {'Id': ['ring', 'life', 'fire'], 'DisplayString': {'en': ['', 'Life', 'Fire'], 'ru': ['', 'Здоровье', 'Огонь'],
                                                                       'de': ['', 'Leben', 'Feuer']}},
            'Stats': {'Id': ['life', 'burn', 'regen_per_minute', 'dummy_fire']}}
        for name, columns in got.items():
            if name != skip:
                self.put(tmp, name, columns)

    def test_bonuses_come_one_by_one(self):
        """n-й бонус — n-й стат строки таблицы, со своим числом: у «в минуту» — числом строки (в секунду); пустых мест нет. Метка —
        та, что у вида родства."""
        with tempfile.TemporaryDirectory() as tmp:
            self.tables(tmp)
            got = build.build_affinities(tmp, {}, {'regen_per_minute': (60, None)})
            self.assertEqual(got['kinds'], {
                'Lesser Vitae Affinity': {'tier': 0, 'tag': 'life', 'gives': [['life', 40], ['regen_per_minute', 2]]},
                'Greater Molten Affinity': {'tier': 2, 'tag': 'fire', 'gives': [['dummy_fire', 5], ['burn', 7], ['life', 9]]}})
            self.assertEqual(got['lines'], list(build.AFFINITY_LINES))
            self.assertEqual(got['tags'], {})

    def test_tags_of_a_property(self):
        """Метки свойства — самые частые среди свойств предметов с одним этим статом; нет таких — среди тех, где он не один.
        Самоцветы не в счёт (они не надеты), чужие метки и свойства без нужной метки — тоже."""
        def one(stats, tags, domain='item'):
            return dict(mod('x', 1, [(i, 1, 2) for i in stats], [], domain=domain), implicit_tags=tags)
        mods = {'a': one(['life'], ['life', 'resource']), 'b': one(['life'], ['life']), 'c': one(['life', 'armour'], ['fire']),
                'd': one(['burn', 'armour'], ['fire'], 'desecrated'), 'e': one(['shine'], ['fire'], 'misc'), 'f': one(['armour'], ['defences']),
                'g': one(['dummy_fire'], ['fire'])}
        with tempfile.TemporaryDirectory() as tmp:
            self.tables(tmp)
            self.assertEqual(build.build_affinities(tmp, mods, {})['tags'], {'life': ['life'], 'burn': ['fire']})

    def test_how_many_jewels_of_a_name(self):
        """«Limited to: 1» — таблица UniqueJewelLimits по именам Words; «исторические» самоцветы — один на героя, по базе."""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build.build_jewel_limits(tmp), {})
            self.put(tmp, 'UniqueJewelLimits', {'JewelName': [2, 0], 'Limit': [3, 1]})
            self.assertEqual(build.build_jewel_limits(tmp), {})
            self.put(tmp, 'Words', {'Text': ['A', 'B', 'C'], 'Text2': {'en': ['One', 'Two', 'Three'], 'ru': ['Один', 'Два', 'Три']}})
            self.assertEqual(build.build_jewel_limits(tmp), {'Three': 3, 'One': 1, 'Timeless Jewel': 1})

    def test_no_table_no_affinities(self):
        for skip in ('Affinities', 'AffinityTypes', 'Tags', 'Stats'):
            with self.subTest(skip), tempfile.TemporaryDirectory() as tmp:
                self.tables(tmp, skip)
                self.assertEqual(build.build_affinities(tmp, {}, {}), {})
        self.assertEqual((build.build_affinities(None, {}, {}), build.affinity_names(None, 'ru', {})), ({}, {}))

    def test_words_of_the_client(self):
        """Метки — словами заголовка подробной копии; названия родства — только у клиента, который их перевёл."""
        with tempfile.TemporaryDirectory() as tmp:
            self.tables(tmp)
            part = build.build_affinities(tmp, {}, {})
            self.assertEqual(build.affinity_names(tmp, 'ru', part), {'tags': {'Здоровье': 'life', 'Огонь': 'fire'}})
            self.assertEqual(build.affinity_names(tmp, 'en', part), {'tags': {'Life': 'life', 'Fire': 'fire'}})
            self.assertEqual(build.affinity_names(tmp, 'de', part), {
                'tags': {'Leben': 'life', 'Feuer': 'fire'},
                'names': {'Lesser Vitae Affinity': 'Geringe Affinität', 'Greater Molten Affinity': 'Große Affinität'}})


@unittest.skipUnless((build.current(REAL) / 'mods.json').is_file() and (build.current(REAL) / 'dat' / 'Affinities.json.gz').is_file(),
                     'нужны catalog/sources (с dat/Affinities)')
class AffinityRealDataTest(unittest.TestCase):
    """Родство на таблицах игры 1.0.1.2.2."""

    @classmethod
    def setUpClass(cls):
        cls.cat = real_catalogue()

    def test_every_kind_has_its_bonuses_and_words(self):
        part, langs = self.cat['jewels']['affinity'], self.cat['lang']
        by_tier = {n: [k for k in part['kinds'].values() if k['tier'] == n] for n in range(3)}
        self.assertEqual({n: (len(x), {len(k['gives']) for k in x}) for n, x in by_tier.items()}, {0: (19, {3}), 1: (59, {5}), 2: (19, {7})})
        wanted = {k['tag'] for k in part['kinds'].values()}
        self.assertEqual(len(wanted), 19)
        self.assertEqual({t for x in part['tags'].values() for t in x}, wanted)
        self.assertEqual({lang: set(langs[lang]['affinity']['tags'].values()) for lang in ('ru', 'en')}, {'ru': wanted, 'en': wanted})
        self.assertNotIn('names', langs['ru']['affinity'])        # русский клиент пишет названия по-английски
        # строка самоцвета и каждый бонус — словами клиента; у одного бонуса игра фразы не написала
        bonuses = {gid for k in part['kinds'].values() for gid, _v in k['gives']}
        for lang in ('ru', 'en'):
            with self.subTest(lang):
                self.assertEqual([x for x in part['lines'] if not langs[lang]['stats'].get(x)], [])
                self.assertEqual([x for x in sorted(bonuses) if not langs[lang]['stats'].get(x)], ['attack_speed_+%_while_totem_active'])

    def test_limits_of_unique_jewels(self):
        got = self.cat['jewels']['limits']
        self.assertEqual({n: got.get(n) for n in ("Pale Sovereign's Demand", 'Heart of the Well', 'Grand Spectrum', 'Timeless Jewel')},
                         {"Pale Sovereign's Demand": 1, 'Heart of the Well': 1, 'Grand Spectrum': 3, 'Timeless Jewel': 1})
        self.assertEqual(len(got), 14)

    def test_known_kinds(self):
        kinds, tags = self.cat['jewels']['affinity']['kinds'], self.cat['jewels']['affinity']['tags']
        self.assertEqual(kinds['Lesser Elusion Affinity'], {'tier': 0, 'tag': 'evasion', 'gives': [
            ['evasion_rating_+%', 12], ['base_evasion_rating', 100], ['base_deflection_rating_%_of_evasion_rating', 12]]})
        self.assertIn(['life_regeneration_rate_per_minute_%', 1], kinds['Greater Vitae Affinity']['gives'])        # строка: «1% … в секунду»
        self.assertEqual([tags[x] for x in ('base_maximum_life', 'base_fire_damage_resistance_%', 'attack_speed_+%')],
                         [['life'], ['fire', 'resistance'], ['attack', 'speed']])


if __name__ == '__main__':
    unittest.main()
