# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Порядок замен — порядок маршрута.

Цели, которые у одного носителя сменяют друг друга, — лесенка: предметы периода слота («любое» → «Увядший жезл»),
цели одного стата на предмете периода («от +1» → «от 2» → «от +3»), камни поддержки одного гнезда умения
(«Приказание I» → «Приказание II»). Какая ступень раньше, говорит маршрут, а не то, в каком порядке цели записаны
в файле (их замечание 2026-12-02: «в умениях порядок тот, который мы добавили, а не тот, в котором следует план»):
  - ступени части — по сроку (need) на маршруте; цель без срока — после всех со сроком; при одном сроке у целей по
    стату меньшее число раньше; дальше — как записаны;
  - части носителя (статы периода слота, гнёзда умения) — по первому сроку своих ступеней, при одном сроке — как
    записаны; у слота предметы периода — перед его статами.
Носитель — период слота (слот и шаг начала периода use) или умение, при котором стоят камни поддержки (for). Уровень
камня сюда не входит: его лесенка идёт по уровню (core.gem_ladders).

По этому порядку «Игра» строит лесенки (core.derive: что надето, что дальше, что опаздывает), нумерует гнёзда умения
(gamedata.with_facts) и тем же порядком цели показывает редактор (admin.html: ordered — та же функция на странице).
"""


def order(goals, steps):
    """Цели плана, где у каждого носителя его цели встали на те же места в списке, которые они занимали, но в порядке
    замен (см. выше); остальные цели не двигаются. steps — шаги маршрута по порядку. Исходный список не меняется;
    повторный вызов ничего не меняет."""
    if not isinstance(goals, list):
        return goals
    steps = [s for s in steps or () if isinstance(s, dict)]
    at = {}
    for i, s in enumerate(steps):
        if s.get('id') and s['id'] not in at:
            at[s['id']] = i
    end = len(steps)        # без срока (или срок — шаг, которого нет) — после всех шагов
    ids = {g['id'] for g in goals if isinstance(g, dict) and g.get('id')}

    def holder(g):
        if not isinstance(g, dict):
            return None
        if g.get('slot'):
            return ('slot', g['slot'], g['use'] if g.get('use') in at else None)
        if g.get('kind') == 'support' and g.get('for') in ids:
            return ('skill', g['for'])
        return None

    def part(g):
        # часть слота — стат (part), у предметов периода части нет; гнездо умения — part, камень без part — сам себе гнездо
        if g.get('slot'):
            return g.get('part') or None
        return g.get('part') or '#' + str(g.get('id'))

    def due(g):
        return at.get(g.get('need'), end)

    def num(g):
        m = g.get('min')
        return m if isinstance(m, (int, float)) and not isinstance(m, bool) else 0

    spots = {}
    for p, g in enumerate(goals):
        h = holder(g)
        if h is not None:
            spots.setdefault(h, []).append(p)
    out = list(goals)
    for h, ps in spots.items():
        if len(ps) < 2:
            continue
        head = {}           # часть -> (первый срок её ступеней, место первой её цели в списке)
        for p in ps:
            k, d = part(goals[p]), due(goals[p])
            head[k] = (min(head[k][0], d), head[k][1]) if k in head else (d, p)

        def key(p, h=h, head=head):
            g = goals[p]
            k = part(g)
            first = (0, 0, 0) if h[0] == 'slot' and k is None else (1,) + head[k]
            return first + (due(g), num(g), p)

        for p, q in zip(ps, sorted(ps, key=key)):
            out[p] = goals[q]
    return out
