# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Дерево атласа из файлов самой игры: Atlas.min.json в виде выгрузки repoe-fork (его без правок читает planner/atlasgeo.py)
и atlas-ru.json в виде catalog/extra/atlas-ru.json — русские названия узлов, их тексты, варианты выбора и условия.

Зачем. Дерево атласа программа брала из выгрузки repoe-fork (catalog/sources/<версия>/Atlas.min.json), а русские слова —
из карточек poe2db, собранных под 0.5.5 (catalog/extra/atlas-ru.json). В игре 1.0 основное дерево атласа другое, а
выгрузка repoe-fork под 1.0 ещё не вышла. Граф дерева и таблицы есть в самой игре с первой минуты.

Откуда что.
  граф           <таблицы>/psg/metadata/atlasskillgraphs/atlasskillgraph.psg — файл игры (вид 3): мест на каждой орбите,
                 корни, группы (x, y) и их узлы: номер графа, орбита, место на орбите, связи (номер графа соседа и орбита
                 связи со знаком). read_psg; разбор проверяет себя — файл прочитан ровно до конца.
  запись узла    PassiveSkills — строка, у которой PassiveSkillGraphId = номер узла графа (у каждого узла атласа такая
                 строка одна): Id — имя узла, как его пишет лог игры; Name; Stats -> Stats.Id и Stat1Value…Stat7Value;
                 признаки IsKeystone, IsNotable, IsJustIcon, IsRootOfAtlasTree …; AtlasSubTree -> AtlasPassiveSkillSubTrees
                 (дерево механики); VariantType -> варианты выбора (PassiveSkillVariants: Type -> строка PassiveSkills
                 варианта, по порядку строк); Requirement -> ClientStrings — что нужно, чтобы взять узел («Requires
                 completing the Burning Monolith»).
  тексты         описания свойств игры: atlas_stat_descriptions.csd (узлы), atlas_variant_stat_descriptions.csd (варианты
                 выбора; его no_description прячет строку свойства у варианта), за ними stat_descriptions.csd — на всех
                 языках клиента. Свойство с числом 0 строки не даёт (так пишет игра). Свойство, которого нет ни в одном
                 описании, строки не даёт (так у repoe-fork и в игре).
  языки          таблицы на языках клиента (catalog/dat_pack.py, dat/PassiveSkills.json.gz — Name, dat/ClientStrings.json.gz —
                 Text): строки этих таблиц идут в том же порядке, что в английской выгрузке, — это проверяется.

Atlas.min.json — поля, которые читают planner/atlasgeo.py и проверка формы catalog/refresh.py (ATLAS_KEYS), и остальные
поля выгрузки repoe-fork, какие есть в таблицах:
  orbit_radii       радиусы орбит — ORBIT_RADII. В файлах игры их нет (их знает сам клиент). Взяты по дереву героя:
                    GGG выкладывает его с готовыми координатами (treedata/ggg/data.json), и с этими радиусами разбор его
                    графа и формулы planner/atlasgeo.py дают те же координаты и центры дуг (hero_check). У repoe-fork
                    были другие (162, 335, 493, 662, 846, 251, 1080, 1332) — с ними дерево героя не сходится
  skills_per_orbit  мест на орбите — из графа
  roots             корни деревьев — из графа, по порядку (основное дерево первое)
  groups            группы графа по порядку: {x, y, flag, passives: [{hash, radius, position_clockwise, connections,
                    splines}]}; radius — орбита узла, position_clockwise — место, connections — номера соседей, splines —
                    орбиты связей (0 — прямая, ±k — дуга радиуса орбиты k, 2147483647 — прямая), как в графе
  passives          {номер узла строкой: запись} — все узлы графа: hash, id, name, stats {свойство: число}, stat_text
                    (английские строки описаний с разметкой [Ключ|слово], как у repoe-fork), is_keystone, is_notable,
                    is_icon_only, is_atlas_root, is_jewel_socket, is_ascendancy_starting_node, is_multiple_choice,
                    is_multiple_choice_option, is_free, skill_points, weapon_set_points, icon, flavour_text, atlas_group,
                    reminder_text (пусто — как у repoe-fork во всём атласе 0.5.5), atlas_subtree {id, image, background,
                    illustration {x, y}, counter {x, y}} — только у узлов дерева механики
  art, title        рамки и фоны групп атласа (PassiveSkillTreeUIArt, строка Atlas -> PassiveSkillTreeNodeFrameArt);
                    название — как у repoe-fork
Сверено на 0.5.5.10 (catalog/test_dat_atlas.py): строки текста из описаний 0.5.5.10 — те же, что stat_text repoe-fork, у
всех 572 узлов, чьи свойства в 1.0 те же; у 205 узлов, что остались в 1.0, места, орбиты и связи — те же, что у
repoe-fork 0.5.5.10 (деревья механик в 1.0 сдвинуты целиком).

atlas-ru.json — тот же вид, что catalog/extra/atlas-ru.json (его читает planner/atlasgeo.py четвёртым аргументом):
  names   {английское название узла: русское} — PassiveSkills.Name на русском
  nodes   {английское название: {when, text, count, ids?}}:
            text   русские строки описаний свойств узла (без разметки; строка описания в две строки — две строки, как
                   в английском тексте). У узла с выбором за его строками идут варианты: по одному на вариант, строки
                   варианта — через « · »; порядок — порядок строк PassiveSkillVariants (номер варианта в плане)
            when   условия: уровень области — «Действует на области N+ уровня» (строка ClientStrings
                   AtlasPassiveAreaRequirements с числом); затем ClientStrings по Requirement на русском («Требует
                   завершения Горящего монолита»). Число уровня — столбец PassiveSkills без имени в схеме (LEVEL_COLUMN):
                   его даёт файл <таблицы>/PassiveSkills-unnamed.json.gz (work/dat/tools/steam_columns.py), 0 — уровня
                   нет. Сверено на 1.0.0.2: у 432 из 436 прежних узлов, чей уровень знала карточка poe2db 0.5.5, то же
                   число; 4 узла уникальных карт в 1.0 уровня не имеют (и «Требует» у них другое). Файла нет — уровень
                   у узлов, что были в 0.5.5, из прежнего atlas-ru.json (names_ref), у новых его нет — они перечислены в
                   ответе (level_unknown)
            count  сколько узлов дерева носят это название; ids {id: условия} — у названий, которые носят несколько
                   узлов (у них условия могут быть разными)
  trees   {id корня: название дерева} — из прежнего atlas-ru.json как есть (раздел ведётся руками)

Запуск: python -I -X utf8 catalog/dat_atlas.py --tables <папка таблиц> --lang <папка с dat/ на языках> --out <папка>
        [--names-ref <прежний atlas-ru.json>] [--hero <data.json GGG>] [--compare <прежний atlas.json программы>]
  --tables  папка выгрузки таблиц игры (work/dat/<версия>: <Таблица>.json.gz — список строк, psg/ — графы деревьев);
  --lang    папка источников каталога этой версии (catalog/sources/<версия>): dat/PassiveSkills.json.gz,
            dat/ClientStrings.json.gz на языках и dat/*.csd.gz; по умолчанию — та, что названа в catalog/sources/current.txt;
  --hero    выгрузка GGG дерева героя: проверить на нём разбор графа и формулы planner/atlasgeo.py (hero_check);
  --compare прежний planner/static/atlas.json: сколько узлов осталось, новых, ушедших.
Код выхода: 0 — записано; 2 — неверный запуск; 3 — отказ (нет графа, таблиц или описаний, ссылка вне таблицы, проверка
не прошла), ничего не записано.
Из catalog/refresh.py: sources_from_dat(папка таблиц, папка источников раннего каталога) — записать оба файла.
"""
import argparse
import collections
import gzip
import hashlib
import json
import math
import re
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (HERE, ROOT / 'planner'):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

OK, USAGE, REFUSED = 0, 2, 3
GRAPH = Path('psg') / 'metadata' / 'atlasskillgraphs' / 'atlasskillgraph.psg'
HERO_GRAPH = Path('psg') / 'metadata' / 'passiveskillgraph.psg'
NAMES_REF = HERE / 'extra' / 'atlas-ru.json'
# Дерево, под которое собран прежний atlas-ru.json (карточки poe2db 0.5.5): его условия — по названию, а в 1.0 новые
# узлы носят и прежние названия («Adaptive Biology» — теперь WhiteUpgradedRaresGeneric1). Уровень области берётся из
# карточки только у узла с тем же id и тем же названием, что в этом дереве.
REF_TREE = HERE / 'sources' / '0.5.5.10' / 'Atlas.min.json'
FILES = ('Atlas.min.json', 'atlas-ru.json')
# Радиусы орбит: в файлах игры их нет. По дереву героя 1.0 (и 0.5.5.10) из выгрузки GGG: у всех узлов орбиты k
# расстояние до центра группы — это число (с точностью до округления GGG); hero_check проверяет его на всех узлах.
ORBIT_RADII = (0, 82, 164, 334, 488, 657, 839, 250, 1076, 1320)
NO_ORBIT = 2147483647
STAT_SLOTS = 7
# таблица игры -> столбцы, которые читаются (имена — dat-schema)
TABLES = {
    'PassiveSkills': ('Id', 'Name', 'PassiveSkillGraphId', 'Icon_DDSFile', 'Stats', 'FlavourText', 'IsKeystone',
                      'IsNotable', 'IsJustIcon', 'IsJewelSocket', 'IsAscendancyStartingNode', 'SkillPointsGranted',
                      'IsMultipleChoice', 'IsMultipleChoiceOption', 'AtlasNodeGroup', 'AtlasSubTree', 'IsRootOfAtlasTree',
                      'WeaponPointsGranted', 'IsFree', 'VariantType', 'Requirement')
                     + tuple('Stat%dValue' % k for k in range(1, STAT_SLOTS + 1)),
    'Stats': ('Id',),
    'AtlasPassiveSkillSubTrees': ('Id', 'UI_Image', 'UI_Background', 'IllustrationX', 'IllustrationY', 'CounterX',
                                  'CounterY'),
    'ClientStrings': ('Id', 'Text'),
    'PassiveSkillVariants': ('Type', 'Variant'),
}
# рамки и фоны групп атласа — для поля art (его planner/atlasgeo.py не читает): нет таблиц — поля нет
ART_TABLES = {
    'PassiveSkillTreeUIArt': ('Id', 'GroupBackgroundSmall', 'GroupBackgroundMedium', 'GroupBackgroundLarge',
                              'GroupBackgroundSmallBlank', 'GroupBackgroundMediumBlank', 'GroupBackgroundLargeBlank', 'Glow',
                              'PassiveFrame', 'NotableFrame', 'KeystoneFrame', 'AscendancyStart'),
    'PassiveSkillTreeNodeFrameArt': ('Normal', 'CanAllocate', 'Active'),
}
LANG_TABLES = {'PassiveSkills': 'Name', 'ClientStrings': 'Text'}
NODE_DESCS = ('atlas_stat_descriptions.csd', 'stat_descriptions.csd')
OPTION_DESCS = ('atlas_variant_stat_descriptions.csd',) + NODE_DESCS
CSD_LANGS = {'Russian': 'ru', 'German': 'de', 'French': 'fr', 'Spanish': 'es', 'Portuguese': 'pt', 'Japanese': 'ja',
             'Korean': 'ko', 'Thai': 'th', 'Traditional Chinese': 'zh-Hant', 'Turkish': 'tr'}
LEVEL_ROW = 'AtlasPassiveAreaRequirements'      # «Действует на области {0}+ уровня» — так клиент пишет уровень узла
LEVEL_WORD = 'Действует'                        # строки уровня в прежнем atlas-ru.json начинаются с него
# Уровень области, с которого узел действует (0 — всегда): столбец PassiveSkills, которого схема dat-schema не называет, —
# число i32 со смещения 435 строки шириной 500 (схема от 2026-12-11). Выгрузка безымянных столбцов — отдельный файл рядом
# с таблицей (work/dat/tools/steam_columns.py): список строк {_index, Id, u<смещение>…}.
UNNAMED = 'PassiveSkills-unnamed.json.gz'
LEVEL_COLUMN = 'u435'
LEVEL_MAX = 100
OPTION_SEP = ' · '                              # строки одного варианта выбора — в одну строку
TITLE = 'Atlas Skills'                          # как у repoe-fork
RE_MARK = re.compile(r'\[([^\]|]*)\|([^\]]*)\]')
RE_MARK1 = re.compile(r'\[([^\]]*)\]')
RE_COND = re.compile(r'!?(?:#|-?\d+)(?:\|(?:#|-?\d+))?')
RE_PLACE = re.compile(r'\{(\d*)(?::([^}]*))?\}')
RE_BRACE = re.compile(r'\{\{|\}\}|\{[^{}]*\}')


class AtlasError(ValueError):
    """Графа, таблиц или описаний нет, они прочитаны не так или проверка не прошла."""


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


# --- граф дерева (.psg) -------------------------------------------------------------------------------------------

def read_psg(path):
    """Граф дерева из файла игры .psg (вид 3): {version, flag, orbits: [мест на орбите], roots: [номер узла], groups:
    [{x, y, flag, nodes: [номер]}], nodes: {номер: {group, orbit, pos, conns: [(номер соседа, орбита связи)]}}}.
    Файл должен быть прочитан ровно до конца — иначе AtlasError (разбор не подходит к файлу)."""
    d = Path(path).read_bytes()
    try:
        o = 0
        version, flag, n_orb = struct.unpack_from('<BBB', d, o)
        o += 3
        orbits = list(d[o:o + n_orb])
        o += n_orb
        (n_root,) = struct.unpack_from('<I', d, o)
        o += 4
        roots = []
        for _ in range(n_root):
            rid, _zero = struct.unpack_from('<II', d, o)
            o += 8
            roots.append(rid)
        (n_groups,) = struct.unpack_from('<I', d, o)
        o += 4
        groups, nodes = [], {}
        for g in range(n_groups):
            x, y, gflag, _u1, _u2, count = struct.unpack_from('<ffIIbI', d, o)
            o += 21
            members = []
            for _ in range(count):
                nid, orbit, pos, n_conn = struct.unpack_from('<IIII', d, o)
                o += 16
                conns = []
                for _ in range(n_conn):
                    cid, corbit = struct.unpack_from('<Ii', d, o)
                    o += 8
                    conns.append((cid, corbit))
                if nid in nodes:
                    raise AtlasError('%s: узел %d стоит в двух группах' % (path, nid))
                nodes[nid] = {'group': g, 'orbit': orbit, 'pos': pos, 'conns': conns}
                members.append(nid)
            groups.append({'x': x, 'y': y, 'flag': gflag, 'nodes': members})
    except struct.error as e:
        raise AtlasError('%s: файл кончился раньше разбора (%s) — это не граф дерева вида 3' % (path, e))
    if o != len(d):
        raise AtlasError('%s: разбор не подходит к файлу — прочитано %d из %d байт' % (path, o, len(d)))
    for nid, n in nodes.items():
        if not n['orbit'] < len(orbits) or not n['pos'] < max(orbits[n['orbit']], 1):
            raise AtlasError('%s: у узла %d орбита %d, место %d — таких в графе нет' % (path, nid, n['orbit'], n['pos']))
    return {'version': version, 'flag': flag, 'orbits': orbits, 'roots': roots, 'groups': groups, 'nodes': nodes}


def node_xy(graph, nid, radii=ORBIT_RADII):
    """Место узла, как его считает planner/atlasgeo.py: угол = 2π·место/мест_на_орбите (0 — вверх, по часовой стрелке),
    x = x_группы + R·sin(угол), y = y_группы − R·cos(угол)."""
    n = graph['nodes'][nid]
    g = graph['groups'][n['group']]
    angle = 2 * math.pi * n['pos'] / graph['orbits'][n['orbit']]
    r = radii[n['orbit']]
    return g['x'] + r * math.sin(angle), g['y'] - r * math.cos(angle)


def trees_of(graph):
    """Номер дерева каждого узла — по корню, до которого от него можно дойти (как planner/atlasgeo.py): {номер узла:
    номер корня в roots}. Узел, до которого не дойти ни от одного корня, в ответ не входит."""
    near = collections.defaultdict(set)
    for a, n in graph['nodes'].items():
        for b, _ in n['conns']:
            if b in graph['nodes'] and a != b:
                near[a].add(b)
                near[b].add(a)
    out = {}
    for k, root in enumerate(graph['roots']):
        if root not in graph['nodes'] or root in out:
            continue
        seen, queue = {root}, [root]
        while queue:
            for nb in near[queue.pop()]:
                if nb not in seen:
                    seen.add(nb)
                    queue.append(nb)
        for nid in seen:
            out.setdefault(nid, k)
    return out


# --- таблицы игры -------------------------------------------------------------------------------------------------

def _load(path):
    raw = path.read_bytes()
    if path.suffix == '.gz':
        raw = gzip.decompress(raw)
    return json.loads(raw.decode('utf-8'))


def _rows(data, name):
    """Строки таблицы: список строк (выгрузка pathofexile-dat; поле _index — номер строки) или таблица столбцов
    (catalog/dat_pack.py; столбец на языках — английский)."""
    if isinstance(data, list):
        if not all(isinstance(r, dict) for r in data):
            raise AtlasError('таблица %s: не список строк' % name)
        return [r if '_index' in r else dict(r, _index=i) for i, r in enumerate(data)]
    if isinstance(data, dict) and isinstance(data.get('columns'), dict):
        cols = {c: (v.get('en') if isinstance(v, dict) else v) for c, v in data['columns'].items()}
        n = data.get('rows')
        if not _int(n) or any(not isinstance(v, list) or len(v) != n for v in cols.values()):
            raise AtlasError('таблица %s: столбцы разной длины или без английского' % name)
        return [dict({c: v[i] for c, v in cols.items()}, _index=i) for i in range(n)]
    raise AtlasError('таблица %s: не список строк и не таблица столбцов' % name)


def read_table(folder, name, need):
    """Строки таблицы игры name из папки: <папка>/<name>.json.gz (.json) или <папка>/dat/<name>.json.gz — та, где есть все
    столбцы need. Нет файла — None; есть, но без столбцов — AtlasError."""
    lost = None
    for path in (Path(folder) / (name + '.json.gz'), Path(folder) / (name + '.json'), Path(folder) / 'dat' / (name + '.json.gz')):
        if not path.is_file():
            continue
        rows = _rows(_load(path), name)
        miss = [c for c in need if c not in (rows[0] if rows else {})]
        if rows and not miss:
            return rows
        lost = lost or (path, miss)
    if lost:
        raise AtlasError('%s: нет столбцов %s — выгрузить таблицу со всеми столбцами схемы' % (
            lost[0], ', '.join(lost[1]) or '(таблица пуста)'))
    return None


def read_tables(folder, art=True):
    """{таблица: строки} для TABLES (и ART_TABLES, если они есть) из папки; нужной нет — AtlasError со списком."""
    out, missing = {}, []
    for name, need in TABLES.items():
        rows = read_table(folder, name, need)
        if rows is None:
            missing.append(name)
        else:
            out[name] = rows
    if missing:
        raise AtlasError('в %s нет таблиц игры %s' % (folder, ', '.join(missing)))
    for name, need in (ART_TABLES.items() if art else ()):
        try:
            rows = read_table(folder, name, need)
        except AtlasError:
            rows = None
        if rows is not None:
            out[name] = rows
    return out


def read_langs(folder, tables):
    """Столбцы на языках клиента: {таблица: {язык: [значение по строкам]}} — LANG_TABLES из <папка>/dat/ (или самой папки),
    таблицы вида столбцов (catalog/dat_pack.py). Строки должны идти в том же порядке, что в английской выгрузке tables
    (сверяется Id), — иначе AtlasError: перевод попал бы не на ту строку."""
    out = {}
    for name, col in LANG_TABLES.items():
        data = None
        for path in (Path(folder) / 'dat' / (name + '.json.gz'), Path(folder) / (name + '.json.gz')):
            if path.is_file():
                data = _load(path)
                break
        if not isinstance(data, dict) or not isinstance((data.get('columns') or {}).get(col), dict):
            raise AtlasError('в %s нет таблицы %s со столбцом %s на языках (dat/%s.json.gz, catalog/dat_pack.py)' % (
                folder, name, col, name))
        ids, english = data['columns'].get('Id'), tables[name]
        if not isinstance(ids, list) or len(ids) != len(english) or any(
                ids[i] != r['Id'] for i, r in enumerate(english)):
            raise AtlasError('%s на языках (%s) — не те строки, что в английской выгрузке: другая версия игры?' % (
                name, folder))
        out[name] = {lang: vals for lang, vals in data['columns'][col].items() if isinstance(vals, list)
                     and len(vals) == len(english)}
    return out


def read_levels(folder, tables):
    """Уровень области каждой строки PassiveSkills (0 — уровня нет): [число по номерам строк] из <папка>/UNNAMED (столбец
    LEVEL_COLUMN) или None — файла нет. Файл должен идти строка в строку с английской таблицей (сверяется Id), числа —
    целые 0…LEVEL_MAX; иначе AtlasError: столбец прочитан со сдвигом или файл от другой версии игры."""
    path = Path(folder) / UNNAMED
    if not path.is_file():
        return None
    data = _load(path)
    english = tables['PassiveSkills']
    if not isinstance(data, list) or len(data) != len(english) or any(
            not isinstance(r, dict) or r.get('Id') != english[i]['Id'] for i, r in enumerate(data)):
        raise AtlasError('%s: не те строки, что в PassiveSkills — файл от другой версии игры?' % path)
    out = []
    for i, r in enumerate(data):
        v = r.get(LEVEL_COLUMN)
        if not (_int(v) and 0 <= v <= LEVEL_MAX):
            raise AtlasError('%s, строка %d (%s): в столбце %s %r — не уровень области (0…%d): схема сдвинулась?' % (
                path, i, r.get('Id'), LEVEL_COLUMN, v, LEVEL_MAX))
        out.append(v)
    return out


# --- описания свойств (.csd): строки текста на всех языках клиента ------------------------------------------------

def _text(raw):
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return raw.decode('utf-16')
    if raw[:3] == b'\xef\xbb\xbf':
        return raw[3:].decode('utf-8')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('utf-16-le')


def _variant(line, n):
    v = line.strip()
    a, b = v.find('"'), v.rfind('"')
    if not 0 <= a < b:
        return None
    toks = v[:a].split()
    conds = [t for t in toks if RE_COND.fullmatch(t)]
    flags = [t for t in toks if not RE_COND.fullmatch(t)]
    tail, handlers, j = v[b + 1:].split(), [], 0
    while j < len(tail):
        if j + 1 < len(tail) and tail[j + 1].isdigit():
            handlers.append((tail[j], int(tail[j + 1])))
            j += 2
        else:
            handlers.append((tail[j], None))
            j += 1
    return {'conds': (conds + ['#'] * n)[:n], 'flags': flags, 'text': v[a + 1:b], 'handlers': handlers}


def parse_descriptions(text):
    """Описания свойств игры (текст файла .csd) на всех языках: ([(коды, {язык: [вариант]})], {коды без строки}).
    Вариант — {conds — условия на числа по свойствам описания, flags — пометки, text — шаблон, handlers — [(обработчик,
    номер свойства с 1 или None)]}; язык — en и коды CSD_LANGS (прочие языки файла пропускаются). Вторая часть — свойства
    no_description: у них в этом файле строки нет."""
    blocks, hidden = [], set()
    lines = (text or '').splitlines()
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith('no_description'):
            hidden.update(s.split()[1:])
            i += 1
            continue
        if s != 'description' or i + 2 >= len(lines):
            i += 1
            continue
        head = lines[i + 1].split()
        if not head or not head[0].isdigit():
            i += 1
            continue
        n = int(head[0])
        ids, langs, lang = tuple(head[1:1 + n]), {}, 'en'
        i += 2
        while i < len(lines):
            s = lines[i].strip()
            if not s:
                i += 1
                continue
            if s.startswith('lang '):
                lang = CSD_LANGS.get(s[5:].strip().strip('"'))
                i += 1
                continue
            if not s.isdigit():
                break
            k = int(s)
            variants = [v for v in (_variant(x, n) for x in lines[i + 1:i + 1 + k]) if v]
            if lang:
                langs[lang] = variants
            i += 1 + k
        if 'en' in langs:
            blocks.append((ids, langs))
    return blocks, hidden


def find_descriptions(name, *folders):
    """Файл описаний name (.csd или .csd.gz) в первой из папок (сама папка или её dat/), где он есть; нет — None."""
    for folder in folders:
        if not folder:
            continue
        for sub in (Path(folder), Path(folder) / 'dat'):
            for fname in (name + '.gz', name):
                if (sub / fname).is_file():
                    return sub / fname
    return None


def read_descriptions(*folders):
    """{файл: (описания, коды без строки)} для всех нужных файлов описаний (OPTION_DESCS) из первой папки, где они есть.
    Нет atlas_stat_descriptions — AtlasError: без него текста узлов нет."""
    out = {}
    for name in OPTION_DESCS:
        path = find_descriptions(name, *folders)
        if path is None:
            if name == 'atlas_stat_descriptions.csd':
                raise AtlasError('нет описаний свойств %s (.gz) в %s' % (name, ', '.join(str(f) for f in folders if f)))
            continue
        raw = path.read_bytes()
        if path.suffix == '.gz':
            raw = gzip.decompress(raw)
        out[name] = parse_descriptions(_text(raw))
    return out


def lookup(descs, names, lang):
    """Описания для строк на языке lang: {код свойства: [(коды, варианты)]} — из файлов names по старшинству (свойство
    берётся из первого файла, где оно есть); у описания без этого языка — английские варианты (так пишет и клиент)."""
    out = {}
    for name in names:
        blocks = (descs.get(name) or ([], set()))[0]
        here = {}
        for ids, langs in blocks:
            variants = langs.get(lang) or langs['en']
            for sid in ids:
                here.setdefault(sid, []).append((ids, variants))
        for sid, b in here.items():
            out.setdefault(sid, b)
    return out


# обработчик описания -> (что делает с числом, сколько знаков после запятой показывать; None — как есть)
HANDLERS = {
    'negate': (lambda v: -v, None),
    'double': (lambda v: v * 2, None),
    'negate_and_double': (lambda v: -v * 2, None),
    'times_twenty': (lambda v: v * 20, None),
    'multiply_by_ten': (lambda v: v * 10, None),
    'plus_two_hundred': (lambda v: v + 200, None),
    'add_one': (lambda v: v + 1, None),
    'subtract_one': (lambda v: v - 1, None),
    'canonical_stat': (lambda v: v, None),
    'per_minute_to_per_second': (lambda v: v / 60, 1),
    'per_minute_to_per_second_0dp': (lambda v: v / 60, 0),
    'per_minute_to_per_second_1dp': (lambda v: v / 60, 1),
    'per_minute_to_per_second_2dp': (lambda v: v / 60, 2),
    'per_minute_to_per_second_2dp_if_required': (lambda v: v / 60, 2),
    'milliseconds_to_seconds': (lambda v: v / 1000, 2),
    'milliseconds_to_seconds_0dp': (lambda v: v / 1000, 0),
    'milliseconds_to_seconds_1dp': (lambda v: v / 1000, 1),
    'milliseconds_to_seconds_2dp': (lambda v: v / 1000, 2),
    'milliseconds_to_seconds_2dp_if_required': (lambda v: v / 1000, 2),
    'deciseconds_to_seconds': (lambda v: v / 10, 1),
    'divide_by_two_0dp': (lambda v: v / 2, 0),
    'divide_by_three': (lambda v: v / 3, 2),
    'divide_by_four': (lambda v: v / 4, 2),
    'divide_by_five': (lambda v: v / 5, 2),
    'divide_by_ten_0dp': (lambda v: v / 10, 0),
    'divide_by_ten_1dp': (lambda v: v / 10, 1),
    'divide_by_ten_1dp_if_required': (lambda v: v / 10, 1),
    'divide_by_fifteen_0dp': (lambda v: v / 15, 0),
    'divide_by_fifty': (lambda v: v / 50, 2),
    'divide_by_one_hundred': (lambda v: v / 100, 2),
    'divide_by_one_hundred_0dp': (lambda v: v / 100, 0),
    'divide_by_one_hundred_1dp': (lambda v: v / 100, 1),
    'divide_by_one_hundred_2dp': (lambda v: v / 100, 2),
    'divide_by_one_hundred_2dp_if_required': (lambda v: v / 100, 2),
    'divide_by_one_hundred_and_negate': (lambda v: -v / 100, 2),
}


def _cond_ok(tok, v):
    neg = tok.startswith('!')
    t = tok[1:] if neg else tok
    if t == '#':
        ok = True
    elif '|' in t:
        lo, hi = t.split('|', 1)
        ok = (lo == '#' or v >= int(lo)) and (hi == '#' or v <= int(hi))
    else:
        ok = v == int(t)
    return not ok if neg else ok


def _number(v, places):
    if isinstance(v, float):
        if places is not None:
            v = round(v, places)
        if v == int(v):
            return str(int(v))
        return ('%.*f' % (places if places is not None else 2, v)).rstrip('0').rstrip('.')
    return str(v)


def describe(block, values):
    """Строка описания block = (коды, варианты) с числами values (по кодам описания) — как её пишет игра (разметка [..|..]
    остаётся, как у repoe-fork). Ни один вариант не подходит — ''; у подходящего варианта обработчик числа незнакомый —
    None. Та же логика, что catalog/dat_items.describe, с обработчиками описаний атласа."""
    ids, variants = block
    for var in variants:
        if var['flags'] or not all(_cond_ok(c, v) for c, v in zip(var['conds'], values)):
            continue
        vals, places = list(values), [None] * len(values)
        for name, idx in var['handlers']:
            if idx is None:
                continue                                   # пометка строки (canonical_line …): число не меняет
            if name not in HANDLERS or not 1 <= idx <= len(vals):
                return None
            fn, dp = HANDLERS[name]
            vals[idx - 1] = fn(vals[idx - 1])
            if dp is not None:
                places[idx - 1] = dp
        seq = iter(range(len(vals)))

        def put(m):
            k = int(m.group(1)) if m.group(1) else next(seq, 0)
            if not 0 <= k < len(vals):
                return m.group(0)
            spec, v = m.group(2) or '', vals[k]
            text = _number(abs(v) if spec.startswith('+') and v < 0 else v, places[k])
            if spec.startswith('+'):
                text = ('+' if v >= 0 else '-') + text
            return text
        return RE_PLACE.sub(put, var['text']).replace('\\n', '\n')
    return ''


def render(ids, values, desc, hidden=()):
    """Строки текста свойств ids с числами values, как их пишет игра: [строка] (строка описания может быть в две строки —
    с «\\n» внутри, как у repoe-fork). Свойство с числом 0 и свойство из hidden (no_description) строки не дают; описание
    берётся то, где есть свойство и все свойства которого есть среди остальных (из таких — самое полное). Незнакомый
    обработчик числа — None."""
    val = {}
    for sid, v in zip(ids, values):
        if v and sid not in hidden:
            val.setdefault(sid, v)
    out, done = [], set()
    for sid in ids:
        if sid in done or sid not in val:
            continue
        blocks = desc.get(sid) or []
        if not blocks:
            done.add(sid)
            continue
        fit = [b for b in blocks if set(b[0]) <= set(val)] or blocks
        block = max(fit, key=lambda b: len(b[0]))
        line = describe(block, [val.get(x, 0) for x in block[0]])
        if line is None:
            return None
        done.update(block[0])
        if line:
            out.append(line)
    return out


def plain(line):
    """Строка без разметки ссылок: [Ключ|слово] — словом, [Слово] — словом."""
    return RE_MARK1.sub(r'\1', RE_MARK.sub(r'\2', str(line or '')))


def ui_line(text, *args):
    """Строка интерфейса игры с числами: «{{» и «}}» — скобки разметки, теги <…> снимаются, {0} — число.
    «Applies to <rgb(…)>{{Level {0}+}} Areas», 75 -> «Applies to Level 75+ Areas»."""
    t = RE_BRACE.sub(lambda m: '' if m.group(0) in ('{{', '}}') else m.group(0), str(text or ''))
    t = re.sub(r'<[^<>]*>', '', t)
    t = RE_PLACE.sub(lambda m: str(args[int(m.group(1) or 0)]) if int(m.group(1) or 0) < len(args) else m.group(0), t)
    return ' '.join(plain(t).split())


# --- сборка -------------------------------------------------------------------------------------------------------

def _ref(rows, i, table, row, col):
    if i is None:
        return None
    if not (_int(i) and 0 <= i < len(rows)):
        raise AtlasError('PassiveSkills, строка %s (%s), столбец %s: ссылка %r вне таблицы %s — столбцы прочитаны со '
                         'сдвигом (схема dat-schema отстала от патча)' % (row.get('_index'), row.get('Id'), col, i, table))
    return rows[i]


def node_stats(row, t):
    """Свойства строки PassiveSkills: ([код], [число]) по порядку."""
    ids = [_ref(t['Stats'], s, 'Stats', row, 'Stats')['Id'] for s in row.get('Stats') or []]
    if len(ids) > STAT_SLOTS:
        raise AtlasError('PassiveSkills %s: свойств %d, чисел только %d' % (row.get('Id'), len(ids), STAT_SLOTS))
    vals = [row.get('Stat%dValue' % (k + 1)) for k in range(len(ids))]
    if not all(_int(v) for v in vals):
        raise AtlasError('PassiveSkills %s: числа свойств не целые: %r' % (row.get('Id'), vals))
    return ids, vals


def graph_rows(graph, t):
    """{номер узла графа: строка PassiveSkills}. Узла нет в таблице или у номера несколько строк — AtlasError."""
    by = collections.defaultdict(list)
    for r in t['PassiveSkills']:
        by[r.get('PassiveSkillGraphId')].append(r)
    out, lost = {}, []
    for nid in graph['nodes']:
        rows = by.get(nid) or []
        if len(rows) != 1:
            lost.append('%d (%s)' % (nid, 'строк нет' if not rows else 'строк %d' % len(rows)))
        else:
            out[nid] = rows[0]
    if lost:
        raise AtlasError('узлы графа без своей строки PassiveSkills: %s' % ', '.join(lost[:10]))
    return out


def variants_of(row, t):
    """Варианты выбора узла: строки PassiveSkills по порядку строк PassiveSkillVariants с Type = VariantType узла."""
    vt = row.get('VariantType')
    if vt is None:
        return []
    out = []
    for v in t['PassiveSkillVariants']:
        if v.get('Type') == vt:
            out.append(_ref(t['PassiveSkills'], v.get('Variant'), 'PassiveSkills', v, 'Variant'))
    return out


def _art(t):
    ui = next((r for r in t.get('PassiveSkillTreeUIArt') or () if r.get('Id') == 'Atlas'), None)
    frames = t.get('PassiveSkillTreeNodeFrameArt')
    if ui is None or frames is None:
        return None

    def frame(i):
        f = frames[i] if _int(i) and 0 <= i < len(frames) else None
        return {'allocatable': f['CanAllocate'], 'allocated': f['Active'], 'unallocated': f['Normal']} if f else None
    art = {'id': 'Atlas', 'glow': ui['Glow'],
           'group_bg_small_normal': ui['GroupBackgroundSmall'], 'group_bg_medium_normal': ui['GroupBackgroundMedium'],
           'group_bg_large_normal': ui['GroupBackgroundLarge'], 'group_bg_small_blank': ui['GroupBackgroundSmallBlank'],
           'group_bg_medium_blank': ui['GroupBackgroundMediumBlank'], 'group_bg_large_blank': ui['GroupBackgroundLargeBlank'],
           'passive_frame': frame(ui['PassiveFrame']), 'notable_frame': frame(ui['NotableFrame']),
           'keystone_frame': frame(ui['KeystoneFrame']), 'ascendancystart_frame': frame(ui['AscendancyStart'])}
    return dict(sorted((k, v) for k, v in art.items() if v is not None))


def atlas_from_tables(graph, t, descs, radii=ORBIT_RADII):
    """Atlas.min.json (вид выгрузки repoe-fork) из графа и таблиц игры. descs — read_descriptions."""
    rows = graph_rows(graph, t)
    desc_en = lookup(descs, NODE_DESCS, 'en')
    subtrees = t['AtlasPassiveSkillSubTrees']
    passives, odd = {}, []
    for g in graph['groups']:
        for nid in g['nodes']:
            r = rows[nid]
            ids, vals = node_stats(r, t)
            text = render(ids, vals, desc_en)
            if text is None:
                raise AtlasError('у узла %s свойство с незнакомым обработчиком числа в описании' % r['Id'])
            rec = {'atlas_group': r.get('AtlasNodeGroup') or '', 'flavour_text': r.get('FlavourText') or '', 'hash': nid,
                   'icon': r.get('Icon_DDSFile') or '', 'id': r['Id'],
                   'is_ascendancy_starting_node': bool(r.get('IsAscendancyStartingNode')),
                   'is_atlas_root': bool(r.get('IsRootOfAtlasTree')), 'is_free': bool(r.get('IsFree')),
                   'is_icon_only': bool(r.get('IsJustIcon')), 'is_jewel_socket': bool(r.get('IsJewelSocket')),
                   'is_keystone': bool(r.get('IsKeystone')), 'is_multiple_choice': bool(r.get('IsMultipleChoice')),
                   'is_multiple_choice_option': bool(r.get('IsMultipleChoiceOption')), 'is_notable': bool(r.get('IsNotable')),
                   'name': r.get('Name') or '', 'reminder_text': [], 'skill_points': r.get('SkillPointsGranted') or 0,
                   'stat_text': text, 'stats': dict(zip(ids, vals)), 'weapon_set_points': r.get('WeaponPointsGranted') or 0}
            sub = _ref(subtrees, r.get('AtlasSubTree'), 'AtlasPassiveSkillSubTrees', r, 'AtlasSubTree')
            if sub is not None:
                rec['atlas_subtree'] = {'background': sub['UI_Background'],
                                        'counter': {'x': sub['CounterX'], 'y': sub['CounterY']}, 'id': sub['Id'],
                                        'illustration': {'x': sub['IllustrationX'], 'y': sub['IllustrationY']},
                                        'image': sub['UI_Image']}
            if ids and not text and not r.get('IsRootOfAtlasTree'):
                odd.append(r['Id'])
            passives[str(nid)] = dict(sorted(rec.items()))
    groups = [{'flag': g['flag'], 'passives': [
        {'connections': [c for c, _ in graph['nodes'][nid]['conns']], 'hash': nid,
         'position_clockwise': graph['nodes'][nid]['pos'], 'radius': graph['nodes'][nid]['orbit'],
         'splines': [o for _, o in graph['nodes'][nid]['conns']]} for nid in g['nodes']], 'x': g['x'], 'y': g['y']}
        for g in graph['groups']]
    out = {'groups': groups, 'orbit_radii': list(radii), 'passives': passives, 'roots': list(graph['roots']),
           'skills_per_orbit': list(graph['orbits']), 'title': TITLE}
    art = _art(t)
    if art:
        out['art'] = art
    return dict(sorted(out.items())), odd


def check_atlas(atlas):
    """Что у дерева атласа есть всегда: корни — узлы дерева с признаком корня; у каждого узла одна группа; связи — к
    узлам дерева, орбит столько же, сколько связей, орбита связи — номер орбиты (со знаком), 0 или NO_ORBIT; каждый узел
    достижим от корня, и деревья не пересекаются; у каждого узла, кроме корней, есть название. -> [замечание]."""
    out = []
    passives = atlas.get('passives') or {}
    radii = atlas.get('orbit_radii') or []
    seen = collections.Counter(p['hash'] for g in atlas.get('groups') or [] for p in g['passives'])
    for h, n in seen.items():
        if str(h) not in passives:
            out.append('узел %s стоит в группе, а записи о нём нет' % h)
        if n > 1:
            out.append('узел %s стоит в %d группах' % (h, n))
    for key, p in passives.items():
        if p['hash'] not in seen:
            out.append('узел %s (%s) не стоит ни в одной группе' % (key, p.get('id')))
    for root in atlas.get('roots') or []:
        if not (passives.get(str(root)) or {}).get('is_atlas_root'):
            out.append('корень %s — не корень атласа в таблице' % root)
    graph = {'roots': atlas.get('roots') or [], 'nodes': {}}
    for g in atlas.get('groups') or []:
        for p in g['passives']:
            if len(p['connections']) != len(p['splines']):
                out.append('у узла %s связей %d, орбит связей %d' % (p['hash'], len(p['connections']), len(p['splines'])))
            for c, s in zip(p['connections'], p['splines']):
                if str(c) not in passives:
                    out.append('связь %s -> %s: такого узла нет' % (p['hash'], c))
                if s != NO_ORBIT and abs(s) >= len(radii):
                    out.append('связь %s -> %s: орбита %s, а орбит %d' % (p['hash'], c, s, len(radii)))
            graph['nodes'][p['hash']] = {'conns': [(c, s) for c, s in zip(p['connections'], p['splines'])]}
    tree = trees_of(graph)
    lost = [passives[str(h)]['id'] for h in graph['nodes'] if h not in tree]
    if lost:
        out.append('узлы, до которых не дойти ни от одного корня: %s' % ', '.join(sorted(lost)[:10]))
    for k, root in enumerate(graph['roots']):
        if root in tree and tree[root] != k:
            out.append('корень %s достижим от корня %s — деревья соединены связью' % (
                (passives.get(str(root)) or {}).get('id', root), graph['roots'][tree[root]]))
    nameless = [p['id'] for p in passives.values() if not p.get('is_atlas_root') and not p.get('name')]
    if nameless:
        out.append('узлы без названия: %s' % ', '.join(sorted(nameless)[:10]))
    return out


def _level(row, ref_info, main):
    """Уровень области узла по прежнему atlas-ru.json: строки «Действует …» его условий (по правилу planner/atlasgeo.py
    node_when) или None — данных нет."""
    if not ref_info:
        return None
    if ref_info.get('count', 1) <= 1:
        when = ref_info.get('when') or []
    else:
        listed = ref_info.get('ids') or {}
        if row['Id'] in listed:
            when = listed[row['Id']]
        elif not main and listed and not any(listed.values()):
            when = []
        else:
            return None
    return [w for w in when if w.startswith(LEVEL_WORD)]


def names_from_tables(graph, t, langs, descs, ref=None, ref_names=None, lang='ru', levels=None):
    """atlas-ru.json (вид catalog/extra/atlas-ru.json) из графа и таблиц игры на языке lang: ({names, nodes, trees},
    {level_known: [id], level_unknown: [id], level_changed: {id: (было, стало)}, requirement: {id: строка}, …}).
    levels — уровень области по номерам строк PassiveSkills (read_levels); None — файла нет: тогда уровень берётся из
    ref (прежний atlas-ru.json) у прежних узлов. ref — прежний atlas-ru.json (словарь): из него trees (и уровень без
    levels); ref_names — {id: английское название} узлов дерева, под которое собран ref (REF_TREE): его карточка
    относится только к узлу с тем же id и тем же названием."""
    ref = ref or {}
    ref_names = ref_names or {}
    level_at = next((r['_index'] for r in t['ClientStrings'] if r.get('Id') == LEVEL_ROW), None)
    rows = graph_rows(graph, t)
    tree = trees_of(graph)
    desc_en = lookup(descs, NODE_DESCS, 'en')
    desc = lookup(descs, NODE_DESCS, lang)
    desc_opt = lookup(descs, OPTION_DESCS, lang)
    hidden = (descs.get(OPTION_DESCS[0]) or ([], set()))[1]
    names_xx = langs['PassiveSkills'].get(lang) or []
    ui_xx = langs['ClientStrings'].get(lang) or []
    ref_nodes = ref.get('nodes') or {}
    names, cards, by_name = {}, {}, collections.defaultdict(list)
    for nid in sorted(graph['nodes'], key=lambda n: (rows[n].get('Name') or '', rows[n]['Id'])):
        r = rows[nid]
        if r.get('Name'):
            by_name[r['Name']].append(nid)
    facts = {'level_known': [], 'level_unknown': [], 'level_changed': {}, 'levels': {}, 'requirement': {}, 'options': {},
             'english_tail': []}
    level_text = None
    if levels is not None and any(levels[rows[nid]['_index']] for nid in graph['nodes']):
        if level_at is None:
            raise AtlasError('у узлов есть уровень области, а строки %s в ClientStrings нет — его не написать' % LEVEL_ROW)
        level_text = (ui_xx[level_at] if level_at < len(ui_xx) else '') or t['ClientStrings'][level_at]['Text']

    def items_of(row, desc_lang, hide=()):
        ids, vals = node_stats(row, t)
        got = render(ids, vals, desc_lang, hide)
        if got is None:
            raise AtlasError('у узла %s свойство с незнакомым обработчиком числа в описании (%s)' % (row['Id'], lang))
        return [[' '.join(plain(x).split()) for x in item.split('\n') if plain(x).strip()] for item in got]

    for name, nids in sorted(by_name.items()):
        first = rows[nids[0]]
        local = names_xx[first['_index']] if first['_index'] < len(names_xx) else ''
        if local and local != name:
            names[name] = local
        # строки узла — как английский текст у planner/atlasgeo.py: строка описания в две строки — две строки
        text = [x for item in items_of(first, desc) for x in item]
        opts = []
        for v in variants_of(first, t):
            # вариант — одна строка: строка описания в две строки — через пробел, разные описания — через « · »
            got = [' '.join(item) for item in items_of(v, desc_opt, hidden) if item]
            if got:
                opts.append(OPTION_SEP.join(got))
        # planner/atlasgeo.py отделяет варианты от строк узла по числу АНГЛИЙСКИХ строк: строк узла по-русски должно быть
        # ровно столько же. Больше — лишние сливаются с последней; меньше — первый вариант стал бы строкой узла, а номера
        # вариантов в планах сдвинулись бы: отказ.
        en = [x for item in items_of(first, desc_en) for x in item]
        if opts:
            if len(text) > len(en) >= 1:
                text = text[:len(en) - 1] + [' '.join(text[len(en) - 1:])]
            if len(text) != len(en):
                raise AtlasError('узел с выбором %s: строк узла по-английски %d, на языке %s %d — варианты не отделить' % (
                    first['Id'], len(en), lang, len(text)))
            for nid in nids:
                facts['options'][rows[nid]['Id']] = len(opts)
        elif len(text) < len(en) and not (len(en) - len(text) == 1 and not re.search(r'\d', en[-1])):
            # planner/atlasgeo.client_text допишет недостающие строки по-английски (так уже было с карточками poe2db)
            facts['english_tail'].append(first['Id'])
        whens = {}
        for nid in nids:
            r = rows[nid]
            info = ref_nodes.get(name) if ref_names.get(r['Id']) == name else None
            old = _level(r, info, tree.get(nid) == 0) if info else None
            if levels is not None:
                # уровень — из таблицы игры (0 — уровня нет); прежняя карточка — только для сверки
                n = levels[r['_index']]
                level = [ui_line(level_text, n)] if n else []
                facts['level_known'].append(r['Id'])
                if n:
                    facts['levels'][r['Id']] = n
                if old is not None and old != level:
                    facts['level_changed'][r['Id']] = (old, level)
            elif old is None:
                facts['level_unknown'].append(r['Id'])
                level = []
            else:
                facts['level_known'].append(r['Id'])
                level = old
            req = _ref(t['ClientStrings'], r.get('Requirement'), 'ClientStrings', r, 'Requirement')
            need = []
            if req is not None:
                local_req = ui_xx[req['_index']] if req['_index'] < len(ui_xx) else ''
                need = [ui_line(local_req or req['Text'])]
                facts['requirement'][r['Id']] = need[0]
            whens[r['Id']] = level + need
        card = {'when': whens[first['Id']], 'text': text + opts, 'count': len(nids)}
        if len(nids) > 1:
            card['ids'] = whens
        cards[name] = card
    trees = dict(ref.get('trees') or {})
    return {'source': 'таблицы игры (catalog/dat_atlas.py)', 'fetched': time.strftime('%Y-%m-%d %H:%M'), 'trees': trees,
            'names': dict(sorted(names.items())), 'nodes': cards}, facts


def check_names(names, atlas, options=None):
    """Карточки названий против дерева: у каждого названия узла дерева есть карточка; число узлов названия сходится; у узла
    с выбором (в атласе это ключевые узлы) вариантов — столько, сколько в таблице игры (options: {id: число}), и не меньше
    двух: planner/atlasgeo.py отделяет их от строк узла по числу строк английского текста. -> [замечание]."""
    out = []
    counts = collections.Counter(p['name'] for p in atlas['passives'].values() if p.get('name'))
    cards = names.get('nodes') or {}
    for name, n in counts.items():
        card = cards.get(name)
        if card is None:
            out.append('нет карточки названия «%s»' % name)
        elif card.get('count') != n:
            out.append('«%s»: в карточке узлов %s, в дереве %d' % (name, card.get('count'), n))
    for p in atlas['passives'].values():
        card = cards.get(p.get('name')) or {}
        en = [x for s in p.get('stat_text') or [] for x in s.split('\n') if x.strip()]
        if p.get('is_keystone') and card:
            got = len(card['text']) - len(en)
            want = (options or {}).get(p['id'])
            if got < 2 or (options is not None and got != want):
                out.append('узел с выбором %s: вариантов в карточке %d, в таблице игры %s' % (p['id'], got, want))
    return out


def dumps(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def write(out, atlas, names):
    """Atlas.min.json и atlas-ru.json в папку out. -> {файл: (байт, SHA-256)}."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    done = {}
    for name, data in (('Atlas.min.json', atlas), ('atlas-ru.json', names)):
        body = dumps(data) if name == 'Atlas.min.json' else (
            json.dumps(data, ensure_ascii=False, indent=1) + '\n').encode('utf-8')
        (out / name).write_bytes(body)
        done[name] = (len(body), hashlib.sha256(body).hexdigest())
    return done


def ref_tree_names(path):
    """{id: английское название} узлов дерева (Atlas.min.json), под которое собран прежний atlas-ru.json; нет файла — {}."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return {}
    return {p['id']: p.get('name') or '' for p in (data.get('passives') or {}).values() if isinstance(p, dict) and p.get('id')}


def build_all(tables, lang=None, ref=NAMES_REF, ref_tree=REF_TREE):
    """Всё из папок: tables — выгрузка таблиц игры с графом (psg/), lang — папка источников каталога с dat/ на языках и
    описаниями (по умолчанию — tables); ref — прежний atlas-ru.json, ref_tree — дерево, под которое он собран.
    -> (atlas, names, facts). Ошибка — AtlasError."""
    path = Path(tables) / GRAPH
    if not path.is_file():
        raise AtlasError('нет графа дерева атласа %s' % path)
    graph = read_psg(path)
    t = read_tables(tables)
    langs = read_langs(lang or tables, t)
    descs = read_descriptions(lang, tables)
    atlas, odd = atlas_from_tables(graph, t, descs)
    found = check_atlas(atlas)
    if found:
        raise AtlasError('дерево атласа из %s прочитано не так:\n  %s' % (tables, '\n  '.join(found)))
    ref_data = json.loads(Path(ref).read_text(encoding='utf-8')) if ref and Path(ref).is_file() else (
        ref if isinstance(ref, dict) else {})
    levels = read_levels(tables, t)
    names, facts = names_from_tables(graph, t, langs, descs, ref_data, ref_tree_names(ref_tree) if ref_tree else {},
                                     levels=levels)
    facts['level_file'] = levels is not None
    found = check_names(names, atlas, facts['options'])
    if found:
        raise AtlasError('карточки узлов из %s собраны не так:\n  %s' % (tables, '\n  '.join(found)))
    facts['no_text'] = odd
    return atlas, names, facts


def sources_from_dat(tables, out, lang=None, ref=NAMES_REF, ref_tree=REF_TREE):
    """Для catalog/refresh.py: дерево атласа из таблиц игры в папке tables (с графом psg/) -> Atlas.min.json и atlas-ru.json
    в папку out. lang — где таблицы на языках и описания (dat/); по умолчанию — out (у раннего каталога там dat/ патча).
    -> {nodes, trees, files: {файл: (байт, SHA-256)}, level_unknown: [id]}. Ошибка — AtlasError, ничего не записано."""
    atlas, names, facts = build_all(tables, lang or out, ref, ref_tree)
    return {'nodes': len(atlas['passives']), 'trees': len(atlas['roots']), 'files': write(out, atlas, names),
            'level_unknown': facts['level_unknown']}


# --- проверка разбора и формул на дереве героя (GGG выкладывает его с координатами) -------------------------------

def _unit(v):
    """Половина последнего знака числа GGG: координаты в data.json записаны 6 значащими цифрами."""
    return 10 ** (math.floor(math.log10(abs(v))) - 5) / 2 if v else 5e-7


def hero_check(graph, ggg, radii=ORBIT_RADII, slack=0.01):
    """Разбор .psg и формулы planner/atlasgeo.py на дереве героя против готовых координат GGG (data.json). Сверяются:
    группы и места узлов (группа GGG = группа графа + 1, орбита, место), координаты узлов и центры дуг (допуск —
    половина последнего знака числа GGG и slack на счёт GGG в 32-битных числах), орбита дуги у GGG = |орбита графа| − 1.
    -> {nodes, node_bad, arcs, arc_bad, straight, straight_listed, only_graph, only_ggg, link_bad, worst_node, worst_arc}."""
    import atlasgeo
    nodes = {int(k): n for k, n in (ggg.get('nodes') or {}).items() if k != 'root'}
    groups = ggg.get('groups') or {}
    res = {'nodes': 0, 'node_bad': [], 'arcs': 0, 'arc_bad': [], 'straight': 0, 'straight_listed': 0, 'link_bad': [],
           'only_graph': sorted(set(graph['nodes']) - set(nodes)), 'only_ggg': sorted(set(nodes) - set(graph['nodes'])),
           'worst_node': 0.0, 'worst_arc': 0.0, 'group_bad': []}
    for gid, g in groups.items():
        k = int(gid) - 1
        if not 0 <= k < len(graph['groups']):
            res['group_bad'].append(gid)
            continue
        pg = graph['groups'][k]
        if abs(pg['x'] - g['x']) > _unit(g['x']) + slack or abs(pg['y'] - g['y']) > _unit(g['y']) + slack:
            res['group_bad'].append(gid)
    for nid, n in sorted(nodes.items()):
        p = graph['nodes'].get(nid)
        if p is None:
            continue
        res['nodes'] += 1
        if (p['group'], p['orbit'], p['pos']) != (n['group'] - 1, n['orbit'], n['orbitIndex']):
            res['node_bad'].append((nid, 'место', (p['group'] + 1, p['orbit'], p['pos']), (n['group'], n['orbit'],
                                                                                             n['orbitIndex'])))
            continue
        x, y = node_xy(graph, nid, radii)
        off = max(abs(x - n['x']), abs(y - n['y']))
        res['worst_node'] = max(res['worst_node'], off)
        if abs(x - n['x']) > _unit(n['x']) + slack or abs(y - n['y']) > _unit(n['y']) + slack:
            res['node_bad'].append((nid, 'координаты', (round(x, 3), round(y, 3)), (n['x'], n['y'])))
    for nid, n in sorted(nodes.items()):
        p = graph['nodes'].get(nid)
        if p is None:
            continue
        mine = dict(p['conns'])
        listed = {int(c['to']): c for c in n.get('connections') or []}
        for to, orbit in p['conns']:
            if to not in nodes:
                continue
            c = listed.get(to)
            if orbit == 0:
                res['straight'] += 1
                if c is not None:
                    res['link_bad'].append((nid, to, orbit, 'у GGG — дуга %s' % c.get('orbit')))
                elif str(to) not in (n.get('out') or []):
                    res['link_bad'].append((nid, to, orbit, 'у GGG связи нет'))
                continue
            if c is None:
                res['link_bad'].append((nid, to, orbit, 'у GGG связи нет'))
                continue
            if orbit == NO_ORBIT or 'orbitX' not in c:
                res['straight_listed'] += 1
                if orbit != NO_ORBIT or 'orbitX' in c or c.get('orbit') != 0:
                    res['link_bad'].append((nid, to, orbit, 'у GGG — %r' % c))
                continue
            res['arcs'] += 1
            if c.get('orbit') != abs(orbit) - 1:
                res['link_bad'].append((nid, to, orbit, 'у GGG орбита дуги %s' % c.get('orbit')))
            cx, cy = atlasgeo.arc_centre(node_xy(graph, nid, radii), node_xy(graph, to, radii), radii[abs(orbit)], orbit)
            off = max(abs(cx - c['orbitX']), abs(cy - c['orbitY']))
            res['worst_arc'] = max(res['worst_arc'], off)
            if abs(cx - c['orbitX']) > _unit(c['orbitX']) + slack or abs(cy - c['orbitY']) > _unit(c['orbitY']) + slack:
                a, b = node_xy(graph, nid, radii), node_xy(graph, to, radii)
                res['arc_bad'].append((nid, to, orbit, (round(cx, 3), round(cy, 3)), (c['orbitX'], c['orbitY']),
                                       round(math.dist(a, b), 3), 2 * radii[abs(orbit)]))
        for to in listed:
            if to not in mine and nid not in dict(graph['nodes'].get(to, {'conns': []})['conns']):
                res['link_bad'].append((nid, to, None, 'у GGG связь есть, в графе нет'))
    return res


def hero_pipeline(graph, t, ggg, radii=ORBIT_RADII):
    """Дерево героя через тот же путь, что атлас: граф -> запись вида repoe-fork -> planner/atlasgeo.build (координаты и
    центры дуг — целыми). Сверка с GGG: -> {nodes, node_bad: [(id, наше, GGG)], arcs, arc_bad, edges_ggg_only,
    edges_ours_only}. Допуск 0,5 (округление atlasgeo) + половина знака GGG + 0,2 на дуги-полуокружности."""
    import atlasgeo
    rows = {r['PassiveSkillGraphId']: r for r in t['PassiveSkills'] if r.get('PassiveSkillGraphId') in graph['nodes']}
    data = {'orbit_radii': list(radii), 'skills_per_orbit': list(graph['orbits']), 'roots': list(graph['roots']),
            'groups': [{'x': g['x'], 'y': g['y'], 'flag': g['flag'], 'passives': [
                {'hash': nid, 'radius': graph['nodes'][nid]['orbit'], 'position_clockwise': graph['nodes'][nid]['pos'],
                 'connections': [c for c, _ in graph['nodes'][nid]['conns']],
                 'splines': [o for _, o in graph['nodes'][nid]['conns']]} for nid in g['nodes']]} for g in graph['groups']],
            'passives': {str(nid): {'hash': nid, 'id': r['Id'], 'name': r.get('Name') or '',
                                    'is_keystone': bool(r.get('IsKeystone')), 'is_notable': bool(r.get('IsNotable')),
                                    'is_icon_only': bool(r.get('IsJustIcon'))} for nid, r in rows.items()}}
    geo = atlasgeo.build(data)
    by_id = {r['Id']: nid for nid, r in rows.items()}
    gn = {int(k): n for k, n in ggg['nodes'].items() if k != 'root'}
    res = {'nodes': 0, 'node_bad': [], 'arcs': 0, 'arc_bad': [], 'edges': len(geo['edges'])}
    for n in geo['nodes']:
        nid = by_id.get(n[0])
        g = gn.get(nid)
        if g is None:
            continue
        res['nodes'] += 1
        if abs(n[1] - g['x']) > 0.5 + _unit(g['x']) + 0.01 or abs(n[2] - g['y']) > 0.5 + _unit(g['y']) + 0.01:
            res['node_bad'].append((n[0], (n[1], n[2]), (g['x'], g['y'])))
    centre = {}
    for k, n in gn.items():
        for c in n.get('connections') or []:
            if 'orbitX' in c:
                centre[frozenset((k, int(c['to'])))] = (c['orbitX'], c['orbitY'])
    ids = [by_id.get(n[0]) for n in geo['nodes']]
    for e in geo['edges']:
        if len(e) < 4:
            continue
        key = frozenset((ids[e[0]], ids[e[1]]))
        if key not in centre:
            continue
        res['arcs'] += 1
        cx, cy = centre[key]
        if abs(e[2] - cx) > 0.7 + _unit(cx) or abs(e[3] - cy) > 0.7 + _unit(cy):
            res['arc_bad'].append((geo['nodes'][e[0]][0], geo['nodes'][e[1]][0], (e[2], e[3]), (cx, cy)))
    return res


def compare(atlas, old_geo):
    """Узлы нового дерева против прежнего planner/static/atlas.json: {kept, new, gone, gone_by_tree, kept_by_tree}."""
    old = {n[0]: n for n in old_geo.get('nodes') or []}
    trees = [t.get('key') for t in old_geo.get('trees') or []]
    ids = {p['id'] for p in atlas['passives'].values() if not p.get('is_icon_only')}
    tree_of = lambda n: trees[n[5]] if len(n) > 5 and n[5] < len(trees) else '?'  # noqa: E731
    return {'kept': sorted(ids & set(old)), 'new': sorted(ids - set(old)), 'gone': sorted(set(old) - ids),
            'kept_by_tree': dict(collections.Counter(tree_of(old[i]) for i in ids & set(old))),
            'gone_by_tree': dict(collections.Counter(tree_of(old[i]) for i in set(old) - ids))}


def default_lang():
    """Папка источников каталога, названная в catalog/sources/current.txt, или None."""
    root = HERE / 'sources'
    try:
        name = (root / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return None
    return root / name if name and (root / name).is_dir() else None


def main(argv=None):
    ap = argparse.ArgumentParser(description='Дерево атласа из графа и таблиц игры -> Atlas.min.json (как repoe-fork) и '
                                             'atlas-ru.json (как catalog/extra/atlas-ru.json)')
    ap.add_argument('--tables', required=True, help='папка выгрузки таблиц игры с графами деревьев (psg/)')
    ap.add_argument('--out', required=True, help='куда записать Atlas.min.json и atlas-ru.json')
    ap.add_argument('--lang', help='папка источников каталога этой версии (dat/ на языках, описания свойств)')
    ap.add_argument('--names-ref', default=str(NAMES_REF), help='прежний atlas-ru.json (названия деревьев, уровни узлов)')
    ap.add_argument('--ref-tree', default=str(REF_TREE), help='Atlas.min.json, под который собран прежний atlas-ru.json')
    ap.add_argument('--hero', help='data.json GGG дерева героя: проверить на нём разбор графа и формулы')
    ap.add_argument('--compare', help='прежний planner/static/atlas.json: сколько узлов осталось, новых, ушедших')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    lang = Path(args.lang) if args.lang else default_lang()
    try:
        atlas, names, facts = build_all(args.tables, lang, args.names_ref, args.ref_tree)
    except AtlasError as e:
        print('ОТКАЗ: %s' % e)
        return REFUSED
    graph = read_psg(Path(args.tables) / GRAPH)
    tree = trees_of(graph)
    kinds = collections.Counter(
        'корень' if p['is_atlas_root'] else 'с выбором' if p['is_keystone'] else 'значимый' if p['is_notable'] else 'малый'
        for p in atlas['passives'].values())
    print('граф %s: корней %d, групп %d, узлов %d, связей %d' % (
        GRAPH.as_posix(), len(graph['roots']), len(graph['groups']), len(graph['nodes']),
        sum(len(n['conns']) for n in graph['nodes'].values())))
    print('узлов: %d (%s); по деревьям: %s' % (len(atlas['passives']), ', '.join('%s %d' % kv for kv in kinds.most_common()),
                                              ', '.join('%s %d' % (atlas['passives'][str(r)]['id'], sum(
                                                  1 for v in tree.values() if v == k)) for k, r in enumerate(graph['roots']))))
    if facts['level_file']:
        by = collections.Counter(facts['levels'].values())
        print('уровень области: из таблицы (%s, столбец %s) — %s; без уровня %d; не как в прежнем atlas-ru.json: %s' % (
            UNNAMED, LEVEL_COLUMN, ', '.join('%d+ у %d' % kv for kv in sorted(by.items())) or 'ни у одного',
            len(facts['level_known']) - len(facts['levels']), ', '.join(sorted(facts['level_changed'])) or 'нет'))
    else:
        print('уровень области: файла %s нет — у %d узлов из прежнего atlas-ru.json, у %d неизвестен' % (
            UNNAMED, len(facts['level_known']), len(facts['level_unknown'])))
    print('условие «Требует»: у %d узлов' % len(facts['requirement']))
    print('узлов с выбором: %d, вариантов %d' % (len(facts['options']), sum(facts['options'].values())))
    if facts['no_text']:
        print('узлы со свойствами, но без строки текста (у свойств нет описания): %s' % ', '.join(facts['no_text']))
    if facts['english_tail']:
        print('узлы, у которых planner/atlasgeo.py допишет строки по-английски (по-русски у игры строк меньше): %s' % (
            ', '.join(facts['english_tail'])))
    for name, (size, sha) in write(args.out, atlas, names).items():
        print('%s: %d байт, SHA-256 %s' % (Path(args.out) / name, size, sha))
    if args.compare:
        c = compare(atlas, json.loads(Path(args.compare).read_text(encoding='utf-8')))
        print('против %s: осталось %d (%s), новых %d, ушло %d (%s)' % (
            args.compare, len(c['kept']), ', '.join('%s %d' % kv for kv in sorted(c['kept_by_tree'].items())),
            len(c['new']), len(c['gone']), ', '.join('%s %d' % kv for kv in sorted(c['gone_by_tree'].items()))))
    if args.hero:
        hero = read_psg(Path(args.tables) / HERO_GRAPH)
        ggg = json.loads(Path(args.hero).read_text(encoding='utf-8'))
        r = hero_check(hero, ggg)
        print('дерево героя (%s): узлов сверено %d, расхождений %d (наибольшее %.3f); дуг %d, расхождений %d (наибольшее '
              '%.3f); прямых %d + %d; связей не так %d; групп не так %d; только в графе %d, только у GGG %d' % (
                  args.hero, r['nodes'], len(r['node_bad']), r['worst_node'], r['arcs'], len(r['arc_bad']),
                  r['worst_arc'], r['straight'], r['straight_listed'], len(r['link_bad']), len(r['group_bad']),
                  len(r['only_graph']), len(r['only_ggg'])))
        for b in r['node_bad'][:20] + r['arc_bad'][:20] + r['link_bad'][:20]:
            print('  ', b)
        p = hero_pipeline(hero, read_tables(args.tables, art=False), ggg)
        print('то же через planner/atlasgeo.build: узлов %d, не так %d; дуг %d, не так %d' % (
            p['nodes'], len(p['node_bad']), p['arcs'], len(p['arc_bad'])))
    return OK


if __name__ == '__main__':
    sys.exit(main())
