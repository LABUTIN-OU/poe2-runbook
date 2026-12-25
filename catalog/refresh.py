# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Данные новой версии игры одной командой — с проверками на выходе и понятным отказом.

Вышла новая версия игры (день выхода 1.0 и любой большой патч):

    python -I -X utf8 catalog/refresh.py --fetch --expect 1.0.0 --tree-fetch
        1. Спрашивает у выгрузки только version.txt: там всё ещё прежняя версия (или не та, что ждём, --expect) —
           стоп с кодом 4 «данные ещё не вышли»: повторить позже. Иначе качает исходные файлы каталога в
           catalog/sources/<версия>/ (catalog/build.py fetch: откуда, размер, SHA-256 — в SOURCE.txt).
        2. Проверяет формат каждого источника: те поля, которые читает сборщик каталога, и разумное число записей.
           Поле пропало или таблица стала другой — отказ с кодом 3: какой файл, какого поля нет.
        3. Таблиц игры на языках клиента (dat/, их кладёт catalog/dat_fetch.py) или выжимки poe2db (poe2db/) в новой
           папке нет — отказ с кодом 3 и двумя путями: выгрузить их (dat_fetch.py) или взять от прежней версии
           (--carry dat,poe2db — временно; что из-за этого будет по-английски, сказано в отчёте).
        4. Собирает каталог в ЧЕРНОВИК (по умолчанию work/gameday/stage/ — рабочая папка, в репозиторий не идёт), а не
           в catalog/data: python catalog/build.py.
           Сборка упала — отказ с кодом 3 и концом её вывода.
        5. Проверяет, что вышло: зон, баз, аффиксов, камней, уникальных, языков, текстов лога, названий — не меньше
           половины прежнего; нет — отказ с кодом 3 («часть почти пуста»).
        6. Дерево умений (--tree-fetch — файл GGG из poe2-skilltree-export; --tree ФАЙЛ — уже скачанный) и атлас (из
           новых источников) — тоже в черновик: planner/treegeo.py и planner/atlasgeo.py.
        7. Сравнивает черновик с тем, что стоит сейчас: зоны (по актам: новые, убранные, переименованные, другой
           уровень), боссы зон, базы, камни, уникальные, семейства аффиксов, узлы дерева и атласа, классы и
           восхождения, самоцветы (очернённые, свойства жидких эмоций, зачарования осквернения). В конце — замечания
           сборщика о ручных таблицах (правила «Крафта», правила самоцветов, таблица статов): что они называют, а в
           данных игры этого нет; чего не было в прежнем каталоге — с пометкой «НОВОЕ».
           Руками, на каждую версию игры: признак «падает обычным предметом» (catalog/extra/drops.json; в файлах игры
           его нет) — перечитать таблицу Cargo «items» вики (поля metadata_id, drop_enabled, is_drop_restricted;
           rarity_id="normal"), положить файл заново с новыми date и game и пересобрать каталог. И правила самоцветов
           (catalog/extra/jewels.json): строки жидких эмоций — перечитать poe2db (Liquid_Emotions, вкладка «Liquid Item»),
           пределы мест, качество и исходы сферы ваал — по руководствам, с новой датой в src. И правила флаконов и оберегов
           (catalog/extra/flasks.json): качество, предел ячеек оберегов, «два одинаковых оберега» — по poe2db и заметкам
           версии; узлы дерева с ячейками оберегов (slotNodes) — по таблице игры PassiveSkills (сборщик называет узел,
           которого в игре больше нет). Свои числа баз флаконов берутся сами — из таблиц Flasks, ComponentCharges,
           UtilityFlaskBuffs, BuffDefinitions (catalog/dat_items.py); нет их в папке таблиц — отчёт говорит «НОВОЕ».
           Базы уникальных, которых источники не назвали (строка сборки «УНИКАЛЬНЫЕ …»), — в catalog/extra/uniques.json, у
           каждой источник. Частота свойств, которую сменила GGG, а poe2db ещё не показывает, — строкой таблицы CHANGES в
           catalog/poe2db_digest.py и её командой --tune.
           Перед ними — строка о части «боссы» (удары боссов для блока программы): собрана ли и по расчёту какой
           версии; была в прежнем каталоге, а в новом нет — «НОВОЕ». Так же — части «урон» (время боя; умений,
           призывов со связью, монстров или боссов стало меньше, чем в прежнем каталоге, — «НОВОЕ») и опыт монстров
           (счётчик опыта: уровней, проценты от прежней игры; опыт падает с уровнем или таблица пропала — «НОВОЕ»).
           Отчёт — в консоль и в <черновик>/report.json (--report — другое место).

    python -I -X utf8 catalog/refresh.py --install [--stage ПАПКА]
        Ставит проверенный черновик: catalog/data/<версия> и current.txt, дерево и атлас в planner/static (тем же
        planner/treegeo.py / atlasgeo.py — уже по поставленному каталогу), файл GGG — в treedata/ggg (с SOURCE.txt),
        и в planner/appversion.py — GAME = версия игры, BUILD = 1, если версия игры сменилась. Прежняя версия каталога
        остаётся на диске (назад — current.txt). Программу перед этим закрыть: она читает каталог при запуске.

    python -I -X utf8 catalog/refresh.py --early 1.0.0.1 --tree-fetch
        Ранний каталог — до выгрузки repoe-fork: таблицы игры этой версии патча уже выгружены с сервера обновлений GGG
        (catalog/dat_fetch.py -> catalog/sources/1.0.0.1/dat). Папка источников 1.0.0.1-early: зоны (world_areas.json —
        из таблицы игры WorldAreas, catalog/dat_world.py), названия на языках, тексты лога — новой версии; базы, аффиксы,
        камни, уникальные, руны, атлас, выжимка poe2db — копия прежней полной версии (в отчёте — «РАННИЙ КАТАЛОГ»).
        Дальше — шаги 2–7 и --install, как обычно; версия каталога — 1.0.0.1-early. Полные данные потом — обычный --fetch:
        прежней для его защиты «номер новый, таблицы старые» считается полная версия, от которой взят ранний каталог.

Без сети (данные уже в catalog/sources): python -I -X utf8 catalog/refresh.py [--sources ПАПКА] — шаги 2–7.
Коды выхода: 0 — готово; 2 — неверный вызов; 3 — отказ (формат, сборка, пустые данные); 4 — новых данных ещё нет.
Для проверок: --root (папка проекта), --stage, --old-catalog, --old-static.
"""
import argparse
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent            # catalog/
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'planner'))
import build  # noqa: E402 — источники и их адреса — те же, что у сборщика каталога
import dat_atlas  # noqa: E402 — дерево атласа из графа и таблиц игры для раннего каталога
import dat_gems  # noqa: E402 — камни из таблиц игры для раннего каталога
import dat_items  # noqa: E402 — базы, классы, вставки и уникальные из таблиц игры для раннего каталога
import dat_mods  # noqa: E402 — аффиксы из таблиц игры для раннего каталога
import dat_world  # noqa: E402 — зоны из таблиц игры для раннего каталога
import gamedata  # noqa: E402
import statways  # noqa: E402 — направления свойств: «больше» или «меньше» лучше герою

TREE_URL = 'https://raw.githubusercontent.com/grindinggear/poe2-skilltree-export/main/data.json'
STAGE = Path('work') / 'gameday' / 'stage'      # черновик по умолчанию — внутри папки проекта, в рабочей папке
OK, USAGE, REFUSED, NOT_YET = 0, 2, 3, 4

# Что сборщик каталога читает из каждого источника (catalog/build.py): тип файла, сколько записей не меньше и какие поля
# должны быть хотя бы у половины записей. Поле пропало — значит, выгрузка поменяла формат, и сборщик собрал бы пустую
# или неверную часть молча.
SHAPES = {
    'world_areas.json': ('dict', 100, ('act', 'area_level', 'bosses', 'connections', 'has_waypoint', 'is_town', 'name',
                                       'parent_town')),
    'base_items.json': ('dict', 1000, ('domain', 'item_class', 'name', 'tags', 'drop_level',
                                       'requirements', 'properties', 'visual_identity', 'implicits')),
    'mods.json': ('dict', 1000, ('domain', 'generation_type', 'type', 'stats', 'spawn_weights', 'required_level', 'name')),
    'stat_descriptions.json': ('list', 1000, ('ids', 'English')),
    'skill_gems.json': ('dict', 200, ('base_item', 'gem_type', 'color', 'crafting_level', 'requirement_weights', 'tags')),
    'skills.json': ('dict', 500, ('per_level', 'static', 'stats')),
    'augments.json': ('dict', 50, ('categories', 'type_id')),
    'item_classes.json': ('dict', 30, ('name',)),
    'uniques.json': ('dict', 100, ('name', 'item_class', 'visual_identity')),
}
NDJSON = {'items.ndjson': (500, ('name', 'refName', 'namespace')), 'stats.ndjson': (500, ('ref', 'matchers'))}
ATLAS_KEYS = ('passives', 'groups', 'orbit_radii', 'roots')
# Таблицы игры (dat/): какого вида значения в столбцах. Программа выгрузки (pathofexile-dat) читает столбцы по схеме и
# ширину строки со схемой не сверяет: схема отстала от патча — столбцы читаются со сдвигом, без ошибки. Сдвиг видно по
# виду значений: где были строки, становятся числа или мусор.
DAT_TYPES = {'Id': str, 'Name': str, 'Text': str, 'ShortName': str, 'Message': str, 'Act': int, 'AreaLevel': int,
             'IsTown': bool, 'ItemClass': int, 'PassiveSkillGraphId': int, 'Quest': int, 'Order': int, 'NPCs': list,
             'FlagsPresent': list, 'FlagsMissing': list, 'HasWaypoint': bool, 'Connections': list,
             'Bosses_MonsterVarietiesKeys': list, 'Wordlist': int, 'Text2': str}
# и опорные значения: то, что в таблице есть всегда
DAT_ANCHORS = {
    'WorldAreas': ('Id', lambda v: 'G1_1' in v, 'нет зоны G1_1'),
    'BaseItemTypes': ('Id', lambda v: sum(1 for x in v if str(x).startswith('Metadata/')) * 10 >= len(v) * 9,
                      'id не вида Metadata/…'),
    'Characters': ('Id', lambda v: all(str(x).startswith('Metadata/Characters/') for x in v), 'id не вида Metadata/Characters/…'),
    'NPCs': ('Id', lambda v: sum(1 for x in v if str(x).startswith('Metadata/')) * 10 >= len(v) * 9, 'id не вида Metadata/…'),
    'ClientStrings': ('Id', lambda v: 'GameName' in v, 'нет строки GameName'),
}
TREE_KEYS = ('nodes', 'classes', 'groups')
# части каталога, которые сверяются по числу записей с прежним каталогом
PARTS = ('areas', 'bases', 'mods', 'gems', 'uniques', 'implicits', 'augments')
# что пропадёт, если взять таблицы прежней версии (--carry dat): новые вещи и зоны останутся без названий на языках
CARRY_COST = {
    'dat': 'таблицы игры на языках клиента — от прежней версии: у новых зон, баз, узлов и боссов не будет названий на '
           'языках клиента (на страницах — по-английски), реплик боссов новых актов нет (отмечать вручную); строки лога '
           'об уровне, награде и гибели — прежние (меняются редко)',
    'poe2db': 'веса свойств для помощника крафта — от прежней версии (новых свойств в них нет)',
}


class Refused(Exception):
    """Отказ: данные не те, что ждёт сборщик. code — код выхода."""

    def __init__(self, text, code=REFUSED):
        super().__init__(text)
        self.code = code


def say(text=''):
    print(text, flush=True)


# --- источники ----------------------------------------------------------------------------------------------------

def remote_version():
    """Версия данных игры в выгрузке (version.txt) — без загрузки остального."""
    return build.download(build.SOURCES['version.txt']).decode('utf-8').strip()


def stem(version):
    m = re.match(r'\s*(\d+)\.(\d+)\.(\d+)', version or '')
    if not m:
        return None
    major, minor, patch = (int(x) for x in m.groups())
    return '%d.%d.%d' % (0 if major == 4 else major, minor, patch)


def installed_version(data_root):
    try:
        return (Path(data_root) / 'current.txt').read_text(encoding='utf-8').strip() or None
    except OSError:
        return None


def check_ready(remote, installed, expect=None, same=False):
    """Новые данные вышли? Отказ с кодом 4, если в выгрузке прежняя версия или не та версия игры, которую ждём.
    same — для репетиции: та же версия, что стоит, — не отказ."""
    if not re.fullmatch(r'[0-9A-Za-z._-]{1,40}', remote or ''):
        raise Refused('выгрузка назвала странную версию: %r' % (remote or '')[:60])
    if expect and stem(remote) != stem(expect):
        raise Refused('в выгрузке данные версии %s, а ждём %s: выгрузку ещё не обновили — повторить позже'
                      % (remote, expect), NOT_YET)
    if installed and remote == installed and not same:
        raise Refused('в выгрузке та же версия, что уже стоит (%s): новых данных ещё нет — повторить позже' % remote,
                      NOT_YET)


def _records(data, kind):
    if kind == 'dict':
        return [r for r in data.values() if isinstance(r, dict)] if isinstance(data, dict) else None
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else None


def check_shape(name, data, kind, least, keys):
    """Замечания к одному источнику: [текст]. Пусто — формат тот, что ждёт сборщик."""
    recs = _records(data, kind)
    if recs is None:
        return ['%s: ждали %s, а там %s' % (name, 'словарь записей' if kind == 'dict' else 'список записей',
                                            type(data).__name__)]
    out = []
    if len(recs) < least:
        out.append('%s: записей %d — меньше %d' % (name, len(recs), least))
    for key in keys:
        have = sum(1 for r in recs if key in r)
        if recs and have * 2 < len(recs):
            out.append('%s: нет поля «%s» (оно есть у %d из %d записей)' % (name, key, have, len(recs)))
    return out


def check_ndjson(name, text, least, keys):
    rows = []
    for k, line in enumerate(text.splitlines()):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            return ['%s: строка %d — не JSON' % (name, k + 1)]
    return check_shape(name, rows, 'list', least, keys)


def check_dat(folder):
    """Таблицы игры (dat/): каждая — {table, rows, columns} с нужными столбцами (catalog/extra/dat-export.json)."""
    spec = json.loads((HERE / 'extra' / 'dat-export.json').read_text(encoding='utf-8'))
    out = []
    for t in spec['tables']:
        path = folder / 'dat' / ('%s.json.gz' % t['name'])
        if not path.is_file():
            # optionalTable — таблица, которой в выгрузках прежних версий нет (названия умений): её отсутствие — не замечание
            if not t.get('optionalTable'):
                out.append('dat/%s.json.gz: нет файла' % t['name'])
            continue
        try:
            doc = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
        except (OSError, ValueError, EOFError) as e:
            out.append('dat/%s.json.gz: не читается (%s)' % (t['name'], e))
            continue
        cols = doc.get('columns') if isinstance(doc, dict) else None
        if not isinstance(cols, dict) or not doc.get('rows'):
            out.append('dat/%s.json.gz: нет строк или столбцов' % t['name'])
            continue
        # optional — столбцы, которых в таблицах, выгруженных раньше, нет (связи зон): их отсутствие — не замечание
        lost = [c for c in t['columns'] if c not in cols and c not in (t.get('optional') or ())]
        if lost:
            out.append('dat/%s.json.gz: нет столбцов %s' % (t['name'], ', '.join(lost)))
            continue
        for col in t['columns']:
            if col not in cols:
                continue
            vals = cols[col]['en'] if isinstance(cols[col], dict) else cols[col]
            kind = DAT_TYPES.get(col)
            if kind is None or not isinstance(vals, list) or not vals:
                continue
            good = sum(1 for v in vals if isinstance(v, kind) and (kind is not int or not isinstance(v, bool)))
            if good * 20 < len(vals) * 19:
                out.append('dat/%s.json.gz: столбец %s — значения не того вида (%d из %d): схема программы выгрузки '
                           'отстала от патча — столбцы прочитаны со сдвигом' % (t['name'], col, good, len(vals)))
        anchor = DAT_ANCHORS.get(t['name'])
        if anchor and anchor[0] in cols:
            vals = cols[anchor[0]]['en'] if isinstance(cols[anchor[0]], dict) else cols[anchor[0]]
            if not anchor[1](vals):
                out.append('dat/%s.json.gz: %s — таблица прочитана не так' % (t['name'], anchor[2]))
    for name in spec.get('files') or []:
        if not (folder / 'dat' / (Path(name).name + '.gz')).is_file():
            out.append('dat/%s.gz: нет файла' % Path(name).name)
    return out


def check_sources(folder, langs=('ru', 'en')):
    """Все замечания к папке источников одной версии: [текст]. Пусто — сборщик получит то, что ждёт."""
    folder = Path(folder)
    out = []
    try:
        version = (folder / 'version.txt').read_text(encoding='utf-8').strip()
        if not re.fullmatch(r'[0-9A-Za-z._-]{1,40}', version):
            out.append('version.txt: странная версия %r' % version[:60])
    except OSError:
        out.append('version.txt: нет файла')
    for name, (kind, least, keys) in SHAPES.items():
        path = folder / name
        if not path.is_file():
            out.append('%s: нет файла' % name)
            continue
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except ValueError as e:
            out.append('%s: не JSON (%s)' % (name, e))
            continue
        out += check_shape(name, data, kind, least, keys)
    for lang in langs:
        for part, (least, keys) in NDJSON.items():
            name = '%s-%s' % (lang, part)
            path = folder / name
            if not path.is_file():
                out.append('%s: нет файла' % name)
            else:
                out += check_ndjson(name, path.read_text(encoding='utf-8'), least, keys)
    path = folder / 'Atlas.min.json'
    if not path.is_file():
        out.append('Atlas.min.json: нет файла')
    else:
        try:
            atlas = json.loads(path.read_text(encoding='utf-8'))
            lost = [k for k in ATLAS_KEYS if not isinstance(atlas, dict) or k not in atlas]
            if lost:
                out.append('Atlas.min.json: нет разделов %s' % ', '.join(lost))
        except ValueError as e:
            out.append('Atlas.min.json: не JSON (%s)' % e)
    return out


def check_tree(data):
    """Замечания к файлу дерева GGG (poe2-skilltree-export data.json)."""
    if not isinstance(data, dict):
        return ['дерево: ждали словарь, а там %s' % type(data).__name__]
    out = ['дерево: нет раздела «%s»' % k for k in TREE_KEYS if k not in data]
    nodes = data.get('nodes')
    if isinstance(nodes, dict):
        recs = [n for n in nodes.values() if isinstance(n, dict)]
        if len(recs) < 1000:
            out.append('дерево: узлов %d — меньше 1000' % len(recs))
        for key in ('id', 'name', 'x', 'y', 'out', 'in'):
            have = sum(1 for n in recs if key in n)
            if recs and have * 2 < len(recs):
                out.append('дерево: у узлов нет поля «%s» (есть у %d из %d)' % (key, have, len(recs)))
        # связи узлов: список edges (до 1.0) или out / connections у узлов (с 1.0) — читает planner/treegeo.py; дерево
        # без связей встало бы молча: на карте нет линий, путь и старт класса не проверить (так вышло 11.12.2026)
        try:
            import treegeo
            links = len(treegeo.ggg_edges(data))
        except Exception as e:                                   # noqa: BLE001 — любой отказ чтения связей — замечание
            links = 0
            out.append('дерево: связи узлов не читаются (%s)' % e)
        if recs and links * 2 < len(recs):
            out.append('дерево: связей между узлами %d при %d узлах — выгрузка другого вида, связи не прочитаны' % (links, len(recs)))
    elif 'nodes' in data:
        out.append('дерево: узлы — не словарь')
    return out


# Таблицы, по которым видно, пересобрала ли выгрузка данные: version.txt она меняет раньше (после выхода 0.4.0 и 0.5.0 —
# через 2 часа), чем сами таблицы (через 8–24 часа).
FRESH_FILES = ('world_areas.json', 'base_items.json', 'mods.json')


def stale_guard(folder, sources_root, old_version, same=False):
    """Версия игры в version.txt новая, а таблицы — байт в байт прежней версии: выгрузку ещё не пересобрали. Отказ
    с кодом 4. Для поправки внутри версии (тот же номер игры) таблицы и правда бывают те же — тогда не отказ."""
    if same or not old_version:
        return
    old = Path(sources_root) / old_version
    try:
        new_version = (Path(folder) / 'version.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return
    if not old.is_dir() or old.resolve() == Path(folder).resolve() or stem(new_version) == stem(old_version):
        return
    digest = lambda f: hashlib.sha256(f.read_bytes()).hexdigest() if f.is_file() else None  # noqa: E731
    same_files = [n for n in FRESH_FILES if digest(Path(folder) / n) and digest(Path(folder) / n) == digest(old / n)]
    if len(same_files) == len(FRESH_FILES):
        raise Refused('version.txt выгрузки уже %s, а таблицы (%s) — те же, что у %s: выгрузку ещё не пересобрали '
                      '(version.txt она меняет раньше таблиц) — повторить позже' % (
                          new_version, ', '.join(FRESH_FILES), old_version), NOT_YET)


def probe_fresh(old_folder, same=False):
    """До полной загрузки: файл зон выгрузки (2 МБ) тот же, что у прежней версии, — таблицы ещё не пересобраны: отказ с
    кодом 4, и ничего больше не качается (current.txt источников не трогается)."""
    if same or old_folder is None or not (Path(old_folder) / 'world_areas.json').is_file():
        return
    body = build.download(build.SOURCES['world_areas.json'])
    if hashlib.sha256(body).hexdigest() == hashlib.sha256((Path(old_folder) / 'world_areas.json').read_bytes()).hexdigest():
        raise Refused('version.txt выгрузки новый, а файл зон тот же, что у %s: таблицы ещё не пересобраны — повторить '
                      'позже (ничего не скачано)' % Path(old_folder).name, NOT_YET)


def carry(old, new, what):
    """Берёт часть источников (dat — таблицы игры на языках, poe2db — выжимка poe2db) от прежней версии: копия
    папки и строка в SOURCE.txt нового. Возвращает, что взято."""
    done = []
    for part in what:
        src, dst = Path(old) / part, Path(new) / part
        if dst.is_dir() or not src.is_dir():
            continue
        shutil.copytree(src, dst)
        done.append(part)
    if done:
        with open(Path(new) / 'SOURCE.txt', 'a', encoding='utf-8') as f:
            f.write('\nВзято от прежней версии %s (catalog/refresh.py --carry, %s), временно до своей выгрузки: %s\n'
                    % (Path(old).name, time.strftime('%Y-%m-%d %H:%M'), ', '.join(p + '/' for p in done)))
    return done


# --- ранний каталог (до выгрузки repoe-fork) ------------------------------------------------------------------------

EARLY = '-early'            # метка версии раннего каталога: 1.0.0.1-early
EARLY_SKIP = ('SOURCE.txt', 'version.txt', 'world_areas.json', 'early.json')
EARLY_OLD = 'базы, аффиксы, камни, уникальные, руны, атлас, веса крафта'
# что ранний каталог умеет взять от самой версии патча: камни и аффиксы — из таблиц игры, веса «Крафта» — из выжимки
# страниц poe2db с данными этой версии (catalog/sources/<патч>/poe2db, catalog/poe2db_digest.py)
# базы, классы предметов, вставки (руны, ядра души) и уникальные — тоже из таблиц игры и шаблонов предметов
# (catalog/dat_items.py)
# дерево атласа — из графа дерева и таблиц игры (catalog/dat_atlas.py; 12.12.2026: в игре 1.0 основное дерево другое)
EARLY_PARTS = {'gems': ('камни',), 'mods': ('аффиксы',), 'craft': ('веса крафта',),
               'items': ('базы', 'уникальные', 'руны'), 'atlas': ('атлас',)}
# Базы, вставки и уникальные из таблиц игры (catalog/dat_items.py) ранний каталог берёт, только когда это включено.
# 11.12.2026 было выключено: в игре 1.0 класса Shield нет — вместо него TowerShield, Targe и CrestShield, а на прежний
# класс были завязаны правила рук, статы, вставки, слоты и планы игроков. 12.12.2026 включено вместе с переводом
# программы на три класса щитов (work/dat/reports/shields-1.0.md): правила рук (catalog/extra/hands.json), статы
# (stats.json, from), ребро (craft.json), вставки (planner/gamedata.AUGMENT_ON), старые планы читаются сами
# (правило classesBefore в catalog/extra/game.json, planner/oldclasses.py).
EARLY_ITEMS = True


def early_old(parts=None):
    """Что у раннего каталога осталось от прежней полной версии — словами: EARLY_OLD без частей, взятых из таблиц
    игры патча (parts — {часть: версия}, поле parts файла early.json)."""
    gone = {w for k in (parts or {}) if k in EARLY_PARTS for w in EARLY_PARTS[k]}
    return ', '.join(w for w in EARLY_OLD.split(', ') if w not in gone)


def early_parts(sources_root, version):
    """Части раннего каталога, взятые из таблиц игры патча: {часть: версия} (early.json, поле parts) или {}."""
    try:
        parts = json.loads((Path(sources_root) / (version or '') / 'early.json').read_text(encoding='utf-8')).get('parts')
    except (OSError, ValueError, AttributeError):
        return {}
    return parts if isinstance(parts, dict) else {}


def early_base(sources_root, version):
    """Ранний каталог (у папки источников есть early.json): от какой полной версии взяты базы, аффиксы, камни. Иначе None."""
    if not version:
        return None
    try:
        base = json.loads((Path(sources_root) / version / 'early.json').read_text(encoding='utf-8')).get('base')
    except (OSError, ValueError, AttributeError):
        return None
    return base if isinstance(base, str) and base else None


EE2_DIR = 'ee2'      # <источники>/<патч>/ee2 — файлы Exiled Exchange 2, снятые под эту версию игры


def fetch_ee2(sources_root, patch, langs=('ru', 'en')):
    """Файлы Exiled Exchange 2 (названия уникальных на языках, строки и коды свойств торговли) — в
    <источники>/<патч>/ee2 с записью SOURCE.txt: тот же набор, что качает catalog/build.py fetch, но без выгрузки
    repoe-fork (она может ещё не выйти, а Exiled Exchange 2 под новую игру уже обновлён — 1.0: в тот же день).
    make_early кладёт их поверх файлов прежней полной версии. -> (папка, файлов, байт)."""
    files = {name: url for name, url in build.source_files(langs).items() if url.startswith(build.EE2)}
    dest = Path(sources_root) / patch / EE2_DIR
    dest.mkdir(parents=True, exist_ok=True)
    rows = ['Файлы Exiled Exchange 2 для каталога версии %s (catalog/refresh.py --ee2-fetch), скачано %s.' % (
        patch, time.strftime('%Y-%m-%d %H:%M')), '']
    total = 0
    for name, url in sorted(files.items()):
        data = build.download(url)
        (dest / name).write_bytes(data)
        total += len(data)
        rows.append('%s\n    %s\n    %d байт, SHA-256 %s' % (name, url, len(data), hashlib.sha256(data).hexdigest()))
        say('скачано: %-26s %9d байт' % (name, len(data)))
    (dest / 'SOURCE.txt').write_text('\n'.join(rows) + '\n', encoding='utf-8')
    return dest, len(files), total


def atlas_names(folder):
    """Слова узлов атласа для planner/atlasgeo.py (четвёртый аргумент): файл папки источников — ранний каталог пишет его из
    таблиц игры (catalog/dat_atlas.py); нет его — собранный руками под 0.5.5 catalog/extra/atlas-ru.json."""
    own = Path(folder) / 'atlas-ru.json'
    return own if own.is_file() else HERE / 'extra' / 'atlas-ru.json'


def ee2_overlay(sources_root, patch, early):
    """Кладёт в папку раннего каталога early файлы Exiled Exchange 2, снятые под патч (<источники>/<патч>/ee2,
    fetch_ee2), поверх файлов прежней полной версии. -> имена положенных файлов; [] — под этот патч их не снимали."""
    ee2 = Path(sources_root) / patch / EE2_DIR
    names = sorted(f.name for f in ee2.glob('*.ndjson')) if ee2.is_dir() else []
    for name in names:
        shutil.copyfile(ee2 / name, Path(early) / name)
    return names


def make_early(sources_root, patch, base, tables=None):
    """Папка источников раннего каталога <patch>-early: таблицы игры (dat/) — новой версии (catalog/dat_fetch.py положил их
    в <patch>/dat), world_areas.json — из её таблицы зон (catalog/dat_world.py), остальное — копия полной версии base.
    current.txt источников называет её (как после --fetch). -> папка. Таблиц нет или они без связей зон — отказ.

    tables — папка всех таблиц игры этой версии патча (work/dat/<patch>: их читает из установленного клиента
    work/dat/tools/steam_tables.py). Есть она — камни (skill_gems.json, skills.json — catalog/dat_gems.py) и аффиксы
    (mods.json — catalog/dat_mods.py) берутся из неё, а не от base; что взято — поле parts файла early.json. Таблицы
    прочитаны не так (проверки модулей) — отказ: молча остаться на прежних камнях нельзя.

    Выжимка весов «Крафта» этой версии (<patch>/poe2db — catalog/poe2db_digest.py по страницам poe2db с данными новой
    игры) ложится поверх выжимки base: страницы, которых в новой нет (в 1.0 у poe2db нет прежней страницы щитов),
    остаются прежними и названы в SOURCE.txt."""
    root = Path(sources_root)
    dat = root / patch / 'dat'
    if not (dat / 'WorldAreas.json.gz').is_file():
        raise Refused('таблиц игры %s нет (%s): сначала catalog/dat_fetch.py' % (patch, dat))
    if not base or not (root / base).is_dir() or (root / base).resolve() == (root / patch).resolve():
        raise Refused('нет полной прежней версии источников, от которой брать %s (%s)' % (EARLY_OLD, base or '—'))
    early = root / (patch + EARLY)
    if early.exists():
        shutil.rmtree(early)
    early.mkdir(parents=True)
    for f in sorted((root / base).iterdir()):
        if f.is_file() and f.name not in EARLY_SKIP:
            shutil.copyfile(f, early / f.name)
        elif f.is_dir() and f.name != 'dat':
            shutil.copytree(f, early / f.name)
    shutil.copytree(dat, early / 'dat')
    try:
        world = dat_world.world_from_dat(early)
    except dat_world.WorldError as e:
        shutil.rmtree(early)
        raise Refused('ранний каталог: %s' % e)
    found = dat_world.check_world(world)
    if found:
        shutil.rmtree(early)
        raise Refused('ранний каталог: таблица зон %s прочитана не так:\n  %s' % (patch, '\n  '.join(found)))
    body = json.dumps(world, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    (early / 'world_areas.json').write_bytes(body)
    (early / 'version.txt').write_text(patch + EARLY, encoding='utf-8')
    parts, more = {}, ''
    # Файлы Exiled Exchange 2 под новую игру — только вместе с базами и уникальными этой игры (EARLY_ITEMS): с базами
    # прежней версии уникальные 1.0 теряют базу (проба 11.12.2026: у 14 из 441), а строки свойств предметов слой языка и
    # так берёт из описаний самой игры (dat/stat_descriptions.csd.gz — все формулировки 1.0 на месте, сверено).
    names = ee2_overlay(root, patch, early) if EARLY_ITEMS else []
    if names:
        parts['ee2'] = patch
        more += ('  %s — Exiled Exchange 2 под игру %s (запись — %s/%s/SOURCE.txt): названия уникальных на языках, '
                 'строки и коды свойств торговли;\n' % (', '.join(names), patch, patch, EE2_DIR))
    digest = root / patch / 'poe2db'
    if digest.is_dir() and any(digest.glob('*.json')):
        (early / 'poe2db').mkdir(exist_ok=True)
        fresh = set()
        for f in sorted(digest.iterdir()):
            if f.is_file():
                shutil.copyfile(f, early / 'poe2db' / f.name)
                fresh.add(f.name)
        kept = sorted(f.name for f in (early / 'poe2db').glob('*.json') if f.name not in fresh)
        parts['craft'] = patch
        more += '  poe2db/ — веса «Крафта»: выжимка страниц poe2db с данными %s (запись — poe2db/SOURCE.txt), страниц %d%s;\n' % (
            patch, len([n for n in fresh if n.endswith('.json')]),
            '; от %s остались страницы, которых в новой выжимке нет: %s' % (base, ', '.join(kept)) if kept else '')
    if tables is not None and Path(tables).is_dir():
        try:
            g = dat_gems.sources_from_dat(tables, early)
            mods, _notes = dat_mods.mods_from_dat(tables, root / base / 'mods.json')
            found = dat_mods.check_mods(mods)
            if found:
                raise dat_mods.ModsError('аффиксы из таблиц %s прочитаны не так:\n  %s' % (tables, '\n  '.join(found)))
            mods_body = dat_mods.write_mods(mods, early / 'mods.json')
            items = dat_items.sources_from_dat(tables, early, ref=root / base / 'base_items.json') if EARLY_ITEMS else None
            # дерево атласа: Atlas.min.json (поверх копии прежней версии) и atlas-ru.json — слова узлов из таблиц игры
            atlas = dat_atlas.sources_from_dat(tables, early)
        except (dat_gems.GemsError, dat_mods.ModsError, dat_items.ItemsError, dat_atlas.AtlasError) as e:
            shutil.rmtree(early)
            raise Refused('ранний каталог: %s' % e)
        if not isinstance(mods_body, (bytes, bytearray)):
            mods_body = (early / 'mods.json').read_bytes()
        parts.update({'gems': patch, 'mods': patch, 'atlas': patch, **({'items': patch} if items else {})})
        more += ''.join('  %s — из таблиц игры %s (%s; catalog/dat_gems.py): %d байт, SHA-256 %s;\n' % (
            name, patch, tables, size, sha) for name, (size, sha) in sorted(g['files'].items()))
        more += ('  камней %d, умений %d;\n  mods.json — из таблиц игры %s (%s: Mods, ModType, ModFamily, Tags, Stats; '
                 'catalog/dat_mods.py): записей %d, %d байт, SHA-256 %s; имена доменов — по mods.json %s;\n' % (
                     g['gems'], g['skills'], patch, tables, len(mods), len(mods_body),
                     hashlib.sha256(mods_body).hexdigest(), base))
        if items:
            more += ''.join('  %s — из таблиц и шаблонов предметов игры %s (%s; catalog/dat_items.py): %d байт, SHA-256 %s;\n' % (
                name, patch, tables, size, sha) for name, (size, sha) in sorted(items['files'].items()))
            more += '  баз %d, классов предметов %d, вставок %d, уникальных %d;\n' % (
                items['bases'], items['classes'], items['augments'], items['uniques'])
            # страница весов «Крафта» прежней версии, чьего класса предметов в игре этой версии нет (1.0: класса Shield
            # нет — три класса щитов, а страниц весов для них у poe2db ещё нет), в ранний каталог не идёт: её свойства
            # остались бы при классе, которого программа уже не знает
            known = set(json.loads((early / 'item_classes.json').read_text(encoding='utf-8')))
            gone = []
            for f in sorted((early / 'poe2db').glob('*.json')) if (early / 'poe2db').is_dir() else ():
                cls = json.loads(f.read_text(encoding='utf-8')).get('class')
                if cls and cls not in known:
                    f.unlink()
                    gone.append('%s (%s)' % (f.stem, cls))
            if gone:
                more += '  poe2db/ — убраны страницы классов, которых в игре %s нет: %s;\n' % (patch, ', '.join(gone))
        more += ''.join('  %s — из графа дерева и таблиц игры %s (%s; catalog/dat_atlas.py): %d байт, SHA-256 %s;\n' % (
            name, patch, tables, size, sha) for name, (size, sha) in sorted(atlas['files'].items()))
        more += '  узлов атласа %d, деревьев %d%s;\n' % (
            atlas['nodes'], atlas['trees'],
            '; уровень области не прочитан у %d узлов' % len(atlas['level_unknown']) if atlas['level_unknown'] else '')
    (early / 'early.json').write_text(json.dumps(
        {'patch': patch, 'base': base, 'made': time.strftime('%Y-%m-%d %H:%M'), **({'parts': parts} if parts else {})},
        ensure_ascii=False) + '\n', encoding='utf-8')
    old_note = (root / base / 'SOURCE.txt').read_text(encoding='utf-8') if (root / base / 'SOURCE.txt').is_file() else ''
    (early / 'SOURCE.txt').write_text(
        'РАННИЙ КАТАЛОГ %s%s (catalog/refresh.py --early, %s) — до выгрузки repoe-fork этой версии:\n'
        '  dat/ — таблицы игры %s с сервера обновлений GGG (catalog/dat_fetch.py; запись — dat/SOURCE.txt);\n'
        '  world_areas.json — из dat/WorldAreas и dat/MonsterVarieties (catalog/dat_world.py): зон %d, %d байт, SHA-256 %s;\n'
        '%s'
        '  остальное (%s) — копия источников %s, ниже — их запись.\n\n%s' % (
            patch, EARLY, time.strftime('%Y-%m-%d %H:%M'), patch, len(world), len(body), hashlib.sha256(body).hexdigest(),
            more, early_old(parts) or 'то, что не названо выше', base, old_note), encoding='utf-8')
    (root / 'current.txt').write_text(patch + EARLY + '\n', encoding='utf-8')
    return early


# --- что получилось -----------------------------------------------------------------------------------------------

def counts(cat):
    """Сколько чего в каталоге: {часть: число}."""
    out = {p: len((cat or {}).get(p) or {}) for p in PARTS}
    out['languages'] = len((cat or {}).get('lang') or {})
    out['logs'] = len((cat or {}).get('logs') or [])
    out['names'] = len((cat or {}).get('namePacks') or [])
    out['craft'] = len(((cat or {}).get('craft') or {}).get('pages') or {})
    # самоцветы (часть jewels): очернённые, ремесленные свойства эмоций, зачарования осквернения — строк всего
    jewels = (cat or {}).get('jewels') or {}
    out['jewels'] = sum(len(jewels.get(k) or ()) for k in JEWEL_ROWS)
    # флаконы и обереги: базы со своими числами (восстановление, время, заряды — catalog/dat_items.py, таблицы Flasks …)
    out['flasks'] = sum(1 for b in ((cat or {}).get('bases') or {}).values() if isinstance(b, dict) and b.get('flask'))
    return out


def flask_diff(old, new):
    """Флаконы и обереги в отчёте: у каких баз изменились свои числа (восстановление, время, заряды, что даёт оберег) —
    {numbers: [(название, было, стало)], bare: [названия баз флаконов без чисел], slots: diff_names источников ячеек
    оберегов (свойства, вставки, узлы дерева: id -> стат)}. Части нет ни в одном каталоге — {}."""
    if not ((old or {}).get('flasks') or (new or {}).get('flasks')):
        return {}

    def nums(cat):
        return {b.get('name'): b.get('flask') for b in ((cat or {}).get('bases') or {}).values()
                if isinstance(b, dict) and b.get('class') in FLASK_CLASSES}

    def slots(cat):
        s = (((cat or {}).get('flasks') or {}).get('slots')) or {}
        out = {k: (v or {}).get('stat') for k, v in (s.get('mods') or {}).items()}
        out.update({k: (v or {}).get('stat') for k, v in (s.get('augments') or {}).items()})
        out.update({n.get('id'): ','.join(sorted((n.get('stats') or {}))) for n in s.get('nodes') or () if isinstance(n, dict)})
        return out
    a, b = nums(old), nums(new)
    return {'numbers': [(name, a[name], b[name]) for name in sorted(set(a) & set(b))
                        if a[name] and b[name] and a[name] != b[name]],
            'bare': sorted(name for name, v in b.items() if not v), 'slots': diff_names(slots(old), slots(new))}


FLASK_CLASSES = ('LifeFlask', 'ManaFlask', 'UtilityFlask')      # флакон жизни, флакон маны, оберег (catalog/build.py)


JEWEL_ROWS = ('desecrated', 'crafted', 'corruption', 'upgraded')      # строки части jewels каталога (build_jewels)


def jewel_diff(old, new):
    """Самоцветы в отчёте: что поменялось в части jewels — по строкам (очернённые, зачарования — по id свойства;
    ремесленные свойства эмоций — «эмоция · база» -> свойство игры). {раздел: diff_names}; части нет ни в одном — {}."""
    if not ((old or {}).get('jewels') or (new or {}).get('jewels')):
        return {}

    def rows(cat, part):
        out = {}
        for r in (((cat or {}).get('jewels') or {}).get(part)) or ():
            key = '%s · %s · %s' % (r.get('emotion'), r.get('base'), r.get('side')) if part == 'crafted' else r.get('id')
            out[key] = r.get('id')
        return out
    return {part: diff_names(rows(old, part), rows(new, part)) for part in JEWEL_ROWS}


def check_built(new, old):
    """Каталог собрался не пустым: каждая часть — не меньше половины прежней. [текст замечания]."""
    a, b = counts(old), counts(new)
    out = []
    for part, was in a.items():
        if was and b.get(part, 0) * 2 < was:
            out.append('часть «%s» почти пуста: было %d, стало %d' % (part, was, b.get(part, 0)))
    return out


def builder_notes(cat):
    """Замечания сборщика каталога (catalog/build.py) о ручных таблицах: что они называют, а в данных игры этого нет.
    Правила «Крафта» (catalog/extra/craft.json -> craft.notes: средство или сущность, которых нет в таблице предметов;
    свойства без данных), правила самоцветов (catalog/extra/jewels.json -> jewels.notes) и таблица статов
    (catalog/extra/stats.json -> stats.missing). Сборку они не останавливают, а
    в её выводе (build.log черновика) их не видно — поэтому идут в отчёт. [текст]."""
    out = ['крафт: %s' % n for n in ((cat or {}).get('craft') or {}).get('notes') or []]
    # самоцветы (catalog/extra/jewels.json -> jewels.notes): эмоция, строку которой не нашлось среди свойств игры, средство
    # или катализатор, которого нет в таблице предметов, правило без src
    out += ['самоцветы: %s' % n for n in ((cat or {}).get('jewels') or {}).get('notes') or []]
    # флаконы и обереги (catalog/extra/flasks.json -> flasks.notes): правило класса без src, узел дерева с ячейкой оберега,
    # которого нет в таблице игры, свойства без строки текста
    out += ['флаконы: %s' % n for n in ((cat or {}).get('flasks') or {}).get('notes') or []]
    missing = ((cat or {}).get('stats') or {}).get('missing') or []
    if missing:
        out.append('статы: в таблице статов свойства, которых нет в данных игры: %s' % '; '.join(missing))
    return out


def boss_report(build_out, old, new):
    """Часть «боссы» каталога в отчёте: строка сборщика («боссы: …», её печатает catalog/build.py — boss_part) и была ли
    часть в прежнем каталоге, есть ли в новом (файл bosses.json.gz в папке версии). Удары считает раздел «Боссы» сайта
    (work/site/tools/bosses/calc.py) из таблиц игры этой версии. Нет расчёта — части нет: сборка каталога не падает, а
    блок боссов в программе пропадает молча — поэтому это стоит в отчёте. {line, was, now}."""
    line = next((ln.strip() for ln in (build_out or '').splitlines() if ln.startswith('боссы:')), None)
    has = lambda cat: bool((cat or {}).get('dir')) and (Path(cat['dir']) / 'bosses.json.gz').is_file()   # noqa: E731
    out = {'line': line, 'was': has(old), 'now': has(new)}
    a, b = boss_counts(old), boss_counts(new)
    less = [[k, a[k], b[k]] for k in BOSS_PARTS if a and b and b[k] < a[k]]
    if less:
        out['less'] = less       # [часть, было, стало]: строка сборщика называет только «стало» — потеря в ней не видна
    return out


BOSS_PARTS = ('bosses', 'attacks', 'names', 'biomes', 'mapBiomes', 'powerful')


def boss_counts(cat):
    """Сколько чего в части «боссы» каталога cat (bosses.json.gz): боссов, ударов, имён, биомов, карт с биомами и есть
    ли название значка «мощный босс карты» (1 / 0); файла нет или он не читается — None."""
    folder = (cat or {}).get('dir')
    if not folder:
        return None
    try:
        data = json.loads(gzip.decompress((Path(folder) / 'bosses.json.gz').read_bytes()).decode('utf-8'))
    except (OSError, ValueError, EOFError, zlib.error):
        return None
    if not isinstance(data, dict):
        return None
    bosses = data.get('bosses') if isinstance(data.get('bosses'), dict) else {}
    return {'bosses': len(bosses),
            'attacks': sum(len(b.get('attacks') or ()) for b in bosses.values() if isinstance(b, dict)),
            'names': len(data.get('names') or ()), 'biomes': len(data.get('biomes') or ()),
            'mapBiomes': len(data.get('mapBiomes') or ()), 'powerful': 1 if data.get('powerful') else 0}


def damage_report(build_out, old, new):
    """Часть «урон» каталога в отчёте — как часть «боссы»: строка сборщика («урон: …», её печатает catalog/build.py —
    damage_part) и была ли часть в прежнем каталоге, есть ли в новом (damage.json.gz в папке версии). Числа урона героя
    (время боя на странице) собирает catalog/build_damage.py из таблиц игры выгрузки бестиария
    work/bestiary/gamedata/<версия>. Нет таблиц — части нет: сборка каталога не падает, время боя пропадает молча, а
    счётчик опыта считает один штраф — поэтому это стоит в отчёте. {line, was, now}."""
    line = next((ln.strip() for ln in (build_out or '').splitlines() if ln.startswith('урон:')), None)
    has = lambda cat: bool((cat or {}).get('dir')) and (Path(cat['dir']) / 'damage.json.gz').is_file()   # noqa: E731
    out = {'line': line, 'was': has(old), 'now': has(new)}
    a, b = damage_counts(old), damage_counts(new)
    less = [[k, a[k], b[k]] for k in DAMAGE_PARTS if a and b and b[k] < a[k]]
    if less:
        out['less'] = less       # [часть, было, стало]: строка сборщика называет только «стало» — потеря в ней не видна
    return out


DAMAGE_PARTS = ('skills', 'minions', 'monsters', 'bosses')


def damage_counts(cat):
    """Сколько чего в части «урон» каталога cat (damage.json.gz): {skills, minions, monsters, bosses: число записей};
    файла нет или он не читается — None."""
    folder = (cat or {}).get('dir')
    if not folder:
        return None
    try:
        data = json.loads(gzip.decompress((Path(folder) / 'damage.json.gz').read_bytes()).decode('utf-8'))
    except (OSError, ValueError, EOFError, zlib.error):
        return None
    if not isinstance(data, dict):
        return None
    return {k: len(data.get(k) or ()) for k in DAMAGE_PARTS}


def exp_table(cat):
    """Опыт обычного монстра по уровню 1…100 каталога cat (damage.json.gz → levels.experience) — таблица счётчика
    опыта (planner/core.xp_kill). Нет файла, столбца или в нём не числа — None."""
    folder = (cat or {}).get('dir')
    if not folder:
        return None
    try:
        data = json.loads(gzip.decompress((Path(folder) / 'damage.json.gz').read_bytes()).decode('utf-8'))
    except (OSError, ValueError, EOFError, zlib.error):
        return None
    exp = ((data.get('levels') if isinstance(data, dict) else None) or {}).get('experience')
    ok = isinstance(exp, list) and exp and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in exp)
    return exp if ok else None


def prior_exp(data_root, version):
    """(версия, таблица опыта) самого нового каталога другой игры в data_root, где таблица есть; нет — (None, None). В
    день выхода каталог собирают дважды (данные → таблицы бестиария → ещё раз): при второй сборке прежний каталог —
    первый каталог новой игры, ещё без части «урон», и опыт сравнивается с прежней игрой."""
    mine, found = stem(version), []
    root = Path(data_root) if data_root else None
    for d in root.iterdir() if root and root.is_dir() else ():
        if d.is_dir() and re.fullmatch(r'\d+(\.\d+)*', d.name) and stem(d.name) != mine:
            found.append((tuple(int(x) for x in d.name.split('.')), d))
    for _, d in sorted(found, reverse=True):
        exp = exp_table({'dir': str(d)})
        if exp is not None:
            return d.name, exp
    return None, None


def xp_report(old, new, data_root=None):
    """Таблица опыта монстров счётчика опыта — в части «урон» каталога (levels.experience): уровней в новом каталоге;
    первый уровень, где опыт ниже, чем уровнем раньше, или пуст, а дальше есть числа (столбец прочитан не тот — счётчик
    врёт); сколько процентов от прежнего каталога, а у прежнего таблицы нет — от самого нового каталога прежней игры в
    data_root (prior_exp). Таблицы нет — счётчик считает один штраф за разрыв уровней (мерка грубее), программа не
    падает. {line, base, was, now, levels, drop [уровень, опыт, раньше было], lo, hi, same}; таблицы нет ни в новом,
    ни в прежних каталогах — None."""
    was, now = exp_table(old), exp_table(new)
    base = (old or {}).get('version') if was is not None else None
    if was is None:
        base, was = prior_exp(data_root, (new or {}).get('version'))
    if was is None and now is None:
        return None
    out = {'base': base, 'was': was is not None, 'now': now is not None, 'levels': len(now or ()), 'drop': None,
           'lo': None, 'hi': None, 'same': was is not None and was == now}
    if now is None:
        out['line'] = 'опыт монстров: таблицы нет — счётчик опыта считает один штраф за разрыв уровней, мерка грубее'
        return out
    top = 0
    for i, v in enumerate(now):
        if (0 < v < top) or (v <= 0 and any(w > 0 for w in now[i + 1:])):
            out['drop'] = [i + 1, v, top]
            break
        top = max(top, v)
    pct = [b * 100.0 / a for a, b in zip(was or (), now) if a > 0 and b > 0]
    if pct:
        out['lo'], out['hi'] = int(round(min(pct))), int(round(max(pct)))
    how = ('как в %s' % base if out['same'] else 'прежней таблицы нет' if not pct else
           'от %s — %d%%' % (base, out['lo']) if out['lo'] == out['hi'] else
           'от %s — %d–%d%%' % (base, out['lo'], out['hi']))
    out['line'] = 'опыт монстров: уровней %d; %s' % (len(now), how)
    return out


def tree_nodes(data):
    """Узлы дерева GGG: {id: название} (без «мастерств»-украшений) и классы {класс: [восхождения]}."""
    nodes = {}
    for n in ((data or {}).get('nodes') or {}).values():
        if isinstance(n, dict) and n.get('id') and not n.get('isMastery'):
            nodes[n['id']] = n.get('name') or ''
    classes = {}
    for c in (data or {}).get('classes') or []:
        if isinstance(c, dict) and c.get('name'):
            classes[c['name']] = sorted(a.get('id') or a.get('name') for a in c.get('ascendancies') or []
                                        if isinstance(a, dict))
    return nodes, classes


def geo_nodes(path):
    """Узлы файла геометрии страницы (planner/static/tree.json, atlas.json): {id: название}; классы {класс: [вознес.]}."""
    try:
        geo = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None, {}
    nodes = {n[0]: n[4] if len(n) > 4 else '' for n in geo.get('nodes') or [] if isinstance(n, list) and n}
    classes = {c['id']: sorted(a.get('id') for a in c.get('ascendancies') or [])
               for c in geo.get('classes') or [] if isinstance(c, dict) and c.get('id')}
    return nodes, classes


def atlas_nodes(data):
    return {p['id']: p.get('name') or '' for p in ((data or {}).get('passives') or {}).values()
            if isinstance(p, dict) and p.get('id') and not p.get('is_icon_only')}


def diff_names(old, new):
    """Два словаря {ключ: название} -> {added: [(ключ, название)], removed: [...], renamed: [(ключ, было, стало)]}."""
    old, new = old or {}, new or {}
    return {'added': sorted((k, new[k]) for k in set(new) - set(old)),
            'removed': sorted((k, old[k]) for k in set(old) - set(new)),
            'renamed': sorted((k, old[k], new[k]) for k in set(old) & set(new) if old[k] != new[k])}


def prop_moves(old, new):
    """id свойств игры, которые в новом каталоге значат другое: [(id, прежний ключ строки, новый ключ или None)] — у id
    другая строка или строки больше нет (gamedata.prop_ids). План ссылается на свойство по id: такой id теперь называет
    другую строку или ничего. Лечится закреплением — catalog/extra/stats.json, propIds: {id: ключ строки}."""
    if not old or not new:
        return []
    was, now = gamedata.prop_ids(old), gamedata.prop_ids(new)
    return sorted((pid, key, now.get(pid)) for pid, key in was.items() if now.get(pid) != key)


def props_without_id(new):
    """Строки свойств нового каталога, у которых id нет (gamedata.prop_ids: спор нескольких строк за один id, id готового
    стата): [(ключ строки, id по правилу)]. Такую строку план берёт только своим статом — лечится закреплением
    (catalog/extra/stats.json, propIds: {id: ключ строки})."""
    if not new:
        return []
    return sorted((key, gamedata.prop_key_id(key)) for key in gamedata.affix_lines(new) if gamedata.prop_id(new, key) is None)


def ways_lost(new):
    """Свойства нового каталога без направления — «больше» или «меньше» лучше герою (statways.lost): [текст]. Пока
    строку свойства не прочитали и не внесли в catalog/extra/stat-ways.json, программа считает «больше — лучше»."""
    return statways.lost(new, statways.read(HERE / 'extra'))


def compare(old, new, old_tree=None, new_tree=None, old_atlas=None, new_atlas=None):
    """Что изменилось в данных игры: словарь разделов для отчёта."""
    oa, na = (old or {}).get('areas') or {}, (new or {}).get('areas') or {}
    zones = diff_names({c: a.get('name') for c, a in oa.items()}, {c: a.get('name') for c, a in na.items()})
    zones['level'] = sorted((c, oa[c].get('level'), na[c].get('level')) for c in set(oa) & set(na)
                            if oa[c].get('level') != na[c].get('level'))
    # прежние зоны по-новому: связи (соседние зоны — по ним идёт порядок шагов шаблона), акт (раздел маршрута), точка
    # перехода (точки шагов шаблона называют зоны с ней)
    both = sorted(set(oa) & set(na))
    near = lambda a: set(a.get('links') or [])     # noqa: E731
    zones['links'] = [(c, sorted(near(oa[c]) - near(na[c])), sorted(near(na[c]) - near(oa[c]))) for c in both
                      if near(oa[c]) != near(na[c])]
    zones['act'] = [(c, oa[c].get('act'), na[c].get('act')) for c in both if oa[c].get('act') != na[c].get('act')]
    zones['waypoint'] = [(c, bool(na[c].get('waypoint'))) for c in both
                         if bool(oa[c].get('waypoint')) != bool(na[c].get('waypoint'))]
    zones['added'] = [(c, n, na[c].get('act'), na[c].get('level')) for c, n in zones['added']]
    zones['removed'] = [(c, n, oa[c].get('act'), oa[c].get('level')) for c, n in zones['removed']]
    bosses = {'added': [], 'removed': []}
    for code in sorted(set(oa) | set(na)):
        was = set((oa.get(code) or {}).get('bosses') or [])
        now = set((na.get(code) or {}).get('bosses') or [])
        bosses['added'] += [(code, b) for b in sorted(now - was)]
        bosses['removed'] += [(code, b) for b in sorted(was - now)]
    name_of = lambda part, cat: {k: (v or {}).get('name') for k, v in ((cat or {}).get(part) or {}).items()}  # noqa: E731
    out = {'version': [(old or {}).get('version'), (new or {}).get('version')],
           'counts': [counts(old), counts(new)], 'zones': zones, 'bosses': bosses,
           'bases': diff_names(name_of('bases', old), name_of('bases', new)),
           'gems': diff_names(name_of('gems', old), name_of('gems', new)),
           'uniques': diff_names({k: k for k in (old or {}).get('uniques') or {}},
                                 {k: k for k in (new or {}).get('uniques') or {}}),
           'mods': diff_names({k: k for k in (old or {}).get('mods') or {}}, {k: k for k in (new or {}).get('mods') or {}}),
           'jewels': jewel_diff(old, new), 'flasks': flask_diff(old, new),
           'propIds': prop_moves(old, new), 'propNoId': props_without_id(new), 'waysLost': ways_lost(new)}
    was = set(builder_notes(old))
    out['notes'] = [(n, n not in was) for n in builder_notes(new)]      # (текст, не было в прежнем каталоге)
    if new_tree is not None:
        (on, oc), (nn, nc) = old_tree or ({}, {}), new_tree
        out['tree'] = diff_names(on, nn)
        out['classes'] = {'added': sorted(set(nc) - set(oc)), 'removed': sorted(set(oc) - set(nc)),
                          'new': {c: nc[c] for c in sorted(set(nc) - set(oc))},
                          'ascendancies': sorted((c, sorted(set(nc[c]) - set(oc[c])), sorted(set(oc[c]) - set(nc[c])))
                                                 for c in nc if c in oc and set(nc[c]) != set(oc[c]))}
    if new_atlas is not None:
        out['atlas'] = diff_names(old_atlas or {}, new_atlas)
    return out


ZONE_FLAG_WHY = {'off': 'выключено: у WorldAreas в catalog/extra/dat-export.json нет ключа soft',
                 'none': 'столбцов FlagOnEntered и QuestFlags в таблице зон нет',
                 'one': 'в таблице зон один столбец из двух (FlagOnEntered, QuestFlags)',
                 'bad': 'столбцы FlagOnEntered и QuestFlags есть, но значения не списки номеров строк',
                 'ok': 'флагов нет ни у одной зоны'}


def zone_flags_report(old, new, folder):
    """Уровни зон по прохождению (флаги таблицы зон, build.area_flags): зон с флагами в прежнем и новом каталоге и
    состояние столбцов в таблицах игры новой версии."""
    count = lambda cat: sum(1 for a in ((cat or {}).get('areas') or {}).values()      # noqa: E731
                            if isinstance(a, dict) and a.get('raise'))
    return {'was': count(old), 'now': count(new), 'state': build.area_flags(folder)[1]}


def _few(rows, n=12, fmt=str):
    rows = list(rows)
    text = ', '.join(fmt(r) for r in rows[:n])
    return text + (' … и ещё %d' % (len(rows) - n) if len(rows) > n else '')


def report_text(rep):
    """Отчёт сравнения словами."""
    lines = []
    old_v, new_v = rep['version']
    if rep.get('early'):
        lines.append('РАННИЙ КАТАЛОГ (до выгрузки repoe-fork): зоны, названия на языках, тексты лога — из таблиц игры %s; '
                     '%s — от %s: их строки ниже — не изменения игры' % (
                         rep['early']['patch'], early_old(rep['early'].get('parts')) or 'ничего', rep['early']['base']))
    lines.append('Данные игры: %s -> %s (версия игры %s -> %s)' % (old_v, new_v, stem(old_v), stem(new_v)))
    a, b = rep['counts']
    lines.append('Части: ' + '; '.join('%s %d -> %d' % (k, a.get(k, 0), b.get(k, 0)) for k in b))
    z = rep['zones']
    acts = {}
    for c, n, act, lvl in z['added']:
        acts.setdefault(act, []).append('%s «%s» (%s)' % (c, n, lvl))
    lines.append('Зоны: новых %d, убрано %d, переименовано %d, другой уровень у %d, другие связи у %d, другой акт у %d, '
                 'точка перехода сменилась у %d' % (len(z['added']), len(z['removed']), len(z['renamed']), len(z['level']),
                                                   len(z.get('links') or ()), len(z.get('act') or ()),
                                                   len(z.get('waypoint') or ())))
    for act in sorted(acts, key=lambda x: (x is None, x if isinstance(x, int) else 0)):
        lines.append('  новые, акт %s: %s' % (act, _few(acts[act], 30)))
    if z['removed']:
        lines.append('  убраны: %s' % _few(z['removed'], 30, lambda r: '%s «%s»' % (r[0], r[1])))
    if z['renamed']:
        lines.append('  переименованы: %s' % _few(z['renamed'], 20, lambda r: '%s «%s» -> «%s»' % r))
    if z['level']:
        lines.append('  другой уровень: %s' % _few(z['level'], 20, lambda r: '%s %s -> %s' % r))
    if z.get('links'):
        lines.append('  другие связи: %s' % _few(z['links'], 30, lambda r: '%s%s%s' % (
            r[0], ''.join(' −' + c for c in r[1]), ''.join(' +' + c for c in r[2]))))
    if z.get('act'):
        lines.append('  другой акт: %s' % _few(z['act'], 20, lambda r: '%s %s -> %s' % tuple(r)))
    if z.get('waypoint'):
        lines.append('  точка перехода: %s' % _few(z['waypoint'], 20, lambda r: '%s %s' % (
            r[0], 'появилась' if r[1] else 'убрана')))
    zf = rep.get('zoneFlags')
    if zf:
        if zf['now']:
            lines.append('Уровни зон по прохождению (флаги таблицы зон): зон с флагами %d — «дальше» счётчика опыта по '
                         'правилу игры' % zf['now'])
        else:
            lines.append('Уровни зон по прохождению: %s — «дальше» по младшему уровню зоны' % ZONE_FLAG_WHY.get(
                zf['state'], zf['state']))
            if zf['was']:
                lines.append('  в прежнем каталоге флаги были (зон %d); сборку это не останавливает — счётчик опыта '
                             'считает «дальше» по младшему уровню, как до 0.5.5.155' % zf['was'])
    bo = rep['bosses']
    lines.append('Боссы зон: новых %d, убрано %d' % (len(bo['added']), len(bo['removed'])))
    if bo['added']:
        lines.append('  новые: %s' % _few(bo['added'], 30, lambda r: '%s %s' % r))
    if bo['removed']:
        lines.append('  убраны: %s' % _few(bo['removed'], 30, lambda r: '%s %s' % r))
    for key, title in (('bases', 'Базы'), ('gems', 'Камни'), ('uniques', 'Уникальные'), ('mods', 'Семейства аффиксов')):
        d = rep[key]
        lines.append('%s: новых %d, убрано %d, переименовано %d' % (title, len(d['added']), len(d['removed']),
                                                                   len(d['renamed'])))
        if key in ('gems', 'uniques', 'bases') and d['removed']:
            lines.append('  убраны: %s' % _few(d['removed'], 15, lambda r: r[1] or r[0]))
    # id свойств игры (на них ссылаются планы): у id другая строка или строки нет — лечится закреплением propIds
    moved = rep.get('propIds') or []
    lines.append('Идентификаторы свойств: сменили строку — %d%s' % (len(moved), ' (закрепить в catalog/extra/stats.json, '
                                                                         'propIds)' if moved else ''))
    if moved:
        lines.append('  ' + _few(moved, 30, lambda r: '%s: %s -> %s' % (r[0], r[1], r[2] or 'нет строки')))
    lone = rep.get('propNoId') or []
    lines.append('Свойства без идентификатора: %d%s' % (len(lone), ' (закрепить в catalog/extra/stats.json, propIds)' if lone else ''))
    if lone:
        lines.append('  ' + _few(lone, 30, lambda r: '%s (по правилу — %s)' % r))
    way = rep.get('waysLost') or []
    lines.append('Свойства без направления («больше» или «меньше» лучше герою): %d%s' % (
        len(way), ' — прочитать строку и внести в catalog/extra/stat-ways.json' if way else ''))
    lines += ['  НОВОЕ — ' + n for n in way[:40]] + (['  … и ещё %d' % (len(way) - 40)] if len(way) > 40 else [])
    jw = rep.get('jewels') or {}
    if jw:
        titles = (('desecrated', 'очернённых'), ('crafted', 'свойств эмоций'), ('corruption', 'зачарований осквернения'),
                  ('upgraded', 'усиленных зачарований'))
        lines.append('Самоцветы: ' + '; '.join('%s — новых %d, убрано %d, другое свойство у %d' % (
            title, len(jw[k]['added']), len(jw[k]['removed']), len(jw[k]['renamed'])) for k, title in titles if k in jw))
        for k, title in titles:
            d = jw.get(k) or {}
            if d.get('removed'):
                lines.append('  %s убраны: %s' % (title, _few(d['removed'], 15, lambda r: r[0])))
            if d.get('renamed'):
                lines.append('  %s — другое свойство игры: %s' % (title, _few(d['renamed'], 15, lambda r: '%s: %s -> %s' % r)))
    fl = rep.get('flasks') or {}
    if fl:
        sl = fl.get('slots') or {}
        lines.append('Флаконы и обереги: свои числа изменились у %d баз; без чисел %d; источники ячеек оберегов — новых %d, '
                     'убрано %d, другой стат у %d' % (len(fl.get('numbers') or ()), len(fl.get('bare') or ()),
                                                     len(sl.get('added') or ()), len(sl.get('removed') or ()),
                                                     len(sl.get('renamed') or ())))
        if fl.get('numbers'):
            lines.append('  числа: %s' % _few(fl['numbers'], 15, lambda r: '%s: %s -> %s' % r))
        if fl.get('bare'):
            lines.append('  НОВОЕ — у баз флаконов нет своих чисел (таблиц Flasks, ComponentCharges, UtilityFlaskBuffs, '
                         'BuffDefinitions не было в папке таблиц игры — catalog/dat_items.py): %s' % _few(fl['bare'], 15, str))
        for k, title in (('added', 'новые источники'), ('removed', 'убраны')):
            if sl.get(k):
                lines.append('  ячейки оберегов, %s: %s' % (title, _few(sl[k], 15, lambda r: r[0])))
    if 'tree' in rep:
        t = rep['tree']
        lines.append('Дерево умений: узлов новых %d, убрано %d, переименовано %d' % (
            len(t['added']), len(t['removed']), len(t['renamed'])))
        c = rep['classes']
        if c['added'] or c['removed'] or c['ascendancies']:
            lines.append('  классы: новые %s; убраны %s; восхождения: %s' % (
                ', '.join('%s (%s)' % (k, ', '.join(c['new'].get(k) or [])) for k in c['added']) or '—',
                ', '.join(c['removed']) or '—',
                '; '.join('%s +%s −%s' % (k, ','.join(p) or '—', ','.join(m) or '—') for k, p, m in c['ascendancies'])
                or 'без перемен'))
    else:
        lines.append('Дерево умений: не обновлялось (нет --tree / --tree-fetch)')
    if 'atlas' in rep:
        t = rep['atlas']
        lines.append('Атлас: узлов новых %d, убрано %d, переименовано %d' % (
            len(t['added']), len(t['removed']), len(t['renamed'])))
    boss = rep.get('bossPart') or {}
    if boss.get('line') or boss.get('was') or boss.get('now'):
        said = (boss.get('line') or '')[len('боссы:'):].strip()
        lines.append('Боссы в программе: %s' % (said or ('часть есть' if boss.get('now') else 'сборщик о части ничего не сказал')))
        if boss.get('was') and not boss.get('now'):
            lines.append('  НОВОЕ — в прежнем каталоге часть о боссах была, в новом её нет: блок боссов в программе пропадёт; '
                         'расчёт — work/site/tools/bosses/calc.py из таблиц игры новой версии, затем собрать каталог заново')
        if boss.get('less'):
            words = {'bosses': 'боссов', 'attacks': 'ударов', 'names': 'имён', 'biomes': 'биомов',
                     'mapBiomes': 'карт с биомами', 'powerful': 'названий значка «мощный босс карты»'}
            lines.append('  НОВОЕ — в части о боссах стало меньше, чем в прежнем каталоге: %s; в программе это пропадёт. '
                         'Биомы карт и название значка — из таблиц карт версии расчёта '
                         '(work/bestiary/biomes/maps-biomes-<версия>.json, names-<версия>.json)' % ', '.join(
                             '%s %d → %d' % (words[k], x, y) for k, x, y in boss['less']))
    dmg = rep.get('damagePart') or {}
    if dmg.get('line') or dmg.get('was') or dmg.get('now'):
        said = (dmg.get('line') or '')[len('урон:'):].strip()
        lines.append('Урон героя в программе: %s' % (said or ('часть есть' if dmg.get('now') else
                                                            'сборщик о части ничего не сказал')))
        if dmg.get('was') and not dmg.get('now'):
            lines.append('  НОВОЕ — в прежнем каталоге часть об уроне героя была, в новом её нет: времени боя на странице не '
                         'будет, счётчик опыта считает один штраф; таблицы — work/site/tools/bosses/fetch.py этой версии, '
                         'затем собрать каталог заново')
        if dmg.get('less'):
            words = {'skills': 'умений', 'minions': 'призывов со связью', 'monsters': 'монстров', 'bosses': 'боссов'}
            lines.append('  НОВОЕ — в части об уроне героя стало меньше, чем в прежнем каталоге: %s; для пропавшего время '
                         'боя не посчитается. Умения считаются по камням каталога — таблицы игры должны быть версии камней, '
                         'боссы — версии расчёта ударов (catalog/build_damage.py, build_into)' % ', '.join(
                             '%s %d → %d' % (words[k], x, y) for k, x, y in dmg['less']))
    xp = rep.get('xpPart') or {}
    if xp.get('line'):
        lines.append('Опыт монстров (счётчик опыта): %s' % xp['line'][len('опыт монстров:'):].strip())
        if xp.get('drop'):
            lines.append('  НОВОЕ — опыт монстров падает с уровнем: уровень %d — %s, ниже уже было %s; столбец Experience '
                         'таблицы DefaultMonsterStats прочитан не тот — счётчик опыта врёт; сверить таблицу с poe2db, '
                         'выгрузить заново (work/site/tools/bosses/fetch.py), собрать каталог' % tuple(xp['drop']))
        if xp.get('was') and not xp.get('now') and dmg.get('now'):
            lines.append('  НОВОЕ — в каталоге %s таблица опыта монстров была, в новой части об уроне её нет: столбец '
                         'Experience таблицы DefaultMonsterStats — work/site/tools/bosses/fetch.py, затем собрать каталог '
                         'заново' % xp.get('base'))
    notes = rep.get('notes') or []
    if notes:
        lines.append('Ручные таблицы (правила «Крафта», статы, самоцветы, флаконы) — замечаний сборщика: %d, новых %d' % (
            len(notes), sum(1 for _, fresh in notes if fresh)))
        lines += ['  %s%s' % ('НОВОЕ — ' if fresh else '', n) for n, fresh in notes]
    else:
        lines.append('Ручные таблицы (правила «Крафта», статы, самоцветы, флаконы): замечаний сборщика нет')
    return '\n'.join(lines)


# --- шаги ---------------------------------------------------------------------------------------------------------

def clear_stage(stage, folder):
    """Черновик — заново, кроме прежних карт деревьев (old-static: их кладёт --install перед первой установкой новой
    версии игры). В день выхода каталог собирают не раз (данные → расчёт ударов боссов → ещё раз): сравнение дерева и
    атласа (catalog/check_game.py --old-static) должно идти с картами прежней игры, а не с картами первой установки.
    Прежние карты другой версии игры (old-static/for.txt) — уходят."""
    stage = Path(stage)
    if not stage.exists():
        return
    try:
        building = stem((Path(folder) / 'version.txt').read_text(encoding='utf-8').strip())
    except OSError:
        building = None
    keep = stage / 'old-static'
    try:
        mine = (keep / 'for.txt').read_text(encoding='utf-8').strip()
    except OSError:
        mine = None
    for p in list(stage.iterdir()):
        if p.name == 'old-static' and building and mine == building:
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()


def run_tool(args, what):
    """Запуск сборщика или генератора: [python, -I, -X utf8, …]. Упал — отказ с концом вывода."""
    t = time.time()
    done = subprocess.run([sys.executable, '-I', '-X', 'utf8'] + [str(a) for a in args], capture_output=True,
                          text=True, encoding='utf-8', errors='replace')
    if done.returncode != 0:
        tail = '\n'.join((done.stdout + done.stderr).strip().splitlines()[-12:])
        raise Refused('%s упал (код %d) — вероятно, формат данных изменился:\n%s' % (what, done.returncode, tail))
    return done.stdout, time.time() - t


def set_game_version(appversion_path, game):
    """planner/appversion.py: GAME = версия игры, BUILD = 1 (правило номеров: новая версия игры — сборки с 1).
    Возвращает (было, стало) или None, если версия та же."""
    path = Path(appversion_path)
    text = path.read_bytes().decode('utf-8')
    m = re.search(r"^GAME = '([0-9.]+)'", text, re.M)
    if not m or not re.search(r'^BUILD = \d+', text, re.M):
        raise Refused('%s: не найдены строки GAME = … и BUILD = …' % path)
    if m.group(1) == game:
        return None
    text = re.sub(r"^GAME = '[0-9.]+'", "GAME = '%s'" % game, text, count=1, flags=re.M)
    text = re.sub(r'^BUILD = \d+', 'BUILD = 1', text, count=1, flags=re.M)
    path.write_bytes(text.encode('utf-8'))
    return m.group(1), game


def stage_tree(src, stage_static):
    """Файл дерева GGG -> копия в черновике: data.json и SOURCE-запись. Возвращает (данные, путь копии)."""
    data = json.loads(Path(src).read_text(encoding='utf-8'))
    found = check_tree(data)
    if found:
        raise Refused('Файл дерева не того формата:\n  ' + '\n  '.join(found))
    stage_static.mkdir(parents=True, exist_ok=True)
    dst = stage_static / 'ggg-data.json'
    if Path(src).resolve() != dst.resolve():
        shutil.copyfile(src, dst)
    return data, dst


def tree_source_note(path, url):
    body = Path(path).read_bytes()
    data = json.loads(body.decode('utf-8'))
    try:
        import treegeo
        links = len(treegeo.ggg_edges(data))
    except Exception:                                            # noqa: BLE001 — запись об источнике не должна падать
        links = len(data.get('edges') or [])
    return ('Path of Exile 2 passive skill tree data, published by Grinding Gear Games.\n'
            'Source: %s\nRepository: https://github.com/grindinggear/poe2-skilltree-export\nFetched: %s\n'
            'Size: %d bytes\nSHA-256: %s\nTree: %s, nodes: %d, edges: %d\n'
            % (url, time.strftime('%Y-%m-%d %H:%M'), len(body), hashlib.sha256(body).hexdigest(), data.get('tree'),
               len(data.get('nodes') or {}), links))


def prepare(args, root, timing):
    """Шаги 1–7: черновик и отчёт. Возвращает отчёт (словарь)."""
    sources_root = Path(args.sources) if args.sources else root / 'catalog' / 'sources'
    data_root = Path(args.old_catalog) if args.old_catalog else root / 'catalog' / 'data'
    static = Path(args.old_static) if args.old_static else root / 'planner' / 'static'
    stage = Path(args.stage) if args.stage else root / STAGE
    old_version = installed_version(data_root)
    # стоит ранний каталог: «прежняя версия» для защит «таблицы ещё не пересобраны» — полная, от которой он взят
    full_version = early_base(sources_root, old_version) or old_version
    early = getattr(args, 'early', None)
    t = time.time()
    if early:
        if args.expect and stem(early) != stem(args.expect):
            raise Refused('таблицы игры версии %s, а ждём %s' % (early, args.expect), NOT_YET)
        tables = Path(args.tables) if getattr(args, 'tables', None) else root / 'work' / 'dat' / early
        folder = make_early(sources_root, early, full_version, tables if tables.is_dir() else None)
        timing['early'] = time.time() - t
        took = early_parts(sources_root, folder.name)
        say('== РАННИЙ КАТАЛОГ: зоны, названия и тексты лога%s — из таблиц игры %s; %s — от %s' % (
            ''.join(', ' + w for k in sorted(took) if k in EARLY_PARTS for w in EARLY_PARTS[k]), early,
            early_old(took) or 'ничего', full_version))
    elif args.fetch:
        remote = remote_version()
        check_ready(remote, old_version, args.expect, getattr(args, 'allow_same', False))
        if stem(remote) != stem(full_version):
            probe_fresh(sources_root / full_version if full_version else None, getattr(args, 'allow_same', False))
        say('== выгрузка: версия %s — качаю исходные файлы в %s' % (remote, sources_root / remote))
        folder = build.fetch(sources_root, args.lang)
        timing['fetch'] = time.time() - t
    else:
        folder = build.current(sources_root)
        version = (folder / 'version.txt').read_text(encoding='utf-8').strip() if (folder / 'version.txt').is_file() else ''
        if args.expect and stem(version) != stem(args.expect):
            raise Refused('в источниках данные версии %s, а ждём %s' % (version or '?', args.expect), NOT_YET)
    say('== источники: %s' % folder)
    if not early:
        stale_guard(folder, sources_root, full_version, getattr(args, 'allow_same', False))
    # таблицы игры на языках и выжимка poe2db: нет — от прежней версии, только если так сказано
    old_sources = sources_root / old_version if old_version and (sources_root / old_version).is_dir() else None
    want = [p for p in ('dat', 'poe2db') if not (folder / p).is_dir()]
    asked = [p for p in (args.carry or '').split(',') if p]
    if want and old_sources is not None and old_sources.resolve() != folder.resolve():
        taken = carry(old_sources, folder, [p for p in want if p in asked])
        for p in taken:
            say('== ВЗЯТО ОТ ПРЕЖНЕЙ ВЕРСИИ %s: %s/ — %s' % (old_sources.name, p, CARRY_COST[p]))
        want = [p for p in want if p not in taken]
    if want:
        raise Refused('в источниках %s нет %s. Либо выгрузить их (dat — catalog/dat_fetch.py --dest <папка>/dat), '
                      'либо взять от прежней версии: --carry %s (%s)' % (
                          folder, ', '.join(p + '/' for p in want), ','.join(want),
                          '; '.join(CARRY_COST[p] for p in want)))
    t = time.time()
    found = check_sources(folder, args.lang) + check_dat(folder)
    timing['check'] = time.time() - t
    if found:
        raise Refused('Формат исходных данных изменился — сборщик каталога их не поймёт (%s):\n  %s'
                      % (folder, '\n  '.join(found)))
    say('== формат источников: как ждёт сборщик')
    clear_stage(stage, folder)
    (stage / 'data').mkdir(parents=True)
    out, timing['build'] = run_tool([HERE / 'build.py', '--sources', folder, '--out', stage / 'data', '--lang']
                                    + list(args.lang), 'сборщик каталога (catalog/build.py)')
    (stage / 'build.log').write_text(out, encoding='utf-8')
    new = gamedata.load(stage / 'data')
    old = gamedata.load(data_root)
    if new is None:
        raise Refused('каталог в черновике не читается программой (gamedata.load): %s' % (stage / 'data'))
    found = check_built(new, old)
    if found:
        raise Refused('Каталог собрался, но неполным:\n  ' + '\n  '.join(found))
    say('== каталог %s собран за %.0f с: %s' % (new['version'], timing['build'], stage / 'data' / new['version']))
    # дерево умений и атлас — в черновик, для сравнения и для проверки плана (catalog/check_game.py)
    old_tree = geo_nodes(static / 'tree.json')
    new_tree = None
    static_stage = stage / 'static'
    static_stage.mkdir(parents=True, exist_ok=True)
    tree_src = None
    if args.tree_fetch:
        t = time.time()
        body = build.download(TREE_URL)
        (static_stage / 'ggg-data.json').write_bytes(body)
        tree_src = static_stage / 'ggg-data.json'
        timing['tree_fetch'] = time.time() - t
        (static_stage / 'ggg-SOURCE.txt').write_text(tree_source_note(tree_src, TREE_URL), encoding='utf-8')
    elif args.tree:
        tree_src = Path(args.tree)
    if tree_src is not None:
        data, tree_src = stage_tree(tree_src, static_stage)
        if not (static_stage / 'ggg-SOURCE.txt').is_file():
            # Файл дерева с диска. Тот же файл, что уже стоит в проекте (SHA-256 в его записи), — запись об источнике
            # остаётся прежней: откуда и когда он скачан. Иначе в запись идёт только имя файла: путь папки — личное
            # (11.12.2026 путь черновой папки попал в treedata/ggg/SOURCE.txt, его поймала проверка выгрузки).
            have = root / 'treedata' / 'ggg' / 'SOURCE.txt'
            sha = hashlib.sha256(Path(tree_src).read_bytes()).hexdigest()
            kept = have.read_text(encoding='utf-8', errors='replace') if have.is_file() else ''
            note = kept if sha in kept else tree_source_note(tree_src, 'local file %s' % Path(str(args.tree)).name)
            (static_stage / 'ggg-SOURCE.txt').write_text(note, encoding='utf-8')
        _, timing['tree'] = run_tool([root / 'planner' / 'treegeo.py', tree_src, static_stage / 'tree.json',
                                      static_stage / 'treestats.json', sources_root], 'planner/treegeo.py')
        new_tree = geo_nodes(static_stage / 'tree.json')
        if not new_tree[0]:
            raise Refused('дерево в черновике пустое: %s' % (static_stage / 'tree.json'))
    _, timing['atlas'] = run_tool([root / 'planner' / 'atlasgeo.py', folder / 'Atlas.min.json',
                                   static_stage / 'atlas.json', static_stage / 'atlasstats.json',
                                   atlas_names(folder)], 'planner/atlasgeo.py')
    old_atlas = geo_nodes(static / 'atlas.json')[0]
    new_atlas = geo_nodes(static_stage / 'atlas.json')[0]
    rep = compare(old, new, old_tree, new_tree, old_atlas, new_atlas)
    rep['bossPart'] = boss_report(out, old, new)       # не «bosses»: под этим именем — боссы зон (compare)
    rep['damagePart'] = damage_report(out, old, new)
    rep['xpPart'] = xp_report(old, new, data_root)
    rep['zoneFlags'] = zone_flags_report(old, new, folder)
    rep['stage'] = str(stage)
    rep['sources'] = str(folder)
    rep['carried'] = sorted(p for p in ('dat', 'poe2db') if p in asked and (folder / p).is_dir()
                            and old_sources is not None and old_sources.resolve() != folder.resolve())
    if early:
        rep['early'] = {'patch': early, 'base': full_version, 'parts': early_parts(sources_root, folder.name)}
    rep['tree_file'] = str(tree_src) if tree_src else None
    rep['timing'] = timing
    return rep


def install(args, root, timing):
    """Ставит черновик: каталог, дерево и атлас страницы, файл GGG, номер версии программы."""
    stage = Path(args.stage) if args.stage else root / STAGE
    try:
        rep = json.loads((stage / 'report.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise Refused('черновика нет (%s): сначала refresh.py без --install' % stage)
    version = (stage / 'data' / 'current.txt').read_text(encoding='utf-8').strip()
    data_root = root / 'catalog' / 'data'
    was = installed_version(data_root)
    dst = data_root / version
    if dst.exists():
        if not args.force:
            raise Refused('%s уже есть — заменить: --force' % dst)
        shutil.rmtree(dst)
    t = time.time()
    shutil.copytree(stage / 'data' / version, dst)
    (data_root / 'current.txt').write_text(version + '\n', encoding='utf-8')
    say('== каталог поставлен: %s (current.txt -> %s)' % (dst, version))
    static = root / 'planner' / 'static'
    # прежние карты деревьев — в черновик: после установки с ними сравнивает catalog/check_game.py (--old-static)
    old_static = stage / 'old-static'
    old_static.mkdir(parents=True, exist_ok=True)
    for name in ('tree.json', 'atlas.json'):
        if (static / name).is_file() and not (old_static / name).is_file():
            shutil.copyfile(static / name, old_static / name)
    if not (old_static / 'for.txt').is_file():
        # для какой версии игры это «прежние» карты: повторная сборка той же версии их не тронет (clear_stage)
        (old_static / 'for.txt').write_text(stem(version) or '', encoding='utf-8')
    sources_root = Path(rep['sources']).parent
    tree_src = stage / 'static' / 'ggg-data.json'
    if tree_src.is_file():
        ggg = root / 'treedata' / 'ggg'
        ggg.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(tree_src, ggg / 'data.json')
        note = stage / 'static' / 'ggg-SOURCE.txt'
        if note.is_file():
            shutil.copyfile(note, ggg / 'SOURCE.txt')
        run_tool([root / 'planner' / 'treegeo.py', ggg / 'data.json', static / 'tree.json', static / 'treestats.json',
                  sources_root], 'planner/treegeo.py')
        say('== дерево умений: treedata/ggg/data.json, planner/static/tree.json, treestats*.json и treevalues.json')
    run_tool([root / 'planner' / 'atlasgeo.py', Path(rep['sources']) / 'Atlas.min.json', static / 'atlas.json',
              static / 'atlasstats.json', atlas_names(rep['sources'])], 'planner/atlasgeo.py')
    say('== атлас: planner/static/atlas.json и atlasstats*.json')
    game = stem(version)
    changed = set_game_version(root / 'planner' / 'appversion.py', game)
    if changed:
        say('== planner/appversion.py: GAME %s -> %s, BUILD = 1 (программа будет %s.1)' % (changed[0], changed[1], game))
    if version.endswith(EARLY):
        say('== это РАННИЙ каталог: %s — от %s; полные данные — потом обычным --fetch' % (
            early_old((rep.get('early') or {}).get('parts')) or 'ничего', (rep.get('early') or {}).get('base') or '?'))
    elif was and was.endswith(EARLY) and stem(was) == game:
        say('== каталог был ранним (%s): если сборка с ним уже ушла к игрокам, эта — новый номер: BUILD + 1 в '
            'planner/appversion.py' % was)
    timing['install'] = time.time() - t
    say('Дальше: справочник и план — catalog/check_game.py --old-catalog catalog/data/%s --old-static %s; картинки — '
        'catalog/fetch_icons.py --dry; тесты; сборка.' % (rep['version'][0], old_static))
    return {'installed': version, 'game': game, 'timing': timing}


def main(argv=None):
    ap = argparse.ArgumentParser(description='Данные новой версии игры одной командой (с проверками)')
    ap.add_argument('--fetch', action='store_true', help='скачать исходные файлы новой версии')
    ap.add_argument('--early', metavar='ВЕРСИЯ', help='ранний каталог: таблицы игры этой версии патча (catalog/dat_fetch.py) '
                                                     '+ прежняя полная версия выгрузки')
    ap.add_argument('--expect', help='какую версию игры ждём (1.0.0): в выгрузке другая — стоп с кодом 4')
    ap.add_argument('--sources', help='папка источников (по умолчанию catalog/sources)')
    ap.add_argument('--ee2-fetch', metavar='ВЕРСИЯ', help='скачать файлы Exiled Exchange 2 под эту версию патча в '
                                                         '<источники>/<версия>/ee2 и выйти (потом — --early)')
    ap.add_argument('--tables', help='с --early: папка всех таблиц игры этой версии патча (по умолчанию work/dat/<версия>, '
                                     'если есть): из неё — камни и аффиксы')
    ap.add_argument('--stage', help='папка черновика (по умолчанию work/gameday/stage)')
    ap.add_argument('--carry', help='взять от прежней версии, чего нет в новой: dat, poe2db (через запятую)')
    ap.add_argument('--tree', help='файл дерева GGG (data.json), уже скачанный')
    ap.add_argument('--tree-fetch', action='store_true', help='скачать файл дерева GGG (poe2-skilltree-export)')
    ap.add_argument('--allow-same', action='store_true', help='для репетиции: качать и ту же версию, что стоит')
    ap.add_argument('--install', action='store_true', help='поставить проверенный черновик')
    ap.add_argument('--force', action='store_true', help='с --install: заменить уже стоящую папку этой версии')
    ap.add_argument('--report', help='куда записать отчёт JSON (по умолчанию <черновик>/report.json)')
    ap.add_argument('--lang', nargs='*', default=['ru', 'en'])
    ap.add_argument('--root', help='папка проекта (для проверок)')
    ap.add_argument('--old-catalog', help='с чем сравнивать (по умолчанию catalog/data)')
    ap.add_argument('--old-static', help='где прежние tree.json и atlas.json (по умолчанию planner/static)')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    if args.early and (args.fetch or args.install):
        say('--early — отдельный путь: без --fetch и --install (поставить — потом, --install)')
        return USAGE
    root = Path(args.root).resolve() if args.root else HERE.parent
    timing = {}
    try:
        if getattr(args, 'ee2_fetch', None):
            sources_root = Path(args.sources) if args.sources else root / 'catalog' / 'sources'
            dest, count, total = fetch_ee2(sources_root, args.ee2_fetch, tuple(args.lang))
            say('== Exiled Exchange 2 под %s: файлов %d, %.1f МБ -> %s' % (args.ee2_fetch, count, total / 1e6, dest))
            return OK
        if args.install:
            res = install(args, root, timing)
            say(json.dumps(res, ensure_ascii=False))
            return OK
        rep = prepare(args, root, timing)
    except Refused as e:
        say('ОТКАЗ: %s' % e)
        return e.code
    except OSError as e:
        say('ОТКАЗ: не прочитан или не скачан файл: %s' % e)
        return REFUSED
    text = report_text(rep)
    say(text)
    path = Path(args.report) if args.report else Path(rep['stage']) / 'report.json'
    path.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding='utf-8')
    (Path(rep['stage']) / 'report.txt').write_text(text + '\n', encoding='utf-8')
    say('== отчёт: %s; время, с: %s' % (path, ', '.join('%s %.0f' % kv for kv in timing.items())))
    say('Поставить: python -I -X utf8 catalog/refresh.py --install%s' % (
        ' --stage %s' % rep['stage'] if args.stage else ''))
    return OK


if __name__ == '__main__':
    sys.exit(main())
