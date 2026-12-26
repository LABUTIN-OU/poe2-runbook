# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Стат героя целиком — так, как его считает игра.

    итог = (база героя + все плоские прибавки) × (1 + сумма «увеличений» / 100) × произведение (1 + «more» / 100)

  * база героя — здоровье и мана по уровню и атрибутам (раздел hero таблицы статов каталога: 28 здоровья на 1 уровне,
    +12 за уровень, +2 за единицу силы; мана — 34, +4, +2 за интеллект), уклонение — 7;
  * плоские прибавки — собственные числа предметов («Энергетический щит: 249»: проценты самого доспеха уже внутри),
    их строки, узлы дерева и Восхождения, награды маршрута из лога;
  * прибавка от числа на надетом предмете (слой byItem: «+1 к уклонению за каждые 1 энергетического щита на надетом
    шлеме», «+1 к максимуму энергетического щита за каждые 12 уклонения на надетом нательном доспехе») — тоже плоская:
    считается от числа, как оно написано на предмете (item_number: подсказки игры «Броня предмета», «Энергетический щит
    предмета»), целым вниз по каждой строке; дальше на неё действуют все проценты героя;
  * «увеличения» — проценты со всех источников складываются в один; «… с надетого щита» (слой from) — такой же процент, но
    только к собственному числу одной вещи: он складывается с общими, а не множит их (шлем 283 ЭЩ при общих 156% и 70%
    «от надетого шлема» — это 283 × 3,26);
  * «больше» одной вещи (слой fromMore: «На 50% больше брони от надетого нательного доспеха») множит только её число;
  * «more» перемножаются: значения одного свойства игры со всех источников сначала складываются, разные свойства игры —
    перемножаются (у строки слоя more — её свойство игры, gid);
  * у сопротивлений — сумма, порог (75 и прибавки к нему, слой capUp) и штраф актов;
  * рунический барьер — последний запас: удар снимает его, когда здоровье кончилось (подсказка игры «Рунический барьер»).
    Число предмета («Рунический барьер: 56») — с его качеством и рунами внутри, проценты героя множат сумму. Строка «Весь
    получаемый урон обходит рунический барьер» (слой idle) числа не меняет: урона такой барьер не принимает. Барьер, который
    герой тратит сам — умением с ценой в барьере, строкой «Атаки расходуют 5% …» или узлом (слой spent), — числа не меняет тоже, но к
    удару его может не быть: в запас он не идёт (bossdanger.hero_of);
  * стат с «больше» из строк плана (свой стат, свойство-стат: above в таблице — gamedata.layers_of) — на сколько
    процентов итог выше базы: база 100, строки, что складываются, — плоские прибавки к ней, итог − 100:
    (100 + сумма) × произведение (1 + «больше» / 100) − 100.

Какое свойство игры в какой слой идёт, говорит таблица статов каталога: ids — плоские, inc, more, from, fromMore, byItem,
convert, gain, capUp, idle, spent. Дерево
и Восхождение — числами игры из planner/static/treevalues.json (treegeo.py), награды — из событий лога (у награды коды
свойств игры и текст с числом). Атрибуты героя считает wearcheck (класс, дерево с выбором в узлах «Характеристика»,
награды маршрута, снаряжение): модель берёт их готовыми. Округляет их одна функция на всю программу — attr_total.

Чистые функции: на входе каталог, взятые узлы, события и паспорта надетых вещей, на выходе числа.
"""
import math
import re

import gamedata
import hands
import itemstats

RE_NUM = re.compile(r'[+-]?\d+(?:[.,]\d+)?')
ATTRS = ('str', 'dex', 'int')


def _num(x):
    x = round(x, 1)
    return int(x) if x == int(x) else x


def _table(cat):
    return ((cat or {}).get('stats') or {}).get('stats') or {}


def attr_total(flat, inc):
    """Атрибут героя: сумма числом flat (класс, дерево, награды, надетое) с повышением на inc процентов — целым, к ближайшему
    (половина — вверх), как в окне героя: 137 с повышением на 7% — 146,59, это 147, и камень с требованием 147 у такого героя
    работает. Дробь самой суммы (половина бонуса фокуса при посохе) отбрасывается до повышения: число предмета у игры целое."""
    return int((math.floor(flat + 1e-9) * (100 + inc) + 50) // 100)


def attr_flat(total, inc):
    """Сколько атрибута числом нужно, чтобы с повышением на inc процентов вышло не меньше total (обратное к attr_total)."""
    return -((50 - total * 100) // (100 + inc))


def _route(cat, gid):
    """Куда идёт свойство игры у героя: [(стат, слой, класс)] — слой flat (ids таблицы) или слой модели. Свойство
    самой вещи (local) у героя не бывает."""
    out = [(sid, 'flat', None) for sid, field in itemstats.stat_index(cat).get(gid, ()) if field == 'ids']
    return out + list(itemstats.layer_index(cat).get(gid, ()))


def modelled(cat, sid):
    """Считает ли модель стат иначе, чем сумму чисел вещей: у него есть «увеличение», «more», увеличение одной вещи
    или база героя (здоровье, ЭЩ, броня, уклонение, мана, дух). У такого стата сравнение меряет итог героя."""
    st = _table(cat).get(sid) or {}
    hero = ((cat or {}).get('stats') or {}).get('hero') or {}
    return bool(st.get('inc') or st.get('more') or st.get('from') or sid in hero)


def numbers_of(rule):
    """Какие числа предмета складывает строка «за каждые N …» (слой byItem): одно или несколько — «за каждые 5 брони и
    уклонения на надетом нательном доспехе»: сначала сумма, потом «за каждые»."""
    return rule['of'] if isinstance(rule['of'], list) else [rule['of']]


def item_number(p, of):
    """Число на самом предмете, от которого игра считает строки «за каждые N … на надетом …» (слой byItem): of — стат, чьё
    свойство предмет несёт («Энергетический щит: 81» — со своими процентами, качеством и вставками, без увеличений героя), или
    req.<атрибут> — требование предмета. Нет такого — 0."""
    if of.startswith('req.'):
        return ((p or {}).get('req') or {}).get(of[4:]) or 0
    return sum(x['v'] for x in ((p or {}).get('parts') or {}).get(of) or () if x['src'] == 'property')


def by_item(rule, v, items):
    """Прибавка к стату от числа на надетых предметах (слой byItem): rule — правило строки в таблице статов {of — какое число
    (numbers_of), on — классы предметов, per — за сколько}, v — число строки, items — [(паспорт, класс)]. «+2 к броне за каждые 1 …» —
    v за каждые per, «+1 … за каждые 12 …» (per — x) — по одному за каждые v, «150% от …» (per — %) — доля. Целое вниз."""
    n = sum(item_number(p, of) for p, cls in items if cls in rule['on'] for of in numbers_of(rule))
    if rule['per'] == '%':
        return math.floor(n * v / 100.0 + 1e-9)
    if rule['per'] == 'x':
        return math.floor(n / float(v) + 1e-9) if v > 0 else 0
    return v * math.floor(n / float(rule['per']) + 1e-9)


def rate(rule, v):
    """Сколько стата строка «от числа на надетом предмете» (слой byItem) даёт за единицу этого числа — без округления."""
    if rule['per'] == '%':
        return v / 100.0
    if rule['per'] == 'x':
        return 1.0 / v if v > 0 else 0.0
    return v / float(rule['per'])


def feeds(cat, ctx, items=()):
    """Строки «от числа на надетом предмете» (слой byItem), что действуют у героя, — узлов и наград (ctx) и самих предметов
    (items — [(паспорт, класс)]): {стат: [(какое число предмета, классы предметов, правило, число строки)]} — по записи на каждое
    число строки (numbers_of). По ним видно, какие статы героя сменятся вместе с числом предмета, хотя самого стата на нём нет."""
    table, out = _table(cat), {}

    def add(sid, gid, v):
        rule = ((table.get(sid) or {}).get('byItem') or {}).get(gid)
        if rule:
            out.setdefault(sid, []).extend((of, rule['on'], rule, v) for of in numbers_of(rule))
    for sid, rec in ((ctx or {}).get('fixed') or {}).items():
        for gid, vs in (rec.get('byItem') or {}).items():
            for x in vs:
                add(sid, gid, x[0])
    for p, _cls in items:
        for x in (p or {}).get('layered') or ():
            if x['layer'] == 'byItem':
                add(x['stat'], x['cls'], x['v'])
    return out


def turned(ctx, items=()):
    """Статы, которые герою делает из другого стата узел или награда (ctx) и сами предметы (items — [(паспорт, класс)]) — слои
    itemstats.LINKS: «5% максимума здоровья превращается в ЭЩ» (convert), «Дарует 5% от максимума здоровья в виде
    дополнительного максимума рунического барьера» (gain): {какой: [из каких]}. Меняются вместе с ним, хотя самого стата на
    предмете нет."""
    pairs = [(to, sid) for sid, rec in ((ctx or {}).get('fixed') or {}).items() for layer in itemstats.LINKS for to in rec.get(layer) or {}]
    pairs += [(x['cls'], x['stat']) for p, _cls in items for x in (p or {}).get('layered') or () if x['layer'] in itemstats.LINKS]
    out = {}
    for to, sid in dict.fromkeys(pairs):
        out.setdefault(to, []).append(sid)
    return out


def sources(sid, fed, turns, cls=None, shut=()):
    """Статы, строка с которыми на предмете класса cls (None — любого) меняет стат sid героя: он сам — кроме стата, которого
    надетое герою не даёт (shut — notFromGear), — статы, от чьего числа на таком предмете он приходит (fed — feeds), и всё то же
    для статов, что узел в него превращает (turns — turned)."""
    out, seen, todo = [], set(), [sid]
    while todo:
        s = todo.pop(0)
        if s in seen:
            continue
        seen.add(s)
        out += [x for x in ([] if s in shut else [s]) + [row[0] for row in fed.get(s, ()) if cls is None or cls in row[1]] if x not in out]
        todo += turns.get(s, [])
    return out


def item_layers(p, sid):
    """Слои модели героя на вещи по стату: {(слой, класс): сумма} — «12% увеличение максимума ЭЩ» на амулете. Строка, что
    связывает два стата (itemstats.LINKS: «Дарует 5% от максимума здоровья в виде дополнительного максимума рунического
    барьера»), — и у того, кому она его даёт: ключ — от какого стата; тот, от которого берут сверх (gain), от неё не меняется."""
    out = {}
    for x in (p or {}).get('layered') or ():
        k = ((x['layer'], x.get('cls')) if x['stat'] == sid and x['layer'] != 'gain' else
             (x['layer'], x['stat']) if x['layer'] in itemstats.LINKS and x.get('cls') == sid else None)
        if k is not None:
            out[k] = _num(out.get(k, 0) + x['v'])
    return out


def _add(parts, sid, layer, v, src, cls=None, gid=None):
    rec = parts.get(sid)
    if rec is None:
        rec = parts[sid] = dict({k: [] for k in ('flat',) + itemstats.LAYERS}, **{k: {} for k in itemstats.KEYED})
    if layer in itemstats.KEYED:
        # from и fromMore — по классу вещи, convert и gain — в какой стат, byItem — по свойству игры; у fromMore — и свойство (more_mult)
        rec[layer].setdefault(cls, []).append((v, src, gid) if layer == 'fromMore' else (v, src))
    elif layer == 'more' and gid is not None:
        rec[layer].append((v, src, gid))                     # «больше» — с его свойством игры (more_mult)
    else:
        rec[layer].append((v, src))


def more_mult(entries):
    """Множитель слоя more: [(число, источник[, свойство игры])] — значения одного свойства игры складываются, разные
    перемножаются; строка без свойства игры — своим множителем (как прежде)."""
    by, out = {}, 1.0
    for x in entries or ():
        if len(x) > 2 and x[2] is not None:
            by[x[2]] = by.get(x[2], 0) + x[0]
        else:
            out *= 1 + x[0] / 100.0
    for v in by.values():
        out *= 1 + v / 100.0
    return out


def node_parts(cat, values, nodes, src='tree'):
    """Что дают узлы (values — treevalues.json: {id узла: [[код свойства, значение]]}, nodes — id взятых узлов) по
    статам героя и слоям: {стат: {flat и слои itemstats.LAYERS — [(число, источник)], слои itemstats.KEYED — {ключ: [(число,
    источник)]}}}.
    Свойство, которое идёт в стат несколькими кодами одного слоя, считается один раз. Числа дерева — числа игры, со знаком:
    у «меньше — лучше» в стат идёт размер уменьшения (gamedata.way), как со строки предмета."""
    parts = {}
    for nid in nodes or ():
        for gid, v in (values or {}).get(nid) or ():
            seen = set()
            for sid, layer, cls in _route(cat, gid):
                if (sid, layer, cls) not in seen:
                    seen.add((sid, layer, cls))
                    _add(parts, sid, layer, gamedata.way(cat, gid) * v, src, cls, gid)
    return parts


def reward_parts(cat, events):
    """Награды маршрута из лога: у события reward — коды свойств игры (keys) и текст, в котором число награды
    («+40 к духу», «5% увеличение максимума здоровья»). Награда, которую игра пишет несколькими кодами одного стата
    («к духу» — base_spirit и base_spirit_from_equipment), идёт в стат один раз."""
    parts = {}
    for e in events or ():
        if e.get('type') != 'reward' or not e.get('keys'):
            continue
        m = RE_NUM.search(e.get('text') or '')
        if not m:
            continue
        v = float(m.group(0).replace(',', '.'))
        seen = set()
        for gid in e['keys']:
            for sid, layer, cls in _route(cat, gid):
                if (sid, layer) not in seen:
                    seen.add((sid, layer))
                    _add(parts, sid, layer, _num(v), 'reward', cls, gid)
    return parts


def reward_flat(cat, events, given=None, sids=ATTRS):
    """Сколько статам sids дают числом награды маршрута: из лога (events) и те, что закрыл не лог (given — {стат: число},
    отметка игрока). Так атрибуты героя получают «+5 к ловкости» татуировки акта 4 — до повышения дерева, как всё остальное."""
    parts = reward_parts(cat, events)
    return {sid: _num(sum(x[0] for x in (parts.get(sid) or {}).get('flat') or ()) + ((given or {}).get(sid) or 0)) for sid in sids}


def merge(*many):
    """Части статов нескольких источников — вместе."""
    out = {}
    for parts in many:
        for sid, rec in (parts or {}).items():
            for layer in ('flat',) + itemstats.LAYERS:
                for x in rec.get(layer) or ():
                    _add(out, sid, layer, x[0], x[1], None, x[2] if len(x) > 2 else None)
            for layer in itemstats.KEYED:
                for cls, vs in (rec.get(layer) or {}).items():
                    for x in vs:
                        _add(out, sid, layer, x[0], x[1], cls, x[2] if len(x) > 2 else None)
    return out


def context(cat, tree_values=None, nodes=(), events=(), level=None, attrs=None, penalty=0, voided=(), given=None,
            attr_parts=None, not_from_gear=(), spent=()):
    """То, что у героя не с надетого: дерево и Восхождение (nodes — id взятых узлов, tree_values — их числа), награды
    из лога (events), уровень героя, его атрибуты ({str, dex, int} — wearcheck), штраф сопротивлений за акты (penalty),
    voided — статы, которые дерево героя обнуляет («Maximum Life is 1»: здоровье), given — награды целей маршрута,
    которые закрыл не лог (отметка игрока): {стат: число}; attr_parts — из чего атрибуты героя ({атрибут: (сумма числом
    со всем надетым, повышение дерева в процентах)} — wearcheck): по ним предел атрибута узнаёт, сколько у героя станет,
    если вещь сменить (herostats.hero_attr); not_from_gear — статы, которых герою не даёт надетое (узел «Вы не можете получать
    дух от снаряжения»); spent — статы, которые герой тратит своими умениями (heroinput.spent). Ответ — словарь для totals; boosts в нём — узлы, что усиливают бонусы надетых предметов (hands.boosts:
    доля предмета — hands.shares)."""
    hand = {}
    for sid, v in (given or {}).items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            _add(hand, sid, 'flat', v, 'reward')
    # строка узла, что обнуляет стат, с одним числом («Maximum Life is 1» — «Иммунитет к хаосу»): стат героя равен ему —
    # число из строки узла данных игры (voided — herostats.version_voids: {стат: {node, line}})
    becomes = {}
    for sid, info in (voided.items() if isinstance(voided, dict) else ()):
        nums = RE_NUM.findall(str((info or {}).get('line') or '')) if isinstance(info, dict) else []
        if len(nums) == 1:
            becomes[sid] = _num(float(nums[0].replace(',', '.')))
    return {'fixed': merge(node_parts(cat, tree_values, nodes), reward_parts(cat, events), hand),
            'level': level, 'attrs': dict(attrs or {}), 'penalty': penalty or 0, 'voided': set(voided or ()),
            'becomes': becomes, 'attrParts': dict(attr_parts or {}), 'notFromGear': set(not_from_gear or ()),
            'spent': set(spent or ()), 'boosts': hands.boosts(cat, tree_values, nodes)}


def hero_base(cat, sid, level, attrs):
    """База героя без снаряжения: (число, [(слагаемое, источник)]) — по уровню и атрибутам (раздел hero таблицы
    статов). Нет правила или уровня — (0, [])."""
    rule = (((cat or {}).get('stats') or {}).get('hero') or {}).get(sid)
    if not rule or not level:
        return 0, []
    parts = [(rule.get('start', 0) + rule.get('perLevel', 0) * (level - 1), 'level')]
    for a, k in (rule.get('per') or {}).items():
        if (attrs or {}).get(a):
            parts.append((k * attrs[a], a))
    return sum(v for v, _ in parts), parts


def own_mult(t, cls):
    """Сколько герой получает с единицы собственного числа предмета класса cls («Энергетический щит: 249»): увеличение этого
    предмета (from) складывается с общими, «больше» его одного (fromMore) множит только его. t — итог стата из totals."""
    if cls not in t['from'] and cls not in t['fromMore']:
        return t['mult']
    return round((1 + (t['inc'] + t['from'].get(cls, 0)) / 100.0) * t['fromMore'].get(cls, 1) * t['more'], 4)


def totals(cat, ctx, items, detail=True, only=None, index=None):
    """Статы героя целиком: {стат: {total, flat, inc, more, mult, from, fromMore, byItem, whole, cap?, parts}}. items —
    [(паспорт вещи, класс вещи)] надетого (паспорт — itemstats.passport или bare). flat — сумма, на которую действуют общие
    проценты (собственные числа вещей — уже с «больше» одной вещи), byItem — сколько в ней от чисел на надетых предметах. mult —
    во сколько раз итог больше суммы плоских прибавок ((1 + inc / 100) × more): столько герой получает с каждой единицы плоского
    стата, а с единицы собственного числа вещи — own_mult: from — {класс: проценты к числу вещи этого класса}, fromMore —
    {класс: множитель его «больше»}. whole — итог до округления и вычетов. cap — порог стата с прибавками (capUp). total
    None — стат обнулён деревом (voided). idle — True: урона этот стат не принимает («Весь получаемый урон обходит рунический
    барьер»), итог его тот же. spent — True: герой тратит этот стат сам — умением (spent у ctx), строкой предмета («Атаки
    расходуют 5% от вашего максимума рунического барьера …») или узлом, чьё умение на выбор его тратит; итог — тоже прежний.

    Превращение (слой convert: «5% максимума здоровья превращается в ЭЩ») — до процентов: стат теряет эту долю своей
    плоской суммы (целым числом, дробь отбрасывается), другой стат получает её плоским, и уже на неё действуют его
    «увеличения» (у здоровья собственных чисел на вещах нет: доля берётся от плоского). Прибавка от другого стата (слой gain:
    «Дарует 5% от максимума здоровья в виде дополнительного максимума рунического барьера») — от той же плоской суммы и тоже
    целым, но первый стат ничего не теряет. Итог стата, который модель считает
    иначе суммы, — целым, как в окне героя: дробь округляется
    (броня 825 × 1,3 = 1072,5 — окно пишет 1073). detail — False: без разбивки parts (крафт её не читает). only —
    только эти статы: каждый стат считается из своих частей, те же сложения в том же порядке; слои LINKS (у героя или на
    вещах) связывают статы — тогда все. index — у only: паспорт -> (слои по статам, части по статам, есть ли
    слои LINKS) — строки стата берутся из него, без перебора всех строк вещи (тот же порядок).

    Предмет, чьи бонусы герой получает долей (колчан с «увеличением бонусов от надетого колчана», фокус при посохе —
    «Орудия власти», hands.handed), — числами героя: его паспорт с долей; паспорт, уже взятый долей, — как есть."""
    items = worn = hands.handed(cat, items, ctx)
    table = _table(cat)
    ctx = ctx or {}
    fixed = ctx.get('fixed') or {}
    no_gear = ctx.get('notFromGear') or ()          # «Вы не можете получать дух от снаряжения»: чисел с надетого у стата нет
    ix = [(index(p), cls) for p, cls in items] if only is not None and index is not None else None
    if only is not None and (any(rec.get(layer) for rec in fixed.values() for layer in itemstats.LINKS)
                             or (any(i[2] for i, _c in ix) if ix is not None else
                                 any(x['layer'] in itemstats.LINKS for p, _c in items for x in (p or {}).get('layered') or ()))):
        only = ix = None
    if only is not None:
        fixed = {sid: rec for sid, rec in fixed.items() if sid in only}
        table = {sid: st for sid, st in table.items() if sid in only}
    parts = merge(fixed)
    # «… с надетого щита» и другие слои — со всех источников, включая сами вещи
    gear = {}
    if ix is not None:
        # строки только статов only — по указателю, в том же порядке вещей и строк
        for (lay, prt, _conv), cls in ix:
            for sid in only:
                for x in lay.get(sid, ()):
                    _add(parts, x['stat'], x['layer'], x['v'], x['src'], x.get('cls'), x.get('gid'))
                for x in prt.get(sid, ()) if sid not in no_gear else ():
                    g = gear.setdefault(sid, {'own': [], 'flat': [], 'base': []})
                    if x['src'] == 'base':
                        g['base'].append(x['v'])
                    elif x['src'] == 'property':
                        g['own'].append((x['v'], cls))
                    else:
                        g['flat'].append(x['v'])
        items = ()
    for p, cls in items:
        for x in (p or {}).get('layered') or ():
            if only is not None and x['stat'] not in only:
                continue
            _add(parts, x['stat'], x['layer'], x['v'], x['src'], x.get('cls'), x.get('gid'))
    for p, cls in items:
        for sid, ps in ((p or {}).get('parts') or {}).items():
            if (only is not None and sid not in only) or sid in no_gear:
                continue
            for x in ps:
                g = gear.setdefault(sid, {'own': [], 'flat': [], 'base': []})
                if x['src'] == 'base':
                    g['base'].append(x['v'])                  # штраф скорости базы: множитель, а не слагаемое
                elif x['src'] == 'property':
                    g['own'].append((x['v'], cls))
                else:
                    g['flat'].append(x['v'])
    # плоские суммы — до процентов: по ним идут превращения
    flats, bases, froms, mores, extras, gains = {}, {}, {}, {}, {}, {}
    for sid, st in table.items():
        rec = parts.get(sid) or {}
        g = gear.get(sid) or {'own': [], 'flat': [], 'base': []}
        # собственные числа вещей: «больше» одной вещи множит её число, увеличение одной вещи (from) складывается с общими —
        # extras: сколько оно прибавляет сверх общих, до «больше» героя
        frm = froms[sid] = {cls: sum(v for v, _ in vs) for cls, vs in (rec.get('from') or {}).items()}
        unit = st.get('fromMore') or {}
        one = mores[sid] = {cls: more_mult([(v * unit[cls][gid], src, gid) for v, src, gid in vs])
                            for cls, vs in (rec.get('fromMore') or {}).items()}
        own = [(v * one.get(cls, 1), cls) for v, cls in g['own']]
        extras[sid] = sum(v * frm.get(cls, 0) / 100.0 for v, cls in own)
        # прибавки от чисел на самих предметах: каждая строка — целым
        gains[sid] = [(by_item(st['byItem'][gid], v, worn), gid) for gid, vs in (rec.get('byItem') or {}).items() for v, _ in vs]
        base, bases[sid] = (0, []) if sid in ATTRS else hero_base(cat, sid, ctx.get('level'), ctx.get('attrs'))
        # стат с «больше» (above): база — 100, строки, что складываются, — прибавки к ней
        flats[sid] = (sum(v for v, _ in own) + sum(g['flat']) + sum(v for v, _ in rec.get('flat') or ())
                      + sum(n for n, _ in gains[sid]) + base + (st.get('above') or 0))
    moved = {}          # что один стат отдаёт другому: {стат: [(какому, сколько, теряет ли он это сам)]}
    for sid in table:
        for layer in itemstats.LINKS:
            for to, vs in ((parts.get(sid) or {}).get(layer) or {}).items():
                pct = sum(v for v, _ in vs)
                pct = min(100, pct) if layer == 'convert' else pct
                n = math.floor(flats[sid] * pct / 100.0 + 1e-9) if flats[sid] > 0 else 0
                if n and to in flats:
                    moved.setdefault(sid, []).append((to, n, layer == 'convert'))
    for sid, outs in moved.items():
        for to, n, lost in outs:
            flats[sid] -= n if lost else 0
            flats[to] += n
    out = {}
    for sid, st in table.items():
        rec = parts.get(sid) or {}
        g = gear.get(sid) or {'own': [], 'flat': [], 'base': []}
        frm, base_parts, flat = froms[sid], bases[sid], flats[sid]
        inc = sum(v for v, _ in rec.get('inc') or ())
        more = more_mult(rec.get('more'))
        mult = (1 + inc / 100.0) * more
        whole = flat * mult + extras[sid] * more
        total = whole - (st.get('above') or 0)             # стат с «больше» — на сколько процентов итог выше базы
        if g['base']:
            # скорость: штраф базы умножается на прибавки — (1 − 5%) × (1 + 30%) − 1
            pen = sum(g['base'])
            total = ((1 + pen / 100.0) * (1 + total / 100.0) - 1) * 100
        if st.get('act_penalty'):
            total -= ctx.get('penalty') or 0
        if sid in ATTRS and (ctx.get('attrs') or {}).get(sid) is not None:
            total = ctx['attrs'][sid]                     # атрибуты — как их считает wearcheck (класс, дерево, награды, вещи)
        elif modelled(cat, sid):
            total = math.floor(total + 0.5)               # окно героя пишет итог целым: 1072,5 — это 1073
        becomes = ctx.get('becomes') or {}
        r = {'total': becomes[sid] if sid in becomes else None if sid in (ctx.get('voided') or ()) else _num(total),
             'flat': _num(flat), 'inc': _num(inc),
             'more': round(more, 4), 'mult': round(mult, 4), 'whole': whole, 'byItem': sum(n for n, _ in gains[sid]),
             'from': {c: _num(v) for c, v in frm.items() if v}, 'fromMore': {c: round(m, 4) for c, m in mores[sid].items() if m != 1}}
        if detail:
            r['parts'] = {'base': base_parts, 'tree': [v for v, s in (rec.get('flat') or ()) if s == 'tree'],
                          'reward': [v for v, s in (rec.get('flat') or ()) if s == 'reward'],
                          'byItem': gains[sid],         # прибавки от чисел на надетых предметах: (сколько, свойство игры)
                          # превращение и прибавка от другого стата: сколько ушло в другой (−) или пришло из другого (+)
                          'convert': [(-n, to) for to, n, lost in moved.get(sid, ()) if lost]
                                     + [(n, frm_sid) for frm_sid, outs in moved.items() for to, n, _lost in outs if to == sid]}
        if st.get('cap') is not None:
            r['cap'] = _num(st['cap'] + sum(v for v, _ in rec.get('capUp') or ()))
        if sum(x[0] for x in rec.get('idle') or ()) > 0:
            r['idle'] = True
        if sid in (ctx.get('spent') or ()) or sum(x[0] for x in rec.get('spent') or ()) > 0:
            r['spent'] = True
        out[sid] = r
    return out
