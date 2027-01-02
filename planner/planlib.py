# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Библиотека планов: в программе их несколько — свои и присланные другими.

Каждый план — своя папка в plans/: оглавление plan.json и части, которые оно называет (маршрут, билд;
planfiles). Имя папки — id плана: по нему герой привязан к плану (runs/plans.json) и его открывает
редактор (/admin?plan=…). Название плана — название его билда; id после создания плана не меняется.

Оглавление сверх прежнего (route, build, groups) держит:
  uid       — постоянная метка плана: с ней план уходит в файл и по ней узнаётся, когда приходит снова;
  received  — план прислан: {file — имя файла, at — когда добавлен, by: 'program' — пришёл вместе с программой}.
              Присланный сам не правится: правка ложится в копию, а он остаётся, каким его прислали, — поверх потом
              ляжет новая версия от автора;
  catalog   — план из каталога одобренных планов (plancat.py): {version — его версия в каталоге, author — {name, url?}
              из подписанного каталога, published — день версии, at — когда поставлен}. Имя автора берётся только
              из каталога: в файле плана его нет;
  from      — копия: {uid, title} плана, с которого её сделали.

Файл плана для обмена — один JSON: {"format": FORMAT, "version": 1 или 2, "uid", "title", "groups",
"route": текст файла маршрута, "build": текст файла билда}. Тексты идут как есть: у принятого плана файлы
такие же, как у автора, и правки со страницы ложатся в них так же, как у него. Байты файла (bundle_bytes) у одного
и того же плана всегда одни: по ним каталог планов узнаёт свою версию в библиотеке (bundle_sha).

Версия файла (file_version) — что нужно программе, чтобы его прочесть: 11 — у билда названа цель-самоцвет (слот jewels, её гнездо — place: программа до
неё слота для целей не знает); 10 — у билда назван раздел «Ищем» (seek: программа до него такого поля не знает); 8 — у билда есть места флаконов и оберегов (цели,
свои списки этапа «Флакон жизни», «Обереги», «Флакон маны» или их готовые статы и «Ячейки для оберегов»: flaskplaces —
их читает программа с задания 2 работы «Флаконы и обереги»); 7 — билд ссылается на свойство игры прямо, без
записи своего стата (свойство — стат программы, gamedata.with_stats; программа до этого такого стата не знает); 6 —
слотов в файле нет, а цели стоят в местах игры (places); 4 — у этапа свой список статов для самоцветов
(slotStats.jewels: слот самоцветов, jewels.py — его читает программа с куска 2 работы «Самоцветы»); 3 — у умения
билда названо, сколько духа оно
занимает (spiritCost), или сколько приспешников призывает (minions) — их читает программа с 0.5.5.39 (limits.py); 2 — у
билда этапы нового вида (с 0.5.5.37: список статов группами, свои списки слотов, buildstage); программа до этого на таком
файле скажет «файл плана новее программы: обновите программу», а не замечание о полях. Иначе 1 — его читают все.
Принимаются 1–11 (NEWEST).
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import time
from pathlib import Path

import buildplan
import datafile
import faults
import flaskplaces
import gamedata
import ladders
import planfiles
import planguard
from i18n import Raw, tr

FORMAT = 'poe2-runbook-plan'
NEWEST = 11     # самая новая версия файла плана, которую программа читает (file_version)
FIELDS_3 = ('spiritCost', 'minions')    # поля умения, которые читает программа с 0.5.5.39: с ними файл плана — версии 3
MANIFEST = 'plan.json'
ROUTE, BUILD = 'route.json', 'build.json'      # части плана, который программа пишет сама (копия, присланный)
# Шаблон кампании идёт с программой (knowledge/campaign.json, как справочник игры: одна версия на версию игры): маршрут
# только из того, что задаёт игра, — основа плана, созданного не с чужого плана. Его группы целей — как у первого плана.
TEMPLATE = 'campaign.json'
TEMPLATE_GROUPS = ['Навыки', 'Уровень', 'Восхождение', 'Награды', 'Задания', 'Механики', 'Тайники', 'Лагеря', 'Ресурсы', 'Прочее']
RE_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
MAX_TEXT = 2 * 1024 * 1024                     # часть плана в файле для обмена — не больше

# Русские буквы латиницей: из названия «Ведьма на хаосе» выходит id «vedma-na-khaose».
_LAT = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя',
                ['a', 'b', 'v', 'g', 'd', 'e', 'e', 'zh', 'z', 'i', 'y', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't',
                 'u', 'f', 'kh', 'ts', 'ch', 'sh', 'shch', '', 'y', '', 'e', 'yu', 'ya']))


# имена устройств Windows: папкой с таким именем Windows не пользуется как обычной
DEVICES = frozenset(['con', 'prn', 'aux', 'nul'] + ['com%d' % i for i in range(10)] + ['lpt%d' % i for i in range(10)])


def slug(title):
    """id плана из его названия: латиница, цифры и дефисы («HC SSF · DoV» -> «hc-ssf-dov»); имя устройства Windows
    («CON», «nul») получает приставку -plan."""
    s = ''.join(_LAT.get(c, c) for c in str(title or '').lower())
    s = re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:48].strip('-')
    return (s + '-plan' if s in DEVICES else s) or 'plan'


def free_id(root, base):
    """Свободное имя папки плана: base, base-2, base-3…"""
    root, base = Path(root), slug(base)
    pid, n = base, 1
    while (root / pid).exists():
        n += 1
        pid = '%s-%d' % (base, n)
    return pid


def new_uid():
    return secrets.token_hex(6)


def stamp_text(now=None):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now))


def manifest_path(root, pid):
    """Оглавление плана pid или None, если такого id быть не может (имя папки — только RE_ID)."""
    if not isinstance(pid, str) or not RE_ID.fullmatch(pid):
        return None
    return Path(root) / pid / MANIFEST


def scan(root, busy=False):
    """Планы библиотеки: [{id, path — оглавление, manifest}] по id. Папка без оглавления плана — не план. Оглавление, которое сейчас держит
    другая программа, — с busy: план есть, manifest — None, error — что ответила Windows; без него такого плана здесь нет."""
    out = []
    try:
        names = sorted(p.name for p in Path(root).iterdir() if p.is_dir())
    except OSError:
        return out
    for name in names:
        path = manifest_path(root, name)
        if path is None:
            continue
        try:
            raw = json.loads(path.read_text(encoding='utf-8-sig'))
        except (FileNotFoundError, ValueError):
            continue
        except OSError as e:
            if busy:
                out.append({'id': name, 'path': path, 'manifest': None, 'error': e})
            continue
        if planfiles.is_manifest(raw):
            out.append({'id': name, 'path': path, 'manifest': raw})
    return out


def find(root, pid):
    """План pid: {id, path, manifest}. Нет его или его оглавление записано не так — ValueError, занято — OSError."""
    path = manifest_path(root, pid)
    if path is None or not path.is_file():
        raise ValueError(tr('плана «%s» нет') % pid)
    rec = next((r for r in scan(root, busy=True) if r['id'] == pid), None)
    if rec is None:
        raise ValueError(tr('план «%s» не читается') % pid)
    if rec['manifest'] is None:
        raise rec['error']
    return rec


def project_plans(project):
    """Настоящие планы проекта — для проверок, что программа читает и пишет их файлы знак в знак: [(оглавление, {часть:
    файл})] всех планов библиотеки (plans/<id>/) и прежнего единственного плана (plan.json в корне), если он ещё есть.
    План без маршрута или билда не входит."""
    project = Path(project)
    paths = [rec['path'] for rec in scan(project / 'plans')]
    if (project / MANIFEST).is_file():
        paths.append(project / MANIFEST)
    out = []
    for path in paths:
        try:
            raw = json.loads(path.read_text(encoding='utf-8-sig'))
            parts = planfiles.part_paths(path, raw) if planfiles.is_manifest(raw) else {}
        except (OSError, ValueError):
            continue
        if set(parts) == {'route', 'build'} and all(p.is_file() for p in parts.values()):
            out.append((path, parts))
    return out

def stamp(rec):
    """Отметка плана (запись scan): время его оглавления и частей. Изменилась — строка плана в списке читается заново."""
    try:
        parts = planfiles.part_paths(rec['path'], rec['manifest'])
    except ValueError:
        parts = {}
    times = []
    for path in [rec['path']] + [parts[k] for k in sorted(parts)]:
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            times.append(None)
    return tuple(times)


def catalog_record(raw):
    """Запись каталога в оглавлении плана (catalog), какой её можно показать: {version, author {name, url?},
    published?, at?}; нет её или она не такая — None."""
    if not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] < 1:
        return None
    who = raw.get('author') if isinstance(raw.get('author'), dict) else {}
    name = who.get('name') if isinstance(who.get('name'), str) else ''
    name = planguard.RE_BAD.sub('', ' '.join(name.split()))[:80]
    if not name:
        return None
    author = {'name': name}
    url = who.get('url')
    if isinstance(url, str) and re.fullmatch(r'https?://[!#-~]{1,2040}', url) and '@' not in url.split('/')[2]:
        author['url'] = url
    out = {'version': raw['version'], 'author': author}
    for k in ('published', 'at'):
        if isinstance(raw.get(k), str) and re.fullmatch(r'[0-9: -]{10,19}', raw[k]):
            out[k] = raw[k]
    return out


def summary(rec, build_text=None):
    """Что о плане видно в списке: {id, title, cls — класс героя билда (имя из данных игры), uid,
    received, from, catalog}. Название — из билда (build_text — его текст, если он уже прочитан); нет его — id. Файл билда занят — OSError: имя
    папки за название плана не выдаётся."""
    m = rec['manifest']
    build = {}
    try:
        if build_text is None:
            build_text = planfiles.part_paths(rec['path'], m)['build'].read_text(encoding='utf-8-sig')
        build = json.loads(build_text)
    except (FileNotFoundError, KeyError, ValueError):
        pass
    build = build if isinstance(build, dict) else {}
    title = build.get('title') if isinstance(build.get('title'), str) else ''
    hero = build.get('hero') if isinstance(build.get('hero'), dict) else {}
    cls = hero.get('class') if isinstance(hero.get('class'), str) else None
    out = {'id': rec['id'], 'title': title.strip() or rec['id'], 'cls': cls,
           'uid': m.get('uid') if isinstance(m.get('uid'), str) else None}
    if isinstance(m.get('received'), dict):
        out['received'] = {k: m['received'][k] for k in ('file', 'at', 'by') if isinstance(m['received'].get(k), str)}
    if isinstance(m.get('from'), dict):
        out['from'] = {k: m['from'][k] for k in ('uid', 'title', 'take', 'template') if isinstance(m['from'].get(k), str)}
    cat = catalog_record(m.get('catalog'))
    if cat:
        out['catalog'] = cat
    return out


def write_manifest(path, manifest):
    """Оглавление плана — по ключу на строку, как его пишут руками."""
    order = ['version', 'uid', 'route', 'build', 'groups', 'received', 'catalog', 'from']
    keys = [k for k in order if k in manifest] + [k for k in manifest if k not in order]
    body = ',\n'.join('  %s: %s' % (json.dumps(k, ensure_ascii=False), json.dumps(manifest[k], ensure_ascii=False))
                      for k in keys)
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes(('{\n%s\n}\n' % body).encode('utf-8'))
    os.replace(tmp, path)


def _parts_text(path, manifest):
    """Тексты частей плана как они лежат на диске: (маршрут, билд). Нет части — ValueError."""
    paths = planfiles.part_paths(path, manifest)
    if set(paths) != {'route', 'build'}:
        raise ValueError(tr('у плана нет маршрута или билда'))
    return buildplan.read_text(paths['route'])[0], buildplan.read_text(paths['build'])[0]


def inside(root, path):
    """Путь path — внутри папки библиотеки root (оба разворачиваются: ссылка и «..» наружу не выведут). Нет —
    ValueError: библиотека пишет только в свои папки."""
    top, path = Path(root).resolve(), Path(path).resolve()
    if top == path or top not in path.parents:
        raise ValueError(tr('запись вне папки библиотеки планов не делается'))
    return path


def _make(root, pid, route_text, build_text, manifest):
    """Новая папка плана: части и оглавление. Не вышло — папки нет."""
    if not RE_ID.fullmatch(pid):
        raise ValueError(tr('плана «%s» нет') % '?')
    folder = inside(root, Path(root) / pid)
    folder.mkdir(parents=True)
    try:
        for name, text in ((ROUTE, route_text), (BUILD, build_text)):
            (folder / name).write_bytes(text.encode('utf-8'))
        write_manifest(folder / MANIFEST, dict({'version': 2, 'uid': manifest.get('uid') or new_uid(),
                                                'route': ROUTE, 'build': BUILD}, **manifest))
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return pid


def copy(root, src, title=None):
    """Копия плана src под названием title (нет — «<название> · копия»): новая папка, новая метка,
    from — с какого плана. Копия присланного — уже своя. Возвращает id копии."""
    rec = find(root, src)
    route_text, build_text = _parts_text(rec['path'], rec['manifest'])
    info = summary(rec, build_text)
    name = str((title or '').strip() or tr('%s · копия') % info['title'])[:120]
    build_text = buildplan.render_sections(build_text, {'title': name})
    m = rec['manifest']
    keep = {k: m[k] for k in ('groups',) if isinstance(m.get(k), list)}
    return _make(root, free_id(root, name), route_text, build_text,
                 dict(keep, uid=new_uid(), **{'from': {'uid': info['uid'] or '', 'title': info['title'], 'take': 'all'}}))


def empty_build(title, route_id):
    """Текст пустого билда нового плана: название и маршрут, без героя, слотов, этапов и целей. Разделы на своих местах
    и в том виде, в каком их пишет сама страница (пустые слоты и этапы — в одну строку, цели — открытым списком):
    запись раздела, в котором ничего не изменилось, оставляет файл знак в знак."""
    dump = lambda x: json.dumps(x, ensure_ascii=False)     # noqa: E731
    return ('{\n  "version": %d,\n  "title": %s,\n  "routeId": %s,\n  "hero": {},\n'
            '  "slots": [],\n  "stages": [],\n  "goals": [\n  ]\n}\n') % (ladders.GEMS_BY_PLAN, dump(title), dump(route_id))


def route_only(text):
    """Маршрут плана для нового плана с пустым билдом: то, что в маршруте ссылается на цели билда (у цели шага —
    «даёт цель билда», grantedBy), уходит. Остальное — знак в знак."""
    data = json.loads(text)
    goals = data.get('goals') or []
    clean = [{k: v for k, v in g.items() if k != 'grantedBy'} if isinstance(g, dict) else g for g in goals]
    return text if clean == goals else buildplan.splice_goals(text, clean)


def create(root, title, route_text, build_text, groups=None, origin=None):
    """Новый свой план: папка по названию, части — эти тексты, оглавление с новой меткой; origin — на основе чего
    (from). Возвращает id."""
    manifest = {'uid': new_uid()}
    if groups:
        manifest['groups'] = list(groups)
    if origin:
        manifest['from'] = origin
    return _make(root, free_id(root, title), route_text, build_text, manifest)


_READY = []        # готовые статы программы (ready_stats): прочитанные один раз


def ready_stats():
    """id готовых статов программы — таблица статов её каталога (catalog/data/<версия из current.txt>/stats.json): у
    собранной программы каталог лежит в её папке (sys._MEIPASS), у исходников — в папке проекта. Не прочитан — None; занят
    другой программой — тоже, но прочтётся при следующем обращении (datafile)."""
    if not _READY:
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent)) / 'catalog' / 'data'
        version, sure = datafile.read(root / 'current.txt', lambda body: body.decode('utf-8').strip())
        if version:
            table, sure = datafile.read(root / version / 'stats.json', lambda body: datafile.plain(body).get('stats'))
        if not sure:
            return None
        _READY.append(frozenset(table) if version and isinstance(table, dict) else None)
    return _READY[0]


def file_version(build_text, ready=None):
    """Версия файла плана по тексту билда: 11 — цель-самоцвет (слот jewels); 10 — раздел «Ищем» (seek); 9 — место «Монеты» Убийцы (цели-монеты, свой список этапа для монет); 8 — места
    флаконов и оберегов (цели, свои списки, их статы); 7 — билд ссылается
    на стат, которого нет ни среди готовых статов программы
    (ready; не названы — ready_stats), ни в своих статах билда (statDefs): это свойство игры, стат программы с этой
    сборки (gamedata.with_stats), — прежняя программа такого стата не знает (номер выше 6: программа 0.5.5.139 читает
    файлы до 6); 6 — слотов в файле нет, а цели стоят в местах игры (places); 4 — у этапа свой список статов для
    самоцветов (slotStats.jewels: слота самоцветов старая программа не знает), 3 — у умения названа цена духа или число
    приспешников (FIELDS_3: их читает программа с 0.5.5.39), 2 — этапы нового вида (у этапа список статов группами или
    свои списки слотов: их читает программа с 0.5.5.37), иначе 1. Билд не читается — 1 (ответит проверка при приёме)."""
    try:
        data = json.loads(build_text)
        stages = data.get('stages') or []
        goals = data.get('goals') or []
    except (ValueError, AttributeError, TypeError):
        return 1
    if isinstance(goals, list) and any(isinstance(g, dict) and g.get('slot') == 'jewels' for g in goals):
        return 11
    if isinstance(data.get('seek'), list) and data['seek']:
        return 10
    # 9 — место «Монеты» (работа «Монеты Просперо»): цели в нём и свой список этапа для монет; программа до этой версии места
    # не знает — цель в нём была бы «нет слота», а список — ничей
    if ((isinstance(goals, list) and any(isinstance(g, dict) and g.get('slot') == 'coins' for g in goals))
            or (isinstance(stages, list) and any(isinstance(st, dict) and isinstance(st.get('slotStats'), dict)
                                                 and 'coins' in st['slotStats'] for st in stages))):
        return 9
    # 8 — места флаконов и оберегов: цели в них, свои списки этапа, их готовые статы (программа до задания 2 работы «Флаконы и
    # обереги» этих мест не знает: цель в них — «нет слота»)
    flask_stats = set(flaskplaces.READY_IDS) | {flaskplaces.CELLS}
    if ((isinstance(goals, list) and any(isinstance(g, dict) and g.get('slot') in flaskplaces.IDS for g in goals))
            or (isinstance(stages, list) and any(isinstance(st, dict) and isinstance(st.get('slotStats'), dict)
                                                 and set(st['slotStats']) & set(flaskplaces.IDS) for st in stages))
            or any(sid in flask_stats for sid in gamedata.stat_refs(data))):
        return 8
    ready = ready_stats() if ready is None else ready
    if ready is not None:
        own = {d.get('id') for d in data.get('statDefs') or [] if isinstance(d, dict)} if isinstance(data.get('statDefs'), list) else set()
        if any(sid not in ready and sid not in own for sid in gamedata.stat_refs(data)):
            return 7
    # 6 — слотов в файле нет, а цели стоят в местах игры (places): программа до этой версии слотов не выводит
    if (isinstance(goals, list) and any(isinstance(g, dict) and g.get('slot') for g in goals)
            and not (isinstance(data.get('slots'), list) and data['slots'])):
        return 6
    if not isinstance(stages, list):
        if isinstance(goals, list) and any(isinstance(g, dict) and any(k in g for k in FIELDS_3) for g in goals):
            return 3
        return 1
    if any(isinstance(st, dict) and isinstance(st.get('slotStats'), dict) and 'jewels' in st['slotStats'] for st in stages):
        return 4
    if isinstance(goals, list) and any(isinstance(g, dict) and any(k in g for k in FIELDS_3) for g in goals):
        return 3
    new = any(isinstance(st, dict) and (isinstance(st.get('stats'), dict) or st.get('slotStats') is not None)
              for st in stages)
    return 2 if new else 1


def bundle(root, pid):
    """Файл плана pid для обмена (словарь FORMAT)."""
    rec = find(root, pid)
    route_text, build_text = _parts_text(rec['path'], rec['manifest'])
    info = summary(rec, build_text)
    m = rec['manifest']
    return {'format': FORMAT, 'version': file_version(build_text), 'uid': info['uid'] or '', 'title': info['title'],
            'groups': m.get('groups') if isinstance(m.get('groups'), list) else [],
            'route': route_text, 'build': build_text}


def bundle_bytes(data):
    """Байты файла плана для обмена (словарь FORMAT): JSON с отступом в один знак, буквы как есть. Одни на один план:
    так файл пишут программа («Скачать файл плана») и инструмент одобрения (release/plans.py)."""
    return json.dumps(data, ensure_ascii=False, indent=1).encode('utf-8')


def bundle_sha(root, pid):
    """SHA-256 файла плана pid для обмена (bundle_bytes) — как у файла этой версии в каталоге планов; плана нет —
    None."""
    try:
        return hashlib.sha256(bundle_bytes(bundle(root, pid))).hexdigest()
    except (OSError, ValueError):
        return None


def set_catalog(root, pid, record):
    """Записывает в оглавление плана pid его запись каталога (catalog_record): версию и автора из подписанного
    каталога. План не в библиотеке — ValueError."""
    if catalog_record(record) is None:
        raise ValueError(tr('плана «%s» нет') % pid)
    rec = find(root, pid)
    path = rec['path']
    inside(root, path)
    m = dict(rec['manifest'], catalog=record)
    write_manifest(path, m)
    return pid


def parse_bundle(data):
    """Проверяет присланный файл плана: (текст маршрута, текст билда, сведения {uid, title, groups}).
    Не файл плана или в нём что-то не так — ValueError со словами для игрока. Файл с чужой машины: каждое поле
    маршрута и билда — того вида, что пишет сама программа (planguard), иначе план не принимается."""
    if not isinstance(data, dict) or data.get('format') != FORMAT:
        raise ValueError(tr('это не файл плана'))
    if isinstance(data.get('version'), bool) or not isinstance(data.get('version'), int) or data['version'] > NEWEST:
        raise ValueError(tr('файл плана новее программы: обновите программу'))
    texts, parsed = {}, {}
    for part, word in (('route', tr('маршрут')), ('build', tr('билд'))):
        text = data.get(part)
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
            raise ValueError(tr('в файле плана нет части «%s»') % word)
        try:
            obj = planguard.loads(text, word)
        except planguard.Refused:
            raise
        except ValueError as e:
            raise ValueError(tr('часть «%s» файла плана не читается: %s') % (word, faults.why(e, 'plan file, part %s' % part)))
        if not isinstance(obj, dict):
            raise ValueError(tr('часть «%s» файла плана записана не так') % word)
        texts[part], parsed[part] = text, obj
    groups = data.get('groups') if data.get('groups') is not None else []
    title = data.get('title') if data.get('title') is not None else ''
    found = planguard.problems(parsed['route'], parsed['build'], groups)
    out = []
    planguard.text(200)(title, 'title', out)
    found += [tr('файл плана, %s: %s') % (place, planguard.word(k, args)) for place, k, args in out]
    if found:
        raise planguard.Refused(planguard.verdict(found))
    uid = data.get('uid') if isinstance(data.get('uid'), str) and re.fullmatch(r'[0-9a-z]{1,40}', data['uid']) else ''
    return texts['route'], texts['build'], {'uid': uid, 'title': title.strip()[:120], 'groups': list(groups)}


def _file_name(name):
    """Имя присланного файла для списка планов: без папок, управляющих и невидимых знаков, не длиннее 120."""
    name = (name if isinstance(name, str) else '').replace('\\', '/').rsplit('/', 1)[-1]
    return planguard.RE_BAD.sub('', re.sub(r'[\x00-\x1f]', '', name))[:120]


def add(root, data, file_name='', now=None, uid=None, extra=None):
    """Присланный план — в библиотеку: новая папка с пометкой received. uid — своя метка вместо метки
    файла (план добавляют отдельно от того, что у игрока уже есть). extra — что ещё записать в оглавление (catalog —
    план из каталога; received с by — план, пришедший с программой). Возвращает id."""
    route_text, build_text, meta = parse_bundle(data)
    own = json.loads(build_text).get('title')
    title = meta['title'] or (own if isinstance(own, str) else '')
    manifest = {'uid': uid or meta['uid'] or new_uid(), 'received': {'file': _file_name(file_name), 'at': stamp_text(now)}}
    if meta['groups']:
        manifest['groups'] = meta['groups']
    manifest.update(extra or {})
    return _make(root, free_id(root, title or 'plan'), route_text, build_text, manifest)


def same(root, data):
    """План библиотеки с той же меткой, что у присланного файла: {id, title, received} или None. Оглавление плана занято, и чья у него метка, не
    узнать — OSError: тот же план второй раз не ставится."""
    try:
        uid = parse_bundle(data)[2]['uid']
    except ValueError:
        return None
    if not uid:
        return None
    lib = scan(root, busy=True)
    for rec in lib:
        if rec['manifest'] is not None and rec['manifest'].get('uid') == uid:
            return summary(rec)
    for rec in lib:
        if rec['manifest'] is None:
            raise rec['error']
    return None


def replace(root, pid, data, file_name='', now=None, backup_dir=None, extra=None):
    """Новая версия присланного плана pid из файла: части переписываются (прежние — в backup_dir),
    папка, id и метка остаются — герои, которые по нему идут, идут дальше по новой версии. extra — что ещё записать
    в оглавление (catalog — версия из каталога)."""
    route_text, build_text, meta = parse_bundle(data)
    rec = find(root, pid)
    path, m = rec['path'], dict(rec['manifest'])
    if not isinstance(m.get('received'), dict):
        raise ValueError(tr('план «%s» — ваш: присланный файл его не заменяет') % Raw(summary(rec)['title']))
    paths = planfiles.part_paths(path, m)
    if set(paths) != {'route', 'build'}:
        raise ValueError(tr('у плана нет маршрута или билда'))
    for target in [path] + list(paths.values()):
        inside(root, target)
    for part, text in (('route', route_text), ('build', build_text)):
        buildplan.write_text(paths[part], text, False, backup_dir, part, now)
    m['received'] = {'file': _file_name(file_name), 'at': stamp_text(now)}
    if meta['groups']:
        m['groups'] = meta['groups']
    m.pop('catalog', None)                  # прежняя запись каталога — только если новая версия тоже оттуда (extra)
    m.update(extra or {})
    write_manifest(path, m)
    return pid


def files(root, pid):
    """Файлы плана pid, какими они лежат: [(путь, байты)] — оглавление, маршрут, билд. Снимок перед установкой новой версии."""
    rec = find(root, pid)
    paths = [rec['path']] + list(planfiles.part_paths(rec['path'], rec['manifest']).values())
    for p in paths:
        inside(root, p)
    return [(p, p.read_bytes()) for p in paths]


def put_back(kept):
    """Возвращает план к снимку kept (files): новая версия не встала или не читается. Байты — те же, приём плана
    (parse_bundle) их заново не судит: эта версия уже стояла. Файл, который не изменился, не трогает; не дался один —
    возвращает остальные, а потом говорит о нём (OSError)."""
    refused = None
    for path, raw in kept:
        tmp = path.with_name(path.name + '.tmp')
        try:
            if not path.is_file() or path.read_bytes() != raw:
                tmp.write_bytes(raw)
                os.replace(tmp, path)
            tmp.unlink(missing_ok=True)         # файл новой версии, который не встал на место
        except OSError as e:
            refused = refused or e
    if refused is not None:
        raise refused


def remove(root, pid, trash, now=None):
    """Убирает план из библиотеки: папка уходит в trash (<id>-<время>), назад её можно вернуть руками."""
    path = manifest_path(root, pid)
    if path is None or not path.is_file():
        raise ValueError(tr('плана «%s» нет') % pid)
    trash = Path(trash)
    trash.mkdir(parents=True, exist_ok=True)
    name = '%s-%s' % (pid, time.strftime('%Y%m%d-%H%M%S', time.localtime(now)))
    dest, n = trash / name, 1
    while dest.exists():        # план с тем же id убрали в ту же секунду: move положил бы этот внутрь прежнего, а третий — отказ
        n += 1
        dest = trash / ('%s-%d' % (name, n))
    shutil.move(str(path.parent), str(dest))
    return dest


def adopt(plan_path, root):
    """Прежний единственный план (оглавление вне библиотеки, например plan.json в корне проекта) переезжает
    в библиотеку: папка по его названию, части — route.json и build.json (файлы переносятся, не копируются),
    оглавление получает метку; прежнее оглавление и опустевшие папки частей уходят. Возвращает id."""
    plan_path = Path(plan_path)
    raw = json.loads(plan_path.read_text(encoding='utf-8-sig'))
    if not planfiles.is_manifest(raw):
        raise ValueError(tr('%s — не оглавление плана') % plan_path.name)
    paths = planfiles.part_paths(plan_path, raw)
    if set(paths) != {'route', 'build'}:
        raise ValueError(tr('у плана нет маршрута или билда'))
    build = json.loads(paths['build'].read_text(encoding='utf-8-sig'))
    pid = free_id(root, build.get('title') if isinstance(build.get('title'), str) else 'plan')
    folder = Path(root) / pid
    folder.mkdir(parents=True)
    os.replace(paths['route'], folder / ROUTE)
    os.replace(paths['build'], folder / BUILD)
    manifest = {k: v for k, v in raw.items() if k not in ('route', 'build', 'profile')}
    manifest.update({'version': raw.get('version', 2), 'uid': raw.get('uid') or new_uid(), 'route': ROUTE, 'build': BUILD})
    write_manifest(folder / MANIFEST, manifest)
    plan_path.unlink()
    for part in paths.values():
        try:
            part.parent.rmdir()          # только пустая
        except OSError:
            pass
    return pid
