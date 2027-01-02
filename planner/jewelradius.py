# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Утерянный самоцвет в гнезде: сколько узлов в его радиусе и что они от него получают.

«Малые пассивные умения в радиусе также дают 3% увеличение максимума энергетического щита»: строку получает каждый взятый узел
этого вида в радиусе гнезда, поэтому герою идёт число строки × сколько таких узлов взято. «25% ослабление эффекта малых
пассивных умений в радиусе» меняет числа самих узлов — и то, что они получили от самоцвета: так считает Path of Building
(CalcSetup.lua, buildModListForNode: строки самоцвета ложатся в список узла до усиления). Слова разработчика нет.

Вневременной самоцвет («Пассивные умения в радиусе завоеваны Калгууром») узлы вокруг гнезда заменяет другими: прежних строк они
герою не дают (replaced). Ключевой узел завоевателя назван именем на самоцвете, а какие значимые узлы встали вместо прежних, решает
число на нём — программа их не знает и не считает.

  Радиус   — база утерянного самоцвета (840 единиц дерева: 1000 его свойства × 0,84 — константа игры
             PassiveTreeJewelDistanceMultiplier) и прибавка размера, что написан на предмете («Радиус: Средний»): раздел
             jewels.radius каталога, числа уже с константой. Размер не назван — самый малый. «Non-Unique Time-Lost Jewels have 40% increased radius»
             (узел Восхождения) — на столько больше.
  Узлы     — малые и значимые узлы дерева героя, взятые очками. Узлы «Характеристика», ключевые, гнёзда и узел с амулета — не в
             счёт: считает ли их игра, не сверено, меньшее число — безопасная сторона.
  Гнездо   — связанное с деревом (linked). У «Зловещего гнезда для самоцвета (Sinister Jewel Socket)» связей нет, и узлов в
             радиусе тоже нет, где бы оно ни было нарисовано (подсказка игры «Sinister Jewel Sockets»: «They are entirely
             disconnected from the rest of your passive skill tree … Radius effects of Jewels will therefore have no effect»).
  Родство  — у «Наказа Бледного владыки» бонусы дают не узлы, а надетые предметы (affinity): сколько их у героя, самоцвет узнаёт тоже
             здесь (kin), и открытое лежит в том же поле around.
  Сверено  — с героями сайта лестницы 1.0 (записи 25.12.2026): сила 702 — это 610 и 15%: два значимых узла у гнезда по 3%
             (без них 665); энергощит 10 645 — это 1608 и 562%: семь малых узлов по 3% (без них 10 307). Вневременной самоцвет —
             с двумя другими: «Мистический накопитель» в радиусе стал «Black Scythe Training», «Knightly Tenets» — мана 902.

Самоцвет в гнезде — тот же предмет с полем around (seated): по нему строки радиуса умножают паспорт (itemstats.in_radius) и счёт
урона (heroinput.item_stats). В памяти забега предмет остаётся как был скопирован: узлы вокруг гнезда меняются с каждым очком.

Дерево героя уже посчитано с тем самоцветом, что вставлен. Другой самоцвет в том же гнезде меняет числа узлов: разницу с нынешними
(поле nodes — Turns) несёт он сам, строкой паспорта, — у вставленного её нет, а у обычного на месте утерянного это убыль."""
import math
import re

import affinity
import heroinput
import itemstats
import jewels
import treeplan

SIZES = {'small': 0, 'medium': 1, 'large': 2, 'veryLarge': 3}      # размер на предмете (itemcopy) -> ступень размеров каталога
EFFECT = {'small': 'local_jewel_small_passive_in_radius_effect_+%', 'notable': 'local_jewel_notable_passive_in_radius_effect_+%'}
SIZE = 'local_jewel_display_radius_change'      # «Увеличивает радиус до среднего»: число — ступень размера
STIRS = frozenset((SIZE, *EFFECT.values()))     # свойства самоцвета о его гнезде: от них зависит, что дают остальные его строки
WIDE = 'ascendancy_non_unique_jewel_radius_+%'  # узел Восхождения: радиус неуникальных самоцветов больше
TAG = 'radius_jewel'        # метки утерянных баз: str_radius_jewel, dex_radius_jewel, int_radius_jewel
CONQUEST = 'local_unique_jewel_alternate_tree_version'      # первое свойство строки вневременного самоцвета


class Near(list):
    """Узлы вокруг гнезда героя: [(расстояние, вид, узел)] от ближнего. wide — на сколько процентов у этого героя больше радиус его
    неуникальных самоцветов, more — на сколько сильнее его узлы вида ({вид: %}: «50% increased effect of Small Passive Skills»)."""
    __slots__ = ('wide', 'more')

    def __init__(self, rows=(), wide=0, more=None):
        super().__init__(rows)
        self.wide, self.more = wide, more or {}

# свойства игры, что меняют само древо, гнёзда и самоцветы в них, или дают ключевой узел
RE_BEYOND = re.compile(r'^(local_|mod_granted_|keystone_|unique_jewel_grants_)|_per_stackable_unique_jewel$')


class Around(dict):
    """Поле around самоцвета в гнезде. seat — откуда оно: (узлы вокруг гнезда, shift, kin): по нему крафт считает поле заново, когда на
    самоцвет ложится строка о радиусе (refit), а сравнение — когда надетое другое (redress; others — каким самоцвет уже был с другим).
    Поле не меняют, а ставят новое: копии предмета оно служит то же самое."""
    __slots__ = ('seat', 'others')

    def __deepcopy__(self, memo):
        return self


def lost(item):
    """Самоцвет с радиусом: «Радиус: …» на предмете, у записи без этой строки — по меткам базы."""
    return jewels.is_jewel(item) and bool(item.get('radius') or any(str(t).endswith(TAG) for t in item.get('tags') or ()))


def reach(cat, item, wide=0):
    """Радиус самоцвета в единицах дерева; wide — на сколько процентов он у героя больше (Near). None — каталог радиусов не знает."""
    rule = ((cat or {}).get('jewels') or {}).get('radius') or {}
    if not rule.get('base'):
        return None
    step = SIZES.get(item.get('radius'), 0)
    size = rule['base'] + max([s['add'] for s in rule.get('sizes') or () if step and s.get('step') == step] or [0])
    return size if not wide or item.get('rarity') == 'unique' else size * (100 + wide) / 100.0


def linked(geo, socket):
    """Связано ли гнездо с деревом: только у такого есть радиус."""
    return bool(geo['near'].get(socket))


def gifts(cat, values, nodes):
    """Что взятые узлы nodes (дерева и Восхождения; числа — values, treevalues.json) меняют у самоцветов в гнёздах: (wide, more) —
    поля Near."""
    rules, wide, more = ((cat or {}).get('stats') or {}).get('passives') or {}, 0, {}
    for gid, v in (row for n in nodes or () for row in (values or {}).get(n) or ()):
        wide += v if gid == WIDE else 0
        for kind in EFFECT.keys() & set((rules.get(gid) or {}).get('of') or ()):
            more[kind] = more.get(kind, 0) + v
    return wide, more


def around(geo, taken, given=()):
    """Взятые малые и значимые узлы вокруг каждого взятого гнезда: {гнездо: Near}; у гнезда без связей с деревом — пусто. geo —
    дерево героя (treeplan.load_geo), taken — взятые узлы, given — что взятое меняет у самоцветов (gifts)."""
    at, sort = geo['at'], treeplan.sorts(geo)
    mine = [(n, sort[n]) for n in taken or () if sort.get(n) in EFFECT]
    return {s: Near(sorted((math.dist(at[s], at[n]), kind, n) for n, kind in mine) if linked(geo, s) else (), *given)
            for s in taken or () if jewels.is_socket(s) and s in at}


def effects(cat, item):
    """На сколько процентов самоцвет меняет сами узлы в радиусе: {вид: %} — только то, что на нём написано."""
    got = heroinput.item_stats(cat, item, own=True)[0]
    return {kind: got[gid] for kind, gid in EFFECT.items() if got.get(gid)}


def inside(cat, item, near):
    """Узлы near (around одного гнезда), до которых самоцвет достаёт: [(вид, узел)]."""
    top = reach(cat, item, getattr(near, 'wide', 0)) if lost(item) else None
    return [(kind, nid) for far, kind, nid in near or () if top is not None and far <= top]


def seated(cat, item, near, shift=None, kin=None):
    """Самоцвет в гнезде, вокруг которого узлы near: копия с полем around — {small: сколько, notable: сколько, effect: {вид: на
    сколько процентов сильнее или слабее то, что узел получил от него: сам самоцвет и герой (Near.more)}, nodes и alone: [[свойство
    игры, число]]}. nodes — что изменится в самих узлах дерева
    против нынешнего счёта героя, alone — против пустого гнезда: ответ shift (Turns.at) процентам этого самоцвета. opens — что дают строки
    родства, когда у героя надето столько предметов с метками (kin: affinity.counts). Самоцвет без радиуса и родства, от которого узлы не
    меняются, — тот же предмет."""
    mine, effect = (inside(cat, item, near), effects(cat, item)) if lost(item) else ((), {})
    moved, alone = shift({nid: effect[kind] for kind, nid in mine if effect.get(kind)}) if shift and jewels.is_jewel(item) else ((), ())
    opens = affinity.opened(cat, item, kin or {})
    if not lost(item) and not moved and not opens:
        return item
    kinds = [kind for kind, _nid in mine]
    effect = {kind: v for kind in EFFECT for v in [effect.get(kind, 0) + getattr(near, 'more', {}).get(kind, 0)] if v}
    got = Around({kind: kinds.count(kind) for kind in EFFECT}, **{k: v for k, v in (('effect', effect), ('nodes', moved), ('alone', alone),
                                                                              ('opens', opens)) if v})
    got.seat, got.others = (near, shift, kin), {}
    return dict(item, around=got)


def beyond(cat, item):
    """Есть ли на самоцвете строка, которую программа не оценивает: меняет она не героя, а дерево, гнёзда и другие самоцветы («Мания
    величия», «Голоса»), даёт ключевой узел или не знакома каталогу («Из ничего», «Трагедия героев»). Строк нет — тоже да."""
    own = itemstats.whose(cat, item)
    for m in item.get('mods') or ():
        for text, shape, values in zip(m.get('lines') or (), m.get('shapes') or (), m.get('values') or ()):
            got = itemstats.read_line(cat, item.get('lang'), shape, values, **own)
            if not affinity.named(cat, item.get('lang'), text) and (got is None or any(RE_BEYOND.search(k) for k in got[0].split())):
                return True
    return not item.get('mods')


def kindred(items):
    """Есть ли среди предметов самоцвет в гнезде, чьи бонусы зависят от остального надетого (родство: opens)."""
    return any((it.get('around') or {}).get('opens') for it in items if it)


def redress(cat, item, have):
    """Самоцвет в гнезде, каким он будет, когда у героя столько надетых предметов с метками (have: affinity.counts): родству открыто другое
    число бонусов. Открыто столько же — тот же предмет, и предмет одного набора — один и тот же."""
    near = item.get('around') or {}
    seat = getattr(near, 'seat', None) if near.get('opens') else None
    opens = affinity.opened(cat, item, have) if seat is not None else None
    if opens is None or opens == near['opens']:
        return item
    near.others.setdefault(repr(near['opens']), item)
    got = near.others.get(repr(opens))
    if got is None:
        got = near.others[repr(opens)] = dict(item, around=seated(cat, item, *seat[:2], have)['around'])
        got['around'].others = near.others
    return got


def alone(item):
    """Самоцвет в гнезде (seated), каким его меряют против пустого гнезда: узлы вокруг он усилил сам."""
    near = item.get('around') or {}
    return dict(item, around=dict(near, nodes=near['alone'])) if near.get('alone') else item


def step(cat, item):
    """Ступень размера, какую дают строки самоцвета: «Улучшает радиус до среднего» — 1, «… до большого» — 2. Число в строке — словами
    (itemstats.read_line): о первой ступени они молчат. Строки нет — 0."""
    out = 0
    for m in item.get('mods') or ():
        for shape, values in zip(m.get('shapes') or (), m.get('values') or ()):
            got = itemstats.read_line(cat, item.get('lang'), shape, values)
            for gid, v in zip(got[0].split(), got[1]) if got else ():
                if gid == SIZE:
                    out = max(out, 1 if v is None else int(v))
    return out


def refit(cat, item):
    """Самоцвет в гнезде, на который легла (или с которого ушла) строка о гнезде (STIRS): размер — по строкам, что на нём есть, и
    поле around заново. Предмет меняется на месте; не в гнезде — остаётся один размер."""
    size = min(step(cat, item), max(SIZES.values()))
    item['radius'] = next(name for name, n in SIZES.items() if n == size)
    seat = getattr(item.get('around'), 'seat', None)
    if seat is not None:
        item['around'] = seated(cat, item, *seat)['around']
    return item


def _conquests(cat, lang):
    """Строки вневременных самоцветов на языке lang: {строка: правило раздела conquered таблицы статов}."""
    memo = cat.setdefault('_conquests', {})
    if lang not in memo:
        rules, langs = (cat.get('stats') or {}).get('conquered') or {}, cat.get('lang') or {}
        key = next((k for k in (langs.get('en') or {}).get('stats') or () if k.split(' ')[0] == CONQUEST), None)
        said, english = (((langs.get(x) or {}).get('stats') or {}).get(key) or () for x in (lang, 'en'))
        memo[lang] = {itemstats.norm(ln): next((r for name, r in rules.items() if name in en), rules.get('*'))
                      for ln, en in zip(said, english) if rules}
    return memo[lang]


def conquered(cat, item):
    """Какие узлы вокруг гнезда самоцвет заменяет — правило раздела conquered: {within — радиус, kinds — сорта узлов, keystone? —
    свойство ключевого узла завоевателя}; None — самоцвет не вневременной."""
    said = _conquests(cat, item.get('lang') or 'ru') if jewels.is_jewel(item) else {}
    shapes = [s for m in item.get('mods') or () for s in m.get('shapes') or ()] + [p.get('shape') or '' for p in item.get('plain') or ()]
    return next((said[x] for x in map(itemstats.norm, shapes) if x in said), None) if said else None


def replaced(cat, geo, seats):
    """Узлы дерева geo, которые заменили самоцветы героя: {узел: числа нового, как в treevalues.json} — у ключевого — свойство узла
    завоевателя, у остальных и там, где оно не известно, — пусто. seats — [(самоцвет, гнездо)]."""
    out, at = {}, (geo or {}).get('at') or {}
    for item, socket in seats:
        rule = conquered(cat, item)
        if rule and socket in at and linked(geo, socket):
            for nid, kind in treeplan.sorts(geo).items():
                if kind in rule['kinds'] and nid in at and math.dist(at[socket], at[nid]) <= rule['within']:
                    out[nid] = [[rule['keystone'], 1]] if kind == 'keystone' and rule.get('keystone') else []
    return out


def node_effects(cat, seats):
    """На сколько процентов самоцветы героя меняют числа его узлов: {узел: %} — проценты разных самоцветов складываются. seats —
    [(самоцвет, узлы вокруг его гнезда)]."""
    out = {}
    for item, near in seats:
        mine = effects(cat, item) if lost(item) else {}
        for kind, nid in inside(cat, item, near) if mine else ():
            if mine.get(kind):
                out[nid] = out.get(nid, 0) + mine[kind]
    return out


class Turns:
    """Что станет с узлами дерева, если самоцвет в гнезде сменить. tree — числа взятых узлов героя при процентах самоцветов: {узел: %}
    -> {узел: [[свойство игры, число]]} (heromodel.hero_values); seats — вставленные, что идут в счёт: [(самоцвет, гнездо)]; near —
    узлы вокруг гнёзд (around)."""

    def __init__(self, cat, tree, seats, near):
        self.tree, self.sums, self.asks = tree, {}, {}
        self.mine = {socket: node_effects(cat, [(item, near.get(socket))]) for item, socket in seats}

    def _sum(self, effects):
        """Числа всех узлов вместе: {свойство: сумма}."""
        key = tuple(sorted((nid, v) for nid, v in effects.items() if v))
        if key not in self.sums:
            out = self.sums[key] = {}
            for rows in self.tree(dict(key)).values():
                for gid, v in rows:
                    out[gid] = out.get(gid, 0) + v
        return self.sums[key]

    def _with(self, socket, mine):
        """Проценты всех узлов, когда в гнезде socket самоцвет с процентами mine, а в остальных — свои."""
        out = dict(mine)
        for other, theirs in self.mine.items():
            for nid, v in theirs.items() if other != socket else ():
                out[nid] = out.get(nid, 0) + v
        return out

    def at(self, socket):
        """shift гнезда socket (seated): {узел: %} самоцвета -> (разница чисел узлов с нынешними, с пустым гнездом) — списки
        [[свойство игры, число]]."""
        if socket not in self.asks:
            memo = {}

            def gap(then, now):
                got = [[gid, itemstats._number(round(then.get(gid, 0) - now.get(gid, 0), 6))] for gid in sorted({**then, **now})]
                return [x for x in got if x[1]]

            def shift(mine):
                key = tuple(sorted(mine.items()))
                if key not in memo:
                    then = self._sum(self._with(socket, mine))
                    memo[key] = tuple(gap(then, self._sum(self._with(socket, was))) for was in (self.mine.get(socket) or {}, {}))
                return memo[key]
            self.asks[socket] = shift
        return self.asks[socket]
