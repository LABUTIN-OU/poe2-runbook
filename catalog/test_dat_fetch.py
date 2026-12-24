# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки без сети: catalog/dat_fetch.py (таблицы игры с сервера обновлений GGG одной командой), catalog/dat_world.py
(зоны из таблиц игры в виде world_areas.json) и ранний каталог catalog/refresh.py --early.

    python -X utf8 -m unittest catalog.test_dat_fetch

Сеть, Node и pathofexile-dat подменяются; catalog/dat_pack.py, проверки refresh.check_dat и сборщик каталога — настоящие.
На нынешних данных проекта (catalog/sources, catalog/data): зоны из таблиц игры равны world_areas.json выгрузки
repoe-fork, а ранний каталог из тех же данных равен поставленному знак в знак (кроме номера версии).
"""
import contextlib
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import build  # noqa: E402
import dat_fetch  # noqa: E402
import dat_pack  # noqa: E402
import dat_world  # noqa: E402
import gamedata  # noqa: E402
import refresh  # noqa: E402

SOURCES = ROOT / 'catalog' / 'sources'
DATA = ROOT / 'catalog' / 'data'
BASE = build.current(SOURCES) if (SOURCES / 'current.txt').is_file() else None
HAVE_REAL = bool(BASE and (BASE / 'world_areas.json').is_file() and (BASE / 'dat' / 'WorldAreas.json.gz').is_file()
                 and gamedata.load(DATA) is not None)
# Текущие источники — ранние («…-early»: таблицы игры новой версии, остальное от полной прежней): сравнить ранний путь
# с полным на одних данных нельзя — у ранних источников нет выгрузки repoe-fork своей версии и нет полной версии
# «под ними». Такие проверки идут, когда текущей стоит полная версия.
FULL = bool(BASE) and not BASE.name.endswith('-early')
NEED_FULL = 'текущие источники каталога — ранние (-early): нужна полная версия (выгрузка repoe-fork)'
URL = 'https://patch-poe2.poecdn.com/0.5.5.10/'
SPEC = dat_fetch.spec_of()


def server_answer(url=URL):
    """Ответ сервера обновлений, как он пришёл 2026-11-26 (193 байта): [2][33 нуля][длина][адрес UTF-16LE] дважды."""
    s = url.encode('utf-16le')
    return b'\x02' + b'\x00' * 33 + bytes([len(url)]) + s + bytes([len(url)]) + s


def write_dat(folder, name, packed):
    (Path(folder) / 'dat').mkdir(parents=True, exist_ok=True)
    (Path(folder) / 'dat' / ('%s.json.gz' % name)).write_bytes(gzip.compress(json.dumps(packed).encode('utf-8')))


def zone_rows(n=60):
    """Маленький мир: n зон по кругу (связи взаимные), 3 города, точка перехода у каждой второй, у каждой — босс."""
    ids = ['G1_town', 'G2_town', 'G3_town', 'G1_1'] + ['Z%d' % i for i in range(4, n)]
    rows = []
    for i, code in enumerate(ids):
        rows.append({'_index': i, 'Id': code, 'Name': 'Zone %d' % i, 'Act': 1, 'IsTown': i < 3, 'AreaLevel': i % 70,
                     'HasWaypoint': i % 2 == 0, 'Connections': [(i - 1) % n, (i + 1) % n],
                     'ParentTown': None if i < 3 else 0, 'Bosses_MonsterVarietiesKeys': [i % 70],
                     # мягкие столбцы: флаг входа — номер зоны; Z10–Z13 поднимают флаги входа в Z20 и Z21
                     'FlagOnEntered': [i], 'QuestFlags': [20, 21] if 10 <= i <= 13 else []})
    return rows


def monster_rows(n=70):
    return [{'_index': i, 'Id': 'Metadata/Monsters/M%d' % i, 'Name': 'Monster %d' % i} for i in range(n)]


def table_rows(name, columns, rows=10):
    """Строки таблицы, которые проходят refresh.check_dat: значения того вида и опоры."""
    if name == 'WorldAreas':
        return zone_rows()
    if name == 'MonsterVarieties':
        return monster_rows()
    out = []
    for i in range(rows):
        row = {'_index': i}
        for c in columns:
            kind = refresh.DAT_TYPES.get(c)
            row[c] = i if kind is int else False if kind is bool else [] if kind is list else '%s %d' % (c, i)
        if 'Id' in columns:
            row['Id'] = ('Metadata/Characters/C%d' if name == 'Characters' else 'Metadata/X/%d') % i
            if name == 'ClientStrings':
                row['Id'] = 'GameName' if i == 0 else 'S%d' % i
        out.append(row)
    return out


def fake_export(export, widths, patch, wide=None, config=None):
    """Что кладёт pathofexile-dat: tables/<Language>/<Table>.json (только столбцы запроса config), files/<путь через @>,
    кэш пакетов."""
    asked = {t['name']: set(t['columns']) for t in (config or {}).get('tables') or []}
    for t in SPEC['tables']:
        rows = table_rows(t['name'], t['columns'])
        if t['name'] in asked:
            rows = [{k: v for k, v in r.items() if k == '_index' or k in asked[t['name']]} for r in rows]
        for lang, mark in (('English', None), ('Russian', 'ру'), ('Turkish', 'tü')):
            folder = Path(export) / 'tables' / lang
            folder.mkdir(parents=True, exist_ok=True)
            local = [dict(r, **{k: '%s %s' % (mark, v) for k, v in r.items() if k in ('Name', 'Text') and isinstance(v, str)})
                     if mark else r for r in rows]
            (folder / (t['name'] + '.json')).write_text(json.dumps(local), encoding='utf-8')
    files = Path(export) / 'files'
    files.mkdir(parents=True, exist_ok=True)
    for name in SPEC.get('files') or []:
        (files / dat_fetch.exported_name(name)).write_bytes('описания'.encode('utf-16'))
    for name, width in widths.items():
        width = (wide or {}).get(name, width)
        body = (3).to_bytes(4, 'little') + b'\x01' * (3 * width) + dat_fetch.VDATA + b'\x00' * 8
        (files / dat_fetch.exported_name(dat_fetch.table_file(name))).write_bytes(body)
    cache = Path(export) / '.cache' / patch
    cache.mkdir(parents=True, exist_ok=True)
    (cache / '_.index.bin').write_bytes(b'i' * 1000)
    (cache / 'Folders@data.bundle.bin').write_bytes(b'b' * 500)


class PatchVersionTest(unittest.TestCase):
    """Версия патча: сервер обновлений GGG — главный, сторонние — для сверки."""

    def test_patch_server_answer(self):
        self.assertEqual(dat_fetch.parse_patch_answer(server_answer()), '0.5.5.10')
        self.assertEqual(dat_fetch.parse_patch_answer(server_answer('https://patch-poe2.poecdn.com/1.0.0.1.2/')),
                         '1.0.0.1.2')
        self.assertEqual(dat_fetch.parse_patch_answer(b'\x07\x00' + URL.encode('utf-16le')), '0.5.5.10')   # другой заголовок
        self.assertIsNone(dat_fetch.parse_patch_answer(b'\x02' + b'\x00' * 40))
        self.assertIsNone(dat_fetch.parse_patch_answer(server_answer('https://evil.example/0.5.5.10/')))

    def test_ask_reads_until_the_address(self):
        answer = server_answer()

        class Sock:
            sent = b''

            def __init__(self):
                self.parts = [answer[:50], answer[50:]]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def sendall(self, data):
                Sock.sent = data

            def recv(self, n):
                return self.parts.pop(0) if self.parts else b''

        got = dat_fetch.ask_patch_server(connect=lambda address, timeout: Sock())
        self.assertEqual((got, Sock.sent), ('0.5.5.10', b'\x01\x07'))

    def test_third_party(self):
        self.assertEqual(dat_fetch.parse_third_party(URL + '\n'), '0.5.5.10')
        self.assertEqual(dat_fetch.parse_third_party('{"poe":"3.30.0.4.3","poe2":"0.5.5.10"}'), '0.5.5.10')
        self.assertIsNone(dat_fetch.parse_third_party('{"poe2": "<b>"}'))
        self.assertIsNone(dat_fetch.parse_third_party('<html>Cloudflare</html>'))
        self.assertIsNone(dat_fetch.parse_third_party('{bad'))

    def test_answers_and_choice(self):
        def fail():
            raise OSError('timed out')
        ans = dat_fetch.patch_answers(ask=fail, get=lambda url: '{"poe2": "0.5.5.10"}' if 'obsoleet' in url else URL)
        self.assertTrue(ans['GGG'].startswith('нет: не ответил'))
        self.assertEqual(dat_fetch.choose_patch(ans), ('0.5.5.10', ['сервер GGG не ответил: версия — по сторонним']))
        self.assertEqual(dat_fetch.choose_patch({'GGG': '1.0.0.1', 'ggpk.exposed': '0.5.5.10'}),
                         ('1.0.0.1', ['сторонние называют 0.5.5.10 — они повторяют ответ GGG с задержкой: взят ответ GGG']))
        self.assertEqual(dat_fetch.choose_patch({'GGG': '1.0.0.1', 'ggpk.exposed': '1.0.0.1'}), ('1.0.0.1', []))
        with self.assertRaises(refresh.Refused):
            dat_fetch.choose_patch({'GGG': 'нет: x', 'ggpk.exposed': '1.0.0.1', 'poe-versions.obsoleet.org': '0.5.5.10'})
        with self.assertRaises(refresh.Refused) as e:
            dat_fetch.choose_patch({'GGG': 'нет: x', 'ggpk.exposed': 'нет: y'})
        self.assertIn('--patch', str(e.exception))


class SchemaTest(unittest.TestCase):
    """Схема dat-schema: столбцы из dat-export.json и ширина строки — как их считает pathofexile-dat."""

    def test_widths(self):
        table = {'name': 'T', 'validFor': 2, 'columns': [
            {'name': 'Id', 'type': 'string'}, {'name': 'Links', 'type': 'row', 'array': True},
            {'name': 'Parent', 'type': 'row'}, {'name': 'Boss', 'type': 'foreignrow'},
            {'name': 'Range', 'type': 'i32', 'interval': True}, {'name': 'Flag', 'type': 'bool'},
            {'name': 'Hash', 'type': 'u16'}, {'name': 'Kind', 'type': 'enumrow'}, {'name': 'K', 'type': 'f32'}]}
        self.assertEqual(dat_fetch.schema_width(table), 8 + 16 + 8 + 16 + 8 + 1 + 2 + 4 + 4)
        table['columns'].append({'name': 'Big', 'type': 'u64'})          # pathofexile-dat такой тип не читает
        self.assertIsNone(dat_fetch.schema_width(table))

    def test_check_schema(self):
        tables = [{'name': t['name'], 'validFor': 2, 'columns': [{'name': c, 'type': 'string'} for c in t['columns']]}
                  for t in SPEC['tables']]
        schema = {'version': dat_fetch.SCHEMA_FORMAT, 'createdAt': 1795638139, 'tables': tables}
        found, widths = dat_fetch.check_schema(schema, SPEC)
        self.assertEqual(found, [])
        self.assertEqual(widths['WorldAreas'], 8 * len([t for t in SPEC['tables'] if t['name'] == 'WorldAreas'][0]['columns']))
        # таблица только PoE1 с другими столбцами — как у pathofexile-dat: берётся вариант PoE2
        tables.append({'name': 'WorldAreas', 'validFor': 1, 'columns': [{'name': 'Id', 'type': 'string'}]})
        self.assertEqual(dat_fetch.table_schema(schema, 'WorldAreas')['validFor'], 2)
        broken = json.loads(json.dumps(schema))
        wa = dat_fetch.table_schema(broken, 'WorldAreas')
        wa['columns'] = [c for c in wa['columns'] if c['name'] != 'Bosses_MonsterVarietiesKeys']
        found, _ = dat_fetch.check_schema(broken, SPEC)
        self.assertEqual(found, ['схема: в таблице WorldAreas нет столбцов Bosses_MonsterVarietiesKeys (переименованы?)'])
        found, _ = dat_fetch.check_schema(dict(schema, version=8), SPEC)
        self.assertIn('--dat-version latest', found[0])
        self.assertIn('2026-', dat_fetch.schema_note(schema, b'{}'))

    def test_soft_columns(self):
        """Мягкие столбцы (уровни зон по прохождению): в запрос — только те, что знает схема; без них ни замечания, ни
        отказа; убрать ключ soft — запрос как до 11.12.2026."""
        self.assertEqual([t for t in SPEC['tables'] if t['name'] == 'WorldAreas'][0]['soft'], ['FlagOnEntered', 'QuestFlags'])
        base = [{'name': t['name'], 'validFor': 2, 'columns': [{'name': c, 'type': 'string'} for c in t['columns']]}
                for t in SPEC['tables']]

        def schema(*soft):
            tables = json.loads(json.dumps(base))
            [t for t in tables if t['name'] == 'WorldAreas'][0]['columns'] += [
                {'name': c, 'type': 'foreignrow', 'array': True} for c in soft]
            return {'version': dat_fetch.SCHEMA_FORMAT, 'tables': tables}
        asked = lambda cfg: [t for t in cfg['tables'] if t['name'] == 'WorldAreas'][0]['columns']   # noqa: E731
        plain = [t for t in SPEC['tables'] if t['name'] == 'WorldAreas'][0]['columns']
        for soft in (('FlagOnEntered', 'QuestFlags'), (), ('QuestFlags',)):
            sch = schema(*soft)
            self.assertEqual(dat_fetch.check_schema(sch, SPEC)[0], [], soft)      # нет мягкого — не замечание
            known = dat_fetch.soft_known(sch, SPEC)
            self.assertEqual(known, {'WorldAreas': list(soft)} if soft else {})
            self.assertEqual(asked(dat_fetch.config_for('1.0.0.1', SPEC, known)), plain + list(soft))
        self.assertEqual(dat_fetch.soft_note(SPEC, {'WorldAreas': ['QuestFlags']}),
                         'мягкие столбцы: WorldAreas.FlagOnEntered — в схеме нет; WorldAreas.QuestFlags — выгружается')
        # выключатель дня выхода — убрать ключ soft: запрос и проверки как до 11.12.2026
        off = json.loads(json.dumps(SPEC))
        for t in off['tables']:
            t.pop('soft', None)
        sch = schema('FlagOnEntered', 'QuestFlags')
        self.assertEqual((dat_fetch.soft_known(sch, off), dat_fetch.soft_note(off, {})), ({}, None))
        self.assertEqual(asked(dat_fetch.config_for('1.0.0.1', off, dat_fetch.soft_known(sch, off))), plain)

    def test_schema_source_of_the_installed_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / 'node_modules' / 'pathofexile-dat-schema' / 'dist'
            self.assertEqual(dat_fetch.schema_source(tmp), (dat_fetch.SCHEMA_URL, dat_fetch.SCHEMA_FORMAT))
            dist.mkdir(parents=True)
            (dist / 'index.js').write_text("export const SCHEMA_URL = 'https://example.org/s.json';", encoding='utf-8')
            (dist / 'types.js').write_text('export const SCHEMA_VERSION = 9;', encoding='utf-8')
            self.assertEqual(dat_fetch.schema_source(tmp), ('https://example.org/s.json', 9))


class TableFileTest(unittest.TestCase):
    """Файл таблицы .datc64: строк и ширина строки — так же, как их находит pathofexile-dat."""

    def test_shape(self):
        fixed = b'\x01' * 30
        body = (3).to_bytes(4, 'little') + fixed + dat_fetch.VDATA + b'\x00' * 8
        self.assertEqual(dat_fetch.dat_shape(body), (3, 10))
        # те же восемь байт внутри строк, не на границе строки — пропускаются
        trap = (4).to_bytes(4, 'little') + b'\x00' * 2 + dat_fetch.VDATA + b'\x00' * 30 + dat_fetch.VDATA + b'\x00' * 8
        self.assertEqual(dat_fetch.dat_shape(trap), (4, 10))
        self.assertEqual(dat_fetch.dat_shape((0).to_bytes(4, 'little') + dat_fetch.VDATA), (0, 0))
        with self.assertRaises(ValueError):
            dat_fetch.dat_shape((2).to_bytes(4, 'little') + b'\x00' * 20)

    def test_widths_against_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, width in (('A', 10), ('B', 12)):
                body = (2).to_bytes(4, 'little') + b'\x00' * (2 * width) + dat_fetch.VDATA
                (Path(tmp) / dat_fetch.exported_name(dat_fetch.table_file(name))).write_bytes(body)
            self.assertEqual(dat_fetch.check_widths(tmp, {'A': 10, 'B': 16, 'C': 8}), [('B', 12, 16), ('C', None, 8)])

    def test_config_and_file_names(self):
        cfg = dat_fetch.config_for('1.0.0.1', SPEC)
        self.assertEqual(cfg['patch'], '1.0.0.1')
        # из установленного клиента: в запросе папка игры, версии патча нет — программа выгрузки читает с диска
        local = dat_fetch.config_for('1.0.0.1', SPEC, steam=Path('C:/Game'))
        self.assertEqual((local.get('steam'), 'patch' in local), (str(Path('C:/Game')), False))
        self.assertEqual((local['tables'], local['files']), (cfg['tables'], cfg['files']))
        self.assertIn('Data/Balance/WorldAreas.datc64', cfg['files'])
        self.assertIn('data/statdescriptions/stat_descriptions.csd', cfg['files'])
        self.assertIn('Bosses_MonsterVarietiesKeys', [t for t in cfg['tables'] if t['name'] == 'WorldAreas'][0]['columns'])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'data@statdescriptions@x.csd').write_bytes(b'x')
            dat_fetch.flatten_files(tmp, ['data/statdescriptions/x.csd', 'data/missing.csd'])
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['x.csd'])


class WorkFolderTest(unittest.TestCase):
    """Рабочая папка — только вне проекта, удаляется только своя."""

    def test_outside_the_project_and_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj, work = Path(tmp) / 'proj', Path(tmp) / 'work'
            proj.mkdir()
            for bad in (proj / 'x', Path(tmp)):
                with self.assertRaises(refresh.Refused) as e:
                    dat_fetch.open_work(bad, proj)
                self.assertEqual(e.exception.code, refresh.USAGE)
            other = Path(tmp) / 'other'
            other.mkdir()
            (other / 'keep.txt').write_text('x', encoding='utf-8')
            with self.assertRaises(refresh.Refused):
                dat_fetch.open_work(other, proj)
            self.assertFalse(dat_fetch.remove_work(other))
            self.assertTrue((other / 'keep.txt').is_file())
            self.assertEqual(dat_fetch.open_work(work, proj), work)
            self.assertTrue((work / dat_fetch.MARK).is_file())
            self.assertEqual(dat_fetch.open_work(work, proj), work)          # своя — снова можно
            self.assertTrue(dat_fetch.remove_work(work))
            self.assertFalse(work.exists())


class ToolsTest(unittest.TestCase):
    """Node и pathofexile-dat: архив сверяется по SHA-256, пакет ставится без установочных скриптов."""

    @unittest.skipUnless(sys.platform == 'win32', 'архив Node.js качается только для Windows')
    def test_node_archive_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            def get(url, path):
                Path(path).write_bytes(b'not a zip')
                return 9
            with self.assertRaises(refresh.Refused) as e:
                dat_fetch.ensure_node(tmp, get=get)
            self.assertIn('архив Node.js не тот', str(e.exception))
            self.assertFalse((Path(tmp) / dat_fetch.NODE_ZIP).exists())

            def make_zip(names):
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, 'w') as z:
                    for n in names:
                        z.writestr(n, b'MZ')
                return buf.getvalue()
            good = make_zip([dat_fetch.NODE_ZIP[:-4] + '/node.exe', dat_fetch.NODE_ZIP[:-4] + '/node_modules/npm/bin/npm-cli.js'])
            with mock.patch.object(dat_fetch, 'NODE_SHA256', dat_fetch.hashlib.sha256(good).hexdigest()), \
                    mock.patch.object(dat_fetch, 'NODE_SIZE', len(good)):
                exe, size = dat_fetch.ensure_node(tmp, get=lambda url, path: Path(path).write_bytes(good))
                self.assertEqual((exe, size), (dat_fetch.node_home(tmp) / 'node.exe', len(good)))
                self.assertEqual(dat_fetch.ensure_node(tmp, get=None), (exe, 0))              # уже стоит — не качается
                self.assertEqual(dat_fetch.npm_cli(exe).name, 'npm-cli.js')
            evil = make_zip(['../evil.exe'])
            with tempfile.TemporaryDirectory() as tmp2, \
                    mock.patch.object(dat_fetch, 'NODE_SHA256', dat_fetch.hashlib.sha256(evil).hexdigest()), \
                    mock.patch.object(dat_fetch, 'NODE_SIZE', len(evil)):
                with self.assertRaises(refresh.Refused) as e:
                    dat_fetch.ensure_node(tmp2, get=lambda url, path: Path(path).write_bytes(evil))
                self.assertIn('путь вне папки', str(e.exception))

    def test_package_without_install_scripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            node = Path(tmp) / 'node' / 'node.exe'
            (node.parent / 'node_modules' / 'npm' / 'bin').mkdir(parents=True)
            (node.parent / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js').write_text('', encoding='utf-8')
            node.write_bytes(b'MZ')
            seen = {}

            def run(cmd, cwd, **kw):
                seen['cmd'], seen['cwd'] = cmd, cwd
                mods = Path(cwd) / 'node_modules'
                for name, ver in (('pathofexile-dat', '16.0.1'), ('pathofexile-dat-schema', '8.0.0'), ('ooz-wasm', '2.0.0')):
                    (mods / name).mkdir(parents=True, exist_ok=True)
                    (mods / name / 'package.json').write_text(json.dumps({'version': ver}), encoding='utf-8')
                (mods / 'pathofexile-dat' / 'dist' / 'cli').mkdir(parents=True, exist_ok=True)
                (mods / 'pathofexile-dat' / 'dist' / 'cli' / 'run.js').write_text('', encoding='utf-8')
                return mock.Mock(returncode=0, stdout='added 3 packages', stderr='')
            with contextlib.redirect_stdout(io.StringIO()):
                cli, versions = dat_fetch.ensure_package(tmp, node, run=run)
            self.assertTrue(cli.is_file())
            self.assertEqual(versions, {'pathofexile-dat': '16.0.1', 'pathofexile-dat-schema': '8.0.0', 'ooz-wasm': '2.0.0'})
            for flag in ('--ignore-scripts', '--no-audit', '--userconfig', '--cache', 'pathofexile-dat@16.0.1'):
                self.assertIn(flag, seen['cmd'])
            self.assertTrue(all(Path(seen['cmd'][i + 1]).parent == Path(tmp)
                                for i, c in enumerate(seen['cmd']) if c in ('--userconfig', '--cache')))
            again = dat_fetch.ensure_package(tmp, node, run=None)         # стоит той же версии — npm не зовётся
            self.assertEqual(again, (cli, versions))

    def test_export_run_and_watchdog(self):
        """Выгрузка: пакеты считаются по строкам pathofexile-dat; зависла (загрузки у неё без тайм-аута) — снимается."""
        lines = ['Loading bundles index...\n', 'Loading from CDN: a.bundle.bin ...\n', 'Loading from CDN: b.bundle.bin ...\n',
                 'Exporting table "Data/Balance/BackendErrors"\n', 'Exporting table "Data/Balance/WorldAreas"\n',
                 'Table "WorldAreas" doesn\'t have a column named "Bosses".\n']

        class Proc:
            def __init__(self, hang):
                self.hang, self.killed = hang, threading.Event()
                self.stdout = self.out()

            def out(self):
                yield from lines
                if self.hang:
                    self.killed.wait(10)

            def kill(self):
                self.killed.set()

            def wait(self):
                return 1 if self.killed.is_set() else 0
        shown = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(shown):
            export, log = Path(tmp) / 'export', Path(tmp) / 'export.log'
            export.mkdir()
            seen = {}

            def popen(cmd, **kw):
                seen.update(cmd=cmd, cwd=kw['cwd'])
                return Proc(False)
            self.assertEqual(dat_fetch.run_export('node', 'run.js', 'schema.min.json', export, log, popen=popen), (0, 2))
            self.assertEqual(shown.getvalue().splitlines(), ['   Loading bundles index...',
                                                             '   Table "WorldAreas" doesn\'t have a column named "Bosses".'])
            self.assertIn('BackendErrors', log.read_text(encoding='utf-8'))        # в журнале — всё
            self.assertEqual((seen['cmd'][1:], seen['cwd']),
                             ([str(Path(tmp) / 'run-export.mjs'), 'run.js', 'schema.min.json'], str(export)))
            runner = (Path(tmp) / 'run-export.mjs').read_text(encoding='utf-8')
            self.assertIn("endsWith('/schema.min.json')", runner)
            # защита от пропавшего списка спрайтов — в коде запуска (поведение — test_runner_survives_a_missing_sprite_list)
            self.assertIn("e.name === 'NoFileInfoError' && SPRITE_LIST.test(fullPath)", runner)
            self.assertTrue(all(dat_fetch.re.fullmatch(r'Art/UI\w*Images\d*\.txt', p) for p in (
                'Art/UIImages1.txt', 'Art/UIDivinationImages.txt', 'Art/UIShopImages.txt')))
            code, n = dat_fetch.run_export('node', 'run.js', 's', export, log, popen=lambda cmd, **kw: Proc(True),
                                           timeout=0.2)
            self.assertEqual((code, n), (1, 2))
            self.assertIn('не уложилась в 0 с', log.read_text(encoding='utf-8'))

    def test_runner_survives_a_missing_sprite_list(self):
        """Списка спрайтов в версии игры нет (1.0.0.1: Art/UIDivinationImages.txt) — выгрузка идёт дальше; нет другого
        файла — отказ остаётся. Запуск настоящим Node с подменённым пакетом; схема — из проверенного файла, без сети."""
        node = dat_fetch.node_home(dat_fetch.WORK) / 'node.exe'
        node = node if node.is_file() else (Path(shutil.which('node')) if shutil.which('node') else None)
        if node is None:
            self.skipTest('Node нет ни в рабочей папке загрузки (%s), ни в PATH' % dat_fetch.WORK)
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()) as shown:
            dist = Path(tmp) / 'pkg' / 'dist'
            (dist / 'bundles').mkdir(parents=True)
            (dist / 'cli').mkdir()
            (dist.parent / 'package.json').write_text('{"type": "module"}', encoding='utf-8')
            (dist / 'bundles' / 'load-util.js').write_text(
                "export class NoFileInfoError extends Error {\n"
                "  constructor(p) { super('no info'); this.path = p; this.name = 'NoFileInfoError'; }\n}\n"
                "export class FileLoader {\n  async getFileContents(fullPath) {\n"
                "    if (fullPath === 'Art/UIDivinationImages.txt' || fullPath === 'data/absent.csd') "
                "throw new NoFileInfoError(fullPath);\n"
                "    return '\"a\" \"b\" 1 2 3 4';\n  }\n}\n", encoding='utf-8')
            (dist / 'cli' / 'run.js').write_text(
                "import { FileLoader } from '../bundles/load-util.js';\n"
                "const loader = new FileLoader();\n"
                "for (const p of ['Art/UIImages1.txt', 'Art/UIDivinationImages.txt', 'Art/UIShopImages.txt']) {\n"
                "  console.log('LIST ' + p + ' = ' + await loader.getFileContents(p));\n}\n"
                "console.log('SCHEMA ' + await (await fetch('https://example.invalid/x/schema.min.json')).text());\n"
                "try { await loader.getFileContents('data/absent.csd'); console.log('NO THROW'); }\n"
                "catch (e) { console.log('THROWN ' + e.name + ' ' + e.path); }\n", encoding='utf-8')
            schema = Path(tmp) / 'schema.min.json'
            schema.write_text('{"x": 1}', encoding='utf-8')
            export, log = Path(tmp) / 'export', Path(tmp) / 'export.log'
            export.mkdir()
            code, n = dat_fetch.run_export(node, dist / 'cli' / 'run.js', schema, export, log)
            said = log.read_text(encoding='utf-8')
            self.assertEqual((code, n), (0, 0), said)
            self.assertIn('LIST Art/UIImages1.txt = "a" "b" 1 2 3 4', said)                 # список на месте — как есть
            self.assertIn('LIST Art/UIDivinationImages.txt = "-" "-" 0 0 0 0', said)         # списка нет — пустая запись
            self.assertIn('SCHEMA {"x": 1}', said)
            self.assertIn('THROWN NoFileInfoError data/absent.csd', said)                    # не список спрайтов — отказ
            self.assertNotIn('NO THROW', said)
            self.assertEqual(shown.getvalue().splitlines(),
                             ['   Sprite list is absent in this patch, skipped: Art/UIDivinationImages.txt'])
            # пакета другого устройства (нет dist/bundles/load-util.js) защита не ломает: выгрузка идёт как раньше
            (dist / 'bundles' / 'load-util.js').unlink()
            (dist / 'cli' / 'run.js').write_text("console.log('PLAIN RUN');\n", encoding='utf-8')
            code, n = dat_fetch.run_export(node, dist / 'cli' / 'run.js', schema, export, log)
            said = log.read_text(encoding='utf-8')
            self.assertEqual(code, 0, said)
            self.assertIn('Sprite list guard is not set', said)
            self.assertIn('PLAIN RUN', said)


class ExtraLanguageTest(unittest.TestCase):
    """Турецкий: у игры — с 1.0 (Data/Balance/Turkish), у pathofexile-dat 16.0.1 в списке языков его нет. Запуск дописывает
    его в конец списка языков PoE2, когда модуль выгрузки таблиц загружается (английский — первым: он подставляется там,
    где таблицы языка нет); язык уже в списке — не дописывает. Настоящий Node, подменённый пакет."""

    def run_list(self, languages):
        node = dat_fetch.node_home(dat_fetch.WORK) / 'node.exe'
        node = node if node.is_file() else (Path(shutil.which('node')) if shutil.which('node') else None)
        if node is None:
            self.skipTest('Node нет ни в рабочей папке загрузки (%s), ни в PATH' % dat_fetch.WORK)
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()):
            dist = Path(tmp) / 'pkg' / 'dist'
            (dist / 'cli').mkdir(parents=True)
            (dist.parent / 'package.json').write_text('{"type": "module"}', encoding='utf-8')
            (dist / 'cli' / 'export-tables.js').write_text(
                "const TRANSLATIONS_POE2 = [\n" + ',\n'.join("    { name: '%s', path: '%s' }" % x for x in languages)
                + "\n];\nexport const names = () => TRANSLATIONS_POE2.map(t => t.name + '=' + t.path);\n", encoding='utf-8')
            (dist / 'cli' / 'run.js').write_text(
                "import { names } from './export-tables.js';\nconsole.log('LIST ' + names().join(';'));\n", encoding='utf-8')
            schema = Path(tmp) / 'schema.min.json'
            schema.write_text('{}', encoding='utf-8')
            export, log = Path(tmp) / 'export', Path(tmp) / 'export.log'
            export.mkdir()
            code, _ = dat_fetch.run_export(node, dist / 'cli' / 'run.js', schema, export, log)
            said = log.read_text(encoding='utf-8')
        self.assertEqual(code, 0, said)
        line = next(x for x in said.splitlines() if x.startswith('LIST '))
        return line[5:].split(';'), said

    def test_turkish_goes_to_the_end_of_the_list(self):
        got, said = self.run_list([('English', 'Data/Balance'), ('Russian', 'Data/Balance/Russian'),
                                   ('Traditional Chinese', 'Data/Balance/Traditional Chinese')])
        self.assertEqual(got, ['English=Data/Balance', 'Russian=Data/Balance/Russian',
                               'Traditional Chinese=Data/Balance/Traditional Chinese', 'Turkish=Data/Balance/Turkish'])
        self.assertIn('Extra languages: Turkish', said)

    def test_a_language_already_in_the_list_stays_once(self):
        got, said = self.run_list([('English', 'Data/Balance'), ('Turkish', 'Data/Balance/Turkish')])
        self.assertEqual(got, ['English=Data/Balance', 'Turkish=Data/Balance/Turkish'])
        self.assertNotIn('Extra languages:', said)

    def test_saved_schema_without_network(self):
        """--schema ФАЙЛ: схема таблиц — из сохранённого файла (та же, что у прежней выгрузки этой версии), без загрузки."""
        tables = [{'name': t['name'], 'validFor': 2, 'columns': [{'name': c, 'type': 'string'} for c in t['columns']]}
                  for t in SPEC['tables']]
        body = json.dumps({'version': dat_fetch.SCHEMA_FORMAT, 'createdAt': 1795638139, 'tables': tables}).encode('utf-8')
        with tempfile.TemporaryDirectory() as tmp:
            saved, work = Path(tmp) / 'saved.json', Path(tmp) / 'work'
            saved.write_bytes(body)
            work.mkdir()
            args = dat_fetch.argparse.Namespace(node=None, dat_version=dat_fetch.DAT_VERSION, schema=str(saved), root=None)
            got = {}

            def no_net(*a, **k):
                raise AssertionError('сеть не нужна')
            with mock.patch.object(dat_fetch, 'ensure_node', lambda w: (Path('node.exe'), 0)), \
                    mock.patch.object(dat_fetch, 'ensure_package', lambda w, n, v: (Path('run.js'), {'pathofexile-dat': v})), \
                    mock.patch.object(dat_fetch.urllib.request, 'urlopen', no_net), \
                    contextlib.redirect_stdout(io.StringIO()) as shown:
                node, cli, versions, schema, raw, path, widths = dat_fetch.prepare_tools(args, work, {}, got)
            self.assertEqual((raw, path.read_bytes(), got['schema']), (body, body, 0))
            self.assertEqual(sorted(widths), sorted(t['name'] for t in SPEC['tables']))
            self.assertIn('без загрузки', shown.getvalue())


class WorldTest(unittest.TestCase):
    """Зоны из таблиц игры — в виде world_areas.json; ссылка вне таблицы и «не те» связи — отказ."""

    def pack(self, folder, zones=None, monsters=None, drop=()):
        rows = zones or zone_rows()
        cols = [c for c in dat_world.COLUMNS if c not in drop]
        write_dat(folder, 'WorldAreas', dat_pack.pack_table('WorldAreas', {
            'en': rows, 'ru': [dict(r, Name='ру ' + r['Name']) for r in rows]}, cols))
        write_dat(folder, 'MonsterVarieties', dat_pack.pack_table('MonsterVarieties', {'en': monsters or monster_rows()},
                                                                  ['Id', 'Name']))

    def test_world_from_dat(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = zone_rows()
            rows[3]['Connections'] = [0, 4, 4]                       # повтор связи — как в данных игры (G1_town)
            self.pack(tmp, rows)
            world = dat_world.world_from_dat(tmp)
            self.assertEqual(world['G1_1'], {'id': 'G1_1', 'name': 'Zone 3', 'act': 1, 'is_town': False, 'has_waypoint': False,
                                             'connections': ['G1_town', 'Z4', 'Z4'], 'area_level': 3,
                                             'parent_town': 'G1_town', 'bosses': ['Metadata/Monsters/M3']})
            self.assertIsNone(world['G2_town']['parent_town'])
            self.assertEqual(dat_world.check_world(world), [])
            self.assertEqual(build.build_areas(world)['G1_1']['links'], ['G1_town', 'Z4', 'Z4'])

    def test_shifted_or_old_tables_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = zone_rows()
            rows[5]['Bosses_MonsterVarietiesKeys'] = [123456]          # сдвиг: число не номер строки
            self.pack(tmp, rows)
            with self.assertRaises(dat_world.WorldError) as e:
                dat_world.world_from_dat(tmp)
            self.assertIn('вне таблицы MonsterVarieties', str(e.exception))
        with tempfile.TemporaryDirectory() as tmp:
            self.pack(tmp, drop=dat_world.LINK_COLUMNS)               # выгрузка до 26.11.2026
            with self.assertRaises(dat_world.WorldError) as e:
                dat_world.world_from_dat(tmp)
            self.assertIn('catalog/dat_fetch.py', str(e.exception))

    def test_check_world(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.pack(tmp)
            good = dat_world.world_from_dat(tmp)
        bad = json.loads(json.dumps(good))
        codes = list(bad)
        for i, a in enumerate(bad.values()):
            a['connections'] = [codes[(i + 1) % len(codes)], codes[(i + 2) % len(codes)]]   # связи в одну сторону
            a['bosses'] = ['Art/x%d' % i]
        found = dat_world.check_world(bad)
        self.assertIn('связи зон почти не взаимные — столбец связей прочитан не так', found)
        self.assertIn('боссы зон не вида Metadata/Monsters/… — столбец прочитан не так', found)
        del bad['G1_1']
        self.assertIn('нет первой зоны G1_1 акта 1', dat_world.check_world(bad))
        self.assertEqual(dat_world.check_world({}), ['зон нет'])
        self.assertEqual(dat_world.diff_world(good, good), [])
        other = json.loads(json.dumps(good))
        other['G1_1']['bosses'] = []
        self.assertEqual(dat_world.diff_world(good, other), [('G1_1', 'bosses', ['Metadata/Monsters/M3'], [])])

    def test_optional_link_columns_in_check_dat(self):
        """Таблицы, выгруженные до 26.11.2026 (без связей зон), проверку проходят; связи не того вида — нет."""
        with tempfile.TemporaryDirectory() as tmp:
            for t in SPEC['tables']:
                rows = table_rows(t['name'], t['columns'])
                cols = [c for c in t['columns'] if t['name'] != 'WorldAreas' or c not in dat_world.LINK_COLUMNS]
                write_dat(tmp, t['name'], dat_pack.pack_table(t['name'], {'en': rows}, cols))
            for name in SPEC.get('files') or []:
                (Path(tmp) / 'dat' / (Path(name).name + '.gz')).write_bytes(gzip.compress(b'x'))
            self.assertEqual(refresh.check_dat(Path(tmp)), [])
            rows = zone_rows()
            for r in rows:
                r['Connections'] = 'garbage'
            write_dat(tmp, 'WorldAreas', dat_pack.pack_table('WorldAreas', {'en': rows}, dat_world.COLUMNS))
            self.assertIn('столбец Connections — значения не того вида', refresh.check_dat(Path(tmp))[0])


class FetchFlowTest(unittest.TestCase):
    """Весь путь dat_fetch без сети: подменены версия, Node, схема и сама выгрузка; dat_pack и проверки — настоящие."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.proj, self.work = base / 'proj', base / 'work'
        self.proj.mkdir()
        self.widths = {t['name']: 16 for t in SPEC['tables']}
        self.calls, self.configs = [], []

    def tearDown(self):
        self.tmp.cleanup()

    def args(self, *extra):
        return ['--work', str(self.work), '--root', str(self.proj)] + list(extra)

    def run_main(self, argv, wide=None, patch='9.9.9.1', schema=None, spec=None, crash=None):
        def tools(args, work, timing, got):
            self.calls.append('tools')
            return (Path('node.exe'), Path('run.js'), {'pathofexile-dat': '16.0.1'},
                    schema or {'createdAt': 1795638139}, b'{}', Path(work) / 'schema.min.json', dict(self.widths))

        def export(node, cli, schema_path, folder, log):
            self.calls.append('export')
            config = json.loads((Path(folder) / 'config.json').read_text(encoding='utf-8'))
            self.configs.append(config)
            fake_export(folder, self.widths, config.get('patch') or '9.9.9.2', wide, config)
            Path(log).write_text('Loading bundles index...\n', encoding='utf-8')
            asked = [c for t in config['tables'] for c in t['columns']]
            return (1, 2) if crash and crash in asked else (0, 2)
        (self.proj / 'catalog' / 'extra').mkdir(parents=True, exist_ok=True)
        if spec is None:
            shutil.copyfile(HERE / 'extra' / 'dat-export.json', self.proj / 'catalog' / 'extra' / 'dat-export.json')
        else:
            (self.proj / 'catalog' / 'extra' / 'dat-export.json').write_text(json.dumps(spec), encoding='utf-8')
        out = io.StringIO()
        with mock.patch.object(dat_fetch, 'patch_answers', lambda: {'GGG': patch, 'ggpk.exposed': patch}), \
                mock.patch.object(dat_fetch, 'prepare_tools', tools), mock.patch.object(dat_fetch, 'run_export', export), \
                contextlib.redirect_stdout(out):
            code = dat_fetch.main(argv)
        return code, out.getvalue()

    def test_whole_path(self):
        code, out = self.run_main(self.args())
        self.assertEqual(code, refresh.OK, out)
        dest = self.proj / 'catalog' / 'sources' / '9.9.9.1' / 'dat'
        self.assertEqual(sorted(p.name for p in dest.iterdir() if p.name.endswith('.json.gz')),
                         sorted(t['name'] + '.json.gz' for t in SPEC['tables']))
        self.assertTrue((dest / 'stat_descriptions.csd.gz').is_file())
        note = (dest / 'SOURCE.txt').read_text(encoding='utf-8')
        self.assertIn('Таблицы игры 9.9.9.1 с сервера обновлений GGG', note)
        n = len(SPEC['tables'])                       # все таблицы catalog/extra/dat-export.json
        self.assertIn('совпала с файлом игры у %d из %d таблиц' % (n, n), note)
        self.assertIn('pathofexile-dat 16.0.1, patch-poe2.poecdn.com/9.9.9.1/Bundles2', note)
        self.assertFalse(self.work.exists())                              # временное убрано
        self.assertEqual(dat_world.check_world(dat_world.world_from_dat(dest.parent)), [])
        # турецкий (у игры — с 1.0; pathofexile-dat его сам не знает): своим кодом языка в каждой таблице
        packed = json.loads(gzip.decompress((dest / 'WorldAreas.json.gz').read_bytes()).decode('utf-8'))
        self.assertEqual(sorted(packed['columns']['Name']), ['en', 'ru', 'tr'])
        res = json.loads(out.strip().splitlines()[-1])
        self.assertEqual((res['patch'], res['downloaded']['index'], res['downloaded']['cdn']), ('9.9.9.1', 1000, 1500))
        # второй раз — уже выгружено, ничего не качается
        self.calls.clear()
        code, out = self.run_main(self.args())
        self.assertEqual((code, self.calls), (refresh.OK, []))
        self.assertIn('уже выгружено', out)

    def test_from_the_installed_client(self):
        """--steam: таблицы читаются из установленного клиента — программе выгрузки названа папка игры вместо версии
        патча, загрузок нет (кэш пакетов прежней загрузки той же версии в рабочей папке не в счёт), запись говорит,
        откуда таблицы и какой у клиента индекс пакетов. Версию называет вызов; нет её или нет клиента — отказ до
        запуска программы выгрузки."""
        game = Path(self.tmp.name) / 'game'
        (game / 'Bundles2').mkdir(parents=True)
        (game / 'Bundles2' / '_.index.bin').write_bytes(b'i' * 77)
        code, out = self.run_main(self.args('--steam', str(game), '--patch', '9.9.9.2'))
        self.assertEqual(code, refresh.OK, out)
        self.assertEqual((self.configs[-1].get('steam'), 'patch' in self.configs[-1]), (str(game), False))
        dest = self.proj / 'catalog' / 'sources' / '9.9.9.2' / 'dat'
        self.assertEqual(sorted(p.name for p in dest.iterdir() if p.name.endswith('.json.gz')),
                         sorted(t['name'] + '.json.gz' for t in SPEC['tables']))
        self.assertEqual(dat_fetch.packed_patch(dest), '9.9.9.2')
        note = (dest / 'SOURCE.txt').read_text(encoding='utf-8')
        self.assertIn('Таблицы игры 9.9.9.2 из установленного клиента Steam, без загрузки', note)
        self.assertIn('индекс пакетов 77 байт', note)
        self.assertIn('Загрузки не было', note)
        self.assertNotIn('Скачано с', note)
        self.assertIn('установленный клиент Steam (без загрузки)', note)
        res = json.loads(out.strip().splitlines()[-1])
        self.assertEqual((res['patch'], res['downloaded']['index'], res['downloaded']['cdn'], res['steam']),
                         ('9.9.9.2', 0, 0, str(game)))
        self.calls.clear()
        code, out = self.run_main(self.args('--steam', str(game)))
        self.assertEqual((code, self.calls), (refresh.USAGE, []), out)
        code, out = self.run_main(self.args('--steam', str(game / 'nowhere'), '--patch', '9.9.9.3'))
        self.assertEqual((code, self.calls), (refresh.USAGE, []), out)

    def test_soft_columns_on_the_whole_path(self):
        """Схема знает мягкие столбцы — они в запросе и в таблице зон тем же видом, что Connections (список номеров
        строк), сборщик берёт флаги; схема не знает — таблица как до 11.12.2026, флагов нет; ключ soft убран — так же."""
        tables = [{'name': t['name'], 'validFor': 2, 'columns': [{'name': c, 'type': 'string'} for c in t['columns']]}
                  for t in SPEC['tables']]
        [t for t in tables if t['name'] == 'WorldAreas'][0]['columns'] += [
            {'name': c, 'type': 'foreignrow', 'array': True} for c in ('FlagOnEntered', 'QuestFlags')]
        knows = {'version': dat_fetch.SCHEMA_FORMAT, 'createdAt': 1795638139, 'tables': tables}
        dest = self.proj / 'catalog' / 'sources' / '9.9.9.1' / 'dat'

        def zones():
            return build.read_dat(dest.parent, 'WorldAreas')['columns']
        code, out = self.run_main(self.args(), schema=knows)
        self.assertEqual(code, refresh.OK, out)
        self.assertIn('мягкие столбцы: WorldAreas.FlagOnEntered — выгружается; WorldAreas.QuestFlags — выгружается', out)
        cols = zones()
        self.assertEqual(cols['QuestFlags'][10], [20, 21])
        self.assertEqual({type(v).__name__ for k in ('QuestFlags', 'FlagOnEntered', 'Connections') for v in cols[k]}, {'list'})
        self.assertIn('Мягкие столбцы: WorldAreas.FlagOnEntered — выгружается', (dest / 'SOURCE.txt').read_text(encoding='utf-8'))
        flags, state = build.area_flags(dest.parent)
        self.assertEqual((state, flags['Z10'], flags['Z20']), ('ok', {'raise': [20, 21]}, {'enter': [20]}))
        # схема их не знает: в запросе их нет, таблица — как до 11.12.2026
        shutil.rmtree(dest.parent)
        code, out = self.run_main(self.args())
        self.assertEqual(code, refresh.OK, out)
        self.assertIn('WorldAreas.QuestFlags — в схеме нет', out)
        self.assertNotIn('QuestFlags', zones())
        self.assertEqual(build.area_flags(dest.parent), ({}, 'none'))
        # ключ soft убран: схема знает столбцы — а в запросе и таблице их нет, строки о мягких нет
        off = json.loads(json.dumps(SPEC))
        for t in off['tables']:
            t.pop('soft', None)
        shutil.rmtree(dest.parent)
        code, out = self.run_main(self.args(), schema=knows, spec=off)
        self.assertEqual(code, refresh.OK, out)
        self.assertNotIn('мягкие столбцы', out)
        self.assertNotIn('QuestFlags', zones())
        self.assertNotIn('QuestFlags', [c for t in self.configs[-1]['tables'] for c in t['columns']])

    def test_switch_off_after_a_crash_reuses_the_cache(self):
        """Программа выгрузки упала на мягком столбце — отказ, рабочая папка с кэшем пакетов остаётся; убрать ключ soft и
        повторить — тот же кэш, выгрузка без мягких."""
        tables = [{'name': t['name'], 'validFor': 2, 'columns': [{'name': c, 'type': 'string'} for c in t['columns']]}
                  for t in SPEC['tables']]
        [t for t in tables if t['name'] == 'WorldAreas'][0]['columns'] += [
            {'name': c, 'type': 'foreignrow', 'array': True} for c in ('FlagOnEntered', 'QuestFlags')]
        knows = {'version': dat_fetch.SCHEMA_FORMAT, 'createdAt': 1795638139, 'tables': tables}
        code, out = self.run_main(self.args(), schema=knows, crash='QuestFlags')
        self.assertEqual(code, refresh.REFUSED, out)
        self.assertIn('pathofexile-dat упал', out)
        cache = self.work / 'export' / '.cache' / '9.9.9.1' / '_.index.bin'
        self.assertTrue(cache.is_file())                                  # кэш для повтора
        off = json.loads(json.dumps(SPEC))
        for t in off['tables']:
            t.pop('soft', None)
        code, out = self.run_main(self.args(), schema=knows, spec=off, crash='QuestFlags')
        self.assertEqual(code, refresh.OK, out)
        self.assertEqual(json.loads(out.strip().splitlines()[-1])['soft'], {})

    def test_no_tables_of_an_added_language(self):
        """Язык, который запуск дописывает в список pathofexile-dat (EXTRA_LANGS — турецкий), не выгружен — дописать не
        вышло (другое устройство пакета): отказ, а не каталог без этого языка."""
        real = fake_export

        def no_turkish(export, *args, **kwargs):
            real(export, *args, **kwargs)
            shutil.rmtree(Path(export) / 'tables' / 'Turkish')
        with mock.patch(__name__ + '.fake_export', no_turkish):
            code, out = self.run_main(self.args())
        self.assertEqual(code, refresh.REFUSED, out)
        self.assertIn('на языке Turkish', out)
        self.assertFalse((self.proj / 'catalog' / 'sources' / '9.9.9.1').exists())

    def test_not_yet_and_schema_lag(self):
        code, out = self.run_main(self.args('--expect', '1.0.0'), patch='0.5.5.10')
        self.assertEqual((code, self.calls), (refresh.NOT_YET, []))      # игра не вышла: ничего не начато
        self.assertFalse(self.work.exists())
        code, out = self.run_main(self.args(), wide={'Characters': 24, 'WorldAreas': 20})
        self.assertEqual(code, refresh.NOT_YET, out)
        self.assertIn('Characters: в файле 24 байт в строке, по схеме 16', out)
        self.assertIn('--accept-width Characters,WorldAreas', out)
        self.assertTrue(self.work.is_dir())                               # кэш оставлен для повтора
        self.assertFalse((self.proj / 'catalog' / 'sources' / '9.9.9.1').exists())
        code, out = self.run_main(self.args('--accept-width', 'Characters,WorldAreas'),
                                  wide={'Characters': 24, 'WorldAreas': 20})
        self.assertEqual(code, refresh.OK, out)
        note = (self.proj / 'catalog' / 'sources' / '9.9.9.1' / 'dat' / 'SOURCE.txt').read_text(encoding='utf-8')
        self.assertIn('принято вручную (--accept-width): Characters, WorldAreas', note)

    def test_a_width_checked_before_does_not_stop_the_export(self):
        """Схема отстаёт у таблицы, чья ширина строки проверена раньше (MapPins: width в dat-export.json), — выгрузка идёт, а
        запись называет обе ширины. Ширина стала другой — отказ, как у любой таблицы: столбцы могли сдвинуться."""
        width = next(t['width'] for t in SPEC['tables'] if t['name'] == 'MapPins')
        code, out = self.run_main(self.args(), wide={'MapPins': width + 8})
        self.assertEqual(code, refresh.NOT_YET, out)
        self.assertIn('MapPins: в файле %d байт в строке, по схеме 16' % (width + 8), out)
        code, out = self.run_main(self.args(), wide={'MapPins': width, 'Characters': 24})
        self.assertEqual(code, refresh.NOT_YET, out)                       # у другой таблицы ширина не проверена
        self.assertIn('--accept-width Characters', out)
        self.assertNotIn('MapPins: в файле', out)
        code, out = self.run_main(self.args(), wide={'MapPins': width})
        self.assertEqual(code, refresh.OK, out)
        dest = self.proj / 'catalog' / 'sources' / '9.9.9.1' / 'dat'
        n = len(SPEC['tables'])
        said = ('у %d из %d таблиц; проверено раньше (dat-export.json, width): MapPins — в файле %d байт, по схеме 16'
                % (n - 1, n, width))
        self.assertIn('совпала с файлом игры ' + said, (dest / 'SOURCE.txt').read_text(encoding='utf-8'))
        self.assertIn('ширина строк: совпала ' + said, out)
        packed = json.loads(gzip.decompress((dest / 'MapPins.json.gz').read_bytes()).decode('utf-8'))
        self.assertEqual((sorted(packed['columns']['Name']), packed['rows']), (['en', 'ru', 'tr'], 10))

    def test_broken_tables_leave_dest_untouched(self):
        dest = self.proj / 'catalog' / 'sources' / '9.9.9.1' / 'dat'
        real = table_rows

        def broken(name, columns, rows=10):
            out = real(name, columns, rows)
            if name == 'WorldAreas':
                for r in out:
                    r['Connections'] = [r['_index']]                  # связи «на себя»: прочитано не так
            return out
        with mock.patch.object(sys.modules[__name__], 'table_rows', broken):
            code, out = self.run_main(self.args())
        self.assertEqual(code, refresh.REFUSED, out)
        self.assertIn('связи зон', out)
        self.assertFalse(dest.exists())
        dest.mkdir(parents=True)
        write_dat(dest.parent, 'WorldAreas', {'table': 'WorldAreas', 'rows': 0, 'patch': '9.9.9.0', 'columns': {}})
        code, out = self.run_main(self.args())
        self.assertEqual(code, refresh.REFUSED)
        self.assertIn('таблицы патча 9.9.9.0', out)


@unittest.skipUnless(HAVE_REAL, 'нужны catalog/sources (с dat/) и catalog/data')
class RealDataTest(unittest.TestCase):
    """Нынешние данные: зоны из таблиц игры = world_areas.json выгрузки repoe-fork; ранний каталог = поставленный."""

    @classmethod
    def link_columns(cls):
        """Таблица зон игры 0.5.5.10 (её Id, Name, Act, IsTown, AreaLevel — как выгружены с сервера GGG) и столбцы связей,
        которых в той выгрузке ещё не было, — номерами строк, как их отдаёт pathofexile-dat (по world_areas.json)."""
        tab = build.read_dat(BASE, 'WorldAreas')
        world = json.loads((BASE / 'world_areas.json').read_text(encoding='utf-8'))
        ids = build.dat_column(tab, 'Id', 'en')
        mids = build.dat_column(build.read_dat(BASE, 'MonsterVarieties'), 'Id', 'en')
        row, mrow = {c: i for i, c in enumerate(ids)}, {m: i for i, m in enumerate(mids)}
        cols = dict(tab['columns'])
        cols['HasWaypoint'] = [world[c]['has_waypoint'] for c in ids]
        cols['Connections'] = [[row[x] for x in world[c]['connections']] for c in ids]
        cols['ParentTown'] = [row[world[c]['parent_town']] if world[c]['parent_town'] else None for c in ids]
        cols['Bosses_MonsterVarietiesKeys'] = [[mrow[b] for b in world[c]['bosses']] for c in ids]
        return dict(tab, columns=cols), world

    def test_zones_from_game_tables_equal_repoe(self):
        tab, world = self.link_columns()
        with tempfile.TemporaryDirectory() as tmp:
            write_dat(tmp, 'WorldAreas', tab)
            shutil.copyfile(BASE / 'dat' / 'MonsterVarieties.json.gz', Path(tmp) / 'dat' / 'MonsterVarieties.json.gz')
            ours = dat_world.world_from_dat(tmp)
        self.assertEqual(dat_world.diff_world(ours, world), [])
        self.assertEqual(list(ours), list(world))
        self.assertEqual(build.build_areas(ours), build.build_areas(world))
        self.assertEqual(dat_world.check_world(world), [])

    @unittest.skipUnless(FULL, NEED_FULL)
    def test_early_catalogue_equals_installed(self):
        """Ранний каталог из тех же данных (таблицы игры «новой версии» 9.9.9.1 = нынешние, со связями зон) — поставленный
        каталог знак в знак, кроме номера версии; потом полный --fetch сверяет таблицы с полной версией, а не с ранней."""
        tab, _ = self.link_columns()
        old = gamedata.load(DATA)['version']
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'sources'
            (src / BASE.name).mkdir(parents=True)
            for f in BASE.iterdir():
                if f.is_file():
                    try:
                        os.link(f, src / BASE.name / f.name)
                    except OSError:
                        shutil.copyfile(f, src / BASE.name / f.name)
                else:
                    shutil.copytree(f, src / BASE.name / f.name)
            (src / 'current.txt').write_text(BASE.name, encoding='utf-8')
            shutil.copytree(BASE / 'dat', src / '9.9.9.1' / 'dat')
            write_dat(src / '9.9.9.1', 'WorldAreas', tab)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = refresh.main(['--early', '9.9.9.1', '--sources', str(src), '--stage', str(Path(tmp) / 'stage'),
                                     '--root', str(ROOT)])
            self.assertEqual(code, refresh.OK, out.getvalue()[-3000:])
            self.assertIn('РАННИЙ КАТАЛОГ', out.getvalue())
            self.assertEqual((src / 'current.txt').read_text(encoding='utf-8').strip(), '9.9.9.1-early')
            self.assertEqual(refresh.early_base(src, '9.9.9.1-early'), BASE.name)
            rep = json.loads((Path(tmp) / 'stage' / 'report.json').read_text(encoding='utf-8'))
            self.assertEqual((rep['version'], rep['early']), ([old, '9.9.9.1-early'], {'patch': '9.9.9.1', 'base': BASE.name}))
            self.assertEqual([len(rep['zones'][k]) for k in ('added', 'removed', 'renamed', 'level')], [0, 0, 0, 0])
            self.assertEqual(rep['bosses'], {'added': [], 'removed': []})
            self.assertEqual(rep['zoneFlags'], {'was': 41, 'now': 41, 'state': 'ok'})
            self.assertIn('Уровни зон по прохождению (флаги таблицы зон): зон с флагами 41', out.getvalue())
            built = Path(tmp) / 'stage' / 'data' / '9.9.9.1-early'
            for f in sorted((DATA / old).iterdir()):
                if f.name == 'meta.json':
                    a, b = json.loads(f.read_text(encoding='utf-8')), json.loads((built / f.name).read_text(encoding='utf-8'))
                    self.assertEqual(dict(a, version=None), dict(b, version=None))
                else:
                    self.assertEqual((built / f.name).read_bytes(), f.read_bytes(), f.name)

            # стоит ранний каталог; выгрузка repoe-fork назвала 9.9.9.1, а таблицы в ней — прежние: «повторить позже»
            data = Path(tmp) / 'data'
            data.mkdir()
            (data / 'current.txt').write_text('9.9.9.1-early', encoding='utf-8')
            probed = []

            def fetch(root, langs):
                dst = Path(root) / '9.9.9.1'
                for name in refresh.FRESH_FILES:
                    shutil.copyfile(src / BASE.name / name, dst / name)
                (dst / 'version.txt').write_text('9.9.9.1', encoding='utf-8')
                return dst
            args = refresh.argparse.Namespace(
                sources=str(src), old_catalog=str(data), old_static=None, stage=str(Path(tmp) / 'stage2'), fetch=True,
                expect=None, carry=None, lang=['ru', 'en'], tree=None, tree_fetch=False, early=None)
            with mock.patch.object(refresh, 'remote_version', lambda: '9.9.9.1'), \
                    mock.patch.object(refresh, 'probe_fresh', lambda folder, same=False: probed.append(Path(folder).name)), \
                    mock.patch.object(refresh.build, 'fetch', fetch), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(refresh.Refused) as e:
                    refresh.prepare(args, ROOT, {})
            self.assertEqual(e.exception.code, refresh.NOT_YET)
            self.assertEqual(probed, [BASE.name])

    @unittest.skipUnless(FULL, NEED_FULL)
    def test_early_without_the_flag_columns(self):
        """Таблицы игры новой версии без мягких столбцов (схема их не знает): ранний каталог собирается (код 0) — тот же,
        что поставлен, только у зон нет флагов; в отчёте строка «столбцов нет — по младшему уровню»."""
        tab, _ = self.link_columns()
        tab = dict(tab, columns={k: v for k, v in tab['columns'].items() if k not in build.ZONE_FLAG_COLUMNS})
        old = gamedata.load(DATA)['version']
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'sources'
            shutil.copytree(BASE, src / BASE.name)
            (src / 'current.txt').write_text(BASE.name, encoding='utf-8')
            shutil.copytree(BASE / 'dat', src / '9.9.9.1' / 'dat')
            write_dat(src / '9.9.9.1', 'WorldAreas', tab)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = refresh.main(['--early', '9.9.9.1', '--sources', str(src), '--stage', str(Path(tmp) / 'stage'),
                                     '--root', str(ROOT)])
            self.assertEqual(code, refresh.OK, out.getvalue()[-3000:])
            self.assertIn('Уровни зон по прохождению: столбцов FlagOnEntered и QuestFlags в таблице зон нет — «дальше» по '
                          'младшему уровню зоны', out.getvalue())
            self.assertIn('в прежнем каталоге флаги были (зон 41)', out.getvalue())
            built = Path(tmp) / 'stage' / 'data' / '9.9.9.1-early'
            have = json.loads((DATA / old / 'areas.json').read_text(encoding='utf-8'))
            bare = {c: {k: v for k, v in a.items() if k not in ('raise', 'enter')} for c, a in have.items()}
            self.assertEqual(json.loads((built / 'areas.json').read_text(encoding='utf-8')), bare)
            self.assertNotEqual(bare, have)

    @unittest.skipUnless(FULL, NEED_FULL)
    def test_early_needs_the_link_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'sources'
            (src / '0.5.5.10').mkdir(parents=True)
            (src / '0.5.5.10' / 'version.txt').write_text('0.5.5.10', encoding='utf-8')
            shutil.copytree(BASE / 'dat', src / '9.9.9.1' / 'dat')        # выгрузка 0.5.5.10 — без связей зон
            data = Path(tmp) / 'data'
            data.mkdir()
            (data / 'current.txt').write_text('0.5.5.10', encoding='utf-8')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = refresh.main(['--early', '9.9.9.1', '--sources', str(src), '--stage', str(Path(tmp) / 'stage'),
                                     '--root', str(ROOT), '--old-catalog', str(data)])
            self.assertEqual(code, refresh.REFUSED)
            self.assertIn('нет столбцов HasWaypoint, Connections, ParentTown, Bosses_MonsterVarietiesKeys', out.getvalue())
            self.assertFalse((src / '9.9.9.1-early').exists())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(refresh.main(['--early', '9.9.9.1', '--fetch']), refresh.USAGE)


if __name__ == '__main__':
    unittest.main()
