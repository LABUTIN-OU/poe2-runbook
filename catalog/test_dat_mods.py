# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки catalog/dat_mods.py — аффиксы из таблиц игры в виде mods.json repoe-fork.

    python -X utf8 -m unittest catalog.test_dat_mods

Маленькие таблицы-образцы — в самом тесте (оба вида файла: выгрузка pathofexile-dat как есть и таблица источников
catalog/dat_pack.py). На настоящих данных — с пропуском, если их нет: таблицы 1.0.0.2 (work/dat/1.0.0.2) против mods.json
0.5.5.10 (у аффиксов с прежними статами поля, которые не меняла игра, — те же), статы и номера доменов выгрузки 0.5.5.10
(work/bestiary/gamedata/0.5.5.10) против mods.json той же версии, а полные таблицы 0.5.5.10 (work/dat/0.5.5.10), если
они есть, — поле в поле.
"""
import collections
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
import dat_mods  # noqa: E402
import dat_pack  # noqa: E402
import refresh  # noqa: E402

OLD_MODS = ROOT / 'catalog' / 'sources' / '0.5.5.10' / 'mods.json'
NEW_TABLES = ROOT / 'work' / 'dat' / '1.0.0.2'
OLD_BESTIARY = ROOT / 'work' / 'bestiary' / 'gamedata' / '0.5.5.10'
OLD_TABLES = ROOT / 'work' / 'dat' / '0.5.5.10'

STATS = ['level', 'base_maximum_life', 'spell_damage_+%', 'local_minimum_added_fire_damage', 'local_maximum_added_fire_damage']
TAGS = ['default', 'ring', 'amulet', 'life', 'resource', 'caster', 'wand']
FAMILIES = ['IncreasedLife', 'SpellDamage', 'LocalFireDamage']
TYPES = ['IncreasedLife', 'SpellDamage', 'LocalFireDamage', 'TabletThing']


def mod_row(mid, mtype, level, stats, domain=1, gen=1, fams=(0,), tags=(0,), weights=(0,), implicit=(), name='', radius=3,
            **extra):
    """Строка таблицы Mods, как её выгружает pathofexile-dat: stats — [(номер свойства или None, [от, до])] по местам;
    radius — RadiusJewelType (3 — без обёртки радиуса, как у всех не самоцветов)."""
    row = {'Id': mid, 'HASH16': 1, 'ModType': mtype, 'Level': level, 'Domain': domain, 'Name': name, 'GenerationType': gen,
           'Families': list(fams), 'SpawnWeight_Tags': list(tags), 'SpawnWeight_Values': list(weights),
           'ImplicitTags': list(implicit), 'SpawnLevel_Override': 0, 'RadiusJewelType': radius}
    for k in range(1, 9):
        s, v = stats[k - 1] if k <= len(stats) else (None, [0, 0])
        row['Stat%d' % k], row['Stat%dValue' % k] = s, v
    row.update(extra)
    return row


def sample_tables():
    """Таблицы-образцы: жизнь (префикс вещей), урон чарами (суффикс), огонь с пустым местом статов между двумя занятыми,
    запись домена, который игра перенумеровала (36 — прежде tablet под другим номером), запись нового домена 40 и повтор Id."""
    mods = [
        mod_row('IncreasedLife1', 0, 1, [(1, [10, 19])], tags=(1, 2, 0), weights=(1, 1, 0), implicit=(4, 3), name='Hale'),
        mod_row('SpellDamage1', 1, 5, [(2, [9, 14])], gen=2, fams=(1,), tags=(2, 0), weights=(1, 0), implicit=(5,),
                name='of Talent'),
        mod_row('LocalFire1', 2, 8, [(3, [1, 2]), (None, [0, 0]), (4, [3, 4])], fams=(2,), tags=(6, 0), weights=(1, 0),
                name='Heated'),
        mod_row('TabletMod1', 3, 1, [(1, [5, 5])], domain=36, gen=3, fams=(), tags=(), weights=()),
        mod_row('CoinMod1', 3, 0, [(2, [1, 1])], domain=40, gen=1, fams=(), tags=(0,), weights=(1,)),
        mod_row('CoinMod2', 3, 1, [(2, [2, 3])], domain=40, gen=1, fams=(), tags=(0,), weights=(1,), SpawnLevel_Override=76),
        mod_row('IncreasedLife1', 0, 99, [(1, [1, 1])], name='повтор'),
    ]
    return {'Mods': mods, 'ModType': [{'Name': n} for n in TYPES], 'ModFamily': [{'Id': f} for f in FAMILIES],
            'Tags': [{'Id': t} for t in TAGS], 'Stats': [{'Id': s} for s in STATS]}


REF = {'IncreasedLife1': {'domain': 'item', 'generation_type': 'prefix'},
       'SpellDamage1': {'domain': 'item', 'generation_type': 'suffix'},
       'TabletMod1': {'domain': 'tablet', 'generation_type': 'unique'}}


def write_raw(folder, tabs):
    """Таблицы — файлами <Таблица>.json.gz, как их кладёт выгрузка pathofexile-dat (список строк с _index)."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tabs.items():
        body = [dict({'_index': i}, **r) for i, r in enumerate(rows)]
        (folder / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(body).encode('utf-8'), mtime=0))


def write_packed(folder, tabs):
    """Таблицы — как в папке источников каталога: <папка>/dat/<Таблица>.json.gz вида catalog/dat_pack.py."""
    (folder / 'dat').mkdir(parents=True, exist_ok=True)
    for name, rows in tabs.items():
        cols = sorted({c for r in rows for c in r})
        packed = dat_pack.pack_table(name, {'en': rows}, cols)
        (folder / 'dat' / (name + '.json.gz')).write_bytes(gzip.compress(json.dumps(packed).encode('utf-8'), mtime=0))


def many_affixes(n=1200):
    """mods.json из n префиксов вещей того вида, что у игры (для check_mods и проверки формы refresh)."""
    out = {'IncreasedLife1': {'domain': 'item', 'generation_type': 'prefix', 'groups': ['IncreasedLife'], 'implicit_tags': [],
                              'name': 'Hale', 'required_level': 1, 'type': 'IncreasedLife',
                              'spawn_weights': [{'tag': 'ring', 'weight': 1}, {'tag': 'default', 'weight': 0}],
                              'stats': [{'id': 'base_maximum_life', 'max': 19, 'min': 10}]}}
    for i in range(n):
        out['Mod%d' % i] = {'domain': 'item', 'generation_type': 'suffix' if i % 2 else 'prefix', 'groups': ['G%d' % (i // 5)],
                            'implicit_tags': [], 'name': 'n%d' % i, 'required_level': 1 + i % 80, 'type': 'T%d' % (i // 5),
                            'spawn_weights': [{'tag': 'ring', 'weight': 1}, {'tag': 'default', 'weight': 0}],
                            'stats': [{'id': 's%d' % (i // 5), 'max': 10 + i % 5, 'min': 5}]}
    return out


class RecordsTest(unittest.TestCase):
    """Записи — как у repoe-fork: поля, их вид и порядок."""

    def test_records_as_repoe(self):
        mods, notes = dat_mods.mods_from_tables(sample_tables(), REF)
        self.assertEqual(list(mods), ['IncreasedLife1', 'SpellDamage1', 'LocalFire1', 'TabletMod1', 'CoinMod1', 'CoinMod2'])
        self.assertEqual(mods['IncreasedLife1'], {
            'domain': 'item', 'generation_type': 'prefix', 'groups': ['IncreasedLife'], 'implicit_tags': ['resource', 'life'],
            'name': 'Hale', 'radius_jewel_type': 3, 'required_level': 1,
            'spawn_weights': [{'tag': 'ring', 'weight': 1}, {'tag': 'amulet', 'weight': 1}, {'tag': 'default', 'weight': 0}],
            'stats': [{'id': 'base_maximum_life', 'max': 19, 'min': 10}], 'type': 'IncreasedLife'})
        # поля — в порядке repoe-fork (по алфавиту), у стата и веса — тоже
        self.assertEqual(list(mods['IncreasedLife1']), [f for f in dat_mods.FIELDS if f not in ('is_essence_only', 'spawn_level')])
        self.assertEqual(list(mods['IncreasedLife1']['stats'][0]), ['id', 'max', 'min'])
        self.assertEqual(mods['SpellDamage1']['generation_type'], 'suffix')
        # пустое место статов между занятыми пропускается, порядок мест сохраняется
        self.assertEqual(mods['LocalFire1']['stats'], [{'id': 'local_minimum_added_fire_damage', 'max': 2, 'min': 1},
                                                       {'id': 'local_maximum_added_fire_damage', 'max': 4, 'min': 3}])
        # повтор Id — первая строка, замечание
        self.assertEqual(mods['IncreasedLife1']['required_level'], 1)
        self.assertTrue(any('повтор Id' in n and 'IncreasedLife1' in n for n in notes))

    def test_spawn_level_only_where_the_game_overrides(self):
        """SpawnLevel_Override — поле spawn_level сразу за required_level, только где число не 0 (вторая ступень префиксов
        монет Просперо: Level 1, появление с 76); у остальных записей поля нет — они те же, что прежде."""
        mods, _notes = dat_mods.mods_from_tables(sample_tables(), REF)
        self.assertEqual(mods['CoinMod2']['spawn_level'], 76)
        self.assertEqual(mods['CoinMod2']['required_level'], 1)
        self.assertEqual(list(mods['CoinMod2']), [f for f in dat_mods.FIELDS if f != 'is_essence_only'])
        self.assertEqual([m for m, rec in mods.items() if 'spawn_level' in rec], ['CoinMod2'])
        bad = sample_tables()
        bad['Mods'][5]['SpawnLevel_Override'] = 'x'
        with self.assertRaises(dat_mods.ModsError):
            dat_mods.mods_from_tables(bad, REF)

    def test_domain_names_follow_ids_not_numbers(self):
        """Номер домена — по прежним записям с тем же Id: игра перенумеровала (tablet стал 36) — имя то же; номер без прежних
        записей (40) — без имени, сам номер строкой, и замечание."""
        mods, notes = dat_mods.mods_from_tables(sample_tables(), REF)
        self.assertEqual(mods['TabletMod1']['domain'], 'tablet')
        self.assertEqual(mods['TabletMod1']['generation_type'], 'unique')
        self.assertEqual(mods['CoinMod1']['domain'], '40')
        self.assertTrue(any(n.startswith('Domain 40 без имени') and 'CoinMod1' in n for n in notes))
        # LocalFire1 нет в прежнем файле — имя по номеру, который назвали другие записи
        self.assertEqual(mods['LocalFire1']['domain'], 'item')

    def test_names_from_ref(self):
        rows = [{'Id': 'a', 'Domain': 1}, {'Id': 'b', 'Domain': 1}, {'Id': 'c', 'Domain': 1}, {'Id': 'd', 'Domain': 2},
                {'Id': 'e', 'Domain': 3}]
        ref = {'a': {'domain': 'item'}, 'b': {'domain': 'item'}, 'c': {'domain': 'misc'}, 'd': {'domain': 'item'}}
        names, notes = dat_mods.names_from_ref(rows, ref, 'Domain', 'domain')
        # 1 — item (2 из 3), 2 — тоже «item» по одной записи: имя у номера с большим числом записей, 2 — без имени
        self.assertEqual(names, {1: 'item'})
        self.assertTrue(any('Domain 2' in n and 'оставлен без имени' in n for n in notes))
        self.assertTrue(any('у 1 записей прежде было «misc»' in n and 'c' in n for n in notes))

    def test_essence_column_only_when_exported(self):
        tabs = sample_tables()
        mods, notes = dat_mods.mods_from_tables(tabs, REF)
        self.assertNotIn('is_essence_only', mods['IncreasedLife1'])
        self.assertTrue(any('IsEssenceOnlyModifier' in n for n in notes))
        for r in tabs['Mods']:
            r['IsEssenceOnlyModifier'] = r['Id'] == 'SpellDamage1'
        mods, notes = dat_mods.mods_from_tables(tabs, REF)
        self.assertIs(mods['SpellDamage1']['is_essence_only'], True)
        self.assertIs(mods['IncreasedLife1']['is_essence_only'], False)
        self.assertFalse(any('IsEssenceOnlyModifier' in n for n in notes))

    def test_radius_jewel_type(self):
        """Обёртка радиуса — столбец игры RadiusJewelType как есть (1 — малые узлы, 2 — значимые, 3 — без обёртки); столбца
        нет — нет и поля (сборщик возьмёт обёртку из таблицы торговли), и замечание."""
        tabs = sample_tables()
        tabs['Mods'][1]['RadiusJewelType'] = 2
        mods, notes = dat_mods.mods_from_tables(tabs, REF)
        self.assertEqual((mods['IncreasedLife1']['radius_jewel_type'], mods['SpellDamage1']['radius_jewel_type']), (3, 2))
        self.assertFalse(any('RadiusJewelType' in n for n in notes))
        for r in tabs['Mods']:
            del r['RadiusJewelType']
        mods, notes = dat_mods.mods_from_tables(tabs, REF)
        self.assertNotIn('radius_jewel_type', mods['IncreasedLife1'])
        self.assertTrue(any('RadiusJewelType' in n for n in notes))

    def test_builder_reads_the_records(self):
        """Сборщик каталога (build_mods) собирает из записей семейства: метки — в порядке таблицы, числа — пары."""
        mods, _ = dat_mods.mods_from_tables(sample_tables(), REF)
        fams = build.build_mods(mods, {'base_maximum_life': ['+# to maximum Life'], 'spell_damage_+%': ['#% increased Spell Damage']})
        life = fams['IncreasedLife|prefix|base_maximum_life']
        self.assertEqual(life['mods'], [{'id': 'IncreasedLife1', 'name': 'Hale', 'level': 1, 'vals': [[10, 19]],
                                         'on': [['ring', 1], ['amulet', 1], ['default', 0]]}])
        self.assertEqual(life['lines'], ['base_maximum_life'])
        self.assertIn('SpellDamage|suffix|spell_damage_+%', fams)


class FilesTest(unittest.TestCase):
    """Оба вида файла таблиц дают одно и то же; команда пишет mods.json, отказ — ничего."""

    def test_both_file_kinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw, packed = Path(tmp) / 'raw', Path(tmp) / 'src'
            write_raw(raw, sample_tables())
            write_packed(packed, sample_tables())
            a, _ = dat_mods.mods_from_dat(raw, REF)
            b, _ = dat_mods.mods_from_dat(packed, REF)
            self.assertEqual(a, b)
            self.assertEqual(a, dat_mods.mods_from_tables(sample_tables(), REF)[0])

    def test_missing_tables_and_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            tabs = sample_tables()
            del tabs['ModFamily']
            write_raw(Path(tmp), tabs)
            with self.assertRaises(dat_mods.ModsError) as e:
                dat_mods.mods_from_dat(tmp, REF)
            self.assertIn('ModFamily', str(e.exception))
        tabs = sample_tables()
        for r in tabs['Mods']:
            del r['SpawnWeight_Values']
        with self.assertRaises(dat_mods.ModsError) as e:
            dat_mods.mods_from_tables(tabs, REF)
        self.assertIn('SpawnWeight_Values', str(e.exception))
        with self.assertRaises(dat_mods.ModsError):
            dat_mods.mods_from_tables(sample_tables(), {})

    def test_shifted_columns_are_refused(self):
        """Схема отстала от патча — ссылки и значения читаются со сдвигом: отказ, а не молча неверный файл."""
        cases = [('Stat1', 99, 'вне таблицы Stats'), ('ModType', 77, 'вне таблицы ModType'),
                 ('Families', [55], 'вне таблицы ModFamily'), ('SpawnWeight_Tags', [1, 2, 40], 'вне таблицы Tags'),
                 ('ImplicitTags', 3, 'не список'), ('Stat1Value', [1, 2, 3], 'не пара чисел'), ('Level', 'x', 'не число'),
                 ('Id', 5, 'не строка'), ('SpawnWeight_Values', ['a'], 'не список чисел'), ('RadiusJewelType', 'x', 'не число')]
        for col, value, said in cases:
            tabs = sample_tables()
            tabs['Mods'][0][col] = value
            with self.assertRaises(dat_mods.ModsError, msg=col) as e:
                dat_mods.mods_from_tables(tabs, REF)
            self.assertIn(said, str(e.exception), col)
        # меток больше, чем весов: у одной строки — замечание (лишнее отброшено, как у repoe-fork), у многих — отказ
        tabs = sample_tables()
        tabs['Mods'][0]['SpawnWeight_Values'] = [1, 1]
        mods, notes = dat_mods.mods_from_tables(tabs, REF)
        self.assertEqual(len(mods['IncreasedLife1']['spawn_weights']), 2)
        self.assertTrue(any('меток выпадения не столько же' in n for n in notes))
        tabs = sample_tables()
        tabs['Mods'] = [mod_row('M%d' % i, 0, 1, [(1, [1, 2])], tags=(1, 0), weights=(1,)) for i in range(10)]
        with self.assertRaises(dat_mods.ModsError) as e:
            dat_mods.mods_from_tables(tabs, {'M0': {'domain': 'item', 'generation_type': 'prefix'}})
        self.assertIn('со сдвигом', str(e.exception))

    def test_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            write_raw(tmp / 'tables', sample_tables())
            (tmp / 'ref.json').write_text(json.dumps(REF), encoding='utf-8')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = dat_mods.main(['--tables', str(tmp / 'tables'), '--out', str(tmp / 'out'), '--ref', str(tmp / 'ref.json')])
            # шесть записей — check_mods их не примет (меньше 1000 префиксов и суффиксов вещей): отказ, ничего не записано
            self.assertEqual(code, dat_mods.REFUSED)
            self.assertIn('ОТКАЗ', out.getvalue())
            self.assertFalse((tmp / 'out' / 'mods.json').exists())
            # таблица с 1200 аффиксами вещей — записано, сверка печатается
            tabs = sample_tables()
            tabs['Mods'] += [mod_row('Many%d' % i, 0, 1 + i % 80, [(1, [5, 10])], gen=1 + i % 2, tags=(1, 0), weights=(1, 0))
                             for i in range(1200)]
            write_raw(tmp / 'tables', tabs)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = dat_mods.main(['--tables', str(tmp / 'tables'), '--out', str(tmp / 'out'), '--ref', str(tmp / 'ref.json'),
                                      '--compare', str(tmp / 'ref.json')])
            self.assertEqual(code, dat_mods.OK, out.getvalue())
            got = json.loads((tmp / 'out' / 'mods.json').read_text(encoding='utf-8'))
            self.assertEqual(len(got), 1206)
            self.assertIn('сверка с', out.getvalue())


class ChecksTest(unittest.TestCase):

    def test_check_mods(self):
        good = many_affixes()
        self.assertEqual(dat_mods.check_mods(good), [])
        self.assertEqual(dat_mods.check_mods({}), ['аффиксов нет'])
        self.assertIn('меньше 1000', dat_mods.check_mods(many_affixes(10))[0])
        bad = json.loads(json.dumps(good))
        for m in list(bad.values())[:300]:
            m['stats'][0]['min'] = 999
            m['required_level'] = 500
        del bad['IncreasedLife1']
        found = dat_mods.check_mods(bad)
        self.assertTrue(any('«от» больше «до»' in n for n in found))
        self.assertTrue(any('уровень не число 0–100' in n for n in found))
        self.assertTrue(any('IncreasedLife1' in n for n in found))
        zero = json.loads(json.dumps(good))
        for m in zero.values():
            m['spawn_weights'] = [{'tag': 'default', 'weight': 0}]
        self.assertTrue(any('нет веса выпадения' in n for n in dat_mods.check_mods(zero)))
        wraps = json.loads(json.dumps(good))
        for m in wraps.values():
            m['radius_jewel_type'] = 3
        self.assertEqual(dat_mods.check_mods(wraps), [])
        for m in list(wraps.values())[:100]:
            m['radius_jewel_type'] = 70000
        self.assertTrue(any('radius_jewel_type' in n for n in dat_mods.check_mods(wraps)))

    def test_shape_the_refresh_expects(self):
        """Проверка формы источников catalog/refresh.py (SHAPES['mods.json']) принимает то, что пишет модуль."""
        kind, least, keys = refresh.SHAPES['mods.json']
        self.assertEqual(refresh.check_shape('mods.json', many_affixes(), kind, least, keys), [])
        mods, _ = dat_mods.mods_from_tables(sample_tables(), REF)
        self.assertTrue(all(k in mods['IncreasedLife1'] for k in keys))

    def test_diff_and_compare(self):
        a = {'x': {'stats': [{'id': 's', 'min': 1, 'max': 2}], 'name': 'A', 'domain': 'item', 'generation_type': 'prefix'},
             'y': {'stats': [{'id': 's', 'min': 1, 'max': 3}], 'name': 'B', 'domain': 'item', 'generation_type': 'prefix'},
             'n': {'stats': [], 'name': 'N', 'domain': 'item', 'generation_type': 'prefix'}}
        b = {'x': {'stats': [{'id': 's', 'min': 1, 'max': 2}], 'name': 'A2', 'domain': 'item', 'generation_type': 'prefix',
                   'is_essence_only': False},
             'y': {'stats': [{'id': 's', 'min': 1, 'max': 2}], 'name': 'B', 'domain': 'item', 'generation_type': 'prefix'},
             'g': {'stats': [], 'name': 'G', 'domain': 'item', 'generation_type': 'prefix'}}
        self.assertEqual(dat_mods.diff_mods(a, b, ('name', 'is_essence_only')),
                         [('g', 'запись', False, True), ('n', 'запись', True, False), ('x', 'name', 'A', 'A2')])
        c = dat_mods.compare(a, b)
        self.assertEqual((c['new'], c['gone'], c['restat'], c['same']), (['n'], ['g'], ['y'], ['x']))
        self.assertEqual(c['fields'], {'name': ['x']})


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


@unittest.skipUnless((NEW_TABLES / 'Mods.json.gz').is_file() and OLD_MODS.is_file(),
                     'нет таблиц игры 1.0.0.2 (work/dat/1.0.0.2) или mods.json 0.5.5.10')
class RealNewTest(unittest.TestCase):
    """Таблицы 1.0.0.2 против mods.json 0.5.5.10 (замер 11.12.2026: префиксов и суффиксов вещей 2 586 -> 2 703; с тем же
    id другие числа у 185, новых 151, убрано 34). У аффиксов вещей с прежними статами домен, род, тип, группы и статы не
    меняла игра ни у одного — поэтому они должны совпасть все; веса, метки свойства, имена и уровни игра в 1.0 правила
    (квивер без добавочного урона, британские написания, «Additional Charm» с 45 …) — им допуск."""

    @classmethod
    def setUpClass(cls):
        cls.old = load(OLD_MODS)
        cls.mods, cls.notes = dat_mods.mods_from_dat(NEW_TABLES, cls.old)

    def test_checks_and_counts(self):
        self.assertEqual(dat_mods.check_mods(self.mods), [])
        c = dat_mods.compare(self.mods, self.old, dat_mods.item_affix)
        self.assertEqual(sum(1 for m in self.mods.values() if dat_mods.item_affix(m)), 2703)
        self.assertEqual((len(c['new']), len(c['gone']), len(c['restat']), len(c['same'])), (151, 34, 185, 2367))
        for field in ('domain', 'generation_type', 'type', 'groups', 'stats'):
            self.assertNotIn(field, c['fields'], field)
        self.assertLess(len(c['fields'].get('spawn_weights', ())), len(c['same']) * 0.15)
        self.assertLess(len(c['fields'].get('required_level', ())), 20)

    def test_renumbered_domains(self):
        """1.0 сдвинула номера доменов с 29-го на +2 — имена прежние; новые номера 29, 30, 40 — без имени."""
        doms = {m['domain'] for m in self.mods.values()}
        for name in ('item', 'misc', 'desecrated', 'area', 'expedition_relic', 'tablet', 'sentinel', 'incursion_limb'):
            self.assertIn(name, doms)
        for num in ('29', '30', '40'):
            self.assertIn(num, doms)
        self.assertEqual(self.mods['ReforgedPrefix1']['domain'], '29')

    def test_radius_wrap_from_the_game(self):
        """Обёртка радиуса из таблицы игры: у свойств утерянных 1 (малые узлы) или 2 (значимые), у четырёх со своей строкой —
        3, у прочих записей — 3. Двойники простых свойств, которых не знала таблица торговли (ловушки, Sand Disk), — тоже с
        обёрткой; слова Small / Notable у всех 56 строк poe2db «Time-Lost Ruby» — те же (11.12.2026)."""
        radius = [m for m in self.mods.values() if m['domain'] in ('misc', 'desecrated')
                  and m['generation_type'] in ('prefix', 'suffix') and any(w['tag'].endswith('radius_jewel') and w['weight'] for w in m['spawn_weights'])]
        self.assertEqual(collections.Counter(m['radius_jewel_type'] for m in radius), {1: 80, 2: 86, 3: 4})
        self.assertEqual([self.mods[k]['radius_jewel_type'] for k in ('JewelRadiusTrapDamage', 'JewelRadiusSanddiskArea',
                                                                        'JewelRadiusLargeSize', 'IncreasedLife1')], [1, 2, 3, 3])
        self.assertEqual({m['radius_jewel_type'] for m in self.mods.values() if dat_mods.item_affix(m)}, {3})

    def test_rows_checked_on_poe2db(self):
        """Ступени, сверенные 11.12.2026 со страницами poe2db (данные 1.0): жезл — «more Spell Damage», посох — скорость
        сотворения чар, доспех — здоровье, скипетр — уровень умений приспешников."""
        def tier(mid):
            m = self.mods[mid]
            return m['name'], m['required_level'], m['generation_type'], [(s['min'], s['max']) for s in m['stats']]
        self.assertEqual(tier('MoreSpellDamageOnWeapon8'), ('Runic', 80, 'prefix', [(52, 57)]))
        self.assertEqual(tier('IncreasedCastSpeedTwoHand7'), ('of Finesse', 80, 'suffix', [(43, 48)]))
        self.assertEqual(tier('IncreasedLife13'), ('Prime', 80, 'prefix', [(225, 250)]))
        self.assertEqual(tier('SpellDamage6'), ("Incanter's", 75, 'prefix', [(39, 45)]))
        self.assertFalse(any(w['weight'] for w in self.mods['SpellDamageOnWeapon1']['spawn_weights']))
        minion = [m for m in self.mods.values() if m['type'] == 'GlobalIncreaseMinionSpellSkillGemLevelWeapon'
                  and dat_mods.item_affix(m) and any(w['tag'] == 'sceptre' and w['weight'] for w in m['spawn_weights'])]
        self.assertEqual(sorted((m['required_level'], m['stats'][0]['min']) for m in minion), [(2, 1), (25, 2), (55, 3), (78, 4)])


@unittest.skipUnless((OLD_BESTIARY / 'Mods.json.gz').is_file() and (OLD_BESTIARY / 'Stats.json.gz').is_file()
                     and OLD_MODS.is_file(), 'нет выгрузки бестиария 0.5.5.10 или mods.json 0.5.5.10')
class RealOldStatsTest(unittest.TestCase):
    """Выгрузка бестиария 0.5.5.10 (столбцы Id, Domain, GenerationType, статы) против mods.json repoe-fork той же версии:
    статы с пределами — во всех 16 911 записях, номера доменов и родов -> имена — без единого расхождения."""

    def test_stats_and_names(self):
        rows = dat_mods.read_table(OLD_BESTIARY, 'Mods')
        stat_ids = [r['Id'] for r in dat_mods.read_table(OLD_BESTIARY, 'Stats')]
        old = load(OLD_MODS)
        slots = dat_mods.stat_slots(rows[0])
        self.assertEqual(slots, list(range(1, 9)))
        self.assertEqual([r['Id'] for r in rows], list(old))
        bad = [r['Id'] for i, r in enumerate(rows) if dat_mods.stats_of(r, slots, stat_ids, i) != old[r['Id']]['stats']]
        self.assertEqual(bad, [])
        for col, field in (('Domain', 'domain'), ('GenerationType', 'generation_type')):
            names, notes = dat_mods.names_from_ref(rows, old, col, field)
            self.assertEqual(notes, [])
            self.assertTrue(all(names[r[col]] == old[r['Id']][field] for r in rows))


@unittest.skipUnless(all((OLD_TABLES / (t + '.json.gz')).is_file() for t in dat_mods.TABLES) and OLD_MODS.is_file(),
                     'нет полных таблиц игры 0.5.5.10 (work/dat/0.5.5.10)')
class RealOldFullTest(unittest.TestCase):
    """Полные таблицы 0.5.5.10 -> модуль даёт прежний mods.json поле в поле (кроме is_essence_only, если его столбца нет)."""

    def test_same_as_repoe(self):
        old = load(OLD_MODS)
        mods, _ = dat_mods.mods_from_dat(OLD_TABLES, old)
        self.assertEqual(dat_mods.diff_mods(mods, old), [])


if __name__ == '__main__':
    unittest.main()
