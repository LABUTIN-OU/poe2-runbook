# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Проверки инструментов дня выхода новой версии игры: catalog/refresh.py (данные одной командой), check_game.py (план,
шаблон и справочник против данных), draft_route.py (черновик шаблона и справочника).

    python -X utf8 -m unittest catalog.test_gameday

Данные — маленькие наборы в памяти («убрать зону», «добавить зону», «переименовать узел», «поле пропало из таблицы»)
и нынешние данные проекта (catalog/data, catalog/sources, knowledge, plans): на них инструменты не должны находить
ничего — пересобранный каталог равен поставленному знак в знак, черновик шаблона равен шаблону.
"""
import contextlib
import copy
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'planner'))
import check_game  # noqa: E402
import draft_route  # noqa: E402
import gamedata  # noqa: E402
import refresh  # noqa: E402

SOURCES = ROOT / 'catalog' / 'sources'
DATA = ROOT / 'catalog' / 'data'
HAVE_SOURCES = (SOURCES / 'current.txt').is_file()
HAVE_DATA = gamedata.load(DATA) is not None

AREAS = {
    'G1_town': {'name': 'Camp', 'act': 1, 'level': 15, 'town': True, 'waypoint': True, 'links': ['G1_1', 'G1_2'],
                'bosses': []},
    'G1_1': {'name': 'Shore', 'act': 1, 'level': 1, 'town': False, 'waypoint': False, 'links': ['G1_town'],
             'bosses': ['MillerBoss']},
    'G1_2': {'name': 'Field', 'act': 1, 'level': 2, 'town': False, 'waypoint': True, 'links': ['G1_town', 'G1_3'],
             'bosses': ['HagBoss']},
    'G1_3': {'name': 'Burrow', 'act': 1, 'level': 3, 'town': False, 'waypoint': False, 'links': ['G1_2'], 'bosses': []},
    'P1_1': {'name': 'Interlude Farm', 'act': 6, 'level': 54, 'town': False, 'waypoint': True, 'links': [],
             'bosses': ['ReaperBoss']},
    'G_Endgame_Town': {'name': 'Refuge', 'act': 10, 'level': 65, 'town': True, 'waypoint': True, 'links': [],
                       'bosses': []},
}
TEMPLATE = {'version': 2, 'id': 'campaign-0.5', 'steps': [
    {'id': 'shore', 'zone': 'G1_1', 'name': 'Берег'},
    {'id': 'field', 'zone': 'G1_2', 'name': 'Поле', 'touch': [{'zone': 'G1_3'}]},
    {'id': 'burrow', 'zone': 'G1_3', 'name': 'Нора'},
    {'id': 'farm', 'zone': 'P1_1', 'name': 'Ферма'},
    {'id': 'maps', 'zone': 'G_Endgame_Town', 'name': 'Карты'},
    {'id': 'maps-65', 'level': 65, 'name': 'Карты 1–5'}],
    'goals': [{'id': 'boss-miller', 'need': 'shore'}, {'id': 'boss-hag', 'need': 'field'},
              {'id': 'boss-reaper', 'need': 'farm'}, {'id': 'abyss-farm', 'ref': 'mech-abyss', 'need': 'farm'}]}
RECORDS = [
    {'id': 'ascendancy', 'kind': 'ascension', 'zones': ['G1_2'], 'title': 'Восхождение (Ascendancy)',
     'levels': [22, 38, 60, 75], 'early': {'3': 'boss-reaper'}},
    {'id': 'boss-miller', 'kind': 'boss', 'zone': 'G1_1', 'title': 'Мельник (Miller)', 'heard': ['MillerDeath']},
    {'id': 'boss-hag', 'kind': 'boss', 'zone': 'G1_2', 'title': 'Ведьма (Hag)', 'reward': 'base_cold_damage_resistance_%'},
    {'id': 'boss-reaper', 'kind': 'boss', 'zone': 'P1_1', 'title': 'Жнец (Reaper)'},
    {'id': 'mech-abyss', 'kind': 'mechanic', 'zones': ['G1_2', 'P1_1'], 'title': 'Бездна (Abyss)'},
]


def world(areas=None, gems=('Spark', 'Frost Bomb'), bases=('Withered Wand',), tree=('n1', 'n2', 'n3'), say=('MillerDeath',),
          stat=('base_cold_damage_resistance_%',), classes=None):
    return {'version': '0.5.5.10', 'areas': copy.deepcopy(AREAS if areas is None else areas), 'ru': {},
            'gems': set(gems), 'bases': set(bases), 'classes': {'Wand'}, 'uniques': set(), 'say': set(say),
            'stat': set(stat), 'stats': {'es'}, 'waystones': set(),
            'tree': {'ids': set(tree), 'names': {i: i for i in tree},
                     'classes': classes if classes is not None else {'Sorceress': ['Stormweaver']}},
            'atlas': {'ids': {'AtlasA'}, 'names': {}, 'classes': {}}}


class SourceCheckTest(unittest.TestCase):
    """Формат источников: поле пропало или таблица стала другой — понятный отказ."""

    def test_missing_field_is_named(self):
        recs = {str(i): {'act': 1, 'area_level': 1, 'bosses': [], 'has_waypoint': False, 'is_town': False, 'name': 'x',
                         'parent_town': None} for i in range(150)}
        kind, least, keys = refresh.SHAPES['world_areas.json']
        found = refresh.check_shape('world_areas.json', recs, kind, least, keys)
        self.assertEqual(found, ['world_areas.json: нет поля «connections» (оно есть у 0 из 150 записей)'])

    def test_other_shape_and_too_few(self):
        self.assertIn('ждали словарь записей', refresh.check_shape('mods.json', [], 'dict', 10, ())[0])
        self.assertIn('записей 3 — меньше 1000', refresh.check_shape('mods.json', {'a': {}, 'b': {}, 'c': {}}, 'dict',
                                                                       1000, ())[0])

    def test_ndjson(self):
        good = '\n'.join(json.dumps({'ref': 'x', 'matchers': []}) for _ in range(600))
        self.assertEqual(refresh.check_ndjson('ru-stats.ndjson', good, 500, ('ref', 'matchers')), [])
        self.assertIn('не JSON', refresh.check_ndjson('ru-stats.ndjson', '{bad', 1, ())[0])

    def test_ready(self):
        with self.assertRaises(refresh.Refused) as e:
            refresh.check_ready('0.5.5.10', '0.5.5.10', '1.0.0')     # в выгрузке ещё прежняя версия
        self.assertEqual(e.exception.code, refresh.NOT_YET)
        refresh.check_ready('1.0.0.3', '0.5.5.10', '1.0.0')
        refresh.check_ready('1.0.0.3', '0.5.5.10')
        with self.assertRaises(refresh.Refused) as e:
            refresh.check_ready('1.0.0.3', '1.0.0.3')
        self.assertEqual(e.exception.code, refresh.NOT_YET)
        with self.assertRaises(refresh.Refused) as e:
            refresh.check_ready('<html>', '0.5.5.10')
        self.assertEqual(e.exception.code, refresh.REFUSED)
        self.assertEqual(refresh.stem('4.5.2.1'), '0.5.2')

    def test_built_catalogue_not_half_empty(self):
        old = {'areas': {str(i): {} for i in range(100)}, 'bases': {'a': {}}, 'lang': {'ru': {}, 'en': {}}}
        new = {'areas': {str(i): {} for i in range(30)}, 'bases': {'a': {}}, 'lang': {'ru': {}, 'en': {}}}
        self.assertEqual(refresh.check_built(new, old), ['часть «areas» почти пуста: было 100, стало 30'])
        self.assertEqual(refresh.check_built(old, old), [])

    def test_table_new_in_this_version_is_not_required(self):
        """Таблица, которой в выгрузках прежних версий нет (optionalTable — названия умений), не замечание, пока её нет."""
        spec = json.loads((HERE / 'extra' / 'dat-export.json').read_text(encoding='utf-8'))
        later = [t['name'] for t in spec['tables'] if t.get('optionalTable')]
        self.assertIn('ActiveSkills', later)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'dat').mkdir()
            for t in spec['tables']:
                if t.get('optionalTable'):
                    continue
                cols = {}
                for c in t['columns']:
                    kind = refresh.DAT_TYPES.get(c)
                    cols[c] = [0] * 10 if kind is int else [False] * 10 if kind is bool else [[]] * 10 if kind is list \
                        else ['Metadata/Characters/x'] * 10
                if t['name'] == 'WorldAreas':
                    cols['Id'] = ['G1_1'] + ['G1_2'] * 9
                if t['name'] == 'ClientStrings':
                    cols['Id'] = ['GameName'] * 10
                body = {'table': t['name'], 'rows': 10, 'columns': cols}
                (folder / 'dat' / ('%s.json.gz' % t['name'])).write_bytes(gzip.compress(json.dumps(body).encode('utf-8')))
            for name in spec.get('files') or []:
                (folder / 'dat' / (Path(name).name + '.gz')).write_bytes(gzip.compress(b'x'))
            self.assertEqual(refresh.check_dat(folder), [])

    def test_early_parts_and_words(self):
        """Что ранний каталог взял из таблиц игры патча (early.json, parts) — и что осталось прежним, словами."""
        self.assertEqual(refresh.early_old(), refresh.EARLY_OLD)
        self.assertEqual(refresh.early_old({'gems': '1.0.0.2', 'mods': '1.0.0.2'}), 'базы, уникальные, руны, атлас, веса крафта')
        self.assertEqual(refresh.early_old({'gems': '1.0.0.2'}), 'базы, аффиксы, уникальные, руны, атлас, веса крафта')
        self.assertEqual(refresh.early_old({'gems': '1', 'mods': '1', 'craft': '1', 'items': '1'}), 'атлас')
        self.assertEqual(refresh.early_old({'gems': '1', 'mods': '1', 'craft': '1', 'items': '1', 'atlas': '1'}), '')
        self.assertTrue(refresh.EARLY_ITEMS)       # базы 1.0 — вместе с тремя классами щитов (см. refresh.py)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / '1.0.0.2-early'
            folder.mkdir()
            self.assertEqual(refresh.early_parts(tmp, '1.0.0.2-early'), {})
            (folder / 'early.json').write_text(json.dumps({'patch': '1.0.0.2', 'base': '0.5.5.10',
                                                           'parts': {'gems': '1.0.0.2'}}), encoding='utf-8')
            self.assertEqual(refresh.early_parts(tmp, '1.0.0.2-early'), {'gems': '1.0.0.2'})
            self.assertEqual(refresh.early_parts(tmp, None), {})

    def test_ee2_files_of_the_patch(self):
        """Файлы Exiled Exchange 2 под патч: fetch_ee2 качает только их (не выгрузку repoe-fork) и пишет запись,
        ee2_overlay кладёт их поверх файлов прежней версии; под патч их не снимали — ничего не меняется."""
        asked = []

        def fake(url):
            asked.append(url)
            return ('{"from": "%s"}\n' % url.rsplit('/', 2)[-2]).encode('utf-8')

        real = refresh.build.download
        refresh.build.download = fake
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                dest, count, total = refresh.fetch_ee2(root, '1.0.0.2', ('ru', 'en'))
                names = sorted(f.name for f in dest.glob('*.ndjson'))
                self.assertEqual(dest, root / '1.0.0.2' / refresh.EE2_DIR)
                self.assertEqual(count, len(names))
                self.assertIn('ru-items.ndjson', names)
                self.assertIn('en-stats.ndjson', names)
                self.assertIn('de-items.ndjson', names)                      # названия уникальных на языках клиента
                self.assertTrue(all(u.startswith(refresh.build.EE2) for u in asked))
                self.assertEqual(total, sum((dest / n).stat().st_size for n in names))
                note = (dest / 'SOURCE.txt').read_text(encoding='utf-8')
                self.assertIn('ru-items.ndjson', note)
                self.assertIn('SHA-256', note)
                early = root / '1.0.0.2-early'
                early.mkdir()
                (early / 'ru-items.ndjson').write_text('old\n', encoding='utf-8')
                (early / 'base_items.json').write_text('{}', encoding='utf-8')
                self.assertEqual(refresh.ee2_overlay(root, '1.0.0.9', early), [])           # под этот патч не снимали
                self.assertEqual((early / 'ru-items.ndjson').read_text(encoding='utf-8'), 'old\n')
                self.assertEqual(refresh.ee2_overlay(root, '1.0.0.2', early), names)
                self.assertEqual((early / 'ru-items.ndjson').read_text(encoding='utf-8'), '{"from": "ru"}\n')
                self.assertEqual((early / 'base_items.json').read_text(encoding='utf-8'), '{}')    # остальное не тронуто
        finally:
            refresh.build.download = real

    def test_damage_part_in_the_report(self):
        """Часть «урон»: строка сборщика в отчёте и «НОВОЕ», когда в прежнем каталоге она была, а в новом её нет."""
        with tempfile.TemporaryDirectory() as tmp:
            was, now = Path(tmp) / 'old', Path(tmp) / 'new'
            was.mkdir()
            now.mkdir()
            (was / 'damage.json.gz').write_bytes(b'x')
            out = ('боссы: расчёта сайта нет\n'
                   'урон: таблиц игры нет (work/bestiary/gamedata/<1.0.0.1>) — части об уроне героя не будет\n')
            dmg = refresh.damage_report(out, {'dir': str(was)}, {'dir': str(now)})
            self.assertEqual(dmg, {'line': 'урон: таблиц игры нет (work/bestiary/gamedata/<1.0.0.1>) — части об уроне героя '
                                           'не будет', 'was': True, 'now': False})
            rep = refresh.compare({'version': '0.5.5.10'}, {'version': '1.0.0.1'})
            rep['damagePart'] = dmg
            text = refresh.report_text(rep)
            self.assertIn('Урон героя в программе: таблиц игры нет (work/bestiary/gamedata/<1.0.0.1>) — части об уроне героя '
                          'не будет', text)
            self.assertIn('НОВОЕ — в прежнем каталоге часть об уроне героя была', text)
            (now / 'damage.json.gz').write_bytes(b'x')
            dmg = refresh.damage_report('урон: таблицы 1.0.0.1 — умений 5', {'dir': str(was)}, {'dir': str(now)})
            rep['damagePart'] = dmg
            text = refresh.report_text(rep)
            self.assertIn('Урон героя в программе: таблицы 1.0.0.1 — умений 5', text)
            self.assertNotIn('НОВОЕ — в прежнем каталоге часть об уроне', text)
            self.assertNotIn('стало меньше', text)
            # часть собралась, но беднее прежней (11.12.2026: таблицы 1.0 при камнях 0.5.5 — призывов со связью 16 → 6,
            # а строка сборщика называет только «стало»): в отчёте — что и на сколько
            def put(folder, skills, minions):
                body = {'skills': {str(i): {} for i in range(skills)}, 'minions': {str(i): [] for i in range(minions)},
                        'monsters': {}, 'bosses': {'a': []}}
                (folder / 'damage.json.gz').write_bytes(gzip.compress(json.dumps(body).encode('utf-8')))
            put(was, 30, 16)
            put(now, 29, 6)
            dmg = refresh.damage_report('урон: таблицы 1.0.0.1 — умений 29', {'dir': str(was)}, {'dir': str(now)})
            self.assertEqual(dmg['less'], [['skills', 30, 29], ['minions', 16, 6]])
            rep['damagePart'] = dmg
            text = refresh.report_text(rep)
            self.assertIn('НОВОЕ — в части об уроне героя стало меньше, чем в прежнем каталоге: умений 30 → 29, '
                          'призывов со связью 16 → 6;', text)
            put(now, 31, 16)
            self.assertNotIn('less', refresh.damage_report('урон: …', {'dir': str(was)}, {'dir': str(now)}))

    def test_experience_table_in_the_report(self):
        """Таблица опыта монстров счётчика опыта (часть «урон», levels.experience): уровней, сколько процентов от
        прежнего каталога, «НОВОЕ», когда опыт падает с уровнем (столбец не тот) или таблица пропала. Прежний каталог
        без неё (вторая сборка дня выхода) — сравнение с самым новым каталогом прежней игры."""
        def put(folder, exp, damage=True):
            folder.mkdir(parents=True, exist_ok=True)
            if damage:
                levels = {'damage': [1, 2]} if exp is None else {'damage': [1, 2], 'experience': exp}
                (folder / 'damage.json.gz').write_bytes(gzip.compress(json.dumps({'levels': levels}).encode('utf-8')))
            return {'dir': str(folder), 'version': folder.name}

        def text(xp, dmg_now=True):
            rep = refresh.compare({'version': '0.5.5.10'}, {'version': '1.0.0.1'})
            rep['damagePart'] = {'line': 'урон: таблицы 1.0.0.1 — умений 5', 'was': True, 'now': dmg_now}
            rep['xpPart'] = xp
            return refresh.report_text(rep)

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / 'data'
            old = put(data / '0.5.5.10', [17, 18, 20, 0])
            xp = refresh.xp_report(old, put(Path(tmp) / 'new' / '1.0.0.1', [19, 20, 22, 0]), data)
            self.assertEqual((xp['line'], xp['drop']), ('опыт монстров: уровней 4; от 0.5.5.10 — 110–112%', None))
            self.assertIn('Опыт монстров (счётчик опыта): уровней 4; от 0.5.5.10 — 110–112%', text(xp))
            self.assertNotIn('НОВОЕ', text(xp))
            same = refresh.xp_report(old, put(Path(tmp) / 'same' / '1.0.0.1', [17, 18, 20, 0]), data)
            self.assertEqual(same['line'], 'опыт монстров: уровней 4; как в 0.5.5.10')
            # столбец прочитан не тот: опыт падает с уровнем или пуст, а выше есть числа (пустой последний — как в игре)
            down = refresh.xp_report(old, put(Path(tmp) / 'down' / '1.0.0.1', [17, 15, 20, 0]), data)
            self.assertEqual(down['drop'], [2, 15, 17])
            self.assertIn('НОВОЕ — опыт монстров падает с уровнем: уровень 2 — 15, ниже уже было 17', text(down))
            hole = refresh.xp_report(old, put(Path(tmp) / 'hole' / '1.0.0.1', [17, 0, 20, 0]), data)
            self.assertEqual(hole['drop'], [2, 0, 17])
            # часть «урон» есть, таблицы опыта в ней нет — «НОВОЕ»; нет всей части — о ней говорит строка «урон»
            gone = refresh.xp_report(old, put(Path(tmp) / 'gone' / '1.0.0.1', None), data)
            self.assertEqual((gone['now'], gone['was'], gone['base']), (False, True, '0.5.5.10'))
            self.assertIn('Опыт монстров (счётчик опыта): таблицы нет — счётчик опыта считает один штраф', text(gone))
            self.assertIn('НОВОЕ — в каталоге 0.5.5.10 таблица опыта монстров была', text(gone))
            self.assertNotIn('НОВОЕ — в каталоге 0.5.5.10 таблица опыта', text(gone, dmg_now=False))
            self.assertIn('счётчик опыта считает один штраф; таблицы —', text(gone, dmg_now=False))
            # вторая сборка дня выхода: прежний каталог — первый каталог новой игры без части «урон» → от 0.5.5.10;
            # каталог той же игры и более старый каталог прежней игры не в счёт
            put(data / '0.5.5.9', [1, 2, 3, 0])
            first = put(data / '1.0.0.1', None, damage=False)
            again = refresh.xp_report(first, put(Path(tmp) / 'again' / '1.0.0.1', [19, 20, 22, 0]), data)
            self.assertEqual((again['base'], again['lo'], again['hi']), ('0.5.5.10', 110, 112))
            # таблицы нет нигде — строки нет
            self.assertIsNone(refresh.xp_report(put(Path(tmp) / 'o' / '0.5.5.10', None),
                                                put(Path(tmp) / 'n' / '1.0.0.1', None), Path(tmp) / 'none'))
            self.assertNotIn('Опыт монстров', text(None))

    def test_shifted_columns_of_game_tables(self):
        """Схема программы выгрузки отстала от патча: столбцы прочитаны со сдвигом — вид значений не тот, опоры нет."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'dat').mkdir()
            spec = json.loads((HERE / 'extra' / 'dat-export.json').read_text(encoding='utf-8'))
            for t in spec['tables']:
                cols = {c: ['x'] * 10 for c in t['columns']}
                for c in t['columns']:
                    kind = refresh.DAT_TYPES.get(c)
                    cols[c] = [0] * 10 if kind is int else [False] * 10 if kind is bool else [[]] * 10 if kind is list \
                        else ['Metadata/Characters/x'] * 10
                if t['name'] == 'WorldAreas':
                    cols['Id'] = ['G1_1'] + ['G1_2'] * 9
                    cols['AreaLevel'] = ['garbage'] * 10            # сдвиг: строка там, где число
                if t['name'] == 'ClientStrings':
                    cols['Id'] = ['Other'] * 10                      # опоры нет
                body = {'table': t['name'], 'rows': 10, 'columns': cols}
                (folder / 'dat' / ('%s.json.gz' % t['name'])).write_bytes(gzip.compress(json.dumps(body).encode('utf-8')))
            for name in spec.get('files') or []:
                (folder / 'dat' / (Path(name).name + '.gz')).write_bytes(gzip.compress(b'x'))
            found = refresh.check_dat(folder)
            self.assertEqual(len(found), 2, found)
            self.assertIn('dat/WorldAreas.json.gz: столбец AreaLevel — значения не того вида (0 из 10)', found[0])
            self.assertEqual(found[1], 'dat/ClientStrings.json.gz: нет строки GameName — таблица прочитана не так')

    def test_new_version_label_with_old_tables(self):
        """version.txt выгрузки уже новый, а таблицы — прежние: «повторить позже», а не каталог старых данных."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for ver, body in (('0.5.5.10', 'same'), ('1.0.0.1', 'same')):
                (root / ver).mkdir()
                (root / ver / 'version.txt').write_text(ver, encoding='utf-8')
                for name in refresh.FRESH_FILES:
                    (root / ver / name).write_text(body, encoding='utf-8')
            with self.assertRaises(refresh.Refused) as e:
                refresh.stale_guard(root / '1.0.0.1', root, '0.5.5.10')
            self.assertEqual(e.exception.code, refresh.NOT_YET)
            refresh.stale_guard(root / '1.0.0.1', root, '0.5.5.10', same=True)       # репетиция
            (root / '1.0.0.1' / 'mods.json').write_text('new', encoding='utf-8')
            refresh.stale_guard(root / '1.0.0.1', root, '0.5.5.10')                  # таблицы новые — дальше

    def test_probe_before_the_full_download(self):
        """Номер в выгрузке новый, а файл зон прежний: отказ «повторить позже» до загрузки остального."""
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / '0.5.5.10'
            old.mkdir()
            (old / 'world_areas.json').write_bytes(b'{"G1_1": {}}')
            real = refresh.build.download
            try:
                refresh.build.download = lambda url: b'{"G1_1": {}}'
                with self.assertRaises(refresh.Refused) as e:
                    refresh.probe_fresh(old)
                self.assertEqual(e.exception.code, refresh.NOT_YET)
                refresh.probe_fresh(old, same=True)                      # репетиция
                refresh.build.download = lambda url: b'{"G1_1": {}, "G5_1": {}}'
                refresh.probe_fresh(old)                                  # зоны новые — качать дальше
            finally:
                refresh.build.download = real

    def test_tree_file(self):
        self.assertIn('дерево: нет раздела «classes»', refresh.check_tree({'nodes': {}, 'groups': {}}))
        nodes = {str(i): {'id': 'n%d' % i, 'name': 'x', 'x': 0, 'y': 0, 'out': [str(i + 1)] if i < 1199 else [], 'in': []}
                 for i in range(1200)}
        self.assertEqual(refresh.check_tree({'nodes': nodes, 'classes': [], 'groups': {}}), [])
        # дерево без связей (выгрузка другого вида: связи не прочитаны) — замечание, установка его не берёт
        bare = {k: dict(n, out=[]) for k, n in nodes.items()}
        self.assertEqual(refresh.check_tree({'nodes': bare, 'classes': [], 'groups': {}}),
                         ['дерево: связей между узлами 0 при 1200 узлах — выгрузка другого вида, связи не прочитаны'])


class CompareTest(unittest.TestCase):
    """Что изменилось: зона убрана, добавлена, переименована; босс; узел дерева переименован; новый класс."""

    def test_zones_bosses_tree(self):
        old = {'version': '0.5.5.10', 'areas': copy.deepcopy(AREAS), 'bases': {'b1': {'name': 'Wand'}},
               'gems': {'g1': {'name': 'Spark'}}, 'mods': {'m1': {}}, 'uniques': {'U': {}}}
        new = copy.deepcopy(old)
        new['version'] = '1.0.0.1'
        del new['areas']['P1_1']
        new['areas']['G5_1'] = {'name': 'New Shore', 'act': 5, 'level': 56, 'links': [], 'bosses': ['NewBoss']}
        new['areas']['G1_2']['name'] = 'Field Renamed'
        new['areas']['G1_3']['level'] = 4
        new['areas']['G1_2']['bosses'] = ['HagBoss', 'TwinBoss']
        del new['gems']['g1']
        rep = refresh.compare(old, new, ({'n1': 'A', 'n2': 'B'}, {'Witch': ['W1']}),
                              ({'n1': 'A2', 'n3': 'C'}, {'Witch': ['W1', 'W2'], 'Druid': ['D1']}), {}, {'AtlasX': 'X'})
        z = rep['zones']
        self.assertEqual(z['added'], [('G5_1', 'New Shore', 5, 56)])
        self.assertEqual(z['removed'], [('P1_1', 'Interlude Farm', 6, 54)])
        self.assertEqual(z['renamed'], [('G1_2', 'Field', 'Field Renamed')])
        self.assertEqual(z['level'], [('G1_3', 3, 4)])
        self.assertIn(('G5_1', 'NewBoss'), rep['bosses']['added'])
        self.assertIn(('G1_2', 'TwinBoss'), rep['bosses']['added'])
        self.assertIn(('P1_1', 'ReaperBoss'), rep['bosses']['removed'])
        self.assertEqual(rep['gems']['removed'], [('g1', 'Spark')])
        self.assertEqual(rep['tree'], {'added': [('n3', 'C')], 'removed': [('n2', 'B')], 'renamed': [('n1', 'A', 'A2')]})
        self.assertEqual(rep['classes']['added'], ['Druid'])
        self.assertEqual(rep['classes']['new'], {'Druid': ['D1']})
        self.assertEqual(rep['classes']['ascendancies'], [('Witch', ['W2'], [])])
        self.assertEqual(rep['atlas']['added'], [('AtlasX', 'X')])
        text = refresh.report_text(rep)
        self.assertIn('Зоны: новых 1, убрано 1, переименовано 1, другой уровень у 1', text)
        self.assertIn('новые, акт 5: G5_1 «New Shore» (56)', text)
        self.assertIn('Дерево умений: узлов новых 1, убрано 1, переименовано 1', text)
        self.assertIn('Ручные таблицы (правила «Крафта», статы, самоцветы, флаконы): замечаний сборщика нет', text)

    def test_old_zones_changed_links_act_waypoint(self):
        """Прежние зоны по-новому: другие соседи (порядок шагов шаблона идёт по ним), другой акт, точка перехода
        появилась или убрана — в отчёте, по ним проверяют шаблон старых актов."""
        old = {'version': '0.5.5.10', 'areas': copy.deepcopy(AREAS)}
        new = copy.deepcopy(old)
        new['version'] = '1.0.0.1'
        new['areas']['G1_2']['links'] = ['G1_town', 'G1_4']
        new['areas']['G1_3']['act'] = 2
        new['areas']['G1_1']['waypoint'] = True
        new['areas']['G1_2']['waypoint'] = False
        z = refresh.compare(old, new)['zones']
        self.assertEqual(z['links'], [('G1_2', ['G1_3'], ['G1_4'])])
        self.assertEqual(z['act'], [('G1_3', 1, 2)])
        self.assertEqual(z['waypoint'], [('G1_1', True), ('G1_2', False)])
        text = refresh.report_text(refresh.compare(old, new))
        self.assertIn('другой уровень у 0, другие связи у 1, другой акт у 1, точка перехода сменилась у 2', text)
        self.assertIn('  другие связи: G1_2 −G1_3 +G1_4', text)
        self.assertIn('  другой акт: G1_3 1 -> 2', text)
        self.assertIn('  точка перехода: G1_1 появилась, G1_2 убрана', text)

    def test_builder_notes_reach_the_report(self):
        # сборщик не падает на средстве, которого нет в игре, а пишет замечание — в отчёте оно есть и помечено новым
        lost = 'свойств, которых нет в данных игры: 3 (их вес учтён, что они дают — неизвестно)'
        gone = 'в правилах крафта предмет «Orb of Before», которого нет в таблице предметов игры'
        old = {'version': '0.5.5.10', 'craft': {'pages': {'wand': {}}, 'notes': [lost]}, 'stats': {'missing': []}}
        new = {'version': '1.0.0.1', 'craft': {'pages': {'wand': {}}, 'notes': [gone, lost]},
               'stats': {'missing': ['life: base_maximum_life', 'mana: base_maximum_mana']}}
        self.assertEqual(refresh.builder_notes(old), ['крафт: ' + lost])
        self.assertEqual(refresh.builder_notes(None), [])
        rep = refresh.compare(old, new)
        stats = 'статы: в таблице статов свойства, которых нет в данных игры: life: base_maximum_life; mana: base_maximum_mana'
        self.assertEqual(rep['notes'], [('крафт: ' + gone, True), ('крафт: ' + lost, False), (stats, True)])
        text = refresh.report_text(rep)
        self.assertIn('Ручные таблицы (правила «Крафта», статы, самоцветы, флаконы) — замечаний сборщика: 3, новых 2', text)
        self.assertIn('\n  НОВОЕ — крафт: ' + gone, text)
        self.assertIn('\n  крафт: ' + lost, text)
        self.assertIn('\n  НОВОЕ — ' + stats, text)
        # отчёт читается и из файла: в JSON пары становятся списками
        again = json.loads(json.dumps(rep, ensure_ascii=False))
        self.assertEqual(refresh.report_text(again), text)
        # прежнее замечание, ставшее другим числом, — новое
        more = dict(new, craft={'pages': {}, 'notes': [lost.replace(': 3', ': 5')]}, stats={'missing': []})
        self.assertEqual(refresh.compare(old, more)['notes'], [('крафт: ' + lost.replace(': 3', ': 5'), True)])

    def test_boss_part_in_the_report(self):
        # часть «боссы»: строка сборщика каталога — в отчёте; была в прежнем каталоге и пропала — помечено новым
        with tempfile.TemporaryDirectory() as tmp:
            old_dir, new_dir = Path(tmp) / 'old', Path(tmp) / 'new'
            old_dir.mkdir()
            new_dir.mkdir()
            (old_dir / 'bosses.json.gz').write_bytes(b'x')
            old, new = {'version': '0.5.5.10', 'dir': str(old_dir)}, {'version': '1.0.0.1', 'dir': str(new_dir)}
            lost = ('боссы: расчёта сайта нет (work/site/src/bosses/calc-<1.0.0.1>.json пишет work/site/tools/bosses/calc.py)'
                    ' — части о боссах не будет')
            b = refresh.boss_report('версия данных игры: 1.0.0.1\n' + lost + '\nкрафт: страниц классов 17\n', old, new)
            self.assertEqual(b, {'line': lost, 'was': True, 'now': False})
            rep = dict(refresh.compare(old, new), bossPart=b)
            text = refresh.report_text(rep)
            self.assertIn('\nБоссы в программе: расчёта сайта нет (work/site/src/bosses/calc-<1.0.0.1>.json', text)
            self.assertIn('\n  НОВОЕ — в прежнем каталоге часть о боссах была, в новом её нет', text)
            self.assertLess(text.index('Боссы в программе'), text.index('Ручные таблицы'))
            # часть собрана — одна строка, без пометки
            (new_dir / 'bosses.json.gz').write_bytes(b'x')
            built = ('боссы: расчёт сайта 1.0.0.1 — 167 боссов, 900 ударов (3 под сомнением — не в файле), 40 имён, биомов 12; '
                     '1 байт (2 без сжатия)')
            b = refresh.boss_report(built + '\n', old, new)
            self.assertEqual((b['was'], b['now']), (True, True))
            text = refresh.report_text(json.loads(json.dumps(dict(rep, bossPart=b), ensure_ascii=False)))
            self.assertIn('\nБоссы в программе: расчёт сайта 1.0.0.1 — 167 боссов, 900 ударов', text)
            self.assertNotIn('часть о боссах была', text)
            self.assertNotIn('стало меньше', text)
            # часть собрана, но беднее прежней (11.12.2026: расчёт 1.0 без таблиц карт — биомов 13 → 0, значка нет, а
            # строка сборщика называет только «стало»): в отчёте — что пропало
            def put(folder, bosses, biomes, maps, powerful):
                body = {'bosses': {str(i): {'attacks': [{}, {}]} for i in range(bosses)}, 'names': ['a'],
                        'biomes': [{}] * biomes, 'mapBiomes': {str(i): [1] for i in range(maps)},
                        **({'powerful': ['x']} if powerful else {})}
                (folder / 'bosses.json.gz').write_bytes(gzip.compress(json.dumps(body).encode('utf-8')))
            put(old_dir, 167, 13, 152, True)
            put(new_dir, 183, 0, 0, False)
            b = refresh.boss_report(built + '\n', old, new)
            self.assertEqual(b['less'], [['biomes', 13, 0], ['mapBiomes', 152, 0], ['powerful', 1, 0]])
            text = refresh.report_text(json.loads(json.dumps(dict(rep, bossPart=b), ensure_ascii=False)))
            self.assertIn('НОВОЕ — в части о боссах стало меньше, чем в прежнем каталоге: биомов 13 → 0, карт с биомами '
                          '152 → 0, названий значка «мощный босс карты» 1 → 0;', text)
            put(new_dir, 183, 13, 160, True)
            self.assertNotIn('less', refresh.boss_report(built + '\n', old, new))
        # каталог без части о боссах и сборщик, который о ней молчит, — строки в отчёте нет
        self.assertEqual(refresh.boss_report('версия данных игры: 2\n', {'version': '1'}, {'version': '2'}),
                         {'line': None, 'was': False, 'now': False})
        self.assertNotIn('Боссы в программе', refresh.report_text(refresh.compare({'version': '1'}, {'version': '2'})))

    def test_game_version_in_the_program(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'appversion.py'
            path.write_bytes(b"x = 1\r\nGAME = '0.5.5'      # comment\r\nBUILD = 23          # comment\r\n")
            self.assertEqual(refresh.set_game_version(path, '1.0.0'), ('0.5.5', '1.0.0'))
            self.assertEqual(path.read_bytes(), b"x = 1\r\nGAME = '1.0.0'      # comment\r\nBUILD = 1          # comment\r\n")
            self.assertIsNone(refresh.set_game_version(path, '1.0.0'))

    def test_carry_old_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / '0.5.5.10', Path(tmp) / '1.0.0.1'
            (old / 'dat').mkdir(parents=True)
            (old / 'dat' / 'NPCs.json.gz').write_bytes(b'x')
            new.mkdir()
            (new / 'SOURCE.txt').write_text('head\n', encoding='utf-8')
            self.assertEqual(refresh.carry(old, new, ['dat', 'poe2db']), ['dat'])
            self.assertTrue((new / 'dat' / 'NPCs.json.gz').is_file())
            self.assertIn('Взято от прежней версии 0.5.5.10', (new / 'SOURCE.txt').read_text(encoding='utf-8'))


@unittest.skipUnless(HAVE_SOURCES and HAVE_DATA, 'нужны catalog/sources и catalog/data')
class RefreshRealTest(unittest.TestCase):
    """Нынешние источники: весь путь без сети — формат принят, каталог в черновике равен поставленному знак в знак,
    отличий нет; источник с пропавшим полем — отказ с кодом 3 и названием поля."""

    def test_same_data_same_catalogue(self):
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                code = refresh.main(['--sources', str(SOURCES), '--stage', tmp, '--root', str(ROOT)])
            self.assertEqual(code, refresh.OK)
            rep = json.loads((Path(tmp) / 'report.json').read_text(encoding='utf-8'))
            self.assertEqual(rep['version'][0], rep['version'][1])
            for key in ('bases', 'gems', 'uniques', 'mods', 'atlas'):
                self.assertEqual([len(rep[key][k]) for k in ('added', 'removed', 'renamed')], [0, 0, 0], key)
            self.assertEqual([len(rep['zones'][k]) for k in ('added', 'removed', 'renamed', 'level')], [0, 0, 0, 0])
            ver = rep['version'][1]
            built = Path(tmp) / 'data' / ver
            for f in sorted((DATA / ver).iterdir()):
                self.assertEqual((built / f.name).read_bytes(), f.read_bytes(), f.name)
            # часть «боссы» в отчёте: есть в поставленном каталоге — есть и в свежей сборке, и отчёт это говорит
            has = (DATA / ver / 'bosses.json.gz').is_file()
            self.assertEqual((rep['bossPart']['was'], rep['bossPart']['now']), (has, has))
            self.assertEqual(bool(rep['bossPart']['line']), has or bool(rep['bossPart']['line']))

    def test_changed_format_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = refresh.build.current(SOURCES)
            dst = Path(tmp) / 'sources' / src.name
            dst.mkdir(parents=True)
            for f in src.iterdir():
                if f.is_file() and f.name != 'world_areas.json':
                    try:
                        os.link(f, dst / f.name)
                    except OSError:
                        shutil.copyfile(f, dst / f.name)
            shutil.copytree(src / 'dat', dst / 'dat')
            (dst / 'poe2db').mkdir()
            areas = json.loads((src / 'world_areas.json').read_text(encoding='utf-8'))
            for a in areas.values():
                a.pop('connections', None)
            (dst / 'world_areas.json').write_text(json.dumps(areas), encoding='utf-8')
            (Path(tmp) / 'sources' / 'current.txt').write_text(src.name, encoding='utf-8')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = refresh.main(['--sources', str(Path(tmp) / 'sources'), '--stage', str(Path(tmp) / 'stage'),
                                     '--root', str(ROOT)])
            self.assertEqual(code, refresh.REFUSED)
            self.assertIn('world_areas.json: нет поля «connections»', out.getvalue())
            self.assertFalse((Path(tmp) / 'stage').exists())

    def test_no_language_tables_without_carry(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = refresh.build.current(SOURCES)
            dst = Path(tmp) / 'sources' / '1.0.0.1'
            dst.mkdir(parents=True)
            (dst / 'version.txt').write_text('1.0.0.1', encoding='utf-8')
            (Path(tmp) / 'sources' / 'current.txt').write_text('1.0.0.1', encoding='utf-8')
            # прежняя версия — та, что стоит: её dat/ доступна для --carry через папку источников
            (Path(tmp) / 'sources' / src.name).mkdir()
            args = refresh.argparse.Namespace(
                sources=str(Path(tmp) / 'sources'), old_catalog=str(DATA), old_static=None, stage=str(Path(tmp) / 'stage'),
                fetch=False, expect=None, carry=None, lang=['ru', 'en'], tree=None, tree_fetch=False)
            with self.assertRaises(refresh.Refused) as e:
                refresh.prepare(args, ROOT, {})
            self.assertIn('нет dat/, poe2db/', str(e.exception))
            self.assertIn('--carry dat,poe2db', str(e.exception))


class CheckGameTest(unittest.TestCase):
    """Чего больше нет в игре и что в ней новое."""

    def test_template_steps_on_gone_zones(self):
        w = world()
        del w['areas']['P1_1']
        found = check_game.missing_route(TEMPLATE, w)
        self.assertEqual(found, [{'step': 'farm', 'name': 'Ферма', 'field': 'zone', 'zone': 'P1_1'}])
        tpl = copy.deepcopy(TEMPLATE)
        tpl['steps'][1]['touch'] = [{'zone': 'G1_9'}]
        self.assertIn({'step': 'field', 'name': 'Поле', 'field': 'touch', 'zone': 'G1_9'},
                      check_game.missing_route(tpl, w))

    def test_reference_zone_line_and_reward(self):
        w = world(say=(), stat=('other',))
        del w['areas']['P1_1']
        w['say'] = {'Something'}
        found = check_game.missing_marks(RECORDS, w)
        self.assertIn({'id': 'boss-reaper', 'title': 'Жнец (Reaper)', 'what': 'зона', 'value': 'P1_1'}, found)
        self.assertIn({'id': 'mech-abyss', 'title': 'Бездна (Abyss)', 'what': 'зона', 'value': 'P1_1'}, found)
        self.assertIn({'id': 'boss-miller', 'title': 'Мельник (Miller)', 'what': 'реплика', 'value': 'MillerDeath'}, found)
        self.assertIn({'id': 'boss-hag', 'title': 'Ведьма (Hag)', 'what': 'награда',
                       'value': 'base_cold_damage_resistance_%'}, found)

    def test_build_gem_base_node_class(self):
        build = {'hero': {'class': 'Sorceress', 'ascendancy': 'Chronomancer'},
                 'slots': [{'id': 'weapon', 'wear': [{'classes': ['Wand', 'Crossbow']}]}],
                 'tree': {'phases': [{'id': 'start', 'nodes': [{'id': 'n1'}, {'id': 'n2'}, {'id': 'gone'}]}]},
                 'atlas': {'phases': [{'id': 'atlas', 'nodes': [{'id': 'AtlasA'}, {'id': 'AtlasB'}]}]},
                 'goals': [{'id': 'skill-spark', 'kind': 'skill', 'title': 'Искра (Spark)'},
                           {'id': 'skill-frost', 'kind': 'skill', 'title': 'Морозная бомба (Frost Bomb)'},
                           {'id': 'skill-kelari', 'kind': 'skill', 'title': 'Келари (Kelari)'},
                           {'id': 'wand', 'slot': 'weapon', 'title': 'Увядший жезл (Withered Wand)'},
                           {'id': 'any', 'slot': 'weapon', 'title': 'любое', 'any': True},
                           {'id': 'ci', 'title': 'Иммунитет к хаосу (Chaos Inoculation)', 'node': 'ci_node'}]}
        old = world()
        new = world(gems=('Spark',), bases=(), tree=('n1', 'n2'), classes={'Sorceress': ['Stormweaver']})
        found = {(r['where'], r['what']): r['value'] for r in check_game.missing_build(build, new, old)}
        self.assertEqual(found[('skill-frost', 'камень')], 'Frost Bomb')
        self.assertNotIn(('skill-kelari', 'камень'), found)          # не было камнем и в прежних данных
        self.assertEqual(found[('wand', 'база или уникальный')], 'Withered Wand')
        self.assertEqual(found[('ci', 'узел цели')], 'ci_node')
        self.assertTrue(found[('tree:start', 'узлы дерева')].startswith('1 из 3 (gone)'))
        self.assertTrue(found[('atlas:atlas', 'узлы атласа')].startswith('1 из 2 (AtlasB)'))
        self.assertEqual(found[('hero', 'восхождение')], 'Chronomancer')
        self.assertEqual(found[('slot:weapon', 'класс предметов')], 'Crossbow')

    def test_ascendancy_nodes(self):
        """Узел восхождения, который игра убрала без замены, назван — как узел дерева и атласа; данных о восхождениях в
        проверке нет — о них ни слова."""
        ids = ['AscendancySorceress1Small1', 'AscendancySorceress1Gone']
        build = {'hero': {'class': 'Sorceress', 'ascendancy': 'Stormweaver'},
                 'ascendancy': {'phases': [{'id': 'main', 'nodes': [{'id': i} for i in ids]}, {'id': 'late', 'nodes': [{'id': ids[0]}]}]},
                 'goals': [{'id': 'kept', 'title': 'x', 'node': ids[0]}, {'id': 'lost', 'title': 'y', 'node': ids[1]}]}
        w = dict(world(), ascendancy={'ids': {ids[0], 'AscendancyWitch1Small1'}, 'names': {}, 'classes': {}})
        self.assertEqual(check_game.missing_build(build, w),
                         [{'where': 'lost', 'what': 'узел цели', 'value': ids[1]},
                          {'where': 'ascendancy:main', 'what': 'узлы восхождения', 'value': '1 из 2 (%s)' % ids[1]}])
        self.assertEqual(check_game.missing_build(build, world()), [])
        self.assertIn('    ascendancy:main: нет — узлы восхождения 1 из 2 (%s)' % ids[1], check_game.text({
            'version': 'v', 'old': None, 'reference_game': 'v', 'new': {'zones': [], 'bosses': [], 'classes': [], 'variants': []},
            'missing': {'template': [], 'reference': [], 'waystones': [],
                        'plans': {'p': {'route': [], 'links': [], 'build': check_game.missing_build(build, w)}}}}))

    @unittest.skipUnless(HAVE_DATA, 'нужен catalog/data')
    def test_real_nodes_of_a_plan(self):
        """План на настоящих данных: узел, который обновление заменило другим (правило каталога nodesBefore), программа
        переводит сама — он не «пропавший»; названы только узлы без замены, у всех трёх разделов."""
        w = check_game.world(DATA, ROOT / 'planner' / 'static')
        rule = ((w['cat'].get('rules') or {}).get('nodesBefore')) or {}
        if not rule or w['ascendancy'] is None:
            self.skipTest('каталог данных игры без правила nodesBefore или деревья не собраны')
        was, now = next((a, b) for a, b in rule.items() if b in w['ascendancy']['ids'])
        self.assertNotIn(was, w['ascendancy']['ids'])
        some = {key: sorted(w[key]['ids'])[0] for key in ('tree', 'atlas', 'ascendancy')}
        build = {key: {'phases': [{'id': 'v', 'nodes': [{'id': some[key]}, {'id': key + 'Gone'}] + (
            [{'id': was}] if key == 'ascendancy' else [])}]} for key in some}
        with tempfile.TemporaryDirectory() as tmp:
            plan = Path(tmp) / 'p'
            plan.mkdir()
            for name, body in (('plan.json', {'route': 'route.json', 'build': 'build.json'}), ('route.json', {'steps': []}), ('build.json', build)):
                (plan / name).write_text(json.dumps(body), encoding='utf-8')
            res = check_game.check(w, ROOT / 'knowledge', Path(tmp), None, w)
        self.assertEqual({r['where']: r['value'] for r in res['missing']['plans']['p']['build']},
                         {'tree:v': '1 из 2 (treeGone)', 'atlas:v': '1 из 2 (atlasGone)', 'ascendancy:v': '1 из 3 (ascendancyGone)'})

    def test_build_stage_stats_of_both_shapes(self):
        """Статы этапов: список прежнего вида и группы нового, свои списки слотов — стат, которого в данных игры нет,
        назван с этапом и слотом; свой стат билда и стат из данных — нет."""
        build = {'statDefs': [{'id': 'mine'}],
                 'stages': [{'id': 'old', 'stats': ['es', {'id': 'gone_a', 'cap': 75}, 'mine']},
                            {'id': 'new', 'stats': {'order': ['gone_b'], 'sum': ['es'], 'tie': []},
                             'slotStats': {'body': {'order': [], 'sum': ['gone_c'], 'tie': ['mine']}, 'ring': {}}}]}
        found = [(r['where'], r['value']) for r in check_game.missing_build(build, world()) if r['what'] == 'стат']
        self.assertEqual(found, [('stage:old', 'gone_a'), ('stage:new', 'gone_b'), ('stage:new/body', 'gone_c')])

    def test_new_zones_bosses_classes(self):
        old = world()
        new = world(classes={'Sorceress': ['Stormweaver', 'Chronomancer'], 'Druid': ['Oracle']})
        new['areas']['G5_1'] = {'name': 'Act5 Shore', 'act': 5, 'level': 56, 'town': False, 'waypoint': True,
                                'links': [], 'bosses': ['NewBoss']}
        new['areas']['G5_town'] = {'name': 'Act5 Town', 'act': 5, 'level': 60, 'town': True, 'links': [], 'bosses': []}
        res = check_game.new_things(new, old, TEMPLATE, RECORDS)
        self.assertEqual([z['zone'] for z in res['zones']], ['G5_1'])
        self.assertEqual(res['bosses'], [{'zone': 'G5_1', 'name': 'Act5 Shore', 'boss': 'NewBoss'}])
        self.assertIn({'class': 'Druid', 'new': True, 'ascendancies': ['Oracle']}, res['classes'])
        self.assertIn({'class': 'Sorceress', 'new': False, 'ascendancies': ['Chronomancer']}, res['classes'])

    def test_core_codes(self):
        """Первая зона нового героя и город карт — без них программа не видит новый забег и карты."""
        self.assertEqual(check_game.missing_core(world()), [])
        w = world()
        del w['areas']['G1_1']
        w['areas']['G_Endgame_Town']['town'] = False
        found = check_game.missing_core(w)
        self.assertEqual([r['what'] for r in found], ['первая зона нового героя', 'город карт (G_Endgame…)'])
        w = world()
        w['areas']['G1_1']['level'] = 2
        self.assertEqual(check_game.missing_core(w)[0]['value'], 'G1_1: 2 вместо 1')
        # порядок разделов маршрута программа берёт из кодов зон (акты, за ними интерлюдии, за ними карты): в данных
        # игры интерлюдия оказалась раньше акта — об этом сказано; убежище-карта с номером акта кампании не в счёт
        w = world()
        w['areas']['MapHideoutShoreline'] = {'name': 'Shoreline Hideout', 'act': 4, 'level': 65, 'town': False}
        self.assertEqual(check_game.missing_core(w), [])
        w['areas']['G5_1'] = {'name': 'New Act', 'act': 7, 'level': 60, 'town': False}
        found = check_game.missing_core(w)
        self.assertEqual([(r['where'], r['value']) for r in found],
                         [('core.act_rank', 'Интерлюдия 1: акт 6 — раньше, чем Акт 5: акт 7')])

    def test_zones_with_one_name(self):
        """Зоны с одним названием (knowledge/area-variants.json): код справочника, которого в игре нет, — назван; зона
        сюжета с общим названием без вида в справочнике — новое (без вида их не различить в редакторе и «Разборе»);
        комнаты испытания с названием зоны сюжета не в счёт."""
        w = world()
        for code in ('G2_3', 'G2_3a'):
            w['areas'][code] = {'name': 'The Halani Gates', 'act': 2, 'level': 20, 'town': False}
        w['areas']['G2_13'] = {'name': 'Trial of the Sekhemas', 'act': 2, 'level': 22, 'town': False}
        w['areas']['Sanctum_1'] = {'name': 'Trial of the Sekhemas', 'act': 2, 'level': 22, 'town': False}
        self.assertEqual([r['value'] for r in check_game.missing_variants({'G2_3': 'fight', 'G9_9': 'peace'}, w)], ['G9_9'])
        self.assertEqual([z['zone'] for z in check_game.new_variants(w, {'G2_3': 'fight'})], ['G2_3a'])
        self.assertEqual(check_game.new_variants(w, {'G2_3': 'fight', 'G2_3a': 'peace'}), [])

    def test_hand_rules(self):
        """Класс, который держат в руках, без правила рук (новый класс 1.0) называется; у стоящего каталога — нет таких."""
        self.assertEqual(check_game.missing_hands(world()), [])
        w = dict(world(), hands={'missing': ['Blade'], 'notes': ['класса «Claw» нет в данных игры']}, held={'Blade', 'Wand'})
        self.assertEqual([(r['what'], r['value']) for r in check_game.missing_hands(w)],
                         [('класс в руках без правила рук', 'Blade'), ('правило рук', 'класса «Claw» нет в данных игры')])
        w['hands'] = {}
        self.assertEqual(check_game.missing_hands(w)[0]['value'], 'Blade, Wand')
        real = check_game.world(DATA, None)
        if real and real['hands']:
            self.assertEqual(check_game.missing_hands(real), [])

    def test_jewel_rules(self):
        """Правила самоцветов (catalog/extra/jewels.json): замечания сборщика — в проверке; базы самоцветов есть, а части
        нет — тоже; у стоящего каталога замечаний нет."""
        self.assertEqual(check_game.missing_jewels(world()), [])
        w = dict(world(), jewels={'notes': ['эмоция «X» на «Ruby»: строки «y» среди свойств игры нет']}, jewelBases=['Jewel'])
        self.assertEqual([(r['what'], r['value']) for r in check_game.missing_jewels(w)],
                         [('правила самоцветов', 'эмоция «X» на «Ruby»: строки «y» среди свойств игры нет')])
        w['jewels'] = {}
        self.assertEqual([(r['what'], r['value']) for r in check_game.missing_jewels(w)],
                         [('части самоцветов в каталоге нет', 'Jewel')])
        self.assertIn('  САМОЦВЕТЫ (catalog/extra/jewels.json): части самоцветов в каталоге нет — Jewel',
                      check_game.text({'version': 'v', 'old': None, 'reference_game': 'v', 'new': {
                          'zones': [], 'bosses': [], 'classes': [], 'variants': []},
                          'missing': {'core': [], 'template': [], 'reference': [], 'waystones': [], 'hands': [],
                                      'variants': [], 'jewels': check_game.missing_jewels(w), 'plans': {}}}))
        real = check_game.world(DATA, None)
        if real and real['jewels']:
            self.assertEqual(check_game.missing_jewels(real), [])

    def test_jewels_in_the_report(self):
        """Часть самоцветов в отчёте обновления: что поменялось в строках и замечания сборщика к их ручной таблице."""
        row = lambda **kw: dict({'id': 'M', 'side': 'P', 'lines': ['x']}, **kw)      # noqa: E731
        old = {'version': '0.5.5.10', 'jewels': {'desecrated': [row(id='A'), row(id='B')], 'crafted': [
            row(id='JewelColdDamage', emotion='Diluted Liquid Guilt', base='Sapphire', side='P')],
            'corruption': [], 'upgraded': [], 'notes': []}}
        new = {'version': '1.0.0.1', 'jewels': {'desecrated': [row(id='A'), row(id='C')], 'crafted': [
            row(id='JewelColdDamage2', emotion='Diluted Liquid Guilt', base='Sapphire', side='P')],
            'corruption': [], 'upgraded': [], 'notes': ['эмоция «X» на «Ruby»: строки «y» среди свойств игры нет']}}
        rep = refresh.compare(old, new)
        self.assertEqual(rep['jewels']['desecrated'], {'added': [('C', 'C')], 'removed': [('B', 'B')], 'renamed': []})
        self.assertEqual(rep['jewels']['crafted']['renamed'],
                         [('Diluted Liquid Guilt · Sapphire · P', 'JewelColdDamage', 'JewelColdDamage2')])
        self.assertEqual(rep['counts'][1]['jewels'], 3)
        text = refresh.report_text(rep)
        self.assertIn('Самоцветы: очернённых — новых 1, убрано 1, другое свойство у 0; свойств эмоций — новых 0, убрано 0, '
                      'другое свойство у 1', text)
        self.assertIn('свойств эмоций — другое свойство игры: Diluted Liquid Guilt · Sapphire · P: JewelColdDamage -> '
                      'JewelColdDamage2', text)
        self.assertIn('\n  НОВОЕ — самоцветы: эмоция «X» на «Ruby»: строки «y» среди свойств игры нет', text)
        # без самоцветов в обоих каталогах строки о них нет
        self.assertNotIn('Самоцветы:', refresh.report_text(refresh.compare({'version': 'a'}, {'version': 'b'})))

    def test_flask_rules(self):
        """Флаконы и обереги (catalog/extra/flasks.json и таблицы игры): замечания сборщика и базы без своих чисел — в
        проверке; базы флаконов есть, а части нет — тоже; у стоящего каталога замечаний нет."""
        self.assertEqual(check_game.missing_flasks(world()), [])
        w = dict(world(), flasks={'notes': ['ручное правило флаконов «quality» без источника (src) или его нет']},
                 flaskBases=['LifeFlask'], flaskBare=['Lesser Life Flask'])
        self.assertEqual([(r['where'], r['value']) for r in check_game.missing_flasks(w)], [
            ('catalog/extra/flasks.json', 'ручное правило флаконов «quality» без источника (src) или его нет'),
            ('catalog/dat_items.py', 'Lesser Life Flask')])
        w['flasks'] = {}
        self.assertEqual([(r['what'], r['value']) for r in check_game.missing_flasks(w)],
                         [('части флаконов в каталоге нет', 'LifeFlask')])
        self.assertIn('  ФЛАКОНЫ (catalog/extra/flasks.json): части флаконов в каталоге нет — LifeFlask',
                      check_game.text({'version': 'v', 'old': None, 'reference_game': 'v', 'new': {
                          'zones': [], 'bosses': [], 'classes': [], 'variants': []},
                          'missing': {'core': [], 'template': [], 'reference': [], 'waystones': [], 'hands': [],
                                      'variants': [], 'jewels': [], 'flasks': check_game.missing_flasks(w), 'plans': {}}}))
        real = check_game.world(DATA, None)
        if real and real['flasks']:
            self.assertEqual(check_game.missing_flasks(real), [])
            self.assertEqual(real['flaskBare'], [])

    def test_flasks_in_the_report(self):
        """Флаконы и обереги в отчёте обновления: у каких баз изменились свои числа, базы без чисел (таблиц не было) —
        «НОВОЕ», источники ячеек оберегов, замечания сборщика."""
        base = lambda name, cls, **f: {'name': name, 'class': cls, 'flask': f}      # noqa: E731
        slots = lambda *ids: {'mods': {i: {'stat': 'num_charm_slots'} for i in ids}, 'augments': {}, 'nodes': []}  # noqa: E731
        old = {'version': '1.0.0.4', 'bases': {'a': base('Lesser Life Flask', 'LifeFlask', life=50, secs=3),
                                               'b': base('Thawing Charm', 'UtilityFlask', secs=3)},
               'flasks': {'slots': slots('Belt1', 'Old'), 'notes': []}}
        new = {'version': '1.0.0.5', 'bases': {'a': base('Lesser Life Flask', 'LifeFlask', life=60, secs=3),
                                               'b': {'name': 'Thawing Charm', 'class': 'UtilityFlask'}},
               'flasks': {'slots': slots('Belt1', 'Rune'), 'notes': ['узла дерева charms8 … нет']}}
        rep = refresh.compare(old, new)
        self.assertEqual(rep['flasks']['numbers'], [('Lesser Life Flask', {'life': 50, 'secs': 3}, {'life': 60, 'secs': 3})])
        self.assertEqual(rep['flasks']['bare'], ['Thawing Charm'])
        self.assertEqual(rep['flasks']['slots']['added'], [('Rune', 'num_charm_slots')])
        self.assertEqual((rep['counts'][0]['flasks'], rep['counts'][1]['flasks']), (2, 1))
        text = refresh.report_text(rep)
        self.assertIn('Флаконы и обереги: свои числа изменились у 1 баз; без чисел 1; источники ячеек оберегов — новых 1, '
                      'убрано 1, другой стат у 0', text)
        self.assertIn('  НОВОЕ — у баз флаконов нет своих чисел', text)
        self.assertIn('\n  НОВОЕ — флаконы: узла дерева charms8 … нет', text)
        # без флаконов в обоих каталогах строки о них нет
        self.assertNotIn('Флаконы и обереги:', refresh.report_text(refresh.compare({'version': 'a'}, {'version': 'b'})))

    def test_stamp_only_the_game_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'landmarks.json'
            body = '{\r\n  "version": 1,\r\n  "game": "0.5.5.10",\r\n  "landmarks": [\r\n  ]\r\n}\r\n'
            path.write_bytes(body.encode('utf-8'))
            check_game.stamp_reference(path, '1.0.0.1')
            self.assertEqual(path.read_bytes().decode('utf-8'), body.replace('0.5.5.10', '1.0.0.1'))

    @unittest.skipUnless(HAVE_DATA, 'нужен catalog/data')
    def test_real_data_nothing_missing(self):
        # шаблон и справочник — против данных игры; планы проекта (plans/) в счёт не идут: там план DoV для 0.5.5, он с
        # программой не выпускается (его шагов на интерлюдиях в игре 1.0 нет — так и должно быть)
        w = check_game.world(DATA, ROOT / 'planner' / 'static')
        with tempfile.TemporaryDirectory() as no_plans:
            res = check_game.check(w, ROOT / 'knowledge', Path(no_plans), None, w)
        self.assertEqual(check_game.count_missing(res), 0, check_game.text(res))
        self.assertEqual(res['new'], {'zones': [], 'bosses': [], 'classes': [], 'variants': []})

    @unittest.skipUnless(HAVE_DATA, 'нужен catalog/data')
    def test_real_data_without_interludes(self):
        """Как в 1.0: интерлюдий нет, акт 5 есть — шаги шаблона на интерлюдиях и записи справочника названы."""
        w = check_game.world(DATA, ROOT / 'planner' / 'static')
        if not any(c.startswith(('P1_', 'P2_', 'P3_')) for c in w['areas']):
            self.skipTest('репетиция перехода 0.5.5 → 1.0 на данных с интерлюдиями: в текущих данных игры интерлюдий нет')
        old = copy.copy(w)
        w = dict(w, areas={c: a for c, a in w['areas'].items() if not c.startswith(('P1_', 'P2_', 'P3_'))})
        w['areas']['G5_1'] = {'name': 'Act5', 'act': 5, 'level': 56, 'town': False, 'waypoint': True, 'links': [],
                              'bosses': ['B5']}
        res = check_game.check(w, ROOT / 'knowledge', ROOT / 'plans', None, old)
        tpl = json.loads((ROOT / 'knowledge' / 'campaign.json').read_text(encoding='utf-8'))
        gone = {s['id'] for s in tpl['steps'] if (s.get('zone') or '').startswith('P')}
        self.assertEqual({r['step'] for r in res['missing']['template'] if r['field'] == 'zone'}, gone)
        self.assertTrue(res['missing']['reference'])
        self.assertEqual([z['zone'] for z in res['new']['zones']], ['G5_1'])
        self.assertEqual(res['new']['bosses'][0]['boss'], 'B5')


class DraftRouteTest(unittest.TestCase):
    """Черновик шаблона: пропавшие зоны уходят, новые акты встают по порядку до карт, боссы — записями справочника."""

    def areas_10(self):
        areas = copy.deepcopy(AREAS)
        del areas['P1_1']
        areas['G1_town']['links'].append('G2_1')
        areas.update({
            'G2_town': {'name': 'Act2 Town', 'act': 2, 'level': 30, 'town': True, 'waypoint': True,
                        'links': ['G2_1', 'G2_3'], 'bosses': []},
            'G2_1': {'name': 'Desert', 'act': 2, 'level': 20, 'town': False, 'waypoint': True, 'links': ['G2_town', 'G2_2'],
                     'bosses': []},
            'G2_2': {'name': 'Desert Cave', 'act': 2, 'level': 21, 'town': False, 'waypoint': False, 'links': ['G2_1'],
                     'bosses': ['CaveBoss']},
            'G2_3': {'name': 'Oasis', 'act': 2, 'level': 20, 'town': False, 'waypoint': True, 'links': ['G2_town'],
                     'bosses': []},
            'G2_3a': {'name': 'Oasis', 'act': 2, 'level': 20, 'town': False, 'waypoint': False, 'links': ['G2_town'],
                      'bosses': []},
            'G2_9': {'name': 'Library', 'act': 2, 'level': 25, 'town': False, 'waypoint': True, 'links': [], 'bosses': []},
            'G2_WorldMap': {'name': 'Act 2', 'act': 2, 'level': 0, 'town': False, 'links': [], 'bosses': []},
        })
        return areas

    def test_draft(self):
        areas = self.areas_10()
        names = {'CaveBoss': ('Пещерный король', 'The Cave King')}
        new, recs, rep = draft_route.draft(TEMPLATE, RECORDS, areas, {'G2_1': 'Пустыня'}, AREAS, names, 'campaign-1.0')
        ids = [s['id'] for s in new['steps']]
        self.assertEqual(ids, ['shore', 'field', 'burrow', 'desert', 'desert-cave', 'oasis', 'maps', 'maps-65'])
        steps = {s['id']: s for s in new['steps']}
        self.assertEqual(steps['desert']['name'], 'Пустыня')
        self.assertNotIn('touch', steps['desert'])                          # у пещеры точки нет
        self.assertEqual(steps['desert-cave']['touch'], [{'zone': 'G2_3'}])
        self.assertNotIn('touch', steps['oasis'])                           # дальше — город карт: не точка шага
        self.assertEqual(steps['oasis'].get('also'), ['G2_3a'])           # двойник — тот же шаг
        self.assertEqual(steps['burrow'].get('touch'), [{'zone': 'G2_1'}])  # точка следующей зоны
        self.assertEqual(rep['dropped_steps'], [('farm', 'Ферма', 'P1_1')])
        self.assertEqual(rep['isolated'], [('G2_9', 'Library')])          # без входа — не шаг
        self.assertNotIn('boss-reaper', recs)
        self.assertEqual(recs['mech-abyss']['zones'], ['G1_2'])
        self.assertNotIn('early', recs['ascendancy'])                    # ступень после записи, которой нет
        self.assertIn(('ascendancy', 'Восхождение (Ascendancy)', 'early −3:boss-reaper'), rep['trimmed_records'])
        self.assertEqual(recs['boss-the-cave-king'], {'id': 'boss-the-cave-king', 'kind': 'boss', 'zone': 'G2_2',
                                                      'title': 'Пещерный король (The Cave King)'})
        self.assertIn({'id': 'boss-the-cave-king', 'need': 'desert-cave'}, new['goals'])
        self.assertNotIn('farm', [g['need'] for g in new['goals']])
        self.assertEqual(new['id'], 'campaign-1.0')
        self.assertEqual(draft_route.template_id('1.0.0.3'), 'campaign-1.0')
        self.assertEqual(draft_route.template_id('4.5.2.1'), 'campaign-0.5')

    def test_order_follows_links(self):
        areas = {'G4_town': {'name': 'Ship', 'act': 4, 'level': 50, 'town': True, 'links': ['G4_1', 'G4_2']},
                 'G4_1': {'name': 'Isle A', 'act': 4, 'level': 46, 'links': ['G4_town', 'G4_1b']},
                 'G4_1b': {'name': 'Cave A', 'act': 4, 'level': 47, 'links': ['G4_1']},
                 'G4_2': {'name': 'Isle B', 'act': 4, 'level': 46, 'links': ['G4_town', 'G4_2b']},
                 'G4_2b': {'name': 'Cave B', 'act': 4, 'level': 47, 'links': ['G4_2']}}
        self.assertEqual(draft_route.order_act(['G4_2b', 'G4_1', 'G4_2', 'G4_1b'], 4, areas),
                         ['G4_1', 'G4_1b', 'G4_2', 'G4_2b'])     # остров и его пещера — подряд

    @unittest.skipUnless(HAVE_DATA, 'нужен catalog/data')
    def test_old_catalog_by_version_folder(self):
        """Прежние данные называют папкой версии (catalog/data/0.5.5.10): после установки новых current.txt — не их."""
        ver = (DATA / 'current.txt').read_text(encoding='utf-8').strip()
        cat = check_game.load_catalog(DATA / ver)
        self.assertEqual(cat['version'], ver)
        self.assertEqual(len(cat['areas']), len(gamedata.load(DATA)['areas']))
        self.assertTrue(gamedata.log_pack(cat, 'en'))

    @unittest.skipUnless(HAVE_DATA, 'нужен catalog/data')
    def test_real_data_same_files(self):
        """Нынешние данные: черновик шаблона и справочника равен файлам знак в знак."""
        with tempfile.TemporaryDirectory() as tmp:
            with contextlib.redirect_stdout(io.StringIO()):
                code = draft_route.main(['--catalog', str(DATA), '--old-catalog', str(DATA), '--sources', str(SOURCES),
                                         '--knowledge', str(ROOT / 'knowledge'), '--out', tmp])
            self.assertEqual(code, 0)
            for name in ('campaign.json', 'landmarks.json'):
                self.assertEqual((Path(tmp) / name).read_bytes(), (ROOT / 'knowledge' / name).read_bytes(), name)

    @unittest.skipUnless(HAVE_DATA and HAVE_SOURCES, 'нужны catalog/data и catalog/sources')
    def test_real_act_drafted_like_the_hand_made(self):
        """Акт 3 «как новый»: черновик называет все его зоны шаблона и почти в том же порядке, что сделан руками."""
        cat = gamedata.load(DATA)
        areas = cat['areas']
        tpl = json.loads((ROOT / 'knowledge' / 'campaign.json').read_text(encoding='utf-8'))
        recs = json.loads((ROOT / 'knowledge' / 'landmarks.json').read_text(encoding='utf-8'))['landmarks']
        hand = list(dict.fromkeys(s['zone'] for s in tpl['steps'] if (s.get('zone') or '').startswith('G3_')))
        old = {c: a for c, a in areas.items() if not c.startswith('G3_')}
        t2 = dict(tpl, steps=[s for s in tpl['steps'] if not (s.get('zone') or '').startswith('G3_')])
        keep = {s['id'] for s in t2['steps']}
        t2['goals'] = [g for g in tpl['goals'] if g.get('need') in keep]
        new, out, rep = draft_route.draft(t2, recs, areas, cat['lang']['ru']['areas'], old,
                                          draft_route.boss_names(refresh.build.current(SOURCES)), 'x')
        got = [r[1] for r in rep['added_steps']]
        also = [z for s in new['steps'] if s['id'] in {r[0] for r in rep['added_steps']} for z in s.get('also') or []]
        self.assertEqual(set(hand) - set(got) - set(also), set())
        pos = {z: i for i, z in enumerate(got)}
        common = [z for z in hand if z in pos]
        pairs = [(a, b) for i, a in enumerate(common) for b in common[i + 1:]]
        agree = sum(1 for a, b in pairs if pos[a] < pos[b])
        self.assertGreaterEqual(agree / len(pairs), 0.9)
        ids = [s['id'] for s in new['steps']]
        first = ids.index(rep['added_steps'][0][0])
        self.assertEqual(new['steps'][first + len(got)]['id'], 'whakapanu')   # акт 3 — до акта 4


if __name__ == '__main__':
    unittest.main()
