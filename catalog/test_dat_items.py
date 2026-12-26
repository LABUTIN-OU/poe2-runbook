# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки catalog/dat_items.py: базы, классы, вставки и уникальные из таблиц игры в виде base_items.json,
item_classes.json, augments.json и uniques.json выгрузки repoe-fork.

    python -X utf8 -m unittest catalog.test_dat_items

Маленькие таблицы-образцы, шаблоны предметов (.it) и описания свойств — в самом тесте; их файлы читают настоящие сборщик
каталога (build_bases, build_augments, build_uniques, build_class_names) и проверка формата refresh.check_shape. Есть
таблицы игры 1.0.0.2 (work/dat/1.0.0.2, шаблоны — work/dat/1.0.0.2/it) — проверка на них и сверка с выгрузкой repoe-fork
0.5.5.10 по базам, что есть в обеих.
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
import dat_items  # noqa: E402
import refresh  # noqa: E402

TABLES_10 = ROOT / 'work' / 'dat' / '1.0.0.2'
TEMPLATES_10 = TABLES_10 / 'it'
DESC_10 = ROOT / 'catalog' / 'sources' / '1.0.0.2' / 'dat' / 'stat_descriptions.csd.gz'
REPOE_05 = ROOT / 'catalog' / 'sources' / '0.5.5.10'

BODY = 'Metadata/Items/Armours/BodyArmours/FourBodyInt1'
WAND = 'Metadata/Items/Weapons/OneHandWeapons/Wands/FourWand1'
RING = 'Metadata/Items/Rings/FourRing1'
GEM = 'Metadata/Items/Gems/SkillGemChaosbolt'
RUNE = 'Metadata/Items/SoulCores/RuneFire'
SHIELD = 'Metadata/Items/Armours/Shields/FourShieldStr1'
COIN = 'Metadata/Items/AssassinCoins/AssassinCoin1'
GIFT = 'Metadata/Items/MicrotransactionCurrency/GiftBox1x1'
CORE = 'Metadata/Items/SoulCores/SoulCoreOdd'


def rows(*items):
    return [dict(r, _index=i) for i, r in enumerate(items)]


def base(i, name, cls, parent, level, tags, dom, art, implicits=()):
    return {'Id': i, 'Name': name, 'ItemClass': cls, 'InheritsFrom': parent, 'DropLevel': level, 'Implicit_Mods': list(implicits),
            'Tags': list(tags), 'ModDomain': dom, 'ItemVisualIdentity': art}


def sample():
    """Таблицы-образцы: нательный доспех на энергощит со штрафом скорости, жезл с умением, кольцо со своим свойством и без
    требований, камень, руна, башенный щит с блоком, монета с новым номером домена, подарочная коробка с меткой, которую
    дают и таблица, и шаблон; руна на три категории, ядро с пределом, отрицательным числом и обработчиком, которого модуль
    не знает; два уникальных."""
    tags = ['default', 'armour', 'body_armour', 'int_armour', 'wand', 'onehand', 'ring', 'gem', 'not_for_sale', 'str_armour']
    stats = ['attack_minimum_added_fire_damage', 'attack_maximum_added_fire_damage', 'base_fire_damage_resistance_%',
             'life_regeneration_rate_per_minute_%', 'stun_threshold_+%', 'weird_stat', 'local_flag_stat', 'no_text_stat']
    return {
        'Tags': rows(*({'Id': t} for t in tags)),
        'Stats': rows(*({'Id': s} for s in stats)),
        'Mods': rows({'Id': 'RingImplicitLife1'}, {'Id': 'Unused1'}),
        'ItemClasses': rows({'Id': 'Body Armour', 'Name': 'Body Armours'}, {'Id': 'Wand', 'Name': 'Wands'},
                            {'Id': 'Ring', 'Name': 'Rings'}, {'Id': 'Active Skill Gem', 'Name': 'Skill Gems'},
                            {'Id': 'SoulCore', 'Name': 'Augment'}, {'Id': 'TowerShield', 'Name': 'Tower Shields'},
                            {'Id': 'AssassinCoin', 'Name': 'Coin'}, {'Id': 'Microtransaction', 'Name': ''}),
        'ItemVisualIdentity': rows(*({'Id': 'v%d' % k, 'DDSFile': 'Art/2DItems/Thing%d.dds' % k} for k in range(9))),
        'BaseItemTypes': rows(
            base(BODY, 'Tattered Robe', 0, 'Metadata/Items/Armours/BodyArmours/AbstractBodyArmour', 1, [3], 1, 0),
            base(WAND, 'Withered Wand', 1, 'Metadata/Items/Wands/AbstractWand', 1, [], 1, 1),
            base(RING, 'Iron Ring', 2, 'Metadata/Items/Rings/AbstractRing', 8, [], 1, 2, [0]),
            base(GEM, 'Chaos Bolt', 3, 'Metadata/Items/Gems/ActiveSkillGem', 1, [], 41, 3),
            base(RUNE, 'Desert Rune', 4, 'Metadata/Items/SoulCores/AbstractSoulCore', 31, [], 41, 4),
            base(SHIELD, 'Splintered Tower Shield', 5, 'Metadata/Items/Armours/Shields/AbstractTowerShield', 1, [9], 1, 5),
            base(COIN, "Prospero's Coin", 6, 'Metadata/Items/AssassinCoins/Coin', 1, [], 40, None),
            base(GIFT, 'Gift Box', 7, 'Metadata/Items/MicrotransactionCurrency/AbstractGift', 1, [8], 41, 6),
            base(CORE, 'Odd Core', 4, 'Metadata/Items/SoulCores/AbstractSoulCore', 60, [], 41, 7)),
        'AttributeRequirements': rows({'BaseItemType': 0, 'ReqStr': 0, 'ReqDex': 0, 'ReqInt': 6},
                                      {'BaseItemType': 1, 'ReqStr': 0, 'ReqDex': 0, 'ReqInt': 0},
                                      {'BaseItemType': 5, 'ReqStr': 7, 'ReqDex': 0, 'ReqInt': 0}),
        'ArmourTypes': rows({'BaseItemType': 0, 'Armour': 0, 'Evasion': 0, 'EnergyShield': 28, 'IncreasedMovementSpeed': -300, 'Ward': 0},
                            {'BaseItemType': 5, 'Armour': 16, 'Evasion': 0, 'EnergyShield': 0, 'IncreasedMovementSpeed': 0, 'Ward': 9}),
        'ShieldTypes': rows({'BaseItemType': 5, 'Block': 25}),
        'SkillGems': rows({'BaseItemType': 3}),
        'ItemInherentSkills': rows({'BaseItemType': 1, 'SkillsGranted': [0]}),
        'SoulCoreTypes': rows({'Id': 'Rune'}, {'Id': 'SoulCore'}),
        'SoulCoreLimits': rows({'Id': 'GenericLimit1', 'Limit': 1, 'Text': ''},
                               {'Id': 'AncientAugment', 'Limit': 1, 'Text': '{0} [Ancient|Ancient Augment]'}),
        'SoulCoreStatCategories': rows({'Id': 'Martial Weapon'}, {'Id': 'Armour'}, {'Id': 'Wand or Staff'}, {'Id': 'Helmet'},
                                       {'Id': 'Boots'}),
        'SoulCores': rows({'BaseItemType': 4, 'RequiredLevel': 0, 'Limit': None, 'Type': 0},
                          {'BaseItemType': 8, 'RequiredLevel': 60, 'Limit': 1, 'Type': 1}),
        'SoulCoreStats': rows(
            {'SoulCore': 0, 'StatCategory': 0, 'Stats': [0, 1], 'StatsValues': [7, 11]},
            {'SoulCore': 0, 'StatCategory': 1, 'Stats': [2], 'StatsValues': [12]},
            {'SoulCore': 0, 'StatCategory': 2, 'Stats': [3], 'StatsValues': [27]},
            {'SoulCore': 1, 'StatCategory': 3, 'Stats': [4, 7], 'StatsValues': [-10, 5]},
            {'SoulCore': 1, 'StatCategory': 1, 'Stats': [5], 'StatsValues': [3]},
            {'SoulCore': 1, 'StatCategory': 4, 'Stats': [6], 'StatsValues': [1]},
            {'SoulCore': 1, 'StatCategory': 0, 'Stats': [], 'StatsValues': []}),
        # Text2 — название, которое показывает игра; пустое — берётся Text
        'Words': rows({'Text': 'Astramentiss', 'Text2': 'Astramentis'}, {'Text': 'Rise of the Phoenix', 'Text2': ''}),
        'UniqueStashTypes': rows({'Id': 'Amulet'}, {'Id': 'Shield'}),
        'UniqueStashLayout': rows({'WordsKey': 0, 'ItemVisualIdentityKey': 8, 'UniqueStashTypesKey': 0, 'IsAlternateArt': False},
                                  {'WordsKey': 1, 'ItemVisualIdentityKey': 5, 'UniqueStashTypesKey': 1, 'IsAlternateArt': True}),
    }


TEMPLATES = {
    'Metadata/Items/Item.it': 'version 2\nabstract\n\nBase\n{\n\ttag = "default"\n\tdescription_text = "{0} x"\n}\n',
    'Metadata/Items/Armours/AbstractArmour.it':
        'version 2\nextends "Metadata/Items/Item"\n\nBase\n{\n\ttag = "armour"\n}\n\nSockets\n{\n\ttag = "not_a_tag"\n}\n',
    'Metadata/Items/Armours/BodyArmours/AbstractBodyArmour.it':
        'version 2\nextends "Metadata/Items/Armours/AbstractArmour"\n\nBase {\n\ttag = "body_armour" // родовая метка\n}\n',
    'Metadata/Items/Armours/Shields/AbstractTowerShield.it':
        'version 2\nextends "Metadata/Items/Armours/AbstractArmour"\nBase\n{\n\ttag = "shield"\n}\n',
    'Metadata/Items/Wands/AbstractWand.it': 'version 2\nextends "Metadata/Items/Item"\nBase\n{\n\ttag = "wand"\n\ttag = "onehand"\n}\n',
    'Metadata/Items/Rings/AbstractRing.it': 'version 2\nextends "Metadata/Items/Item"\nBase\n{\n\ttag = "ring"\n}\n',
    'Metadata/Items/Gems/ActiveSkillGem.it': 'version 2\nextends "Metadata/Items/Item"\nBase\n{\n\ttag = "gem"\n}\n',
    'Metadata/Items/SoulCores/AbstractSoulCore.it': 'version 2\nextends "Metadata/Items/Item"\n',
    'Metadata/Items/AssassinCoins/Coin.it': 'version 2\nextends "Metadata/Items/Item"\n',
    'Metadata/Items/MicrotransactionCurrency/AbstractGift.it':
        'version 2\nextends "Metadata/Items/Item"\nBase\n{\n\ttag = "not_for_sale"\n}\n',
}

DESCRIPTIONS = '''no_description dummy_stat
description
\t2 attack_minimum_added_fire_damage attack_maximum_added_fire_damage
\t1
\t\t# # "Adds {0} to {1} [Fire] damage to [Attack|Attacks]"
\tlang "Russian"
\t1
\t\t# # "Добавляет от {0} до {1} урона от [Fire|огня] к [Attack|атакам]"
description
\t1 base_fire_damage_resistance_%
\t1
\t\t# "{0:+d}% to [Fire] Resistance"
description
\t1 life_regeneration_rate_per_minute_%
\t2
\t\t1|# "Regenerate {0}% of maximum Life per second" per_minute_to_per_second_2dp_if_required 1
\t\t#|-1 "Regenerate {0}% of maximum Life per second" per_minute_to_per_second_2dp_if_required 1
description
\t1 stun_threshold_+%
\t2
\t\t1|# "{0}% increased Stun Threshold"
\t\t#|-1 "{0}% reduced Stun Threshold" negate 1 canonical_line
description
\t1 weird_stat
\t1
\t\t# "{0} weird things" passive_hash 1
description
\t1 local_flag_stat
\t2
\t\t# table_only "Table text@{0}"
\t\t# "Flag line\\nsecond line"
'''

# прежний base_items.json (repoe-fork): по нему номера доменов получают имена
REF = {BODY: {'domain': 'item'}, WAND: {'domain': 'item'}, GEM: {'domain': 'undefined'}}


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


def put_templates(folder, utf16=('Metadata/Items/Item.it',)):
    """Шаблоны предметов в папку <folder>/it/… — как в игре (часть — в UTF-16 с меткой порядка байт)."""
    for rel, text in TEMPLATES.items():
        path = Path(folder) / 'it' / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode('utf-16') if rel in utf16 else text.encode('utf-8'))


def put_descriptions(folder):
    """Описания свойств — как файл игры: stat_descriptions.csd в UTF-16, сжатый (catalog/dat_pack.py)."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / 'stat_descriptions.csd.gz').write_bytes(gzip.compress(DESCRIPTIONS.encode('utf-16')))


def make(folder, tables=None):
    put_rows(folder, tables or sample())
    put_templates(folder)
    put_descriptions(folder)


class Pieces(unittest.TestCase):
    def test_template(self):
        """Шаблон: extends и метки только раздела Base; скобка на строке раздела; комментарии; кавычки со скобками."""
        t = dat_items.parse_template(TEMPLATES['Metadata/Items/Armours/AbstractArmour.it'])
        self.assertEqual(t, {'extends': ['Metadata/Items/Item'], 'tags': ['armour']})
        t = dat_items.parse_template(TEMPLATES['Metadata/Items/Armours/BodyArmours/AbstractBodyArmour.it'])
        self.assertEqual(t['tags'], ['body_armour'])
        self.assertEqual(dat_items.parse_template(TEMPLATES['Metadata/Items/Item.it']), {'extends': [], 'tags': ['default']})
        with tempfile.TemporaryDirectory() as tmp:
            put_templates(tmp)
            tpl = dat_items.read_templates(Path(tmp) / 'it')
            self.assertEqual(dat_items.template_tags('Metadata/Items/Armours/BodyArmours/AbstractBodyArmour', tpl),
                             ['body_armour', 'armour', 'default'])
            self.assertEqual(dat_items.template_tags('metadata/items/wands/abstractwand', tpl), ['wand', 'onehand', 'default'])
            with self.assertRaises(dat_items.ItemsError):
                dat_items.template_tags('Metadata/Items/Nothing/Here', tpl)
        loop = {'a': {'extends': ['b'], 'tags': []}, 'b': {'extends': ['a'], 'tags': []}}
        with self.assertRaises(dat_items.ItemsError) as e:
            dat_items.template_tags('a', loop)
        self.assertIn('цикл', str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            # .ot — когда .it по этому пути нет; есть оба — .it; сжатый .it.gz — тоже шаблон
            root = Path(tmp) / 'Metadata' / 'Items'
            root.mkdir(parents=True)
            (root / 'Item.ot').write_text('Base\n{\n\ttag = "default"\n}\n', encoding='utf-8')
            (root / 'Ring.it').write_text('extends "Metadata/Items/Item"\nBase\n{\n\ttag = "ring"\n}\n', encoding='utf-8')
            (root / 'Ring.ot').write_text('Base\n{\n\ttag = "wrong"\n}\n', encoding='utf-8')
            (root / 'Belt.it.gz').write_bytes(gzip.compress(b'extends "Metadata/Items/Item"\nBase\n{\n\ttag = "belt"\n}\n'))
            tpl = dat_items.read_templates(tmp)
            self.assertEqual(sorted(tpl), ['metadata/items/belt', 'metadata/items/item', 'metadata/items/ring'])
            self.assertEqual(dat_items.template_tags('Metadata/Items/Ring', tpl), ['ring', 'default'])
            self.assertEqual(dat_items.template_tags('Metadata/Items/Belt', tpl), ['belt', 'default'])

    def test_descriptions(self):
        """Описание: вариант по условиям на числа, обработчики, знак, пропуск table_only, перевод строки, незнакомый
        обработчик — None, нет варианта — пустая строка."""
        d = dat_items.parse_descriptions(DESCRIPTIONS)
        text = lambda ids, vals: dat_items.stat_text(ids, vals, d)  # noqa: E731
        self.assertEqual(text(['attack_minimum_added_fire_damage', 'attack_maximum_added_fire_damage'], [7, 11]),
                         ['Adds 7 to 11 [Fire] damage to [Attack|Attacks]'])
        self.assertEqual(text(['base_fire_damage_resistance_%'], [12]), ['+12% to [Fire] Resistance'])
        self.assertEqual(text(['base_fire_damage_resistance_%'], [-5]), ['-5% to [Fire] Resistance'])
        self.assertEqual(text(['life_regeneration_rate_per_minute_%'], [27]), ['Regenerate 0.45% of maximum Life per second'])
        self.assertEqual(text(['life_regeneration_rate_per_minute_%'], [60]), ['Regenerate 1% of maximum Life per second'])
        self.assertEqual(text(['stun_threshold_+%'], [-10]), ['10% reduced Stun Threshold'])
        self.assertEqual(text(['stun_threshold_+%'], [15]), ['15% increased Stun Threshold'])
        self.assertEqual(text(['stun_threshold_+%'], [0]), [])                        # ни один вариант не подошёл
        self.assertEqual(text(['local_flag_stat'], [1]), ['Flag line\nsecond line'])
        self.assertEqual(text(['no_text_stat', 'base_fire_damage_resistance_%'], [1, 3]), ['+3% to [Fire] Resistance'])
        self.assertIsNone(text(['weird_stat'], [3]))
        # одна из пары: второе число — 0
        self.assertEqual(text(['attack_maximum_added_fire_damage'], [4]), ['Adds 0 to 4 [Fire] damage to [Attack|Attacks]'])


class SampleTables(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        make(self.tmp.name)
        self.files, self.notes = dat_items.items_from_dat(self.tmp.name, ref=REF)

    def tearDown(self):
        self.tmp.cleanup()

    def test_base_fields(self):
        """Поля базы — столбцы BaseItemTypes, ItemClasses, Tags и шаблоны, Mods, AttributeRequirements, ArmourTypes,
        ShieldTypes, ItemInherentSkills, ItemVisualIdentity; записи — все строки по порядку."""
        b = self.files['base_items.json']
        self.assertEqual(list(b), [BODY, WAND, RING, GEM, RUNE, SHIELD, COIN, GIFT, CORE])
        self.assertEqual(b[BODY], {
            'domain': 'item', 'drop_level': 1, 'implicits': [], 'item_class': 'Body Armour', 'name': 'Tattered Robe',
            'properties': {'energy_shield': {'max': 28, 'min': 28}, 'movement_speed': -300},
            'requirements': {'dexterity': 0, 'intelligence': 6, 'level': 1, 'strength': 0}, 'skills_granted': None,
            'tags': ['int_armour', 'body_armour', 'armour', 'default'],
            'visual_identity': {'dds_file': 'Art/2DItems/Thing0.dds'}})
        self.assertEqual(b[WAND]['skills_granted'], [GEM])
        self.assertEqual(b[WAND]['tags'], ['wand', 'onehand', 'default'])
        self.assertEqual((b[RING]['requirements'], b[RING]['implicits'], b[RING]['properties']), (None, ['RingImplicitLife1'], {}))
        self.assertEqual(b[SHIELD]['properties'], {'armour': {'max': 16, 'min': 16}, 'ward': {'max': 9, 'min': 9}, 'block': 25})
        self.assertEqual(b[SHIELD]['tags'], ['str_armour', 'shield', 'armour', 'default'])
        self.assertEqual(b[GIFT]['tags'], ['not_for_sale', 'not_for_sale', 'default'])   # своя и шаблона — как у repoe-fork
        self.assertEqual(b[GEM]['domain'], 'undefined')
        self.assertEqual(b[RUNE]['domain'], 'undefined')                         # номер 41 назван по камню
        self.assertEqual((b[COIN]['domain'], b[COIN]['visual_identity']), ('40', None))
        self.assertTrue(any('ModDomain 40 без имени' in n for n in self.notes))
        for rec in b.values():
            self.assertNotIn('release_state', rec)


    def test_skill_shown_by_the_base_own_property(self):
        """Игра 1.0: умение базы щита показано её собственным свойством-показом, строки ItemInherentSkills у неё нет —
        камень идёт в skills_granted по правилу DISPLAY_SKILLS (Mods.Id свойства -> BaseItemTypes.Id камня). Камня из
        правила в таблице нет — отказ: правило устарело."""
        rule = dat_items.DISPLAY_SKILLS
        try:
            dat_items.DISPLAY_SKILLS = {'RingImplicitLife1': GEM}
            files, _ = dat_items.items_from_dat(self.tmp.name, ref=REF)
            self.assertEqual(files['base_items.json'][RING]['skills_granted'], [GEM])
            self.assertIsNone(files['base_items.json'][BODY]['skills_granted'])
            self.assertEqual(files['base_items.json'][WAND]['skills_granted'], [GEM])     # строка ItemInherentSkills — как была
            dat_items.DISPLAY_SKILLS = {'RingImplicitLife1': 'Metadata/Items/Gem/Absent'}
            with self.assertRaises(dat_items.ItemsError):
                dat_items.items_from_dat(self.tmp.name, ref=REF)
        finally:
            dat_items.DISPLAY_SKILLS = rule
        self.assertEqual(sorted(rule), ['BucklerImplicitDisplayParry1', 'ShieldImplicitDisplayRaiseShield1'])
    def test_other_files(self):
        """Классы — ItemClasses; вставки — SoulCores, SoulCoreStats и текст по описаниям; уникальные — UniqueStashLayout."""
        self.assertEqual(self.files['item_classes.json']['TowerShield'], {'name': 'Tower Shields'})
        self.assertEqual(len(self.files['item_classes.json']), 8)
        a = self.files['augments.json']
        self.assertEqual(list(a), [RUNE, CORE])
        self.assertEqual(a[RUNE], {'categories': {
            'Martial Weapon': {'stat_text': ['Adds 7 to 11 [Fire] damage to [Attack|Attacks]'],
                               'stats': [{'id': 'attack_minimum_added_fire_damage'}, {'id': 'attack_maximum_added_fire_damage'}]},
            'Armour': {'stat_text': ['+12% to [Fire] Resistance'], 'stats': [{'id': 'base_fire_damage_resistance_%'}]},
            'Wand or Staff': {'stat_text': ['Regenerate 0.45% of maximum Life per second'],
                              'stats': [{'id': 'life_regeneration_rate_per_minute_%'}]}}, 'type_id': 'Rune'})
        core = a[CORE]
        self.assertEqual((core['limit'], core['required_level'], core['type_id']), ('1 [Ancient|Ancient Augment]', 60, 'SoulCore'))
        self.assertEqual(list(core['categories']), ['Helmet', 'Armour', 'Boots'])   # строка без свойств — не категория
        self.assertEqual(core['categories']['Helmet']['stat_text'], ['10% reduced Stun Threshold'])
        self.assertEqual(core['categories']['Armour']['stat_text'], [])           # незнакомый обработчик
        self.assertTrue(any('незнакомым обработчиком' in n and 'SoulCoreOdd (Armour)' in n for n in self.notes))
        u = self.files['uniques.json']
        self.assertEqual(u, {
            '0': {'is_alternate_art': False, 'item_class': 'Amulet', 'name': 'Astramentis',
                  'visual_identity': {'dds_file': 'Art/2DItems/Thing8.dds'}, 'ref_name': 'Astramentiss'},
            '1': {'is_alternate_art': True, 'item_class': 'Shield', 'name': 'Rise of the Phoenix',
                  'visual_identity': {'dds_file': 'Art/2DItems/Thing5.dds'}}})

    def test_builder_reads_them(self):
        """Настоящий сборщик каталога над этими файлами: базы (метки, требования, свойства, умение, рисунок), вставки
        (числа из текста), уникальные, названия классов."""
        bases = build.build_bases(self.files['base_items.json'])
        body = bases['Armours/BodyArmours/FourBodyInt1']
        self.assertEqual((body['class'], body['req'], body['props'], body['speed']),
                         ('Body Armour', {'level': 1, 'int': 6}, {'energy_shield': 28}, -3.0))
        self.assertEqual(body['tags'], ['int_armour', 'body_armour', 'armour', 'default'])
        self.assertEqual((body['art'], body['icon']), ('Art/2DItems/Thing0', 'art-thing0'))
        self.assertEqual(bases['Weapons/OneHandWeapons/Wands/FourWand1']['grants'], ['SkillGemChaosbolt'])
        self.assertNotIn('Gems/SkillGemChaosbolt', bases)                      # не снаряжение (domain undefined)
        # монета Просперо — в каталоге (работа «Монеты Просперо»): раздел игры 40 — меткой domain:40 у её базы (coin_tag)
        coin = bases['AssassinCoins/AssassinCoin1']
        self.assertEqual((coin['name'], coin['class'], coin['tags']), ("Prospero's Coin", 'AssassinCoin', ['default', 'domain:40']))
        aug = build.build_augments(self.files['augments.json'], self.files['base_items.json'], {})
        self.assertEqual(aug['RuneFire']['name'], 'Desert Rune')
        self.assertEqual({c: v['vals'] for c, v in aug['RuneFire']['on'].items()},
                         {'Martial Weapon': [7, 11], 'Armour': [12], 'Wand or Staff': [0.45]})
        self.assertEqual((aug['SoulCoreOdd']['level'], aug['SoulCoreOdd']['on']['Armour']['vals']), (60, None))
        self.assertEqual(aug['RuneFire']['level'], 0)
        self.assertEqual(build.craft_limits(self.files['augments.json'], self.files['base_items.json']),
                         ({'Odd Core': 1}, {'Odd Core': 'Ancient'}, {'Ancient': 'Ancient Augment'}, []))
        uniques, _ = build.build_uniques(self.files['uniques.json'], {})
        self.assertEqual(uniques['Astramentis'], {'class': 'Amulet', 'art': 'Art/2DItems/Thing8', 'bases': [],
                                                  'icon': 'uniq-thing8'})
        self.assertNotIn('Rise of the Phoenix', uniques)                       # другой рисунок того же предмета
        # таблицы Exiled Exchange 2 зовут уникальный внутренним словом (refName), игра показывает другое название:
        # базы и имя на языке находятся по слову, даже когда рисунок записи другой
        ee2 = lambda **row: json.dumps(dict({'namespace': 'UNIQUE', 'refName': 'Astramentiss', 'icon': 'x/Other.png'}, **row),
                                       ensure_ascii=False)
        named, langs = build.build_uniques(self.files['uniques.json'], {
            'en': ee2(name='Astramentis', unique={'base': 'Stellar Amulet'}), 'ru': ee2(name='Астраментис')})
        self.assertEqual(named['Astramentis']['bases'], ['Stellar Amulet'])
        self.assertEqual(langs['ru'], {'Астраментис': 'Astramentis'})
        self.assertEqual(build.build_class_names(self.files['item_classes.json'], bases)['TowerShield'], 'Tower Shields')

    def test_shape(self):
        """Проверка формата refresh.py: у всех четырёх файлов все поля. release_state — не столбец игры (список
        repoe-fork), сборщик его не читает: из SHAPES он убран 11.12.2026, когда источники стали делаться из таблиц игры."""
        self.assertNotIn('release_state', refresh.SHAPES['base_items.json'][2])
        for name, data in self.files.items():
            kind, _, keys = refresh.SHAPES[name]
            self.assertEqual(refresh.check_shape(name, data, kind, 1, keys), [], name)

    def test_two_table_layouts(self):
        """Папка выгрузки (<Таблица>.json.gz — строки) и папка источников (dat/<Таблица>.json.gz — столбцы, Name на языках)
        дают одно и то же."""
        with tempfile.TemporaryDirectory() as b:
            put_columns(b, sample())
            put_templates(b)
            put_descriptions(Path(b) / 'dat')
            files, _ = dat_items.items_from_dat(b, ref=REF)
            self.assertEqual(files, self.files)

    def test_refusals(self):
        """Ссылка вне таблицы, статов и чисел не поровну, нет шаблона родителя, нет шаблонов, описаний, таблицы или столбца —
        отказ."""
        cases = []
        t = sample()
        t['BaseItemTypes'][1]['Tags'] = [99]
        cases.append((t, 'вне таблицы Tags'))
        t = sample()
        t['BaseItemTypes'][2]['ItemClass'] = 50
        cases.append((t, 'вне таблицы ItemClasses'))
        t = sample()
        t['SoulCoreStats'][0]['StatsValues'] = [7]
        cases.append((t, 'статов 2, а чисел [7]'))
        t = sample()
        t['ArmourTypes'][0]['BaseItemType'] = 77
        cases.append((t, 'вне таблицы BaseItemTypes'))
        t = sample()
        t['BaseItemTypes'][0]['InheritsFrom'] = 'Metadata/Items/Armours/BodyArmours/AbstractNew'
        cases.append((t, 'AbstractNew (1)'))
        for tables, words in cases:
            with tempfile.TemporaryDirectory() as tmp:
                make(tmp, tables)
                with self.assertRaises(dat_items.ItemsError) as e:
                    dat_items.items_from_dat(tmp, ref=REF)
                self.assertIn(words, str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            put_rows(tmp, sample())
            put_descriptions(tmp)
            with self.assertRaises(dat_items.ItemsError) as e:
                dat_items.items_from_dat(tmp, ref=REF)
            self.assertIn('нет шаблонов предметов', str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            put_rows(tmp, sample())
            put_templates(tmp)
            with self.assertRaises(dat_items.ItemsError) as e:
                dat_items.items_from_dat(tmp, ref=REF)
            self.assertIn('нет описаний свойств', str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            t = sample()
            del t['SoulCoreLimits']
            make(tmp, t)
            with self.assertRaises(dat_items.ItemsError) as e:
                dat_items.items_from_dat(tmp, ref=REF)
            self.assertIn('нет таблиц SoulCoreLimits', str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            t = sample()
            for r in t['ArmourTypes']:
                del r['IncreasedMovementSpeed']
            make(tmp, t)
            with self.assertRaises(dat_items.ItemsError) as e:
                dat_items.items_from_dat(tmp, ref=REF)
            self.assertIn('нет столбцов IncreasedMovementSpeed', str(e.exception))

    def test_check_and_cli(self):
        """Проверка ловит пустое и мелкое; запуск из командной строки на образцах — отказ (баз меньше 1000), ничего не
        записано; описания берутся и из dat/ папки, куда пишутся файлы."""
        self.assertIn('баз 0 — меньше 1000', dat_items.check_items({}))
        self.assertTrue(any('меньше 1000' in x for x in dat_items.check_items(self.files)))
        ref = Path(self.tmp.name) / 'ref.json'
        ref.write_text(json.dumps(REF), encoding='utf-8')
        out = Path(self.tmp.name) / 'out'
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.assertEqual(dat_items.main(['--tables', self.tmp.name, '--out', str(out), '--ref', str(ref)]), 3)
        self.assertIn('ОТКАЗ', said.getvalue())
        self.assertFalse(out.exists())
        with self.assertRaises(dat_items.ItemsError):
            dat_items.sources_from_dat(self.tmp.name, out, ref=REF)
        self.assertFalse(out.exists())
        with tempfile.TemporaryDirectory() as tmp:
            put_rows(tmp, sample())
            put_templates(tmp)
            early = Path(tmp) / 'early'
            put_descriptions(early / 'dat')
            files, _ = dat_items.items_from_dat(tmp, ref=REF, out=early)
            self.assertEqual(files, self.files)

    def test_check_passes_on_good_files(self):
        """Файлы, где всего достаточно, проверку проходят; без родовых меток — нет."""
        many = {'base_items.json': {}, 'item_classes.json': {'C%d' % k: {'name': 'c'} for k in range(30)},
                'augments.json': {}, 'uniques.json': {}}
        for k in range(1000):
            many['base_items.json']['B%d' % k] = {
                'domain': 'item', 'drop_level': 5, 'item_class': 'C1', 'name': 'b', 'properties': {}, 'requirements': None,
                'tags': ['x', 'default'], 'visual_identity': {'dds_file': 'a.dds'}}
        for k in range(50):
            many['augments.json']['B%d' % k] = {'categories': {'All': {'stat_text': ['+1 x'], 'stats': [{'id': 's'}]}},
                                                'type_id': 'Rune'}
        for k in range(100):
            many['uniques.json'][str(k)] = {'name': 'u', 'item_class': 'Ring', 'visual_identity': {'dds_file': 'u.dds'}}
        self.assertEqual(dat_items.check_items(many), [])
        for b in many['base_items.json'].values():
            b['tags'] = ['x']
        self.assertTrue(any('метки default' in x for x in dat_items.check_items(many)))

    def test_diff(self):
        """Сверка с выгрузкой repoe-fork — только по полям, которые читает сборщик."""
        theirs = json.loads(json.dumps(self.files['base_items.json']))
        theirs[BODY]['release_state'] = 'released'                       # его сборщик не читает
        theirs[BODY]['inventory_width'] = 2
        theirs[BODY]['properties']['ward'] = None
        theirs[WAND]['name'] = 'Old Wand'
        theirs[RING]['requirements'] = {'level': 8, 'strength': 0, 'dexterity': 0, 'intelligence': 0}
        del theirs[GIFT]
        self.assertEqual(dat_items.diff('base_items.json', self.files['base_items.json'], theirs), [
            (WAND, 'name', 'Withered Wand', 'Old Wand'), (RING, 'requirements', {}, {'level': 8}),
            (GIFT, 'запись', True, False)])
        aug = json.loads(json.dumps(self.files['augments.json']))
        aug[RUNE]['categories']['Armour']['stat_text'] = ['+11% to [Fire|Fire] Resistance']
        aug[RUNE]['categories']['Armour']['stats'][0]['local'] = False
        aug[RUNE]['categories']['Bonded'] = {'bonded_stats': [{'id': 'x'}]}         # без свойств — не категория
        self.assertEqual(dat_items.diff('augments.json', self.files['augments.json'], aug), [
            (RUNE, 'vals', {'Martial Weapon': [7, 11], 'Armour': [12], 'Wand or Staff': [0.45]},
             {'Martial Weapon': [7, 11], 'Armour': [11], 'Wand or Staff': [0.45]})])


TABLES_1005 = ROOT / 'work' / 'dat' / '1.0.0.5'
DESC_1005 = ROOT / 'catalog' / 'sources' / '1.0.0.5-early' / 'dat' / 'stat_descriptions.csd.gz'


class FlaskTables(unittest.TestCase):
    """Числа флаконов и оберегов (работа «Флаконы и обереги», задание 1): Flasks, ComponentCharges, UtilityFlaskBuffs,
    BuffDefinitions -> properties и grants_buff записи базы — полями выгрузки repoe-fork; таблиц нет — замечание."""

    def tables(self):
        return {
            'BaseItemTypes': rows({'Id': 'Metadata/Items/Flasks/FourFlaskLife1'}, {'Id': 'Metadata/Items/Flasks/FourCharm1'},
                                  {'Id': 'Metadata/Items/Flasks/Gone'}),
            'Stats': rows({'Id': 'base_fire_damage_resistance_%'}, {'Id': 'base_immune_to_freeze'}),
            'Flasks': rows({'BaseItemType': 0, 'LifePerUse': 50, 'ManaPerUse': 0, 'RecoveryTime': 30, 'UtilityBuff': []},
                           {'BaseItemType': 1, 'LifePerUse': 0, 'ManaPerUse': 0, 'RecoveryTime': 40, 'UtilityBuff': [0]},
                           {'BaseItemType': 2, 'LifePerUse': 1, 'ManaPerUse': 0, 'RecoveryTime': 1, 'UtilityBuff': []}),
            'ComponentCharges': rows({'BaseItemTypesKey': 'Metadata/Items/Flasks/FourFlaskLife1', 'MaxCharges': 60, 'PerCharge': 10},
                                     {'BaseItemTypesKey': 'Metadata/Items/Flasks/FourCharm1', 'MaxCharges': 40, 'PerCharge': 20}),
            'UtilityFlaskBuffs': rows({'BuffDefinition': 0, 'StatValues': [25]}),
            'BuffDefinitions': rows({'Id': 'utility_charm_fire_resistance', 'Stats': [0], 'GrantedFlags': [1]})}

    def ref_row(self, t):
        def ref_row(table, k, where):
            if isinstance(k, int) and 0 <= k < len(t[table]):
                return t[table][k]
            raise dat_items.ItemsError('%s: %r вне %s' % (where, k, table))
        return ref_row

    def test_numbers(self):
        t = self.tables()
        bases = {'Metadata/Items/Flasks/FourFlaskLife1': {'properties': {}}, 'Metadata/Items/Flasks/FourCharm1': {'properties': {}}}
        notes = []
        dat_items.flask_numbers(t, bases, self.ref_row(t), notes)
        self.assertEqual(notes, [])
        self.assertEqual(bases['Metadata/Items/Flasks/FourFlaskLife1'], {'properties': {
            'charges_max': 60, 'charges_per_use': 10, 'duration': 30, 'life_per_use': 50}})
        self.assertEqual(bases['Metadata/Items/Flasks/FourCharm1'], {
            'properties': {'charges_max': 40, 'charges_per_use': 20, 'duration': 40},
            'grants_buff': {'id': 'utility_charm_fire_resistance', 'stats': {'base_fire_damage_resistance_%': 25},
                            'flags': ['base_immune_to_freeze']}})
        # чисел столько же, сколько статов, — иначе столбцы прочитаны со сдвигом: отказ, а не неверные числа
        t['UtilityFlaskBuffs'][0]['StatValues'] = [25, 1]
        with self.assertRaises(dat_items.ItemsError):
            dat_items.flask_numbers(t, bases, self.ref_row(t), [])
        t = self.tables()
        t['ComponentCharges'][0]['MaxCharges'] = 'x'
        with self.assertRaises(dat_items.ItemsError):
            dat_items.flask_numbers(t, bases, self.ref_row(t), [])

    def test_without_tables(self):
        t = self.tables()
        del t['Flasks']
        bases = {'Metadata/Items/Flasks/FourFlaskLife1': {'properties': {}}}
        notes = []
        dat_items.flask_numbers(t, bases, self.ref_row(t), notes)
        self.assertEqual(bases['Metadata/Items/Flasks/FourFlaskLife1'], {'properties': {}})
        self.assertEqual(notes, ['числа флаконов и оберегов не взяты: в папке таблиц нет Flasks'])

    def test_sample_folder_without_flask_tables(self):
        """Папка таблиц без таблиц флаконов (выгрузки до задания) — всё остальное как было, одно замечание."""
        with tempfile.TemporaryDirectory() as tmp:
            make(tmp)
            _files, notes = dat_items.items_from_dat(tmp, ref=REF)
        self.assertIn('числа флаконов и оберегов не взяты: в папке таблиц нет Flasks, ComponentCharges, UtilityFlaskBuffs, '
                      'BuffDefinitions', notes)

    @unittest.skipUnless((TABLES_1005 / 'Flasks.json.gz').is_file() and (TABLES_1005 / 'it').is_dir() and DESC_1005.is_file(),
                         'нет таблиц игры 1.0.0.5 (work/dat/1.0.0.5)')
    def test_real_tables_1005(self):
        """Таблицы игры 1.0.0.5: 32 базы флаконов и оберегов с числами — те, что в файле фактов работы (раздел 2)."""
        ref = REPOE_05 / 'base_items.json'
        files, _notes = dat_items.items_from_dat(TABLES_1005, descriptions=DESC_1005, ref=ref if ref.is_file() else {})
        self.assertEqual(dat_items.check_items(files), [])
        b = files['base_items.json']
        mine = {k: v for k, v in b.items() if v['domain'] == 'flask' and v['item_class'] in dat_items.FLASK_CLASSES}
        self.assertEqual(len(mine), 32)
        self.assertTrue(all('charges_max' in v['properties'] for v in mine.values()))
        self.assertEqual(b['Metadata/Items/Flasks/FourFlaskLife9']['properties'],
                         {'charges_max': 75, 'charges_per_use': 10, 'duration': 30, 'life_per_use': 920})
        self.assertEqual(b['Metadata/Items/Flasks/FourFlaskMana3']['properties'],
                         {'charges_max': 70, 'charges_per_use': 10, 'duration': 25, 'mana_per_use': 90})
        self.assertEqual(b['Metadata/Items/Flasks/FourCharm12']['grants_buff'],
                         {'id': 'utility_charm_item_rarity', 'stats': {'base_item_found_rarity_+%': 15}, 'flags': []})
        self.assertEqual(b['Metadata/Items/Flasks/FourCharm13']['grants_buff']['flags'], ['immune_to_curses'])
        # у 31 базы, что есть и в выгрузке repoe-fork 0.5.5.10, числа те же
        if ref.is_file():
            old = json.loads(ref.read_text(encoding='utf-8'))
            same = [k for k in mine if k in old and dat_items.base_view(old[k])['flask'] == dat_items.base_view(mine[k])['flask']]
            self.assertEqual(len(same), 31)


class WeaponTables(unittest.TestCase):
    """Числа баз оружия (F2 по ресурсу, 2026-12-22): WeaponTypes -> properties записи базы полями выгрузки repoe-fork; таблицы
    нет — замечание, числа вне разумного — отказ."""
    KNIFE, BOW = 'Metadata/Items/Weapons/OneHandWeapons/Daggers/FourDagger1', 'Metadata/Items/Weapons/TwoHandWeapons/Crossbows/FourCrossbow1'

    def tables(self):
        return {'BaseItemTypes': rows({'Id': self.KNIFE}, {'Id': self.BOW}, {'Id': 'Metadata/Items/Weapons/Gone'}),
                'WeaponTypes': rows({'BaseItemType': 0, 'CritChance': 1500, 'Speed': 526, 'DamageMin': 6, 'DamageMax': 14, 'ReloadTime': 0},
                                    {'BaseItemType': 1, 'CritChance': 500, 'Speed': 625, 'DamageMin': 7, 'DamageMax': 12, 'ReloadTime': 800},
                                    {'BaseItemType': 2, 'CritChance': 500, 'Speed': 700, 'DamageMin': 1, 'DamageMax': 2, 'ReloadTime': 0})}

    ref_row = FlaskTables.ref_row

    def test_numbers(self):
        t = self.tables()
        bases = {self.KNIFE: {'properties': {'armour': None}}, self.BOW: {'properties': {}}}
        notes = []
        dat_items.weapon_numbers(t, bases, self.ref_row(t), notes)
        self.assertEqual(notes, [])
        self.assertEqual(bases[self.KNIFE]['properties'], {'armour': None, 'physical_damage_min': 6, 'physical_damage_max': 14,
                                                           'attack_time': 526, 'critical_strike_chance': 1500})
        self.assertEqual(bases[self.BOW]['properties']['reload_time'], 800)
        self.assertEqual(dat_items.base_view(dict(bases[self.KNIFE]))['weapon'],
                         {'physical_damage_min': 6, 'physical_damage_max': 14, 'attack_time': 526, 'critical_strike_chance': 1500})
        self.assertIsNone(dat_items.base_view({'properties': {}})['weapon'])
        for col, bad in (('Speed', 0), ('DamageMin', 15), ('DamageMax', 'x'), ('CritChance', -1)):
            t = self.tables()
            t['WeaponTypes'][0][col] = bad
            with self.assertRaises(dat_items.ItemsError, msg=col):
                dat_items.weapon_numbers(t, {self.KNIFE: {'properties': {}}}, self.ref_row(t), [])

    def test_without_the_table(self):
        t = self.tables()
        del t['WeaponTypes']
        bases, notes = {self.KNIFE: {'properties': {}}}, []
        dat_items.weapon_numbers(t, bases, self.ref_row(t), notes)
        self.assertEqual(bases, {self.KNIFE: {'properties': {}}})
        self.assertEqual(notes, ['урон и скорость атаки баз оружия не взяты: в папке таблиц нет WeaponTypes'])
        with tempfile.TemporaryDirectory() as tmp:
            make(tmp)
            _files, notes = dat_items.items_from_dat(tmp, ref=REF)
        self.assertIn('урон и скорость атаки баз оружия не взяты: в папке таблиц нет WeaponTypes', notes)

    @unittest.skipUnless((TABLES_1005 / 'WeaponTypes.json.gz').is_file() and (TABLES_1005 / 'it').is_dir() and DESC_1005.is_file(),
                         'нет таблиц игры 1.0.0.5 (work/dat/1.0.0.5)')
    def test_real_tables_1005(self):
        """Таблицы игры 1.0.0.5: урон есть почти у всех баз с меткой weapon; Простой кинжал — 6–14, 1,9 удара в секунду,
        крит 15% (копия предмета из игры); у самострелов — перезарядка (у «Trarthan Cannon» её в таблице игры нет)."""
        ref = REPOE_05 / 'base_items.json'
        files, _notes = dat_items.items_from_dat(TABLES_1005, descriptions=DESC_1005, ref=ref if ref.is_file() else {})
        self.assertEqual(dat_items.check_items(files), [])
        items = files['base_items.json']
        knife = next(b for b in items.values() if b['name'] == 'Simple Dagger')
        w = build.weapon_base(knife)
        self.assertEqual((w['dmg'], round(w['aps'], 2), w['crit']), ({'phys': [6, 14]}, 1.9, 15.0))
        bows = [b for b in items.values() if b['item_class'] == 'Crossbow' and b['properties'].get('attack_time')]
        self.assertGreater(len(bows), 30)
        self.assertEqual([b['name'] for b in bows if not b['properties'].get('reload_time')], ['Trarthan Cannon'])


class ForgeTables(unittest.TestCase):
    """База уникального по таблице кузницы рун (Expedition2VerisiumCrafts): начало цепочки, которую куют, — записью, а не названием."""
    ID = 'Metadata/Items/Armours/BodyArmours/%s'

    def tables(self):
        craft = lambda was, word, now: {'OriginalBaseType': was, 'UniqueName': word, 'NewBaseType': now}      # noqa: E731
        return {
            'BaseItemTypes': rows(*({'Id': self.ID % i, 'Name': n} for i, n in (
                ('Plain', 'Fur Plate'), ('Unique', 'Maji Platemail'), ('PlainVerisium', 'Runeforged Fur Plate'),
                ('PlainVerisiumUnique', 'Runemastered Fur Plate'), ('UniqueVerisium', 'Runemastered Maji Platemail')))),
            'Words': rows({'Text': 'Void', 'Text2': 'Void'}, {'Text': 'Pragmatism', 'Text2': 'Pragmatism'},
                          {'Text': 'Two Steps', 'Text2': 'Two Steps'}, {'Text': 'Itself', 'Text2': 'Itself'},
                          {'Text': 'Old Word', 'Text2': 'Two Roots'}, {'Text': 'Not Kept', 'Text2': 'Not Kept'}),
            'UniqueStashLayout': rows(*({'WordsKey': k} for k in (1, 2, 3, 4))),
            'Expedition2VerisiumCrafts': rows(
                craft(0, 0, 2), craft(1, 0, 4),             # обычные вещи: слово «Void»
                craft(1, 1, 4),
                craft(0, 2, 2), craft(2, 2, 3),             # куют в два шага — база та, с которой начали
                craft(3, 3, 3),                             # вышла та же база, что была, — таблица её не называет
                craft(0, 4, 2), craft(1, 4, 4),             # два начала — не взято
                craft(0, 5, 2), craft(1, 5, 4))}            # в тайнике такого нет — и говорить о нём нечего

    ref_row = FlaskTables.ref_row

    def test_the_start_of_the_chain(self):
        t, notes = self.tables(), []
        self.assertEqual(dat_items.unique_bases(t, self.ref_row(t), notes), {1: self.ID % 'Unique', 2: self.ID % 'Plain'})
        self.assertEqual(notes, ['Expedition2VerisiumCrafts называет несколько баз у Two Roots — не взяты'])
        for col in ('OriginalBaseType', 'NewBaseType', 'UniqueName'):
            t = self.tables()
            t['Expedition2VerisiumCrafts'][0][col] = 99
            with self.assertRaises(dat_items.ItemsError, msg=col):
                dat_items.unique_bases(t, self.ref_row(t), [])

    def test_without_the_table(self):
        t, notes = self.tables(), []
        del t['Expedition2VerisiumCrafts']
        self.assertEqual(dat_items.unique_bases(t, self.ref_row(t), notes), {})
        self.assertEqual(notes, ['базы уникальных от самой игры не взяты: в папке таблиц нет Expedition2VerisiumCrafts'])
        with tempfile.TemporaryDirectory() as tmp:
            make(tmp)
            files, notes = dat_items.items_from_dat(tmp, ref=REF)
        self.assertIn('базы уникальных от самой игры не взяты: в папке таблиц нет Expedition2VerisiumCrafts', notes)
        self.assertEqual([u for u in files['uniques.json'].values() if 'base' in u], [])

    @unittest.skipUnless((TABLES_10 / 'Expedition2VerisiumCrafts.json.gz').is_file() and TEMPLATES_10.is_dir() and DESC_10.is_file(),
                         'нет таблиц игры 1.0.0.2 (work/dat/1.0.0.2)')
    def test_real_tables_10(self):
        """Таблицы игры 1.0.0.2: базу игра называет сотням уникальных, все — базы игры, и ни одна не кованая."""
        files, _notes = dat_items.items_from_dat(TABLES_10, TEMPLATES_10, DESC_10, {})
        said = {u['name']: u['base'] for u in files['uniques.json'].values() if u.get('base')}
        self.assertEqual(len(said), 268)
        self.assertEqual({n: b for n, b in said.items() if b not in files['base_items.json'] or 'Verisium' in b}, {})
        self.assertEqual(files['base_items.json'][said['Pragmatism']]['name'], 'Maji Platemail')


@unittest.skipUnless((REPOE_05 / 'base_items.json').is_file(), 'нет выгрузки repoe-fork 0.5.5.10')
class ReleaseState05(unittest.TestCase):
    def test_catalog_same_without_release_state(self):
        """release_state (список repoe-fork, не столбец игры): на выгрузке 0.5.5.10 без него базы каталога и всё, что
        сборщик отбирает по нему, те же — ни одна запись не released не снаряжение с unreleased."""
        items = json.loads((REPOE_05 / 'base_items.json').read_text(encoding='utf-8'))
        bare = {k: {f: v for f, v in b.items() if f != 'release_state'} for k, b in items.items()}
        self.assertEqual(build.build_bases(items), build.build_bases(bare))
        odd = {k: b['release_state'] for k, b in items.items() if b['release_state'] != 'released'}
        self.assertEqual(len(odd), 14)
        self.assertFalse([k for k, s in odd.items() if s == 'unreleased' and build.gear_base(dict(items[k], release_state=None))])


@unittest.skipUnless((TABLES_10 / 'BaseItemTypes.json.gz').is_file() and TEMPLATES_10.is_dir() and DESC_10.is_file(),
                     'нет таблиц игры 1.0.0.2 с шаблонами предметов (work/dat/1.0.0.2, work/dat/1.0.0.2/it)')
class RealTables10(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ref = REPOE_05 / 'base_items.json'
        cls.files, cls.notes = dat_items.items_from_dat(TABLES_10, descriptions=DESC_10, ref=ref if ref.is_file() else {})

    def test_counts_and_check(self):
        self.assertEqual(dat_items.check_items(self.files), [])
        self.assertGreater(len(self.files['base_items.json']), 5000)
        self.assertGreater(len(self.files['augments.json']), 250)
        self.assertGreater(len(self.files['uniques.json']), 400)

    def test_known_records(self):
        """Что о базах 1.0 известно из игры (poe2db, 11.12.2026): доспех на энергощит, жезл хаоса, щиты 1.0, руна."""
        b = self.files['base_items.json']
        robe = b['Metadata/Items/Armours/BodyArmours/FourBodyInt1']
        self.assertEqual((robe['name'], robe['item_class'], robe['domain']), ('Tattered Robe', 'Body Armour', 'item'))
        self.assertTrue({'int_armour', 'body_armour', 'armour', 'default'} <= set(robe['tags']))
        self.assertEqual(robe['properties']['energy_shield']['min'], 28)
        wand = b['Metadata/Items/Weapons/OneHandWeapons/Wands/FourWand1']
        self.assertEqual(wand['skills_granted'], ['Metadata/Items/Gems/SkillGemChaosbolt'])
        self.assertTrue({'wand', 'onehand', 'default'} <= set(wand['tags']))
        self.assertEqual(b['Metadata/Items/Armours/Shields/FourShieldStr1']['item_class'], 'TowerShield')
        self.assertEqual(self.files['item_classes.json']['Targe'], {'name': 'Targes'})
        self.assertNotIn('Shield', self.files['item_classes.json'])
        rune = self.files['augments.json']['Metadata/Items/SoulCores/RuneFire']
        self.assertEqual(rune['type_id'], 'Rune')
        self.assertIn('Martial Weapon', rune['categories'])

    @unittest.skipUnless((REPOE_05 / 'base_items.json').is_file(), 'нет выгрузки repoe-fork 0.5.5.10')
    def test_against_repoe_05(self):
        """У баз, что есть и в 0.5.5.10, домен, метки и свойства в большинстве — как у repoe-fork (отличия — перемены 1.0)."""
        c = dat_items.compare(self.files, REPOE_05)
        bases = c['base_items.json']
        self.assertGreater(bases['common'], 5000)
        self.assertEqual(bases['fields'].get('domain', 0), 0)
        for field in ('tags', 'requirements', 'props', 'implicits', 'name', 'item_class', 'art'):
            self.assertLess(bases['fields'].get(field, 0) * 10, bases['common'], field)
        self.assertEqual(c['item_classes.json']['fields'], {})
        aug = c['augments.json']
        self.assertLess(aug['fields'].get('vals', 0) * 5, aug['common'])
        self.assertEqual(c['uniques.json']['fields'].get('item_class', 0), 0)


if __name__ == '__main__':
    unittest.main()
