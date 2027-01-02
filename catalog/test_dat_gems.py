# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки catalog/dat_gems.py: камни и умения из таблиц игры в виде skill_gems.json и skills.json выгрузки repoe-fork.

    python -X utf8 -m unittest catalog.test_dat_gems

Маленькие таблицы-образцы — в самом тесте; их файлы читают настоящие сборщик каталога (build_gems, gem_spirit,
gem_reserve), build_damage.set_labels и проверка формата refresh.check_shape. Есть таблицы игры 1.0.0.2
(work/dat/1.0.0.2) — проверка на них; есть таблицы 0.5.5.10 (work/dat/0.5.5.10) — файлы из них равны выгрузке
repoe-fork 0.5.5.10 поле в поле (кроме папки 4k/ в пути рисунка — её вставляет repoe-fork).
"""
import contextlib
import gzip
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import build  # noqa: E402
import build_damage  # noqa: E402
import dat_gems  # noqa: E402
import refresh  # noqa: E402

TABLES_10 = ROOT / 'work' / 'dat' / '1.0.0.2'
TABLES_05 = ROOT / 'work' / 'dat' / '0.5.5.10'
REPOE_05 = ROOT / 'catalog' / 'sources' / '0.5.5.10'


def rows(*items):
    return [dict(r, _index=i) for i, r in enumerate(items)]


def sample():
    """Таблицы-образцы: умение-заклинание с добавочным умением, приспешник с резервом по уровням и бесплатными первыми
    двумя, баф с одним резервом на всех уровнях, камень поддержки со своим рисунком и поддержка с незнакомым цветом."""
    stats = ['level', 'first_X_minions_have_0_base_spirit_reservation', 'skill_desired_initial_amount', 'base_is_projectile',
             'active_skill_base_area_of_effect_radius', 'skill_desired_amount_override', 'varying_stat',
             'skill_curses_cannot_apply_to_targets_above_level']
    return {
        'Stats': rows(*({'Id': s} for s in stats)),
        'ActiveSkillType': rows(*({'Id': s} for s in ('Spell', 'Minion', 'HasReservation', 'Persistent', 'CreatesMinion',
                                                       'Buff'))),
        'GemTags': rows(*({'Id': s} for s in ('intelligence', 'grants_active_skill', 'minion', 'support', 'spell'))),
        'GrantedEffectLabels': rows({'Id': 'MinionInfo'}, {'Id': 'Explosion'}),
        'CostTypes': rows({'Id': 'Mana'}, {'Id': 'Life'}, {'Id': 'Ward'}, {'Id': 'WardPerMinute'}),
        'ActiveSkills': rows({'Id': 'bolt', 'Icon_DDSFile': 'Art/2DArt/SkillIcons/Bolt.dds', 'ActiveSkillTypes': [0], 'Description': None, 'WeaponRequirements': 0},
                             {'Id': 'sniper', 'Icon_DDSFile': 'Art/2DArt/SkillIcons/SkelSniper.dds', 'ActiveSkillTypes': [1, 2, 3, 4], 'WeaponRequirements': None,
                              'Description': '[Sacrifice] a portion of your Life to recover [Ward|Runic Ward].'},
                             {'Id': 'aura', 'Icon_DDSFile': 'Art/2DArt/SkillIcons/Aura.dds', 'ActiveSkillTypes': [5, 2, 3], 'WeaponRequirements': None,
                              'Description': 'Standing over them grants you a boost but constantly drains your [Ward|Runic Ward].'}),
        'GrantedEffectStatSets': rows(
            {'Id': 'BoltPlayer', 'Label': None, 'ImplicitStats': [3], 'ConstantStats': [4], 'ConstantStatsValues': [7]},
            {'Id': 'BoltExplosionPlayer', 'Label': 1, 'ImplicitStats': [], 'ConstantStats': [], 'ConstantStatsValues': []},
            {'Id': 'SummonSniperPlayer', 'Label': 0, 'ImplicitStats': [], 'ConstantStats': [1, 2],
             'ConstantStatsValues': [2, 2]},
            {'Id': 'AuraPlayer', 'Label': None, 'ImplicitStats': [], 'ConstantStats': [], 'ConstantStatsValues': []},
            {'Id': 'SupportBigPlayer', 'Label': None, 'ImplicitStats': [], 'ConstantStats': [], 'ConstantStatsValues': []}),
        'GrantedEffectStatSetsPerLevel': rows(
            {'StatSet': 0, 'GemLevel': 2, 'AdditionalStats': [5, 6, 7], 'AdditionalStatsValues': [3, 20, 23]},
            {'StatSet': 0, 'GemLevel': 1, 'AdditionalStats': [5, 6, 7], 'AdditionalStatsValues': [3, 10, 20]}),
        'GrantedEffects': rows(*(dict({'IsSupport': False, 'AllowedActiveSkillTypes': [], 'ExcludedActiveSkillTypes': [],
                                       'CostTypes': [0]}, **r) for r in (
            {'Id': 'BoltPlayer', 'ActiveSkill': 0, 'StatSet': 0, 'AdditionalStatSets': [1]},
            {'Id': 'SummonSniperPlayer', 'ActiveSkill': 1, 'StatSet': 2, 'AdditionalStatSets': []},
            {'Id': 'AuraPlayer', 'ActiveSkill': 2, 'StatSet': 3, 'AdditionalStatSets': []},
            # поддержка: поддерживает чары, но не постоянное (метки игры — номера строк ActiveSkillType)
            {'Id': 'SupportBigPlayer', 'ActiveSkill': None, 'StatSet': 4, 'AdditionalStatSets': [], 'IsSupport': True,
             'AllowedActiveSkillTypes': [0], 'ExcludedActiveSkillTypes': [3]},
            {'Id': 'BoltSecondPlayer', 'ActiveSkill': 0, 'StatSet': None, 'AdditionalStatSets': [], 'CostTypes': [2]}))),
        'GrantedEffectsPerLevel': rows(
            *(dict({'ReservationMultiplier': 100}, **r) for r in (
                {'GrantedEffect': 0, 'Level': 1, 'Reservation': 0, 'ReservationMultiplier': 0},
                {'GrantedEffect': 0, 'Level': 2, 'Reservation': 0, 'ReservationMultiplier': 130},
                {'GrantedEffect': 1, 'Level': 1, 'Reservation': 90}, {'GrantedEffect': 1, 'Level': 2, 'Reservation': 65},
                {'GrantedEffect': 1, 'Level': 3, 'Reservation': 65},
                {'GrantedEffect': 2, 'Level': 1, 'Reservation': 30}, {'GrantedEffect': 2, 'Level': 2, 'Reservation': 30},
                {'GrantedEffect': 3, 'Level': 2, 'Reservation': 0, 'ReservationMultiplier': 140},
                {'GrantedEffect': 3, 'Level': 1, 'Reservation': 0, 'ReservationMultiplier': 130}))),
        'BaseItemTypes': rows({'Id': 'Metadata/Items/Gems/SkillGemBolt', 'Name': 'Bolt'},
                              {'Id': 'Metadata/Items/Gems/SkillGemSkeletalSniper', 'Name': 'Skeletal Sniper'},
                              {'Id': 'Metadata/Items/Gem/SkillGemAura', 'Name': 'Aura'},
                              {'Id': 'Metadata/Items/Gems/SupportGemBig', 'Name': 'Big Support'},
                              {'Id': 'Metadata/Items/Gems/SupportGemOdd', 'Name': 'Odd Support'}),
        'GemEffects': rows({'GrantedEffect': 0, 'AdditionalGrantedEffects': [4], 'GemTags': [0, 1, 4]},
                           {'GrantedEffect': 1, 'AdditionalGrantedEffects': [], 'GemTags': [0, 1, 2]},
                           {'GrantedEffect': 2, 'AdditionalGrantedEffects': [], 'GemTags': [1]},
                           {'GrantedEffect': 3, 'AdditionalGrantedEffects': [], 'GemTags': [3]},
                           {'GrantedEffect': 3, 'AdditionalGrantedEffects': [], 'GemTags': [3]}),
        'SkillGems': rows(
            {'BaseItemType': 0, 'StrengthRequirementPercent': 0, 'DexterityRequirementPercent': 0,
             'IntelligenceRequirementPercent': 100, 'GemType': 0, 'GemColour': 3, 'CraftingLevel': 1, 'GemEffects': [0]},
            {'BaseItemType': 1, 'StrengthRequirementPercent': 0, 'DexterityRequirementPercent': 0,
             'IntelligenceRequirementPercent': 100, 'GemType': 0, 'GemColour': 3, 'CraftingLevel': 1, 'GemEffects': [1]},
            {'BaseItemType': 2, 'StrengthRequirementPercent': 0, 'DexterityRequirementPercent': 50,
             'IntelligenceRequirementPercent': 50, 'GemType': 2, 'GemColour': 4, 'CraftingLevel': 8, 'GemEffects': [2]},
            {'BaseItemType': 3, 'StrengthRequirementPercent': 0, 'DexterityRequirementPercent': 0,
             'IntelligenceRequirementPercent': 100, 'GemType': 1, 'GemColour': 3, 'CraftingLevel': 2, 'GemEffects': [3]},
            {'BaseItemType': 4, 'StrengthRequirementPercent': 100, 'DexterityRequirementPercent': 0,
             'IntelligenceRequirementPercent': 0, 'GemType': 1, 'GemColour': 9, 'CraftingLevel': 0, 'GemEffects': [4]}),
        'SupportGems': rows({'SkillGem': 3, 'Icon': 'Art/2DArt/SkillIcons/Support/Big.dds', 'Family': [2, 0]}),
        'SupportGemFamily': rows({'Id': 'Seal'}, {'Id': 'Rage'}, {'Id': 'Area'}),
        # чем бьют без камня: «Bolt» дают пара мечей и любой меч со щитом-баклером, «Skeletal Sniper» — один меч
        'ItemClasses': rows({'Id': 'Any'}, {'Id': 'Buckler'}, {'Id': 'One Hand Sword'}),
        'WieldableClasses': rows({'ItemClass': 2}, {'ItemClass': 0}, {'ItemClass': 1}),
        'ActiveSkillWeaponRequirement': rows({'WieldableClasses': [0, 2]}),
        'CharacterMeleeSkills': rows({'MainHand': 0, 'OffHand': 0, 'SkillGems': [1, 0]}, {'MainHand': 0, 'OffHand': 1, 'SkillGems': [1]},
                                     {'MainHand': 1, 'OffHand': 2, 'SkillGems': [0]}),
        # узлы дерева: ауру дают два узла восхождения; узел без восхождения — не в счёт; у остальных умения нет
        'PassiveSkills': rows({'Id': 'strength1', 'Ascendancy': None, 'GrantedSkill': None},
                              {'Id': 'AscendancyWitch2Notable4', 'Ascendancy': 13, 'GrantedSkill': 2},
                              {'Id': 'AscendancyWitch2Notable1', 'Ascendancy': 13, 'GrantedSkill': 2},
                              {'Id': 'AscendancyWitch2Small1', 'Ascendancy': 13, 'GrantedSkill': None},
                              {'Id': 'notable7', 'Ascendancy': None, 'GrantedSkill': 1}),
        # монстры: приручают зверей (вид «Beast»); доля духа — 30% × корень из опыта, вниз до сотых корня. Одно имя у двух монстров — большая;
        # с меткой NotSpectre, без имени и не зверя — не в счёт
        'MonsterCategories': rows({'Name': 'Humanoid'}, {'Name': 'Beast'}),
        'MonsterVarieties': rows(*(dict({'MonsterCategory': 1, 'NotSpectre': False}, Name=n, ExperienceMultiplier=x, **more) for n, x, more in (
            ('Silverfist', 250, {}), ('Harvester', 199, {}), ('Strider', 199, {}), ('Strider', 300, {}), ('Rat', 100, {}),
            ('Guard', 500, {'MonsterCategory': 0}), ('Lord', 900, {'NotSpectre': True}), ('Nobody', 100, {'MonsterCategory': None}), ('', 100, {})))),
    }


def put_rows(folder, tables):
    """Таблицы в папку как у выгрузки pathofexile-dat: <Таблица>.json.gz — список строк."""
    for name, rs in tables.items():
        (Path(folder) / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(rs).encode('utf-8')))


def put_columns(folder, tables):
    """Таблицы в папку источников как у catalog/dat_pack.py: dat/<Таблица>.json.gz — столбцы; Name — на двух языках."""
    dat = Path(folder) / 'dat'
    dat.mkdir(parents=True, exist_ok=True)
    for name, rs in tables.items():
        cols = {c: [r[c] for r in rs] for c in (rs[0] if rs else {}) if c != '_index'}
        if 'Name' in cols:
            cols['Name'] = {'en': cols['Name'], 'ru': ['рус ' + str(n) for n in cols['Name']]}
        body = {'table': name, 'rows': len(rs), 'columns': cols}
        (dat / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(body).encode('utf-8')))


class SampleTables(unittest.TestCase):
    def setUp(self):
        self.gems, self.skills = dat_gems.gems_from_tables(sample())

    def test_gem_fields(self):
        """Поля камня — столбцы SkillGems, GemEffects, BaseItemTypes, SupportGems, ActiveSkills; ключи по порядку."""
        g = self.gems
        self.assertEqual(list(g), sorted(g))
        bolt = g['Metadata/Items/Gems/SkillGemBolt']
        self.assertEqual(bolt, {
            'base_item': {'id': 'Metadata/Items/Gems/SkillGemBolt', 'display_name': 'Bolt'}, 'gem_type': 'active',
            'color': 'b', 'crafting_level': 1, 'requirement_weights': {'strength': 0, 'dexterity': 0, 'intelligence': 100},
            'tags': ['intelligence', 'grants_active_skill', 'spell'], 'grants_skills': ['BoltPlayer', 'BoltSecondPlayer'],
            'icon_dds_file': 'Art/2DArt/SkillIcons/Bolt.dds',
            # при каком оружии умение есть само — классами рук; у умения не из этой таблицы поля нет
            'weapon_pairs': [['Any', 'Buckler'], ['One Hand Sword', 'One Hand Sword']]})
        # чем умение бьёт (ActiveSkills.WeaponRequirements) — классами предметов; не спрашивает оружия — поля нет
        self.assertEqual([(self.skills[k]['active_skill']).get('weapons') for k in ('BoltPlayer', 'AuraPlayer')], [['Buckler', 'One Hand Sword'], None])
        self.assertEqual(g['Metadata/Items/Gems/SkillGemSkeletalSniper']['weapon_pairs'], [['One Hand Sword', 'Any'], ['One Hand Sword', 'One Hand Sword']])
        self.assertNotIn('weapon_pairs', g['Metadata/Items/Gem/SkillGemAura'])
        aura = g['Metadata/Items/Gem/SkillGemAura']
        self.assertEqual((aura['gem_type'], aura['color'], aura['requirement_weights']['dexterity']), ('spirit', 'w', 50))
        # узлы восхождений, которые дают умение, — своё поле, только у такого умения (у «Bolt» выше его нет)
        self.assertEqual(aura['ascendancy_nodes'], ['AscendancyWitch2Notable1', 'AscendancyWitch2Notable4'])
        self.assertNotIn('ascendancy_nodes', g['Metadata/Items/Gems/SkillGemSkeletalSniper'])
        big = g['Metadata/Items/Gems/SupportGemBig']
        self.assertEqual((big['gem_type'], big['icon_dds_file']), ('support', 'Art/2DArt/SkillIcons/Support/Big.dds'))
        # категории камня поддержки — своё поле: SupportGems.Family; у камня без них и у камня умения поля нет
        self.assertEqual({k.rsplit('/', 1)[-1]: x['categories'] for k, x in g.items() if 'categories' in x}, {'SupportGemBig': ['Area', 'Seal']})
        odd = g['Metadata/Items/Gems/SupportGemOdd']
        self.assertEqual((odd['color'], odd['icon_dds_file']), (None, None))   # цвет 9 — не r/g/b/w; строки SupportGems нет
        self.assertNotIn('release_state', bolt['base_item'])

    def test_skill_fields(self):
        """Метки умения, резерв духа (один на всех уровнях — static, разный — per_level), наборы статов и их ярлыки."""
        s = self.skills
        self.assertEqual(list(s), sorted(s))
        self.assertEqual(s['SummonSniperPlayer']['per_level'],
                         {'1': {'reservations': {'spirit': 90}}, '2': {'reservations': {'spirit': 65}},
                          '3': {'reservations': {'spirit': 65}}})
        self.assertEqual(s['SummonSniperPlayer']['static'], {})
        self.assertEqual((s['AuraPlayer']['static'], s['AuraPlayer']['per_level']), ({'reservations': {'spirit': 30}}, {}))
        self.assertEqual((s['BoltPlayer']['static'], s['BoltPlayer']['per_level']), ({}, {}))
        self.assertEqual(s['AuraPlayer']['active_skill'], {'id': 'aura', 'types': ['Buff', 'HasReservation', 'Persistent']})
        self.assertNotIn('active_skill', s['SupportBigPlayer'])
        bolt = s['BoltPlayer']['stat_sets']
        self.assertEqual([x['id'] for x in bolt], ['BoltPlayer', 'BoltExplosionPlayer'])
        self.assertEqual([x['label'] for x in bolt], [None, ['Explosion']])
        # constant, затем additional — одинаковые на всех уровнях (varying_stat разный — его нет), затем implicit
        self.assertEqual(bolt[0]['static']['stats'], [
            {'id': 'active_skill_base_area_of_effect_radius', 'type': 'constant', 'value': 7},
            {'id': 'skill_desired_amount_override', 'type': 'additional', 'value': 3},
            {'id': 'base_is_projectile', 'type': 'implicit', 'value': 1}])
        self.assertEqual(s['BoltSecondPlayer']['stat_sets'], [])
        for rec in s.values():
            self.assertEqual(rec['stats'], {})
        # предел уровня врагов по уровням камня — своё поле: число разное на уровнях, в static.stats его нет
        self.assertEqual(s['BoltPlayer']['level_caps'], {'skill_curses_cannot_apply_to_targets_above_level': {'1': 20, '2': 23}})
        self.assertNotIn('level_caps', s['AuraPlayer'])
        # метки поддержки — как у repoe-fork: что поддерживает и что нет (пусто — None); у умения, не поддержки, их нет
        self.assertEqual(s['SupportBigPlayer']['support_gem'], {'allowed_types': ['Spell'], 'excluded_types': ['Persistent']})
        self.assertNotIn('support_gem', s['BoltPlayer'])
        # чем умение платит — только у того, что тратит рунический барьер: цена в таблице или слова описания
        self.assertEqual({k: r['costs'] for k, r in s.items() if 'costs' in r}, {'BoltSecondPlayer': ['Ward'], 'AuraPlayer': ['Mana', 'Ward']})
        # множитель удержания — только у поддержки, наибольший по уровням; у умения, не поддержки, столбец не читается
        self.assertEqual({k: r['reserve_mult'] for k, r in s.items() if 'reserve_mult' in r}, {'SupportBigPlayer': 140})

    def test_builder_reads_them(self):
        """Настоящий сборщик каталога над этими файлами: резерв духа по уровням, бесплатные приспешники, рисунок."""
        out = build.build_gems(self.gems, {}, self.skills)
        sniper = out['SkillGemSkeletalSniper']
        self.assertEqual(sniper['spirit'], [90, 65, 65])
        self.assertEqual(sniper['reserve'], {'types': ['Minion', 'HasReservation', 'Persistent', 'CreatesMinion'],
                                             'free': 2, 'count': 2})
        self.assertEqual(out['SkillGemAura']['spirit'], [30])
        self.assertEqual(out['SkillGemAura']['reserve'], {'types': ['Buff', 'HasReservation', 'Persistent']})
        self.assertNotIn('spirit', out['SkillGemBolt'])
        self.assertEqual({k: g['spends'] for k, g in out.items() if 'spends' in g}, {'SkillGemBolt': ['ward'], 'SkillGemAura': ['ward']})
        self.assertEqual((out['SkillGemBolt']['art'], out['SkillGemBolt']['icon']), ('Art/2DArt/SkillIcons/Bolt', 'skill-bolt'))
        self.assertEqual((out['SupportGemBig']['type'], out['SupportGemBig']['icon']), ('support', 'sup-big-support'))
        self.assertNotIn('reserve', out['SupportGemBig'])
        self.assertEqual({k: g['reserveMult'] for k, g in out.items() if 'reserveMult' in g}, {'SupportGemBig': 140, 'SupportGemOdd': 140})
        self.assertEqual({k: g['categories'] for k, g in out.items() if 'categories' in g}, {'SupportGemBig': ['Area', 'Seal']})
        self.assertEqual(out['SkillGemBolt']['req'], {'int': 100})
        self.assertEqual(out['SkillGemBolt']['skills'], ['BoltPlayer', 'BoltSecondPlayer'])
        self.assertNotIn('icon', out['SupportGemOdd'])            # ни рисунка в таблице, ни базы предмета

    def test_the_beast_gem(self):
        """Приручённый зверь занимает долю всего духа: доли — у камня, чьё умение summon_beast, и сборщик кладёт их в reserve.share."""
        t = sample()
        self.assertFalse([g for g in self.gems.values() if 'companions' in g])
        t['ActiveSkills'][1]['Id'] = 'summon_beast'
        gems, skills = dat_gems.gems_from_tables(t)
        want = {'Harvester': 42.3, 'Rat': 30.0, 'Silverfist': 47.4, 'Strider': 51.9}
        self.assertEqual({k.rsplit('/', 1)[1]: g['companions'] for k, g in gems.items() if 'companions' in g}, {'SkillGemSkeletalSniper': want})
        out = build.build_gems(gems, {}, skills)
        self.assertEqual({k: g['reserve']['share'] for k, g in out.items() if 'share' in (g.get('reserve') or {})}, {'SkillGemSkeletalSniper': want})
        self.assertNotIn('companions', out['SkillGemSkeletalSniper'])
        # проверка: камень зверя один, имён больше сотни, доли — от 0 до 100%
        said = lambda *shares: [x for x in dat_gems.check_gems({str(n): dict(self.gems['Metadata/Items/Gems/SkillGemBolt'], companions=s)       # noqa: E731
                                                                for n, s in enumerate(shares)}, self.skills) if 'звери' in x]
        many = {str(n): 30.0 for n in range(100)}
        self.assertEqual([len(said(*x)) for x in ((many,), (many, many), (want,), (dict(many, x=0),), (dict(many, x=100.5),))], [0, 1, 1, 1, 1])
        self.assertTrue([x for x in dat_gems.check_gems(self.gems, self.skills) if 'звери' in x])

    def test_shape_and_labels(self):
        """Проверка формата refresh.py находит все поля; build_damage.set_labels читает ярлыки из записанного skills.json."""
        for name, data in (('skill_gems.json', self.gems), ('skills.json', self.skills)):
            _, _, keys = refresh.SHAPES[name]
            self.assertEqual(refresh.check_shape(name, data, 'dict', 1, keys), [], name)
        with tempfile.TemporaryDirectory() as tmp:
            files = dat_gems.write(tmp, self.gems, self.skills)
            self.assertEqual(sorted(files), ['skill_gems.json', 'skills.json'])
            self.assertEqual(build_damage.set_labels(tmp), {'SummonSniperPlayer': 'MinionInfo',
                                                            'BoltExplosionPlayer': 'Explosion'})
            self.assertEqual(json.loads((Path(tmp) / 'skill_gems.json').read_text(encoding='utf-8')), self.gems)

    def test_two_table_layouts(self):
        """Папка выгрузки (<Таблица>.json.gz — строки) и папка источников (dat/<Таблица>.json.gz — столбцы, Name на языках)
        дают одно и то же."""
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            put_rows(a, sample())
            put_columns(b, sample())
            self.assertEqual(dat_gems.gems_from_dat(a), (self.gems, self.skills))
            self.assertEqual(dat_gems.gems_from_dat(b), (self.gems, self.skills))

    def test_refusals(self):
        """Ссылка вне таблицы, незнакомый тип камня, статов и чисел не поровну, нет таблицы или столбца — отказ."""
        cases = []
        t = sample()
        t['SkillGems'][0]['GemEffects'] = [99]
        cases.append((t, 'вне таблицы GemEffects'))
        t = sample()
        t['GrantedEffects'][0]['CostTypes'] = [77]
        cases.append((t, 'вне таблицы CostTypes'))
        t = sample()
        t['SkillGems'][1]['GemType'] = 7
        cases.append((t, 'GemType = 7'))
        t = sample()
        t['GrantedEffectStatSets'][0]['ConstantStatsValues'] = []
        cases.append((t, 'статов 1, а чисел 0'))
        t = sample()
        t['GrantedEffectsPerLevel'][0]['GrantedEffect'] = 50
        cases.append((t, 'вне таблицы GrantedEffects'))
        t = sample()
        t['PassiveSkills'][1]['GrantedSkill'] = 40
        cases.append((t, 'вне таблицы SkillGems'))
        t = sample()
        t['SupportGems'][0]['Family'] = [3]
        cases.append((t, 'вне таблицы SupportGemFamily'))
        t = sample()
        t['CharacterMeleeSkills'][2]['OffHand'] = 3
        cases.append((t, 'вне таблицы WieldableClasses'))
        for column, odd in (('MonsterCategory', 2), ('MonsterCategory', '1'), ('ExperienceMultiplier', -1), ('ExperienceMultiplier', None)):
            t = sample()
            t['MonsterVarieties'][0][column] = odd
            cases.append((t, 'MonsterVarieties, строка 0'))
        for tables, words in cases:
            with self.assertRaises(dat_gems.GemsError) as e:
                dat_gems.gems_from_tables(tables)
            self.assertIn(words, str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            t = sample()
            del t['GemTags']
            put_rows(tmp, t)
            with self.assertRaises(dat_gems.GemsError) as e:
                dat_gems.gems_from_dat(tmp)
            self.assertIn('нет таблиц GemTags', str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            t = sample()
            for r in t['GrantedEffectsPerLevel']:
                del r['Reservation']
            put_rows(tmp, t)
            with self.assertRaises(dat_gems.GemsError) as e:
                dat_gems.gems_from_dat(tmp)
            self.assertIn('нет столбцов Reservation', str(e.exception))

    def test_check_and_cli(self):
        """Проверка ловит пустое и мелкое; запуск из командной строки на образцах — отказ (камней меньше 200), ничего не
        записано."""
        self.assertIn('камней 0 — меньше 200', dat_gems.check_gems({}, {}))
        self.assertTrue(any('меньше 200' in x for x in dat_gems.check_gems(self.gems, self.skills)))
        # множитель удержания: у десятой части поддержек или числом вне 1–1000 — столбец прочитан не так
        sup = lambda n, *odd: {'S%d' % i: dict({'support_gem': {}}, **({'reserve_mult': odd[i]} if i < len(odd) else {})) for i in range(n)}  # noqa: E731
        said = [[x for x in dat_gems.check_gems(self.gems, s) if 'ReservationMultiplier' in x] for s in (sup(20, 140, 90), sup(19, 140, 90), sup(20, 1001))]
        self.assertEqual([len(x) for x in said], [0, 1, 1])
        with tempfile.TemporaryDirectory() as tmp:
            put_rows(tmp, sample())
            out = Path(tmp) / 'out'
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                self.assertEqual(dat_gems.main(['--tables', tmp, '--out', str(out)]), 3)
            self.assertIn('ОТКАЗ', said.getvalue())
            self.assertFalse(out.exists())
            with self.assertRaises(dat_gems.GemsError):
                dat_gems.sources_from_dat(tmp, out)
            self.assertFalse(out.exists())

    def test_diff(self):
        """Сверка с выгрузкой repoe-fork — только по полям, которые читает сборщик."""
        theirs = json.loads(json.dumps(self.gems))
        theirs['Metadata/Items/Gems/SkillGemBolt']['color'] = 'r'
        theirs['Metadata/Items/Gems/SkillGemBolt']['recommended_supports'] = ['x']      # его сборщик не читает
        del theirs['Metadata/Items/Gem/SkillGemAura']
        self.assertEqual(dat_gems.diff_gems(self.gems, theirs), [
            ('Metadata/Items/Gem/SkillGemAura', 'камень', True, False),
            ('Metadata/Items/Gems/SkillGemBolt', 'color', 'b', 'r')])
        other = json.loads(json.dumps(self.skills))
        other['AuraPlayer']['static'] = {}
        other['AuraPlayer']['per_level'] = {'1': {'reservations': {'spirit': 30}}, '2': {}}
        self.assertEqual(dat_gems.diff_skills(self.skills, other), [
            ('AuraPlayer', 'spirit', ('static', 30), ('per_level', ((1, 30),)))])


@unittest.skipUnless((TABLES_10 / 'SkillGems.json.gz').is_file(), 'нет таблиц игры 1.0.0.2 (work/dat/1.0.0.2)')
class RealTables10(unittest.TestCase):
    """Таблицы игры 1.0.0.2: проверка проходит; поля, которые сверены с poe2db (work/dat/reports/gems-1.0.md), — те же."""

    @classmethod
    def setUpClass(cls):
        cls.gems, cls.skills = dat_gems.gems_from_dat(TABLES_10)
        cls.cat = build.build_gems(cls.gems, {}, cls.skills)

    def test_counts_and_check(self):
        self.assertEqual((len(self.gems), len(self.skills)), (1492, 9963))
        self.assertEqual(dat_gems.check_gems(self.gems, self.skills), [])

    def test_skills_of_ascendancies(self):
        """Умения восхождений — все, что дают их узлы (PassiveSkills.GrantedSkill), как бы ни звался сам камень: у 26 из 97 имя не
        SkillGemAscendancy…. До 25.12.2026 отметку ставило только имя."""
        given = {k.rsplit('/', 1)[-1]: g['ascendancy_nodes'] for k, g in self.gems.items() if g.get('ascendancy_nodes')}
        self.assertEqual((len(given), sum(map(len, given.values()))), (97, 99))
        self.assertEqual([k for k in given if not self.cat[k].get('ascendancy')], [])
        self.assertEqual(len([k for k in given if not k.startswith('SkillGemAscendancy')]), 26)
        self.assertEqual((given['SkillGemExsanguinate'], given['SkillGemAssassinsMark']),
                         (['AscendancyWitch2Notable4'], ['AscendancyShadow1Notable4']))
        # ни одного из них не огранить; а умения, которые огранивают или даёт предмет, отметки не получили
        self.assertEqual({self.cat[k]['level'] for k in given}, {0})
        self.assertEqual([k for k, g in self.cat.items() if g.get('ascendancy') and k not in given and not k.startswith('SkillGemAscendancy')], [])
        self.assertNotIn('ascendancy', self.cat['SkillGemSkeletalWarriorWeaponSkill'])

    def test_skills_of_the_weapon_itself(self):
        """Умения, которые даёт само оружие в руках (CharacterMeleeSkills): «Parry» — баклер или малый щит с чем угодно либо пара мечей,
        «Raise Shield» — большой щит, «Spear Throw» — копьё. Один меч «Parry» не даёт."""
        of = {}                 # камней с одним названием бывает два: «Parry» щита и «Parry» пары мечей
        for g in self.gems.values():
            of.setdefault(g['base_item']['display_name'], []).extend(g.get('weapon_pairs') or ())
        self.assertEqual(sorted(of['Parry']), [['Any', 'Buckler'], ['Any', 'Targe'], ['One Hand Sword', 'One Hand Sword'],
                                               ['Two Hand Sword', 'One Hand Sword']])
        self.assertEqual(of['Raise Shield'], [['Any', 'CrestShield'], ['Any', 'TowerShield']])
        self.assertIn(['Spear', 'Any'], of['Spear Throw'])

    def test_categories_of_supports(self):
        """Категории камней поддержки (SupportGems.Family): ступени одного камня — всегда одна, а бывает она и у камней с разными
        именами — «Scouring Flame» и «Searing Flame», «Fire Mastery» и «Physical Mastery»; у «Expand» их две."""
        of = {g['name']: set(g['categories']) for g in self.cat.values() if g.get('categories')}
        self.assertEqual({self.cat[k]['type'] for k in self.cat if self.cat[k].get('categories')}, {'support'})
        self.assertGreater(len(of), 600)
        for a, b in (('Scouring Flame', 'Searing Flame I'), ('Fire Mastery', 'Physical Mastery'), ('Expand', 'Unleash'),
                     ('Expand', 'Magnified Area I')):
            self.assertTrue(of[a] & of[b], (a, b))
        self.assertFalse(of['Unleash'] & of['Magnified Area I'])
        ranks = {}
        for name in of:
            head, _, rank = name.rpartition(' ')
            if rank and not set(rank) - set('IVX'):
                ranks.setdefault(head, []).append(of[name])
        self.assertGreater(len(ranks), 100)
        self.assertEqual([k for k, v in ranks.items() if not set.intersection(*v)], [])

    def test_known_gems(self):
        """Камни, сверенные с poe2db 11.12.2026 (уже на данных 1.0; work/dat/reports/gems-1.0.md): уровень огранки (Tier),
        доли требований, резерв духа по уровням, метки."""
        c = self.cat
        # чары хаоса
        self.assertEqual((c['SkillGemContagion']['type'], c['SkillGemContagion']['level'], c['SkillGemContagion']['req']),
                         ('active', 1, {'int': 100}))
        self.assertEqual(c['SkillGemContagion']['tags'], ['intelligence', 'grants_active_skill', 'spell', 'area', 'chaos',
                                                          'duration', 'repeatable'])
        self.assertEqual((c['SkillGemEssenceDrain']['level'], c['SkillGemEssenceDrain']['req']), (3, {'int': 100}))
        # призыв: «Skeletal Sniper» — путь SkillGemSkeletalWarrior; резерв на уровнях 1–40, как на poe2db
        sniper = c['SkillGemSkeletalWarrior']
        self.assertEqual(sniper['name'], 'Skeletal Sniper')
        self.assertEqual(sniper['spirit'], [90, 65, 50, 41, 37, 37, 35, 35, 35, 33, 33, 33, 31, 31, 31, 31, 30, 30, 30, 30,
                                            29, 29, 29, 29, 29, 28, 28, 28, 28, 28, 27, 27, 27, 27, 27, 26, 26, 26, 26, 26])
        arsonist = c['SkillGemSkeletalArsonist']
        self.assertEqual((arsonist['level'], arsonist['spirit'][2:7], arsonist['spirit'][-1]), (3, [50, 47, 47, 47, 44], 35))
        # скелеты-воины скипетра: «First 2 minions summoned have no base spirit reservation», резерв 60 → 16
        warrior = c['SkillGemSkeletalWarriorWeaponSkill']
        self.assertEqual((warrior['reserve'].get('free'), warrior['spirit'][:4], warrior['spirit'][-1]), (2, [60, 44, 33, 27], 16))
        self.assertEqual((c['SkillGemConvalescence']['level'], c['SkillGemConvalescence']['spirit']), (4, [30]))
        # приручённый зверь: доля всего духа — у одного камня; числа — как пишет игра у героев poe.ninja («Reservation: 47.4% Spirit»)
        share = {k: g['reserve']['share'] for k, g in c.items() if 'share' in (g.get('reserve') or {})}
        self.assertEqual(list(share), ['SkillGemSummonBeast'])
        beasts = share['SkillGemSummonBeast']
        self.assertGreater(len(beasts), 200)
        self.assertEqual({n: beasts[n] for n in ('Mighty Silverfist', 'Plague Harvester', 'Diretusk Boar', 'Black Strider')},
                         {'Mighty Silverfist': 47.4, 'Plague Harvester': 42.3, 'Diretusk Boar': 39.0, 'Black Strider': 51.9})
        self.assertEqual((c['SkillGemSummonBeast']['name'], c['SkillGemSummonBeast']['reserve']['unknown']), ('Companion: {0}', True))
        # множитель удержания: девять камней поддержки, в процентах
        self.assertEqual({g['name']: g['reserveMult'] for g in c.values() if 'reserveMult' in g}, {
            'Heightened Curse': 140, 'Hulking Minions': 130, "Catha's Brilliance": 125, 'Find Weakness': 120, "Khatal's Rejuvenation": 120,
            'Durability I': 110, 'Durability II': 110, 'Essence Harvest': 110, "Dialla's Desire": 90})
        # перемена 1.0: Demon Magus — мета-умение восхождения без числа духа и без требований атрибутов
        magus = c['SkillGemDemonMagus']
        self.assertEqual((magus.get('spirit'), magus['req'], magus['reserve'].get('unknown')), (None, {}, True))
        # поддержки: Tier и «+5 Int»
        self.assertEqual((c['SupportGemLastGasp']['type'], c['SupportGemLastGasp']['level'], c['SupportGemLastGasp']['req']),
                         ('support', 1, {'int': 100}))
        self.assertEqual((c['SupportGemMinionMastery']['level'], c['SupportGemMinionMastery']['tags']), (5, ['support', 'minion']))
        # новый класс 1.0 — Дуэлянт: Bloodied Blade, сила и ловкость пополам
        blade = c['SkillGemBloodiedBlade']
        self.assertEqual((blade['level'], blade['req'], blade['color']), (1, {'str': 50, 'dex': 50}, 'w'))
        self.assertIn('sword', blade['tags'])

    @unittest.skipUnless((REPOE_05 / 'skill_gems.json').is_file(), 'нет выгрузки repoe-fork 0.5.5.10')
    def test_against_repoe_05(self):
        """Общие с выгрузкой repoe-fork 0.5.5.10 камни: тип камня тот же у всех; резерв духа сборщика тот же, кроме двух
        перемен игры 1.0 (Demon Magus и Shroud больше не резервируют дух)."""
        gems = json.loads((REPOE_05 / 'skill_gems.json').read_text(encoding='utf-8'))
        skills = json.loads((REPOE_05 / 'skills.json').read_text(encoding='utf-8'))
        old = build.build_gems(gems, {}, skills)
        both = sorted(set(old) & set(self.cat))
        self.assertEqual(len(both), 1186)
        self.assertEqual([k for k in both if old[k]['type'] != self.cat[k]['type']], [])
        self.assertEqual([k for k in both if old[k].get('spirit') != self.cat[k].get('spirit')],
                         ['SkillGemDemonMagus', 'SkillGemShroud'])


@unittest.skipUnless((TABLES_05 / 'SkillGems.json.gz').is_file() and (REPOE_05 / 'skill_gems.json').is_file(),
                     'нет таблиц игры 0.5.5.10 (work/dat/0.5.5.10) или выгрузки repoe-fork 0.5.5.10')
class RealTables05(unittest.TestCase):
    def test_same_as_repoe(self):
        """Из таблиц 0.5.5.10 — файлы repoe-fork 0.5.5.10 поле в поле; путь рисунка — без вставленной ими папки 4k/."""
        gems, skills = dat_gems.gems_from_dat(TABLES_05)
        c = dat_gems.compare(gems, skills, REPOE_05)
        self.assertEqual((c['only_ours'], c['only_theirs']), (0, 0))
        for key, field, ours, theirs in c['gem_diffs']:
            self.assertEqual(field, 'icon_dds_file', key)
            head, _, tail = (ours or '').rpartition('/')
            self.assertEqual(theirs, (head + '/4k/' + tail) if ours else '4k/', key)
        self.assertEqual(c['skill_diffs'], [])


if __name__ == '__main__':
    unittest.main()
