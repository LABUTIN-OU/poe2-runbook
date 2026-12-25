# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""План из комплекта, шаблон кампании и справочник игры — против данных новой версии игры.

Программа сама таких проверок не делает: шаг на зоне, которой в игре больше нет, просто никогда не наступит, камень,
которого нет, останется словами — и никто об этом не скажет. Здесь — список того и другого:

  ОПОРНЫЕ КОДЫ ПРОГРАММЫ — зона, с которой начинается каждый новый герой (core.START_ZONE: по ней программа видит
    новый забег), и город карт (core.is_endgame: с него атлас и этапы карт): нет их — программа «слепнет».
  БОЛЬШЕ НЕТ В ИГРЕ — что план, шаблон или справочник называют, а данных игры этого нет:
    шаги маршрута (шаблон knowledge/campaign.json и маршрут каждого плана) на зонах, которых нет (zone, also, touch);
    записи справочника (knowledge/landmarks.json) на таких зонах, их реплики (коды строк лога) и награды (коды свойств);
    цели плана: камни умений и поддержки, базы и уникальные предметы (было в прежних данных, в новых нет), реплики,
    статы; узлы версий дерева, атласа и восхождения и узлы целей (node); класс и восхождение героя; классы предметов
    слотов; семейства аффиксов путевых камней в knowledge/waystones.json. Узел, который игра заменила другим
    (planner/oldnodes.py), программа переводит сама — он не в счёт.
  ЗОНЫ С ОДНИМ НАЗВАНИЕМ — справочник knowledge/area-variants.json (какая из зон с одним названием мирная, какая боевая,
    какой в прохождении нет): его коды, которых в игре больше нет, и зоны сюжета с общим названием без вида в нём.
  ПРАВИЛА РУК — класс предмета, который держат в руках (метки баз), без правила рук (catalog/extra/hands.json): новый
    класс игры — программа о нём скажет «правила рук нет — проверьте в игре»; и правила, которые с данными не сошлись.
  НАПРАВЛЕНИЯ СВОЙСТВ — свойство строки аффикса, о котором не записано, «больше» или «меньше» лучше герою
    (catalog/extra/stat-ways.json): без записи программа считает «больше — лучше» — прочитать его строку и внести.
  САМОЦВЕТЫ — правила самоцветов (catalog/extra/jewels.json): строка жидкой эмоции, которой не нашлось среди свойств
    игры, средство или катализатор, которого нет в таблице предметов, правило без источника.
  ФЛАКОНЫ — флаконы и обереги (catalog/extra/flasks.json и таблицы игры): правило класса без источника, узел дерева с
    ячейкой оберега, которого в игре больше нет, базы флаконов без своих чисел (таблиц Flasks … не было при сборке).
  НОВОЕ — что в игре появилось, а шаблона и справочника ещё нет: зоны кампании без шага шаблона, боссы новых зон без
    записи справочника, новые классы и восхождения (сравнение с прежними данными, --old-catalog / --old-static).

    python -I -X utf8 catalog/check_game.py [--catalog work/gameday/stage/data --static work/gameday/stage/static]
                                            [--old-catalog catalog/data/<прежняя версия> --old-static
                                             work/gameday/stage/old-static] [--plans plans]
                                            [--json отчёт.json] [--stamp]
По умолчанию проверяется то, что стоит (catalog/data, planner/static) — после catalog/refresh.py --install; или черновик
до установки (--catalog, --static). --stamp — записать версию данных в справочник (поле game knowledge/landmarks.json:
без неё программа говорит «Справочник игры составлен для версии …»), только если к справочнику замечаний нет.
Коды выхода: 0 — в игре есть всё, что названо; 1 — чего-то нет (список выше); 2 — неверный вызов или нет данных.
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'planner'))
import core  # noqa: E402
import gamedata  # noqa: E402
import landmarks as marks_mod  # noqa: E402
import oldclasses  # noqa: E402
import oldnodes  # noqa: E402
import statways  # noqa: E402
import treeplan  # noqa: E402

RE_ENDGAME = re.compile(r'^(G_Endgame|Map)', re.I)


def say(text=''):
    print(text, flush=True)


# --- данные игры ----------------------------------------------------------------------------------------------------

def read_geo(path):
    """Файл карты дерева страницы (tree.json, atlas.json, ascendancy.json): {ids, names: {id: название}, classes: {класс:
    [вознес.]}} или None, если файла нет."""
    try:
        geo = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    names = {n[0]: (n[4] if len(n) > 4 else '') for n in geo.get('nodes') or [] if isinstance(n, list) and n}
    classes = {}
    for c in geo.get('classes') or []:
        if isinstance(c, dict) and c.get('id'):
            classes[c['id']] = sorted({a.get('name') for a in c.get('ascendancies') or [] if a.get('name')} |
                                      {a.get('id') for a in c.get('ascendancies') or [] if a.get('id')})
    anoint = set(((geo.get('anoint') or {}).get('nodes') or {}))
    return {'ids': set(names) | anoint, 'names': names, 'classes': classes}


def read_plan_trees(static_dir):
    """Карты деревьев, как их читает сама программа (treeplan.load_geo), — для узлов, которые обновление заменило
    (planner/oldnodes.py): {раздел билда: данные}; файла нет — раздела нет."""
    out = {}
    for key in oldnodes.SECTIONS if static_dir else ():
        try:
            out[key] = treeplan.load_geo(Path(static_dir) / (key + '.json'))
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
    return out


def load_catalog(path):
    """Каталог из папки данных (catalog/data: версию называет current.txt) или из папки одной версии
    (catalog/data/0.5.5.10 — в ней meta.json): так прежние данные называют после установки новых."""
    path = Path(path)
    if (path / 'meta.json').is_file() and not (path / 'current.txt').is_file():
        with tempfile.TemporaryDirectory() as tmp:
            # gamedata.load берёт папку версии по имени из current.txt; полный путь в нём — папка берётся как есть
            (Path(tmp) / 'current.txt').write_text(str(path.resolve()), encoding='utf-8')
            return gamedata.load(tmp)
    return gamedata.load(path)


def world(catalog_root, static_dir):
    """Что знает игра этой версии: зоны, имена камней, баз, уникальных, коды реплик и свойств, узлы деревьев."""
    cat = load_catalog(catalog_root)
    if cat is None:
        return None
    say_codes, stat_codes = set(), set()
    for lang in ('en', 'ru'):
        pack = gamedata.log_pack(cat, lang) or {}
        say_codes |= set(pack.get('say') or {})
        stat_codes |= set(pack.get('stat') or {})
    stat_ids = set(((cat.get('stats') or {}).get('stats') or {}))
    # классы, которые держат в руках (у всех баз класса метка руки): у каталога без правил рук — чтобы назвать их все
    by = {}
    for b in (cat.get('bases') or {}).values():
        if b.get('class'):
            by.setdefault(b['class'], []).append(set(b.get('tags') or ()))
    held = {c for c, sets in by.items() if all(s & {'onehand', 'twohand', 'shield', 'focus', 'quiver'} for s in sets)}
    return {
        'hands': cat.get('hands') or {}, 'held': held,
        'jewels': cat.get('jewels') or {}, 'jewelBases': sorted(c for c in by if c in JEWEL_CLASSES),
        'flasks': cat.get('flasks') or {}, 'flaskBases': sorted(c for c in by if c in FLASK_CLASSES),
        'flaskBare': sorted(b.get('name') for b in (cat.get('bases') or {}).values()
                            if b.get('class') in FLASK_CLASSES and not b.get('flask')),
        'version': cat.get('version'), 'cat': cat, 'areas': cat.get('areas') or {},
        'ru': ((cat.get('lang') or {}).get('ru') or {}).get('areas') or {},
        'gems': {g.get('name') for g in (cat.get('gems') or {}).values() if g.get('name')},
        'bases': {b.get('name') for b in (cat.get('bases') or {}).values() if b.get('name')},
        'classes': {b.get('class') for b in (cat.get('bases') or {}).values() if b.get('class')},
        'uniques': set(cat.get('uniques') or {}),
        'say': say_codes, 'stat': stat_codes, 'stats': stat_ids,
        # свойства игры — статы программы ({id: ключ строки}): план ссылается на них прямо, без своей записи
        'props': gamedata.prop_ids(cat),
        'waystones': set(((cat.get('waystones') or {}).get('mods') or {})),
        'tree': read_geo(Path(static_dir) / 'tree.json') if static_dir else None,
        'atlas': read_geo(Path(static_dir) / 'atlas.json') if static_dir else None,
        'ascendancy': read_geo(Path(static_dir) / 'ascendancy.json') if static_dir else None,
        'geo': read_plan_trees(static_dir),
    }


def campaign_zone(code, a):
    """Зона кампании: не город, не убежище и не карта, с номером акта, не служебная (название не в скобках)."""
    return (isinstance(a, dict) and not a.get('town') and isinstance(a.get('act'), int) and 1 <= a['act'] <= 9
            and not RE_ENDGAME.match(code) and not re.search(r'hideout|town', code, re.I)
            and not (a.get('name') or '').startswith('['))


# --- чего больше нет ----------------------------------------------------------------------------------------------

def route_zone_refs(route):
    """Где маршрут называет зоны: [(id шага, название шага, поле, код)]."""
    out = []
    for s in (route or {}).get('steps') or []:
        if not isinstance(s, dict):
            continue
        sid, name = s.get('id'), s.get('name')
        if isinstance(s.get('zone'), str) and s['zone']:
            out.append((sid, name, 'zone', s['zone']))
        for code in s.get('also') or []:
            if isinstance(code, str):
                out.append((sid, name, 'also', code))
        for t in s.get('touch') or []:
            code = t.get('zone') if isinstance(t, dict) else t
            if isinstance(code, str):
                out.append((sid, name, 'touch', code))
    return out


def missing_route(route, w):
    """Шаги маршрута на зонах, которых в игре нет: [{step, name, field, zone}]."""
    return [{'step': sid, 'name': name, 'field': field, 'zone': code}
            for sid, name, field, code in route_zone_refs(route) if code not in w['areas']]


def _codes(val):
    if isinstance(val, str):
        return [val] if val else []
    return [x for x in val if isinstance(x, str)] if isinstance(val, list) else []


def missing_marks(records, w):
    """Справочник игры: записи на зонах, которых нет, реплики и награды, которых нет. [{id, title, what, value}]."""
    out = []
    for r in records or []:
        if not isinstance(r, dict):
            continue
        rid, title = r.get('id'), r.get('title')
        for field in ('zone', 'zones', 'handout'):
            for code in _codes(r.get(field)):
                if code not in w['areas']:
                    out.append({'id': rid, 'title': title, 'what': 'зона', 'value': code})
        if w['say']:
            for code in _codes(r.get('heard')):
                if code not in w['say']:
                    out.append({'id': rid, 'title': title, 'what': 'реплика', 'value': code})
        if w['stat']:
            rewards = _codes(r.get('reward'))
            for opt in r.get('options') or []:
                if isinstance(opt, dict):
                    rewards += _codes(opt.get('reward'))
            for code in rewards:
                if code != 'passive_points' and code not in w['stat']:
                    out.append({'id': rid, 'title': title, 'what': 'награда', 'value': code})
    return out


def plan_files(plan_dir):
    """Маршрут и билд плана библиотеки: (manifest, route, build) — словари (нет файла — None)."""
    plan_dir = Path(plan_dir)
    man = json.loads((plan_dir / 'plan.json').read_text(encoding='utf-8'))
    read = lambda name: json.loads((plan_dir / name).read_text(encoding='utf-8')) if name and (plan_dir / name).is_file() else None  # noqa: E731,E501
    return man, read(man.get('route')), read(man.get('build'))


def missing_build(build, w, old=None):
    """Цели и деревья билда, которых в игре нет. old — прежние данные: камень, база или уникальный считаются пропавшими,
    только если они там были (иначе это не название из игры — умение восхождения, «жёлтый щит»). [{где, что, value}]"""
    out = []
    if not isinstance(build, dict):
        return out
    def known(world, key, name, title):
        if name in world[key]:
            return True
        if key == 'gems':
            # «Kelari» — короткое имя «Kelari, the Tainted Sands»; «Spectre: Powered Zealot» — камень «Spectre: {0}»
            return any(n.startswith(name + ', ') or ('{0}' in n and re.fullmatch(
                re.escape(n).replace(re.escape('{0}'), '.+'), name)) for n in world[key])
        if key == 'bases' and world.get('cat'):
            # как узнаёт программа: точная база или семейство («Гербовый щит» — все «… гербовые щиты»)
            return bool(gamedata.named_bases(world['cat'], title)[1])
        return False

    def gone(name, title, *keys):
        # нет ни в одной из частей новых данных, а в прежних было (без прежних — просто нет)
        return bool(name) and not any(known(w, k, name, title) for k in keys) and (
            old is None or any(known(old, k, name, title) for k in keys))
    for g in build.get('goals') or []:
        if not isinstance(g, dict):
            continue
        en = gamedata.english(g.get('title') or '')
        where = g.get('id')
        if g.get('kind') in ('skill', 'support') and '(' in (g.get('title') or ''):
            if gone(en, g.get('title'), 'gems'):
                out.append({'where': where, 'what': 'камень', 'value': en})
        if g.get('slot') and not g.get('part') and not g.get('any') and '(' in (g.get('title') or ''):
            if gone(en, g.get('title'), 'bases', 'uniques'):
                out.append({'where': where, 'what': 'база или уникальный', 'value': en})
        if w['say'] and g.get('heard'):
            for code in _codes(g['heard']):
                if code not in w['say']:
                    out.append({'where': where, 'what': 'реплика', 'value': code})
        node = g.get('node')
        if isinstance(node, str):
            geo = (w['atlas'] if node.startswith(core.ATLAS_NODE)
                   else w.get('ascendancy') if node.startswith(core.ASCENDANCY_NODE) else w['tree'])
            if geo is not None and node not in geo['ids']:
                out.append({'where': where, 'what': 'узел цели', 'value': node})
    # восхождения — все разом: узел чужого восхождения в игре есть, о нём скажет «Проверка билда»
    for key, word in (('tree', 'дерева'), ('atlas', 'атласа'), ('ascendancy', 'восхождения')):
        geo = w.get(key)
        if geo is None:
            continue
        for v in ((build.get(key) or {}).get('phases') or []):
            ids = [n.get('id') for n in v.get('nodes') or [] if isinstance(n, dict)]
            lost = [i for i in ids if i not in geo['ids']]
            if lost:
                out.append({'where': '%s:%s' % (key, v.get('id')), 'what': 'узлы ' + word,
                            'value': '%d из %d (%s)' % (len(lost), len(ids), ', '.join(lost[:5]) + (' …' if len(lost) > 5 else ''))})
    hero = build.get('hero') or {}
    if w['tree'] is not None and hero.get('class'):
        classes = w['tree']['classes']
        if hero['class'] not in classes:
            out.append({'where': 'hero', 'what': 'класс героя', 'value': hero['class']})
        elif hero.get('ascendancy') and hero['ascendancy'] not in classes[hero['class']]:
            out.append({'where': 'hero', 'what': 'восхождение', 'value': hero['ascendancy']})
    for slot in build.get('slots') or []:
        for per in (slot or {}).get('wear') or []:
            for cls in (per or {}).get('classes') or []:
                if w['classes'] and cls not in w['classes']:
                    out.append({'where': 'slot:%s' % slot.get('id'), 'what': 'класс предметов', 'value': cls})
    # Статы этапов (список прежнего вида или группами, свои списки слотов этапа) и целей (стат цели, «даёт герою»): стат,
    # которого в данных игры нет, назван с местом (этап и слот, цель)
    out += missing_stats(build, w, old, build.get('statDefs'))
    return out


def missing_stats(raw, w, old=None, defs=None):
    """Статы, на которые ссылается план, билд, маршрут или шаблон (gamedata.stat_places), а данных игры для них нет:
    [{где, что, value}]. Свой стат плана (запись defs) — на месте; запись своего стата, которая на деле свойство игры
    (gamedata.def_prop — по прежним данным, если они есть), проверяется как свойство. Свойство игры, которое было в
    прежних данных, а в новых его нет, — «свойство игры», как исчезнувший камень: лечится закреплением id
    (catalog/extra/stats.json, propIds) или правкой плана; остальное неизвестное (и всё, если прежних данных не дали) —
    «стат»."""
    if not w['stats']:
        return []
    by = (old or w).get('cat')
    defs = [d for d in defs if isinstance(d, dict)] if isinstance(defs, list) else []
    own = {d.get('id') for d in defs if gamedata.def_prop(by, d) is None}
    # запись-свойство под любым id (под id своей строки и под другим — gamedata.def_alias): на месте, пока её строка есть
    # в новых данных
    alias = {d['id']: gamedata.def_prop(by, d) for d in defs if gamedata.def_prop(by, d) is not None}
    have, known = w.get('props') or {}, (old or {}).get('props') or {}
    lines = set(have.values())
    out = []
    for where, sid in gamedata.stat_places(raw):
        if sid in w['stats'] or sid in own or sid in have or (sid in alias and alias[sid] in lines):
            continue
        out.append({'where': where, 'what': 'свойство игры' if sid in known or sid in alias else 'стат', 'value': sid})
    return out


def missing_route_goals(route, records):
    """Цели маршрута, ссылающиеся на записи справочника, которых нет: [{where, what, value}]."""
    ids = {r.get('id') for r in records or [] if isinstance(r, dict)}
    out = []
    for g in (route or {}).get('goals') or []:
        # как landmarks.resolve: цель с названием или уровнем героя — своя цель плана, остальное — ссылка на запись
        if not isinstance(g, dict) or 'title' in g or 'reach' in g or not g.get('id'):
            continue
        ref = marks_mod.ref_id(g)
        if ref not in ids:
            out.append({'where': g.get('id'), 'what': 'запись справочника', 'value': ref})
    return out


def missing_core(w):
    """Опорные коды, на которых стоит сама программа: [{where, what, value}]."""
    out = []
    code, level = core.START_ZONE
    start = w['areas'].get(code)
    if start is None:
        out.append({'where': 'core.START_ZONE', 'what': 'первая зона нового героя', 'value': code})
    elif start.get('level') != level:
        out.append({'where': 'core.START_ZONE', 'what': 'уровень первой зоны', 'value': '%s: %s вместо %s' % (
            code, start.get('level'), level)})
    if not any(core.is_endgame(c) and a.get('town') for c, a in w['areas'].items()):
        out.append({'where': 'core.is_endgame', 'what': 'город карт (G_Endgame…)', 'value': 'нет'})
    # Порядок разделов маршрута программа берёт из кодов зон (core.act_rank: акты по номерам, за ними интерлюдии, за
    # ними карты), а в данных игры у зоны есть номер акта. Разошлись — шаг новой части сюжета программа сочтёт
    # возвратом в пройденную, и раздел плана («Акт 5») не откроется. У карт смотрим города: среди самих карт в данных
    # есть убежища с номером акта кампании.
    acts = {}
    for c, a in w['areas'].items():
        rank = core.act_rank(c)
        if rank is not None and isinstance(a.get('act'), int) and (rank != core.RANK_MAPS or a.get('town')):
            acts.setdefault(rank, set()).add(a['act'])
    prev = None
    for rank in sorted(acts):
        if prev is not None and min(acts[rank]) < max(acts[prev]):
            out.append({'where': 'core.act_rank', 'what': 'порядок разделов сюжета не сошёлся с номерами актов игры',
                        'value': '%s: акт %s — раньше, чем %s: акт %s' % (
                            core.act_of(next(c for c in sorted(w['areas']) if core.act_rank(c) == rank)),
                            min(acts[rank]),
                            core.act_of(next(c for c in sorted(w['areas']) if core.act_rank(c) == prev)),
                            max(acts[prev]))})
        prev = rank
    return out


def missing_hands(w):
    """Правила рук (часть каталога hands.json): класс, который держат в руках, без правила, и что в правилах не сошлось
    с данными игры: [{where, what, value}]. Без них класс пройдёт в окне сравнения с «проверьте в игре»."""
    if 'hands' not in w:
        return []
    h, where = w['hands'], 'catalog/extra/hands.json'
    if not h:
        return [{'where': where, 'what': 'правил рук в каталоге нет', 'value': ', '.join(sorted(w.get('held') or ()))}] if w.get('held') else []
    return ([{'where': where, 'what': 'класс в руках без правила рук', 'value': c} for c in h.get('missing') or ()]
            + [{'where': where, 'what': 'правило рук', 'value': n} for n in h.get('notes') or ()])


JEWEL_CLASSES = ('Jewel',)       # классы самоцветов — как у сборщика каталога (build.JEWEL_CLASSES)
FLASK_CLASSES = ('LifeFlask', 'ManaFlask', 'UtilityFlask')       # флаконы и обереги — как у сборщика (build.FLASK_CLASSES)


def missing_jewels(w):
    """Правила самоцветов (часть каталога jewels.json из catalog/extra/jewels.json): что в них не сошлось с данными игры —
    строка жидкой эмоции без свойства игры, средство или катализатор, которого нет в таблице предметов, правило без
    источника: [{where, what, value}]. Базы самоцветов в данных есть, а части нет — тоже замечание."""
    if 'jewels' not in w:
        return []
    where = 'catalog/extra/jewels.json'
    if not w['jewels']:
        return [{'where': where, 'what': 'части самоцветов в каталоге нет', 'value': ', '.join(w.get('jewelBases') or ())}] \
            if w.get('jewelBases') else []
    return [{'where': where, 'what': 'правила самоцветов', 'value': n} for n in w['jewels'].get('notes') or ()]


def missing_flasks(w):
    """Флаконы и обереги (часть каталога flasks.json из catalog/extra/flasks.json и таблиц игры): что не сошлось с данными
    игры — замечания сборщика (правило без источника, узел дерева с ячейкой оберега, которого в игре нет) и базы флаконов без
    своих чисел. [{where, what, value}]; данных о флаконах в проверке нет — []."""
    if 'flasks' not in w:
        return []
    where = 'catalog/extra/flasks.json'
    if not w['flasks']:
        return [{'where': where, 'what': 'части флаконов в каталоге нет', 'value': ', '.join(w.get('flaskBases') or ())}] \
            if w.get('flaskBases') else []
    out = [{'where': where, 'what': 'флаконы и обереги', 'value': n} for n in w['flasks'].get('notes') or ()]
    if w.get('flaskBare'):
        out.append({'where': 'catalog/dat_items.py', 'what': 'базы без своих чисел (таблицы Flasks, ComponentCharges, '
                    'UtilityFlaskBuffs, BuffDefinitions)', 'value': ', '.join(w['flaskBare'][:10])})
    return out


def missing_ways(w, ways):
    """Свойства строк аффиксов без направления — «больше» или «меньше» лучше герою (statways.lost; ways —
    catalog/extra/stat-ways.json): [{where, what, value}]. Каталога в проверке нет — []."""
    return [{'where': 'catalog/extra/' + statways.FILE, 'what': 'направление свойства', 'value': n}
            for n in statways.lost(w.get('cat'), ways)]


def missing_waystones(know, w):
    if not w['waystones'] or not isinstance(know, dict):
        return []
    return [{'where': 'waystones', 'what': 'семейство аффикса путевого камня', 'value': k}
            for k in sorted((know.get('mods') or {})) if k not in w['waystones']]


# --- зоны с одним названием ------------------------------------------------------------------------------------------

STORY = re.compile(r'^[GP]\d+_')      # зона сюжета: акта (G) или интерлюдии (P); комнаты испытаний и глубины — не в счёт


def read_variants(knowledge):
    """Справочник зон с одним названием: {код: вид}; файла нет или он битый — {}."""
    try:
        data = json.loads((Path(knowledge) / 'area-variants.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    areas = data.get('areas') if isinstance(data, dict) else None
    return dict(areas) if isinstance(areas, dict) else {}


def missing_variants(variants, w):
    """Коды справочника зон с одним названием, которых в игре больше нет."""
    return [{'where': 'area-variants', 'what': 'зона с одним названием', 'value': code}
            for code in sorted(variants) if code not in w['areas']]


def new_variants(w, variants):
    """Зоны сюжета, чьё название носят и другие зоны сюжета, без вида в справочнике: редактор и «Разбор» покажут им одно
    и то же название — какая из них мирная, какая боевая, надо посмотреть (poe2db, игра) и записать."""
    groups = {}
    for code, a in w['areas'].items():
        if STORY.match(code) and isinstance(a, dict) and not a.get('town'):
            groups.setdefault(a.get('name'), []).append(code)
    return [{'zone': code, 'name': w['ru'].get(code) or name, 'act': w['areas'][code].get('act')}
            for name, codes in sorted(groups.items(), key=lambda kv: min(kv[1])) if len(codes) > 1
            for code in sorted(codes) if code not in variants]


# --- новое ----------------------------------------------------------------------------------------------------------

def new_things(w, old, template, records):
    """Что появилось: зоны кампании без шага шаблона, боссы без записи справочника, классы и восхождения.
    old — прежние данные (None — всё, чего нет в шаблоне, считается новым)."""
    covered = {code for _, _, field, code in route_zone_refs(template) if field in ('zone', 'also')}
    old_areas = (old or {}).get('areas') or {}
    zones = []
    for code, a in sorted(w['areas'].items(), key=lambda kv: (kv[1].get('act') or 0, kv[1].get('level') or 0, kv[0])):
        if campaign_zone(code, a) and code not in covered and (old is None or code not in old_areas):
            zones.append({'zone': code, 'name': w['ru'].get(code) or a.get('name'), 'act': a.get('act'),
                          'level': a.get('level'), 'waypoint': bool(a.get('waypoint'))})
    have = {}
    for r in records or []:
        if isinstance(r, dict) and r.get('kind') == 'boss':
            for code in _codes(r.get('zone')):
                have.setdefault(code, 0)
                have[code] += 1
    bosses = []
    for code, a in sorted(w['areas'].items()):
        if not campaign_zone(code, a):
            continue
        was = set((old_areas.get(code) or {}).get('bosses') or []) if old is not None else set()
        for b in a.get('bosses') or []:
            if b not in was and not have.get(code):
                bosses.append({'zone': code, 'name': w['ru'].get(code) or a.get('name'), 'boss': b})
    classes = []
    if w['tree'] is not None:
        oc = ((old or {}).get('tree') or {}).get('classes') or {}
        for c, ascs in sorted(w['tree']['classes'].items()):
            if old is not None and c in oc:
                plus = sorted(set(ascs) - set(oc[c]))
                if plus:
                    classes.append({'class': c, 'new': False, 'ascendancies': plus})
            else:
                classes.append({'class': c, 'new': True, 'ascendancies': ascs})
    return {'zones': zones, 'bosses': bosses, 'classes': classes if old is not None else []}


# --- отчёт ----------------------------------------------------------------------------------------------------------

def check(w, knowledge, plans_root=None, plan_ids=None, old=None):
    """Всё вместе: {missing: {раздел: [...]}, new: {...}, version}."""
    knowledge = Path(knowledge)
    template = json.loads((knowledge / 'campaign.json').read_text(encoding='utf-8'))
    ref = json.loads((knowledge / 'landmarks.json').read_text(encoding='utf-8'))
    records = ref.get('landmarks') or []
    try:
        know = json.loads((knowledge / 'waystones.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        know = None
    variants = read_variants(knowledge)
    missing = {'core': missing_core(w), 'template': missing_route(template, w), 'reference': missing_marks(records, w),
               'waystones': missing_waystones(know, w), 'hands': missing_hands(w), 'variants': missing_variants(variants, w),
               'jewels': missing_jewels(w), 'flasks': missing_flasks(w), 'templateStats': missing_stats(template, w, old),
               'ways': missing_ways(w, statways.read(HERE / 'extra')),
               'plans': {}}
    if plans_root:
        root = Path(plans_root)
        ids = plan_ids or sorted(p.name for p in root.iterdir() if (p / 'plan.json').is_file())
        for pid in ids:
            man, route, build = plan_files(root / pid)
            # классы прежней версии игры (Shield 0.5.5 — три класса щитов 1.0) — так, как план читает программа
            # (planner/oldclasses.py): иначе слот и группа, которые программа переводит сама, названы пропавшими
            build = oldclasses.upgrade(w.get('cat'), build, (route or {}).get('steps'))
            # узлы, которые обновление заменило другими, — тоже так, как их читает программа (planner/oldnodes.py)
            build = oldnodes.upgrade(w.get('cat'), build, (w.get('geo') or {}).get)
            # статы маршрута («даёт герою» его целей) — вместе с билдом: свой стат билда маршрут называет тоже
            missing['plans'][pid] = {'route': missing_route(route, w), 'links': missing_route_goals(route, records),
                                     'build': missing_build(build, w, old) + missing_stats(route, w, old, (build or {}).get('statDefs'))}
    return {'version': w['version'], 'old': (old or {}).get('version'), 'reference_game': ref.get('game'),
            'missing': missing, 'new': dict(new_things(w, old, template, records), variants=new_variants(w, variants))}


def count_missing(res):
    m = res['missing']
    return (len(m.get('core') or []) + len(m['template']) + len(m['reference']) + len(m['waystones']) + len(m.get('hands') or [])
            + len(m.get('variants') or []) + len(m.get('jewels') or []) + len(m.get('flasks') or [])
            + len(m.get('templateStats') or []) + len(m.get('ways') or [])
            + sum(len(p['route']) + len(p['links']) + len(p['build']) for p in m['plans'].values()))


def _steps(rows):
    seen, out = set(), []
    for r in rows:
        key = (r['step'], r['zone'])
        if key not in seen:
            seen.add(key)
            out.append('%s «%s» (%s %s)' % (r['step'], r['name'], r['field'], r['zone']))
    return out


def text(res, limit=40):
    lines = ['Проверка против данных игры %s%s; справочник составлен для %s' % (
        res['version'], ' (прежние — %s)' % res['old'] if res['old'] else '', res['reference_game'] or '?')]
    m = res['missing']
    total = count_missing(res)
    lines.append('БОЛЬШЕ НЕТ В ИГРЕ: %s' % (total or 'ничего — всё, что названо, в игре есть'))
    cut = lambda rows: rows[:limit] + (['… и ещё %d' % (len(rows) - limit)] if len(rows) > limit else [])  # noqa: E731
    for r in m.get('core') or []:
        lines.append('  ПРОГРАММА: %s — %s %s (новые герои и карты не узнаются: поправить код до сборки)' % (
            r['where'], r['what'], r['value']))
    if m['template']:
        lines.append('  Шаблон кампании (knowledge/campaign.json): шагов на зонах, которых нет, — %d' % len(
            {r['step'] for r in m['template']}))
        lines += ['    ' + x for x in cut(_steps(m['template']))]
    if m.get('templateStats'):
        lines.append('  Шаблон кампании (knowledge/campaign.json): статов, которых нет, — %d' % len(m['templateStats']))
        lines += ['    ' + x for x in cut(['%s: нет — %s %s' % (r['where'], r['what'], r['value']) for r in m['templateStats']])]
    if m['reference']:
        lines.append('  Справочник (knowledge/landmarks.json): %d записей' % len({r['id'] for r in m['reference']}))
        lines += ['    ' + x for x in cut(['%s «%s»: %s %s' % (r['id'], r['title'], r['what'], r['value'])
                                             for r in m['reference']])]
    if m['waystones']:
        lines.append('  Путевые камни (knowledge/waystones.json): ' + ', '.join(r['value'] for r in m['waystones']))
    for r in m.get('hands') or []:
        lines.append('  ПРАВИЛА РУК (%s): %s — %s' % (r['where'], r['what'], r['value']))
    if m.get('ways'):
        lines.append('  НАПРАВЛЕНИЯ СВОЙСТВ (%s): без записи — %d' % (m['ways'][0]['where'], len(m['ways'])))
        lines += ['    ' + x for x in cut([r['value'] for r in m['ways']])]
    for r in m.get('jewels') or []:
        lines.append('  САМОЦВЕТЫ (%s): %s — %s' % (r['where'], r['what'], r['value']))
    for r in m.get('flasks') or []:
        lines.append('  ФЛАКОНЫ (%s): %s — %s' % (r['where'], r['what'], r['value']))
    if m.get('variants'):
        lines.append('  Зоны с одним названием (knowledge/area-variants.json): ' + ', '.join(r['value'] for r in m['variants']))
    for pid, p in m['plans'].items():
        if not (p['route'] or p['links'] or p['build']):
            lines.append('  План %s: всё на месте' % pid)
            continue
        lines.append('  План %s:' % pid)
        if p['route']:
            lines.append('    маршрут — шагов на зонах, которых нет: %d' % len({r['step'] for r in p['route']}))
            lines += ['      ' + x for x in cut(_steps(p['route']))]
        lines += ['    ' + x for x in cut(['цель %s: нет записи справочника %s' % (r['where'], r['value'])
                                             for r in p['links']])]
        lines += ['    ' + x for x in cut(['%s: нет — %s %s' % (r['where'], r['what'], r['value']) for r in p['build']])]
    n = res['new']
    lines.append('НОВОЕ В ИГРЕ, ЧЕГО НЕТ В ШАБЛОНЕ И СПРАВОЧНИКЕ: зон %d, боссов %d, классов и восхождений %d' % (
        len(n['zones']), len(n['bosses']), len(n['classes'])))
    acts = {}
    for z in n['zones']:
        acts.setdefault(z['act'], []).append('%s «%s» (%s%s)' % (z['zone'], z['name'], z['level'], '' if z['waypoint'] else ', без точки'))
    for act, rows in sorted(acts.items(), key=lambda kv: kv[0] or 0):
        lines.append('  зоны, акт %s: %s' % (act, ', '.join(rows)))
    if n['bosses']:
        lines.append('  боссы без записи справочника: ' + ', '.join('%s «%s» %s' % (b['zone'], b['name'], b['boss'])
                                                                  for b in n['bosses'][:limit]))
    for c in n['classes']:
        lines.append('  %s %s: %s' % ('новый класс' if c['new'] else 'класс', c['class'], ', '.join(c['ascendancies'])))
    if n.get('variants'):
        lines.append('  зоны сюжета с общим названием без вида в knowledge/area-variants.json (мирная, боевая, не встречается): '
                     + ', '.join('%s «%s»' % (z['zone'], z['name']) for z in n['variants'][:limit]))
    return '\n'.join(lines)


def stamp_reference(path, version):
    """Записать версию данных в справочник (поле game): одна строка файла, остальное знак в знак."""
    path = Path(path)
    body = path.read_bytes().decode('utf-8')
    new, n = re.subn(r'("game"\s*:\s*")[^"]*(")', lambda m: m.group(1) + version + m.group(2), body, count=1)
    if not n:
        raise ValueError('в %s нет поля game' % path)
    path.write_bytes(new.encode('utf-8'))


def main(argv=None):
    ap = argparse.ArgumentParser(description='План, шаблон и справочник против данных игры')
    root = HERE.parent
    ap.add_argument('--catalog', default=str(root / 'catalog' / 'data'), help='папка каталога (catalog/data или черновик)')
    ap.add_argument('--static', default=str(root / 'planner' / 'static'), help='где tree.json, atlas.json и ascendancy.json')
    ap.add_argument('--old-catalog', help='прежние данные для сравнения (что появилось, что пропало)')
    ap.add_argument('--old-static', help='прежние tree.json и atlas.json')
    ap.add_argument('--knowledge', default=str(root / 'knowledge'))
    ap.add_argument('--plans', default=str(root / 'plans'), help='библиотека планов (папки планов)')
    ap.add_argument('--plan', action='append', help='только этот план (id папки); можно несколько')
    ap.add_argument('--json', help='куда записать отчёт JSON')
    ap.add_argument('--stamp', action='store_true', help='записать версию данных в справочник, если к нему замечаний нет')
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    w = world(args.catalog, args.static)
    if w is None:
        say('нет данных игры в %s' % args.catalog)
        return 2
    old = None
    if args.old_catalog:
        old = world(args.old_catalog, args.old_static)
        if old is None:
            say('нет прежних данных в %s' % args.old_catalog)
            return 2
    res = check(w, args.knowledge, args.plans, args.plan, old)
    say(text(res))
    if args.json:
        Path(args.json).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=sorted), encoding='utf-8')
    if args.stamp:
        if res['missing']['reference']:
            say('Справочник НЕ отмечен версией %s: к нему есть замечания' % res['version'])
        else:
            stamp_reference(Path(args.knowledge) / 'landmarks.json', res['version'])
            say('Справочник отмечен версией данных %s' % res['version'])
    return 1 if count_missing(res) else 0


if __name__ == '__main__':
    sys.exit(main())
