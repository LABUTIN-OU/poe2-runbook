# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Геометрия дерева пассивных умений для страницы — из данных, которые выкладывает GGG.

Исходник: treedata/ggg/data.json — файл из https://github.com/grindinggear/poe2-skilltree-export
(рядом с ним лежит SOURCE.txt: откуда и когда скачан). Из него берётся только то, что нужно, чтобы
нарисовать карту: узлы основного дерева с координатами и связи между ними. Результат —
planner/static/tree.json, страница читает его один раз.

    nodes: [id, x, y, вид, название]   вид: 0 малый, 1 «Характеристика», 2 значимый, 3 ключевой,
                                       4 гнездо самоцвета, 5 старт класса; id — как в логе игры
    edges: [a, b] или [a, b, cx, cy]   номера узлов в списке nodes; cx, cy — центр дуги, по которой идёт связь
    starts: {id: [сила, ловкость, интеллект]}   атрибуты, с которыми начинает класс этого узла старта
    classes: [{id, base, start, ascendancies, swap?}]  классы героя, за которые можно играть: имя класса, его
                                       атрибуты [сила, ловкость, интеллект], id узла старта и вознесения
                                       ([{id, name, swap?}]: id — как в id узлов вознесения в логе игры, Sorceress3);
                                       swap — {id узла: id замены}: узлы, которые у этого класса (вознесения) в игре
                                       другие (Witch: «Необузданная мощь» -> «Массовое разрушение», см. swaps)
    faces: {id замены: название}       английские названия узлов-замен; что они дают — в treestats*.json и
                                       treevalues.json под их id, как у узлов дерева
    anoint: {emotions: [id эмоции], nodes: {id: [skill, [номера эмоций], название?]}}   узлы, которые берут
                                       зачарованием амулета: рецепт по порядку; название — только у узла без места
    needs: {id: [id]}                  узлы с условием: игра даёт взять такой узел, когда взяты ВСЕ названные (см. needed)
    openers: {id: [название, восхождение]}   те из названных, что стоят не в этом дереве, — узлы восхождений, английскими
                                       названиями

Не входят: деревья восхождения (у них свои очки и своё место), «мастерства» — украшения в центре
групп, которые взять нельзя, — и узлы только для зачарования («Господство»): связей у них нет, они есть
лишь в anoint. Не входят и награды заданий («Gemcrust Skull», «Tattoo of Ngamahu»: quest_reward) — их выгрузка GGG
называет узлами с 1.0.1: очками их не берут, связей у них нет.

Второй файл — planner/static/treestats.json: что даёт каждый узел ({id: [строки]}, текст GGG,
по-английски, без разметки), вместе с узлами восхождения. Страница берёт его, когда открывают правку
дерева на карте; программа по нему считает, какой стат дерево обнуляет и сколько атрибутов оно даёт.

Те же строки на языках страниц программы — planner/static/treestats.<язык>.json (ru, de, fr, es, pt, ja, ko, th):
GGG пишет строки только по-английски, перевод — словами самой игры. Источник — описания свойств из файлов игры
в источниках каталога (catalog/sources/<версия>/dat/: passive_skill_stat_descriptions.csd.gz, stat_descriptions.csd.gz
— у каждого свойства варианты строки на всех языках клиента, catalog/dat_pack.py) и строки её интерфейса
(ClientStrings: «Grants {0} Passive Skill Points», «Grants Skill: {0}»); английская строка узнаётся по английскому
варианту, числа переносятся в вариант того же языка. Запасной путь — таблица статов Exiled Exchange 2
(<язык>-stats.ndjson против en-stats.ndjson, есть для ru). Строка, которой нет нигде, остаётся английской.
Страницы «Игра» и «Редактор» берут файл своего языка (подсказки узлов, «куда вложить очки»).

Третий файл — planner/static/treevalues.json: что даёт каждый узел числами по кодам свойств игры ({id: [[код свойства,
значение]]}) — английская строка узнаётся по тем же описаниям свойств, значение — число строки со знаком игры («15%
reduced» — −15; «Regenerate 0.5% of maximum Life per second» — 0.5, а не 30 в минуту): в тех же единицах, что числа
каталога и копии предмета (catalog/build.py, said_numbers). По нему модель героя (heromodel.py) складывает дерево и
Восхождение со снаряжением.

Когда выйдет новая версия игры, GGG выложит новые данные: заменить data.json и запустить заново.

Запуск: python planner/treegeo.py [data.json] [tree.json] [treestats.json] [папка источников каталога]
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'treedata' / 'ggg' / 'data.json'
TARGET = HERE / 'static' / 'tree.json'
STATS = HERE / 'static' / 'treestats.json'
CATALOG_SOURCES = HERE.parent / 'catalog' / 'sources'   # здесь current.txt называет папку версии игры
RE_MARK = re.compile(r'\[([^\]|]*)\|([^\]]*)\]')     # [EnergyShield|Energy Shield] -> Energy Shield
RE_MARK1 = re.compile(r'\[([^\]]*)\]')               # [Spell] -> Spell
RE_TAG = re.compile(r'<[^<>{}]*>\{([^{}]*)\}')         # <underline>{Fire Spell on Hit} -> Fire Spell on Hit

SMALL, ATTRIBUTE, NOTABLE, KEYSTONE, SOCKET, START = range(6)


def kind_of(n):
    if n.get('classStartIndex') is not None:
        return START
    if n.get('isKeystone'):
        return KEYSTONE
    if n.get('isJewelSocket'):
        return SOCKET
    if n.get('isNotable'):
        return NOTABLE
    if n.get('isGenericAttribute'):
        return ATTRIBUTE
    return SMALL


def quest_reward(n):
    """Награда задания, а не узел дерева: с 1.0.1 выгрузка GGG ставит постоянные награды кампании («Gemcrust Skull» — +40 к
    духу) кольцом у стартов классов — узлами без значка и связей с пометкой isFree. Очками их не берут, их даёт
    задание. У узлов восхождения isFree — другое (узел без цены на дереве восхождения), они остаются."""
    return bool(n.get('isFree')) and not n.get('ascendancyId')


def clean(name):
    """Название узла без разметки ссылок: у гнезда самоцвета GGG пишет «[Jewel] Socket»."""
    return RE_MARK1.sub(r'\1', RE_MARK.sub(r'\2', str(name or ''))).strip()


def plain(text):
    """Текст строки без разметки: ссылки [Ключ|слово] и [Слово] — словом, <underline>{…} — текстом."""
    return RE_TAG.sub(r'\1', RE_MARK1.sub(r'\1', RE_MARK.sub(r'\2', str(text or ''))))


def ggg_edges(data):
    """Связи узлов выгрузки GGG одним списком: [{'from', 'to', 'orbit'?, 'orbitX'?, 'orbitY'?}] (orbitX, orbitY — центр
    дуги, по которой идёт связь).

    До 1.0 выгрузка давала их готовым списком edges. С 1.0 (поправка выгрузки для 1.0.0) списка нет: связи записаны у
    узлов — out (куда ведёт связь от узла) и connections (те же связи с дугой: to, orbit, orbitX, orbitY). Список
    собирается из них в порядке узлов выгрузки, у узла — в порядке его out; связь, названная только в connections,
    тоже связь."""
    edges = data.get('edges')
    if edges:
        return edges
    out = []
    for key, n in (data.get('nodes') or {}).items():
        if not isinstance(n, dict):
            continue
        arcs = {str(c.get('to')): c for c in n.get('connections') or [] if isinstance(c, dict) and c.get('to') is not None}
        targets = [str(x) for x in n.get('out') or []]
        for to in targets + [x for x in arcs if x not in targets]:
            e = {'from': key, 'to': to}
            e.update({k: arcs[to][k] for k in ('orbit', 'orbitX', 'orbitY') if to in arcs and k in arcs[to]})
            out.append(e)
    return out


def build(data):
    """Данные GGG -> компактная геометрия: {'nodes': [...], 'edges': [...]}."""
    raw = data['nodes']
    all_edges = ggg_edges(data)
    linked = {str(e.get(k)) for e in all_edges for k in ('from', 'to')}
    keep, only = {}, {}
    for key, n in raw.items():
        if not isinstance(n, dict) or not n.get('id') or 'x' not in n or 'y' not in n:
            continue
        if n.get('ascendancyId') or n.get('isMastery') or quest_reward(n):
            continue
        # Узел только для зачарования (у него есть рецепт, а связей нет — «Господство»): очками дерева его не взять,
        # путь к нему не ведёт. В игре он виден на своём месте, когда амулет его даёт, — на карту он идёт скрытым
        # (hidden); в списке зачарования (anoint) он по-прежнему «без места на дереве».
        if n.get('recipe') and str(key) not in linked and not n.get('in') and not n.get('out'):
            only[str(key)] = n
            continue
        keep[str(key)] = n
    placed = dict(keep)
    keep.update(only)
    order = sorted(keep, key=lambda k: (keep[k]['y'], keep[k]['x'], k))
    index = {k: i for i, k in enumerate(order)}
    # название — без разметки ссылок: у гнезда самоцвета GGG пишет «[Jewel] Socket»
    nodes = [[keep[k]['id'], int(round(keep[k]['x'])), int(round(keep[k]['y'])), kind_of(keep[k]),
              clean(keep[k].get('name'))] for k in order]
    edges, seen = [], set()
    for e in all_edges:
        a, b = index.get(str(e.get('from'))), index.get(str(e.get('to')))
        if a is None or b is None or a == b:
            continue
        pair = (min(a, b), max(a, b))
        if pair in seen:
            continue
        seen.add(pair)
        if isinstance(e.get('orbitX'), (int, float)) and isinstance(e.get('orbitY'), (int, float)):
            edges.append([a, b, int(round(e['orbitX'])), int(round(e['orbitY']))])
        else:
            edges.append([a, b])
    # Старт класса: с какими атрибутами герой начинает. У узла старта два класса (прежний и нынешний:
    # WITCH — Witch и Sorceress), атрибуты у них одни и те же; разошлись бы — старт в файл не идёт.
    classes, starts = data.get('classes') or [], {}
    for k in order:
        idx = keep[k].get('classStartIndex')
        idx = idx if isinstance(idx, list) else [] if idx is None else [idx]
        base = {(classes[i].get('base_str'), classes[i].get('base_dex'), classes[i].get('base_int'))
                for i in idx if isinstance(i, int) and 0 <= i < len(classes)}
        if len(base) == 1 and all(isinstance(x, int) for x in next(iter(base))):
            starts[keep[k]['id']] = list(next(iter(base)))
    # Скрытые узлы (hidden): в игре их не видно, пока их не откроют, — узлы только для зачарования амулета и то, что
    # GGG помечает isBlighted (узлы Делириума, «зловещие» гнёзда самоцветов). Связей у них нет.
    hidden = sorted(keep[k]['id'] for k in order if k in only or keep[k].get('isBlighted'))
    heroes = hero_classes(data, [keep[k] for k in order])
    return {'tree': data.get('tree'), 'nodes': nodes, 'edges': edges, 'starts': starts, 'hidden': hidden,
            'classes': heroes, 'faces': faces(data, heroes), 'anoint': anoints(raw, placed), **needed(data, keep, order)}


def needed(data, keep, order):
    """Узлы с условием: {needs: {id узла: [id узлов, которые нужны раньше него]}, openers: {id узла восхождения: [название, восхождение]}}.
    Это unlockConstraint выгрузки GGG, он же UnlockedBy таблицы игры PassiveSkills. keep — узлы этого дерева ({номер: узел}), order — их
    номера по порядку файла.

    Нужны ВСЕ названные узлы: в клиенте условие — «Requires {0}»; у шести узлов 1.0.1 из семи с несколькими нужными других соседей, кроме
    нужных, нет; и сохранённые герои держат такие узлы только со всеми нужными (26.12.2026: 14 раз, исключений нет). Нужный узел бывает
    и не из этого дерева: 176 узлов дерева героя открывает «The Unseen Path» — узел восхождения Оракула. Нужного узла, которого в
    выгрузке нет (у двенадцати узлов Мастера оружия — варианты «Lessons in War»), не назвать — такое условие сюда не идёт."""
    raw = data['nodes']
    asc = {a.get('id'): a.get('name') for c in data.get('classes') or [] for a in c.get('ascendancies') or [] if isinstance(a, dict)}
    needs, openers = {}, {}
    for k in order:
        rule, need = keep[k].get('unlockConstraint'), []
        for x in (rule.get('nodes') or ()) if isinstance(rule, dict) else ():
            n = raw.get(str(x))
            if not isinstance(n, dict) or not n.get('id') or not (str(x) in keep or asc.get(n.get('ascendancyId'))):
                continue
            need.append(n['id'])
            if str(x) not in keep:
                openers[n['id']] = [clean(n.get('name')), asc[n['ascendancyId']]]
        if need:
            needs[keep[k]['id']] = need
    return {'needs': needs, 'openers': openers}


def ascendancies(data):
    """Деревья восхождений для страницы и проверки — того же вида, что atlas.json: лес, у каждого восхождения своё
    маленькое дерево и свои очки (2 за каждое из четырёх восхождений). Файл — planner/static/ascendancy.json:

        trees:  [{id, key, name, c}]    id — узел старта восхождения (как в логе игры), key — id восхождения
                                        в данных GGG (Sorceress3), name — английское название (Disciple of Varashta),
                                        c — центр круга восхождения [x, y]: старт плюс смещение восхождения
                                        (offsetX / offsetY в classes выгрузки; у всех — 1332 от старта к центру
                                        круга). Игра ставит эту точку в центр дерева героя и рисует восхождение в
                                        масштабе самого дерева; poe2db рисует вокруг неё картинку восхождения
                                        3000×3000 — сверено для всех 22 восхождений 2026-12-02. Нет смещения — нет c
        nodes:  [id, x, y, вид, название, дерево]
                                        вид: 0 малый, 2 значимый, 5 старт; название английское; дерево — номер в trees
        edges:  [a, b] или [a, b, cx, cy] — как у tree.json
        grants: {id узла: английское название умения, которое узел даёт} (grantedSkill выгрузки GGG)
        parents: {id узла: id узла} — узел с умением, который висит на узле с умением ближе к старту, — часть его
                 умения (у «Ученицы Варашты» команды джинна: в игре у них с джинном один набор камней поддержки)
        points: {id узла: N} — узел даёт N обычных очков дерева героя (grantedPassivePoints выгрузки GGG: «Очко
                пассивных умений» Оракула, Следопыта, Мастера оружия). Строки об этом очке в логе игры нет. Узлы, что
                превращают обычные очки в очки наборов оружия (passivePointsGranted < 0: «Manifold Master», «Weapon
                Master»), сюда не идут — своих очков они не дают
        free:   [id узла] — узлы, которые очка восхождения не стоят: вариант узла выбора (isMultipleChoiceOption:
                «Традиции боя» Мастера оружия, «Искательница путей» Следопыта) и узел, который игра называет
                бесплатным (isFree: мастерства оружия, «Кровомантия»)
        needs:  {id узла: [id узла]} — узлы с условием, как у дерева героя (needed): «Sacred Unity» игра даёт взять, когда
                взяты все три узла духов

    Вариант примыкает к своему узлу выбора (isMultipleChoice); сам узел выбора очко стоит. Узлов без id (заглушки выгрузки)
    нет; восхождение без узлов (Abyssal Lich) — тоже."""
    raw = data['nodes']
    asc = {a['id']: a for c in data.get('classes') or [] for a in c.get('ascendancies') or []
           if isinstance(a, dict) and a.get('id')}
    names = {k: a.get('name') for k, a in asc.items()}
    keep = {str(k): n for k, n in raw.items()
            if isinstance(n, dict) and n.get('ascendancyId') and n.get('id') and 'x' in n and 'y' in n}
    roots = sorted((k for k, n in keep.items() if n.get('isAscendancyStart')), key=lambda k: keep[k]['ascendancyId'])
    trees = [{'id': keep[k]['id'], 'key': keep[k]['ascendancyId'],
              'name': names.get(keep[k]['ascendancyId']) or clean(keep[k].get('name'))} for k in roots]
    # центр круга восхождения — старт плюс смещение восхождения: эту точку игра ставит в центр дерева героя
    for t, k in zip(trees, roots):
        ox, oy = (asc.get(t['key']) or {}).get('offsetX'), (asc.get(t['key']) or {}).get('offsetY')
        if isinstance(ox, (int, float)) and isinstance(oy, (int, float)):
            t['c'] = [int(round(keep[k]['x'] + ox)), int(round(keep[k]['y'] + oy))]
    tree_of = {t['key']: i for i, t in enumerate(trees)}
    order = sorted((k for k in keep if keep[k]['ascendancyId'] in tree_of),
                   key=lambda k: (tree_of[keep[k]['ascendancyId']], keep[k]['y'], keep[k]['x'], k))
    index = {k: i for i, k in enumerate(order)}
    kind = lambda n: START if n.get('isAscendancyStart') else NOTABLE if n.get('isNotable') else SMALL   # noqa: E731
    nodes = [[keep[k]['id'], int(round(keep[k]['x'])), int(round(keep[k]['y'])), kind(keep[k]), clean(keep[k].get('name')),
              tree_of[keep[k]['ascendancyId']]] for k in order]
    edges, seen = [], set()
    for e in ggg_edges(data):
        a, b = index.get(str(e.get('from'))), index.get(str(e.get('to')))
        if a is None or b is None or a == b or (min(a, b), max(a, b)) in seen:
            continue
        seen.add((min(a, b), max(a, b)))
        if isinstance(e.get('orbitX'), (int, float)) and isinstance(e.get('orbitY'), (int, float)):
            edges.append([a, b, int(round(e['orbitX'])), int(round(e['orbitY']))])
        else:
            edges.append([a, b])
    grants = {}
    for k in order:
        g = keep[k].get('grantedSkill')
        skill = plain((g.get('typeLine') or g.get('baseType')) if isinstance(g, dict) else '').strip()
        if skill:
            grants[keep[k]['id']] = skill
    # часть умения: узел с умением, сосед которого — узел с умением ближе к старту своего восхождения
    near = {}
    for e in edges:
        near.setdefault(e[0], set()).add(e[1])
        near.setdefault(e[1], set()).add(e[0])
    depth = {}
    for i, n in enumerate(nodes):
        if n[3] == START:
            depth[i], queue = 0, [i]
            while queue:
                cur = queue.pop(0)
                for nb in sorted(near.get(cur, ())):
                    if nb not in depth:
                        depth[nb] = depth[cur] + 1
                        queue.append(nb)
    parents = {}
    for i, n in enumerate(nodes):
        if n[0] in grants and i in depth:
            up = [j for j in sorted(near.get(i, ())) if nodes[j][0] in grants and depth.get(j, depth[i]) < depth[i]]
            if up:
                parents[n[0]] = nodes[up[0]][0]
    points = {keep[k]['id']: keep[k]['grantedPassivePoints'] for k in order
              if isinstance(keep[k].get('grantedPassivePoints'), int) and keep[k]['grantedPassivePoints'] > 0}
    free = [keep[k]['id'] for k in order if keep[k].get('isMultipleChoiceOption') or keep[k].get('isFree')]
    return {'trees': trees, 'nodes': nodes, 'edges': edges, 'grants': grants, 'parents': parents, 'points': points,
            'free': free, 'needs': needed(data, keep, order)['needs']}


def anoints(raw, keep):
    """Какие узлы берут зачарованием амулета (жидкие эмоции, Liquid Emotions) и чем:
    {emotions: [id эмоций GGG — «LiquidEnvy» …], nodes: {id узла: [номер узла в данных игры, рецепт]}}; у узла
    без места на дереве третьим — его название. Номер (skill) связывает узел со строкой предмета «Активирует …»:
    слой языка каталога знает её по этому номеру. Рецепт — три эмоции по порядку (номера в emotions): порядок
    важен, те же три в другом порядке — другой узел."""
    rows = {n['id']: (key, n) for key, n in raw.items()
            if isinstance(n, dict) and n.get('id') and isinstance(n.get('recipe'), list) and n['recipe']}
    emotions = sorted({str(r) for _, n in rows.values() for r in n['recipe']})
    at = {e: i for i, e in enumerate(emotions)}
    nodes = {}
    for nid, (key, n) in rows.items():
        row = [int(key) if str(key).isdigit() else str(key), [at[str(r)] for r in n['recipe']]]
        if str(key) not in keep:
            row.append(clean(n.get('name')))
        nodes[nid] = row
    return {'emotions': emotions, 'nodes': nodes}


def hero_classes(data, nodes):
    """Классы героя, за которые в игре можно играть, — те, у которых в данных GGG есть названное
    вознесение: [{id — имя класса, base — [сила, ловкость, интеллект], start — id узла старта,
    ascendancies — [{id, name}]}]. Вознесение без имени (заготовка будущего) не идёт."""
    classes = data.get('classes') or []
    start = {}
    for n in nodes:
        idx = n.get('classStartIndex')
        for i in idx if isinstance(idx, list) else [] if idx is None else [idx]:
            start.setdefault(i, n['id'])
    out = []
    for i, c in enumerate(classes):
        asc = [dict({'id': a['id'], 'name': a['name']}, **swapped(data, a.get('overridePairs')))
               for a in c.get('ascendancies') or [] if isinstance(a, dict) and a.get('id') and a.get('name')]
        base = [c.get('base_str'), c.get('base_dex'), c.get('base_int')]
        if c.get('name') and asc and all(isinstance(x, int) for x in base):
            out.append(dict({'id': c['name'], 'base': base, 'start': start.get(i), 'ascendancies': asc},
                            **swapped(data, c.get('overridePairs'))))
    return out


def swaps(data, pairs):
    """Узлы, которые у класса или вознесения в игре другие (overridePairs выгрузки GGG: номер узла дерева -> номер
    узла-замены в skillOverrides): {id узла дерева: id замены}. Общее дерево GGG рисует для одного класса старта (у
    старта Witch / Sorceress — для Sorceress); у второго класса того же старта часть узлов рядом со стартом своя: у
    Witch «Необузданная мощь (Raw Power)» — «Массовое разрушение (Raw Destruction)». Место, соседи и вид узла те же,
    другие название и то, что узел даёт; лог называет взятый узел id узла дерева (ведьмы 2026-11-07 и 09: id
    witch_sorceress_notable1). Пара, у которой нет узла в данных, не идёт."""
    raw, over = data.get('nodes') or {}, data.get('skillOverrides') or {}
    out = {}
    for base, sub in (pairs.items() if isinstance(pairs, dict) else ()):
        b, s = raw.get(str(base)), over.get(str(sub))
        if isinstance(b, dict) and isinstance(s, dict) and b.get('id') and s.get('id'):
            out[b['id']] = s['id']
    return out


def swapped(data, pairs):
    """{'swap': swaps(…)}, когда замены есть, иначе {}: у класса без замен поля нет."""
    found = swaps(data, pairs)
    return {'swap': found} if found else {}


def faces(data, heroes):
    """Английские названия узлов-замен, которые называют классы и вознесения (swap): {id замены: название}."""
    names = {n['id']: clean(n.get('name')) for n in (data.get('skillOverrides') or {}).values()
             if isinstance(n, dict) and n.get('id')}
    ids = {sub for c in heroes for s in [c.get('swap')] + [a.get('swap') for a in c.get('ascendancies') or ()]
           for sub in (s or {}).values()}
    return {sid: names[sid] for sid in sorted(ids) if names.get(sid)}


def raw_stats(data):
    """Свойства каждого узла дерева героя, как их пишет GGG: {id: [свойство]} — без разметки, перенос строки внутри
    свойства сохранён (одно свойство игры бывает в две строки). Узлы восхождения входят, узлы-замены классов и
    вознесений (skillOverrides, см. swaps) — тоже, под своими id: своего места у них нет."""
    out = {}
    for n in data['nodes'].values():
        if not isinstance(n, dict) or not n.get('id') or 'x' not in n or 'y' not in n:
            continue
        if n.get('isMastery') or quest_reward(n):
            continue
        items = [plain(s).strip() for s in n.get('stats') or []]
        items = [s for s in items if s.strip()]
        if items:
            out[n['id']] = items
    for n in (data.get('skillOverrides') or {}).values():
        if isinstance(n, dict) and n.get('id') and n['id'] not in out:
            items = [s for s in (plain(s).strip() for s in n.get('stats') or []) if s.strip()]
            if items:
                out[n['id']] = items
    return out


def stats(data):
    """Что даёт каждый узел дерева героя: {id: [строки]} — текст GGG без разметки ссылок. Узлы восхождения
    сюда входят тоже (на карте их нет, но взятые героем узлы лог называет теми же id: по строкам видно,
    что они дают, — например атрибуты)."""
    return {nid: [p.strip() for s in items for p in s.split('\n') if p.strip()] for nid, items in raw_stats(data).items()}


RE_NUM = re.compile(r'[+-]?\d+(?:\.\d+)?')        # число строки стата: «+5», «12», «0.5», «-10»
RE_SLOT = re.compile(r'([+-]?)#')                  # место числа в шаблоне, со знаком шаблона, если он есть


def stat_rows(path):
    """Таблица статов Exiled Exchange 2 (<язык>-stats.ndjson): по записи на строку —
    {ref: английский шаблон с #, matchers: [{string, negate?, value?}]}. ref у записей одинаков во всех языках."""
    rows = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            # файлы под игру 1.0: свойства с одной английской строкой собраны в запись {resolve, stats: [записи]} — здесь
            # они идут по отдельности, как в файлах прежних версий (иначе их строки на узлах остались бы без перевода)
            inner = row.get('stats') if isinstance(row, dict) else None
            if isinstance(inner, list) and not row.get('ref'):
                rows.extend(r for r in inner if isinstance(r, dict))
            else:
                rows.append(row)
    return rows


def translator(en_rows, xx_rows):
    """Перевод строки «что даёт узел» с английского текста GGG на язык таблицы xx_rows: функция строка ->
    перевод или None. Шаблон ищется среди английских форм (числа — #), без учёта регистра; знак «+» перед числом
    у таблицы не пишется — пробуется и без него. Запись другого языка — по тому же ref; форма берётся та же:
    «уменьшение» (negate) — своей формой, форма для одного числа (value) — своей, если она есть. Числа идут
    в перевод по порядку, со своими знаками («+5 к силе»)."""
    other = {}
    for e in xx_rows:
        if isinstance(e, dict) and e.get('ref'):
            other.setdefault(e['ref'], e.get('matchers') or [])
    index = {}
    for e in en_rows:
        if not isinstance(e, dict) or not e.get('ref'):
            continue
        for m in e.get('matchers') or []:
            s = str(m.get('string') or '').strip()
            if s:
                index.setdefault(s.lower(), []).append((e['ref'], bool(m.get('negate')), m.get('value')))

    def pick(matchers, negate, value):
        same = [m for m in matchers if bool(m.get('negate')) == negate and str(m.get('string') or '').strip()]
        exact = [m for m in same if value is not None and m.get('value') == value]
        plain = [m for m in same if m.get('value') is None]
        return (exact or plain or [None])[0]

    def fill(text, nums):
        it = iter(nums)
        # у числа свой знак («+5»): знак шаблона перед ним не повторяется; двойной пробел таблицы — одним
        text = RE_SLOT.sub(lambda m: (lambda n: n if n[:1] in '+-' else m.group(1) + n)(next(it)), text)
        return ' '.join(text.split())

    def tr(line):
        nums = RE_NUM.findall(line)
        shape = RE_NUM.sub('#', line).strip()
        for cand in dict.fromkeys((shape, shape.replace('+#', '#'))):
            for ref, negate, value in index.get(cand.lower(), ()):
                m = pick(other.get(ref) or [], negate, value)
                if m is None:
                    continue
                text = str(m['string']).strip()
                if text.count('#') != len(nums):
                    continue
                return fill(text, nums)
        return None
    return tr


def lang_stats(what, en_rows, xx_rows):
    """Строки узлов (what — результат stats) на языке таблицы xx_rows: {id: [строки]}; строка без перевода
    остаётся английской. Второе значение — (сколько строк переведено, сколько всего)."""
    tr = translator(en_rows, xx_rows)
    out, done, total = {}, 0, 0
    for nid, lines in what.items():
        got = []
        for line in lines:
            total += 1
            t = tr(line)
            done += t is not None
            got.append(t if t is not None else line)
        out[nid] = got
    return out, (done, total)


# --- строки узлов словами игры на любом её языке: описания свойств (файлы игры) -----------------------------------

# Файлы описаний в источниках каталога (dat/): первым — описания пассивных умений (ключевые узлы, вознесение), за ним
# общие. Языки — коды каталога; упрощённого китайского клиента, который читает программа, нет.
DESC_FILES = ('passive_skill_stat_descriptions.csd.gz', 'stat_descriptions.csd.gz')
DESC_LANGS = {'Russian': 'ru', 'German': 'de', 'French': 'fr', 'Spanish': 'es', 'Portuguese': 'pt', 'Japanese': 'ja',
              'Korean': 'ko', 'Thai': 'th', 'Traditional Chinese': 'zh-Hant', 'Turkish': 'tr'}
PAGE_LANGS = ('ru', 'de', 'fr', 'es', 'pt', 'ja', 'ko', 'th', 'tr')     # языки страниц программы, кроме английского
# Строки интерфейса игры, которыми клиент сам пишет часть строк узла (их нет в описаниях свойств)
UI_ROWS = ('PassiveNodeGrantsPassivePoint', 'PassiveNodeGrantsPassivePoints', 'PassiveNodeGrantsSpecialisationPoint',
           'PassiveNodeGrantsSpecialisationPoints')
GRANTED = 'ItemDisplayGrantedSkillNoScaling'        # «Grants Skill: <underline>{{{0}}}» — узел даёт умение
RE_PLACE = re.compile(r'\{(\d*)(?::([^}]*))?\}')
RE_SLOTS = re.compile(r'[+-]?\{(\d*)(?::([^}]*))?\}|[+-]?\d+(?:\.\d+)?')
# обработчик описания -> как из числа на экране получить значение свойства (по нему выбирается форма строки языка)
UNDO = {'negate': -1, 'double': 0.5, 'negate_and_double': -0.5, 'divide_by_one_hundred': 100, 'divide_by_ten': 10,
        'milliseconds_to_seconds': 1000, 'per_minute_to_per_second': 60, 'times_twenty': 0.05, 'divide_by_two': 2,
        'divide_by_three': 3, 'divide_by_five': 5, 'divide_by_fifteen': 15, 'divide_by_fifty': 50,
        'deciseconds_to_seconds': 10}


def parse_descriptions(text):
    """Описания свойств игры (файл .csd, текст): [{ids: [коды], lang: {язык: [(условия, шаблон, обработчики)]}}].
    Условия — по одному на свойство («1|#», «#», «!0»); обработчики — [(имя, номер свойства с 1 или None)];
    шаблон — без разметки, «\\n» в нём — перенос строки."""
    out, cur, lang = [], None, None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith('description') and i + 1 < len(lines):
            head = lines[i + 1].split()
            n = int(head[0]) if head and head[0].isdigit() else 0
            cur, lang = {'ids': head[1:1 + n], 'lang': {}}, 'en'
            out.append(cur)
            i += 2
            continue
        if cur is not None and line.startswith('lang '):
            lang = DESC_LANGS.get(line[5:].strip().strip('"'))
            i += 1
            continue
        if cur is not None and line.isdigit():
            count = int(line)
            rows = []
            for v in lines[i + 1:i + 1 + count]:
                a, b = v.find('"'), v.rfind('"')
                if not 0 <= a < b:
                    continue
                words = v[b + 1:].split()
                handlers = [(w, int(words[k + 1]) if k + 1 < len(words) and words[k + 1].isdigit() else None)
                            for k, w in enumerate(words) if not w.isdigit()]
                rows.append((v[:a].split(), plain(v[a + 1:b]).replace('\\n', '\n'), handlers))
            if lang:
                cur['lang'][lang] = rows
            i += 1 + count
            continue
        i += 1
    return out


def read_descriptions(base):
    """Описания свойств из папки версии источников каталога (dat/*.csd.gz) по порядку DESC_FILES; нет — []."""
    import gzip
    out = []
    for name in DESC_FILES:
        path = Path(base) / 'dat' / name
        if path.is_file():
            out += parse_descriptions(gzip.decompress(path.read_bytes()).decode('utf-16'))
    return out


def ui_descriptions(base):
    """Строки интерфейса игры для строк узлов — в виде описаний с одним вариантом (UI_ROWS), и шаблон «узел даёт
    умение» по языкам ({язык: шаблон}). Нет таблицы ClientStrings — ([], {})."""
    import gzip
    path = Path(base) / 'dat' / 'ClientStrings.json.gz'
    if not path.is_file():
        return [], {}
    tab = json.loads(gzip.decompress(path.read_bytes()).decode('utf-8'))
    ids, texts = tab['columns']['Id'], tab['columns']['Text']
    at = {rid: k for k, rid in enumerate(ids)}
    langs = texts if isinstance(texts, dict) else {'en': texts}
    descs = []
    for rid in UI_ROWS:
        if rid in at:
            descs.append({'ids': [rid], 'lang': {lang: [([], plain(vals[at[rid]]), [])] for lang, vals in langs.items()
                                                 if isinstance(vals[at[rid]], str) and vals[at[rid]].strip()}})
    granted = {lang: vals[at[GRANTED]] for lang, vals in langs.items() if GRANTED in at and isinstance(vals[at[GRANTED]], str)}
    return descs, granted


def _slots(template):
    """Места чисел шаблона по порядку: [(номер свойства, формат) или (None, число, написанное в самом тексте)] и скелет:
    шаблон, где каждое число — «#» (знак перед местом входит в место), в одну строку, строчными."""
    marks, out, last, auto = [], [], 0, 0
    for m in RE_SLOTS.finditer(template):
        if m.group(0).lstrip('+-').startswith('{'):
            idx = int(m.group(1)) if m.group(1) else auto
            if not m.group(1):
                auto = idx + 1
            marks.append((idx, m.group(2) or ''))
        else:
            marks.append((None, m.group(0)))
        out += [template[last:m.start()], '#']
        last = m.end()
    out.append(template[last:])
    return marks, ' '.join(''.join(out).split()).lower()


def _shown(marks, nums):
    """Числа строки (nums) по местам шаблона (marks — _slots): {номер свойства: число на экране}. None — строка не этого
    шаблона: чисел другое количество, у одного свойства два разных или число, написанное в самом шаблоне, у строки другое
    («за каждые 12 уклонения» и «за каждые 6» — разные свойства игры с одним скелетом)."""
    if len(marks) != len(nums):
        return None
    out = {}
    for (idx, own), num in zip(marks, nums):
        if idx is None:
            if own.lstrip('+') != num.lstrip('+'):
                return None
        elif out.setdefault(idx, num) != num:
            return None
    return out


def _cond_ok(cond, value):
    if value is None or cond in ('#', ''):
        return True
    try:
        if cond.startswith('!'):
            return value != float(cond[1:])
        if '|' in cond:
            lo, hi = cond.split('|', 1)
            return (lo == '#' or value >= float(lo)) and (hi == '#' or value <= float(hi))
        return value == float(cond)
    except ValueError:
        return True


def desc_translator(descs, lang, granted=None, names=None, source='en'):
    """Перевод свойства узла (текст GGG без разметки, может быть в две строки) на язык lang словами игры: функция
    свойство -> [строки] или None. Вариант описания на языке строки (source, обычно английский) узнаётся по скелету
    (числа — «#»), числа идут в вариант языка lang по номерам свойств; форма языка — та же по счёту, а если у языка
    свои формы (единственное и множественное число) — по условиям на значения. «Узел даёт умение» — шаблоном игры,
    имя умения — словами игры на этом языке, если они известны (names: английское -> местное)."""
    index = {}
    for d in descs:
        for k, (_, tmpl, _) in enumerate(d['lang'].get(source) or ()):
            marks, skel = _slots(tmpl)
            index.setdefault(skel, []).append((d, k, marks))
    grant_en = granted.get(source) if granted else None
    grant_xx = granted.get(lang) if granted else None
    head = grant_en.split('<', 1)[0] if grant_en and '<' in grant_en else None

    def pick(d, k, shown):
        en_rows, rows = d['lang'][source], d['lang'].get(lang)
        if not rows and source != 'en':
            # у описания нет строки на этом языке — игра пишет её по-английски (имена: «Amanamu»)
            rows = d['lang'].get('en')
        if not rows:
            return None
        if len(rows) == len(en_rows) and all(r[0] == e[0] for r, e in zip(rows, en_rows)):
            return rows[k]
        conds, _, handlers = en_rows[k]
        raw = {}
        for i in range(len(d['ids'])):
            if i in shown:
                v = float(shown[i])
                for name, n in handlers:
                    base = re.sub(r'_\d?dp(_if_required)?$', '', name)
                    if n == i + 1 and base in UNDO:
                        v *= UNDO[base]
                raw[i] = v
            else:
                try:
                    raw[i] = float(conds[i]) if i < len(conds) else None
                except ValueError:
                    raw[i] = None
        return next((r for r in rows if all(_cond_ok(c, raw.get(i)) for i, c in enumerate(r[0]))),
                    rows[k] if k < len(rows) else None)

    def fill(row, en_handlers, shown):
        neg_en = {n for name, n in en_handlers if name.startswith('negate')}
        neg_xx = {n for name, n in row[2] if name.startswith('negate')}
        auto = [0]

        def one(m):
            idx = int(m.group(1)) if m.group(1) else auto[0]
            if not m.group(1):
                auto[0] = idx + 1
            num = shown.get(idx)
            if num is None:
                return m.group(0)
            if ((idx + 1) in neg_en) != ((idx + 1) in neg_xx):
                num = num[1:] if num.startswith('-') else '-' + num.lstrip('+')
            sign = '-' if num.startswith('-') else '+' if '+' in (m.group(2) or '') else ''
            return sign + num.lstrip('+-')
        return RE_PLACE.sub(one, row[1])

    def tr(item):
        text = ' '.join(item.split())
        if head and grant_xx and text.startswith(head) and len(text) > len(head):
            name = text[len(head):].strip()
            local = (names or {}).get(name) or name
            # «{{» и «}}» шаблона — сами скобки разметки, {0} — имя умения
            body = re.sub(r'\{\{|\}\}|\{0\}', lambda m: {'{{': '{', '}}': '}'}.get(m.group(0), local), grant_xx)
            return [' '.join(plain(body).split())]
        skel = ' '.join(RE_NUM.sub('#', text).split()).lower()
        nums = RE_NUM.findall(text)
        for d, k, marks in index.get(skel, ()):
            shown = _shown(marks, nums)
            if shown is None:
                continue
            row = pick(d, k, shown)
            if row is None:
                continue
            out = [' '.join(x.split()) for x in fill(row, d['lang'][source][k][2], shown).split('\n')]
            if any(RE_PLACE.search(x) for x in out):
                continue
            return [x for x in out if x]
        return None
    return tr


def stat_reader(descs, source='en'):
    """Свойство узла (текст GGG без разметки, может быть в две строки) -> [(код свойства игры, значение)] по описаниям
    свойств игры: вариант описания узнаётся по скелету, как в desc_translator; значение — число на экране со знаком игры
    (negate — минус): в единицах строки, как у чисел каталога и копии предмета — «0.5% в секунду» складывается с «1.5% в
    секунду» с доспеха. Условия варианта проверяет число, которое игра хранит в свойстве (обратный обработчик описания:
    divide_by_one_hundred — ×100, в секунду — ×60). Свойство, числа которого на экране нет, берёт число из условия
    варианта («1» у флага; «1000» у строки «…на секунду позже» — 1: единица — у вариантов того же описания, что число
    пишут). Строка об одном свойстве, в которой игра его числа не пишет («Evasion Rating from Equipped Helmet, Gloves and
    Boots is doubled»; ключевой узел: «Convert 100% of maximum Energy Shield to maximum Mana» — числа тут слова самой
    строки), — признак: 1, если условие — «от 1» или написание у неё одно. None — свойство не узнано."""
    index = {}

    def undo(handlers, i):
        """Во сколько раз число игры i-го свойства описания больше числа строки (со знаком: negate)."""
        k = 1.0
        for name, n in handlers:
            base = re.sub(r'_\d?dp(_if_required)?$', '', name)
            if n == i + 1 and base in UNDO:
                k *= UNDO[base]
        return k

    def unit(d, i):
        """То же без знака — по вариантам описания, что число пишут; не пишет ни один — 1 (числа у строки нет)."""
        return next((abs(undo(h, i)) for _c, t, h in d['lang'][source] if any(n == i for n, _plus in _slots(t)[0])), 1.0)

    for d in descs:
        for k, (_, tmpl, _) in enumerate(d['lang'].get(source) or ()):
            marks, skel = _slots(tmpl)
            index.setdefault(skel, []).append((d, k, marks))

    def read(item):
        text = ' '.join(item.split())
        skel = ' '.join(RE_NUM.sub('#', text).split()).lower()
        nums = RE_NUM.findall(text)
        # Одна строка бывает у свойства предмета (local_…: «#% increased Armour» меняет сам доспех) и у свойства героя —
        # у узла дерева свойство всегда героя: такие описания пробуются первыми
        cands = sorted(index.get(skel, ()), key=lambda c: any(i.startswith('local_') for i in c[0]['ids']))
        for d, k, marks in cands:
            shown = _shown(marks, nums)
            if shown is None:
                continue
            conds, _, handlers = d['lang'][source][k]
            out, got = [], {}
            for i, sid in enumerate(d['ids']):
                if i in shown:
                    k_ = undo(handlers, i)
                    v = float(shown[i]) * k_
                    said = float(shown[i]) if k_ > 0 else -float(shown[i])
                else:
                    cond = conds[i] if i < len(conds) else ''
                    if len(d['ids']) == 1 and all(own is None for own, _t in marks):
                        # признак: места числа в строке нет — «Evasion Rating … is doubled», «Convert 100% of maximum Energy Shield
                        # to maximum Mana» (100 — число самого текста). Число — наименьшее, с которым игра эту строку пишет
                        cond = cond[:-2] if cond.endswith('|#') else '1' if cond == '#' and len(d['lang'][source]) == 1 else cond
                    try:
                        v = float(cond) if cond not in ('#', '') and '|' not in cond and not cond.startswith('!') else None
                    except ValueError:
                        v = None
                    said = round(v / unit(d, i), 4) if v is not None else None
                if v is not None:
                    got[sid] = v
                    out.append((sid, int(said) if said == int(said) else said))
            # вариант описания подходит, только когда значения проходят его условия (у «increased» и «reduced» — свои)
            if all(_cond_ok(c, got.get(d['ids'][i])) for i, c in enumerate(conds) if i < len(d['ids'])):
                return out
        return None
    return read


def node_values(raw, read):
    """Что даёт каждый узел числами по кодам свойств (stat_reader): ({id: [[код свойства, значение]]}, {id: [свойства,
    которых описания не знают]}). Свойство читается целиком, а нет — по строкам (как page_stats)."""
    out, odd = {}, {}
    for nid, items in raw.items():
        got = []
        for item in items:
            whole = read(item)
            if whole is not None:
                got += [list(x) for x in whole]
                continue
            for part in (x.strip() for x in item.split('\n') if x.strip()):
                one = read(part)
                if one is None:
                    odd.setdefault(nid, []).append(part)
                else:
                    got += [list(x) for x in one]
        if got:
            out[nid] = got
    return out, odd


def write_values(raw, descs, target):
    """Числа статов узлов (node_values) — в файл target; ответ: (target, свойства, которых описания не знают)."""
    vals, odd = node_values(raw, stat_reader(descs))
    with open(target, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(vals, f, ensure_ascii=False, separators=(',', ':'))
    return target, odd


def page_stats(raw, tr_desc, tr_line=None):
    """Строки узлов на языке: {id: [строки]} по свойствам raw (raw_stats). Свойство переводится целиком (описанием
    игры), а нет — по строкам: описанием, потом таблицей tr_line; чего нет нигде, остаётся английским. Второе
    значение — (сколько английских строк переведено, сколько всего)."""
    out, done, total = {}, 0, 0
    for nid, items in raw.items():
        got = []
        for item in items:
            parts = [x.strip() for x in item.split('\n') if x.strip()]
            total += len(parts)
            whole = tr_desc(item) if tr_desc else None
            if whole:
                got += whole
                done += len(parts)
                continue
            for part in parts:
                t = tr_desc(part) if tr_desc else None
                t = t or ([tr_line(part)] if tr_line and tr_line(part) else None)
                done += t is not None
                got += t or [part]
        out[nid] = got
    return out, (done, total)


def skill_names(catalog_data, lang):
    """Названия умений и предметов из игры на языке lang по английскому (каталог: камни, базы, names-<язык>) — для
    строки «узел даёт умение». Нет каталога — {}."""
    import gzip
    try:
        ver = (Path(catalog_data) / 'current.txt').read_text(encoding='utf-8').strip()
        base = Path(catalog_data) / ver
        layer = json.loads((base / ('lang-%s.json' % lang)).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    pack = base / ('names-%s.json.gz' % lang)
    if pack.is_file():
        out.update((json.loads(gzip.decompress(pack.read_bytes()).decode('utf-8')).get('names') or {}))
    for part in ('bases', 'gems'):
        out.update(layer.get(part) or {})
    return out


def catalog_langs(sources):
    """Языки, для которых в папке версии каталога лежит таблица статов: {язык: путь}; английская — отдельно
    (None, если её нет). Папку версии называет current.txt."""
    try:
        ver = (sources / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        return None, {}
    base = sources / ver
    en = base / 'en-stats.ndjson'
    found = {p.name[:-len('-stats.ndjson')]: p for p in sorted(base.glob('*-stats.ndjson'))}
    found.pop('en', None)
    return (en if en.is_file() else None), found


def main(argv):
    src = Path(argv[1]) if len(argv) > 1 else SOURCE
    dst = Path(argv[2]) if len(argv) > 2 else TARGET
    dst_stats = Path(argv[3]) if len(argv) > 3 else STATS
    sources = Path(argv[4]) if len(argv) > 4 else CATALOG_SOURCES
    with open(src, encoding='utf-8') as f:
        data = json.load(f)
    geo = build(data)
    with open(dst, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(geo, f, ensure_ascii=False, separators=(',', ':'))
    # восхождения — рядом, своим файлом: у каждого своё маленькое дерево и свои очки
    asc = ascendancies(data)
    asc_file = dst.with_name('ascendancy.json')
    with open(asc_file, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(asc, f, ensure_ascii=False, separators=(',', ':'))
    print('восхождения: %d, узлов %d, связей %d, умений с узлов %d, записано: %s, %d байт'
          % (len(asc['trees']), len(asc['nodes']), len(asc['edges']), len(asc['grants']), asc_file, asc_file.stat().st_size))
    what = stats(data)
    with open(dst_stats, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(what, f, ensure_ascii=False, separators=(',', ':'))
    print('строки статов: у %d узлов, записано: %s, %d байт' % (len(what), dst_stats, dst_stats.stat().st_size))
    # на языках страниц: описания свойств игры, запасной путь — таблица Exiled Exchange 2 (если она есть у языка)
    en, langs = catalog_langs(sources)
    try:
        base = sources / (sources / 'current.txt').read_text(encoding='utf-8').strip()
    except OSError:
        base = None
    descs = read_descriptions(base) if base else []
    ui, granted = ui_descriptions(base) if base else ([], {})
    raw = raw_stats(data)
    for code in sorted(set(PAGE_LANGS) | set(langs)):
        tr_line = translator(stat_rows(en), stat_rows(langs[code])) if en is not None and code in langs else None
        tr_desc = desc_translator(ui + descs, code, granted, skill_names(sources.parent / 'data', code)) if descs else None
        if tr_desc is None and tr_line is None:
            continue
        out, (done, total) = page_stats(raw, tr_desc, tr_line)
        target = dst_stats.with_name('treestats.%s.json' % code)
        with open(target, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(out, f, ensure_ascii=False, separators=(',', ':'))
        print('строки статов, %s: переведено %d из %d, записано: %s, %d байт'
              % (code, done, total, target, target.stat().st_size))
    if descs:
        target, odd = write_values(raw, ui + descs, dst_stats.with_name('treevalues.json'))
        print('числа статов: не узнано свойств %d, записано: %s, %d байт'
              % (sum(len(v) for v in odd.values()), target, target.stat().st_size))
    kinds = [0] * 6
    for n in geo['nodes']:
        kinds[n[3]] += 1
    print('узлов: %d (малых %d, «Характеристика» %d, значимых %d, ключевых %d, гнёзд %d, стартов %d), связей: %d (дуг %d)'
          % (len(geo['nodes']), *kinds, len(geo['edges']), sum(1 for e in geo['edges'] if len(e) == 4)))
    print('зачарование: эмоций %d, узлов с рецептом %d, из них без места на дереве %d'
          % (len(geo['anoint']['emotions']), len(geo['anoint']['nodes']),
             sum(1 for r in geo['anoint']['nodes'].values() if len(r) > 2)))
    print('записано: %s, %d байт' % (dst, dst.stat().st_size))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
