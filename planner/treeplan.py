# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Правка дерева пассивных умений со страницы: версии дерева записываются в файл плана.

Версия — дерево целиком, каким оно должно быть на своём отрезке забега (до вознесения, до карт, карты):
название и полный порядок узлов от старта класса. С какого шага версия действует, она сама не говорит:
её называет этап билда (раздел stages). Правят версии на вкладке «Дерево» страницы «Билд»; страница
присылает полный набор версий вместе с остальными разделами билда (server.tree_section), версию — списком
[{id, attr?}]. Здесь список проверяется по данным дерева
(узлы существуют, не повторяются, каждый примыкает к взятым раньше или к старту класса — старт в игре
взят всегда; такой порядок можно пройти в игре), превращается в записи плана (id, название, вид, атрибут) и вписывается в раздел "tree"
файла. Остальной текст файла не меняется: это проверяется перед записью, а прежний файл
сохраняется копией.

Так же правится дерево атласа — раздел "atlas" того же файла (данные — atlas.json, их собирает
atlasgeo.py). Отличий два: деревьев в атласе несколько, у каждого свой корень, поэтому узел может
примыкать к любому корню; и раздела в файле сначала нет — первая запись его создаёт.
"""
import copy
import itertools
import json
import math
import os
import re
import shutil
import time
from pathlib import Path
import datafile
import i18n
from i18n import tr

ATTRS = ('str', 'dex', 'int')                 # что можно выбрать в узле «Характеристика»
# какими словами атрибут бывает записан в файлах: id, английское и русское название, сокращение
ATTR_WORDS = {'str': 'str', 'strength': 'str', 'сила': 'str', 'сил': 'str',
              'dex': 'dex', 'dexterity': 'dex', 'ловк': 'dex', 'ловкость': 'dex',
              'int': 'int', 'intelligence': 'int', 'инт': 'int', 'интеллект': 'int'}
KINDS = {1: 'attribute', 2: 'notable', 3: 'keystone', 4: 'socket'}   # вид узла в tree.json -> поле kind
SMALL, ATTRIBUTE, START = 0, 1, 5
NOTABLE, KEYSTONE, SOCKET = 2, 3, 4       # дерево героя: значимый и ключевой узлы, гнездо самоцвета
CHOICE = 3           # в атласе узел вида 3 — узел с выбором: взяв его, выбирают один из вариантов
MAX_NODES = 700      # столько узлов в одной версии не бывает: у героя очков около ста двадцати, в атласе 530 узлов
MAX_VERSIONS = 40    # версий дерева в одном плане
MAX_NAME = 60        # длина названия версии
RE_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,39}')
KEEP_BACKUPS = 20    # сколько прежних версий файла хранить


def sorts(tree, ascendancy=None):
    """Сорта узлов словами правил о числах узлов (раздел passives таблицы статов каталога): {id: small | attribute | notable |
    keystone | socket | start} — узлы дерева героя; узлы Восхождения — теми же словами с «asc.» впереди: «Small Passive Skills»
    игры — узлы дерева, а не его (сверено с окном героя сайта лестницы). tree и ascendancy — данные узлов (load_geo)."""
    words = {**KINDS, SMALL: 'small', START: 'start'}
    out = {nid: 'asc.' + words.get(k, '') for nid, k in ((ascendancy or {}).get('kind') or {}).items()}
    out.update({nid: words.get(k, '') for nid, k in ((tree or {}).get('kind') or {}).items()})
    return out


def attr_id(word):
    """Атрибут, как бы он ни был записан: «int», «Intelligence», «инт» -> 'int'. Не атрибут — None."""
    return ATTR_WORDS.get(str(word or '').strip().lower())


def with_default(nodes, default, geo=None):
    """Узлы версии для страницы: [{id, attr?}], где прежний атрибут дерева «по умолчанию» (поле attr раздела
    tree в старых файлах) записан каждому узлу «Характеристика», у которого своего нет. Общего «по
    умолчанию» у дерева больше нет: атрибут узла выбирает автор, узел без выбора — пустой. Что узел —
    «Характеристика», говорят данные дерева (geo), а без них — поле kind его записи."""
    kinds, default = (geo or {}).get('kind') or {}, attr_id(default)
    out = []
    for n in nodes or []:
        if not (isinstance(n, dict) and n.get('id')):
            continue
        attr = n.get('attr')
        if not attr and default:
            generic = kinds[n['id']] == ATTRIBUTE if n['id'] in kinds else n.get('kind') == KINDS[ATTRIBUTE]
            attr = default if generic else None
        rec = {'id': n['id'], 'attr': attr} if attr else {'id': n['id']}
        # узел атласа с выбором: номер выбранного варианта
        if isinstance(n.get('opt'), int) and not isinstance(n.get('opt'), bool) and n['opt'] > 0:
            rec['opt'] = n['opt']
        out.append(rec)
    return out


class Faced(dict):
    """Строки или числа узлов ({id: …}) для героя одного класса (faced): у узлов, которые класс и вознесение меняют на
    свои, — то, что даёт замена. face — {id узла дерева: id замены}: по нему текст, который помнит id узла
    (i18n.NodeLine, attrneed.node_name), берётся по id замены."""
    face = {}


def face(geo, hero):
    """Какие узлы дерева у героя этого класса и вознесения в игре другие: {id узла дерева: id узла-замены} — замены
    класса (classes[].swap) и его вознесения (ascendancies[].swap), treegeo.swaps. hero — {class, ascendancy}
    английскими именами, как их пишет план; класс не назван или не знаком — замен нет."""
    hero = hero if isinstance(hero, dict) else {}
    cls = ((geo or {}).get('classes') or {}).get(hero.get('class'))
    if not isinstance(cls, dict):
        return {}
    out = dict(cls.get('swap') or {})
    for a in cls.get('ascendancies') or ():
        if isinstance(a, dict) and a.get('name') and a.get('name') == hero.get('ascendancy'):
            out.update(a.get('swap') or {})
    return out


def faced(data, swap):
    """data ({id узла: строки или числа}) для героя с заменами swap (face): у заменённого узла — то, что даёт его
    замена (нет её в data — у узла ничего). Замен нет — data как есть."""
    if not swap:
        return data
    out = Faced(data)
    for base, sub in swap.items():
        if sub in data:
            out[base] = data[sub]
        else:
            out.pop(base, None)
    out.face = dict(swap)
    return out


def load_geo(path):
    """Данные дерева из tree.json или atlas.json (их собирают treegeo.py и atlasgeo.py): виды и названия
    узлов, соседи. Название — как в клиенте игры, если файл его знает (слой ru), иначе английское.
    forest — деревьев в файле несколько, у каждого свой корень (атлас)."""
    geo = datafile.plain(datafile.raw(path))
    ids = [n[0] for n in geo['nodes']]
    near = {i: set() for i in ids}
    for e in geo['edges']:
        a, b = ids[e[0]], ids[e[1]]
        near[a].add(b)
        near[b].add(a)
    ru = geo.get('ru') or {}
    return {'kind': {n[0]: n[3] for n in geo['nodes']}, 'name': {n[0]: ru.get(n[4]) or n[4] for n in geo['nodes']},
            'en': {n[0]: n[4] for n in geo['nodes']},      # как узел назван в данных игры
            'near': near, 'at': {n[0]: (n[1], n[2]) for n in geo['nodes']}, 'forest': bool(geo.get('trees')),
            # лес (атлас, восхождения): деревья и в каком из них узел; восхождение — какое умение даёт узел
            'trees': geo.get('trees') or [], 'treeOf': {n[0]: n[5] for n in geo['nodes'] if len(n) > 5},
            'grants': geo.get('grants') or {}, 'parents': geo.get('parents') or {},
            # восхождение: узлы, что дают обычные очки дерева героя ({id: N}, grantedPassivePoints выгрузки GGG)
            'points': geo.get('points') or {},
            'free': geo.get('free') or [],                     # восхождение: узлы, которые очка не стоят
            # с какими атрибутами начинает класс узла старта: {id узла: [сила, ловкость, интеллект]} (дерево героя)
            'starts': geo.get('starts') or {},
            # классы героя: {имя: {base: [сила, ловкость, интеллект], start: id узла старта, ascendancies: [{id, name,
            # swap?}], swap?}} — swap: узлы, которые у класса (вознесения) в игре другие (face)
            'classes': {c['id']: c for c in geo.get('classes') or [] if isinstance(c, dict) and c.get('id')},
            'faces': geo.get('faces') or {},                   # английские названия узлов-замен
            # узлы, которые берут зачарованием амулета, и их рецепты (дерево героя; см. treegeo.anoints)
            'anoint': geo.get('anoint') or {},
            # узлы с условием и нужные им узлы, которые стоят не в этом дереве (treegeo.needed; судит locked)
            'needs': geo.get('needs') or {}, 'openers': geo.get('openers') or {},
            'hidden': set(geo.get('hidden') or ())}            # скрытые узлы: очками дерева их не взять


def one_tree(geo, name):
    """Данные леса восхождений (ascendancy.json), в которых оставлено одно дерево — восхождения name (английское
    название из данных GGG: Disciple of Varashta): узлы чужих восхождений план брать не может. None — такого
    восхождения в данных нет (или name пустое)."""
    trees = (geo or {}).get('trees') or []
    k = next((i for i, t in enumerate(trees) if name and t.get('name') == name), None)
    if k is None:
        return None
    mine = {nid for nid, t in geo['treeOf'].items() if t == k}
    return dict(geo, kind={nid: v for nid, v in geo['kind'].items() if nid in mine},
                near={nid: v & mine for nid, v in geo['near'].items() if nid in mine},
                trees=[trees[k]], treeOf={nid: 0 for nid in mine},
                grants={nid: s for nid, s in (geo.get('grants') or {}).items() if nid in mine},
                parents={nid: p for nid, p in (geo.get('parents') or {}).items() if nid in mine},
                needs={nid: v for nid, v in (geo.get('needs') or {}).items() if nid in mine}, root=trees[k].get('id'))


def check(versions, tree, geo):
    """Проверяет присланные версии. Возвращает ({id версии: [{id, attr?}]}, замечания)."""
    problems, out = [], {}
    known = {ph.get('id') for ph in (tree or {}).get('phases') or [] if isinstance(ph, dict)}
    if not isinstance(versions, list) or not versions:
        return {}, [tr('нет ни одной версии дерева')]
    for v in versions:
        if not (isinstance(v, dict) and isinstance(v.get('id'), str) and isinstance(v.get('nodes'), list)):
            problems.append(tr('версия записана не так: нужны id и список узлов'))
            continue
        vid = v['id']
        if vid not in known:
            problems.append(tr('версии «%s» в плане нет') % vid)
            continue
        if vid in out:
            problems.append(tr('версия «%s» прислана дважды') % vid)
            continue
        nodes = _nodes(vid, v['nodes'], geo, problems)
        if nodes is not None:
            out[vid] = nodes
    return (out if not problems else {}), problems


def _said(geo, nid, names=None):
    """Как назвать узел в отказе — названием игры на языке страницы (i18n.NodeName), а узел, которого в дереве нет, — как его записал
    план. names — {id: название на языке кода}. Код («jewel_slot1969») автор не видел."""
    en = (geo.get('en') or {}).get(nid) if isinstance(nid, str) else None
    name = ((names or {}).get(nid) or (geo.get('name') or {}).get(nid)) if isinstance(nid, str) else None
    return i18n.NodeName(name or en or str(nid), nid, en)


def locked(ids, geo, held=()):
    """Узлы, которые игра в их очередь взять не даст: {id узла: [каких узлов ему не хватает]}. У узла бывает условие (geo['needs'],
    treegeo.needed): ВСЕ названные узлы взяты раньше него. ids — узлы версии по порядку; held — что герой держит кроме них: узлы
    восхождения, узлы с предметов.

    Записать такую версию можно — план, записанный раньше, иначе было бы не поправить; о ней говорит «Проверка билда»
    (buildcheck). Карта редактора сама таких не делает: путь идёт в обход, а узел с условием берут вместе с нужными (admin.html,
    teLack)."""
    needs, have, out = geo.get('needs') or {}, set(held), {}
    for nid in ids:
        lack = [x for x in needs.get(nid) or () if x not in have]
        if lack:
            out[nid] = lack
        have.add(nid)
    return out


def loose_nodes(ids, geo, roots, gifts=(), links=False):
    """Узлы версии дерева героя (ids) без пути от старта (roots), которые игра даёт взять и так: {id узла: {узлы, из которых
    раньше него нужен хотя бы один}} — гнездо самоцвета или взятый ключевой узел. Источники — geo['loose'] (jewels.loose):
    самоцвет вокруг любого одного ключевого узла (by: keystone), самоцвет-кольцо вокруг своего гнезда (socket) — каждый у героя
    один и стоит в своём взятом гнезде — и узел Восхождения вокруг каждого взятого ключевого (taken; сами ключевые он не даёт).
    Узел без пути другим опоры не даёт, но взят, как все: в его гнездо ставят самоцвет, вокруг него действует узел
    Восхождения. gifts — узлы, которые версии дают предметы (гнездо от зачарования амулета).

    Без пути берут и узел, которого ждёт узел с условием, а путь к нему идёт только через него (_awaited): потом он со стартом и
    соединён, но взят раньше. Источника такому не нашлось — к нему был свой путь, и его сняли, когда узел с условием уже взяли: в игре
    он держится через него. Тогда версия судится по одним связям (links).

    Источник, который план уже взял (given — узел Восхождения отмечен в его версии), в счёт идёт сразу. Прочие — только если с
    ними сходится всё, что осталось: из наборов источников берутся самые короткие, подойдёт любой. Не сходится ни с одним — это
    разрыв, в игре такую версию не пройти. Так же считает страница (admin.html, teLoose)."""
    rules = geo.get('loose') or ()
    if not rules:
        return {}
    held, queue = set(), [x for x in ids if geo['near'].get(x, set()) & roots]
    while queue:
        x = queue.pop()
        if x not in held:
            held.add(x)
            queue += geo['near'][x] & ids
    left, held = ids - held, held | {x for x in gifts if x in geo['kind']}
    wait = set() if links else _awaited(ids, left, geo, roots)
    left, held = left | wait, held - wait
    if not left:
        return {}
    geo = dict(geo, keys=[x for x, kind in geo['kind'].items() if kind == KEYSTONE])
    given, rest = [r for r in rules if r.get('given')], [r for r in rules if not r.get('given')]
    need = _around(held, left, given, geo)
    held, left = held | set(need), left - set(need)
    if not left:
        return need
    for size in range(1, len(rest) + 1):
        found = {}
        for some in itertools.combinations(rest, size):
            gems, taken = [r for r in some if r['by'] != 'taken'], given + [r for r in some if r['by'] == 'taken']
            for way in _ways(held, left, gems, taken, geo):
                for x, by in way.items():
                    found.setdefault(x, set()).update(by)
        if found:
            return {**need, **found}
    return loose_nodes(ids, geo, roots, gifts, links=True) if wait else need


def _awaited(ids, left, geo, roots):
    """Узлы версии, которых ждёт узел с условием (geo['needs']), а путь к ним идёт только через него: «Дар Вириди (Viridi's Boon)» стоит
    между двумя нужными ему — до одного дошёл путь, другой взят раньше. left — узлы, к которым пути нет вовсе. Условие, для которого
    нужного узла в версии нет, о порядке не говорит."""
    needs = {x: set(geo['needs'][x]) for x in ids & set(geo.get('needs') or ())}
    needs = {x: need for x, need in needs.items() if need <= ids}
    out = set()
    while needs:
        got, lone, new = set(), left | out, True
        while new:                                  # что берут путём, когда left и out уже взяты
            new = {x for x in ids - got if needs.get(x, set()) <= got | lone and geo['near'][x] & (got | roots)}
            got |= new
        waits = {x for x in ids - got - lone if geo['near'][x] & got}
        more = {y for x in waits for y in needs[x]} - got - lone - waits
        if not more:
            break
        out |= more
    return out


def _around(held, left, taken, geo):
    """Узлы из left, которые узел Восхождения (taken) даёт взять вокруг взятых (held) ключевых узлов: {узел: {эти ключевые}}."""
    at, kind = geo['at'], geo['kind']
    keys = [k for k in geo['keys'] if k in held] if taken else ()
    out = {x: {k for k in keys if any(math.dist(at[k], at[x]) <= r['radius'] for r in taken)} for x in left if kind[x] != KEYSTONE}
    return {x: by for x, by in out.items() if by}


def _ways(held, left, gems, taken, geo, seats=()):
    """Способы взять без пути все узлы left: каждый самоцвет из gems — по разу, узел Восхождения taken — везде, где действует. Способ
    — {узел: {узлы, из которых раньше него нужен хотя бы один}}. seats — в каких гнёздах могут стоять самоцветы, уже
    поставленные этим способом."""
    at, kind = geo['at'], geo['kind']
    near = _around(held, left, taken, geo)
    held, left = held | set(near), left - set(near)
    if not left:
        yield near
        return
    socks = {x for x in held if kind[x] == SOCKET}
    # что обязан накрыть последний самоцвет: всё, что осталось, а с узлом Восхождения — ключевые узлы: остальное он откроет вокруг них
    must = [x for x in left if kind[x] == KEYSTONE] if taken else []
    must = must or left
    for n, r in enumerate(gems):
        rest = gems[:n] + gems[n + 1:]
        spots = ([(k, socks, 0, r['radius']) for k in geo['keys']] if r['by'] == 'keystone' else
                 [(s, {s}, lo, hi) for s in socks for _n, lo, hi in r['rings']])
        for centre, seat, lo, hi in spots:
            fits = lambda x: lo <= math.dist(at[centre], at[x]) <= hi        # noqa: E731, B023
            if not rest and not all(map(fits, must)):
                continue
            inside = {x for x in left if fits(x)}
            if inside and _seated(seats + (seat,)):
                for way in _ways(held | inside, left - inside, rest, taken, geo, seats + (seat,)):
                    yield {**near, **dict.fromkeys(inside, seat), **way}


def _seated(seats):
    """Каждому самоцвету хватает своего гнезда: seats — в каких гнёздах может стоять каждый."""
    return not seats or any(_seated([s - {x} for s in seats[1:]]) for x in seats[0])


def _nodes(vid, raw, geo, problems, names=None, gifts=()):
    """Узлы одной версии: [{id, attr?, opt?}] или None, если с ними что-то не так (замечание — в problems).
    gifts — узлы, которые версии дают предметы: гнездо самоцвета бывает и от зачарования амулета (loose_nodes).
    attr — атрибут узла «Характеристика» дерева героя; opt — номер выбранного варианта у узла атласа с
    выбором (сколько вариантов у узла, говорит geo['opts'], если они известны)."""
    if len(raw) > MAX_NODES:
        problems.append(tr('версия «%s»: узлов больше %d') % (vid, MAX_NODES))
        return None
    nodes, seen, mine, loose, lone = [], set(), set(), None, set()
    for n in raw:
        nid = n.get('id') if isinstance(n, dict) else None
        kind = geo['kind'].get(nid) if isinstance(nid, str) else None
        if kind is None or kind == START:
            problems.append(tr('версия «%s»: узла «%s» нет в дереве') % (vid, _said(geo, nid, names)))
            return None
        if nid in seen:
            problems.append(tr('версия «%s»: узел «%s» записан дважды') % (vid, _said(geo, nid, names)))
            return None
        attr = n.get('attr')
        if attr is not None and (attr not in ATTRS or kind != ATTRIBUTE):
            problems.append(tr('версия «%s», узел «%s»: атрибут бывает только str, dex или int и только '
                            'у узла «Характеристика»') % (vid, _said(geo, nid, names)))
            return None
        opt = n.get('opt')
        if opt is not None:
            top = (geo.get('opts') or {}).get(nid)
            if (isinstance(opt, bool) or not isinstance(opt, int) or opt < 1 or kind != CHOICE or not geo.get('forest')
                    or (top is not None and opt > top)):
                problems.append(tr('версия «%s», узел «%s»: вариант — это номер с единицы%s, и только у узла атласа '
                                'с выбором') % (vid, _said(geo, nid, names), tr(' до %d') % top if top else ''))
                return None
        # Порядок должен проходиться в игре: узел примыкает к взятому раньше или к старту класса. Старт в игре
        # взят всегда: новая ветка растёт от него в любой момент, не только первым узлом. Старт версии — тот,
        # к которому примыкает её первый узел: от старта чужого класса дерево героя не растёт. В атласе деревьев
        # несколько: там узел может примыкать к корню любого из них.
        # Сосед, взятый без пути (lone), не опора, пока путь не дойдёт до него самого.
        near = [x for x in geo['near'].get(nid, ()) if x not in lone]
        roots = {x for x in near if geo['kind'].get(x) == START}
        if not seen:
            mine = roots
        by_root = bool(roots) and bool(geo.get('forest') or roots & mine)
        if not by_root and not any(x in seen for x in near):
            # без пути узел берут, когда уже взято то, вокруг чего источник действует: гнездо самоцвета, ключевой узел
            if loose is None:
                ids = {x['id'] for x in raw if isinstance(x, dict) and isinstance(x.get('id'), str) and x['id'] in geo['kind']}
                loose = loose_nodes(ids, geo, mine, gifts)
            by_root = any(x in seen or x in gifts for x in loose.get(nid, ()))
            lone.add(nid)
        if not (by_root or any(x in seen for x in near)):
            problems.append(tr('версия «%s»: узел «%s» стоит раньше своих соседей — такой порядок '
                            'в игре не пройти') % (vid, _said(geo, nid, names)))
            return None
        seen.add(nid)
        queue = [nid] if lone and nid not in lone else []
        while queue:                                # путь дошёл и до взятого без пути: дальше он растёт и от него
            met = lone & geo['near'].get(queue.pop(), set())
            lone -= met
            queue += met
        rec = {'id': nid, 'attr': attr} if attr else {'id': nid}
        if opt:
            rec['opt'] = opt
        nodes.append(rec)
    return nodes


MAX_ITEMS = 8        # узлов с предметов у одной версии


def _items(vid, raw, nodes, geo, slots, problems, names=None):
    """Узлы версии, которые дают предметы (зачарование амулета): [{id, slot}] или None, если с ними что-то не так
    (замечание — в problems). Узел — из тех, что берут зачарованием (карта дерева, раздел anoint); в пути версии его
    нет — очко на него не тратят; слот — слот билда (slots — {id: название} или только их id; None — не проверять); на одном
    предмете один узел: новое зачарование заменяет прежнее."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_ITEMS:
        problems.append(tr('версия «%s»: узлы с предметов записаны не так') % vid)
        return None
    known = ((geo or {}).get('anoint') or {}).get('nodes') or {}
    word = lambda s: (slots.get(s) if isinstance(slots, dict) else None) or s        # noqa: E731
    path = {n['id'] for n in nodes}
    out, seen, per = [], set(), {}
    for x in raw:
        nid = x.get('id') if isinstance(x, dict) else None
        slot = x.get('slot') if isinstance(x, dict) else None
        if not isinstance(slot, str):
            problems.append(tr('версия «%s»: узлы с предметов записаны не так') % vid)
            return None
        if not isinstance(nid, str) or nid not in known:
            problems.append(tr('версия «%s»: узел «%s» зачарованием не берут') % (vid, _said(geo or {}, nid, names)))
            return None
        if nid in seen:
            problems.append(tr('версия «%s»: узел «%s» с предмета записан дважды') % (vid, _said(geo, nid, names)))
            return None
        if nid in path:
            problems.append(tr('версия «%s»: узел «%s» и в пути версии, и с предмета — оставьте одно') % (vid, _said(geo, nid, names)))
            return None
        if slots is not None and slot not in slots:
            problems.append(tr('версия «%s», узел «%s»: в билде нет слота «%s»') % (vid, _said(geo, nid, names), word(slot)))
            return None
        per[slot] = per.get(slot, 0) + 1
        if per[slot] > 1:
            problems.append(tr('версия «%s»: на предмете один узел — в слоте «%s» их больше') % (vid, word(slot)))
            return None
        seen.add(nid)
        out.append({'id': nid, 'slot': slot})
    return out


def _without(out, ids, problems, was=None):
    """Запасная версия (поле without): действует вместо версии, пока узлов, которые та берёт с предметов, на надетых
    предметах нет (core.derive). Бывает только у версии с такими узлами; это другая версия того же набора; по цепочке
    запасных круга нет. None или пустое — запасной нет: версия действует и без узла на предмете. was — {id версии: прежнее название}."""
    names = {r['id']: r['name'] for r in out}
    nxt = {}
    for r in out:
        w = r.get('without')
        if w in (None, ''):
            r.pop('without', None)
            continue
        if not isinstance(w, str) or w == r['id'] or w not in ids:
            problems.append(tr('версия «%s»: запасной версии «%s» нет') % (r['name'], names.get(w) or (was or {}).get(w) or w))
        elif not r.get('items'):
            problems.append(tr('версия «%s»: запасная версия нужна только версии с узлами с амулета') % r['name'])
        else:
            nxt[r['id']] = w
    for start in nxt:
        seen, cur = set(), start
        while cur in nxt and cur not in seen:
            seen.add(cur)
            cur = nxt[cur]
        if cur in seen:
            problems.append(tr('версия «%s»: запасные версии ссылаются друг на друга по кругу') % names[start])
            break


def check_all(versions, used, geo, slots=None, names=None, was=None):
    """Проверяет ПОЛНЫЙ набор версий — так страница присылает дерево, когда версии создают, удаляют или
    переименовывают. Версий сколько угодно, у каждой своё имя. used — {id версии: [названия этапов билда,
    которые её назвали]}: такую версию из набора убрать нельзя — сначала этапу дают другую. slots — слоты
    билда ({id: название} или только id): к ним привязаны узлы с предметов (items). names и was — как назвать в отказе узел и
    версию: {id узла: название} и {id версии: прежнее название}. Возвращает (версии в присланном порядке:
    [{id, name, nodes, items?}], замечания); items — только если страница их прислала."""
    problems, out, was = [], [], was or {}
    if not isinstance(versions, list) or not versions:
        return [], [tr('нет ни одной версии дерева')]
    if len(versions) > MAX_VERSIONS:
        return [], [tr('версий больше %d') % MAX_VERSIONS]
    ids = set()
    for v in versions:
        if not (isinstance(v, dict) and isinstance(v.get('id'), str) and isinstance(v.get('nodes'), list)):
            problems.append(tr('версия записана не так: нужны id и список узлов'))
            continue
        vid = v['id']
        if not RE_ID.fullmatch(vid):
            problems.append(tr('версия «%s»: id — латинские буквы, цифры, дефис') % vid)
            continue
        if vid in ids:
            problems.append(tr('версия «%s» прислана дважды') % vid)
            continue
        ids.add(vid)
        name = v.get('name').strip() if isinstance(v.get('name'), str) else ''
        if not name or len(name) > MAX_NAME:
            where = tr('версия «%s»') % (name or was.get(vid) or tr('без названия'))
            problems.append(tr('%s: нужно название не длиннее %d знаков') % (where, MAX_NAME))
            continue
        gifts = {x['id'] for x in v['items'] if isinstance(x, dict) and isinstance(x.get('id'), str)} if isinstance(v.get('items'), list) else ()
        nodes = _nodes(name, v['nodes'], geo, problems, names, gifts)
        items = _items(name, v.get('items'), nodes, geo, slots, problems, names) if nodes is not None else None
        if nodes is not None and items is not None:
            rec = dict({'id': vid, 'name': name, 'nodes': nodes}, **({'items': items} if 'items' in v else {}))
            if 'without' in v:
                rec['without'] = v['without']
            out.append(rec)
    _without(out, ids, problems, was)
    for vid, stages in (used or {}).items():
        if vid not in ids:
            problems.append(tr('версию «%s» убрать нельзя: она действует на этапе %s — сначала дайте этапу '
                            'другую (вкладка «Этапы»)') % (was.get(vid) or vid, i18n.quoted(stages)))
    if problems:
        return [], problems
    return out, []


def records(nodes, names, geo):
    """Записи узлов для плана: id, название (как в игре, если оно известно), вид, выбранный атрибут
    («Характеристика» дерева героя) и номер выбранного варианта (узел атласа с выбором)."""
    out = []
    for n in nodes:
        rec = {'id': n['id'], 'name': names.get(n['id']) or geo['name'].get(n['id']) or n['id']}
        kind = KINDS.get(geo['kind'].get(n['id']))
        if kind:
            rec['kind'] = kind
        if n.get('attr'):
            rec['attr'] = n['attr']
        if n.get('opt'):
            rec['opt'] = n['opt']
        out.append(rec)
    return out


def known_names(tree, extra=None):
    """Названия узлов, как в игре: из лога (extra) и из уже записанного плана. План важнее: он выверен."""
    names = dict(extra or {})
    for ph in (tree or {}).get('phases') or []:
        for n in (ph.get('nodes') or []) + (ph.get('items') or []):
            if isinstance(n, dict) and n.get('id') and n.get('name'):
                names[n['id']] = n['name']
    return names


def apply(tree, versions, names, geo):
    """Раздел "tree" с новыми списками узлов у присланных версий; остальное в разделе не меняется."""
    new = copy.deepcopy(tree)
    for ph in new.get('phases') or []:
        if ph.get('id') in versions:
            ph['nodes'] = records(versions[ph['id']], names, geo)
    return new


def apply_all(tree, versions, names, geo, attr=None, drop_default=False):
    """Раздел "tree" с полным набором версий (после check_all). Поля версии идут как в файле: id, name,
    прочее, nodes; у прежней версии её прочие поля сохраняются. Атрибут дерева «по умолчанию» (поле attr
    раздела) — прошлое: drop_default убирает его (страница прислала атрибут каждого узла явно — см.
    with_default); attr — новое значение этого поля от страницы, которая ещё присылает его по-старому."""
    new = copy.deepcopy(tree)
    old = {ph.get('id'): ph for ph in new.get('phases') or [] if isinstance(ph, dict)}
    phases = []
    for v in versions:
        ph = {'id': v['id']}
        ph['name'] = v['name']
        for k, val in (old.get(v['id']) or {}).items():
            # узлы с предметов и запасная версия: прислала страница — пишутся её, нет — остаются прежние
            if k not in ('id', 'from', 'name', 'nodes') and not (k in ('items', 'without') and k in v):
                ph[k] = val
        if v.get('items'):
            # узел с предмета: id, название (как в игре) и слот, предмет которого его даёт
            ph['items'] = [{'id': x['id'], 'name': names.get(x['id']) or x['id'], 'slot': x['slot']} for x in v['items']]
        if v.get('without'):
            ph['without'] = v['without']      # запасная версия: пока узлов с предметов на предметах нет
        ph['nodes'] = records(v['nodes'], names, geo)
        phases.append(ph)
    if drop_default:
        new.pop('attr', None)
    elif attr in ATTRS:
        new['attr'] = attr
    new['phases'] = phases
    return new


def _dumps(x):
    return json.dumps(x, ensure_ascii=False)


def render(tree, key='tree'):
    """Текст раздела "tree" (или "atlas") в том виде, в каком он лежит в файле плана: узел — одна строка."""
    lines = ['  %s: {' % _dumps(key)]
    for k, v in tree.items():
        if k != 'phases':
            lines.append('    %s: %s,' % (_dumps(k), _dumps(v)))
    lines.append('    "phases": [')
    phases = tree.get('phases') or []
    for pi, ph in enumerate(phases):
        meta = ', '.join('%s: %s' % (_dumps(k), _dumps(v)) for k, v in ph.items() if k != 'nodes')
        lines.append('      {%s"nodes": [' % (meta + ', ' if meta else ''))
        nodes = ph.get('nodes') or []
        for ni, n in enumerate(nodes):
            lines.append('        %s%s' % (_dumps(n), ',' if ni < len(nodes) - 1 else ''))
        lines.append('      ]}%s' % (',' if pi < len(phases) - 1 else ''))
    lines.append('    ]')
    lines.append('  }')
    return lines


def _section_end(lines, start):
    """Строка, на которой кончается раздел верхнего уровня, начатый строкой start."""
    return next((i for i in range(start + 1, len(lines)) if lines[i] in ('  },', '  }')), None)


def splice(text, tree, key='tree'):
    """Текст файла плана с новым разделом key ("tree" или "atlas"). Всё остальное остаётся как было —
    иначе ValueError. Раздела ещё нет (атлас правят впервые) — он встаёт сразу за деревом героя, а если
    нет и его, то последним в файле."""
    eol = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(eol)
    starts = [i for i, ln in enumerate(lines) if ln == '  %s: {' % _dumps(key)]
    new = render(tree, key)
    before = json.loads(text)
    if len(starts) > 1 or (not starts and key in before) or (starts and key not in before):
        raise ValueError(tr('раздел «%s» записан непривычно — править его со страницы нельзя') % key)
    if starts:
        s = starts[0]
        e = _section_end(lines, s)
        if e is None:
            raise ValueError(tr('у раздела «%s» не найден конец') % key)
        if lines[e].endswith(','):
            new[-1] += ','
        out = eol.join(lines[:s] + new + lines[e + 1:])
    else:
        # новый раздел — за последним из прежних деревьев (атлас — за деревом героя, восхождение — за атласом)
        prev = [k for k in ('tree', 'atlas', 'ascendancy') if k != key and k in before]
        after_tree = [i for i, ln in enumerate(lines) if prev and ln == '  %s: {' % _dumps(prev[-1])]
        e = _section_end(lines, after_tree[0]) if len(after_tree) == 1 else None
        if e is None:
            # в конец файла: перед закрывающей скобкой, прежний последний раздел получает запятую
            ends = [i for i, ln in enumerate(lines) if ln == '}']
            e = (ends[-1] if ends else 0) - 1
            while e >= 0 and not lines[e].strip():
                e -= 1
            if not ends or e < 0:
                raise ValueError(tr('файл плана записан непривычно — добавить в него раздел «%s» нельзя') % key)
        if lines[e].endswith(','):
            new[-1] += ','
        else:
            lines[e] += ','
        out = eol.join(lines[:e + 1] + new + lines[e + 1:])
    after = json.loads(out)
    rest = lambda d: {k: v for k, v in d.items() if k != key}   # noqa: E731
    order = list(before) == (list(after) if key in before else [k for k in after if k != key])
    if after.get(key) != tree or rest(before) != rest(after) or not order:
        raise ValueError(tr('после правки изменилось бы что-то ещё — файл не тронут'))
    return out


def save(path, tree, backup_dir=None, now=None, key='tree'):
    """Записывает раздел key ("tree" или "atlas") в файл плана. Прежний файл перед этим копируется
    в backup_dir."""
    path = Path(path)
    raw = path.read_bytes()
    bom = raw.startswith(b'\xef\xbb\xbf')
    out = splice(raw.decode('utf-8-sig'), tree, key)
    if backup_dir:
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S', time.localtime(now))
        shutil.copy2(path, backup_dir / ('%s.%s-%s%s' % (path.stem, key, stamp, path.suffix)))
        old = sorted(backup_dir.glob('%s.%s-*%s' % (path.stem, key, path.suffix)))
        for extra in old[:-KEEP_BACKUPS]:
            try:
                extra.unlink()
            except OSError:
                pass
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_bytes((b'\xef\xbb\xbf' if bom else b'') + out.encode('utf-8'))
    os.replace(tmp, path)
    return out
