# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки catalog/dat_atlas.py: дерево атласа из графа .psg и таблиц игры — Atlas.min.json (вид выгрузки repoe-fork) и
atlas-ru.json (вид catalog/extra/atlas-ru.json), которые без правок читает planner/atlasgeo.py.

    python -X utf8 -m unittest catalog.test_dat_atlas

Маленький граф, таблицы и описания свойств — в самом тесте. Есть таблицы игры 1.0.0.2 (work/dat/1.0.0.2, с графами
psg/) и таблицы на языках (catalog/sources/1.0.0.2-early/dat) — проверка на них: числа дерева, деревья механик против
выгрузки repoe-fork 0.5.5.10, строки текста против её stat_text, разбор и формулы — на дереве героя против готовых
координат GGG (treedata/ggg/data.json).
"""
import collections
import contextlib
import gzip
import io
import json
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import atlasgeo  # noqa: E402
import dat_atlas  # noqa: E402
import refresh  # noqa: E402

TABLES_10 = ROOT / 'work' / 'dat' / '1.0.0.2'
LANG_10 = ROOT / 'catalog' / 'sources' / '1.0.0.2-early'
REPOE_05 = ROOT / 'catalog' / 'sources' / '0.5.5.10'
GGG = ROOT / 'treedata' / 'ggg' / 'data.json'
HERO_TABLES = [p for p in sorted((ROOT / 'work' / 'dat').glob('*')) if (p / dat_atlas.HERO_GRAPH).is_file()]
OLD_GEO = ROOT / 'planner' / 'static' / 'atlas.json'
ORBITS = [1, 12, 24, 24, 72, 72, 72, 24, 72, 144]


def psg_bytes(roots, groups, orbits=ORBITS, version=3, flag=1):
    """Файл графа вида 3: groups — [(x, y, [(номер, орбита, место, [(сосед, орбита связи)])])]."""
    out = struct.pack('<BBB', version, flag, len(orbits)) + bytes(orbits) + struct.pack('<I', len(roots))
    out += b''.join(struct.pack('<II', r, 0) for r in roots) + struct.pack('<I', len(groups))
    for x, y, nodes in groups:
        out += struct.pack('<ffIIbI', x, y, 0, 0, 0, len(nodes))
        for nid, orbit, pos, conns in nodes:
            out += struct.pack('<IIII', nid, orbit, pos, len(conns))
            out += b''.join(struct.pack('<Ii', c, o) for c, o in conns)
    return out


# Граф-образец: основное дерево (корень 100 -> малый 101 -> значимый 102 по дуге -> узел с выбором 103) и дерево Разлома
# (корень 200 -> малый 201). Связь 101 -> 102 — дуга орбиты 2 группы (центр — центр группы), 102 -> 103 — «без орбиты».
GROUPS = [(0.0, 0.0, [(100, 0, 0, [(101, 0)])]),
          (0.0, -500.0, [(101, 2, 0, [(102, -2)]), (102, 2, 6, [(103, dat_atlas.NO_ORBIT)])]),
          (300.0, -500.0, [(103, 0, 0, [])]),
          (2000.0, 0.0, [(200, 0, 0, []), (201, 3, 12, [(200, 0)])])]


def rows(*items):
    return [dict(r, _index=i) for i, r in enumerate(items)]


def passive(pid, gid, name='', stats=(), vals=(), **kw):
    rec = {'Id': pid, 'Name': name, 'PassiveSkillGraphId': gid, 'Icon_DDSFile': 'Art/%s.dds' % pid, 'Stats': list(stats),
           'FlavourText': '', 'IsKeystone': False, 'IsNotable': False, 'IsJustIcon': False, 'IsJewelSocket': False,
           'IsAscendancyStartingNode': False, 'SkillPointsGranted': 0, 'IsMultipleChoice': False,
           'IsMultipleChoiceOption': False, 'AtlasNodeGroup': '', 'AtlasSubTree': None, 'IsRootOfAtlasTree': False,
           'WeaponPointsGranted': 0, 'IsFree': False, 'VariantType': None, 'Requirement': None}
    for k in range(1, 8):
        rec['Stat%dValue' % k] = vals[k - 1] if k <= len(vals) else 0
    rec.update(kw)
    return rec


def sample_tables():
    stats = ['map_strongbox_chance_+%', 'map_rare_pack_chance_+%', 'dummy_display_strongbox_selector', 'map_strongbox_str',
             'map_strongbox_dex', 'map_hidden_quantity_+%', 'map_breach_chance_+%', 'map_zero_stat']
    ps = rows(
        passive('AtlasGenericStart', 100, IsRootOfAtlasTree=True),
        passive('WhiteStrongboxSmall', 101, 'Treasured Caches', [0], [300]),
        passive('YellowRareNotable', 102, 'Nemesis', [1], [25], IsNotable=True, Requirement=0),
        passive('WhiteStrongboxMultichoice_', 103, "Craftsman's Creed", [2, 5], [1, 20], IsKeystone=True, VariantType=0),
        passive('AtlasBreachStart', 200, IsRootOfAtlasTree=True, AtlasSubTree=0),
        passive('AtlasBreachSmall1', 201, 'Breach Chance', [6, 7], [10, 0], AtlasSubTree=0),
        # варианты узла с выбором: своих мест в графе у них нет
        passive('WhiteStrongboxMultichoiceA_', 9001, "Craftsman's Creed: Strength of Arm", [3, 5], [1, 20]),
        passive('WhiteStrongboxMultichoiceB', 9002, "Craftsman's Creed: Skill of Hand", [4, 1], [1, 25]))
    return {
        'PassiveSkills': ps,
        'Stats': rows(*({'Id': s} for s in stats)),
        'AtlasPassiveSkillSubTrees': rows({'Id': 'Breach', 'UI_Image': 'Art/BreachActive', 'UI_Background': 'Art/BreachBG',
                                          'IllustrationX': 0, 'IllustrationY': -710, 'CounterX': 0, 'CounterY': 250}),
        'ClientStrings': rows({'Id': 'AtlasPassiveFinalPinnacleBossKilled', 'Text': 'Requires completing the Burning Monolith'},
                              {'Id': 'AtlasPassiveAreaRequirements', 'Text': 'Applies to <rgb(219,217,206)>{{Level {0}+}} Areas'}),
        'PassiveSkillVariants': rows({'Type': 0, 'Variant': 6}, {'Type': 0, 'Variant': 7}),
        'PassiveSkillTreeUIArt': rows({'Id': 'Atlas', 'GroupBackgroundSmall': 'S', 'GroupBackgroundMedium': 'M',
                                       'GroupBackgroundLarge': 'L', 'GroupBackgroundSmallBlank': 'SB',
                                       'GroupBackgroundMediumBlank': 'MB', 'GroupBackgroundLargeBlank': 'LB', 'Glow': 'G',
                                       'PassiveFrame': 0, 'NotableFrame': 0, 'KeystoneFrame': 0, 'AscendancyStart': 0}),
        'PassiveSkillTreeNodeFrameArt': rows({'Normal': 'N', 'CanAllocate': 'C', 'Active': 'A'}),
    }


NAMES_RU = {'AtlasGenericStart': '', 'WhiteStrongboxSmall': 'Ценные тайники', 'YellowRareNotable': 'Немезида',
            'WhiteStrongboxMultichoice_': 'Кредо ремесленника', 'AtlasBreachStart': '', 'AtlasBreachSmall1': 'Шанс Разломов',
            'WhiteStrongboxMultichoiceA_': 'Кредо ремесленника: Сила рук', 'WhiteStrongboxMultichoiceB': 'Кредо: Ловкость'}
ATLAS_CSD = '''include "Data/StatDescriptions/map_stat_descriptions.csd"

description
	1 map_strongbox_chance_+%
	2
		1|# "{0}% increased chance of [Strongbox|Strongboxes]"
		#|-1 "{0}% reduced chance of [Strongbox|Strongboxes]" negate 1
	lang "Russian"
	2
		1|# "{0}% увеличение шанса появления [Strongbox|ларцов]"
		#|-1 "{0}% уменьшение шанса появления ларцов" negate 1

description
	1 map_rare_pack_chance_+%
	1
		# "Rare packs have {0}% increased chance\\nto appear in your Maps"
	lang "Russian"
	1
		# "Редкие группы появляются с увеличенным на {0}% шансом"

description
	2 dummy_display_strongbox_selector map_hidden_quantity_+%
	1
		# # "{1}% increased Quantity of Items in Strongboxes and select an Attribute"
	lang "Russian"
	1
		# # "{1}% увеличение количества предметов в ларцах и выбор характеристики"

description
	1 map_breach_chance_+%
	1
		# "{0}% increased chance of [ContainsBreach|Breaches]"

description
	1 map_zero_stat
	1
		# "This line must not show"
	lang "Russian"
	1
		# "Эта строка не видна"
'''
VARIANT_CSD = '''include "Data/StatDescriptions/atlas_stat_descriptions.csd"

no_description map_hidden_quantity_+%
description
	1 map_strongbox_str
	1
		# "[Strength]"
	lang "Russian"
	1
		# "Сила"

description
	1 map_strongbox_dex
	1
		# "[Dexterity]"
	lang "Russian"
	1
		# "Ловкость"
'''
STAT_CSD = '''description
	1 map_rare_pack_chance_+%
	1
		# "general text loses to the atlas file"
'''


def pack(name, cols, n):
    return {'table': name, 'rows': n, 'columns': cols, 'patch': 'test'}


def write_levels(folder, levels, tables=None):
    """Выгрузка безымянных столбцов PassiveSkills (вид work/dat/tools/steam_columns.py): levels — {Id: уровень}."""
    ps = (tables or sample_tables())['PassiveSkills']
    data = [{'_index': i, 'Id': r['Id'], 'u146': 0, dat_atlas.LEVEL_COLUMN: levels.get(r['Id'], 0)} for i, r in enumerate(ps)]
    (Path(folder) / dat_atlas.UNNAMED).write_bytes(gzip.compress(json.dumps(data).encode('utf-8')))


def write_sample(folder, tables=None, names_ru=None):
    """Папка-образец: таблицы (список строк), граф psg/, dat/ — таблицы на языках и описания свойств."""
    folder = Path(folder)
    tables = tables or sample_tables()
    for name, data in tables.items():
        (folder / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(data).encode('utf-8')))
    graph = folder / dat_atlas.GRAPH
    graph.parent.mkdir(parents=True, exist_ok=True)
    graph.write_bytes(psg_bytes([100, 200], GROUPS))
    dat = folder / 'dat'
    dat.mkdir(exist_ok=True)
    ps = tables['PassiveSkills']
    ru = names_ru or NAMES_RU
    (dat / 'PassiveSkills.json.gz').write_bytes(gzip.compress(json.dumps(pack('PassiveSkills', {
        'Id': [r['Id'] for r in ps], 'Name': {'en': [r['Name'] for r in ps], 'ru': [ru.get(r['Id'], '') for r in ps]},
        'PassiveSkillGraphId': [r['PassiveSkillGraphId'] for r in ps]}, len(ps)), ensure_ascii=False).encode('utf-8')))
    cs = tables['ClientStrings']
    (dat / 'ClientStrings.json.gz').write_bytes(gzip.compress(json.dumps(pack('ClientStrings', {
        'Id': [r['Id'] for r in cs], 'Text': {'en': [r['Text'] for r in cs], 'ru': [
            'Требует завершения Горящего монолита', 'Действует на области <rgb(219,217,206)>{{{0}+ уровня}}']}}, len(cs)),
        ensure_ascii=False).encode('utf-8')))
    for name, text in (('atlas_stat_descriptions.csd', ATLAS_CSD), ('atlas_variant_stat_descriptions.csd', VARIANT_CSD),
                       ('stat_descriptions.csd', STAT_CSD)):
        (dat / (name + '.gz')).write_bytes(gzip.compress(text.encode('utf-16')))
    return folder


# прежний atlas-ru.json (карточки 0.5.5) и дерево, под которое он собран: уровень области — только у того же id с тем же
# названием; узел 1.0 с прежним названием (YellowRareNotable носит название прежнего AtlasRareNotable1) его не получает
REF = {'trees': {'AtlasGenericStart': 'Атлас', 'AtlasBreachStart': 'Разлом'},
       'nodes': {'Nemesis': {'when': ['Действует на области 70+ уровня'], 'text': ['x'], 'count': 1},
                 'Breach Chance': {'when': ['Действует на области 75+ уровня'], 'text': ['y'], 'count': 1}}}
REF_TREE = {'passives': {'1': {'id': 'AtlasRareNotable1', 'name': 'Nemesis'}, '2': {'id': 'AtlasBreachSmall1', 'name': 'Breach Chance'}}}


class SampleTables(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = write_sample(self.tmp.name)
        (self.dir / 'ref-tree.json').write_text(json.dumps(REF_TREE), encoding='utf-8')
        (self.dir / 'ref.json').write_text(json.dumps(REF, ensure_ascii=False), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def build(self):
        return dat_atlas.build_all(self.dir, self.dir, self.dir / 'ref.json', self.dir / 'ref-tree.json')

    def test_psg_reader_checks_itself(self):
        g = dat_atlas.read_psg(self.dir / dat_atlas.GRAPH)
        self.assertEqual((g['version'], g['orbits'], g['roots'], len(g['groups'])), (3, ORBITS, [100, 200], 4))
        self.assertEqual(g['nodes'][102], {'group': 1, 'orbit': 2, 'pos': 6, 'conns': [(103, dat_atlas.NO_ORBIT)]})
        self.assertEqual(dat_atlas.trees_of(g), {100: 0, 101: 0, 102: 0, 103: 0, 200: 1, 201: 1})
        raw = (self.dir / dat_atlas.GRAPH).read_bytes()
        for bad in (raw + b'\0', raw[:-3]):
            (self.dir / 'bad.psg').write_bytes(bad)
            with self.assertRaises(dat_atlas.AtlasError):
                dat_atlas.read_psg(self.dir / 'bad.psg')
        (self.dir / 'bad.psg').write_bytes(psg_bytes([1], [(0.0, 0.0, [(1, 12, 0, [])])]))    # орбиты 12 нет
        with self.assertRaises(dat_atlas.AtlasError):
            dat_atlas.read_psg(self.dir / 'bad.psg')

    def test_descriptions_in_every_language(self):
        blocks, hidden = dat_atlas.parse_descriptions(ATLAS_CSD)
        self.assertEqual([b[0] for b in blocks][:3], [('map_strongbox_chance_+%',), ('map_rare_pack_chance_+%',),
                                                      ('dummy_display_strongbox_selector', 'map_hidden_quantity_+%')])
        self.assertEqual(hidden, set())
        descs = {'atlas_stat_descriptions.csd': (blocks, hidden)}
        en, ru = dat_atlas.lookup(descs, ['atlas_stat_descriptions.csd'], 'en'), dat_atlas.lookup(descs, ['atlas_stat_descriptions.csd'], 'ru')
        self.assertEqual(dat_atlas.render(['map_strongbox_chance_+%'], [-30], en), ['30% reduced chance of [Strongbox|Strongboxes]'])
        self.assertEqual(dat_atlas.render(['map_strongbox_chance_+%'], [300], ru), ['300% увеличение шанса появления [Strongbox|ларцов]'])
        self.assertEqual(dat_atlas.render(['map_breach_chance_+%'], [10], ru), ['10% increased chance of [ContainsBreach|Breaches]'])
        self.assertEqual(dat_atlas.render(['map_zero_stat', 'map_breach_chance_+%'], [0, 5], en),     # число 0 — строки нет
                         ['5% increased chance of [ContainsBreach|Breaches]'])
        self.assertEqual(dat_atlas.render(['map_rare_pack_chance_+%'], [25], en), ['Rare packs have 25% increased chance\nto appear in your Maps'])
        self.assertEqual(dat_atlas.render(['unknown_stat'], [5], en), [])                           # описания нет — строки нет
        two = dat_atlas.render(['dummy_display_strongbox_selector', 'map_hidden_quantity_+%'], [1, 20], en)
        self.assertEqual(two, ['20% increased Quantity of Items in Strongboxes and select an Attribute'])
        # no_description файла вариантов прячет свойство у варианта
        vblocks, vhidden = dat_atlas.parse_descriptions(VARIANT_CSD)
        self.assertEqual(vhidden, {'map_hidden_quantity_+%'})
        both = {'atlas_variant_stat_descriptions.csd': (vblocks, vhidden), 'atlas_stat_descriptions.csd': (blocks, hidden)}
        opt = dat_atlas.lookup(both, dat_atlas.OPTION_DESCS, 'ru')
        self.assertEqual(dat_atlas.render(['map_strongbox_str', 'map_hidden_quantity_+%'], [1, 20], opt, vhidden), ['Сила'])
        # незнакомый обработчик числа — текста нет (None), а не неверное число
        odd, _ = dat_atlas.parse_descriptions('description\n\t1 s\n\t1\n\t\t# "{0}" frobnicate 1\n')
        self.assertIsNone(dat_atlas.render(['s'], [3], dat_atlas.lookup({'x': (odd, set())}, ['x'], 'en')))
        self.assertEqual(dat_atlas.ui_line('Applies to <rgb(219,217,206)>{{Level {0}+}} Areas', 75), 'Applies to Level 75+ Areas')

    def test_atlas_file_is_the_repoe_shape(self):
        atlas, names, facts = self.build()
        self.assertEqual(sorted(atlas), ['art', 'groups', 'orbit_radii', 'passives', 'roots', 'skills_per_orbit', 'title'])
        self.assertTrue(all(k in atlas for k in refresh.ATLAS_KEYS))
        self.assertEqual((atlas['orbit_radii'], atlas['skills_per_orbit'], atlas['roots']), (list(dat_atlas.ORBIT_RADII), ORBITS, [100, 200]))
        self.assertEqual(atlas['groups'][1], {'flag': 0, 'x': 0.0, 'y': -500.0, 'passives': [
            {'connections': [102], 'hash': 101, 'position_clockwise': 0, 'radius': 2, 'splines': [-2]},
            {'connections': [103], 'hash': 102, 'position_clockwise': 6, 'radius': 2, 'splines': [dat_atlas.NO_ORBIT]}]})
        p = atlas['passives']
        self.assertEqual(sorted(p), ['100', '101', '102', '103', '200', '201'])          # варианты выбора — не узлы дерева
        self.assertEqual(p['103']['stat_text'], ['20% increased Quantity of Items in Strongboxes and select an Attribute'])
        self.assertEqual(p['103']['stats'], {'dummy_display_strongbox_selector': 1, 'map_hidden_quantity_+%': 20})
        self.assertTrue(p['103']['is_keystone'] and p['102']['is_notable'] and p['100']['is_atlas_root'])
        self.assertNotIn('atlas_subtree', p['101'])                                        # основное дерево — без него
        self.assertEqual(p['201']['atlas_subtree'], {'background': 'Art/BreachBG', 'counter': {'x': 0, 'y': 250}, 'id': 'Breach',
                                                     'illustration': {'x': 0, 'y': -710}, 'image': 'Art/BreachActive'})
        self.assertEqual(p['201']['stat_text'], ['10% increased chance of [ContainsBreach|Breaches]'])   # 0 — строки нет
        self.assertEqual(atlas['art']['passive_frame'], {'allocatable': 'C', 'allocated': 'A', 'unallocated': 'N'})
        self.assertEqual(dat_atlas.check_atlas(atlas), [])
        # planner/atlasgeo.py читает его без правок: деревья, виды, места по формуле, дуга с центром в центре группы
        geo = atlasgeo.build(atlas, names)
        self.assertEqual([(t['id'], t['key'], t['name']) for t in geo['trees']],
                         [('AtlasGenericStart', 'Atlas', 'Атлас'), ('AtlasBreachStart', 'Breach', 'Разлом')])
        at = {n[0]: n for n in geo['nodes']}
        g = dat_atlas.read_psg(self.dir / dat_atlas.GRAPH)
        for pid, nid in (('WhiteStrongboxSmall', 101), ('YellowRareNotable', 102), ('AtlasBreachSmall1', 201)):
            x, y = dat_atlas.node_xy(g, nid)
            self.assertEqual(at[pid][1:3], [int(round(x)), int(round(y))])
        self.assertEqual(at['YellowRareNotable'][1:3], [164, -500])
        self.assertEqual((at['WhiteStrongboxMultichoice_'][3], at['AtlasGenericStart'][3], at['AtlasBreachSmall1'][5]), (3, 5, 1))
        ids = [n[0] for n in geo['nodes']]
        arcs = {(ids[e[0]], ids[e[1]]): e[2:] for e in geo['edges']}
        arc = arcs.get(('WhiteStrongboxSmall', 'YellowRareNotable')) or arcs.get(('YellowRareNotable', 'WhiteStrongboxSmall'))
        self.assertEqual(arc, [0, -500])
        self.assertEqual(len(geo['edges']), 4)
        self.assertEqual(sum(1 for e in geo['edges'] if len(e) == 4), 1)          # «без орбиты» и 0 — прямые

    def test_names_file_from_the_game_tables(self):
        atlas, names, facts = self.build()
        self.assertEqual(names['trees'], REF['trees'])
        self.assertEqual(names['names'], {'Breach Chance': 'Шанс Разломов', "Craftsman's Creed": 'Кредо ремесленника',
                                          'Nemesis': 'Немезида', 'Treasured Caches': 'Ценные тайники'})
        card = names['nodes']["Craftsman's Creed"]
        # строка узла, затем по одной строке на вариант: no_description прячет 20% у варианта, разные описания — через « · »
        self.assertEqual(card, {'when': [], 'count': 1, 'text': [
            '20% увеличение количества предметов в ларцах и выбор характеристики', 'Сила',
            'Ловкость · Редкие группы появляются с увеличенным на 25% шансом']})
        self.assertEqual(facts['options'], {'WhiteStrongboxMultichoice_': 2})
        # «Требует» — из таблицы (ClientStrings по Requirement, по-русски); уровень области прежней карточки — только у того
        # же id с тем же названием: у YellowRareNotable (новый id с прежним названием) его нет
        self.assertEqual(names['nodes']['Nemesis']['when'], ['Требует завершения Горящего монолита'])
        self.assertEqual(names['nodes']['Breach Chance']['when'], ['Действует на области 75+ уровня'])
        self.assertEqual(sorted(facts['level_unknown']), ['WhiteStrongboxMultichoice_', 'WhiteStrongboxSmall', 'YellowRareNotable'])
        self.assertEqual(facts['level_known'], ['AtlasBreachSmall1'])
        # перенос строки в описании — две строки, как у английского текста (так их считает planner/atlasgeo.py)
        self.assertEqual(dat_atlas.check_names(names, atlas, facts['options']), [])
        # planner/atlasgeo.py: варианты — по числу вариантов игры, текст и условия — словами клиента
        text = atlasgeo.stats(atlas, names)
        self.assertEqual(text['WhiteStrongboxMultichoice_']['opts'], ['Сила', 'Ловкость · Редкие группы появляются с увеличенным на 25% шансом'])
        self.assertEqual(text['WhiteStrongboxSmall'], {'text': ['300% увеличение шанса появления ларцов']})
        geo = atlasgeo.build(atlas, names)
        node = next(n for n in geo['nodes'] if n[0] == 'YellowRareNotable')
        self.assertEqual([geo['conds'][k] for k in node[6]], ['Требует завершения Горящего монолита'])
        self.assertEqual(geo['ru']['Treasured Caches'], 'Ценные тайники')

    def test_area_level_from_the_table(self):
        """Уровень области — столбец таблицы игры (файл безымянных столбцов): у всех узлов, и новых, и прежних; прежняя
        карточка — только для сверки (у AtlasBreachSmall1 там 75+, в таблице 0 — верна таблица)."""
        write_levels(self.dir, {'YellowRareNotable': 70, 'WhiteStrongboxSmall': 75})
        atlas, names, facts = self.build()
        self.assertEqual(names['nodes']['Nemesis']['when'], ['Действует на области 70+ уровня', 'Требует завершения Горящего монолита'])
        self.assertEqual(names['nodes']['Treasured Caches']['when'], ['Действует на области 75+ уровня'])
        self.assertEqual(names['nodes']['Breach Chance']['when'], [])
        self.assertEqual((facts['level_unknown'], facts['levels']), ([], {'YellowRareNotable': 70, 'WhiteStrongboxSmall': 75}))
        self.assertEqual(facts['level_changed'], {'AtlasBreachSmall1': (['Действует на области 75+ уровня'], [])})
        geo = atlasgeo.build(atlas, names)
        node = next(n for n in geo['nodes'] if n[0] == 'YellowRareNotable')
        self.assertEqual([geo['conds'][k] for k in node[6]], ['Действует на области 70+ уровня', 'Требует завершения Горящего монолита'])
        # файл не от этой таблицы, сдвинутый столбец, столбца нет — отказ; файла нет — уровень из прежней карточки
        for bad in ('order', 'value', 'column'):
            write_levels(self.dir, {'YellowRareNotable': 70})
            data = json.loads(gzip.decompress((self.dir / dat_atlas.UNNAMED).read_bytes()))
            if bad == 'order':
                data[0]['Id'], data[1]['Id'] = data[1]['Id'], data[0]['Id']
            elif bad == 'value':
                data[2][dat_atlas.LEVEL_COLUMN] = 1065353216
            else:
                for r in data:
                    r.pop(dat_atlas.LEVEL_COLUMN)
            (self.dir / dat_atlas.UNNAMED).write_bytes(gzip.compress(json.dumps(data).encode('utf-8')))
            with self.assertRaises(dat_atlas.AtlasError, msg=bad):
                self.build()
        (self.dir / dat_atlas.UNNAMED).unlink()
        _, names, facts = self.build()
        self.assertEqual(names['nodes']['Breach Chance']['when'], ['Действует на области 75+ уровня'])
        self.assertFalse(facts['level_file'])

    def test_option_lines_must_split_like_english(self):
        """Строк узла с выбором по-русски меньше, чем по-английски, — варианты не отделить: отказ (номера вариантов в планах
        иначе сдвинулись бы). Больше — лишние сливаются с последней строкой узла."""
        t = sample_tables()
        write_sample(self.dir, t)
        bad = ATLAS_CSD.replace('"{1}% increased Quantity of Items in Strongboxes and select an Attribute"',
                                '"{1}% increased Quantity\\nof Items in Strongboxes"')
        (self.dir / 'dat' / 'atlas_stat_descriptions.csd.gz').write_bytes(gzip.compress(bad.encode('utf-16')))
        with self.assertRaises(dat_atlas.AtlasError):
            self.build()
        more = ATLAS_CSD.replace('"{1}% увеличение количества предметов в ларцах и выбор характеристики"',
                                 '"{1}% увеличение количества\\nпредметов в ларцах"')
        (self.dir / 'dat' / 'atlas_stat_descriptions.csd.gz').write_bytes(gzip.compress(more.encode('utf-16')))
        atlas, names, facts = self.build()
        self.assertEqual(names['nodes']["Craftsman's Creed"]['text'][0], '20% увеличение количества предметов в ларцах')

    def test_refusals(self):
        t = sample_tables()
        t['PassiveSkills'][1]['Stats'] = [99]                       # ссылка вне таблицы Stats
        write_sample(self.dir, t)
        with self.assertRaises(dat_atlas.AtlasError):
            self.build()
        t = sample_tables()
        t['PassiveSkills'][2]['PassiveSkillGraphId'] = 777          # у узла графа 102 нет строки
        write_sample(self.dir, t)
        with self.assertRaises(dat_atlas.AtlasError):
            self.build()
        t = sample_tables()
        write_sample(self.dir, t)
        data = json.loads(gzip.decompress((self.dir / 'dat' / 'PassiveSkills.json.gz').read_bytes()))
        data['columns']['Id'] = data['columns']['Id'][::-1]         # строки на языках не того порядка
        (self.dir / 'dat' / 'PassiveSkills.json.gz').write_bytes(gzip.compress(json.dumps(data).encode('utf-8')))
        with self.assertRaises(dat_atlas.AtlasError):
            self.build()
        write_sample(self.dir, sample_tables())
        (self.dir / 'Stats.json.gz').unlink()                       # нет таблицы
        with self.assertRaises(dat_atlas.AtlasError):
            self.build()
        write_sample(self.dir, sample_tables())
        (self.dir / dat_atlas.GRAPH).unlink()                       # нет графа
        with self.assertRaises(dat_atlas.AtlasError):
            self.build()

    def test_check_finds_a_broken_tree(self):
        atlas, _, _ = self.build()
        broken = json.loads(json.dumps(atlas))
        broken['groups'][1]['passives'][1]['connections'] = []          # 102 -> 103 оборвана: 103 не достать от корня
        broken['groups'][1]['passives'][1]['splines'] = []
        broken['groups'][3]['passives'][1]['connections'].append(101)    # дерево Разлома связано с основным
        broken['groups'][3]['passives'][1]['splines'].append(0)
        found = dat_atlas.check_atlas(broken)
        self.assertTrue(any('не дойти' in f and 'WhiteStrongboxMultichoice_' in f for f in found), found)
        self.assertTrue(any('деревья соединены' in f and 'AtlasBreachStart' in f for f in found), found)

    def test_sources_and_cli(self):
        out = self.dir / 'out'
        got = dat_atlas.sources_from_dat(self.dir, out, self.dir, self.dir / 'ref.json', self.dir / 'ref-tree.json')
        self.assertEqual((got['nodes'], got['trees'], sorted(got['files'])), (6, 2, ['Atlas.min.json', 'atlas-ru.json']))
        self.assertEqual(got['files']['Atlas.min.json'][0], (out / 'Atlas.min.json').stat().st_size)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = dat_atlas.main(['--tables', str(self.dir), '--lang', str(self.dir), '--out', str(out), '--names-ref',
                                   str(self.dir / 'ref.json'), '--ref-tree', str(self.dir / 'ref-tree.json')])
        self.assertEqual(code, dat_atlas.OK, buf.getvalue())
        self.assertIn('узлов: 6', buf.getvalue())
        (self.dir / dat_atlas.GRAPH).unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(dat_atlas.main(['--tables', str(self.dir), '--lang', str(self.dir), '--out', str(out)]), dat_atlas.REFUSED)


@unittest.skipUnless((TABLES_10 / dat_atlas.GRAPH).is_file() and (TABLES_10 / 'PassiveSkills.json.gz').is_file()
                     and (LANG_10 / 'dat' / 'PassiveSkills.json.gz').is_file(), 'нет таблиц и графа игры 1.0.0.2')
class RealTables10(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.atlas, cls.names, cls.facts = dat_atlas.build_all(TABLES_10, LANG_10)
        cls.graph = dat_atlas.read_psg(TABLES_10 / dat_atlas.GRAPH)

    def test_tree_of_1_0(self):
        g = self.graph
        self.assertEqual((len(g['roots']), len(g['groups']), len(g['nodes']), sum(len(n['conns']) for n in g['nodes'].values())),
                         (7, 212, 281, 300))
        sizes = [sum(1 for v in dat_atlas.trees_of(g).values() if v == k) for k in range(7)]
        self.assertEqual(sizes, [81, 37, 33, 32, 36, 37, 25])
        geo = atlasgeo.build(self.atlas, self.names)
        kinds = [sum(1 for n in geo['nodes'] if n[3] == k) for k in (0, 2, 3, 5)]
        self.assertEqual((len(geo['nodes']), kinds, len(geo['edges']), sum(1 for e in geo['edges'] if len(e) == 4)),
                         (281, [102, 125, 47, 7], 300, 94))
        self.assertEqual([t['key'] for t in geo['trees']], ['Atlas', 'Ritual', 'Breach', 'Delirium', 'Abyss', 'Incursion', 'Expedition'])
        self.assertEqual(sum(1 for n in geo['nodes'] if n[4] and n[4] in geo['ru']), 274)      # русские названия у всех
        self.assertEqual((len(self.facts['options']), sum(self.facts['options'].values()), len(self.facts['requirement'])),
                         (47, 151, 89))
        self.assertEqual(dat_atlas.check_atlas(self.atlas), [])

    def test_choice_options_are_the_games(self):
        """Варианты — строки PassiveSkillVariants: у «Shape the Chains» их три (в карточке poe2db было 4 строки, одна —
        вторая строка варианта «Bolster Strength»)."""
        text = atlasgeo.stats(self.atlas, self.names)
        self.assertEqual(text['AtlasBreachNotable6']['opts'], [
            '30% увеличение эффективности редких монстров Разлома',
            '20% уменьшение размера групп монстров в Разломах · 20% увеличение эффективности монстров Разлома',
            '15% увеличение размера групп монстров в Разломах'])
        self.assertEqual(text['YellowLeagueWeightingMultichoice_']['opts'][:2], ['Ларцы', 'Алтари'])

    @unittest.skipUnless((TABLES_10 / dat_atlas.UNNAMED).is_file() and (REPOE_05 / 'Atlas.min.json').is_file()
                         and dat_atlas.NAMES_REF.is_file(), 'нет выгрузки безымянных столбцов PassiveSkills 1.0.0.2')
    def test_area_level_column(self):
        """Столбец LEVEL_COLUMN — уровень области: у 432 из 436 прежних узлов, чей уровень знала карточка poe2db 0.5.5
        (прежние узлы в таблице 1.0 остались), то же число; не так — только 4 узла уникальных карт (в 1.0 у них и «Требует»
        другое). В дереве 1.0: 70+ — у 18 узлов, 75+ — у 30."""
        self.assertTrue(self.facts['level_file'])
        self.assertEqual(sorted(collections.Counter(self.facts['levels'].values()).items()), [(70, 18), (75, 30)])
        self.assertEqual(sorted(self.facts['level_changed']), ['AtlasUniqueNotable1', 'AtlasUniqueNotable2', 'AtlasUniqueNotable3_',
                                                                'AtlasUniqueNotable4'])
        t = dat_atlas.read_tables(TABLES_10, art=False)
        levels = dat_atlas.read_levels(TABLES_10, t)
        at = {r['Id']: levels[i] for i, r in enumerate(t['PassiveSkills'])}
        cards = json.loads(dat_atlas.NAMES_REF.read_text(encoding='utf-8'))['nodes']
        old = json.loads((REPOE_05 / 'Atlas.min.json').read_text(encoding='utf-8'))
        by_name = collections.defaultdict(list)
        for p in old['passives'].values():
            if isinstance(p, dict) and p.get('name'):
                by_name[p['name']].append(p['id'])
        known = {}
        for name, card in cards.items():
            pairs = ([(i, card.get('when') or []) for i in by_name.get(name, [])] if card.get('count', 1) <= 1
                     else list((card.get('ids') or {}).items()))
            for i, when in pairs:
                lv = [int(w.split()[3].rstrip('+')) for w in when if w.startswith(dat_atlas.LEVEL_WORD)]
                known[i] = lv[0] if lv else 0
        same = [i for i in known if i in at and at[i] == known[i]]
        odd = sorted(i for i in known if i in at and at[i] != known[i])
        self.assertEqual((len(same), odd), (432, ['AtlasUniqueNotable1', 'AtlasUniqueNotable2', 'AtlasUniqueNotable3_',
                                                  'AtlasUniqueNotable4']))
        self.assertEqual(self.names['nodes']['Gift of the Cleansed']['when'],
                         ['Действует на области 75+ уровня', 'Требует завершения Горящего монолита'])

    @unittest.skipUnless((REPOE_05 / 'Atlas.min.json').is_file() and OLD_GEO.is_file(), 'нет выгрузки repoe-fork 0.5.5.10')
    def test_mechanic_trees_are_those_of_0_5_5(self):
        """205 узлов, что остались с 0.5.5. Деревья механик (200 узлов): орбита, место и связи — те же, что у repoe-fork
        0.5.5.10, каждое дерево сдвинуто целиком (одним смещением). В основном дереве остались корень и четыре узла
        уникальных карт — они стоят по-новому."""
        old = json.loads((REPOE_05 / 'Atlas.min.json').read_text(encoding='utf-8'))
        rp = {n['hash']: (g, n) for g in old['groups'] for n in g['passives']}
        rows = dat_atlas.graph_rows(self.graph, dat_atlas.read_tables(TABLES_10, art=False))
        tree = dat_atlas.trees_of(self.graph)
        kept, shift, links_old, links_new = 0, {}, set(), set()
        for nid, p in self.graph['nodes'].items():
            if nid not in rp:
                continue
            kept += 1
            if tree[nid] == 0:
                continue
            g, n = rp[nid]
            pg = self.graph['groups'][p['group']]
            self.assertEqual((n['radius'], n['position_clockwise']), (p['orbit'], p['pos']), rows[nid]['Id'])
            shift.setdefault(tree[nid], set()).add((round(pg['x'] - g['x']), round(pg['y'] - g['y'])))
            links_new.update((frozenset((nid, c)), abs(o)) for c, o in p['conns'])
            links_old.update((frozenset((nid, c)), abs(o)) for c, o in zip(n['connections'], n['splines']))
        self.assertEqual(kept, 205)
        self.assertEqual(sorted(len(s) for s in shift.values()), [1] * 6)
        self.assertEqual({k for k, _ in links_new}, {k for k, _ in links_old})
        self.assertEqual(links_new, links_old)

    @unittest.skipUnless((REPOE_05 / 'dat' / 'atlas_stat_descriptions.csd.gz').is_file(), 'нет описаний свойств 0.5.5.10')
    def test_text_is_repoe_stat_text(self):
        """Строки по описаниям 0.5.5.10 — те же, что stat_text repoe-fork 0.5.5.10, у всех узлов, чьи свойства в таблице 1.0
        те же."""
        old = json.loads((REPOE_05 / 'Atlas.min.json').read_text(encoding='utf-8'))
        t = dat_atlas.read_tables(TABLES_10, art=False)
        by = {r['Id']: r for r in t['PassiveSkills']}
        desc = dat_atlas.lookup(dat_atlas.read_descriptions(REPOE_05), dat_atlas.NODE_DESCS, 'en')
        same = 0
        for p in old['passives'].values():
            r = by.get(p['id'])
            if r is None:
                continue
            ids, vals = dat_atlas.node_stats(r, t)
            if dict(zip(ids, vals)) != p['stats']:
                continue
            self.assertEqual(dat_atlas.render(ids, vals, desc), p['stat_text'], p['id'])
            same += 1
        self.assertGreaterEqual(same, 572)


@unittest.skipUnless(GGG.is_file() and HERO_TABLES, 'нет выгрузки GGG или графа дерева героя')
class HeroTreeTest(unittest.TestCase):
    def test_geometry_on_the_hero_tree(self):
        """Разбор .psg и формулы planner/atlasgeo.py на дереве героя дают координаты и центры дуг GGG: все узлы, все дуги,
        кроме двух полуокружностей (хорда = диаметр: центр — середина хорды, GGG считает его в 32-битных числах)."""
        ggg = json.loads(GGG.read_text(encoding='utf-8'))
        # GGG обновляет выгрузку не с каждым обновлением игры, а узлы сдвигаются: граф нужен той версии, с которой она снята
        checks = {t: dat_atlas.hero_check(dat_atlas.read_psg(t / dat_atlas.HERO_GRAPH), ggg) for t in HERO_TABLES}
        tables = min(checks, key=lambda t: sum(len(checks[t][k]) for k in ('node_bad', 'link_bad', 'group_bad', 'only_ggg')))
        hero, r = dat_atlas.read_psg(tables / dat_atlas.HERO_GRAPH), checks[tables]
        self.assertGreater(r['nodes'], 5000)
        self.assertEqual((r['node_bad'], r['link_bad'], r['group_bad'], r['only_ggg']), ([], [], [], []))
        self.assertGreater(r['arcs'], 1900)
        self.assertLessEqual(len(r['arc_bad']), 2)
        for a, b, orbit, ours, theirs, chord, diameter in r['arc_bad']:
            self.assertEqual(chord, diameter)
            self.assertLess(math.dist(ours, theirs), 0.2)
        p = dat_atlas.hero_pipeline(hero, dat_atlas.read_tables(tables, art=False), ggg)
        self.assertEqual((p['node_bad'], p['arc_bad']), ([], []))
        self.assertGreater(p['nodes'], 5000)
        # радиусы repoe-fork (прежний Atlas.min.json) дерево героя не дают
        old = dat_atlas.hero_check(hero, ggg, radii=(0, 82, 162, 335, 493, 662, 846, 251, 1080, 1332))
        self.assertGreater(len(old['node_bad']), 1000)


if __name__ == '__main__':
    unittest.main()
