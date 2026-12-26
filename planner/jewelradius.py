# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Утерянный самоцвет в гнезде: сколько узлов в его радиусе и что они от него получают.

«Малые пассивные умения в радиусе также дают 3% увеличение максимума энергетического щита»: строку получает каждый взятый узел
этого вида в радиусе гнезда, поэтому герою идёт число строки × сколько таких узлов взято. «25% ослабление эффекта малых
пассивных умений в радиусе» меняет числа самих узлов.

Вневременной самоцвет («Пассивные умения в радиусе завоеваны Калгууром») узлы вокруг гнезда заменяет другими: прежних строк они
герою не дают (replaced). Ключевой узел завоевателя назван именем на самоцвете, а какие значимые узлы встали вместо прежних, решает
число на нём — программа их не знает и не считает.

  Радиус   — база утерянного самоцвета (1000 единиц дерева) и прибавка размера, что написан на предмете («Радиус: Средний»):
             раздел jewels.radius каталога. Размер не назван — самый малый.
  Узлы     — малые и значимые узлы дерева героя, взятые очками. Узлы «Характеристика», ключевые, гнёзда и узел с амулета — не в
             счёт: считает ли их игра, не сверено, меньшее число — безопасная сторона.
  Гнездо   — связанное с деревом (linked). У «Зловещего гнезда для самоцвета (Sinister Jewel Socket)» связей нет, и узлов в
             радиусе тоже нет, где бы оно ни было нарисовано (подсказка игры «Sinister Jewel Sockets»: «They are entirely
             disconnected from the rest of your passive skill tree … Radius effects of Jewels will therefore have no effect»).
  Сверено  — с героями сайта лестницы 1.0 (записи 25.12.2026): сила 702 — это 610 и 15%: два значимых узла у гнезда по 3%
             (без них 665); энергощит 10 645 — это 1608 и 562%: семь малых узлов по 3% (без них 10 307). Вневременной самоцвет —
             с двумя другими: «Мистический накопитель» в радиусе стал «Black Scythe Training», «Knightly Tenets» — мана 902.

Самоцвет в гнезде — тот же предмет с полем around (seated): по нему строки радиуса умножают паспорт (itemstats.in_radius) и счёт
урона (heroinput.item_stats). В памяти забега предмет остаётся как был скопирован: узлы вокруг гнезда меняются с каждым очком."""
import math

import heroinput
import itemstats
import jewels
import treeplan

SIZES = {'small': 0, 'medium': 1, 'large': 2, 'veryLarge': 3}      # размер на предмете (itemcopy) -> ступень размеров каталога
EFFECT = {'small': 'local_jewel_small_passive_in_radius_effect_+%', 'notable': 'local_jewel_notable_passive_in_radius_effect_+%'}
TAG = 'radius_jewel'        # метки утерянных баз: str_radius_jewel, dex_radius_jewel, int_radius_jewel
CONQUEST = 'local_unique_jewel_alternate_tree_version'      # первое свойство строки вневременного самоцвета


def lost(item):
    """Самоцвет с радиусом: «Радиус: …» на предмете, у записи без этой строки — по меткам базы."""
    return jewels.is_jewel(item) and bool(item.get('radius') or any(str(t).endswith(TAG) for t in item.get('tags') or ()))


def reach(cat, item):
    """Радиус самоцвета в единицах дерева; None — каталог радиусов не знает."""
    rule = ((cat or {}).get('jewels') or {}).get('radius') or {}
    if not rule.get('base'):
        return None
    step = SIZES.get(item.get('radius'), 0)
    return rule['base'] + max([s['add'] for s in rule.get('sizes') or () if step and s.get('step') == step] or [0])


def linked(geo, socket):
    """Связано ли гнездо с деревом: только у такого есть радиус."""
    return bool(geo['near'].get(socket))


def around(geo, taken):
    """Взятые малые и значимые узлы вокруг каждого взятого гнезда: {гнездо: [(расстояние, вид — small или notable, узел)]} от
    ближнего; у гнезда без связей с деревом — пусто. geo — дерево героя (treeplan.load_geo), taken — взятые узлы."""
    at, sort = geo['at'], treeplan.sorts(geo)
    mine = [(n, sort[n]) for n in taken or () if sort.get(n) in EFFECT]
    return {s: sorted((math.dist(at[s], at[n]), kind, n) for n, kind in mine) if linked(geo, s) else []
            for s in taken or () if jewels.is_socket(s) and s in at}


def effects(cat, item):
    """На сколько процентов самоцвет меняет сами узлы в радиусе: {вид: %} — только то, что на нём написано."""
    got = heroinput.item_stats(cat, item, own=True)[0]
    return {kind: got[gid] for kind, gid in EFFECT.items() if got.get(gid)}


def inside(cat, item, near):
    """Узлы near (around одного гнезда), до которых самоцвет достаёт: [(вид, узел)]."""
    top = reach(cat, item) if lost(item) else None
    return [(kind, nid) for far, kind, nid in near or () if top is not None and far <= top]


def seated(cat, item, near):
    """Самоцвет в гнезде, вокруг которого узлы near: копия с полем around — {small: сколько, notable: сколько, less: {вид: на
    сколько процентов слабее}}. less — только ослабление: усиливает ли «#% усиление эффекта малых пассивных умений в радиусе» и то,
    что узлам даёт сам самоцвет, не сверено. Самоцвет без радиуса — тот же предмет."""
    if not lost(item):
        return item
    got = [kind for kind, _nid in inside(cat, item, near)]
    less = {kind: v for kind, v in effects(cat, item).items() if v < 0}
    return dict(item, around=dict({kind: got.count(kind) for kind in EFFECT}, **({'less': less} if less else {})))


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
