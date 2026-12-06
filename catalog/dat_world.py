# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Зоны из таблиц самой игры — в том виде, в каком их даёт выгрузка repoe-fork (world_areas.json).

repoe-fork строит world_areas.json из той же таблицы игры WorldAreas (RePoE/parser/modules/world_areas.py):
id, name, act, is_town, has_waypoint, connections, area_level, parent_town, bosses — это столбцы Id, Name, Act, IsTown,
HasWaypoint, Connections, AreaLevel, ParentTown, Bosses_MonsterVarietiesKeys, а ссылка на строку другой таблицы
заменена её Id. Таблицы игры есть на сервере обновлений GGG с первой минуты новой версии (catalog/dat_fetch.py), а
выгрузка repoe-fork выходит через 8–24 часа: по world_from_dat catalog/refresh.py --early собирает каталог с новыми
зонами раньше. Сверено на 0.5.5.10: Id, Name, Act, IsTown, AreaLevel таблицы игры и world_areas.json совпали во всех
448 строках, порядок строк тот же.

pathofexile-dat читает столбцы по схеме dat-schema и ширину строки с ней не сверяет: отстала схема — ссылки
читаются со сдвигом. Поэтому ссылка вне таблицы — отказ, а check_world сверяет то, что у зон игры есть всегда.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build  # noqa: E402 — read_dat, dat_column: таблицы игры в папке источников

# поле world_areas.json -> столбец таблицы игры WorldAreas (имена столбцов — dat-schema)
FIELDS = (('id', 'Id'), ('name', 'Name'), ('act', 'Act'), ('is_town', 'IsTown'), ('has_waypoint', 'HasWaypoint'),
          ('connections', 'Connections'), ('area_level', 'AreaLevel'), ('parent_town', 'ParentTown'),
          ('bosses', 'Bosses_MonsterVarietiesKeys'))
COLUMNS = tuple(c for _, c in FIELDS)
# столбцы, добавленные в выгрузку 26.11.2026 ради этих связей: в таблицах, выгруженных раньше, их нет
LINK_COLUMNS = ('HasWaypoint', 'Connections', 'ParentTown', 'Bosses_MonsterVarietiesKeys')


class WorldError(ValueError):
    """Таблицы зон нет или она прочитана не так."""


def _column(tab, col):
    return build.dat_column(tab, col, 'en')


def world_from_dat(folder):
    """{код зоны: запись как в world_areas.json} из dat/WorldAreas и dat/MonsterVarieties папки источников.
    Повтор кода — последняя строка, как у словаря repoe-fork. Нет таблиц, столбцов или ссылка вне таблицы — WorldError."""
    areas, monsters = build.read_dat(folder, 'WorldAreas'), build.read_dat(folder, 'MonsterVarieties')
    if not areas or not monsters:
        raise WorldError('в %s нет dat/WorldAreas.json.gz или dat/MonsterVarieties.json.gz' % folder)
    lost = [c for c in COLUMNS if c not in areas['columns']]
    if lost:
        raise WorldError('в dat/WorldAreas нет столбцов %s: таблица выгружена без них (до 26.11.2026) — выгрузить заново: '
                         'catalog/dat_fetch.py' % ', '.join(lost))
    if 'Id' not in monsters['columns']:
        raise WorldError('в dat/MonsterVarieties нет столбца Id')
    cols = {c: _column(areas, c) for c in COLUMNS}
    ids, mids = cols['Id'], _column(monsters, 'Id')
    if not ids or any(not isinstance(v, list) or len(v) != len(ids) for v in cols.values()):
        raise WorldError('dat/WorldAreas: столбцы разной длины или пусты')

    def ref(table, keys, row, k, col):
        if isinstance(k, int) and not isinstance(k, bool) and 0 <= k < len(keys):
            return keys[k]
        raise WorldError('dat/WorldAreas, строка %d (%s), столбец %s: ссылка %r вне таблицы %s — столбцы прочитаны со '
                         'сдвигом (схема dat-schema отстала от патча)' % (row, ids[row], col, k, table))

    world = {}
    for i, code in enumerate(ids):
        links, bosses, parent = cols['Connections'][i], cols['Bosses_MonsterVarietiesKeys'][i], cols['ParentTown'][i]
        if not isinstance(links, list) or not isinstance(bosses, list):
            raise WorldError('dat/WorldAreas, строка %d (%s): связи или боссы — не список: столбцы прочитаны со сдвигом'
                             % (i, code))
        world[code] = {
            'id': code, 'name': cols['Name'][i], 'act': cols['Act'][i], 'is_town': cols['IsTown'][i],
            'has_waypoint': cols['HasWaypoint'][i],
            'connections': [ref('WorldAreas', ids, i, k, 'Connections') for k in links],
            'area_level': cols['AreaLevel'][i],
            'parent_town': None if parent is None else ref('WorldAreas', ids, i, parent, 'ParentTown'),
            'bosses': [ref('MonsterVarieties', mids, i, k, 'Bosses_MonsterVarietiesKeys') for k in bosses]}
    return world


def check_world(world):
    """Что у зон игры есть всегда (на 0.5.5.10: 448 зон, 9 городов, 106 точек перехода, 252 связи — 98% взаимные,
    254 босса): [замечание]. Пусто — таблица прочитана так, как её читает repoe-fork."""
    recs = list((world or {}).values())
    if not recs:
        return ['зон нет']
    out = []
    num = lambda v: isinstance(v, int) and not isinstance(v, bool)  # noqa: E731
    bad_act = sum(1 for a in recs if not num(a.get('act')) or not 0 <= a['act'] <= 20)
    bad_lvl = sum(1 for a in recs if not num(a.get('area_level')) or not 0 <= a['area_level'] <= 100)
    bad_flag = sum(1 for a in recs if not isinstance(a.get('is_town'), bool) or not isinstance(a.get('has_waypoint'), bool))
    for what, bad in (('акт не число 0–20', bad_act), ('уровень не число 0–100', bad_lvl), ('город / точка перехода не да-нет',
                                                                                          bad_flag)):
        if bad * 20 > len(recs):
            out.append('зоны: %s у %d из %d' % (what, bad, len(recs)))
    first = world.get('G1_1')
    if not first or first.get('act') != 1:
        out.append('нет первой зоны G1_1 акта 1')
    towns = {c for c, a in world.items() if a.get('is_town') is True}
    if len(towns) < 3:
        out.append('городов %d — меньше 3' % len(towns))
    if sum(1 for a in recs if a.get('has_waypoint') is True) < 30:
        out.append('точек перехода меньше 30')
    pairs = [(c, d) for c, a in world.items() for d in a.get('connections') or []]
    if len(pairs) < 100:
        out.append('связей между зонами %d — меньше 100' % len(pairs))
    elif sum(1 for c, d in pairs if c in (world.get(d) or {}).get('connections', ())) * 10 < len(pairs) * 9:
        out.append('связи зон почти не взаимные — столбец связей прочитан не так')
    parents = [a['parent_town'] for a in recs if a.get('parent_town')]
    if parents and sum(1 for p in parents if p in towns) * 10 < len(parents) * 9:
        out.append('«родной город» зоны чаще не город — столбец прочитан не так')
    bosses = [b for a in recs for b in a.get('bosses') or []]
    if len(bosses) < 50:
        out.append('боссов у зон %d — меньше 50' % len(bosses))
    elif sum(1 for b in bosses if str(b).startswith('Metadata/Monsters/')) * 20 < len(bosses) * 19:
        out.append('боссы зон не вида Metadata/Monsters/… — столбец прочитан не так')
    return out


def diff_world(ours, theirs, fields=tuple(f for f, _ in FIELDS)):
    """Отличия двух world_areas.json по полям: [(код, поле, наше, их)]; зона есть только в одном — поле «зона»."""
    out = []
    for code in sorted(set(ours) | set(theirs)):
        a, b = ours.get(code), theirs.get(code)
        if a is None or b is None:
            out.append((code, 'зона', a is not None, b is not None))
            continue
        out += [(code, f, a.get(f), b.get(f)) for f in fields if a.get(f) != b.get(f)]
    return out
