# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-only
# Copyright © 2026 Sergei Labutin
# Additional terms under GPL-3.0 section 7: see NOTICE.md
"""Порядок замен.

Цели, которые у одного носителя сменяют друг друга, — лесенка: предметы периода слота («любое» → «Увядший жезл»),
цели одного стата на предмете периода («от +1» → «от 2» → «от +3»), камни поддержки одного гнезда умения
(«Приказание I» → «Приказание II»). Носитель — период слота (слот и шаг начала периода use) или умение, при котором
стоят камни поддержки (for). Уровень камня сюда не входит: его лесенка идёт по уровню (core.gem_ladders).

У слота порядок — маршрута, а не того, как цели записаны в файле:
  - ступени части — по сроку (need) на маршруте; цель без срока — после всех со сроком; при одном сроке у целей по
    стату меньшее число раньше; дальше — как записаны;
  - части носителя (статы периода слота) — по первому сроку своих ступеней, при одном сроке — как записаны; предметы
    периода — перед его статами.
У умения порядок — самого плана (их решение 2026-12-15: камни поддержки планируют по важности, а не по шагам; «нужно
задавать по слотам... первый слот, второй слот... в слоте замена может быть и на камень совершенно другой, а вначале
может стоять какая-нибудь затычка»; «по сути слоты это и есть приоритет почти всегда»): гнёзда — в порядке первого
своего камня в списке целей, камни гнезда — как записаны. Порядок автор ставит в редакторе стрелками: у гнезда — всё
гнездо, у камня — внутри гнезда. Срок у камня поддержки — только если он нужен к шагу; на порядок он не влияет.

По этому порядку «Игра» строит лесенки (core.derive: что надето, что дальше, что опаздывает), нумерует гнёзда умения
(gamedata.with_facts) и тем же порядком цели показывает редактор (admin.html: ordered — та же функция на странице).

Файл билда до этого решения (version меньше GEMS_BY_PLAN) читается переведённым (upgrade): гнёзда и камни в нём встают
в тот порядок, в каком их показывали раньше (по срокам), а сроки камней поддержки и записанные автором ступени уровня
камня уходят — это был план по шагам. Уровень камня программа ведёт сама: поднимать, как только можно.
"""

# версия файла билда, с которой камни поддержки идут в порядке плана, а не по срокам
GEMS_BY_PLAN = 3


def order(goals, steps):
    """Цели плана, где у каждого носителя его цели встали на те же места в списке, которые они занимали, но в порядке
    замен (см. выше); остальные цели не двигаются. steps — шаги маршрута по порядку. Исходный список не меняется;
    повторный вызов ничего не меняет."""
    return _arrange(goals, steps, ('slot', 'skill'), gems_by_route=False)


def _arrange(goals, steps, kinds, gems_by_route):
    """Порядок замен у носителей вида kinds ('slot', 'skill'). gems_by_route — камни поддержки по срокам, как до
    решения 2026-12-15 (только для перевода прежнего файла: upgrade)."""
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
        if h is not None and h[0] in kinds:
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
            if h[0] == 'skill' and not gems_by_route:
                # гнёзда — по месту первого своего камня, камни гнезда — как записаны
                return (head[k][1], p)
            first = (0, 0, 0) if h[0] == 'slot' and k is None else (1,) + head[k]
            return first + (due(g), num(g), p)

        for p, q in zip(ps, sorted(ps, key=key)):
            out[p] = goals[q]
    return out


def is_level_rung(g):
    """Ступень уровня камня, записанная в плане: «уровень N» при умении."""
    return isinstance(g, dict) and g.get('kind') == 'gem' and g.get('part') == 'level'


def upgrade(build, steps):
    """Файл билда до плана камней по порядку (version меньше GEMS_BY_PLAN) — в новом виде: камни поддержки встают в
    тот порядок, в каком их показывали по срокам (гнёзда — по первому сроку, замены — по сроку), срока у них больше
    нет; записанные ступени уровня камня уходят (уровень камня программа достраивает сама: core.gem_ladders); version —
    GEMS_BY_PLAN. Остальные цели и разделы не меняются. Новый вид (или не словарь) — тот же build; иначе — новая
    запись (даже если целей переводить не пришлось: файл при записи получает новую версию)."""
    if not isinstance(build, dict):
        return build
    v = build.get('version')
    if isinstance(v, int) and not isinstance(v, bool) and v >= GEMS_BY_PLAN:
        return build
    out = dict(build, version=GEMS_BY_PLAN)
    goals = build.get('goals')
    if not isinstance(goals, list):
        return out
    kept = []
    for g in _arrange(goals, steps, ('skill',), gems_by_route=True):
        if is_level_rung(g):
            continue
        if isinstance(g, dict) and g.get('kind') == 'support' and 'need' in g:
            g = {k: x for k, x in g.items() if k != 'need'}
        kept.append(g)
    out['goals'] = kept
    return out
