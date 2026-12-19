# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Этап билда: шаг маршрута, с которого билд меняет направление.

Этап — блок билда (раздел stages файла билда). Своих параметров у него два: название и шаг начала
(from; у первого этапа шага нет — он действует с начала забега). Остальное — то, что в билде меняется
ЦЕЛИКОМ и потому привязано к этапу, а не к шагу:

  tree, atlas — какая версия дерева героя и дерева атласа действует (id версии из разделов tree и atlas);
  kind        — база защиты: род баз из данных игры (str_armour — броня, int_armour — энергощит и связки);
  attrs       — какие атрибуты билд берёт с вещей (любые из тех, что есть в игре; пустой список — никаких);
  stats       — список статов этапа: одна последовательность, место — важность, в трёх группах (GROUPS):
                {order: «решают по порядку» — первая заметная разница решает, sum: «складываются» — в общий счёт,
                tie: «если остальное равно» — решает, только когда выше всё равно}; запись стата — {id, cap?};
  slotStats   — свои списки слотов на этом этапе: {слот: {order, sum, tie}}; свой список слота заменяет общий
                для этого слота (пустой — на слоте ничего не ищут). Один на слот на этап.

Этап — с чистого листа: каждый называет всё сам, ничего не наследуется и не копируется. Чего этап не назвал, того
на нём нет — это дело «Проверки билда», а не молчаливое значение с прежнего этапа.

Прежний вид раздела (до 2026-11-30): этап называл только то, что на нём меняется (остальное действовало как на
прежнем этапе), а stats был списком [{id, cap?}] по порядку важности — группы считала программа по редкости. Такой
раздел читается как раньше (effective — с наследованием), а переводит его в новый вид herostats.upgrade_stages.

То, что меняется по одному, — камни и вещи — к этапу не относится: это цели, у каждой свой шаг.

Здесь только чтение: какой этап действует на шаге и что на нём действует. Проверка раздела при чтении
плана — core.norm_plan, правка со страницы «Билд» — buildplan.
"""

PARAMS = ('tree', 'atlas', 'ascendancy', 'kind', 'attrs', 'stats')   # что этап может назвать; порядок — как в файле
GROUPS = ('order', 'sum', 'tie')   # группы списка статов: решают по порядку, складываются, если остальное равно
NEW_IN = 'sum'                     # куда встаёт стат, которого в списке не было: в общий счёт


def clean(stages):
    """Раздел этапов нового вида — каждый этап с чистого листа: у каждого список статов группами (словарь). Пустой
    раздел — тоже нового вида. Есть этап со списком прежнего вида или без списка — раздел прежнего вида (с
    наследованием)."""
    return all(isinstance(st, dict) and isinstance(st.get('stats'), dict) for st in stages or ())


def entry(x):
    """Запись стата списка: {id, cap?}. В файле стат без прочих полей записан просто id."""
    return dict(x) if isinstance(x, dict) else {'id': x}


def groups(stats):
    """Список статов группами: {order, sum, tie} — записи {id, cap?}. Словарь нового вида — как есть (недостающая
    группа — пустая); список прежнего вида — весь в «складываются» (группы прежнего вида считала программа: их
    дают herostats.upgrade_stages); None — пусто."""
    if isinstance(stats, dict):
        return {g: [entry(x) for x in stats.get(g) or () if x] for g in GROUPS}
    out = {g: [] for g in GROUPS}
    out[NEW_IN] = [entry(x) for x in stats or () if x]
    return out


def flat(stats):
    """Список статов одной последовательностью: записи по порядку групп (order, sum, tie). Прежний вид — как есть."""
    g = groups(stats)
    return [x for k in GROUPS for x in g[k]]


def ids(stats):
    """id статов списка одной последовательностью."""
    return [x['id'] for x in flat(stats)]


def per_step(plan):
    """Для каждого шага маршрута — номер этапа, который на нём действует (в списке plan['stages']);
    None — этапов у билда нет. Этапы в плане стоят по порядку шагов, первый — с начала забега."""
    stages = plan.get('stages') or []
    steps = plan.get('steps') or []
    if not stages:
        return [None] * len(steps)
    idx = {s['id']: i for i, s in enumerate(steps)}
    start = {}
    for n, st in enumerate(stages[1:], 1):
        at = idx.get(st.get('from'))
        if at is not None:
            start[at] = n
    out, cur = [], 0
    for i in range(len(steps)):
        cur = start.get(i, cur)
        out.append(cur)
    return out


def on_maps(plan, end_at):
    """Номера этапов, которые доходят до карт: действуют хотя бы на одном шаге с end_at и дальше (end_at — первый шаг
    на картах, core.endgame_from; None — карт в маршруте нет). Этап, что действует на последнем шаге маршрута, доходит
    всегда: забег идёт и дальше маршрута, на карты. Атлас есть только на картах (факт игры): версия атласа этапа
    действует с его первого шага на картах — назвать её может только такой этап. Маршрута нет — где карты, не видно:
    доходят все."""
    stages = plan.get('stages') or []
    by = per_step(plan)
    if not stages or not by:
        return set(range(len(stages)))
    out = {by[-1]}
    if end_at is not None:
        out.update(by[end_at:])
    return out


def number(plan, pos):
    """Номер этапа на шаге pos (None — забег ещё не начат: первый этап). None — этапов нет."""
    stages = plan.get('stages') or []
    if not stages:
        return None
    if pos is None:
        return 0
    by = per_step(plan)
    return by[min(pos, len(by) - 1)] if by else 0


def effective(stages, n):
    """Этап номер n со всем, что на нём действует: его название и шаг начала, а по каждому параметру — значение.
    У раздела нового вида (clean) — то, что этап назвал сам (не назвал — None: на этапе этого нет); у прежнего вида —
    названное им самим или ближайшим прежним этапом. own — что этап назвал сам; by — какой этап назвал каждый
    действующий параметр ({параметр: номер этапа}); slotStats — свои списки слотов этапа ({} — их нет)."""
    st = stages[n]
    out = {'n': n, 'id': st['id'], 'name': st.get('name') or st['id'], 'from': st.get('from') if n else None,
           'own': [k for k in PARAMS if st.get(k) is not None], 'by': {},
           'slotStats': dict(st.get('slotStats') or {}) if isinstance(st.get('slotStats'), dict) else {}}
    for k in PARAMS:
        out[k] = None
    for m in (range(n, n + 1) if clean(stages) else range(n + 1)):
        for k in PARAMS:
            if stages[m].get(k) is not None:
                out[k] = stages[m][k]
                out['by'][k] = m
    return out


def at(plan, pos):
    """Этап, действующий на шаге pos, — как его отдаёт effective. None — этапов у билда нет."""
    n = number(plan, pos)
    return None if n is None else effective(plan['stages'], n)


def version(plan, key, pos):
    """Версия дерева (key: 'tree' — героя, 'atlas' — атласа, 'ascendancy' — восхождения), действующая на шаге pos: та, которую назвал
    этап шага (у прежнего вида — или ближайший прежний). None — версии этап не назвал или такой версии в разделе нет."""
    st = at(plan, pos)
    if st is None or not st.get(key):
        return None
    return next((ph for ph in ((plan.get(key) or {}).get('phases') or []) if ph.get('id') == st[key]), None)


def users(plan, key):
    """Где версии дерева названы: {id версии: [название этапа, …]} — по этим этапам версия действует."""
    out = {}
    for st in plan.get('stages') or []:
        if st.get(key):
            out.setdefault(st[key], []).append(st.get('name') or st['id'])
    return out
